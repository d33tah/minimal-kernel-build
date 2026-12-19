"""Browser test suites rndway and rndway_debian (test_browser.py --suites):
random sequences of the page's own controls (plans A3k and A3l; rndops.py
makes them). A seed gives a boot and 3 to 8 controls; then Continue runs to
the stop. After every control what the page shows must be true for the
machine shown (rows, end, entry, menus, count line, counts), and the end
must be the untouched run's of the same boot exactly where the page does
not call it another run. What the page says while paused that Continue will
do (the notice, the speed menu) must be what Continue then does. A
snapshot brings its count box and stepping time back. No two stops are
kept in the browser under one key.

The test keeps its own record of which boot and initrd the machine and each
snapshot, bookmark and run file is of; it never asks the page which run it
shows, and it sees what ran by its own hooks (rndops.py).

A run that went another way for a while can get back to the untouched run's
state (README). The page can tell only at the stop, where this browser has
seen the untouched run stop: for an equal end that the page calls another
run, the untouched run is run in another tab of the same browser and the
page read again (the seed's "taught" in its line).

--fuzz-seeds and --fuzz-from: other seeds. MKB_RND_OPS: these ops in their place
(separated by spaces), with the seed's boot or MKB_RND_BOOT's ("speed=full count=0 ...")."""

import os
import random
import re
import time

from playwright.sync_api import Error as PlaywrightError

import jscov
from tests.browser.common import report, show_tab, snap_click, snap_rows, snap_save, wait_for
from tests.browser.hprun import DEBIAN, MINI, steps
from tests.browser.pickway import ANOTHER
from tests.browser.preentry import STOPPED_JS
from tests.browser.restored import SAME, STATE_JS
from tests.browser.rndnodbg import run_no_debugger
from tests.browser.rndops import (CONTINUE_RE, CUT_JS, NO_DEBUGGER_EVERY, PAIRS, PATCH_JS, RAN_INIT_JS, RAN_TAKE_JS, STOPS_JS,
                                  TIME_RE, WENT_RE, debian_boot, debian_ops, initrd_file, mini_boot, mini_ops)
from tests.browser.ways import Row, still

# 23055: v86's own loop ran a machine to its end on real time, then the run file was replayed: the replay is a new
# machine at instruction 0, which the test still took for the one v86's own loop had run (A3u2: the model kept "own"
# across a replay; a bookmark's Replay did not). Then initrd:A booted a machine on real time that v86's own loop ran
# to its end before the look, and the model did not look for that after an initrd pick (a race of the test: seen in
# one run of three).
# (25002, A3w: a replay that ends at the kernel entry, where its run's JIT stretch starts, was taken to have run it.)
# (29003, A3y: a run to its end under the JIT, stepped back 100,000, replayed: its replay ends in the middle of what the
# JIT ran, and Continue went on under the JIT to 2,128,807, 488 before the untouched run's stop, and the page said
# nothing of another run.)
# (30092, A3y: keys typed after a step back, one step, a step back over it: the keys go in again where they were typed,
# and the page foretold nothing until the run stopped "although it went another way: keys typed at 2,128,295".)
SEEDS = [*range(20, 48), 23055, 25002, 29003, 30092, 33076]
SEEDS_DEBIAN = range(1, 3)
# Instructions from each row to the end, in every stepped run of the minified
# Linux on a virtual clock (on real time the timer interrupts between them
# vary; a Run to, or the count switched off, can run the rest under the JIT, whose count of the same
# instructions differs a little from stepping's, here and on 6276ca3ff).
TO_END = {"Hello, World!": 2372, "Still alive": 502, "exit(0)": 106, "panic() entered": 3}

VIEW_JS = """() => { const st = MKB.stepper, c = st.cpu, t = (id) => document.getElementById(id).textContent;
  const sel = document.getElementById('dbg_speed');
  return { rows: [...document.querySelectorAll('#counters tbody tr')].map((tr) => [...tr.children].map((x) => x.textContent.trim())),
    count: t('count_text'), end: t('end_banner'), entry: t('entry_info'), entrySteps: document.getElementById('entry_info').dataset.steps || '',
    clock: t('vclock'), state: t('dbg_state'), badge: t('runbadge_state'), screen: t('screen_text'),
    full: sel.querySelector('option[value=full]').textContent, speed: sel.value, pick: document.getElementById('clock_mips').value,
    box: document.getElementById('count').checked, counting: MKB.counting, rs: MKB.runState, ff: MKB.ffActive, steps: st.steps,
    irq0: st.irq0, dead: c.in_hlt[0] !== 0 && !(c.get_eflags() & 0x200), virtual: MKB.CLOCK.virtual }; }"""


def num(text):
    """A count as the page writes it, or None."""
    return int(text.replace(",", "")) if re.fullmatch(r"-?[\d,]+", text or "") else None


def boot_url(b):
    return (f"&speed={b['speed']}&count={b['count']}&mips={b['clock']}" + ("&paused=1" if b["paused"] else "") +
            ("" if b["ff"] else "&fastforward=0") + (f"&mem={b['ram']}" if b.get("ram") else ""))


def stored_stops(page):
    """The stops kept in this browser: [[key, state], ...]."""
    return page.evaluate(STOPS_JS)


