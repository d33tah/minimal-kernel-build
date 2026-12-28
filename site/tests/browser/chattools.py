"""Browser test suite chattools (test_browser.py --suites): the AI chat's tools (C2).

The operator: the chat has full access to the page: it reads the DOM, clicks and selects things, runs
JavaScript, and presents its answers. The model is the mock server of chat_mock.py playing tool-call
scripts (server.scripts) the way each service sends them; every request it gets is checked as the
services check theirs (a tool call without its result, an empty text block for Anthropic, Gemini's
schema subset) and refused with a 400 otherwise. The checks read the effect of each call from the page
itself (its store through window.MKB, the DOM, the selection, localStorage), the tool results the next
request carried, and the conversation's lines:

- page (1280 light): read_page, machine_state, click, find_symbol (by name and by address),
  read_source (lines and the file list), open_tab, type_text and select into the Source tab's React
  controls, a checkbox, run_js (a value, console output, a throw), highlight with a note, open_source,
  present (Markdown, and HTML in a sandboxed frame that cannot reach the page), a text selection; every
  call and its result is a line of the conversation, in order;
- variants: the same short script as Anthropic (text before the calls, arguments in pieces), Gemini
  (whole calls without an index, finish_reason stop), a service numbering every call 0, and a
  non-streamed JSON answer send it;
- errors: an unknown tool, arguments that are not JSON, no such element, a bad selector; a service or
  model without tool calling (Ollama's 400, OpenRouter's 404) says so; tools turned off (no tools in
  the request, no tool messages, a model calling tools anyway); Stop while a tool runs; the round
  limit (64 by default, 16 chosen; Settings' "no limit", kept in localStorage, runs a 20-round script to its end
  and Stop ends an endless one); the conversation still valid for the service after each; Clear
  removes the marks;
- edges: the DOM tools' other paths (a disabled button, contenteditable, readonly, Enter sending a
  form, text selections, html and outline cut), run_js's values (elements, errors, bigints, Maps,
  cycles, a throw of a number), and the page tools without a debugger, symbols or a source list, or
  with a source file that never comes;
- phone (390 dark): the tool lines and presented blocks inside the panel;
- network: the page's reasons for no answer (chatnet.js): a server without CORS headers on this
  computer, nothing listening, and a page on a public host name calling 127.0.0.1 (Chromium's Local
  Network Access blocks it: --ip-address-space-overrides makes the test server public); the other
  cases (permission granted or denied, mixed content, a public service) through chatnet.js itself.
"""

import json
import time

from playwright.sync_api import Error as PlaywrightError

from tests.browser.common import report, wait_for
from tests.browser.chat import new_page, boot, open_chat, use_custom, ask, last, chat_state, layout_check, settings, press
from tests.browser.chat_mock import MockServer

TOOL_NAMES = ["read_page", "click", "type_text", "select", "run_js", "highlight", "present", "machine_state", "list_kernels",
              "select_kernel", "boot", "step", "pause", "resume", "find_symbol", "read_source", "grep_source", "list_edits",
              "edit_source", "revert_edit", "build_status", "rebuild_and_boot", "wait_for", "open_tab", "open_source",
              "run_to", "back_to", "breakpoints", "hot_patch", "snapshots", "read_memory", "memory_map", "build_log", "callers",
              "callees", "calls", "call_path", "select_call", "narrate", "present_path", "walkthrough", "page_map", "show_source",
              "show_memory", "show_call", "show_register", "show_row", "show_event", "plan"]
FRAME_HTML = ("<table id=t><tr><td>cell 42</td></tr></table><div style='height:220px'></div><script>document.body.dataset.ran = '1';"
              "try { parent.document.title = 'hacked'; } catch (e) { document.body.dataset.blocked = e.name; }</script>")
PAGE_SCRIPT = [
    [("read_page", {"selector": "#tab_debugger"}), ("machine_state", {})],
    [("click", {"selector": "#tab_debugger"}), ("find_symbol", {"name": "hello_main"}), ("find_symbol", {"address": "0x100015"}),
     ("read_source", {"path": "boot/hello.c", "from": 1, "to": 6}), ("read_source", {"find": "hello"})],
    [("open_tab", {"tab": "source"}), ("type_text", {"selector": "#cov_filter", "text": "hello"}),
     ("select", {"selector": "#cov_sort", "value": "notrun"})],
    [("open_tab", {"tab": "settings"}), ("select", {"selector": "#compact_tabs", "checked": True}),
     ("run_js", {"code": "console.log('hi', 6 * 7); window.__chatRan = (window.__chatRan || 0) + 1; return { title: document.title, n: 42 };"}),
     ("run_js", {"code": "throw new RangeError('on purpose');"})],
    [("open_tab", {"tab": "machine"}), ("highlight", {"selector": "#runbadge_toggle", "note": "the run badge"}),
     ("open_source", {"path": "boot/hello.c", "line": 3})],
    [("present", {"title": "Registers", "markdown": "**EAX** is `0x1`\n\n- one\n- two"}),
     ("present", {"title": "A table", "html": FRAME_HTML}), ("select", {"selector": "#screen_container", "text": "Still alive"})],
]
# The page's tab, each time it changes (MKB.state's "tab").
WATCH_TABS = "() => { window.__tabs = []; MKB.state.subscribe(() => window.__tabs.push(MKB.tab), ['tab']); }"
TOOL_LINES = """() => [...document.querySelectorAll('#chat_log li[data-role=tool]')].map((e) => ({ name: e.dataset.tool,
  status: e.dataset.status, head: e.querySelector('.chattoolhead').innerText, out: e.querySelector('.chattoolout').innerText }))"""


def posts(mock, n0=0):
    return [e for e in mock.entries()[n0:] if e["method"] == "POST"]


def this_question(body):
    """The messages of a request from its last question on."""
    msgs = body.get("messages") or []
    k = max([i for i, m in enumerate(msgs) if m.get("role") == "user"] or [0])
    return msgs[k:]


