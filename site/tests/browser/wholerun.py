"""Browser test suites wholerun and wholerun_debian (test_browser.py
--suites): what belongs to a run comes back with it as a whole, or the page
says it is not known (plan A3k): its stages, end, entry, counts and inputs
after a Restore (also after a reload and from a bookmark), a replay, a step
back; and what Run to says and does where it cannot stop. Driven with the
page's own controls; tables of control combinations are in ways.py, random
ones in rndway.py."""

import json
import re
import time

import jscov
from tests.browser.common import report, show_tab, wait_for
from tests.browser.hprun import DEBIAN, MINI, steps
from tests.browser.preentry import STOPPED_JS
from tests.browser.rndnodbg import no_exports
from tests.browser.rndway import Rnd, num
from tests.browser.ways import still

PROMPT_STEPPED, PROMPT_JIT = 1446429767, 1508693176


def boot(**kw):
    return {"speed": "full", "count": 1, "clock": "10", "paused": 0, "ff": 1, **kw}


class Page:
    """A page of its own with a Rnd on it."""

    def __init__(self, browser, base, kernel, b, problems, tag, ctx=None):
        self.ctx = ctx or browser.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=True)
        self.own = ctx is None
        self.page = self.ctx.new_page()
        self.row = Rnd(self.page, base, kernel, b, problems, tag)

    def __enter__(self):
        self.row.page.goto(f"{self.row.base}/index.html?kernel={self.row.kernel}{self.row.query}")
        self.row.page.wait_for_function("(n) => window.MKB && MKB.stepper && MKB.image && MKB.image.name === n && MKB.runState !== 'off'",
                                        arg=self.row.kernel, timeout=300000)
        show_tab(self.row.page, "machine")
        return self.row

    def __exit__(self, *exc):
        self.page.close()
        if self.own:
            self.ctx.close()


def shown(row):
    """What belongs to the run, as the page shows it (the unique EIPs are the
    recordings' of this machine)."""
    v = row.view()
    return {"rows": {r[0]: (r[1], r[3]) for r in v["rows"]}, "end": v["end"], "entry": v["entrySteps"],
            "irq0": re.search(r"IRQ0 (\S+)", v["clock"])[1], "steps": v["steps"]}


def same_shown(row, got, want, what):
    for k, v in want.items():
        if got[k] != v:
            row.bad(f"{what}: {k} {got[k]!r}, saved {v!r}")


# Two boots with different ends: the first's end is restored in the second's page.
TWO_ENDS = {
    "1000/µs, then 10/µs": (boot(clock="1000"), ["clock:10"]),
    "1000/µs, then 100/µs": (boot(clock="1000"), ["clock:100"]),
    "panic stepped, then JIT": (boot(), ["count:off"]),
    "JIT, then panic stepped": (boot(count=0), ["count:on"]),
}


def wr_two_ends(browser, base, problems, r):
    """The end of one run restored after another run's end, in the same
    page, after a reload, and with a bookmark's Restore (D2: "Kernel panic ...
    after -2,967,859 instructions", "end: not reached" on a halted CPU)."""
    for name, (b, picks) in TWO_ENDS.items():
        with Page(browser, base, MINI, b, problems, name) as row:
            row.act("toend", 180)
            first = shown(row)
            row.check("the first end", None)
            row.act("save", 60)
            row.act("mark", 60)
            for op in [*picks, "boot", "toend"]:
                row.act(op, 180)
            second = shown(row)
            if second["steps"] == first["steps"]:
                row.bad(f"both ends are at {first['steps']:,} (test setup)")
            r[name] = [first["steps"], second["steps"]]
            for what, ops in (("restored", ["restore:0"]), ("bookmark", ["boot", "toend", "bmrestore"]), ("reloaded", ["reload", "restore:0"]),
                              ("reloaded, bookmark", ["reload", "bmrestore"])):
                for op in ops:
                    row.act(op, 180)
                same_shown(row, shown(row), first, what)
                row.check(what, None)


def wr_mixed_pause(browser, base, problems, r):
    """A snapshot from before the kernel's lines, restored after an end: no
    stage of that run stays, and its own come when it gets there."""
    with Page(browser, base, MINI, boot(paused=1, speed="1000000"), problems, "before the stages") as row:
        for op in ["save", "run:300", "save"]:
            row.act(op, 60)
        mid = shown(row)
        row.act("toend", 180)
        row.act("restore:1", 60)
        same_shown(row, shown(row), mid, "restored")
        row.check("restored", None)
        # At the reset vector there is no entry, nor anything that has run.
        row.act("restore:0", 60)
        v = row.check("restored at reset", None)
        r["at reset"] = [v["entry"], v["count"]]
        if "Entered" in v["entry"] or "Counted" in v["count"]:
            row.bad(f"at the reset vector: {v['entry']!r}, {v['count']!r}")
        row.act("toend", 180)
        row.check("the end again", None)


