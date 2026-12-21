"""Suite bmapply's cases of plan A3x (bmapply.py runs them, after bmdead.py's):
links in one tab, the RAM a Boot after a link uses, the bookmarks list at any
window height, Boot pressed while the first kernel is fetched, and a bzImage
from disk of no listed kernel's bytes whose least RAM the page cannot know.

The records no step gets to are made as in bmdead.py (an older page's: a
32 MB boot of debian-6.1-686, which needs 32,816 KiB, with the header
check's refusal passed by)."""

from tests.browser.bmapply import RAM32, click_row, mark, opened, status, step_n
from tests.browser.bmdead import HELLO_Q, LINK_SAID_JS, NOTHING, old_mark
from tests.browser.bmfollow import booted, file_of
from tests.browser.bmramno import DEB
from tests.browser.common import BM_NOTE_JS, bm_close_menu, bm_open_list, bm_state, show_tab, snap_rows, wait_for

RUNNING = "(n) => !!(window.MKB && MKB.stepper && MKB.image && MKB.image.name === n && MKB.runState !== 'off' && MKB.emuReady)"
LINK_JS = "(id) => document.querySelector('#bm_list .bmrow[data-id=\"' + id + '\"] a.bmlink').href"
MENUS_JS = "() => ({ kernel: document.getElementById('kernel').value, ram: document.getElementById('memory').value })"
# Each row of the open list scrolled into view: whole in every box that clips it (both axes) and in the window, its
# name, buttons and link under nothing; which of the menu's boxes scroll sideways; which rows say nothing gets there.
LAYOUT_JS = """() => { const m = document.getElementById('runbadge_menu'); if (!m || m.hidden) return null;
  const clips = (e) => { const out = []; for (let p = e.parentElement; p && p !== document.documentElement; p = p.parentElement) {
    const s = getComputedStyle(p); if (/(auto|scroll|hidden|clip)/.test(s.overflowY + ' ' + s.overflowX)) out.push(p); } return out; };
  const rows = [...document.querySelectorAll('#bm_list .bmrow')].filter((l) => l.getClientRects().length), bad = [];
  let whole = 0, dead = 0;
  for (const l of rows) {
    l.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    const r = l.getBoundingClientRect();
    const cut = clips(l).filter((p) => { const q = p.getBoundingClientRect();
      return r.top < q.top - 1 || r.bottom > q.bottom + 1 || r.left < q.left - 1 || r.right > q.right + 1; }).map((p) => p.id || p.className);
    if (r.top < -1 || r.bottom > innerHeight + 1 || r.left < -1 || r.right > innerWidth + 1) cut.push('window');
    const under = [...l.querySelectorAll('.bmgo, .bmacts button, .bmacts a')].filter((b) => b.getClientRects().length).filter((b) => {
      const q = b.getBoundingClientRect(), at = document.elementFromPoint(q.left + q.width / 2, q.top + q.height / 2);
      return !at || !(at === b || b.contains(at)); }).map((b) => b.className);
    if (!cut.length && !under.length) whole++; else bad.push({ name: (l.querySelector('.bmgo') || {}).textContent, h: Math.round(r.height), cut, under });
    if (/Nothing in this page gets to this position/.test(l.textContent)) dead++;
  }
  const side = [document.documentElement, document.body, m, document.getElementById('bm_box'), document.getElementById('bm_list')]
    .filter((e) => e && e.scrollWidth > e.clientWidth + 1).map((e) => [e.id || e.tagName, e.scrollWidth, e.clientWidth]);
  return { rows: rows.length, whole, dead, bad: bad.slice(0, 4), sideways: side, h: innerHeight, w: innerWidth }; }"""
M_TITLES_JS = """() => [...document.querySelectorAll('#bm_list .bmrow')].flatMap((l) => { const n = (l.querySelector('.bmgo') || {}).textContent || '';
  return /^M[01] /.test(n) ? ['.bmgo', '.bmswitch'].filter((c) => l.querySelector(c)).map((c) => [n + ' ' + c, l.querySelector(c).title || '']) : []; })"""
PHONE = dict(device_scale_factor=2, is_mobile=True, has_touch=True)
# (A3x: the A3w fix was for windows under 600 px tall; 1280x610 then had 6 of 8 rows whole, 2 after a note.)
SIZES = (("1280x610", "dark", dict(viewport={"width": 1280, "height": 610})),
         ("1280x700", "light", dict(viewport={"width": 1280, "height": 700})),
         ("360x640", "light", dict(viewport={"width": 360, "height": 640}, **PHONE)),
         ("568x320", "dark", dict(viewport={"width": 568, "height": 320}, **PHONE)),
         ("844x390", "light", dict(viewport={"width": 844, "height": 390}, **PHONE)),
         ("390x844", "dark", dict(viewport={"width": 390, "height": 844}, **PHONE)),
         ("1280x900", "light", dict(viewport={"width": 1280, "height": 900})))


def link_of(page, b):
    bm_open_list(page, False)
    href = page.evaluate(LINK_JS, b["id"])
    bm_close_menu(page)
    return href


def mod_bin(base):
    """debian-6.1-686's bzImage with its last byte changed: a bzImage of no listed kernel's bytes."""
    raw = bytearray(file_of(base, f"kernels/{DEB}/bzImage", "x")["buffer"])
    raw[-1] ^= 0xFF
    return {"name": "mod.bin", "mimeType": "application/octet-stream", "buffer": bytes(raw)}


def link_said(page):
    wait_for(lambda: page.evaluate(LINK_SAID_JS), 300, 0.3)
    page.wait_for_timeout(1500)


def line_gone(page, problems, r, tag):
    """A3y: after a link that booted nothing (L1), something moved the machine: the status line says what runs, no
    longer the old link."""
    line = r[tag + ", status line"] = page.text_content("#status") or ""
    if "L1 deb at 32" in line or "Nothing was booted" in line:
        problems.append(f"{tag}: the status line still says {line!r} (want it replaced: the machine moved since that link)")


