"""Browser test suites chatshow and chatend (test_browser.py --suites): the page API's C2d part on the real page, through the
chat's tools (chat_mock.py plays the scripts), each effect read from the page itself.

From the operator's 2026-12-28 dumps: the model marked the whole Source panel with a CSS selector instead of a line, opened tabs
blindly and measured with run_js whether its narration covered the chat ("model chujowo nawiguje po stronie, nie wie jaką ma
strukturę i jak w niej podświetlać rzeczy i do czego scrollować"); select_kernel minified-linux until "init" waited 120 s for a
word the screen never shows, on a boot that had ended normally, and the model took it for a hang; resume on the ended machine
did nothing and said nothing; calls said "no recorded call of kernel_init; did you mean: kernel_init"; read_memory refused the
kernel virtual 0xc01b3fa4; read_source gave an edit that was never built ("Hello, World! xd") as the running text.

- chatshow (hello, 1280 light): page_map (every tab's regions; each id of pageapimap.js LAYOUT is on the page), then one script
  per show verb, the DOM read after each: show_source marks only its line in the Source panel with the label, in view and
  clear of the chat panel and the narration; show_register (EAX, and CR0 from the folded CPU state); show_memory (the Page
  tab's lines of hello_main, and the Memory tab's square of its page); show_row (the Until table, the Source tab's edits);
  show_call (the timeline's box of put_line's 2nd call, the call tree's rows); show_event; keep; the errors with the closest
  names; an edit read and shown says it is not built, and the Source panel's title marks it.
- chatshow phone (390 dark): show_source and show_register inside the window.
- chatend (minified-linux, 1280 light): the dump replayed: until "init" succeeds, until a screen text is refused at once with
  the milestones, boot until "idle" ends with "finished" and the end's text, machine_state's phase, milestones and end,
  resume, step and run_to on the ended machine refused at once, read_memory and show_memory of 0xc01b3fa4, calls and
  select_call of a function the run did not call name it as such (never "did you mean" it), the edited elo/init.nasm.
"""

import json
import re
import time

from playwright.sync_api import Error as PlaywrightError

from tests.browser.common import report, wait_for
from tests.browser.chat import new_page, boot, open_chat, use_custom, chat_state, layout_check
from tests.browser.chattools import results, run_script
from tests.browser.chatdebug import run_cases

# What the user sees of the marks: each marked element, the labels and boxes, and the panels over the page.
MARKS_JS = """() => { const rect = (e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom].map(Math.round); };
  const on = (e) => !!e && !e.hidden && e.getClientRects().length > 0;
  const over = (a, b) => Math.min(a[2], b[2]) > Math.max(a[0], b[0]) && Math.min(a[3], b[3]) > Math.max(a[1], b[1]);
  const marks = [...document.querySelectorAll('.mkbmark')].map((e) => ({ id: e.id, line: e.dataset.line || '', reg: e.dataset.reg || '',
    row: e.dataset.milestone || e.dataset.path || '', addr: e.dataset.addr || '', ev: e.classList.contains('mev-row'),
    inSrc: !!e.closest('#src_body'), text: e.innerText.trim().slice(0, 120), box: rect(e) }));
  const labels = [...document.querySelectorAll('.mkbmarklabel')].filter(on).map((e) => ({ text: e.textContent, box: rect(e) }));
  const boxes = [...document.querySelectorAll('.mkbbox')].filter(on).map((e) => ({ box: rect(e) }));
  const panels = {}; for (const id of ['chat_panel', 'mkb_narrate', 'src_panel']) { const e = document.getElementById(id); if (on(e)) panels[id] = rect(e); }
  const all = [...marks, ...boxes];
  return { tab: MKB.tab, marks, labels, boxes, panels, vw: innerWidth, vh: innerHeight,
    inView: all.map((m) => m.box[0] >= 0 && m.box[1] >= 0 && m.box[2] <= innerWidth && m.box[3] <= innerHeight),
    underChat: all.map((m) => !!panels.chat_panel && over(m.box, panels.chat_panel)),
    underNarrate: all.map((m) => !!panels.mkb_narrate && over(m.box, panels.mkb_narrate)),
    edited: (document.getElementById('src_edited') || {}).textContent || '' }; }"""