# The stop seen under each key, over all seeds: the same boot always stops there.
KEPT = {}


def pick_initrd(page, letter):
    """Pick an initrd file (or none): a new machine boots with it."""
    show_tab(page, "machine")
    page.evaluate("window.WAS = MKB.stepper")
    if letter:
        page.set_input_files("#initrd_file", initrd_file(letter))
    else:
        page.click("#initrd_clear")
    page.wait_for_function("MKB.stepper && MKB.stepper !== window.WAS && MKB.runState !== 'off'", timeout=60000)


# v86's own loop is started by emulator.run() only: a hook on it, not the
# page's record, says whether it ran since the last look (OWN_TAKE_JS). On
# V86's prototype (A3p): one on the emulator missed the machine a Boot made
# (seed 12079: Boot on the real-time clock; the look after it saw the new
# machine still running, the halted-for-good fallback in moved() came a few
# ms early, and the check after v86's own loop halted it took the counts
# shown for the page's own).
OWN_HOOK_JS = """() => { const P = window.V86 && V86.prototype;
  if (!P || P.ownHook) return;
  const run = P.run;
  P.ownHook = true;
  P.run = function (...a) { this.ownRan = true; return run.apply(this, a); }; }"""
OWN_TAKE_JS = """() => { const e = window.MKB && MKB.emulator, ran = !!(e && e.ownRan);
  if (e) e.ownRan = false;
  return ran; }"""


class Machine:
    """Which run the machine is: its boot and, for one paused at the reset
    vector, the menus when it first moved (they are its boot's)."""

    def __init__(self, boot, first=None, real=False, past=False, reclocked=False):
        self.boot, self.first, self.real, self.past = boot, first, real, past
        self.reclocked = reclocked  # it moved with another clock than its boot's
        self.ran_to = False  # a Run to ran in it
        self.keyed = False  # keys were typed
        self.jitted = False  # the JIT ran some of it past the fast-forward

    def copy(self):
        m = Machine(dict(self.boot), None if self.first is None else dict(self.first), self.real, self.past, self.reclocked)
        m.ran_to, m.keyed, m.jitted = self.ran_to, self.keyed, self.jitted
        return m

    def key(self):
        return tuple(sorted(self.boot.items())), tuple(sorted((self.first or {}).items()))


