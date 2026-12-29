"""Browser test suite chataisdk (test_browser.py --suites): the AI chat's other harness (C3 experiment).

The operator asked to try an existing browser-capable JS agent harness. chataisdk.js runs the same
OpenAI-compatible tool loop as the built-in one (chat.js), but with the Vercel AI SDK (ai +
@ai-sdk/openai-compatible, bundled in chatvendor/aisdk.min.js), behind Settings' "Harness: AI SDK". No
proxy: the SDK runs in the browser. Against the local mocks of chat_mock.py (the model, playing tool-call
scripts) and mcp_mock.py (an MCP server); no real service, no real key.

- loop (1280 light): with the AI SDK harness a tour script runs end to end: the plan block, the
  show_source and narrate tool lines, the present block and a final answer; token counts from the mock;
  no "go on" needed; and the AI SDK bundle is fetched only when this harness first runs, never at boot or
  under the built-in harness (the lazy chunk);
- stop (1280 light): Stop ends a slow answer on the AI SDK harness, the server saw the connection close,
  and the next question is still accepted;
- errors (1280 light): a 401, a 403 and a server with no CORS headers each give the chat's own hint
  inline (never a jump to Settings), with Retry, the same as the built-in harness;
- mcp+guard (390 dark): an MCP server's tool is offered and called through the AI SDK harness, and a kept
  secret in a tool result is hidden from the model (the chat's guard still applies);
- compare (1280 light): the two operator-dump scenarios (the xD->xd edit/show flow; a tour of the
  functions before the loop, with narration) are replayed through the built-in AND the AI SDK harness;
  the suite records the tool-call count and the number of "go on" prompts for each and checks the AI SDK
  is at least as good (the same tool calls, no extra go-ons). Numbers go in the report line for PROGRESS.

On f8044c837 and before (no harness setting, no chataisdk.js) the whole suite fails.
"""

import json

from playwright.sync_api import Error as PlaywrightError

from tests.browser.common import report, wait_for
from tests.browser.chat import (new_page, boot, open_chat, use_custom, ask, last, chat_state, settings, press)
from tests.browser.chat_mock import MockServer
from tests.browser.mcp_mock import MockMcp

EXP = "mcp_mkb_mock_mcp_"

TOOL_LINES = """() => [...document.querySelectorAll('#chat_log li[data-role=tool]')].map((e) => ({ name: e.dataset.tool,
  status: e.dataset.status, out: (e.querySelector('.chattoolout') || {}).innerText || '' }))"""

# The two operator-dump scenarios, as tool-call scripts the mock plays (no real LLM, as every C2/C2d suite
# does). SCEN_A is the "change the hello string and show it" flow (dump of 2026-12-27 09:33); SCEN_B is the
# "tour of the functions before /init, with narration" (dump of 2026-12-28). Both run on hello.
SCEN_A = [
    [("plan", {"steps": "load the kernel\nfind the string\nedit xD to xd\nshow it", "current": 1})],
    [("read_source", {"path": "boot/hello.c"})],
    [("find_symbol", {"name": "hello_main"})],
    [("edit_source", {"path": "boot/hello.c", "find": "Still alive", "replace": "Still alive!"})],
    [("show_source", {"path": "boot/hello.c", "line": 3})],
    [("present", {"title": "Done", "markdown": "The string is edited; rebuild to apply it."})],
]
SCEN_B = [
    [("plan", {"steps": "stop 1\nstop 2\nstop 3\nsummary", "current": 1})],
    [("show_source", {"path": "boot/hello.c", "line": 3, "label": "entry"}),
     ("narrate", {"title": "Tour", "text": "First, the entry point.", "seconds": 1})],
    [("show_source", {"path": "boot/hello.c", "line": 4, "label": "step 2"}),
     ("narrate", {"title": "Tour", "text": "Then it prints to the screen.", "seconds": 1})],
    [("show_source", {"path": "boot/hello.c", "line": 5, "label": "step 3"}),
     ("narrate", {"title": "Tour", "text": "Finally it loops forever.", "seconds": 1})],
    [("present", {"title": "Tour", "markdown": "That is the path of the last functions before the loop."})],
]


def set_harness(page, value, phone=False):
    settings(page, phone)
    page.select_option("#chat_harness", value)
    press(page, "#chat_done", phone)
    page.wait_for_selector("#chat_text", timeout=5000)


def bundle_fetched(page):
    return page.evaluate("() => performance.getEntriesByType('resource').some((e) => e.name.includes('aisdk.min.js'))")


