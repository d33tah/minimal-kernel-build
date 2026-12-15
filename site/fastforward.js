"use strict";

// Fast-forward: run v86's JIT instead of stepping through the parts of the
// boot nobody watches (BIOS, setup, the bzImage's decompressor), up to the
// kernel's real link entry (startup_32 / _text in the symbols), then stop
// exactly there and continue as before.
//
// The JIT runs in slices of FF_SLICE instructions, measured with v86's
// instruction counter (wasm memory, offset 664; compiled code adds what it
// ran when it returns, the interpreter when it stops interpreting). Each
// slice starts with save_state(). After every main_loop() call (about
// 100,000 instructions) the page checks whether EIP is inside the target's
// code section; once it is, the slice's snapshot is
// restored and the stepper steps from there to the target exactly.
// Run to in the Debugger (fastRunTo) uses a software breakpoint instead
// (a HLT byte at the target, put back when hit), once the kernel's code is
// in memory.

import { CLOCK, realNow, GUEST } from "./clock.js";
import { V86_KERNEL_ADDR, PAGE } from "./util.js";
import { symbols, stepper, emulator, disasm, booted, image, api } from "./page.js";
import { STEP_CONST } from "./stepper.js";
import { MEV } from "./memevents.js";
import { urlGet } from "./urlparams.js";

const { TEXT_END, TEXT_PANIC, TEXT_PROMPT } = STEP_CONST;
const FF_SLICE = 20e6;
const FF_STEP_FIRST = 2e6;
let ffActive = false;    // a fast-forward or fast run-to is running
let ffAbort = false;     // Pause pressed during it
let ffInfo = null;       // last fast-forward: { target, name, steps, ms, slices, restores }
// Other modules set them through these (an imported binding is read-only).
const setFfActive = (on) => { ffActive = on; };
const setFfAbort = (on) => { ffAbort = on; };
const setFfInfo = (info) => { ffInfo = info; };
let ffBreaks = null;     // while a fast Run to runs: byte address -> [target, original byte] of its HLTs

// ?fastforward=0 turns it off. A replay sets it for its own boot only
// (ffNextBoot), and a machine keeps the setting it booted with (A3q: a
// replay's ?fastforward=0 stayed in the URL, and every later boot in the tab
// and its reloads stepped from the reset vector).
const ffUrl = () => urlGet("fastforward") !== "0";
let ffNext = null;
const setFfNext = (on) => { ffNext = on; };
const ffEnabled = () => (booted && typeof booted.ff === "boolean" ? booted.ff : ffUrl());
// The setting of the machine powered on now (boot.js): the replay's, once.
function ffNextBoot() {
	const on = ffNext !== null ? ffNext : ffUrl();
	ffNext = null;
	return on;
}

// A3x: whether a boot with the fast-forward (ff) cannot do it on the image
// loaded: a bzImage from disk with no symbols to name the kernel's entry
// (replay.js then replays on the listed kernel of its bytes).
const ffLost = (ff) => ff && !!image && !!image.disk && !ffTarget();

// The kernel's link entry from the symbols (startup_32, else _text).
function ffTarget() {
	if (!symbols)
		return null;
	const s = symbols.symbols.find((x) => x.name === "startup_32" && x.paddr >= V86_KERNEL_ADDR) ||
		symbols.symbols.find((x) => x.name === "_text" && x.paddr >= V86_KERNEL_ADDR);
	return s ? { phys: s.paddr, name: s.name } : null;
}

// Code section holding phys: [lo, hi).
function codeRange(phys) {
	const sec = symbols && symbols.sections.find((s) => s.class === "text" && phys >= s.paddr && phys < s.paddr + s.size);
	return sec ? [sec.paddr, sec.paddr + sec.size] : [phys, phys + PAGE];
}

const ffCounter = (st) => new Uint32Array(st.cpu.wasm_memory.buffer, 664, 1)[0];