# Every id of the layout's regions, each tab shown in turn (the overlays' only when shown).
LAYOUT_IDS_JS = """async () => { const { LAYOUT } = await import(new URL('pageapimap.js', document.baseURI).href); const miss = [];
  for (const t of LAYOUT) { document.getElementById('tab_' + t.tab).click(); await new Promise((r) => setTimeout(r, 300));
    for (const r of t.regions) if (!document.getElementById(r.id)) miss.push(t.tab + ':' + r.id); }
  document.getElementById('tab_machine').click(); return miss; }"""


def js(o):
    try:
        return json.loads(o)
    except (TypeError, ValueError):
        return {}


def play(page, mock, name, script, timeout=120):
    """One script; the results of its calls (the text each carried back), or None when it did not end."""
    reqs, ended = run_script(page, mock, name, script, None, timeout=timeout)
    out = [x[2] or "" for x in results(reqs[-1]["body"])] if reqs else []
    return out if ended and len(out) == sum(len(r) for r in script) else None


def marks(page):
    time.sleep(0.4)  # the label is placed on the next frame
    return page.evaluate(MARKS_JS)


def seen_check(tag, res, m, problems, n=1, where=None, under_chat_ok=False, covered_ok=False):
    """The tool's word and the page: n marks (or boxes), in the window, not under the chat panel or the narration, the label."""
    got = len(m["marks"]) + len(m["boxes"])
    if got != n:
        problems.append(f"{tag}: {got} marks, want {n}: {m['marks'][:3]} {m['boxes'][:2]}")
    if not all(m["inView"]):
        problems.append(f"{tag}: a mark outside the window: {m['marks'][:3]} {m['boxes'][:2]} ({m['vw']}x{m['vh']})")
    if any(m["underChat"]) and not under_chat_ok:
        problems.append(f"{tag}: a mark under the chat panel {m['panels'].get('chat_panel')}: {[x['box'] for x in m['marks'] + m['boxes']]}")
    if any(m["underNarrate"]):
        problems.append(f"{tag}: a mark under the narration {m['panels'].get('mkb_narrate')}")
    if where and m["tab"] != where:
        problems.append(f"{tag}: on the {m['tab']} tab, want {where}")
    if not covered_ok and (res.get("visible") is not True or res.get("covered_by")):
        problems.append(f"{tag}: the tool says visible {res.get('visible')}, covered by {res.get('covered_by')}: {json.dumps(res)[:300]}")
    if not res.get("box") or not res.get("text"):
        problems.append(f"{tag}: no box or text in the result: {json.dumps(res)[:300]}")


