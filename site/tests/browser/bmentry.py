"""Suite bmapply's cases of which kernel a record is of and which one runs
(plan A3p; bmapply.py runs them): two listed kernels of one bzImage, a
bzImage from disk (its replay on the listed kernel of its bytes, a file
named as a listed kernel), the Snapshots tab's Switch, and the URL after a
switch, a Kernel menu pick, a replay and a reload."""

from urllib.parse import parse_qs, urlsplit

import jscov
from tests.browser.bmapply import RUNNING, click_row, mark, opened, pick_initrd, row, step_n
from tests.browser.bmfollow import HEAD_JS, booted, file_of, follow, landed, pause, replayed, restored
from tests.browser.common import show_tab, snap_click, wait_for
from tests.browser.hprun import MINI
from tests.browser.rndops import initrd_file
from tests.browser.ways import still

DEB_I, DEB = "debian-6.1-686-initrd", "debian-6.1-686"
MACHINE_JS = "[MKB.image.name, MKB.initrd && MKB.initrd.name, MKB.booted && MKB.booted.cmdline, MKB.emuRam]"
DIFF_JS = """(id) => { const b = MKB.BM.list.find((x) => x.id === id);
  return [MKB.bmDiff(b), MKB.snapKernelKey() === b.kernelKey, b.t.snap, MKB.snapsListed(), MKB.snapshots.map((s) => [s.id, s.where, s.kernel, s.ram])]; }"""
REPLAY_TITLE_JS ="(id) => document.querySelector('#bm_list .bmrow[data-id=\"' + id + '\"] .bmreplay').title"


def url_kernel(page):
    return (parse_qs(urlsplit(page.url).query).get("kernel") or [None])[0]


def reloaded(page, kernel):
    page.reload()
    page.wait_for_function(RUNNING, arg=kernel, timeout=300000)
    show_tab(page, "machine")


def pa_shared(browser, base, problems, r):
    """A3p item 1 (verifier o7-debsnap, o8-686): debian-6.1-686 and
    debian-6.1-686-initrd share a bzImage. A position with its snapshot of
    -initrd, seen on debian-6.1-686: listed under another kernel, its advice
    followed boots the -initrd entry (its initrd.img and command line), and
    Restore restores (a7ce33356: "For debian-6.1-686 with another initrd",
    its Switch booted debian-6.1-686's entry with initrd.img). A position of
    debian-6.1-686 seen on -initrd: followed, debian-6.1-686 without an
    initrd and with its own command line (a7ce33356: "Clear the initrd" gave
    -initrd without one)."""
    jscov.hold()  # Debian's boots (under coverage about 20 times slower)
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel={DEB_I}&speed=full&count=0", DEB_I)
        # (Past the kernel entry: no snapshot is taken on the fast-forward to it.)
        wait_for(lambda: page.evaluate("MKB.stepper.sinceEntry > 0 && !MKB.ffActive"), 900, 0.1)
        pause(page)
        at, made = page.evaluate("MKB.stepper.steps"), page.evaluate(MACHINE_JS)
        b = mark(page, "on the initrd entry", True)
        if not b["t"].get("snap"):
            problems.append(f"no snapshot with the bookmark at {at:,} (test setup)")
            return
        # (Its snapshot stored before the page goes: Debian's takes seconds.)
        wait_for(lambda: page.evaluate("(id) => (MKB.snapshots.find((s) => s.id === id) || {}).where === 'stored'", b["t"]["snap"]), 60)
        opened(page, f"{base}/index.html?kernel={DEB}&paused=1", DEB)
        plain = page.evaluate(MACHINE_JS)
        r["machines"] = [made, plain]
        got, head = row(page, b), page.evaluate(HEAD_JS, b["id"])
        r["on 686"] = [head, got]
        if head != "For another kernel" or f" is for {DEB_I}, and this machine has {DEB};" not in got["why"]:
            problems.append(f"{DEB_I}'s bookmark on {DEB}: {r['on 686']} (want another kernel's row naming both)")
        r["on 686 done"] = follow(page, got["why"], b, problems, "on 686")
        now = page.evaluate(MACHINE_JS)
        r["on 686 followed"] = [now, url_kernel(page), row(page, b), page.evaluate(DIFF_JS, b["id"])]
        if now[:3] != made[:3] or url_kernel(page) != DEB_I:
            problems.append(f"following the advice on {DEB}: {r['on 686 followed']} (want {made[:3]} and ?kernel={DEB_I})")
        restored(page, b, at, problems, "on 686", r)
        # Its Replay and its link from debian-6.1-686: the -initrd entry too.
        for how in ("replay", "link"):
            opened(page, f"{base}/index.html?kernel={DEB}&paused=1", DEB)
            if how == "replay":
                row(page, b)
                r["replay title"] = page.evaluate(REPLAY_TITLE_JS, b["id"])
                replayed(page, b, problems, "on 686", r)
            else:
                row(page, b)
                href = page.evaluate(f"document.querySelector('#bm_list .bmrow[data-id=\"{b['id']}\"] a.bmlink').href")
                page.goto(href)
                page.wait_for_function(RUNNING, arg=DEB_I, timeout=300000)
                wait_for(lambda: not page.evaluate("MKB.BM.pending"), 120)
            now = page.evaluate(MACHINE_JS)
            r[how + " from 686"] = [now, url_kernel(page)]
            if now[:3] != made[:3] or url_kernel(page) != DEB_I:
                problems.append(f"{how} of {DEB_I}'s bookmark from {DEB}: {r[how + ' from 686']} (want {made[:3]} and ?kernel={DEB_I})")
        # A position of debian-6.1-686, seen on -initrd.
        opened(page, f"{base}/index.html?kernel={DEB}&paused=1", DEB)
        step_n(page, 2000)
        b2 = mark(page, "on the plain entry", False)
        opened(page, f"{base}/index.html?kernel={DEB_I}&paused=1", DEB_I)
        got, head = row(page, b2), page.evaluate(HEAD_JS, b2["id"])
        r["on -initrd"] = [head, got]
        if head != "For another kernel" or f" is for {DEB}, and this machine has {DEB_I};" not in got["why"]:
            problems.append(f"{DEB}'s bookmark on {DEB_I}: {r['on -initrd']} (want another kernel's row naming both)")
        r["on -initrd done"] = follow(page, got["why"], b2, problems, "on -initrd")
        landed(page, b2, problems, "on -initrd", r)
        now = page.evaluate(MACHINE_JS)
        r["on -initrd followed"] = [now, url_kernel(page)]
        if now[:3] != plain[:3] or url_kernel(page) != DEB:
            problems.append(f"following the advice on {DEB_I}: {r['on -initrd followed']} (want {plain[:3]} and ?kernel={DEB})")
    finally:
        ctx.close()
        jscov.release()


