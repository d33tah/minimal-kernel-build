"""Browser test suite chat (test_browser.py --suites): the AI chat panel (C1).

The operator: a chat button at the bottom right next to the menu toggle;
an OpenAI-compatible API picked from presets (OpenRouter, Refuseless and
the other popular services) or a typed URL, with an API key, both
remembered. Against the local mock server of chat_mock.py (another port,
so the requests are cross-origin and CORS applies; no real service, no real
key). The checks read the page's DOM, localStorage and the requests the
mock server and the browser saw:

- lazy: chat.js and chat.css are not fetched at boot (hello booted to
  "Still alive" first); a first click whose chat.js fails to load says so
  on the button and a second click loads it; the button sits right above
  the menu toggle in its column, with the Source panel or sheet open too;
- settings: the eleven presets; the Custom URL's address, key and model
  and another preset's key kept per preset across a reload; Load models
  fills the model list (sorted, Gemini's models/ prefix dropped); Forget
  key removes the key from the field and from localStorage;
- stream (1280 light and 390 dark): an answer arrives in pieces (seen part
  way, Send turned into Queue beside a Stop button) and ends rendered as Markdown (bold, code,
  list, code block, table), the request had the key, the model, stream:
  true, the system message and the earlier messages; Stop ends a slow
  answer (its text kept, "Stopped.", the server saw the connection close)
  and one that has not started; 401, 403 (with the hint), no CORS headers
  and an unreachable port each give their error line; Clear; Esc closes
  the panel and gives the button the focus; the panel fits the window
  (the whole screen on a phone) and leaves the buttons free on a desktop;
- keys: a key is sent only to its own service: the OpenRouter and
  Anthropic presets (their real addresses, answered by a route in the
  browser) get their own key (Anthropic also as x-api-key with its browser
  header), and no request anywhere carries another service's key.
"""

import json
import time

from playwright.sync_api import Error as PlaywrightError

from tests.browser.common import gate_on_screen, PHONE, report, wait_for
from tests.browser.chat_mock import MockServer, MODELS

PRESET_NAMES = ["OpenRouter", "Refuseless", "OpenAI", "Anthropic", "Gemini (OpenAI-compatible)", "Groq", "Mistral", "DeepSeek",
                "xAI", "Together", "Custom URL"]

CHAT_JS = """() => { const p = document.getElementById('chat_panel'), b = document.getElementById('chat_open');
  const t = document.getElementById('runbadge_toggle'), rect = (e) => { const r = e.getBoundingClientRect();
    return [r.left, r.top, r.right, r.bottom].map((v) => Math.round(v)); };
  // An answer's text without its token line (C2c), which chatux reads on its own.
  const text = (m) => { const t = m.innerText.trim(), u = m.querySelector(':scope > .chatusage');
    return u && t.endsWith(u.innerText.trim()) ? t.slice(0, t.length - u.innerText.trim().length).trim() : t; };
  const msgs = p ? [...p.querySelectorAll('.chatmsg[data-role]')].map((m) => ({ role: m.dataset.role, done: m.dataset.done || '',
    text: text(m), html: m.innerHTML })) : [];
  const on = (e) => !!e && e.getClientRects().length > 0;
  const send = document.getElementById('chat_send'), stop = document.getElementById('chat_stop');
  const res = performance.getEntriesByType('resource').map((e) => e.name.split('?')[0].split('/').pop());
  return { loaded: res.filter((n) => /^chat|^store\\.js$/.test(n)), open: on(p), view: p ? p.dataset.view : '', busy: p ? p.dataset.busy : '',
    msgs, send: send ? send.textContent : '', stop: stop ? stop.textContent : '', button: rect(b), toggle: rect(t), panel: on(p) ? rect(p) : null,
    expanded: b.getAttribute('aria-expanded'), state: b.dataset.state || '', title: b.title, vw: innerWidth, vh: innerHeight,
    hscroll: document.documentElement.scrollWidth > innerWidth + 1, focus: document.activeElement ? document.activeElement.id : '',
    note: (document.getElementById('chat_note') || {}).textContent || '',
    topAtButton: (() => { const r = b.getBoundingClientRect(), e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return !!e && !!e.closest('#chat_open'); })(),
    controlsOut: on(p) ? [...p.querySelectorAll('button, input, select, textarea')].filter(on).filter((e) => {
      const r = e.getBoundingClientRect(), q = p.getBoundingClientRect();
      return r.left < q.left - 0.5 || r.right > q.right + 0.5 || r.top < q.top - 0.5 || r.bottom > q.bottom + 0.5; }).map((e) => e.id) : [],
    stored: localStorage.getItem('mkb-chat') || '' }; }"""


def chat_state(page):
    return page.evaluate(CHAT_JS)


