"use strict";

// The run's way (A3j): what decides where a run goes from here, kept in one
// place (stepper.way), and everything the page says about it derived from
// that: whether this is the untouched run (the same boot, let run to its
// stop), what Continue would do to it, what full speed is here.
//
// What decides a run, besides its boot settings and inputs (replay.js: the
// settings, the typed keys and patches in the log):
//   - the way: stepped, or run by v86's JIT in slices, or the fast-forward
//     to the kernel entry. Stepping checks the timers every 1,024
//     instructions, the JIT between two slices, so the timer's interrupts
//     come at other instructions. Where the stepping pauses or how fast it
//     goes does not matter, nor does a Pause between two slices.
//   - where the JIT's slices end: where it started, and its hidden state
//     (compiled code, hot spots), which a Save, a Restore, a Step back and
//     the page's own JIT checkpoints reset (v86ResetHidden). The
//     checkpoints come at counts that follow from the last reset
//     (reverse.js), so they are part of the untouched run.
//   - breakpoints: a Run to with the JIT writes HLTs into the kernel.
//   - the clock: its rate and where each rate began (clock.js), real time.
//   - how it goes on: the count (stepping, up to the stop), and whether the
//     JIT may run at full speed (free): a boot at full speed with the count
//     off, the count switched off at full speed, or past the stop.
//
// A control that is picked changes nothing until the machine moves: the
// clock, the speed and the count picked and picked back leave the run as it
// was. Every stretch the machine runs comes through wayMoved(), which
// compares it with the stretch the untouched run has there: a difference is
// a turn. wayPlan() is what Continue does: run.js resume() does it, and
// everything the page says beforehand is read from it (A3l: the sentences
// had worked it out again, and left out what is recorded ahead of a run
// stepped back). wayPending() is the turn that it would make. A clock that
// the machine has not moved with yet (also after stepping back to where it
// was changed) is taken back as a whole by picking the one before it.
//
// The way is part of the run's record (A3k: stepbase.js runTake, runPut),
// so a snapshot, a checkpoint of the reverse history and the fast-forward's
// slice each bring it back as it was there, with the stages, the end, the
// entry and what is known of them. Stepped back, what was decided at a count
// is of the stretch that starts there, unless the checkpoint already had it
// (wayCatchUp). Run files, bookmarks and replays (run.way) keep it too;
// wayOld() reads what an older page's record says, and what that record
// does not say is said to be not known.
//
// What a turn makes of the run. Another clock makes another run for
// certain (the clock is part of the state), and so does a hot patch (the
// input log has it). Keys typed before the stop can. Any other turn only moves the moments at which the
// timer is checked, and nothing in the machine tells them apart until an
// interrupt comes at another instruction. That need not happen: the JIT's
// slices end where its compiled blocks do, so a run stepped for one
// instruction from the reset vector ends its first slice at 100,005, as the
// untouched run does, and is that run from there on (measured). Such a turn
// "can" make another run. At the stop the page can know: it compares with
// where the boot's untouched run stopped: as this browser has seen it
// (STOPS_KEY), or as the site ships it for its own boots (stops.js).

import { CLOCK } from "./clock.js";
import { num } from "./util.js";
import { stepper, runState, counting, entryPhase, api, provide } from "./page.js";
import { ffActive, ffWaits } from "./fastforward.js";
import { STEP_CONST } from "./stepper.js";
import { MSET, CLOCKS } from "./machtab.js";
import { stopKnown, stopKeep } from "./stops.js";

const { TEXT_PANIC, TEXT_PROMPT } = STEP_CONST;

// hist: [{ at, kind: "ff" | "step" | "jit" | "bp" | "real" | "stop", free }]:
//   how the run went on from count at; bp: the JIT with breakpoints; stop:
//   the prompt or the end (what comes after it is decided anew).
// turns: [{ at, why: "step" | "jit" | "bp" | "ffto" | "clock" | "save" |
//   "reset" | "replayed" | "ff" | "old", entry, text }]; ffto: a Run to's
//   fast-forward to the entry; replayed: the JIT on from where a replay
//   ended (wayReplayed); a clock's also has t (when) and, changed
//   from a virtual one, was (the clock before it).
// boot: how the untouched run goes on ("step" or "jit"; "" before it runs).
// ffBoot: it starts with the fast-forward. own: this page ran all of it.
// stop: { at, state, same } at its stop: the state there, and whether the
//   untouched run's is the same (null where this browser has not seen it).
// counted: the count ran when the machine last moved; pick: the JIT may
//   run it from here (the count switched off at full speed), null when
//   the last stretch decides. phase: the boot steps to the entry (a slower
//   speed), and on from it at full speed too. real: it ran on real time.
//   past: it went on past its stop. old: what an older record does not say.
const wayNew = () => ({ boot: "", hist: [], turns: [], counted: false, pick: null, phase: false, real: false, past: false, old: "",
	ffBoot: false, own: true, stop: null });

