"""Browser test suites chatdebug and chatpath (test_browser.py --suites): the page API's C2b part on the real page, through
the chat's tools (chat_mock.py plays the scripts), each effect read from the page itself, not from the tool's word.

Two real sessions drove the page by clicking: Run to through #dbg_runto with a wait for a word the status line never prints,
a toast built inside the Machine tab's screen (no other tab showed it), Calls tab rows clicked that did nothing,
select_kernel of minified-linux answering "booted" with run state "off" and an empty screen. The operator asked for the
way from A to B shown as a walkthrough ("zaprezentuj mi jak wygląda ścieżka od A do B") and for the call graph ("chcę też
żeby model mógł swobodnie obserwować call sites / call graph").

- chatdebug (hello, 1280 light): boot with pause_at (the Debugger's own stops, recorded from its status line: paused in
  hello_main), breakpoints (a wrong name refused with the closest), run_to without a target stops at put_line, back_to
  hello_main, read_memory of the VGA text (the screen's own bytes), memory_map, build_log, hot_patch, snapshots (one saved:
  the Snapshots tab lists it), narrate (the box on another tab too), callers and callees (static call sites with
  boot/hello.c lines; recorded counts that match MKB.graphData()'s edges), calls (path_to, before, the tree),
  call_path, select_call (the Calls tab's info box names put_line), present_path and walkthrough (the box over the page, a
  hop opening its line in the Source panel), the map's ids (every id the system message names is on the page).
- chatdebug phone (390 dark): narrate and the walkthrough inside the window.
- chatpath (minified-linux): select_kernel waits for a machine with the debugger on and text on the screen; recorded at
  10M/s to "Still alive"; callers and calls path_to of kernel_execve match the Calls tab's data; call_path from startup_32
  to "Hello, World!" and from elo/init.nasm:44 to it go through start_kernel, kernel_init and the system call from user
  mode; calls before kernel_execve; present_path of it.
"""

import json
import re

from playwright.sync_api import Error as PlaywrightError

from tests.browser.common import report
from tests.browser.chat import new_page, boot, open_chat, use_custom, chat_state, layout_check
from tests.browser.chat_mock import MockServer
from tests.browser.chattools import results, check_requests, run_script

# Every status line the Debugger writes, with the function at EIP then (the stops as the page shows them).
WATCH_JS = """() => { window.__dbg = []; MKB.DBGSTATUS.subscribe(() => { const st = MKB.stepper, pa = st ? st.nextPhys() : -1;
  const s = MKB.symbols ? MKB.symbols.symbols.find((x) => x.size > 0 && pa >= x.paddr && pa < x.paddr + x.size) : null;
  window.__dbg.push([MKB.dbgStatusText(), s ? s.name : null, st ? st.steps : -1, MKB.runState]); }); }"""
DEBUG_SCRIPT = [
    [("boot", {"pause_at": "hello_main", "timeout": 120})],
    [("breakpoints", {"add": "put_line"}), ("breakpoints", {"add": "put_lin"}), ("run_to", {}), ("machine_state", {"screen": False})],
    [("breakpoints", {"clear": True}), ("boot", {"until": "Still alive"}), ("back_to", {"target": "put_line"}),
     ("read_memory", {"symbol": "hello_main", "length": 32}), ("memory_map", {}), ("build_log", {}), ("hot_patch", {}),
     ("snapshots", {"save": True})],
    [("narrate", {"title": "Step 1", "text": "hello_main writes two lines.", "seconds": 0}), ("open_tab", {"tab": "debugger"})],
    [("callers", {"name": "put_line"}), ("callees", {"name": "hello_main"}), ("calls", {"path_to": "put_line"}),
     ("calls", {"before": "put_line", "last": 3}), ("calls", {"depth": 3}), ("call_path", {"from": "hello_main", "to": "Still alive"})],
    [("select_call", {"name": "put_line", "nth": 2}), ("present_path", {"from": "hello_main", "to": "Still alive",
                                                                       "notes": "put_line: writes one row"}),
     ("walkthrough", {"hop": 2})],
]
PAGE_JS = """() => { const panel = (id) => { const e = document.getElementById(id); return !!e && e.getClientRects().length > 0; };
  const n = document.getElementById('mkb_narrate'), w = document.getElementById('mkb_walk');
  const at = MKB.symbols.symbols.find((s) => s.name === 'hello_main').paddr, code = MKB.emulator.v86.cpu.mem8.subarray(at, at + 16);
  return { tab: MKB.tab, narrate: n ? n.textContent : null, narrateShown: !!n && n.getClientRects().length > 0,
    walk: w ? [...w.querySelectorAll('.mkbwalk-hops button')].map((b) => [b.textContent, b.getAttribute('aria-current')]) : null,
    walkDetail: w ? w.querySelector('.mkbwalk-detail').textContent : '', info: (document.getElementById('graph_info') || {}).dataset || {},
    src: panel('src_panel') ? document.getElementById('src_panel').innerText.slice(0, 4000) : '',
    code: Array.from(code).map((b) => b.toString(16).padStart(2, '0')).join(' '), snaps: MKB.snapshots.length,
    edges: MKB.graphData().edges.filter((e) => e.to_name === 'put_line').map((e) => [e.from_name, e.calls]) }; }"""
