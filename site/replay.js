"use strict";
// Record and replay guest input (J4). Uses the page's state and API (page.js: stepper,
// emulator, image, runState, resume, pause, ...).
//
// On the virtual clock a run repeats exactly (J1, J2, J3) until someone
// types: v86's keyboard adapter sends each scancode to the PS/2 controller
// (bus "keyboard-code" -> ps2.kbd_send_code) at the moment of the DOM event,
// a moment of wall time. Here the scancodes typed on the virtual clock are
// held and go in only at a boundary: before the next JIT slice (jitLoop),
// before the next stepper slice (driverTick, Step, the exact stops) or when
// the machine is resumed. Each batch is logged with the stepper's count and
// the virtual clock: a halted CPU lets time pass without instructions, so
// the count alone does not name the moment. The log also notes where the
// machine went from the JIT to stepping and back (Step at a pause, a speed
// picked): the two are different timelines (D1). And where v86's hidden JIT
// state was reset (v86ResetHidden: a snapshot saved or restored, stepping
// back): the JIT's slices depend on it, so a replay resets it at the same
// count (R4).
//
// A run: the boot settings (kernel, RAM, command line, clock, speed, count,
// J2's RTC start and seed), that log, and where it ended (count, clock, v86's
// counter, EIP, a hash of guest RAM and of the VGA text). It is downloadable
// (.mkbrun.json), kept in a snapshot's meta and in a position bookmark.
// Replay boots the same kernel with those settings, puts each logged input
// in at the same count and time (stepping stops right there; JIT slices end
// there anyway, as they did when it was recorded), goes on past the stops
// the run went on past (the initramfs prompt), stops at the run's end and
// compares. Keys typed during a replay are ignored.
//
// What a replay cannot follow is marked in the run (taint), from where it
// happened: a Run to with the JIT's breakpoints, real time. With the
// real-time clock nothing is recorded. A change from one virtual clock to
// another is in the log (A3k: { at, t, clock }), and a replay makes it.

import { CLOCK, GUEST } from "./clock.js";
import { VERSION, statusInView } from "./util.js";
import { controller } from "./ui.jsx";
import { emulator, stepper, runState, image, booted, emuRam, prefSpeed, startPaused, kernels, setPrefSpeed,
	setStartPaused, setCounting, noDebugger, api, provide } from "./page.js";
import { cmdlineLend } from "./symimport.js";
import { ffEnabled, ffOnTheWay, setFfNext, ffLost } from "./fastforward.js";
import { v86ResetHidden } from "./cpustate.js";
import { rsBefore, rsHold, rsRefused } from "./replayset.js";
import { urlGet, urlSetMany, urlSaved, urlRestore } from "./urlparams.js";
import { wayRecord, wayReplayed, wayReplayLeft, wayCountable, wayClock, wayPlanned, wayStopped, isWay, wayBox } from "./way.js";
import { keyIsBytes, rdListed, rdMachine, rdWant, rdBootOf, rdSwitchBoot, rdOfRun, rdRunNo, rdRunRamSay } from "./filekey.js";
import { recDiff, recSay, rdFamily } from "./recdiff.js";
import { imageLabel } from "./buildmap.js";
import { MSET, CLOCKS, SPEEDS, setSettings, addRam, setGuestKeys } from "./machtab.js";

const RUN_FORMAT = "mkb-run";
// 2: the gen-v86.sh build of v86 (R4) and its resets in the log. Its JIT
// ends slices elsewhere than npm's build did, so a run of version 1 does
// not replay.
const RUN_VERSION = 2;

const INPUT = {
	log: [],       // { at, t, keys: [scancodes] }, { at, t, mode: "jit" | "stepped" }, { at, t, reset: true, planned }, { at, t, clock } and { at, t, patch }
	pending: [],   // scancodes typed, held for the next boundary
	mode: null,    // the last mode in the log
	taint: null,   // { at, t, why }: from here on a replay from boot is not this run
	settings: null,  // the boot settings of this run
	send: null,      // the PS/2 controller's own kbd_send_code
	replay: null,    // { run, i, mode, late: [], ignored, done, ok, why }
	next: null,      // a run to replay on the next boot, if that is nextOf.kernel's (replayLost)
	redo: [],        // R2: entries after the count stepped back to, going in again at their counts
};

// ---- the boundary -------------------------------------------------------------

const replayActive = () => !!INPUT.replay && !INPUT.replay.done;
// How the replayed run goes on from here ("step" or "jit": as it does now,
// before its first stretch past the fast-forward as it will), or "".
function replayKind() {
	const rp = INPUT.replay, next = rp && rp.run.log.slice(rp.i).find((e) => e.mode);
	const mode = replayActive() ? rp.mode || (next && next.mode) : "";
	return mode === "jit" ? "jit" : mode ? "step" : "";
}