// The page follows a recorded run (the machine's doing, not the run's).
const replaying = () => api.step.replayActive();
const lastOf = (list) => list[list.length - 1] || null;

// At count at the machine is at the stop (the prompt, or the panic's last
// line; not a dead CPU, which does not go on) and has not moved since. (A
// stretch that gets to the stop began before it: wayMoved asks for its start.)
function atStop(st, hist, at) {
	const p = st.prompt && st.prompt.steps <= at ? st.prompt.steps : -1;
	const stop = Math.max(p, st.end && st.end.steps <= at && /^panic-/.test(st.end.kind) ? st.end.steps : -1);
	return stop >= 0 && !hist.some((e) => e.at >= stop && e.kind !== "stop");
}

// The run's last stretch before count at: { kind, free }, breakpoints left
// out (the run goes on as it did before them); kind "" before it ran.
function wayLast(st, at = st.steps) {
	const hist = st.way.hist;
	if (atStop(st, hist, at))
		return { kind: "stop", free: true };
	return lastOf(hist.filter((e) => e.kind !== "bp")) || { kind: "", free: false };
}

// The untouched run ends at its stop: what is done there or after it (from
// count at) is no turn.
const wayPast = (st, at = st.steps) => st.way.past || (!!st.prompt && st.prompt.steps <= at) || (!!st.end && st.end.steps <= at) ||
	st.way.hist.some((e) => e.kind === "stop");

// The JIT ran some of this run past the fast-forward (not seen by the stepper).
const wayJitRan = (st) => st.way.hist.some((e) => e.kind === "jit" || e.kind === "bp" || e.kind === "real");

// Nothing has decided the way yet: before the first instruction and on the
// fast-forward the controls do, when the machine gets to the entry.
const undecided = (last) => last.kind === "" || last.kind === "ff";

// Whether the JIT runs this run on at full speed with the count off. A run
// only stepped so far is stepped on (A3h, A3i), except where free says so.
function wayFree(st, last = wayLast(st)) {
	return st.way.pick !== null ? st.way.pick : undecided(last) ? !toEntry(st) && !st.way.phase : last.free;
}

// The page steps st to the entry (a run as it was elsewhere says it itself: runAhead).
const toEntry = (st) => (st.entryPhase === undefined ? entryPhase : st.entryPhase);

// What full speed does here: "step" or "jit". endAhead: the JIT cannot see
// the stages up to an end this run has recorded or lost (A3b).
const wayFull = (st) => (counting || toEntry(st) || st.endAhead() || !wayFree(st) ? "step" : "jit");
// How the machine goes on from here with the controls as they are.
const wayNext = (st, speed = MSET.speed) => (speed !== "full" ? "step" : wayFull(st));
// The boot's own way, at its first instruction: the controls'. Stepping for
// an end recorded ahead (a snapshot saved after stepping back to the reset
// vector) is not the boot's: it was taken for the boot's way, and the page
// said nothing of a run that ended elsewhere (A3l, rndway seed 6233).
const wayBootNext = (st, speed = MSET.speed) => (speed !== "full" || counting || toEntry(st) || !wayFree(st) ? "step" : "jit");

// The stepper was running to the stop whose text is on the screen, under
// the JIT (run.js jitExactStop): it goes on stepping there.
const stopNear = (st) => !st.jitMid && ((!!(st.textSeen & TEXT_PROMPT) && !st.prompt) || (!!(st.textSeen & TEXT_PANIC) && !st.end));

// Stepped back: the run as it is at the furthest count, to ask it what is
// asked of st (the JIT, run again up to there, is in the middle of what it runs).
const runAhead = (st) => Object.assign(Object.create(st), st.tip, { steps: st.ahead, ahead: 0, future: [], tip: null, jitMid: true });

