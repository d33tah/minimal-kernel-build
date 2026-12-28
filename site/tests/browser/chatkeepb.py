"""The second half of suite chatkeep (C2d, track B; tests/browser/chatkeep.py has the suite and the first half):

- repeat (1280): a call the model makes again with the same arguments after it failed gets the note that it failed
  before and with what; a third time it is not run (the operator's dump: one failing call retried in a row); two
  narrations sent at once with seconds 0 (all 27 of the dump's were) each get their reading time on the page;
- edges (700x500): a plan without steps is refused; with no room beside the chat the narration goes over the
  conversation, clear of the buttons, and the model is told; Stop ends a narration's wait at once;
- goal (1280): the user's task, the messages they add while the model works and the model's plan (the plan tool, shown
  in the chat) go with every request, so an added "do not cover the X" does not replace the tour;
- history (1280): after 8 rounds older long tool results go to the model as one line (the trace keeps them whole, with
  the system prompt and its version); the footer says the last request's input;
- tour (minified-linux, 1280 light): the operator's 09:46 tour request replayed as the new system prompt asks it to be
  done: a plan first, then per stop narrate, move the machine, open the line in the Source panel and mark it, explain;
  every stop has its source line, its mark and a narration with a reading time, the header (title) stays the same,
  Back to stays inside the reverse history; three stops shot at 1280 light.
"""

import json
import re
import time

from playwright.sync_api import Error as PlaywrightError

from tests.browser.common import report, wait_for
from tests.browser.chat import chat_state, new_page, boot, open_chat, use_custom, ask, last, done
from tests.browser.chattools import run_script, results, posts
from tests.browser.chatkeep import geom

LOG_JS = """() => [...document.querySelectorAll('#chat_log > li')].map((e) => ({ role: e.dataset.role, tool: e.dataset.tool || '',
  status: e.dataset.status || '', text: e.innerText, current: e.dataset.current || '',
  now: (e.querySelector('[aria-current=step]') || {}).textContent || '' }))"""

REPEAT_SCRIPT = [[("read_source", {"path": "nosuch/file.c"})], [("read_source", {"path": "nosuch/file.c"})],
                 [("read_source", {"path": "nosuch/file.c"})], [("read_source", {"path": "boot/hello.c", "from": 1, "to": 2})],
                 [("narrate", {"title": "Krok 1", "text": "Przejmuję kontrolę.", "seconds": 0}),
                  ("narrate", {"text": "Na maszynie siedzi hello, uruchamiam od zera.", "seconds": 0})]]


