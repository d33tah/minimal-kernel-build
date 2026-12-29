"""Browser test suite chatmcp (test_browser.py --suites): the AI chat's MCP servers (C3).

The operator asked for MCP support with no proxy: the page (chatmcp.js, the official MCP TypeScript SDK
vendored in chatvendor/mcp.min.js) talks to MCP servers straight from the browser. Two local servers run
on other ports of 127.0.0.1, so every request is cross-origin and the browser applies CORS: the OpenAI-
compatible mock of chat_mock.py is the model (it plays tool-call scripts), and the Streamable HTTP MCP
mock of mcp_mock.py is the MCP server (tools echo, add, kernel_fact). No real service, no real key.

- connect (1280 light): add the MCP server in Settings; it connects from the browser and its three tools
  are listed with their state; the server saw an initialize and a tools/list;
- tools: a script makes the model call the server's tools (named mcp_<server>_<tool>); the results come
  back in the conversation, the MCP server ran each tools/call, and the request to the model offered the
  page's tools and the MCP tools together;
- unsupported: a server without CORS headers is reported with the chat's "no answer the page can read"
  wording; a stdio address (not a URL) is reported as not reachable from a web page; neither adds tools;
- auth: a server that needs a header connects only when the header is added (the server saw it), 401
  without it; the header value never reaches the model or the trace (hidden like an API key);
- phone (390 dark): the MCP section and a tool call inside the panel.
"""

import json
import time

from playwright.sync_api import Error as PlaywrightError

from tests.browser.common import report, wait_for
from tests.browser.chat import new_page, boot, open_chat, use_custom, ask, last, chat_state, settings, press
from tests.browser.chat_mock import MockServer
from tests.browser.mcp_mock import MockMcp

# The exposed names: mcp_<slug of the server's name>_<tool>. The mock server's name is "mkb-mock-mcp".
EXP = "mcp_mkb_mock_mcp_"


def mcp_rows(page):
    """The server rows of the MCP section: url, state, the state line's text."""
    return page.eval_on_selector_all("#chat_mcp_list .chatmcprow", """ls => ls.map((l) => ({ url: l.dataset.url,
      state: l.dataset.state, text: l.querySelector('.chatmcpstate').innerText }))""")


def open_mcp(page):
    """Expand the MCP section (collapsed by default until a server is added)."""
    page.wait_for_selector("#chat_mcp_head", timeout=5000)
    if page.get_attribute("#chat_mcp_head", "aria-expanded") != "true":
        page.click("#chat_mcp_head")
    page.wait_for_selector("#chat_mcp_url", state="visible", timeout=5000)


def add_server(page, url, hname=None, hval=None):
    settings(page)
    open_mcp(page)
    page.fill("#chat_mcp_url", url)
    if hname:
        page.fill("#chat_mcp_hname", hname)
        page.fill("#chat_mcp_hval", hval or "")
    page.click("#chat_mcp_add")


def rpc_posts(mcp, n0=0):
    return [e for e in mcp.entries()[n0:] if e["method"] == "POST"]


def run_script(page, mock, name, script, timeout=60):
    mock.scripts[name] = script
    ask(page, f"please script:{name}")
    ok = wait_for(lambda: chat_state(page)["busy"] == "0" and (f"Script {name} done" in (last(page) or {}).get("text", "") or
                                                               bool(last(page, "error"))), timeout)
    return ok


def this_question_tools(mock, n0=0):
    """The tools list names of the last POST the model got."""
    posts = [e for e in mock.entries()[n0:] if e["method"] == "POST" and e.get("body")]
    if not posts:
        return []
    return [t["function"]["name"] for t in (posts[-1]["body"].get("tools") or [])]


def mcp_connect(ctx, mock, mcp):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatmcp connect", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large")
        n0 = len(mcp.entries())
        add_server(page, mcp.base + "/mcp")
        ok = wait_for(lambda: any(row["state"] == "connected" for row in mcp_rows(page)), 20)
        rows = mcp_rows(page)
        r["rows"] = rows
        if not ok or not rows or rows[0]["state"] != "connected" or "3 tools" not in rows[0]["text"]:
            problems.append(f"the server did not connect with its tools: {rows}")
        rpcs = [e.get("rpc") for e in rpc_posts(mcp, n0)]
        r["rpc"] = rpcs
        if "initialize" not in rpcs or "tools/list" not in rpcs:
            problems.append(f"the MCP server was not asked to initialize and list its tools: {rpcs}")
        # The Reconnect button re-syncs the servers (the server stays connected).
        page.click("#chat_mcp_connect")
        rc = wait_for(lambda: any(row["state"] == "connected" for row in mcp_rows(page)), 20)
        if not rc:
            problems.append(f"Reconnect did not keep the server connected: {mcp_rows(page)}")
        page.screenshot(path=str(ctx.shots / "chatmcp-1280-light-settings.png"))
        press(page, "#chat_done", False)
        page.wait_for_selector("#chat_text", timeout=5000)
        # The server is kept: a reload, and reopening the chat, reconnects it without adding it again.
        page.reload()
        page.wait_for_selector("#chat_open", timeout=60000)
        open_chat(page)
        settings(page)
        ok2 = wait_for(lambda: any(row["state"] == "connected" for row in mcp_rows(page)), 20)
        r["after reload"] = mcp_rows(page)
        if not ok2 or not any(row["state"] == "connected" for row in mcp_rows(page)):
            problems.append(f"the MCP server was not reconnected after a reload: {r['after reload']}")
    except PlaywrightError as e:
        page.screenshot(path=str(ctx.shots / "chatmcp-1280-light-connect-stopped.png"))
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatmcp connect", problems, r)


