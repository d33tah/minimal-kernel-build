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
// a turn, and from there on it is another run. wayPending() is the turn
// that Continue would make. Stepped back, the stretches and turns ahead of
// the machine are not its own (active()), and wayBranch() drops them.
//
// Snapshots (meta.stop.way), run files, bookmarks and replays (run.way)
// keep it (wayRecord, wayRestore); wayOld() reads what an older page's
// record says, and what that record does not say is said to be not known.

import { CLOCK } from "./clock.js";
import { num } from "./util.js";
import { stepper, runState, counting, entryPhase, setEntryPhase, api, provide } from "./page.js";
import { ffActive, ffWaits } from "./fastforward.js";
import { MSET, CLOCKS } from "./machtab.js";

// hist: [{ at, kind: "ff" | "step" | "jit" | "bp" | "real" | "stop", free }]:
//   how the run went on from count at; bp: the JIT with breakpoints; stop:
//   the prompt or the end (what comes after it is decided anew).
// turns: [{ at, why: "step" | "jit" | "bp" | "clock" | "save" | "reset" |
//   "ff" | "old", entry, text }].
// boot: how the untouched run goes on ("step" or "jit"; "" before it runs).
// counted: the count ran when the machine last moved; pick: the JIT may
//   run it from here (the count switched off at full speed), null when
//   the last stretch decides. phase: the boot steps to the entry (a slower
//   speed), and on from it at full speed too. real: it ran on real time.
//   past: it went on past its stop. old: what an older record does not say.
//   replay: it follows a recorded run.
const wayNew = () => ({ boot: "", hist: [], turns: [], counted: false, pick: null, phase: false, real: false, past: false, old: "",
	replay: false });

const active = (st, list) => (st.behind() ? list.filter((e) => e.at < st.steps) : list);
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
	const hist = active(st, st.way.hist);
	if (atStop(st, hist, at))
		return { kind: "stop", free: true };
	return lastOf(hist.filter((e) => e.kind !== "bp")) || { kind: "", free: false };
}

// The untouched run ends at its stop: what is done there or after it (from
// count at) is no turn.
const wayPast = (st, at = st.steps) => st.way.past || (!!st.prompt && st.prompt.steps <= at) || (!!st.end && st.end.steps <= at) ||
	active(st, st.way.hist).some((e) => e.kind === "stop");

// The JIT ran some of this run past the fast-forward (not seen by the stepper).
const wayJitRan = (st) => active(st, st.way.hist).some((e) => e.kind === "jit" || e.kind === "bp" || e.kind === "real");

// Nothing has decided the way yet: before the first instruction and on the
// fast-forward the controls do, when the machine gets to the entry.
const undecided = (last) => last.kind === "" || last.kind === "ff";

// Whether the JIT runs this run on at full speed with the count off. A run
// only stepped so far is stepped on (A3h, A3i), except where free says so.
function wayFree(st, last = wayLast(st)) {
	return st.way.pick !== null ? st.way.pick : undecided(last) ? !entryPhase && !st.way.phase : last.free;
}

// What full speed does here: "step" or "jit". endAhead: the JIT cannot see
// the stages up to an end this run has recorded or lost (A3b).
const wayFull = (st) => (counting || entryPhase || st.endAhead() || !wayFree(st) ? "step" : "jit");
// What Continue does with the controls as they are.
const wayNext = (st) => (MSET.speed !== "full" ? "step" : wayFull(st));

const clockPicked = () => {
	const mips = api.machine.clockMips();
	return mips ? !(CLOCK.virtual && CLOCK.mips === mips) : CLOCK.virtual;
};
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
		return k === "" && st.within === "ffto" && wayNext(st) === "jit" ? { why: "bp" } : null;
	if (k === "")
		return kind === wayNext(st) ? null : { why: kind };
	if (k === "ff") {
		// Held there and not gone on with: its slices are not repeated.
		if (st.ffHeld)
			return kind === "step" && w.boot === "step" ? null : { why: "ff" };
		return kind === w.boot ? null : { why: kind, entry: at === st.sinceEntry };
	}
	if (k === "real")
		return null;
	if (k !== kind)
		return { why: kind };
	// After a Run to with breakpoints the JIT starts anew: that turn's doing.
	return kind === "jit" && !clean && lastOf(active(st, w.hist)).kind !== "bp" ? { why: "reset" } : null;
}

function wayTurn(st, turn, at = st.steps) {
	if (!wayPast(st, at))
		st.way.turns.push({ at, ...turn });
}

