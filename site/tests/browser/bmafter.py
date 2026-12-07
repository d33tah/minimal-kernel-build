"""Suite bmapply's cases of plan A3r (bmapply.py runs them): a replay's
settings after its boot, the kernel a Switch loads for a bzImage from disk
with a listed kernel's bytes and what such a file runs without, the
Snapshots tab's status after a row's Switch at 844x390, a reload after an
initrd from disk, the Switch of a bookmark made on the JIT, and Restore
during a replay."""

from urllib.parse import parse_qs

import jscov
from tests.browser.bmapply import RUNNING, click_row, mark, opened, pick_initrd, row, status, step_n
from tests.browser.bmcarry import picked
from tests.browser.bmentry import DEB, MACHINE_JS, reloaded
from tests.browser.bmfollow import booted, file_of, pause, replayed, restored
from tests.browser.common import bm_open_list, show_tab, snap_click, wait_for
from tests.browser.hprun import MINI
from tests.browser.rndops import initrd_file

# The settings a boot reads: the controls, the RTC start, the seed and the panic budget.
SETS_JS = """() => ({ clock: document.getElementById('clock_mips').value, count: document.getElementById('count').checked,
  speed: MKB.prefSpeed, rtc: new Date(MKB.GUEST.rtcStart).toISOString(), seed: MKB.GUEST.seed,
  panic: MKB.stepper ? MKB.stepper.panicBudget : null })"""
# Instructions stepped past the kernel entry (sinceEntry: the count where it entered) are more than n.
PAST_JS = "(n) => !!MKB.stepper && MKB.stepper.sinceEntry > 0 && MKB.stepper.steps - MKB.stepper.sinceEntry > n"
RUN_URL ="paused=1&speed=100000&mips=100&count=0&rtc=2030-01-01T00:00:00.000Z&seed=7&panicbudget=3000000"
RUN_SETS = {"clock": "100", "count": False, "speed": "100000", "rtc": "2030-01-01T00:00:00.000Z", "seed": 7, "panic": 3000000}
RUN_KEYS = ("mips", "count", "rtc", "seed", "panicbudget", "paused")
# A bookmark row's text, its Switch's title and label.
ROW_TEXT_JS = """(id) => { const l = document.querySelector('#bm_list .bmrow[data-id="' + id + '"]'), s = l && l.querySelector('.bmswitch');
  return l ? [l.querySelector('.bmwhat').textContent, s ? s.title : null, s ? s.getAttribute('aria-label') : null] : null; }"""
SNAP_SW_JS = """(id) => { const b = document.querySelector("#snapshots tr[data-id='" + id + "'] button.snapswitch"); return b ? [b.textContent, b.title] : null; }"""
# Where the Snapshots tab's status line is, and the sticky header's bottom.
STATUS_RECT_JS = """() => { const s = document.getElementById('snap_status').getBoundingClientRect();
  return { top: Math.round(s.top), bottom: Math.round(s.bottom), head: Math.round(document.querySelector('.top').getBoundingClientRect().bottom),
    height: innerHeight, text: document.getElementById('snap_status').textContent.slice(0, 160) }; }"""


def sets(page):
    return page.evaluate(SETS_JS)


