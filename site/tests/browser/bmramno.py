"""Suite bmapply's cases of plan A3u (bmapply.py runs them): records made
at a RAM size the page no longer boots their kernel with. a1a3dc60c refuses
to boot a compressed kernel whose decompressor writes past the end of RAM
(debian-6.1-686 needs 32,816 KiB; at 18 MB v86 killed the tab), and an older
page (109c2558a) let it boot at 32 MB, so such records exist. Every path
that boots for one (its row's advice, Restore, Replay, Switch, the Snapshots
tab's Switch and Restore, a reload of a switch's URL) says at once why it
cannot, and what to do that works; and a refused boot drops what a replay
held for it.

The record is made the way the older page made it: the header check's
refusal is passed by for one boot (the image's payload_length read as 0,
as for a kernel without a compressed payload), the machine paused at the
reset vector, stepped and marked with a snapshot."""

import base64
import json
import re

from tests.browser.bmapply import click_row, mark, opened, row, status, step_n
from tests.browser.bmfollow import advice, booted, file_of, pause, steps_of
from tests.browser.common import bm_close_menu, show_tab, snap_click, wait_for

DEB = "debian-6.1-686"
RAM32 = 33554432
# debian-6.1-686's pref_address + init_size, the least RAM it boots with here.
NEED = "32,816 KiB"
RUN_JS = "(document.getElementById('run_status') || {}).textContent || ''"
SNAP_JS = "(document.getElementById('snap_status') || {}).textContent || ''"
MACHINE_JS = """() => ({ name: MKB.image && MKB.image.name, ram: MKB.emuRam, run: MKB.runState, kernelMenu: document.getElementById('kernel').value,
  url: location.search, replay: !!(MKB.INPUT && (MKB.INPUT.replay || MKB.INPUT.next)), clock: document.getElementById('clock_mips').value,
  status: (document.getElementById('status') || {}).textContent || '' })"""


def old_record(page, base, url, load=None):
    """The page at url (refused at 32 MB) or (load) after load(), then 32 MB booted with the refusal passed by:
    paused at the reset vector, 2,000 instructions, a bookmark with a snapshot. The bookmark."""
    page.goto(url)
    wait_for(lambda: page.evaluate("!!(window.MKB && MKB.image && MKB.kernels.length)"), 300)
    if load:
        load()
    show_tab(page, "machine")
    page.select_option("#memory", str(RAM32))
    page.evaluate("MKB.image.hdr.payload_length = 0")
    page.evaluate("MKB.startPaused = true")
    booted(page, lambda: page.click("#boot"))
    pause(page)
    step_n(page, 2000)
    b = mark(page, "old 32 MB", True)
    wait_for(lambda: page.evaluate("(id) => (MKB.snapshots.find((x) => x.id === id) || {}).where === 'stored'", b["t"]["snap"]), 60)
    bm_close_menu(page)
    return b


def says_why(text):
    """The text says why (the least RAM the kernel boots with) and gives no advice that is refused when followed."""
    return NEED in text and not re.search(r"[Bb]oot with that size|can be restored on its row|once a machine runs", text)


