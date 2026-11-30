"""Browser test suite pickway (test_browser.py --suites): a speed picked
while a run is under way keeps the run's way or says that it changes it,
Step back where a person's Debian+initrd run stepped to its prompt, and the
Source tab's tree and the page's end beside the Source panel and above its
sheet, driven through the page as a person does (plan A3i)."""

import os
import time

import jscov
from tests.browser.common import PHONE, report, rev_click, show_tab, wait_for
from tests.browser.hprun import DEBIAN, MINI, still, steps
from tests.browser.restored import STATE_JS, same_run
from tests.browser.restoreway import RAISES_JS, TRUE_IRQ0_JS
from tests.browser.reverse import REV_SAME, REV_STATE_JS
from tests.browser.sameway import run_to, same_view, to_stop, true_stages

INITRD = "debian-6.1-686-initrd"
ANOTHER = "another run"
# The Step back latency the jitrev suite allows (its prompt case).
BACK_MS = 10000
STI_NOTE = "the instruction after an sti runs with it"
# Text of the page (not the Source panel, not the toggle itself) under the
# menu toggle: [the text, its rect].
UNDER_TOGGLE_JS = """() => { const b = document.getElementById('runbadge_toggle').getBoundingClientRect(), out = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n;
  while ((n = w.nextNode())) { const e = n.parentElement; if (!n.textContent.trim() || !e || e.closest('.srcpanel, .runbadge')) continue;
    const r = document.createRange(); r.selectNodeContents(n);
    for (const q of r.getClientRects()) if (q.width && q.height && q.left < b.right - 1 && b.left + 1 < q.right && q.top < b.bottom - 1 && b.top + 1 < q.bottom)
      out.push([n.textContent.trim().slice(0, 40), Math.round(q.left), Math.round(q.top), Math.round(q.right), Math.round(q.bottom)]); }
  return out; }"""
# The Source tab's coverage tree: its box, its content's width, the header's
# name cell and the narrowest name cell of a row.
TREE_JS = """() => { const t = document.getElementById('cov_tree'); if (!t || !t.getClientRects().length) return null;
  const h = t.querySelector('.thead .tname').getBoundingClientRect();
  const names = [...t.querySelectorAll('.covrow:not(.thead) .covname')].filter((e) => e.getClientRects().length)
    .map((e) => Math.round(e.getBoundingClientRect().width));
  return { sw: t.scrollWidth, cw: t.clientWidth, head: [Math.round(h.width), Math.round(h.height)], name: names.length ? Math.min(...names) : null }; }"""
SHEET_JS = "() => !!document.querySelector('body > .srcpanel:not([hidden])')"


def boot_paused(page, base, kernel, extra="", count=False):
    """Paused at the reset vector, the count off by its box (or left on)."""
    page.goto(f"{base}/index.html?kernel={kernel}&paused=1{extra}")
    page.wait_for_function("(n) => window.MKB && MKB.stepper && MKB.image && MKB.image.name === n && MKB.runState === 'paused'",
                           arg=kernel, timeout=300000)
    show_tab(page, "machine")
    if page.is_checked("#count") and not count:
        page.uncheck("#count")


def pick(page, speed):
    show_tab(page, "machine")
    page.select_option("#dbg_speed", speed)
    page.wait_for_timeout(300)


def pause_past(page, at, secs=300):
    """Continue, then Pause once the count is past at."""
    show_tab(page, "machine")
    page.click("#dbg_continue")
    ok = wait_for(lambda: steps(page) > at, secs, 0.05)
    page.click("#dbg_pause")
    return ok and still(page)