TOOL_LINES = """() => [...document.querySelectorAll('#chat_log li[data-role=tool]')].map((e) => ({ name: e.dataset.tool,
  status: e.dataset.status, out: e.querySelector('.chattoolout').innerText }))"""


def mcp_tools(ctx, mock, mcp):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatmcp tools", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large")
        add_server(page, mcp.base + "/mcp")
        wait_for(lambda: any(row["state"] == "connected" for row in mcp_rows(page)), 20)
        press(page, "#chat_done", False)
        page.wait_for_selector("#chat_text", timeout=5000)
        n_mock = len(mock.entries())
        n_mcp = len(mcp.entries())
        script = [[(EXP + "echo", {"text": "hello mcp"})],
                  [(EXP + "add", {"a": 2, "b": 40}), (EXP + "kernel_fact", {})]]
        ok = run_script(page, mock, "mcp", script)
        lines = [x for x in page.evaluate(TOOL_LINES) if x["name"].startswith("mcp_")]
        r["lines"] = lines
        if not ok:
            problems.append(f"the MCP script did not end: {last(page)} {last(page, 'error')}")
        want = {EXP + "echo": "echo: hello mcp", EXP + "add": "42",
                EXP + "kernel_fact": "Hello, World! then Still alive"}
        for x in lines:
            if x["status"] != "ok" or want.get(x["name"], "\0") not in x["out"]:
                problems.append(f"the MCP tool line {x['name']}: {x}")
        if [x["name"] for x in lines] != [EXP + "echo", EXP + "add", EXP + "kernel_fact"]:
            problems.append(f"the MCP tool lines in order: {[x['name'] for x in lines]}")
        # The MCP server ran each call; the model's request offered the page's tools and the MCP tools together.
        calls = [e for e in rpc_posts(mcp, n_mcp) if e.get("rpc") == "tools/call"]
        r["calls"] = len(calls)
        if len(calls) != 3:
            problems.append(f"the MCP server saw {len(calls)} tools/call (want 3)")
        offered = this_question_tools(mock, n_mock)
        r["offered"] = [n for n in offered if n.startswith("mcp_")]
        if r["offered"] != [EXP + "echo", EXP + "add", EXP + "kernel_fact"] or "read_page" not in offered or "machine_state" not in offered:
            problems.append(f"the tools offered to the model: page tools present={('read_page' in offered)}, mcp={r['offered']}")
        page.evaluate("document.getElementById('chat_log').scrollTop = 1e9")
        page.screenshot(path=str(ctx.shots / "chatmcp-1280-light-tools.png"))
    except PlaywrightError as e:
        page.screenshot(path=str(ctx.shots / "chatmcp-1280-light-tools-stopped.png"))
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatmcp tools", problems, r)


