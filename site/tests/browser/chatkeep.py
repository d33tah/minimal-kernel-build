"""Browser test suite chatkeep (test_browser.py --suites): what keeps the chat's model on track, from the operator's
2026-12-28 dumps (C2d, track B). Against the local OpenAI-compatible server of chat_mock.py (no real service, no key):

- overlay (1280x720 light, 1280x900 light with the walkthrough, 1280x720 with it and then 900x720 and 780x1000, 390 dark): narrate's box never lies
  over the chat panel's header buttons (the operator: "nie zasłoń mi przycisku X w górnym prawym"), read from the DOM
  (the topmost element at each button's middle is that button) and from the page API's test hook (api.overlays()); on a
  wide screen neither the narration nor the walkthrough lies over the panel, nor the walkthrough over the narration; the
  boxes move when the window changes; the walkthrough closed, the panel has its height back; on a phone the panel (over
  them) fills the window, and folded by Peek leaves both boxes in sight and clear of its bar;
- peek (1280 light, 390 dark): the operator's "peek wygląda paskudnie": every text of the conversation sits on a
  near-opaque surface, the page behind stays blurred (also as a tint while the model's marks are on the page) and the
  contrast holds; Peek folds the panel to its header bar (and the status line) where it was, the page under it is
  clickable, Peek again or Esc unfolds it at the same scroll position; short transition, none with reduced motion.

chatkeepb.py has the rest: the harness (repeats, task and plan, shortened history, the footer) and the tour.
"""

import time

from playwright.sync_api import Error as PlaywrightError

from tests.browser.common import report
from tests.browser.chat import chat_state, new_page, boot, press, open_chat, use_custom, ask, done
from tests.browser.chatuxb import CONTRAST_JS
from tests.browser.chattools import run_script

# Independent of the page API: the boxes' and the buttons' rectangles, and the topmost element at each button's middle.
GEOM_JS = """() => { const r = (e) => { if (!e || !e.getClientRects().length) return null; const b = e.getBoundingClientRect();
    return [b.left, b.top, b.right, b.bottom].map(Math.round); };
  const meets = (a, b) => !!a && !!b && a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
  const p = document.getElementById('chat_panel'), n = document.getElementById('mkb_narrate'), w = document.getElementById('mkb_walk');
  const btns = p && !p.hidden ? [...p.querySelectorAll('.chathead button')].filter((b) => b.getClientRects().length) : [];
  const hidden = btns.filter((b) => { const q = b.getBoundingClientRect(), e = document.elementFromPoint((q.left + q.right) / 2, (q.top + q.bottom) / 2);
    return !e || !b.contains(e); }).map((b) => b.id);
  const top = (e) => { const q = r(e); if (!q) return false; const x = document.elementFromPoint((q[0] + q[2]) / 2, Math.min(q[3] - 2, q[1] + 6));
    return !!x && e.contains(x); };
  return { vw: innerWidth, vh: innerHeight, panel: p && !p.hidden ? r(p) : null, narrate: r(n), walk: r(w), hidden,
    narrateOnTop: top(n), walkOnTop: top(w), narrateText: n ? n.textContent : '', squeezed: p ? p.style.maxHeight : '',
    narratePanel: meets(r(n), p && !p.hidden ? r(p) : null), walkPanel: meets(r(w), p && !p.hidden ? r(p) : null),
    walkNarrate: meets(r(n), r(w)) }; }"""
LAYOUT_JS = "async () => (await MKB.pageApi()).overlays()"

NARRATE = ("narrate", {"title": "Tour", "text": "Now I open hello_main: the box says what the model does while the chat stays open."})
WALK = ("present_path", {"from": "hello_main", "to": "put_line"})


def geom(page):
    return page.evaluate(GEOM_JS)


