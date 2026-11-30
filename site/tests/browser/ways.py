"""Browser test suites ways and ways_debian (test_browser.py --suites): a
table of what a person can do to a run (speed, clock, count, Step, Step
back, Run to, Save, Restore, reload, before and after the kernel entry),
each row driven with the page's own controls and compared with the
untouched run of the same boot: either the end is the same (count, EIP,
RAM, registers, clock, IRQ0) and the page does not call it another run, or
it differs and the page says that it is another run (plan A3j)."""

import os
import re
import time

import jscov
from tests.browser.common import report, show_tab, snap_click, snap_rows, snap_save, wait_for
from tests.browser.hprun import DEBIAN, MINI, steps
from tests.browser.pickway import ANOTHER
from tests.browser.preentry import STOPPED_JS
from tests.browser.restored import SAME, STATE_JS, restore
from tests.browser.sameway import VIEW_JS, true_stages

# What claims that a run is the untouched one: false on a run that is not.
CLAIMS = ("the same run every time", "stays the same run")
# The count line, the speed menu's entry for full speed as the page shows
# it, the machine's state, and whether the count runs.
SAID_JS = """() => ({ count: document.getElementById('count_text').textContent, box: document.getElementById('count').checked,
  full: document.querySelector('#dbg_speed option[value=full]').textContent, speed: document.getElementById('dbg_speed').value,
  state: MKB.runState, ff: MKB.ffActive, counting: MKB.counting, steps: MKB.stepper.steps, clock: document.getElementById('clock_mips').value,
  tip: document.querySelector('#dbg_speed').closest('label').querySelector('.tip').dataset.tip })"""

# A boot: the kernel, the URL's parameters, and what is picked while it is
# paused at the reset vector (nothing has run: these are its settings).
# The untouched run of each is that boot, Continue to its stop.
BOOTS = {
    "slow": (MINI, "&paused=1", ["count:off", "speed:100000"]),
    "slow, counted": (MINI, "&paused=1", ["speed:100000"]),
    "slow at 100/µs": (MINI, "&paused=1&mips=100", ["count:off", "speed:100000"]),
    "stepped at full": (MINI, "&paused=1", ["count:off", "speed:full"]),
    "stepped at full, no fast-forward": (MINI, "&paused=1&fastforward=0", ["count:off", "speed:full"]),
    "JIT": (MINI, "&paused=1&speed=full", ["count:off"]),
    "counted at full": (MINI, "&paused=1&speed=full", []),
    "Debian JIT": (DEBIAN, "&speed=full&count=0", []),
    "Debian counted": (DEBIAN, "&speed=full", []),
    "Debian slow": (DEBIAN, "&paused=1", ["count:off", "speed:10000000"]),
}

DEBIAN_ENTRY = 390976943
P = ["cont", "pauseat:1600000"]  # the minified Linux, paused after its entry
DP = ["pauseat:600000000"]       # Debian, paused after its entry (it boots on its own)
DE = ["pauseff"]                 # Debian, paused on the fast-forward