// What Continue does with st, at speed:
//   ff: the fast-forward held there goes on;
//   again: the recorded run first, from here ("step") or from a checkpoint
//     ("jit", where the JIT ran some of it), up to the count to; "stop": the
//     stepper goes on to the stop that it was near;
//   stops: at to the recorded run stops (its prompt or end), and so does
//     Continue;
//   run: the run from where it goes on (st, or as it is at the furthest
//     count), kind: how ("step" or "jit").
// Anything that makes another run from here (another clock, typed keys,
// the JIT from the middle of what was stepped) leaves what is recorded ahead.
function wayPlan(st, speed = MSET.speed) {
	const plan = { ff: ffWaits(st), again: "", to: st.steps, stops: false, run: st, kind: wayNext(st, speed) };
	if (replaying())
		return { ...plan, kind: api.step.replayKind() || plan.kind };
	if (plan.ff || !st.behind())
		return !plan.ff && plan.kind === "jit" && stopNear(st) ? { ...plan, again: "stop" } : plan;
	// A3za (rndway seed 34008): before what the JIT ran ahead, which had gone
	// first: Continue ran the recorded 10/µs run again under a menu of 1000/µs.
	// Back at the reset vector the clock picked is the boot's own.
	if (clockPicked() || api.step.inputsWaiting())
		return st.way.hist.length || !clockPicked() ? plan : { ...plan, kind: wayBootNext(st, speed) };
	const stop = st.stopAhead(), ahead = { to: Math.min(st.ahead, stop), stops: stop <= st.ahead, run: runAhead(st) };
	if (api.step.revNeedsJit(st, Infinity))
		return { ...plan, ...ahead, again: "jit", kind: ahead.stops ? "jit" : wayNext(ahead.run, speed) };
	return plan.kind === "step" ? { ...plan, ...ahead, again: "step" } : stopNear(st) ? { ...plan, ...ahead, again: "stop" } : plan;
}

const clockPicked = () => {
	const mips = api.machine.clockMips();
	return mips ? !(CLOCK.virtual && CLOCK.mips === mips) : CLOCK.virtual;
};
// The last change of the clock, if the machine has not moved with it, or
// null. (Halted, it moves by the time alone.)
function clockUndo(st) {
	const t = lastOf(st.way.turns);
	return t && t.why === "clock" && t.was && t.at === st.steps && CLOCK.virtual && CLOCK.now() === t.t ? t : null;
}

// The machine goes on with the clock mips (0: real time): a turn, or the
// last one taken back. Returns that one or null.
function wayClock(st, mips) {
	const undo = clockUndo(st);
	if (undo) {
		Object.assign(CLOCK, undo.was);
		st.way.turns = st.way.turns.filter((t) => t !== undo);
		if (mips === CLOCK.mips)
			return undo;
	}
	const was = CLOCK.virtual && mips ? { was: { mips: CLOCK.mips, base: CLOCK.base, baseSteps: CLOCK.baseSteps } } : {};
	CLOCK.set(!!mips);
	if (mips)
		CLOCK.setMips(mips);
	wayTurn(st, { why: "clock", text: clockName(mips ? String(mips) : "real"), t: CLOCK.now(), ...was });
	st.jitMid = false;
	return undo;
}

const clockName = (v) => (CLOCKS.find(([x]) => x === v) || ["", v])[1];

// The turn that a stretch of kind would be from here, or null. clean: the
// JIT's hidden state is the run's own here (jitMid, a planned checkpoint).
function turnFor(st, kind, clean = true, last = wayLast(st), at = st.steps) {
	const w = st.way, k = last.kind;
	// (No two runs on real time are the same: nothing to differ from.)
	if (w.real || wayPast(st, at))
		return null;
	if (kind === "bp")
		return (lastOf(w.hist) || {}).kind === "bp" ? null : { why: "bp" };
	if (kind === "ff")
		return k === "" && st.within === "ffto" && wayNext(st) === "jit" ? { why: "ffto" } : null;
	if (k === "") // a replay starts as its run did
		return replaying() || kind === wayBootNext(st) ? null : { why: kind };
	if (k === "ff") {
		// Held there and not gone on with: its slices are not repeated.
		if (st.ffHeld)
			return kind === "step" && w.boot === "step" ? null : { why: "ff" };
		return kind === w.boot ? null : { why: kind, entry: at === st.sinceEntry };
	}
	if (k !== kind)
		return { why: kind };
	// After a Run to with breakpoints the JIT starts anew: that turn's doing.
	// (A3y: where a replay ended, replay.js replayFinish.)
	return kind === "jit" && !clean && lastOf(w.hist).kind !== "bp" ? { why: st.jitAfter === at ? "replayed" : "reset" } : null;
}