def check_clear(page, tag, problems, wide, r):
    """The chat's buttons on top, and on a wide screen no box over the panel nor the boxes over each other."""
    g, lay = geom(page), page.evaluate(LAYOUT_JS)
    r[tag] = {k: g[k] for k in ("panel", "narrate", "walk", "hidden")} | {"place": [(lay.get(x) or {}).get("place") for x in ("narrate", "walk")]}
    if g["hidden"]:
        problems.append(f"{tag}: the chat's buttons {g['hidden']} are covered: {g}")
    for x in ("narrate", "walk"):
        if lay.get(x) and lay[x].get("over_chat_buttons"):
            problems.append(f"{tag}: api.overlays() says the {x} lies over the chat's buttons: {lay[x]}")
    if wide:
        if g["narratePanel"] or g["walkPanel"] or g["walkNarrate"]:
            problems.append(f"{tag}: boxes over each other: narration/panel {g['narratePanel']}, walkthrough/panel {g['walkPanel']}, "
                            f"walkthrough/narration {g['walkNarrate']}: {g}")
        if (g["narrate"] and not g["narrateOnTop"]) or (g["walk"] and not g["walkOnTop"]):
            problems.append(f"{tag}: a box is not on top where it is: {g}")
        for x in ("narrate", "walk"):
            if lay.get(x) and (lay[x]["over_chat"] or lay[x]["under_chat"]):
                problems.append(f"{tag}: api.overlays() {x}: {lay[x]}")
    for x in ("narrate", "walk"):
        b = g[x]
        if b and (b[0] < 0 or b[1] < 0 or b[2] > g["vw"] or b[3] > g["vh"]):
            problems.append(f"{tag}: the {x} {b} runs out of the window {g['vw']}x{g['vh']}")
    return g, lay


