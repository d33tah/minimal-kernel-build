"""Suite bmapply's cases of plan A3zb (bmapply.py runs them, after bmdeadlink.py's): a Replay whose kernel is still
fetched sets its run's settings only once its files came; a Go or a link on the machine that runs meanwhile cancels it
(dl_replaygo), and another kernel picked between its files and its boot gets the settings of before (dl_replaylate)."""

from tests.browser.bmapply import click_row, mark, opened, status, step_n
from tests.browser.bmdeadlink import BOOT_JS, OTHER, PHONE, URL_JS, link_of
from tests.browser.common import bm_close_menu, show_tab, wait_for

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


REPLAYGO_CASES = (dl_replaygo, dl_replaylate)
