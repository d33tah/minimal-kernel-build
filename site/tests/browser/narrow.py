"""Browser test suite narrow (test_browser.py --suites): every tab, with and
without the Source panel, at 1280, 844x390 and 390, light and dark: no text
in a column so narrow that it runs one word per line, no sideways scroll,
and the Machine tab's lines clear of the menu toggle (plan A3j)."""

import os
import time

from tests.browser.common import PHONE, report, show_tab, snap_click, snap_save, wait_for
from tests.browser.hprun import MINI
from tests.browser.pickway import ended, open_sheet
from tests.browser.sameway import TEXT_UNDER_TOGGLE_JS

TABS = ("machine", "memory", "page", "debugger", "calls", "source", "snapshots", "events", "quests", "settings", "about")
SIZES = (("1280", dict(viewport={"width": 1280, "height": 900}), False),
         ("844x390", dict(PHONE, viewport={"width": 844, "height": 390}), True),
         ("390", PHONE, True))
# Text of the page (not the Source panel) squeezed into a column: a block of
# at least 40 characters that takes five lines or more in under 110 px (a
# word or two each): [tag and id or class, its width, lines, the text].
SQUEEZED_JS = """() => { const out = [];
  for (const e of document.querySelectorAll('main *, .panel *, header *')) {
    if (e.closest('.srcpanel, .runbadge, select, svg, canvas, pre, [hidden]') || !e.getClientRects().length) continue;
    const own = [...e.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join(' ').replace(/\\s+/g, ' ').trim();
    if (own.length < 40) continue;
    const s = getComputedStyle(e);
    let b = e;
    while (b.parentElement && getComputedStyle(b).display.startsWith('inline')) b = b.parentElement;
    const w = b.getBoundingClientRect().width, h = b.getBoundingClientRect().height, lh = parseFloat(s.lineHeight) || parseFloat(s.fontSize) * 1.2;
    if (w < 110 && h / lh >= 5) out.push([b.tagName + (b.id ? '#' + b.id : '.' + String(b.className).slice(0, 30)), Math.round(w), Math.round(h / lh), own.slice(0, 50)]);
  }
  return out; }"""


def open_details(page):
    """The tab's sections a person can open (the legend's groups, a quest's explanation): all open."""
    page.evaluate("() => { for (const d of document.querySelectorAll('.panel:not([hidden]) details:not([open])')) d.open = true; }")


def nr_state(page, base, shots, problems, name, scheme, phone):
    """After a Restore of a run's end, the state's function name is whole
    ("native_halt..." was cut beside the panel at 1280 after a counted run,
    and without it at 844x390 after the JIT's: the pickers' texts leave it
    other widths; A3l). On a phone the panel is a sheet over the page."""
    def check(how):
        show_tab(page, "machine")
        page.wait_for_timeout(800)
        cut = page.evaluate("(() => { const e = document.querySelector('#dbg_state .sttext'); "
                            "return [e.textContent, e.scrollWidth, e.clientWidth]; })()")
        page.screenshot(path=str(shots / f"narrow-{name}-{scheme}-{how.replace(' ', '-')}-restored.png"))
        if cut[1] > cut[2] + 1 or "native_halt" not in cut[0]:
            problems.append(f"{name} {scheme} {how} the Source panel, restored: the state {cut[0]!r} takes {cut[1]} px of {cut[2]}")

    def close():
        page.locator(".srcpanel button", has_text="Close").first.click()
        if not wait_for(lambda: page.locator(".srcpanel:not([hidden])").count() == 0, 10):
            problems.append(f"{name} {scheme}: the Source panel did not close")

    def restore(n):
        row = snap_save(page, n, phone)["rows"][-1]["id"]  # the one just saved
        snap_click(page, f"#snapshots tr[data-id='{row}'] button.restore", phone)
        if not wait_for(lambda: page.get_attribute("#snap_status", "data-restored") == row, 60):
            problems.append(f"{name} {scheme}: the snapshot {row} was not restored")

    if name == "390":
        close()
    restore(1)
    if name != "390":
        check("with")
        close()
    check("without")
    page.goto("about:blank")
    page.goto(f"{base}/index.html?kernel={MINI}&speed=full&count=0", timeout=120000)
    if not wait_for(lambda: page.evaluate("!!window.MKB && !!MKB.stepper && !!MKB.stepper.end && MKB.runState === 'paused'"), 120, 0.2):
        problems.append(f"{name} {scheme}: the JIT's run did not end")
    restore(2)
    check("JIT, without")


