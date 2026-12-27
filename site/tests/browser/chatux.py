"""Browser test suite chatux (test_browser.py --suites): the AI chat's UX from the operator's notes (C2c).

Against the local OpenAI-compatible server of chat_mock.py (no real service, no real key). Each case
reads the page's DOM, localStorage, the files the browser saved and the requests the mock server saw:

- models (1280 light, 390 dark): the Model field is a real list: a click on it lists every model (the
  list asked for first), typing filters, Down/Enter pick, Esc closes the list and only the list, an id
  that is not listed is kept as typed, the arrow button lists all again;
- settings (1280 light, 390 dark): Settings opens with what is kept (service, model, "API key saved",
  never the key) and that the conversation waits; Back, Done and Esc return to it with every message;
  a browser that keeps nothing says so;
- retry (1280 light): a request that fails mid-conversation is sent once more by itself; failing again
  it leaves an error line with Retry (no switch to Settings, no blame on data-center addresses since the
  service answered earlier); Retry sends the same conversation (also in the middle of a tool loop: the
  tool is not run again); a first failure on a new address offers a Settings button, never opens it;
- queue (1280 light, 390 dark): a message sent while a tool runs is listed as queued and goes with the
  next request, after the tool's result, without stopping the loop (two keep their order); one sent
  while the last answer streams starts the next question when it ends; a queued message can be taken
  back; Stop puts queued messages back in the box.

chatuxb.py has the rest: busy button, status timer, see-through panel, tokens, trace, tool chatter.
"""

import json
import re
import time

from playwright.sync_api import Error as PlaywrightError

from tests.browser.common import report, wait_for
from tests.browser.chat import chat_state, new_page, boot, press, open_chat, settings, use_custom, ask, last, done
from tests.browser.chat_mock import MockServer

MODELS_SORTED = ["mock-gem", "mock-large", "mock-small"]
LIST_JS = """() => { const l = document.getElementById('chat_models'), m = document.getElementById('chat_model');
  const r = l && !l.hidden ? l.getBoundingClientRect() : null;
  return { open: !!l && !l.hidden, ids: l ? [...l.querySelectorAll('[role=option]')].map((o) => o.dataset.value) : [],
    note: l ? (l.querySelector('.chatlistnote') || {}).textContent || '' : '', value: m ? m.value : '', expanded: m ? m.getAttribute('aria-expanded') : '',
    active: m ? m.getAttribute('aria-activedescendant') || '' : '', rect: r ? [r.left, r.top, r.right, r.bottom].map(Math.round) : null,
    vw: innerWidth, vh: innerHeight, role: m ? m.getAttribute('role') : '' }; }"""


def posts(mock, n0=0):
    return [e for e in mock.entries()[n0:] if e["method"] == "POST"]


def stored(page):
    return json.loads(page.evaluate("localStorage.getItem('mkb-chat') || '{}'"))


def shot(ctx, page, name):
    page.screenshot(path=str(ctx.shots / f"chatux-{name}.png"))


