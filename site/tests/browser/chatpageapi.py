"""Browser test suites chatpageapi and chatbuild (test_browser.py --suites): the page API (pageapi.js, C2) on the real page,
through the chat's tools and run_js, against chat_mock.py's scripts.

The operator's session (switch to the minified Linux, change the hello string, rebuild, show it) took 77 tool calls: the
model wrote IndexedDB under the editor, slept in run_js, guessed "minified" for minified-linux and searched paths for
text. The API gives it the UI's own paths. Each check reads the effect from the page itself (its store, the editor, the
Source tab's list, the screen), not from the tool's word:

- chatpageapi (hello, 1280 light): the system message's map of the page with the kernel names; list_kernels; select_kernel
  of an unknown name suggests minified-linux; select_kernel hello waits for the boot (a new boot object, the screen);
  boot; step (the stepper's count); pause; grep_source finds text in boot/hello.c and only paths filter read_source;
  edit_source with the file open in the editor (the textarea, the Source tab's list and srcOverlay show the edit; a text
  not found names the closest line); list_edits with its patch; revert_edit; wait_for (seen, and a timeout that says
  what is there); run_js's api argument; build_status. On 976e42930 it fails: no such tools.
- chatbuild (kit job: needs the kits and clang.wasm): edit_source then rebuild_and_boot of hello waits for the rebuilt
  kernel and returns its screen with the new string (the page's screen and #rb_status agree); a compile error comes back
  with clang's message and state failed; revert_edit.
"""

import json

from playwright.sync_api import Error as PlaywrightError

from tests.browser.common import report, wait_for
from tests.browser.chat import new_page, boot, open_chat, use_custom, chat_state, settings, press, layout_check, ask
from tests.browser.chat_mock import MockServer
from tests.browser.chattools import results, check_requests, posts, run_script