// Compiled code goes live between two main_loop() calls only (J1). v86
// compiles one block at a time to wasm and instantiates it asynchronously:
// as shipped the block goes live whenever that promise resolves, a moment of
// wall time, which changes where main_loop's slices end and so where timer
// interrupts land (D1). While the page drives the JIT, the instantiation is
// queued here and the page waits for it before the next main_loop (jitFlush);
// v86's own loop (real-time clock) keeps v86's way. v86's synchronous path
// panics in its release build (re-entrant JIT state).
const WASM_TABLE_OFFSET = 1024;
const JIT = {
	// Yields to the page: after this much real time, or this many main_loop
	// calls (yielding after each one cost WebKit 40%, D1; every 8 cost
	// Chromium on a fast CI runner 8% against v86's own loop).
	yieldMs: 8,
	yieldEvery: 64,
};
function jitDetInstall(st, em) {
	const cpu = st.cpu, orig = cpu.codegen_finalize;
	st.jitQueue = [];
	st.jitChain = 0x811c9dc5;
	st.jitCompiles = 0;
	st.jitWaits = 0;
	cpu.codegen_finalize = function (idx, start, flags, ptr, len) {
		if (em.is_running())
			return orig.call(this, idx, start, flags, ptr, len);
		const code = new Uint8Array(this.wasm_memory.buffer, ptr >>> 0, len >>> 0).slice();
		const it = { idx, start, flags, inst: null, err: null };
		// R6: compiled here and now, it is ready when the next main_loop
		// starts. Waiting for WebAssembly.instantiate() there took 10 ms a
		// block on average (2 ms median, up to 160 ms; Debian's boot queues
		// about 140) while new WebAssembly.Module() took 0.5 ms (Chromium,
		// d-claude): the JIT stood still for about 1.4 s of 8 s, and again
		// after every JIT checkpoint, whose reset drops the compiled code.
		// Where synchronous compiling is refused, the promise as before.
		try {
			it.inst = new WebAssembly.Instance(new WebAssembly.Module(code), { e: this.jit_imports });
			it.p = Promise.resolve();
		} catch (e) {
			it.p = WebAssembly.instantiate(code, { e: this.jit_imports }).then((r) => { it.inst = r.instance; }, (e) => { it.err = e; });
		}
		st.jitQueue.push(it);
		st.jitCompiles++;
	};
}
const jitPending = (st) => !!(st.jitQueue && st.jitQueue.length);
// Put the queued blocks live, waiting for unfinished ones.
async function jitFlush(st) {
	const q = st.jitQueue;
	while (q && q.length) {
		const it = q[0];
		if (!it.inst && !it.err) {
			st.jitWaits++;
			await it.p;
		}
		if (q[0] !== it)
			continue; // flushed meanwhile by another caller
		q.shift();
		if (it.err) {
			console.warn("JIT compile failed:", it.err); // v86 then leaves the block uncompiled too
			continue;
		}
		st.cpu.wm.wasm_table.set(it.idx + WASM_TABLE_OFFSET, it.inst.exports.f);
		st.cpu.codegen_finalize_finished(it.idx, it.start, it.flags);
	}
}

// Run one v86 main_loop() (JIT, ~100,000 instructions or until hlt) and
// add what it ran to the stepper's count. Returns the instructions run.
// beforeEntry: the fast-forward to the kernel entry (for the coverage note).
// until: stop at this count exactly, inside the slice (R5: v86-det.patch's
// instruction budget; no timers then, as the JIT runs none inside a slice).
// st: the stepper of the machine the loop started on. With blocks queued
// (jitPending), await jitFlush(st) first, or they stay out of this slice.
function jitChunk(st, beforeEntry = false, until = Infinity) {
	const cpu = st.cpu;
	api.step.revJit(st); // the reverse history goes on with the JIT, or starts anew (R5)
	if (cpu.in_hlt[0]) { // let the stepper's idle handling move the clock
		api.step.REV.inJit++;
		try {
			st.run(1, -1, 50);
		} finally {
			api.step.REV.inJit--;
		}
		return 0;
	}
	if (until <= st.steps)
		return 0;
	const from = st.steps, clean = st.jitMid || st.jitPlanned;
	const c0 = ffCounter(st), ex = cpu.wm.exports, cut = until < Infinity;
	CLOCK.extraSteps = () => (ffCounter(st) - c0) >>> 0;
	const calls0 = ex.jit_stats(1);
	if (cut)
		ex.jit_set_budget(true, (c0 + (until - st.steps)) >>> 0);
	try {
		cpu.main_loop();
	} finally {
		CLOCK.extraSteps = null;
		if (cut)
			ex.jit_set_budget(false, 0);
	}
	const ran = (ffCounter(st) - c0) >>> 0;
	// The JIT checkpoints' spacing (reverse.js), run again too: from a
	// checkpoint it adds up as it did the first time.
	api.step.REV.jitMs += ran * api.step.REV_JIT_MS_PER_INSN + (ex.jit_stats(1) - calls0) * api.step.REV_JIT_MS_PER_CALL;
	if (ran && api.step.REV.rerun) {
		st.jumpForget(); // run again (reverse.js): noted the first time
	} else if (ran) {
		st.noteJit(beforeEntry);
		st.markGap(); // the symbol history and the recorded call stack have a gap here
	}
	// The CLOCK keeps its value: steps take over from extraSteps.
	st.steps += ran;
	if (ran) {
		st.jitMid = true;
		st.jitPlanned = false;
		api.step.wayMoved(st, "jit", from, clean);
	}
	// The panic's last line was written inside this slice: the page can
	// only stop at the slice's end (jitLoop steps exactly from the slice in
	// which "Kernel panic - not syncing" appears, so this is the case only
	// when both lines come in one slice).
	if ((st.textSeen & TEXT_END) && !st.end)
		st.end = { kind: "panic-text", message: st.panicText(), exact: false, ...st.snapshot() };
	// Where each slice ended (count, EIP): equal chains, equal timelines.
	if (st.jitChain !== undefined) {
		let h = st.jitChain;
		h = Math.imul(h ^ (st.steps >>> 0), 0x01000193);
		h = Math.imul(h ^ Math.floor(st.steps / 4294967296), 0x01000193);
		st.jitChain = Math.imul(h ^ cpu.instruction_pointer[0], 0x01000193) >>> 0;
	}
	MEV.tick(st); // memevents.js checking mode
	return ran;
}
// For the tests: a wrapper in its place.
const setJitChunk = (f) => { jitChunk = f; };