def ra_oldrec(browser, base, problems, r):
    """A3u item 1 and 2 (verifier h2/oldrec2): a bookmark with a snapshot of
    debian-6.1-686 at 32 MB. On debian-6.1-686 at its own 64 MB its row and
    Restore say why it cannot be restored and give no "boot with that size";
    its Replay says at once that it cannot run (a1a3dc60c: "Booting
    debian-6.1-686 to replay it..." for ever), and a Kernel menu pick of
    hello after that boots hello with its own settings and no replay
    (a1a3dc60c: "Replay differs from the recording (kernel, RAM) at
    instruction 2,000"); the same where the page could not know before the
    boot (kernels.json without min_ram): the refused boot drops the replay.
    From hello its Switch opens it or says why at once (a1a3dc60c:
    "Switching..." 120 s, then "did not start running in time"), and the
    Snapshots tab's Switch does not say "Switched ... can be restored on its
    row" with nothing running. A reload of a switch's URL at 32 MB says why
    at once (it waited 120 s)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        b = old_record(page, base, f"{base}/index.html?kernel={DEB}&paused=1&mem={RAM32}")
        r["record"] = {"kernel": b["kernel"], "ram": page.evaluate("MKB.emuRam"), "snap": b["t"]["snap"]}
        # On debian-6.1-686 at 64 MB: the row, its Restore.
        opened(page, f"{base}/index.html?kernel={DEB}&paused=1", DEB)
        got = r["row at 64 MB"] = row(page, b)
        if not got or not says_why(got["why"] + " " + got["title"]) or "size" in [k for k, _ in steps_of(advice(got["why"]))]:
            problems.append(f"its row on {DEB} at 64 MB: {got} (want it to say why the snapshot cannot be restored, {NEED}, and no 'boot with that size')")
        if got and got["restore"] == "on":
            click_row(page, b, "bmrestore")
            wait_for(lambda: status(page).startswith(("Restore", "“")), 10)
            r["Restore pressed"] = said = status(page)
            if not says_why(said):
                problems.append(f"its Restore pressed on {DEB} at 64 MB: {said!r} (want why, {NEED})")
        bm_close_menu(page)
        # Its Replay: refused at once, saying why.
        check_replay(page, b, problems, r, "")
        # The same where kernels.json does not say the least RAM: the boot is refused, and drops the replay.
        opened(page, f"{base}/index.html?kernel={DEB}&paused=1", DEB)
        page.evaluate("MKB.kernels.forEach((k) => { delete k.min_ram; })")
        check_replay(page, b, problems, r, " (no min_ram)")
        # From hello: the row's Switch.
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        rw = r["row on hello"] = row(page, b)
        if rw and rw["sw"] != "on":
            # No Switch: its row says why.
            if not says_why(rw["why"] + " " + rw["title"]):
                problems.append(f"its row on hello, no Switch: {rw} (want why, {NEED})")
        else:
            click_row(page, b, "bmswitch")
            wait_for(lambda: page.evaluate("!MKB.BM.pending"), 60)
            page.wait_for_timeout(1000)
            got = r["row Switch from hello"] = {**page.evaluate(MACHINE_JS), "bm": status(page)}
            landed = got["bm"].startswith("At “") and got["name"] == DEB
            if page.evaluate("MKB.BM.pending") or not (landed or ("not opened" in got["bm"] and says_why(got["bm"]))):
                problems.append(f"its Switch from hello, 60 s: {got} (want it opened on {DEB}, or why not at once)")
            if got["run"] != "off" and (f"kernel={got['name']}" not in got["url"] or got["kernelMenu"] != got["name"]):
                problems.append(f"its Switch from hello: the URL and the Kernel menu {got['url']!r}, {got['kernelMenu']!r} and {got['name']!r} runs")
        bm_close_menu(page)
        # From hello: the Snapshots tab's Switch of its snapshot.
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        show_tab(page, "snapshots")
        sel = f"#snapshots tr[data-id='{b['t']['snap']}'] button.snapswitch"
        if page.locator(sel).count():
            snap_click(page, sel, False)
            wait_for(lambda: not re.match(r"(Switching|Booting|Fetching)", page.evaluate(SNAP_JS)), 60)
            page.wait_for_timeout(1500)
            got = r["Snapshots Switch from hello"] = {"snap": page.evaluate(SNAP_JS), **page.evaluate(MACHINE_JS)}
            if got["snap"].startswith("Switched") and got["ram"] != RAM32 or got["run"] == "off" or not says_why(got["snap"]):
                problems.append(f"the Snapshots tab's Switch from hello: {got} (want why at once, {NEED}, and a machine still running)")
        else:
            sw = page.evaluate("(id) => { const t = document.querySelector(`#snapshots tr[data-id='${id}']`); return t ? t.textContent : null; }", b["t"]["snap"])
            r["Snapshots row"] = sw
            if not sw or NEED not in sw:
                problems.append(f"the Snapshots tab on hello: no Switch for the snapshot, and its row says {sw!r} (want why, {NEED})")
        # A reload of a switch's URL at 32 MB (the older page put ?mem= of the snapshot there).
        data = {"n": b["name"], "k": b["kind"], "t": b["t"], "kn": b["kernel"], "kk": b["kernelKey"], **({"bd": b["build"]} if b.get("build") else {})}
        q = base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()).decode().rstrip("=")
        page.goto(f"{base}/index.html?kernel={DEB}&paused=1&mips=10&mem={RAM32}&bm={q}")
        wait_for(lambda: page.evaluate("!!(window.MKB && MKB.BM && !MKB.BM.pending)"), 40)
        page.wait_for_timeout(1000)
        got = r["reload of a switch's URL"] = {"bm": status(page), "pending": page.evaluate("!!(MKB.BM && MKB.BM.pending)"), **page.evaluate(MACHINE_JS)}
        if got["pending"] or "not opened" not in got["bm"] or not says_why(got["bm"]):
            problems.append(f"a reload of a switch's URL at 32 MB, 40 s: {got} (want the bookmark not opened, saying why at once)")
    finally:
        ctx.close()


def check_replay(page, b, problems, r, tag):
    """b's Replay pressed on the machine open: refused at once with why; then hello picked boots hello as hello boots."""
    clock = page.input_value("#clock_mips")
    rw = row(page, b)
    if rw and rw["replay"] == "on":
        click_row(page, b, "bmreplay")
        bm_close_menu(page)
        wait_for(lambda: page.evaluate(RUN_JS).startswith("Cannot replay") or status(page).startswith("Cannot replay"), 30)
        page.wait_for_timeout(1000)
        said = r["Replay" + tag] = [page.evaluate(RUN_JS), status(page), page.evaluate(MACHINE_JS)]
        if not any(x.startswith("Cannot replay") and says_why(x) for x in said[:2]):
            problems.append(f"its Replay{tag}, 30 s: {said} (want it refused at once, saying why: {NEED})")
    else:
        r["Replay" + tag] = ["off", rw]
        if not rw or NEED not in (rw["why"] or ""):
            problems.append(f"its Replay{tag} is {rw and rw['replay']}, and its row says {rw} (want why, {NEED})")
    bm_close_menu(page)
    show_tab(page, "machine")
    booted(page, lambda: page.select_option("#kernel", "hello"))
    page.wait_for_timeout(1500)
    got = r["hello picked after the Replay" + tag] = {"run status": page.evaluate(RUN_JS), **page.evaluate(MACHINE_JS)}
    if got["replay"] or got["ram"] != 2097152 or got["run status"].startswith(("Replay differs", "Replay matched")) or got["clock"] != clock:
        problems.append(f"hello picked after the Replay{tag}: {got} (want hello at 2 MB with the clock {clock}, no replay)")