MKB_API_JS = """async () => { const a = await MKB.pageApi(), b = await MKB.pageApi(), w = await a.walkthrough({ hop: 1 });
  return [a === b, typeof a.runTo, w.of, a.help({ name: 'callPath' }).slice(0, 9), (await a.walkthrough({ hop: 2 })).function]; }"""
# The map's ids: each tab shown in turn, then the Source panel's (a file open, Edit pressed).
IDS_JS = """async () => { const { MAP } = await import(new URL('pageapimap.js', document.baseURI).href); const miss = [];
  for (const m of MAP) { if (m.when) { MKB.openSourceLine('boot/hello.c', 20); await new Promise((r) => setTimeout(r, 400));
      const e = document.getElementById('src_edit'); if (e) e.click(); await new Promise((r) => setTimeout(r, 600)); }
    else { document.getElementById('tab_' + m.tab).click(); await new Promise((r) => setTimeout(r, 300)); }
    for (const id of m.ids) if (!document.getElementById(id)) miss.push(m.tab + ':' + id); } return miss; }"""


def out_of(reqs):
    return [x[2] or "" for x in results(reqs[-1]["body"])] if reqs else []


def js(o):
    try:
        return json.loads(o)
    except ValueError:
        return {}


def path_hops(text, part="recorded"):
    """call_path's text (chatpage.js pathText): the hops of one part as (how, function, the rest of the line)."""
    m = re.search(r"^" + ("recorded path" if part == "recorded" else "static path") + r"[^\n]*:\n((?:\d+\. .*\n?)*)", text, re.M)
    rows = re.findall(r"^\d+\. (?:\[([^\]]*)\] )?([^\s,]+)(.*)$", m.group(1), re.M) if m else []
    return rows


