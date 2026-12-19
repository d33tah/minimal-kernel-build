"use strict";
// Whether two records of a run (replay.js runNow) are of the same run at
// the same point (plan A3za). A position's bookmark is tied to the snapshot
// of the same state, and the kernel, the RAM size and the instruction count
// do not say that it is: another command line, hot patch, typed keys,
// clock, ?rtc= or ?seed= gets to the same count, and Restore then gave that
// other run's machine.

import { CLOCK } from "./clock.js";
import { emulator, stepper } from "./page.js";
import { INPUT, runNow, runEnd } from "./replay.js";
import { wayRecord } from "./way.js";

// This run up to here, also on real time, where runNow() gives no record
// (no replay follows it); real: its clock goes on while it is paused.
function runHere() {
	const run = runNow() || (stepper && emulator && INPUT.settings ?
		{ ...INPUT.settings, log: INPUT.log.map((e) => ({ ...e })), taint: INPUT.taint, end: runEnd(stepper), way: wayRecord(stepper) } : null);
	return run && { ...run, real: !CLOCK.virtual };
}

// The settings that decide a run (the files are in the kernel's key), and
// what was put into it, as the texts name them.
const SETTINGS = { ram: "another RAM size", cmdline: "another command line", clock: "another clock", rtc: "another start date of its RTC (?rtc=)",
	seed: "another random seed (?seed=)", panicbudget: "another ?panicbudget=" };
const INPUTS = { keys: "other typed keys", patch: "other hot patches", clock: "another clock" };

// A run's entries of kind up to its end. The resets are none: a Save puts
// one into the run that goes on from it.
const inputsOf = (run, kind, t) => JSON.stringify(run.log.filter((e) => e[kind] && e.at <= run.end.at).map((e) => (t ? [e.at, e.t, e[kind]] : [e.at, e[kind]])));

// How it was run: the kinds of its stretches (way.js hist) and where they
// start, the stop itself and pauses left out.
function stretches(run) {
	const out = [];
	for (const e of run.way.hist)
		if (e.kind !== "stop" && e.at < run.end.at && !(out.length && out[out.length - 1][1] === e.kind))
			out.push([e.at, e.kind]);
	return JSON.stringify(out);
}

const isRun = (run) => !!run && typeof run === "object" && Array.isArray(run.log) && !!run.end && typeof run.end.at === "number";

// What makes b another run than a, as texts, [] where they are the same at
// the same point, or null where one of them is not known. whole: also how
// each was run and its clock's time (a bookmark being made); without it,
// what an older page's records are judged by.
function runDiffers(a, b, whole = true) {
	if (!isRun(a) || !isRun(b))
		return null;
	const t = whole && !a.real && !b.real, out = new Set();
	for (const [k, text] of Object.entries(SETTINGS))
		if (String(a[k]) !== String(b[k]))
			out.add(text);
	for (const [k, text] of Object.entries(INPUTS))
		if (inputsOf(a, k, t) !== inputsOf(b, k, t))
			out.add(text);
	if (["eip", "icount", "ram", "screen"].some((k) => a.end[k] !== b.end[k]) || (t && a.end.t !== b.end.t))
		out.add("another state of the machine");
	if (whole && (!!a.real !== !!b.real || JSON.stringify(a.taint || null) !== JSON.stringify(b.taint || null) ||
		(a.way && b.way && stretches(a) !== stretches(b))))
		out.add("run another way");
	return [...out];
}

export { runHere, runDiffers };
