"""A local MCP server over Streamable HTTP for the chat's MCP suite (tests/browser/chatmcp.py).

No proxy and no backend of ours: the page (chatmcp.js, the official @modelcontextprotocol/sdk client
vendored in chatvendor/mcp.min.js) talks to this server straight from the browser, on another port of
127.0.0.1, so its requests are cross-origin and the browser applies CORS as it would to any MCP server.

The transport is Streamable HTTP (the current MCP transport): each JSON-RPC message is one HTTP POST to a
single endpoint; the reply comes back as one JSON object (this server never uses a reply SSE stream, which
is optional). The server hands out a session id on initialize (Mcp-Session-Id, exposed to the page through
CORS) and expects it back on the later POSTs. A GET to the endpoint (the optional server->client stream)
is answered 405, which the client treats as "no stream", as the spec allows.

Paths:
  /mcp          answers with CORS headers (a server a static page can use).
  /nocors/mcp   answers without them (the browser then gives the page no answer it can read: unsupported).
  /auth/mcp     needs the header the test sends (Authorization or a custom one); 401 without it.
  /edge/mcp     lists the error-path tools too (boom, failing, blank, listy), for the chat's edge cases.

Tools: echo (returns its text), add (two integers), kernel_fact (a fixed sentence). /edge adds boom (a
tools/call error), failing (a result with isError), blank (empty content) and listy (a varied schema, for
the schema cleaner). Every request is recorded (method, path, the JSON-RPC method, headers) for the suite.
"""

import http.server
import json
import socketserver
import threading
import uuid

PROTOCOL = "2025-06-18"
SERVER_INFO = {"name": "mkb-mock-mcp", "version": "1.0.0"}

TOOLS = [
    {"name": "echo", "description": "Echo the text back.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string", "description": "What to echo"}},
                     "required": ["text"]}},
    {"name": "add", "description": "Add two integers a and b.",
     "inputSchema": {"type": "object", "properties": {"a": {"type": "integer", "description": "first"},
                                                       "b": {"type": "integer", "description": "second"}},
                     "required": ["a", "b"]}},
    {"name": "kernel_fact", "description": "A fact about the booted kernel (from the MCP server, not the page).",
     "inputSchema": {"type": "object", "properties": {}}},
]

# Only on /edge/mcp: tools that drive the chat's less-common result paths.
EDGE_TOOLS = [
    {"name": "boom", "description": "Always fails the tools/call (a JSON-RPC error).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "failing", "description": "Returns a result marked isError.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "blank", "description": "Returns empty content.",
     "inputSchema": {"type": "object", "properties": {}}},
    # A varied schema (an array property with items, a nested object with no
    # declared type) so chatmcp.js's schema cleaner runs its branches.
    {"name": "listy", "description": "Takes a varied schema.",
     "inputSchema": {"type": "object", "properties": {
         "xs": {"type": "array", "items": {"type": "string"}, "description": "a list"},
         "sub": {"properties": {"a": {"type": "string"}}}},
         "required": ["xs", "missing"]}},
]

# What the client sends mcp-session-id as (headers lower-cased by http.server via .get is case-insensitive).
ALLOW_HEADERS = ("authorization, content-type, accept, mcp-session-id, mcp-protocol-version, last-event-id, "
                 "x-demo-token")


def call_tool(name, args):
    """A tools/call result as (content, isError). KeyError -> a JSON-RPC error reply."""
    if name == "echo":
        return [{"type": "text", "text": "echo: " + str(args.get("text", ""))}], False
    if name == "add":
        return [{"type": "text", "text": str(int(args.get("a", 0)) + int(args.get("b", 0)))}], False
    if name == "kernel_fact":
        return [{"type": "text", "text": "This kernel prints Hello, World! then Still alive (said by the MCP server)."}], False
    if name == "failing":
        return [{"type": "text", "text": "the tool could not do it"}], True
    if name == "blank":
        return [], False
    if name == "listy":
        return [{"type": "text", "text": "listy ran"}], False
    # boom and any unknown name: a JSON-RPC error for the tools/call.
    raise KeyError(name)


