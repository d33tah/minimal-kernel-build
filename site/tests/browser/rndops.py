"""What the random suites rndway and rndway_debian do (plans A3k and A3l): the
boots and the sequences of controls, a seed at a time, and the hooks and
texts with which rndway.py checks them."""

import re

MINI_SPEEDS = ["full", "1000000", "100000"]
DEBIAN_SPEEDS = ["full", "10000000"]
CLOCKS = ["10", "100", "1000"]
# One seed in this many runs without the debugger (its v86.wasm exports no interpreter).
NO_DEBUGGER_EVERY = 25

# What ran, seen from outside the page's own record: v86's main_loop (the
# JIT; bp: under a Run to's breakpoints) and the stepper, past the
# fast-forward. first: which of the two ran first since the last take().
# A3w (rndway seed 25002): a main_loop counts where it ran an instruction (a
# replay that ends where its recorded JIT stretch starts, at the kernel
# entry, calls it once and runs nothing; the test took that for the JIT).
RAN_INIT_JS = """() => setInterval(() => { const st = window.MKB && MKB.stepper;
  if (!st || st.rndRan) return;
  const ran = st.rndRan = { jit: 0, bp: 0, step: 0, first: '' }, c = st.cpu, main = c.main_loop, run = st.run;
  c.main_loop = function (...a) {
    const ff = MKB.ffActive, entered = st.sinceEntry >= 0, i0 = c.instruction_counter[0], r = main.apply(this, a);
    if (c.instruction_counter[0] !== i0) { if (!ff) { ran.jit++; ran.first = ran.first || 'jit'; } else if (entered) ran.bp++; }
    return r; };
  st.run = function (...a) { const s = st.steps, r = run.apply(this, a), n = st.steps - s;
    if (n && !MKB.ffActive && !c.rndIn) { ran.step += n; ran.first = ran.first || 'step'; }
    return r; }; }, 1)"""
RAN_TAKE_JS = """() => { const r = MKB.stepper && MKB.stepper.rndRan; if (!r) return { jit: 0, bp: 0, step: 0, first: '' };
  const out = { ...r }; Object.assign(r, { jit: 0, bp: 0, step: 0, first: '' }); return out; }"""

# Every stop kept in this browser, whatever the storage key is: [[key, state], ...].
STOPS_JS = """() => { const out = [];
  for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i);
    if (k.startsWith('mkb-stops')) out.push(...JSON.parse(localStorage.getItem(k))); }
  return out; }"""

# What a hot patch's button does once its code is compiled (kits and a
# compiler are the kit job's): its bytes, at the address patches take.
PATCH_JS = """() => { const n = MKB.hpPatches().length + 1;
  MKB.inputPatch(MKB.stepper, { n, path: 'kernel/exit.c', text: '', used: 16 * n, funcs: [], lines: null,
    writes: [[0x60000 + 16 * n, '90c3']] });
  MKB.afterStop(); }"""

# Replay this run, and Pause (pressed inside the page) past count n.
CUT_JS = """(n) => new Promise((done) => { const was = MKB.stepper, t0 = Date.now(), t = setInterval(() => {
    const st = MKB.stepper, over = st && st !== was && !MKB.replayActive() && MKB.runState === 'paused' && !MKB.ffActive;
    if (over || Date.now() - t0 > 600000) { clearInterval(t); done(null); return; }
    if (!st || st === was || st.steps < n || document.getElementById('dbg_pause').disabled) return;
    clearInterval(t);
    document.getElementById('dbg_pause').click();
    done([st.steps, st.sinceEntry]); }, 1);
  document.getElementById('run_replay').click(); })"""

CONTINUE_RE = re.compile(r"Continue (can make|makes) this another run|From the kernel entry on this (can be|is) another run")
WENT_RE = re.compile(r"another run|went another way")
TIME_RE = re.compile(r"[\d.]+ s of JavaScript stepping time")
DEAD_RE = re.compile(r"[Bb]oot a kernel (first|to )|[Nn]othing has run yet|No kernel is running|no kernel is running|No machine running|no machine\b|Replaying [a-z]")

# Contradictions in one count line.
PAIRS = (("counters stopped there", "Counting"), ("Counting is off", r"Counting \(paused\)"),
         ("run by the JIT", "as it was stepped so far"), ("Counting is off", "counting the"),
         (r"instructions stepped\b", "Run to with the JIT"), ("stays the same run", "another run than"))

# A run of the minified Linux, as a file (to replay without the debugger).
RUN_FILE = {"format": "mkb-run", "version": 2, "kernel": "minified-linux", "initrd": None, "ram": 2097152,
            "cmdline": "nokaslr cryptomgr.notests", "clock": "10", "speed": "full", "count": False, "paused": False,
            "fastforward": True, "rtc": "2026-01-01T00:00:00.000Z", "seed": 1, "panicbudget": None, "log": [],
            "end": {"at": 1500000, "t": 150, "icount": 0, "eip": 0, "ram": "", "screen": ""}}


def initrd_file(letter):
    """Two files of one name and size: their contents are all that differs."""
    return {"name": "same.img", "mimeType": "application/octet-stream", "buffer": letter.encode() * 4096}


