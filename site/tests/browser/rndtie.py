"""Suite rndway's fixed seeds, and two checks of plan A3za that the test makes
from the machine itself (rndway.py calls them):

- tie_judge: which snapshot a bookmark is tied to. The page's own tie was
  what the test expected, so no seed could find one tied to another run's
  snapshot. Here each snapshot and each marked position has a digest of its
  machine: the RAM, the registers, the count, the clock and its rate, the
  guest's date and random numbers, the keys and patches put in.
- clock_kept: where the machine moved from a pause, it did so with the clock
  picked in the menu (also after a step back in a JIT run)."""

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
# (34008, A3za: a JIT run to its end at 10/us, 1000/us picked, replayed, back to the reset vector: Continue ran the
# recorded 10/us run again to 2,129,385 under a menu of 1000/us; a boot at 1000/us ends at 5,818,615.)
# (38062, A3zb: a Save while the machine ran, a reload, a Restore, a bookmark there: tied to that snapshot, rightly,
# and judged against the test's digest of the machine taken after it had gone on; the test keeps none for it now.)
# (39057, A3zc: a run to its stop, hot-patched there, replayed: the replay finished at the stop before the patch logged
# at that count went in, and said it differed in RAM.)
SEEDS = [*range(20, 48), 23055, 25002, 29003, 30092, 33076, 34008, 38062, 39057]

# (The RAM's hash is two word-wise ones of its own: suite willrun runs these steps with WebCrypto gone, or slow.)
TIE_JS = """() => { const st = MKB.stepper, c = st.cpu, C = MKB.CLOCK, w = new Int32Array(c.mem8.buffer, c.mem8.byteOffset, c.mem8.length >> 2);
  let a = 0x811c9dc5 | 0, b = 0x9e3779b9 | 0;
  for (let i = 0; i < w.length; i++) { a = Math.imul(a ^ w[i], 0x01000193); b = Math.imul((b << 13 | b >>> 19) ^ w[i], 0x5bd1e995); }
  return { steps: st.steps, icount: c.instruction_counter[0] >>> 0, eip: c.instruction_pointer[0] >>> 0, eflags: c.get_eflags() >>> 0,
    regs: Array.from(c.reg32, (x) => x >>> 0).join(','), ram: [a >>> 0, b >>> 0].join(),
    clock: C.virtual ? C.now() + ' at ' + C.mips : 'real', guest: C.virtual ? JSON.stringify(MKB.GUEST.state()) : 'real',
    put: JSON.stringify(MKB.INPUT.log.filter((e) => (e.keys || e.patch) && e.at <= st.steps).map((e) => [e.at, e.keys || e.patch.writes])) }; }"""


def tie_digest(page):
    return page.evaluate(TIE_JS)


def tie_judge(row, now, saved):
    """The bookmark just made at the machine now (None where it was running); saved: with a snapshot of its own."""
    if now is None or saved:
        return
    tied = row.page.evaluate("MKB.BM.list.at(-1)?.t.snap")
    if tied:
        was = row.digests.get(tied)
        wrong = [k for k in now if was and was[k] != now[k]]
        if wrong:
            row.bad(f"a bookmark at {now['steps']:,} is tied to a snapshot of another machine: {wrong} differ: "
                    f"{[(was[k], now[k]) for k in wrong if k != 'ram']}")
    elif row.fresh:
        row.bad(f"a bookmark at {now['steps']:,}, right after a Save or a Restore of that snapshot, is not tied to it")


def tie_restored(row, snap, paused):
    """A3zb: snapshot snap was restored and the machine is paused. Where it is snap's machine again (by the test's own
    digest), snap is as fresh as right after its Save: a bookmark made next has to be tied to it (only a Save made it so).
    A3zc: a snapshot saved while the machine ran has no digest from its Save (seed 38062); its first Restore onto a
    paused machine (paused: before the Restore, so it stays at the snapshot) takes it."""
    if not row.page.evaluate("MKB.runState === 'paused' && !MKB.ffActive && !MKB.replayActive()"):
        return None
    if snap not in row.digests:
        if not paused:
            return None
        row.digests[snap] = tie_digest(row.page)
        print(f"rndtie: digest of {snap} at its first Restore, {row.digests[snap]['steps']:,}", flush=True)
    return snap if tie_digest(row.page) == row.digests[snap] else None


def clock_kept(row, op, k, picks, paused, before, after):
    """Paused (no replay), then op moved the machine: its clock is the one picked."""
    if k not in ("step", "stepn", "run", "toend", "end") or not paused or after[0] == before[0] or after[1] != "paused" or \
            picks["clock"] == "real" or row.picks()["clock"] != picks["clock"] or row.page.evaluate("MKB.ffActive"):
        return
    got = row.page.evaluate("[MKB.CLOCK.virtual, MKB.CLOCK.mips]")
    if got != [True, int(picks["clock"])]:
        row.bad(f"{op} from {before[0]:,} to {after[0]:,} with the clock {picks['clock']}/us picked: it ran at {got}")