// The moment (count, clock) of entry e has come. A3zc: on a CPU halted for
// good no later moment comes, so one at its count is due now (a hot patch
// made at a run's stop: its replay finished without it and differed in RAM).
function inputDue(e, st) {
	return st.steps > e.at || (st.steps === e.at && (CLOCK.now() >= e.t || !st.halted() || st.dead()));
}

// R2: after stepping back (reverse.js), the log's entries ahead of the
// machine go in again as it steps forward, at their counts and times.
function inputRedo(st) {
	const redo = INPUT.redo;
	if (!INPUT.send || !redo.length)
		return;
	let n = 0;
	while (n < redo.length && inputDue(redo[n], st))
		n++;
	if (n)
		inputRedoFirst(n);
}

// The first n entries of INPUT.redo go in and back into the log.
function inputRedoFirst(n) {
	const done = INPUT.redo.splice(0, n);
	for (const e of done) {
		if (e.keys)
			for (const c of e.keys)
				INPUT.send(c);
		if (e.reset)
			v86ResetHidden(emulator, "save");
		if (e.patch)
			inputPatchWrite(e.patch);
		INPUT.log.push(e);
	}
	renderRunInfo();
	if (done.some((e) => e.patch))
		api.source.hpSync();
}

// R2: back to the checkpoint whose log had n entries: the rest wait in
// INPUT.redo.
function inputRewind(n) {
	INPUT.redo = INPUT.log.splice(n).concat(INPUT.redo);
	INPUT.pending = [];
	const modes = INPUT.log.filter((e) => e.mode);
	INPUT.mode = modes.length ? modes[modes.length - 1].mode : null;
	renderRunInfo();
	api.source.hpSync();
}

// A hot patch (hotpatch.jsx, plan E7) in the log: its bytes written into
// guest memory as the page's writes (the JIT's code of those pages is
// dropped), at its count, when it is made, replayed or redone.
function inputPatchWrite(p) {
	for (const [pa, hex] of p.writes)
		emulator.write_memory(Uint8Array.from(hex.match(/../g), (x) => parseInt(x, 16)), pa);
}

// The machine stopped at the count of a logged patch (stepped back and
// forward again): the patch was made at this very count before the next
// instruction, so it is in RAM and in the log here, and a snapshot taken
// here keeps it (A3b). The entries before it go in with it.
function inputPatchHere(st) {
	const redo = INPUT.redo;
	let last = -1;
	for (let i = 0; i < redo.length && redo[i].at <= st.steps; i++)
		if (redo[i].patch)
			last = i;
	if (last >= 0)
		inputRedoFirst(last + 1);
}

// A patch made now: written and logged at this count. Made after stepping
// back, it starts another timeline: the checkpoints ahead hold RAM without
// it, and restoring one on Continue lost the patch while the log kept it (A3b).
function inputPatch(st, patch) {
	if (st.behind() || INPUT.redo.length)
		api.step.revBranch(st, "a patch was made at instruction " + st.steps.toLocaleString("en") + " after stepping back");
	inputPatchWrite(patch);
	// Also on the real-time clock: the patches the machine has are the log's.
	INPUT.log.push({ at: st.steps, t: CLOCK.now(), patch });
	renderRunInfo();
	api.show.updateDebugUi(); // the count line says it at once
}

// The machine is between two slices: put the inputs that are due in. Returns
// "end" (a replay reached its end), "mode" (a replayed mode change from the
// machine's current one) or null.
function inputFlush(st) {
	if (!st || st !== stepper || !INPUT.send)
		return null;
	const rp = INPUT.replay;
	if (rp && !rp.done) {
		const log = rp.run.log;
		let mode = null, patched = false;
		while (rp.i < log.length && inputDue(log[rp.i], st)) {
			const e = log[rp.i++];
			const t = CLOCK.now();
			if (st.steps !== e.at || t !== e.t)
				rp.late.push({ at: e.at, t: e.t, nowAt: st.steps, nowT: t });
			if (e.keys)
				for (const c of e.keys)
					INPUT.send(c);
			if (e.reset)
				v86ResetHidden(emulator, "save");
			if (e.reset)
				st.jitPlanned = wayPlanned(rp.run, e);
			if (e.clock) {
				wayClock(st, Number(e.clock));
				api.step.revReset("the clock was changed at instruction " + st.steps.toLocaleString("en"));
				setSettings({ clock: e.clock });
			}
			if (e.patch) {
				inputPatchWrite(e.patch);
				patched = true;
			}
			if (e.mode) {
				rp.mode = INPUT.mode = e.mode;
				mode = e.mode;
			}
			INPUT.log.push({ ...e });
		}
		renderRunInfo();
		if (patched)
			api.source.hpSync();
		if (rp.run.end && inputDue(rp.run.end, st) && rp.i >= log.length)
			return "end";
		const now = runState === "stepped" ? "stepped" : runState === "jit" ? "jit" : null;
		return mode && now && mode !== now ? "mode" : null;
	}
	if (INPUT.redo.length)
		inputRedo(st);
	if (INPUT.pending.length && CLOCK.virtual) {
		// Typed after stepping back: the run goes another way from here.
		if (st.behind() || INPUT.redo.length)
			api.step.revBranch(st, "keys were typed at instruction " + st.steps.toLocaleString("en") + " after stepping back");
		const keys = INPUT.pending.splice(0);
		for (const c of keys)
			INPUT.send(c);
		INPUT.log.push({ at: st.steps, t: CLOCK.now(), keys });
		renderRunInfo();
	}
	return null;
}