def ra_diskrec(browser, base, problems, r):
    """A3u item 1 (verifier h1/oldrec-disk): the same of debian-6.1-686's
    bzImage from disk (deb.bin) at 32 MB: from hello, its row and the
    Snapshots tab say why at once, and its Switch does not wait 120 s."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        deb = file_of(base, f"kernels/{DEB}/bzImage", "deb.bin")
        b = old_record(page, base, f"{base}/index.html?kernel=hello&paused=1&mips=10",
                       load=lambda: booted(page, lambda: page.set_input_files("#file", deb)))
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        got = r["row on hello"] = row(page, b)
        if not got or NEED not in got["why"] + got["title"] or re.search(r"[Bb]oot with that size|(?:loads|boots) [^.;]*with 32,768 KiB", got["why"]):
            problems.append(f"its row on hello: {got} (want why, {NEED}, and no step that boots 32 MB)")
        page.evaluate("window.WAS = MKB.stepper")
        if got and got["sw"] == "on":
            click_row(page, b, "bmswitch")
            wait_for(lambda: page.evaluate("!MKB.BM.pending"), 60)
            page.wait_for_timeout(1000)
            got = r["row Switch"] = {**page.evaluate(MACHINE_JS), "bm": status(page)}
            if page.evaluate("MKB.BM.pending") or not ("not opened" in got["bm"] and says_why(got["bm"])) or got["run"] == "off":
                problems.append(f"its Switch from hello, 60 s: {got} (want why it is not opened at once, {NEED}, and a machine still running)")
        bm_close_menu(page)
    finally:
        ctx.close()


RAMNO_CASES = (ra_oldrec, ra_diskrec)
