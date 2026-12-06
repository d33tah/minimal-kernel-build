"""Suite bmapply's cases that follow the advice the page gives (plan A3o;
bmapply.py runs them): every "do this" in a bookmark's row, its Switch's
note, a link's note, a Restore's or a Replay's reason and the Snapshots
tab's is done with the page's own controls, and the bookmark then lands or
its snapshot restores. Also the list's headings, the reasons drawn while a
replay boots, a switch that expires, and a Restore pressed while a step back
is running."""

import pathlib
import re
import tempfile
import urllib.request

import jscov
from playwright.sync_api import Error as PlaywrightError
from tests.browser.bmapply import RAM32, click_row, import_marks, mark, opened, pick_initrd, row, status, step_n
from tests.browser.common import bm_close_menu, bm_open_list, show_tab, snap_click, wait_for
from tests.browser.rndops import initrd_file
from tests.browser.ways import still

DEB = "debian-6.1-686-initrd"
NEW_BOOT = "MKB.stepper && MKB.stepper !== window.WAS && MKB.emuReady && MKB.runState !== 'off'"
MY_IMG = {"name": "my.img", "mimeType": "application/octet-stream", "buffer": b"M" * 4096}
# The heading of the group a row is listed under.
HEAD_JS = """(id) => { let h = null; for (const e of document.querySelectorAll('#bm_list > li')) {
  if (e.classList.contains('bmghead')) h = e.textContent; else if (e.dataset.id === id) return h; } return null; }"""
SW_TITLE_JS = """(id) => { const s = document.querySelector('#bm_list .bmrow[data-id="' + id + '"] .bmswitch'); return s ? s.title : null; }"""

# What the advice says to do, in the order it says it: (kind, its argument).
STEPS = (("clear", re.compile(r"[Cc]lear the initrd(?: “[^”]+”)? \(Machine tab\)")),
         ("pick", re.compile(r"[Pp]ick the (?:initrd|file) “([^”]+)”")),
         ("kmenu", re.compile(r"[Pp]ick (\S+) in the Kernel menu")),
         ("switch", re.compile(r"[Ii]ts Switch in this list|use its Switch again")),
         ("size", re.compile(r"[Bb]oot with that size")),
         ("disk", re.compile(r"[Ll]oad that (?:build's )?bzImage from disk(?: \(Machine tab\))?(?: with the initrd “([^”]+)”)?")),
         ("replay", re.compile(r"[Ii]ts Replay gets there again")),
         ("rebuild", re.compile(r"[Rr]ebuild and boot")))


def pause(page):
    """The Machine tab's Pause, where the machine runs; one that stops by
    itself meanwhile (a halt, a stop) disables it before the click lands
    (CI run 47546637539: fo_replaydbg)."""
    show_tab(page, "machine")
    try:
        if page.is_enabled("#dbg_pause"):
            page.click("#dbg_pause", timeout=3000)
    except PlaywrightError:
        pass
    still(page)


def steps_of(text):
    found = sorted((m.start(), k, m.group(1) if rx.groups else None) for k, rx in STEPS for m in rx.finditer(text))
    return [(k, a) for _, k, a in found]


# A row's reasons, one after another; each says its own steps.
REASONS = re.compile(r" (?=(?:Replay is off|Restore is off|Restore cannot work here|Not for this machine|Replay cannot run here): )")


def advice(text):
    """The first of text's reasons that says something to do."""
    return next((x for x in REASONS.split(text) if steps_of(x)), text)


def booted(page, act, timeout=300):
    """act() boots the machine again: wait for the new boot."""
    page.evaluate("window.WAS = MKB.stepper")
    act()
    return page.wait_for_function(NEW_BOOT, timeout=timeout * 1000) and True