def args_of(text):
    try:
        return json.loads(text or "{}")
    except ValueError:
        return text


def results(body):
    """The calls of the request's last question in order: (tool, arguments, the result it carried back)."""
    msgs = this_question(body)
    calls = [c for m in msgs for c in m.get("tool_calls") or []]
    got = {m["tool_call_id"]: m["content"] for m in msgs if m.get("role") == "tool"}
    return [(c["function"]["name"], args_of(c["function"]["arguments"]), got.get(c["id"])) for c in calls]


def run_script(page, mock, name, script, base, question=None, phone=False, timeout=60):
    """Plays script as the question "script:NAME"; the POSTs it made and whether it ended."""
    mock.scripts[name] = script
    n0 = len(mock.entries())
    ask(page, question or f"Please script:{name}", phone)
    ok = wait_for(lambda: chat_state(page)["busy"] == "0" and (f"Script {name} done" in (last(page) or {}).get("text", "") or
                                                                  bool(last(page, "error")) or bool(last(page, "note"))), timeout)
    return posts(mock, n0), ok


def check_requests(reqs, tag, problems, rounds):
    for k, q in enumerate(reqs):
        if q.get("refused"):
            problems.append(f"{tag}: request {k} refused by the mock service: {q['refused']}")
        names = [t["function"]["name"] for t in (q["body"] or {}).get("tools") or []]
        if names != TOOL_NAMES:
            problems.append(f"{tag}: request {k} offered the tools {names}")
    if len(reqs) != rounds + 1:
        problems.append(f"{tag}: {len(reqs)} requests for {rounds} rounds (want {rounds + 1})")