def wr_fast_forward(browser, base, problems, r):
    """At 1000/µs the fast-forward's slice runs the minified Linux past its
    entry to its end before it goes back: its lines were found at
    2,000,001, before the kernel."""
    with Page(browser, base, MINI, boot(clock="1000", speed="100000"), problems, "fast-forward at 1000/µs") as row:
        wait_for(lambda: row.page.evaluate("MKB.stepper.sinceEntry >= 0 && !MKB.ffActive"), 120, 0.05)
        row.pause()
        v = row.check("the entry", None)
        r["paused"] = [v["steps"], v["rows"]]
        row.act("speed:full", 60)
        row.act("toend", 180)
        v = row.check("the end", None)
        r["end"] = [v["steps"], v["end"]]


# Start another machine (button) and press Pause before its kernel entry,
# past count n (ff: on the fast-forward), where the page yields next after
# the stepper moved: [count, the entry's], or null after ms. The hooks are on
# the stepper's class, so they are there before the machine is: run() (it
# steps), noteJit() (a slice of the JIT, fastforward.js jitChunk) and
# jumpForget() (a slice run again: a replay's way to the entry). v86's
# main_loop() is each CPU's own. (A timer had to fire in the 0.3 s that the
# fast-forward takes: on CI runners it came too late, two cases failed and
# one waited until the job was cancelled after 6 hours.)
PRESS_JS = """([button, n, ms, ff]) => new Promise((done, fail) => {
  const was = MKB.stepper, P = Object.getPrototypeOf(MKB.stepper), names = ['run', 'noteJit', 'jumpForget'];
  const kept = names.map((k) => [k, Object.hasOwn(P, k), P[k]]);
  if (kept.some(([, , f]) => typeof f !== 'function')) { fail(new Error('the stepper lacks one of ' + names)); return; }
  const want = () => MKB.stepper && MKB.stepper !== was && (!ff || MKB.ffActive) && MKB.stepper.steps >= n && MKB.stepper.sinceEntry < 0;
  let over = false;
  const end = (v) => { over = true; for (const [k, own, f] of kept) if (own) P[k] = f; else delete P[k]; clearTimeout(limit); done(v); };
  const limit = setTimeout(() => end(null), ms);
  const press = () => {
    const b = document.getElementById('dbg_pause');
    if (over || !want() || b.disabled) return;
    b.click();
    end([MKB.stepper.steps, MKB.stepper.sinceEntry]);
  };
  for (const [k, , f] of kept)
    P[k] = function (...a) { const r = f.apply(this, a); if (!over && want()) queueMicrotask(press); return r; };
  document.getElementById(button).click(); })"""


def wr_ff_held(browser, base, problems, r):
    """Pause on the fast-forward (pressed inside the page, so it lands there),
    then Step: the way there is left, and the page says so, also after Step
    back, Save, Restore and Step again."""
    with Page(browser, base, MINI, boot(count=0, clock="1000"), problems, "a held fast-forward") as row:
        row.act("toend", 120)
        show_tab(row.page, "machine")
        at = row.page.evaluate(PRESS_JS, ["boot", 200000, 60000, True])
        still(row.page)
        row.booted(False)
        held = row.page.evaluate("[MKB.stepper.steps, MKB.stepper.sinceEntry, MKB.stepper.ffHeld]")
        r["pressed at, held"] = [at, held]
        if not at or held[1] >= 0 or not held[2]:
            row.bad(f"Pause at {at} did not hold the fast-forward: {held} (test setup)")
            return
        for what, ops in (("Step", ("step",)), ("Step back, Save, Restore, Step", ("back", "save", "restore:0", "step"))):
            for op in ops:
                row.act(op, 60)
            said = row.view()["count"]
            r[what] = said
            if "another run than the untouched one" not in said or f"the fast-forward to the kernel entry left at {held[0]:,}" not in said:
                row.bad(f"{what} at {steps(row.page):,}: {said[:400]!r}")


def wr_replayed_end(browser, base, problems, r):
    """A replay of a run up to its halted end ends halted too: the page says so."""
    with Page(browser, base, MINI, boot(), problems, "replay to the end") as row:
        row.act("toend", 180)
        first = shown(row)
        for op in ("runfile", "replay"):
            row.act(op, 180)
            got = shown(row)
            r[op] = got["end"]
            same_shown(row, {**got, "irq0": first["irq0"]}, first, op)
            row.check(op, None)


def wr_back_rows(browser, base, problems, r):
    """Stepped back one instruction from the JIT's end, inside the slice that
    wrote the kernel's lines: they are on the screen, so not "not reached"."""
    with Page(browser, base, MINI, boot(count=0), problems, "back from the JIT's end") as row:
        row.act("toend", 180)
        at = steps(row.page)
        row.act("back", 60)
        v = row.check("Step back", None)
        r["back"] = [at, v["steps"], v["rows"][:2]]
        if v["steps"] != at - 1:
            row.bad(f"Step back from {at:,} went to {v['steps']:,}")


