"""Suite bmapply's cases of when a reason is said and what a button
promises (plan A3o; bmapply.py runs them): the list after a replay's boot,
a switch whose kernel comes after it expired, Switch buttons that cannot
open their bookmark, and a Restore pressed while a step back is running."""

import re

from tests.browser.bmapply import RAM32, click_row, import_marks, mark, opened, pick_initrd, row, status, step_n
from tests.browser.bmfollow import booted, file_of, HEAD_JS, pause, SW_TITLE_JS
from tests.browser.common import bm_open_list, show_tab, snap_rows, wait_for
from tests.browser.hprun import MINI
from tests.browser.rndops import initrd_file
from tests.browser.ways import still


def fo_replaydbg(browser, base, problems, r):
    """A3o item 2 (verifier j6.log a10b-a10d): the minified Linux paused at
    about 1.42 M, a position with its snapshot, its Replay: after the replay
    the row does not say the debugger is off, which it is not (ae79bce16:
    "Replay cannot run here: the debugger is off (it did not start)", drawn
    while the replay's boot had no debugger yet). Also with that kernel
    loaded from disk."""
    for disk in (False, True):
        tag = "from disk" if disk else "listed"
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
        try:
            page = ctx.new_page()
            opened(page, f"{base}/index.html?kernel={MINI}&paused=1&speed=100000", MINI)
            if disk:
                show_tab(page, "machine")
                booted(page, lambda: page.set_input_files("#file", file_of(base, f"kernels/{MINI}/bzImage", "bzImage")))
            show_tab(page, "machine")
            page.click("#dbg_continue")
            wait_for(lambda: page.evaluate("MKB.stepper.steps") > 1_420_000, 120, 0.05)
            pause(page)
            b = mark(page, "m1", True)
            click_row(page, b, "bmreplay")
            show_tab(page, "snapshots")
            wait_for(lambda: re.search(r"Replay matched|Replay differs|Cannot replay", page.inner_text("#run_status")), 120, 0.2)
            still(page)
            got = row(page, b)
            title = page.evaluate(f"document.querySelector('#bm_list .bmrow[data-id=\"{b['id']}\"] .bmreplay').title")
            r[tag] = [page.inner_text("#run_status")[:120], page.evaluate("MKB.noDebugger()"), got, title]
            if "debugger is off" in got["why"] or "debugger is off" in title or page.evaluate("MKB.noDebugger()"):
                problems.append(f"{tag}: after the replay the row says {got['why']!r}, Replay's title {title!r}, noDebugger {page.evaluate('MKB.noDebugger()')!r}")
        finally:
            ctx.close()