def run_script(page, mock, name, script, timeout=60):
    mock.scripts[name] = script
    ask(page, f"please script:{name}")
    return wait_for(lambda: chat_state(page)["busy"] == "0" and (f"Script {name} done" in (last(page) or {}).get("text", "") or
                                                                 bool(last(page, "error"))), timeout)


def counts(page):
    """The tool-call count and the number of round-cap ("go on") notes in the conversation now."""
    tools = page.evaluate(TOOL_LINES)
    notes = [m["text"] for m in chat_state(page)["msgs"] if m["role"] == "note"]
    goons = len([t for t in notes if "Stopped after" in t and "rounds of tool calls" in t])
    return len(tools), goons, tools


def aisdk_loop(ctx, mock, mcp):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chataisdk loop", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large")
        set_harness(page, "ai-sdk")
        # Lazy: the AI SDK bundle is not fetched just by picking the harness.
        r["loaded before"] = bundle_fetched(page)
        if r["loaded before"]:
            problems.append("the AI SDK bundle was fetched before the harness ran")
        ok = run_script(page, mock, "tour", SCEN_B)
        if not ok:
            problems.append(f"the tour did not end: {last(page)} {last(page, 'error')}")
        r["loaded after"] = bundle_fetched(page)
        if not r["loaded after"]:
            problems.append("the AI SDK bundle was not fetched when the harness ran")
        msgs = chat_state(page)["msgs"]
        lines = page.evaluate(TOOL_LINES)
        r["tool lines"] = [(x["name"], x["status"]) for x in lines]
        names = [x["name"] for x in lines]
        # plan is shown as its own block (role "plan"), not a tool line.
        for want in ("show_source", "narrate", "present"):
            if want not in names:
                problems.append(f"the AI SDK harness did not run {want}: {names}")
        if not any(m["role"] == "plan" for m in msgs):
            problems.append("no plan block in the conversation (the plan tool was not run/shown)")
        if not any(m["role"] == "present" for m in msgs):
            problems.append("no present block in the conversation")
        nt, goons, _ = counts(page)
        r["tool calls"] = nt
        r["go-ons"] = goons
        if goons:
            problems.append(f"the tour needed {goons} go-on prompts (want 0)")
        # Token counts from the mock reached the footer (usage shown, not an estimate).
        usage = page.evaluate("() => (document.getElementById('chat_usage') || {}).innerText || ''")
        r["usage"] = usage
        if "token" not in usage.lower():
            problems.append(f"no token usage shown for the AI SDK harness: {usage!r}")
        page.evaluate("document.getElementById('chat_log').scrollTop = 1e9")
        page.screenshot(path=str(ctx.shots / "chataisdk-1280-light-loop.png"))
        # A follow-up turn: the previous turn's tool calls and results are sent as
        # history (converted to the SDK's message shape) and the model answers.
        ask(page, "and summarise that for me")
        ok2 = wait_for(lambda: chat_state(page)["busy"] == "0" and "You asked: and summarise that for me" in (last(page) or {}).get("text", ""), 25)
        r["follow-up"] = (last(page) or {}).get("text", "")[:40]
        if not ok2:
            problems.append(f"a follow-up turn did not answer under the AI SDK harness: {last(page)}")
    except PlaywrightError as e:
        page.screenshot(path=str(ctx.shots / "chataisdk-1280-light-loop-stopped.png"))
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chataisdk loop", problems, r)