class Rnd(Row):
    """One seed's page, with the controls the tables do not have."""

    def __init__(self, page, base, kernel, boot, problems, tag):
        super().__init__(page, base, kernel, boot_url(boot), problems, tag)
        self.m = Machine({"initrd": "", "ram": 0, **boot}, None if boot["paused"] else {}, boot["clock"] == "real")
        self.models, self.file_model, self.marks, self.entries = [], None, [], {}
        self.own = False  # v86's own loop (real time) was seen running this machine
        self.initrd = ""  # the initrd file picked
        self.shown_at = {}  # snapshot or bookmark -> its count box and stepping time, where it was paused
        self.cut_model = None  # the run whose replay is paused

    def view(self):
        show_tab(self.page, "machine")
        return self.page.evaluate(VIEW_JS)

    def picks(self):
        v = self.page.evaluate(VIEW_JS)
        return {"speed": v["speed"], "count": int(v["box"]), "clock": v["pick"]}

    def booted(self, paused):
        """The boot of a machine that has just started: the menus' values."""
        q = self.page.url
        boot = {**self.picks(), "paused": int(paused), "ff": 0 if "fastforward=0" in q else 1, "initrd": self.initrd,
                "ram": self.page.evaluate("MKB.emuRam")}
        self.cut_model = None
        self.m = Machine(boot, None if paused else {}, boot["clock"] == "real")
        self.own = False

    def box_time(self):
        """The count box and the stepping time, where paused, else None."""
        v = self.view()
        t = TIME_RE.search(v["count"])
        return [v["box"], t[0] if t else ""] if v["rs"] == "paused" and not v["ff"] else None

    def same_box_time(self, key, was, what):
        """The run just restored (was: paused then) has its box and time back."""
        want, got = self.shown_at.get(key), self.box_time()
        if want and got and was and got != want:
            self.bad(f"after {what}: the count box and the stepping time are {got}, saved {want}")

    def foretold(self):
        """What the page says Continue will do (paused, not at the stop), or None."""
        page = self.page
        v = self.view()
        if v["rs"] != "paused" or v["ff"] or page.evaluate(STOPPED_JS) or page.evaluate("MKB.stepper.dead() || MKB.REV.busy"):
            return None
        page.evaluate(RAN_TAKE_JS)
        return {**v, "replay": page.evaluate("MKB.replayActive()")}

    def fulfilled(self, pre, op):
        """The same, after Continue ran (and stopped, or Pause)."""
        page = self.page
        v, ran = self.view(), page.evaluate(RAN_TAKE_JS)
        self.m.jitted = self.m.jitted or ran["jit"] + ran["bp"] > 0
        if not pre or v["rs"] != "paused" or v["ff"]:
            return
        at = f"paused at {pre['steps']:,}, then {op} to {v['steps']:,}"
        if pre["speed"] == "full" and pre["pick"] != "real" and ran["jit"] + ran["step"]:
            jit = "JIT" in pre["full"]
            wrong = (ran["jit"] == 0 and ran["step"] > 5000) if jit else (ran["first"] == "jit" if pre["replay"] else ran["jit"] > 0)
            if wrong:
                self.bad(f"{at}: the speed menu said {pre['full']!r}, it ran {ran}")
        if pre["replay"] or v["steps"] == pre["steps"] or not pre["virtual"] or pre["pick"] == "real":
            return
        said = CONTINUE_RE.search(pre["count"])
        if said and not WENT_RE.search(v["count"]) and (said[0].startswith("Continue") or page.evaluate("MKB.stepper.sinceEntry >= 0")):
            self.bad(f"{at}: the page foretold another run, and none came: {pre['count'][:400]!r}, then {v['count'][:300]!r}")
        # "Another run" has to be foretold as that. A run ahead known to stop as the untouched one, "although it
        # went another way", is foretold with these words.
        told = ANOTHER in pre["count"] if ANOTHER in v["count"] else WENT_RE.search(pre["count"])
        if not told and "Not known whether this is the untouched run" not in pre["count"] and WENT_RE.search(v["count"]):
            self.bad(f"{at}: the page foretold nothing: {pre['count'][:400]!r}, then {v['count'][:400]!r}")

    def replay_on(self, secs):
        """A replay is paused: Continue goes on with it, to its end, as it was recorded."""
        page = self.page
        show_tab(page, "machine")
        page.click("#dbg_continue")
        if not wait_for(lambda: not page.evaluate("MKB.replayActive()"), secs, 0.1):
            self.bad(f"the paused replay did not end: {steps(page):,}")
            raise RuntimeError("the replay did not end")
        still(page)

    def replay_left(self):
        """The replay that had been paused is over: which run the machine is."""
        page = self.page
        if not self.cut_model or page.evaluate("MKB.replayActive()"):
            return
        recorded, self.cut_model = self.cut_model, None
        self.own = False
        got = page.evaluate("MKB.INPUT.replay ? [MKB.INPUT.replay.ok, MKB.INPUT.replay.why] : [true, '']")
        # Left before its end, the machine is what was done to it since (self.m).
        if got[0]:
            self.m = recorded
        else:
            if not got[1].startswith("stopped"):
                self.bad(f"a replay paused and gone on with: {got[1]!r} at {steps(page):,}")

    def act(self, op, secs):
        page = self.page
        k, _, a = op.partition(":")
        self.m.boot["ram"] = self.m.boot["ram"] or page.evaluate("MKB.emuRam")
        if k in ("toend", "end") and page.evaluate("MKB.replayActive()") and page.evaluate("MKB.runState === 'paused' && !MKB.ffActive"):
            pre = self.foretold()
            self.replay_on(secs)
            self.fulfilled(pre, "Continue in the replay")
            self.replay_left()
        goes = k in ("run", "toend", "end") and page.evaluate("MKB.runState === 'paused' && !MKB.ffActive")
        pre = self.foretold() if goes else None
        self.do_op(op, k, a, secs)
        if k not in ("boot", "reload", "initrd", "restore", "bmrestore", "bmreplay", "replay", "runfile", "cut"):
            self.fulfilled(pre, op)
        self.replay_left()

    def do_op(self, op, k, a, secs):
        page = self.page
        before, picks = self.page.evaluate("[MKB.stepper.steps, MKB.runState]"), self.picks()
        paused = before[1] == "paused" and not page.evaluate("MKB.ffActive")
        stopped = page.evaluate(STOPPED_JS)
        page.evaluate(OWN_HOOK_JS)
        page.evaluate(OWN_TAKE_JS)
        if k in ("stepn", "backn"):
            show_tab(page, "debugger")
            page.fill("#dbg_n", a)
            if page.is_enabled("#dbg_" + k):
                page.click("#dbg_" + k)
                page.wait_for_timeout(500)
                still(page)
        elif k == "step":
            show_tab(page, "machine")
            if page.is_enabled("#dbg_step"):
                page.click("#dbg_step")
                page.wait_for_timeout(300)
                still(page)
        elif k == "back":
            show_tab(page, "machine")
            if page.is_enabled("#dbg_back"):
                page.click("#dbg_back")
                page.wait_for_timeout(500)
                still(page)
        elif k == "run":  # Continue (where it is paused), some ms, Pause
            show_tab(page, "machine")
            if page.is_enabled("#dbg_continue") and not page.evaluate("!!MKB.stepper.end"):
                self.cont()
            page.wait_for_timeout(int(a))
            self.look_running()
            self.pause()
        elif k == "pauseat":
            wait_for(lambda: steps(page) > float(a) or page.evaluate(STOPPED_JS), secs, 0.01)
            self.pause()
        elif k in ("toend", "end"):
            show_tab(page, "machine")
            if not stopped:
                if page.is_enabled("#dbg_continue"):
                    self.cont()
                self.look_running()
                self.stop(secs)
        elif k == "runto":
            show_tab(page, "debugger")
            page.fill("#dbg_addr", a)
            page.click("#dbg_runto")
            time.sleep(0.5)
            if not wait_for(lambda: page.evaluate("MKB.runState === 'paused' && !MKB.REV.busy && !MKB.ffActive"), secs, 0.1) or not still(page):
                self.bad(f"{op}: no stop at {steps(page):,}: {page.inner_text('#dbg_status')[:200]!r}")
                raise RuntimeError("Run to did not stop")
        elif k == "save":
            show_tab(page, "snapshots")
            page.wait_for_timeout(700)
            have = {x["id"] for x in snap_rows(page)["rows"]}
            page.wait_for_timeout(100)
            new = [x["id"] for x in snap_save(page, len(have) + 1, False)["rows"] if x["id"] not in have]
            wait_for(lambda: not page.inner_text("#snap_status").startswith("Saving"), 60, 0.1)
            if new:
                self.saved += new
                self.models.append((self.m.copy(), self.own))
                self.shown_at[new[0]] = self.box_time() if paused else None
            elif "fast-forward" not in page.inner_text("#snap_status"):
                self.bad(f"not saved: {page.inner_text('#snap_status')[:300]!r}")
        elif k == "restore":
            if self.saved:
                i = int(a) % len(self.saved)
                show_tab(page, "snapshots")
                page.wait_for_timeout(300)
                row, mine = f"#snapshots tr[data-id='{self.saved[i]}']", self.models[i][0].boot["initrd"] == self.m.boot["initrd"]
                wait_for(lambda: page.get_attribute(row, "data-kernel") not in ("", None), 10, 0.1)
                if (page.get_attribute(row, "data-kernel") == "match") != mine:
                    self.bad(f"{op}: the snapshot is of initrd {self.models[i][0].boot['initrd']!r}, the machine has {self.m.boot['initrd']!r}, "
                             f"its row says {page.get_attribute(row, 'data-kernel')!r}")
                if not mine or page.evaluate("MKB.emuRam") != self.models[i][0].boot["ram"]:
                    return
                page.evaluate("document.getElementById('snap_status').removeAttribute('data-restored')")
                snap_click(page, f"#snapshots tr[data-id='{self.saved[i]}'] button.restore", False)
                if not wait_for(lambda: page.get_attribute("#snap_status", "data-restored") == self.saved[i], 60, 0.05):
                    self.bad(f"{op}: {page.inner_text('#snap_status')[:300]!r}")
                    raise RuntimeError("not restored")
                self.m, self.own, self.cut_model = self.models[i][0].copy(), self.models[i][1], None
                self.pause()
                self.same_box_time(self.saved[i], paused, op)
        elif k == "reload":
            self.initrd = ""
            page.reload()
            self.loaded()
        elif k == "initrd":
            letter = "" if a == "none" else a
            if letter or self.initrd:
                self.initrd = letter
                pick_initrd(page, letter)
                self.booted(False)
        elif k == "keys":
            show_tab(page, "machine")
            page.click("#screen_container", position={"x": 4, "y": 4})
            page.keyboard.type(a, delay=30)
            page.wait_for_timeout(200)
            self.m.keyed = True
        elif k == "patch":
            if paused and not page.evaluate("MKB.replayActive() || MKB.REV.busy"):
                # A3w (seed 25058, 1 run in 5): whether the run had stopped is read here, when the patch is made: read
                # at the op's start it could fall while the stop was still being settled (the end not yet seen, or the
                # reverse history busy at it), and the patch after the stop was taken for one before it.
                stopped = page.evaluate(STOPPED_JS)
                page.evaluate(PATCH_JS)
                if stopped:  # the run had stopped: its end is not the machine's state any more
                    self.m.past = True
                    page.wait_for_timeout(200)
                    said, at = self.view()["count"], steps(page)
                    # (Others made after the stop are listed before it: seed 5058 of A3l.)
                    if not re.search(rf"Hot-patched at ([\d,]+, )*{at:,}, after its stop", said):
                        self.bad(f"patched at {at:,}, after its stop: {said[:400]!r}")
        elif k == "backto":
            show_tab(page, "debugger")
            page.fill("#dbg_addr", a)
            if page.is_enabled("#dbg_backto"):
                page.click("#dbg_backto")
                page.wait_for_timeout(500)
                still(page)
        elif k == "cut":
            self.cut(float(a))
        elif k == "boot":
            show_tab(page, "machine")
            page.click("#boot")
            page.wait_for_timeout(50)
            page.wait_for_function("!!MKB.stepper && MKB.runState !== 'off'", timeout=60000)
            self.booted(False)
        elif k == "runfile":  # Download run, then that file replayed
            if self.save_file():
                self.replay("#run_file", secs)
        elif k == "replay":
            show_tab(page, "snapshots")
            if page.is_enabled("#run_replay") and not page.evaluate("MKB.ffActive || MKB.stepper.sinceEntry < 0"):
                self.replay("#run_replay", secs)
        elif k == "mark":
            self.mark()
        elif k in ("bmrestore", "bmreplay"):
            if self.marks:
                self.use_mark(k, secs)
        else:
            super().do(op, secs)
        after = page.evaluate("[MKB.stepper.steps, MKB.runState]")
        self.moved(k, picks, before, after, stopped)

    def moved(self, k, picks, before, after, stopped):
        """Who decided the machine's boot, real time, and what went on past its stop."""
        m = self.m
        if k == "initrd":
            # A new machine booted: v86's own loop may have run it to its end before the look (seed 23055).
            self.own_seen(after)
        if k in ("cut", "initrd"):
            return
        m.ran_to = m.ran_to or k == "runto"
        if k in ("stepn", "step", "run", "toend", "end", "runto", "pauseat"):
            if m.first is None and after[0] > 0:
                m.first = picks
            if picks["clock"] == "real":
                m.real = True
            m.reclocked = m.reclocked or picks["clock"] != (m.first or m.boot)["clock"]
            if stopped and after[0] != before[0] and k in ("stepn", "step", "run", "runto"):
                m.past = True
        if after[0] == 0:
            m.jitted = False  # nothing has run
        # Back at the reset vector with nothing run (also a replay that ends there), it is as a boot paused there:
        # the controls at its next move are its boot's, without the fast-forward (seed 7230 of A3l: its clock).
        if after[0] == 0 and not self.page.evaluate("MKB.stepper.way.hist.length"):
            m.boot = {**m.boot, "paused": 1}
            m.first = None
            m.reclocked = False
        if not self.page.evaluate("MKB.CLOCK.virtual"):
            m.real = True
        self.own_seen(after)
        # Picked while it ran, a clock is the run's at once.
        m.reclocked = m.reclocked or (before[1] != "paused" and self.picks()["clock"] != (m.first or m.boot)["clock"])

    def own_seen(self, after):
        """Whether v86's own loop ran this machine since the last look."""
        # It can start and stop between two looks (seed 631: on a halted CPU).
        if self.page.evaluate(OWN_TAKE_JS):
            self.own = True
        # v86's own loop can reach the end between two looks: halted for good
        # with fewer instructions counted than the kernel's entry takes.
        if self.m.real and self.kernel == MINI and after[0] < 1.4e6 and self.page.evaluate("MKB.stepper.dead()"):
            self.own = True

    def pause(self):
        """Pause, where it still runs (a Restore of a running machine goes on)."""
        show_tab(self.page, "machine")
        if self.page.is_enabled("#dbg_pause"):
            try:
                self.page.click("#dbg_pause", timeout=2000)
            except PlaywrightError:
                if self.page.is_enabled("#dbg_pause"):
                    raise  # it did not stop by itself meanwhile
        still(self.page)

    def look_running(self):
        s = self.page.evaluate("[MKB.runState, MKB.CLOCK.virtual, MKB.stepper.dead()]")
        if s[0] == "jit" and not s[1] and not s[2]:
            self.own = True

    def loaded(self):
        """A page (re)loaded: paused at the reset vector, or paused soon after."""
        page = self.page
        page.wait_for_function("(n) => window.MKB && MKB.stepper && MKB.image && MKB.image.name === n && MKB.runState !== 'off'",
                               arg=self.kernel, timeout=300000)
        page.evaluate(OWN_HOOK_JS)
        show_tab(page, "machine")
        self.booted("paused=1" in page.url)
        self.pause()

    def cut(self, n):
        """Replay this run, paused past count n (where it is still running)."""
        page = self.page
        show_tab(page, "snapshots")
        if not page.is_enabled("#run_replay") or page.evaluate("MKB.ffActive || MKB.stepper.sinceEntry < 0") or \
                "follows it only to" in page.inner_text("#run_text"):
            return
        self.cut_model = None
        model = self.m.copy()
        page.evaluate("document.getElementById('run_status').setAttribute('data-replay', '')")
        at = page.evaluate(CUT_JS, n)
        still(page)
        self.cut_model = model
        # (The machine is at a point of its run.)
        self.m = model.copy()
        self.m.past = self.m.jitted = False
        # (The machine can still have been running when Replay was pressed.)
        recorded = page.evaluate("MKB.INPUT.replay ? MKB.INPUT.replay.run.end.at : -1")
        if at is None and steps(page) != recorded:
            self.bad(f"cut:{n:.0f}: the replay ended at {steps(page):,} of {recorded:,}: {page.inner_text('#run_status')[:300]!r}")

    def save_file(self):
        page = self.page
        if page.evaluate("MKB.ffActive || (MKB.stepper.sinceEntry < 0 && MKB.stepper.steps > 0)"):
            return False
        show_tab(page, "snapshots")
        if not page.is_enabled("#run_dl"):
            return False
        with page.expect_download() as dl:
            page.click("#run_dl")
        self.file, self.file_model = dl.value.path(), self.m.copy()
        return True

    def replay(self, sel, secs):
        """Replay this run or the run file (the same run): its boot again."""
        page = self.page
        taint = "follows it only to" in page.inner_text("#run_text")
        page.evaluate("document.getElementById('run_status').setAttribute('data-replay', '')")
        if sel == "#run_file":
            page.set_input_files(sel, self.file)
        else:
            page.click(sel)
        if not wait_for(lambda: page.get_attribute("#run_status", "data-replay") in ("match", "differ", "stopped", "error"), secs, 0.1):
            self.bad(f"replay: did not end at {steps(page):,}")
            raise RuntimeError("the replay did not end")
        still(page)
        got = page.get_attribute("#run_status", "data-replay")
        # The machine is the replay's now: whether the JIT ran is what ran in the replay (seed 3029 of A3l, stepped all
        # the way where it follows the run only to a Run to with the JIT). A3w (seed 25002): also where it does not;
        # the machine before it had run its JIT stretch past where the run was then stepped back to, and the replay,
        # a new machine, ends there.
        ran = page.evaluate(RAN_TAKE_JS)
        self.m.jitted = ran["jit"] + ran["bp"] > 0
        # The replay is a new machine: v86's own loop ran it only if the take after this op says so (seed 23055,
        # as a bookmark's Replay in use_mark).
        self.own = False
        if got != "match" and not taint:
            self.bad(f"replay: {page.inner_text('#run_status')[:300]!r}")

    def mark(self):
        page = self.page
        paused = page.evaluate("MKB.runState === 'paused' && !MKB.ffActive")
        self.menu(True)
        page.click("#bm_here")
        page.wait_for_selector("#bm_dialog:not([hidden])")
        name = f"mark{len(self.marks)}"
        page.fill("#bm_name", name)
        snap = page.locator("#bm_snap").count() and page.is_visible("#bm_snap") and page.is_enabled("#bm_snap")
        if snap and not page.is_checked("#bm_snap"):
            page.click("#bm_snap")
        page.click("#bm_save")
        page.wait_for_timeout(2000)
        self.marks.append((name, self.m.copy(), self.own))
        self.menu(False)
        # (A running machine went on after saving it: seed 4003 of A3l. One tied to a snapshot at its count has its time: 33076, A3z.)
        self.shown_at[name] = self.shown_at.get(t) if not snap and (t := page.evaluate("MKB.BM.list.at(-1)?.t.snap")) else self.box_time() if paused else None

    def use_mark(self, k, secs):
        page = self.page
        name, model, own = self.marks[-1]
        was = page.evaluate("MKB.runState === 'paused' && !MKB.ffActive")
        if model.boot["initrd"] != self.m.boot["initrd"] or model.boot["ram"] != page.evaluate("MKB.emuRam"):
            return
        show_tab(page, "snapshots")
        taint = "follows it only to" in page.inner_text("#run_text")
        self.menu(True)
        page.wait_for_timeout(300)
        b = page.locator("#bm_list .bmrow", has_text=name).locator("." + k)
        if not b.count() or not b.first.is_enabled():
            self.menu(False)
            return
        page.evaluate("document.getElementById('run_status').setAttribute('data-replay', '')")
        b.first.click()
        page.wait_for_timeout(1500)
        if k == "bmreplay":
            show_tab(page, "snapshots")
            wait_for(lambda: page.get_attribute("#run_status", "data-replay") in ("match", "differ", "stopped", "error"), secs, 0.1)
            if page.get_attribute("#run_status", "data-replay") != "match" and not taint:
                self.bad(f"bookmark replay: {page.inner_text('#run_status')[:300]!r}")
            own = False
        else:
            wait_for(lambda: page.evaluate("MKB.SNAP ? !MKB.SNAP.saving : true"), 10, 0.1)
        self.menu(False)
        self.pause()
        self.m, self.own, self.cut_model = model.copy(), own, None
        if k == "bmrestore":
            self.same_box_time(name, was, k)

    def menu(self, opened):
        page = self.page
        if (page.get_attribute("#runbadge_toggle", "aria-expanded") == "true") != opened:
            page.click("#runbadge_toggle")
        if opened:
            if page.get_attribute("#bm_open", "aria-expanded") != "true":
                page.click("#bm_open")
            page.wait_for_selector("#bm_box:not([hidden])")

    def check(self, op, ref):
        """What the page shows against the machine it shows (paused); ref: the
        untouched run's view of this boot, or None (its count at the entry)."""
        v = self.view()
        if v["rs"] != "paused" or v["ff"]:
            return v
        bad = lambda text: self.bad(f"after {op} at {v['steps']:,}: {text}")  # noqa: E731
        rows = {r[0]: r[1:] for r in v["rows"]}
        for name, text in (("count line", v["count"]), ("end", v["end"]), ("entry line", v["entry"]), ("badge", v["badge"])):
            if re.search(r"(?<![\w.,])-\d", text):
                bad(f"a negative count in the {name}: {text[:300]!r}")
        entry = num(v["entrySteps"])
        for key, state in stored_stops(self.page):
            if KEPT.setdefault(key, state) != state:
                bad(f"two stops are kept under one key: {key}: {KEPT[key][:120]}, and {state[:120]}")
        if ref and ref["entry"] and entry and entry != ref["entry"] and not self.m.reclocked and not self.m.keyed:
            bad(f"the kernel entry is at {ref['entry']:,}, the page says {entry:,}")
        now = num(rows["now"][2])
        if not self.own and now != v["steps"]:
            bad(f"the row now says {rows['now']}")
        numbers = {}
        for label, cells in rows.items():
            at, rel = num(cells[2]), num(cells[0])
            if any((num(c) or 0) < 0 for c in cells):
                bad(f"a negative count in row {label!r}: {cells}")
            if at is not None:
                numbers[label] = at
                if at > v["steps"]:
                    bad(f"row {label!r} says {at:,}, which has not run yet")
                if entry and rel is not None and rel != at - entry:
                    bad(f"row {label!r}: {rel:,} from the entry at {at:,}, the kernel entry is at {entry:,}")
            if cells[0] == "counting..." and not v["counting"]:
                bad(f"row {label!r} says counting, the run is not counted")
            if self.own and (at is not None or rel is not None):
                bad(f"row {label!r} says {cells}: v86's own loop ran uncounted")
        if self.kernel == MINI:
            for line in ("Hello, World!", "Still alive"):
                reached = rows[line][0] not in ("not reached", "counting...")
                if reached != (line in v["screen"]):
                    bad(f"row {line!r} says {rows[line]}, the screen {'shows' if line in v['screen'] else 'does not show'} it")
            if bool(v["end"]) != v["dead"]:
                bad(f"the CPU is {'' if v['dead'] else 'not '}halted for good, the end banner says {v['end']!r}")
            end = next((r for r in v["rows"] if r[0] in ("panic, stopped", "halted")), None)
            if bool(end) != v["dead"]:
                bad(f"the CPU is {'' if v['dead'] else 'not '}halted for good, the rows say {v['rows'][-2]}")
            if end and not self.own:
                if numbers.get(end[0]) != v["steps"]:
                    bad(f"the end row says {end}")
                for label, n in TO_END.items():
                    if not (self.m.real or self.m.ran_to or self.m.keyed or self.m.jitted) and label in numbers and v["steps"] - numbers[label] != n:
                        bad(f"row {label!r} says {numbers[label]:,}, {v['steps'] - numbers[label]:,} before the end, not {n}")
                got = re.search(r"after ([\d,]+) instructions from (the kernel entry|reset)", v["end"])
                want = None if not got or entry is None else v["steps"] - (entry if got[2] == "the kernel entry" else 0)
                if want is not None and num(got[1]) != want:
                    bad(f"the end banner says {v['end']!r}, {want:,} from {got[2]}")
            if end and self.own and re.search(r"after [\d,]+ instructions", v["end"]):
                bad(f"the end banner counts what v86's own loop ran: {v['end']!r}")
        if self.own and "counted from here" in v["entry"]:
            bad(f"v86's own loop ran uncounted, the entry line says {v['entry']!r}")
        if v["counting"] and not v["box"]:
            bad(f"counted with the count box off: {v['count'][:300]!r}")
        if not v["steps"] and re.search(r"ran at full speed|the same run every time|Counted|instructions stepped", v["count"]):
            bad(f"nothing has run: {v['count'][:300]!r}")
        if self.m.jitted and re.search(r"\d", rows["now"][1]):
            bad(f"the JIT ran some of it, the unique EIPs say {rows['now'][1]!r}")
        for a, b in PAIRS:
            if re.search(a, v["count"]) and re.search(b, v["count"]):
                bad(f"both {a!r} and {b!r}: {v['count'][:400]!r}")
        said = re.search(r"after ([\d,]+) instructions from reset", v["entry"])
        if said and entry and (num(said[1]) != entry or v["steps"] < entry):
            bad(f"the entry is at {entry:,}, the entry line says {v['entry']!r}")
        if v["virtual"] and "virtual time" not in v["clock"] or not v["virtual"] and "real time" not in v["clock"]:
            bad(f"the clock line says {v['clock']!r}")
        irq = re.search(r"IRQ0 ×([\d,]+)", v["clock"])
        if irq and num(irq[1]) != v["irq0"]:
            bad(f"{v['irq0']} IRQ0 raised, the clock line says {v['clock']!r}")
        return v