def pw_pick_full(browser, base, problems, r):
    """The minified Linux, count off: stepping at 100k/s, Pause past the
    entry, "full (JIT)" picked, Continue (item 1); the same with a stepped
    Run to do_exit before Continue (item 2). Each ends as the run not
    stopped (count off, speed full picked at the reset vector), its stages
    as that run's, or the page says it is another run; a run that ends the
    same is not called another one."""
    tag = "speed full picked after a pause"
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        page = ctx.new_page()
        boot_paused(page, base, MINI)
        pick(page, "full")
        first = to_stop(page, 600)
        if not first:
            problems.append(f"{tag}: the run not stopped did not stop")
            return
        r["not stopped"] = {k: first[k] for k in ("steps", "ram", "irq0")}
        r["not stopped view"] = {"end": first["view"]["end"]}
    finally:
        ctx.close()
    # runto: ?fastforward=0, the verifier's (the Run to steps); runto ff:
    # with the fast-forward the Run to runs the JIT with a breakpoint.
    # count off: the count runs until full speed is picked, then is switched off.
    for way, q in (("continue", ""), ("runto", "&fastforward=0"), ("runto ff", ""), ("count off", "")):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        try:
            page = ctx.new_page()
            boot_paused(page, base, MINI, q, count=way == "count off")
            pick(page, "100000")
            if not pause_past(page, 1.6e6):
                problems.append(f"{tag} {way}: no pause past 1,600,000: {steps(page):,}")
                continue
            r[f"{way}: paused at"] = steps(page)
            pick(page, "full")
            if way == "count off":
                page.uncheck("#count")
            if way.startswith("runto") and not run_to(page, "do_exit"):
                problems.append(f"{tag} {way}: Run to do_exit did not stop")
                continue
            got = to_stop(page, 600)
            if not got:
                problems.append(f"{tag} {way}: Continue did not stop")
                continue
            said = page.inner_text("#count_info")
            r[way] = {k: got[k] for k in ("steps", "ram", "irq0")}
            r[way + " view"] = {"end": got["view"]["end"], "count line": said[:400],
                                "rows": got["view"]["rows"]}
            differs = []
            same_run(got, first, differs, f"{tag} {way}")
            if not differs:  # the same machine: the same stages and end, and the same run
                same_view(got, first, problems, f"{tag} {way}")
            true_stages(got, problems, f"{tag} {way}")
            # The menu says "full (JIT)"; this run is stepped on.
            if way in ("continue", "runto") and "Full speed steps this run on" not in said:
                problems.append(f"{tag} {way}: the page does not say that it steps on: {said[:300]!r}")
            # The JIT wrote the lines on the way to do_exit: no count of its own.
            if way == "runto ff" and any(got["view"]["rows"][x][0] != "run by the JIT" for x in ("Hello, World!", "Still alive")):
                problems.append(f"{tag} {way}: the lines the JIT wrote have counts: {got['view']['rows']}")
            if differs and ANOTHER not in said:
                problems.extend(differs + [f"{tag} {way}: and the page does not say so: {said[:300]!r}"])
            if not differs and ANOTHER in said:
                problems.append(f"{tag} {way}: the run ends as the one not stopped, yet the page says {said[:300]!r}")
        finally:
            ctx.close()


def pw_jit_pick(browser, base, problems, r):
    """Debian at full speed (the JIT after the fast-forward), count off: a
    slower speed picked while the JIT runs steps the run from there, another
    run than the JIT's: the page says so at once, and again when full speed
    runs the JIT on from there (item 1)."""
    tag = "a slower speed picked under the JIT"
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        page = ctx.new_page()
        page.goto(f"{base}/index.html?kernel={DEBIAN}&speed=full&count=0")
        past = "!!(window.MKB && MKB.stepper) && MKB.runState === 'jit' && MKB.stepper.sinceEntry >= 0 && MKB.stepper.steps > 6e8"
        if not wait_for(lambda: page.evaluate(past), 900, 0.2):
            problems.append(f"{tag}: the JIT did not pass 600,000,000")
            return
        pick(page, "10000000")
        page.wait_for_timeout(1500)
        said = page.inner_text("#count_info")
        r["at the pick"] = [page.evaluate("MKB.runState"), said[:400]]
        if page.evaluate("MKB.runState") != "stepped" or ANOTHER not in said:
            problems.append(f"{tag}: 10M/s picked at about {steps(page):,}: {page.evaluate('MKB.runState')} {said[:300]!r}")
        pick(page, "full")
        page.wait_for_timeout(1500)
        said = page.inner_text("#count_info")
        r["full again"] = [page.evaluate("MKB.runState"), said[:400]]
        if ANOTHER not in said:
            problems.append(f"{tag}: full speed picked again: {page.evaluate('MKB.runState')} {said[:300]!r}")
        show_tab(page, "machine")
        page.click("#dbg_pause")
        still(page)
    finally:
        ctx.close()