// jitChunk with the queued blocks live first.
async function jitStep(st, beforeEntry = false) {
	if (jitPending(st))
		await jitFlush(st);
	return jitChunk(st, beforeEntry);
}

const ffYield = () => new Promise((r) => setTimeout(r, 0));

// A3d: Pause inside the fast-forward keeps where it was (its slice's start
// and how far the slice ran). Continue goes on with the same slices, so the
// run is the one that was not paused: stepping from the pause instead moved
// the timer's ticks (Debian's IRQ0 count at the prompt 25,649, not 25,664).
let ffHold = null;

// The machine is on the way to the kernel entry that the JIT runs, or held
// there: a snapshot here could not repeat the run.
const ffUnsaved = (st) => !!st && st.sinceEntry < 0 && (ffActive || (!!ffHold && ffHold.st === st) || st.jitBeforeEntry);
// A3f: the boot's fast-forward to the kernel entry runs or is held here
// (not a fast Run to, whose JIT also sets jitBeforeEntry: a boot with
// ?fastforward=0 run to 2.5e9 that way never has a sinceEntry).
const ffOnTheWay = (st) => !!st && st.sinceEntry < 0 && ((ffActive && !!ffInfo && ffInfo.runTo === undefined) || (!!ffHold && ffHold.st === st));

// Run the fast-forward, then after(ok); inputs(): how many inputs the run has
// logged or holds (replay.js, which imports this module); hold: go on from a
// Pause.
function ffRun(target, name, after, inputs, hold = null) {
	return fastForward(target, name, { after, inputs }, hold).then(after);
}

// The held fast-forward can go on: the machine is still where it was held.
// Anything done there since (a step, keys, a patch) makes it another run,
// which goes on from here as usual. A clock, speed or count picked there
// counts from the entry on (A3j).
const ffWaits = (st) => !!ffHold && ffHold.st === st && st === stepper && ffHold.steps === st.steps &&
	ffHold.inputs === ffHold.go.inputs() && ffHold.mips === CLOCK.mips;

// The hold to go on from, or null; none is kept from here on.
function ffTake(st) {
	const h = ffWaits(st) ? ffHold : null;
	ffHold = null;
	if (h)
		st.ffHeld = false;
	return h;
}

// Continue: the held fast-forward goes on.
function ffResume(st) {
	const h = ffTake(st);
	if (h)
		ffRun(h.target, h.name, h.go.after, h.go.inputs, h);
	return !!h;
}

// A Run to's way to the kernel entry: the boot's held fast-forward goes on
// with its slices (A3j: a new one from the pause had others, another run
// with nothing said), else a new one.
function ffToEntry(st, target, name) {
	const h = ffTake(st);
	return h ? fastForward(h.target, h.name, h.go, h) : fastForward(target, name);
}