def why_of(page, name):
    """The reasons under the row named name, or None."""
    bm_open_list(page, False)
    got = page.evaluate("(n) => { const l = [...document.querySelectorAll('#bm_list .bmrow')].find((x) => (x.querySelector('.bmgo') || {}).textContent === n);"
                        " return l ? (l.querySelector('.bmwhy') || {}).textContent || '' : null; }", name)
    bm_close_menu(page)
    return got


def dl_links(browser, base, problems, r):
    """A3x items 1, 2, 3 and 5 (verifier v3w/s/rec linkram-*, hash2-after,
    mk-ownlink-L0, link-M1-opened). After a link that booted nothing (L1:
    debian-6.1-686 at 32 MB, its snapshot not in this browser), the RAM menu
    showed 2 MB next to debian-6.1-686 and Boot booted it at 64 MB whatever
    was picked (D1, of hello: 2 MB whatever was picked). In the same tab a
    second link, only its #bm= new (no reload), of a dead record (L0) left
    the status line naming L1, and of a live one (E1, debian-6.1-686 at
    64 MB) booted nothing and waited for ever. M1 (mod.bin, a bzImage of no
    listed kernel's bytes, at 32 MB): its row said "Load that bzImage from
    disk (Machine tab), then its Replay gets there again", and loaded it
    says nothing gets there: the page cannot know its least RAM before the
    file is loaded, and says so. A3y: the status line of a link that booted
    nothing stayed after a later link, Go or Restore moved the machine; D1's
    status line said nothing was booted and the note under it that hello
    was; M0 (mod.bin, no snapshot) said "Load that bzImage from disk" without
    the RAM caveat."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        deb, mod = file_of(base, f"kernels/{DEB}/bzImage", "deb.bin"), mod_bin(base)
        rec = {"L1": old_mark(page, f"{base}/index.html?kernel={DEB}&paused=1&mem={RAM32}", "L1 deb at 32", True),
               "L0": old_mark(page, f"{base}/index.html?kernel={DEB}&paused=1&mem={RAM32}", "L0 deb at 32", False, n=3000),
               "D1": old_mark(page, f"{base}/index.html?{HELLO_Q}", "D1 deb.bin at 32", True, n=2500,
                              load=lambda: booted(page, lambda: page.set_input_files("#file", deb))),
               "M1": old_mark(page, f"{base}/index.html?{HELLO_Q}", "M1 mod.bin at 32", True, n=2700,
                              load=lambda: booted(page, lambda: page.set_input_files("#file", mod))),
               # (A3y: and one without a snapshot.)
               "M0": old_mark(page, f"{base}/index.html?{HELLO_Q}", "M0 mod.bin at 32", False, n=2900,
                              load=lambda: booted(page, lambda: page.set_input_files("#file", mod)))}
        opened(page, f"{base}/index.html?kernel={DEB}&paused=1", DEB)
        step_n(page, 1500)
        rec["E1"] = mark(page, "E1 deb64", False)
        bm_close_menu(page)
        links = {t: link_of(page, b) for t, b in rec.items()}
    finally:
        ctx.close()
    # Item 1: the RAM menu after a dead link shows what Boot uses; a size picked is the one Boot uses.
    for t, k, shown, pick in (("L1", DEB, "67108864", "134217728"), ("D1", "hello", "2097152", "67108864")):
        c2 = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
        try:
            p2 = c2.new_page()
            p2.goto(links[t])
            link_said(p2)
            show_tab(p2, "machine")
            got = r[f"{t} link: Kernel and RAM menus"] = p2.evaluate(MENUS_JS)
            if got != {"kernel": k, "ram": shown}:
                problems.append(f"{t}: after its link (nothing booted) the Kernel and RAM menus show {got}, want {k} with {shown} (what Boot boots)")
            # A3y item 2 (verifier v3x/s/h1/ram-D1-67108864-said): the status line said "Nothing was booted for it" and
            # the note under it "“deb.bin” in the URL is not one of the listed kernels ..., so hello was booted".
            notes = r[f"{t} link: the status line and the URL's note"] = [p2.text_content("#status") or "", p2.text_content("#pwa_notes") or ""]
            if "Nothing was booted for it" not in notes[0] or " was booted" in notes[1] or (t == "D1" and "“deb.bin” in the URL" not in notes[1]):
                problems.append(f"{t}: after its link (nothing booted) the status line and the note under it say {notes} (want one story: "
                                "nothing booted, and for D1 that deb.bin is not kept after a reload)")
            p2.select_option("#memory", pick)
            p2.click("#boot")
            if not wait_for(lambda: p2.evaluate(RUNNING, k), 300, 0.3):
                problems.append(f"{t}: Boot after its link did not boot {k}: {p2.text_content('#status')!r}")
                continue
            ram = r[f"{t} link: Boot after {pick} picked"] = p2.evaluate("MKB.emuRam")
            if str(ram) != pick:
                problems.append(f"{t}: after its link, {pick} picked in the RAM menu, Boot booted {k} with {ram}")
        finally:
            c2.close()
    # Items 2 and 3: L1's link, then L0's and E1's in the same tab (the same ?kernel=, only #bm= new).
    c3 = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        p3 = c3.new_page()
        p3.goto(links["L1"])
        link_said(p3)
        p3.goto(links["L0"])
        wait_for(lambda: "L0 deb at 32" in (p3.text_content("#status") or ""), 30)
        line = r["L0 link after L1's, status line"] = p3.text_content("#status") or ""
        if "L0 deb at 32" not in line or "L1 deb at 32" in line or p3.evaluate("!!MKB.emulator"):
            problems.append(f"L0's link after L1's in the same tab: the status line says {line!r} (want L0's reason, not L1's), "
                            f"a machine {'booted' if p3.evaluate('!!MKB.emulator') else 'not booted'}")
        p3.evaluate("document.getElementById('bm_status').textContent = ''")
        p3.goto(links["E1"])
        ok = wait_for(lambda: p3.evaluate(RUNNING, DEB) and p3.evaluate("!MKB.BM.pending") and status(p3), 400, 0.5)
        said = r["E1 link after L0's"] = status(p3)
        line = r["E1 link after L0's, status line"] = p3.text_content("#status") or ""
        if not ok or "E1 deb64" not in said or "not opened" in said or "L0 deb at 32" in line:
            problems.append(f"E1's link (debian-6.1-686 at 64 MB) after L0's in the same tab: {'opened' if ok else 'not opened in 400 s'}, "
                            f"its note {said!r}, the status line {line!r} (want it opened as in a fresh tab)")
        # With the machine running the URL's kernel: a dead link's hash boots nothing, a live one's lands on it.
        p3.evaluate("window.WAS = MKB.stepper; document.getElementById('bm_status').textContent = ''")
        p3.evaluate("(h) => { location.hash = h; }", links["L1"].split("#", 1)[1])
        wait_for(lambda: "L1 deb at 32" in (p3.text_content("#status") or ""), 30)
        p3.wait_for_timeout(1000)
        line = r["L1 hash while debian-6.1-686 runs, status line"] = p3.text_content("#status") or ""
        if "L1 deb at 32" not in line or "Nothing was booted" not in line or "Boot (Machine tab) starts" in line or p3.evaluate("MKB.stepper !== window.WAS"):
            problems.append(f"L1's #bm= while debian-6.1-686 runs: the status line {line!r}, "
                            f"{'a new boot' if p3.evaluate('MKB.stepper !== window.WAS') else 'no new boot'} (want why, no boot, no Boot advice)")
        p3.evaluate("document.getElementById('bm_status').textContent = ''")
        p3.evaluate("(h) => { location.hash = h; }", links["E1"].split("#", 1)[1])
        ok = wait_for(lambda: p3.evaluate("!MKB.BM.pending") and status(p3), 120, 0.5)
        said = r["E1 hash while debian-6.1-686 runs"] = status(p3)
        if not ok or "E1 deb64" not in said or "not opened" in said:
            problems.append(f"E1's #bm= while debian-6.1-686 runs: {said!r} (want it opened on the machine running)")
        # A3y item 1 (verifier v3x/s/h2/hash-L1-E1-L0-E2-3-E2): the status line still named L1 over the machine E1
        # was opened on. And a Go or a Restore after a link that booted nothing: each moves the machine.
        line_gone(p3, problems, r, "E1's #bm= after L1's")
        e3 = None
        for what in ("Go of E1's row", "Restore of E3's row"):
            if e3 is None and what.startswith("Restore"):
                # (A new paused boot, stepped: the machine E1's link opened goes on with the JIT's fast-forward to
                # the kernel entry, where no snapshot is saved.)
                opened(p3, f"{base}/index.html?kernel={DEB}&paused=1", DEB)
                step_n(p3, 1700)
                e3 = mark(p3, "E3 deb64 snap", True)
                bm_close_menu(p3)
            p3.evaluate("document.getElementById('bm_status').textContent = ''")
            p3.evaluate("(h) => { location.hash = h; }", links["L1"].split("#", 1)[1])
            wait_for(lambda: "L1 deb at 32" in (p3.text_content("#status") or ""), 30)
            p3.wait_for_timeout(1000)
            p3.evaluate("document.getElementById('bm_status').textContent = ''")
            if what.startswith("Go"):
                e1 = next(x for x in bm_state(p3)["list"] if x["name"] == "E1 deb64")
                click_row(p3, e1, "bmgo")
                wait_for(lambda: status(p3).startswith("At “"), 30)
            else:
                bm_open_list(p3, False)
                sel = f'#bm_list .bmrow[data-id="{e3["id"]}"]'
                if not wait_for(lambda: p3.evaluate("(s) => !!document.querySelector(s + ' .bmrestore')", sel), 60, 0.5):
                    show_tab(p3, "snapshots")
                    problems.append(f"E3's row has no Restore after L1's #bm=: {p3.evaluate('(s) => (document.querySelector(s) || {}).innerText', sel)!r}, "
                                    f"the Snapshots tab {snap_rows(p3)!r}")
                    break
                click_row(p3, e3, "bmrestore")
                wait_for(lambda: status(p3).startswith("Restored"), 60)
            r[what + " after L1's #bm=, its note"] = status(p3)
            line_gone(p3, problems, r, what + " after L1's #bm=")
    finally:
        c3.close()
    # Item 5: M1's link in a fresh browser, then mod.bin loaded from disk.
    c4 = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        p4 = c4.new_page()
        # A3y item 5: M0 (mod.bin at 32 MB, no snapshot): its row, its link's note and its Replay's reason said "Load
        # that bzImage from disk" without the caveat M1's row has; M1's link note too.
        p4.goto(links["M0"])
        link_said(p4)
        said = r["M0 link note"] = status(p4)
        why = r["M0 row after its link"] = why_of(p4, "M0 mod.bin at 32") or ""
        bm_open_list(p4, False)
        p4.evaluate("document.getElementById('bm_status').textContent = ''")
        m0 = next(x for x in bm_state(p4)["list"] if x["name"] == "M0 mod.bin at 32")
        rp = p4.evaluate("(id) => { const b = document.querySelector('#bm_list .bmrow[data-id=\"' + id + '\"] .bmreplay'); "
                         "return b ? [b.disabled, b.title] : [true, '']; }", m0["id"])
        if not rp[0]:
            click_row(p4, m0, "bmreplay")
            wait_for(lambda: status(p4), 10)
        replay = r["M0 Replay pressed"] = status(p4) if not rp[0] else rp[1]
        p4.evaluate("document.getElementById('bm_status').textContent = ''")
        p4.goto(links["M1"])
        link_said(p4)
        said1 = r["M1 link note"] = status(p4)
        for what, text in (("M0's link note", said), ("M0's row", why), ("M0's Replay", replay), ("M1's link note", said1)):
            if "oad that bzImage from disk" not in text or "cannot tell before the file is loaded" not in text:
                problems.append(f"{what}: {text!r} (want the RAM caveat: this page cannot tell before the file is loaded whether it boots it with "
                                "the run's 32,768 KiB)")
        # A3z item 3 (verifier v3y): "Load that bzImage from disk (Machine tab) (its run was made with ...)" in the mod.bin
        # rows' Go and Switch titles and the M0 notes.
        bm_open_list(p4, False)
        titles = r["M0 and M1 rows' Go and Switch titles"] = p4.evaluate(M_TITLES_JS)
        bm_close_menu(p4)
        for what, text in (("M0's link note", said), ("M0's row", why), ("M0's Replay", replay), ("M1's link note", said1), *titles):
            if ") (" in text:
                problems.append(f"{what}: {text!r} (doubled brackets)")
        why = r["M1 row after its link"] = why_of(p4, "M1 mod.bin at 32") or ""
        if "gets there again" in why or "cannot tell before the file is loaded" not in why:
            problems.append(f"M1 (mod.bin at 32 MB) after its link: its row says {why!r} (want no promise that its Replay gets there: "
                            "this page cannot tell before the file is loaded)")
        show_tab(p4, "machine")
        booted(p4, lambda: p4.set_input_files("#file", mod))
        p4.wait_for_timeout(3000)
        why = r["M1 row with mod.bin loaded"] = why_of(p4, "M1 mod.bin at 32") or ""
        if NOTHING not in why:
            problems.append(f"M1 with mod.bin loaded: its row says {why!r} (want why, and that nothing gets there)")
    finally:
        c4.close()


def dl_bootearly(browser, base, problems, r):
    """A3x item 7 (verifier v3w sc_bootearly): Boot pressed twice while the
    first kernel was still being fetched (no kernel loaded yet) started a
    second load (a second fetch of the bzImage; hello booted twice 106 ms
    apart). One load, one boot."""
    for q, k in ((f"kernel={DEB}&paused=1", DEB), ("kernel=hello&paused=1", "hello")):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
        try:
            # (Each new machine, from the first script on: MKB.stepper is a new object per boot.)
            ctx.add_init_script("""window.BOOTS = []; { let last = null; setInterval(() => { const s = window.MKB && MKB.stepper;
              if (s && s !== last) { last = s; window.BOOTS.push([Math.round(performance.now()), MKB.image && MKB.image.name]); } }, 10); }""")
            # The bzImage's answer held until Boot was pressed: the fetch is still under way then, whatever the network.
            held, gate = [], {"open": False}
            ctx.route(f"**/kernels/{k}/bzImage*", lambda route: route.continue_() if gate["open"] else held.append(route))
            page = ctx.new_page()
            page.goto(f"{base}/index.html?{q}#machine")
            # (The page call first: the sync API runs the route's handler only inside one.)
            early = wait_for(lambda: page.evaluate("!!(window.MKB && MKB.kernels.length && !MKB.image && document.getElementById('boot'))") and held, 60)
            pressed = r[f"{k}: pressed while its bzImage was fetched"] = bool(early)
            if pressed:
                page.click("#boot")
                page.click("#boot")
                page.wait_for_timeout(500)
            gate["open"] = True
            # (A second load is a second fetch of the bzImage.)
            r[f"{k}: bzImage requests held"] = len(held)
            if len(held) != 1:
                problems.append(f"{k}: Boot pressed twice while its bzImage was fetched: {len(held)} fetches of it (want the one load)")
            # And once more as soon as its bytes are in, before the load booted them (the verifier's two boots).
            page.evaluate("() => { const t = setInterval(() => { if (window.MKB && MKB.image && !MKB.stepper) { clearInterval(t);"
                          " document.getElementById('boot').click(); } }, 1); }")
            for route in held:
                route.continue_()
            if not wait_for(lambda: page.evaluate(RUNNING, k), 300, 0.3):
                problems.append(f"{k}: not booted: {page.text_content('#status')!r}")
                continue
            page.wait_for_timeout(5000)
            boots = r[f"{k}: boots"] = page.evaluate("window.BOOTS")
            if not pressed:
                problems.append(f"{k}: Boot could not be pressed while its bzImage was fetched (no kernel list, or no fetch held): {boots}")
            if len(boots) != 1:
                problems.append(f"{k}: Boot pressed twice while its bzImage was fetched gave {len(boots)} boots: {boots} (want one)")
        finally:
            ctx.close()


def layout_check(page, problems, r, tag, rows, dead):
    got = r[tag] = page.evaluate(LAYOUT_JS)
    if not got or got["rows"] != rows or got["whole"] != rows or got["dead"] != dead or got["sideways"]:
        problems.append(f"{tag}: want all {rows} rows ({dead} that nothing gets to) whole when scrolled into view and nothing scrolling sideways: {got}")


def dl_heights(browser, base, problems, r):
    """A3x items 4 and 7 (verifier v3w/s/rec/lay-1280x610-dark-8-switchnote):
    A3w let the menu scroll as a whole only in a window under 600 px tall;
    at 1280x610 6 of 8 rows were whole, 2 after a refused Switch's note (the
    one row in view cut mid-text), at 360x640 5 of 8 after it. And the menu
    scrolled 2 px sideways (its content 352 px in a 350 px box). At each
    size, with 8 bookmarks of which 3 nothing gets to, before and after the
    note: every row can be scrolled into view whole, nothing sideways, the
    note readable and over nothing."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block", accept_downloads=True)
    try:
        page = ctx.new_page()
        deb = file_of(base, f"kernels/{DEB}/bzImage", "deb.bin")
        l1 = old_mark(page, f"{base}/index.html?kernel={DEB}&paused=1&mem={RAM32}", "L1 deb at 32", True)
        old_mark(page, f"{base}/index.html?kernel={DEB}&paused=1&mem={RAM32}", "L0 deb at 32", False, n=3000)
        old_mark(page, f"{base}/index.html?{HELLO_Q}", "D1 deb.bin at 32", True, n=2500, load=lambda: booted(page, lambda: page.set_input_files("#file", deb)))
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        for i in range(5):
            step_n(page, 300)
            mark(page, f"N{i + 1} hello", False)
        bm_open_list(page, False)
        with page.expect_download() as dl:
            page.click("#bm_export")
        path = dl.value.path()
        bm_close_menu(page)
        for tag, scheme, kw in SIZES:
            c2 = browser.new_context(**kw, color_scheme=scheme, service_workers="block")
            try:
                p2 = c2.new_page()
                phone = kw.get("is_mobile", False)
                opened(p2, f"{base}/index.html?{HELLO_Q}", "hello")
                bm_open_list(p2, phone)
                p2.set_input_files("#bm_import_file", path)
                wait_for(lambda: status(p2).startswith("Imported"), 20)
                bm_open_list(p2, phone)
                n = len(bm_state(p2)["list"])
                layout_check(p2, problems, r, f"{tag} imported", n, 3)
                p2.evaluate("document.getElementById('runbadge_menu').scrollTop = 0")
                click_row(p2, l1, "bmswitch")
                wait_for(lambda: "not opened" in status(p2), 30)
                p2.wait_for_timeout(800)
                got = r[f"{tag} note"] = p2.evaluate(BM_NOTE_JS)
                if not got or not got["ok"]:
                    problems.append(f"{tag}: the note after the refused Switch is not where it can be read: {got}")
                layout_check(p2, problems, r, f"{tag} after the note", n, 3)
            finally:
                c2.close()
    finally:
        ctx.close()