// The machine ran from count from to here: how ("step": the stepper, "jit":
// a slice of the JIT); clean as in turnFor. Re-runs of the recorded run
// (stepped back) do not come here, nor does what is not this machine's.
function wayMoved(st, how, from, clean) {
	const w = st.way, R = api.step.REV;
	if (st !== stepper || R.rerun)
		return;
	// The JIT's loop steps a halted CPU and the last part before a stop.
	const jit = how === "jit" || R.inJit > 0 || (runState === "jit" && !st.within);
	const kind = /^ff/.test(st.within) && st.sinceEntry < 0 ? "ff" : /^ff/.test(st.within) ? "bp" : !jit ? "step" : st.within === "bp" ? "bp" : "jit";
	const last = wayLast(st, from), stop = last.kind === "stop";
	if (!w.hist.length) {
		w.boot = wayNext(st);
		w.phase = entryPhase;
	}
	const turn = w.replay ? null : turnFor(st, kind, clean || (how === "step" && jit), last, from);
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
	w.counted = counting;
	w.pick = null;
}

// The count is switched off (or given up): at full speed the JIT goes on
// from here, where the count stepped it since the machine last moved.
function wayCountOff(st) {
	st.way.pick = st.way.counted && MSET.speed === "full" && !entryPhase && !undecided(wayLast(st)) ? true : null;
}

// The count can go on (or start at the entry): the stepper saw this run.
const wayCountable = (st) => !st.way.replay && !st.end && wayLast(st).kind !== "stop" && !wayJitRan(st);

// A snapshot is saved here: the turn it is, or null. The JIT's hidden state
// is reset by it, which matters only in the middle of what the JIT runs.
const waySave = (st) => (st.jitMid && !wayPast(st) ? { at: st.steps, why: "save" } : null);

// ---- records ------------------------------------------------------------------

// What a record keeps of it (turn: the Save's own, waySave()).
function wayRecord(st, turn = null) {
	const w = st.way, hist = active(st, w.hist).map((e) => ({ ...e })), last = wayLast(st);
	if (last.kind === "stop")
		hist.push({ at: st.steps, ...last });
	return { boot: w.boot, hist, turns: [...active(st, w.turns).map((t) => ({ ...t })), ...(turn ? [turn] : [])],
		counting, counted: w.counted, pick: w.pick, phase: w.phase, real: w.real, past: wayPast(st), old: w.old, entryPhase, kJit: api.step.REV.kJit };
}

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
	const w = isWay(way) ? { ...wayNew(), ...way, hist: way.hist.map((e) => ({ ...e })), turns: way.turns.map((t) => ({ ...t })), replay: false } :
		wayOld(run, stop, steps, stopAt, entryAt(st));
	if (isWay(way) && typeof way.entryPhase === "boolean" && st.sinceEntry < 0)
		setEntryPhase(way.entryPhase);
	if (!isWay(way))
		w.counted = counting;
	// ?revjitk= puts the JIT's checkpoints (and their resets) elsewhere.
	if (isWay(way) && w.hist.some((e) => e.kind === "jit") && (way.kJit || 0) !== api.step.REV.kJit)
		w.turns.push({ at: steps, why: "old", text: "the JIT's checkpoints are kept at other counts here (?revjitk=)" });
	delete w.counting;
	delete w.kJit;
	delete w.entryPhase;
	if (real)
		Object.assign(w, { real: true, old: "" });
	st.way = w;
	st.ffHeld = false;
}

const entryAt = (st) => (st.entryKnown ? st.sinceEntry : -1);

// Where the machine stopped by itself (the prompt or the end), or Infinity.
const stopCount = (st) => Math.min(st.prompt ? st.prompt.steps : Infinity, st.end ? st.end.steps : Infinity);

// A replay ended other than as recorded (stopped, or it differed): the turns
// of its run up to here, then its own.
function wayReplayLeft(st, run, why) {
	const w = st.way, was = isWay(run.way) ? run.way : wayOld(run, null, run.end.at, stopCount(st), entryAt(st));
	Object.assign(w, { replay: false, old: was.old, turns: was.turns.filter((t) => t.at <= st.steps).map((t) => ({ ...t })) });
	if (why)
		w.turns.push({ at: st.steps, why: "old", text: why });
}

// The run goes another way after stepping back (revBranch): what is ahead is dropped.
function wayBranch(st) {
	const w = st.way;
	w.hist = w.hist.filter((e) => e.at < st.steps);
	w.turns = w.turns.filter((t) => t.at < st.steps);
}

// ---- what the page says -----------------------------------------------------------