SHOW_CASES = [  # (name, script round, the check)
    ("source", [("narrate", {"title": "Tour", "text": "The second line of the screen is written here.", "seconds": 60}),
                ("show_source", {"path": "boot/hello.c", "line": 32, "label": "row + 1"})]),
    ("source2", [("show_source", {"path": "boot/hello.c", "line": 13, "end_line": 15})]),
    ("register", [("show_register", {"name": "eax"})]),
    ("register2", [("show_register", {"name": "CR0", "label": "paging off"})]),
    ("keep", [("show_register", {"name": "ESP", "keep": True})]),
    ("memory", [("show_memory", {"address": "0x100010", "length": 16})]),
    ("memmap", [("show_memory", {"address": "0x100010", "as": "map"})]),
    ("until", [("show_row", {"table": "until", "key": "Still alive"})]),
    ("call", [("show_call", {"name": "put_line", "nth": 2})]),
    ("calltree", [("show_call", {"name": "put_line", "view": "tree"})]),
    ("event", [("open_tab", {"tab": "events"}), ("wait_for", {"selector": "#mev_rows tr", "timeout": 20}), ("show_event", {"n": 1})]),
    ("edit", [("edit_source", {"path": "boot/hello.c", "find": "\"Still alive\"", "replace": "\"Still here\""}),
              ("read_source", {"path": "boot/hello.c", "from": 30, "to": 33}), ("show_source", {"path": "boot/hello.c", "line": 32}),
              ("show_row", {"table": "edits", "key": "boot/hello.c"})]),
    ("errors", [("show_source", {"path": "boot/helo.c", "line": 3}), ("show_register", {"name": "EXX"}),
                ("show_row", {"table": "until", "key": "Still aliv"}), ("show_row", {"table": "symbols", "key": "x"}),
                ("show_event", {"n": 9999}), ("show_source", {"path": "boot/hello.c", "line": 999}), ("page_map", {"tab": "sorce"}),
                ("show_source", {"path": "boot/hello.c"})]),
    # until on hello (C2d item 2): a milestone it lacks, a name it lacks, a function it runs, its first milestone.
    ("bootuntil", [("boot", {"until": "init", "timeout": 60}), ("boot", {"until": "nosuch_fn", "timeout": 60}),
               ("boot", {"until": "put_line", "timeout": 60}), ("boot", {"until": "decompressor", "timeout": 60})]),
]