# name: (boot, ops, "same" when the row must be the untouched run, else "").
# ops: speed:V clock:V count:on|off cont pauseat:N pauseff pause wait:MS step:N
# back runto:NAME save restore reload replay (Replay this run) download
# replayfile (the run downloaded) restorelive (while it runs) reopen:QUERY end (Continue to the stop); says (the
# page says it is, or Continue makes or can make it, another run now) and
# quiet (it does not); sure (it says it is one, not that it can be) and
# text:T (the count line says T, with _ for a space).
# stepn:N and backn:N are the Debugger's. A row whose run can get back to
# the untouched run's state starts with that run, so the page has seen its stop.
BACK5000 = ["stepn:5000", "backn:5000"]
ROWS = {
    # speed
    "speed full": ("slow", P + ["speed:full", "end"], "same"),
    "speed full, live": ("slow", ["cont", "wait:2500", "speed:full", "stop"], "same"),
    "speed full, slow, full": ("slow", P + ["speed:full", "speed:100000", "speed:full", "end"], "same"),
    "speed 1M": ("slow", P + ["speed:1000000", "end"], "same"),
    # clock
    "clock 100": ("slow", P + ["clock:100", "says", "end"], ""),
    "clock there and back": ("slow", P + ["clock:100", "clock:10", "quiet", "end"], "same"),
    "full, clock there and back": ("slow", P + ["speed:full", "clock:100", "clock:10", "quiet", "end"], "same"),
    "full, clock 100": ("slow", P + ["speed:full", "clock:100", "says", "end"], ""),
    "clock there and back, full": ("slow", P + ["clock:100", "clock:10", "speed:full", "end"], "same"),
    "clock real and back": ("slow", P + ["clock:real", "wait:700", "clock:10", "quiet", "end"], "same"),
    "clock 100, run, back": ("slow", P + ["clock:100", "cont", "wait:700", "pause", "clock:10", "says", "end"], ""),
    "clock 100, live": ("slow", ["cont", "wait:2500", "clock:100", "stop"], ""),
    "clock 100, Save, reload, Restore": ("slow", P + ["clock:100", "save", "reload", "restore", "says", "end"], ""),
    "clock 100 run, Save, Restore": ("slow", P + ["clock:100", "cont", "wait:700", "pause", "save", "clock:10", "restore", "says", "end"], ""),
    "Save, clock 100, Restore": ("slow", P + ["save", "clock:100", "restore", "says", "clock:10", "quiet", "end"], "same"),
    "Save, clock real, Restore, back": ("slow", P + ["save", "clock:real", "restore", "says", "clock:10", "quiet", "end"], "same"),
    "clock 100, Step back, back": ("slow", P + ["clock:100", "back", "clock:10", "quiet", "end"], "same"),
    "Run to, clock there and back": ("stepped at full, no fast-forward",
                                     ["runto:start_kernel", "clock:100", "clock:10", "quiet", "end"], "same"),
    "counted, full, clock there and back": ("slow, counted", P + ["speed:full", "clock:100", "clock:10", "quiet", "end"], "same"),
    # Before the first instruction a clock picked is the boot's own.
    "clock at the reset vector, there and back": ("slow", ["clock:100", "quiet", "clock:10", "quiet", "end"], "same"),
    "clock 100 at the reset vector": ("slow at 100/µs", ["reopen:&paused=1&mips=10", "count:off", "speed:100000", "clock:100", "quiet", "end"], "same"),
    "clock 100 at the reset vector, replay": ("slow at 100/µs", ["reopen:&paused=1&mips=10", "count:off", "speed:100000", "clock:100", "cont",
                                                                "pauseat:1600000", "replay", "speed:full", "quiet", "end"], "same"),
    # Stepped back to where the clock was changed: it is changed there (A3k).
    "clock 100, Step, Step back, Save, Restore": ("slow", P + ["clock:100", *BACK5000, "says", "save", "restore", "sure", "end"], ""),
    "clock 100, Step, Step back, Save, reload, Restore": ("slow", P + ["clock:100", *BACK5000, "save", "reload", "restore", "sure", "end"], ""),
    "clock 100, Step, Step back, back": ("slow", P + ["clock:100", "step:1", "back", "says", "clock:10", "quiet", "end"], "same"),
    "clock 100, Step, Step back, 1000, back": ("slow", P + ["clock:100", *BACK5000, "clock:1000", "stepn:1", "backn:1", "clock:10", "quiet", "end"],
                                               "same"),
    "clock 100, Step, Step back, Save, clock 10, reload, Restore": (
        "slow", P + ["clock:100", *BACK5000, "save", "clock:10", "reload", "restore", "quiet", "end"], "same"),
    "clock 100, Step, download, reload, replay": ("slow", P + ["clock:100", "stepn:1000", "download", "reload", "replayfile", "speed:full", "sure", "end"], ""),
    "clock 100, Step, replay, back": ("slow", P + ["clock:100", "stepn:1000", "replay", "backn:500", "speed:full", "sure", "end"], ""),
    # One Step at the reset vector gets back to the untouched JIT run.
    "JIT: Step at the reset vector": ("JIT", ["end", "reopen:&paused=1&speed=full&count=0", "step:1", "end", "text:in_the_same_state"], "same"),
    # count
    "count on, live": ("slow", ["cont", "wait:2000", "count:on", "counts", "quiet", "stop"], "same"),
    "count off, slow": ("slow, counted", P + ["count:off", "quiet", "end"], "same"),
    "count off, full": ("slow, counted", P + ["count:off", "speed:full", "quiet", "end"], "same"),
    "full, count off": ("slow, counted", P + ["speed:full", "count:off", "says", "end"], ""),
    "full, count off and on": ("slow, counted", P + ["speed:full", "count:off", "count:on", "counts", "quiet", "end"], "same"),
    "full, count off, slow": ("slow, counted", P + ["speed:full", "count:off", "speed:100000", "quiet", "end"], "same"),
    "full, count on": ("slow", P + ["speed:full", "count:on", "counts", "quiet", "end"], "same"),
    "full, count on and off": ("slow", P + ["speed:full", "count:on", "count:off", "quiet", "end"], "same"),
    "full, count off, Save, Restore": ("slow, counted", P + ["speed:full", "count:off", "save", "restore", "says", "end"], ""),
    "full, count off, Save, reload, Restore": ("slow, counted", P + ["speed:full", "count:off", "save", "reload", "restore", "says", "end"], ""),
    # Step, Step back, Run to
    "Step": ("slow", P + ["step:3", "speed:full", "step:2", "quiet", "end"], "same"),
    "Step back": ("slow", P + ["back", "speed:full", "back", "quiet", "end"], "same"),
    "Run to start_kernel": ("stepped at full", ["runto:start_kernel", "quiet", "end"], "same"),
    "Run to do_exit stepped": ("stepped at full, no fast-forward", ["runto:do_exit", "quiet", "end"], "same"),
    "Run to do_exit": ("stepped at full", ["runto:do_exit", "says", "end"], ""),
    "counted, Run to do_exit": ("slow, counted", P + ["runto:do_exit", "says", "end"], ""),
    "JIT, Run to start_kernel": ("JIT", ["runto:start_kernel", "says", "end"], ""),
    "counted at full, Run to": ("counted at full", ["runto:start_kernel", "quiet", "end"], "same"),
    # Save, Restore, reload
    "Save": ("slow", P + ["save", "quiet", "end"], "same"),
    "Save, run on, Restore while it runs": ("slow", P + ["save", "cont", "wait:1000", "restorelive", "stop"], "same"),
    "Save, full, Restore": ("slow", P + ["save", "speed:full", "restore", "quiet", "end"], "same"),
    "Save, reload, full, Restore": ("slow", P + ["save", "reload", "speed:full", "restore", "quiet", "end"], "same"),
    "Save, reload, Restore, full": ("slow", P + ["save", "reload", "restore", "speed:full", "quiet", "end"], "same"),
    "full, Save, reload, Restore": ("slow", P + ["speed:full", "save", "reload", "restore", "quiet", "end"], "same"),
    "Save, end, Restore, full": ("slow", P + ["save", "speed:full", "end", "restore", "quiet", "end"], "same"),
    "count off, Save, full, Restore": ("slow, counted", P + ["count:off", "save", "speed:full", "restore", "quiet", "end"], "same"),
    "count off, Save, reload, full, Restore": ("slow, counted",
                                               P + ["count:off", "save", "reload", "speed:full", "restore", "quiet", "end"], "same"),
    "counted, Save, reload, Restore, full": ("slow, counted", P + ["save", "reload", "restore", "counts", "speed:full", "quiet", "end"], "same"),
    "Step, Save, reload, Restore": ("slow", P + ["step:2", "save", "reload", "restore", "speed:full", "quiet", "end"], "same"),
    "Run to do_exit, Save, reload, Restore": ("slow", P + ["speed:full", "runto:do_exit", "says", "save", "reload", "restore", "says", "end"], ""),
    "JIT, Run to, Save, Restore": ("JIT", ["runto:start_kernel", "save", "end", "restore", "says", "end"], ""),
    # replays (of this run so far, and of the run file after a reload), which
    # stop where the run was and go on from there (a replay puts the speed
    # menu back to the boot's, 1k/s here)
    "replay": ("slow", P + ["speed:full", "replay", "speed:full", "quiet", "end"], "same"),
    "counted, replay": ("slow, counted", P + ["speed:full", "replay", "speed:full", "quiet", "end"], "same"),
    "download, reload, replay the file": ("slow", P + ["speed:full", "download", "reload", "replayfile", "speed:full", "quiet", "end"], "same"),
    "full, count off, replay": ("slow, counted", P + ["speed:full", "count:off", "replay", "speed:full", "says", "end"], ""),
    "Save at the reset vector": ("stepped at full", ["save", "quiet", "end"], "same"),
    # Stopped at init's first instruction, whose page is not mapped yet: what
    # the page reads there must not change the machine (A3k).
    "Step to init's first instruction": ("slow", ["stepn:1000000", "stepn:1000000", "stepn:121749", "quiet", "end"], "same"),
    # In the BIOS: port 0x92's byte is not in v86's state (A3k).
    "Save in the BIOS, reload, Restore": ("slow", ["stepn:1000000", "save", "reload", "restore", "quiet", "end"], "same"),
    "Save in the BIOS, end, Restore": ("slow", ["stepn:700000", "save", "end", "restore", "quiet", "end"], "same"),
}

