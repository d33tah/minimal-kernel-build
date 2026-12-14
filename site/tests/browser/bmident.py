"""Suite bmapply's cases of plan A3t (bmapply.py runs them): which listed
kernel a bzImage from disk with an initrd is (one function for the Machine
tab's note, a bookmark's row, its Switch and what that loads), the Snapshots
tab's status lines after a row's Restore and Replay at 844x390, and the
bookmarks menu at 844x390."""

from tests.browser.bmapply import RUNNING, click_row, mark, opened, row, step_n
from tests.browser.bmfollow import booted, file_of, pause
from tests.browser.bmrndcheck import BM_ROWS_JS
from tests.browser.common import bm_open_list, show_tab, snap_click, wait_for
from tests.browser.hprun import MINI
from tests.browser.rndops import initrd_file

DEB, DEB_I = "debian-6.1-686", "debian-6.1-686-initrd"
NOTE_JS = "(document.getElementById('disk_same_note') || {}).textContent || ''"
# A bookmark row's group, text and Switch title.
ROW_JS = """(id) => { const l = document.querySelector('#bm_list .bmrow[data-id="' + id + '"]'), s = l && l.querySelector('.bmswitch');
  return l ? { group: l.dataset.group, what: l.querySelector('.bmwhat').textContent, sw: s ? s.title : null } : null; }"""
# Where a status line is against the sticky header and the window.
RECT_JS = """(id) => { const e = document.getElementById(id); if (!e) return null; const s = e.getBoundingClientRect();
  return { top: Math.round(s.top), bottom: Math.round(s.bottom), head: Math.round(document.querySelector('.top').getBoundingClientRect().bottom),
    height: innerHeight, text: e.textContent.slice(0, 200) }; }"""
# The bookmarks menu: its box, and each of its controls' place in it (seen whole: inside the menu's box and the window).
# Each part scrolled into view (A3w: in a window under 600 px tall the menu scrolls as a whole, so that a bookmark row
# can be seen whole): whole inside the menu and the window, under no other element. The menu's scroll is put back.
MENU_JS = """() => { const mm = document.getElementById('runbadge_menu'), m = mm.getBoundingClientRect(), keep = mm.scrollTop;
  const one = (id) => { const e = document.getElementById(id); if (!e || !e.getClientRects().length) return null;
    e.scrollIntoView({ block: 'nearest' }); const r = e.getBoundingClientRect();
    const at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return { top: Math.round(r.top), bottom: Math.round(r.bottom), scrolled: mm.scrollTop, whole: r.top >= m.top - 1 && r.bottom <= m.bottom + 1 &&
      r.top >= -1 && r.bottom <= innerHeight + 1 && !!at && (at === e || e.contains(at)) }; };
  const parts = Object.fromEntries(['bm_open', 'bm_here', 'bm_export', 'bm_import', 'nav_back'].map((id) => [id, one(id)]));
  mm.scrollTop = keep;
  return { menu: [Math.round(m.top), Math.round(m.bottom)], height: innerHeight, parts }; }"""
PHONE_WIDE = dict(viewport={"width": 844, "height": 390}, device_scale_factor=2, is_mobile=True, has_touch=True)


def in_view(got):
    return bool(got) and got["top"] >= max(got["head"], 0) - 1 and got["bottom"] <= got["height"] + 1


def deb_from_disk(page, base, ird):
    """hello's page, then debian-6.1-686's bzImage from disk as deb.bin and (ird) an initrd from disk."""
    opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
    booted(page, lambda: page.set_input_files("#file", file_of(base, f"kernels/{DEB}/bzImage", "deb.bin")))
    if ird:
        booted(page, lambda: page.set_input_files("#initrd_file", ird))
    pause(page)
    wait_for(lambda: "pick" in page.evaluate(NOTE_JS), 30)


