"""Browser test suites willrun and willrun_debian (test_browser.py --suites):
what the page says of a run is true where the machine is, and what it says
Continue will do is what Continue then does (plan A3l). The kernel and the
initrd are told apart by their bytes; the count box and the stepping time
are the run's. Random sequences of the same controls are in rndway.py."""

import hashlib
import json
import re

import jscov
from tests.browser.common import open_page, show_tab, wait_for
from tests.browser.hprun import DEBIAN, MINI, steps
from tests.browser.pickway import ANOTHER
from tests.browser.preentry import STOPPED_JS
from tests.browser.rndnodbg import no_debugger_texts, no_exports
from tests.browser.rndway import stored_stops
from tests.browser.ways import still
from tests.browser.wholerun import PRESS_JS, Page, boot, run_cases, shown
from tests.browser.rndops import DEAD_RE, PATCH_JS, initrd_file

INITRD_DEBIAN = "debian-6.1-686-initrd"
TIME_RE = re.compile(r"[\d.]+ s of JavaScript stepping time")
# The instructions v86's own main_loop() and the stepper ran since the hook.
RAN_HOOK_JS = """() => { const c = MKB.emulator.v86.cpu, st = MKB.stepper, main = c.main_loop, run = st.run;
  window.RAN = { jit: 0, step: 0 };
  c.main_loop = function (...a) { RAN.jit++; return main.apply(this, a); };
  st.run = function (...a) { const s = st.steps, r = run.apply(this, a); RAN.step += st.steps - s; return r; }; }"""


def sha(kernel_key, letter):
    return f"{kernel_key}+sha256:{hashlib.sha256(initrd_file(letter)['buffer']).hexdigest()}"


def pick_initrd(row, letter):
    """The initrd file picked; its boot to the stop."""
    for op in (f"initrd:{letter}", "toend"):
        row.act(op, 120)


def stops_of(page):
    """{the kernel key in it: the stops stored under it} of this browser."""
    out = {}
    for key, state in stored_stops(page):
        m = re.search(r"sha256:[0-9a-f]{64}(\+sha256:[0-9a-f]{64})?", key)
        out.setdefault(m[0] if m else key, set()).add(json.dumps(state))
    return out


SLOW_DIGEST = """() => { const d = crypto.subtle.digest.bind(crypto.subtle);
  crypto.subtle.digest = (a, b) => new Promise((f) => setTimeout(() => f(d(a, b)), 2500)); }"""
NO_CRYPTO = "() => Object.defineProperty(Crypto.prototype, 'subtle', { get: () => undefined })"


def wl_same_size(browser, base, problems, r):
    """Two initrds of the same name and size (h1, h2): each one's stop is
    kept under its own bytes, also where another file is picked before the
    first one's hash is there; a snapshot and a bookmark of one are not the
    other's."""
    b = boot(count=0)
    truth, kernel = {}, None
    for letter in "AB":
        with Page(browser, base, MINI, b, problems, f"initrd {letter} alone") as row:
            row.act("toend", 120)
            kernel = row.page.evaluate("MKB.snapKernelKey()")
            pick_initrd(row, letter)
            wait_for(lambda: len(stored_stops(row.page)) >= 2, 10, 0.1)
            truth[letter] = stops_of(row.page).get(sha(kernel, letter))
    r["stops"] = {k: str(v)[:90] for k, v in truth.items()}
    if not truth["A"] or not truth["B"] or truth["A"] == truth["B"]:
        problems.append(f"the two initrds' stops: {truth} (test setup)")
        return
    for what, init in (("", None), (", slow hash", SLOW_DIGEST)):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        if init:
            ctx.add_init_script(f"({init})()")
        with Page(browser, base, MINI, b, problems, "A, then B" + what, ctx) as row:
            for letter in "ABA":
                pick_initrd(row, letter)
                if not init:
                    row.page.wait_for_timeout(1200)
            row.page.wait_for_timeout(6000 if init else 500)
            got = stops_of(row.page)
            for letter in "AB":
                have = got.get(sha(kernel, letter), set())
                if not have <= truth[letter]:
                    row.bad(f"initrd {letter}'s stop is kept as another one's")
                if not init and not have:
                    row.bad(f"initrd {letter}'s stop is not kept")
            if not init:
                row.act("save", 60)
                row.act("mark", 60)
                pick_initrd(row, "B")
                row.page.wait_for_timeout(1500)
                show_tab(row.page, "snapshots")
                kind = row.page.get_attribute(f"#snapshots tr[data-id='{row.saved[0]}']", "data-kernel")
                r["A's snapshot, with B"] = kind
                if kind == "match":
                    row.bad("with B, A's snapshot is offered as this kernel's and initrd's")
        ctx.close()