def dl_rebuilt(browser, base, problems, r):
    """A3z item 1 (verifier v3y/s/h8/rebuilt2-1-link, logs/h8.log): hello
    edited and rebuilt in the page, then a bookmark of the shipped hello
    opened by its link in this tab (only its #bm= new, the tab's
    ?kernel=hello). The link boots the shipped hello, as in a fresh tab,
    but its jump was judged against the rebuilt hello still running before
    that boot: "“N2 hello” was made with another build of hello: it is not
    in this one", and N2 was not opened. Suite rebuildmap runs it (it needs
    the build kits: CI's kit job)."""
    from tests.browser.common import srcedit_ready
    from tests.browser.rebuildmap import RBM_AFTER, edit_text, rebuild, shipped_text
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        step_n(page, 600)
        n2 = mark(page, "N2 hello", False)
        href = link_of(page, n2)
        show_tab(page, "source")
        srcedit_ready(page, "hello")
        text = shipped_text(base).replace(RBM_AFTER, RBM_AFTER + "int a3z_extra(void);\n\nint a3z_extra(void)\n{\n\treturn 7;\n}\n\n")
        if not (edit_text(page, text, problems, "dl_rebuilt") and rebuild(page, 1, problems, "dl_rebuilt", r)):
            return
        show_tab(page, "machine")
        page.evaluate("window.WAS = MKB.stepper; document.getElementById('bm_status').textContent = ''")
        page.evaluate("(h) => { location.hash = h; }", href.split("#", 1)[1])
        ok = wait_for(lambda: page.evaluate(RUNNING, "hello") and page.evaluate("!MKB.BM.pending && MKB.stepper !== window.WAS") and status(page), 300, 0.3)
        page.wait_for_timeout(1500)
        said = r["N2's #bm= in this tab over the rebuilt hello"] = status(page)
        now = r["N2's #bm=: the machine"] = page.evaluate("({ name: MKB.image && MKB.image.name, build: !!(MKB.image && MKB.image.build), "
                                                          "steps: MKB.stepper && MKB.stepper.steps })")
        if not ok or now["build"] or not said.startswith("At “N2 hello”"):
            problems.append(f"N2's link (shipped hello) in this tab over a rebuilt hello: {'booted' if ok else 'not booted in 300 s'}, "
                            f"the machine {now}, its note {said!r} (want the shipped hello booted and N2 opened on it, as in a fresh tab)")
    finally:
        ctx.close()