def chat_show(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatshow", problems, r)
        miss = page.evaluate(LAYOUT_IDS_JS)
        if miss:
            problems.append(f"ids of the layout that are not on the page: {miss}")
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        out = play(page, mock, "showmap", [[("page_map", {}), ("page_map", {"tab": "debugger"}), ("open_tab", {"tab": "debugger"}),
                                            ("page_map", {})]])
        if not out:
            return report("chatshow", problems + ["the page_map script did not end"], r)
        allmap, dbg, now = js(out[0]), js(out[1]), js(out[3])
        r["map"] = out[0][:600]
        if [t["tab"] for t in allmap.get("tabs", [])][:3] != ["machine", "memory", "page"] or len(allmap.get("tabs", [])) != 11:
            problems.append(f"page_map tabs: {out[0][:300]}")
        regs = [x for x in (dbg.get("tabs") or [{}])[0].get("regions", []) if isinstance(x, dict)]
        if [x["id"] for x in regs][:3] != ["dbg_status", "regs", "cpu_state"] or not any(x.get("show_with") == "show_register" for x in regs):
            problems.append(f"page_map debugger: {out[1][:400]}")
        shown = next((t for t in now.get("tabs", []) if t["tab"] == "debugger"), {})
        if not shown.get("shown") or not any(x.get("visible") for x in shown.get("regions", []) if isinstance(x, dict)):
            problems.append(f"page_map with the Debugger tab shown: {json.dumps(shown)[:400]}")
        if not any(o["id"] == "chat_panel" and o["visible"] for o in now.get("over_every_tab", [])):
            problems.append(f"page_map: the chat panel not listed as visible: {now.get('over_every_tab')}")
        for name, rnd in SHOW_CASES:
            res = play(page, mock, "show" + name, [rnd], timeout=90)
            if res is None:
                problems.append(f"{name}: the script did not end")
                continue
            m = marks(page)
            r[name] = [x[:200] for x in res]
            last = js(res[-1])
            if name == "source":
                seen_check(name, last, m, problems, 1)  # the Source panel is over every tab
                if [x["line"] for x in m["marks"]] != ["32"] or not m["marks"][0]["inSrc"] or "Still alive" not in m["marks"][0]["text"]:
                    problems.append(f"source: marked {m['marks']}")
                if [x["text"] for x in m["labels"]] != ["row + 1"]:
                    problems.append(f"source: labels {m['labels']}")
                if last.get("text", "").split("\n") != ['32  \t\tput_line(row + 1, "Still alive");'] and "32  " not in last.get("text", ""):
                    problems.append(f"source: the text {last.get('text')!r}")
                page.screenshot(path=str(ctx.shots / "chatshow-1280-light-source.png"))
            elif name == "source2":
                seen_check(name, last, m, problems, 3)
                if [x["line"] for x in m["marks"]] != ["13", "14", "15"]:
                    problems.append(f"source2: marked {[x['line'] for x in m['marks']]}")
            elif name in ("register", "register2"):
                seen_check(name, last, m, problems, 1, "debugger")
                want = "EAX" if name == "register" else "CR0"
                if [x["reg"] for x in m["marks"]] != [want]:
                    problems.append(f"{name}: marked {m['marks']}")
                if name == "register2":
                    page.screenshot(path=str(ctx.shots / "chatshow-1280-light-register.png"))
            elif name == "keep":
                seen_check(name, last, m, problems, 2, "debugger", under_chat_ok=True)  # the older mark may be under it
                if sorted(x["reg"] for x in m["marks"]) != ["CR0", "ESP"] or len(m["labels"]) != 2:
                    problems.append(f"keep: marked {[x['reg'] for x in m['marks']]}, labels {m['labels']}")
            elif name == "memory":
                addrs = [int(x["addr"]) for x in m["marks"]]
                if m["tab"] != "page" or not addrs or min(addrs) > 0x100010 or max(addrs) >= 0x100020 or not all(m["inView"]):
                    problems.append(f"memory: on {m['tab']}, marked {addrs}")
                if last.get("physical") != "0x100010" or last.get("visible") is not True:
                    problems.append(f"memory: {res[-1][:300]}")
                page.screenshot(path=str(ctx.shots / "chatshow-1280-light-memory.png"))
            elif name == "memmap":
                seen_check(name, last, m, problems, 1, "memory")
            elif name == "until":
                seen_check(name, last, m, problems, 1, "machine")
                if [x["row"] for x in m["marks"]] != ["Still alive"]:
                    problems.append(f"until: marked {m['marks']}")
            elif name == "call":
                seen_check(name, last, m, problems, 1, "calls")
                if last.get("call") != "2 of 2" or "put_line" not in last.get("text", ""):
                    problems.append(f"call: {res[-1][:300]}")
                page.screenshot(path=str(ctx.shots / "chatshow-1280-light-call.png"))
            elif name == "calltree":
                seen_check(name, last, m, problems, 1, "calls")
            elif name == "event":
                # The first event's row is taller than the stretch above the chat panel: its start shown there, the
                # rest under the panel, and the tool says so.
                tall = bool(m["marks"]) and m["marks"][0]["box"][3] - m["marks"][0]["box"][1] > 113
                seen_check(name, last, m, problems, 1, "events", under_chat_ok=tall, covered_ok=tall)
                if tall and (last.get("covered_by") != "the chat panel" or not 107 <= m["marks"][0]["box"][1] < 220):
                    problems.append(f"event, a tall row: its start at {m['marks'][0]['box']}, covered by {last.get('covered_by')}")
                if not m["marks"] or not m["marks"][0]["ev"]:
                    problems.append(f"event: marked {m['marks']}")
            elif name == "edit":
                if "not in the running build" not in res[1] or "not in the running build" not in res[2] and "not built" not in res[2]:
                    problems.append(f"edit: read_source and show_source do not say the edit is not built: {res[1][:300]} / {res[2][:300]}")
                if m["edited"] != "edited, not built":
                    problems.append(f"edit: the Source panel's title mark {m['edited']!r}")
                seen_check(name, last, m, problems, 1, "source")
                page.screenshot(path=str(ctx.shots / "chatshow-1280-light-edited.png"))
            elif name == "errors":
                want = ["error: no source file boot/helo.c; did you mean: boot/hello.c", "error: no register EXX in the Debugger tab; did you mean:",
                        "error: no row \"Still aliv\" in until; did you mean: Still alive", "error: no table symbols; the tables: until, snapshots, edits",
                        "error: no event 9999: the Events tab lists ", "error: boot/hello.c has no line 999", "error: no tab sorce;",
                        "error: show_source needs a path and a line"]
                for k, w in enumerate(want):
                    if not res[k].startswith(w):
                        problems.append(f"errors {k}: {res[k][:200]}")
            elif name == "bootuntil":
                put, dec = js(res[2]), js(res[3])
                if not res[0].startswith("error: init is not a milestone of hello (it has no kernel_execve); its milestones: decompressor,") or \
                        not res[1].startswith("error: \"nosuch_fn\" is not a milestone or a function of hello; the milestones: ") or \
                        put.get("booted") is not True or dec.get("booted") is not True or \
                        not any(x["name"] == "decompressor" and x["reached"] for x in dec.get("milestones", [])):
                    problems.append(f"until on hello: {[x[:300] for x in res]}")
        layout_check(chat_state(page), "1280 show", False, problems)
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatshow", problems, r)


def chat_show_phone(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=True, scheme="dark", errors=errors)
    try:
        if not boot(ctx, page, problems, "390"):
            return report("chatshow phone", problems, r)
        open_chat(page, True)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools", True)
        for name, rnd, where in (("psource", [("show_source", {"path": "boot/hello.c", "line": 21, "label": "hello_main"})], None),
                                 ("preg", [("show_register", {"name": "EIP"})], "debugger")):
            res = play(page, mock, name, [rnd], timeout=90)
            if res is None:
                problems.append(f"{name}: the script did not end")
                continue
            m, last = marks(page), js(res[-1])
            r[name] = res[-1][:300]
            # On a phone the chat panel is the whole screen: the item is under it, and the tool says so.
            if len(m["marks"]) != 1 or not all(m["inView"]) or (where and m["tab"] != where):
                problems.append(f"{name}: {m['marks']} on {m['tab']}")
            if any(m["underChat"]) != bool(last.get("covered_by")) or (last.get("covered_by") and "the chat panel" not in last["covered_by"]):
                problems.append(f"{name}: under the chat {m['underChat']}, the tool says {last.get('covered_by')}")
            if any(lb["box"][0] < 0 or lb["box"][2] > m["vw"] for lb in m["labels"]):
                problems.append(f"{name}: a label outside the window {m['labels']}")
            page.screenshot(path=str(ctx.shots / f"chatshow-390-dark-{name}-chat.png"))
            if page.locator("#chat_close").count():
                page.click("#chat_close")
            time.sleep(0.5)
            m = marks(page)
            if len(m["marks"]) != 1 or not all(m["inView"]) or any(m["underChat"]):
                problems.append(f"{name}, the chat closed: {m['marks']}")
            page.screenshot(path=str(ctx.shots / f"chatshow-390-dark-{name}.png"))
            open_chat(page, True)
        # The edited mark in the Source panel's head on a phone: the head stays a line or two (kit's rebuild_linux phone case
        # found the title squeezed to a column of letters, 579 px tall, and the editor's Rebuild and boot below the panel).
        page.evaluate("""async () => { const api = await MKB.pageApi(); const a = await api.readSource({ path: 'boot/hello.c', from: 1, to: 1 });
          await api.edit({ path: 'boot/hello.c', line: 1, end_line: 1, text: a.lines[0] + ' ' });
          await api.openSource({ path: 'boot/hello.c' }); }""")
        if page.locator("#chat_close").count():
            page.click("#chat_close")
        wait_for(lambda: page.locator("#src_edited").count() > 0, 10)
        head = page.evaluate("""() => { const h = document.querySelector('.srchead'), t = document.getElementById('src_title'),
          m = document.getElementById('src_edited'), b = (e) => e ? Math.round(e.getBoundingClientRect().height) : null;
          return { head: b(h), title: b(t), mark: b(m), markIn: !!m && m.getBoundingClientRect().right <= innerWidth }; }""")
        r["edited head"] = head
        if not head["mark"] or not head["markIn"] or head["head"] > 90:
            problems.append(f"the Source panel's head with the edited mark on a phone: {head}")
        page.screenshot(path=str(ctx.shots / "chatshow-390-dark-edited.png"))
        page.evaluate("async () => { const api = await MKB.pageApi(); await api.revertEdit({ path: 'boot/hello.c' }); }")
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatshow phone", problems, r)


END_SCRIPT = [
    [("narrate", {"title": "Krok 1", "text": "Uruchamiam od zera minified-linux.", "seconds": 0}),
     ("select_kernel", {"kernel": "minified-linux", "timeout": 300})],
    [("resume", {"speed": "10000000", "wait": 0}), ("select_kernel", {"kernel": "minified-linux", "until": "init", "timeout": 300})],
    [("select_kernel", {"kernel": "minified-linux", "until": "Hello, World! xd"}), ("boot", {"until": "idle", "timeout": 300})],
    [("machine_state", {"screen": True}), ("resume", {}), ("step", {"count": 10}), ("run_to", {"target": "kernel_execve"}),
     ("read_memory", {"address": "0xc01b3fa4", "length": 32}), ("read_memory", {"address": "0x7ff00000"})],
    [("show_memory", {"address": "0xc01b3fa4", "length": 16}), ("show_row", {"table": "until", "key": "end"})],
    [("edit_source", {"path": "elo/init.nasm", "find": "'Hello, World!'", "replace": "'Hello, World! xd'"}),
     ("read_source", {"path": "elo/init.nasm", "find": "Hello"}), ("open_source", {"path": "elo/init.nasm", "line": 57}),
     ("grep_source", {"pattern": "Hello, World! xd"})],
]
# A function of the build no recorded call reached (for calls and select_call's error).
UNCALLED_JS = """() => { const st = MKB.stepper, called = new Set(); for (let k = 0; k < st.fr.n; k++) called.add(st.fr.node(k));
  const s = MKB.symbols.symbols.find((x) => x.size > 0 && /^[Tt]$/.test(x.type) && /^[a-z_]+$/.test(x.name) &&
    !st.symName.some((n, i) => n === x.name && called.has(i)) && !(st.executed && st.executed(x.paddr)));
  return s ? s.name : null; }"""


def chat_end(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatend", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        t0 = time.monotonic()
        out = play(page, mock, "end", END_SCRIPT, timeout=900)
        r["s"] = round(time.monotonic() - t0)
        if not out:
            return report("chatend", problems + ["the script did not end"], r)
        r["results"] = [o[:300] for o in out]
        to_init = js(out[3])
        init = next((m for m in to_init.get("milestones") or [] if m["name"] == "init"), {})
        if out[3].startswith("error") or not init.get("reached") or to_init.get("kernel") != "minified-linux":
            problems.append(f"select_kernel until init: {out[3][:500]}")
        if not out[4].startswith("error: until \"Hello, World! xd\" is not a milestone: until takes decompressor") or \
                "did you mean: Hello, World!" not in out[4]:
            problems.append(f"until a screen text: {out[4][:300]}")
        idle = js(out[5])
        if not str(idle.get("boot", "")).startswith("finished: /init exited with code 0") or idle.get("phase") != "ended":
            problems.append(f"boot until idle: {out[5][:500]}")
        st = js(out[6])
        end = st.get("end") or {}
        if st.get("phase") != "ended" or end.get("kind") != "panic" or end.get("exit_code") != 0 or end.get("normal") is not True or \
                not str(end.get("text", "")).startswith("Kernel panic (init exited with code 0)") or \
                [m["name"] for m in st.get("milestones", []) if m["reached"]] != ["decompressor", "start_kernel", "init", "user", "hello", "idle"]:
            problems.append(f"machine_state at the end: {out[6][:900]}")
        for k, what in ((7, "resume"), (8, "step"), (9, "run_to")):
            if not out[k].startswith("error: the machine has ended (Kernel panic (init exited with code 0)") or what + " cannot run it on" not in out[k]:
                problems.append(f"{what} on the ended machine: {out[k][:300]}")
        mem = js(out[10])
        if mem.get("address") != "0x1b3fa4" or mem.get("virtual") != "0xc01b3fa4" or not re.match(r"(kernel virtual|virtual, through the page tables now)", mem.get("translated", "")):
            problems.append(f"read_memory 0xc01b3fa4: {out[10][:400]}")
        if not out[11].startswith("error: 0x7ff00000 is not in the machine's RAM (2 MiB, physical 0x0-0x1fffff)"):
            problems.append(f"read_memory 0x7ff00000: {out[11][:300]}")
        sm, m = js(out[12]), None
        if sm.get("physical") != "0x1b3fa4" or sm.get("tab") != "page" or sm.get("visible") is not True:
            problems.append(f"show_memory 0xc01b3fa4: {out[12][:400]}")
        if js(out[13]).get("visible") is not True:
            problems.append(f"show_row until end: {out[13][:300]}")
        if "not in the running build" not in out[15] or "Hello, World! xd" not in out[15]:
            problems.append(f"read_source of the edit: {out[15][:400]}")
        if "not in the running build" not in out[16]:
            problems.append(f"open_source of the edit: {out[16][:300]}")
        if "your edit's" not in out[17]:
            problems.append(f"grep_source of the edit: {out[17][:300]}")
        time.sleep(1)
        m = marks(page)
        if m["edited"] != "edited, not built":
            problems.append(f"the Source panel's title mark: {m['edited']!r}")
        page.screenshot(path=str(ctx.shots / "chatend-1280-light-edited.png"))
        name = page.evaluate(UNCALLED_JS)
        r["uncalled"] = name
        res = play(page, mock, "endcalls", [[("calls", {"root": name}), ("select_call", {"name": name}), ("calls", {"path_to": name}),
                                             ("revert_edit", {"path": "elo/init.nasm"})]])
        for k in range(3):
            if not res or f"error: {name} is a function of minified-linux, but no call of it was recorded in this run" not in res[k] or \
                    "did you mean" in res[k]:
                problems.append(f"calls of {name}, never called: {(res or [''] * 3)[k][:400]}")
        page.screenshot(path=str(ctx.shots / "chatend-1280-light.png"))
        # until a function the run never reaches: the run's end says so at once. pause_at and until together are refused;
        # pause_at alone says the phase and milestones where it stopped.
        res = play(page, mock, "enduntil", [[("boot", {"until": name, "timeout": 300}),
                                             ("boot", {"pause_at": "start_kernel", "until": "init"}),
                                             ("boot", {"pause_at": "start_kernel", "timeout": 300})]], timeout=700)
        r["until"] = [x[:300] for x in res or []]
        res = res or ["", "", ""]
        if not res[0].startswith(f"error: the run ended before {name}: Kernel panic (init exited with code 0)") or \
                "A function the JIT ran is not recorded: run_to" not in res[0]:
            problems.append(f"boot until {name}, never reached: {res[0][:400]}")
        if not res[1].startswith("error: boot takes pause_at or until, not both"):
            problems.append(f"boot with pause_at and until: {res[1][:300]}")
        at = js(res[2])
        if at.get("phase") != "kernel" or [m["name"] for m in at.get("milestones", []) if m["reached"]] != ["decompressor", "start_kernel"]:
            problems.append(f"boot paused at start_kernel: {res[2][:600]}")
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatend", problems, r)


def suite_chatshow(ctx):
    return run_cases(ctx, [("chatshow", chat_show), ("chatshow phone", chat_show_phone)])


def suite_chatend(ctx):
    return run_cases(ctx, [("chatend", chat_end)])
