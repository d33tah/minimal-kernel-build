"""A local OpenAI-compatible server for the chat suite (tests/browser/chat.py).

No real service and no real key: the page talks to this server on another
port of 127.0.0.1, so its requests are cross-origin and the browser applies
CORS as it would to a real service. Paths under /v1 answer with CORS headers;
paths under /nocors/v1 answer without them (the browser then gives the page
no answer it can read). Every request is recorded (method, path, headers,
body) and so is an answer the client stopped reading (Stop in the page).

POST /v1/chat/completions streams server-sent events (with a comment and a
data line that is not JSON among them). The last user message picks the
answer: "slow" streams one numbered piece every 0.25 s for 60 s, "hold"
waits 4 s before it answers at all, "forbid" is a 403, "gone" a 404 with a
plain-text body, "limit" a 429, "crash" a 500 with no body, "cut" a 502
whose body ends early, "plain" one JSON answer (not streamed), "empty" a stream
with no text, "fail" a piece then an error event, "nodone" pieces and no
[DONE]; an Authorization of "Bearer bad-key" is a 401; anything else
streams REPLY in pieces (0.12 s apart) followed by "You asked: <the
question>; earlier messages: N". GET /v1/models lists MODELS;
/empty/v1/models lists none, /html/v1/models answers with HTML.

Tool calls (C2, suite chattools): a question with "script:NAME" in it plays
the script server.scripts[NAME], a list of rounds, each a list of calls
(tool name, arguments: a dict, or a string sent as it is). Round k answers
the k-th request after that question (the requests whose messages hold k
assistant tool calls after it); after the last round the answer is the text
"Script NAME done after k rounds.". A script named in server.sticky goes on
after messages the user added while it ran (the chat sends them as later
user messages: suite chatkeep), its rounds counted from its own question. The first path segment picks how the
calls come, as the services send them (TOOL_VARIANTS): /v1 OpenAI's way,
/anthropic/v1, /gemini/v1, /zeroidx/v1, /json/v1; /notools/v1 and
/notools404/v1 refuse a request with tools as Ollama and OpenRouter do.
Token counts (C2c, suite chatux): a request with stream_options.include_usage
gets a last event with usage and no choice (usage() below: prompt 1000 + 10
per message, completion 7 per piece, 20 for a round of tool calls), unless
its path starts /nousage/ (a service that never counts); /strict/v1 refuses
a request with stream_options (a 400 naming it, as some services do).
"brief" streams 12 pieces 0.25 s apart.

Every request with tools or tool messages is checked (check_tools) the way
the services are known to refuse them, and refused with a 400 that says
why, so the chat shows it.
"""

import http.server
import json
import re
import socketserver
import threading
import time

TOOL_VARIANTS = ("anthropic", "gemini", "zeroidx", "json", "notools", "notools404")
SCHEMA_KEYS = {"type", "description", "properties", "required", "enum", "items"}
TOOL_NAME = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def schema_problem(s, where):
    """What Gemini's OpenAI-compatible API is known to refuse in a tool's parameters (keys outside a
    plain subset of JSON Schema, an object without properties)."""
    if not isinstance(s, dict):
        return f"{where}: not an object"
    extra = set(s) - SCHEMA_KEYS
    if extra:
        return f"{where}: unknown keys {sorted(extra)}"
    if s.get("type") == "object":
        props = s.get("properties")
        if not isinstance(props, dict) or not props:
            return f"{where}: an object schema needs properties"
        for k, v in props.items():
            p = schema_problem(v, f"{where}.{k}")
            if p:
                return p
    if s.get("type") == "array" and "items" in s:
        return schema_problem(s["items"], f"{where}[]")
    return ""


def check_tools(variant, body):
    """The reason a service would refuse this request's tools or tool messages, or ""."""
    msgs = body.get("messages") or []
    called, answered = [], set()
    for i, m in enumerate(msgs):
        for c in m.get("tool_calls") or []:
            called.append(c.get("id"))
            if not c.get("id") or c.get("type") != "function" or not isinstance((c.get("function") or {}).get("arguments"), str):
                return f"messages[{i}].tool_calls: needs id, type function and arguments as a string: {c}"
        if m.get("role") == "tool":
            if m.get("tool_call_id") not in called:
                return f"messages[{i}]: role 'tool' must answer a preceding message with 'tool_calls' ({m.get('tool_call_id')})"
            answered.add(m.get("tool_call_id"))
            if not isinstance(m.get("content"), str):
                return f"messages[{i}]: a tool message's content must be a string"
        if variant == "anthropic" and m.get("content") == "":
            return f"messages[{i}]: text content blocks must be non-empty"
        if m.get("role") == "assistant" and "content" in m and m["content"] is not None and not isinstance(m["content"], str):
            return f"messages[{i}]: content must be a string"
    if set(called) - answered:
        return f"tool calls without a tool message after them: {sorted(set(called) - answered)}"
    for t in body.get("tools") or []:
        f = t.get("function") or {}
        if t.get("type") != "function" or not TOOL_NAME.match(f.get("name") or ""):
            return f"tools: a bad tool {t}"
        if variant == "gemini":
            p = schema_problem(f.get("parameters"), f.get("name"))
            if p:
                return "* GenerateContentRequest.tools[0].function_declarations: " + p
    if variant == "anthropic" and body.get("tool_choice") not in (None, "auto"):
        return "tool_choice: this model takes only auto"
    return ""