def ta_debinitrd(browser, base, problems, r):
    """A3t item 1 (verifier h3/deb-ird): debian-6.1-686's bzImage from disk
    as deb.bin, alone, with debian-6.1-686-initrd's own initrd.img from
    disk, and with another initrd. The Machine tab's note and the Debugger's
    reason, a bookmark's row and its Switch's title name one listed kernel:
    debian-6.1-686-initrd with its own initrd, else debian-6.1-686; picking
    the kernel the note names gives a machine the bookmark is "this" on, and
    the Switch loads it (109c2558a: the note said debian-6.1-686 with
    initrd.img loaded, the bookmark -initrd; after the pick the bookmark was
    under "For another kernel")."""
    own = file_of(base, f"kernels/{DEB_I}/initrd.img", "initrd.img")
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        for tag, ird, want in (("alone", None, DEB), ("own initrd", own, DEB_I), ("other initrd", initrd_file("A"), DEB)):
            deb_from_disk(page, base, ird)
            note, why = page.evaluate(NOTE_JS), page.evaluate("MKB.DBG.why")
            got = {"note": note, "debugger": why}
            for what, text in got.items():
                if f"pick {want} in the Kernel menu" not in text:
                    problems.append(f"deb.bin {tag}, {what}: {text!r} (want it to say to pick {want} in the Kernel menu)")
            step_n(page, 1000)
            b = mark(page, "deb.bin " + tag, False)
            opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
            bm_open_list(page, False)
            got["row on hello"] = seen = page.evaluate(ROW_JS, b["id"])
            # (An initrd from disk the Switch cannot give: it says it cannot open the bookmark, and names no kernel.)
            sw = seen["sw"] or "" if seen else ""
            sw_ok = sw.startswith(f"Load {want} ") or (tag == "other initrd" and sw.startswith("It cannot open this bookmark here") and "debian" not in sw)
            if not seen or f"with the bytes of {want}" not in seen["what"] or not sw_ok:
                problems.append(f"deb.bin {tag}, its bookmark seen on hello: {seen} (want the row to say the bytes of {want}, the Switch to load it)")
            # The note followed: the kernel it names picked on that machine.
            deb_from_disk(page, base, ird)
            booted(page, lambda: page.select_option("#kernel", want))
            got["picked"] = [page.evaluate("MKB.image.name"), page.evaluate("MKB.initrd && MKB.initrd.name")]
            got["row after the pick"] = after = row(page, b)
            if got["picked"][0] != want or not after or after["group"] != "this":
                problems.append(f"deb.bin {tag}: after {want} was picked as the note says, {got['picked']}, the bookmark's row {after} (want it under this machine)")
            if tag == "own initrd":
                # Its Switch from hello loads that kernel with its own initrd.
                opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
                booted(page, lambda: click_row(page, b, "bmswitch"))
                wait_for(lambda: not page.evaluate("MKB.BM.pending"), 120)
                got["switched"] = [page.evaluate("MKB.image.name"), page.evaluate("MKB.initrd && MKB.initrd.name"), row(page, b)]
                if got["switched"][:2] != [want, "initrd.img"] or not got["switched"][2] or got["switched"][2]["group"] != "this":
                    problems.append(f"deb.bin {tag}: its Switch from hello gave {got['switched']} (want {want} with initrd.img, the row under this machine)")
            r[tag] = got
    finally:
        ctx.close()