// No fast-forward running or held from here on.
async function ffStop() {
	if (ffActive)
		ffAbort = true;
	while (ffActive)
		await ffYield();
	ffHold = null;
}

async function fastForward(target, name, go = null, hold = null) {
	// Boot replaces the machine while this runs (each await lets it in):
	// the loop then stops at its next check; it uses only st and em.
	const st = stepper, em = emulator;
	const gone = () => st !== stepper;
	const [lo, hi] = codeRange(target);
	const inside = () => { const p = st.nextPhys(); return p >= lo && p < hi; };
	const t0 = realNow() - (hold ? hold.info.ms : 0);
	ffActive = true;
	ffAbort = false;
	ffHold = null;
	st.within = go ? "ff" : "ffto";
	ffInfo = hold ? hold.info : { target, name, steps: 0, ms: 0, slices: 0, restores: 0, start: st.steps };
	st.entryAt = target;
	api.step.speedReset();
	api.show.updateDebugUi();
	let reached = !hold && inside();
	// The slice running: the state at its start, where that was, how much
	// it ran; exact: it reached the target and is stepped there from its start.
	let snap = hold ? hold.snap : null, at = hold ? hold.at : null, ran = hold ? hold.ran : 0, exact = !!hold && hold.exact;
	try {
		// The BIOS is stepped (about 1.4 M instructions, a fraction of a
		// second): v86 0.5.471 cannot restore a snapshot taken while SeaBIOS
		// is still setting up PCI (pci.js set_state reads a BAR that does not
		// exist yet). A target reached on the way is stopped at exactly.
		while (!reached && !ffAbort && !gone() && st.steps < FF_STEP_FIRST && !st.dead()) {
			const r = st.run(FF_STEP_FIRST - st.steps, target, 100);
			if (r === "addr" || st.nextPhys() === target) {
				reached = true;
				break;
			}
			if (inside())
				break;
			api.show.updateDebugUi(); // the count of the stepped BIOS part, live
			await ffYield();
		}
		if (!snap && !exact)
			ffInfo.stepped = st.steps - ffInfo.start;
		while ((exact || !reached) && !ffAbort && !gone() && !st.dead()) {
			if (!snap) {
				// save_state() fails before the BIOS has set up PCI (a device
				// without its BARs yet): run on until it works.
				for (let tries = 0; !snap && tries < 200 && !inside(); tries++) {
					try {
						snap = await em.save_state();
					} catch (e) {
						await jitStep(st, true);
					}
					if (gone())
						break;
				}
				if (!snap || gone())
					break;
				at = { steps: st.steps, base: CLOCK.base, baseSteps: CLOCK.baseSteps, rng: GUEST.rng, run: st.runTake() };
				ffInfo.slices++;
				ran = 0;
			}
			while (!exact && ran < FF_SLICE && !ffAbort && !st.dead()) {
				if (jitPending(st)) {
					await jitFlush(st);
					if (ffAbort || gone())
						break;
				}
				ran += jitChunk(st, true);
				if (inside()) {
					reached = true;
					break;
				}
			}
			if (reached && !exact) {
				// Back to the slice start and step exactly to the target. The
				// count and the clock first: restore_state sets the TSC offset
				// from the clock it reads, which had run on through the slice
				// (by a JIT-dependent number of chunks: Firefox and WebKit then
				// reached the entry with another TSC, D0/D1).
				// RDRAND's generator too: the slice's RDRANDs run again.
				// A3k: and the run as it was there: the IRQ0 count (A3g: else
				// the raises of the slice were counted twice, Debian's prompt
				// said 25,664 for 25,649), and the screen's text, which the
				// slice can have run far past the entry to write (at 1000/us
				// the minified Linux ran to its end in it, and "Hello, World!"
				// was found at 2,000,001, before the kernel).
				const ranTo = { steps: st.steps, base: CLOCK.base, baseSteps: CLOCK.baseSteps, rng: GUEST.rng, run: st.runTake() };
				st.steps = at.steps;
				CLOCK.base = at.base;
				CLOCK.baseSteps = at.baseSteps;
				GUEST.rng = at.rng;
				try {
					await api.machine.v86Restore(em, snap);
				} catch (e) {
					Object.assign(CLOCK, { base: ranTo.base, baseSteps: ranTo.baseSteps });
					st.steps = ranTo.steps;
					GUEST.rng = ranTo.rng;
					st.runPut(ranTo.run);
					ffInfo.error = "restore_state failed (" + e + "): stopped past the target";
					break;
				}
				st.runPut(at.run);
				st.jumpForget();
				ffInfo.restores++;
				ffInfo.jitSteps = st.steps - ffInfo.start;
				exact = true;
			}
			if (exact) {
				let r = "count";
				while (r !== "addr" && !ffAbort && !gone()) {
					r = st.run(5e6, target, 200);
					if (st.nextPhys() === target)
						r = "addr";
					if (r === "hlt" && st.dead())
						break;
					await ffYield();
				}
				if (r === "addr")
					exact = false;
			}
			if (!ffAbort)
				snap = null;
			ffInfo.steps = st.steps - ffInfo.start;
			ffInfo.ms = realNow() - t0;
			api.show.updateDebugUi();
			await ffYield();
		}
	} finally {
		st.within = "";
		st.jitMid = false; // the JIT starts anew from the entry
		if (!gone())
			ffActive = false;
	}
	if (gone())
		return false;
	ffInfo.steps = st.steps - ffInfo.start;
	ffInfo.ms = realNow() - t0;
	ffInfo.stopPhys = st.nextPhys();
	const ok = st.nextPhys() === target;
	// Only the boot's way to the entry goes on (a Run to has its own stop).
	st.ffHeld = !!go && ffAbort && !ok && !st.dead();
	if (st.ffHeld)
		ffHold = { st, steps: st.steps, inputs: go.inputs(), mips: CLOCK.mips, target, name, go, snap, at, ran, exact, info: ffInfo };
	// The kernel entry is where we stopped: "from entry" counts start here.
	if (ok && !ffInfo.runTo) {
		st.sinceEntry = st.steps;
		st.entryHow = "ff";
	}
	ffInfo.reached = ok;
	return ok;
}