def wr_texts(browser, base, problems, r):
    """Texts that contradicted themselves or the machine (D7, D8)."""
    with Page(browser, base, MINI, boot(paused=1, count=0), problems, "JIT from reset") as row:
        v = row.check("nothing run", None)
        r["nothing has run"] = v["count"]
        row.act("toend", 120)
        v = row.check("the end", None)
        r["banner"] = v["end"]
        if f"after {v['steps']:,} instructions from reset" not in v["end"]:
            row.bad(f"the JIT ran from reset to {v['steps']:,}: {v['end']!r}")
    with Page(browser, base, MINI, boot(paused=1, count=0, speed="100000"), problems, "slow, count off, nothing run") as row:
        v = row.check("nothing run", None)
        r["slow, nothing has run"] = v["count"]
        row.act("stepn:1000", 60)
        row.check("Step 1,000", None)
    with Page(browser, base, MINI, boot(paused=1, count=0, speed="100000"), problems, "JIT Run to, restored") as row:
        for op in ("run:300", "speed:full", "runto:do_exit", "save", "restore:0"):
            row.act(op, 120)
            v = row.check(op, None)
        r["after a JIT Run to"] = v["count"]
        # Stepped on slowly, and not counted: the line does not say counting.
        row.act("speed:10", 60)
        row.page.click("#dbg_continue")
        wait_for(lambda: row.page.evaluate("MKB.runState === 'stepped'"), 10, 0.02)
        row.page.wait_for_timeout(600)
        said = row.page.text_content("#count_text")
        r["running slowly"] = said
        if row.page.evaluate("MKB.counting") or re.search(r"\bCounting\b", said) or "instructions so far" not in said:
            row.bad(f"stepped on without counting: {said[:300]!r}")
        row.pause()


def old_record(row, i, js):
    """The i-th snapshot saved by row, made in the page's list as an older
    page wrote it, by js (a function of its meta)."""
    row.page.evaluate("([id, f]) => eval(f)(MKB.snapById(id).meta)", [row.saved[i], js])


def wr_older(browser, base, problems, r):
    """Records as older pages wrote them (edited in this page's list, as in
    suite restoreway): one past its prompt says that it is, not where; one
    without a count says that it is not counted; one whose untouched run has
    stopped in another state here says so. And the stages: a line the JIT
    writes after one the stepper found, the text before the entry."""
    b = boot(paused=1, count=0)
    with Page(browser, base, MINI, b, problems, "older records") as row:
        for op in ("runto:start_kernel", "save", "save"):
            row.act(op, 120)
        old_record(row, 0, "(m) => { m.stop.whole = false; m.stop.textSeen |= 4; m.stop.way = { ...m.stop.way, past: true, hist: [{ at: 0, kind: 'step', free: false }] }; }")
        old_record(row, 1, "(m) => { m.steps = null; delete m.stop; delete m.run; }")
        row.act("restore:0", 60)
        rows = {x[0]: x[1:] for x in row.view()["rows"]}
        r["past its prompt"] = rows.get("(initramfs) prompt")
        if rows.get("(initramfs) prompt") != ["not known", "not known", "not known"]:
            row.bad(f"a record past its prompt: {rows}")
        row.act("restore:1", 60)
        v = row.view()
        r["no count"] = [v["rows"][-1], v["count"], v["badge"]]
        if v["rows"][-1][1:] != ["not counted", "not known", "not counted"] or "Not counted" not in v["count"] or "not counted" not in v["badge"]:
            row.bad(f"a record without a count: {r['no count']}")
    # An older page's run only stepped, its Run to not told from one with
    # the JIT. What this browser keeps of the untouched run's stop is made
    # another one's, so that the run's stop differs from it.
    with Page(browser, base, MINI, boot(paused=1, speed="1000000"), problems, "an older stepped run") as row:
        for op in ("stepn:1000000", "save", "toend"):
            row.act(op, 120)
        kept = row.page.evaluate("""() => { const k = MKB.STOPS_KEY, list = JSON.parse(localStorage.getItem(k) || '[]');
          localStorage.setItem(k, JSON.stringify(list.map(([key]) => [key, 'another one']))); return list.length; }""")
        old_record(row, 0, "(m) => { m.stop.whole = false; delete m.stop.way; m.run.taint = { at: 0, t: 0, why: 'a Run to with the JIT and breakpoints' }; }")
        row.act("restore:0", 60)
        row.act("toend", 120)
        r["another state"] = [kept, row.view()["count"]]
        if kept != 1 or "it stopped in another state" not in r["another state"][1]:
            row.bad(f"an older run that ended elsewhere: {r['another state']}")
    with Page(browser, base, MINI, b, problems, "a line after the JIT") as row:
        # After "Hello, World!" (at 2,127,302), before "Still alive" (at 2,129,172).
        for op in ("stepn:1000000", "stepn:1000000", "stepn:128500", "toend"):
            row.act(op, 60)
        rows = {x[0]: x[1:] for x in row.view()["rows"]}
        r["Hello stepped, Still alive by the JIT"] = [rows["Hello, World!"], rows["Still alive"]]
        if num(rows["Hello, World!"][2]) is None or rows["Still alive"][0] != "run by the JIT":
            row.bad(f"the lines: {rows['Hello, World!']}, {rows['Still alive']}")


SEEN_JS = """() => { window.SEEN = []; const el = document.getElementById('count_text');
  const look = () => { const s = MKB.stepper;
    if (s.sinceEntry < 0 && s.steps > 0 && MKB.runState === 'stepped' && !window.SEEN.includes(el.textContent)) window.SEEN.push(el.textContent); };
  new MutationObserver(look).observe(el, { childList: true, characterData: true, subtree: true });
  setInterval(look, 5); }"""