DEBIAN_ROWS = {
    # the JIT past the entry
    "pause": ("Debian JIT", DP + ["quiet", "end"], "same"),
    "speed 10M and full": ("Debian JIT", DP + ["speed:10000000", "says", "speed:full", "quiet", "end"], "same"),
    "speed 10M run, full": ("Debian JIT", DP + ["speed:10000000", "cont", "wait:2000", "pause", "speed:full", "says", "end"], ""),
    "Step": ("Debian JIT", DP + ["step:3", "says", "end"], ""),
    "Step, Step back": ("Debian JIT", DP + ["step:1", "back", "end"], ""),
    "Step back": ("Debian JIT", DP + ["back", "quiet", "end"], "same"),
    "Step back, Save": ("Debian JIT", DP + ["back", "save", "end"], "same"),
    "Save": ("Debian JIT", DP + ["save", "says", "end"], ""),
    "Save, Restore": ("Debian JIT", DP + ["save", "restore", "says", "end"], ""),
    "Save, reload, Restore": ("Debian JIT", DP + ["save", "reload", "restore", "says", "end"], ""),
    "Save, 10M, Restore": ("Debian JIT", DP + ["save", "speed:10000000", "restore", "says", "speed:full", "says", "end"], ""),
    "Step, Save, Restore": ("Debian JIT", DP + ["step:3", "save", "restore", "says", "end"], ""),
    "clock there and back": ("Debian JIT", DP + ["clock:100", "says", "clock:10", "quiet", "end"], "same"),
    "clock real and back": ("Debian JIT", DP + ["clock:real", "says", "clock:10", "quiet", "end"], "same"),
    "clock 100": ("Debian JIT", DP + ["clock:100", "says", "end"], ""),
    "count on and off": ("Debian JIT", DP + ["count:on", "quiet", "count:off", "quiet", "end"], "same"),
    "count on": ("Debian JIT", DP + ["count:on", "quiet", "end"], "same"),
    "replay": ("Debian JIT", DP + ["replay", "quiet", "end"], "same"),
    "Step, replay": ("Debian JIT", DP + ["step:3", "cont", "wait:1500", "pause", "replay", "says", "end"], ""),
    "Save, download, reload, replay the file": ("Debian JIT", DP + ["save", "cont", "wait:1500", "pause", "download", "reload", "replayfile", "says",
                                                                    "end"], ""),
    "Run to schedule": ("Debian JIT", DP + ["runto:schedule", "says", "end"], ""),
    "Step 1,000, back, Save, Restore": ("Debian JIT", DP + ["stepn:1000", "backn:1000", "save", "restore", "uncounted", "end"], ""),
    "clock 100, Step 1,000, back, Save, reload, Restore": (
        "Debian JIT", DP + ["clock:100", "stepn:1000", "backn:1000", "save", "reload", "restore", "sure", "text:the_clock_set_to_100/\u00b5s", "end"], ""),
    # on the fast-forward to the entry
    "fast-forward: pause": ("Debian JIT", DE + ["quiet", "end"], "same"),
    "fast-forward: speed there and back": ("Debian JIT", DE + ["speed:100000", "says", "speed:full", "quiet", "end"], "same"),
    "fast-forward: clock there and back": ("Debian JIT", DE + ["clock:100", "says", "clock:10", "quiet", "end"], "same"),
    "fast-forward: clock 100": ("Debian JIT", DE + ["clock:100", "says", "end"], ""),
    "fast-forward: Step": ("Debian JIT", DE + ["step:1", "says", "end"], ""),
    # Stepped back to where the fast-forward was held: its slices do not go on (A3k).
    "fast-forward: Step, Step back": ("Debian JIT", DE + ["stepn:1", "backn:1", "says", "end"], ""),
    "fast-forward: Run to the entry": ("Debian JIT", DE + ["runto:0x1000000", "end"], "same"),
    "fast-forward: Run to start_kernel": ("Debian JIT", ["stop", "reopen:&speed=full&count=0", *DE, "speed:10000000", "speed:full",
                                                          "runto:start_kernel", "end", "text:in_the_same_state"], "same"),
    "fast-forward: count off": ("Debian counted", DE + ["count:off", "says", "end"], ""),
    "fast-forward: count off and on": ("Debian counted", DE + ["count:off", "says", "count:on", "quiet", "end"], "same"),
    "fast-forward: count on": ("Debian JIT", DE + ["count:on", "says", "count:off", "quiet", "end"], "same"),
    # stepped Debian
    "slow: full, clock there and back": ("Debian slow", ["cont", "pauseat:500000000", "speed:full", "clock:100", "clock:10", "quiet", "end"], "same"),
    "slow: Save, reload, full, Restore": ("Debian slow", ["cont", "pauseat:500000000", "save", "reload", "speed:full", "restore", "quiet", "end"], "same"),
    "counted: clock 100, Step, Step back, Save, reload, Restore": (
        "Debian counted", ["pauseat:420000000", "clock:100", *BACK5000, "save", "reload", "restore", "sure", "end"], ""),
    "slow: Step on the fast-forward": ("Debian slow", ["speed:full", "cont", "pauseff", "step:1", "end"], ""),
}