def new_page(ctx, phone=False, scheme="light", errors=None, **kw):
    c = ctx.browser.new_context(**(PHONE if phone else {"viewport": {"width": 1280, "height": 900}}), color_scheme=scheme, **kw)
    page = c.new_page()
    if errors is not None:
        page.on("pageerror", lambda e: errors.append(str(e)[:200]))
    return c, page


def boot(ctx, page, problems, tag):
    page.goto(f"{ctx.base}/index.html?kernel=hello")
    if not wait_for(lambda: gate_on_screen(page), 120):
        problems.append(f"{tag}: hello did not boot")
        return False
    return True


def press(page, sel, phone):
    if phone:
        page.tap(sel)
    else:
        page.click(sel)


def open_chat(page, phone=False):
    press(page, "#chat_open", phone)
    return wait_for(lambda: chat_state(page)["open"], 15)


def settings(page, phone=False):
    if chat_state(page)["view"] != "settings":
        press(page, "#chat_setup", phone)
        page.wait_for_selector("#chat_preset", timeout=5000)


def use_custom(page, url, key, model, phone=False):
    settings(page, phone)
    page.select_option("#chat_preset", "custom")
    page.fill("#chat_url", url)
    page.fill("#chat_key", key)
    page.fill("#chat_model", model)
    press(page, "#chat_done", phone)
    page.wait_for_selector("#chat_text", timeout=5000)


def ask(page, text, phone=False):
    page.fill("#chat_text", text)
    press(page, "#chat_send", phone)


def last(page, role="assistant"):
    m = [x for x in chat_state(page)["msgs"] if x["role"] == role]
    return m[-1] if m else None


def done(page, timeout=30):
    return wait_for(lambda: chat_state(page)["busy"] == "0" and last(page) is not None or bool(last(page, "error")), timeout)


# The Settings view scrolls (its fields are taller than a short desktop panel). A control is fine when it can
# be scrolled fully into the panel and clear of the Done bar: this walks each control, scrolls it into view
# inside .chatsetfields and reports the ones that stay out (sideways out of the panel, or not fully above the
# Done bar once scrolled to). scrollTop and the window scroll are restored so the view is left as it was.
SETTINGS_REACH_JS = """() => {
  const p = document.getElementById('chat_panel'), sc = p.querySelector('.chatsetfields'), bar = p.querySelector('.chatdonebar');
  const q = p.getBoundingClientRect(), barTop = bar ? bar.getBoundingClientRect().top : q.bottom;
  const on = (e) => e.getClientRects().length > 0, bad = [], save = sc ? sc.scrollTop : 0, winY = window.scrollY;
  for (const e of [...p.querySelectorAll('button, input, select, textarea')].filter(on)) {
    let r = e.getBoundingClientRect();
    if (r.left < q.left - 0.5 || r.right > q.right + 0.5) { bad.push(e.id || e.className); continue; }
    if (sc && sc.contains(e)) {
      e.scrollIntoView({ block: 'nearest' });
      r = e.getBoundingClientRect();
      const top = sc.getBoundingClientRect().top;
      if (r.top < top - 0.5 || r.bottom > barTop + 0.5 || r.bottom > q.bottom + 0.5) bad.push(e.id || e.className);
    } else if (r.top < q.top - 0.5 || r.bottom > q.bottom + 0.5) {
      bad.push(e.id || e.className);
    }
  }
  if (sc) sc.scrollTop = save;
  window.scrollTo(0, winY);
  return bad; }"""


def settings_reach(page):
    return page.evaluate(SETTINGS_REACH_JS)


def layout_check(st, tag, phone, problems, page=None):
    """The panel inside the window (the whole of it on a phone), its controls inside the panel, no sideways
    scroll; on a desktop the chat button and the menu toggle are left free (not under the panel). In the
    Settings view (page given) the controls may scroll, so each is scrolled into view and must land inside the
    panel, clear of the Done bar (settings_reach), not merely sit there at rest."""
    vw, vh, p = st["vw"], st["vh"], st["panel"]
    if not p:
        problems.append(f"{tag}: the panel is not shown")
        return
    if phone and p != [0, 0, vw, vh]:
        problems.append(f"{tag}: on a phone the panel should fill the window {vw}x{vh}, it is {p}")
    if p[0] < 0 or p[1] < 0 or p[2] > vw or p[3] > vh:
        problems.append(f"{tag}: the panel {p} runs out of the window {vw}x{vh}")
    out = settings_reach(page) if page is not None and st["view"] == "settings" else st["controlsOut"]
    if out:
        problems.append(f"{tag}: controls outside the panel: {out}")
    if st["hscroll"]:
        problems.append(f"{tag}: the page scrolls sideways")
    if not phone:
        for what in ("button", "toggle"):
            b = st[what]
            if min(b[2], p[2]) > max(b[0], p[0]) and min(b[3], p[3]) > max(b[1], p[1]):
                problems.append(f"{tag}: the panel {p} covers the {what} {b}")
        if not st["topAtButton"]:
            problems.append(f"{tag}: the chat button cannot be clicked (something lies over it)")