// Run to with software breakpoints: HLT bytes over the first instruction
// at each target, the JIT runs, and when the CPU halts right after one the
// bytes are put back and EIP set to that target. The kernel's code must
// already be in memory. Every byte of the instruction gets a HLT because
// v86's HLT with interrupts enabled handles an interrupt that is due at
// once instead of halting: the handler returns to the byte after the HLT
// (with one HLT, the middle of the target instruction: Run to
// kernel_execve in the -O0 minified Linux ran into garbage and oopsed).
// With the next byte a HLT too the CPU halts there; nothing of the target
// instruction has run, the interrupt came just before it. That needs the
// instruction's length, and one longer than a byte. A3k: v86's HLT looks for
// that interrupt by running the timers, which raise an IRQ0 that is due
// since the slice's start (at 250 Hz: in most slices), and Debian has no
// disassembly here, so one byte. At run_init_process an IRQ0 came at the
// HLT (1,192,493,660) and returned to the rest of its first instruction,
// which does nothing alone: the Run to never stopped. So the timers wait
// while the CPU is halted on one of these HLTs.
// The build's bytes of the instruction at phys (disasm.json), or null.
function expectedBytes(phys) {
	if (!disasm || !disasm.insns)
		return null;
	const i = api.symbols.insnIndex(phys), ins = disasm.insns[i];
	if (!ins || ins[0] !== phys)
		return null;
	const hexs = ins[1];
	const out = new Uint8Array(hexs.length / 2);
	for (let k = 0; k < out.length; k++)
		out[k] = parseInt(hexs.substr(k * 2, 2), 16);
	return out;
}