def follow(page, text, b, problems, tag, files=None, disk=None, snap=None, rebuild=None):
    """Do what text says, as a user would: b's row (or the Snapshots tab's
    row of snap) for a Switch or a Replay, files (name -> file) for an
    initrd to pick, disk for a bzImage to load, rebuild() to rebuild with
    the build's edits. The steps done."""
    done = []
    text = advice(text)
    for kind, arg in steps_of(text):
        done.append(kind + (":" + arg if arg else ""))
        # (The Machine tab's controls with the menu closed, as a user has them.)
        bm_close_menu(page)
        show_tab(page, "machine")
        if kind == "clear":
            booted(page, lambda: page.click("#initrd_clear"))
        elif kind == "pick":
            if arg not in (files or {}):
                problems.append(f"{tag}: the advice names the initrd {arg!r}, which the user does not have: {text!r}")
                return done
            booted(page, lambda: page.set_input_files("#initrd_file", files[arg]))
        elif kind == "kmenu":
            if page.input_value("#kernel") == arg:
                problems.append(f"{tag}: the advice says to pick {arg} in the Kernel menu, and {arg} is picked there already: {text!r}")
                return done
            booted(page, lambda: page.select_option("#kernel", arg))
        elif kind == "switch":
            page.evaluate("window.WAS = MKB.stepper")
            if snap:
                show_tab(page, "snapshots")
                snap_click(page, f"#snapshots tr[data-id='{snap}'] button.snapswitch", False)
            else:
                click_row(page, b, "bmswitch")
            wait_for(lambda: page.evaluate("!MKB.BM.pending && " + NEW_BOOT) or "not opened" in status(page), 300, 0.2)
        elif kind == "size":
            got = re.search(r"taken with ([\d,]+) KiB of RAM", text)
            page.select_option("#memory", str(int(got.group(1).replace(",", "")) * 1024))
            booted(page, lambda: page.click("#boot"))
        elif kind == "disk":
            booted(page, lambda: page.set_input_files("#file", disk))
            if arg:
                booted(page, lambda: page.set_input_files("#initrd_file", files[arg]))
        elif kind == "replay":
            click_row(page, b, "bmreplay")
            show_tab(page, "snapshots")
            wait_for(lambda: re.search(r"Replay matched|Replay differs|Cannot replay|Replay failed", page.inner_text("#run_status")), 300, 0.2)
            pause(page)
        elif kind == "rebuild" and rebuild:
            rebuild()
        else:
            problems.append(f"{tag}: the advice {kind!r} cannot be followed in this test: {text!r}")
            return done
    if not done:
        problems.append(f"{tag}: the text says nothing to do: {text!r}")
    return done


def landed(page, b, problems, tag, r):
    """b is this machine's now: listed under this kernel, and its name goes there."""
    bm_open_list(page, False)
    got = row(page, b)
    page.click(f'#bm_list .bmrow[data-id="{b["id"]}"] .bmgo')
    ok = got and got["group"] == "this" and wait_for(lambda: status(page).startswith("At “" + b["name"] + "”"), 30)
    r[tag + " landed"] = [got and got["group"], status(page), page.evaluate("[MKB.image.name, MKB.initrd && MKB.initrd.name]")]
    if not ok:
        problems.append(f"{tag}: after following the advice, {r[tag + ' landed']} (want the bookmark of this machine, at it)")
    return ok


def file_of(base, path, name):
    with urllib.request.urlopen(f"{base}/{path}", timeout=120) as f:
        return {"name": name, "mimeType": "application/octet-stream", "buffer": f.read()}