def wl_slow_bookmark(browser, base, problems, r):
    """A bookmark saved while the machine's hashes are still computed, then
    another initrd picked: it is of the first one."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.add_init_script(f"({SLOW_DIGEST})()")
    try:
        with Page(browser, base, MINI, boot(count=0), problems, "a bookmark before the hash", ctx) as row:
            page = row.page
            kernel = page.evaluate("MKB.snapKeyWait ? MKB.snapKeyWait() : MKB.image.snapKeyP")
            row.act("initrd:A", 60)
            page.evaluate("""() => { document.getElementById('runbadge_toggle').click(); document.getElementById('bm_open').click();
              document.getElementById('bm_here').click(); }""")
            page.wait_for_selector("#bm_dialog:not([hidden])")
            early = page.evaluate("MKB.snapKernelKey()")
            page.evaluate("() => { const s = document.getElementById('bm_snap'); if (s && s.checked) s.click(); document.getElementById('bm_save').click(); }")
            row.menu(False)
            row.act("initrd:B", 60)
            page.wait_for_timeout(6500)
            got = page.evaluate("MKB.BM.list.map((b) => b.kernelKey)")
            r["keys"] = [early, got]
            if early is not None:
                row.bad(f"while initrd A's hash is computed, the key is {early}, not none (0b2dac1e4 gave the kernel's alone)")
            if got != [sha(kernel, "A")]:
                row.bad(f"the bookmark of initrd A has the key {got}")
    finally:
        ctx.close()


def wl_keys(browser, base, problems, r):
    """Keys typed before the stop: the page says before Continue that they
    go in, then from where the run can be another one, and at the stop
    whether it is. Also at the reset vector (rndway seed 1022 of A3l)."""
    with Page(browser, base, MINI, boot(paused=1, speed="1000000", count=0), problems, "typed at the reset vector") as row:
        foretold(row, "at the reset vector", r, quiet=True)
        row.act("keys:ab", 60)
        v = foretold(row, "keys wait at the reset vector", r, quiet=False)
        if "the typed keys go in" not in v["count"]:
            row.bad(f"keys wait at the reset vector: {v['count'][:400]!r}")
        row.act("step", 60)
        said = row.view()["count"]
        r["typed at reset"] = said
        if "keys typed at 0" not in said:
            row.bad(f"typed at the reset vector: {said[:400]!r}")
    with Page(browser, base, MINI, boot(paused=1, speed="1000000"), problems, "typed keys") as row:
        row.act("stepn:1000000", 60)
        at = steps(row.page)
        foretold(row, "before the keys", r, quiet=True)
        row.act("keys:ab", 60)
        v = foretold(row, "keys wait", r, quiet=False)
        if "the typed keys go in" not in v["count"]:
            row.bad(f"keys wait: {v['count'][:400]!r}")
        row.act("stepn:1000", 60)
        said = row.view()["count"]
        r["typed"] = said
        if f"keys typed at {at:,}" not in said or "keys typed at" in said.replace(f"keys typed at {at:,}", ""):
            row.bad(f"typed at {at:,}: {said[:400]!r}")
        row.act("toend", 120)
        end = row.view()["count"]
        r["end"] = end
        if f"keys typed at {at:,}" not in end or "can be another run" in end:
            row.bad(f"at the stop: {end[:400]!r}")


def wl_no_crypto(browser, base, problems, r):
    """Without WebCrypto a name and a size stand in for the hash: they do not
    tell two files apart, so no stop is kept or compared under them."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.add_init_script(f"({NO_CRYPTO})()")
    try:
        with Page(browser, base, MINI, boot(count=0), problems, "no WebCrypto", ctx) as row:
            row.act("toend", 120)
            row.page.wait_for_timeout(800)
            r["kept"] = [k for k, _ in stored_stops(row.page)]
            if r["kept"]:
                row.bad(f"stops kept without a hash of the bytes: {r['kept']}")
            row.act("save", 60)
            row.act("restore:0", 60)
            r["restored"] = row.view()["steps"]
    finally:
        ctx.close()