def dl_rebuilt_nofetch(browser, base, problems, r):
    """A3za item 4 (verifier v3z/s/h2/lnk2-fail-fetch-fails): the same link, but the shipped hello cannot be fetched (the
    network is gone). The note stayed at "Opened ... from a link" for about 290 s, and the Kernel menu showed hello while
    the rebuilt one ran. Said at once, the menu on the rebuilt one, which runs on. Suite rebuildmap runs it."""
    from tests.browser.common import srcedit_ready
    from tests.browser.rebuildmap import RBM_AFTER, edit_text, rebuild, shipped_text
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        step_n(page, 600)
        href = link_of(page, mark(page, "N2 hello", False))
        show_tab(page, "source")
        srcedit_ready(page, "hello")
        text = shipped_text(base).replace(RBM_AFTER, RBM_AFTER + "int a3za_extra(void);\n\nint a3za_extra(void)\n{\n\treturn 7;\n}\n\n")
        if not (edit_text(page, text, problems, "dl_rebuilt_nofetch") and rebuild(page, 1, problems, "dl_rebuilt_nofetch", r)):
            return
        show_tab(page, "machine")
        name = page.evaluate("MKB.image.name")
        ctx.route("**/kernels/hello/bzImage*", lambda route: route.abort())
        page.evaluate("window.WAS = MKB.stepper; document.getElementById('bm_status').textContent = ''")
        page.evaluate("(h) => { location.hash = h; }", href.split("#", 1)[1])
        ok = wait_for(lambda: page.evaluate("!MKB.BM.pending") and "was not opened" in status(page), 20, 0.2)
        got = r["N2's link over the rebuilt hello, its bzImage not fetched"] = page.evaluate(
            "({ note: document.getElementById('bm_status').textContent, shown: document.getElementById('bm_status').getClientRects().length > 0,"
            " status: document.getElementById('status').textContent, menu: document.getElementById('kernel').value, runs: MKB.image.name,"
            " same: MKB.stepper === window.WAS })")
        if not ok or not got["shown"] or "failed" not in got["note"] or got["menu"] != name or got["runs"] != name or not got["same"] or \
                f"Running {name}" not in got["status"]:
            problems.append(f"N2's link (shipped hello) over {name}, its bzImage not fetched, 20 s later: {got} (want the list to say at once "
                            "that it was not opened and why, the Kernel menu and the status line on the kernel that runs)")
    finally:
        ctx.close()