def ra_settings(browser, base, problems, r):
    """A3r item 1 (verifier j2 q7-carry, j4 q7-mix2): a run of the minified
    Linux made at 100/µs, 100k/s, count off, RTC 2030, seed 7, panic budget
    3 M, bookmarked and replayed from hello-os at full speed. The replay
    boots with those; a Kernel menu pick after it and a reload boot with what
    hello-os's page had; a reload right after a replay boots with the
    replay's settings, and the next pick with the page's again, keeping a
    clock the person picked meanwhile (bd7014002: every later pick and reload
    booted with the replay's settings)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel={MINI}&{RUN_URL}", MINI)
        page.click("#dbg_continue")
        wait_for(lambda: page.evaluate(PAST_JS, 5000), 120, 0.05)
        pause(page)
        b = mark(page, "settings run", False)
        opened(page, f"{base}/index.html?kernel=hello-os&speed=full", "hello-os")
        fresh = sets(page)
        r["fresh"] = fresh
        checks = []
        replayed(page, b, problems, "replay", r)
        checks.append(("the replay's boot", RUN_SETS))
        r[checks[-1][0]] = [sets(page), page.url.split("?")[-1]]
        picked(page, "hello-os")
        checks.append(("hello-os picked after the replay", fresh))
        r[checks[-1][0]] = [sets(page), page.url.split("?")[-1]]
        reloaded(page, "hello-os")
        checks.append(("then reloaded", fresh))
        r[checks[-1][0]] = [sets(page), page.url.split("?")[-1]]
        replayed(page, b, problems, "replay 2", r)
        reloaded(page, MINI)
        checks.append(("a reload right after the replay", RUN_SETS))
        r[checks[-1][0]] = [sets(page), page.url.split("?")[-1]]
        show_tab(page, "machine")
        page.select_option("#clock_mips", "1000")
        picked(page, "hello")
        checks.append(("hello picked after that, with the clock 1000 picked", {**fresh, "clock": "1000"}))
        r[checks[-1][0]] = [sets(page), page.url.split("?")[-1]]
        for what, want in checks:
            got = r[what][0]
            bad = {k: got.get(k) for k in want if got.get(k) != want[k]}
            if bad:
                problems.append(f"{what}: {bad} (want {[want[k] for k in bad]}; URL {r[what][1]})")
            left = [k for k in RUN_KEYS if k in parse_qs(r[what][1])] if want is not RUN_SETS else []
            if left:
                problems.append(f"{what}: the URL keeps the replay's {left}: {r[what][1]}")
    finally:
        ctx.close()


def ra_nosession(browser, base, problems, r):
    """A3r item 1 without sessionStorage (blocked site data: reading it
    throws): the page boots, a replay of hello at 100/µs matches, and a
    Kernel menu pick after it boots at the page's clock."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    ctx.add_init_script("Object.defineProperty(window, 'sessionStorage', { get() { throw new DOMException('blocked', 'SecurityError'); } });")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=100", "hello")
        step_n(page, 2000)
        b = mark(page, "no session storage", False)
        opened(page, f"{base}/index.html?kernel=hello-os&paused=1", "hello-os")
        replayed(page, b, problems, "no session storage", r)
        r["replayed clock"] = sets(page)["clock"]
        picked(page, "hello-os")
        r["picked clock"] = sets(page)["clock"]
        if [r["replayed clock"], r["picked clock"]] != ["100", "10"]:
            problems.append(f"without sessionStorage: the replay's clock {r['replayed clock']!r}, then a pick's {r['picked clock']!r} (want '100', '10')")
    finally:
        ctx.close()