def dock_check(st, tag, problems):
    """The chat button right above the menu toggle, in its column, both inside the window."""
    b, t = st["button"], st["toggle"]
    if abs(b[2] - t[2]) > 1 or not (0 < t[1] - b[3] <= 12):
        problems.append(f"{tag}: the chat button {b} is not right above the menu toggle {t}")
    if b[0] < 0 or b[2] > st["vw"] or b[1] < 0 or t[3] > st["vh"]:
        problems.append(f"{tag}: the buttons {b} {t} run out of the window {st['vw']}x{st['vh']}")
    if b[2] - b[0] < 40 or b[3] - b[1] < 40:
        problems.append(f"{tag}: the chat button is {b[2] - b[0]}x{b[3] - b[1]} px (want 40 or more each way)")
    if not st["topAtButton"]:
        problems.append(f"{tag}: something lies over the chat button")


END_JS = """() => { window.scrollTo(0, document.documentElement.scrollHeight); const b = document.body, cs = getComputedStyle(b);
  const end = b.getBoundingClientRect().bottom - parseFloat(cs.paddingBottom) - parseFloat(cs.borderBottomWidth);
  return [Math.round(end), Math.round(document.getElementById('chat_open').getBoundingClientRect().top)]; }"""


def end_check(page, tag, problems):
    """Scrolled to its end, the page's last line ends above the chat button: the room the page keeps below
    its end covers the whole column (both buttons), so nothing at the end stays under the chat button (the
    types suite's last watch's x at 1280x1000 did, with the 60 px the toggle alone needs)."""
    end, top = page.evaluate(END_JS)
    if end > top + 1:
        problems.append(f"{tag}: scrolled to its end, the page ends at y={end}, under the chat button (top {top})")
    page.evaluate("window.scrollTo(0, 0)")
    return [end, top]


def chat_lazy(ctx, mock):
    problems, r, errors = [], {}, []
    # Without the service worker: a request it answers never reaches the route that refuses chat.js below.
    c, page = new_page(ctx, errors=errors, service_workers="block")
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chat lazy", problems, r)
        st = chat_state(page)
        r["boot"] = {k: st[k] for k in ("loaded", "button", "toggle")}
        if st["loaded"] or page.evaluate("document.getElementById('chat_root').childElementCount"):
            problems.append(f"at boot: chat files fetched or the panel made before any click: {st['loaded']}")
        dock_check(st, "1280", problems)
        r["end 1280"] = end_check(page, "1280", problems)
        # The first click's chat.js does not load: the button says so; the next click loads it.
        fail = {"n": 0}

        def refuse(route):
            fail["n"] += 1
            route.abort()
        page.route("**/chat.js*", refuse)
        page.click("#chat_open")
        wait_for(lambda: chat_state(page)["state"] == "failed", 10)
        st = chat_state(page)
        r["failed"] = [st["state"], st["title"], fail["n"]]
        if st["state"] != "failed" or "could not be loaded" not in st["title"] or st["open"]:
            problems.append(f"chat.js refused: the button does not say so: {r['failed']}")
        page.unroute("**/chat.js*")
        if not open_chat(page):
            problems.append("the second click did not open the chat")
        st = chat_state(page)
        r["opened"] = {k: st[k] for k in ("loaded", "state", "view", "expanded", "focus", "panel")}
        # The chat's modules and style; the store class and React come from the bundle (no second store.js).
        want = {"chat.js", "chatapi.js", "chatpresets.js", "chatmd.js", "chatview.js", "chat.css"}
        if not want <= set(st["loaded"]) or "store.js" in st["loaded"] or st["state"] != "ready" or st["expanded"] != "true":
            problems.append(f"opened: {r['opened']}")
        if st["view"] != "settings" or st["focus"] != "chat_key":
            problems.append(f"nothing set yet: Settings should open on the missing key, it shows {st['view']!r}, focus {st['focus']!r}")
        if "OpenRouter API key" not in st["note"] and "OpenRouter" not in page.inner_text("#chat_panel"):
            problems.append(f"Settings does not say what is missing: {st['note']!r}")
        # The same click closes it; the machine is untouched by all this.
        page.click("#chat_open")
        if not wait_for(lambda: not chat_state(page)["open"], 5) or chat_state(page)["expanded"] != "false":
            problems.append("a second click did not close the panel")
        if not gate_on_screen(page):
            problems.append("the machine's screen lost its lines")
        # With the Source panel open the button moves left with the toggle.
        page.evaluate("(p) => MKB.openSourceFile(p)", "boot/hello.c")
        wait_for(lambda: page.get_attribute("#src_body", "data-state") == "ok", 30)
        time.sleep(0.5)
        st = chat_state(page)
        dock_check(st, "1280 Source panel open", problems)
        r["end 1280 Source panel"] = end_check(page, "1280 Source panel open", problems)
        if st["button"][2] > page.evaluate("document.getElementById('src_panel').getBoundingClientRect().left") + 1:
            problems.append(f"1280 Source panel open: the chat button {st['button']} is under the panel")
        open_chat(page)
        st = chat_state(page)
        layout_check(st, "1280 Source panel open", False, problems, page)
        sp = page.evaluate("document.getElementById('src_panel').getBoundingClientRect().left")
        if st["panel"] and st["panel"][2] > sp + 1:
            problems.append(f"1280 Source panel open: the chat panel {st['panel']} runs under the Source panel (left edge {sp})")
        page.screenshot(path=str(ctx.shots / "chat-1280-light-srcpanel.png"))
    finally:
        c.close()
    # The phone's Source sheet: the button above the toggle, both above the sheet.
    c, page = new_page(ctx, phone=True, scheme="dark", errors=errors)
    try:
        if boot(ctx, page, problems, "390"):
            dock_check(chat_state(page), "390", problems)
            r["end 390"] = end_check(page, "390", problems)
            page.evaluate("(p) => MKB.openSourceFile(p)", "boot/hello.c")
            wait_for(lambda: page.get_attribute("#src_body", "data-state") == "ok", 30)
            time.sleep(0.5)
            st = chat_state(page)
            dock_check(st, "390 Source sheet open", problems)
            r["end 390 Source sheet"] = end_check(page, "390 Source sheet open", problems)
            top = page.evaluate("document.getElementById('src_panel').getBoundingClientRect().top")
            if st["toggle"][3] > top + 1:
                problems.append(f"390 Source sheet open: the buttons {st['button']} {st['toggle']} are not above the sheet (top {top})")
            page.screenshot(path=str(ctx.shots / "chat-390-dark-sheet-buttons.png"))
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chat lazy", problems, r)