function wayTurn(st, turn, at = st.steps) {
	if (!wayPast(st, at))
		st.way.turns.push({ at, ...turn });
}

// The machine ran from count from to here: how ("step": the stepper, "jit":
// a slice of the JIT); clean as in turnFor. Re-runs of the recorded run
// (stepped back) do not come here, nor does what is not this machine's. A
// replay's own stretches do: where it leaves its recording, the way is what
// this machine ran.
function wayMoved(st, how, from, clean) {
	const w = st.way, R = api.step.REV;
	if (st !== stepper || R.rerun)
		return;
	// The JIT's loop steps a halted CPU and the last part before a stop.
	const jit = how === "jit" || R.inJit > 0 || (runState === "jit" && !st.within);
	const kind = /^ff/.test(st.within) && st.sinceEntry < 0 ? "ff" : /^ff/.test(st.within) ? "bp" : !jit ? "step" : st.within === "bp" ? "bp" : "jit";
	const last = wayLast(st, from), stop = last.kind === "stop";
	if (!w.hist.length) {
		w.boot = replaying() && kind !== "ff" ? kind : wayBootNext(st);
		w.phase = entryPhase;
		w.ffBoot = st.within === "ff";
	}
	const turn = turnFor(st, kind, clean || (how === "step" && jit), last, from);
	// A Save (or the clock) here is the turn already, and its reset is this one.
	if (turn && !(turn.why === "reset" && w.turns.some((t) => t.at === from && (t.why === "save" || t.why === "clock"))))
		wayTurn(st, turn, from);
	if (!CLOCK.virtual)
		w.real = true;
	const ran = wayJitRan(st);
	const free = kind === "jit" || (kind === "bp" ? last.free :
		MSET.speed === "full" && !counting && !entryPhase ? wayFree(st, last) : (ran || stop) && last.free);
	const e = lastOf(w.hist);
	if (!e || stop || e.kind !== kind || e.free !== free)
		w.hist.push({ at: from, kind, free });
	if (kind !== "ff")
		st.ffHeld = false;
	w.counted = counting;
	w.pick = null;
}

// v86's own loop starts (real time): what it runs is not counted.
function wayReal(st) {
	const w = st.way;
	if (!w.hist.length)
		w.boot = "jit";
	if ((lastOf(w.hist) || {}).kind !== "real")
		w.hist.push({ at: st.steps, kind: "real", free: true });
	w.real = true;
	st.uncounted = true;
	w.counted = counting;
	w.pick = null;
}

// The count is switched off (or given up): at full speed the JIT goes on
// from here, where the count stepped it since the machine last moved.
function wayCountOff(st) {
	st.way.pick = st.way.counted && MSET.speed === "full" && !entryPhase && !undecided(wayLast(st)) ? true : null;
}

// The count can go on (or start at the entry): the stepper saw this run.
const wayCountable = (st) => !replaying() && !st.end && wayLast(st).kind !== "stop" && !wayJitRan(st);

// A snapshot is saved here: the turn it is, or null. The JIT's hidden state
// is reset by it, which matters only in the middle of what the JIT runs.
const waySave = (st) => (st.jitMid && !wayPast(st) ? { at: st.steps, why: "save" } : null);

// ---- records ------------------------------------------------------------------

// What a record keeps of it (turn: the Save's own, waySave()).
function wayRecord(st, turn = null) {
	const w = st.way, hist = w.hist.slice(), last = wayLast(st);
	if (last.kind === "stop")
		hist.push({ at: st.steps, ...last });
	return { ...w, hist, turns: turn ? [...w.turns, turn] : w.turns.slice(), counting, box: MSET.count, past: wayPast(st), kJit: api.step.REV.kJit,
		behind: st.behind() };
}

// The count box as a record has it (since A3l), or before that where it
// follows from it: counted at the save, or up to its prompt or end (which
// end the count: past).
const wayBox = (way) => (typeof way.box === "boolean" ? way.box : way.counting === true || (way.counted === true && way.past === true));

const isWay = (x) => !!x && Array.isArray(x.hist) && Array.isArray(x.turns) &&
	x.hist.concat(x.turns).every((e) => e && typeof e.at === "number");

const OLD_WAY = "Not known whether this is the untouched run: an older page saved this and did not keep what was done to the run before. ";