const TURN_TEXT = {
	step: (t) => (t.entry ? "stepped from the kernel entry, " + num(t.at) + " (as after a boot at a slower speed or with the count on)" :
		"stepped from " + num(t.at)),
	jit: (t) => (t.entry ? "run by the JIT from the kernel entry, " + num(t.at) + " (as after a boot at full speed with the count off)" :
		"run by the JIT from " + num(t.at)),
	bp: (t) => "a Run to with the JIT and breakpoints from " + num(t.at),
	clock: (t) => "the clock set to " + t.text + " at " + num(t.at),
	save: (t) => "a snapshot saved at " + num(t.at) + " (it resets the JIT's state)",
	reset: (t) => "the JIT's state reset at " + num(t.at) + " (a checkpoint was restored)",
	ff: (t) => "the fast-forward to the kernel entry left at " + num(t.at),
	old: (t) => t.text + " (at " + num(t.at) + ")",
};
const TURNS_SHOWN = 4; // of more, the first three and the last
const TIMER_TEXT = " (Stepping and the JIT deliver the timer's interrupts at other instructions.)";

// What Continue would make of this run, or null: { why, text, entry }
// (entry: at the kernel entry, the fast-forward runs or waits to go on).
// Nothing before the first instruction: there the controls are the boot's.
// Stepped back where the JIT ran, Continue goes forward on the recorded run
// first, so the last stretch of all counts.
function wayPending(st) {
	const w = st.way, again = api.step.revNeedsJit(st, Infinity);
	const last = again ? lastOf(w.hist.filter((e) => e.kind !== "bp")) : wayLast(st), next = wayNext(st);
	if (w.replay || runState !== "paused" || !last || !last.kind || (st.end && st.dead()))
		return null;
	const entry = last.kind === "ff" && (ffActive || ffWaits(st));
	if (clockPicked() && !wayPast(st))
		return { why: "clock", entry, text: "the clock changes to " + clockName(MSET.clock) };
	const t = entry ? (next === w.boot ? null : { why: next }) : turnFor(st, next, again || st.jitMid || next !== "jit", last);
	return t && { why: t.why, entry, text: t.why === "step" ? "it is stepped" : t.why === "jit" ? "the JIT runs it" :
		t.why === "ff" ? "the fast-forward to the kernel entry is left" : "the JIT's state was reset by restoring a checkpoint" };
}

const pendingText = (p) => (p.entry ? "From the kernel entry on this is another run than the untouched one: " :
	"Continue makes this another run than the untouched one: ") + p.text + "." +
	(p.why === "step" || p.why === "jit" ? TIMER_TEXT : "") + " ";

// Whether this is the untouched run, as far as this page knows.
const wayClean = (st) => !st.way.turns.length && !st.way.old && !st.way.real && !wayPast(st);

// The sentences about the run's way for the count line.
function wayNote(st) {
	const w = st.way;
	if (w.replay)
		return "";
	const turns = active(st, w.turns), last = wayLast(st);
	let text = "";
	if (turns.length) {
		const all = turns.map((t) => (TURN_TEXT[t.why] || TURN_TEXT.old)(t)), more = all.length - TURNS_SHOWN;
		const shown = more > 0 ? [...all.slice(0, TURNS_SHOWN - 1), "(" + more + " more)", all[all.length - 1]] : all;
		text = "This is another run than the untouched one from instruction " + num(turns[0].at) + " on: " + shown.join(", ") + "." +
			(turns.some((t) => t.why === "step" || t.why === "jit" || t.why === "bp") ? TIMER_TEXT : "") + " ";
	} else if (w.old) {
		text = w.old;
	} else {
		const p = wayPending(st);
		if (p)
			text = pendingText(p);
	}
	// What full speed does with a run stepped so far (A3i); not at the end
	// of a run the count stepped there.
	if (MSET.speed === "full" && !counting && !(st.end && w.counted) && last.kind === "step" && !entryPhase && runState !== "jit" && wayFull(st) === "step")
		text += "Full speed steps this run on, as it was stepped so far" + (!text && !w.real && !w.past ? ", so it stays the same run" : "") +
			"; a boot at full speed with the count off runs the JIT. ";
	if (MSET.count && !counting && !st.end && last.kind !== "stop" && wayJitRan(st))
		text += "The count steps every instruction and the JIT ran some of this run: the count starts with the next boot. ";
	return text;
}

// The speed menu's entry for full speed: what it does here.
function wayFullText() {
	if (!stepper)
		return "full";
	const w = stepper.way;
	return "full (" + ((w.replay ? wayLast(stepper).kind !== "jit" : wayFull(stepper) === "step") ? "stepped" : "JIT") + ")";
}

// The page API's entries of this module (page.js).
provide({ wayMoved });

export { wayNew, wayJitRan, wayFree, wayNext, clockPicked, wayTurn, wayReal, wayCountOff, wayCountable,
	waySave, wayRecord, wayRestore, stopCount, wayReplayLeft, wayBranch, wayPending, wayClean, wayNote, wayFullText };