def chat_settings(ctx, mock):
    problems, r, errors = [], {}, []
    v1 = mock.base + "/v1"
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chat settings", problems, r)
        open_chat(page)
        names = page.eval_on_selector_all("#chat_preset option", "os => os.map((o) => o.textContent)")
        if names != PRESET_NAMES:
            problems.append(f"presets: {names}")
        url = page.input_value("#chat_url")
        ro = page.eval_on_selector("#chat_url", "e => e.readOnly")
        if url != "https://openrouter.ai/api/v1" or not ro or page.input_value("#chat_model") != "openrouter/auto":
            problems.append(f"OpenRouter: address {url!r} read-only {ro}, model {page.input_value('#chat_model')!r}")
        page.fill("#chat_key", "or-key-123")
        page.select_option("#chat_preset", "custom")
        if page.input_value("#chat_key") or page.input_value("#chat_url") or page.eval_on_selector("#chat_url", "e => e.readOnly"):
            problems.append("Custom URL: the key or address of another preset is shown, or the address is read-only")
        page.fill("#chat_url", v1 + "/")
        page.fill("#chat_key", "test-key-1")
        page.click("#chat_load")
        wait_for(lambda: page.locator("#chat_models [role=option]").count() == len(MODELS), 10)
        opts = page.eval_on_selector_all("#chat_models [role=option]", "os => os.map((o) => o.dataset.value)")
        r["models"] = [opts, chat_state(page)["note"]]
        if opts != ["mock-gem", "mock-large", "mock-small"] or "3 models" not in r["models"][1]:
            problems.append(f"Load models: {r['models']}")
        got = [e for e in mock.entries() if e["method"] == "GET" and e["path"] == "/v1/models"]
        if not got or got[-1]["headers"].get("Authorization") != "Bearer test-key-1":
            problems.append(f"/models was not asked with the Custom URL's key: {got[-1:]}")
        page.fill("#chat_model", "mock-large")
        page.select_option("#chat_preset", "groq")
        if page.locator("#chat_models [role=option]").count():
            problems.append("Groq shows the Custom URL's model list")
        page.select_option("#chat_preset", "openrouter")
        if page.input_value("#chat_key") != "or-key-123":
            problems.append(f"OpenRouter's key not kept while another preset was edited: {page.input_value('#chat_key')!r}")
        page.select_option("#chat_preset", "custom")
        # A reload keeps every service's fields and the preset picked last.
        page.reload()
        wait_for(lambda: gate_on_screen(page), 120)
        open_chat(page)
        settings(page)
        kept = [page.eval_on_selector("#chat_preset", "e => e.value"), page.input_value("#chat_url"), page.input_value("#chat_key"),
                page.input_value("#chat_model")]
        r["kept"] = kept
        if kept != ["custom", v1 + "/", "test-key-1", "mock-large"]:
            problems.append(f"after a reload: {kept}")
        page.select_option("#chat_preset", "openrouter")
        if page.input_value("#chat_key") != "or-key-123":
            problems.append(f"after a reload OpenRouter's key is {page.input_value('#chat_key')!r}")
        page.screenshot(path=str(ctx.shots / "chat-1280-light-presets.png"))
        page.click("#chat_forget")
        st = chat_state(page)
        r["forgot"] = [page.input_value("#chat_key"), st["note"]]
        if page.input_value("#chat_key") or "or-key-123" in st["stored"] or "forgotten" not in st["note"]:
            problems.append(f"Forget key: field {page.input_value('#chat_key')!r}, note {st['note']!r}, stored {st['stored'][:200]}")
        if "test-key-1" not in st["stored"]:
            problems.append("Forget key took the Custom URL's key too")
        if not page.eval_on_selector("#chat_forget", "e => e.disabled"):
            problems.append("Forget key still enabled with no key")
        page.reload()
        wait_for(lambda: gate_on_screen(page), 120)
        open_chat(page)
        settings(page)
        if page.input_value("#chat_key"):
            problems.append("after Forget key and a reload, the OpenRouter key is back")
        # A Load models that fails says why (no CORS headers).
        page.select_option("#chat_preset", "custom")
        page.fill("#chat_url", mock.base + "/nocors/v1")
        page.click("#chat_load")
        wait_for(lambda: "No answer" in chat_state(page)["note"], 10)
        r["nocors models"] = chat_state(page)["note"]
        if "(CORS)" not in r["nocors models"]:
            problems.append(f"Load models without CORS headers: {r['nocors models']!r}")
        page.fill("#chat_url", v1)
        page.fill("#chat_key", "bad-key")
        page.click("#chat_load")
        wait_for(lambda: "401" in chat_state(page)["note"], 10)
        if "refused the API key (401)" not in chat_state(page)["note"]:
            problems.append(f"Load models with a refused key: {chat_state(page)['note']!r}")
        page.fill("#chat_key", "test-key-1")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chat settings", problems, r)