class MockMcp(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.log = []
        self.sessions = set()
        self.lock = threading.Lock()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def base(self):
        return f"http://127.0.0.1:{self.server_address[1]}"

    def record(self, entry):
        with self.lock:
            self.log.append(entry)

    def entries(self):
        with self.lock:
            return [dict(e) for e in self.log]


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def cors(self):
        return not self.path.startswith("/nocors/")

    def send_cors(self):
        if self.cors():
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id")

    def send_json(self, status, obj, session=None):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_cors()
        if session:
            self.send_header("Mcp-Session-Id", session)
        self.end_headers()
        self.wfile.write(body)

    def send_status(self, status, session=None):
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.send_cors()
        if session:
            self.send_header("Mcp-Session-Id", session)
        self.end_headers()

    def do_OPTIONS(self):
        self.server.record({"method": "OPTIONS", "path": self.path})
        self.send_response(204)
        if self.cors():
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE")
            # Echo what the browser asks to send (plus the known ones), so any
            # header the client adds is allowed.
            asked = self.headers.get("Access-Control-Request-Headers")
            self.send_header("Access-Control-Allow-Headers", asked or ALLOW_HEADERS)
            self.send_header("Access-Control-Max-Age", "0")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        # The optional server->client SSE stream: this server offers none (405 is allowed).
        self.server.record({"method": "GET", "path": self.path})
        self.send_status(405)

    def do_DELETE(self):
        self.server.record({"method": "DELETE", "path": self.path})
        self.send_status(204)

    def authed(self):
        if not self.path.startswith("/auth/"):
            return True
        return self.headers.get("Authorization") == "Bearer secret-mcp" or self.headers.get("X-Demo-Token") == "secret-mcp"

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            msg = json.loads(raw or b"null")
        except ValueError:
            msg = None
        method = msg.get("method") if isinstance(msg, dict) else None
        self.server.record({"method": "POST", "path": self.path, "rpc": method,
                            "headers": {k.lower(): v for k, v in self.headers.items()}})
        if not self.authed():
            return self.send_json(401, {"jsonrpc": "2.0", "id": (msg or {}).get("id"),
                                        "error": {"code": -32001, "message": "unauthorized: missing or wrong token"}})
        if not isinstance(msg, dict):
            return self.send_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
        mid = msg.get("id")
        # A notification (no id): initialized etc. -> 202 Accepted, no body.
        if mid is None and method and method.startswith("notifications/"):
            return self.send_status(202)
        if method == "initialize":
            session = uuid.uuid4().hex
            with self.server.lock:
                self.server.sessions.add(session)
            want = (msg.get("params") or {}).get("protocolVersion") or PROTOCOL
            return self.send_json(200, {"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": want, "serverInfo": SERVER_INFO,
                "capabilities": {"tools": {"listChanged": False}}}}, session=session)
        if method == "tools/list":
            tools = TOOLS + EDGE_TOOLS if self.path.startswith("/edge/") else TOOLS
            return self.send_json(200, {"jsonrpc": "2.0", "id": mid, "result": {"tools": tools}})
        if method == "tools/call":
            params = msg.get("params") or {}
            try:
                content, is_error = call_tool(params.get("name"), params.get("arguments") or {})
            except KeyError:
                return self.send_json(200, {"jsonrpc": "2.0", "id": mid,
                                            "error": {"code": -32602, "message": "no such tool"}})
            return self.send_json(200, {"jsonrpc": "2.0", "id": mid, "result": {"content": content, "isError": is_error}})
        if method == "ping":
            return self.send_json(200, {"jsonrpc": "2.0", "id": mid, "result": {}})
        return self.send_json(200, {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}})
