"""Suite bmapply's cases of plan A3zb (bmapply.py runs them, after bmdeadlink.py's): a Replay whose kernel is still
fetched sets its run's settings only once its files came; a Go or a link on the machine that runs meanwhile cancels it
(dl_replaygo), and another kernel picked between its files and its boot gets the settings of before (dl_replaylate)."""

import json
import re

from tests.browser.bmapply import click_row, mark, opened, pause, status, step_n
from tests.browser.bmdeadlink import BOOT_JS, OTHER, PHONE, URL_JS, link_of
from tests.browser.common import bm_close_menu, bm_open_list, show_tab, snap_click, snap_save, wait_for

MENU_URL_JS = """() => ({ kernel: document.getElementById('kernel').value, ram: document.getElementById('memory').value, clock: document.getElementById('clock_mips').value,
  count: document.getElementById('count').checked, box: document.getElementById('cmdline').value, query: location.search })"""


def dl_replaygo(browser, base, problems, r):
    """A3zb item 2 (verifier v3za/s/h8/u4-rowGo-1280x900-light-2-after, u4-hashlink-390x844-dark-2-after): the minified
    Linux runs, and a Replay of a run of hello waits for hello's bzImage (the fetch held). The Go of a bookmark of the
    minified Linux said "At MB mini", then hello booted and replayed under that note; its link (#bm=) waited and was refused
    with "this machine has hello". And during the fetch the menus and the URL had the replay's settings already. Now
    the menus and URL stay on the machine that runs until the replay boots, a later Go or link cancels the pending
    Replay (the run's status says so), and when the fetch ends nothing boots: the minified Linux runs at the place."""
    for how, size in (("the row's Go", (1280, 900)), ("its link", (390, 844))):
        ctx = browser.new_context(viewport={"width": size[0], "height": size[1]}, service_workers="block", **({} if size[0] > 600 else PHONE))
        held = []
        try:
            page = ctx.new_page()
            opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=100&speed=1000&seed=9&cmdline=nokaslr%20a3zb=run", "hello")
            step_n(page, 600)
            run = mark(page, "R run", False)
            opened(page, f"{base}/index.html?kernel={OTHER}&paused=1&mips=10", OTHER)
            step_n(page, 700)
            mb = mark(page, "MB mini", False)
            href = link_of(page, mb)
            step_n(page, 300)
            was, menus = page.evaluate(BOOT_JS), page.evaluate(MENU_URL_JS)
            page.evaluate("window.WAS = MKB.stepper")
            ctx.route("**/kernels/hello/bzImage*", lambda route: held.append(route))
            click_row(page, run, "bmreplay")
            wait_for(lambda: held, 30, 0.1)
            page.wait_for_timeout(1000)
            during = r[how + ": during the fetch"] = page.evaluate(MENU_URL_JS)
            if during != menus:
                problems.append(f"{how}: while the Replay's kernel is fetched the menus and URL are {during} (want the machine's that runs, {menus})")
            if how == "its link":
                bm_close_menu(page)
                page.evaluate("(h) => { location.hash = ''; location.hash = h; }", href.split("#", 1)[1])
            else:
                click_row(page, mb, "bmgo")
            ok = wait_for(lambda: page.evaluate("!MKB.BM.pending") and status(page).startswith("At “MB mini”"), 30, 0.2)
            mid = r[how + ": after it"] = [status(page), page.evaluate("[MKB.image.name, MKB.stepper === window.WAS, !!MKB.INPUT.next]")]
            if not ok or mid[1] != [OTHER, True, False]:
                problems.append(f"{how} on the minified Linux while a Replay of hello waits for its kernel: {mid} (want it opened on the machine that runs, "
                                "the Replay cancelled)")
            show_tab(page, "snapshots")
            said = r[how + ": the run's status"] = page.inner_text("#run_status")
            if "to replay it" in said or "did not start" not in said:
                problems.append(f"{how}: the run's status says {said!r} (want it to say the Replay did not start)")
            ctx.unroute("**/kernels/hello/bzImage*")
            for x in held:
                try:
                    x.continue_()
                except Exception:  # noqa: BLE001 (gone with the cancelled load)
                    pass
            page.wait_for_timeout(8000)
            aft = r[how + ": the fetch ended"] = [status(page), page.evaluate("[MKB.image.name, MKB.stepper === window.WAS, !!MKB.INPUT.replay, !!MKB.INPUT.next]"),
                                                 page.evaluate(MENU_URL_JS)]
            if aft[1] != [OTHER, True, False, False] or not aft[0].startswith("At “MB mini”") or aft[2]["kernel"] != OTHER or \
                    f"kernel={OTHER}" not in aft[2]["query"] or page.evaluate(BOOT_JS) != was:
                problems.append(f"{how}: once hello's bzImage came: {aft}, the machine {page.evaluate(BOOT_JS)} (want the minified Linux at MB, "
                                f"no replay, its menus and URL; {was})")
        finally:
            ctx.close()


