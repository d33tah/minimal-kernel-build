"""Browser test suite bmapply (test_browser.py --suites): a bookmark's
Restore, Replay, Switch and link either do what they say or say why not, in
the bookmarks list where they were pressed (plan A3m). Driven with the
page's own controls; bookmarks of other kernels and runs come in through
Import and links, as a user's would."""

import base64
import json
import os
import pathlib
import tempfile
import time

from playwright.sync_api import Error as PlaywrightError

from tests.browser.bookmarks import BM_STORAGE_JS
from tests.browser.common import BM_NOTE_JS, bm_open_list, bm_state, show_tab, snap_click, snap_rows, wait_for
from tests.browser.hprun import MINI
from tests.browser.rndnodbg import no_exports
from tests.browser.rndops import initrd_file
from tests.browser.ways import still
from tests.browser.wholerun import run_cases

RAM32 = 33554432
# A bookmark row as the list shows it.
ROW_JS = """(id) => { const l = document.querySelector('#bm_list .bmrow[data-id="' + id + '"]'); if (!l) return null;
  const b = (c) => { const x = l.querySelector('.' + c); return x ? (x.disabled ? 'off' : 'on') : 'none'; };
  const w = l.querySelector('.bmwhy'), r = l.querySelector('.bmrestore');
  return { group: l.dataset.group, restore: b('bmrestore'), replay: b('bmreplay'), sw: b('bmswitch'),
    why: w && w.getClientRects().length ? w.textContent : '', title: r ? r.title : '' }; }"""
# The note under the list is inside the menu's visible part (and the menu inside the window), over no other control
# of the menu (A3v): common.py BM_NOTE_JS, as [ok, where].
IN_MENU_JS = "() => { const g = (" + BM_NOTE_JS + ")(); return [!!g && g.ok, g]; }"
RUNNING = "(n) => window.MKB && MKB.stepper && MKB.image && MKB.image.name === n && MKB.runState !== 'off' && MKB.emuReady"


def status(page):
    return page.text_content("#bm_status") or ""


def shown_status(page):
    """The note under the list, where it can be read now."""
    return status(page) if page.is_visible("#bm_list") and page.is_visible("#bm_status") else ""


def row(page, b):
    bm_open_list(page, False)
    return page.evaluate(ROW_JS, b["id"])


def opened(page, url, kernel):
    page.goto(url)
    page.wait_for_function(RUNNING, arg=kernel, timeout=300000)
    show_tab(page, "machine")


PAUSE_STUCK_JS = "() => MKB.runState !== 'paused' && MKB.runState !== 'off' && !MKB.REV.busy && !MKB.ffActive && document.getElementById('dbg_pause').disabled"


def pause(page):
    """The Machine tab's Pause, and the machine still after it. A3zb: one that does not stop fails here (still()'s result
    was not looked at, so a Pause disabled while the machine ran cost 300 s, and the case went on with a running machine)."""
    show_tab(page, "machine")
    if page.is_enabled("#dbg_pause"):
        try:
            page.click("#dbg_pause", timeout=5000)
        except PlaywrightError:  # the machine ended between the two: the button is disabled, nothing to pause
            if page.is_enabled("#dbg_pause"):
                raise
    end = time.monotonic() + 300
    while not still(page, 10):
        stuck = page.evaluate(PAUSE_STUCK_JS)
        if stuck or time.monotonic() > end:
            raise AssertionError(f"Pause: the machine does not stop ({'Pause is disabled while it runs' if stuck else 'in 300 s'}): "
                                 f"{page.evaluate('[MKB.runState, MKB.REV.busy, MKB.ffActive, MKB.stepper && MKB.stepper.steps]')}")


def mark(page, name, snap):
    """☆ This position, named, with or without a snapshot: the bookmark."""
    bm_open_list(page, False)
    n0 = len(bm_state(page)["list"])
    page.click("#bm_here")
    page.wait_for_selector("#bm_dialog:not([hidden])")
    page.fill("#bm_name", name)
    if snap:
        page.check("#bm_snap")
    page.click("#bm_save")
    wait_for(lambda: len(bm_state(page)["list"]) == n0 + 1 and (not snap or bm_state(page)["list"][-1]["t"].get("snap")), 60)
    return bm_state(page)["list"][-1]


def import_marks(page, marks):
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / "marks.json"
        f.write_text(json.dumps({"bookmarks": marks}))
        bm_open_list(page, False)
        page.set_input_files("#bm_import_file", str(f))
        wait_for(lambda: status(page).startswith("Imported"), 10)