def mini_boot(rng):
    return {"speed": rng.choice(MINI_SPEEDS + ["full"]), "count": rng.choice([0, 0, 1, 1]),
            "clock": rng.choice(["10", "10", "10", "100", "1000"]), "paused": rng.choice([0, 1]), "ff": rng.choice([0, 1, 1]),
            "initrd": "", "ram": 0}


def mini_ops(rng):
    """3 to 8 controls, a few more where one brings others along. Many
    sequences run a while and pause first, and pick a clock or a speed
    there. People undo what they did: after a Step the next is often the
    Step back of as many, after the end a Step back from it, after a Save a
    reload or a Restore, after a patch a Step back past it."""
    n, ops, last = rng.randint(3, 8), [], ""
    if rng.random() < 0.5:
        last = "run:" + str(rng.choice([300, 900]))
        ops.append(last)
    while len(ops) < n:
        k, _, a = last.partition(":")
        r = rng.random()
        if k == "stepn" and r < 0.8:
            op = "backn:" + a
        elif k in ("back", "backn", "backto") and r < 0.6:
            op = rng.choice(["save", "save", "mark", "runfile", "run:300", "speed:full"])
        elif k == "run" and r < 0.5:
            op = rng.choice(["clock:" + rng.choice(CLOCKS), "clock:" + rng.choice(CLOCKS), "speed:" + rng.choice(MINI_SPEEDS)])
        elif k == "clock" and r < 0.8:
            op = rng.choice(["stepn:1", "stepn:1000", "stepn:5000", "run:400"])
        elif k in ("toend", "initrd") and r < 0.4:
            op = rng.choice(["back", "backn:1000", "backn:100000", "backto:start_kernel"]) if k == "toend" else "toend"
        elif k == "toend" and r < 0.75:
            op = rng.choice(["save", "mark"])
        elif k == "save" and r < 0.55:
            op = rng.choice(["restore:-1", "restore:-1", "reload"])
        elif k in ("save", "mark") and r < 0.85:  # another boot, to its end, then back
            ops += [rng.choice(["clock:10", "clock:100", "count:off", "count:on", "count:on"]), "boot", "toend"]
            op = "restore:-1" if k == "save" else "bmrestore"
        elif k == "mark" and r < 0.95:
            op = rng.choice(["bmrestore", "bmrestore", "bmreplay", "reload"])
        elif k in ("reload", "boot") and r < 0.8 and any(x in ("save", "mark") for x in ops):
            op = "restore:-1" if "save" in ops else "bmrestore"
        elif k == "cut" and r < 0.8:
            op = rng.choice(["toend", "run:200", "step", "save", "speed:full"])
        elif r < 0.07:  # a patch, and stepped back past it
            ops += ["patch", "stepn:1000"]
            op = "backn:" + str(rng.choice([1000, 5000]))
        elif r < 0.13:  # one file's run to its end, then the other's
            ops += ["speed:full", "initrd:" + rng.choice("AB"), "toend"]
            op = "initrd:" + rng.choice("AB")
        else:
            op = rng.choice([
                "speed:" + rng.choice(MINI_SPEEDS), "speed:" + rng.choice(MINI_SPEEDS),
                "clock:" + rng.choice(CLOCKS), "clock:" + rng.choice(CLOCKS), "clock:" + rng.choice(CLOCKS + ["real"]),
                "clock:" + rng.choice(CLOCKS), "count:" + rng.choice(["on", "off"]), "count:" + rng.choice(["on", "off"]),
                "run:" + str(rng.choice([50, 300, 900])), "run:400",
                "step", "back", "stepn:" + str(rng.choice([1, 1000, 5000])), "stepn:" + str(rng.choice([1, 1000, 5000])),
                "backn:" + str(rng.choice([1, 1000, 5000])), "runto:" + rng.choice(["start_kernel", "rest_init", "do_exit"]),
                "save", "save", "restore:" + str(rng.randint(0, 3)), "reload", "runfile", "replay", "mark", "boot", "toend", "toend",
                "toend", "keys:ab", "keys:ab", "patch",
                "cut:" + str(rng.choice([300000, 800000])), "cut:" + str(rng.choice([300000, 1500000, 2000000]))])
        ops.append(op)
        last = op
        if k == "initrd" and rng.random() < 0.3:
            ops.append("initrd:none")
    return ops[:11]


def debian_boot(rng):
    return {"speed": rng.choice(DEBIAN_SPEEDS + ["full"]), "count": rng.choice([0, 0, 1]), "clock": "10", "paused": 0, "ff": 1,
            "initrd": "", "ram": 0}


def debian_ops(rng):
    ops = [f"pauseat:{rng.choice([100, 420, 600, 800]) * 1000000}"]
    for op in mini_ops(rng)[:5]:
        k, _, a = op.partition(":")
        if k in ("boot", "toend", "initrd", "backto") or op == "clock:real":
            continue
        ops.append("speed:" + rng.choice(DEBIAN_SPEEDS) if k == "speed" else "runto:schedule" if k == "runto" else
                   "run:1500" if k == "run" else "cut:" + rng.choice(["100000000", "420000000"]) if k == "cut" else op)
    return ops


def no_debugger_ops(rng):
    return [rng.choice(["tabs", "boot", "save", "restore", "runfile", "reload", "speed", "keys", "clock"]) for _ in range(rng.randint(3, 6))] + ["tabs"]