# The page's SHA-256 digests wait while window.__digestHold is a promise (the hash of a new image, symimport.js
# imageKey, comes after a load's files and before its boot).
DIGEST_HOLD_JS = """(() => { const real = crypto.subtle.digest.bind(crypto.subtle); window.__digestHeld = 0;
  crypto.subtle.digest = (a, d) => { if (!window.__digestHold) return real(a, d); window.__digestHeld++; return window.__digestHold.then(() => real(a, d)); }; })()"""


def dl_replaylate(browser, base, problems, r):
    """A3zb (CI 50742137163 jscov: the lines that put back a Replay's settings no longer ran): a Replay sets its run's
    settings once its kernel's files came (dl_replaygo), so the settings are put back only where another kernel is
    picked between then and its boot. Here the hash of the new image waits (it comes right after the files), hello-os
    is picked from the Kernel menu, then the hash goes on: hello-os boots with the settings of before the Replay (URL,
    clock, speed, count, seed, command line), no replay, and the run's status says the replay did not start."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    ctx.add_init_script(DIGEST_HOLD_JS)
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=100&speed=100000&count=0&seed=9&cmdline=nokaslr%20a3zb=late", "hello")
        step_n(page, 600)
        run = mark(page, "L run", False)
        opened(page, f"{base}/index.html?kernel={OTHER}&paused=1&mips=10&speed=1000", OTHER)
        was, q = page.evaluate(BOOT_JS), page.evaluate(URL_JS)
        page.evaluate("() => { window.__digestHold = new Promise((go) => { window.__digestGo = go; }); }")
        click_row(page, run, "bmreplay")
        late = wait_for(lambda: page.evaluate(URL_JS).get("kernel") == "hello" and page.evaluate("window.__digestHeld") > 0, 60, 0.2)
        came = r["the Replay's files came"] = [late, page.evaluate(URL_JS), page.evaluate("window.__digestHeld")]
        if not late:
            problems.append(f"the Replay's settings were not set once its files came: {came}")
            return
        bm_close_menu(page)
        show_tab(page, "machine")
        page.select_option("#kernel", "hello-os")
        page.wait_for_timeout(1000)
        page.evaluate("() => { window.__digestHold = null; window.__digestGo(); }")
        wait_for(lambda: page.evaluate("!!(MKB.image && MKB.image.name === 'hello-os' && MKB.stepper && MKB.emuReady && MKB.runState !== 'off')"), 60, 0.3)
        page.wait_for_timeout(1000)
        now, url = page.evaluate(BOOT_JS), page.evaluate(URL_JS)
        said = page.evaluate("[MKB.INPUT.replay ? 'a replay' : 'no replay', !!MKB.INPUT.next]")
        show_tab(page, "snapshots")
        r["hello-os picked before the Replay's boot"] = [now, url, said, page.inner_text("#run_status")]
        keep = ("clock", "speed", "count", "seed", "rtc")
        if now["name"] != "hello-os" or said != ["no replay", False] or {k: now[k] for k in keep} != {k: was[k] for k in keep} or "a3zb=late" in now["cmdline"]:
            problems.append(f"hello-os picked after the Replay's files came: booted as {now}, {said} (want hello-os with {[was[k] for k in keep]}, "
                            "the line not the run's, no replay)")
        bad = {x: [q.get(x), url.get(x)] for x in ("mips", "speed", "count", "seed", "rtc", "paused", "cmdline") if q.get(x) != url.get(x)}
        if url.get("kernel") != "hello-os" or bad:
            problems.append(f"hello-os picked after the Replay's files came: the URL {url} (want kernel=hello-os and of the rest as before: {bad})")
        if "did not start" not in page.inner_text("#run_status") or "hello-os" not in page.inner_text("#run_status"):
            problems.append(f"hello-os picked after the Replay's files came: the run's status says {page.inner_text('#run_status')!r}")
        if "a3zb=late" in page.input_value("#cmdline"):
            problems.append(f"hello-os picked after the Replay's files came: the command line field has the run's {page.input_value('#cmdline')!r}")
    finally:
        ctx.close()


REPLAY_END_JS = """() => !!(document.getElementById('run_status') || { dataset: {} }).dataset.replay &&!MKB.INPUT.next && !MKB.replayActive() && MKB.emuReady && MKB.runState === 'paused'"""


def hello_run(page, base, line):
    """A run of hello to 600 with its bookmark (Replay boots hello again)."""
    opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=100&speed=1000&seed=9&cmdline=nokaslr%20{line}", "hello")
    step_n(page, 600)
    return mark(page, "R run", False)


def replayed(page, run, close=False):
    """run's Replay from its row, and its end on hello (close: the menu is closed right after the click)."""
    show_tab(page, "snapshots")
    page.evaluate("document.getElementById('run_status').dataset.replay = ''")
    click_row(page, run, "bmreplay")
    if close:
        bm_close_menu(page)
    return wait_for(lambda: page.evaluate("MKB.image.name === 'hello' && (" + REPLAY_END_JS + ")()"), 120, 0.3)