def fo_own(browser, base, problems, r):
    """A3o item 1 (verifier j3.log d2-debinitrd, j5.log d3-clear): a position
    of debian-6.1-686-initrd with its own initrd.img, then my.img picked.
    The row's, the Switch's and a link's advice, followed, gets the
    bookmark's machine back (ae79bce16: "Clear the initrd" booted no initrd,
    then "Pick debian-6.1-686-initrd in the Kernel menu", picked already).
    A3o item 3: the row is listed under a heading of the initrd, not "For
    another kernel"."""
    jscov.hold()  # Debian's boots (under coverage about 20 times slower)
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel={DEB}&speed=full&count=0", DEB)
        wait_for(lambda: page.evaluate("MKB.stepper.steps") > 80_000_000, 300, 0.1)
        pause(page)
        b = mark(page, "di1", False)
        files = {"my.img": MY_IMG}
        for how in ("row", "switch", "link"):
            pick_initrd(page, MY_IMG)
            pause(page)
            got = row(page, b)
            r[how + " row"] = got
            head = page.evaluate(HEAD_JS, b["id"])
            r[how + " heading"] = head
            if how == "row" and (not head or "another kernel" in head or "initrd" not in head):
                problems.append(f"the row of {DEB}'s bookmark with my.img is listed under {head!r} (want a heading of the initrd)")
            if how == "row":
                text = got["why"]
            elif how == "switch":
                click_row(page, b, "bmswitch")
                wait_for(lambda: "not opened" in status(page) or page.evaluate("!MKB.BM.pending && " + NEW_BOOT), 300, 0.2)
                text = status(page)
            else:
                href = page.evaluate(f"document.querySelector('#bm_list .bmrow[data-id=\"{b['id']}\"] a.bmlink').href")
                page.goto(page.evaluate("location.href.split('#')[0]") + "#" + href.split("#", 1)[1])
                wait_for(lambda: "not opened" in status(page), 60, 0.2)
                text = status(page)
            r[how + " says"] = text
            if "not opened" in text or how == "row":
                r[how + " done"] = follow(page, text, b, problems, how, files)
            landed(page, b, problems, how, r)
            if page.evaluate("[MKB.image.name, MKB.initrd && MKB.initrd.name]") != [DEB, "initrd.img"]:
                problems.append(f"{how}: following the advice left {page.evaluate('[MKB.image.name, MKB.initrd && MKB.initrd.name]')}")
        # From hello with my.img: the row says its Switch loads the kernel with its own initrd.
        opened(page, f"{base}/index.html?kernel=hello&paused=1", "hello")
        pick_initrd(page, MY_IMG)
        pause(page)
        text = row(page, b)["why"]
        r["from hello says"] = text
        r["from hello done"] = follow(page, text, b, problems, "from hello", files)
        landed(page, b, problems, "from hello", r)
        if page.evaluate("[MKB.image.name, MKB.initrd && MKB.initrd.name]") != [DEB, "initrd.img"]:
            problems.append(f"from hello: following the advice left {page.evaluate('[MKB.image.name, MKB.initrd && MKB.initrd.name]')}")
    finally:
        ctx.close()
        jscov.release()