def keep_overlay(ctx, mock, size, walk, phone=False, scheme="light"):
    tag = f"{size} {scheme}" + (" walkthrough" if walk else "")
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=phone, scheme=scheme, errors=errors)
    try:
        if not phone:
            w, h = (int(x) for x in size.split("x"))
            page.set_viewport_size({"width": w, "height": h})
        if not boot(ctx, page, problems, tag):
            return report(f"chatkeep overlay {tag}", problems, r)
        open_chat(page, phone)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools", phone)
        reqs, ended = run_script(page, mock, "ov", [[NARRATE] + ([WALK] if walk else [])], None, phone=phone)
        if not ended or len(reqs) != 2:
            problems.append(f"{tag}: the script did not end ({len(reqs)} requests)")
        if not geom(page)["narrateText"].startswith("Tour Now I open hello_main"):
            problems.append(f"{tag}: no narration shown: {geom(page)}")
        g, lay = check_clear(page, tag, problems, not phone, r)
        if phone:
            if g["panel"] != [0, 0, g["vw"], g["vh"]] or not (lay["narrate"] or {}).get("under_chat"):
                problems.append(f"390: the panel should fill the window, the narration under it: {g} {lay['narrate']}")
            # Folded by Peek: its bar at the top, both boxes in sight below it.
            press(page, "#chat_peek", phone)
            time.sleep(0.5)
            g, lay = check_clear(page, f"{tag} Peek", problems, True, r)
            if not g["panel"] or g["panel"][3] > 140:
                problems.append(f"390 Peek: the panel is not folded to its bar: {g['panel']}")
            page.screenshot(path=str(ctx.shots / f"chatkeep-390-{scheme}-peek-boxes.png"))
            press(page, "#chat_peek", phone)
        else:
            page.screenshot(path=str(ctx.shots / f"chatkeep-{size}-{scheme}{'-walk' if walk else ''}.png"))
            if walk and not g["squeezed"] and size == "1280x720":
                r["note"] = "the walkthrough found room without making the chat shorter"
            # Another window size: the boxes move with it (the page watches the window, the panel and the boxes).
            page.set_viewport_size({"width": 1100, "height": 640})
            time.sleep(0.4)
            check_clear(page, f"{tag} then 1100x640", problems, True, r)
            page.set_viewport_size({"width": int(size.split("x")[0]), "height": int(size.split("x")[1])})
            time.sleep(0.4)
            # The chat closed and opened again: the boxes go back to their places, then clear of the panel again.
            press(page, "#chat_close", phone)
            time.sleep(0.4)
            g2 = geom(page)
            if walk and g2["squeezed"]:
                problems.append(f"{tag}: the chat closed, its panel still made shorter: {g2['squeezed']}")
            open_chat(page, phone)
            time.sleep(0.4)
            check_clear(page, f"{tag} reopened", problems, True, r)
            if walk and size == "1280x720":
                # The Source panel closed, the chat back at the right: a 900-wide window leaves room left of it for a
                # narrower walkthrough, a tall 780-wide one room above it (the walkthrough is 384 wide).
                page.click("#src_close")
                for wh, want in (((900, 720), "narrower"), ((780, 1000), "above the chat")):
                    page.set_viewport_size({"width": wh[0], "height": wh[1]})
                    time.sleep(0.4)
                    g3, lay3 = check_clear(page, f"{tag} {wh[0]}x{wh[1]} no Source", problems, True, r)
                    if want not in ((lay3.get("walk") or {}).get("place") or ""):
                        problems.append(f"{tag} {wh[0]}x{wh[1]}: the walkthrough is not {want}: {lay3.get('walk')}")
                page.set_viewport_size({"width": 1280, "height": 720})
            if walk:
                page.evaluate("async () => (await MKB.pageApi()).walkthrough({ close: true })")
                time.sleep(0.3)
                if geom(page)["squeezed"]:
                    problems.append(f"{tag}: the walkthrough closed, the chat's panel still shorter: {geom(page)['squeezed']}")
    except PlaywrightError as e:
        problems.append(f"{tag}: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report(f"chatkeep overlay {tag}", problems, r)


# The panel's surfaces: each message's own background (its alpha), the log's and the panel's backdrop.
SURF_JS = """() => { const a = (c) => { const m = c.match(/rgba?\\(([^)]+)\\)/); if (!m) return 0; const v = m[1].split(/[ ,\\/]+/).filter(Boolean);
    return v.length > 3 ? Number(v[3]) : 1; };
  const p = document.getElementById('chat_panel'), log = document.getElementById('chat_log');
  const msgs = [...p.querySelectorAll('#chat_log > li')].filter((e) => e.getClientRects().length)
    .map((e) => [e.dataset.role || e.className, a(getComputedStyle(e).backgroundColor)]);
  const pr = p.getBoundingClientRect(), hd = p.querySelector('.chathead').getBoundingClientRect();
  return { msgs, blur: getComputedStyle(p).backdropFilter, alpha: a(getComputedStyle(p).backgroundColor),
    logShown: !!log && log.checkVisibility(), formShown: !!p.querySelector('.chatform') && p.querySelector('.chatform').checkVisibility(),
    panel: [pr.left, pr.top, pr.right, pr.bottom].map(Math.round), head: [hd.left, hd.top, hd.right, hd.bottom].map(Math.round),
    scroll: log ? Math.round(log.scrollTop) : -1, mask: log ? getComputedStyle(log).maskImage || getComputedStyle(log).webkitMaskImage : '',
    anim: getComputedStyle(p).animationName, pressed: document.getElementById('chat_peek').getAttribute('aria-pressed') }; }"""
# What lies at a point: inside the chat's panel or the page.
AT_JS = "([x, y]) => { const e = document.elementFromPoint(x, y); return e ? (e.closest('#chat_panel') ? 'chat' : e.id || e.tagName) : null; }"
MARK_SCRIPT = [[("highlight", {"selector": "#screen_container", "note": "the screen"}), ("run_js", {"code": "return 'x'.repeat(1200);"})]]


def keep_peek(ctx, mock, phone, scheme, motion="no-preference"):
    tag = ("390 " if phone else "1280 ") + scheme + (" reduced motion" if motion == "reduce" else "")
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=phone, scheme=scheme, errors=errors, reduced_motion=motion)
    s = lambda: page.evaluate(SURF_JS)  # noqa: E731
    try:
        if not boot(ctx, page, problems, tag):
            return report(f"chatkeep peek {tag}", problems, r)
        open_chat(page, phone)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools", phone)
        for q in ("first question", "second question"):
            ask(page, q, phone)
            done(page)
        mock.scripts["pk"] = MARK_SCRIPT
        run_script(page, mock, "pk", MARK_SCRIPT, None, phone=phone)
        ask(page, "forbid it", phone)
        done(page)
        if not phone:
            page.mouse.move(5, 5)
            time.sleep(0.4)
        st = s()
        r["surfaces"] = st["msgs"]
        thin = [m for m in st["msgs"] if m[1] < 0.9]
        if thin or len(st["msgs"]) < 8:
            problems.append(f"{tag}: texts on see-through surfaces (alpha < 0.9): {thin} of {len(st['msgs'])}")
        if "blur" not in st["blur"] or "gradient" not in st["mask"]:
            problems.append(f"{tag}: the page behind is not blurred ({st['blur']!r}) or the log has no faded edge ({st['mask'][:60]!r})")
        k = page.evaluate(CONTRAST_JS)
        r["contrast"] = round(k["min"], 2)
        if k["min"] < 4.5:
            problems.append(f"{tag}: contrast {k['min']:.2f} at {k['worst']!r}")
        if not phone:
            page.screenshot(path=str(ctx.shots / f"chatkeep-1280-{scheme}-marks-tint.png"))
        # Scrolled up to the middle, then Peek: folded to the bar where it was, the page under the log free.
        page.evaluate("() => { const l = document.getElementById('chat_log'); l.scrollTop = Math.round((l.scrollHeight - l.clientHeight) / 2); }")
        time.sleep(0.2)
        before = s()
        page.screenshot(path=str(ctx.shots / f"chatkeep-{tag.replace(' ', '-')}-peek-before.png"))
        mid = [(before["panel"][0] + before["panel"][2]) // 2, (before["panel"][1] + before["panel"][3]) // 2]
        press(page, "#chat_peek", phone)
        time.sleep(0.4)
        folded = s()
        r["fold"] = {k2: folded[k2] for k2 in ("panel", "head", "logShown", "formShown", "anim", "pressed")} | {"was": before["panel"]}
        if folded["logShown"] or folded["formShown"] or folded["pressed"] != "true" or folded["panel"][3] - folded["panel"][1] > 130:
            problems.append(f"{tag}: Peek does not fold the panel to its bar: {r['fold']}")
        if abs(folded["panel"][1] - before["panel"][1]) > 1 or folded["head"][2] != before["head"][2]:
            problems.append(f"{tag}: the folded bar moved: {before['panel']} -> {folded['panel']}")
        at = page.evaluate(AT_JS, mid)
        r["under"] = at
        if at in (None, "chat"):
            problems.append(f"{tag}: folded, the page under the panel's middle is not free: {at}")
        page.screenshot(path=str(ctx.shots / f"chatkeep-{tag.replace(' ', '-')}-peek-folded.png"))
        # Esc unfolds it at the same scroll position (the focus is on Peek, in the panel).
        page.focus("#chat_peek")
        page.keyboard.press("Escape")
        time.sleep(0.3)
        back = s()
        r["back"] = [back["scroll"], before["scroll"], back["logShown"], chat_state(page)["open"]]
        if not back["logShown"] or abs(back["scroll"] - before["scroll"]) > 2 or not chat_state(page)["open"] or back["pressed"] != "false":
            problems.append(f"{tag}: Esc after Peek: scroll {back['scroll']} (was {before['scroll']}), log shown {back['logShown']}, "
                            f"open {chat_state(page)['open']}")
        # A second click: folded and back again.
        press(page, "#chat_peek", phone)
        time.sleep(0.3)
        press(page, "#chat_peek", phone)
        time.sleep(0.3)
        again = s()
        if not again["logShown"] or abs(again["scroll"] - before["scroll"]) > 2:
            problems.append(f"{tag}: Peek twice: scroll {again['scroll']} (was {before['scroll']}), log shown {again['logShown']}")
        # The animation: short, none with reduced motion.
        press(page, "#chat_peek", phone)
        anim = page.evaluate("() => { const p = document.getElementById('chat_panel'), cs = getComputedStyle(p); "
                             "return [cs.animationName, parseFloat(cs.animationDuration)]; }")
        r["anim"] = anim
        if motion == "reduce" and anim[0] != "none":
            problems.append(f"{tag}: an animation with reduced motion: {anim}")
        if motion != "reduce" and (anim[0] != "chatfold" or not 0 < anim[1] <= 0.25):
            problems.append(f"{tag}: Peek's transition: {anim}")
        press(page, "#chat_peek", phone)
    except PlaywrightError as e:
        problems.append(f"{tag}: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report(f"chatkeep peek {tag}", problems, r)


def suite_chatkeep(ctx):
    from tests.browser.chat_mock import MockServer
    from tests.browser.chatkeepb import cases_b
    mock = MockServer()
    failed = False
    cases = [("chatkeep overlay 1280x720", lambda: keep_overlay(ctx, mock, "1280x720", False)),
             ("chatkeep overlay 1280x720 walkthrough", lambda: keep_overlay(ctx, mock, "1280x720", True)),
             ("chatkeep overlay 1280x900 walkthrough", lambda: keep_overlay(ctx, mock, "1280x900", True)),
             ("chatkeep overlay 390 dark", lambda: keep_overlay(ctx, mock, "390", True, phone=True, scheme="dark")),
             ("chatkeep peek 1280 light", lambda: keep_peek(ctx, mock, False, "light")),
             ("chatkeep peek 390 dark", lambda: keep_peek(ctx, mock, True, "dark")),
             ("chatkeep peek reduced motion", lambda: keep_peek(ctx, mock, False, "light", "reduce"))] + cases_b(ctx, mock)
    try:
        for name, case in cases:
            try:
                failed |= bool(case())
            except PlaywrightError as e:
                failed |= report(name, [f"stopped by an error: {str(e)[:400]}"])
    finally:
        mock.shutdown()
    return failed