def keep_repeat(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatkeep repeat", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        page.evaluate("""() => { window.__narr = []; new MutationObserver(() => { const n = document.getElementById('mkb_narrate');
          if (n && n.textContent !== (window.__narr.at(-1) || [])[0]) window.__narr.push([n.textContent, Date.now()]); })
          .observe(document.body, { subtree: true, childList: true, characterData: true }); }""")
        reqs, ended = run_script(page, mock, "rep", REPEAT_SCRIPT, None, timeout=60)
        out = [x[2] or "" for x in results(reqs[-1]["body"])] if reqs else []
        r["results"] = [o[:200] for o in out]
        if len(out) != 6:
            problems.append(f"the script did not end: {len(out)} results")
            return report("chatkeep repeat", problems, r)
        if not out[0].startswith("error:") or "failed before" in out[0]:
            problems.append(f"the first failure: {out[0][:300]}")
        if not out[1].startswith(out[0]) or "this exact call failed before in this task with: " not in out[1] or "change the approach" not in out[1]:
            problems.append(f"the repeat after a failure has no note: {out[1][:400]}")
        if not out[2].startswith("error: not run: this exact call (same tool, same arguments) failed 2 times"):
            problems.append(f"the third repeat ran: {out[2][:300]}")
        if out[3].startswith("error:"):
            problems.append(f"another call after the repeats: {out[3][:200]}")
        log = page.evaluate(LOG_JS)
        st = [x["status"] for x in log if x["tool"] == "read_source"]
        if st != ["error", "error", "error", "ok"]:
            problems.append(f"the log's read_source lines: {st}")
        a, b = json.loads(out[4] or "{}"), json.loads(out[5] or "{}")
        narr = page.evaluate("window.__narr")
        r["narrate"] = [a, b, narr]
        gap = (narr[1][1] - narr[0][1]) / 1000 if len(narr) > 1 else 0
        if a.get("reading_seconds", 0) < 3 or b.get("waited_for_the_previous", 0) < 2 or gap < a.get("reading_seconds", 99) - 0.5:
            problems.append(f"two narrations at once: the first not given its reading time: {a} {b}, shown {gap:.1f} s")
        if b.get("title") != "Krok 1" or not narr or not narr[-1][0].startswith("Krok 1 Na maszynie"):
            problems.append(f"the title did not stay: {b} {narr[-1:]}")
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatkeep repeat", problems, r)


GOAL_SCRIPT = [[("plan", {"steps": "1. Look at the machine\n2. Show hello_main\n3. Sum up"})],
               [("run_js", {"code": "await new Promise((r) => setTimeout(r, 2500)); return 'looked';"})],
               [("plan", {"current": 2}), ("open_source", {"path": "boot/hello.c", "line": 20})],
               [("plan", {"current": 4})]]
TASK = "Please script:goal give me a tour of hello_main"


def system_of(req):
    msgs = (req.get("body") or {}).get("messages") or []
    return msgs[0]["content"] if msgs and msgs[0].get("role") == "system" else ""


def keep_goal(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatkeep goal", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        mock.scripts["goal"] = GOAL_SCRIPT
        mock.sticky.add("goal")
        n0 = len(mock.entries())
        ask(page, TASK)
        wait_for(lambda: page.locator("#chat_log li[data-role=tool][data-tool=run_js][data-status=running]").count() == 1, 15)
        log = page.evaluate(LOG_JS)
        plan = next((x for x in log if x["role"] == "plan"), None)
        r["plan shown"] = plan
        if not plan or plan["current"] != "1" or "Look at the machine" not in plan["now"] or "Sum up" not in plan["text"]:
            problems.append(f"the plan in the chat: {plan}")
        if any(x["tool"] == "plan" for x in log):
            problems.append("the plan's call is shown as a tool line besides the plan")
        ask(page, "nie zasłoń mi przycisku X w górnym prawym")
        wait_for(lambda: chat_state(page)["busy"] == "0", 30)
        reqs = posts(mock, n0)
        r["requests"] = len(reqs)
        if len(reqs) != 5 or "Script goal done after 4 rounds." not in (last(page) or {}).get("text", ""):
            problems.append(f"the script did not go on after the added message: {len(reqs)} requests, {(last(page) or {}).get('text')!r}")
            return report("chatkeep goal", problems, r)
        s1, s3, s4 = system_of(reqs[1]), system_of(reqs[2]), system_of(reqs[3])
        r["system"] = s3[s3.find("# The task now"):][:600]
        for k, s in ((1, s1), (2, s3), (3, s4)):
            if f'"{TASK}"' not in s or "1. Look at the machine" not in s:
                problems.append(f"request {k + 1}: the task or the plan is not in the system message: {s[-500:]!r}")
        if '- "nie zasłoń mi przycisku X w górnym prawym"' not in s3 or "No plan yet" in s3:
            problems.append(f"the added message is not listed as added: {s3[-500:]!r}")
        if "2. Show hello_main  <- now" not in s4 or "1. Look at the machine  (done)" not in s4:
            problems.append(f"the plan moved on is not sent: {s4[-400:]!r}")
        if "No plan yet" not in system_of(reqs[0]):
            problems.append(f"the first request: {system_of(reqs[0])[-300:]!r}")
        log = page.evaluate(LOG_JS)
        plans = [x for x in log if x["role"] == "plan"]
        if len(plans) != 1 or plans[0]["current"] != "4":
            problems.append(f"one plan in the chat, all done at the end: {plans}")
        page.screenshot(path=str(ctx.shots / "chatkeep-1280-light-plan.png"))
        # A new question drops the plan; "go on" keeps it.
        ask(page, "plain please")
        done(page)
        q = posts(mock)[-1]
        if "No plan yet" not in system_of(q) or '"plain please"' not in system_of(q):
            problems.append(f"a new question: {system_of(q)[-300:]!r}")
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        mock.sticky.discard("goal")
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatkeep goal", problems, r)


HIST_SCRIPT = [[("run_js", {"code": f"return 'round {k} first line\\n' + 'y'.repeat(1000);"})] for k in range(11)]


def keep_history(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors, accept_downloads=True)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatkeep history", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        page.evaluate("""() => { window.__status = []; new MutationObserver(() => { const s = document.getElementById('chat_status');
          if (s) window.__status.push(s.textContent); }).observe(document.getElementById('chat_panel'),
          { subtree: true, childList: true, characterData: true }); }""")
        reqs, ended = run_script(page, mock, "hist", HIST_SCRIPT, None, timeout=60)
        out = [x[2] or "" for x in results(reqs[-1]["body"])] if reqs else []
        r["first"] = [o[:90] for o in out[:4]]
        if len(out) != 11:
            problems.append(f"the script did not end: {len(out)} results")
            return report("chatkeep history", problems, r)
        short = [o.startswith("[an older result, shortened by the chat: returned \"round ") for o in out]
        if short != [True] * 3 + [False] * 8 or not all("characters in all" in o for o in out[:3]):
            problems.append(f"shortened results of the last request: {short}: {out[0][:200]}")
        if not all(len(o) > 1000 for o in out[3:]):
            problems.append("the last 8 rounds' results are not whole")
        sizes = [len(json.dumps(q["body"]["messages"])) for q in reqs]
        r["request sizes"] = sizes
        if sizes[-1] > sizes[8] + 3000:
            problems.append(f"the requests grow past round 8: {sizes}")
        # The footer: the last request's input, while it runs and after.
        foot = page.inner_text("#chat_usage")
        r["footer"] = foot
        if not re.search(r"last request [\d,]+ in", foot):
            problems.append(f"the footer has no last request: {foot!r}")
        if not any("last request" in t for t in page.evaluate("window.__status")):
            problems.append("the status line never said the last request's input")
        with page.expect_download(timeout=10000) as d:
            page.click("#chat_trace")
        t = json.loads(open(d.value.path(), encoding="utf-8").read())
        tools = [m for m in t.get("messages", []) if m["role"] == "tool"]
        sp = t.get("system_prompt") or {}
        r["trace"] = [len(tools), sp.get("version")]
        if len(tools) != 11 or not all(len(m.get("result") or "") > 1000 for m in tools):
            problems.append("the trace does not keep every result whole")
        if not re.match(r"mkb-chat-prompt \d+", sp.get("version") or "") or "# Recipes" not in (sp.get("text") or "") or \
                "# The task now" not in (sp.get("text") or ""):
            problems.append(f"the trace's system prompt: {str(sp)[:300]}")
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatkeep history", problems, r)


TITLE = "Tour: the last functions before /init"
STOPS = [("kernel_init", "init/main.c", 162), ("kernel_init_freeable", "init/main.c", 152), ("console_on_rootfs", "init/main.c", 140),
         ("kernel_execve", "fs/exec.c", 582)]


def stop_round(k, fn, path, line, move):
    return [("plan", {"current": k + 2}), ("narrate", {"text": f"Now I {'run to' if move else 'open'} {fn}."})] + \
        ([move] if move else []) + \
        [("show_source", {"path": path, "line": line, "label": fn}),
         ("narrate", {"text": f"Stop {k + 1}: {fn} ({path}:{line}). This is one of the last functions the kernel runs before it "
                              "starts /init, the first user program.", "wait": True})]


TOUR_SCRIPT = [
    [("plan", {"steps": "Boot minified-linux paused at kernel_init\n" + "\n".join(f"Stop at {s[0]}" for s in STOPS) + "\nSum up"}),
     ("narrate", {"title": TITLE, "text": "Now I boot minified-linux and stop at kernel_init."})],
    [("select_kernel", {"kernel": "minified-linux", "timeout": 300}), ("boot", {"pause_at": "kernel_init", "timeout": 300})],
] + [stop_round(k, fn, path, line, ("run_to", {"target": fn, "timeout": 120}) if k else None) for k, (fn, path, line) in enumerate(STOPS)] + [
    # Back to inside the reverse history: the page steps a stretch first (run_to went there with the JIT).
    [("step", {"count": 3000}), ("back_to", {"target": "kernel_execve"}), ("plan", {"current": 7}),
     ("narrate", {"text": "Back at kernel_execve, inside the stretch the page stepped. That was the tour."})],
]
# Every narration the page shows: its title (the box's header) and how long it stays.
NARR_JS = """() => { window.__tour = []; new MutationObserver(() => { const n = document.getElementById('mkb_narrate');
  if (!n) return; const k = n.textContent; if ((window.__tour.at(-1) || {}).text === k) return;
  window.__tour.push({ text: k, title: (n.querySelector('strong') || {}).textContent || '', seconds: n.dataset.seconds }); })
  .observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true }); }"""
SRC_JS = """() => { const p = document.getElementById('src_panel'), m = document.querySelector('.mkbmark'),
    l = document.querySelector('.mkbmarklabel');
  return { src: p && p.getClientRects().length ? p.innerText.slice(0, 200) : '', mark: m ? m.innerText.trim().slice(0, 120) : '',
    markLine: m ? m.dataset.line || '' : '', inSrc: !!m && !!m.closest('#src_panel'), marks: document.querySelectorAll('.mkbmark').length,
    label: l && !l.hidden ? l.textContent : '' }; }"""


def keep_tour(ctx, mock):
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatkeep tour", problems, r)
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        page.evaluate(NARR_JS)
        mock.scripts["tour"] = TOUR_SCRIPT
        n0 = len(mock.entries())
        ask(page, "Please script:tour Take control, plan and give me a tour of the last functions before /init. I close the chat.")
        shots, stops = 0, []
        end = time.monotonic() + 900
        while time.monotonic() < end:
            n = page.evaluate("() => (document.getElementById('mkb_narrate') || {}).textContent || ''")
            m = re.search(r"Stop (\d): (\w+)", n)
            if m and m.group(1) not in [x[0] for x in stops]:
                stops.append((m.group(1), page.evaluate(SRC_JS)))
                if shots < 3:
                    shots += 1
                    page.screenshot(path=str(ctx.shots / f"chatkeep-1280-light-tour-stop{shots}.png"))
                    if shots == 1:
                        page.click("#chat_close")  # the operator closes the chat for the tour
            if chat_state(page)["busy"] == "0":
                break
            time.sleep(0.2)
        reqs = posts(mock, n0)
        out = [x for x in results(reqs[-1]["body"])] if reqs else []
        r["results"] = [(x[0], (x[2] or "")[:140]) for x in out]
        r["stops"] = stops
        if len(out) != sum(len(x) for x in TOUR_SCRIPT):
            problems.append(f"the tour did not end: {len(out)} results of {sum(len(x) for x in TOUR_SCRIPT)}")
        bad = [(x[0], (x[2] or "")[:200]) for x in out if (x[2] or "").startswith("error")]
        if bad:
            problems.append(f"failed calls in the tour: {bad}")
        for k, (fn, path, line) in enumerate(STOPS):
            got = next((s for n, s in stops if n == str(k + 1)), None)
            if not got or not got["inSrc"] or got["markLine"] != str(line) or fn.split("_")[0] not in got["src"] + got["mark"] or \
                    got["marks"] != 1 or got["label"] != fn:
                problems.append(f"stop {k + 1} ({fn}): the Source panel and the mark: {got}")
        shown = [json.loads(x[2]) for x in out if x[0] == "show_source" and (x[2] or "").startswith("{")]
        if len(shown) != len(STOPS) or not all(s.get("visible") for s in shown):
            problems.append(f"show_source: the user did not see every stop's line: {shown}")
        tour = page.evaluate("window.__tour")
        r["narrations"] = [(x["title"], x["seconds"], x["text"][:50]) for x in tour]
        if len(tour) < 2 * len(STOPS) + 2 or any(x["title"] != TITLE for x in tour):
            problems.append(f"the header did not stay {TITLE!r}: {[x['title'] for x in tour]}")
        if any(x["seconds"] in ("0", "until the next", None) or not x["seconds"] for x in tour):
            problems.append(f"a narration without a reading time: {[x['seconds'] for x in tour]}")
        back = next((json.loads(x[2] or "{}") for x in out if x[0] == "back_to"), {})
        if not back.get("reached") or "reverse history starts" in json.dumps(back):
            problems.append(f"Back to left the reverse history: {str(back)[:300]}")
        plan = [x for x in page.evaluate(LOG_JS) if x["role"] == "plan"]
        if len(plan) != 1 or plan[0]["current"] != "7" or "Sum up" not in plan[0]["text"]:
            problems.append(f"the plan: {plan}")
        sys0 = system_of(reqs[0]) if reqs else ""
        if "# Recipes" not in sys0 or "A tour or a demo: first call plan" not in sys0:
            problems.append("the tour's requests lack the system prompt's recipes")
        if shots < 3:
            problems.append(f"only {shots} stops shot")
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatkeep tour", problems, r)


LONG = " ".join(["The narration of a long stop explains what the machine does here and why."] * 6)
EDGE_SCRIPT = [[("plan", {"steps": "  \n "}), ("narrate", {"text": "In a small window the box goes under the chat's buttons."})],
               [("narrate", {"text": LONG, "wait": True})]]


def keep_edges(ctx, mock):
    """A plan without steps; a window with no room beside the chat (700x500): the box over the conversation, clear of
    the buttons, and a note to the model; Stop during a narration's wait ends it at once."""
    problems, r, errors = [], {}, []
    c, page = new_page(ctx, errors=errors)
    try:
        if not boot(ctx, page, problems, "1280"):
            return report("chatkeep edges", problems, r)
        page.set_viewport_size({"width": 700, "height": 500})
        open_chat(page)
        use_custom(page, mock.base + "/v1", "test-key-1", "mock-tools")
        mock.scripts["edge"] = EDGE_SCRIPT
        n0 = len(mock.entries())
        ask(page, "Please script:edge")
        if not wait_for(lambda: "running" in (page.evaluate(LOG_JS)[-1:] or [{}])[0].get("text", "") and
                        len(posts(mock, n0)) >= 2, 30, step=0.2):
            problems.append(f"the second round's narration did not start: {page.evaluate(LOG_JS)[-2:]}")
        out = [x[2] or "" for x in results(posts(mock, n0)[-1]["body"])]
        r["results"] = [o[:300] for o in out]
        if len(out) != 2 or out[0] != "error: plan needs steps (one per line)":
            problems.append(f"a plan without steps: {out[:1]}")
        n = json.loads(out[1]) if len(out) == 2 and out[1].startswith("{") else {}
        if "over the chat's conversation" not in n.get("place", "") or "Peek" not in n.get("note", ""):
            problems.append(f"700x500: the narration's place and note: {n}")
        g = geom(page)
        r["geom"] = {k: g[k] for k in ("panel", "narrate", "hidden")}
        if g["hidden"] or not g["narrateOnTop"]:
            problems.append(f"700x500: the chat's buttons covered or the box under something: {g}")
        page.screenshot(path=str(ctx.shots / "chatkeep-700x500-light-narrate.png"))
        t0 = time.time()
        page.click("#chat_stop")
        if not wait_for(lambda: chat_state(page)["busy"] == "0", 5, step=0.1):
            problems.append(f"Stop did not end the narration's wait: {page.evaluate(LOG_JS)[-2:]}")
        r["stopped_in"] = round(time.time() - t0, 2)
    except PlaywrightError as e:
        problems.append(f"stopped by an error: {str(e)[:300]} (r: {r})")
    finally:
        c.close()
    if errors:
        problems.append(f"page errors: {errors[:3]}")
    return report("chatkeep edges", problems, r)


def cases_b(ctx, mock):
    return [("chatkeep repeat", lambda: keep_repeat(ctx, mock)), ("chatkeep edges", lambda: keep_edges(ctx, mock)),
            ("chatkeep goal", lambda: keep_goal(ctx, mock)),
            ("chatkeep history", lambda: keep_history(ctx, mock)), ("chatkeep tour", lambda: keep_tour(ctx, mock))]
