"""The second half of suite chatux (C2c, tests/browser/chatux.py has the suite and the first half):

- busy (1280 light, 390 dark): while an answer is awaited or a tool runs the chat button shows it
  (data-busy, aria-busy, its label), with the panel closed too; the status line counts the seconds
  ("Waiting for the answer 0:03", the tool and round while one runs) and its role=status part holds the
  phase only (no ticking seconds read aloud); all of it clears after the answer, an error and Stop; with
  reduced motion the indicator does not turn;
- bubble (1280 light, 390 dark): the panel is see-through (an alpha below 1, a backdrop blur), and every
  text in it keeps 4.5:1 against its background over black and over white behind the panel; the model's marks
  on the page (with a pointer, while it is away) make it a mere tint, its header and footer stay solid;
- usage (1280 light, 390 dark): each answer ends with its tokens as the service counted them (one
  question's requests summed over its tool rounds), the conversation's total under the log; a service
  that sends no counts gets an estimate marked "about"; one that refuses stream_options is asked again
  without it, once;
- trace (1280 light): Download trace saves JSON with every message, the tool calls with arguments and
  results, times, tokens, the service and model, and no API key anywhere;
- toollog (1280 light, 390 dark): tool calls in full, one line each (the rest on a click), or hidden (a
  count under the answer), kept across a reload.
"""

import json
import re
import time

from playwright.sync_api import Error as PlaywrightError

from tests.browser.common import report, wait_for
from tests.browser.chat import chat_state, new_page, boot, press, open_chat, settings, use_custom, ask, last, done
from tests.browser.chatux import posts, stored, shot

BUSY_JS = """() => { const b = document.getElementById('chat_open'), s = document.getElementById('chat_status');
  return { busy: b.dataset.busy || '', aria: b.getAttribute('aria-busy') || '', label: b.getAttribute('aria-label'),
    anim: getComputedStyle(b, '::after').animationName, status: s ? s.textContent : null,
    live: s ? (s.querySelector('[role=status]') || {}).textContent || '' : null }; }"""

# Every text of the panel against what lies behind it: the backgrounds from the panel down to the text's
# element, laid over black and over white (whatever the page shows behind the see-through panel).
CONTRAST_JS = """() => {
  const p = document.getElementById('chat_panel');
  const rgba = (c) => { const m = c.match(/rgba?\\(([^)]+)\\)/); if (!m) return [0, 0, 0, 0];
    const v = m[1].split(/[ ,\\/]+/).filter(Boolean).map(Number); return [v[0], v[1], v[2], v.length > 3 ? v[3] : 1]; };
  const over = (top, under) => { const a = top[3]; return [0, 1, 2].map((i) => top[i] * a + under[i] * (1 - a)).concat([1]); };
  const lum = (c) => { const f = (x) => { x /= 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const pb = getComputedStyle(p), out = { alpha: rgba(pb.backgroundColor)[3], blur: pb.backdropFilter || pb.webkitBackdropFilter || '',
    min: 99, worst: '', n: 0 };
  for (const el of p.querySelectorAll('*')) {
    if (!el.getClientRects().length || el.closest('iframe, [hidden]') || el.disabled || el.closest(':disabled')) continue;
    if (![...el.childNodes].some((t) => t.nodeType === 3 && t.textContent.trim())) continue;
    const chain = []; for (let e = el; e && e !== p.parentElement; e = e.parentElement) chain.unshift(e);
    for (const base of [[0, 0, 0, 1], [255, 255, 255, 1]]) {
      let bg = base; for (const e of chain) bg = over(rgba(getComputedStyle(e).backgroundColor), bg);
      const fg = over(rgba(getComputedStyle(el).color), bg), k = ratio(fg, bg);
      out.n++;
      if (k < out.min) { out.min = k; out.worst = (el.id || el.className || el.tagName) + ': ' + el.textContent.trim().slice(0, 40); }
    }
  }
  return out; }"""