// Instructions the stepper may run before the next replayed input or the
// replay's end (at least 1: a halted CPU waits for the clock there).
function inputRoom(st) {
	const rp = INPUT.replay;
	let at = INPUT.redo.length ? INPUT.redo[0].at : Infinity;
	if (rp && !rp.done) {
		at = Math.min(at, rp.i < rp.run.log.length ? rp.run.log[rp.i].at : Infinity);
		if (rp.run.end)
			at = Math.min(at, rp.run.end.at);
	}
	return at === Infinity ? Infinity : Math.max(1, at - st.steps);
}

// The machine goes on in mode ("jit" or "stepped") from here.
function inputMark(st, mode) {
	if (!st || replayActive())
		return;
	if (mode !== INPUT.mode && CLOCK.virtual) {
		INPUT.log.push({ at: st.steps, t: CLOCK.now(), mode });
		INPUT.mode = mode;
	}
}

// The clock is now mips (0: real time), changed from here on, or undo: the
// last change, which the machine has not moved with, was taken back.
function inputClock(st, mips, undo) {
	if (replayActive())
		replayStop("stopped: the clock was changed");
	if (undo) {
		const i = INPUT.log.findLastIndex((e) => e.clock && e.at === st.steps);
		if (i >= 0)
			INPUT.log.splice(i, 1);
	}
	if (!mips)
		inputTaint(st, "the clock was changed to real time");
	else if (!undo || undo.was.mips !== mips)
		INPUT.log.push({ at: st.steps, t: CLOCK.now(), clock: String(mips) });
	renderRunInfo();
}

// What was put into this run ({ at, why: "patch" | "keys" }), what waits
// ahead of it while it is stepped back, and whether typed keys wait.
const asTurns = (log) => log.filter((e) => e.patch || e.keys).map((e) => ({ at: e.at, why: e.patch ? "patch" : "keys" }));
const runInputs = (st) => asTurns(INPUT.log.filter((e) => e.at <= st.steps));
const inputsAhead = () => asTurns(INPUT.redo);
const inputsWaiting = () => INPUT.pending.length > 0 && CLOCK.virtual && !replayActive();

// From here on a replay from boot would not be this run. A replay running
// stops following its run.
function inputTaint(st, why) {
	if (replayActive()) {
		replayStop("stopped: " + why);
		return;
	}
	if (!INPUT.taint && st)
		INPUT.taint = { at: st.steps, t: CLOCK.now(), why };
	renderRunInfo();
}

// v86's hidden state was reset here (v86ResetHidden, a snapshot saved):
// part of the run. A replay running stops following its run, which had no
// reset here. planned: one of the JIT's own checkpoints in the middle of
// what it runs, which the untouched run has too.
function inputReset(st, why, planned = false) {
	if (!st || st !== stepper)
		return;
	if (replayActive())
		replayStop("stopped: " + why);
	if (CLOCK.virtual) {
		const last = INPUT.log[INPUT.log.length - 1];
		if (!(last && last.reset && last.at === st.steps))
			INPUT.log.push({ at: st.steps, t: CLOCK.now(), reset: true, ...(planned ? { planned: true } : {}) });
	}
	renderRunInfo();
}

// A snapshot was restored (snapshots.js): its run goes on from here, with
// the reset of v86's hidden state the restore did (as the save did: the JIT
// then runs on as it did from the save, R4).
function inputRestore(meta) {
	if (replayActive())
		replayStop("stopped by a snapshot restore");
	const run = meta && meta.run;
	INPUT.pending = [];
	INPUT.redo = [];
	if (run && Array.isArray(run.log) && !runCheck(run)) {
		INPUT.log = run.log.map((e) => ({ ...e }));
		INPUT.taint = run.taint || null;
		const s = {};
		for (const k of Object.keys(INPUT.settings || runSettings()))
			s[k] = run[k];
		INPUT.settings = s;
		const modes = INPUT.log.filter((e) => e.mode);
		INPUT.mode = modes.length ? modes[modes.length - 1].mode : null;
	} else if (stepper) {
		// A3k: this machine's log was another run's. Of the snapshot's (on real
		// time, or of a page before J4) the patches are known, if kept.
		INPUT.log = ((meta && meta.stop && meta.stop.patches) || []).map((e) => ({ ...e }));
		INPUT.mode = null;
		INPUT.taint = { at: stepper.steps, t: CLOCK.now(), why: "a snapshot without an input log was restored" };
	}
	if (stepper && CLOCK.virtual)
		INPUT.log.push({ at: stepper.steps, t: CLOCK.now(), reset: true });
	renderRunInfo();
	api.source.hpSync(); // the patches in the restored memory are its log's
}