def box_and_time(row):
    v = row.view()
    t = TIME_RE.search(v["count"])
    return [v["box"], t[0] if t else ""]


def wl_box_time(browser, base, problems, r):
    """The count box and the stepping time come back with the run: after a
    Restore of a run at its end (dq1, q2, b44) and in the middle of one, in
    the same page, after a reload and from a bookmark."""
    for name, b, first, other in (
            ("JIT, then counted", boot(count=0), ["toend"], ["count:on", "boot", "toend"]),
            ("counted, then JIT", boot(), ["toend"], ["count:off", "boot", "toend"]),
            ("a pause, then JIT", boot(paused=1, speed="1000000"), ["run:700"], ["count:off", "speed:full", "boot", "toend"])):
        with Page(browser, base, MINI, b, problems, name) as row:
            for op in first:
                row.act(op, 120)
            want = box_and_time(row)
            for op in ("save", "mark", *other):
                row.act(op, 120)
            r[name] = [want, box_and_time(row)]
            if box_and_time(row) == want:
                row.bad(f"both runs show {want} (test setup)")
            for what, ops in (("restored", ["restore:0"]), ("bookmark", ["boot", "toend", "bmrestore"]), ("reloaded", ["reload", "restore:0"])):
                for op in ops:
                    row.act(op, 120)
                got = box_and_time(row)
                if got != want:
                    row.bad(f"{what}: the count box and the stepping time are {got}, saved {want}")
            if name == "a pause, then JIT":  # stepped back, the time is of that count too
                row.act("toend", 120)
                end = box_and_time(row)
                row.act("backn:500", 60)
                row.act("toend", 120)
                if box_and_time(row) != end:
                    row.bad(f"stepped back and forward: {box_and_time(row)}, at the end first {end}")


def foretold(row, what, r, quiet):
    """The count line while paused, against whether Continue leaves the run's way."""
    v = row.view()
    r[what] = [v["steps"], v["full"], v["count"]]
    if (ANOTHER in v["count"]) == quiet or (not quiet and "stays the same run" in v["count"]):
        row.bad(f"{what} at {v['steps']:,}: {v['count'][:500]!r}")
    return v


def wl_patch_ahead(browser, base, problems, r):
    """Stepped back before a hot patch, Continue makes it again (b41): the
    page says before that where the run becomes another one, and Save,
    which keeps nothing that is ahead, does not (b41b)."""
    with Page(browser, base, MINI, boot(speed="1000000", paused=1), problems, "a patch ahead") as row:
        for op in ("run:700", "stepn:1000"):
            row.act(op, 60)
        at = steps(row.page)
        row.page.evaluate(PATCH_JS)
        for op in ("stepn:2000", "count:off", "speed:full", "backn:2500"):
            row.act(op, 60)
        v = foretold(row, "stepped back before the patch", r, quiet=False)
        if f"hot-patched at {at:,}" not in v["count"] or "Continue" not in v["count"]:
            row.bad(f"the patch at {at:,} is ahead: {v['count'][:500]!r}")
        row.act("save", 60)
        row.act("toend", 120)
        end = row.view()
        r["end"] = [end["steps"], end["count"]]
        if f"This is another run than the untouched one from instruction {at:,} on" not in end["count"]:
            row.bad(f"the end of the patched run: {end['count'][:400]!r}")
        row.act("restore:0", 60)
        foretold(row, "a snapshot from before it", r, quiet=True)