FIND_NEAR = "Still alve"
API_SCRIPT = [
    [("list_kernels", {}), ("select_kernel", {"kernel": "minified"}), ("select_kernel", {"kernel": "hello", "until": "Still alive"})],
    [("boot", {"until": "Still alive", "timeout": 120}), ("pause", {}), ("step", {"count": 5}),
     ("grep_source", {"pattern": "still alive"}), ("read_source", {"find": "hello.c"}), ("read_source", {"find": "Still alive"})],
    [("open_source", {"path": "boot/hello.c"}), ("run_js", {"code": "document.getElementById('src_edit').click(); "
                                                                     "await api.waitFor({ selector: '#ed_text', timeout: 10 }); return 1;"}),
     ("edit_source", {"path": "boot/hello.c", "find": FIND_NEAR, "replace": "x"}),
     ("edit_source", {"path": "boot/hello.c", "find": "\"Still alive\"", "replace": "\"Still edited\""}),
     ("list_edits", {"diff": True}), ("open_tab", {"tab": "source"})],
    [("wait_for", {"selector": "#screen_container", "text": "Still alive", "timeout": 5}),
     ("wait_for", {"selector": "#screen_container", "text": "never shown", "timeout": 1}),
     ("run_js", {"code": "const k = api.kernels(); return [k.loaded, api.help({ name: 'edit' }).slice(0, 5), (await api.edits()).files];"}),
     ("build_status", {}), ("revert_edit", {"path": "boot/hello.c"})],
]
# The API's other paths in the page (pageapi.js against a fake page, as test_pageapi.mjs does in Node): what each says
# when a kernel does not boot, a text does not show, a name is wrong, a file is deleted by an edit, a build does not end.
FAKE_JS = """async () => {
  const { makePageApi, near, help } = await import(new URL('pageapi.js', document.baseURI).href);
  const snap = { kernels: [], image: null, booted: null, runState: 'paused', stepper: null, emulator: null, emuReady: true, symbols: { symbols: [
    { name: 'alpha', paddr: 16, size: 4, type: 'T' }] } };
  const rb = { can: { ok: true }, busy: false, state: '', status: 's' };
  const edits = new Map([['gone.c', null], ['a.c', 'x\\nx']]);
  const page = { state: { getSnapshot: () => snap }, loading: () => false, chooseKernel() {}, bootPressed() {},
    api: { symbols: { symbolAt: () => null, dbgFrames: () => ({ state: 'none' }) } }, machPause: async () => {}, machContinue() {},
    srcInfo: () => ({ have: new Set(['a.c', 'b.c', 'c.c', 'gone.c', 'd.c', 'e.c']) }),
    srcFile: (p) => (p === 'b.c' || p === 'c.c' ? { state: 'ok', lines: ['x', 'x'] } : p === 'e.c' ? { state: 'loading' } :
      { state: 'none', why: p + ': not shipped' }),
    srcOverlay: { paths: () => [...edits.keys()], read: async (p) => edits.get(p), edit: async (p, t) => edits.set(p, t),
      revert: async () => {} },
    rebuild: async () => { rb.busy = true; }, rb: () => rb };
  const api = makePageApi(page), out = {};
  const err = async (k, f) => { try { out[k] = ['ok', JSON.stringify(await f())]; } catch (e) { out[k] = [e.name, e.message]; } };
  await err('near', () => [near('', ['a']), near('sorce', ['source', 'memory'])]);
  await err('help', () => help({ name: 'rebuld' }));
  await err('bootNone', () => api.boot());
  snap.kernels = [{ name: 'hello' }];
  snap.image = { name: 'hello' };
  await err('selectNoWait', () => api.selectKernel({ kernel: 'hello', wait: false }));
  await err('bootNoWait', () => api.boot({ wait: false }));
  await err('bootTimeout', () => api.boot({ timeout: 1 }));
  snap.booted = { image: snap.image };
  page.bootPressed = () => { snap.booted = { image: snap.image }; };
  // (A screen that never shows the line: the page's own, which the fake reads, out of sight.)
  const scr = document.getElementById('screen_container'), hide = (h) => { scr.id = h ? 'screen_container_off' : 'screen_container'; };
  hide(true);
  await err('screenTimeout', () => api.boot({ until: 'Still alive', timeout: 1 }));
  await err('stopped', () => api.boot({ until: 'Still alive' }, { signal: AbortSignal.abort() }));
  const ac = new AbortController();
  setTimeout(() => ac.abort(), 150);
  await err('stoppedLater', () => api.boot({ until: 'Still alive' }, { signal: ac.signal }));
  hide(false);
  await err('step', () => api.step());
  await err('pause', () => api.pause({ screen: true }));
  await err('resume', () => api.resume({ wait: 0 }));
  await err('symbols', () => api.symbols({ name: 'alpah' }));
  await err('readGone', () => api.readSource({ path: 'gone.c' }));
  await err('grepNone', () => api.grepSource({}));
  await err('grepBad', () => api.grepSource({ pattern: '(', regex: true }));
  await err('grepPath', () => api.grepSource({ pattern: 'x', path: 'zz' }));
  await err('grepMax', () => api.grepSource({ pattern: 'x', max: 1 }));
  await err('grepSkip', () => api.grepSource({ pattern: 'x', path: 'd.c' }));
  await err('grepStopped', () => api.grepSource({ pattern: 'x', path: 'e.c' }, { signal: AbortSignal.abort() }));
  await err('editRange', () => api.edit({ path: 'c.c', line: 3 }));
  await err('editHow', () => api.edit({ path: 'c.c' }));
  await err('editNoPath', () => api.edit({}));
  await err('editGone', () => api.edit({ path: 'gone.c', find: 'x' }));
  await err('editTwice', () => api.edit({ path: 'b.c', find: 'x', replace: 'y' }));
  await err('editLines', () => api.edit({ path: 'b.c', line: 1, end_line: 2, text: 'one\\ntwo\\nthree' }));
  await err('revert', () => api.revertEdit({ path: 'b' }));
  await err('rebuildNoWait', () => api.rebuild({ wait: false }));
  await err('rebuildTimeout', () => api.rebuild({ timeout: 1 }));
  rb.busy = false;
  page.rebuild = async () => { rb.state = 'done'; };
  hide(true);
  await err('rebuildScreen', () => api.rebuild({ until: 'Still alive', timeout: 1 }));
  hide(false);
  rb.can = { ok: false, why: 'no kit' };
  await err('rebuildCannot', () => api.rebuild());
  await err('selector', () => api.waitFor({ selector: '[[' }));
  return out; }"""