def ux_busy(ctx, mock, phone, scheme):
    tag = ("390 " if phone else "1280 ") + scheme
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=phone, scheme=scheme, errors=errors)
    busy = lambda: page.evaluate(BUSY_JS)  # noqa: E731
    try:
        if not boot(ctx, page, problems, tag):
            return report(f"chatux busy {tag}", problems, r)
        open_chat(page, phone)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large", phone)
        idle = busy()
        if idle["busy"] == "1" or idle["status"] is not None:
            problems.append(f"{tag}: busy before a question: {idle}")
        ask(page, "hold on", phone)
        b = busy()
        r["asked"] = b
        if b["busy"] != "1" or b["aria"] != "true" or "working" not in b["label"] or not (b["status"] or "").startswith("Waiting for the answer"):
            problems.append(f"{tag}: while waiting: {b}")
        if b["live"] != "Waiting for the answer":
            problems.append(f"{tag}: the role=status part is {b['live']!r} (want the phase only)")
        press(page, "#chat_close", phone)
        time.sleep(2.3)
        b = busy()
        r["closed"] = b
        secs = re.search(r"(\d+):(\d\d)", b["status"] or "")
        if b["busy"] != "1" or not secs or int(secs.group(2)) < 2 or b["anim"] != "chatspin":
            problems.append(f"{tag}: the panel closed, 2.3 s on: {b}")
        page.locator("#chatdock").screenshot(path=str(ctx.shots / f"chatux-{tag.replace(' ', '-')}-busy-button.png"))
        open_chat(page, phone)
        done(page, 15)
        b = busy()
        if b["busy"] != "0" or b["aria"] != "false" or b["label"] != "AI chat" or b["status"] is not None:
            problems.append(f"{tag}: after the answer: {b}")
        # A tool that runs: its name and the round; an error and Stop clear it all.
        mock.scripts["busy"] = [[("run_js", {"code": "await new Promise((r) => setTimeout(r, 2000)); return 1;"})]]
        page.evaluate("""() => { window.__status = []; new MutationObserver(() => { const s = document.getElementById('chat_status');
          if (s) window.__status.push(s.textContent); }).observe(document.getElementById('chat_panel'),
          { subtree: true, childList: true, characterData: true }); }""")
        ask(page, "Please script:busy", phone)
        wait_for(lambda: "Running run_js" in (busy()["status"] or ""), 10, step=0.1)
        b = busy()
        r["tool"] = b["status"]
        if "Running run_js" not in (b["status"] or "") or b["live"] != "Running run_js":
            problems.append(f"{tag}: while a tool runs: {b}")
        shot(ctx, page, f"{tag.replace(' ', '-')}-status")
        done(page, 15)
        # Every status the line showed (the second round's request is answered in a few ms: polling may miss it).
        r["round 2"] = next((t for t in page.evaluate("window.__status") if "round 2, 1 tool call" in t), None)
        wait_for(lambda: busy()["status"] is None, 5)
        if "round 2, 1 tool call" not in (r["round 2"] or "") or busy()["busy"] != "0":
            problems.append(f"{tag}: the second round's status {r['round 2']!r}, then {busy()}")
        ask(page, "forbid it", phone)
        wait_for(lambda: bool(last(page, "error")), 10)
        if busy()["busy"] != "0" or busy()["status"] is not None:
            problems.append(f"{tag}: after an error: {busy()}")
        ask(page, "slow please", phone)
        wait_for(lambda: "piece 1." in (last(page) or {}).get("text", ""), 10, step=0.05)
        if "Writing the answer" not in (busy()["status"] or ""):
            problems.append(f"{tag}: while the answer streams: {busy()['status']!r}")
        press(page, "#chat_stop", phone)
        wait_for(lambda: busy()["busy"] == "0", 5)
        if busy()["busy"] != "0" or busy()["status"] is not None:
            problems.append(f"{tag}: after Stop: {busy()}")
    except PlaywrightError as e:
        problems.append(f"{tag}: {str(e)[:300]}")
    finally:
        c.close()
    if not phone:
        # Reduced motion: the indicator stays still.
        c, page = new_page(ctx, errors=errors, reduced_motion="reduce")
        try:
            if boot(ctx, page, problems, "reduced motion"):
                open_chat(page)
                use_custom(page, mock.base + "/v1", "test-key-1", "mock-large")
                ask(page, "hold on")
                b = page.evaluate(BUSY_JS)
                r["reduced"] = b["anim"]
                if b["busy"] != "1" or b["anim"] != "none":
                    problems.append(f"reduced motion: {b}")
                page.click("#chat_stop")
        finally:
            c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report(f"chatux busy {tag}", problems, r)


MARK_SCRIPT = [[("highlight", {"selector": "#screen_container", "note": "the screen"})]]