def pw_ff_pick(browser, base, problems, r):
    """Debian booting at full speed with the count off: a slower speed and
    full again, both picked on the fast-forward to the kernel entry, change
    nothing: the JIT runs on from the entry, with no word of another run."""
    tag = "a speed picked on the fast-forward"
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        page = ctx.new_page()
        page.goto(f"{base}/index.html?kernel={DEBIAN}&speed=full&count=0")
        on_way = "!!(window.MKB && MKB.stepper) && MKB.ffActive && MKB.stepper.sinceEntry < 0 && MKB.stepper.steps > 1.5e6"
        if not wait_for(lambda: page.evaluate(on_way), 120, 0.02):
            problems.append(f"{tag}: no fast-forward seen")
            return
        show_tab(page, "machine")
        page.select_option("#dbg_speed", "1000")
        page.select_option("#dbg_speed", "full")
        r["picked at"] = page.evaluate("[MKB.stepper.steps, MKB.stepper.sinceEntry]")
        if r["picked at"][1] >= 0:
            problems.append(f"{tag}: the entry was reached before the picks: {r['picked at']}")
            return
        wait_for(lambda: page.evaluate("MKB.stepper.sinceEntry >= 0 && !MKB.ffActive && MKB.runState !== 'paused'"), 300, 0.1)
        page.wait_for_timeout(1500)
        said = page.inner_text("#count_info")
        r["past the entry"] = [page.evaluate("MKB.runState"), said[:300]]
        if page.evaluate("MKB.runState") != "jit" or ANOTHER in said:
            problems.append(f"{tag}: past the entry: {r['past the entry']}")
        page.click("#dbg_pause")
        still(page)
    finally:
        ctx.close()


def pw_initrd_back(browser, base, shots, problems, r):
    """Debian+initrd as a person runs it (item 3): a first visit (1k/s, the
    count on) where full speed is picked and the count switched off while it
    boots, and paused at the reset vector, the same, Continue. The page steps
    both from the entry to the prompt; Step back 1 there takes under 10 s.
    The first has the fast-forward to the entry, the second steps from the
    reset vector: the same machine at the prompt, but for the IRQ0 count.
    That is the number of raises (A3k), 30,808 with the fast-forward, whose
    JIT slices run over four timer periods, and 30,812 stepped: exact, shown,
    and the same as a hook on every raise counts (RAISES_JS)."""
    jscov.hold()  # the stepped boot: these pages without coverage
    try:
        ends = [initrd_back(browser, base, shots, problems, r, way) for way in ("live", "paused")]
    finally:
        jscov.release()
    if all(ends):
        same_run({**ends[0], "irq0": 0}, {**ends[1], "irq0": 0}, problems, "Debian+initrd at its prompt, fast-forward against stepped")
        for way, end, want in zip(("live", "paused"), ends, (30808, 30812)):
            if end["irq0"] != want or end["raised"] != want or f"IRQ0 ×{want:,}" not in end["line"]:
                problems.append(f"Debian+initrd at its prompt ({way}): {end['irq0']:,} counted, {end['line']!r}, a hook counted "
                                f"{end['raised']:,} raises, want {want:,}")