MODELS = ["mock-small", "mock-large", "models/mock-gem"]
REPLY = ("Here is **bold** and `code`.\n\n- first item\n- second item\n\n```c\nint main(void) { return 0; }\n```\n\n"
         "| Name | Value |\n|---|---|\n| eax | 0x1 |\n\n### A heading\n\n> a quote\n\n---\n\n1. one\n   continued\n2. two\n\n"
         "~~old~~ *new* [the docs](https://example.com/doc) https://example.org/x [no](javascript:alert(1))\n\n")
def usage(body, msgs, completion):
    """The usage event the request asked for (stream_options.include_usage), or None."""
    if not ((body or {}).get("stream_options") or {}).get("include_usage"):
        return None
    p = 1000 + 10 * len(msgs)
    return {"id": "x", "object": "chat.completion.chunk", "choices": [],
            "usage": {"prompt_tokens": p, "completion_tokens": completion, "total_tokens": p + completion}}


ALLOW_HEADERS = "authorization, content-type, x-api-key, anthropic-version, anthropic-dangerous-direct-browser-access"


class MockServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.log = []
        self.scripts = {}
        self.sticky = set()
        self.lock = threading.Lock()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def base(self):
        return f"http://127.0.0.1:{self.server_address[1]}"

    def record(self, entry):
        with self.lock:
            self.log.append(entry)
            return len(self.log) - 1

    def entries(self):
        with self.lock:
            return [dict(e) for e in self.log]

    def mark(self, i, **kw):
        with self.lock:
            self.log[i].update(kw)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def cors(self):
        return not self.path.startswith("/nocors/")

    def head(self, status, ctype, length=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        if self.cors():
            self.send_header("Access-Control-Allow-Origin", "*")
        if length is None:
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
        else:
            self.send_header("Content-Length", str(length))
        self.end_headers()

    def json(self, status, obj):
        body = json.dumps(obj).encode()
        self.head(status, "application/json", len(body))
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.server.record({"method": "OPTIONS", "path": self.path, "headers": dict(self.headers)})
        self.send_response(204)
        if self.cors():
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST")
            self.send_header("Access-Control-Allow-Headers", ALLOW_HEADERS)
            self.send_header("Access-Control-Max-Age", "0")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        self.server.record({"method": "GET", "path": self.path, "headers": dict(self.headers)})
        if self.path.endswith("/v1/models"):
            if self.headers.get("Authorization") == "Bearer bad-key":
                return self.json(401, {"error": {"message": "Invalid API key"}})
            if self.path.startswith("/html/"):
                body = b"<html><body>a login page</body></html>"
                self.head(200, "text/html", len(body))
                return self.wfile.write(body)
            ids = [] if self.path.startswith("/empty/") else MODELS
            return self.json(200, {"object": "list", "data": [{"id": m, "object": "model"} for m in ids]})
        self.json(404, {"error": {"message": "no such path " + self.path}})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            body = json.loads(raw or b"null")
        except ValueError:
            body = None
        i = self.server.record({"method": "POST", "path": self.path, "headers": dict(self.headers), "body": body})
        if not self.path.endswith("/v1/chat/completions"):
            return self.json(404, {"error": {"message": "no such path " + self.path}})
        if self.headers.get("Authorization") == "Bearer bad-key":
            return self.json(401, {"error": {"message": "Invalid API key"}})
        msgs = (body or {}).get("messages") or []
        q = next((m.get("content", "") for m in reversed(msgs) if m.get("role") == "user"), "")
        seg = self.path.split("/")[1]
        variant = seg if seg in TOOL_VARIANTS else "openai"
        if body and body.get("tools") and variant == "notools":
            return self.json(400, {"error": {"message": "registry.ollama.ai/library/tiny:1b does not support tools"}})
        if body and body.get("tools") and variant == "notools404":
            return self.json(404, {"error": {"message": "No endpoints found that support tool use.", "code": 404}})
        if self.path.startswith("/strict/") and body and "stream_options" in body:
            return self.json(400, {"error": {"message": "Unrecognized request argument supplied: stream_options"}})
        if self.path.startswith("/nousage/") and body:
            body.pop("stream_options", None)
        why = check_tools(variant, body or {})
        if why:
            self.server.mark(i, refused=why)
            return self.json(400, {"error": {"message": why}})
        script = re.search(r"script:(\w+)", q)
        if not script:
            for m in reversed(msgs):
                s = re.search(r"script:(\w+)", m.get("content") or "") if m.get("role") == "user" else None
                if s and s.group(1) in self.server.sticky:
                    script = s
                    break
        if script and script.group(1) in self.server.scripts:
            return self.play(i, variant, script.group(1), msgs, body)
        if "forbid" in q:
            return self.json(403, {"error": {"message": "Blocked by the edge"}})
        if "gone" in q:
            body = b"no such model"
            self.head(404, "text/plain", len(body))
            return self.wfile.write(body)
        if "limit" in q:
            return self.json(429, {"error": {"message": "Rate limit reached"}})
        if "crash" in q:
            self.head(500, "text/plain", 0)
            return None
        if "cut" in q:
            # An error answer whose body never comes whole: the page cannot read it.
            self.head(502, "application/json", 100)
            self.wfile.write(b'{"err')
            self.wfile.flush()
            self.close_connection = True
            return None
        if "plain" in q:
            return self.json(200, {"choices": [{"index": 0, "message": {"role": "assistant", "content": "A plain answer."}}]})
        if "hold" in q:
            time.sleep(4)
        if "slow" in q:
            pieces = [f"piece {k}. " for k in range(240)]
            gap = 0.25
        elif "brief" in q:
            pieces = [f"bit {k}. " for k in range(12)]
            gap = 0.25
        elif "empty" in q:
            pieces, gap = [], 0
        elif "fail" in q or "nodone" in q:
            pieces, gap = ["Partial ", "answer."], 0.05
        else:
            text = REPLY + f"You asked: {q}; earlier messages: {len(msgs) - 2}"
            pieces = [text[k:k + 23] for k in range(0, len(text), 23)]
            gap = 0.12
        try:
            self.head(200, "text/event-stream")
            self.wfile.write(b": mock server\n\ndata: {not json\n\n")
            for p in pieces:
                ev = {"id": "x", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"content": p}}]}
                self.wfile.write(b"data: " + json.dumps(ev).encode() + b"\n\n")
                self.wfile.flush()
                time.sleep(gap)
            if "fail" in q:
                self.wfile.write(b'data: {"error": {"message": "overloaded"}}\n\n')
            u = usage(body, msgs, 7 * len(pieces))
            if u and "fail" not in q:
                self.wfile.write(b"data: " + json.dumps(u).encode() + b"\n\n")
            if "nodone" not in q:
                self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            self.server.mark(i, done=True)
        except (BrokenPipeError, ConnectionResetError):
            self.server.mark(i, aborted=time.monotonic())
        self.close_connection = True

    def play(self, i, variant, name, msgs, body=None):
        """One round of a tool script, sent the way the variant's service sends tool calls."""
        last_user = max(k for k, m in enumerate(msgs) if m.get("role") == "user" and f"script:{name}" in (m.get("content") or ""))
        k = sum(1 for m in msgs[last_user:] if m.get("role") == "assistant" and m.get("tool_calls"))
        rounds = self.server.scripts[name]
        self.server.mark(i, script=name, round=k)
        if k >= len(rounds):
            events = [{"choices": [{"index": 0, "delta": {"content": f"Script {name} done after {k} rounds."}}]},
                      {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}]
            return self.events(i, events + [e for e in [usage(body, msgs, 7)] if e])
        calls = [(t, a if isinstance(a, str) else json.dumps(a)) for t, a in rounds[k]]
        ids = [f"{variant}_{k}_{n}" for n in range(len(calls))]
        if variant == "json":
            tc = [{"id": ids[n], "type": "function", "function": {"name": t, "arguments": a}} for n, (t, a) in enumerate(calls)]
            return self.json(200, {"choices": [{"index": 0, "message": {"role": "assistant", "content": None, "tool_calls": tc},
                                                "finish_reason": "tool_calls"}]})
        ev = lambda d, fin=None: {"choices": [{"index": 0, "delta": d, "finish_reason": fin}]}  # noqa: E731
        events = [ev({"role": "assistant"})]
        if variant == "anthropic":
            events.append(ev({"content": "Let me look at the page."}))
        for n, (t, a) in enumerate(calls):
            if variant == "gemini":
                # Whole, without an index (Gemini's OpenAI-compatible stream).
                events.append(ev({"tool_calls": [{"id": ids[n], "type": "function", "function": {"name": t, "arguments": a}}]}))
            elif variant == "zeroidx":
                events.append(ev({"tool_calls": [{"index": 0, "id": ids[n], "type": "function", "function": {"name": t, "arguments": a}}]}))
            else:
                step = 11 if variant == "anthropic" else 5
                events.append(ev({"tool_calls": [{"index": n, "id": ids[n], "type": "function", "function": {"name": t, "arguments": ""}}]}))
                for p in range(0, len(a), step):
                    events.append(ev({"tool_calls": [{"index": n, "function": {"arguments": a[p:p + step]}}]}))
        events.append(ev({}, "stop" if variant == "gemini" else "tool_calls"))
        return self.events(i, events + [e for e in [usage(body, msgs, 20)] if e])

    def events(self, i, events):
        try:
            self.head(200, "text/event-stream")
            for e in events:
                self.wfile.write(b"data: " + json.dumps(e).encode() + b"\n\n")
                self.wfile.flush()
                time.sleep(0.02)
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            self.server.mark(i, done=True)
        except (BrokenPipeError, ConnectionResetError):
            self.server.mark(i, aborted=time.monotonic())
        self.close_connection = True
