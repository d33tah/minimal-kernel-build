"""Suite bmapply's cases of plan A3v (bmapply.py runs them): positions that
no step in this page gets to. A record made by an older page (109c2558a) at
a RAM size this page no longer boots its kernel with (debian-6.1-686 at
32 MB; it needs 32,816 KiB) has a run that cannot be replayed here; where
its snapshot is not in this browser either (made without one, or opened
from a link or an import), or was also taken at that size, nothing gets
there. No row, status line, title or note may then offer a step the page
refuses (A3u's rows said "Its Switch in this list loads debian-6.1-686,
then its Replay gets there again", the Snapshots tab's Replay "Boot
debian-6.1-686 again and replay ...", and a bzImage from disk of no listed
kernel's bytes "load that bzImage from disk, then boot with that size"):
they say why, and that nothing gets there.

The records are made as in bmramno.py: the header check's refusal passed
by for one boot, paused at the reset vector, stepped, marked."""

import re

from tests.browser.bmapply import RAM32, click_row, mark, opened, status, step_n
from tests.browser.bmfollow import booted, file_of, pause
from tests.browser.bmramno import DEB, NEED
from tests.browser.bmident import PHONE_WIDE
from tests.browser.bmrndcheck import BM_ROWS_JS
from tests.browser.common import BM_NOTE_JS, bm_close_menu, bm_open_list, bm_state, show_tab, wait_for

HELLO_Q = "kernel=hello&paused=1&mips=10"
# Every text of a row: its reasons and its buttons' titles.
ROW_JS = """(id) => { const l = document.querySelector('#bm_list .bmrow[data-id="' + id + '"]'); if (!l) return null;
  const t = (c) => { const x = l.querySelector('.' + c); return x ? x.title : null; }, w = l.querySelector('.bmwhy');
  return { group: l.dataset.group, why: w ? w.textContent : '', sw: t('bmswitch'), restore: t('bmrestore'), replay: t('bmreplay'),
    go: t('bmgo'), link: t('bmlink') }; }"""
SNAP_JS = """(id) => { const r = document.querySelector(`#snapshots tr[data-id='${id}']`); if (!r) return null;
  const t = (c) => { const x = r.querySelector('button.' + c); return x ? x.title : null; };
  return { sw: t('snapswitch'), restore: t('restore'), replay: t('snapreplay'), why: (r.querySelector('.snapwhy') || {}).textContent || '' }; }"""
# A step the page refuses for such a record, offered: a Switch, a Replay, a size to boot with, a Restore.
OFFERS = re.compile(r"[Ii]ts Switch in this list|use its Switch again|[Bb]oot with that size|[Ii]ts Replay gets there again|with [\d,]+ KiB of RAM to restore")
# (A3w: the name's Go read "Switch to debian-6.1-686 and go to ...", refused when pressed; the link "opens this place".)
TITLE_OFFERS = {"sw": re.compile(r"^Load "), "replay": re.compile(r"^Boot "), "restore": re.compile(r"^Restore the snapshot"),
                "go": re.compile(r"^(Switch to |Go to )"), "link": re.compile(r"opens this place")}
NOTHING = "Nothing in this page gets to this position."
# A3w: a link's page that has settled: the kernels known, the link's jump said (or a machine running).
LINK_SAID_JS = "!!(window.MKB && MKB.kernels.length && MKB.BM && !MKB.BM.pending && document.getElementById('bm_status').textContent)"


def old_mark(page, url, name, snap, load=None, n=2000):
    """bmramno.py old_record, with or without a snapshot: the page at url, (load) after load(), 32 MB booted with the
    header check's refusal passed by, paused at the reset vector, n instructions, a bookmark. The bookmark."""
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
    step_n(page, n)
    if snap:
        b = mark(page, name, True)
        wait_for(lambda: page.evaluate("(id) => (MKB.snapshots.find((x) => x.id === id) || {}).where === 'stored'", b["t"]["snap"]), 60)
    else:
        bm_open_list(page, False)
        n0 = len(bm_state(page)["list"])
        page.click("#bm_here")
        page.wait_for_selector("#bm_dialog:not([hidden])")
        page.fill("#bm_name", name)
        if page.is_visible("#bm_snap") and page.is_checked("#bm_snap"):
            page.uncheck("#bm_snap")
        page.click("#bm_save")
        wait_for(lambda: len(bm_state(page)["list"]) == n0 + 1, 60)
        b = bm_state(page)["list"][-1]
    bm_close_menu(page)
    return b