def ux_models(ctx, mock, phone, scheme):
    tag = ("390 " if phone else "1280 ") + scheme
    problems, r, errors = [], {}, []
    v1 = mock.base + "/v1"
    c, page = new_page(ctx, phone=phone, scheme=scheme, errors=errors)
    lst = lambda: page.evaluate(LIST_JS)  # noqa: E731
    try:
        if not boot(ctx, page, problems, tag):
            return report(f"chatux models {tag}", problems, r)
        open_chat(page, phone)
        settings(page, phone)
        page.select_option("#chat_preset", "custom")
        page.fill("#chat_url", v1)
        page.fill("#chat_key", "test-key-1")
        page.fill("#chat_model", "")
        n0 = len(mock.entries())
        # A click on the field lists every model, asking the service first.
        press(page, "#chat_model", phone)
        wait_for(lambda: len(lst()["ids"]) == 3, 10)
        st = lst()
        r["click"] = st
        if st["role"] != "combobox" or not st["open"] or st["ids"] != MODELS_SORTED or st["expanded"] != "true":
            problems.append(f"{tag}: a click on the Model field does not list the models: {st}")
        if not any(e["path"] == "/v1/models" for e in mock.entries()[n0:]):
            problems.append(f"{tag}: the list was not asked for")
        if st["rect"] and (st["rect"][0] < 0 or st["rect"][2] > st["vw"] or st["rect"][3] > st["vh"]):
            problems.append(f"{tag}: the list {st['rect']} runs out of the window")
        shot(ctx, page, f"{tag.replace(' ', '-')}-models")
        press(page, "#chat_models [data-value='mock-large']", phone)
        st = lst()
        if st["value"] != "mock-large" or st["open"] or (stored(page).get("services", {}).get("custom") or {}).get("model") != "mock-large":
            problems.append(f"{tag}: a click on mock-large: {st} kept {stored(page)}")
        if phone:
            page.click("#chat_done")
            return report(f"chatux models {tag}", problems, r)
        # Typing filters; Down and Enter pick (Enter does not leave Settings).
        page.fill("#chat_model", "sma")
        st = lst()
        if not st["open"] or st["ids"] != ["mock-small"]:
            problems.append(f"typing 'sma': {st}")
        page.press("#chat_model", "ArrowDown")
        if lst()["active"] != "chat_model_0":
            problems.append(f"Down: the marked option is {lst()['active']!r}")
        page.press("#chat_model", "Enter")
        st, cs = lst(), chat_state(page)
        if st["value"] != "mock-small" or st["open"] or cs["view"] != "settings":
            problems.append(f"Enter: {st['value']!r} open {st['open']} view {cs['view']}")
        # An id not listed: the list says so, Esc closes only the list, the id is kept.
        page.fill("#chat_model", "my-own-model-7")
        st = lst()
        r["custom"] = st
        if st["ids"] or "used as typed" not in st["note"]:
            problems.append(f"an id not listed: {st}")
        page.press("#chat_model", "Escape")
        st, cs = lst(), chat_state(page)
        if st["open"] or not cs["open"] or cs["view"] != "settings":
            problems.append(f"Esc in the list: list open {st['open']}, panel open {cs['open']}, view {cs['view']}")
        if (stored(page).get("services", {}).get("custom") or {}).get("model") != "my-own-model-7":
            problems.append(f"the typed id is not kept: {stored(page)}")
        # Down on the closed field opens it; the arrow button lists every model again.
        page.press("#chat_model", "ArrowDown")
        if not lst()["open"]:
            problems.append("Down on the closed field does not open the list")
        page.press("#chat_model", "Escape")
        page.click("#chat_model_list")
        st = lst()
        if not st["open"] or st["ids"] != MODELS_SORTED:
            problems.append(f"the arrow button: {st}")
        page.click("#chat_model_list")
        if lst()["open"]:
            problems.append("a second click on the arrow button does not close the list")
        # Up wraps to the last; a new address drops the list; a service with no list says to type the id.
        page.press("#chat_model", "ArrowDown")
        page.press("#chat_model", "ArrowUp")
        if lst()["active"] != "chat_model_2":
            problems.append(f"Up from the first: {lst()['active']!r}")
        page.press("#chat_model", "Escape")
        page.fill("#chat_url", mock.base + "/empty/v1")
        page.click("#chat_model")
        wait_for(lambda: "type the model's id" in lst()["note"], 10)
        r["empty"] = lst()["note"]
        if "type the model's id" not in r["empty"]:
            problems.append(f"no models listed: {r['empty']!r}")
        page.press("#chat_model", "Escape")
        page.fill("#chat_url", "")
        page.click("#chat_model")
        if "Type the model's id." not in lst()["note"]:
            problems.append(f"no address: {lst()['note']!r}")
        page.press("#chat_model", "Enter")
    except PlaywrightError as e:
        problems.append(f"{tag}: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report(f"chatux models {tag}", problems, r)


def ux_settings(ctx, mock, phone, scheme):
    tag = ("390 " if phone else "1280 ") + scheme
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=phone, scheme=scheme, errors=errors)
    try:
        if not boot(ctx, page, problems, tag):
            return report(f"chatux settings {tag}", problems, r)
        open_chat(page, phone)
        use_custom(page, mock.base + "/v1", "test-key-secret-9", "mock-large", phone)
        ask(page, "hello there", phone)
        done(page)
        n = len(chat_state(page)["msgs"])
        press(page, "#chat_setup", phone)
        page.wait_for_selector("#chat_saved", timeout=5000)
        saved = page.inner_text("#chat_saved")
        r["saved"] = saved
        for want in ("Saved in this browser", "Custom URL", "model mock-large", "API key saved", "Your conversation (2 messages) is kept"):
            if want not in saved:
                problems.append(f"{tag}: the summary lacks {want!r}: {saved!r}")
        if "test-key-secret-9" in page.inner_text("#chat_panel"):
            problems.append(f"{tag}: Settings shows the key itself")
        if page.get_attribute("#chat_setup", "aria-pressed") != "true":
            problems.append(f"{tag}: the Settings button is not shown pressed")
        shot(ctx, page, f"{tag.replace(' ', '-')}-settings")
        # Back, Esc and Done each return to the conversation, all of it.
        for how in ("#chat_back", "Escape", "#chat_done"):
            if chat_state(page)["view"] != "settings":
                press(page, "#chat_setup", phone)
                page.wait_for_selector("#chat_saved", timeout=5000)
            if how == "Escape":
                page.focus("#chat_preset")
                page.keyboard.press("Escape")
            else:
                press(page, how, phone)
            wait_for(lambda: chat_state(page)["view"] == "log", 5)
            st = chat_state(page)
            if st["view"] != "log" or not st["open"] or len(st["msgs"]) != n or page.get_attribute("#chat_setup", "aria-pressed") != "false":
                problems.append(f"{tag}: {how}: view {st['view']} open {st['open']} messages {len(st['msgs'])} (want {n})")
        if not phone:
            # A browser that keeps nothing: the summary says the settings last until the page closes.
            page.evaluate("""() => { const real = Storage.prototype.setItem;
              Storage.prototype.setItem = function (k, v) { if (k === 'mkb-chat') throw new DOMException('full', 'QuotaExceededError');
                return real.call(this, k, v); }; }""")
            settings(page)
            page.fill("#chat_model", "mock-small")
            if page.get_attribute("#chat_saved", "data-kept") != "0" or "until the page is closed" not in page.inner_text("#chat_saved"):
                problems.append(f"storage that refuses: {page.inner_text('#chat_saved')!r}")
    except PlaywrightError as e:
        problems.append(f"{tag}: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report(f"chatux settings {tag}", problems, r)


class Breaker:
    """Aborts requests to the mock server (the network fails): every request while `posts` POSTs are still to
    fail (the probe GET of chatnet.js too), or only the POSTs numbered in `which` (counted from 1)."""

    def __init__(self, page, mock):
        self.posts, self.which, self.seen, self.aborted = 0, set(), 0, 0
        self.page, self.rx = page, re.compile(re.escape(mock.base) + "/.*")
        page.route(self.rx, self.handle)

    def handle(self, route):
        if route.request.method == "POST":
            self.seen += 1
            if self.posts > 0 or self.seen in self.which:
                self.posts -= 1
                self.aborted += 1
                self._last = True
                return route.abort()
            self._last = False
        elif route.request.method == "GET" and getattr(self, "_last", False):
            return route.abort()
        route.continue_()

    def close(self):
        self.page.unroute(self.rx)


def errors_of(page):
    return [m for m in chat_state(page)["msgs"] if m["role"] == "error"]


def ux_retry(ctx, mock):
    problems, r, errors = [], {}, []
    v1 = mock.base + "/v1"
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatux retry", problems, r)
        open_chat(page)
        use_custom(page, v1, "test-key-1", "mock-large")
        ask(page, "first")
        done(page)
        br = Breaker(page, mock)
        # Two failures in a row: one try by itself, then the error with Retry; the view stays.
        br.posts = 2
        t0 = time.monotonic()
        ask(page, "second")
        wait_for(lambda: bool(errors_of(page)), 20)
        st = chat_state(page)
        e = (errors_of(page) or [{}])[-1].get("text", "")
        notes = [m["text"] for m in st["msgs"] if m["role"] == "note"]
        r["failed"] = [round(time.monotonic() - t0, 1), e, notes, st["view"], br.aborted]
        if st["view"] != "log" or "answered earlier in this conversation" not in e or "data-center" in e or br.aborted != 2:
            problems.append(f"a failure mid-conversation: {r['failed']}")
        if not notes or "sent it again" not in notes[-1] or page.locator("#chat_retry").count() != 1 or page.locator("#chat_err_setup").count():
            problems.append(f"the automatic retry note or the buttons: {notes} retry {page.locator('#chat_retry').count()} "
                            f"settings {page.locator('#chat_err_setup').count()}")
        if st["busy"] != "0" or page.get_attribute("#chat_open", "data-busy") != "0":
            problems.append("after the error the chat still shows busy")
        shot(ctx, page, "1280-light-retry")
        br.close()
        n0 = len(mock.entries())
        page.click("#chat_retry")
        done(page)
        a = (last(page) or {}).get("text", "")
        reqs = posts(mock, n0)
        roles = [m["role"] for m in (reqs[0]["body"]["messages"] if reqs else [])]
        r["retry"] = [a[-60:], roles]
        if "You asked: second; earlier messages: 2" not in a or errors_of(page) or roles != ["system", "user", "assistant", "user"]:
            problems.append(f"Retry: {r['retry']} errors {errors_of(page)}")
        # One failure: the second try answers.
        br = Breaker(page, mock)
        br.posts = 1
        ask(page, "third")
        done(page, 20)
        notes = [m["text"] for m in chat_state(page)["msgs"] if m["role"] == "note"]
        if "earlier messages: 4" not in (last(page) or {}).get("text", "") or errors_of(page) or "sent it again" not in notes[-1]:
            problems.append(f"one failure: {(last(page) or {}).get('text', '')[-50:]!r} notes {notes[-1:]} errors {errors_of(page)}")
        br.close()
        # In the middle of a tool loop: Retry goes on from the tool's result, the tool runs once.
        mock.scripts["mid"] = [[("run_js", {"code": "window.__mid = (window.__mid || 0) + 1; return 'ran';"})]]
        br = Breaker(page, mock)
        br.which = {2, 3}
        ask(page, "Please script:mid")
        wait_for(lambda: bool(errors_of(page)), 20)
        br.close()
        n0 = len(mock.entries())
        page.click("#chat_retry")
        wait_for(lambda: "Script mid done after 1 rounds." in (last(page) or {}).get("text", ""), 15)
        reqs = posts(mock, n0)
        r["mid"] = [(last(page) or {}).get("text"), page.evaluate("window.__mid"), len(reqs)]
        if r["mid"] != ["Script mid done after 1 rounds.", 1, 1]:  # the text without its token line (chat.py CHAT_JS)
            problems.append(f"Retry in a tool loop: {r['mid']}")
        # Stop during the wait before the second try: stopped, no error, no second request.
        br = Breaker(page, mock)
        br.posts = 1
        n0 = len(mock.entries())
        ask(page, "fourth")
        wait_for(lambda: "sending it again" in ((chat_state(page)["msgs"] or [{}])[-1].get("text", "")), 5, step=0.05)
        page.click("#chat_stop")
        wait_for(lambda: chat_state(page)["busy"] == "0", 5)
        time.sleep(2.5)
        if errors_of(page) or posts(mock, n0) or (last(page, "note") or {}).get("text") != "Stopped before an answer came.":
            problems.append(f"Stop while waiting to retry: notes {last(page, 'note')} posts {len(posts(mock, n0))}")
        br.close()
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    # A first failure on an address that never answered: Retry and a Settings button; Settings opens on its click only.
    c, page = new_page(ctx, errors=errors)
    try:
        if boot(ctx, page, problems, "1280 fresh"):
            open_chat(page)
            use_custom(page, "http://127.0.0.1:9/v1", "test-key-1", "mock-large")
            ask(page, "hello")
            wait_for(lambda: bool(errors_of(page)), 20)
            st = chat_state(page)
            r["fresh"] = [st["view"], page.locator("#chat_retry").count(), page.locator("#chat_err_setup").count()]
            if r["fresh"] != ["log", 1, 1]:
                problems.append(f"a first failure: view, Retry, Settings buttons: {r['fresh']}")
            page.click("#chat_err_setup")
            if chat_state(page)["view"] != "settings":
                problems.append("the error's Settings button does not open Settings")
            press(page, "#chat_back", False)
            page.click("#chat_retry")
            wait_for(lambda: chat_state(page)["busy"] == "0" and len(errors_of(page)) == 1, 20)
            if len(errors_of(page)) != 1 or chat_state(page)["view"] != "log":
                problems.append(f"Retry on a closed port: {len(errors_of(page))} error lines, view {chat_state(page)['view']}")
            # Not an error line at the end: Retry does nothing.
            if page.evaluate("() => document.getElementById('chat_retry') !== null"):
                ask(page, "plain please")
                done(page)
                if page.locator("#chat_retry").count():
                    problems.append("Retry still offered after the next answer")
    except PlaywrightError as e:
        problems.append(f"fresh: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatux retry", problems, r)


QUEUE_SCRIPT = [[("run_js", {"code": "await new Promise((r) => setTimeout(r, 2500)); return 'slept';"})]]


def queued(page):
    return [m["text"] for m in chat_state(page)["msgs"] if m["role"] == "queued"]


def ux_queue(ctx, mock, phone, scheme):
    tag = ("390 " if phone else "1280 ") + scheme
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=phone, scheme=scheme, errors=errors)
    try:
        if not boot(ctx, page, problems, tag):
            return report(f"chatux queue {tag}", problems, r)
        open_chat(page, phone)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools", phone)
        mock.scripts["q"] = QUEUE_SCRIPT
        n0 = len(mock.entries())
        ask(page, "Please script:q", phone)
        wait_for(lambda: page.locator("#chat_log li[data-role=tool][data-status=running]").count() == 1, 10)
        ask(page, "also this", phone)
        page.fill("#chat_text", "and that")
        page.press("#chat_text", "Enter")
        st = chat_state(page)
        r["queued"] = [queued(page), st["busy"], st["send"], st["stop"]]
        if [q.split("\n")[0] for q in queued(page)] != ["also this", "and that"] or st["busy"] != "1" or st["stop"] != "Stop":
            problems.append(f"{tag}: two messages sent while a tool runs: {r['queued']}")
        if page.input_value("#chat_text"):
            problems.append(f"{tag}: the box keeps the queued message")
        shot(ctx, page, f"{tag.replace(' ', '-')}-queued")
        done(page, 30)
        reqs = posts(mock, n0)
        msgs = reqs[1]["body"]["messages"] if len(reqs) > 1 else []
        r["second request"] = [(m["role"], (m.get("content") or "")[:20]) for m in msgs]
        if [m["role"] for m in msgs][-4:] != ["assistant", "tool", "user", "user"] or [m["content"] for m in msgs[-2:]] != ["also this", "and that"]:
            problems.append(f"{tag}: the next request: {r['second request']}")
        if any("aborted" in q for q in reqs) or len(reqs) != 2:
            problems.append(f"{tag}: the loop was stopped or asked more: {[{k: q.get(k) for k in ('done', 'aborted')} for q in reqs]}")
        tool = page.locator("#chat_log li[data-role=tool]").last.get_attribute("data-status")
        roles = [m["role"] for m in chat_state(page)["msgs"]]
        r["log"] = roles
        if tool != "ok" or roles[-4:] != ["tool", "user", "user", "assistant"] or queued(page):
            problems.append(f"{tag}: the conversation: tool {tool}, roles {roles}, queued {queued(page)}")
        if page.locator("#chat_log li[data-injected='1']").count() != 2:
            problems.append(f"{tag}: the injected messages are not marked as sent while the model worked")
        if phone:
            return report(f"chatux queue {tag}", problems, r)
        # Queued while the last answer streams: the next question when it ends.
        n0 = len(mock.entries())
        ask(page, "brief one")
        wait_for(lambda: "bit 2." in (last(page) or {}).get("text", ""), 10, step=0.05)
        ask(page, "after that")
        done(page)
        wait_for(lambda: chat_state(page)["busy"] == "0" and "You asked: after that" in (last(page) or {}).get("text", ""), 20)
        reqs = posts(mock, n0)
        answers = [m["text"] for m in chat_state(page)["msgs"] if m["role"] == "assistant"]
        r["after"] = [len(reqs), [q.get("done") for q in reqs], answers[-2][:30] if len(answers) > 1 else ""]
        if len(reqs) != 2 or not all(q.get("done") for q in reqs) or "You asked: after that" not in answers[-1] or "Stopped." in answers[-2]:
            problems.append(f"queued while the answer streams: {r['after']}")
        # Taken back: back in the box, never sent.
        n0 = len(mock.entries())
        ask(page, "brief two")
        wait_for(lambda: chat_state(page)["busy"] == "1", 5)
        ask(page, "oops")
        page.click("#chat_log .chatunq")
        if queued(page) or page.input_value("#chat_text") != "oops":
            problems.append(f"take back: queued {queued(page)}, box {page.input_value('#chat_text')!r}")
        done(page)
        time.sleep(0.5)
        if len(posts(mock, n0)) != 1:
            problems.append(f"a message taken back was sent: {len(posts(mock, n0))} requests")
        page.fill("#chat_text", "")
        # Stop with a message queued: back in the box, nothing sent after.
        n0 = len(mock.entries())
        ask(page, "slow please")
        wait_for(lambda: "piece 1." in (last(page) or {}).get("text", ""), 10, step=0.05)
        ask(page, "later")
        page.click("#chat_stop")
        wait_for(lambda: chat_state(page)["busy"] == "0", 5)
        time.sleep(0.5)
        if queued(page) or page.input_value("#chat_text") != "later" or len(posts(mock, n0)) != 1:
            problems.append(f"Stop with a queued message: queued {queued(page)}, box {page.input_value('#chat_text')!r}, "
                            f"{len(posts(mock, n0))} requests")
    except PlaywrightError as e:
        problems.append(f"{tag}: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report(f"chatux queue {tag}", problems, r)


def suite_chatux(ctx):
    from tests.browser.chatuxb import cases_b
    mock = MockServer()
    failed = False
    cases = [("chatux models 1280 light", lambda: ux_models(ctx, mock, False, "light")),
             ("chatux models 390 dark", lambda: ux_models(ctx, mock, True, "dark")),
             ("chatux settings 1280 light", lambda: ux_settings(ctx, mock, False, "light")),
             ("chatux settings 390 dark", lambda: ux_settings(ctx, mock, True, "dark")),
             ("chatux retry", lambda: ux_retry(ctx, mock)),
             ("chatux queue 1280 light", lambda: ux_queue(ctx, mock, False, "light")),
             ("chatux queue 390 dark", lambda: ux_queue(ctx, mock, True, "dark"))] + cases_b(ctx, mock)
    try:
        for name, case in cases:
            try:
                failed |= bool(case())
            except PlaywrightError as e:
                failed |= report(name, [f"stopped by an error: {str(e)[:400]}"])
    finally:
        mock.shutdown()
    return failed
