"""Browser test suite bmapply (test_browser.py --suites): a bookmark's
Restore, Replay, Switch and link either do what they say or say why not, in
the bookmarks list where they were pressed (plan A3m). Driven with the
page's own controls; bookmarks of other kernels and runs come in through
Import and links, as a user's would."""

import base64
import json
import pathlib
import tempfile
import time

from tests.browser.common import bm_open_list, bm_state, show_tab, snap_click, snap_rows, wait_for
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
# The note under the list is inside the menu's visible part (and the menu inside the window).
IN_MENU_JS = """() => { const s = document.getElementById('bm_status').getBoundingClientRect(),
  m = document.getElementById('runbadge_menu').getBoundingClientRect(), r = (x) => [Math.round(x.top), Math.round(x.bottom)];
  return [s.height > 0 && s.top >= m.top - 1 && s.bottom <= m.bottom + 1 && m.bottom <= innerHeight + 1, { note: r(s), menu: r(m), height: innerHeight }]; }"""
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


def pause(page):
    show_tab(page, "machine")
    if page.is_enabled("#dbg_pause"):
        page.click("#dbg_pause")
    still(page)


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
        want = "was taken with 32,768 KiB of RAM; boot with that size to restore it."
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
        want = "its snapshot “" + b["t"]["snapName"] + "” is not in this browser any more"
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
        wants = {"bdeb": "Switching to debian-6.1-686-initrd for “debian prompt” failed: kernels/debian-6.1-686/bzImage: HTTP 404.",
                 "bdisk": "“hello initrd” is for hello with the initrd “mine.cpio”: pick that initrd (Machine tab), then use it in this list."}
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
        want = "Restore is off here: it was made on another build of hello, and its snapshot restores only there."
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
    cases = (("initrd", {**code, "name": "with my initrd", "kernel": "hello + mine.cpio", "kernelKey": "e" * 64}, "",
              "“with my initrd” was not opened: it is for hello + mine.cpio, and this machine runs hello. Pick the initrd “mine.cpio”"),
             ("no debugger", {**code, "name": "no debugger"}, "nodbg", "“no debugger” was not opened: the debugger is off"),
             ("without the initrd", {**code, "name": "no initrd", "kernelKey": "d" * 64}, "initrd",
              "“no initrd” was not opened: it is for hello, and this machine runs hello + same.img. Clear the initrd (Machine tab)"),
             ("another kernel", {**code, "name": "of hello-os", "kernel": "hello-os", "kernelKey": "c" * 64}, "",
              "“of hello-os” was not opened: it is for hello-os, and this machine runs hello. Its Switch in this list loads its kernel."))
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
            page.goto(url + link(b))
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
        others = [{**b, "id": "bnone", "name": "not listed", "kernel": "no-such-kernel", "kernelKey": "f" * 64,
                   "t": {**b["t"], "run": {**run, "kernel": "no-such-kernel"}}},
                  {**b, "id": "birdq", "name": "with an initrd", "t": {**b["t"], "run": {**run, "initrd": "mine.cpio"}}}]
        import_marks(page, others)
        wants = {"bnone": "Cannot replay “not listed”: “no-such-kernel” is not one of the listed kernels",
                 "birdq": "Cannot replay “with an initrd”: the run was booted with the initrd “mine.cpio”, and its boot here would have none"}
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


def suite_bmapply(ctx):
    return run_cases(ctx, "bmapply", (ba_ram, ba_gone, ba_switch, ba_links, ba_replay))