def offered(text):
    """The steps text offers that the page refuses for a record no step gets to."""
    return OFFERS.findall(text or "")


def check_row(page, b, problems, r, tag, dead=True):
    """b's row: says why (the size it needs) and that nothing gets there, offers no step, and no button's title
    offers what it then refuses."""
    bm_open_list(page, False)
    # (A link's bookmark is a new one, of a new id: found by its name.)
    bid = next((x["id"] for x in bm_state(page)["list"] if x["name"] == b["name"]), b["id"])
    got = r[tag] = page.evaluate(ROW_JS, bid)
    bm_close_menu(page)
    if not got:
        problems.append(f"{tag}: no row for {b['name']!r}")
        return got
    texts = [got["why"]] + [got[k] or "" for k in ("sw", "restore", "replay", "go", "link")]
    bad = [x for t in texts for x in offered(t)] + [k for k, rx in TITLE_OFFERS.items() if got[k] and rx.search(got[k]) and (dead or k not in ("go", "link"))]
    if bad:
        problems.append(f"{tag}: the row of {b['name']!r} offers {bad}, which this page refuses: {got}")
    if dead and (NEED not in got["why"] or NOTHING not in got["why"]):
        problems.append(f"{tag}: the row of {b['name']!r} does not say why ({NEED}) and that nothing gets there: {got['why']!r}")
    return got


def check_said(text, problems, tag):
    """A status line about such a record: says why, offers nothing refused."""
    if offered(text) or NEED not in text:
        problems.append(f"{tag}: {text!r} (want why, {NEED}, and no step this page refuses)")