// ---- a machine powered on -----------------------------------------------------

// The settings the machine boots with (boot(), before its first instruction).
function runSettings() {
	return {
		kernel: booted.image.name, initrd: booted.initrd ? booted.initrd.name : null, ram: emuRam, cmdline: booted.cmdline,
		clock: api.machine.clockMips() ? String(api.machine.clockMips()) : "real", speed: prefSpeed, count: MSET.count, paused: startPaused,
		fastforward: ffEnabled(), rtc: new Date(GUEST.rtcStart).toISOString(), seed: GUEST.seed,
		panicbudget: urlGet("panicbudget") || null,
	};
}

// emulator-loaded: hold the keyboard's scancodes, start a new log (or the
// replay asked for).
function inputBoot(em) {
	const ps2 = em.v86.cpu.devices.ps2;
	const send = ps2.kbd_send_code;
	INPUT.send = (c) => send.call(ps2, c);
	ps2.kbd_send_code = function (c) {
		if (!CLOCK.virtual || !stepper || em !== emulator)
			return send.call(this, c);
		if (replayActive()) {
			INPUT.replay.ignored++;
			renderRunInfo();
			return;
		}
		INPUT.pending.push(c & 0xff);
		if (runState === "paused")
			api.show.updateDebugUi(); // the overlay says they wait for Continue
	};
	INPUT.log = [];
	INPUT.pending = [];
	INPUT.redo = [];
	INPUT.mode = null;
	INPUT.taint = null;
	INPUT.settings = runSettings();
	INPUT.replay = null;
	if (INPUT.next) {
		INPUT.replay = { run: INPUT.next, i: 0, mode: null, late: [], ignored: 0, done: false };
		INPUT.next = null;
		if (stepper)
			runStatus("Replaying " + runLabel(INPUT.replay.run) + "...", "running");
		else
			replayOff();
	}
	renderRunInfo();
	api.source.hpSync();
}

// ---- the run ------------------------------------------------------------------

// Two 32-bit lanes over guest RAM (one pass, ~35 ms for 64 MiB).
function runRamHash(cpu) {
	const m = cpu.mem8;
	let a = 0x811c9dc5, b = 0x9747b28c;
	if (m.byteOffset % 4 === 0) {
		const w = new Int32Array(m.buffer, m.byteOffset, m.length >> 2);
		for (let i = 0; i < w.length; i++) {
			const x = w[i];
			a = Math.imul(a ^ x, 0x01000193);
			b = Math.imul(b ^ x, 0x5bd1e995) ^ (b >>> 13);
		}
	} else {
		for (let i = 0; i < m.length; i++) {
			a = Math.imul(a ^ m[i], 0x01000193);
			b = Math.imul(b ^ m[i], 0x5bd1e995) ^ (b >>> 13);
		}
	}
	return (a >>> 0).toString(16).padStart(8, "0") + (b >>> 0).toString(16).padStart(8, "0");
}

// The VGA text window as the guest wrote it (stepper.text) and the start
// address it shows from.
function runScreenHash(st) {
	let h = 0x811c9dc5;
	for (const x of st.text)
		h = Math.imul(h ^ x, 0x01000193);
	const vga = st.cpu.devices.vga;
	h = Math.imul(h ^ (vga && typeof vga.start_address === "number" ? vga.start_address : 0), 0x01000193);
	return (h >>> 0).toString(16).padStart(8, "0");
}

// Where the machine is: what a replay must end at.
function runEnd(st) {
	const c = st.cpu;
	return { at: st.steps, t: CLOCK.now(), icount: c.instruction_counter[0] >>> 0, eip: c.instruction_pointer[0] >>> 0,
		ram: runRamHash(c), screen: runScreenHash(st) };
}

// At its stop the run is compared with the untouched one's (way.js): what
// decides that one besides its way, and the machine's state. Typed keys and
// patches belong to neither.
const STOP_KEYS = ["kernel", "initrd", "ram", "cmdline", "clock", "rtc", "seed", "panicbudget"];
function runStopped(st) {
	const s = INPUT.settings, key = api.machine.snapKernelKey();
	// (A name and a size do not say which boot it is, A3l.)
	if (!s || !key || !keyIsBytes(key) || s.clock === "real")
		return;
	wayStopped(st, [key, ...STOP_KEYS.map((k) => s[k])], () => {
		const { at, t, eip, ram, screen } = runEnd(st), r = st.regs();
		return JSON.stringify([at, t, eip, ram, screen, r]);
	});
}