def still(page, secs=300):
    """Paused, no reverse operation or fast-forward running, the count the same for 0.4 s."""
    last = [None]

    def same():
        now = page.evaluate("[MKB.runState, MKB.REV.busy, MKB.stepper.steps, MKB.ffActive]")
        ok, last[0] = now == last[0] and now[0] == "paused" and not now[1] and not now[3], now
        return ok
    return wait_for(same, secs, 0.2)


class Row:
    """One row: its page, what it did and what the page said."""

    def __init__(self, page, base, kernel, query, problems, tag):
        self.page, self.base, self.kernel, self.query = page, base, kernel, query
        self.problems, self.tag = problems, tag
        self.saved, self.log, self.file = [], [], None

    def bad(self, text):
        if f"{self.tag}: {text}" not in self.problems:
            self.problems.append(f"{self.tag}: {text}")

    def said(self):
        show_tab(self.page, "machine")
        return self.page.evaluate(SAID_JS)

    def open(self):
        self.page.goto(f"{self.base}/index.html?kernel={self.kernel}{self.query}")
        self.ready()

    def ready(self):
        self.page.wait_for_function("(n) => window.MKB && MKB.stepper && MKB.image && MKB.image.name === n", arg=self.kernel, timeout=300000)
        if "paused=1" in self.query:
            self.page.wait_for_function("MKB.runState === 'paused'", timeout=120000)
        show_tab(self.page, "machine")

    def truth(self, s, when):
        """The menu's entry for full speed and the count line against what runs."""
        if s["ff"] or s["speed"] != "full" or s["state"] not in ("jit", "stepped"):
            return
        jit = "JIT" in s["full"]
        if jit != (s["state"] == "jit"):
            self.bad(f"{when}: the speed menu says {s['full']!r}, the page runs it {s['state']}")

    def cont(self):
        """Continue; what the page said full speed is and what then ran."""
        before = self.said()
        self.page.click("#dbg_continue")
        for _ in range(8):
            s = self.page.evaluate(SAID_JS)
            if s["state"] != "paused" and not s["ff"]:
                self.truth(s, "running")
                if before["speed"] == "full" and ("JIT" in before["full"]) != (s["state"] == "jit"):
                    self.bad(f"paused at {before['steps']:,} the speed menu said {before['full']!r}, Continue ran it {s['state']}")
                break
            if s["state"] == "paused" and not s["ff"] and s["steps"] != before["steps"]:
                break
            time.sleep(0.05)

    def stop(self, secs):
        if not wait_for(lambda: self.page.evaluate(STOPPED_JS), secs, 0.2) or not still(self.page):
            self.bad(f"no stop: {self.page.evaluate('[MKB.runState, MKB.stepper.steps]')}")
            raise RuntimeError("no stop")
        show_tab(self.page, "machine")

    def do(self, op, secs):
        page = self.page
        k, _, a = op.partition(":")
        if k in ("speed", "count", "clock", "cont", "pause", "pauseat", "pauseff", "step", "back"):
            show_tab(page, "machine")
        if k == "speed":
            page.select_option("#dbg_speed", a)
        elif k == "clock":
            page.select_option("#clock_mips", a)
        elif k == "count":
            if page.is_checked("#count") != (a == "on"):
                page.click("#count")
        elif k == "cont":
            self.cont()
        elif k == "wait":
            page.wait_for_timeout(int(a))
        elif k in ("pause", "pauseat", "pauseff"):
            past = {"pause": 0, "pauseff": 1e8}.get(k) if k != "pauseat" else float(a)
            if not wait_for(lambda: steps(page) > past, secs, 0.01):
                self.bad(f"{op}: not past {past:,}")
            page.click("#dbg_pause")
            still(page)
            # (By the count: 658155e08, in suite oldway, sets sinceEntry at 1 MiB.)
            if k == "pauseff" and steps(page) >= DEBIAN_ENTRY:
                raise RuntimeError("the pause came after the entry")
            if page.evaluate(STOPPED_JS):
                raise RuntimeError(f"{op}: the run had stopped already at {steps(page):,}")
        elif k == "step":
            for _ in range(int(a)):
                page.click("#dbg_step")
                page.wait_for_timeout(300)
                still(page)
        elif k == "back":
            was = steps(page)
            page.click("#dbg_back")
            wait_for(lambda: steps(page) != was and not page.evaluate("MKB.REV.busy"), 120, 0.05)
            still(page)
        elif k in ("stepn", "backn"):
            was = steps(page)
            show_tab(page, "debugger")
            page.fill("#dbg_n", a)
            page.click("#dbg_" + k)
            wait_for(lambda: steps(page) != was and not page.evaluate("MKB.REV.busy"), 120, 0.05)
            still(page)
        elif k == "runto":
            show_tab(page, "debugger")
            page.fill("#dbg_addr", a)
            page.click("#dbg_runto")
            time.sleep(0.5)
            if not wait_for(lambda: page.evaluate("MKB.runState === 'paused' && !MKB.REV.busy && !MKB.ffActive && MKB.stepper.steps > 1e6"), secs, 0.2) \
                    or not still(page):
                self.bad(f"{op} did not stop")
            text = page.inner_text("#dbg_status")
            if not text.startswith("Stopped at"):
                self.bad(f"{op}: {text[:200]!r}")
        elif k == "save":
            show_tab(page, "snapshots")
            page.wait_for_timeout(1000)  # the stored ones are listed once IndexedDB has answered
            have = {x["id"] for x in snap_rows(page)["rows"]}
            new = [x["id"] for x in snap_save(page, len(have) + 1, False)["rows"] if x["id"] not in have]
            if not new:
                self.bad(f"not saved: {page.inner_text('#snap_status')[:300]!r}")
                raise RuntimeError("not saved")
            wait_for(lambda: page.inner_text("#snap_status").startswith("Saved"), 60, 0.1)
            self.saved += new
        elif k == "restore":
            restore(page, self.saved[-1])
            still(page)
        elif k == "restorelive":
            at = steps(page)
            show_tab(page, "snapshots")
            snap_click(page, f"#snapshots tr[data-id='{self.saved[-1]}'] button.restore", False)
            wait_for(lambda: page.get_attribute("#snap_status", "data-restored") == self.saved[-1], 60, 0.02)
            s = page.evaluate("[MKB.runState, MKB.stepper.steps]")
            if s[0] != "stepped" or s[1] >= at:
                self.bad(f"restored while running at {at:,}: {s}")
        elif k == "reopen":
            self.query = a
            self.open()
        elif k == "reload":
            page.reload()
            self.ready()
            if "paused=1" not in self.query:
                if page.is_enabled("#dbg_pause"):
                    page.click("#dbg_pause")
                still(page)
        elif k == "download":
            show_tab(page, "snapshots")
            with page.expect_download() as dl:
                page.click("#run_dl")
            self.file = dl.value.path()
        elif k in ("replay", "replayfile"):
            at = steps(page)
            show_tab(page, "snapshots")
            if k == "replay":
                page.click("#run_replay")
            else:
                page.set_input_files("#run_file", self.file)
            if not wait_for(lambda: page.get_attribute("#run_status", "data-replay") in ("match", "differ", "stopped", "error"), secs, 0.1):
                self.bad(f"{op}: did not end")
            still(page)
            text = page.inner_text("#run_status")
            if page.get_attribute("#run_status", "data-replay") != "match" or (k == "replay" and steps(page) != at):
                self.bad(f"{op} of the run to {at:,}: at {steps(page):,}: {text[:300]!r}")
            s = self.said()
            if s["box"] != s["counting"]:
                self.bad(f"after {op}: the count box is {'on' if s['box'] else 'off'}, the run is {'' if s['counting'] else 'not '}counted")
        elif k in ("sure", "text", "uncounted"):
            page.wait_for_timeout(400)
            s = self.said()
            want = "This is another run" if k == "sure" else a.replace("_", " ")
            if k == "uncounted":
                if s["counting"] or s["box"] or s["full"] != "full (JIT)":
                    self.bad(f"after {self.log[-1]}: counted {s['counting']}, box {s['box']}, menu {s['full']!r}: {s['count'][:300]!r}")
            elif want not in s["count"]:
                self.bad(f"after {self.log[-1]} at {s['steps']:,}: the page should say {want!r}: {s['count'][:500]!r}")
        elif k in ("says", "quiet", "counts"):
            page.wait_for_timeout(400)
            s = self.said()
            if k == "counts":
                if not (s["box"] and s["counting"]):
                    self.bad(f"after {self.log[-1]}: the count box is {'on' if s['box'] else 'off'}, the run is {'' if s['counting'] else 'not '}counted")
            elif (ANOTHER in s["count"]) != (k == "says"):
                self.bad(f"after {self.log[-1]} at {s['steps']:,}: the page should {'' if k == 'says' else 'not '}say {ANOTHER!r}: {s['count'][:500]!r}")
        elif k in ("end", "stop"):
            if k == "end":
                self.cont()
            self.stop(secs)
        else:
            raise ValueError(op)
        if k not in ("says", "quiet", "counts", "sure", "text", "uncounted"):
            page.wait_for_timeout(150)
            s = page.evaluate(SAID_JS) if page.locator("#count_text").count() else None
            if s:
                self.truth(s, f"after {op}")
                # Nothing has run: nothing is said about how it ran.
                if not s["steps"] and re.search(r"ran at full speed|the same run every time", s["count"]):
                    self.bad(f"after {op}, nothing has run: {s['count'][:200]!r}")
                if "Full speed is v86's JIT" in s["tip"]:
                    self.bad("the speed menu's tip: Full speed is v86's JIT")
            self.log.append(op)