def wl_back_from_end(browser, base, problems, r):
    """Stepped back from the JIT's end, Continue goes along its recording to
    that end (b42, b43, b43b, a28c): nothing makes another run, and the menu
    says that the JIT runs it."""
    for name, op in (("Back to", "backto:start_kernel"), ("Step back 100,000", "backn:100000"), ("Step back", "back")):
        with Page(browser, base, MINI, boot(count=0), problems, name) as row:
            row.act("toend", 120)
            end = shown(row)
            row.act(op, 60)
            v = foretold(row, name, r, quiet=True)
            if v["steps"] >= end["steps"]:
                row.bad(f"{op} from {end['steps']:,} went to {v['steps']:,} (test setup)")
            row.page.evaluate(RAN_HOOK_JS)
            row.act("toend", 120)
            ran = row.page.evaluate("window.RAN")
            r[name + ", ran"] = ran
            if "JIT" not in v["full"] or not ran["jit"]:
                row.bad(f"the menu said {v['full']!r}, Continue ran {ran}")
            if shown(row) != end:
                row.bad(f"Continue went to {shown(row)}, the run had ended at {end}")
            # The box over the screen cuts a long text: where it stopped comes first.
            show_tab(row.page, "debugger")
            r[name + ", said"] = said = row.page.inner_text("#dbg_status")
            if not said.startswith("Halted") or "Continue: forward" not in said:
                row.bad(f"after Continue to the recorded end: {said!r}")


def cut_replay(row, at, r, secs=120):
    """Replay this run, Pause (pressed inside the page) past count at and
    before the kernel entry; then Continue: it ends as it was recorded."""
    page = row.page
    recorded, before = steps(page), shown(row)
    show_tab(page, "snapshots")
    page.evaluate("document.getElementById('run_status').setAttribute('data-replay', '')")
    cut = page.evaluate(PRESS_JS, ["run_replay", at, 600000, False])
    still(page)
    v = row.view()
    r["paused in the replay"] = [cut, v["steps"], v["full"], v["count"]]
    if v["steps"] >= recorded or page.evaluate("MKB.stepper.sinceEntry") >= 0 or not page.evaluate("MKB.replayActive()"):
        row.bad(f"Pause at {cut} of the replay to {recorded:,}: at {v['steps']:,}, entry {page.evaluate('MKB.stepper.sinceEntry')} (test setup)")
        return
    if ANOTHER in v["count"]:
        row.bad(f"paused in a replay: {v['count'][:300]!r}")
    page.click("#dbg_continue")
    wait_for(lambda: page.evaluate("MKB.INPUT.replay.done"), secs, 0.1)
    still(page)
    show_tab(page, "snapshots")
    r["replayed"] = said = page.inner_text("#run_status")
    if page.get_attribute("#run_status", "data-replay") != "match" or steps(page) != recorded:
        row.bad(f"the replay ended at {steps(page):,} of {recorded:,}: {said!r}")
    got, line = shown(row), row.view()["count"]
    r["after it"] = line
    for k in ("rows", "entry", "steps", "irq0"):
        if got[k] != before[k]:
            row.bad(f"after the replay {k} is {got[k]!r}, in the recorded run {before[k]!r}")
    if ANOTHER in line:
        row.bad(f"after the replay: {line[:300]!r}")
    if ("JIT" in v["full"]) != (page.evaluate("MKB.stepper.way.hist.some((e) => e.kind === 'jit')")):
        row.bad(f"paused in the replay the menu said {v['full']!r}, the recording went on as {page.evaluate('MKB.stepper.way.hist')}")


def wl_replay_cut(browser, base, problems, r):
    """Pause, then Continue in a replay that is still before the kernel entry (k1)."""
    for name, b in (("JIT", boot(count=0)), ("counted", boot())):
        out = {}
        with Page(browser, base, MINI, b, problems, f"replay cut, {name}") as row:
            row.act("toend", 120)
            cut_replay(row, 300000, out)
        r[name] = out


# Pause, pressed where the JIT's loop yields next after n instructions. (A
# timer could miss the run, over in milliseconds, and wait for it for ever.)
JIT_PAUSE_JS = """(n) => { const c = MKB.emulator.v86.cpu, main = c.main_loop; let pressed = false;
  c.main_loop = function (...a) {
    if (!pressed && MKB.stepper.steps >= n) {
      pressed = true;
      queueMicrotask(() => document.getElementById('dbg_pause').click());
    }
    return main.apply(this, a); }; }"""
MODES_JS = "MKB.INPUT.log.filter((e) => e.mode).map((e) => [e.mode, e.at])"