// The same from an older page's record (stop: a snapshot's meta.stop, or
// null for a run file): the run's log says where the JIT and the stepping
// took over from each other, its taint that the clock changed. (A Run to
// tainted it also when it only stepped: stop.jitRan, since A3i, says
// whether the JIT ran.) A Save was not told from the page's own
// checkpoints. stopAt: where the run stopped (the prompt or the end), known
// after a replay: a switch after that is no turn. entry: the count at the
// kernel entry, where known (658155e08 left the fast-forward at a pause, so
// its first stretch can start before it).
function wayOld(run, stop, steps, stopAt, entry) {
	const w = wayNew();
	// At the stop: its text is on the screen and neither the count nor the
	// stepping at full speed goes on.
	const seen = stop && stop.textSeen ? stop.textSeen & 6 : 0, stopped = !!seen && !stop.stepped && !stop.stepAtFull;
	if (!run || !Array.isArray(run.log)) {
		w.old = OLD_WAY;
		if (stop && stop.jitRan)
			w.hist.push({ at: 0, kind: "jit", free: true });
		return w;
	}
	const modes = run.log.filter((e) => e.mode && e.at <= steps);
	const ff = !run.paused && run.fastforward !== false;
	if (ff && steps > 0)
		w.hist.push({ at: 0, kind: "ff", free: false });
	w.phase = run.speed !== "full";
	w.boot = run.paused ? "" : run.speed === "full" && !run.count ? "jit" : "step";
	let jit = false;
	for (const [i, e] of modes.entries()) {
		const kind = e.mode === "jit" ? "jit" : "step";
		jit = jit || kind === "jit";
		w.hist.push({ at: e.at, kind, free: jit });
		if (i === 0) {
			if (!w.boot)
				w.boot = kind;
			else if (kind !== w.boot)
				w.turns.push({ at: e.at, why: kind, entry: e.at === entry });
		} else if (kind !== lastOf(w.hist.slice(0, -1)).kind && !seen && e.at < stopAt) {
			w.turns.push({ at: e.at, why: kind });
		}
	}
	if (stop && stop.jitRan && !jit)
		w.hist.push({ at: steps, kind: "bp", free: false });
	const taint = run.taint && run.taint.at <= steps ? run.taint : null, runTo = !!taint && /^a Run to with the JIT/.test(taint.why);
	if (taint && (!runTo || (stop && stop.jitRan)))
		w.turns.push({ at: taint.at, why: "old", text: taint.why });
	const last = lastOf(modes), reset = lastOf(run.log.filter((e) => e.reset));
	// Saved under the JIT: the Save reset its hidden state, also in the run
	// that went on (at its stop that is no turn).
	if (stop && !stopped && last && last.mode === "jit" && !(reset && reset.at === steps))
		w.turns.push({ at: steps, why: "save" });
	if (stopped)
		w.hist.push({ at: steps, kind: "stop", free: true });
	// Not known: a switch before or after the stop, a Save under the JIT,
	// whether a Run to ran the JIT.
	if (!w.turns.length && (jit || (seen && modes.length > 1) || (runTo && !(stop && stop.jitRan === false))))
		w.old = OLD_WAY;
	return w;
}

// The run of a record goes on from here (a Restore, a replay that ended as
// recorded, then stopAt is where it had stopped). real: the record is of
// real time.
function wayRestore(st, way, run, stop, steps, { real = false, stopAt = Infinity } = {}) {
	const w = { ...wayNew(), ...(isWay(way) ? st.wayCopy(way) : wayOld(run, stop, steps, stopAt, entryAt(st))), own: false };
	// A3j's records do not say how the boot started (its first stretch does,
	// but for a Run to's fast-forward, which is a turn there).
	if (isWay(way) && way.ffBoot === undefined)
		w.ffBoot = !!w.hist.length && w.hist[0].kind === "ff" && !w.turns.some((t) => /^(bp|ffto)$/.test(t.why) && t.at === w.hist[0].at);
	// Before A3l a Run to's fast-forward was called one with breakpoints.
	if (w.hist.length && w.hist[0].kind === "ff")
		w.turns = w.turns.map((t) => (t.why === "bp" && t.at === w.hist[0].at ? { ...t, why: "ffto" } : t));
	if (!isWay(way))
		w.counted = counting;
	// ?revjitk= puts the JIT's checkpoints (and their resets) elsewhere.
	if (isWay(way) && w.hist.some((e) => e.kind === "jit") && (way.kJit || 0) !== api.step.REV.kJit) {
		w.turns.push({ at: steps, why: "old", text: "the JIT's checkpoints are kept at other counts here (?revjitk=)" });
		w.stop = null; // compared with the untouched run of the record's page
	}
	// What a page before A3l found at the stop can be another initrd's
	// (stops.js): compared again.
	if (w.stop && w.box === undefined)
		w.stop = { ...w.stop, same: null };
	for (const key of ["counting", "kJit", "box", "behind"])
		delete w[key];
	if (real)
		Object.assign(w, { real: true, old: "" });
	st.way = w;
	st.ffHeld = false;
}