def dl_replaynote(browser, base, problems, r):
    """A3zc item 2 (verifier v3zb/s/h6/notes-link-2-after-list): the minified Linux at 300, its bookmark MB (700) opened by a
    link in the same tab or by its row's Go ("At “MB mini” ..."), then a Replay of a run of hello: hello ran at 600 under
    the note "At “MB mini”". Also a Restore of a snapshot (Snapshots tab) after the Go: the machine is at 250, not at MB.
    After either the note no longer says the machine is at MB. A3zd item 3 (verifier v3zc): the note is read first with the
    menu closed (bookmarks.js bmPendingTick asks it again then), and again once the list is open (its drawing asks it)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        run = hello_run(page, base, "a3zc=note")
        opened(page, f"{base}/index.html?kernel={OTHER}&paused=1&mips=10", OTHER)
        step_n(page, 700)
        mb = mark(page, "MB mini", False)
        href = link_of(page, mb)
        for how in ("its link", "the row's Go", "the row's Go, then a Restore"):
            opened(page, f"{base}/index.html?kernel={OTHER}&paused=1&mips=10", OTHER)
            step_n(page, 250)
            if how.endswith("Restore"):
                snap = snap_save(page, 1, False)["rows"][0]["id"]
            step_n(page, 50)
            if how == "its link":
                page.evaluate("(h) => { location.hash = ''; location.hash = h; }", href.split("#", 1)[1])
            else:
                click_row(page, mb, "bmgo")
            if not wait_for(lambda: page.evaluate("!MKB.BM.pending") and status(page).startswith("At “MB mini”"), 60, 0.2):
                problems.append(f"{how}: MB not opened: {status(page)!r}")
                continue
            if how.endswith("Restore"):
                bm_close_menu(page)
                show_tab(page, "snapshots")
                snap_click(page, f"#snapshots tr[data-id='{snap}'] button.restore", False)
                ok = wait_for(lambda: page.get_attribute("#snap_status", "data-restored") == snap, 60, 0.2)
                page.wait_for_timeout(1000)
                for shown in ("closed", "open"):
                    if shown == "open":
                        bm_open_list(page, False)
                        page.wait_for_timeout(1000)
                    now = r[f"{how}, the menu {shown}"] = [ok, page.evaluate("MKB.stepper.steps"), status(page), page.is_visible("#bm_list")]
                    if not ok or now[1] != 250 or "At “MB mini”" in now[2] or now[3] != (shown == "open"):
                        problems.append(f"{how}, the menu {shown}: restored to {now[1]:,}, the list's note (list shown: {now[3]}) says {now[2]!r} "
                                        "(want no note that it is at MB)")
                bm_close_menu(page)
                continue
            ok = replayed(page, run, close=True)
            page.wait_for_timeout(1000)
            for shown in ("closed", "open"):
                if shown == "open":
                    bm_open_list(page, False)
                    page.wait_for_timeout(1000)
                now = r[f"{how}, the menu {shown}"] = [ok, page.evaluate("[MKB.image.name, MKB.stepper.steps]"), status(page), page.is_visible("#bm_list")]
                if not ok or now[1] != ["hello", 600] or "At “MB mini”" in now[2] or now[3] != (shown == "open"):
                    problems.append(f"{how}, then a Replay of hello, the menu {shown}: {now[1]}, the list's note (list shown: {now[3]}) says {now[2]!r} "
                                    "(want hello at 600, no note that it is at MB)")
            bm_close_menu(page)
    finally:
        ctx.close()


def dl_replayrestore(browser, base, problems, r):
    """A3zc item 3 (verifier v3zb/s/h6/notes-restore-*): the minified Linux with a snapshot at 250, stepped to 300, a Replay of
    a run of hello whose bzImage is still fetched (held), then the snapshot's Restore: once the fetch ended hello booted and
    replayed over the restored machine, under the note "Restored ...". A Restore cancels the pending Replay as a Go or a
    link does (A3zb): the minified Linux stays at 250, the run's status says the replay did not start."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    held = []
    try:
        page = ctx.new_page()
        run = hello_run(page, base, "a3zc=restore")
        opened(page, f"{base}/index.html?kernel={OTHER}&paused=1&mips=10", OTHER)
        step_n(page, 250)
        snap = snap_save(page, 1, False)["rows"][0]["id"]
        step_n(page, 50)
        page.evaluate("window.WAS = MKB.stepper")
        ctx.route("**/kernels/hello/bzImage*", lambda route: held.append(route))
        click_row(page, run, "bmreplay")
        wait_for(lambda: held, 30, 0.1)
        page.wait_for_timeout(800)
        bm_close_menu(page)
        show_tab(page, "snapshots")
        snap_click(page, f"#snapshots tr[data-id='{snap}'] button.restore", False)
        wait_for(lambda: page.get_attribute("#snap_status", "data-restored") == snap, 60, 0.2)
        mid = r["restored"] = [page.evaluate("[MKB.stepper.steps, !!MKB.INPUT.next]"), page.inner_text("#run_status")]
        ctx.unroute("**/kernels/hello/bzImage*")
        for x in held:
            try:
                x.continue_()
            except Exception:  # noqa: BLE001 (gone with the cancelled load)
                pass
        page.wait_for_timeout(8000)
        aft = r["the fetch ended"] = [page.evaluate("[MKB.image.name, MKB.stepper === window.WAS, MKB.stepper.steps, !!MKB.INPUT.replay, !!MKB.INPUT.next]"),
                                      page.inner_text("#run_status"), page.inner_text("#snap_status")]
        if mid[0] != [250, False] or "did not start" not in mid[1]:
            problems.append(f"Restore while the Replay's kernel is fetched: {mid} (want the machine at 250, the Replay cancelled and said so)")
        if aft[0] != [OTHER, True, 250, False, False] or not aft[2].startswith("Restored"):
            problems.append(f"once hello's bzImage came: {aft} (want the restored minified Linux at 250, no replay)")
    finally:
        ctx.close()