def da_nosnap(browser, base, problems, r):
    """A3v item 1 (verifier h2/old-D0-switch): positions made without a
    snapshot at 32 MB, of debian-6.1-686 (L0) and of its bzImage from disk
    (D0). On hello each row said "Its Switch in this list loads
    debian-6.1-686" and the Switch was refused; on debian-6.1-686 at 64 MB
    the row says why. Their Switch, pressed, says why and offers nothing."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        deb = file_of(base, f"kernels/{DEB}/bzImage", "deb.bin")
        l0 = old_mark(page, f"{base}/index.html?kernel={DEB}&paused=1&mem={RAM32}", "L0", False)
        d0 = old_mark(page, f"{base}/index.html?{HELLO_Q}", "D0", False, load=lambda: booted(page, lambda: page.set_input_files("#file", deb)))
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        for b in (l0, d0):
            got = check_row(page, b, problems, r, f"{b['name']} row on hello")
            if got and got["sw"] is not None:
                click_row(page, b, "bmswitch")
                wait_for(lambda: page.evaluate("!MKB.BM.pending") and status(page), 30)
                r[f"{b['name']} Switch"] = said = status(page)
                check_said(said, problems, f"{b['name']} Switch pressed on hello")
                bm_close_menu(page)
        opened(page, f"{base}/index.html?kernel={DEB}&paused=1", DEB)
        for b in (l0, d0):
            check_row(page, b, problems, r, f"{b['name']} row on {DEB} at 64 MB")
            check_go(page, b, problems, r, f"{b['name']} Go on {DEB} at 64 MB")
    finally:
        ctx.close()


def check_go(page, b, problems, r, tag):
    """A3w (verifier v3v/s/dead-L1-deb64-bmgo): the name (Go) of a row no step gets to says why at once, as its row
    does, and boots nothing; on debian-6.1-686 at 64 MB it moved the view to its EIP and said "At ...". The menu
    closed after."""
    page.evaluate("window.WAS = MKB.stepper; document.getElementById('bm_status').textContent = ''")
    click_row(page, b, "bmgo")
    wait_for(lambda: status(page), 10)
    page.wait_for_timeout(500)
    said = r[tag] = status(page)
    if said.startswith("At “") or "not opened" not in said or NOTHING not in said or page.evaluate("MKB.stepper !== window.WAS"):
        problems.append(f"{tag}: {said!r} (want why and that nothing gets there, no machine booted)")
    check_said(said, problems, tag)
    bm_close_menu(page)


def da_elsewhere(browser, base, problems, r):
    """A3v item 1 (verifier h1/link-L1-opened, import): positions with a
    snapshot at 32 MB (L1 listed, D1 from disk), opened in another browser
    (its snapshot is not there): from a link and from Export/Import. Their
    rows said "Its Replay gets there again" (on debian-6.1-686) and "Its
    Switch in this list loads debian-6.1-686, then its Replay gets there
    again" (on hello), and D1's link said "Its Switch in this list loads
    debian-6.1-686". Each says why and offers nothing. In the browser that
    has them, the Snapshots tab's Replay of their snapshots said "Boot
    debian-6.1-686 again and replay ..." on hello and on debian-6.1-686."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block", accept_downloads=True)
    try:
        page = ctx.new_page()
        deb = file_of(base, f"kernels/{DEB}/bzImage", "deb.bin")
        l1 = old_mark(page, f"{base}/index.html?kernel={DEB}&paused=1&mem={RAM32}", "L1", True)
        # (Another count: at L1's, deb.bin's bytes being the listed ones, the bookmark takes L1's snapshot.)
        d1 = old_mark(page, f"{base}/index.html?{HELLO_Q}", "D1", True, load=lambda: booted(page, lambda: page.set_input_files("#file", deb)),
                      n=2500)
        # The Snapshots tab in this browser, on hello and on debian-6.1-686 at 64 MB.
        for q, k in ((HELLO_Q, "hello"), (f"kernel={DEB}&paused=1", DEB)):
            opened(page, f"{base}/index.html?{q}", k)
            show_tab(page, "snapshots")
            page.wait_for_timeout(800)
            for b in (l1, d1):
                s = r[f"{b['name']} Snapshots row on {k}"] = page.evaluate(SNAP_JS, b["t"]["snap"])
                bad = s and ([k2 for k2, rx in TITLE_OFFERS.items() if s.get(k2) and rx.search(s[k2])] +
                             [x for t in (s["sw"], s["restore"], s["replay"]) for x in offered(t)])
                if not s or bad or NEED not in (s["replay"] or ""):
                    problems.append(f"{b['name']}: its snapshot's row in the Snapshots tab on {k}: {s} (want the Replay's title to say why, {NEED}, "
                                    f"and no title offering what is refused: {bad})")
        # On hello at 32 MB too, L1's row (bmrnd seed 7108 read "taken with 32,768 KiB of RAM, and this machine has
        # 32,768 KiB"): the machine's size is named only where it differs.
        opened(page, f"{base}/index.html?{HELLO_Q}&mem={RAM32}", "hello")
        got = check_row(page, l1, problems, r, "L1 row on hello at 32 MB")
        if got and "has 32,768 KiB" in got["why"]:
            problems.append(f"L1 row on hello at 32 MB: names the machine's size, which is the snapshot's: {got['why']!r}")
        bm_open_list(page, False)
        links = {b["name"]: page.evaluate("(id) => document.querySelector('#bm_list .bmrow[data-id=\"' + id + '\"] a.bmlink').href", b["id"]) for b in (l1, d1)}
        with page.expect_download() as dl:
            page.click("#bm_export")
        path = dl.value.path()
        bm_close_menu(page)
        # Links in a fresh browser. A3w (verifier v3v/s/link-L1-opened): L1's booted debian-6.1-686 at 64 MB and said
        # "At “L1 ...” (EIP ...)" under a row saying nothing gets there: nothing boots, the note says why at once.
        # Boot then starts the Kernel menu's kernel (it did nothing with no kernel loaded).
        for b, k in ((l1, DEB), (d1, "hello")):
            c2 = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
            try:
                p2 = c2.new_page()
                p2.goto(links[b["name"]])
                wait_for(lambda: p2.evaluate(LINK_SAID_JS), 300, 0.3)
                p2.wait_for_timeout(1500)
                said = r[f"{b['name']} link"] = status(p2)
                on, line = p2.evaluate("!!MKB.emulator"), p2.text_content("#status") or ""
                r[f"{b['name']} link, status line"] = line
                if offered(said) or on or said.startswith("At “") or "not opened" not in said or NOTHING not in said or "Nothing was booted" not in line:
                    problems.append(f"{b['name']}: its link in a fresh browser says {said!r} (status line {line!r}), a machine "
                                    f"{'booted' if on else 'not booted'} (want none booted, why, and nothing offered that is refused)")
                check_said(said, problems, f"{b['name']} link")
                check_row(p2, b, problems, r, f"{b['name']} row after its link")
                show_tab(p2, "machine")
                p2.click("#boot")
                if not wait_for(lambda: p2.evaluate("(n) => !!(MKB.image && MKB.image.name === n && MKB.stepper && MKB.runState !== 'off')", k), 300, 0.3):
                    problems.append(f"{b['name']}: Boot after its link did not boot {k}: {p2.text_content('#status')!r}")
            finally:
                c2.close()
        # Export, then Import in a fresh browser: on hello, then on debian-6.1-686 at 64 MB.
        c3 = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
        try:
            p3 = c3.new_page()
            opened(p3, f"{base}/index.html?{HELLO_Q}", "hello")
            bm_open_list(p3, False)
            p3.set_input_files("#bm_import_file", path)
            wait_for(lambda: status(p3).startswith("Imported"), 20)
            bm_close_menu(p3)
            for q, k in ((HELLO_Q, "hello"), (f"kernel={DEB}&paused=1", DEB)):
                opened(p3, f"{base}/index.html?{q}", k)
                for b in (l1, d1):
                    check_row(p3, b, problems, r, f"{b['name']} imported, row on {k}")
        finally:
            c3.close()
    finally:
        ctx.close()