// A replay that ended as recorded: the run goes on from here. A3y (rndway
// seed 29003): one recorded while stepped back ends in the middle of what the
// JIT ran (the page there went on along the recorded run, from a checkpoint);
// the replay's last slice ends there, so the JIT's slices from here end at
// other counts than the untouched run's, and Continue with the JIT is a turn
// (turnFor). It went on as that run without a word and stopped 488
// instructions earlier, in another state.
function wayReplayed(st, run) {
	wayRestore(st, run.way, run, null, st.steps, { stopAt: stopCount(st) });
	if (isWay(run.way) && run.way.behind) {
		st.jitMid = false;
		st.jitPlanned = false;
		st.jitAfter = st.steps;
	}
}

const entryAt = (st) => (st.entryKnown ? st.sinceEntry : -1);

// Where the machine stopped by itself (the prompt or the end), or Infinity.
const stopCount = (st) => Math.min(st.prompt ? st.prompt.steps : Infinity, st.end ? st.end.steps : Infinity);

// A replay ended other than as recorded (stopped, or it differed): its own
// way goes on. (A recording without one does not say which resets of the
// JIT's state were a Save's.)
function wayReplayLeft(st, run) {
	const w = st.way;
	if (!isWay(run.way)) {
		w.old = wayOld(run, null, run.end.at, stopCount(st), entryAt(st)).old;
		w.turns = w.turns.filter((t) => t.why !== "reset");
	}
}

// Whether the reset e in a replayed run's log was one of the JIT's own
// checkpoints, which the untouched run has too. (A3j's logs do not say it:
// there a Save's reset is a turn.)
const wayPlanned = (run, e) => e.planned === true || (isWay(run.way) && !run.way.turns.some((t) => t.at === e.at));

// ---- where the untouched run stops --------------------------------------------------

// The machine is at its stop and has not moved since.
const wayAtStop = (st) => stopCount(st) === st.steps && !st.way.hist.some((e) => e.at >= st.steps && e.kind !== "stop");

// At the stop: compare with the untouched run of the same boot (stops.js),
// or keep it when this run is it. boot: what decides that run besides the
// way (the files' identity and the boot settings), state(): the machine's
// state as text.
function wayStopped(st, boot, state) {
	const w = st.way;
	if (replaying() || w.real || !w.boot || !wayAtStop(st) || (w.stop && w.stop.at === st.steps && w.stop.same !== null))
		return;
	if (!w.stop || w.stop.at !== st.steps)
		w.stop = { at: st.steps, state: state(), same: null };
	const key = JSON.stringify([...boot, w.boot, w.boot === "jit" && w.ffBoot, w.boot === "jit" ? api.step.REV.kJit : 0]);
	if (w.turns.length || w.old || inputTurns(st).length) {
		const known = stopKnown(key);
		if (known !== null)
			w.stop = { ...w.stop, same: known === w.stop.state };
	} else if (w.own) {
		w.stop = { ...w.stop, same: true };
		stopKeep(key, w.stop.state);
	}
}

// ---- what the page says -----------------------------------------------------------

const TURN_TEXT = {
	step: (t) => (t.entry ? "stepped from the kernel entry, " + num(t.at) + " (as after a boot at a slower speed or with the count on)" :
		"stepped from " + num(t.at)),
	jit: (t) => (t.entry ? "run by the JIT from the kernel entry, " + num(t.at) + " (as after a boot at full speed with the count off)" :
		"run by the JIT from " + num(t.at)),
	bp: (t) => "a Run to with the JIT and breakpoints from " + num(t.at),
	ffto: (t) => "a Run to that fast-forwarded to the kernel entry from " + num(t.at),
	clock: (t) => "the clock set to " + t.text + " at " + num(t.at),
	save: (t) => "a snapshot saved at " + num(t.at) + " (it resets the JIT's state)",
	reset: (t) => "the JIT's state reset at " + num(t.at) + " (a checkpoint was restored)",
	replayed: (t) => "run by the JIT from " + num(t.at) + ", where a replay ended (its slices end at other counts from there)",
	ff: (t) => "the fast-forward to the kernel entry left at " + num(t.at),
	patch: (t) => "hot-patched at " + num(t.at),
	keys: (t) => "keys typed at " + num(t.at),
	old: (t) => t.text + " (at " + num(t.at) + ")",
};
const MOVES_TIMERS = new Set(["step", "jit", "bp", "ffto", "replayed"]);
const CERTAIN = new Set(["clock", "patch"]); // another run for sure
const TURNS_SHOWN = 4; // of more, the first three and the last
const TIMER_TEXT = " (Stepping and the JIT deliver the timer's interrupts at other instructions.)";