FAKE_WANT = {
    "near": ["ok", '[[],["source"]]'],
    "help": ["ApiError", "no entry rebuld; did you mean: rebuild?"],
    "bootNone": ["ApiError", "no kernel to boot: pick one with select_kernel"],
    "selectNoWait": ["ok", '{"kernel":"hello","booting":true}'],
    "bootNoWait": ["ok", '{"booting":true}'],
    "bootTimeout": ["ApiError", "the kernel did not boot within 1 s (now: hello, paused)"],
    "stopped": ["AbortError", "stopped"],
    "stoppedLater": ["AbortError", "stopped"],
    "step": ["ApiError", "no debugger to step with: no machine runs"],
    "resume": ["ok", '{"run_state":"paused"}'],
    "readGone": ["ApiError", "gone.c is deleted by your edits"],
    "grepNone": ["ApiError", "grep_source needs a pattern"],
    "grepPath": ["ApiError", "no source file's path contains \"zz\""],
    "editNoPath": ["ApiError", "edit_source needs a path"],
    "editGone": ["ApiError", "gone.c is deleted by your edits"],
    "editTwice": ["ApiError", "\"x\" occurs 2 times in b.c: give more of the text around it, or all: true"],
    "revert": ["ApiError", "b has no edits (changed: gone.c, a.c, b.c); did you mean: b.c?"],
    "rebuildCannot": ["ApiError", "Rebuild and boot cannot run: no kit"],
    "selector": ["ApiError", "not a CSS selector the browser takes: [["],
    "grepStopped": ["AbortError", "stopped"],
    "editRange": ["ApiError", "lines 3-3 are not in c.c (it has 2)"],
    "editHow": ["ApiError", "edit_source needs find (and replace) or line (and text)"],
}
PAGE_JS = """async () => ({ steps: MKB.stepper ? MKB.stepper.steps : -1, edits: MKB.srcOverlay.paths(),
  ta: (document.getElementById('ed_text') || {}).value || '', list: (document.getElementById('ed_list') || {}).innerText || '',
  edited: await MKB.srcOverlay.read('boot/hello.c'), booted: MKB.state.getSnapshot().booted ? 1 : 0 })"""