def fo_hello(browser, base, problems, r):
    """A3o item 1, the other advice texts on hello and hello-os with an
    initrd from disk (same.img A and B): each followed, the bookmark lands.
    A3o item 3: a bookmark of the same kernel with other initrd bytes is
    listed under a heading of the initrd."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    a, bb = initrd_file("A"), initrd_file("B")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        step_n(page, 2000)
        plain = mark(page, "plain", False)
        pick_initrd(page, a)
        still(page)
        step_n(page, 3000)
        with_a = mark(page, "with A", False)
        # Another same.img (B): "pick the file it was made with".
        pick_initrd(page, bb)
        still(page)
        head = page.evaluate(HEAD_JS, with_a["id"])
        r["same name heading"] = head
        if not head or "another kernel" in head or "initrd" not in head:
            problems.append(f"the bookmark of hello with another same.img is listed under {head!r} (want a heading of the initrd)")
        r["same name"] = follow(page, row(page, with_a)["why"], with_a, problems, "same name", {"same.img": a})
        landed(page, with_a, problems, "same name", r)
        # Without an initrd, on hello with one: its Switch boots hello again without one.
        page.evaluate("window.WAS = MKB.stepper")
        click_row(page, plain, "bmswitch")
        wait_for(lambda: page.evaluate("!MKB.BM.pending && " + NEW_BOOT) or "not opened" in status(page), 120, 0.2)
        got = [status(page), page.evaluate("[MKB.image.name, MKB.initrd && MKB.initrd.name]")]
        r["plain's Switch on hello + A"] = got
        if not got[0].startswith("At “plain”") or got[1][1]:
            problems.append(f"the Switch of hello's bookmark without an initrd on hello + same.img: {got}")
        # Its row's "clear the initrd", followed.
        pick_initrd(page, a)
        still(page)
        r["plain on hello + A"] = follow(page, row(page, plain)["why"], plain, problems, "plain", {"same.img": a})
        landed(page, plain, problems, "plain", r)
        # On hello-os without an initrd: the bookmark of hello + A, its row and its Switch.
        for how in ("row", "switch"):
            show_tab(page, "machine")
            booted(page, lambda: page.select_option("#kernel", "hello-os"))
            if page.evaluate("!!MKB.initrd"):
                booted(page, lambda: page.click("#initrd_clear"))
            still(page)
            if how == "row":
                text = row(page, with_a)["why"]
            else:
                click_row(page, with_a, "bmswitch")
                wait_for(lambda: "not opened" in status(page) or page.evaluate("!MKB.BM.pending && " + NEW_BOOT), 120, 0.2)
                text = status(page)
            r["hello-os " + how + " says"] = text
            r["hello-os " + how] = follow(page, text, with_a, problems, "hello-os " + how, {"same.img": a})
            landed(page, with_a, problems, "hello-os " + how, r)
        # hello-os with A picked, the bookmark without an initrd: its row's advice.
        show_tab(page, "machine")
        booted(page, lambda: page.select_option("#kernel", "hello-os"))
        still(page)
        text = row(page, plain)["why"]
        r["plain on hello-os + A says"] = text
        r["plain on hello-os + A"] = follow(page, text, plain, problems, "plain on hello-os", {"same.img": a})
        landed(page, plain, problems, "plain on hello-os", r)
    finally:
        ctx.close()


def restored(page, b, at, problems, tag, r):
    pause(page)
    click_row(page, b, "bmrestore")
    ok = wait_for(lambda: status(page).startswith("Restored") and page.evaluate("MKB.stepper.steps") == at, 60)
    r[tag + " restore"] = [status(page), page.evaluate("MKB.stepper.steps"), at, page.evaluate("MKB.emuRam")]
    if not ok:
        problems.append(f"{tag}: after following the advice, Restore: {r[tag + ' restore']} (want restored at {at:,})")


def fo_ram(browser, base, problems, r):
    """A3o items 1 and 5: a position with its snapshot of hello at 32 MiB,
    seen at 2 MiB: the row's "boot with that size", followed, and Restore
    restores. One of hello with same.img, seen on hello-os without an
    initrd: its row's advice does not say to boot with that size after its
    Switch, which boots at that size (ae79bce16: "Pick the initrd ..., then
    its Switch in this list loads hello, then boot with that size");
    followed, Restore restores."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    a = initrd_file("A")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10&mem={RAM32}", "hello")
        step_n(page, 4000)
        at = page.evaluate("MKB.stepper.steps")
        b = mark(page, "at 32 MiB", True)
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        still(page)
        r["2 MiB says"] = row(page, b)["why"]
        r["2 MiB done"] = follow(page, r["2 MiB says"], b, problems, "2 MiB")
        restored(page, b, at, problems, "2 MiB", r)
        pick_initrd(page, a)
        still(page)
        # The Snapshots tab's Switch of that snapshot (without an initrd) on
        # hello + same.img: it boots hello without one at 32 MiB, and the
        # snapshot then restores there, as its title says.
        show_tab(page, "snapshots")
        sel = f"#snapshots tr[data-id='{b['t']['snap']}']"
        wait_for(lambda: page.evaluate(f"!!document.querySelector(\"{sel} button.snapswitch\")"), 20)
        r["snapshots tab switch title"] = page.evaluate(f"(document.querySelector(\"{sel} button.snapswitch\") || {{}}).title || ''")
        page.evaluate("window.WAS = MKB.stepper")
        snap_click(page, f"{sel} button.snapswitch", False)
        ok = wait_for(lambda: page.evaluate(NEW_BOOT), 60)
        if ok:
            pause(page)
            show_tab(page, "snapshots")
            wait_for(lambda: page.evaluate(f"!!document.querySelector(\"{sel} button.restore\")"), 20)
            snap_click(page, f"{sel} button.restore", False)
            ok = wait_for(lambda: page.get_attribute("#snap_status", "data-restored") == b["t"]["snap"], 30)
        r["snapshots tab switch"] = [page.evaluate("[MKB.image.name, MKB.initrd && MKB.initrd.name, MKB.emuRam, MKB.stepper.steps]"),
                                     page.inner_text("#snap_status")[:160]]
        if not ok or "can be restored" not in r["snapshots tab switch title"]:
            problems.append(f"the Snapshots tab's Switch of hello's snapshot on hello + same.img: {r['snapshots tab switch title']!r}, "
                            f"{r['snapshots tab switch']} (want hello without an initrd at 32 MiB, restored)")
        pick_initrd(page, a)
        still(page)
        step_n(page, 3000)
        at = page.evaluate("MKB.stepper.steps")
        ba = mark(page, "A with snapshot", True)
        r["A ram"] = page.evaluate("MKB.emuRam")
        opened(page, f"{base}/index.html?kernel=hello-os&paused=1&mips=10", "hello-os")
        still(page)
        text = row(page, ba)["why"]
        r["hello-os says"] = text
        if "with that size" in text:
            problems.append(f"on hello-os the row says to boot with that size after its Switch, which boots at that size: {text!r}")
        r["hello-os done"] = follow(page, text, ba, problems, "hello-os", {"same.img": a})
        restored(page, ba, at, problems, "hello-os", r)
    finally:
        ctx.close()