def wl_replay_modes(browser, base, problems, r):
    """The JIT, a Step in the middle, the JIT again: the replay changes from
    the JIT to stepping at that count too, and ends as it was recorded."""
    with Page(browser, base, MINI, boot(count=0, paused=1), problems, "replay modes") as row:
        show_tab(row.page, "machine")
        row.page.evaluate(JIT_PAUSE_JS, 1450000)
        row.page.click("#dbg_continue")
        wait_for(lambda: row.page.evaluate("MKB.runState === 'paused' && MKB.stepper.steps > 0"), 60, 0.1)
        still(row.page)
        at = steps(row.page)
        row.act("stepn:1000", 60)
        row.act("toend", 120)
        want, modes = steps(row.page), row.page.evaluate(MODES_JS)
        r["recorded"] = [at, want, modes]
        if [m for m, _ in modes] != ["jit", "stepped", "jit"] or not modes[0][1] < modes[1][1] < want:
            row.bad(f"the run's modes are {modes}, paused at {at:,}, end {want:,} (test setup)")
            return
        show_tab(row.page, "snapshots")
        row.page.evaluate("""() => { window.SEEN = []; let was = ''; setInterval(() => {
            if (MKB.runState !== was) window.SEEN.push(was = MKB.runState); }, 0);
          document.getElementById('run_status').setAttribute('data-replay', ''); }""")
        row.page.click("#run_replay")
        wait_for(lambda: row.page.get_attribute("#run_status", "data-replay") in ("match", "differs", "error"), 120, 0.1)
        still(row.page)
        r["replayed"] = [steps(row.page), row.page.evaluate(MODES_JS), row.page.evaluate("window.SEEN"), row.page.inner_text("#run_status")]
        if row.page.get_attribute("#run_status", "data-replay") != "match" or steps(row.page) != want or row.page.evaluate(MODES_JS) != modes:
            row.bad(f"the replay of {modes} to {want:,}: {r['replayed']}")