def chat_stream(ctx, mock, phone, scheme):
    tag = ("390 " if phone else "1280 ") + scheme
    problems, r, errors = [], {}, []
    v1 = mock.base + "/v1"
    c, page = new_page(ctx, phone=phone, scheme=scheme, errors=errors)
    shot = lambda name: page.screenshot(path=str(ctx.shots / f"chat-{tag.replace(' ', '-')}-{name}.png"))  # noqa: E731
    try:
        if not boot(ctx, page, problems, tag):
            return report(f"chat stream {tag}", problems, r)
        open_chat(page, phone)
        use_custom(page, v1, "test-key-1", "mock-large", phone)
        st = chat_state(page)
        layout_check(st, tag + " empty", phone, problems)
        if st["focus"] != "chat_text":
            problems.append(f"{tag}: Done does not put the focus in the message box ({st['focus']!r})")
        n0 = len(mock.entries())
        ask(page, "What is **v86**?", phone)
        part = wait_for(lambda: (last(page) or {}).get("text", "").startswith("Here is"), 10, step=0.05)
        st = chat_state(page)
        r["part"] = [st["busy"], st["send"], st["stop"], (last(page) or {}).get("text", "")[:60]]
        if not part or st["busy"] != "1" or st["send"] != "Queue" or st["stop"] != "Stop" or "You asked" in r["part"][3]:
            problems.append(f"{tag}: no answer seen part way while it streams: {r['part']}")
        shot("streaming")
        if not done(page):
            problems.append(f"{tag}: the answer did not end")
        a = last(page)
        r["answer"] = a and a["text"][-80:]
        html = a["html"] if a else ""
        for want in ("<strong>bold</strong>", "<code>code</code>", "<li>first item</li>", '<pre class="chatcode"><code data-lang="c">',
                     "<th>Name</th>", "<td>0x1</td>", "<h5>A heading</h5>", "<blockquote><p>a quote</p></blockquote>", "<hr>",
                     "<li>one<br>continued</li>", "<del>old</del>", "<em>new</em>", 'href="https://example.com/doc"', ">the docs</a>",
                     'href="https://example.org/x"', 'target="_blank"', "[no](javascript:alert(1))"):
            if want not in html:
                problems.append(f"{tag}: the answer lacks {want}: {html[:300]}")
        if "You asked: What is v86?; earlier messages: 0" not in (a or {}).get("text", "") or "<strong>v86</strong>" not in html:
            problems.append(f"{tag}: the answer's end: {r['answer']!r}")
        q = [e for e in mock.entries()[n0:] if e["method"] == "POST"]
        body = q[0]["body"] if q else {}
        msgs = body.get("messages") or []
        r["request"] = [body.get("model"), body.get("stream"), [m["role"] for m in msgs]]
        if (not q or q[0]["headers"].get("Authorization") != "Bearer test-key-1" or body.get("model") != "mock-large" or
                body.get("stream") is not True or [m["role"] for m in msgs] != ["system", "user"] or
                msgs[-1]["content"] != "What is **v86**?" or "Kernel in the browser" not in msgs[0]["content"]):
            problems.append(f"{tag}: the request: {q[:1]}")
        if any(e["method"] == "OPTIONS" for e in mock.entries()[n0:]) is False:
            problems.append(f"{tag}: no CORS preflight reached the mock server (is it cross-origin?)")
        user = last(page, "user")
        if not user or user["text"] != "What is **v86**?" or "<strong>" in user["html"]:
            problems.append(f"{tag}: the question is not shown as typed: {user}")
        layout_check(chat_state(page), tag + " answered", phone, problems)
        shot("answered")
        # A second question carries the first one and its answer.
        ask(page, "And the second?", phone)
        done(page)
        if "earlier messages: 2" not in (last(page) or {}).get("text", ""):
            problems.append(f"{tag}: the second question went without the conversation: {(last(page) or {}).get('text', '')[-60:]!r}")
        # Stop during a slow answer: its text stays, marked stopped; the server saw the connection close.
        n1 = len(mock.entries())
        ask(page, "slow please", phone)
        wait_for(lambda: "piece 2." in (last(page) or {}).get("text", ""), 10, step=0.05)
        press(page, "#chat_stop", phone)
        t0 = time.monotonic()
        stopped = wait_for(lambda: chat_state(page)["busy"] == "0", 5, step=0.05)
        a = last(page)
        r["stop"] = [round(time.monotonic() - t0, 2), (a or {}).get("text", "")[-40:]]
        if not stopped or not a or "Stopped." not in a["text"] or "piece 2." not in a["text"] or "piece 200." in a["text"]:
            problems.append(f"{tag}: Stop: {r['stop']}")
        slow = [e for e in mock.entries()[n1:] if e["method"] == "POST"]
        if not wait_for(lambda: any("aborted" in e for e in mock.entries()[n1:] if e["method"] == "POST"), 5):
            problems.append(f"{tag}: the server did not see the stopped answer's connection close: {slow}")
        if chat_state(page)["send"] != "Send" or chat_state(page)["stop"]:
            problems.append(f"{tag}: after Stop the buttons say {chat_state(page)['send']!r} {chat_state(page)['stop']!r}")
        shot("stopped")
        # Stop before the answer starts.
        ask(page, "hold on", phone)
        time.sleep(0.5)
        press(page, "#chat_stop", phone)
        wait_for(lambda: chat_state(page)["busy"] == "0", 5)
        notes = [m["text"] for m in chat_state(page)["msgs"] if m["role"] == "note"]
        if not notes or notes[-1] != "Stopped before an answer came.":
            problems.append(f"{tag}: Stop before the answer: {notes}")
        # Errors: 403 with the hint, 401, no CORS headers, nothing listening.
        ask(page, "forbid this", phone)
        wait_for(lambda: bool(last(page, "error")), 10)
        e = (last(page, "error") or {}).get("text", "")
        if "refused the request (403)" not in e or "blocks requests from this network" not in e or "Blocked by the edge" not in e:
            problems.append(f"{tag}: the 403 error: {e!r}")
        errs = len([m for m in chat_state(page)["msgs"] if m["role"] == "error"])
        shot("error403")
        for url, key, want in ((v1, "bad-key", "refused the API key (401)"), (mock.base + "/nocors/v1", "test-key-1", "(CORS)"),
                               ("http://127.0.0.1:9/v1", "test-key-1", "No answer the page can read from 127.0.0.1:9")):
            use_custom(page, url, key, "mock-large", phone)
            ask(page, "hello", phone)
            errs += 1
            wait_for(lambda: len([m for m in chat_state(page)["msgs"] if m["role"] == "error"]) >= errs, 15)
            e = (last(page, "error") or {}).get("text", "")
            r[want] = e[:120]
            if want not in e:
                problems.append(f"{tag}: {url} with {key}: the error {e!r} lacks {want!r}")
        layout_check(chat_state(page), tag + " errors", phone, problems)
        shot("errors")
        # Settings view on this size and scheme, then Clear and Esc.
        settings(page, phone)
        layout_check(chat_state(page), tag + " settings", phone, problems, page)
        shot("settings")
        use_custom(page, v1, "test-key-1", "mock-large", phone)
        press(page, "#chat_clear", phone)
        st = chat_state(page)
        if st["msgs"] or "Ask about the kernel" not in page.inner_text("#chat_log"):
            problems.append(f"{tag}: Clear left {len(st['msgs'])} messages")
        page.focus("#chat_text")
        page.keyboard.press("Escape")
        wait_for(lambda: not chat_state(page)["open"], 5)
        st = chat_state(page)
        if st["open"] or st["focus"] != "chat_open":
            problems.append(f"{tag}: Esc: open {st['open']}, focus {st['focus']!r}")
    except PlaywrightError as e:
        problems.append(f"{tag}: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report(f"chat stream {tag}", problems, r)


def chat_edges(ctx, mock):
    """Settings kept in a broken form, what Send says when the settings are not complete, Enter to send, and the
    answers that are not a plain stream (one JSON answer, none, an error event, no [DONE], a 404 in plain text, a
    model list that is empty or not JSON, an address that is not a URL)."""
    problems, r, errors = [], {}, []
    v1 = mock.base + "/v1"
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chat edges", problems, r)
        page.evaluate("localStorage.setItem('mkb-chat', '{broken')")
        open_chat(page)
        st = chat_state(page)
        if st["view"] != "settings" or page.eval_on_selector("#chat_preset", "e => e.value") != "openrouter":
            problems.append(f"broken settings in localStorage: not read as none kept: {st['view']} {st['stored']!r}")
        for url, model, want in (("ftp://x/v1", "m", "must start with https://"), (v1, "", "pick a model")):
            use_custom(page, url, "", model)
            n = len(chat_state(page)["msgs"])
            ask(page, "hi")
            wait_for(lambda: chat_state(page)["view"] == "settings", 5)
            st = chat_state(page)
            r[want] = st["note"]
            if st["view"] != "settings" or want not in st["note"] or len(st["msgs"]) != n:
                problems.append(f"Send with {url!r} model {model!r}: view {st['view']}, note {st['note']!r}")
        use_custom(page, v1, "test-key-1", "mock-small")
        # The question Settings interrupted is still in the box; an empty box sends nothing.
        if page.input_value("#chat_text") != "hi":
            problems.append(f"the question Send could not send is not kept in the box: {page.input_value('#chat_text')!r}")
        page.fill("#chat_text", "  ")
        page.click("#chat_send")
        time.sleep(0.3)
        if chat_state(page)["msgs"]:
            problems.append("Send with an empty message box sent something")
        page.fill("#chat_text", "plain please")
        page.press("#chat_text", "Enter")
        wait_for(lambda: (last(page) or {}).get("text") == "A plain answer.", 10)
        if (last(page) or {}).get("text") != "A plain answer." or page.input_value("#chat_text"):
            problems.append(f"Enter, a JSON answer: {last(page)} box {page.input_value('#chat_text')!r}")
        for q, role, want in (("empty one", "error", "sent an empty answer. Try another model."),
                              ("fail now", "error", "stopped the answer with an error: overloaded"),
                              ("nodone", "assistant", "Partial answer."),
                              ("limit it", "error", 'too many requests or no credit left (429). Wait a little or check the account. ' +
                               'It said: "Rate limit reached"'),
                              ("crash it", "error", "Custom URL answered with an error (500)."),
                              ("cut it", "error", "Custom URL answered with an error (502)."),
                              ("gone model", "error", 'no such address or model (404): check the address and the model. It said: "no such model"')):
            n = len(chat_state(page)["msgs"])
            ask(page, q)
            wait_for(lambda: chat_state(page)["busy"] == "0" and len(chat_state(page)["msgs"]) > n + 1, 10)
            got = (last(page, role) or {}).get("text", "")
            r[q] = got[-80:]
            if want.lower() not in got.lower():
                problems.append(f"{q!r}: the last {role} line {got!r} lacks {want!r}")
        if "Partial answer." not in [m["text"] for m in chat_state(page)["msgs"] if m["role"] == "assistant"][-2]:
            problems.append("an error event after a piece: the piece is not kept")
        for base, want in ((mock.base + "/empty/v1", "listed no models"), (mock.base + "/html/v1", "not JSON")):
            settings(page)
            page.fill("#chat_url", base)
            page.click("#chat_load")
            wait_for(lambda: want in chat_state(page)["note"], 10)
            r[base] = chat_state(page)["note"]
            if want not in r[base]:
                problems.append(f"Load models from {base}: {r[base]!r}")
        use_custom(page, "http://[bad/v1", "test-key-1", "mock-small")
        ask(page, "hello")
        wait_for(lambda: "http://[bad/v1" in (last(page, "error") or {}).get("text", ""), 10)
        if "No answer the page can read from http://[bad/v1" not in (last(page, "error") or {}).get("text", ""):
            problems.append(f"an address that is not a URL: {last(page, 'error')}")
        page.screenshot(path=str(ctx.shots / "chat-1280-light-edges.png"))
        # A browser that refuses to keep the settings (storage full or blocked): the page says so and goes on.
        page.evaluate("""() => { const real = Storage.prototype.setItem;
          Storage.prototype.setItem = function (k, v) {
            if (k === 'mkb-chat') throw new DOMException('full', 'QuotaExceededError');
            return real.call(this, k, v); }; }""")
        settings(page)
        page.fill("#chat_model", "mock-large")
        note = chat_state(page)["note"]
        if "does not let the page keep the settings" not in note or page.input_value("#chat_model") != "mock-large":
            problems.append(f"settings that cannot be kept: note {note!r}, model {page.input_value('#chat_model')!r}")
        page.click("#chat_forget")
        note = chat_state(page)["note"]
        if "or forget a key it kept" not in note or "forgotten" in note or "test-key-1" not in chat_state(page)["stored"]:
            problems.append(f"Forget key that cannot be kept: note {note!r} (it must not say the key is forgotten)")
    except PlaywrightError as e:
        page.screenshot(path=str(ctx.shots / "chat-1280-light-edges-stopped.png"))
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chat edges", problems, r)


ROUTED = {"https://openrouter.ai/api/v1/chat/completions": "openrouter", "https://api.anthropic.com/v1/chat/completions": "anthropic"}


def chat_keys(ctx, mock):
    problems, r, errors = [], {}, []
    seen, routed = [], []
    c, page = new_page(ctx, errors=errors)

    def answer(route):
        req = route.request
        cors = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "GET, POST"}
        if req.method == "OPTIONS":
            return route.fulfill(status=204, headers=cors)
        routed.append({"url": req.url, "headers": req.headers})
        ev = json.dumps({"choices": [{"delta": {"content": "routed answer from " + ROUTED.get(req.url, "?")}}]})
        route.fulfill(status=200, headers={**cors, "Content-Type": "text/event-stream"}, body=f"data: {ev}\n\ndata: [DONE]\n\n")
    try:
        page.on("request", lambda q: seen.append({"url": q.url, "headers": q.headers}))
        c.route("https://openrouter.ai/**", answer)
        c.route("https://api.anthropic.com/**", answer)
        if not boot(ctx, page, problems, "1280"):
            return report("chat keys", problems, r)
        open_chat(page)
        page.fill("#chat_key", "or-key-123")
        page.select_option("#chat_preset", "anthropic")
        page.fill("#chat_key", "sk-ant-456")
        page.fill("#chat_model", "claude-test")
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-small")
        ask(page, "to the mock")
        done(page)
        for preset in ("openrouter", "anthropic"):
            settings(page)
            page.select_option("#chat_preset", preset)
            press(page, "#chat_done", False)
            ask(page, "to " + preset)
            wait_for(lambda: f"routed answer from {preset}" in (last(page) or {}).get("text", ""), 10)
            if f"routed answer from {preset}" not in (last(page) or {}).get("text", ""):
                problems.append(f"{preset}: no answer: {last(page)} {last(page, 'error')}")
        keys = {"or-key-123": "https://openrouter.ai/", "sk-ant-456": "https://api.anthropic.com/", "test-key-1": mock.base + "/"}
        r["routed"] = [q["url"] for q in routed]
        for q in seen + routed:
            text = json.dumps(q["headers"]) + q["url"]
            for key, origin in keys.items():
                if key in text and not q["url"].startswith(origin):
                    problems.append(f"the {key} key went to {q['url']}")
        for e in mock.entries():
            for key in ("or-key-123", "sk-ant-456"):
                if key in json.dumps(e):
                    problems.append(f"the mock server got the {key} key: {e['method']} {e['path']}")
        by = {ROUTED.get(q["url"]): q["headers"] for q in routed if q["url"] in ROUTED}
        o, a = by.get("openrouter") or {}, by.get("anthropic") or {}
        if o.get("authorization") != "Bearer or-key-123":
            problems.append(f"OpenRouter's request headers: {o}")
        if (a.get("authorization") != "Bearer sk-ant-456" or a.get("x-api-key") != "sk-ant-456" or
                a.get("anthropic-dangerous-direct-browser-access") != "true"):
            problems.append(f"Anthropic's request headers: {a}")
        if len(by) != 2:
            problems.append(f"routed requests: {r['routed']}")
        page.screenshot(path=str(ctx.shots / "chat-1280-light-routed.png"))
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chat keys", problems, r)


def suite_chat(ctx):
    mock = MockServer()
    failed = False
    cases = [("chat lazy", lambda: chat_lazy(ctx, mock)), ("chat settings", lambda: chat_settings(ctx, mock)),
             ("chat stream 1280 light", lambda: chat_stream(ctx, mock, False, "light")),
             ("chat stream 390 dark", lambda: chat_stream(ctx, mock, True, "dark")), ("chat edges", lambda: chat_edges(ctx, mock)),
             ("chat keys", lambda: chat_keys(ctx, mock))]
    try:
        for name, case in cases:
            try:
                failed |= bool(case())
            except PlaywrightError as e:
                failed |= report(name, [f"stopped by an error: {str(e)[:400]}"])
    finally:
        mock.shutdown()
    return failed