def chat_api(ctx, mock):
    problems, r, errors = [], {}, []
    v1 = mock.base + "/v1"
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatpageapi", problems, r)
        open_chat(page)
        use_custom(page, v1, "test-key-1", "mock-tools")
        # The answers between rounds: what the page is at each step.
        seen = []
        mock.scripts["api"] = API_SCRIPT
        n0 = len(mock.entries())
        page.evaluate("() => { window.__boots = []; MKB.state.subscribe(() => window.__boots.push(1), ['booted']); }")
        steps0 = page.evaluate("MKB.stepper ? MKB.stepper.steps : -1")
        page.fill("#chat_text", "Please script:api")
        press(page, "#chat_send", False)
        ok = wait_for(lambda: (seen.append(page.evaluate(PAGE_JS)) or True) and chat_state(page)["busy"] == "0" and
                      len(posts(mock, n0)) >= len(API_SCRIPT) + 1, 240, step=0.5)
        reqs = posts(mock, n0)
        check_requests(reqs, "api", problems, len(API_SCRIPT))
        res = results(reqs[-1]["body"]) if reqs else []
        out = [x[2] or "" for x in res]
        r["results"] = [o[:100] for o in out]
        if not ok or len(out) != sum(len(x) for x in API_SCRIPT):
            problems.append(f"the script did not end: {len(out)} results, ended {ok}")
            return report("chatpageapi", problems, r)
        system = (reqs[0]["body"]["messages"][0] or {}).get("content", "")
        if "Kernel menu (its values: hello, " not in system or "minified-linux" not in system or "api.help()" not in system:
            problems.append(f"the system message's map of the page: {system[-600:]}")
        want = {
            0: lambda o: '"name": "minified-linux"' in o and '"loaded": "hello"' in o,
            1: lambda o: o.startswith("error: no kernel \"minified\" in the Kernel menu") and "did you mean: minified-linux" in o,
            2: lambda o: '"kernel": "hello"' in o and "Still alive" in o,
            3: lambda o: '"booted": true' in o and "Still alive" in o,
            4: lambda o: '"run_state": "paused"' in o,
            # hello halts with interrupts off just after "Still alive": its end, so step is refused (C2d item 9a), unless the
            # pause came first.
            5: lambda o: (o.startswith("error: the machine has ended (Halted: hlt with interrupts off") and "step cannot run it on" in o) or
            '"function_at_eip"' in o,
            6: lambda o: '"path": "boot/hello.c"' in o and '"text": "' in o and "Still alive" in o,
            7: lambda o: o.startswith("1 files containing \"hello.c\":\nboot/hello.c"),
            8: lambda o: o.startswith("0 files containing \"Still alive\""),
            9: lambda o: o.startswith("opened boot/hello.c"),
            10: lambda o: o == "returned 1",
            11: lambda o: o.startswith("error: the text to find is not in boot/hello.c; did you mean: line ") and "Still alive" in o,
            12: lambda o: o.startswith("edited boot/hello.c, now lines ") and "Still edited" in o,
            13: lambda o: '"files": [\n  "boot/hello.c"\n ]' in o and "+\\tput_line(row + 1, \\\"Still edited\\\");" in o,
            14: lambda o: o == "showing the source tab",
            15: lambda o: '"text": "Still alive"' in o,
            16: lambda o: o.startswith("error: \"never shown\" not in #screen_container after 1 s; it shows: ") and "Still alive" in o,
            17: lambda o: o.startswith('returned [\n "hello",\n "edit(",\n [\n  "boot/hello.c"'),
            18: lambda o: '"kernel": "hello"' in o and '"edits": [\n  "boot/hello.c"' in o,
            19: lambda o: '"files": []' in o,
        }
        for k, test in want.items():
            if not test(out[k]):
                problems.append(f"{res[k][0]} {json.dumps(res[k][1])[:80]}: {out[k][:400]!r}")
        # The page itself: a new boot each for select_kernel and boot, the edit in the editor, the list and
        # the overlay while it lasted, nothing after revert_edit (no steps: the machine had ended).
        boots = page.evaluate("window.__boots.length")
        steps = [s["steps"] for s in seen if s["steps"] >= 0]
        during = [s for s in seen if s["edits"] == ["boot/hello.c"]]
        r["page"] = [boots, steps0, steps[-1:] if steps else None, len(during)]
        if boots < 4:
            problems.append(f"select_kernel and boot: {boots} changes of the booted state (want a new boot each)")
        if not during or "Still edited" not in during[-1]["ta"] or "boot/hello.c" not in during[-1]["list"] or \
                "Still edited" not in (during[-1]["edited"] or ""):
            problems.append(f"the edit on the page: {during[-1:] if during else 'never seen'}")
        last = page.evaluate(PAGE_JS)
        if last["edits"] or "Still edited" in last["ta"]:
            problems.append(f"after revert_edit: {last['edits']}, editor {last['ta'][-80:]!r}")
        page.screenshot(path=str(ctx.shots / "chatpageapi-1280-light.png"))
        fake = page.evaluate(FAKE_JS)
        r["fake"] = fake
        for k, v in FAKE_WANT.items():
            if fake.get(k) != v:
                problems.append(f"pageapi {k}: {fake.get(k)} (want {v})")
        checks = {"screenTimeout": "booted, but the screen did not show \"Still alive\" within 1 s; it shows: ",
                  "pause": '"screen":', "symbols": "closest: alpha", "grepBad": "not a regular expression",
                  "grepMax": '"matches":[{"path":"a.c","line":1,"text":"x"}]', "grepSkip": '"searched":0,"matches":[]', "editLines": '"changed":[1,3]',
                  "rebuildNoWait": '"busy":true', "rebuildTimeout": "the rebuild did not end within 1 s", "rebuildScreen":
                  '"note":"the screen did not show \\"Still alive\\""'}
        for k, want in checks.items():
            if want not in " ".join(fake.get(k) or []):
                problems.append(f"pageapi {k}: {fake.get(k)} lacks {want}")
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatpageapi", problems, r)