// This run up to now, or null (no machine, or real time).
function runNow() {
	if (!stepper || !emulator || !INPUT.settings || INPUT.settings.clock === "real")
		return null;
	return {
		format: RUN_FORMAT, version: RUN_VERSION, build: VERSION || "", ...INPUT.settings,
		kernelKey: api.machine.snapKernelKey(),
		// A kernel rebuilt in the page (E8): which build of it.
		...(booted.image.build ? { kernelBuild: imageLabel(booted.image) } : {}),
		// A3f: it ends on the fast-forward to the kernel entry, which no
		// replay can stop inside (runCheck refuses it).
		...(ffOnTheWay(stepper) ? { preEntry: true } : {}),
		log: INPUT.log.map((e) => ({ ...e })), taint: INPUT.taint, end: runEnd(stepper),
		// A3j: what decides where it goes on, which the log alone does not
		// say (way.js).
		way: wayRecord(stepper),
	};
}

// A3f: why a run that ends on the fast-forward to the kernel entry cannot
// be replayed (entry: where that boot entered, when known).
const runPreEntryWhy = (at, entry) => "the run ends at instruction " + at.toLocaleString("en") +
	", on the fast-forward to the kernel entry" + (entry ? " (at " + entry.toLocaleString("en") + ")" : "") +
	". The JIT runs that part in slices, so a replay cannot stop at the same instruction. Record a run that goes past the kernel entry";

const runKeys = (run) => run.log.filter((e) => e.keys).reduce((n, e) => n + e.keys.length, 0);
const runLabel = (run) => run.kernel + " to instruction " + run.end.at.toLocaleString("en");

// A run read from a file or storage, or the reason it cannot be replayed.
function runCheck(run) {
	if (!run || typeof run !== "object" || run.format !== RUN_FORMAT)
		return "not a run of this page (no \"format\": \"" + RUN_FORMAT + "\")";
	if (run.version !== RUN_VERSION)
		return "run format version " + run.version + ", this page reads " + RUN_VERSION;
	if (!Array.isArray(run.log) || !run.end || typeof run.end.at !== "number" || !run.kernel)
		return "the run has no log or no end";
	if (run.clock === "real")
		return "the run was on the real-time clock: its inputs were not recorded";
	if (run.preEntry === true)
		return runPreEntryWhy(run.end.at, 0);
	for (let i = 0; i < run.log.length; i++) {
		const e = run.log[i], p = run.log[i - 1];
		if (typeof e.at !== "number" || typeof e.t !== "number" || !(Array.isArray(e.keys) || e.mode === "jit" || e.mode === "stepped" || e.reset === true ||
			(e.patch && Array.isArray(e.patch.writes)) || CLOCKS.some(([v]) => v === e.clock && v !== "real")) ||
			(p && (e.at < p.at || (e.at === p.at && e.t < p.t))))
			return "the log's entry " + (i + 1) + " is not readable or out of order";
	}
	return "";
}

// ---- replay ---------------------------------------------------------------------

// A3l: without the debugger v86's own loop runs the machine, and the status
// said "Replaying..." until the next boot.
const replayOffWhy = () => noDebugger().replace(/^T/, "t") + ", and it is what puts the recorded inputs in at their instructions";
function replayOff() {
	INPUT.replay = null;
	runStatus("Cannot replay: " + replayOffWhy() + ".", "error");
}

// The files that differ between run and the machine its replay boots
// (recdiff.js: kernel, build, initrd).
const replayFiles = (rec, m) => recDiff(rec, m).filter((p) => p === "kernel" || p === "build" || p === "initrd");
const replayKernelDiffers = (rec, m) => replayFiles(rec, m).some((p) => p === "kernel" || p === "build");

// The machine's kernel is run's: the replay boots it again (with the machine's initrd, which replayWhy checks, or the
// kernel's own or none as the run was made). A3o: also one of the same bytes under another name (that build's bzImage
// loaded from disk, as its reason says to), and the image of the run's name (A3s: the name says which image the replay
// boots again, not that its bytes are the run's; recdiff.js says that). A3x: not a bzImage from disk of the bytes of the
// run's listed kernel that cannot do the run's fast-forward (ffLost; seed 11011 replayed on it, differed): that kernel can.
const replayFfLost = (run) => ffLost(!(run.fastforward === false || replayNoFf(run))) && rdMachine().kKey === "sha256:" + (replayEntry(run) || {}).sha256;
const replaySame = (run) => !!image && !replayFfLost(run) && (image.name === run.kernel || !replayKernelDiffers(rdOfRun(run), rdMachine()));
// The listed kernel of run: of its name, or (A3q) of its bytes for a bzImage from disk (filekey.js rdRec).
const replayEntry = (run) => (rdOfRun(run).rebuilt ? null : rdListed(rdOfRun(run).entry));
// The kernel run's replay boots (A3p: it said "Boot mini.bin again" and booted minified-linux).
const replayBoots = (run) => (replaySame(run) ? image.name : (replayEntry(run) || { name: run.kernel }).name);
// A3p: a run whose boot had no fast-forward where one was on (a bzImage from disk has no symbols to name
// the entry) is replayed without one: on the listed kernel of its bytes the fast-forward put the run's
// first input (stepping from 0) in 1,407,471 instructions late on the minified Linux.
const replayNoFf = (run) => !run.paused && run.fastforward !== false && isWay(run.way) && run.way.hist.length > 0 && run.way.hist[0].kind !== "ff";

