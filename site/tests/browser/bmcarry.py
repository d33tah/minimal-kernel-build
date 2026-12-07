"""Suite bmapply's cases of what a replay, a bzImage from disk and a new RAM
size leave for later boots (plan A3q; bmapply.py runs them): a replay's
?fastforward=0 and command line, a bookmark of a bzImage from disk with a
listed kernel's bytes, the URL after a RAM change, and a snapshot of
debian-6.1-686 seen on debian-6.1-686-initrd."""

import json
import urllib.request
from urllib.parse import parse_qs, urlsplit

import jscov
from tests.browser.bmapply import RAM32, RUNNING, click_row, mark, opened, pick_initrd, row, step_n
from tests.browser.bmentry import DEB, DEB_I, MACHINE_JS, reloaded, url_kernel
from tests.browser.bmfollow import booted, file_of, follow, landed, pause, replayed, restored
from tests.browser.common import show_tab, wait_for
from tests.browser.hprun import MINI
from tests.browser.rndops import initrd_file

DEFAULT_CMDLINE = "nokaslr cryptomgr.notests"  # machtab.js
FIRST_WAY_JS = "MKB.stepper && MKB.stepper.way && MKB.stepper.way.hist.length ? MKB.stepper.way.hist[0].kind : null"


def own_cmdline(base, name):
    """The command line kernels.json gives the listed kernel name."""
    with urllib.request.urlopen(f"{base}/kernels.json", timeout=60) as f:
        k = next(x for x in json.load(f)["kernels"] if x["name"] == name)
    return k.get("cmdline", DEFAULT_CMDLINE)


def query(page):
    return parse_qs(urlsplit(page.url).query)


def first_way(page):
    """How the machine booted last went first: "ff" (the fast-forward to the kernel entry) or "step"."""
    wait_for(lambda: page.evaluate(FIRST_WAY_JS), 120, 0.1)
    return page.evaluate(FIRST_WAY_JS)


def picked(page, name):
    show_tab(page, "machine")
    booted(page, lambda: page.select_option("#kernel", name))
    page.wait_for_function(RUNNING, arg=name, timeout=300000)


def qa_ffcarry(browser, base, problems, r):
    """A3q item 2 (verifier j2 p2-binreplay, j4 p7-ffcarry): the minified
    Linux's bzImage loaded from disk as mini.bin, a position at about 300 k,
    replayed on the shipped kernel (without the fast-forward, as it ran).
    After it the URL has no ?fastforward=0, and a Kernel menu pick and a
    reload fast-forward again; a pick of debian-6.1-686-initrd boots with
    its own command line (8141f0b90: ?fastforward=0 stayed, every later boot
    stepped from the reset vector, and the replay's line went on)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel={MINI}&paused=1&speed=100000", MINI)
        booted(page, lambda: page.set_input_files("#file", file_of(base, f"kernels/{MINI}/bzImage", "mini.bin")))
        show_tab(page, "machine")
        page.click("#dbg_continue")
        wait_for(lambda: page.evaluate("MKB.stepper.steps") > 300_000, 120, 0.05)
        pause(page)
        b = mark(page, "of mini.bin", False)
        opened(page, f"{base}/index.html?kernel={MINI}&paused=1&speed=100000&x=1", MINI)
        replayed(page, b, problems, "replay", r)
        r["after the replay"] = [page.url.split("?")[-1], page.evaluate("MKB.booted.ff")]
        if "fastforward" in query(page):
            problems.append(f"after the replay the URL keeps ?fastforward=: {r['after the replay']}")
        picked(page, "hello-os")
        r["hello-os picked"] = first_way(page)
        page.reload()
        page.wait_for_function(RUNNING, arg="hello-os", timeout=300000)
        # (A3r: the pick put back the page's ?paused=1 of before the replay, so the
        # reload stops at the reset vector: its machine's fast-forward setting.)
        if query(page).get("paused") == ["1"]:
            r["hello-os reloaded"] = "ff" if page.evaluate("MKB.ffEnabled()") else "no fast-forward"
        else:
            r["hello-os reloaded"] = first_way(page)
        picked(page, MINI)
        r["minified picked"] = first_way(page)
        for k in ("hello-os picked", "hello-os reloaded", "minified picked"):
            if r[k] != "ff":
                problems.append(f"{k} after the replay: its boot went first {r[k]!r} (want the fast-forward, 'ff')")
        picked(page, DEB_I)
        r[DEB_I + " picked"] = page.evaluate(MACHINE_JS)
        if r[DEB_I + " picked"][2] != own_cmdline(base, DEB_I):
            problems.append(f"{DEB_I} picked after a replay of the minified Linux: {r[DEB_I + ' picked']} (want its own command line)")
    finally:
        ctx.close()


def qa_cmdline(browser, base, problems, r):
    """A3q item 3 (verifier j2 p2-cmdline, j4 p7-cmdline): a run of
    debian-6.1-686-initrd (command line with "break") replayed from hello;
    then debian-6.1-686 and hello-os picked in the Kernel menu, and a reload,
    each boot with its own command line (8141f0b90: -initrd's line went to
    every later boot, also after a reload)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel={DEB_I}&paused=1", DEB_I)
        step_n(page, 3000)
        b = mark(page, "initrd run", False)
        opened(page, f"{base}/index.html?kernel=hello&paused=1", "hello")
        replayed(page, b, problems, "replay", r)
        r["replayed"] = page.evaluate(MACHINE_JS)
        for name in (DEB, "hello-os", "reload"):
            if name == "reload":
                page.reload()
                page.wait_for_function(RUNNING, arg="hello-os", timeout=300000)
                name = "hello-os"
            else:
                picked(page, name)
            got = [page.evaluate(MACHINE_JS), query(page).get("cmdline")]
            r[name + " " + str(len(r))] = got
            if got[0][2] != own_cmdline(base, name):
                problems.append(f"{name} after a replay of {DEB_I}: {got} (want its own command line {own_cmdline(base, name)!r})")
    finally:
        ctx.close()