def wl_no_debugger(browser, base, problems, r):
    """Without the debugger nothing says that no machine runs, a replay is
    refused and not left as running, a snapshot has no count (item 7)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=True, service_workers="block")
    try:
        with Page(browser, base, MINI, boot(count=0), problems, "the debugger on", ctx) as row:
            row.act("toend", 120)
            row.act("save", 60)
            if not row.save_file():
                row.bad("no run file (test setup)")
                return
            run_file = row.file
        page = ctx.new_page()
        page.route("**/v86.wasm*", no_exports)
        page.goto(f"{base}/index.html?kernel={MINI}&speed=full&count=0")
        page.wait_for_function("window.MKB && MKB.emulator && MKB.runState === 'jit' && !MKB.stepper", timeout=120000)
        page.wait_for_timeout(1000)
        bad = []
        r["tabs"] = no_debugger_texts(page, bad)
        # Code in the Page tab: why its paths may be missing.
        show_tab(page, "memory")
        open_page(page, 0x100)
        wait_for(lambda: page.locator("#listing .ins").count() > 5, 30, 0.2)
        page.wait_for_timeout(500)
        r["Page tab"] = [page.locator("#listing .ins").count(), page.inner_text("#tab-page")[:300] if page.locator("#tab-page").count() else ""]
        if r["Page tab"][0] <= 5:
            bad.append(f"the Page tab lists no code (test setup): {r['Page tab']}")
        # A line of the Source panel, its Run to button and its coverage.
        show_tab(page, "source")
        wait_for(lambda: page.get_attribute("#cov_tree", "data-state") == "ok", 60, 0.2)
        page.fill("#cov_filter", "exit.c")
        page.wait_for_timeout(600)
        page.click('#cov_tree .covrow[data-kind="file"][data-path="kernel/exit.c"] .covname')
        page.wait_for_timeout(2500)
        panel = page.evaluate("""() => { const p = document.querySelector('.srcpanel'); return [p.innerText,
          ...[...p.querySelectorAll('[title]')].map((e) => e.title)]; }""")
        r["Source panel"] = [t[:160] for t in panel if DEAD_RE.search(t)]
        if r["Source panel"] or not any("exit.c" in t for t in panel):
            bad.append(f"the Source panel says {r['Source panel']}")
        show_tab(page, "machine")
        r["clock line"] = page.evaluate("""() => [...document.querySelectorAll('#vclock, #guest_in')].map((e) => [e.id, e.textContent.trim(),
          !!e.getClientRects().length])""")
        for which, text, seen in r["clock line"]:
            if seen and text in ("", "?"):
                bad.append(f"{which} is shown with {text!r}")
        show_tab(page, "snapshots")
        page.set_input_files("#run_file", run_file)
        page.wait_for_timeout(4000)
        r["replay"] = [page.get_attribute("#run_status", "data-replay"), page.inner_text("#run_status")]
        if r["replay"][0] != "error" or "debugger" not in r["replay"][1]:
            bad.append(f"a replay without the debugger: {r['replay']}")
        page.click("#snap_save")
        wait_for(lambda: page.inner_text("#snap_status").startswith("Saved"), 60, 0.1)
        r["saved"] = page.inner_text("#snap_status")
        name = re.search(r"\((.*?)\): save_state", r["saved"])
        if not name or "not counted" not in name[1] or re.search(r"@[\d,]+", name[1]):
            bad.append(f"a snapshot of a machine that is not counted: {r['saved'][:200]!r}")
        # The debugger is there, and the replay's own boot comes without it.
        page.unroute("**/v86.wasm*")
        page.goto(f"{base}/index.html?kernel={MINI}&speed=full&count=0&paused=1")
        page.wait_for_function("window.MKB && MKB.stepper && MKB.runState === 'paused'", timeout=120000)
        page.route("**/v86.wasm*", no_exports)
        show_tab(page, "snapshots")
        page.set_input_files("#run_file", run_file)
        wait_for(lambda: page.evaluate("!MKB.stepper && MKB.runState === 'jit'"), 60, 0.1)
        page.wait_for_timeout(700)
        r["replay, lost there"] = [page.get_attribute("#run_status", "data-replay"), page.inner_text("#run_status")]
        if r["replay, lost there"][0] != "error" or "debugger" not in r["replay, lost there"][1]:
            bad.append(f"a replay whose boot has no debugger: {r['replay, lost there']}")
        problems += [f"no debugger: {x}" for x in bad]
    finally:
        ctx.close()


def unique_cells(row):
    return {x[0]: x[2] for x in row.view()["rows"] if x[2]}


def wl_unique(browser, base, problems, r):
    """The unique EIPs are those of a run stepped all the way; where the JIT
    ran some of it they are not known (0/8,171), not a part of them."""
    for name, b, ops, known in (
            ("JIT", boot(count=0), ["toend"], False),
            ("JIT from reset", boot(count=0, paused=1), ["toend"], False),
            ("one Step, then the JIT", boot(count=0, paused=1), ["step", "toend"], False),
            ("stepped", boot(), ["toend"], True)):
        with Page(browser, base, MINI, b, problems, name) as row:
            for op in ops:
                row.act(op, 120)
            r[name] = cells = unique_cells(row)
            for label, text in cells.items():
                if (text != "not known") != known:
                    row.bad(f"row {label!r} has {text!r} unique EIPs")
            row.act("save", 60)
            row.act("restore:0", 60)
            if not known and any(text != "not known" for text in unique_cells(row).values()):
                row.bad(f"restored: {unique_cells(row)}")
            tip = row.page.evaluate("""() => [...document.querySelectorAll('#counters th')].find((e) => e.textContent.startsWith('unique')).querySelector('.tip').dataset.tip""")
            if "JIT" not in tip:
                row.bad(f"the tip does not name the JIT: {tip!r}")


def wl_run_to_again(browser, base, problems, r):
    """After the page itself stopped at a function, a second Run to it knows
    that (item 9), also with the JIT, after Save and Restore; stepped back
    before the stop, it does not."""
    with Page(browser, base, MINI, boot(count=0), problems, "Run to again") as row:
        row.act("toend", 120)
        # Pause on the fast-forward, so that rest_init has not run yet.
        at = row.page.evaluate(PRESS_JS, ["boot", 200000, 60000, True])
        still(row.page)
        if not at or row.page.evaluate("MKB.stepper.sinceEntry") >= 0:
            row.bad(f"Pause at {at} did not hold the fast-forward (test setup)")
        row.booted(False)
        row.act("runto:rest_init", 120)
        at = steps(row.page)
        row.act("save", 60)

        def again(what, want):
            show_tab(row.page, "debugger")
            row.page.fill("#dbg_addr", "rest_init")
            row.page.evaluate("""() => { window.SAID = []; const look = () => {
                const e = document.getElementById('dbg_status'); if (e && SAID[SAID.length - 1] !== e.textContent) SAID.push(e.textContent); };
              new MutationObserver(look).observe(document.body, { childList: true, characterData: true, subtree: true }); }""")
            row.page.click("#dbg_runto")
            wait_for(lambda: any("Running to" in x for x in row.page.evaluate("window.SAID")), 5, 0.02)
            wait_for(lambda: row.page.evaluate(STOPPED_JS) or row.page.evaluate("MKB.runState === 'paused' && !MKB.ffActive"), 120, 0.1)
            still(row.page)
            said = [x for x in row.page.evaluate("window.SAID") if "Running to" in x or "not reached" in x]
            r[what] = said
            if any(("not known whether" in x) or (f"{at:,}" in x) != want for x in said) or not said:
                row.bad(f"{what}, stopped at {at:,} before: {said}")
        again("at once", True)
        row.act("restore:0", 60)
        again("restored", True)


def wl_restored_at_reset(browser, base, problems, r):
    """Stepped back to the reset vector from the end and saved there, the
    snapshot keeps the end ahead, and Continue after its Restore steps to it,
    though the boot's own run is the JIT's: the page said nothing before or
    at the stop, another one (rndway seed 6233)."""
    with Page(browser, base, MINI, boot(count=1, paused=1, fastforward=0, clock="100"), problems, "restored at the reset vector") as row:
        for op in ("count:off", "toend"):
            row.act(op, 120)
        untouched = shown(row)
        for op in ("backto:start_kernel", "save", "boot", "toend", "restore:-1"):
            row.act(op, 120)
        v = foretold(row, "restored at 0", r, quiet=False)
        if v["steps"] != 0 or v["box"]:
            row.bad(f"restored at {v['steps']:,}, count box {v['box']} (test setup)")
        row.page.evaluate(RAN_HOOK_JS)
        row.act("toend", 120)
        ran, end = row.page.evaluate("window.RAN"), row.view()
        r["ran, said"] = [ran, end["steps"], end["count"]]
        if ran["step"] and shown(row) != untouched and ANOTHER not in end["count"]:
            row.bad(f"stepped to {end['steps']:,} ({ran}), the untouched run ends at {untouched['steps']:,}: {end['count'][:300]!r}")


def wl_run_to_back(browser, base, problems, r):
    """Stepped back from the end, a Run to with the JIT goes another way to
    another end: none of what was recorded ahead comes back (rndway seed
    1153 of A3l: "panic, stopped" at 2,129,674 on a machine at 2,129,683)."""
    with Page(browser, base, MINI, boot(paused=1), problems, "Run to after a Step back") as row:
        row.act("toend", 120)
        first = shown(row)
        for op in ("backn:5000", "runto:rest_init"):
            row.act(op, 120)
        v = row.check("Run to", None)
        r["ends"] = [first["rows"].get("panic, stopped"), v["rows"][-2:], v["end"], v["count"][:300]]
        if v["steps"] == first["steps"]:
            row.bad(f"the Run to ended at {v['steps']:,} too (test setup)")


def wl_run_to_text(browser, base, problems, r):
    """Run to from the reset vector where nothing of it ran under the JIT:
    the count line does not say both that it was stepped and that a Run to
    ran the JIT (b46, a02), here and after Save and Restore."""
    with Page(browser, base, MINI, boot(paused=1, count=0), problems, "Run to from reset") as row:
        for op in ("runto:start_kernel", "save", "restore:0"):
            row.act(op, 120)
            v = row.view()
            r[op] = v["count"]
            if "instructions stepped" in v["count"] and "with the JIT" in v["count"]:
                row.bad(f"after {op}: {v['count'][:400]!r}")
        show_tab(row.page, "snapshots")
        r["run box"] = said = row.page.inner_text("#run_text")
        if "breakpoints" in said:
            row.bad(f"no breakpoint was used: {said[:300]!r}")


def prompt_back(row, n, want, r):
    """Stepped back n from the JIT's prompt, Continue stops at the prompt again."""
    row.stop(2400)
    if steps(row.page) != want:
        row.bad(f"the prompt is at {steps(row.page):,}, want {want:,}")
    before = shown(row)
    for how in ("Step back", "Step back again"):
        row.act(f"backn:{n}", 300)
        v = foretold(row, f"{how} {n:,}", r, quiet=True)
        if v["steps"] >= want or "JIT" not in v["full"]:
            row.bad(f"{how} {n:,}: at {v['steps']:,}, the menu says {v['full']!r}")
        show_tab(row.page, "machine")
        row.page.click("#dbg_continue")
        row.page.wait_for_timeout(1500)
        if not wait_for(lambda: row.page.evaluate(STOPPED_JS), 20, 0.1) or not still(row.page, 5) or shown(row) != before:
            row.bad(f"{how} {n:,}, Continue: {row.page.evaluate('[MKB.runState, MKB.stepper.steps]')}, the prompt is at {want:,}")
            return
        text = row.page.inner_text("#vm_reason")
        r[f"{how} {n:,}, stopped"] = text
        # Run forward with the JIT, how it got there comes after that; stepped there, the text is the prompt's alone.
        if text != "at the (initramfs) prompt" and not text.startswith("At the (initramfs) prompt. Continue: forward"):
            row.bad(f"stopped at the prompt, the screen says {text!r}")