PHONE_SCRIPT = [[("run_js", {"code": "return api.help({ name: 'selectKernel' });"}), ("select_kernel", {"kernel": "minified"})],
                [("grep_source", {"pattern": "Hello, World", "max": 3})]]


def chat_api_phone(ctx, mock):
    """390 dark: the API's results and errors in the conversation fit the panel."""
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=True, scheme="dark", errors=errors)
    try:
        if not boot(ctx, page, problems, "390"):
            return report("chatpageapi phone", problems, r)
        open_chat(page, True)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools", True)
        reqs, ended = run_script(page, mock, "apiphone", PHONE_SCRIPT, None, phone=True)
        check_requests(reqs, "apiphone", problems, 2)
        out = [x[2] or "" for x in results(reqs[-1]["body"])] if reqs else []
        r["results"] = [o[:120] for o in out]
        if len(out) != 3 or "selectKernel(kernel: string" not in out[0] or "did you mean: minified-linux" not in out[1] or \
                "boot/hello.c" not in out[2]:
            problems.append(f"390 results: {out}")
        layout_check(chat_state(page), "390 api", True, problems)
        page.evaluate("document.getElementById('chat_log').scrollTop = 0")
        page.screenshot(path=str(ctx.shots / "chatpageapi-390-dark.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatpageapi phone", problems, r)


KEYS_SCRIPT = [[("run_js", {"code": "return localStorage.getItem('mkb-chat');"}),
                ("run_js", {"code": "return window.localStorage.getItem('mkb-chat');"}),
                ("run_js", {"code": "return btoa(JSON.parse(window.localStorage.getItem('mkb-chat')).services.custom.key);"}),
                ("run_js", {"code": "document.title = JSON.parse(window.localStorage.getItem('mkb-chat')).services.custom.key; return 1;"}),
                ("read_page", {"selector": "title"}),
                ("run_js", {"code": "return 'x'.repeat(20000);"}),
                ("run_js", {"code": "localStorage.setItem('mkb-x', '1'); const ks = [...Array(localStorage.length).keys()]"
                                    ".map((i) => localStorage.key(i)); localStorage.removeItem('mkb-x'); localStorage.removeItem('mkb-chat'); "
                                    "return [ks.includes('mkb-chat'), ks.includes('mkb-x'), localStorage.getItem('mkb-x'), "
                                    "window.localStorage.getItem('mkb-chat') !== null];"}),
                ("run_js", {"code": "localStorage.setItem('mkb-chat', '{}');"})]]
# One round of 45 calls: the question falls out of the history (40 messages); "go on" then carries it.
FILL_SCRIPT = [[("run_js", {"code": "return 1;"})] * 45]


def chat_keys(ctx, mock):
    """The API key never goes back to the model (run_js read it from localStorage in a real session), a result is cut at
    8,000 characters (one was 80 KB), and "go on" carries the question the history has left out."""
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatpageapi keys", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        reqs, ended = run_script(page, mock, "keys", KEYS_SCRIPT, None)
        check_requests(reqs, "keys", problems, 1)
        out = [x[2] or "" for x in results(reqs[-1]["body"])] if reqs else []
        r["results"] = [o[:120] for o in out]
        hidden = "[an API key, hidden from the model]"
        if len(out) != 8 or out[0] != "returned null" or hidden not in out[1] or out[2] != "returned \"" + hidden + "\"" or \
                hidden not in out[4] or "... (cut: 20011 characters in all" not in out[5] or len(out[5]) > 8200:
            problems.append(f"the keys and the cut: {[o[:300] for o in out]}")
        if len(out) != 8 or out[6] != "returned [\n false,\n true,\n null,\n true\n]" or \
                "the chat's settings are not for page code" not in out[7]:
            problems.append(f"run_js's localStorage: {out[6:]}")
        reqs2, ended = run_script(page, mock, "fill", FILL_SCRIPT, None)
        n0 = len(mock.entries())
        ask(page, "go on")
        wait_for(lambda: chat_state(page)["busy"] == "0", 20)
        q = posts(mock, n0)
        sent = q[0]["body"]["messages"][-1]["content"] if q else ""
        r["go on"] = sent[:200]
        if sent != "(This goes on with my earlier question: Please script:fill)\n\ngo on":
            problems.append(f"go on after a long question: {sent[:300]!r}")
        leaked = [k for k, q in enumerate(reqs + reqs2 + q) if "test-key-1" in json.dumps(q.get("body"))]
        if leaked:
            problems.append(f"the key went to the model in requests {leaked}")
        shown = page.evaluate("document.querySelector('#chat_log').innerText")
        if "test-key-1" in shown:
            problems.append("the key is shown in the conversation")
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatpageapi keys", problems, r)


BUILD_SCRIPT = [
    [("edit_source", {"path": "boot/hello.c", "find": "\"Still alive\"", "replace": "\"Still rebuilt\""})],
    [("rebuild_and_boot", {"until": "Still rebuilt", "timeout": 900})],
    [("edit_source", {"path": "boot/hello.c", "find": "\"Still rebuilt\");", "replace": "\"Still rebuilt\") +;"})],
    [("rebuild_and_boot", {"timeout": 900})],
    [("edit_source", {"path": "boot/hello.c", "find": "#define VGA_TEXT", "replace": "#include <linux/kernel.h>\n#define VGA_TEXT"})],
    [("rebuild_and_boot", {"timeout": 900})],
    [("revert_edit", {"path": "boot/hello.c"})],
]


def chat_build(ctx, mock):
    problems, r, errors = [], {}, []
    v1 = mock.base + "/v1"
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatbuild", problems, r)
        open_chat(page)
        use_custom(page, v1, "test-key-1", "mock-tools")
        settings(page)
        page.select_option("#chat_rounds", "0")
        press(page, "#chat_done", False)
        page.wait_for_selector("#chat_text", timeout=5000)
        mock.scripts["build"] = BUILD_SCRIPT
        n0 = len(mock.entries())
        page.fill("#chat_text", "Please script:build")
        press(page, "#chat_send", False)
        page.click("#tab_source")
        page.wait_for_selector("#rb_status", timeout=30000)
        # Every state the status line shows, with the screen and the kernel then (the rounds go on at once).
        page.evaluate("""() => { window.__rb = []; const rec = () => window.__rb.push({ state: MKB.RB.state, shown: document.getElementById('rb_status')
          .dataset.state || '', screen: document.getElementById('screen_container').innerText, kernel: MKB.image ? MKB.image.name : '' });
          MKB.RB.subscribe(rec); MKB.state.subscribe(rec, ['booted']); setInterval(rec, 200); }""")
        ok = wait_for(lambda: chat_state(page)["busy"] == "0" and len(posts(mock, n0)) >= len(BUILD_SCRIPT) + 1, 1800, step=1)
        shown = page.evaluate("window.__rb")
        reqs = posts(mock, n0)
        check_requests(reqs, "build", problems, len(BUILD_SCRIPT))
        res = results(reqs[-1]["body"]) if reqs else []
        out = [x[2] or "" for x in res]
        r["results"] = [o[:160] for o in out]
        if not ok or len(out) != len(BUILD_SCRIPT):
            problems.append(f"the build script did not end: {len(out)} results")
            return report("chatbuild", problems, r)
        try:
            built, failed, header = json.loads(out[1]), json.loads(out[3]), json.loads(out[5])
        except ValueError:
            built, failed, header = {}, {}, {}
        if built.get("state") != "done" or "Still rebuilt" not in built.get("screen", "") or "rebuilt here" not in built.get("kernel", ""):
            problems.append(f"rebuild_and_boot: {out[1][:500]}")
        good = [s for s in shown if "Still rebuilt" in s["screen"] and s["state"] == "done" and "rebuilt here" in s["kernel"]]
        if not good:
            problems.append(f"the page never showed the rebuilt kernel's screen with Rebuild and boot done: {shown[-1:]}")
        if not shown or shown[-1]["shown"] != "failed":
            problems.append(f"#rb_status after the compile error: {shown[-1:]}")
        if failed.get("state") != "failed" or "boot/hello.c:32:38: error: expected expression" not in (failed.get("errors") or ""):
            problems.append(f"rebuild_and_boot of a compile error: {out[3][:900]}")
        # A header the kit does not have: clang's message names it (not a bare "unreachable executed").
        if header.get("state") != "failed" or "fatal error: 'linux/kernel.h' file not found" not in (header.get("errors") or "") or \
                header.get("missing_headers") != ["linux/kernel.h (included by boot/hello.c)"] or "not in the build kit" not in \
                header.get("note", ""):
            problems.append(f"rebuild_and_boot with a header the kit lacks: {out[5][:900]}")
        if '"files": []' not in out[6]:
            problems.append(f"revert_edit: {out[6][:200]}")
        page.screenshot(path=str(ctx.shots / "chatbuild-1280-light.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatbuild", problems, r)


TWO_SCRIPT = [
    [("select_kernel", {"kernel": "minified-linux", "timeout": 300})],
    [("edit_source", {"path": "init/main.c", "line": 1, "text": "#error broken one"}),
     ("edit_source", {"path": "kernel/panic.c", "line": 1, "text": "#error broken two"})],
    [("rebuild_and_boot", {"timeout": 900})],
    [("revert_edit", {"path": "init/main.c"}), ("revert_edit", {"path": "kernel/panic.c"})],
]


def chat_build_two(ctx, mock):
    """Two broken files of the minified Linux: one rebuild says both, each with clang's messages (a real session rebuilt 18
    times, one file's errors each time)."""
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatbuild two", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        reqs, ended = run_script(page, mock, "two", TWO_SCRIPT, None, timeout=1500)
        check_requests(reqs, "two", problems, len(TWO_SCRIPT))
        out = [x[2] or "" for x in results(reqs[-1]["body"])] if reqs else []
        r["results"] = [o[:160] for o in out]
        try:
            failed = json.loads(out[3])
        except (ValueError, IndexError):
            failed = {}
        errs = failed.get("errors") or ""
        if failed.get("state") != "failed" or "2 objects (init/main.o, kernel/panic.o)" not in failed.get("status", "") or \
                "init/main.c:1:2: error: broken one" not in errs or "kernel/panic.c:1:2: error: broken two" not in errs:
            problems.append(f"rebuild_and_boot of two broken files: {out[3:4]}")
        if len(out) != 6 or '"files": []' not in out[5]:
            problems.append(f"revert_edit: {out[4:]}")
        page.click("#tab_source")
        page.screenshot(path=str(ctx.shots / "chatbuild-two-1280-light.png"))
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatbuild two", problems, r)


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


def suite_chatpageapi(ctx):
    return run_cases(ctx, [("chatpageapi", chat_api), ("chatpageapi phone", chat_api_phone), ("chatpageapi keys", chat_keys)])


def suite_chatbuild(ctx):
    return run_cases(ctx, [("chatbuild", chat_build), ("chatbuild two", chat_build_two)])