def ba_ram(browser, base, problems, r):
    """The verifier's case (57-bm2.log): the minified Linux at 32 MiB paused
    at about 1.6 M, a bookmark with its snapshot; the default 2 MiB boot
    paused at the reset vector: the row says why Restore cannot work and
    Restore says it in the list, the machine stays at 0 (c73aeb6cf: nothing
    anywhere). Then 32 MiB picked in the Machine tab: Restore restores."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel={MINI}&speed=100000&mem={RAM32}", MINI)
        wait_for(lambda: page.evaluate("MKB.stepper.steps") > 1_600_000, 120, 0.05)
        pause(page)
        at = page.evaluate("MKB.stepper.steps")
        b = mark(page, "at 32 MiB", True)
        opened(page, f"{base}/index.html?kernel={MINI}&paused=1&speed=100000", MINI)
        still(page)
        row0 = row(page, b)
        r["row at 2 MiB"] = row0
        # (A3n: both sizes, from recdiff.js; before: "...; boot with that size to restore it.")
        want = "was taken with 32,768 KiB of RAM, and this machine has 2,048 KiB. Boot with that size (Machine tab)."
        if not row0 or want not in row0["why"] or want not in row0["title"]:
            problems.append(f"at 2 MiB the bookmark's row does not say why Restore cannot work: {row0}")
        page.click(f'#bm_list .bmrow[data-id="{b["id"]}"] .bmrestore')
        wait_for(lambda: want in shown_status(page), 10)
        r["restore at 2 MiB"] = [shown_status(page), page.evaluate("MKB.stepper.steps"), page.evaluate("MKB.emuRam")]
        if want not in shown_status(page) or page.evaluate("MKB.stepper.steps") != 0:
            problems.append(f"Restore at 2 MiB: the list says {status(page)!r} (shown: {bool(shown_status(page))}), "
                            f"count {page.evaluate('MKB.stepper.steps'):,} (want the reason and 0)")
        # The size it names, picked: Restore works.
        show_tab(page, "machine")
        page.evaluate("window.WAS = MKB.stepper")
        page.select_option("#memory", str(RAM32))
        page.click("#boot")
        page.wait_for_function("MKB.stepper && MKB.stepper !== window.WAS && MKB.emuReady && MKB.runState !== 'off'", timeout=120000)
        pause(page)
        row1 = row(page, b)
        r["row at 32 MiB"] = row1
        if not row1 or row1["restore"] != "on" or "KiB of RAM" in row1["why"]:
            problems.append(f"at 32 MiB the row still says Restore cannot work: {row1}")
        # A3n item 8: the note under the list no longer says the old reason (500594d2d: "boot with that size" stayed).
        r["note at 32 MiB"] = status(page)
        if "of RAM" in status(page):
            problems.append(f"at 32 MiB the note under the list still says {status(page)!r}")
        page.click(f'#bm_list .bmrow[data-id="{b["id"]}"] .bmrestore')
        ok = wait_for(lambda: status(page).startswith("Restored") and page.evaluate("MKB.stepper.steps") == at, 60)
        r["restore at 32 MiB"] = [status(page), page.evaluate("MKB.stepper.steps"), at]
        if not ok:
            problems.append(f"Restore at 32 MiB: {status(page)!r}, count {page.evaluate('MKB.stepper.steps'):,} (want {at:,})")
    finally:
        ctx.close()


def ba_gone(browser, base, problems, r):
    """hello: a position bookmark with its snapshot, the snapshot deleted in
    the Snapshots tab: the row says that Restore cannot work and why, also
    after a reload (c73aeb6cf: the button was gone, nothing said)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        show_tab(page, "debugger")
        page.fill("#dbg_n", "5000")
        page.click("#dbg_stepn")
        still(page)
        b = mark(page, "snapshot deleted", True)
        show_tab(page, "snapshots")
        wait_for(lambda: len(snap_rows(page)["rows"]) == 1, 10)
        snap_click(page, f"#snapshots tr[data-id='{b['t']['snap']}'] button.snapdel", False)
        wait_for(lambda: not snap_rows(page)["rows"], 10)
        # (A3n: made in this browser, so deleted; before: "is not in this browser any more (deleted, or ...)".)
        want = "Restore is off: its snapshot “" + b["t"]["snapName"] + "” was deleted from this browser."
        for when in ("deleted", "after a reload"):
            if when != "deleted":
                opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
                page.wait_for_timeout(1500)
            got = row(page, b)
            r[when] = got
            if not got or got["restore"] != "off" or want not in got["why"] or want not in got["title"]:
                problems.append(f"{when}: the row of a bookmark whose snapshot is gone: {got} (want Restore off, saying {want!r})")
    finally:
        ctx.close()