// targets: the physical addresses to stop at (the first one reached
// wins: "Run to file:line" sets one per breakpoint address of the line);
// label names them in the status line.
async function fastRunTo(targets, label) {
	const st = stepper, cpu = st.cpu, em = emulator;
	const gone = () => st !== stepper;
	const set = new Set(targets);
	if (set.has(st.nextPhys()))
		return true;
	const t0 = realNow();
	ffActive = true;
	ffAbort = false;
	ffInfo = Object.assign(ffInfo || {}, { runTo: label });
	api.step.speedReset();
	// The breakpoints go in only once the targets hold the build's code.
	// Before that the bytes there can be something else that the kernel
	// moves into place later: the minified Linux's bzImage is loaded at
	// 0x100000, where its vmlinux also runs, so a HLT written there at the
	// entry corrupted the payload being copied (Run to rest_init then
	// ended halted in exc_page_fault after 72,644 instructions). With
	// disasm.json, step (stopping at a target) until the instruction at
	// every target matches the build; without it (vmlinux elsewhere, as
	// for the Debian sample) arm right away as before.
	const want = targets.map((pa) => [pa, expectedBytes(pa)]).filter(([, b]) => b);
	if (want.length) {
		const same = () => want.every(([pa, b]) => em.read_memory(pa, b.length).every((x, i) => x === b[i]));
		while (!same() && !ffAbort && !gone() && !st.dead()) {
			const r = st.run(10000, set, 100);
			if (r === "addr" || set.has(st.nextPhys()))
				break;
			await ffYield();
		}
		if (gone())
			return false;
		if (set.has(st.nextPhys())) {
			ffActive = false;
			ffInfo = Object.assign(ffInfo || {}, { runTo: label, runToMs: realNow() - t0 });
			return true;
		}
	}
	// Byte -> [target, original byte] over each target's first instruction.
	const bp = new Map();
	for (const pa of targets) {
		const n = (expectedBytes(pa) || [0]).length;
		const now = em.read_memory(pa, n);
		for (let k = 0; k < n; k++)
			if (!bp.has(pa + k))
				bp.set(pa + k, [pa, now[k]]);
	}
	const arm = () => {
		for (const [a, x] of bp) {
			const b = em.read_memory(a, 1)[0];
			if (b !== 0xf4) { // (re)written by the guest since: remember the new byte
				x[1] = b;
				em.write_memory(new Uint8Array([0xf4]), a);
			}
		}
	};
	let hit = -1;
	const timers = cpu.run_hardware_timers;
	cpu.run_hardware_timers = function (acpi, now) {
		return cpu.in_hlt[0] && bp.has(st.nextPhys() - 1) ? 100 : timers.call(cpu, acpi, now);
	};
	// The stop's text is on the screen: the caller steps from here, to the
	// target or the exact stop (jitExactStop's rule). A3k: this ran on past
	// the prompt for a function that had run already (Debian's rest_init).
	const stopNear = () => ((st.textSeen & TEXT_PROMPT) && !st.prompt) || ((st.textSeen & TEXT_PANIC) && !st.end);
	try {
		ffBreaks = bp; // a listing drawn meanwhile says why these bytes differ
		st.within = "bp";
		arm();
		let n = 0;
		while (!ffAbort && !gone() && !st.dead() && !stopNear()) {
			if (jitPending(st)) {
				await jitFlush(st);
				if (ffAbort || gone())
					break;
			}
			jitChunk(st);
			const at = st.nextPhys() - 1;
			if (cpu.in_hlt[0] && bp.has(at) && em.read_memory(at, 1)[0] === 0xf4) {
				const t = bp.get(at)[0];
				cpu.instruction_pointer[0] = cpu.instruction_pointer[0] - (at + 1 - t);
				cpu.in_hlt[0] = 0;
				st.steps -= at + 1 - t; // the HLTs were not the kernel's instructions
				ffInfo = Object.assign(ffInfo || {}, { runToWakeups: at - t });
				hit = t;
				break;
			}
			arm();
			if (++n % 50 === 0) {
				api.show.updateDebugUi();
				await ffYield();
			}
		}
	} finally {
		cpu.run_hardware_timers = timers;
		for (const [a, [, b]] of bp)
			if (em.read_memory(a, 1)[0] === 0xf4)
				em.write_memory(new Uint8Array([b]), a);
		st.within = "";
		st.jitMid = false; // the JIT without the breakpoints starts anew
		if (ffBreaks === bp)
			ffBreaks = null;
		if (!gone())
			ffActive = false;
	}
	if (gone())
		return false;
	// (panic() was entered under the JIT: as in jitExactStop.)
	if ((st.textSeen & TEXT_PANIC) && !st.end && !st.panicEntered)
		st.panicEntered = { jit: true, steps: st.steps };
	ffInfo = Object.assign(ffInfo || {}, { runTo: label, runToMs: realNow() - t0 });
	return hit >= 0;
}

export { ffActive, ffAbort, ffInfo, setFfActive, setFfAbort, setFfInfo, ffBreaks, ffEnabled, setFfNext, ffNextBoot, ffTarget, ffLost,
	codeRange, ffCounter, JIT, jitDetInstall, jitPending, jitFlush, jitChunk, setJitChunk, jitStep, ffYield,
	ffToEntry, ffWaits, ffRun, ffResume, ffStop, ffUnsaved, ffOnTheWay, fastRunTo };