// What Continue would make of this run, or null: { why, text, entry }
// (entry: at the kernel entry, the fast-forward runs or waits to go on).
// Before the first instruction the controls are the boot's; keys that wait
// there are not.
function wayPending(st) {
	if (replaying() || runState !== "paused")
		return null;
	const plan = wayPlan(st), run = plan.run, w = run.way, next = plan.kind, last = wayLast(run), undo = clockUndo(run);
	// A3y (rndway seed 30092): keys typed, stepped past and stepped back
	// over go in again where they were typed (INPUT.redo); Continue that does
	// not go along the recorded run (aheadNote) said nothing of them.
	const redo = !plan.again && api.step.inputsAhead().find((e) => e.at < stopCount(run));
	const keys = (api.step.inputsWaiting() || redo) && !wayPast(run) ? { why: "keys", entry: false,
		text: api.step.inputsWaiting() ? "the typed keys go in" : redo.why === "patch" ? "the hot patch at " + num(redo.at) + " is made again" :
			"the keys typed at " + num(redo.at) + " go in again" } : null;
	if (!last.kind)
		return keys || (next === wayBootNext(run) || plan.ff ? null :
			{ why: next, entry: false, text: next === "step" ? "it is stepped" : "the JIT runs it" });
	if ((run.end && (run !== st || st.dead())) || (plan.stops && plan.again !== "stop"))
		return null;
	const entry = last.kind === "ff" && (ffActive || plan.ff);
	if (clockPicked() && !wayPast(run) && !(undo && undo.was.mips === api.machine.clockMips()))
		return { why: "clock", entry, text: "the clock changes to " + clockName(MSET.clock) +
			// A3za: after the JIT, for an end recorded ahead (wayFull, also with the count off) or at a slower speed.
			(next === "step" && last.kind === "jit" ? ", and it is stepped" : "") };
	if (keys)
		return keys;
	const t = entry ? (next === w.boot ? null : { why: next }) : plan.again === "stop" ? null :
		turnFor(run, next, run.jitMid || next !== "jit", last);
	return t && { why: t.why, entry, text: t.why === "step" ? "it is stepped" : t.why === "jit" ? "the JIT runs it" :
		t.why === "ff" ? "the fast-forward to the kernel entry is left" : t.why === "replayed" ? "the JIT goes on from where the replay ended" :
			"the JIT's state was reset by restoring a checkpoint" };
}

const pendingText = (p) => (p.entry ? "From the kernel entry on this " + (p.why === "clock" ? "is" : "can be") + " another run than the untouched one: " :
	"Continue " + (p.why === "clock" ? "makes" : "can make") + " this another run than the untouched one: ") + p.text + "." +
	(p.why === "step" || p.why === "jit" ? TIMER_TEXT : "") + " ";

// Whether this is the untouched run, as far as this page knows.
const wayClean = (st) => !wayTurns(st).length && !st.way.old && !st.way.real && !wayPast(st);

// What went into this run before its stop (a patch, the first of typed keys).
function inputTurns(st) {
	const inputs = api.step.runInputs(st).filter((e) => e.at < stopCount(st));
	return [...inputs.filter((e) => e.why === "patch"), ...inputs.filter((e) => e.why === "keys").slice(0, 1)];
}

const byCount = (turns) => turns.sort((a, b) => a.at - b.at);

// What made this another run, or can have: the turns and the inputs, by
// count. A clock change that Continue takes back is none.
function wayTurns(st) {
	const undo = clockUndo(st), back = undo && undo.was.mips === api.machine.clockMips();
	return byCount([...st.way.turns.filter((t) => !back || t !== undo), ...inputTurns(st)]);
}