def wr_before_entry(browser, base, problems, r):
    """Slow runs step BIOS and setup as fast as they can, so the lines from
    before the entry are read inside the page: none counts from the entry."""
    for speed in ("10", "100000"):
        tag = f"before the entry at {speed}/s"
        with Page(browser, base, MINI, boot(paused=1, speed=speed), problems, tag) as row:
            row.page.evaluate(SEEN_JS)
            row.page.click("#dbg_continue")
            wait_for(lambda: row.page.evaluate("MKB.stepper.sinceEntry >= 0"), 120, 0.05)
            seen = row.page.evaluate("window.SEEN")
            r[tag] = [len(seen), seen[:2]]
            if not seen:
                row.bad("no count line was seen before the entry (test setup)")
            wrong = [t for t in seen if "from the kernel entry" in t]
            if wrong:
                row.bad(f"before the entry: {wrong[:2]}")
            row.pause()


def wr_clock_in_replay(browser, base, problems, r):
    """Another clock picked during a replay: the replay stops there and the
    page says so, also for a run file of an older page, without a way."""
    for what, js in (("this run", None), ("an older page's file", "way")):
        with Page(browser, base, MINI, boot(speed="1000000"), problems, f"clock in a replay, {what}") as row:
            row.act("toend", 120)
            page = row.page
            row.save_file()
            if js:
                with open(row.file) as f:
                    run = json.load(f)
                run.pop("way", None)
                row.file = str(row.file) + ".old"
                with open(row.file, "w") as f:
                    json.dump(run, f)
            cdp = page.context.new_cdp_session(page)
            cdp.send("Emulation.setCPUThrottlingRate", {"rate": 6})
            page.evaluate("document.getElementById('run_status').setAttribute('data-replay', '')")
            if js:
                page.set_input_files("#run_file", row.file)
            else:
                page.click("#run_replay")
            show_tab(page, "machine")
            wait_for(lambda: page.evaluate("MKB.runState === 'stepped' && MKB.stepper.steps > 1000"), 60, 0.005)
            at = steps(page)
            page.select_option("#clock_mips", "100")
            cdp.send("Emulation.setCPUThrottlingRate", {"rate": 1})
            wait_for(lambda: page.evaluate("document.getElementById('run_status') && document.getElementById('run_status').dataset.replay === 'stopped'"), 20, 0.1)
            show_tab(page, "snapshots")
            r[what] = [at, page.inner_text("#run_status")]
            if page.get_attribute("#run_status", "data-replay") != "stopped" or "the clock was changed" not in r[what][1]:
                row.bad(f"a clock picked at {at:,} of a replay: {r[what]}")
            row.pause()
            said = row.view()["count"]
            r[what + ", after"] = said
            if "the clock set to 100/µs" not in said:
                row.bad(f"after the replay stopped: {said[:300]!r}")


def wr_keys(browser, base, problems, r):
    """The typed keys the clock line counts are the run's: after a Save,
    a Restore, a reload, a replay, and stepped back before them."""
    with Page(browser, base, MINI, boot(paused=1, speed="100000"), problems, "typed keys") as row:
        page = row.page

        def keys(what, n):
            show_tab(page, "machine")
            text = page.text_content("#guest_in")
            r[what] = text[-60:]
            if f"{n} scancode{'' if n == 1 else 's'} recorded" not in text:
                row.bad(f"{what}: {text!r}, want {n}")
        row.act("run:300", 60)
        row.act("save", 60)
        show_tab(page, "machine")
        page.click("#screen_container", position={"x": 4, "y": 4})
        page.keyboard.type("ab", delay=40)
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        row.act("stepn:1000", 60)
        n = row.page.evaluate("MKB.INPUT.log.reduce((n, e) => n + (e.keys ? e.keys.length : 0), 0)")
        if n < 4:
            row.bad(f"{n} scancodes of a, b (test setup)")
        keys("typed", n)
        row.act("save", 60)
        row.act("backn:1000", 60)
        row.act("restore:0", 60)
        keys("restored from before them", 0)
        row.act("restore:1", 60)
        keys("restored", n)
        row.act("replay", 120)
        keys("replayed", n)
        row.act("reload", 60)
        row.act("restore:1", 60)
        keys("reloaded, restored", n)


def not_counted(row, what, r):
    """v86's own loop ran: no count after it, anywhere the page shows one."""
    v = row.view()
    r[what] = [v["rows"], v["count"], v["end"], v["badge"]]
    now = next(x for x in v["rows"] if x[0] == "now")
    stop = [x for x in v["rows"] if x[0] in ("(initramfs) prompt", "halted", "panic, stopped")]
    for x in [now, *stop]:
        if any(num(c) is not None for c in x[1:]) or "not counted" not in x[1:]:
            row.bad(f"{what}: {x}, but v86's own loop ran uncounted")
    if not stop:
        row.bad(f"{what}: no stop in the rows {v['rows']}")
    if re.search(r"\d[\d,]* instructions", v["count"] + v["end"] + v["badge"]):
        row.bad(f"{what}: counts instructions: {v['count']!r} {v['end']!r} {v['badge']!r}")
    if "counted from here" in v["entry"]:
        row.bad(f"{what}: the entry line says {v['entry']!r}")