// Why run cannot be replayed here, or "". A3m: the bookmarks list says it
// where Replay was pressed (it was said only in the Snapshots tab). A3n:
// the files the replay would boot, compared as Restore and the bookmarks
// compare them (recdiff.js): one of another initrd of the same name, or of
// another build of the kernel running, replayed and differed at its end
// ("kernel, RAM", where only the initrd differed). A3v: a RAM size refused first.
function replayWhy(run) {
	const why = runCheck(run) || rdRunNo(run);
	if (why)
		return why;
	if (noDebugger())
		return replayOffWhy();
	const entry = replayEntry(run);
	const rec = rdOfRun(run);
	let boot = null;
	if (replaySame(run)) {
		boot = rdMachine("the replay's boot");
		if (entry && !replayKernelDiffers(rec, boot))
			boot = rdSwitchBoot(rec, entry, "the replay's boot").boot;
	} else if (rec.rebuilt) {
		// A kernel rebuilt here (E8): only the same edits make its bytes
		// again. A3o: said against the machine running (on another kernel it
		// said to rebuild that one).
		const m = rdMachine();
		return recSay(replayFiles(rec, m), rec, m, kernels.some((k) => k.name === rdFamily(run.kernel)));
	}
	else if (!entry)
		return "“" + run.kernel + "” is not one of the listed kernels; load that bzImage from disk (Machine tab) first" + rdRunRamSay(run);
	else
		boot = rdBootOf(entry, "the replay's boot", rec);
	if (!CLOCKS.some(([v]) => v === run.clock))
		return "this page has no clock of " + run.clock + " instructions per microsecond";
	return recSay(replayFiles(rec, boot), rec, boot, !!entry);
}

// Boot the run's kernel with its settings and replay it. What the status
// line says when it cannot, else "".
async function replayRun(run) {
	const why = replayWhy(run);
	if (why) {
		if (noDebugger())
			replayOff();
		else
			runStatus("Cannot replay: " + why + ".", "error");
		return RUN.status;
	}
	const entry = replayEntry(run), same = replaySame(run);
	// A3p: the kernel it boots (?kernel=mini.bin while minified-linux ran).
	const boots = same ? image.from || image.name : entry.name;
	const ff = !(run.fastforward === false || replayNoFf(run));
	// A3o: with the kernel's own initrd or none, as the run was made.
	const mem = String(run.ram), want = entry ? rdWant(rdOfRun(run), entry) : "keep";
	const next = { kernel: boots, url: null, unlend: () => {} };
	// The settings go into the URL (?rtc=, ?seed=, ?panicbudget= are read at boot) and the controls, for its
	// boot and a reload of it only (replayset.js; A3q: its fast-forward and command line). A3zb: once its
	// files are fetched, right before its boot: until then the menus and the URL are the running machine's
	// (they had the run's while the machine before it ran on, and a Go there was overtaken by the replay).
	const ready = () => {
		const was = rsBefore();
		next.url = urlSaved();
		urlSetMany({ kernel: boots, mem: run.ram, mips: run.clock, speed: run.speed, count: run.count ? "1" : "0", rtc: run.rtc, seed: run.seed,
			paused: run.paused ? "1" : null, panicbudget: run.panicbudget, cmdline: run.cmdline });
		setFfNext(ff);
		setSettings({ clock: run.clock, count: !!run.count, ...(same ? {} : { kernel: entry.name }) });
		setPrefSpeed(SPEEDS.some(([v]) => v === run.speed) ? run.speed : prefSpeed);
		setStartPaused(!!run.paused);
		addRam(mem);
		rsHold(was, ff);
		next.unlend = cmdlineLend(run.cmdline, boots);
	};
	Object.assign(INPUT, { next: run, nextOf: next });
	runStatus("Booting " + replayBoots(run) + " to replay it...", "running");
	try {
		if (same)
			await api.machine.bootWithInitrd(entry, want, mem, ready);
		else
			await api.machine.loadKernel(entry, mem, want, ready);
	} catch (e) { // (A3za: a file not fetched; the machine runs on, and its URL is back.)
		replayLost(null);
		throw e;
	}
	return "";
}