def play_ref(ctx, base, kernel, m, secs, problems):
    """The untouched run of machine m's boot: its stop, or None."""
    boot = {**m.boot, **({"clock": m.first["clock"]} if m.first else {})}
    page = ctx.new_page()
    try:
        row = Row(page, base, kernel, boot_url(boot), problems, f"untouched {boot_url(boot)}")
        row.open()
        if boot.get("initrd"):
            pick_initrd(page, boot["initrd"])
        if m.boot["paused"]:
            first = m.first or {"speed": boot["speed"], "count": boot["count"]}
            page.select_option("#dbg_speed", first["speed"])
            if page.is_checked("#count") != bool(first["count"]):
                page.click("#count")
            row.cont()
        row.stop(secs)
        text = page.inner_text("#entry_info")
        said = re.search(r"after ([\d,]+) instructions from reset", text)
        out = {**page.evaluate(STATE_JS), "said": row.said()["count"], "view": page.evaluate(VIEW_JS), "entry": num(said[1]) if said else None}
        out["rows"] = {r[0]: (r[1], r[3]) for r in out["view"]["rows"] if r[0] != "now"}
        return out
    except Exception as e:  # noqa: BLE001
        problems.append(f"untouched {boot_url(boot)} {m.first}: {type(e).__name__}: {str(e)[:300]}")
        return None
    finally:
        page.close()