def ra_diskname(browser, base, problems, r):
    """A3r item 2 (verifier x2-disksw): a position with its snapshot of a
    bzImage from disk with a listed kernel's bytes (hello's as a file called
    hello, the minified Linux's as mini.bin), seen on another kernel: the row
    names the kernel its Switch loads, the Switch's title and label and the
    Snapshots tab's Switch name it, and the Switch loads it (bd7014002:
    "Load hello (from disk) ...", "Load mini.bin ...", "· mini.bin")."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        for kernel, fname, other in (("hello", "hello", "hello-os"), (MINI, "mini.bin", "hello")):
            opened(page, f"{base}/index.html?kernel={kernel}&paused=1&mips=10", kernel)
            booted(page, lambda: page.set_input_files("#file", file_of(base, f"kernels/{kernel}/bzImage", fname)))
            pause(page)
            b = mark(page, fname + " from disk", True)
            opened(page, f"{base}/index.html?kernel={other}&paused=1&mips=10", other)
            bm_open_list(page, False)
            got = page.evaluate(ROW_TEXT_JS, b["id"])
            show_tab(page, "snapshots")
            wait_for(lambda: page.evaluate(SNAP_SW_JS, b["t"]["snap"]), 20)
            snap = page.evaluate(SNAP_SW_JS, b["t"]["snap"])
            r[fname + " on " + other] = [got, snap]
            texts = {"row": got and got[0], "Switch title": got and got[1], "Switch label": got and got[2],
                     "Snapshots tab Switch": snap and snap[0], "its title": snap and snap[1]}
            # (The file's own name as the page shows it, and the bookmark's name, do not count.)
            shown = "hello (from disk)" if fname == "hello" else fname
            for what, text in texts.items():
                if not text or kernel not in text.replace(fname + " from disk", "").replace(shown, ""):
                    problems.append(f"{fname} ({kernel}'s bytes) seen on {other}, {what}: {text!r} (want it to name {kernel})")
            if got and got[1] and not got[1].startswith("Load " + kernel + " "):
                problems.append(f"{fname} seen on {other}, the Switch's title: {got[1]!r} (want \"Load {kernel} ...\")")
            booted(page, lambda: click_row(page, b, "bmswitch"))
            wait_for(lambda: not page.evaluate("MKB.BM.pending"), 60)
            r[fname + " switched"] = page.evaluate("MKB.image.name")
            if r[fname + " switched"] != kernel:
                problems.append(f"{fname}'s Switch on {other} loaded {r[fname + ' switched']!r} (want {kernel})")
    finally:
        ctx.close()


def ra_diskdebug(browser, base, problems, r):
    """A3r item 3 (verifier q8-exact): a bzImage from disk with a listed
    kernel's bytes runs without its symbols, DWARF and source: the Machine
    tab and the Debugger's reason say to pick that kernel in the Kernel menu,
    and picking it there runs it with them. A file of other bytes keeps the
    reason to import its vmlinux (bd7014002: "import its unstripped vmlinux"
    for hello's bytes too, and no word in the Machine tab)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello-os&paused=1&mips=10", "hello-os")
        booted(page, lambda: page.set_input_files("#file", file_of(base, "kernels/hello/bzImage", "hello")))
        note = page.text_content("#pwa_notes") or ""
        r["hello's bytes"] = [note, page.evaluate("MKB.DBG.why"), page.evaluate("MKB.image.name")]
        for what, text in (("the Machine tab", note), ("the Debugger's reason", r["hello's bytes"][1])):
            if "pick hello in the Kernel menu" not in text:
                problems.append(f"hello's bytes from disk, {what}: {text!r} (want it to say to pick hello in the Kernel menu)")
        booted(page, lambda: page.select_option("#kernel", "hello"))
        page.wait_for_function(RUNNING, arg="hello", timeout=120000)
        r["picked"] = [page.evaluate("MKB.image.name"), page.evaluate("!!MKB.symbols"), page.evaluate("MKB.DBG.mode"),
                       page.text_content("#pwa_notes") or ""]
        if r["picked"][:2] != ["hello", True] or "has the bytes" in r["picked"][3]:
            problems.append(f"hello picked in the Kernel menu as said: {r['picked']} (want hello with its symbols, the note gone)")
        other = file_of(base, "kernels/hello-os/bzImage", "mine.bin")
        other["buffer"] += bytes(16)
        booted(page, lambda: page.set_input_files("#file", other))
        r["other bytes"] = [page.text_content("#pwa_notes") or "", page.evaluate("MKB.DBG.why")]
        if "has the bytes" in r["other bytes"][0] or "import its unstripped vmlinux" not in r["other bytes"][1]:
            problems.append(f"a bzImage from disk of no listed kernel's bytes: {r['other bytes']} (want no note, the reason to import its vmlinux)")
    finally:
        ctx.close()


def ra_snapstatus(browser, base, problems, r):
    """A3r item 4 (verifier j4 x4): at 844x390, light and dark, the
    Snapshots tab's row Switch of hello's snapshot seen on hello-os: its
    status line ("Switched to hello ...") is in view below the sticky header
    (bd7014002: scrolled under the header, top -84)."""
    for scheme in ("light", "dark"):
        ctx = browser.new_context(viewport={"width": 844, "height": 390}, device_scale_factor=2, is_mobile=True, has_touch=True,
                                  color_scheme=scheme, service_workers="block")
        try:
            page = ctx.new_page()
            opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
            step_n(page, 2000)
            show_tab(page, "snapshots")
            snap_click(page, "#snap_save", True)
            wait_for(lambda: page.evaluate("MKB.snapshots.length === 1 && MKB.snapshots[0].where === 'stored'"), 60)
            sid = page.evaluate("MKB.snapshots[0].id")
            opened(page, f"{base}/index.html?kernel=hello-os&paused=1&mips=10", "hello-os")
            show_tab(page, "snapshots")
            sel = f"#snapshots tr[data-id='{sid}'] button.snapswitch"
            wait_for(lambda: page.locator(sel).count() > 0, 20)
            booted(page, lambda: snap_click(page, sel, True))
            wait_for(lambda: (page.text_content("#snap_status") or "").startswith("Switched to hello"), 60)
            page.wait_for_timeout(800)
            got = page.evaluate(STATUS_RECT_JS)
            r[scheme] = got
            if not got["text"].startswith("Switched to hello") or got["top"] < got["head"] - 1 or got["bottom"] > got["height"] + 1:
                problems.append(f"{scheme}: after the row's Switch the status line is at {got} (want it below the header, in view)")
        finally:
            ctx.close()


def ra_initrd(browser, base, problems, r):
    """A3r item 5 (verifier j4): an initrd from disk picked, then a reload:
    the reload cannot pick the file again, and the Machine tab says so
    (bd7014002: it booted at the initrd's RAM without it and without a
    word); the note goes with the next boot."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    a = initrd_file("A")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        pick_initrd(page, a)
        r["picked"] = [page.evaluate(MACHINE_JS), page.url.split("?")[-1]]
        reloaded(page, "hello")
        note = page.text_content("#pwa_notes") or ""
        r["reloaded"] = [page.evaluate(MACHINE_JS), note]
        if "same.img" not in note or "reload" not in note:
            problems.append(f"after a reload the initrd same.img picked from disk is gone: {r['reloaded']} (want the Machine tab to say so)")
        pick_initrd(page, a)
        r["picked again"] = [page.evaluate(MACHINE_JS), page.text_content("#pwa_notes") or ""]
        if "same.img" in r["picked again"][1]:
            problems.append(f"the note stays after same.img is picked again: {r['picked again']}")
    finally:
        ctx.close()


def ra_jitswitch(browser, base, problems, r):
    """A3r item 6 (not tested before: the verifier's driver failed): a
    position with its snapshot of the minified Linux made on the JIT (full
    speed, count off), seen on hello: its Switch loads the minified Linux,
    Restore restores and Replay matches."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel={MINI}&speed=full&count=0", MINI)
        wait_for(lambda: page.evaluate("MKB.stepper.sinceEntry > 0 && !MKB.ffActive"), 300, 0.05)
        pause(page)
        at = page.evaluate("MKB.stepper.steps")
        r["made"] = [at, page.evaluate("MKB.stepper.way.hist.map((h) => h.kind)")]
        b = mark(page, "on the JIT", True)
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        got = row(page, b)
        r["row"] = got
        if not got or got["sw"] != "on":
            problems.append(f"the JIT-made bookmark on hello: {got} (want its Switch)")
            return
        booted(page, lambda: click_row(page, b, "bmswitch"))
        wait_for(lambda: not page.evaluate("MKB.BM.pending"), 120)
        r["switched"] = page.evaluate(MACHINE_JS)
        if r["switched"][0] != MINI:
            problems.append(f"the Switch loaded {r['switched']} (want {MINI})")
        restored(page, b, at, problems, "JIT", r)
        replayed(page, b, problems, "JIT", r)
    finally:
        ctx.close()


def ra_replayrestore(browser, base, problems, r):
    """A3r item 6 (replay.js inputRestore; by hand only before): a position
    with its snapshot of debian-6.1-686 made on the JIT seconds past its
    kernel entry; its Replay pressed, and while the replay runs on the JIT
    past the entry, its Restore: the replay stops and says so, and the
    machine is at the snapshot's count. (A minified Linux run's replay is
    over within a frame: stepped parts go at full stepping speed.)"""
    jscov.hold()  # Debian's boots (under coverage about 20 times slower)
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel={DEB}&speed=full&count=0", DEB)
        wait_for(lambda: page.evaluate("MKB.stepper.sinceEntry > 0 && !MKB.ffActive"), 900, 0.1)
        page.wait_for_timeout(5000)
        pause(page)
        at = page.evaluate("MKB.stepper.steps")
        b = mark(page, "replayed and restored", True)
        wait_for(lambda: page.evaluate("(id) => (MKB.snapshots.find((s) => s.id === id) || {}).where === 'stored'", b["t"]["snap"]), 60)
        r["made"] = [at, page.evaluate("MKB.stepper.sinceEntry")]
        click_row(page, b, "bmreplay")
        ok = wait_for(lambda: page.evaluate("MKB.replayActive() && !!MKB.stepper && MKB.stepper.sinceEntry > 0 && !MKB.ffActive"), 600, 0.05)
        r["replaying"] = [ok, page.evaluate("MKB.stepper && MKB.stepper.steps")]
        if not ok:
            problems.append(f"the replay was not seen running past the kernel entry: {r['replaying']} (test setup)")
            return
        # (Coverage from here on: inputRestore's lines are what this case is for.)
        jscov.release()
        click_row(page, b, "bmrestore")
        # (The machine was running: it runs on from the snapshot.)
        ok = wait_for(lambda: status(page).startswith("Restored"), 120)
        show_tab(page, "snapshots")
        run = page.inner_text("#run_status")
        r["restored"] = [status(page), page.evaluate("MKB.stepper.steps"), run[:200], page.evaluate("MKB.replayActive()")]
        if not ok or run != f"Replay stopped by a snapshot restore at instruction {at:,}." or r["restored"][3] or r["restored"][1] < at:
            problems.append(f"Restore during the replay: {r['restored']} (want restored at {at:,}, the replay stopped and saying so)")
    finally:
        ctx.close()
        jscov.release()


AFTER_CASES = (ra_settings, ra_nosession, ra_diskname, ra_diskdebug, ra_snapstatus, ra_initrd, ra_jitswitch, ra_replayrestore)