def dl_diskname(browser, base, problems, r):
    """A3zc item 5 (verifier v3zb/s/h2/rows-hello-over-mini.bin-after): mini.bin from disk runs, then a Replay of a run of
    hello booted hello and the From disk field still named mini.bin. Once a listed kernel runs (the Replay's, or one
    picked in the Kernel menu) the field names no file; while mini.bin runs it does. A3zd item 3 (verifier v3zc): also
    after a hello snapshot's Switch (Snapshots tab) and its Restore then, and after the Restore of a snapshot of mini.bin
    while mini.bin runs (the field names mini.bin again)."""
    from tests.browser.bmfollow import booted, file_of
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        run = hello_run(page, base, "a3zc=disk")
        hsnap = snap_save(page, 1, False)["rows"][0]["id"]
        minibin = file_of(base, f"kernels/{OTHER}/bzImage", "mini.bin")
        for how in ("a Replay of hello", "hello picked in the Kernel menu", "the Switch of a hello snapshot"):
            booted(page, lambda: page.set_input_files("#file", minibin))
            pause(page)
            show_tab(page, "machine")
            disk = r[how + ": mini.bin runs"] = [page.evaluate("MKB.image.name"), page.input_value("#file")]
            if not disk[1].endswith("mini.bin"):
                problems.append(f"{how}: while mini.bin from disk runs the From disk field says {disk[1]!r}")
            if how.startswith("a Replay"):
                ok = replayed(page, run)
            elif how.startswith("the Switch"):
                show_tab(page, "snapshots")
                booted(page, lambda: snap_click(page, f"#snapshots tr[data-id='{hsnap}'] button.snapswitch", False))
                ok = wait_for(lambda: page.evaluate("MKB.image.name === 'hello' && MKB.emuReady"), 60, 0.2)
            else:
                booted(page, lambda: page.select_option("#kernel", "hello"))
                ok = wait_for(lambda: page.evaluate("MKB.image.name === 'hello' && MKB.emuReady"), 60, 0.2)
            show_tab(page, "machine")
            now = r[how] = [ok, page.evaluate("MKB.image.name"), page.input_value("#file")]
            if not ok or now[1] != "hello" or now[2]:
                problems.append(f"{how} after mini.bin from disk: {now[1]} runs, the From disk field says {now[2]!r} (want it empty)")
            bm_close_menu(page)
        # The hello snapshot restored after its Switch, then a snapshot of mini.bin restored while mini.bin runs.
        for how, snap, want in (("the hello snapshot restored", hsnap, ("hello", "")), ("a snapshot of mini.bin restored", None, ("mini.bin", "mini.bin"))):
            if snap is None:
                booted(page, lambda: page.set_input_files("#file", minibin))
                pause(page)
                snap = next(x["id"] for x in snap_save(page, 2, False)["rows"] if x["id"] != hsnap)
                step_n(page, 50)
            show_tab(page, "snapshots")
            snap_click(page, f"#snapshots tr[data-id='{snap}'] button.restore", False)
            ok = wait_for(lambda: page.get_attribute("#snap_status", "data-restored") == snap, 60, 0.2)
            show_tab(page, "machine")
            now = r[how] = [ok, page.evaluate("MKB.image.name"), page.input_value("#file")]
            if not ok or now[1] != want[0] or not now[2].endswith(want[1]) or (not want[1] and now[2]):
                problems.append(f"{how}: {now[1]} runs (restored: {ok}), the From disk field says {now[2]!r} (want {want[0]} and {want[1] or 'no file'!r})")
    finally:
        ctx.close()