def mcp_unsupported(ctx, mock, mcp):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatmcp unsupported", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large")
        # No CORS headers: the browser gives the page no answer it can read. The
        # connect can hang on a CORS-blocked server, so chatmcp.js caps it; allow
        # for that cap plus the failure probe before the row must have resolved.
        add_server(page, mcp.base + "/nocors/mcp")
        wait_for(lambda: any(row["url"].endswith("/nocors/mcp") and row["state"] in ("unsupported", "error") for row in mcp_rows(page)), 35)
        # A stdio server (a command, not a URL).
        add_server(page, "npx -y some-mcp-server")
        wait_for(lambda: any(row["url"].startswith("npx") and row["state"] == "unsupported" for row in mcp_rows(page)), 10)
        rows = {row["url"]: row for row in mcp_rows(page)}
        r["rows"] = rows
        nocors = rows.get(mcp.base + "/nocors/mcp", {})
        stdio = rows.get("npx -y some-mcp-server", {})
        if nocors.get("state") not in ("unsupported", "error") or "CORS" not in nocors.get("text", "") and "No answer" not in nocors.get("text", ""):
            problems.append(f"a server without CORS: {nocors}")
        if stdio.get("state") != "unsupported" or "stdio" not in stdio.get("text", "").lower():
            problems.append(f"a stdio address: {stdio}")
        # Neither adds tools: a request offers no mcp_ tool.
        press(page, "#chat_done", False)
        page.wait_for_selector("#chat_text", timeout=5000)
        n0 = len(mock.entries())
        ask(page, "plain please")
        wait_for(lambda: (last(page) or {}).get("text") == "A plain answer." or bool(last(page, "error")), 10)
        offered = this_question_tools(mock, n0)
        if any(n.startswith("mcp_") for n in offered):
            problems.append(f"an unsupported server still offered tools: {[n for n in offered if n.startswith('mcp_')]}")
        settings(page)
        page.screenshot(path=str(ctx.shots / "chatmcp-1280-light-unsupported.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatmcp unsupported", problems, r)


def mcp_auth(ctx, mock, mcp):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatmcp auth", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large")
        # Without the header: the server refuses (401).
        add_server(page, mcp.base + "/auth/mcp")
        wait_for(lambda: any(row["url"].endswith("/auth/mcp") and row["state"] in ("error", "unsupported") for row in mcp_rows(page)), 20)
        row = [x for x in mcp_rows(page) if x["url"].endswith("/auth/mcp")][0]
        r["no auth"] = row
        if row["state"] not in ("error", "unsupported"):
            problems.append(f"an auth server without the header should not connect: {row}")
        # Reconnect retries a settled failure: it drops the failed row and tries
        # again (still refused without the header).
        page.click("#chat_mcp_connect")
        wait_for(lambda: any(x["url"].endswith("/auth/mcp") and x["state"] in ("error", "unsupported") for x in mcp_rows(page)), 20)
        if not any(x["url"].endswith("/auth/mcp") and x["state"] in ("error", "unsupported") for x in mcp_rows(page)):
            problems.append(f"Reconnect did not retry the failed auth server: {mcp_rows(page)}")
        page.click(".chatmcprow[data-url$='/auth/mcp'] .chatmcpdel")
        wait_for(lambda: not any(x["url"].endswith("/auth/mcp") for x in mcp_rows(page)), 5)
        # With the header: it connects, and the server saw the header.
        n0 = len(mcp.entries())
        add_server(page, mcp.base + "/auth/mcp", "Authorization", "Bearer secret-mcp")
        ok = wait_for(lambda: any(row["url"].endswith("/auth/mcp") and row["state"] == "connected" for row in mcp_rows(page)), 20)
        r["with auth"] = [x for x in mcp_rows(page) if x["url"].endswith("/auth/mcp")]
        if not ok:
            problems.append(f"with the header the auth server did not connect: {r['with auth']}")
        inits = [e for e in rpc_posts(mcp, n0) if e.get("rpc") == "initialize"]
        got_header = any(e["headers"].get("authorization") == "Bearer secret-mcp" for e in inits)
        if not got_header:
            problems.append(f"the MCP server did not get the auth header: {[e['headers'].get('authorization') for e in inits]}")
        # The header goes only to the MCP server, never to the model's service: a clean run (no secret in
        # its words) reaches the model with no sign of the header value.
        press(page, "#chat_done", False)
        page.wait_for_selector("#chat_text", timeout=5000)
        n_mock = len(mock.entries())
        okc = run_script(page, mock, "authclean", [[(EXP + "echo", {"text": "hi"})]])
        sent = json.dumps([{"b": e.get("body"), "h": e.get("headers")} for e in mock.entries()[n_mock:]])
        if not okc:
            problems.append(f"the clean auth run did not end: {last(page)} {last(page, 'error')}")
        if "secret-mcp" in sent:
            problems.append("the MCP auth header value reached the model's service")
        # A tool result that holds a kept secret is hidden (guard, like an API key): the mcp header value
        # is one of the chat's secrets now, so a result that contains it comes back "[an API key, hidden...]".
        run_script(page, mock, "authhide", [[("run_js", {"code": "return 'the value is Bearer secret-mcp here';"})]])
        hidden = [x for x in page.evaluate(TOOL_LINES) if x["name"] == "run_js"]
        r["hidden"] = hidden[-1:] if hidden else []
        if not hidden or "secret-mcp" in hidden[-1]["out"] or "hidden from the model" not in hidden[-1]["out"]:
            problems.append(f"a kept secret in a tool result was not hidden: {hidden[-1:]}")
        page.screenshot(path=str(ctx.shots / "chatmcp-1280-light-auth.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatmcp auth", problems, r)


def mcp_phone(ctx, mock, mcp):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=True, scheme="dark", errors=errors)
    try:
        if not boot(ctx, page, problems, "390"):
            return report("chatmcp phone", problems, r)
        open_chat(page, True)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large", True)
        settings(page, True)
        open_mcp(page)
        page.fill("#chat_mcp_url", mcp.base + "/mcp")
        press(page, "#chat_mcp_add", True)
        ok = wait_for(lambda: any(row["state"] == "connected" for row in mcp_rows(page)), 20)
        r["rows"] = mcp_rows(page)
        if not ok:
            problems.append(f"390: the server did not connect: {r['rows']}")
        page.screenshot(path=str(ctx.shots / "chatmcp-390-dark-settings.png"))
        press(page, "#chat_done", True)
        page.wait_for_selector("#chat_text", timeout=5000)
        ok2 = run_script(page, mock, "pmcp", [[(EXP + "echo", {"text": "on a phone"})]])
        line = [x for x in page.evaluate(TOOL_LINES) if x["name"].startswith("mcp_")]
        r["line"] = line
        if not ok2 or not line or "echo: on a phone" not in line[0]["out"]:
            problems.append(f"390: the MCP tool call: {line}")
        page.screenshot(path=str(ctx.shots / "chatmcp-390-dark-tools.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatmcp phone", problems, r)


def mcp_edges(ctx, mock, mcp):
    """The less-common result paths: a tools/call error, an isError result, empty content, bad arguments,
    and removing a connected server (chatmcp.js's error branches and the schema cleaner on /edge's tools)."""
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatmcp edges", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large")
        # Add with an empty URL does nothing (the guard in mcpAdd).
        settings(page)
        open_mcp(page)
        page.click("#chat_mcp_add")
        if mcp_rows(page):
            problems.append(f"an empty URL made a server row: {mcp_rows(page)}")
        add_server(page, mcp.base + "/edge/mcp")
        ok = wait_for(lambda: any(row["state"] == "connected" and "7 tools" in row["text"] for row in mcp_rows(page)), 20)
        r["connected"] = mcp_rows(page)
        if not ok:
            problems.append(f"the /edge server did not connect with its 7 tools: {r['connected']}")
        press(page, "#chat_done", False)
        page.wait_for_selector("#chat_text", timeout=5000)
        # One round, several calls: an error, an isError, empty content, invalid-JSON args, non-object args.
        script = [[(EXP + "boom", {}), (EXP + "failing", {}), (EXP + "blank", {}),
                   (EXP + "echo", "{not valid json"), (EXP + "echo", "[1, 2]")]]
        done = run_script(page, mock, "edges", script)
        lines = [x for x in page.evaluate(TOOL_LINES) if x["name"].startswith("mcp_")]
        r["lines"] = lines
        if not done:
            problems.append(f"the edges script did not end: {last(page)} {last(page, 'error')}")
        by = {}
        for x in lines:
            by.setdefault(x["name"], x)
        checks = [
            (EXP + "boom", "error", "failed to run"),
            (EXP + "failing", "error", "reported an error"),
            (EXP + "blank", "ok", "[]"),
        ]
        for name, status, needle in checks:
            x = by.get(name)
            if not x or x["status"] != status or needle not in x["out"]:
                problems.append(f"{name}: want {status}/{needle}, got {x}")
        echoes = [x for x in lines if x["name"] == EXP + "echo"]
        if len(echoes) != 2 or not all(e["status"] == "error" and "not a JSON object" in e["out"] for e in echoes):
            problems.append(f"the bad-argument echo calls: {echoes}")
        # Remove the connected server: chatmcp.js closes its client and drops its tools.
        settings(page)
        page.click(".chatmcprow[data-url$='/edge/mcp'] .chatmcpdel")
        gone = wait_for(lambda: not any(x["url"].endswith("/edge/mcp") for x in mcp_rows(page)), 5)
        r["after remove"] = mcp_rows(page)
        if not gone:
            problems.append(f"the server was not removed: {r['after remove']}")
        page.screenshot(path=str(ctx.shots / "chatmcp-1280-light-edges.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatmcp edges", problems, r)


def suite_chatmcp(ctx):
    mock = MockServer()
    mcp = MockMcp()
    failed = False
    cases = [("chatmcp connect", mcp_connect), ("chatmcp tools", mcp_tools), ("chatmcp unsupported", mcp_unsupported),
             ("chatmcp auth", mcp_auth), ("chatmcp phone", mcp_phone), ("chatmcp edges", mcp_edges)]
    try:
        for name, case in cases:
            try:
                failed |= bool(case(ctx, mock, mcp))
            except PlaywrightError as e:
                failed |= report(name, [f"stopped by an error: {str(e)[:400]}"])
    finally:
        mock.shutdown()
        mcp.shutdown()
    return failed