def ta_snaprestore(browser, base, problems, r):
    """A3t item 2 (verifier h8 snapcol, D2): at 844x390, light and dark, a
    snapshot of the minified Linux's bytes from disk as mini.bin seen on
    hello (three, the lowest row used): the Snapshots tab's row Switch, then
    the row's Restore and Replay.
    Each status line is in view below the sticky header, and the Restore's
    names the kernel as the row does (109c2558a: "Restored ... (mini.bin)."
    at top -148, header 107). Also at 390x844, where the header scrolls away
    (7213c6cad: bmrnd seed 4083, the Restore's line at -331 with the
    header's bottom at -564 was taken for in view)."""
    phone = dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    for scheme, kw in (("light", PHONE_WIDE), ("dark", PHONE_WIDE), ("390x844 light", phone)):
        ctx = browser.new_context(**kw, color_scheme=scheme.split()[-1], service_workers="block")
        try:
            page = ctx.new_page()
            opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
            booted(page, lambda: page.set_input_files("#file", file_of(base, f"kernels/{MINI}/bzImage", "mini.bin")))
            pause(page)
            # (Three snapshots: the row used is the lowest, far below the status line on a phone.)
            sids = []
            for i in range(3):
                step_n(page, 1500 if i == 0 else 500)
                sids.append(mark(page, f"mini.bin snap {i + 1}", True)["t"]["snap"])
            wait_for(lambda: page.evaluate("(ids) => ids.every((id) => (MKB.snapshots.find((x) => x.id === id) || {}).where === 'stored')", sids), 60)
            opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
            show_tab(page, "snapshots")
            wait_for(lambda: page.locator("#snapshots button.snapswitch").count() >= 3, 30)
            sid = page.evaluate("""(ids) => ids.map((id) => [id, document.querySelector(`#snapshots tr[data-id='${id}']`).getBoundingClientRect().top])
              .sort((x, y) => y[1] - x[1])[0][0]""", sids)
            sel = f"#snapshots tr[data-id='{sid}']"
            got = {}
            booted(page, lambda: snap_click(page, sel + " button.snapswitch", True))
            wait_for(lambda: (page.text_content("#snap_status") or "").startswith("Switched to"), 60)
            page.wait_for_timeout(800)
            got["switch"] = page.evaluate(RECT_JS, "snap_status")
            snap_click(page, sel + " button.restore", True)
            wait_for(lambda: (page.text_content("#snap_status") or "").startswith("Restored"), 60)
            page.wait_for_timeout(800)
            got["restore"] = page.evaluate(RECT_JS, "snap_status")
            got["row"] = cell = page.evaluate("(s) => document.querySelector(s + ' td[data-label=\"kernel, RAM\"]').textContent", sel)
            snap_click(page, sel + " button.snapreplay", True)
            wait_for(lambda: (page.text_content("#run_status") or "").startswith(("Replay matched", "Replay differs", "Cannot replay")), 120)
            page.wait_for_timeout(800)
            got["replay"] = page.evaluate(RECT_JS, "run_status")
            r[scheme] = got
            for what in ("switch", "restore", "replay"):
                if not in_view(got[what]):
                    problems.append(f"{scheme}: after the row's {what} the status line is at {got[what]} (want it below the header, in view)")
            if "minified-linux" not in got["restore"]["text"] or cell.split(", 2,048 KiB")[0] not in got["restore"]["text"]:
                problems.append(f"{scheme}: the Restore's status {got['restore']['text']!r} (want it to name the kernel as its row does: {cell!r})")
            if not got["replay"]["text"].startswith("Replay matched"):
                problems.append(f"{scheme}: the row's Replay: {got['replay']['text']!r}")
        finally:
            ctx.close()


def ta_menu(browser, base, problems, r):
    """A3t item 3 (verifier h3/lay-844x390-light-menu): the bookmarks menu
    open with a few rows: the list button, This position, Export, Import and
    Back are seen whole at 844x390 (light and dark), 390x844 and 1280x900
    (109c2558a: at 844x390 Export and Import were cut at the menu's edge).
    A3w: scrolled into view where the menu scrolls as a whole (at 844x390),
    and the rows can each be seen whole too."""
    sizes = (("844x390 light", {**PHONE_WIDE, "color_scheme": "light"}), ("844x390 dark", {**PHONE_WIDE, "color_scheme": "dark"}),
             ("390x844", dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)),
             ("1280x900", dict(viewport={"width": 1280, "height": 900})))
    for tag, kw in sizes:
        ctx = browser.new_context(**kw, service_workers="block")
        try:
            page = ctx.new_page()
            opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
            for i in range(3):
                step_n(page, 500)
                mark(page, f"menu row {i + 1}", False)
            opened(page, f"{base}/index.html?kernel=hello-os&paused=1&mips=10", "hello-os")
            bm_open_list(page, kw.get("is_mobile", False))
            page.wait_for_timeout(500)
            got = page.evaluate(MENU_JS)
            r[tag] = got
            cut = [k for k, v in got["parts"].items() if not v or not v["whole"]]
            if cut:
                problems.append(f"{tag}: the open bookmarks menu cuts {cut}: {got}")
            rows = r[tag + " rows"] = page.evaluate(BM_ROWS_JS)
            if not rows or rows["rows"] != 3 or rows["whole"] != 3:
                problems.append(f"{tag}: the bookmark rows cannot all be seen whole: {rows}")
            if page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"):
                problems.append(f"{tag}: the page scrolls sideways with the menu open")
        finally:
            ctx.close()