# (Read with the Snapshots tab shown: its run box is drawn only there.)
RUN_JS = """() => { const t = (id) => { const e = document.getElementById(id); return e ? e.textContent : null; };
  return { name: MKB.image && MKB.image.name, same: MKB.stepper === window.WAS, steps: MKB.stepper ? MKB.stepper.steps : -1,
  replay: MKB.INPUT.replay ? MKB.INPUT.replay.run.end.at : null, next: !!MKB.INPUT.next, ram: MKB.emuRam, menu: t('kernel') === null ? null : document.getElementById('kernel').value,
  run: t('run_status'), cls: (document.getElementById('run_status') || {}).className, snap: t('snap_status'), status: t('status') }; }"""


WHERE_JS = "() => [MKB.stepper.steps, MKB.stepper.nextPhys() >>> 0]"


def run_state(page):
    bm_close_menu(page)
    show_tab(page, "snapshots")
    return page.evaluate(RUN_JS)


def dl_replayswitch(browser, base, problems, r):
    """A3zd item 2 (verifier v3zc/s/h2/restorefetch-1280x900-dark-04-hello-snap-1b-switched): the minified Linux runs, and a
    Replay of a run of hello to 600 waits for hello's bzImage (the fetch held). A hello snapshot's Switch (Snapshots tab)
    then booted hello once the fetch ended, and the replay ran over the Switch's boot and said "Cannot replay hello to
    instruction 600: the run ends ... on the fast-forward ..." next to the Switch's own note. A Switch cancels the pending
    Replay as a Go, a link and a Restore do, and so does every other control that boots a machine meanwhile: a bookmark
    row's Switch, a kernel picked in the Kernel menu (hello itself too), a bzImage from disk, Enter in the command line,
    an initrd picked. The run's status says the replay did not start, and when the fetch ends no replay runs. A RAM pick
    boots nothing (the replay goes on, at the run's RAM), and a run file replayed meanwhile is the replay that runs.
    A3ze item 6 (verifier v3zd): also a bookmarks file imported (the replay goes on) and the Boot button (it boots the
    minified Linux again); after each, the count and EIP (the snapshot's after its Switch, the replay's end), the RAM
    menu on the machine's RAM, and the note of the bookmark's Switch saying where hello is (dl_switchpassed)."""
    from tests.browser.bmfollow import file_of
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    held = []
    try:
        page = ctx.new_page()
        run = hello_run(page, base, "a3zd=run")
        hsnap = snap_save(page, 1, False)["rows"][0]["id"]
        snap_at = page.evaluate(WHERE_JS)
        step_n(page, 200)
        show_tab(page, "snapshots")
        with page.expect_download(timeout=30000) as dl:
            page.click("#run_dl")
        with open(dl.value.path(), "rb") as f:
            runfile = {"name": "hello-800.mkbrun.json", "mimeType": "application/json", "buffer": f.read()}
        minibin = file_of(base, f"kernels/{OTHER}/bzImage", "mini.bin")
        junk = {"name": "a3zd.img", "mimeType": "application/octet-stream", "buffer": bytes(range(256)) * 16}

        def other_ram():
            return page.evaluate("[...document.getElementById('memory').options].map((o) => o.value).find((v) => Number(v) !== MKB.emuRam && Number(v) >= 8388608)")

        # what: (the control, what runs once the fetch ended: kernel, a replay to that count or None)
        acts = (
            ("the snapshot row's Switch", lambda: (bm_close_menu(page), show_tab(page, "snapshots"), snap_click(page, f"#snapshots tr[data-id='{hsnap}'] button.snapswitch", False)), "hello", None),
            ("the bookmark row's Switch", lambda: click_row(page, run, "bmswitch"), "hello", None),
            ("hello picked in the Kernel menu", lambda: (bm_close_menu(page), show_tab(page, "machine"), page.select_option("#kernel", "hello")), "hello", None),
            ("hello-os picked in the Kernel menu", lambda: (bm_close_menu(page), show_tab(page, "machine"), page.select_option("#kernel", "hello-os")), "hello-os", None),
            ("mini.bin from disk", lambda: (bm_close_menu(page), show_tab(page, "machine"), page.set_input_files("#file", minibin)), "mini.bin", None),
            ("Enter in the command line", lambda: (bm_close_menu(page), show_tab(page, "machine"), page.fill("#cmdline", "nokaslr a3zd=enter"),
                                                   page.press("#cmdline", "Enter")), OTHER, None),
            ("an initrd picked", lambda: (bm_close_menu(page), show_tab(page, "machine"), page.set_input_files("#initrd_file", junk)), OTHER, None),
            ("another RAM picked", lambda: (bm_close_menu(page), show_tab(page, "machine"), page.select_option("#memory", other_ram())), "hello", 600),
            ("a run file replayed", lambda: (bm_close_menu(page), show_tab(page, "snapshots"), page.set_input_files("#run_file", runfile)), "hello", 800),
            # A3ze item 6: a bookmarks file imported, the Boot button (ignored while a kernel is fetched, kernel.js loading(),
            # A3x): the replay goes on.
            ("a bookmarks file imported", lambda: (bm_open_list(page, False), page.set_input_files("#bm_import_file", bmfile)), "hello", 600),
            ("the Boot button", lambda: (bm_close_menu(page), show_tab(page, "machine"), page.click("#boot")), "hello", 600),
        )
        bmfile = {"name": "a3ze-bookmarks.json", "mimeType": "application/json",
                  "buffer": json.dumps({"bookmarks": [{**page.evaluate("(id) => MKB.BM.list.find((b) => b.id === id)", run["id"]), "id": "ba3ze1", "name": "R imported"}]}).encode()}
        fresh = {}

        def one(what, act, kernel, replay):
            opened(page, f"{base}/index.html?kernel={OTHER}&paused=1&mips=10", OTHER)
            page.evaluate("window.WAS = MKB.stepper")
            held.clear()
            ctx.route("**/kernels/hello/bzImage*", lambda route: held.append(route))
            try:
                click_row(page, run, "bmreplay")
                wait_for(lambda: held, 30, 0.1)
                page.wait_for_timeout(800)
                act()
                page.wait_for_timeout(2000)
                mid = r[what + ": during the fetch"] = run_state(page)
                if replay is None and ("did not start" not in mid["run"] or "to replay it" in mid["run"]):
                    problems.append(f"{what} while a Replay of hello waits for its kernel: the run's status says {mid['run']!r} (want that the replay did not start)")
            finally:
                ctx.unroute("**/kernels/hello/bzImage*")
                for x in held:
                    try:
                        x.continue_()
                    except Exception:  # noqa: BLE001 (gone with the cancelled load)
                        pass
            wait_for(lambda: page.evaluate("!MKB.INPUT.next && !MKB.replayActive() && !!MKB.image && (MKB.image.name !== 'hello' || !!MKB.stepper)"), 120, 0.3)
            page.wait_for_timeout(8000)
            aft = r[what + ": the fetch ended"] = run_state(page)
            bad = []
            if aft["name"] != kernel or aft["replay"] != replay or aft["next"]:
                bad.append(f"{aft['name']} runs, a replay to {aft['replay']} (want {kernel}, a replay to {replay})")
            if replay is None and ("did not start" not in aft["run"] or "Cannot replay" in aft["run"] or "running" in aft["cls"]):
                bad.append(f"the run's status says {aft['run']!r} (want only that the replay did not start)")
            if replay is not None and "matched" not in aft["run"]:
                bad.append(f"the run's status says {aft['run']!r} (want the replay to {replay} matched)")
            if what == "another RAM picked" and aft["ram"] != page.evaluate("(id) => MKB.BM.list.find((b) => b.id === id).t.run.ram", run["id"]):
                bad.append(f"the replay ran with {aft['ram']} of RAM, not its run's")
            # A3ze item 6: where the machine is, and the RAM menu on the machine that runs.
            at = page.evaluate(WHERE_JS)
            r[what + ": the machine, the RAM menu"] = [at, page.input_value("#memory"), aft["ram"]]
            # (A Switch boots hello afresh, the snapshot then restorable on its row: each such boot ends where the others do.)
            if what in ("the snapshot row's Switch", "the bookmark row's Switch", "hello picked in the Kernel menu"):
                fresh[what] = at
                if at[0] == snap_at[0] or len({tuple(x) for x in fresh.values()}) > 1:
                    bad.append(f"hello booted afresh is at {at} (the replay's end and the snapshot: {snap_at}; the other fresh boots: {fresh})")
            if replay is not None and at[0] != replay:
                bad.append(f"the replay to {replay:,} left the machine at {at}")
            if page.input_value("#memory") != str(aft["ram"]):
                bad.append(f"the RAM menu says {page.input_value('#memory')}, the machine has {aft['ram']}")
            if what == "the bookmark row's Switch":
                bm_open_list(page, False)
                where_said(page, bad, r, what + ": its note", 600)
                bm_close_menu(page)
            if what == "a bookmarks file imported" and "ba3ze1" not in page.evaluate("MKB.BM.list.map((b) => b.id)"):
                bad.append("the bookmarks file's bookmark is not in the list")
            if bad:
                problems.append(f"{what} while a Replay of hello waits for its kernel, once the fetch ended: " + "; ".join(bad))

        for what, act, kernel, replay in acts:
            try:
                one(what, act, kernel, replay)
            except Exception as e:  # noqa: BLE001 (one control's failure; the others still run)
                problems.append(f"{what}: {type(e).__name__}: {str(e)[:400]}")
    finally:
        ctx.close()