def pa_diskreplay(browser, base, problems, r):
    """A3p items 2 and 6 (verifier o12-binreplay): the minified Linux's
    bzImage loaded from disk as mini.bin, run to about 1.6 M, a position
    with its snapshot. Its Replay on mini.bin matches, the URL names
    mini.bin and a reload says it is not kept. On the shipped minified
    Linux: the Replay's title names that kernel, the replay matches (the run
    had no fast-forward: a7ce33356 said "differs (1 input not at its
    recorded moment)"), the URL names minified-linux and a reload boots it
    (a7ce33356: "Boot mini.bin again", ?kernel=mini.bin)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        mini = file_of(base, f"kernels/{MINI}/bzImage", "mini.bin")
        opened(page, f"{base}/index.html?kernel={MINI}&paused=1&speed=100000", MINI)
        booted(page, lambda: page.set_input_files("#file", mini))
        show_tab(page, "machine")
        page.click("#dbg_continue")
        wait_for(lambda: page.evaluate("MKB.stepper.steps") > 1_600_000, 120, 0.05)
        pause(page)
        b = mark(page, "of mini.bin", True)
        replayed(page, b, problems, "on mini.bin", r)
        r["on mini.bin URL"] = url_kernel(page)
        if url_kernel(page) != "mini.bin":
            problems.append(f"after the replay on mini.bin the URL names {url_kernel(page)!r}")
        reloaded(page, "hello")
        note = page.inner_text("#url_kernel_note") if page.locator("#url_kernel_note").count() else ""
        r["reloaded on mini.bin"] = [page.evaluate("MKB.image.name"), note]
        if "“mini.bin” in the URL is not one of the listed kernels" not in note:
            problems.append(f"a reload after mini.bin ran: {r['reloaded on mini.bin']} (want hello, and a note that mini.bin is not kept)")
        # The note goes with the next kernel.
        booted(page, lambda: page.select_option("#kernel", "hello-os"))
        if page.locator("#url_kernel_note").count():
            problems.append(f"on hello-os, picked after that reload, the note stays: {page.inner_text('#url_kernel_note')!r}")
        opened(page, f"{base}/index.html?kernel={MINI}&paused=1&speed=100000", MINI)
        still(page)
        row(page, b)
        title = page.evaluate(REPLAY_TITLE_JS, b["id"])
        r["on the shipped kernel, title"] = title
        if not title.startswith(f"Boot {MINI} again"):
            problems.append(f"on {MINI} the Replay of mini.bin's run: {title!r} (want it to name {MINI}, which it boots)")
        replayed(page, b, problems, f"on {MINI}", r)
        r[f"on {MINI} URL"] = [url_kernel(page), page.evaluate("MKB.image.name")]
        if url_kernel(page) != MINI or page.evaluate("MKB.image.name") != MINI:
            problems.append(f"the replay on {MINI}: URL and kernel {r[f'on {MINI} URL']}")
        reloaded(page, MINI)
    finally:
        ctx.close()


def pa_named(browser, base, problems, r):
    """A3p item 5 (verifier o3-hosashello): hello-os's bzImage loaded from
    disk as a file called hello. A position with its snapshot of the
    shipped hello: its row does not call that file hello (shipped); its
    Switch loads hello and Restore restores (a7ce33356: "made on hello
    (shipped), and this machine has hello (shipped). Load that build's
    bzImage from disk", and no Switch)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        step_n(page, 3000)
        at = page.evaluate("MKB.stepper.steps")
        b = mark(page, "shipped hello", True)
        show_tab(page, "machine")
        booted(page, lambda: page.set_input_files("#file", file_of(base, "kernels/hello-os/bzImage", "hello")))
        still(page)
        got = row(page, b)
        r["row"] = [page.evaluate("MKB.image.name"), got]
        if not got or "(shipped), and this machine has hello (shipped)" in got["why"] or page.evaluate("MKB.image.name") == "hello":
            problems.append(f"the shipped hello's bookmark with hello-os's bytes from a file called hello: {r['row']}")
        if not got or "bzImage from disk" in got["why"]:
            problems.append(f"its advice cannot be followed (the file is that one): {got}")
            return
        # Another listed kernel's row: its Switch, which its reason names where there is more to do.
        if got["why"]:
            r["done"] = follow(page, got["why"], b, problems, "named hello")
        elif got["sw"] == "on":
            booted(page, lambda: click_row(page, b, "bmswitch"))
            wait_for(lambda: not page.evaluate("MKB.BM.pending"), 60)
        restored(page, b, at, problems, "named hello", r)
    finally:
        ctx.close()


def pa_snaptab(browser, base, problems, r):
    """A3p items 3 and 6 (verifier o9-snaptab): a snapshot of hello with
    same.img from disk, seen on hello-os: the Snapshots tab's Switch says
    to pick the initrd and then use its Switch again; followed, it restores
    (a7ce33356: only "Pick the initrd"). After the Switch the URL names hello
    and a reload boots it, also after a Kernel menu pick (a7ce33356:
    ?kernel=hello-os stayed)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    a = initrd_file("A")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        pick_initrd(page, a)
        still(page)
        step_n(page, 3000)
        at = page.evaluate("MKB.stepper.steps")
        b = mark(page, "with same.img", True)
        opened(page, f"{base}/index.html?kernel=hello-os&paused=1&mips=10", "hello-os")
        show_tab(page, "snapshots")
        sel = f"#snapshots tr[data-id='{b['t']['snap']}']"
        wait_for(lambda: page.evaluate(f"!!document.querySelector(\"{sel} button.snapswitch\")"), 20)
        snap_click(page, f"{sel} button.snapswitch", False)
        wait_for(lambda: "same.img" in page.inner_text("#snap_status"), 10)
        text = page.inner_text("#snap_status")
        r["says"] = text
        r["done"] = follow(page, text, b, problems, "snapshots tab", {"same.img": a}, snap=b["t"]["snap"])
        show_tab(page, "snapshots")
        ok = wait_for(lambda: page.evaluate(f"!!document.querySelector(\"{sel} button.restore\")"), 20)
        if ok:
            pause(page)
            show_tab(page, "snapshots")
            snap_click(page, f"{sel} button.restore", False)
            ok = wait_for(lambda: page.get_attribute("#snap_status", "data-restored") == b["t"]["snap"] and page.evaluate("MKB.stepper.steps") == at, 30)
        r["after"] = [page.evaluate(MACHINE_JS), page.inner_text("#snap_status")[:200], url_kernel(page)]
        if not ok:
            problems.append(f"the Snapshots tab: after following {text!r}: {r['after']} (want hello + same.img, restored at {at:,})")
        if url_kernel(page) != "hello":
            problems.append(f"after the Snapshots tab's Switch to hello the URL names {url_kernel(page)!r}")
        reloaded(page, "hello")
        show_tab(page, "machine")
        booted(page, lambda: page.select_option("#kernel", "hello-os"))
        r["Kernel menu"] = url_kernel(page)
        if url_kernel(page) != "hello-os":
            problems.append(f"after picking hello-os in the Kernel menu the URL names {url_kernel(page)!r}")
        reloaded(page, "hello-os")
    finally:
        ctx.close()


ENTRY_CASES = (pa_shared, pa_diskreplay, pa_named, pa_snaptab)