def da_unlisted(browser, base, problems, r):
    """A3v item 1: a bzImage from disk of no listed kernel's bytes
    (debian-6.1-686's with its last byte changed, mod.bin) at 32 MB with a
    snapshot. On hello its row said "Load that bzImage from disk (Machine
    tab), then boot with that size" and the Snapshots tab's Switch "... with
    32,768 KiB of RAM to restore", and that size is refused: this page cannot
    know a bzImage's least RAM before it is loaded, so neither names the
    size. Followed (mod.bin loaded), the row, its Restore and Replay and the
    Snapshots tab say why it cannot be restored or replayed (A3u: Restore's
    title "the machine goes back to this position", the tab's Replay
    "Boot mod.bin again and replay ...")."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        raw = bytearray(file_of(base, f"kernels/{DEB}/bzImage", "x")["buffer"])
        raw[-1] ^= 0xFF
        mod = {"name": "mod.bin", "mimeType": "application/octet-stream", "buffer": bytes(raw)}
        b = old_mark(page, f"{base}/index.html?{HELLO_Q}", "mod at 32", True, load=lambda: booted(page, lambda: page.set_input_files("#file", mod)))
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        got = check_row(page, b, problems, r, "row on hello", dead=False)
        if got and "Load that bzImage from disk (Machine tab)" not in got["why"]:
            problems.append(f"its row on hello does not say to load that bzImage from disk: {got['why']!r}")
        show_tab(page, "snapshots")
        page.wait_for_timeout(800)
        s = r["Snapshots row on hello"] = page.evaluate(SNAP_JS, b["t"]["snap"])
        if not s or offered(s["sw"]) or "load that bzImage from disk" not in (s["sw"] or ""):
            problems.append(f"the Snapshots tab on hello: {s} (want its Switch to say to load that bzImage from disk, with no size)")
        # Followed: mod.bin loaded from disk.
        show_tab(page, "machine")
        page.set_input_files("#file", mod)
        wait_for(lambda: page.evaluate("MKB.image && MKB.image.name === 'mod.bin'"), 60)
        page.wait_for_timeout(3000)
        check_row(page, b, problems, r, "row with mod.bin loaded")
        check_go(page, b, problems, r, "Go with mod.bin loaded")
        show_tab(page, "snapshots")
        page.wait_for_timeout(800)
        s = r["Snapshots row with mod.bin loaded"] = page.evaluate(SNAP_JS, b["t"]["snap"])
        titles = [t for t in (s or {}).values() if t]
        if not s or any(offered(t) for t in titles) or (s["restore"] is not None and NEED not in s["restore"]) or NEED not in (s["replay"] or ""):
            problems.append(f"the Snapshots tab with mod.bin loaded: {s} (want its Restore and Replay to say why, {NEED})")
    finally:
        ctx.close()


def rows_whole(page, problems, r, tag):
    """A3w (verifier v3v/s/lay-844x390-dark-switch): every row of the open list can be scrolled into view whole, its
    name and buttons under nothing (at 844x390 and 568x320 the list's window was ~54 px and no row was whole)."""
    got = r[tag + " rows"] = page.evaluate(BM_ROWS_JS)
    if not got or not got["rows"] or got["whole"] != got["rows"]:
        problems.append(f"{tag}: the bookmark rows cannot all be scrolled into view whole: {got}")


def da_layout(browser, base, problems, r):
    """A3v item 2 (verifier h4/ov-844x390-dark-live-real): the note under
    the bookmarks list after a refused Switch (a long one) was drawn over
    Back and Forward at 844x390, light and dark: the bookmarks box
    overflowed its room in the menu. At 844x390, 390x844, 1280x900 and 568x320 the
    note is inside the menu, whole, over no other control of the menu.
    The record (L1 at 32 MB with its snapshot) comes in by Export and
    Import, in a fresh browser for each size. Then a longer note there: the
    link of D1 (deb.bin at 32 MB, its snapshot) on hello (bmrnd seed 1 at
    844x390: in the bookmarks box, which scrolls, it was cut at the box's
    edge)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block", accept_downloads=True)
    try:
        page = ctx.new_page()
        l1 = old_mark(page, f"{base}/index.html?kernel={DEB}&paused=1&mem={RAM32}", "L1 deb at 32", True)
        deb = file_of(base, f"kernels/{DEB}/bzImage", "deb.bin")
        d1 = old_mark(page, f"{base}/index.html?{HELLO_Q}", "D1 deb.bin at 32", True, load=lambda: booted(page, lambda: page.set_input_files("#file", deb)),
                      n=2500)
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        bm_open_list(page, False)
        link = page.evaluate("(id) => document.querySelector('#bm_list .bmrow[data-id=\"' + id + '\"] a.bmlink').href", d1["id"])
        with page.expect_download() as dl:
            page.click("#bm_export")
        path = dl.value.path()
        sizes = (("844x390 light", "light", PHONE_WIDE), ("844x390 dark", "dark", PHONE_WIDE),
                 ("390x844", "dark", dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)),
                 ("1280x900", "light", dict(viewport={"width": 1280, "height": 900})),
                 # (A phone on its side shorter than the menu: the menu scrolls to the note, util.js inBoxes.)
                 ("568x320", "dark", dict(viewport={"width": 568, "height": 320}, device_scale_factor=2, is_mobile=True, has_touch=True)))
        for tag, scheme, kw in sizes:
            c2 = browser.new_context(**kw, color_scheme=scheme, service_workers="block")
            try:
                p2 = c2.new_page()
                opened(p2, f"{base}/index.html?{HELLO_Q}", "hello")
                phone = kw.get("is_mobile", False)
                for i in range(3):
                    step_n(p2, 500)
                    mark(p2, f"row {i + 1}", False)
                bm_open_list(p2, phone)
                p2.set_input_files("#bm_import_file", path)
                wait_for(lambda: status(p2).startswith("Imported"), 20)
                bm_open_list(p2, phone)
                rows_whole(p2, problems, r, tag + " imported")
                p2.click(f'#bm_list .bmrow[data-id="{l1["id"]}"] .bmswitch')
                wait_for(lambda: "not opened" in status(p2), 30)
                p2.wait_for_timeout(800)
                got = r[tag] = p2.evaluate(BM_NOTE_JS)
                if not got or not got["ok"]:
                    problems.append(f"{tag}: the note after the refused Switch is not where it can be read: {got}")
                if tag == "568x320" and not p2.evaluate("document.getElementById('runbadge_menu').scrollTop"):
                    problems.append(f"{tag}: the menu is taller than the window, and it did not scroll to the note: {got}")
                rows_whole(p2, problems, r, tag + " after the refused Switch")
                p2.goto(link)
                wait_for(lambda: p2.evaluate(LINK_SAID_JS), 300, 0.3)
                p2.wait_for_timeout(1500)
                got = r[tag + " link"] = p2.evaluate(BM_NOTE_JS)
                if not got or not got["ok"] or "not opened" not in got["text"]:
                    problems.append(f"{tag}: the note of D1's link is not where it can be read: {got}")
                rows_whole(p2, problems, r, tag + " after D1's link")
            finally:
                c2.close()
    finally:
        ctx.close()


DEAD_CASES = (da_nosnap, da_elsewhere, da_unlisted, da_layout)