def ux_bubble(ctx, mock, phone, scheme):
    tag = ("390 " if phone else "1280 ") + scheme
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=phone, scheme=scheme, errors=errors)
    look = lambda: page.evaluate(CONTRAST_JS)  # noqa: E731
    try:
        if not boot(ctx, page, problems, tag):
            return report(f"chatux bubble {tag}", problems, r)
        open_chat(page, phone)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-large", phone)
        ask(page, "What is shown?", phone)
        done(page)
        ask(page, "forbid this", phone)
        wait_for(lambda: bool(last(page, "error")), 10)
        if not phone:
            page.mouse.move(5, 5)
        time.sleep(0.5)
        for view in ("log", "settings"):
            if view == "settings":
                settings(page, phone)
            k = look()
            r[view] = k
            if not 0.5 <= k["alpha"] < 1 or "blur" not in k["blur"]:
                problems.append(f"{tag} {view}: the panel is not see-through: alpha {k['alpha']}, backdrop {k['blur']!r}")
            if k["min"] < 4.5 or k["n"] < 10:
                problems.append(f"{tag} {view}: contrast {k['min']:.2f} at {k['worst']!r} ({k['n']} texts measured)")
            shot(ctx, page, f"{tag.replace(' ', '-')}-bubble-{view}")
        press(page, "#chat_back", phone)
        # Peek (C2d): the panel folds to its bar, the log hidden (suite chatkeep checks it closely); again: back.
        press(page, "#chat_peek", phone)
        time.sleep(0.4)
        folded = page.evaluate("() => !document.querySelector('#chat_panel .chatlog')?.getClientRects().length")
        r["peek"] = folded
        if not folded or page.get_attribute("#chat_peek", "aria-pressed") != "true":
            problems.append(f"{tag}: Peek: the panel is not folded ({folded})")
        shot(ctx, page, f"{tag.replace(' ', '-')}-peek")
        press(page, "#chat_peek", phone)
        time.sleep(0.4)
        if look()["alpha"] < 0.5:
            problems.append(f"{tag}: Peek off: alpha {look()['alpha']}")
        if not phone:
            # The model's marks on the page, the pointer away from the panel: a tint; on the panel: as before.
            use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
            mock.scripts["mark"] = MARK_SCRIPT
            ask(page, "Please script:mark")
            done(page, 20)
            page.mouse.move(5, 5)
            wait_for(lambda: look()["alpha"] <= 0.35, 3, step=0.1)
            away = look()["alpha"]
            box = page.locator("#chat_panel").bounding_box()
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            wait_for(lambda: look()["alpha"] >= 0.5, 3, step=0.1)
            on = look()["alpha"]
            r["marks"] = [away, on, page.get_attribute("#chat_panel", "data-peek")]
            if away > 0.35 or on < 0.5 or r["marks"][2] != "auto":
                problems.append(f"marks on the page: alpha away {away}, on the panel {on}, data-peek {r['marks'][2]}")
            page.mouse.move(5, 5)
            time.sleep(0.4)
            shot(ctx, page, "1280-light-marks-peek")
            page.click("#chat_clear")
            if page.get_attribute("#chat_panel", "data-peek") != "0":
                problems.append("Clear: the panel still peeks")
    except PlaywrightError as e:
        problems.append(f"{tag}: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report(f"chatux bubble {tag}", problems, r)


def usage_of(page, sel):
    v = page.locator(sel).last.get_attribute("data-usage") if page.locator(sel).count() else None
    return json.loads(v) if v else None


def want_prompt(reqs):
    return sum(1000 + 10 * len(q["body"]["messages"]) for q in reqs)


def ux_usage(ctx, mock, phone, scheme):
    tag = ("390 " if phone else "1280 ") + scheme
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=phone, scheme=scheme, errors=errors)
    try:
        if not boot(ctx, page, problems, tag):
            return report(f"chatux usage {tag}", problems, r)
        open_chat(page, phone)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools", phone)
        n0 = len(mock.entries())
        ask(page, "count me", phone)
        done(page)
        reqs = posts(mock, n0)
        u = usage_of(page, "#chat_log .chatusage")
        r["one"] = u
        if not reqs or (reqs[0]["body"].get("stream_options") or {}).get("include_usage") is not True:
            problems.append(f"{tag}: the request did not ask for counts: {reqs[:1]}")
        if not u or u["prompt"] != want_prompt(reqs) or u["completion"] <= 0 or u["completion"] % 7 or u["estimate"] or u["requests"] != 1:
            problems.append(f"{tag}: one answer's tokens: {u} (want prompt {want_prompt(reqs)})")
        text = page.locator("#chat_log .chatusage").last.inner_text()
        if not re.fullmatch(r"[\d,]+ in, [\d,]+ out tokens", text):
            problems.append(f"{tag}: the answer's token line: {text!r}")
        # A question with two tool rounds: three requests summed under its answer.
        mock.scripts["two"] = [[("run_js", {"code": "return 1;"})], [("run_js", {"code": "return 2;"})]]
        n0 = len(mock.entries())
        ask(page, "Please script:two", phone)
        wait_for(lambda: "Script two done" in (last(page) or {}).get("text", ""), 20)
        done(page)
        reqs2 = posts(mock, n0)
        u2 = usage_of(page, "#chat_log .chatusage")
        r["two"] = u2
        if not u2 or u2["requests"] != 3 or u2["prompt"] != want_prompt(reqs2) or u2["completion"] != 47:
            problems.append(f"{tag}: a question with two tool rounds: {u2} (want 3 requests, prompt {want_prompt(reqs2)}, 47 out)")
        if "3 requests, " not in page.locator("#chat_log .chatusage").last.inner_text():
            problems.append(f"{tag}: the line does not say 3 requests")
        total = usage_of(page, "#chat_usage")
        r["total"] = total
        if not total or not u or not u2 or total["prompt"] != u["prompt"] + u2["prompt"] or total["requests"] != 4:
            problems.append(f"{tag}: the conversation's total: {total}")
        shot(ctx, page, f"{tag.replace(' ', '-')}-usage")
        if phone:
            return report(f"chatux usage {tag}", problems, r)
        # No counts from the service: an estimate, marked.
        use_custom(page, mock.base + "/nousage/v1", "test-key-1", "mock-large")
        ask(page, "no counts")
        done(page)
        ue = usage_of(page, "#chat_log .chatusage")
        if not ue or not ue["estimate"] or not page.locator("#chat_log .chatusage").last.inner_text().startswith("about "):
            problems.append(f"no counts sent: {ue}")
        if not usage_of(page, "#chat_usage")["estimate"] or "about" not in page.inner_text("#chat_usage"):
            problems.append(f"the total with an estimate in it: {page.inner_text('#chat_usage')!r}")
        # A service that refuses stream_options: asked again without it, and then never with it.
        use_custom(page, mock.base + "/strict/v1", "test-key-1", "mock-large")
        n0 = len(mock.entries())
        ask(page, "strict one")
        done(page)
        ask(page, "strict two")
        done(page)
        reqs3 = posts(mock, n0)
        r["strict"] = [("stream_options" in q["body"]) for q in reqs3]
        if r["strict"] != [True, False, False] or "You asked: strict two" not in (last(page) or {}).get("text", "") or last(page, "error"):
            problems.append(f"stream_options refused: requests with it {r['strict']}, error {last(page, 'error')}")
    except PlaywrightError as e:
        problems.append(f"{tag}: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report(f"chatux usage {tag}", problems, r)


TRACE_KEY = "trace-key-0123456789"
OTHER_KEY = "or-other-key-555666777"


def ux_trace(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors, accept_downloads=True)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatux trace", problems, r)
        open_chat(page)
        page.fill("#chat_key", OTHER_KEY)
        use_custom(page, mock.base + "/v1", TRACE_KEY, "mock-tools")
        mock.scripts["t"] = [[("run_js", {"code": "return 'traced ' + 6 * 7;"}), ("present", {"markdown": "**shown**", "title": "A block"})]]
        ask(page, "Please script:t")
        wait_for(lambda: "Script t done" in (last(page) or {}).get("text", ""), 20)
        done(page)
        with page.expect_download(timeout=10000) as d:
            page.click("#chat_trace")
        dl = d.value
        raw = open(dl.path(), encoding="utf-8").read()
        t = json.loads(raw)
        r["name"] = dl.suggested_filename
        if not re.fullmatch(r"chat-trace-\d{8}-\d{6}\.json", dl.suggested_filename):
            problems.append(f"the file's name: {dl.suggested_filename}")
        for key in (TRACE_KEY, OTHER_KEY, "test-key-1"):
            if key in raw:
                problems.append(f"the trace has the key {key}")
        svc = t.get("service") or {}
        if t.get("format") != "mkb-chat-trace" or svc.get("url") != mock.base + "/v1" or svc.get("model") != "mock-tools":
            problems.append(f"the trace's head: {({k: t.get(k) for k in ('format', 'service', 'settings')})}")
        roles = [m["role"] for m in t.get("messages", [])]
        r["roles"] = roles
        if roles != ["user", "assistant", "tool", "tool", "present", "assistant"]:
            problems.append(f"the trace's messages: {roles}")
        tool = next((m for m in t.get("messages", []) if m["role"] == "tool"), {})
        if (tool.get("name") != "run_js" or "6 * 7" not in tool.get("arguments", "") or "traced 42" not in (tool.get("result") or "") or
                tool.get("status") != "ok" or not isinstance(tool.get("ms"), int) or not (tool.get("at") or "").endswith("Z")):
            problems.append(f"the trace's tool call: {tool}")
        calls = next((m.get("tool_calls") for m in t.get("messages", []) if m.get("tool_calls")), None)
        if not calls or [x["name"] for x in calls] != ["run_js", "present"]:
            problems.append(f"the trace's assistant calls: {calls}")
        total = usage_of(page, "#chat_usage")
        u = t.get("usage") or {}
        if not total or u.get("prompt_tokens") != total["prompt"] or u.get("requests") != 2:
            problems.append(f"the trace's usage {u} against the page's {total}")
        if not all(m.get("usage") for m in t.get("messages", []) if m["role"] == "assistant"):
            problems.append("an answer in the trace has no usage")
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatux trace", problems, r)


TOOLLOG_SCRIPT = [[("run_js", {"code": "return 'one';"}), ("run_js", {"code": "return 'two';"}), ("read_page", {"selector": "#tab_memory"})]]
TOOL_VIEW_JS = """() => [...document.querySelectorAll('#chat_log li[data-role=tool]')].map((e) => { const p = e.querySelector('.chattoolout');
  return { mode: e.dataset.mode, h: Math.round(e.getBoundingClientRect().height), out: !!p && p.checkVisibility() }; })"""


def ux_toollog(ctx, mock, phone, scheme):
    tag = ("390 " if phone else "1280 ") + scheme
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, phone=phone, scheme=scheme, errors=errors)
    view = lambda: page.evaluate(TOOL_VIEW_JS)  # noqa: E731
    try:
        if not boot(ctx, page, problems, tag):
            return report(f"chatux toollog {tag}", problems, r)
        open_chat(page, phone)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools", phone)
        mock.scripts["log"] = TOOLLOG_SCRIPT
        ask(page, "Please script:log", phone)
        wait_for(lambda: "Script log done" in (last(page) or {}).get("text", ""), 20)
        done(page)
        lines = view()
        if len(lines) != 3 or not all(x["mode"] == "all" and x["out"] for x in lines):
            problems.append(f"{tag}: every call in full: {lines}")
        for mode in ("line", "none"):
            settings(page, phone)
            page.select_option("#chat_toollog", mode)
            press(page, "#chat_back", phone)
            lines = view()
            r[mode] = lines
            if mode == "line":
                if len(lines) != 3 or any(x["mode"] != "line" or x["out"] or x["h"] > 40 for x in lines):
                    problems.append(f"{tag}: one line per call: {lines}")
                press(page, "#chat_log li[data-role=tool] summary", phone)
                if not view()[0]["out"]:
                    problems.append(f"{tag}: a click on a call's line does not show its result")
            else:
                foot = page.locator("#chat_log .chatusage").last.inner_text()
                r["foot"] = foot
                if lines or "3 tool calls (hidden" not in foot:
                    problems.append(f"{tag}: hidden: {len(lines)} lines, the answer's line {foot!r}")
            shot(ctx, page, f"{tag.replace(' ', '-')}-toollog-{mode}")
        if stored(page).get("toolLog") != "none":
            problems.append(f"{tag}: not kept: {stored(page)}")
        if not phone:
            page.reload()
            open_chat(page)
            settings(page)
            if page.eval_on_selector("#chat_toollog", "e => e.value") != "none":
                problems.append("after a reload the tool calls' setting is lost")
    except PlaywrightError as e:
        problems.append(f"{tag}: {str(e)[:300]}")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report(f"chatux toollog {tag}", problems, r)


def cases_b(ctx, mock):
    out = []
    for phone, scheme in ((False, "light"), (True, "dark")):
        size = ("390 " if phone else "1280 ") + scheme
        out += [(f"chatux busy {size}", lambda p=phone, s=scheme: ux_busy(ctx, mock, p, s)),
                (f"chatux bubble {size}", lambda p=phone, s=scheme: ux_bubble(ctx, mock, p, s)),
                (f"chatux usage {size}", lambda p=phone, s=scheme: ux_usage(ctx, mock, p, s)),
                (f"chatux toollog {size}", lambda p=phone, s=scheme: ux_toollog(ctx, mock, p, s))]
    return out + [("chatux trace", lambda: ux_trace(ctx, mock))]