def dl_rebuilt_other(browser, base, problems, r):
    """A3zb item 3 (verifier v3za/s/h6/hashother-rebuilt-said): over a hello rebuilt here, only the #bm= of a bookmark of
    the minified Linux set (the query still says hello). The page booted the shipped hello over the rebuilt one, then said
    the bookmark was not opened (it is for minified-linux). Over the shipped hello it is refused at once and nothing
    boots; the same over the rebuilt hello: the rebuilt machine runs on, and its menus and URL stay. Suite rebuildmap
    runs it."""
    from tests.browser.common import srcedit_ready
    from tests.browser.rebuildmap import RBM_AFTER, edit_text, rebuild, shipped_text
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel={OTHER}&paused=1&mips=10", OTHER)
        step_n(page, 700)
        href = link_of(page, mark(page, "M mini", False))
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        show_tab(page, "source")
        srcedit_ready(page, "hello")
        text = shipped_text(base).replace(RBM_AFTER, RBM_AFTER + "int a3zb_extra(void);\n\nint a3zb_extra(void)\n{\n\treturn 7;\n}\n\n")
        if not (edit_text(page, text, problems, "dl_rebuilt_other") and rebuild(page, 1, problems, "dl_rebuilt_other", r)):
            return
        show_tab(page, "machine")
        before = page.evaluate("[MKB.image.name, !!MKB.image.build, location.search]")
        page.evaluate("window.WAS = MKB.stepper; document.getElementById('bm_status').textContent = ''")
        page.evaluate("(h) => { location.hash = h; }", href.split("#", 1)[1])
        ok = wait_for(lambda: page.evaluate("!MKB.BM.pending") and "was not opened" in status(page), 30, 0.2)
        page.wait_for_timeout(3000)
        got = r["M's #bm= over the rebuilt hello"] = page.evaluate(
            "({ note: document.getElementById('bm_status').textContent, menu: document.getElementById('kernel').value, runs: MKB.image.name,"
            " build: !!MKB.image.build, same: MKB.stepper === window.WAS, url: location.search })")
        if not ok or not got["same"] or [got["runs"], got["build"], got["url"]] != before or got["menu"] != before[0] or "minified-linux" not in got["note"]:
            problems.append(f"M's #bm= (minified Linux) over {before}: {got} (want it refused at once; the rebuilt hello, its menu and URL kept)")
    finally:
        ctx.close()