def wd_prompt_back(browser, base, problems, r):
    """Continue stops at the recorded prompt, wherever before it the step
    back went: in what was stepped to it and in what the JIT ran."""
    with Page(browser, base, DEBIAN, boot(count=0), problems, "Debian clang, back from the prompt") as row:
        prompt_back(row, 1000, 1508693176, r)
        prompt_back(row, 200000, 1508693176, r)
    with Page(browser, base, INITRD_DEBIAN, boot(count=0), problems, "Debian+initrd, back from the prompt") as row:
        prompt_back(row, 1000, 3495773286, r)


def wd_replay_cut(browser, base, problems, r):
    """k1: the JIT's replay paused on the fast-forward, on both Debians."""
    for kernel, at, cut in ((DEBIAN, 700e6, 100e6), (INITRD_DEBIAN, 2400e6, 900e6)):
        out = {}
        with Page(browser, base, kernel, boot(count=0), problems, f"replay cut, {kernel}") as row:
            row.act(f"pauseat:{at:.0f}", 900)
            cut_replay(row, cut, out, 900)
        r[kernel] = out


def wd_stepped_text(browser, base, problems, r):
    """Debian's fast-forward runs the JIT (the minified kernel's is stepped
    again from its slice's start): stepped from the entry and then at full
    speed, the page said that it was stepped so far (rndway_debian seed 5)."""
    with Page(browser, base, DEBIAN, boot(speed="10000000", count=0), problems, "stepped after the fast-forward") as row:
        page = row.page
        if not wait_for(lambda: page.evaluate("MKB.stepper.sinceEntry >= 0 && !MKB.ffActive && MKB.runState === 'stepped'"), 300, 0.05):
            row.bad(f"not stepped from the entry: {page.evaluate('[MKB.runState, MKB.stepper.steps, MKB.stepper.sinceEntry]')} (test setup)")
            return
        page.click("#dbg_pause")
        still(page)
        row.act("speed:full", 60)
        v = row.view()
        r["full speed"] = [v["steps"], v["full"], v["count"]]
        if not page.evaluate("MKB.stepper.jitBeforeEntry") or "Full speed steps this run on" not in v["count"]:
            row.bad(f"the fast-forward ran no JIT, or the page does not say that it steps on: {v['count']!r} (test setup)")
        if "stepped so far" in v["count"] or "stepped since the fast-forward with the JIT" not in v["count"]:
            row.bad(f"the JIT ran it up to the entry, the page says {v['count']!r}")


def suite_willrun(ctx):
    return run_cases(ctx, "willrun", (wl_same_size, wl_slow_bookmark, wl_no_crypto, wl_box_time, wl_keys, wl_patch_ahead, wl_back_from_end, wl_replay_cut,
                                      wl_replay_modes, wl_no_debugger, wl_unique, wl_run_to_again, wl_restored_at_reset, wl_run_to_back, wl_run_to_text))


def suite_willrun_debian(ctx):
    # (Debian's boots under coverage take about 20 times as long: site/jscov.py.)
    jscov.hold()
    try:
        return run_cases(ctx, "willrun_debian", (wd_prompt_back, wd_replay_cut, wd_stepped_text))
    finally:
        jscov.release()