def qa_diskbm(browser, base, problems, r):
    """A3q item 4 (verifier j4 p4-diskbm): a position with its snapshot of a
    bzImage from disk with a listed kernel's bytes (hello's as a file called
    hello, the minified Linux's as mini.bin), seen on another listed kernel:
    its row does not say "not one of the listed kernels", its advice or
    Switch loads that kernel, and Restore restores (8141f0b90: "load that
    bzImage from disk", and the Switch refused)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        for kernel, path, fname, other in (("hello", "kernels/hello/bzImage", "hello", "hello-os"),
                                            (MINI, f"kernels/{MINI}/bzImage", "mini.bin", "hello")):
            opened(page, f"{base}/index.html?kernel={kernel}&paused=1&mips=10", kernel)
            booted(page, lambda: page.set_input_files("#file", file_of(base, path, fname)))
            pause(page)
            step_n(page, 2000)
            at = page.evaluate("MKB.stepper.steps")
            b = mark(page, fname + " from disk", True)
            opened(page, f"{base}/index.html?kernel={other}&paused=1&mips=10", other)
            got = row(page, b)
            r[fname + " on " + other] = got
            if not got or "not one of the listed kernels" in got["why"] or got["sw"] != "on":
                problems.append(f"{fname} from disk ({kernel}'s bytes), its bookmark on {other}: {got} (want its Switch to {kernel})")
                continue
            if got["why"]:
                r[fname + " done"] = follow(page, got["why"], b, problems, fname)
            else:
                booted(page, lambda: click_row(page, b, "bmswitch"))
                wait_for(lambda: not page.evaluate("MKB.BM.pending"), 60)
            r[fname + " switched"] = [page.evaluate("MKB.image.name"), url_kernel(page)]
            if r[fname + " switched"] != [kernel, kernel]:
                problems.append(f"{fname}'s Switch on {other}: {r[fname + ' switched']} (want {kernel} and ?kernel={kernel})")
            restored(page, b, at, problems, fname, r)
    finally:
        ctx.close()


def qa_ram(browser, base, problems, r):
    """A3q item 5 (verifier j4 p7-ram): RAM changes reach the URL, so a reload
    boots that size: "boot with that size" (32 MiB) followed, the RAM menu's
    pick booted, and an initrd from disk that boots with more RAM
    (8141f0b90: each reload booted 2 MiB)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10&mem={RAM32}", "hello")
        step_n(page, 2000)
        b = mark(page, "at 32 MiB", True)
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        r["says"] = row(page, b)["why"]
        r["done"] = follow(page, r["says"], b, problems, "size")
        steps = [("boot with that size", RAM32)]
        r["size followed"] = [page.evaluate("MKB.emuRam"), query(page).get("mem")]
        reloaded(page, "hello")
        r["size reloaded"] = page.evaluate("MKB.emuRam")
        show_tab(page, "machine")
        page.select_option("#memory", "2097152")
        booted(page, lambda: page.click("#boot"))
        steps.append(("the RAM menu's 2 MiB booted", 2097152))
        r["menu booted"] = [page.evaluate("MKB.emuRam"), query(page).get("mem")]
        reloaded(page, "hello")
        r["menu reloaded"] = page.evaluate("MKB.emuRam")
        pick_initrd(page, initrd_file("A"))
        ird = page.evaluate("MKB.emuRam")
        steps.append(("an initrd from disk picked", ird))
        r["initrd picked"] = [ird, query(page).get("mem")]
        reloaded(page, "hello")
        r["initrd reloaded"] = page.evaluate("MKB.emuRam")
        for (what, want), got in zip(steps, (r["size reloaded"], r["menu reloaded"], r["initrd reloaded"])):
            if got != want:
                problems.append(f"{what} ({want:,} bytes), then a reload: {got:,} bytes ({r})")
        if ird <= 2097152:
            problems.append(f"the initrd from disk booted with {ird:,} bytes (test setup: want more than 2 MiB)")
    finally:
        ctx.close()