def wr_real(browser, base, problems, r):
    """Real time at full speed: v86's own loop runs uncounted (D3's numbers)."""
    with Page(browser, base, MINI, boot(count=0, clock="real"), problems, "real time") as row:
        row.act("toend", 120)
        not_counted(row, "end", r)
        row.act("save", 60)
        show_tab(row.page, "snapshots")
        text = row.page.inner_text(f"#snapshots tr[data-id='{row.saved[0]}']")
        r["row"] = text
        if "not counted" not in text or re.search(r"instruction [\d,]+", text):
            row.bad(f"the snapshot's row: {text!r}")
        row.act("clock:10", 60)
        row.act("reload", 60)
        row.act("restore:0", 60)
        not_counted(row, "reloaded, restored", r)


# The page's two 250 ms watchers of v86's own loop, held: the test runs them
# itself, in the order it picks.
WATCH_HOLD_JS = """{ const si = window.setInterval; window.MKB_WATCH = {};
window.setInterval = function (f, ms, ...a) {
    if (f && (f.name === "watchPanicText" || f.name === "watchJitEnd")) { window.MKB_WATCH[f.name] = f; return 0; }
    return si.call(this, f, ms, ...a); }; }"""


def wr_real_missed(browser, base, problems, r):
    """Real time at full speed: v86's own loop writes the stage lines and
    halts between two looks of watchPanicText, and watchJitEnd sees the halt
    first (rndway seed 23055 on live 05e90438f, 1 run in 12). The rows of the
    lines on the screen are reached all the same."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=True)
    ctx.add_init_script(WATCH_HOLD_JS)
    try:
        with Page(browser, base, MINI, boot(count=0, clock="real"), problems, "real time, end seen first", ctx) as row:
            page = row.page
            page.wait_for_function("MKB.runState === 'jit' && MKB.stepper.dead() && /Still alive/.test(MKB.stepper.screenText())", timeout=120000)
            if not page.evaluate("typeof MKB_WATCH.watchJitEnd === 'function' && typeof MKB_WATCH.watchPanicText === 'function'"):
                row.bad("the page's watchers were not held (test setup)")
                return
            page.evaluate("MKB_WATCH.watchJitEnd()")
            page.wait_for_function("MKB.runState === 'paused'", timeout=30000)
            still(page)
            v = row.view()
            rows = {x[0]: x[1:] for x in v["rows"]}
            r["rows"] = v["rows"]
            for line in ("Hello, World!", "Still alive"):
                if line not in v["screen"]:
                    row.bad(f"the screen does not show {line!r} (test setup)")
                elif rows[line][0] in ("not reached", "counting..."):
                    row.bad(f"row {line!r} says {rows[line]}, the screen shows it")
            not_counted(row, "end", r)
    finally:
        ctx.close()


def wr_real_paused(browser, base, problems, r):
    """A3ze item 1 (verifier v3zd/s/h6/stagerace-Still-0-390x844-dark-01-paused, 7 runs in 8): real time at full speed,
    the person stops v86's own loop right as a stage line shows: Pause (Machine tab), the run badge's Pause, or a speed
    picked (the page steps from there). The page's 250 ms watchers are held, so only the stop itself can read the
    screen: the rows of the lines it shows are "run by the JIT" (they said "not reached", or "not counted" where the
    stepper found the line later)."""
    for how in ("pause", "badge", "speed"):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=True)
        ctx.add_init_script(WATCH_HOLD_JS)
        try:
            with Page(browser, base, MINI, boot(count=0, clock="real"), problems, f"real time, {how} as a line shows", ctx) as row:
                page = row.page
                line = "Still alive" if how == "badge" else "Hello, World!"
                page.wait_for_function(f"MKB.runState === 'jit' && MKB.stepper.screenText().includes({json.dumps(line)})", timeout=120000)
                if not page.evaluate("typeof MKB_WATCH.watchJitEnd === 'function' && typeof MKB_WATCH.watchPanicText === 'function'"):
                    row.bad("the page's watchers were not held (test setup)")
                    continue
                if how == "pause":
                    page.click("#dbg_pause")
                elif how == "badge":
                    page.click("#runbadge_toggle")
                    page.click("#runbadge_pause")
                else:
                    page.select_option("#dbg_speed", "1000")
                    page.wait_for_function("MKB.runState !== 'jit'", timeout=30000)
                    r[how + ": then"] = page.evaluate("MKB.runState")
                    page.wait_for_timeout(1000)
                    if page.evaluate("MKB.runState") != "paused":
                        page.click("#dbg_pause")
                page.wait_for_function("MKB.runState === 'paused'", timeout=30000)
                still(page)
                v = row.view()
                rows = {x[0]: x[1:] for x in v["rows"]}
                r[how] = v["rows"]
                if line not in v["screen"]:
                    row.bad(f"{how}: the screen does not show {line!r} (test setup)")
                for x in ("Hello, World!", "Still alive"):
                    if x in v["screen"] and rows[x][0] != "run by the JIT":
                        row.bad(f"{how}: row {x!r} says {rows[x]}, the screen shows it (v86's own loop wrote it)")
        finally:
            ctx.close()


def wr_real_halted(browser, base, problems, r):
    """Real time picked after the CPU halted for good, then Continue: v86's
    own loop has nothing to run, so the count stays true. Also after a Step
    back, where Continue first goes back to the halt (rndway seed 631)."""
    for back in (False, True):
        tag = "halted, real time" + (", after a Step back" if back else "")
        with Page(browser, base, MINI, boot(count=0, paused=1), problems, tag) as row:
            row.act("toend", 120)
            end = shown(row)
            for op in ("clock:real", *(("back",) if back else ())):
                row.act(op, 60)
            # (The step "end" does not press Continue at the end.)
            row.page.evaluate("() => { const e = MKB.emulator, run = e.run; e.run = function (...a) { e.startedHere = true; return run.apply(this, a); }; }")
            show_tab(row.page, "machine")
            row.page.click("#dbg_continue")
            row.page.wait_for_timeout(1500)
            still(row.page)
            if row.page.evaluate("!!MKB.emulator.startedHere"):
                row.bad("v86's own loop was started on a CPU halted for good")
            got, v = shown(row), row.view()
            r[tag] = [got["rows"]["now"], v["count"][:200]]
            if not row.page.evaluate("MKB.stepper.dead()") or got["steps"] != end["steps"]:
                row.bad(f"at {got['steps']:,}, halted at {end['steps']:,} (test setup)")
            if got["rows"] != end["rows"] or got["end"] != end["end"]:
                row.bad(f"rows {got['rows']}, end {got['end']!r}, before {end['rows']}, {end['end']!r}")
            if "Not counted" in v["count"] or f"{end['steps']:,}" not in v["count"] or "not counted" in v["badge"]:
                row.bad(f"the count line says {v['count']!r}, the badge {v['badge']!r}")


def wr_stop_known(browser, base, problems, r):
    """One Step at the reset vector, then the JIT: its slices end where the
    untouched run's do (measured), so it stops in the same state. The page
    says this can be another run until it has seen the untouched run stop, in
    any tab, then that it is not; a run that did not get there is another.
    (Without the site's stops.json, which knows this boot: suite stops.)"""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    ctx.route("**/stops.json*", lambda route: route.fulfill(status=404, body=""))
    try:
        b = boot(paused=1, count=0)
        with Page(browser, base, MINI, b, problems, "one Step, then the JIT", ctx) as row:
            for op in ("step", "toend"):
                row.act(op, 120)
            end = shown(row)
            r["before"] = row.view()["count"]
            if "This can be another run" not in r["before"]:
                row.bad(f"the untouched run not seen: {r['before']!r}")
            with Page(browser, base, MINI, b, problems, "untouched", ctx) as ref:
                ref.act("toend", 120)
                if shown(ref)["steps"] != end["steps"]:
                    ref.bad(f"ends at {shown(ref)['steps']:,}, with one Step at {end['steps']:,} (test setup)")
            row.page.bring_to_front()
            wait_for(lambda: "another run" not in row.page.text_content("#count_text"), 5, 0.1)
            r["after"] = row.view()["count"]
            if "another run" in r["after"] or "in the same state" not in r["after"]:
                row.bad(f"the untouched run seen in another tab: {r['after']!r}")
        with Page(browser, base, MINI, b, problems, "a Run to, then the JIT", ctx) as row:
            for op in ("runto:start_kernel", "toend"):
                row.act(op, 120)
            r["other end"] = row.view()["count"]
            if "This is another run" not in r["other end"] or steps(row.page) == end["steps"]:
                row.bad(f"ends at {steps(row.page):,}, the untouched at {end['steps']:,}: {r['other end']!r}")
    finally:
        ctx.close()


def wr_run_to(browser, base, problems, r):
    """Run to a function that ran already: the page says so at once, and at
    the end that it was not reached again."""
    with Page(browser, base, MINI, boot(paused=1, speed="1000000", count=0, ff=0), problems, "Run to again") as row:
        row.act("runto:rest_init", 120)
        row.act("step", 60)
        show_tab(row.page, "debugger")
        row.page.fill("#dbg_addr", "rest_init")
        row.page.click("#dbg_runto")
        wait_for(lambda: "ran before" in row.page.inner_text("#dbg_status"), 5, 0.02)
        r["while it runs"] = row.page.inner_text("#dbg_status")
        wait_for(lambda: row.page.evaluate(STOPPED_JS), 120, 0.1)
        still(row.page)
        r["at the end"] = said = row.page.inner_text("#dbg_status")
        for text in (r["while it runs"], said):
            if "ran before" not in text:
                row.bad(f"a Run to a function that ran: {text[:300]!r}")
        if "not reached before the end" not in said:
            row.bad(f"at the end: {said[:300]!r}")


def prompt(row, what, want, secs=1500):
    """At Debian's prompt, its row with the count want."""
    row.stop(secs)
    v = row.view()
    cells = next((x for x in v["rows"] if x[0] == "(initramfs) prompt"), None)
    if not cells or num(cells[3]) != want or v["steps"] != want:
        row.bad(f"{what}: at {v['steps']:,}, the prompt's row says {cells}, want {want:,}")
    return shown(row)


def wd_prompts(browser, base, problems, r):
    """The JIT's and the stepped run's prompts, each restored after the
    other's, and the stepped one after a reload (dq1, dq2)."""
    with Page(browser, base, DEBIAN, boot(count=0), problems, "Debian's prompts") as row:
        jit = prompt(row, "JIT", PROMPT_JIT)
        row.act("save", 120)
        for op in ("count:on", "boot"):
            row.act(op, 120)
        stepped = prompt(row, "stepped", PROMPT_STEPPED)
        row.act("save", 120)
        for what, i, want in (("JIT, restored", 0, jit), ("stepped, restored", 1, stepped)):
            row.act(f"restore:{i}", 120)
            same_shown(row, shown(row), want, what)
        row.act("reload", 120)
        row.act("restore:1", 120)
        same_shown(row, shown(row), stepped, "stepped, reloaded and restored")
        r["prompts"] = [jit, stepped]


def wd_real(browser, base, problems, r):
    """Debian on real time from its boot, and from a pause under the JIT: no
    count after v86's own loop (D3: the prompt "at 0 from the entry")."""
    with Page(browser, base, DEBIAN, boot(count=0, clock="real"), problems, "Debian on real time") as row:
        row.stop(600)
        not_counted(row, "from the boot", r)
    with Page(browser, base, DEBIAN, boot(count=0), problems, "Debian, real time from a pause") as row:
        for op in ("pauseat:500000000", "clock:real", "toend"):
            row.act(op, 900)
        not_counted(row, "from a pause", r)


def wd_saved(browser, base, problems, r):
    """Debian's prompt, 29 MB, saved, and the page closed as soon as it says
    Saved: the record must be readable in a new page (item 12). Service
    workers are blocked: 6276ca3ff's page lost the record each time so, and
    never with them (why is not known)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        saved_and_closed(browser, base, problems, r, ctx)
    finally:
        ctx.close()


def saved_and_closed(browser, base, problems, r, ctx):
    with Page(browser, base, DEBIAN, boot(count=0), problems, "a large record, the page closed", ctx) as row:
        prompt(row, "JIT", PROMPT_JIT)
        # Not row.act("save"): it waits after "Saved".
        show_tab(row.page, "snapshots")
        row.page.wait_for_timeout(800)
        row.page.click("#snap_save")
        row.page.wait_for_function("document.getElementById('snap_status').textContent.startsWith('Saved')", timeout=120000)
        rid = row.page.evaluate("MKB.snapshots[0].id")
        row.page.close()
        time.sleep(2)
        page = ctx.new_page()
        page.goto(f"{base}/index.html?kernel={DEBIAN}&paused=1")
        page.wait_for_function("(id) => window.MKB && MKB.snapById && MKB.snapById(id)", arg=rid, timeout=120000)
        r["read back"] = got = page.evaluate("""async (id) => { const s = MKB.snapById(id);
          try { return [(await s.data.arrayBuffer()).byteLength, s.data.size]; } catch (e) { return [e.name, s.data.size]; } }""", rid)
        if got[0] != got[1]:
            row.bad(f"the record of {got[1]:,} bytes, saved and the page closed: {got[0]}")


def wd_run_to(browser, base, problems, r):
    """Run to with the JIT past 500M: rest_init ran at 462,775,005, so it
    cannot stop there; the page says that it may have run and stops at the
    prompt. run_init_process runs later (1,059,387,434 stepped) and stops,
    also where an IRQ0 is due at its breakpoint. Its state there is that
    function's first instruction, with nothing of it run."""
    for name in ("run_init_process", "rest_init"):
        with Page(browser, base, DEBIAN, boot(count=0), problems, f"Debian, Run to {name}") as row:
            row.act("pauseat:500000000", 900)
            at = steps(row.page)
            show_tab(row.page, "debugger")
            row.page.fill("#dbg_addr", name)
            row.page.click("#dbg_runto")
            wait_for(lambda: "Running to" in row.page.inner_text("#dbg_status"), 5, 0.02)
            started = row.page.inner_text("#dbg_status")
            t0 = time.monotonic()
            done = wait_for(lambda: row.page.evaluate("MKB.runState === 'paused' && !MKB.ffActive && !MKB.REV.busy"), 600, 0.3)
            still(row.page)
            said = row.page.inner_text("#dbg_status")
            pa = row.page.evaluate("[MKB.stepper.nextPhys(), MKB.stepper.symStart[MKB.stepper.symName.indexOf('run_init_process')]]")
            r[name] = [at, steps(row.page), started, said, f"{time.monotonic() - t0:.0f} s"]
            if not done or "not known whether it ran before" not in started:
                row.bad(f"from {at:,}: {started!r}, then {said!r} at {steps(row.page):,}")
            elif name == "run_init_process" and (pa[0] != pa[1] or not said.startswith("Stopped at")):
                row.bad(f"{said!r}, next at {pa[0]:#x}, the function at {pa[1]:#x}")
            elif name == "rest_init" and (not row.page.evaluate("!!MKB.stepper.prompt") or "not reached before the prompt" not in said):
                row.bad(f"a function that ran already: {said!r} at {steps(row.page):,}")


def wr_no_debugger(browser, base, problems, r):
    """Without the debugger v86's own loop runs the machine: the menu toggle
    and the speed menu say so (they said "off" and 1k/s)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        page.route("**/v86.wasm*", no_exports)
        page.goto(f"{base}/index.html?kernel=hello")
        page.wait_for_function("window.MKB && MKB.emulator && MKB.runState === 'jit'", timeout=120000)
        page.wait_for_timeout(700)
        got = page.evaluate("""() => [!!MKB.stepper, document.getElementById('runbadge_toggle').dataset.state,
          document.getElementById('runbadge_state').textContent, document.getElementById('runbadge_speed').textContent,
          document.getElementById('dbg_speed').value]""")
        r["running"] = got
        if got[0] or got[1] != "run" or "running" not in got[2] or got[3] != "full" or got[4] != "full":
            problems.append(f"without the debugger: {got}")
        page.select_option("#dbg_speed", "1000")
        page.wait_for_timeout(300)
        r["1k/s picked"] = page.evaluate("[document.getElementById('dbg_speed').value, MKB.runState]")
        if r["1k/s picked"] != ["full", "jit"]:
            problems.append(f"without the debugger, 1k/s picked: {r['1k/s picked']}")
    finally:
        ctx.close()


CONTRAST_JS = """() => { const rgb = (s) => s.match(/[\\d.]+/g).slice(0, 3).map(Number);
  const lum = (c) => c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; })
    .reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
  return [...document.querySelectorAll('.regs .chg')].filter((e) => e.getClientRects().length).map((e) => {
    const a = lum(rgb(getComputedStyle(e).backgroundColor)), b = lum(rgb(getComputedStyle(e.querySelector('b')).color));
    return [e.dataset.reg, Math.round((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) * 10) / 10]; }); }"""
CURSOR_JS = """() => { const c = document.getElementById('screen_container').getBoundingClientRect();
  return [...document.querySelectorAll('#screen_text > div > div')].map((e) => { const q = e.getBoundingClientRect(), p = e.parentElement.getBoundingClientRect();
    return { top: q.top, bottom: q.bottom, rowTop: p.top, rowBottom: p.bottom, boxBottom: c.bottom, shown: getComputedStyle(e).display !== 'none' }; }); }"""


def wr_look(browser, base, problems, r):
    """The text cursor in its row of the screen (it was drawn below the
    screen), and the changed registers' names readable, light and dark."""
    for scheme in ("light", "dark"):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, color_scheme=scheme)
        try:
            page = ctx.new_page()
            page.goto(f"{base}/index.html?kernel={MINI}&paused=1&speed=full&count=1")
            page.wait_for_function("window.MKB && MKB.stepper && MKB.runState === 'paused'", timeout=120000)
            show_tab(page, "debugger")
            # (SeaBIOS shows its cursor after about 1.3 M instructions; one Step n takes 5 s at most.)
            page.fill("#dbg_n", "350000")
            for _ in range(4):
                page.click("#dbg_stepn")
                page.wait_for_timeout(500)
                still(page)
            got = page.evaluate(CONTRAST_JS)
            r[f"{scheme}: contrast"] = got
            if not got or any(c < 4.5 for _, c in got):
                problems.append(f"{scheme}: the changed registers' names, contrast {got}")
            show_tab(page, "machine")
            cur = [c for c in page.evaluate(CURSOR_JS) if c["shown"]]
            r[f"{scheme}: cursor"] = cur
            if not cur:
                problems.append(f"{scheme}: no cursor on the screen at {steps(page):,} (test setup)")
            for c in cur:
                if c["top"] < c["rowTop"] - 0.5 or c["bottom"] > c["rowBottom"] + 0.5 or c["bottom"] > c["boxBottom"]:
                    problems.append(f"{scheme}: the cursor is outside its row: {c}")
        finally:
            ctx.close()


def run_cases(ctx, label, cases):
    failed = False
    for fn in cases:
        problems, r = [], {}
        t0 = time.monotonic()
        try:
            fn(ctx.browser, ctx.base, problems, r)
        except Exception as e:  # noqa: BLE001 (one case that fails leaves the others)
            problems.append(f"{type(e).__name__}: {str(e)[:500]}")
        failed |= report(label, problems, r, case=fn.__name__, seconds=round(time.monotonic() - t0))
    return failed


def suite_wholerun(ctx):
    return run_cases(ctx, "wholerun", (wr_two_ends, wr_mixed_pause, wr_fast_forward, wr_ff_held, wr_replayed_end, wr_back_rows, wr_texts, wr_before_entry, wr_older,
                                       wr_clock_in_replay, wr_keys, wr_real, wr_real_missed, wr_real_paused, wr_real_halted,
                                       wr_stop_known, wr_run_to, wr_no_debugger, wr_look))


def suite_wholerun_debian(ctx):
    # (Debian's boots under coverage take about 20 times as long: site/jscov.py.)
    jscov.hold()
    try:
        return run_cases(ctx, "wholerun_debian", (wd_prompts, wd_real, wd_saved, wd_run_to))
    finally:
        jscov.release()