def play(browser, base, boot, ops, problems, tag, secs):
    """The end of boot with ops done to it, as the page shows it, or None."""
    kernel, query, setup = BOOTS[boot]
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=True)
    errors = []
    try:
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)[:300]))
        row = Row(page, base, kernel, query, problems, tag)
        row.open()
        for op in setup + ops:
            row.do(op, secs)
        s = row.said()
        out = {**page.evaluate(STATE_JS), "said": s, "view": page.evaluate(VIEW_JS), "log": row.log}
        if errors:
            problems.append(f"{tag}: page errors: {errors}")
        return out
    except Exception as e:  # noqa: BLE001 (one row that fails leaves the others)
        problems.append(f"{tag}: {type(e).__name__}: {str(e)[:400]}")
        return None
    finally:
        ctx.close()


def judge(got, ref, want, problems, tag):
    """The end and the notice against the untouched run's."""
    differs = [f"{k} {got[k]} for {ref[k]}" for k in SAME if got[k] != ref[k]]
    said = got["said"]["count"]
    claims = [c for c in CLAIMS if c in said]
    if want == "same" and differs:
        problems.append(f"{tag}: not the untouched run's end: {differs}")
    if differs and ANOTHER not in said:
        problems.append(f"{tag}: ends differently ({differs}) and the page does not say so: {said[:500]!r}")
    if differs and claims:
        problems.append(f"{tag}: ends differently ({differs[:3]}), the page says {claims}")
    if not differs and ANOTHER in said:
        problems.append(f"{tag}: the same end as the untouched run, the page calls it another run: {said[:500]!r}")
    if not differs:
        for k, v in ref["view"]["rows"].items():
            if got["view"]["rows"].get(k) != v:
                problems.append(f"{tag}: row {k!r} is {got['view']['rows'].get(k)}, in the untouched run {v}")
        if got["view"]["end"] != ref["view"]["end"]:
            problems.append(f"{tag}: the end says {got['view']['end']!r}, in the untouched run {ref['view']['end']!r}")
    # The count stepped it to its end: full speed steps nothing on.
    if got["said"]["box"] and got["view"]["end"] and "Full speed steps this run on" in said:
        problems.append(f"{tag}: a counted run that ended: {said[:500]!r}")
    # A checkpoint is restored by Step back only.
    if "a checkpoint was restored" in said and not any(x.partition(":")[0] in ("back", "backn") for x in got["log"]):
        problems.append(f"{tag}: no checkpoint was restored: {said[:500]!r}")
    true_stages(got, problems, tag)
    return bool(differs)