def tools_page(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chattools page", problems, r)
        page.evaluate(WATCH_TABS)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        title = page.title()
        reqs, ended = run_script(page, mock, "page", PAGE_SCRIPT, mock.base + "/v1")
        a = last(page)
        r["end"] = (a or {}).get("text", "")[-60:]
        if not ended or "Script page done after 6 rounds." not in r["end"]:
            problems.append(f"the script did not end: {r['end']!r} {last(page, 'error')} {last(page, 'note')}")
        check_requests(reqs, "page", problems, 6)
        res = results(reqs[-1]["body"]) if reqs else []
        want = [t for rnd in PAGE_SCRIPT for t, _ in rnd]
        if [x[0] for x in res] != want:
            problems.append(f"the calls the last request carried: {[x[0] for x in res]}")
        if any(x[2] is None or x[2] == "" for x in res):
            problems.append(f"calls without a result in the last request: {[x[0] for x in res if not x[2]]}")
        out = {i: x[2] or "" for i, x in enumerate(res)}
        mk = page.evaluate("""() => { const r = MKB.stepper.regs(), f = MKB.srcFile('boot/hello.c');
          return { eip: '0x' + r.eip.toString(16), tabs: window.__tabs, q: MKB.COV.q, sort: MKB.COV.sort,
            compact: document.body.classList.contains('compact-tabs'), stored: localStorage.getItem('mkb-compact-tabs'),
            ran: window.__chatRan, filter: document.getElementById('cov_filter').value, lines: f.lines ? f.lines.slice(0, 6) : null,
            hello: MKB.symbols.symbols.find((s) => s.name === 'hello_main'), sel: getSelection().toString(),
            marked: [...document.querySelectorAll('[data-chat-mark]')].map((e) => e.id),
            note: [...document.querySelectorAll('.chatmarknote')].map((e) => e.textContent),
            src: MKB.srcPanel && [MKB.srcPanel.path, MKB.srcPanel.line], srcShown: !document.getElementById('src_panel').hidden,
            title: document.title }; }""")
        r["page"] = {k: mk[k] for k in ("eip", "tabs", "q", "sort", "compact", "ran", "sel", "marked", "src")}
        # read_page and machine_state against the page and the machine.
        if page.inner_text("#tab_debugger").strip() not in out.get(0, ""):
            problems.append(f"read_page of #tab_debugger: {out.get(0)!r}")
        try:
            ms = json.loads(out.get(1, "{}"))
        except ValueError:
            ms = {}
        if (ms.get("kernel") != "hello" or (ms.get("registers") or {}).get("eip") != mk["eip"] or "Still alive" not in ms.get("screen", "")
                or not isinstance(ms.get("instructions"), int)):
            problems.append(f"machine_state: {out.get(1, '')[:300]} (eip now {mk['eip']})")
        # click, open_tab: the tab changes, in the script's order.
        if mk["tabs"] != ["debugger", "source", "settings", "machine"]:
            problems.append(f"the tabs shown: {mk['tabs']}")
        hm = mk["hello"] or {}
        if not hm or f"0x{hm['paddr']:x}" not in out.get(3, "") or '"matches":1' not in out.get(3, ""):
            problems.append(f"find_symbol hello_main: {out.get(3)!r} (want 0x{hm.get('paddr', 0):x})")
        if '"name":"hello_main"' not in out.get(4, "") or '"offset":"0x5"' not in out.get(4, "") or "hello.c:" not in out.get(4, ""):
            problems.append(f"find_symbol at 0x100015: {out.get(4)!r}")
        if not mk["lines"] or any(t not in out.get(5, "") for t in mk["lines"] if t.strip()) or "lines 1-6 of" not in out.get(5, ""):
            problems.append(f"read_source: {out.get(5, '')[:300]!r} vs {mk['lines']}")
        if "boot/hello.c" not in out.get(6, ""):
            problems.append(f"read_source's list: {out.get(6)!r}")
        # type_text and select reach the React controls' handlers (COV is what they change).
        if mk["q"] != "hello" or mk["filter"] != "hello" or mk["sort"] != "notrun":
            problems.append(f"type_text / select in the Source tab: q {mk['q']!r} field {mk['filter']!r} sort {mk['sort']!r}")
        if not mk["compact"] or mk["stored"] != "1" or "checked" not in out.get(11, ""):
            problems.append(f"the compact tabs checkbox: class {mk['compact']}, stored {mk['stored']!r}, {out.get(11)!r}")
        if mk["ran"] != 1 or "console:\nlog: hi 42" not in out.get(12, "") or '"n": 42' not in out.get(12, ""):
            problems.append(f"run_js: ran {mk['ran']}, {out.get(12)!r}")
        if not out.get(13, "").startswith("threw RangeError: on purpose"):
            problems.append(f"run_js that throws: {out.get(13)!r}")
        if mk["marked"] != ["runbadge_toggle"] or mk["note"] != ["the run badge"]:
            problems.append(f"highlight: marked {mk['marked']}, note {mk['note']}")
        if mk["src"] != ["boot/hello.c", 3] or not mk["srcShown"]:
            problems.append(f"open_source: {mk['src']} shown {mk['srcShown']}")
        if mk["sel"] != "Still alive" or "Still alive" not in out.get(19, ""):
            problems.append(f"select text: the selection is {mk['sel']!r}, {out.get(19)!r}")
        # present: the blocks, the frame sandboxed and sized to its content, the page untouched.
        pres = page.eval_on_selector_all("#chat_log li[data-role=present]", "ls => ls.map((l) => l.innerHTML)")
        frame = page.eval_on_selector("#chat_log iframe.chatframe", "f => [f.getAttribute('sandbox'), f.getBoundingClientRect().height]")
        r["present"] = [len(pres), frame]
        if (len(pres) != 2 or "<h4>Registers</h4>" not in pres[0] or "<strong>EAX</strong>" not in pres[0] or "<li>two</li>" not in pres[0]
                or "<h4>A table</h4>" not in pres[1]):
            problems.append(f"present blocks: {pres}")
        fl = page.frame_locator("#chat_log iframe.chatframe")
        cell = fl.locator("#t").inner_text(timeout=5000)
        body = fl.locator("body")
        wait_for(lambda: frame[1] != page.eval_on_selector("#chat_log iframe.chatframe", "f => f.getBoundingClientRect().height"), 3)
        h = page.eval_on_selector("#chat_log iframe.chatframe", "f => f.getBoundingClientRect().height")
        r["frame"] = [cell, body.get_attribute("data-ran"), body.get_attribute("data-blocked"), h]
        if (frame[0] != "allow-scripts" or cell != "cell 42" or body.get_attribute("data-ran") != "1" or
                body.get_attribute("data-blocked") != "SecurityError" or mk["title"] != title or not 240 < h < 600):
            problems.append(f"the HTML block: sandbox {frame[0]!r}, {r['frame']}, page title {mk['title']!r}")
        # Every call is a line of the conversation, in order, with its arguments and result.
        lines = page.evaluate(TOOL_LINES)
        r["lines"] = len(lines)
        if [x["name"] for x in lines] != want:
            problems.append(f"the tool lines: {[x['name'] for x in lines]}")
        for x, (name, args, res_text) in zip(lines, res):
            if (x["status"] != "ok" or not x["head"].startswith("Tool: " + name) or json.dumps(args, separators=(",", ":"))[:40] not in x["head"]
                    or x["out"].strip()[:60] != (res_text or "").strip()[:60]):
                problems.append(f"the line of {name}: {x}")
                break
        st = chat_state(page)
        layout_check(st, "1280 tools", False, problems)
        page.evaluate("document.getElementById('chat_log').scrollTop = 0")
        page.screenshot(path=str(ctx.shots / "chattools-1280-light-calls.png"))
        page.evaluate("document.getElementById('chat_log').scrollTop = 1e9")
        time.sleep(0.5)  # the frame paints after the scroll
        page.screenshot(path=str(ctx.shots / "chattools-1280-light-present.png"))
        # Clear takes the marks away too.
        press(page, "#chat_clear", False)
        if page.evaluate("document.querySelectorAll('[data-chat-mark], .chatmarknote').length"):
            problems.append("Clear left the highlight in the page")
    except PlaywrightError as e:
        page.screenshot(path=str(ctx.shots / "chattools-1280-light-page-stopped.png"))
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chattools page", problems, r)


VARIANT_SCRIPT = [[("click", {"selector": "#tab_memory"}), ("read_page", {"selector": "#panel_memory", "what": "outline",
                                                                         "max_chars": 2000})],
                  [("open_tab", {"tab": "machine"})]]


def tools_variants(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chattools variants", problems, r)
        page.evaluate(WATCH_TABS)
        open_chat(page)
        for variant in ("anthropic", "gemini", "zeroidx", "json"):
            use_custom(page, f"{mock.base}/{variant}/v1", "test-key-1", "mock-tools")
            page.evaluate("window.__tabs.length = 0")
            n_lines = len(page.evaluate(TOOL_LINES))
            reqs, ended = run_script(page, mock, "v" + variant, VARIANT_SCRIPT, None)
            lines = page.evaluate(TOOL_LINES)[n_lines:]
            tabs = page.evaluate("window.__tabs")
            r[variant] = [len(reqs), [x["name"] + ":" + x["status"] for x in lines], tabs]
            if not ended or f"Script v{variant} done after 2 rounds." not in (last(page) or {}).get("text", ""):
                problems.append(f"{variant}: did not end: {last(page)} {last(page, 'error')}")
            check_requests(reqs, variant, problems, 2)
            if [x["name"] + ":" + x["status"] for x in lines] != ["click:ok", "read_page:ok", "open_tab:ok"]:
                problems.append(f"{variant}: the tool lines {lines}")
            if tabs != ["memory", "machine"]:
                problems.append(f"{variant}: the tabs shown {tabs}")
            res = results(reqs[-1]["body"]) if reqs else []
            if len(res) != 3 or "panel_memory" not in (res[1][2] or "") or "showing the machine tab" not in (res[2][2] or ""):
                problems.append(f"{variant}: the results sent back: {res}")
            asst = [m for m in this_question(reqs[-1]["body"] if reqs else {}) if m.get("role") == "assistant"]
            ids = [cl["id"] for m in asst for cl in m.get("tool_calls") or []]
            if ids != [f"{variant}_0_0", f"{variant}_0_1", f"{variant}_1_0"]:
                problems.append(f"{variant}: the call ids sent back {ids}")
            said = [m.get("content") for m in asst]
            if variant == "anthropic" and said[-2:] != ["Let me look at the page.", "Let me look at the page."]:
                problems.append(f"anthropic: the text before the calls is not sent back with them: {said}")
            if variant != "anthropic" and any("content" in m for m in asst):
                problems.append(f"{variant}: an assistant message without text has a content field: {asst}")
        page.screenshot(path=str(ctx.shots / "chattools-1280-light-variants.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chattools variants", problems, r)


BAD_SCRIPT = [[("no_such_tool", {}), ("click", "{not json"), ("click", {"selector": "#nothing_here"}), ("click", {"selector": "[[["}),
               ("type_text", {"selector": "#tab_machine", "text": "x"}), ("select", {"selector": "#kernel", "value": "nope"}),
               ("present", {"title": "empty"}), ("find_symbol", {"address": "zz"}), ("open_tab", {"tab": "nope"}),
               ("read_source", {"path": "no/such.c"}), ("read_page", {"selector": "#chat_text", "what": "outline"})]]
BAD_WANT = ["error: no tool no_such_tool", "error: the arguments are not a JSON object", "error: no element matches #nothing_here",
            "error: not a CSS selector the browser takes: [[[", "error: not an input, textarea or contenteditable element",
            'error: no option "nope" in select#kernel', "error: present needs markdown or html", "error: not an address: zz",
            "error: no tab nope", "error: no/such.c", "textarea#chat_text"]
WAIT_SCRIPT = [[("run_js", {"code": "await new Promise((r) => setTimeout(r, 4000)); window.__late = 1; return 'late';"}),
                ("click", {"selector": "#tab_memory"})]]


def msg_roles(req):
    return [m["role"] for m in (req.get("body") or {}).get("messages") or []]


SETTINGS_ROUNDS_JS = """async () => (await import(new URL('chatpresets.js', document.baseURI).href)).loadSettings(localStorage).rounds"""


def unlimited(page, mock, v1, problems, r):
    """Settings' "no limit" rounds: kept in localStorage, a 20-round script runs to its end, Stop ends an endless one."""
    settings(page)
    r["rounds"] = [page.input_value("#chat_rounds"), page.eval_on_selector_all("#chat_rounds option", "os => os.map((o) => o.value)")]
    page.select_option("#chat_rounds", "0")
    stored = json.loads(chat_state(page)["stored"]).get("rounds")
    note = chat_state(page)["note"]
    press(page, "#chat_done", False)
    page.wait_for_selector("#chat_text", timeout=5000)
    if r["rounds"] != ["16", ["16", "32", "64", "128", "0"]] or stored != 0 or "Stop ends it at any time" not in note:
        problems.append(f"the rounds setting: {r['rounds']}, stored {stored!r}, note {note!r}")
    if page.evaluate(SETTINGS_ROUNDS_JS) != 0:
        problems.append("rounds 0 is not read back from localStorage")
    notes = len([m for m in chat_state(page)["msgs"] if m["role"] == "note"])
    reqs, ended = run_script(page, mock, "long", [[("read_page", {"selector": "#tab_machine"})]] * 20, v1, timeout=120)
    r["long"] = [len(reqs), ended, (last(page) or {}).get("text", "")]
    if (len(reqs) != 21 or "Script long done after 20 rounds" not in r["long"][2] or
            len([m for m in chat_state(page)["msgs"] if m["role"] == "note"]) != notes):
        problems.append(f"no limit: a 20-round script: {r['long']}")
    check_requests(reqs, "long", problems, 20)
    # An endless one: Stop ends it whenever it is pressed, and no request follows.
    mock.scripts["endless"] = [[("run_js", {"code": "await new Promise((r) => setTimeout(r, 30)); return 1;"})]] * 400
    n0 = len(mock.entries())
    ask(page, "script:endless")
    wait_for(lambda: len(posts(mock, n0)) >= 25, 60)
    press(page, "#chat_stop", False)
    stopped = wait_for(lambda: chat_state(page)["busy"] == "0", 3)
    n1 = len(posts(mock, n0))
    time.sleep(2)
    r["endless"] = [stopped, n1, len(posts(mock, n0)), (last(page, "note") or {}).get("text", "")]
    if not stopped or n1 < 25 or len(posts(mock, n0)) != n1:
        problems.append(f"no limit: Stop in an endless script: {r['endless']}")
    settings(page)
    page.select_option("#chat_rounds", "16")
    press(page, "#chat_done", False)
    page.wait_for_selector("#chat_text", timeout=5000)


def tools_errors(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    v1 = mock.base + "/v1"
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chattools errors", problems, r)
        open_chat(page)
        use_custom(page, v1, "test-key-1", "mock-tools")
        # Calls that fail: each says why, and the model gets that as its result.
        reqs, ended = run_script(page, mock, "bad", BAD_SCRIPT, v1)
        lines = page.evaluate(TOOL_LINES)
        res = results(reqs[-1]["body"]) if reqs else []
        r["bad"] = [x["status"] for x in lines]
        check_requests(reqs, "bad", problems, 1)
        for x, (name, _, text), want in zip(lines, res, BAD_WANT):
            if want not in (text or "") or want[:30] not in x["out"] or (x["status"] == "ok") != want.startswith("textarea"):
                problems.append(f"{name}: the result {text!r} line {x} (want {want!r})")
        if len(res) != len(BAD_WANT):
            problems.append(f"bad: {len(res)} results")
        page.screenshot(path=str(ctx.shots / "chattools-1280-light-errors.png"))
        # A service or model without tool calling says so.
        for path, said in (("/notools/v1", "does not support tools"), ("/notools404/v1", "No endpoints found that support tool use")):
            use_custom(page, mock.base + path, "test-key-1", "tiny")
            n = len([m for m in chat_state(page)["msgs"] if m["role"] == "error"])
            ask(page, "what is on the screen?")
            wait_for(lambda: len([m for m in chat_state(page)["msgs"] if m["role"] == "error"]) > n, 10)
            e = (last(page, "error") or {}).get("text", "")
            r[path] = e[:100]
            if ("does not take tool calls" not in e or "Let the model use this page" not in e or said not in e
                    or "tiny" not in e):
                problems.append(f"{path}: the error {e!r}")
        # Tools off: the request has none and no tool messages, the answer comes; a model calling tools anyway is told off.
        settings(page)
        page.click("#chat_tools")
        r["off note"] = chat_state(page)["note"]
        stored = json.loads(chat_state(page)["stored"])
        if stored.get("tools") is not False or "only answers in words" not in r["off note"]:
            problems.append(f"turning the tools off: stored {stored.get('tools')}, note {r['off note']!r}")
        press(page, "#chat_done", False)
        n0 = len(mock.entries())
        ask(page, "and without tools?")
        wait_for(lambda: chat_state(page)["busy"] == "0" and "You asked: and without tools?" in (last(page) or {}).get("text", ""), 15)
        q = posts(mock, n0)
        if not q or "tools" in q[0]["body"] or "tool" in msg_roles(q[0]) or "You asked" not in (last(page) or {}).get("text", ""):
            problems.append(f"tools off: {q[:1]} {last(page)}")
        mock.scripts["off"] = [[("click", {"selector": "#tab_memory"})]]
        # Calls alone, and (Anthropic's way) text before them: the text stays, the calls are not kept.
        for base in (v1, mock.base + "/anthropic/v1"):
            use_custom(page, base, "test-key-1", "mock-tools")
            n = len(chat_state(page)["msgs"])
            ask(page, "script:off")
            wait_for(lambda: chat_state(page)["busy"] == "0" and len(chat_state(page)["msgs"]) > n + 1, 10)
            new = [m["role"] + ":" + m["text"][:30] for m in chat_state(page)["msgs"][n:]]
            r["off " + base] = new
            want = ["user:script:off"] + (["assistant:Let me look at the page."] if "anthropic" in base else []) + [
                "note:The model asked to use the pag"]
            if new != want or page.evaluate("MKB.tab") != "machine":
                problems.append(f"a model calling tools while they are off ({base}): {new}, tab {page.evaluate('MKB.tab')}")
        settings(page)
        page.click("#chat_tools")
        use_custom(page, v1, "test-key-1", "mock-tools")
        # Stop while a tool runs: the call is marked, the next one not run, no request after; the next question still goes.
        mock.scripts["wait"] = WAIT_SCRIPT
        n0 = len(mock.entries())
        ask(page, "script:wait")
        wait_for(lambda: any(x["status"] == "running" for x in page.evaluate(TOOL_LINES)), 10)
        press(page, "#chat_stop", False)
        stopped = wait_for(lambda: chat_state(page)["busy"] == "0", 3)
        lines = page.evaluate(TOOL_LINES)[-2:]
        r["stop"] = [stopped, [x["status"] + ": " + x["out"][:40] for x in lines], (last(page, "note") or {}).get("text")]
        if (not stopped or [x["status"] for x in lines] != ["error", "error"] or "stopped by the user before it ended" not in lines[0]["out"]
                or "not run: stopped by the user" not in lines[1]["out"] or
                (last(page, "note") or {}).get("text") != "Stopped while the model used the page."):
            problems.append(f"Stop during a tool: {r['stop']}")
        time.sleep(4.5)
        if len(posts(mock, n0)) != 1 or page.evaluate("MKB.tab") != "machine":
            problems.append(f"after Stop: {len(posts(mock, n0))} requests, tab {page.evaluate('MKB.tab')}")
        n0 = len(mock.entries())
        ask(page, "after the stop")
        wait_for(lambda: chat_state(page)["busy"] == "0" and "You asked: after the stop" in (last(page) or {}).get("text", ""), 15)
        q = posts(mock, n0)
        if not q or q[0].get("refused") or "You asked: after the stop" not in (last(page) or {}).get("text", ""):
            problems.append(f"the question after Stop: {q[:1]} {last(page, 'error')}")
        # The round limit (64 by default, 16 chosen here): then the chat stops asking, the note names the calls not run;
        # the conversation stays valid.
        settings(page)
        r["default rounds"] = page.input_value("#chat_rounds")
        page.select_option("#chat_rounds", "16")
        press(page, "#chat_done", False)
        page.wait_for_selector("#chat_text", timeout=5000)
        reqs, ended = run_script(page, mock, "loop", [[("read_page", {"selector": "#tab_machine"})]] * 20, v1, timeout=90)
        note = (last(page, "note") or {}).get("text", "")
        tail = page.evaluate(TOOL_LINES)[-1]
        r["loop"] = [len(reqs), note, tail["out"]]
        if r["default rounds"] != "64":
            problems.append(f"the default rounds: {r['default rounds']}")
        if len(reqs) != 16 or "Stopped after 16 rounds of tool calls (not run: read_page)" not in note or \
                "not run: the chat stops after 16" not in tail["out"]:
            problems.append(f"the round limit: {r['loop']}")
        n0 = len(mock.entries())
        ask(page, "after the limit")
        wait_for(lambda: chat_state(page)["busy"] == "0" and "after the limit" in (last(page) or {}).get("text", ""), 15)
        if not posts(mock, n0) or posts(mock, n0)[0].get("refused"):
            problems.append(f"the question after the limit: {last(page, 'error')}")
        unlimited(page, mock, v1, problems, r)
    except PlaywrightError as e:
        page.screenshot(path=str(ctx.shots / "chattools-1280-light-errors-stopped.png"))
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chattools errors", problems, r)


MAKE_JS = ("document.body.insertAdjacentHTML('beforeend', '<div id=chatx><button id=chatx_dis disabled>x</button>"
           "<form id=chatx_form><input id=chatx_in name=q><input id=chatx_ro readonly></form><div id=chatx_ce contenteditable=true>old"
           "</div><p id=chatx_p>alpha <b>beta</b> gamma</p></div>'); document.getElementById('chatx_form').addEventListener('submit', "
           "(e) => { e.preventDefault(); window.__submitted = (window.__submitted || 0) + 1; }); return 'made';")
VALUES_JS = ("const o = { big: 10n, f: function named() {}, el: document.getElementById('chatx_p'), m: new Map([[1, 2]]), s: new Set([3]), "
             "t: new Uint8Array([1, 2]) }; o.self = o; return o;")
EDGE_SCRIPT = [[("run_js", {"code": MAKE_JS})],
               [("click", {"selector": "#chatx_dis"}), ("type_text", {"selector": "#chatx_ce", "text": "new", "append": True}),
                ("type_text", {"selector": "#chatx_ro", "text": "x"}), ("type_text", {"selector": "#chatx_in", "text": "q1", "enter": True}),
                ("select", {"selector": "#chatx_p", "text": "zzz"}), ("select", {"selector": "#chatx_p", "text": "a beta g"}),
                ("select", {"selector": "#chatx_p"}), ("highlight", {"selector": "#nope"}), ("highlight", {}),
                ("read_page", {"selector": "#chatx_p", "what": "html"}), ("read_page", {"selector": "#nope"}),
                ("read_page", {"what": "outline", "max_chars": 300}), ("read_page", {}), ("click", "[1, 2]"),
                ("run_js", {"code": "return;"}), ("run_js", {"code": "return document.getElementById('chatx_p');"}),
                ("run_js", {"code": "return new TypeError('as a value');"}), ("run_js", {"code": VALUES_JS}),
                ("run_js", {"code": "return { toJSON() { throw new Error('no'); } };"}), ("run_js", {"code": "throw 5;"}),
                ("find_symbol", {"address": "0x0"}),
                ("open_source", {"path": "boot/hello.c"})]]
EDGE_WANT = ["error: the element is disabled: button#chatx_dis", 'typed into div#chatx_ce "oldnew": now "oldnew"',
             "error: the element does not take text: input#chatx_ro", 'typed into input#chatx_in "q1": now "q1"',
             'error: the element\'s text has no "zzz"', 'selected the text "a beta g" in p#chatx_p', 'selected the text "alpha beta gamma"',
             "error: no element matches #nope", "the marks are cleared", '<p id="chatx_p">alpha <b>beta</b> gamma</p>',
             "error: no element matches #nope", "... (cut: ", "Running hello", "error: the arguments are not a JSON object (not an object)",
             "returned undefined", 'returned p#chatx_p "alpha beta gamma"\n<p id="chatx_p">', "returned TypeError: as a value",
             '"big": "10n"', "returned [object Object]", "threw 5", "no symbol with a size contains 0x0", "opened boot/hello.c in the Source panel"]
# What the store gives when there is no debugger, many symbols, or no source list (set through MKB on a page of its own).
STUBS_JS = """() => { MKB.state.set('stepper', null); MKB.state.set('symbols', { symbols: ['fa', 'fb', 'fc', 'fd', 'fe', 'ff', 'fg'].map((name, i) =>
  ({ name, paddr: 0x200000 + i * 16, size: 16, type: 't' })), sections: [] }); MKB.srcFresh(null, 'no source in this test'); }"""
STUB_SCRIPT = [[("machine_state", {"screen": False}), ("find_symbol", {"name": "f"}), ("read_source", {})],
               [("run_js", {"code": "MKB.state.set('symbols', null); return 1;"}), ("find_symbol", {"name": "f"})]]


def tools_edges(ctx, mock):
    """The DOM tools' other paths, run_js's values, and the page tools without a debugger, symbols or source."""
    problems, r, errors = [], {}, []
    v1 = mock.base + "/v1"
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chattools edges", problems, r)
        open_chat(page)
        use_custom(page, v1, "test-key-1", "mock-tools")
        reqs, ended = run_script(page, mock, "edge", EDGE_SCRIPT, v1)
        check_requests(reqs, "edge", problems, 2)
        res = results(reqs[-1]["body"]) if reqs else []
        r["edge"] = len(res)
        for (name, _, text), want in zip(res[1:], EDGE_WANT):
            if want not in (text or ""):
                problems.append(f"{name}: {text!r} lacks {want!r}")
        if len(res) != len(EDGE_WANT) + 1:
            problems.append(f"edge: {len(res)} results")
        got = page.evaluate("""() => [document.getElementById('chatx_ce').textContent, window.__submitted,
          document.getElementById('chatx_in').value, getSelection().toString()]""")
        r["dom"] = got
        if got != ["oldnew", 1, "q1", "alpha beta gamma"]:
            problems.append(f"the DOM after the edge calls: {got}")
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chattools edges", problems, r)
        open_chat(page)
        use_custom(page, v1, "test-key-1", "mock-tools")
        # A source file that never comes (a hot patch's entry that stays loading): read_source gives up after 10 s.
        page.evaluate("MKB.SRC_OVER.set('boot/hello.c', { state: 'loading' })")
        t0 = time.monotonic()
        reqs, ended = run_script(page, mock, "hang", [[("read_source", {"path": "boot/hello.c"})]], v1)
        page.evaluate("MKB.SRC_OVER.delete('boot/hello.c')")
        res = results(reqs[-1]["body"]) if reqs else []
        r["hang"] = [ended, len(reqs), round(time.monotonic() - t0, 1)]
        if not 9 < r["hang"][2] < 30:
            problems.append(f"read_source of a file that does not come gave up after {r['hang'][2]} s (want 10)")
        if not res or "boot/hello.c is still loading: try again" not in (res[0][2] or ""):
            problems.append(f"a source file that does not come: {res}")
        page.evaluate(STUBS_JS)
        reqs, ended = run_script(page, mock, "stub", STUB_SCRIPT, v1)
        res = results(reqs[-1]["body"]) if reqs else []
        out = [x[2] or "" for x in res]
        r["stub"] = [o[:80] for o in out]
        try:
            ms = json.loads(out[0])
        except (ValueError, IndexError):
            ms = {}
        if not ms.get("debugger", "").startswith("off: ") or "registers" in ms or "screen" in ms:
            problems.append(f"machine_state without a debugger: {out[:1]}")
        if len(out) != 5 or '"matches":7' not in out[1] or out[1].count('"source"') != 5:
            problems.append(f"find_symbol of 7 symbols (the first five with their line): {out[1:2]}")
        if len(out) != 5 or "no source list for this kernel: no source in this test" not in out[2]:
            problems.append(f"read_source without a source list: {out[2:3]}")
        if len(out) != 5 or "this kernel has no symbols loaded" not in out[4]:
            problems.append(f"find_symbol without symbols: {out[4:]}")
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chattools edges", problems, r)


PHONE_SCRIPT = [[("read_page", {"selector": "#panel_machine", "what": "outline", "max_chars": 1500}),
                 ("highlight", {"selector": "#screen_container", "note": "the machine's screen"})],
                [("present", {"title": "What the screen says", "markdown": "The kernel printed **Hello, World!** and then *Still alive*."}),
                 ("present", {"html": "<svg width=200 height=60><rect width=200 height=60 fill=teal /></svg><p>a drawing</p>"})]]


def tools_phone(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=True, scheme="dark", errors=errors)
    try:
        if not boot(ctx, page, problems, "390"):
            return report("chattools phone", problems, r)
        open_chat(page, True)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools", True)
        reqs, ended = run_script(page, mock, "phone", PHONE_SCRIPT, None, phone=True)
        check_requests(reqs, "phone", problems, 2)
        st = chat_state(page)
        layout_check(st, "390 tools", True, problems)
        wide = page.evaluate("""() => [...document.querySelectorAll('#chat_log > li')].filter((l) => {
          const r = l.getBoundingClientRect(), p = document.getElementById('chat_log').getBoundingClientRect();
          return r.left < p.left - 0.5 || r.right > p.right + 0.5; }).map((l) => l.className)""")
        if wide:
            problems.append(f"390: lines wider than the conversation: {wide}")
        if page.evaluate("document.querySelectorAll('[data-chat-mark]').length") != 1:
            problems.append("390: the screen is not marked")
        page.evaluate("document.getElementById('chat_log').scrollTop = 0")
        page.screenshot(path=str(ctx.shots / "chattools-390-dark-calls.png"))
        page.evaluate("document.getElementById('chat_log').scrollTop = 1e9")
        time.sleep(0.5)
        page.screenshot(path=str(ctx.shots / "chattools-390-dark-present.png"))
        page.keyboard.press("Escape")
        time.sleep(0.3)
        page.screenshot(path=str(ctx.shots / "chattools-390-dark-marked.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chattools phone", problems, r)


# chatnet.js's reasons, called in the page with stand-ins for the fetch, the page's location and the permission.
NET_JS = """async () => { const m = await import(new URL('chatnet.js', document.baseURI).href);
  const svc = (url, hint) => ({ url, preset: { name: 'X', hint } });
  const up = async () => ({}), down = async () => { throw new TypeError('Failed to fetch'); };
  const perm = (state) => ({ query: async () => ({ state }) }), none = { query: async () => { throw new TypeError('no'); } };
  const pub = { hostname: 'd33.pl', origin: 'https://d33.pl', protocol: 'https:' };
  const why = (u, f, where, permissions, hint) => m.whyNoAnswer(svc(u, hint), { fetchImpl: f, where, permissions });
  return { spaces: ['localhost', 'a.localhost', '127.0.0.2', '[::1]', '0.0.0.0', '10.1.2.3', '192.168.1.5', '172.20.0.1', '172.32.0.1',
      '169.254.1.1', 'fd00::1', 'fe80::1', 'nas.local', 'box.lan', 'intranet', 'd33.pl', ''].map(m.addressSpace),
    granted: await why('http://127.0.0.1:11434/v1', down, pub, perm('granted')),
    denied: await why('http://192.168.1.5:11434/v1', down, pub, perm('denied')),
    prompt: await why('http://localhost:11434/v1', down, pub, perm('prompt')),
    unknown: await why('http://localhost:11434/v1', down, pub, none),
    publicDown: await why('https://api.example.com/v1', down, pub, none, 'Try a VPN.'),
    publicCors: await why('https://api.example.com/v1', up, pub, none, 'Try a VPN.'),
    nearCors: await why('http://localhost:1234/v1', up, pub, none),
    notUrl: await why('http://[bad/v1', down, pub, none),
    aborted: await m.whyNoAnswer(svc('http://localhost:1/v1'), { fetchImpl: async () => { throw new DOMException('x', 'AbortError'); },
      where: pub, permissions: none }).then(() => 'resolved', (e) => e.name) }; }"""
# chatapi.js's merging of tool-call pieces and chat.js's conversation, in the page (the same cases as test_chat.mjs).
UNITS_JS = """async () => { const api = await import(new URL('chatapi.js', document.baseURI).href);
  const chat = await import(new URL('chat.js', document.baseURI).href);
  const merged = (pieces) => { const calls = []; for (const p of pieces) api.mergeCalls(calls, p); return calls.map((c) => [c.id, c.name, c.args]); };
  const turn = (k) => [{ role: 'user', content: 'q' + k }, { role: 'assistant', content: '', calls: [{ id: 'i' + k, name: 'click', args: '' }] },
    { role: 'tool', callId: 'i' + k, text: 'r' + k }];
  // 19 earlier questions of 3 messages: the last 40 start at a tool message, cut to the question after it.
  const sent = chat.apiMessages([...Array(20).keys()].flatMap(turn), true);
  return { zero: merged([[{ index: 0, id: 'z1', function: { name: 'a', arguments: '{}' } }], [{ index: 0, id: 'z2', function: { name: 'b' } }]]),
    gem: merged([[{ id: 'g1', function: { name: 'open_tab', arguments: { tab: 'memory' } } }], [null, 5]]),
    noid: merged([[{ function: { name: 'a', arguments: '{}' } }, { function: { name: 'b', arguments: '{}' } }]]),
    aborted: await (await import(new URL('chattools.js', document.baseURI).href)).runTool({ name: 'run_js',
      args: JSON.stringify({ code: 'await new Promise((r) => setTimeout(r, 50)); return 1;' }) }, {},
      AbortSignal.abort()).then((x) => 'ran: ' + x.text.slice(0, 40), (e) => e.name),
    sent: [sent.length, sent[0].role, sent[sent.length - 3].content] }; }"""


def tools_network(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chattools network", problems, r)
        open_chat(page)
        origin = "/".join(ctx.base.split("/")[:3])
        for url, want in ((mock.base + "/nocors/v1", ["The server answered, but it does not let web pages read its answers (CORS)",
                                                      "OLLAMA_ORIGINS=" + origin]),
                          ("http://127.0.0.1:9/v1", ["No answer the page can read from 127.0.0.1:9. Nothing answered there"])):
            use_custom(page, url, "test-key-1", "mock-tools")
            n = len([m for m in chat_state(page)["msgs"] if m["role"] == "error"])
            ask(page, "hello")
            wait_for(lambda: len([m for m in chat_state(page)["msgs"] if m["role"] == "error"]) > n, 15)
            e = (last(page, "error") or {}).get("text", "")
            r[url] = e[:120]
            if any(w not in e for w in want):
                problems.append(f"{url}: the error {e!r} lacks {want}")
        got = page.evaluate(NET_JS)
        r["net"] = {k: (v[:80] if isinstance(v, str) else v) for k, v in got.items()}
        checks = {"spaces": lambda v: v == ["loopback"] * 5 + ["local"] * 3 + ["public", "local", "local", "local", "local", "local",
                                                                               "local", "public", ""],
                  "granted": lambda v: "Nothing answered there: is the server running" in v,
                  "denied": lambda v: "Local Network Access is blocked for https://d33.pl" in v and "(mixed content)" in v,
                  "prompt": lambda v: "Either no server listens there" in v and "Local Network Access in Chrome and Edge" in v and
                  "mixed content" not in v,
                  "unknown": lambda v: "Either no server listens there" in v,
                  "publicDown": lambda v: v.startswith("No answer the page can read from api.example.com. Nothing answered") and
                  v.endswith("Try a VPN."),
                  "publicCors": lambda v: "(CORS)." in v and v.endswith("Try a VPN.") and "OLLAMA" not in v,
                  "nearCors": lambda v: "OLLAMA_ORIGINS=https://d33.pl" in v and "LM Studio" in v,
                  "notUrl": lambda v: v == "No answer the page can read from http://[bad/v1. The address is not one the browser can use: " +
                  "check it in Settings.",
                  "aborted": lambda v: v == "AbortError"}
        for k, ok in checks.items():
            if not ok(got[k]):
                problems.append(f"chatnet {k}: {got[k]!r}")
        units = page.evaluate(UNITS_JS)
        r["units"] = units
        if (units["zero"] != [["z1", "a", "{}"], ["z2", "b", ""]] or units["gem"] != [["g1", "open_tab", '{"tab":"memory"}']] or
                units["noid"] != [["", "a", "{}"], ["", "b", "{}"]] or units["aborted"] != "AbortError" or
                units["sent"] != [42, "user", "q19"]):
            problems.append(f"chatapi / chat.js in the page: {units}")
    finally:
        c.close()
    # A page on a public host name (Chromium treats the test server as public; --base: the deployed site is):
    # Local Network Access keeps it from 127.0.0.1.
    if ctx.base.startswith("https://"):
        b, start = ctx.browser.browser_type.launch(), ctx.base + "/index.html?kernel=hello"
    else:
        port = ctx.base.rsplit(":", 1)[1]
        b = ctx.browser.browser_type.launch(args=["--host-resolver-rules=MAP chat-public.test 127.0.0.1",
                                                  f"--ip-address-space-overrides=127.0.0.1:{port}=public"])
        start = f"http://chat-public.test:{port}/index.html?kernel=hello"
    try:
        bc = b.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
        page = bc.new_page()
        page.goto(start)
        page.wait_for_selector("#chat_open", timeout=60000)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        n0 = len(mock.entries())
        ask(page, "hello from a public page")
        wait_for(lambda: bool(last(page, "error")), 15)
        e = (last(page, "error") or {}).get("text", "")
        r["public page"] = e
        if ("No answer the page can read from 127.0.0.1:" not in e or "Either no server listens there" not in e or
                "Local Network Access" not in e or posts(mock, n0)):
            problems.append(f"a public page calling 127.0.0.1: {e!r}, the server got {len(posts(mock, n0))} requests")
        page.screenshot(path=str(ctx.shots / "chattools-1280-light-lna.png"))
    finally:
        b.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chattools network", problems, r)


def suite_chattools(ctx):
    mock = MockServer()
    failed = False
    cases = [("chattools page", tools_page), ("chattools variants", tools_variants), ("chattools errors", tools_errors),
             ("chattools edges", tools_edges), ("chattools phone", tools_phone), ("chattools network", tools_network)]
    try:
        for name, case in cases:
            try:
                failed |= bool(case(ctx, mock))
            except PlaywrightError as e:
                failed |= report(name, [f"stopped by an error: {str(e)[:400]}"])
    finally:
        mock.shutdown()
    return failed