def chat_debug(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatdebug", problems, r)
        page.evaluate(WATCH_JS)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        reqs, ended = run_script(page, mock, "debug", DEBUG_SCRIPT, None, timeout=300)
        check_requests(reqs, "debug", problems, len(DEBUG_SCRIPT))
        out = out_of(reqs)
        r["results"] = [o[:160] for o in out]
        if len(out) != sum(len(x) for x in DEBUG_SCRIPT):
            problems.append(f"the script did not end: {len(out)} results, ended {ended}")
            return report("chatdebug", problems, r)
        dbg = page.evaluate("window.__dbg")
        # The hop opened its line in the Source panel: on the deployed site its DWARF may still be loading ("reading DWARF...").
        try:
            page.wait_for_function("() => { const e = document.getElementById('src_panel'); return !!e && /put_line/.test(e.innerText); }",
                                   timeout=30000)
        except PlaywrightError:
            pass
        p = page.evaluate(PAGE_JS)
        r["stops"] = [d[:2] for d in dbg][-12:]
        # The Debugger's own status line: paused in hello_main (pause_at), then at put_line (the breakpoint), then back.
        names = [d[1] for d in dbg if d[0].startswith("Stopped at") or (d[0].startswith("Back to") and " was last at " in d[0])]
        if names[:3] != ["hello_main", "put_line", "put_line"]:
            problems.append(f"the Debugger's stops: {[d[:2] for d in dbg][-10:]}")
        booted, bp, badbp, ran, back = js(out[0]), js(out[1]), out[2], js(out[3]), js(out[7])
        if not booted.get("reached") or booted.get("function_at_eip") != "hello_main" or "Stopped at" not in booted.get("status", ""):
            problems.append(f"boot pause_at: {out[0][:400]}")
        if [b["target"] for b in bp.get("breakpoints", [])] != ["put_line"]:
            problems.append(f"breakpoints add: {out[1][:300]}")
        if not badbp.startswith("error: Run to put_lin: no symbol of that name; similar: put_line"):
            problems.append(f"a wrong breakpoint: {badbp[:300]}")
        if not ran.get("reached") or ran.get("breakpoint") != "put_line" or ran.get("function_at_eip") != "put_line":
            problems.append(f"run_to the breakpoints: {out[3][:400]}")
        if not back.get("reached") or back.get("function_at_eip") != "put_line" or not back.get("status", "").startswith("Back to"):
            problems.append(f"back_to: {out[7][:400]}")
        mem = js(out[8])
        if mem.get("symbol") != "hello_main" or mem.get("dump", "").split("\n")[0][11:58].strip() != p["code"]:
            problems.append(f"read_memory against the page's memory {p['code']}: {out[8][:300]}")
        if '"sections"' not in out[9] or "no build log" not in out[10] or '"can"' not in out[11]:
            problems.append(f"memory_map, build_log, hot_patch: {[o[:120] for o in out[9:12]]}")
        snaps = js(out[12]).get("snapshots") or []
        if len(snaps) != 1 or p["snaps"] != 1:
            problems.append(f"snapshots save: {out[12][:300]}; the page has {p['snaps']}")
        if p["narrate"] != "Step 1 hello_main writes two lines." or not p["narrateShown"]:
            problems.append(f"narrate on the {p['tab']} tab: {p['narrate']!r}, shown {p['narrateShown']}")
        callers, callees = js(out[15]), js(out[16])
        if [x["caller"] for x in callers.get("callers", [])] != ["hello_main", "hello_main"] or \
                not all("boot/hello.c:3" in (x.get("source") or "") for x in callers.get("callers", [])):
            problems.append(f"callers put_line: {out[15][:500]}")
        rec = [[x["name"], x["calls"]] for x in (callers.get("recorded") or {}).get("callers", [])]
        if rec != p["edges"] or rec != [["hello_main", 2]]:
            problems.append(f"recorded callers {rec} against the Calls tab's edges {p['edges']}")
        if [x["callee"] for x in callees.get("static_calls", [])] != ["put_line", "put_line"]:
            problems.append(f"callees hello_main: {out[16][:400]}")
        stacks = js(out[17]).get("stacks") or []
        if not stacks or not stacks[0]["stack"].endswith("hello_main > put_line") or stacks[0]["calls"] != 2:
            problems.append(f"calls path_to: {out[17][:400]}")
        before = js(out[18])
        if not before.get("stack", "").endswith("put_line") or "calls" not in before:
            problems.append(f"calls before: {out[18][:400]}")
        if "put_line" not in js(out[19]).get("tree", ""):
            problems.append(f"calls tree: {out[19][:300]}")
        hops = [h[1] for h in path_hops(out[20])]
        shops = [h[1] for h in path_hops(out[20], "static")]
        if hops != ["hello_main", "put_line"] or shops != ["hello_main", "put_line"]:
            problems.append(f"call_path hello_main to Still alive: {hops} / {shops}: {out[20][:500]}")
        if p["tab"] != "source" and p["info"].get("node") != "put_line":
            problems.append(f"select_call: the Calls tab's box says {p['info']}")
        if not out[21].startswith("{") or js(out[21]).get("call") != "2 of 2":
            problems.append(f"select_call: {out[21][:300]}")
        walk = p["walk"] or []
        if [w[0].split()[0] for w in walk] != ["hello_main", "put_line"] or walk[1][1] != "step" or \
                "writes one row" not in p["walkDetail"] or "put_line" not in p["src"]:
            problems.append(f"the walkthrough: {walk}, {p['walkDetail'][:200]!r}, Source panel {p['src'][:200]!r}")
        page.screenshot(path=str(ctx.shots / "chatdebug-1280-light.png"))
        # MKB.pageApi() for page scripts: the chat's own API (the walkthrough it showed moves), the same object each call.
        mkb = page.evaluate(MKB_API_JS)
        r["mkb"] = mkb
        if mkb != [True, "function", 2, "callPath(", "put_line"]:
            problems.append(f"MKB.pageApi(): {mkb}")
        miss = page.evaluate(IDS_JS)
        if miss:
            problems.append(f"ids the map names that are not on the page: {miss}")
        r["page"] = {k: p[k] for k in ("tab", "narrate", "info", "snaps")}
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatdebug", problems, r)


PHONE_SCRIPT = [[("narrate", {"text": "A narration box on a phone, over the page.", "seconds": 0}),
                 ("present_path", {"from": "hello_main", "to": "put_line"})]]
BOX_JS = """() => [...document.querySelectorAll('#mkb_narrate, #mkb_walk')].map((e) => { const r = e.getBoundingClientRect();
  return [e.id, Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom), innerWidth, innerHeight]; })"""


def chat_debug_phone(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=True, scheme="dark", errors=errors)
    try:
        if not boot(ctx, page, problems, "390"):
            return report("chatdebug phone", problems, r)
        open_chat(page, True)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools", True)
        reqs, ended = run_script(page, mock, "dbgphone", PHONE_SCRIPT, None, phone=True)
        check_requests(reqs, "dbgphone", problems, 1)
        out = out_of(reqs)
        r["results"] = [o[:120] for o in out]
        if len(out) != 2 or '"shown": true' not in out[0] or "a walkthrough of 2 hops (recorded)" not in out[1]:
            problems.append(f"390 results: {out}")
        layout_check(chat_state(page), "390 debug", True, problems)
        page.click("#chat_close") if page.locator("#chat_close").count() else None
        boxes = page.evaluate(BOX_JS)
        r["boxes"] = boxes
        if len(boxes) != 2 or any(b[1] < 0 or b[2] < 0 or b[3] > b[5] or b[4] > b[6] for b in boxes):
            problems.append(f"the boxes outside the window: {boxes}")
        page.screenshot(path=str(ctx.shots / "chatdebug-390-dark.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatdebug phone", problems, r)


PATH_SCRIPT = [
    [("select_kernel", {"kernel": "minified-linux", "timeout": 300})],
    [("resume", {"speed": "10000000", "wait": 0}), ("wait_for", {"selector": "#screen_container", "text": "Still alive", "timeout": 300})],
    [("callers", {"name": "kernel_execve"}), ("calls", {"path_to": "kernel_execve"}), ("calls", {"before": "kernel_execve", "last": 5}),
     ("call_path", {"from": "startup_32", "to": "Hello, World!"}), ("call_path", {"from": "elo/init.nasm:44", "to": "Hello, World!"}),
     ("present_path", {"from": "startup_32", "to": "Hello, World!"})],
]
# The Calls tab's own data: who called kernel_execve (its edges) and the call tree's paths to it (task and root rows left out).
TREE_JS = """() => { const d = MKB.graphData(), paths = [];
  const walk = (t, p) => { const q = t.name.startsWith('(') || t.name.startsWith('task ') ? p : [...p, t.name];
    if (t.name === 'kernel_execve') paths.push(q.join(' > ')); for (const c of t.children) walk(c, q); };
  walk(d.call_tree, []);
  return { callers: d.edges.filter((e) => e.to_name === 'kernel_execve' && e.calls).map((e) => e.from_name).sort(), paths: paths.sort(),
    screen: document.getElementById('screen_container').innerText }; }"""


def chat_path(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatpath", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        reqs, ended = run_script(page, mock, "path", PATH_SCRIPT, None, timeout=900)
        check_requests(reqs, "path", problems, len(PATH_SCRIPT))
        out = out_of(reqs)
        r["results"] = [o[:300] for o in out]
        if len(out) != sum(len(x) for x in PATH_SCRIPT):
            problems.append(f"the script did not end: {len(out)} results, ended {ended}")
            return report("chatpath", problems, r)
        sel = js(out[0])
        # The bug: "booted" with run state "off", no debugger yet and an empty screen.
        if sel.get("run_state") in (None, "off") or sel.get("debugger") != "on" or not sel.get("screen"):
            problems.append(f"select_kernel minified-linux: {out[0][:300]}")
        t = page.evaluate(TREE_JS)
        callers, stacks = js(out[3]), js(out[4])
        rec = sorted(x["name"] for x in (callers.get("recorded") or {}).get("callers", []) if x["calls"])
        if not rec or rec != t["callers"]:
            problems.append(f"recorded callers of kernel_execve {rec}, the Calls tab's {t['callers']}")
        got = sorted(s["stack"] for s in stacks.get("stacks", []))
        if not got or got != t["paths"]:
            problems.append(f"calls path_to kernel_execve {got}, the call tree's {t['paths']}")
        if len(js(out[5]).get("calls") or []) != 5:
            problems.append(f"calls before kernel_execve: {out[5][:400]}")
        for k, want in ((6, ["startup_32", "start_kernel", "ret_from_fork", "kernel_init", "kernel_execve", "entry_INT80_32", "con_write"]),
                        (7, ["entry_INT80_32", "do_int80_syscall_32", "con_write"])):
            hops = path_hops(out[k])
            fns, hows = [h[1] for h in hops], [h[0] for h in hops]
            r[f"path{k}"] = out[k][:6000]
            if not hops or any(w not in fns for w in want) or "system call from user mode" not in hows:
                problems.append(f"call_path {k}: {fns} {hows}")
        if not out[8].startswith("shown over the page: a walkthrough of "):
            problems.append(f"present_path: {out[8][:300]}")
        page.screenshot(path=str(ctx.shots / "chatpath-1280-light.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatpath", problems, r)


# Wrong arguments and the smaller options, each answered (an error the model can act on, or the option's result).
EDGE_SCRIPT = [
    [("boot", {"until": "Still alive"})],
    [("back_to", {}), ("resume", {"speed": "warp"}), ("call_path", {"from": "hello_main"}), ("read_memory", {"symbol": "hello_mian"}),
     ("read_memory", {"address": "0x7ff00000"}), ("callers", {"name": "nosuch_fn"}), ("calls", {"path_to": "nosuch_fn"}),
     ("select_call", {"name": "nosuch_fn"}), ("walkthrough", {"hop": 1}), ("grep_source", {"pattern": "put_line\\(row"}),
     ("read_source", {"path": "boot/hello.c", "find": "Still alive"}), ("read_source", {"path": "boot/hello.c", "find": "nosuch text"})],
    [("breakpoints", {"add": "put_line"}), ("breakpoints", {"remove": "put_line"}), ("memory_map", {"find": "text"}),
     ("build_log", {"find": "warning"}), ("snapshots", {"save": True}), ("snapshots", {"restore": "1"}),
     ("select_call", {"name": "put_line", "view": "tree"}), ("narrate", {"text": "First.", "seconds": 0}),
     ("narrate", {"text": "Second, in its place.", "seconds": 30}), ("breakpoints", {"remove": "nosuch_fn"}),
     ("snapshots", {"restore": "nosuch"}), ("narrate", {"text": "Third.", "seconds": 0}), ("call_path", {"from": "put_line", "to": "hello_main"}),
     ("select_call", {"name": "put_line", "view": "timeline"})],
    [("present_path", {"from": "hello_main", "to": "put_line"}), ("walkthrough", {"hop": 2, "go": True}),
     ("walkthrough", {"close": True}), ("walkthrough", {"hop": 1}), ("calls", {"root": "put_line"}), ("calls", {"depth": 5, "max": 1}),
     ("calls", {"before": "nosuch_fn"}), ("call_path", {"from": "hello_main", "to": "panic"}),
     ("call_path", {"from": "boot/hello.c:31", "to": "put_line"}), ("call_path", {"from": "nowhere here", "to": "put_line"}),
     ("hot_patch", {"apply": True}), ("run_to", {}), ("narrate", {"text": ""}),
     ("present_path", {"from": "put_line", "to": "hello_main", "static": True}), ("present_path", {"from": "hello_main", "to": "put_line"})],
]
EDGE_WANT = [  # (result index, its start or a part of it)
    (1, "error: back_to needs a target"), (2, "error: no speed \"warp\""), (3, "error: call_path needs from and to"),
    (4, "error: no symbol hello_mian"), (5, "error: 0x7ff00000 is not in the machine's RAM"), (6, "error: no function \"nosuch_fn\""),
    (7, "error: no function \"nosuch_fn\" in hello"), (8, "error: no function \"nosuch_fn\" in hello"), (9, "error: no walkthrough is shown"),
    (10, "looks like a regular expression"), (11, "   32  "), (12, "error:"),
    (13, '"breakpoints"'), (14, '"breakpoints": []'), (15, '"sections"'), (16, "build log"), (17, '"snapshots"'), (18, "\"machine\""),
    (19, '"view": "tree"'), (20, '"shown": true'), (21, '"shown": true'),
    (22, "error: no breakpoint \"nosuch_fn\""), (23, "error: no snapshot \"nosuch\""), (24, '"Third."'), (25, "[back in] hello_main"),
    (26, '"call": "1 of 2"'), (27, "a walkthrough of 2 hops"), (28, '"debugger"'), (29, '"closed"'), (30, "error: no walkthrough is shown"),
    (31, '"root": "put_line"'), (32, "cut at 1 rows"), (33, "error: no function \"nosuch_fn\" in hello"), (34, "error: no function \"panic\""),
    (35, "[calls] put_line"), (36, "error: call_path nowhere here"),
    (37, "error: Patch running kernel cannot run"), (38, "error: run_to needs a target"),
    (39, '"shown": false'), (40, "error: no path to show"), (41, "a walkthrough of 2 hops"),
]
# The walkthrough's own controls: Next, its hop buttons, Run/Back to here, and Escape closes it.
WALK_JS = """async () => { const a = await MKB.pageApi(); await a.presentPath({ from: 'hello_main', to: 'put_line' });
  const w = () => document.getElementById('mkb_walk'), cur = () => w().querySelector('[aria-current=step]').textContent.split(' ')[0];
  const btn = (t) => [...w().querySelectorAll('button')].find((b) => b.textContent === t), out = [cur()];
  btn('Next').click(); out.push(cur()); w().querySelectorAll('.mkbwalk-hops button')[0].click(); out.push(cur());
  const go = [...w().querySelectorAll('button')].find((b) => / to here$/.test(b.textContent)); go.click();
  await new Promise((r) => setTimeout(r, 3000)); out.push(w().querySelector('.mkbwalk-say').textContent);
  w().dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); out.push(!!w()); return out; }"""


def chat_debug_edges(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatdebug edges", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        reqs, ended = run_script(page, mock, "edges", EDGE_SCRIPT, None, timeout=180)
        check_requests(reqs, "edges", problems, len(EDGE_SCRIPT))
        out = out_of(reqs)
        r["results"] = [o[:200] for o in out]
        if len(out) != sum(len(x) for x in EDGE_SCRIPT):
            problems.append(f"the script did not end: {len(out)} results, ended {ended}")
            return report("chatdebug edges", problems, r)
        for k, want in EDGE_WANT:
            if (want.startswith("error:") and not out[k].startswith(want)) or want not in out[k] or \
                    (not want.startswith("error:") and out[k].startswith("error:")):
                problems.append(f"result {k} {EDGE_SCRIPT and want!r}: {out[k][:300]}")
        walk = page.evaluate(WALK_JS)
        r["walk"] = walk
        if walk[:3] != ["hello_main", "put_line", "hello_main"] or not walk[3] or walk[4]:
            problems.append(f"the walkthrough's buttons and Escape: {walk}")
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatdebug edges", problems, r)


def run_cases(ctx, cases):
    mock = MockServer()
    failed = False
    try:
        for name, case in cases:
            try:
                failed |= bool(case(ctx, mock))
            except PlaywrightError as e:
                failed |= report(name, [f"stopped by an error: {str(e)[:400]}"])
    finally:
        mock.shutdown()
    return failed


def suite_chatdebug(ctx):
    return run_cases(ctx, [("chatdebug", chat_debug), ("chatdebug phone", chat_debug_phone),
                          ("chatdebug edges", chat_debug_edges)])


def suite_chatpath(ctx):
    return run_cases(ctx, [("chatpath", chat_path)])