def ba_switch(browser, base, problems, r):
    """Switch of bookmarks for other kernels: a position with its snapshot
    of hello at 32 MiB, from hello-os: the switch boots hello at 32 MiB, and
    Restore then restores (c73aeb6cf: the default RAM, and Restore did
    nothing). Debian with its initramfs (bzImage at 404): the switch loads
    that kernel and says it failed (c73aeb6cf: "not one of the listed
    kernels"). hello with an initrd from disk not loaded: the switch says to
    pick it (c73aeb6cf: "not one of the listed kernels")."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    ctx.route("**/kernels/debian-6.1-686/bzImage*", lambda route: route.fulfill(status=404, body="gone"))
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10&mem={RAM32}", "hello")
        show_tab(page, "debugger")
        page.fill("#dbg_n", "7000")
        page.click("#dbg_stepn")
        still(page)
        at = page.evaluate("MKB.stepper.steps")
        b = mark(page, "hello at 32 MiB", True)
        opened(page, f"{base}/index.html?kernel=hello-os&paused=1", "hello-os")
        got = row(page, b)
        r["from hello-os"] = got
        page.click(f'#bm_list .bmrow[data-id="{b["id"]}"] .bmswitch')
        ok = wait_for(lambda: page.evaluate("!!MKB.image && MKB.image.name === 'hello' && MKB.emuReady && !!MKB.stepper"), 120)
        page.wait_for_timeout(1500)
        r["switched"] = [ok, page.evaluate("MKB.emuRam"), status(page)]
        if not ok or page.evaluate("MKB.emuRam") != RAM32:
            problems.append(f"the switch to hello for a snapshot of 32 MiB: {r['switched']} (want hello at {RAM32})")
        pause(page)
        bm_open_list(page, False)
        page.click(f'#bm_list .bmrow[data-id="{b["id"]}"] .bmrestore')
        if not wait_for(lambda: status(page).startswith("Restored") and page.evaluate("MKB.stepper.steps") == at, 60):
            problems.append(f"Restore after the switch: {status(page)!r}, count {page.evaluate('MKB.stepper.steps'):,} (want {at:,})")
        others = [{**b, "id": "bdeb", "name": "debian prompt", "kind": "code", "t": {"pa": 0x1000000},
                   "kernel": "debian-6.1-686-initrd + initrd.img", "kernelKey": "f" * 64},
                  {**b, "id": "bdisk", "name": "hello initrd", "kind": "code", "t": {"pa": 0x100000},
                   "kernel": "hello + mine.cpio", "kernelKey": "e" * 64}]
        import_marks(page, others)
        # (A3n: bdisk from recdiff.js; before: "“hello initrd” is for hello with the initrd “mine.cpio”: pick that initrd ...")
        wants = {"bdeb": "Switching to debian-6.1-686-initrd for “debian prompt” failed: kernels/debian-6.1-686/bzImage: HTTP 404.",
                 "bdisk": "“hello initrd” was not opened: it was made with the initrd “mine.cpio”, and the switch's boot has none. "
                          "Pick the initrd “mine.cpio” (Machine tab)."}
        for i, want in wants.items():
            bm_open_list(page, False)
            page.click(f'#bm_list .bmrow[data-id="{i}"] .bmswitch')
            wait_for(lambda: want in shown_status(page), 60)
            r["switch " + i] = status(page)
            if want not in shown_status(page):
                problems.append(f"the switch for {i}: the list says {status(page)!r}, want {want!r}")
        if page.evaluate("MKB.image.name") != "hello":
            problems.append(f"after the failed switches the machine is {page.evaluate('MKB.image.name')}, not hello")
        # A position with its snapshot made on another build of hello: no Restore here, and the row says why.
        # (Of an unknown build: no build label.)
        import_marks(page, [{**{k: v for k, v in b.items() if k != "build"}, "id": "bbuild", "name": "another build", "kernelKey": "0" * 64}])
        got = row(page, {"id": "bbuild"})
        r["another build"] = got
        # (A3n: from recdiff.js; before: "Restore is off here: it was made on another build of hello, and its snapshot restores only there.")
        want = "Restore is off: its snapshot was made on another build of hello, and this machine has hello (shipped)."
        if not got or got["group"] != "build" or got["restore"] != "none" or want not in got["why"]:
            problems.append(f"the row of a position with its snapshot made on another build: {got} (want {want!r})")
    finally:
        ctx.close()


def link(b):
    data = {"n": b["name"], "k": b["kind"], "t": b["t"], "kn": b["kernel"], "kk": b["kernelKey"]}
    return "#bm=" + base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")


def ba_links(browser, base, problems, r):
    """A link that cannot land says so at once, in the list it opens:
    one for hello with an initrd from disk, opened as ?kernel=hello (its
    link names the kernel only); one opened with the debugger off; one of
    hello without an initrd opened (a hash change) where hello runs with
    one; one of hello-os opened as ?kernel=hello (c73aeb6cf: "Opened ...
    from a link" and then nothing)."""
    code = {"name": "", "kind": "code", "t": {"pa": 0x100000}, "kernel": "hello", "kernelKey": None}
    # (A3n: the texts from recdiff.js; before: "it is for hello + mine.cpio, and this machine runs hello. Pick ...",
    # "it is for hello, and this machine runs hello + same.img. Clear ...", "... Its Switch in this list loads its kernel.")
    cases = (("initrd", {**code, "name": "with my initrd", "kernel": "hello + mine.cpio", "kernelKey": "e" * 64}, "",
              "“with my initrd” was not opened: it was made with the initrd “mine.cpio”, and this machine has none. "
              "Pick the initrd “mine.cpio” (Machine tab)."),
             ("no debugger", {**code, "name": "no debugger"}, "nodbg", "“no debugger” was not opened: the debugger is off"),
             ("without the initrd", {**code, "name": "no initrd", "kernelKey": "d" * 64}, "initrd",
              "“no initrd” was not opened: it was made without an initrd, and this machine has “same.img”. Clear the initrd (Machine tab)."),
             ("another kernel", {**code, "name": "of hello-os", "kernel": "hello-os", "kernelKey": "c" * 64}, "",
              "“of hello-os” was not opened: it is for hello-os, and this machine has hello. Its Switch in this list loads hello-os."))
    for what, b, pre, want in cases:
        # (The first at 844x390, where the menu is shorter than its list: the note is scrolled into view.)
        size = {"width": 844, "height": 390} if what == "initrd" else {"width": 1280, "height": 900}
        ctx = browser.new_context(viewport=size, service_workers="block")
        try:
            page = ctx.new_page()
            if pre == "nodbg":
                page.route("**/v86.wasm*", no_exports)
            url = f"{base}/index.html?kernel=hello&paused=1"
            if pre == "initrd":
                opened(page, url, "hello")
                page.evaluate("window.WAS = MKB.stepper")
                page.set_input_files("#initrd_file", initrd_file("A"))
                page.wait_for_function("MKB.stepper && MKB.stepper !== window.WAS && MKB.emuReady && MKB.runState !== 'off'", timeout=60000)
            t0 = time.monotonic()
            # (A hash change: the URL as it is now; A3q: it names the RAM the initrd made the machine boot with.)
            page.goto((page.url.split("#")[0] if pre == "initrd" else url) + link(b))
            ok = wait_for(lambda: want in shown_status(page), 60)
            r[what] = [status(page), shown_status(page) != "", round(time.monotonic() - t0)]
            if not ok:
                problems.append(f"a link {what}: the list says {status(page)!r} (shown: {bool(shown_status(page))}), want {want!r}")
            if page.evaluate("MKB.BM.pending"):
                problems.append(f"a link {what}: the jump still waits")
            seen = page.evaluate(IN_MENU_JS)
            r[what + " in view"] = seen
            if not seen[0]:
                problems.append(f"a link {what}: the note is outside the menu's visible part: {seen[1]}")
        finally:
            ctx.close()


def ba_replay(browser, base, problems, r):
    """Replay of a bookmark whose run cannot be replayed here: the list says
    why and stays open (c73aeb6cf: the menu closed, the reason only in the
    Snapshots tab; the run of an initrd replayed without it)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&mips=10", "hello")
        wait_for(lambda: page.get_attribute("#end_banner", "data-kind"), 120, 0.5)
        still(page)
        b = mark(page, "hello's end", False)
        if not b["t"].get("run"):
            problems.append(f"the position bookmark has no run: {b}")
            return
        run = b["t"]["run"]
        # (A3o: the run's kernel key is another kernel's too; with hello's, the same bytes are hello and it replays.)
        others = [{**b, "id": "bnone", "name": "not listed", "kernel": "no-such-kernel", "kernelKey": "f" * 64,
                   "t": {**b["t"], "run": {**run, "kernel": "no-such-kernel", "kernelKey": "sha256:" + "f" * 64}}},
                  {**b, "id": "birdq", "name": "with an initrd", "t": {**b["t"], "run": {**run, "initrd": "mine.cpio"}}}]
        import_marks(page, others)
        # (A3n: birdq from recdiff.js; before: "the run was booted with the initrd “mine.cpio”, and its boot here would have none")
        wants = {"bnone": "Cannot replay “not listed”: “no-such-kernel” is not one of the listed kernels",
                 "birdq": "Cannot replay “with an initrd”: the run was made with the initrd “mine.cpio”, and the replay's boot has none. "
                          "Pick the initrd “mine.cpio” (Machine tab)."}
        stepper = page.evaluate("window.WAS = MKB.stepper, MKB.stepper.steps")
        for i, want in wants.items():
            bm_open_list(page, False)
            page.click(f'#bm_list .bmrow[data-id="{i}"] .bmreplay')
            wait_for(lambda: want in shown_status(page), 10)
            r["replay " + i] = [status(page), shown_status(page) != ""]
            if want not in shown_status(page):
                problems.append(f"Replay of {i}: the list says {status(page)!r} (shown: {bool(shown_status(page))}), want {want!r}")
        page.wait_for_timeout(1500)
        if not page.evaluate("MKB.stepper === window.WAS") or page.evaluate("MKB.stepper.steps") != stepper:
            problems.append("a refused replay booted the machine again")
    finally:
        ctx.close()


# ---- A3n: every reason from one comparison of what differs (recdiff.js) ------

def pick_initrd(page, f):
    """An initrd from disk, picked in the Machine tab: the machine boots again with it."""
    show_tab(page, "machine")
    page.evaluate("window.WAS = MKB.stepper")
    page.set_input_files("#initrd_file", f)
    page.wait_for_function("MKB.stepper && MKB.stepper !== window.WAS && MKB.emuReady && MKB.runState !== 'off'", timeout=60000)


def step_n(page, n):
    show_tab(page, "debugger")
    page.fill("#dbg_n", str(n))
    page.click("#dbg_stepn")
    still(page)


def click_row(page, b, cls):
    bm_open_list(page, False)
    page.click(f'#bm_list .bmrow[data-id="{b["id"]}"] .{cls}')


def ba_samename(browser, base, problems, r):
    """A3n item 1, 2 (verifier 50-c5.log k1, 30-c3.log h4): hello with an
    initrd from disk, a position with its snapshot; then another file of
    the same name and size picked. The row, its Switch, its Replay and the
    Snapshots tab say that the initrd's bytes differ, and the replay is
    refused before booting (500594d2d: "made on hello (shipped)... restores
    only there", "of an earlier build of hello", and the replay ran and
    said "differs from the recording (kernel, RAM)")."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        pick_initrd(page, initrd_file("A"))
        still(page)
        step_n(page, 3000)
        b = mark(page, "file A", True)
        pick_initrd(page, initrd_file("B"))
        still(page)
        got = row(page, b)
        r["row with file B"] = got
        want = "initrd “same.img” had other bytes than the “same.img” this machine has (another file of that name). Pick the file “same.img” it was made with"
        if not got or got["group"] != "other" or want not in got["why"] or "build" in got["why"] or "is for" in got["why"]:
            problems.append(f"the row with another same.img: {got} (want group other and {want!r}, nothing of a build or a kernel)")
        click_row(page, b, "bmswitch")
        wait_for(lambda: "was not opened" in shown_status(page), 10)
        r["switch"] = status(page)
        if not status(page).startswith("“file A” was not opened: its initrd “same.img” had other bytes") or "build" in status(page):
            problems.append(f"its Switch with another same.img says {status(page)!r}")
        stepper = page.evaluate("window.WAS = MKB.stepper, MKB.stepper.steps")
        click_row(page, b, "bmreplay")
        wait_for(lambda: "Cannot replay" in shown_status(page), 10)
        page.wait_for_timeout(1500)
        r["replay"] = [status(page), page.evaluate("MKB.stepper === window.WAS")]
        want = "Cannot replay “file A”: the run's initrd “same.img” had other bytes than the “same.img” the replay's boot has"
        if want not in shown_status(page) or not page.evaluate("MKB.stepper === window.WAS") or page.evaluate("MKB.stepper.steps") != stepper:
            problems.append(f"Replay with another same.img: {r['replay']} (want {want!r} and no boot)")
        show_tab(page, "snapshots")
        wait_for(lambda: len(snap_rows(page)["rows"]) == 1, 10)
        s = page.evaluate("(() => { const t = document.querySelector('#snapshots tbody tr'); return [t.dataset.kernel, t.textContent]; })()")
        r["snapshots tab"] = [s[0], s[1][:200]]
        if s[0] != "other" or "for another initrd" not in s[1] or "earlier build" in s[1]:
            problems.append(f"the Snapshots tab's row with another same.img: {r['snapshots tab']}")
        # Its Switch there would keep file B: it says so and loads nothing.
        snap_click(page, "#snapshots tbody tr button.snapswitch", False)
        wait_for(lambda: "had other bytes" in (page.text_content("#snap_status") or ""), 10)
        r["snapshots tab switch"] = page.text_content("#snap_status")
        page.wait_for_timeout(1000)
        if "initrd “same.img” had other bytes" not in r["snapshots tab switch"] or not page.evaluate("MKB.stepper === window.WAS"):
            problems.append(f"the Snapshots tab's Switch with another same.img: {r['snapshots tab switch']!r}")
    finally:
        ctx.close()


def ba_owninitrd(browser, base, problems, r):
    """A3n item 3 (verifier 40-c4r1.log d2): a bookmark and a run of
    debian-6.1-686-initrd with its own initrd.img, seen with an initrd from
    disk picked: not "pick that initrd" (500594d2d; initrd.img is the
    site's). A3o: the row says its Switch loads that kernel with its own
    initrd.img (A3n's "clear the initrd" booted none), and neither the
    Switch nor the Replay says it cannot work (both boot initrd.img; bmfollow's
    fo_own follows it on Debian). Hello runs: nothing is pressed here."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&mips=10", "hello")
        wait_for(lambda: page.get_attribute("#end_banner", "data-kind"), 120, 0.5)
        still(page)
        pick_initrd(page, initrd_file("A"))
        still(page)
        b = mark(page, "hello's position", False)
        run = b["t"].get("run")
        if not run:
            problems.append(f"the position bookmark has no run (test setup): {b}")
            return
        deb = "debian-6.1-686-initrd"
        own = {**b, "id": "bown", "name": "debian prompt", "kind": "pos", "kernel": deb + " + initrd.img", "kernelKey": None,
               "t": {**b["t"], "snap": None, "snapName": "", "run": {**run, "kernel": deb, "initrd": "initrd.img", "kernelKey": None}}}
        import_marks(page, [own])
        got = row(page, own)
        r["row"] = got
        want = "it was made with the initrd “initrd.img”, and this machine has “same.img”. Its Switch in this list loads " + deb + \
            " with its own “initrd.img”."
        if not got or want not in got["why"] or "lear the initrd" in got["why"]:
            problems.append(f"the row of {deb}'s bookmark with same.img picked: {got} (want {want!r})")
        titles = page.evaluate("""(id) => { const l = document.querySelector('#bm_list .bmrow[data-id="' + id + '"]');
          return [l.querySelector('.bmswitch').title, l.querySelector('.bmreplay').title]; }""", own["id"])
        r["titles"] = titles
        if not titles[0].startswith("Load ") or not titles[1].startswith("Boot "):
            problems.append(f"the Switch's and the Replay's titles of {deb}'s bookmark with same.img picked: {titles} (want neither refused)")
    finally:
        ctx.close()


def ba_rebuilt(browser, base, problems, r):
    """A3n item 4 (verifier 30-c3.log h5): a bookmark of a kernel rebuilt in
    the page, with its run, seen on hello-os: its Switch says to rebuild
    with the same edits, as its Replay does, and the row's Replay is off
    with that reason (500594d2d: "not one of the listed kernels: load that
    bzImage from disk", and Replay on)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&mips=10", "hello")
        wait_for(lambda: page.get_attribute("#end_banner", "data-kind"), 120, 0.5)
        still(page)
        b = mark(page, "hello's end", False)
        run = b["t"].get("run")
        if not run:
            problems.append(f"the position bookmark has no run (test setup): {b}")
            return
        label = "build 1 of hello (made here at 10:00:00 from your boot/hello.c)"
        rb = {**b, "id": "brb", "name": "rebuilt", "kernel": "hello (rebuilt here)", "kernelKey": "sha256:" + "1" * 64, "build": label,
              "t": {**b["t"], "snap": None, "snapName": "", "run": {**run, "kernel": "hello (rebuilt here)", "kernelKey": "sha256:" + "1" * 64,
                                                                   "kernelBuild": label}}}
        opened(page, f"{base}/index.html?kernel=hello-os&paused=1", "hello-os")
        import_marks(page, [rb])
        got = row(page, rb)
        r["row"] = got
        # (A3o: against the machine running; A3n said "the run was made on <label>, and this machine has hello-os (shipped).
        # Rebuild and boot ...", which rebuilt hello-os.)
        want = "Replay cannot run here: the run is for hello (rebuilt here), and this machine has hello-os. " \
            "Pick hello in the Kernel menu (Machine tab), then rebuild and boot with that build's edits (the same edits give the same bytes)."
        if not got or got["replay"] != "on" or want not in got["why"]:
            problems.append(f"the row of a rebuilt kernel's bookmark on hello-os: {got} (want {want!r})")
        click_row(page, rb, "bmreplay")
        wait_for(lambda: "Cannot replay" in shown_status(page), 10)
        r["replay"] = status(page)
        if status(page) != "Cannot replay “rebuilt”: " + want[len("Replay cannot run here: "):]:
            problems.append(f"its Replay says {status(page)!r}")
        click_row(page, rb, "bmswitch")
        wait_for(lambda: "was not opened" in shown_status(page), 10)
        r["switch"] = status(page)
        want = "“rebuilt” was not opened: it is for hello (rebuilt here), and this machine has hello-os. " \
            "Pick hello in the Kernel menu (Machine tab), then rebuild and boot with that build's edits (the same edits give the same bytes)."
        if status(page) != want:
            problems.append(f"the Switch says {status(page)!r}, want {want!r}")
        page.wait_for_timeout(1500)
        if page.evaluate("MKB.image.name") != "hello-os":
            problems.append(f"the refused switch loaded {page.evaluate('MKB.image.name')}")
    finally:
        ctx.close()


def ba_import(browser, base, problems, r):
    """A3n item 5 (verifier 20-c2.log g4): a position bookmark with its
    snapshot, exported and imported into another browser (a fresh context),
    and its link opened there: the row says the snapshot was taken in
    another browser, not that it "is not in this browser any more
    (deleted, ...)" (500594d2d)."""
    one = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block", accept_downloads=True)
    two = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = one.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        step_n(page, 4000)
        b = mark(page, "exported", True)
        bm_open_list(page, False)
        with page.expect_download() as dl:
            page.click("#bm_export")
        exported = pathlib.Path(dl.value.path()).read_text()
        href = page.evaluate(f"document.querySelector('#bm_list .bmrow[data-id=\"{b['id']}\"] a.bmlink').href")
        want = "Restore is off: its snapshot “" + b["t"]["snapName"] + "” was taken in another browser (snapshots stay in the browser that took them). " \
            "Its Replay gets there again."
        other = two.new_page()
        opened(other, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / "mkb-bookmarks.json"
            f.write_text(exported)
            bm_open_list(other, False)
            other.set_input_files("#bm_import_file", str(f))
            wait_for(lambda: status(other).startswith("Imported"), 10)
        got = row(other, b)
        r["imported"] = got
        if not got or got["restore"] != "off" or want not in got["why"]:
            problems.append(f"the imported row in another browser: {got} (want {want!r})")
        # Its link, opened in a third browser.
        three = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
        try:
            p3 = three.new_page()
            p3.goto(href)
            p3.wait_for_function(RUNNING, arg="hello", timeout=300000)
            wait_for(lambda: p3.evaluate("MKB.BM.list.length") == 1 and not p3.evaluate("MKB.BM.pending"), 60)
            mine = p3.evaluate("MKB.BM.list[0].id")
            got = row(p3, {"id": mine})
            r["link"] = got
            if not got or want not in got["why"]:
                problems.append(f"the row from its link in another browser: {got} (want {want!r})")
        finally:
            three.close()
    finally:
        one.close()
        two.close()


def ba_reload(browser, base, problems, r):
    """A3n item 6 (verifier 20-c2.log g15, 50-c5.log k2): a Switch to the
    minified Linux for a position bookmark, the page reloaded while its
    bzImage is still coming: the reload boots the minified Linux and the
    jump lands (500594d2d: the URL still had ?kernel=hello, the reload
    booted hello and the list said nothing)."""
    ctx = browser.new_context(viewport={"width": 844, "height": 390}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel={MINI}&speed=100000", MINI)
        wait_for(lambda: page.evaluate("MKB.stepper.steps") > 200_000, 120, 0.05)
        pause(page)
        b = mark(page, "before the reload", False)
        opened(page, f"{base}/index.html?kernel=hello&paused=1", "hello")
        held = {"n": 0, "route": None}

        # The switch's bzImage is held (never answered); the reload's goes through.
        def hold(route):
            held["n"] += 1
            if held["n"] == 1:
                held["route"] = route
            else:
                route.continue_()
        page.route("**/kernels/minified-linux/bzImage*", hold)
        click_row(page, b, "bmswitch")
        wait_for(lambda: page.evaluate("1") and held["n"] >= 1, 30, 0.1)
        r["url before the reload"] = page.evaluate("location.search")
        page.reload()
        ok = wait_for(lambda: page.evaluate(f"!!window.MKB && !!MKB.image && MKB.image.name === '{MINI}' && !MKB.BM.pending && MKB.runState !== 'off'"), 120)
        bm_open_list(page, False)
        r["after the reload"] = [ok, page.evaluate("MKB.image && MKB.image.name"), status(page), page.evaluate("location.search")]
        if not ok or not status(page).startswith("At “before the reload”") or "bm=" in page.evaluate("location.search"):
            problems.append(f"after a reload during the switch: {r['after the reload']} (want {MINI}, the jump landed, no ?bm= left)")
    finally:
        ctx.close()


def ba_nostore(browser, base, problems, r):
    """A3n, localStorage blocked (bookmarks.py's nostore=1): a position with
    its snapshot of hello at 32 MiB keeps this page's browser id (the row
    says nothing of another browser or a deletion); at 2 MiB its row names
    both sizes; the Kernel menu to hello-os, its Switch, a reload during it:
    the URL brings the jump back (the list itself is gone with the reload,
    so the jump adds it again) and it lands at 32 MiB."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    ctx.add_init_script(BM_STORAGE_JS)
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10&nostore=1&mem={RAM32}", "hello")
        step_n(page, 3000)
        b = mark(page, "no storage", True)
        got = row(page, b)
        r["made"] = [b.get("made"), page.evaluate("MKB.BM.browser"), got]
        if not b.get("made") or b.get("made") != page.evaluate("MKB.BM.browser") or not got or got["why"] or got["restore"] != "on":
            problems.append(f"without storage, the new bookmark: {r['made']} (want this page's id, Restore on, no reason)")
        show_tab(page, "machine")
        page.evaluate("window.WAS = MKB.stepper")
        page.select_option("#kernel", "hello-os")
        page.wait_for_function("MKB.image.name === 'hello-os' && " + NEW_BOOT, timeout=120000)
        held = {"n": 0}

        def hold(route):
            held["n"] += 1
            if held["n"] > 1:
                route.continue_()
        page.route("**/kernels/hello/bzImage*", hold)
        click_row(page, b, "bmswitch")
        wait_for(lambda: page.evaluate("1") and held["n"] >= 1, 30, 0.1)
        page.reload()
        ok = wait_for(lambda: page.evaluate("!!window.MKB && !!MKB.image && MKB.image.name === 'hello' && !MKB.BM.pending && MKB.runState !== 'off'"), 120)
        bm_open_list(page, False)
        r["after the reload"] = [ok, page.evaluate("MKB.emuRam"), status(page), page.evaluate("MKB.BM.list.length"), page.evaluate("location.search")]
        if not ok or page.evaluate("MKB.emuRam") != RAM32 or not status(page).startswith("At “no storage”"):
            problems.append(f"without storage, a reload during the switch: {r['after the reload']} (want hello at 32 MiB, landed)")
    finally:
        ctx.close()


NEW_BOOT = "MKB.stepper && MKB.stepper !== window.WAS && MKB.emuReady && MKB.runState !== 'off'"
# Two presses in one task: the Debugger's Step back n and a bookmark's Restore, in the order given;
# whether a step back holds the history between them (A3o: pressed, its pause not yet done).
BOTH_JS = """([id, first]) => { const back = () => document.getElementById('dbg_backn').click(),
  restore = () => document.querySelector('#bm_list .bmrow[data-id="' + id + '"] .bmrestore').click();
  let held; if (first === 'back') { back(); held = MKB.REV.busy; restore(); } else { restore(); held = MKB.REV.busy; back(); } return held; }"""


def ba_fngone(browser, base, problems, r):
    """A function's bookmark of another build of hello (other bytes) whose
    function this build does not have: listed with the other builds, it
    says it is not in this build (jscov: CI run 47453468188 found the line
    of that reason run in no job, where an earlier run had it run)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1", "hello")
        gone = {"id": "bfngone", "name": "a function gone", "kind": "fn", "t": {"pa": 0x100000, "name": "no_such_fn"}, "kernel": "hello",
                "kernelKey": "sha256:" + "2" * 64, "build": "build 9 of hello (made here at 10:00:00 from your boot/hello.c)"}
        import_marks(page, [gone])
        bm_open_list(page, False)
        got = page.evaluate("""() => { const l = document.querySelector('#bm_list .bmrow[data-id="bfngone"]');
          return l ? [l.dataset.group, l.dataset.placed, l.querySelector('.bmwhat').textContent] : null; }""")
        r["row"] = got
        if not got or got[0] != "build" or got[1] != "gone" or "not in this build: no no_such_fn() in this build" not in got[2]:
            problems.append(f"a function's bookmark of another build, gone here: {got}")
    finally:
        ctx.close()


def ba_race(browser, base, problems, r):
    """A3n, a by-hand check that found a race: Step back 150,000 (the
    Debugger's button) and a bookmark's Restore pressed right after it
    (500594d2d: the Restore ran while the step back paused the machine,
    said "Restored", and the step back then moved the restored machine);
    and the other order (the step back started while the Restore ran)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel={MINI}&speed=100000&mem={RAM32}", MINI)
        wait_for(lambda: page.evaluate("MKB.stepper.steps") > 1_600_000, 120, 0.05)
        pause(page)
        at = page.evaluate("MKB.stepper.steps")
        b = mark(page, "raced", True)
        show_tab(page, "debugger")
        page.fill("#dbg_n", "150000")
        bm_open_list(page, False)
        r["step back held at the Restore"] = page.evaluate(BOTH_JS, [b["id"], "back"])
        if r["step back held at the Restore"] is not True:
            problems.append("Step back pressed, then Restore: the step back did not hold the history when Restore was pressed")
        page.wait_for_timeout(300)
        wait_for(lambda: not page.evaluate("MKB.REV.busy || MKB.REV.restoring"), 120, 0.1)
        r["back, then Restore"] = [status(page), page.evaluate("MKB.stepper.steps"), at]
        if "was not restored: a step back is running" not in status(page) or page.evaluate("MKB.stepper.steps") != at - 150000:
            problems.append(f"Step back 150,000 then Restore: {r['back, then Restore']} (want the Restore refused, the machine at {at - 150000:,})")
        bm_open_list(page, False)
        page.evaluate(BOTH_JS, [b["id"], "restore"])
        page.wait_for_timeout(300)
        wait_for(lambda: not page.evaluate("MKB.REV.busy || MKB.REV.restoring") and status(page).startswith("Restored"), 120, 0.1)
        page.wait_for_timeout(1000)
        r["Restore, then back"] = [status(page), page.evaluate("MKB.stepper.steps"), at]
        if not status(page).startswith("Restored") or page.evaluate("MKB.stepper.steps") != at:
            problems.append(f"Restore then Step back 150,000: {r['Restore, then back']} (want restored at {at:,}, no step back over it)")
    finally:
        ctx.close()



def suite_bmapply(ctx):
    # (These modules import this one.)
    from tests.browser.bmafter import AFTER_CASES
    from tests.browser.bmapply_texts import ba_layout, ba_walk
    from tests.browser.bmcarry import CARRY_CASES
    from tests.browser.bmentry import ENTRY_CASES
    from tests.browser.bmfollow import FOLLOW_CASES
    from tests.browser.bmident import IDENT_CASES
    from tests.browser.bmramno import RAMNO_CASES
    from tests.browser.bmdead import DEAD_CASES
    from tests.browser.bmdeadlink import DEADLINK_CASES
    from tests.browser.bmreplaygo import REPLAYGO_CASES
    from tests.browser.bmwhen import WHEN_CASES
    # MKB_BMAPPLY_ONLY: these cases (by name, comma separated).
    only = [x for x in os.environ.get("MKB_BMAPPLY_ONLY", "").split(",") if x]
    cases = (ba_walk, ba_ram, ba_gone, ba_switch, ba_links, ba_replay, ba_samename, ba_owninitrd, ba_rebuilt, ba_import, ba_reload, ba_nostore,
             ba_layout, ba_race, ba_fngone) + FOLLOW_CASES + WHEN_CASES + ENTRY_CASES + CARRY_CASES + AFTER_CASES + IDENT_CASES + RAMNO_CASES + DEAD_CASES + \
        DEADLINK_CASES + REPLAYGO_CASES
    return run_cases(ctx, "bmapply", tuple(c for c in cases if not only or c.__name__ in only))