def qa_deb686(browser, base, problems, r):
    """A3q item 6 (not tested before): a position with its snapshot of
    debian-6.1-686 past its kernel entry, seen on debian-6.1-686-initrd: its
    advice followed boots debian-6.1-686 without an initrd and with its own
    command line, and Restore restores; its Replay from -initrd boots
    debian-6.1-686 and matches."""
    jscov.hold()  # Debian's boots (under coverage about 20 times slower)
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel={DEB}&speed=full&count=0", DEB)
        wait_for(lambda: page.evaluate("MKB.stepper.sinceEntry > 0 && !MKB.ffActive"), 900, 0.1)
        pause(page)
        at, made = page.evaluate("MKB.stepper.steps"), page.evaluate(MACHINE_JS)
        b = mark(page, "on the plain entry", True)
        if not b["t"].get("snap"):
            problems.append(f"no snapshot with the bookmark at {at:,} (test setup)")
            return
        wait_for(lambda: page.evaluate("(id) => (MKB.snapshots.find((s) => s.id === id) || {}).where === 'stored'", b["t"]["snap"]), 60)
        r["made"] = [at, made]
        opened(page, f"{base}/index.html?kernel={DEB_I}&paused=1", DEB_I)
        got = row(page, b)
        r["on -initrd"] = got
        r["done"] = follow(page, got["why"] if got else "", b, problems, "on -initrd") if got and got["why"] else None
        if got and not got["why"] and got["sw"] == "on":
            booted(page, lambda: click_row(page, b, "bmswitch"))
            wait_for(lambda: not page.evaluate("MKB.BM.pending"), 120)
        now = page.evaluate(MACHINE_JS)
        r["followed"] = [now, url_kernel(page)]
        if now[:3] != made[:3] or url_kernel(page) != DEB:
            problems.append(f"{DEB}'s bookmark on {DEB_I}, followed: {r['followed']} (want {made[:3]} and ?kernel={DEB})")
        restored(page, b, at, problems, "on -initrd", r)
        landed(page, b, problems, "on -initrd", r)
        opened(page, f"{base}/index.html?kernel={DEB_I}&paused=1&x=1", DEB_I)
        row(page, b)
        replayed(page, b, problems, "replay from -initrd", r)
        now = page.evaluate(MACHINE_JS)
        r["replayed"] = [now, url_kernel(page), page.evaluate("MKB.stepper.steps")]
        if now[:3] != made[:3] or url_kernel(page) != DEB or r["replayed"][2] != at:
            problems.append(f"the Replay of {DEB}'s bookmark from {DEB_I}: {r['replayed']} (want {made[:3]} at {at:,}, ?kernel={DEB})")
    finally:
        ctx.close()
        jscov.release()


CARRY_CASES = (qa_ffcarry, qa_cmdline, qa_diskbm, qa_ram, qa_deb686)
