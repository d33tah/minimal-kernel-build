"""Suite bookmarks' case of plan A3w (bookmarks.py runs it, also under coverage): a position no step in this page gets
to, on hello. bmapply's bmdead.py has the real ones (debian-6.1-686 at 32 MB made as an older page made it, which
boots under coverage about 20 times slower); here a hello bookmark's run is given a RAM size this page refuses for
hello (1 MiB: it needs 1,048,800 bytes), as such a record has. Its row's Go and link say why and offer nothing; Go
says why at once and is not "At" it; its link in a fresh browser boots nothing and says why; Boot then starts the
Kernel menu's kernel (with none loaded it did nothing)."""

from tests.browser.bmapply import RUNNING, click_row, mark, status, step_n
from tests.browser.bmdead import LINK_SAID_JS, NOTHING, ROW_JS, TITLE_OFFERS
from tests.browser.common import bm_close_menu, bm_open_list, show_tab, wait_for

# hello's least RAM is 1,048,800 bytes (kernels.json min_ram): 1 MiB is refused.
SMALL_RAM = 1048576
FORGE_JS = """(name) => { const b = MKB.BM.list.find((x) => x.name === name); b.t.run.ram = %d; MKB.bmSave(); MKB.bmChanged(); return b; }""" % SMALL_RAM


def bookmarks_dead(browser, base, shots):
    problems, r = [], {}
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        page.goto(f"{base}/index.html?kernel=hello&paused=1")
        page.wait_for_function(RUNNING, arg="hello", timeout=300000)
        step_n(page, 500)
        mark(page, "dead here", False)
        b = page.evaluate(FORGE_JS, "dead here")
        if not b["t"].get("run") or b["t"].get("snap"):
            problems.append(f"the bookmark has no run, or has a snapshot: {b['t']}")
            return problems, r
        bm_open_list(page, False)
        got = r["row"] = page.evaluate(ROW_JS, b["id"])
        bad = [k for k, rx in TITLE_OFFERS.items() if got and got.get(k) and rx.search(got[k])]
        if not got or NOTHING not in got["why"] or bad or not (got["go"] or "").startswith("It cannot open this bookmark here: "):
            problems.append(f"its row: {got} (want why, that nothing gets there, and no title offering what is refused: {bad})")
        href = page.evaluate("(id) => document.querySelector('#bm_list .bmrow[data-id=\"' + id + '\"] a.bmlink').href", b["id"])
        page.evaluate("window.WAS = MKB.stepper; document.getElementById('bm_status').textContent = ''")
        click_row(page, b, "bmgo")
        wait_for(lambda: status(page), 10)
        said = r["Go"] = status(page)
        if said.startswith("At “") or "not opened" not in said or NOTHING not in said or "1,024 KiB" not in said or page.evaluate("MKB.stepper !== window.WAS"):
            problems.append(f"its Go: {said!r} (want why, that nothing gets there, and nothing booted)")
        bm_close_menu(page)
        c2 = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
        try:
            p2 = c2.new_page()
            p2.goto(href)
            wait_for(lambda: p2.evaluate(LINK_SAID_JS), 120, 0.3)
            p2.wait_for_timeout(1000)
            said, line, on = status(p2), p2.text_content("#status") or "", p2.evaluate("!!MKB.emulator")
            r["link"], r["link, status line"] = said, line
            if on or "not opened" not in said or NOTHING not in said or "Nothing was booted for it: Boot (Machine tab) starts hello with the RAM menu's size." not in line:
                problems.append(f"its link in a fresh browser: {said!r}, status line {line!r}, a machine {'booted' if on else 'not booted'} "
                                f"(want none booted, and why)")
            show_tab(p2, "machine")
            p2.click("#boot")
            if not wait_for(lambda: p2.evaluate(RUNNING, "hello"), 120, 0.3):
                problems.append(f"Boot after the link did not boot hello: {p2.text_content('#status')!r}")
        finally:
            c2.close()
    finally:
        ctx.close()
    return problems, r