URL_JS = """() => ({ ...Object.fromEntries(new URLSearchParams(location.search)), hash: location.hash })"""
BOOT_JS = """() => ({ name: MKB.image.name, initrd: MKB.booted.initrd ? MKB.booted.initrd.name : null, ram: MKB.emuRam, cmdline: MKB.booted.cmdline,
  clock: document.getElementById('clock_mips').value, speed: MKB.prefSpeed, count: document.getElementById('count').checked,
  rtc: new Date(MKB.GUEST.rtcStart).toISOString().slice(0, 10), seed: MKB.GUEST.seed, ff: MKB.booted.ff })"""
TAB_Q = "kernel=hello&paused=1&mips=10&speed=1000"
RUN_LINE = "nokaslr cryptomgr.notests a3za=run"
DEF_LINE = "nokaslr cryptomgr.notests"
OTHER = "minified-linux"


def dl_urlline(browser, base, problems, r):
    """A3za (bmrnd seed 19016): the URL names the machine that runs, so a
    reload boots it again. A replay puts its run's ?cmdline= there; a Switch
    (a bookmark's, or of the Snapshots tab), a link in the same tab or a
    Kernel menu pick then boots another kernel with that kernel's own line.
    After a bookmark's Switch the replay's ?cmdline= stayed next to the new
    ?kernel=, and the reload booted debian-6.1-686-initrd without its "break".
    Each way here, after a replay of a run with every setting changed (RAM,
    clock, speed, count, ?rtc=, ?seed=, the command line): the machine has the
    tab's settings and the kernel's own RAM, initrd and line, and a reload
    gives the same one. Also the symbol "offset" field, a line typed over
    ?cmdline=, the replay's kernel picked again, a line typed and carried to
    another kernel, and the browser's Back, which brought back the URL of the
    machine before."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        ks = page.request.get(f"{base}/kernels.json").json()["kernels"]
        own = {k["name"]: k for k in ks}
        deb = "debian-6.1-686-initrd" if "debian-6.1-686-initrd" in own else None
        marks = {}
        for k in (OTHER, *([deb] if deb else [])):
            opened(page, f"{base}/index.html?kernel={k}&paused=1&mips=10", k)
            step_n(page, 700)
            marks[k] = mark(page, "there " + k, k == OTHER)
            bm_close_menu(page)
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=100&speed=100000&count=0&mem=4194304&rtc=2001-02-03T04:05:06Z&seed=9&cmdline="
                     + RUN_LINE.replace(" ", "%20"), "hello")
        step_n(page, 600)
        run = mark(page, "A run", False)
        href = {k: link_of(page, b) for k, b in marks.items()}

        def state():
            return page.evaluate(BOOT_JS)

        def reload_same(what, url_line=None):
            """The machine, then a reload: the same machine."""
            page.wait_for_timeout(300)
            was, q = state(), page.evaluate(URL_JS)
            page.reload()
            wait_for(lambda: page.evaluate("!!(window.MKB && MKB.stepper && MKB.emuReady && MKB.image && MKB.runState !== 'off')"), 300, 0.3)
            now = state()
            r[what] = {"machine": was, "url": q}
            bad = {x: [was[x], now[x]] for x in was if was[x] != now[x]}
            if bad:
                problems.append(f"{what}: a reload of {q} changed {bad}")
            if url_line is not None and q.get("cmdline") not in (None, url_line):
                problems.append(f"{what}: the URL has ?cmdline={q['cmdline']!r}, the machine booted with {url_line!r}")

        def replay():
            """The tab at hello with its own settings, then the run replayed."""
            opened(page, f"{base}/index.html?{TAB_Q}", "hello")
            booted(page, lambda: click_row(page, run, "bmreplay"))
            show_tab(page, "snapshots")
            if not wait_for(lambda: page.inner_text("#run_status").startswith("Replay matched"), 120, 0.2):
                problems.append(f"the replay: {page.inner_text('#run_status')[:200]!r}")

        def expect(what, k):
            """After the way: kernel k as a fresh boot in this tab has it."""
            e, got = own[k], state()
            want = {"name": k, "initrd": e["initrd"].split("/")[-1] if e.get("initrd") else None, "ram": e.get("ram", 2097152),
                    "cmdline": e.get("cmdline", DEF_LINE), "clock": "10", "speed": "1000", "count": True, "rtc": "2026-01-01", "seed": 1}
            bad = {x: [got[x], v] for x, v in want.items() if got[x] != v}
            if bad:
                problems.append(f"{what}: booted with {bad} (got, want)")
            off = page.input_value("#sym_offset")
            if off != "auto":
                problems.append(f"{what}: the symbol offset field says {off!r} (want auto, nothing was typed there)")

        # The replay itself, and a reload of it: the run's settings.
        replay()
        got = state()
        want = {"cmdline": RUN_LINE, "ram": 4194304, "clock": "100", "speed": "100000", "count": False, "rtc": "2001-02-03", "seed": 9}
        if any(got[x] != v for x, v in want.items()):
            problems.append(f"the replay booted with {got} (want {want})")
        reload_same("the replay")

        def hash_link(k):
            page.evaluate("(h) => { location.hash = h; }", href[k].split("#", 1)[1])

        def snap_switch(k):
            show_tab(page, "snapshots")
            sel = f"#snapshots tr[data-id='{marks[k]['t']['snap']}'] button.snapswitch"
            page.wait_for_selector(sel, timeout=20000)
            page.click(sel)

        ways = {"Switch": lambda k: click_row(page, marks[k], "bmswitch"),
                "link opened": lambda k: page.goto(href[k].replace("#", "&paused=1&mips=10&speed=1000#", 1)),
                "Kernel menu": lambda k: (show_tab(page, "machine"), page.select_option("#kernel", k)),
                "snapshot's Switch": snap_switch}
        todo = [(w, OTHER) for w in ways] + ([("Switch", deb), ("link opened", deb)] if deb else [])
        for w, k in todo:
            replay()
            bm_close_menu(page)
            page.evaluate("window.WAS = MKB.stepper")
            ways[w](k)
            page.wait_for_function("(n) => !!(window.MKB && MKB.stepper && MKB.stepper !== window.WAS && MKB.emuReady && MKB.image.name === n && "
                                   "MKB.runState !== 'off' && !MKB.BM.pending)", arg=k, timeout=300000)
            bm_close_menu(page)
            expect(f"{w} to {k} after the replay", k)
            reload_same(f"{w} to {k} after the replay", own[k].get("cmdline", DEF_LINE))
            if (w, k) == ("Switch", OTHER):
                # The replay's kernel again: its line, in the URL too.
                show_tab(page, "machine")
                booted(page, lambda: page.select_option("#kernel", "hello"))
                reload_same("hello picked after that")
        # The same tab without a reload between: there, and back to the replay's kernel.
        replay()
        show_tab(page, "machine")
        booted(page, lambda: page.select_option("#kernel", OTHER))
        booted(page, lambda: page.select_option("#kernel", "hello"))
        reload_same(f"{OTHER}, then hello picked after the replay")
        # The run's link by its hash only, over the replayed machine of the other kernel: the URL's kernel is the one that runs.
        replay()
        booted(page, lambda: click_row(page, marks[OTHER], "bmswitch"))
        wait_for(lambda: page.evaluate("!MKB.BM.pending"), 60)
        bm_close_menu(page)
        page.evaluate("window.WAS = MKB.stepper")
        hash_link(OTHER)
        page.wait_for_timeout(2000)
        if page.evaluate("MKB.stepper !== window.WAS"):
            problems.append(f"the #bm= of a bookmark of {OTHER}, which runs, booted again")
        reload_same("a link's #bm= after the Switch", DEF_LINE)
        # Another line typed over the replay's, and Boot.
        replay()
        show_tab(page, "machine")
        page.fill("#cmdline", "nokaslr typed=1")
        booted(page, lambda: page.click("#boot"))
        if state()["cmdline"] != "nokaslr typed=1":
            problems.append(f"a line typed and Boot: the machine has {state()['cmdline']!r}")
        reload_same("a line typed after the replay, Boot", "nokaslr typed=1")
        # (It is remembered for hello in this browser: the next checks are in another one.)
    finally:
        ctx.close()
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        # A line typed, then another kernel picked: that one boots with it (nothing remembered for it), and so does its reload.
        opened(page, f"{base}/index.html?{TAB_Q}", "hello")
        show_tab(page, "machine")
        page.fill("#cmdline", "nokaslr typed=2")
        booted(page, lambda: page.select_option("#kernel", OTHER))
        reload_same("a line typed, another kernel picked")
        # Its own line typed there, and the kernel picked again without a Boot between: the last one typed.
        show_tab(page, "machine")
        page.fill("#cmdline", "nokaslr typed=4")
        booted(page, lambda: page.select_option("#kernel", "hello"))
        booted(page, lambda: page.select_option("#kernel", OTHER))
        if state()["cmdline"] != "nokaslr typed=4":
            problems.append(f"{OTHER} picked again after its line was typed: booted with {state()['cmdline']!r} (want 'nokaslr typed=4')")
        reload_same("picked again with its typed line")
    finally:
        ctx.close()
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        # Back: the page's earlier views, the same machine. Its URL is the machine's, not that of the view's time.
        page = ctx.new_page()
        opened(page, f"{base}/index.html?{TAB_Q}", "hello")
        step_n(page, 600)
        at = mark(page, "here", False)
        n0 = page.evaluate("history.length")
        click_row(page, at, "bmgo")
        wait_for(lambda: page.evaluate("MKB.tab") == "page", 20)
        bm_close_menu(page)
        r["Back: entries added"] = page.evaluate("history.length") - n0
        show_tab(page, "machine")
        page.select_option("#memory", "4194304")
        page.fill("#cmdline", "nokaslr typed=3")
        booted(page, lambda: page.select_option("#kernel", OTHER))
        show_tab(page, "machine")
        page.select_option("#clock_mips", "1000")
        page.wait_for_timeout(300)
        q = page.evaluate(URL_JS)
        for way in ("Back", "Forward", "Back, the button"):
            # (The button is in the menu.)
            page.go_back() if way == "Back" else page.go_forward() if way == "Forward" else page.evaluate("document.getElementById('nav_back').click()")
            page.wait_for_timeout(800)
            now = page.evaluate(URL_JS)
            bad = {x: [q.get(x), now.get(x)] for x in {*q, *now} - {"hash"} if q.get(x) != now.get(x)}
            if bad:
                problems.append(f"{way}: the URL's {bad} changed (before, after), and {state()['name']} runs on")
        reload_same("a reload after Back")
    finally:
        ctx.close()


def dl_replaylost(browser, base, problems, r):
    """A3za: a Replay that boots nothing. Over the minified Linux, the Replay of a run of hello whose bzImage cannot be
    fetched left the URL naming hello with the run's settings (a reload booted it), the status line at "Fetching ...",
    the controls at the run's, and the run waiting for the next boot of any kernel. And one whose fetch is overtaken by
    another kernel picked: that kernel was booted with the run's settings, as its replay."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=100&speed=100000&count=0&mem=4194304&seed=9&cmdline=nokaslr%20a3za=run", "hello")
        step_n(page, 600)
        run = mark(page, "A run", False)
        held = []
        for what in ("not fetched", "overtaken"):
            opened(page, f"{base}/index.html?kernel={OTHER}&paused=1&mips=10&speed=1000", OTHER)
            was, q = page.evaluate(BOOT_JS), page.evaluate(URL_JS)
            ctx.route("**/kernels/hello/bzImage*", lambda route: route.abort() if what == "not fetched" else held.append(route))
            click_row(page, run, "bmreplay")
            want = was
            if what == "not fetched":
                wait_for(lambda: "failed" in status(page), 30)
                page.wait_for_timeout(300)
                now, line = page.evaluate(URL_JS), page.text_content("#status") or ""
                bad = {x: [q.get(x), now.get(x)] for x in {*q, *now} - {"hash"} if q.get(x) != now.get(x)}
                r[what] = [status(page), line, now]
                if bad or "failed" not in line or f"Running {OTHER}" not in line:
                    problems.append(f"a Replay whose kernel was not fetched: the URL's {bad} changed, the status line says {line!r}")
                if page.evaluate(BOOT_JS) != was or page.input_value("#cmdline") != was["cmdline"]:
                    problems.append(f"a Replay whose kernel was not fetched: the controls {page.evaluate(BOOT_JS)}, before {was}")
            bm_close_menu(page)
            show_tab(page, "machine")
            booted(page, lambda: page.select_option("#kernel", "hello-os"))
            page.wait_for_timeout(1000)
            now, said = page.evaluate(BOOT_JS), page.evaluate("MKB.INPUT.replay ? 'a replay' : 'no replay'")
            want = {**was, "name": "hello-os"}
            r[what + ", then hello-os"] = [now, said]
            if now != want or said != "no replay":
                problems.append(f"{what}: hello-os picked after that booted as {now}, {said} (want {want}, no replay)")
            show_tab(page, "snapshots")
            if "running" in (page.get_attribute("#run_status", "class") or "") or "to replay it" in page.inner_text("#run_status"):
                problems.append(f"{what}: hello-os runs, and the replay's status says {page.inner_text('#run_status')!r}")
            ctx.unroute("**/kernels/hello/bzImage*")  # (it lets a held fetch go)
            page.reload()
            wait_for(lambda: page.evaluate("!!(window.MKB && MKB.stepper && MKB.emuReady && MKB.runState !== 'off')"), 60, 0.3)
            if page.evaluate(BOOT_JS) != now:
                problems.append(f"{what}: hello-os, then a reload: {page.evaluate(BOOT_JS)} (want {now})")
    finally:
        ctx.close()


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


DEADLINK_CASES = (dl_links, dl_bootearly, dl_heights, dl_urlline, dl_replaylost, dl_replaygo)