def initrd_back(browser, base, shots, problems, r, way):
    tag = f"Debian+initrd stepped to the prompt ({way})"
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.add_init_script(RAISES_JS)
    try:
        page = ctx.new_page()
        t0 = time.monotonic()
        if way == "paused":
            boot_paused(page, base, INITRD)
        else:
            page.goto(f"{base}/index.html?kernel={INITRD}")
            page.wait_for_function("(n) => window.MKB && MKB.stepper && MKB.image && MKB.image.name === n", arg=INITRD, timeout=300000)
            page.wait_for_timeout(1500)
            show_tab(page, "machine")
            r["live: at the start"] = [page.input_value("#dbg_speed"), page.is_checked("#count")]
            page.uncheck("#count")
        pick(page, "full")
        if way == "paused":
            page.click("#dbg_continue")
            time.sleep(1)
        at_prompt = "!!(MKB.stepper && MKB.stepper.prompt) && MKB.runState === 'paused' && !MKB.REV.busy"
        if not wait_for(lambda: page.evaluate(at_prompt), 2400, 1) or not still(page):
            problems.append(f"{tag}: no stop at the prompt: {page.evaluate('[MKB.runState, MKB.stepper.steps]')}")
            return None
        end = {**page.evaluate(STATE_JS), "line": page.text_content("#vclock"), "raised": page.evaluate(TRUE_IRQ0_JS)["raised"]}
        r[f"{way}: state"] = {k: end[k] for k in ("steps", "ram", "irq0", "clock")}
        n = steps(page)
        r[f"{way}: prompt"] = [n, f"{round(time.monotonic() - t0)} s", page.inner_text("#entry_info")[:120]]
        r[f"{way}: checkpoints"] = page.evaluate("MKB.REV.cps.map((c) => [c.steps, c.full, c.stored])")
        page.screenshot(path=str(shots / f"pickway-initrd-prompt-{way}.png"))
        if not page.is_enabled("#dbg_back"):
            problems.append(f"{tag}: Step back is off at the prompt ({n:,}): {page.get_attribute('#dbg_back', 'title')!r}")
            return end
        at_stop = page.evaluate(REV_STATE_JS)
        show_tab(page, "machine")
        wall, ms, text, st = rev_click(page, "#dbg_back", False, 300)
        r[f"{way}: back 1"] = {"wall_ms": wall, "page_ms": ms, "status": text[:300], "at": steps(page)}
        page.screenshot(path=str(shots / f"pickway-initrd-back-{way}.png"))
        want = n - 2 if STI_NOTE in text else n - 1
        if st != "done" or steps(page) != want:
            problems.append(f"{tag}: Step back 1 from {n:,}: {st} at {steps(page):,} (want {want:,}): {text[:300]!r}")
        if wall > BACK_MS:
            problems.append(f"{tag}: Step back 1 took {wall} ms")
        # Forward again by the Step button: the machine as it was at the prompt.
        page.click("#dbg_step")
        wait_for(lambda: steps(page) == n, 60, 0.1)
        still(page)
        again = page.evaluate(REV_STATE_JS)
        r[f"{way}: forward again"] = {k: again[k] for k in ("steps", "irq0", "clock")}
        for k in REV_SAME:
            if again[k] != at_stop[k]:
                problems.append(f"{tag}: Step forward to {n:,} again: {k} {str(again[k])[:120]}, at the prompt {str(at_stop[k])[:120]}")
        return end
    finally:
        ctx.close()


def open_sheet(page, phone):
    """The Source tab's tree, then kernel/exit.c's row: the Source panel."""
    show_tab(page, "source")
    wait_for(lambda: page.get_attribute("#cov_tree", "data-state") == "ok", 120)
    sel = '#cov_tree .covrow[data-kind="file"][data-path="kernel/exit.c"] .covname'
    page.fill("#cov_filter", "exit.c")
    page.wait_for_timeout(300)
    page.locator(sel).scroll_into_view_if_needed()
    page.locator(sel).tap() if phone else page.click(sel)
    return wait_for(lambda: page.evaluate(SHEET_JS) and page.get_attribute("#src_body", "data-state") == "ok", 60)


def ended(page, base, kernel=MINI):
    page.goto(f"{base}/index.html?kernel={kernel}&speed=full")
    page.wait_for_function("() => !!(window.MKB && MKB.stepper && MKB.stepper.end) && MKB.runState === 'paused'", timeout=180000)
    still(page)