AT_RE = re.compile(r"at instruction ([\d,]+)")


def where_said(page, problems, r, tag, at):
    """The "At “R run” ..." note of a position's bookmark (at: its count) once its machine runs: it says where the machine
    is when that is not at the position (A3ze item 3)."""
    n0 = page.evaluate("MKB.stepper.steps")
    said = status(page)
    n1 = page.evaluate("MKB.stepper.steps")
    r[tag] = [said, n0, n1, page.evaluate("MKB.runState")]
    m = AT_RE.search(said)
    if not said.startswith("At “R run”"):
        problems.append(f"{tag}: the note says {said!r} (want “R run” opened)")
    elif page.evaluate("!!MKB.stepper.uncounted"):
        if "this machine is not counted" not in said or m:
            problems.append(f"{tag}: v86's own loop ran the machine uncounted, and the note says {said!r} (want it to say that where it is is not known)")
    elif n0 == n1 == at:
        if "past" in said or m:
            problems.append(f"{tag}: the machine is at the position ({at:,}), the note says {said!r}")
    elif n0 > at and (" ran past it" not in said or not m or not at < int(m[1].replace(",", "")) <= n1):
        problems.append(f"{tag}: the machine is at {n0:,} to {n1:,}, past the position ({at:,}), and the note says {said!r} "
                        "(want it to say that it ran past it and where it is)")
    elif n1 < at and (" not got there" not in said or not m or int(m[1].replace(",", "")) != n1):
        problems.append(f"{tag}: the machine is at {n1:,}, before the position ({at:,}), and the note says {said!r}")
    return n1