// A3za: the run to replay does not boot: its kernel was not fetched (kernel null), or another one boots instead (boot.js).
// What it set goes back (the next boot of any kernel replayed it, and a reload booted its kernel).
function replayLost(kernel) {
	// A3zd: a boot before the replay's files came is another control's (an initrd picked, Enter in the command line):
	// the replay's load stops (it booted hello over it once its files came, or replayed over a boot of the same kernel).
	if (kernel && INPUT.next && INPUT.nextOf.url === null)
		replayOvertaken(kernel + " was booted", "");
	if (!INPUT.next || INPUT.nextOf.kernel === kernel)
		return;
	const next = INPUT.nextOf;
	INPUT.next = null;
	if (next.url !== null) {
		rsRefused();
		next.unlend(kernel === null);
		if (kernel === null)
			urlRestore(next.url);
	}
	if (kernel)
		runStatus("The replay did not start: " + kernel + " was booted instead.", "error");
}

// A3zb: a Go or a link in this tab is later than a Replay whose kernel is
// still fetched (what: what was done): the Replay does not start, its load
// stops, and the run's status says so (the replay booted after the Go had
// landed, under its note "At ..."). Once its files are there it boots.
// A3zd: also a control that boots a machine (where: "" for those): a
// snapshot's Switch booted hello, and the replay ran over that boot.
function replayOvertaken(what, where = " on the machine that runs") {
	if (!INPUT.next || INPUT.nextOf.url !== null)
		return;
	const run = INPUT.next;
	INPUT.next = null;
	api.machine.loadCancel();
	runStatus("The replay of " + runLabel(run) + " did not start: " + what + where + " while " + INPUT.nextOf.kernel + " was fetched.", "error");
}

// The replay went past its run's end: compare with what was recorded.
function replayFinish() {
	const rp = INPUT.replay, st = stepper;
	if (!rp || rp.done || !st)
		return;
	rp.done = true;
	// A3k: the run ended on the hlt its recording ended on: the machine has stopped.
	if (st.dead())
		st.markHalt();
	const want = rp.run.end, got = runEnd(st);
	const names = { at: "instruction count", t: "virtual clock", icount: "v86's counter", eip: "EIP", ram: "RAM", screen: "screen" };
	const diff = Object.keys(names).filter((k) => got[k] !== want[k]);
	// A3n: the files named as they differ (it said "kernel" for any of them).
	const files = replayFiles(rdOfRun(rp.run), rdMachine());
	diff.unshift(...(files.includes("kernel") || files.includes("build") ? ["kernel"] : []), ...(files.includes("initrd") ? ["initrd"] : []));
	rp.ok = diff.length === 0 && rp.late.length === 0;
	rp.why = rp.ok ? "" : diff.map((k) => names[k] || k).join(", ") + (rp.late.length ? (diff.length ? "; " : "") + rp.late.length + " input" +
		(rp.late.length === 1 ? " not at its recorded moment" : "s not at their recorded moments") : "");
	const n = runKeys(rp.run);
	const text = rp.ok ?
		"Replay matched: " + n + " scancode" + (n === 1 ? "" : "s") + " at the recorded counts, and at instruction " + got.at.toLocaleString("en") +
			" the same EIP, RAM and screen as recorded." :
		"Replay differs from the recording (" + rp.why + ") at instruction " + got.at.toLocaleString("en") + ".";
	runStatus(text + (rp.ignored ? " " + rp.ignored + " scancode" + (rp.ignored === 1 ? "" : "s") + " typed during the replay were ignored." : ""),
		rp.ok ? "match" : "differ");
	setCounting(false);
	// A3j: the run goes on as the recorded one does.
	if (rp.ok)
		wayReplayed(st, rp.run);
	else
		wayReplayLeft(st, rp.run);
	// Counted where it was, and the count box says so (the replay's boot
	// had set it as the run's boot was).
	if (rp.ok && isWay(rp.run.way)) {
		setCounting(rp.run.way.counting === true && wayCountable(st));
		setSettings({ count: wayBox(rp.run.way) });
	}
	api.step.pause(rp.ok ? "Replay finished: the same state as recorded." : "Replay finished: differs from the recording (" + rp.why + ").");
}

// A3f: the fast-forward of a replay's boot reached the kernel entry past
// the run's end (a run of an older page, which did not mark it; newer ones
// are refused before booting). The replay is refused here, at the entry.
// The machine stays as any boot with these settings is there: the count
// stays on and Continue goes on as that boot (a replay's finish turns the
// count off, which ran Debian to its prompt at 1,508,693,176 instead of
// 1,446,429,767).
function replayEndsBeforeEntry() {
	const rp = INPUT.replay, st = stepper;
	if (!rp || rp.done || !st || st.sinceEntry < 0 || rp.run.end.at >= st.sinceEntry)
		return false;
	rp.done = true;
	rp.ok = false;
	rp.why = "it ends before the kernel entry";
	const why = runPreEntryWhy(rp.run.end.at, st.sinceEntry);
	runStatus("Cannot replay " + runLabel(rp.run) + ": " + why + ". The machine is at the kernel entry of a new boot " +
		"with the run's settings; Continue runs that boot.", "error");
	api.step.pause("Replay refused: " + why + ". Continue runs this boot, not the recorded run.");
	return true;
}