def replayed(page, b, problems, tag, r):
    """b's Replay pressed: it matches the recording, at b's count."""
    click_row(page, b, "bmreplay")
    show_tab(page, "snapshots")
    wait_for(lambda: re.search(r"Replay matched|Replay differs|Cannot replay|Replay failed", page.inner_text("#run_status")), 300, 0.2)
    r[tag + " replay"] = [page.inner_text("#run_status")[:300], page.evaluate("MKB.image.name")]
    if not page.inner_text("#run_status").startswith("Replay matched"):
        problems.append(f"{tag}: the Replay after following the advice: {r[tag + ' replay']}")


def fo_disk(browser, base, problems, r):
    """A3o item 1: a bzImage from disk (hello-os's bytes as mine.bin), a
    position of it with its snapshot and one of it with same.img, seen on
    hello: the row's "load that bzImage from disk", the Switch's "... with
    the initrd" and the Snapshots tab Switch's "... to restore", followed,
    land, replay and restore. A run of hello-os's bytes under hello's name (another
    build of hello, as an older page's hello was): its Replay on hello says
    to load that build's bzImage from disk; followed (the file called
    bzImage), the bookmark is this machine's and its Replay matches
    (ae79bce16: the replay booted the shipped hello and differed)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    a = initrd_file("A")
    try:
        page = ctx.new_page()
        orig = file_of(base, "kernels/hello-os/bzImage", "mine.bin")
        # (16 zero bytes more: bytes no listed kernel has. A3q: a copy of a listed kernel's bzImage is that
        # kernel's, and its row's Switch loads it: bmcarry.py qa_diskbm.)
        mine = {**orig, "buffer": orig["buffer"] + bytes(16)}
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        show_tab(page, "machine")
        booted(page, lambda: page.set_input_files("#file", mine))
        still(page)
        step_n(page, 2000)
        b1 = mark(page, "mine", True)
        pick_initrd(page, a)
        still(page)
        step_n(page, 2000)
        b2 = mark(page, "mine with A", False)
        for b, how in ((b1, "row"), (b2, "switch")):
            opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
            still(page)
            if how == "row":
                text = row(page, b)["why"]
            else:
                click_row(page, b, "bmswitch")
                wait_for(lambda: "not opened" in status(page) or "not one of the listed" in status(page), 30, 0.2)
                text = status(page)
            r[how + " says"] = text
            r[how + " done"] = follow(page, text, b, problems, how, {"same.img": a}, disk=mine)
            landed(page, b, problems, how, r)
            if how == "row":
                # Its Replay's reason there ("... load that bzImage from disk (Machine tab) first"), done: it replays.
                replayed(page, b, problems, "row", r)
        # The Snapshots tab's Switch of its snapshot on hello: "load that bzImage from disk ... to restore", followed.
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        show_tab(page, "snapshots")
        sel = f"#snapshots tr[data-id='{b1['t']['snap']}']"
        wait_for(lambda: page.evaluate(f"!!document.querySelector(\"{sel} button.snapswitch\")"), 20)
        snap_click(page, f"{sel} button.snapswitch", False)
        wait_for(lambda: "not one of the listed" in page.inner_text("#snap_status"), 10)
        text = page.inner_text("#snap_status")
        r["snapshots tab says"] = text
        r["snapshots tab done"] = follow(page, text, b1, problems, "snapshots tab", disk=mine)
        show_tab(page, "snapshots")
        wait_for(lambda: page.evaluate(f"!!document.querySelector(\"{sel} button.restore\")"), 20)
        snap_click(page, f"{sel} button.restore", False)
        if not wait_for(lambda: page.get_attribute("#snap_status", "data-restored") == b1["t"]["snap"], 30):
            problems.append(f"the Snapshots tab: after following {text!r}, its snapshot did not restore: {page.inner_text('#snap_status')!r}")
        # A run of hello-os's bytes made under hello's name.
        opened(page, f"{base}/index.html?kernel=hello-os&mips=10", "hello-os")
        wait_for(lambda: page.get_attribute("#end_banner", "data-kind"), 120, 0.5)
        still(page)
        os_end = mark(page, "hello-os's end", False)
        old = {**os_end, "id": "bold", "name": "an older hello", "kernel": "hello", "build": "",
               "t": {**os_end["t"], "run": {**os_end["t"]["run"], "kernel": "hello", "kernelBuild": ""}}}
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        import_marks(page, [old])
        text = row(page, old)["why"]
        r["older says"] = text
        r["older done"] = follow(page, text, old, problems, "older", disk={**orig, "name": "bzImage"})
        got = row(page, old)
        r["older row"] = got
        if not got or got["group"] != "this" or got["why"]:
            problems.append(f"after loading that build's bzImage from disk, the row: {got} (want this machine's, no reason)")
        replayed(page, old, problems, "older", r)
    finally:
        ctx.close()


def fo_import(browser, base, problems, r):
    """A3o item 1: a position with its snapshot of hello, exported and
    imported into another browser: "its Replay gets there again",
    followed: the replay matches, at the bookmark's count."""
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
        other = two.new_page()
        opened(other, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / "mkb-bookmarks.json"
            f.write_text(pathlib.Path(dl.value.path()).read_text())
            bm_open_list(other, False)
            other.set_input_files("#bm_import_file", str(f))
            wait_for(lambda: status(other).startswith("Imported"), 10)
        text = row(other, b)["why"]
        r["says"] = text
        r["done"] = follow(other, text, b, problems, "imported", {})
        r["at"] = [other.evaluate("MKB.stepper.steps"), b["t"]["steps"], other.inner_text("#run_status")[:200]]
        if not other.inner_text("#run_status").startswith("Replay matched") or other.evaluate("MKB.stepper.steps") != b["t"]["steps"]:
            problems.append(f"following “its Replay gets there again”: {r['at']} (want a matched replay at the bookmark's count)")
    finally:
        one.close()
        two.close()


FOLLOW_CASES = (fo_own, fo_hello, fo_ram, fo_disk, fo_import)