// Stepped back, Continue goes along the recorded run (wayPlan): what makes
// that another run ahead of here, as a sentence, or "".
function aheadNote(st, plan) {
	if (!plan.again || plan.run === st)
		return "";
	const run = plan.run, end = Math.min(stopCount(run), plan.stops ? plan.to : Infinity);
	const turns = byCount([...run.way.turns.slice(st.way.turns.length), ...api.step.inputsAhead()].filter((t) => t.at < end && t.at <= plan.to));
	if (!turns.length)
		return "";
	const stop = plan.stops && run.way.stop && run.way.stop.at === plan.to ? run.way.stop.same : null;
	const all = turnsText(turns) + "." + (turns.some((t) => MOVES_TIMERS.has(t.why)) ? TIMER_TEXT : "") + " ";
	return stop ? "Continue goes forward on the recorded run to " + num(plan.to) + ", which stopped exactly where the untouched one stops, although it went another way: " + all :
		"Continue goes forward on the recorded run to " + num(plan.to) + ", and from " + num(turns[0].at) + " on that " +
		(stop === false || turns.some((t) => CERTAIN.has(t.why)) ? "is" : "can be") + " another run than the untouched one: " + all;
}

const turnsText = (turns) => {
	const all = turns.map((t) => (TURN_TEXT[t.why] || TURN_TEXT.old)(t)), more = all.length - TURNS_SHOWN;
	return (more > 0 ? [...all.slice(0, TURNS_SHOWN - 1), "(" + more + " more)", all[all.length - 1]] : all).join(", ");
};

// The sentences about the run's way for the count line.
function wayNote(st) {
	const w = st.way, patched = api.step.runInputs(st).filter((e) => e.why === "patch").map((e) => e.at);
	if (replaying())
		return patched.length ? "Hot-patched at " + patched.map(num).join(", ") + ". " : "";
	const turns = wayTurns(st), last = wayLast(st), stop = w.stop && st.steps >= w.stop.at ? w.stop : null, plan = wayPlan(st);
	let text = "";
	if (stop && stop.same && (turns.length || w.old)) {
		text = "This run stopped exactly where the untouched one stops, in the same state (the instruction count, the registers, the RAM, the " +
			"screen and the clock)" + (turns.length ? ", although it went another way: " + turnsText(turns) : "") + ". ";
	} else if (turns.length) {
		const sure = (stop && stop.same === false) || turns.some((t) => CERTAIN.has(t.why));
		text = "This " + (sure ? "is" : "can be") + " another run than the untouched one from instruction " + num(turns[0].at) + " on: " + turnsText(turns) + "." +
			(turns.some((t) => MOVES_TIMERS.has(t.why)) ? TIMER_TEXT : "") + " ";
	} else if (w.old && stop && stop.same === false) {
		text = "This is another run than the untouched one: it stopped in another state. ";
	} else if (w.old) {
		text = w.old;
	} else {
		const p = wayPending(st);
		if (p)
			text = pendingText(p);
	}
	if (runState === "paused")
		text += aheadNote(st, plan);
	const late = patched.filter((at) => at >= stopCount(st));
	if (late.length)
		text += "Hot-patched at " + late.map(num).join(", ") + ", after its stop. ";
	// What full speed does with a run stepped so far (A3i); not at the end
	// of a run the count stepped there.
	if (MSET.speed === "full" && !counting && !(st.end && w.counted) && last.kind === "step" && !entryPhase && runState !== "jit" && plan.kind === "step")
		text += (wayJitRan(st) ? "Full speed steps this run on, as it was stepped apart from the " + (st.jitBeforeEntry ? "fast-forward and the " : "") + "Run to with the JIT" :
			"Full speed steps this run on, as it was stepped " + (st.jitBeforeEntry ? "since the fast-forward with the JIT" : "so far") +
			(!text && !w.real && !w.past ? ", so it stays the same run" : "")) +
			"; a boot at full speed with the count off runs the JIT. ";
	if (MSET.count && !counting && !st.end && last.kind !== "stop" && wayJitRan(st))
		text += "The count steps every instruction and the JIT ran some of this run: the count starts with the next boot. ";
	return text;
}

// The speed menu's entry for full speed: what it does here.
function wayFullText() {
	return stepper ? "full (" + (wayPlan(stepper, "full").kind === "step" ? "stepped" : "JIT") + ")" : "full";
}

// The page API's entries of this module (page.js).
provide({ wayMoved });

export { wayNew, wayJitRan, wayFree, wayPlan, stopNear, clockPicked, wayClock, wayReal, wayCountOff, wayCountable, isWay, wayBox,
	waySave, wayTurn, wayRecord, wayRestore, wayReplayed, stopCount, wayReplayLeft, wayPlanned, wayStopped, wayPending, wayClean, wayNote, wayFullText };