def fo_expire(browser, base, problems, r):
    """A3o item 4 (verifier j4.log a6e): a Switch to the minified Linux
    whose bzImage does not come before the jump expires (120 s): when it
    comes later, the page stays on hello, as the URL and the note say
    (ae79bce16: the minified Linux booted under ?kernel=hello and a note
    that the bookmark was not opened)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel={MINI}&speed=100000", MINI)
        wait_for(lambda: page.evaluate("MKB.stepper.steps") > 200_000, 120, 0.05)
        pause(page)
        b = mark(page, "late", False)
        opened(page, f"{base}/index.html?kernel=hello&paused=1", "hello")
        held = []
        page.route(f"**/kernels/{MINI}/bzImage*", lambda route: held.append(route))
        click_row(page, b, "bmswitch")
        wait_for(lambda: page.evaluate("1") and held, 30, 0.1)
        ok = wait_for(lambda: "was not opened" in status(page), 150, 0.5)
        state = "[MKB.image.name, location.search, (document.getElementById('status') || {}).textContent, (document.getElementById('kernel') || {}).value]"
        r["expired"] = [status(page), page.evaluate(state)]
        if not ok:
            problems.append(f"the switch did not expire: {r['expired']}")
        for route in held:
            route.continue_()
        page.wait_for_timeout(20000)
        got = page.evaluate(state)
        r["after its bzImage came"] = [status(page), got]
        if got[0] != "hello" or "kernel=hello" not in got[1] or "Fetching" in got[2] or got[3] != "hello":
            problems.append(f"after the expired switch's bzImage came: {r['after its bzImage came']} (want hello in the page, the URL, the status and the Kernel menu)")
    finally:
        ctx.close()


def fo_promise(browser, base, problems, r):
    """A3o item 5: a Switch that cannot open its bookmark says so before it
    is pressed. A rebuilt kernel's bookmark on hello-os: the row says why,
    and the Switch's title gives it (ae79bce16: no reason, "Load hello
    (rebuilt here) ... and go to this bookmark"). hello with same.img A, a
    snapshot, then same.img B: the Snapshots tab's Switch does not promise
    that the snapshot can be restored then (ae79bce16: "...; then this
    snapshot can be restored")."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello-os&paused=1", "hello-os")
        label = "build 1 of hello (made here at 10:00:00 from your boot/hello.c)"
        rb = {"id": "brb", "name": "rebuilt", "kind": "code", "t": {"pa": 0x100000}, "kernel": "hello (rebuilt here)",
              "kernelKey": "sha256:" + "1" * 64, "build": label}
        import_marks(page, [rb])
        got = row(page, rb)
        title = page.evaluate(SW_TITLE_JS, rb["id"])
        r["rebuilt"] = [got, title]
        if not got or "rebuild and boot with that build's edits" not in got["why"].lower() or not title or "rebuild and boot" not in title.lower():
            problems.append(f"the row of a rebuilt kernel's bookmark on hello-os: {r['rebuilt']} (want the reason in the row and the Switch's title)")
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        pick_initrd(page, initrd_file("A"))
        still(page)
        step_n(page, 3000)
        mark(page, "file A", True)
        pick_initrd(page, initrd_file("B"))
        still(page)
        show_tab(page, "snapshots")
        wait_for(lambda: len(snap_rows(page)["rows"]) == 1, 10)
        title = page.evaluate("(document.querySelector('#snapshots tbody tr button.snapswitch') || {}).title || ''")
        r["snapshots tab switch"] = title
        if "can be restored" in title or "had other bytes" not in title:
            problems.append(f"the Snapshots tab's Switch with another same.img promises {title!r} (want the reason it cannot open it)")
        # A3o item 3: the rebuilt kernel's bookmark here (hello + same.img): another build and another initrd, as its heading says.
        import_marks(page, [{**rb, "id": "brb2", "name": "rebuilt, here"}])
        bm_open_list(page, False)
        head = page.evaluate(HEAD_JS, "brb2")
        r["rebuilt here heading"] = head
        if head != "For another build of hello with another initrd":
            problems.append(f"the rebuilt kernel's bookmark seen on hello + same.img is listed under {head!r} (want another build, another initrd)")
    finally:
        ctx.close()


# Step back n pressed; once its progress shows, the row's Restore pressed (the menu open): what each saw.
PRESS_DURING_JS = """async (id) => { const st = () => document.getElementById('dbg_status').textContent, t0 = performance.now();
  document.getElementById('dbg_backn').click();
  while (!st().includes('Stepping back... at')) { if (performance.now() - t0 > 60000) return null; await new Promise((r) => setTimeout(r, 10)); }
  const before = [MKB.REV.busy, st(), MKB.stepper.steps], btn = document.querySelector('#bm_list .bmrow[data-id="' + id + '"] .bmrestore');
  const rect = btn.getBoundingClientRect();
  btn.click();
  return { before, visible: rect.width > 0 && !document.getElementById('runbadge_menu').hidden, after: [MKB.REV.busy, st(),
    document.getElementById('bm_status').textContent] }; }"""


def fo_backrace(browser, base, problems, r):
    """A3o item 6: a Restore pressed while a step back is running (its
    progress shown, "Stepping back... at"; 2.5 M instructions run again
    with the CPU slowed 20 times, so it runs for seconds): the Restore says
    it waits, and the step back ends
    where it was going. The step back is running when Restore is pressed:
    the test fails when it was not (bmapply's ba_race presses both in one
    task, before the step back's first slice)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        # (Checkpoints 4 M instructions apart: a step back of 10 from about 3.9 M runs
        # 2.5 M again from the one at the kernel entry.)
        opened(page, f"{base}/index.html?kernel={MINI}&speed=1000000&mem={RAM32}&revk=4000000", MINI)
        wait_for(lambda: page.evaluate("MKB.stepper.steps") > 3_900_000, 120, 0.05)
        pause(page)
        at = page.evaluate("MKB.stepper.steps")
        b = mark(page, "during", True)
        show_tab(page, "debugger")
        page.fill("#dbg_n", "10")
        bm_open_list(page, False)
        cdp = ctx.new_cdp_session(page)
        cdp.send("Emulation.setCPUThrottlingRate", {"rate": 20})
        # (The presses as clicks in the page: a click from outside is slower
        # than the step back under the throttle, and a press outside the
        # menu would close it.)
        got = page.evaluate(PRESS_DURING_JS, b["id"])
        cdp.send("Emulation.setCPUThrottlingRate", {"rate": 1})
        wait_for(lambda: not page.evaluate("MKB.REV.busy || MKB.REV.restoring"), 300, 0.2)
        page.wait_for_timeout(1000)
        r["at the press"] = got
        r["end"] = [status(page), page.evaluate("MKB.stepper.steps"), at]
        if not got or not got["before"][0] or "Stepping back... at" not in got["before"][1] or not got["visible"]:
            problems.append(f"the step back was not running when Restore was pressed, or Restore was not in view: {got}")
        if "was not restored: a step back is running" not in status(page) or page.evaluate("MKB.stepper.steps") != at - 10:
            problems.append(f"Restore during a step back: {r['end']} (want the Restore refused, the machine at {at - 10:,})")
    finally:
        ctx.close()


WHEN_CASES = (fo_replaydbg, fo_expire, fo_promise, fo_backrace)