def pw_tree(browser, base, shots, problems, r):
    """The Source tab's coverage tree beside the Source panel (844x390, a
    phone turned sideways and a desktop window) and above the sheet (390):
    its columns fit, the names keep their width (item 5)."""
    tag = "the coverage tree"
    sizes = (("844x390 phone", dict(PHONE, viewport={"width": 844, "height": 390}), True),
             ("844x390", dict(viewport={"width": 844, "height": 390}), False),
             ("390", PHONE, True), ("1280", dict(viewport={"width": 1280, "height": 900}), False))
    for scheme in ("light", "dark"):
        for name, kw, phone in sizes:
            ctx = browser.new_context(color_scheme=scheme, **kw)
            try:
                page = ctx.new_page()
                ended(page, base)
                if not open_sheet(page, phone):
                    problems.append(f"{tag} {name} {scheme}: the Source panel did not open on kernel/exit.c")
                    continue
                page.fill("#cov_filter", "")
                page.wait_for_timeout(500)
                show_tab(page, "source")
                # The tree's header under the tabs, for the screenshot.
                page.evaluate("""() => { const t = document.getElementById('cov_tree').getBoundingClientRect(),
                  bar = document.querySelector('.tabbar').getBoundingClientRect(); window.scrollBy(0, t.top - bar.bottom - 8); }""")
                page.wait_for_timeout(300)
                t = page.evaluate(TREE_JS)
                r[f"{name} {scheme}"] = t
                page.screenshot(path=str(shots / f"pickway-tree-{name.replace(' ', '-')}-{scheme}.png"))
                if not t:
                    problems.append(f"{tag} {name} {scheme}: not shown")
                    continue
                # The header's "file or function" on one or two lines; a
                # name column of at least 4rem (64 px).
                if t["sw"] > t["cw"] + 1 or t["head"][1] > 40 or (t["name"] is not None and t["name"] < 64):
                    problems.append(f"{tag} {name} {scheme}: content {t['sw']} px in a {t['cw']} px box, header name cell {t['head']}, "
                                    f"narrowest name {t['name']} px")
            finally:
                ctx.close()


def pw_bottom(browser, base, shots, problems, r):
    """The page's end with the Source panel open: at the bottom of the
    page no text is under the menu toggle, on the Machine tab and the
    others, at 390 (above the sheet) and 844x390 (beside the panel) (item
    6: the toggle sat over the build line's "· run" at 390)."""
    tag = "the page's end"
    sizes = (("390", PHONE, True), ("844x390", dict(viewport={"width": 844, "height": 390}), False))
    for scheme in ("light", "dark"):
        for name, kw, phone in sizes:
            ctx = browser.new_context(color_scheme=scheme, **kw)
            try:
                page = ctx.new_page()
                ended(page, base)
                if not open_sheet(page, phone):
                    problems.append(f"{tag} {name} {scheme}: the Source panel did not open on kernel/exit.c")
                    continue
                for t in ("machine", "source", "debugger", "snapshots", "settings"):
                    show_tab(page, t)
                    page.wait_for_timeout(400)
                    page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
                    page.wait_for_timeout(400)
                    hits = page.evaluate(UNDER_TOGGLE_JS)
                    r[f"{name} {scheme} {t}"] = hits[:4]
                    if t == "machine":
                        page.screenshot(path=str(shots / f"pickway-bottom-{name}-{scheme}.png"))
                    if hits:
                        problems.append(f"{tag} {name} {scheme} {t}: under the toggle at the bottom: {hits[:4]}")
            finally:
                ctx.close()


def suite_pickway(ctx):
    failed = False
    only = [x for x in os.environ.get("MKB_PICKWAY_ONLY", "").split(",") if x]
    cases = (("pw_pick_full", lambda p, r: pw_pick_full(ctx.browser, ctx.base, p, r)),
             ("pw_tree", lambda p, r: pw_tree(ctx.browser, ctx.base, ctx.shots, p, r)),
             ("pw_bottom", lambda p, r: pw_bottom(ctx.browser, ctx.base, ctx.shots, p, r)),
             ("pw_jit_pick", lambda p, r: pw_jit_pick(ctx.browser, ctx.base, p, r)),
             ("pw_ff_pick", lambda p, r: pw_ff_pick(ctx.browser, ctx.base, p, r)),
             ("pw_initrd_back", lambda p, r: pw_initrd_back(ctx.browser, ctx.base, ctx.shots, p, r)))
    for name, fn in cases:
        if only and name not in only:
            continue
        problems, r = [], {}
        t0 = time.monotonic()
        try:
            fn(problems, r)
        except Exception as e:  # noqa: BLE001 (the results so far are reported)
            problems.append(f"{type(e).__name__}: {str(e)[:600]}")
        failed |= report("pickway", problems, r, case=name, seconds=round(time.monotonic() - t0))
    return failed
