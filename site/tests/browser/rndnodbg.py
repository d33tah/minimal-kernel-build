"""Seeds of rndway without the debugger: v86's own loop runs the machine
(the page's v86.wasm does not export its interpreter), plan A3l."""

import json
import random
import re
import time

from tests.browser.common import report, show_tab, wait_for
from tests.browser.hprun import MINI
from tests.browser.rndops import DEAD_RE, RUN_FILE, no_debugger_ops


def no_exports(route):
    """v86.wasm as another build has it: the interpreter's name is not there to export."""
    r = route.fetch()
    route.fulfill(status=200, headers={"content-type": "application/wasm"},
                  body=r.body().replace(b"gen11interpreter3run", b"gen11interpreter3rux"))


# Text and tips of the tab shown.
TEXT_JS = """() => { const p = document.querySelector('.panel:not([hidden])'), out = [p ? p.innerText : ''];
  for (const e of document.querySelectorAll('[title]')) if (e.getClientRects().length) out.push(e.title);
  for (const id of ['hp_status', 'run_status', 'run_text', 'runbadge_state']) { const e = document.getElementById(id); if (e) out.push(e.textContent); }
  return out; }"""


def no_debugger_texts(page, bad):
    """While v86's own loop runs the machine, no tab says that none runs or that a replay does."""
    seen = {}
    for t in ("machine", "memory", "page", "debugger", "calls", "source", "snapshots", "events", "quests", "settings", "machine"):
        show_tab(page, t)
        page.wait_for_timeout(250)
        for text in page.evaluate(TEXT_JS):
            m = DEAD_RE.search(text)
            if m:
                seen[t] = text[max(0, m.start() - 20):m.end() + 60]
    if seen:
        bad.append(f"a machine runs, the tabs say: {seen}")
    return seen


def run_no_debugger(ctx, label, seed):
    """A seed without the debugger (v86.wasm does not export its interpreter)."""
    rng, problems, t0 = random.Random(f"no debugger {seed}"), [], time.monotonic()
    ops = no_debugger_ops(rng)
    bctx = ctx.browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    running = "window.MKB && MKB.emulator && MKB.emuReady && MKB.runState === 'jit' && !MKB.stepper"
    try:
        page = bctx.new_page()
        page.on("pageerror", lambda e: problems.append(f"seed {seed}: page error {str(e)[:300]}"))
        page.route("**/v86.wasm*", no_exports)
        page.goto(f"{ctx.base}/index.html?kernel={MINI}&speed=full&count=0")
        page.wait_for_function(running, timeout=120000)
        for op in ops:
            bad = []
            if op == "tabs":
                no_debugger_texts(page, bad)
            elif op in ("boot", "reload"):
                if op == "boot":
                    show_tab(page, "machine")
                    page.click("#boot")
                else:
                    page.reload()
                page.wait_for_timeout(300)
                page.wait_for_function(running, timeout=120000)
            elif op == "speed":
                show_tab(page, "machine")
                page.select_option("#dbg_speed", "100000")
            elif op == "clock":
                show_tab(page, "machine")
                page.select_option("#clock_mips", rng.choice(["10", "100", "real"]))
            elif op == "keys":
                show_tab(page, "machine")
                page.click("#screen_container", position={"x": 4, "y": 4})
                page.keyboard.type("ab", delay=30)
            else:
                show_tab(page, "snapshots")
                page.wait_for_timeout(500)
                if op == "save":
                    page.click("#snap_save")
                    wait_for(lambda: page.inner_text("#snap_status").startswith("Saved"), 60, 0.1)
                    if not re.search(r"\(.*not counted", page.inner_text("#snap_status")):
                        bad.append(f"not counted, saved as {page.inner_text('#snap_status')[:160]!r}")
                elif op == "runfile":
                    page.set_input_files("#run_file", {"name": "run.mkbrun.json", "mimeType": "application/json",
                                                       "buffer": json.dumps(RUN_FILE).encode()})
                    page.wait_for_timeout(2500)
                elif page.locator("#snapshots button.restore:enabled").count():
                    page.locator("#snapshots button.restore:enabled").first.click()
                    page.wait_for_timeout(1500)
            page.wait_for_timeout(700)
            show_tab(page, "machine")
            if page.evaluate("!MKB.emulator.is_running() && MKB.runState === 'jit'"):
                bad.append("it says that the machine runs, and it does not")
            said = page.text_content("#count_text")
            if page.evaluate("MKB.emuReady") and not said.startswith("Not counted"):
                bad.append(f"the count line says {said[:200]!r}")
            problems += [f"seed {seed}: after {op}: {x}" for x in bad]
        no_debugger_texts(page, problems)
    except Exception as e:  # noqa: BLE001 (one seed that fails leaves the others)
        problems.append(f"seed {seed}: {type(e).__name__}: {str(e)[:400]}")
    finally:
        bctx.close()
    return report(label, problems, {}, seed=seed, boot="no debugger", ops=" ".join(ops), seconds=round(time.monotonic() - t0))