def covered(m):
    """The site ships where the untouched run of m's boot stops (stops.json):
    its own kernels with their settings, on each virtual clock."""
    return not m.boot["initrd"] and not m.real


def run_seed(ctx, label, kernel, seed, refs, make, secs):
    if kernel == MINI and seed % NO_DEBUGGER_EVERY == 0 and not os.environ.get("MKB_RND_OPS"):
        return run_no_debugger(ctx, label, seed)
    rng = random.Random(f"{kernel} {seed}")
    boot, ops = make[0](rng), make[1](rng)
    filled = rng.random() < 0.5  # this browser has seen the untouched run stop
    if os.environ.get("MKB_RND_OPS"):
        ops = os.environ["MKB_RND_OPS"].split()
    for field in os.environ.get("MKB_RND_BOOT", "").split():
        k, _, a = field.partition("=")
        boot[k] = a if k in ("speed", "clock") else int(a)
    problems, r, errors, t0 = [], {}, [], time.monotonic()
    taught, row = False, None
    bctx = ctx.browser.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=True)
    bctx.add_init_script(f"({RAN_INIT_JS})()")
    try:
        if filled and kernel == MINI:
            play_ref(bctx, ctx.base, kernel, Machine(boot, None if boot["paused"] else {}), secs, problems)
        page = bctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)[:300]))
        page.on("dialog", lambda d: d.accept())
        row = Rnd(page, ctx.base, kernel, boot, problems, f"seed {seed}")
        page.goto(f"{ctx.base}/index.html?kernel={kernel}{boot_url(boot)}")
        page.wait_for_function("(n) => window.MKB && MKB.stepper && MKB.image && MKB.image.name === n && MKB.runState !== 'off'",
                               arg=kernel, timeout=300000)
        show_tab(page, "machine")
        shipped = page.evaluate("fetch('stops.json').then((r) => r.ok, () => false)")
        for op in ops + ["end"]:
            row.act(op, secs)
            page.wait_for_timeout(200)
            m = row.m
            ref = None if m.real or (m.boot["paused"] and m.first is None) else refs.get(m.key())
            v = row.check(op, ref)
        m = row.m
        if m.real or m.past:
            r["compared"] = "no: " + ("real time" if m.real else "went on past the stop")
        else:
            if m.key() not in refs:
                refs[m.key()] = play_ref(bctx, ctx.base, kernel, m, secs, problems)
            ref = refs[m.key()]
            if ref:
                v = row.check("end", ref)
                got = page.evaluate(STATE_JS)
                differs = [f"{k} {got[k]} for {ref[k]}" for k in SAME if got[k] != ref[k]]
                said = v["count"]
                if shipped and covered(m) and "can be another run" in said:
                    problems.append(f"seed {seed}: at the stop of a boot whose untouched stop the site ships: {said[:500]!r}")
                if not differs and ANOTHER in said:
                    # This browser has not seen the untouched run's stop: now it does.
                    taught = True
                    play_ref(bctx, ctx.base, kernel, m, secs, problems)
                    page.bring_to_front()
                    page.wait_for_timeout(1000)
                    v = row.check("end", ref)
                    said = v["count"]
                r.update({"steps": got["steps"], "differs": bool(differs), "said another": ANOTHER in said, "taught": taught, "filled": filled})
                if differs and ANOTHER not in said:
                    problems.append(f"seed {seed}: ends differently ({differs}) and the page does not say so: {said[:500]!r}")
                if not differs and ANOTHER in said:
                    problems.append(f"seed {seed}: the untouched run's end, the page calls it another run: {said[:500]!r}")
                if not differs:
                    rows = {x[0]: (x[1], x[3]) for x in v["rows"] if x[0] != "now"}
                    for k, cells in ref["rows"].items():
                        # The JIT does not see panic() entered: the same end is "halted" where it ran the last
                        # part, "panic, stopped" where that was stepped, in either run (seeds 1172, 7277 of A3l).
                        other = {"panic, stopped": "halted", "halted": "panic, stopped"}.get(k)
                        if other and k not in rows and other in rows:
                            rows[k] = rows[other]
                        if rows.get(k) != cells and "not known (JIT)" not in (rows.get(k) or ("",)) + cells and \
                                "run by the JIT" not in (rows.get(k) or ("",)) + cells:
                            problems.append(f"seed {seed}: row {k!r} is {rows.get(k)}, in the untouched run {cells}")
    except Exception as e:  # noqa: BLE001 (one seed that fails leaves the others)
        problems.append(f"seed {seed}: {type(e).__name__}: {str(e)[:400]}")
    finally:
        bctx.close()
    if errors:
        problems.append(f"seed {seed}: page errors: {errors}")
    return report(label, problems, r, seed=seed, boot=boot_url(boot), ops=" ".join(ops), seconds=round(time.monotonic() - t0),
                  machine=str([row.m.boot, row.m.first]) if row else "")


def run_seeds(ctx, label, kernel, seeds, make, secs):
    failed, refs, t0, bad = False, {}, time.monotonic(), []
    # (The tables run the same code under coverage; here it made a seed 5 to 20 times slower.)
    jscov.hold()
    try:
        if ctx.args.fuzz_seeds:
            seeds = range(ctx.args.fuzz_from, ctx.args.fuzz_from + ctx.args.fuzz_seeds)
        for seed in seeds:
            if run_seed(ctx, label, kernel, seed, refs, make, secs):
                failed = True
                bad.append(seed)
    finally:
        jscov.release()
    print(f"{label}: failed seeds {bad}, {len(refs)} untouched runs, {time.monotonic() - t0:.0f} s", flush=True)
    return failed


def suite_rndway(ctx):
    return run_seeds(ctx, "rndway", MINI, SEEDS, (mini_boot, mini_ops), 180)


def suite_rndway_debian(ctx):
    return run_seeds(ctx, "rndway_debian", DEBIAN, SEEDS_DEBIAN, (debian_boot, debian_ops), 2400)