def run_table(ctx, label, rows, secs):
    failed, refs = False, {}
    only = [x for x in os.environ.get("MKB_WAYS_ONLY", "").split(";") if x]
    for name, (boot, ops, want) in rows.items():
        if only and name not in only:
            continue
        problems, r = [], {}
        t0 = time.monotonic()
        if boot not in refs:
            refs[boot] = play(ctx.browser, ctx.base, boot, ["stop"] if "paused=1" not in BOOTS[boot][1] else ["end"], problems,
                              f"untouched ({boot})", secs)
            if refs[boot]:
                if ANOTHER in refs[boot]["said"]["count"]:
                    problems.append(f"untouched ({boot}): called another run: {refs[boot]['said']['count'][:300]!r}")
                print(f"untouched {boot}: " + str({k: refs[boot][k] for k in SAME if k != "regs"}), flush=True)
        ref = refs[boot]
        got = ref and play(ctx.browser, ctx.base, boot, ops, problems, name, secs)
        if got:
            r["end"] = {k: got[k] for k in ("steps", "ram", "irq0", "clock")}
            r["differs"] = judge(got, ref, want, problems, name)
            r["said"] = got["said"]["count"][:700]
            r["menu"] = got["said"]["full"]
        else:
            problems.append(f"{name}: no end")
        failed |= report(label, problems, r, row=name, boot=boot, ops=" ".join(ops), seconds=round(time.monotonic() - t0))
    return failed


def suite_ways(ctx):
    return run_table(ctx, "ways", ROWS, 600)


def suite_ways_debian(ctx):
    # A Debian boot under coverage (site/jscov.py) is about 20 times slower:
    # without it here; the minified Linux's rows cover the same code.
    jscov.hold()
    try:
        return run_table(ctx, "ways_debian", DEBIAN_ROWS, 2400)
    finally:
        jscov.release()