def ta_ramfit(browser, base, problems, r):
    """A3t follow-up (bmrnd seeds 4049, 4076): debian-6.1-686's bzImage from
    disk as deb.bin, then 18 MB or 32 MB picked and Boot pressed. Its
    decompressor writes up to pref_address + init_size (about 32 MiB), past
    the end of RAM: at 18 MB v86 then killed the browser tab (a45701db0 and
    109c2558a, at instruction 1,807,386), at 32 MB the guest stopped with a
    blank screen. The page refuses to boot it, says why in plain words, and
    the header check says the same; at 64 MB it boots."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        crashed = []
        page.on("crash", lambda *_: crashed.append(1))
        deb = file_of(base, f"kernels/{DEB}/bzImage", "deb.bin")
        for ram, boots in ((18874368, False), (33554432, False), (67108864, True)):
            tag = f"deb.bin at {ram >> 20} MiB"
            opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
            booted(page, lambda: page.set_input_files("#file", deb))
            page.select_option("#memory", str(ram))
            page.evaluate("window.WAS = MKB.stepper")
            page.click("#boot")
            page.wait_for_timeout(6000)
            if crashed:
                problems.append(f"{tag}: Boot pressed: the browser tab crashed")
                return
            got = page.evaluate("""() => ({ status: document.getElementById('status').textContent,
              header: [...document.querySelectorAll('#problems > div')].map((d) => [d.className, d.textContent]),
              booted: !!(MKB.stepper && MKB.stepper !== window.WAS), ram: MKB.emuRam })""")
            r[tag] = got
            said = " ".join(t for c, t in got["header"] if "error" in c)
            if boots and (not got["booted"] or not got["status"].startswith("Running deb.bin")):
                problems.append(f"{tag}: Boot pressed: {got} (want it to boot)")
            if not boots and (got["booted"] or not got["status"].startswith("Not booted") or "decompressor" not in got["status"]
                              or "decompressor" not in said):
                problems.append(f"{tag}: Boot pressed: {got} (want no boot, and the status and the header check saying the decompressor "
                                "needs more RAM)")
    finally:
        ctx.close()


CLANG = "debian-6.1-686-clang"


def ta_clangnote(browser, base, problems, r):
    """A3u item 4 (verifier h2/cn-live-note-followed): debian-6.1-686-clang's
    bzImage from disk as c.bin, alone and with debian-6.1-686-initrd's
    initrd.img (the bytes of clang's own initrd). The Machine tab's note
    names the listed kernel and every step to get this machine with its
    debug info: alone, clang boots with its own initrd, so the note also says
    to clear it (a1a3dc60c: "pick debian-6.1-686-clang" only, and after the
    pick a bookmark made on c.bin was under "For debian-6.1-686-clang with
    another initrd"). Each step followed, a bookmark made there is under
    this machine."""
    ird = file_of(base, f"kernels/{DEB_I}/initrd.img", "initrd.img")
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        for tag, f, clear in (("alone", None, True), ("with the initrd of its bytes", ird, False)):
            opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
            booted(page, lambda: page.set_input_files("#file", file_of(base, f"kernels/{CLANG}/bzImage", "c.bin")))
            if f:
                booted(page, lambda: page.set_input_files("#initrd_file", f))
            pause(page)
            wait_for(lambda: "pick" in page.evaluate(NOTE_JS), 30)
            note = page.evaluate(NOTE_JS)
            step_n(page, 1000)
            b = mark(page, "c.bin " + tag, False)
            got = r[tag] = {"note": note}
            if f"pick {CLANG} in the Kernel menu" not in note or ("clear the initrd" in note) != clear:
                problems.append(f"c.bin {tag}: the note says {note!r} (want it to say to pick {CLANG}" + (", then clear the initrd)" if clear else ", no clearing)"))
            # The note followed, step by step, on that machine.
            show_tab(page, "machine")
            booted(page, lambda: page.select_option("#kernel", CLANG))
            if "clear the initrd" in note:
                booted(page, lambda: page.click("#initrd_clear"))
            got["followed"] = [page.evaluate("MKB.image.name"), page.evaluate("MKB.initrd && MKB.initrd.name"), row(page, b)]
            if got["followed"][0] != CLANG or not got["followed"][2] or got["followed"][2]["group"] != "this":
                problems.append(f"c.bin {tag}: the note followed gave {got['followed']} (want {CLANG}, the bookmark under this machine)")
    finally:
        ctx.close()


def ta_renamed(browser, base, problems, r):
    """A3u item 5 (verifier h2/ren-live): deb.bin with debian-6.1-686-initrd's
    own initrd.img renamed ramdisk.cpio.gz. The note picks -initrd by the
    bytes, and so does a bookmark's Switch from hello: it loads -initrd with
    its own initrd (the same bytes) and lands, the bookmark under this
    machine (a1a3dc60c: "It cannot open this bookmark here: ... the switch's
    boot has initrd.img", by the file name)."""
    ird = file_of(base, f"kernels/{DEB_I}/initrd.img", "ramdisk.cpio.gz")
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        deb_from_disk(page, base, ird)
        r["note"] = page.evaluate(NOTE_JS)
        step_n(page, 1000)
        b = mark(page, "deb.bin + ramdisk.cpio.gz", False)
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        bm_open_list(page, False)
        got = r["row on hello"] = page.evaluate(ROW_JS, b["id"])
        if not got or not (got["sw"] or "").startswith(f"Load {DEB_I}"):
            problems.append(f"its row on hello: {got} (want its Switch to load {DEB_I})")
            return
        booted(page, lambda: click_row(page, b, "bmswitch"))
        wait_for(lambda: not page.evaluate("MKB.BM.pending"), 120)
        got = r["switched"] = [page.evaluate("MKB.image.name"), page.evaluate("MKB.initrd && MKB.initrd.name"), row(page, b)]
        if got[0] != DEB_I or not got[2] or got[2]["group"] != "this":
            problems.append(f"its Switch from hello gave {got} (want {DEB_I}, the bookmark under this machine)")
    finally:
        ctx.close()


def ta_diskreload(browser, base, problems, r):
    """A3u item 5 (verifier h1/ram-1280-light-reload-after-refusal): deb.bin
    from disk boots at 64 MB (?kernel=deb.bin&mem=67108864), then 32 MB is
    refused, then a reload: deb.bin is not kept, and hello boots with its own
    2 MB (a1a3dc60c: with the 64 MB of deb.bin's ?mem=)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1&mips=10", "hello")
        booted(page, lambda: page.set_input_files("#file", file_of(base, f"kernels/{DEB}/bzImage", "deb.bin")))
        r["deb.bin"] = [page.evaluate("location.search"), page.evaluate("MKB.emuRam")]
        page.select_option("#memory", "33554432")
        page.click("#boot")
        wait_for(lambda: (page.text_content("#status") or "").startswith("Not booted"), 30)
        page.reload()
        page.wait_for_function(RUNNING, arg="hello", timeout=300000)
        got = r["after the reload"] = [page.evaluate("location.search"), page.evaluate("MKB.emuRam"), page.text_content("#url_kernel_note")]
        if got[1] != 2097152:
            problems.append(f"a reload after deb.bin: {got} (want hello with its own 2 MB)")
    finally:
        ctx.close()


IDENT_CASES = (ta_debinitrd, ta_snaprestore, ta_menu, ta_ramfit, ta_clangnote, ta_renamed, ta_diskreload)