def nr_tabs(browser, base, shots, problems, r, size, scheme):
    name, kw, phone = size
    ctx = browser.new_context(color_scheme=scheme, **kw)
    try:
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)[:200]))
        ended(page, base, MINI)
        for panel in (False, True):
            how = f"{name} {scheme} {'with' if panel else 'without'} the Source panel"
            if panel and not open_sheet(page, phone):
                problems.append(f"{how}: the Source panel did not open on kernel/exit.c")
                return
            for t in TABS:
                show_tab(page, t)
                page.wait_for_timeout(500)
                open_details(page)
                page.wait_for_timeout(200)
                page.evaluate("window.scrollTo(0, 0)")
                bad = page.evaluate(SQUEEZED_JS)
                if bad:
                    problems.append(f"{how}, {t}: text one or two words wide: {bad[:4]} ({len(bad)} in all)")
                if page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"):
                    problems.append(f"{how}, {t}: the page scrolls sideways")
                if t == "machine" and panel:
                    # The Kernel picker's end was under the toggle beside the panel (A3k).
                    k = page.evaluate("""() => { const r = (i) => document.getElementById(i).getBoundingClientRect();
                      return [r('kernel').right, r('runbadge_toggle').left]; }""")
                    if k[0] > k[1]:
                        problems.append(f"{how}: the Kernel picker ends at {k[0]:.0f}, the menu toggle starts at {k[1]:.0f}")
                if t == "machine":
                    # A phone's sheet is below the page and takes none of its width.
                    wide = page.evaluate("document.getElementById('kernel').getBoundingClientRect().width")
                    if not panel:
                        alone = wide
                    elif name == "390" and wide != alone:
                        problems.append(f"{how}: the Kernel picker is {wide:.0f} px wide, {alone:.0f} without the panel")
                if t == "machine" and (name != "390" or not panel):
                    hits = page.evaluate(TEXT_UNDER_TOGGLE_JS, ["#vclock", "#guest_in", "#entry_info", "#end_banner", "#count_info", "#kinfo", "#build_info"])
                    if hits:
                        problems.append(f"{how}: the menu toggle's column has {hits[:4]}")
                r[f"{how}, {t}"] = len(bad)
                shot = f"narrow-{name}-{scheme}-{'panel' if panel else 'nopanel'}-{t}"
                page.screenshot(path=str(shots / f"{shot}.png"))
                # Further down: the legend, the regions table.
                for sel in {"about": [".lgnd"], "events": ["#mev_regtable"], "machine": ["#entry_info"]}.get(t, []):
                    page.locator(sel).first.evaluate("e => e.scrollIntoView({ block: 'start' })")
                    page.evaluate("window.scrollBy(0, -120)")
                    page.wait_for_timeout(150)
                    page.screenshot(path=str(shots / f"{shot}-2.png"))
        nr_state(page, base, shots, problems, name, scheme, phone)
        if errors:
            problems.append(f"{name} {scheme}: page errors: {errors[:3]}")
    finally:
        ctx.close()


def suite_narrow(ctx):
    failed = False
    only = os.environ.get("MKB_NARROW_ONLY", "")
    for size in SIZES:
        for scheme in ("light", "dark"):
            case = f"{size[0]} {scheme}"
            if only and only != case:
                continue
            problems, r = [], {}
            t0 = time.monotonic()
            try:
                nr_tabs(ctx.browser, ctx.base, ctx.shots, problems, r, size, scheme)
            except Exception as e:  # noqa: BLE001 (the results so far are reported)
                problems.append(f"{type(e).__name__}: {str(e)[:600]}")
            failed |= report("narrow", problems, {"tabs checked": len(r)}, case=case, seconds=round(time.monotonic() - t0))
    return failed