// The replay stops following its run (a Step, Run to, Restore, a clock
// change meanwhile); the machine goes on as a new recording from here.
function replayStop(why) {
	const rp = INPUT.replay;
	if (!rp || rp.done)
		return;
	rp.done = true;
	rp.ok = false;
	rp.why = why;
	if (stepper)
		wayReplayLeft(stepper, rp.run);
	runStatus("Replay " + why + " at instruction " + (stepper ? stepper.steps.toLocaleString("en") : "?") + ".", "stopped");
	INPUT.taint = { at: stepper ? stepper.steps : 0, t: CLOCK.now(), why: "replay " + why };
}

// The machine stopped by itself (a prompt, an end): the run being replayed
// went on from here, so go on (Continue) unless its end is here.
function replayAfterStop() {
	if (!replayActive() || !stepper)
		return;
	const rp = INPUT.replay;
	// (A3zc: the inputs logged at the count it died at go in before the end is compared.)
	if (stepper.dead())
		inputFlush(stepper);
	if ((rp.run.end && inputDue(rp.run.end, stepper) && rp.i >= rp.run.log.length) || stepper.dead()) {
		replayFinish();
		return;
	}
	api.step.resume(true);
}

// ---- the page ----------------------------------------------------------------------

// The run box of the Snapshots tab (snapshotspanel.jsx draws it): the
// status of the last download or replay, what this run holds and whether
// Download and Replay can start. renderRunInfo() keeps it, at each change of
// the log (between two slices at most); the box draws only when it differs.
const RUN = controller({
	status: "",
	said: 0,          // status lines written (each anew, also the same text again)
	replay: "",       // the status's state: "running", "match", "differ", "stopped", "error" or ""
	text: "",
	nowable: false,
});

function runStatus(text, state) {
	RUN.status = text;
	RUN.replay = state || "";
	RUN.said++;
	renderRunInfo(true);
	statusInView("run_status");
}

// The run box (Snapshots tab) and the Machine tab's guest input line;
// changed: the status changed (the box draws then in any case).
function renderRunInfo(changed = false) {
	const rp = INPUT.replay;
	const keys = INPUT.log.filter((e) => e.keys).reduce((n, e) => n + e.keys.length, 0);
	const switches = Math.max(0, INPUT.log.filter((e) => e.mode).length - 1);
	let text;
	if (noDebugger())
		text = noDebugger() + ": v86's own loop runs the machine, and its run is not recorded. A replay needs the debugger too.";
	else if (!stepper || !INPUT.settings)
		text = "No machine running.";
	else if (INPUT.settings.clock === "real")
		text = "The machine runs on the real-time clock: typed keys go in when they are typed and are not recorded. Pick a virtual clock (Machine tab) and boot again to record a run.";
	else
		text = (rp && !rp.done ? "Replaying: " + rp.i + " of " + rp.run.log.length + " log entries in. " : "") +
			"This run: " + keys + " scancode" + (keys === 1 ? "" : "s") + " recorded at the instruction count where the guest got them" +
			(switches ? ", " + switches + " switch" + (switches === 1 ? "" : "es") + " between the JIT and stepping" : "") + "." +
			(INPUT.taint ? " A replay from boot follows it only to instruction " + INPUT.taint.at.toLocaleString("en") + ": " + INPUT.taint.why + "." : "");
	const nowable = runNowable();
	if (changed || text !== RUN.text || nowable !== RUN.nowable) {
		RUN.text = text;
		RUN.nowable = nowable;
		RUN.changed();
	}
	setGuestKeys(!stepper || !INPUT.settings ? "" : INPUT.settings.clock === "real" ? "" :
		rp && !rp.done ? " · keyboard: replaying" : " · keyboard: " + keys + " scancode" + (keys === 1 ? "" : "s") + " recorded");
}

// Download and Replay wait for a replay running to end.
const runNowable = () => !!stepper && !!emulator && !!INPUT.settings && INPUT.settings.clock !== "real" && !replayActive();

const initReplay = () => renderRunInfo();

provide({ runInputs, inputsAhead, inputsWaiting, replayActive, replayKind, replayOvertaken });

export { INPUT, replayActive, replayLost, replayOvertaken, inputRedo, inputRewind, inputFlush, inputRoom, inputMark, inputClock, runStopped,
	inputTaint, inputReset, inputRestore, inputBoot, inputPatch, inputPatchHere, runScreenHash, runNow, runEnd, runCheck, replayWhy, replayRun, replayBoots, replayFinish,
	replayEndsBeforeEntry, replayStop, replayAfterStop, runStatus, runLabel, initReplay, RUN };