def aisdk_stop(ctx, mock, mcp):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chataisdk stop", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large")
        set_harness(page, "ai-sdk")
        n0 = len(mock.entries())
        ask(page, "slow please")
        if not wait_for(lambda: (last(page) or {}).get("text", ""), 20):
            problems.append("the slow answer never started under the AI SDK harness")
        page.click("#chat_stop")
        stopped = wait_for(lambda: chat_state(page)["busy"] == "0", 15)
        r["stopped"] = stopped
        if not stopped:
            problems.append("Stop did not end the AI SDK answer")
        # The server saw the connection close (Stop aborts the fetch).
        aborted = wait_for(lambda: any(e.get("aborted") for e in mock.entries()[n0:]), 10)
        r["server saw abort"] = aborted
        if not aborted:
            problems.append("the server did not see the AI SDK request aborted")
        # The next question is still accepted and answers (a normal streaming reply).
        ask(page, "are you there")
        ok = wait_for(lambda: chat_state(page)["busy"] == "0" and "You asked: are you there" in (last(page) or {}).get("text", ""), 25)
        if not ok:
            problems.append(f"the next question was not answered after Stop: {last(page)}")
        page.screenshot(path=str(ctx.shots / "chataisdk-1280-light-stop.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chataisdk stop", problems, r)


def aisdk_errors(ctx, mock, mcp):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chataisdk errors", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "bad-key", "mock-large")
        set_harness(page, "ai-sdk")
        # 401: the key. The hint shows inline, the view stays on the conversation.
        ask(page, "hello")
        wait_for(lambda: bool(last(page, "error")) and chat_state(page)["busy"] == "0", 20)
        err = (last(page, "error") or {}).get("text", "")
        r["401"] = err
        if "401" not in err or chat_state(page)["view"] != "log":
            problems.append(f"401 under the AI SDK harness: {err!r}, view {chat_state(page)['view']}")
        # 403: a forbidden request keeps its own words.
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large")
        ask(page, "forbid me please")
        wait_for(lambda: "403" in (last(page, "error") or {}).get("text", ""), 20)
        r["403"] = (last(page, "error") or {}).get("text", "")
        if "403" not in r["403"]:
            problems.append(f"403 under the AI SDK harness: {r['403']!r}")
        # No CORS headers: the browser gives the page no answer it can read.
        use_custom(page, mock.base + "/nocors/v1", "test-key-1", "mock-large")
        ask(page, "hello there")
        wait_for(lambda: bool(last(page, "error")) and chat_state(page)["busy"] == "0", 25)
        err3 = (last(page, "error") or {}).get("text", "")
        r["nocors"] = err3
        if "No answer" not in err3 and "CORS" not in err3:
            problems.append(f"a no-CORS service under the AI SDK harness: {err3!r}")
        if chat_state(page)["view"] != "log":
            problems.append("an error switched the AI SDK harness to Settings")
        # A 404 with a plain-text body and a 500 with no body: the error reads
        # (the service's words, or the status), the same as the built-in harness.
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large")
        ask(page, "gone please")
        wait_for(lambda: "404" in (last(page, "error") or {}).get("text", ""), 20)
        r["404"] = (last(page, "error") or {}).get("text", "")[:60]
        if "404" not in r["404"]:
            problems.append(f"404 plain-text under the AI SDK harness: {r['404']!r}")
        # A 500 with no body: the AI SDK retries a 5xx (its backoff) and then
        # surfaces the failure as an inline error (it may wrap it, so the text is
        # not required to name 500); the view stays on the conversation.
        nerr = len([m for m in chat_state(page)["msgs"] if m["role"] == "error"])
        ask(page, "crash please")
        wait_for(lambda: len([m for m in chat_state(page)["msgs"] if m["role"] == "error"]) > nerr and chat_state(page)["busy"] == "0", 30)
        errs = [m for m in chat_state(page)["msgs"] if m["role"] == "error"]
        r["500"] = (errs[-1]["text"] if errs else "")[:60]
        if len(errs) <= nerr or chat_state(page)["view"] != "log":
            problems.append(f"500 no-body under the AI SDK harness: {r['500']!r}, view {chat_state(page)['view']}")
        page.screenshot(path=str(ctx.shots / "chataisdk-1280-light-errors.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chataisdk errors", problems, r)


def aisdk_retry_cap(ctx, mock, mcp):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chataisdk retry+cap", problems, r)
        open_chat(page)
        # stream_options refused once (the /strict mock): the harness retries
        # without it, as the built-in one does, and the answer still comes.
        use_custom(page, mock.base + "/strict/v1", "test-key-1", "mock-large")
        set_harness(page, "ai-sdk")
        ask(page, "hello there")
        ok = wait_for(lambda: chat_state(page)["busy"] == "0" and "You asked: hello there" in (last(page) or {}).get("text", ""), 25)
        r["strict retry"] = ok
        if not ok:
            problems.append(f"the stream_options retry did not answer: {last(page)} {last(page, 'error')}")
        # The round cap: 16 rounds, a 20-round script -> the loop stops and the
        # note names the cap.
        settings(page)
        page.select_option("#chat_rounds", "16")
        press(page, "#chat_done", False)
        page.wait_for_selector("#chat_text", timeout=5000)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large")
        mock.scripts["cap"] = [[("machine_state", {})] for _ in range(20)]
        ask(page, "please script:cap")
        capped = wait_for(lambda: chat_state(page)["busy"] == "0" and any(
            m["role"] == "note" and "Stopped after 16 rounds" in m["text"] for m in chat_state(page)["msgs"]), 45)
        r["cap note"] = [m["text"][:50] for m in chat_state(page)["msgs"] if m["role"] == "note"][-1:]
        if not capped:
            problems.append(f"the round cap note did not show under the AI SDK harness: {r['cap note']}")
        page.screenshot(path=str(ctx.shots / "chataisdk-1280-light-retrycap.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chataisdk retry+cap", problems, r)


def aisdk_mcp_guard(ctx, mock, mcp):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=True, scheme="dark", errors=errors)
    try:
        if not boot(ctx, page, problems, "390"):
            return report("chataisdk mcp+guard", problems, r)
        open_chat(page, True)
        use_custom(page, mock.base + "/v1", "test-key-secret-1", "mock-large", True)
        set_harness(page, "ai-sdk", True)
        # Add an MCP server and let it connect.
        settings(page, True)
        page.wait_for_selector("#chat_mcp_head", timeout=5000)
        if page.get_attribute("#chat_mcp_head", "aria-expanded") != "true":
            page.tap("#chat_mcp_head")
        page.fill("#chat_mcp_url", mcp.base + "/mcp")
        press(page, "#chat_mcp_add", True)
        ok = wait_for(lambda: page.eval_on_selector_all("#chat_mcp_list .chatmcprow",
            "ls => ls.some((l) => l.dataset.state === 'connected')"), 20)
        r["mcp connected"] = ok
        if not ok:
            problems.append("the MCP server did not connect under the AI SDK harness")
        press(page, "#chat_done", True)
        page.wait_for_selector("#chat_text", timeout=5000)
        # One MCP tool call and one run_js that returns the API key.
        script = [[(EXP + "echo", {"text": "via ai-sdk"})],
                  [("run_js", {"code": "return 'the key is test-key-secret-1 right here';"})]]
        done = run_script(page, mock, "mcpg", script)
        lines = page.evaluate(TOOL_LINES)
        r["lines"] = [(x["name"], x["status"], x["out"][:40]) for x in lines]
        if not done:
            problems.append(f"the MCP+guard script did not end: {last(page)} {last(page, 'error')}")
        echo = [x for x in lines if x["name"] == EXP + "echo"]
        if not echo or echo[0]["status"] != "ok" or "echo: via ai-sdk" not in echo[0]["out"]:
            problems.append(f"the MCP tool was not run through the AI SDK harness: {echo}")
        js = [x for x in lines if x["name"] == "run_js"]
        if not js or "test-key-secret-1" in js[-1]["out"] or "hidden from the model" not in js[-1]["out"]:
            problems.append(f"the API key was not hidden in the AI SDK harness result: {js[-1:]}")
        page.evaluate("document.getElementById('chat_log').scrollTop = 1e9")
        page.screenshot(path=str(ctx.shots / "chataisdk-390-dark-mcp.png"))
    except PlaywrightError as e:
        page.screenshot(path=str(ctx.shots / "chataisdk-390-dark-mcp-stopped.png"))
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chataisdk mcp+guard", problems, r)


def aisdk_compare(ctx, mock, mcp):
    """Replay the two operator-dump scenarios through both harnesses; record the counts for PROGRESS and
    check the AI SDK is at least as good (same tool calls, no extra go-ons)."""
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    table = {}
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chataisdk compare", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large")
        for sname, script in (("A rebuild", SCEN_A), ("B tour", SCEN_B)):
            got = {}
            for harness in ("built-in", "ai-sdk"):
                set_harness(page, harness)
                ok = run_script(page, mock, "cmp", script)
                nt, goons, lines = counts(page)
                got[harness] = {"ok": ok, "tool_calls": nt, "go_ons": goons,
                                "reached": bool(ok and (last(page) or {}).get("text", "").startswith("Script"))}
                if not ok:
                    problems.append(f"{sname} on {harness} did not finish: {last(page)} {last(page, 'error')}")
                press(page, "#chat_clear", False)
                wait_for(lambda: not page.evaluate(TOOL_LINES), 5)
            table[sname] = got
            a, b = got["built-in"], got["ai-sdk"]
            if b["tool_calls"] != a["tool_calls"]:
                problems.append(f"{sname}: AI SDK ran {b['tool_calls']} tool calls, built-in {a['tool_calls']}")
            if b["go_ons"] > a["go_ons"]:
                problems.append(f"{sname}: AI SDK needed more go-ons ({b['go_ons']}) than built-in ({a['go_ons']})")
            if not b["reached"]:
                problems.append(f"{sname}: AI SDK did not reach the final answer")
        r["comparison"] = json.dumps(table)
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chataisdk compare", problems, r)


def suite_chataisdk(ctx):
    mock = MockServer()
    mcp = MockMcp()
    failed = False
    cases = [("chataisdk loop", aisdk_loop), ("chataisdk stop", aisdk_stop), ("chataisdk errors", aisdk_errors),
             ("chataisdk retry+cap", aisdk_retry_cap), ("chataisdk mcp+guard", aisdk_mcp_guard),
             ("chataisdk compare", aisdk_compare)]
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


SUITE = suite_chataisdk