def dl_switchpassed(browser, base, problems, r):
    """A3ze item 3 (verifier v3zd/s/h5/plainctl-1280x900-light-03-bmswitch-3-list): over the minified Linux at 300, the row's
    Switch of R run (hello at 600, no snapshot) boots hello, which runs on past 600 to its halt; the note said "At “R run”
    (EIP 0xf0fcc after 600 instructions)" with hello halted at 1,406,191. Decision: the Switch boots its kernel as before
    (no snapshot gets it to 600) and the note says that the machine ran past the position and where it is; the same for
    the row's Go on that machine and the link in a fresh tab. The note of a Go at the very count says no more."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        run = hello_run(page, base, "a3ze=pass")
        href = link_of(page, run)
        click_row(page, run, "bmgo")
        wait_for(lambda: status(page).startswith("At “R run”"), 30, 0.2)
        where_said(page, problems, r, "the row's Go at 600", 600)
        opened(page, f"{base}/index.html?kernel={OTHER}&paused=1&mips=10", OTHER)
        step_n(page, 300)
        page.evaluate("window.WAS = MKB.stepper")
        click_row(page, run, "bmswitch")
        ok = wait_for(lambda: page.evaluate("!MKB.BM.pending && !!MKB.stepper && MKB.stepper !== window.WAS && MKB.image.name === 'hello'") and
                      status(page).startswith("At “R run”"), 120, 0.2)
        if not ok:
            problems.append(f"the Switch of R run: {status(page)!r}")
            return
        where_said(page, problems, r, "the Switch, at once", 600)
        wait_for(lambda: page.evaluate("MKB.runState === 'paused'"), 120, 0.5)
        page.wait_for_timeout(1500)
        if where_said(page, problems, r, "the Switch, once hello stopped", 600) <= 600:
            problems.append(f"the case itself: hello did not run past 600 after the Switch: {r['the Switch, once hello stopped']}")
        bm_close_menu(page)
        click_row(page, run, "bmgo")
        page.wait_for_timeout(1000)
        where_said(page, problems, r, "then the row's Go", 600)
        # Before the position, and uncounted (v86's own loop ran hello to its halt).
        for q, what in (("paused=1&mips=10", "hello at 300, the row's Go"), ("speed=full&count=0&mips=real", "hello run uncounted, the row's Go")):
            opened(page, f"{base}/index.html?kernel=hello&{q}", "hello")
            if q.startswith("paused"):
                step_n(page, 300)
            else:
                wait_for(lambda: page.evaluate("MKB.runState === 'paused' && !!MKB.stepper.end"), 120, 0.3)
            click_row(page, run, "bmgo")
            wait_for(lambda: status(page).startswith("At “R run”"), 30, 0.2)
            page.wait_for_timeout(500)
            where_said(page, problems, r, what, 600)
            bm_close_menu(page)
        c2 = browser.new_context(viewport={"width": 390, "height": 844}, service_workers="block", **PHONE)
        try:
            p2 = c2.new_page()
            p2.goto(href)
            wait_for(lambda: p2.evaluate("!!(window.MKB && MKB.stepper && MKB.emuReady && MKB.BM && !MKB.BM.pending)") and status(p2).startswith("At “"), 300, 0.3)
            p2.wait_for_timeout(3000)
            where_said(p2, problems, r, "its link in a fresh tab (390x844)", 600)
        finally:
            c2.close()
    finally:
        ctx.close()


REPLAYGO_CASES = (dl_replaygo, dl_replaylate, dl_replaynote, dl_replayrestore, dl_diskname, dl_replayswitch, dl_switchpassed)
