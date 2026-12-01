"use strict";

// The stepper's setup and its cold methods (stepper.js extends them with
// the ones that run per instruction): the constructor and the VGA text
// window it copies, symbols and the call graph's reset, the run's record
// (runTake, runPut), rewind and branch bookkeeping, milestones, the
// registers and the next instruction.

import { Frames } from "./frames.js";
import { entryPhase, setEntryPhase } from "./page.js";
import { pageWalk } from "./pagewalk.js";

const VGA_TEXT = 0xb8000;
const VGA_TEXT_BYTES = 80 * 25 * 2;
// The whole 32 KiB text window: Linux's vgacon scrolls by moving the
// display start, so its text lands anywhere in 0xb8000-0xbffff.
const VGA_WINDOW_BYTES = 0x8000;
const PORT_A20 = 0x92; // System Control Port A: its bit 1 is the A20 gate

// A3k: what belongs to the run the machine is, besides v86's own state, the
// count, the clock and the input log (and, kept with them, the milestones
// found, the VGA text, the way (way.js) and whether the page still steps to
// the entry). Whatever takes the machine somewhere else takes all of it
// (runTake) and puts all of it back (runPut): a snapshot, a checkpoint of
// the reverse history, the fast-forward's slice. Each had copied its own
// choice of these fields, and the rest stayed another run's: a Restore kept
// this machine's end, Step back lost a turn at the count it went back to,
// the fast-forward kept the screen's text from past its target.
// A record that lacks a field gets its value here. (port92, the byte of
// v86's port 0x92, is kept with them: v86 has it in a closure, not in
// save_state(). SeaBIOS reads it at each call of 16-bit code, and after a
// reload and a Restore in the BIOS it read 0 for 2, another run; after a
// Restore or a Step back in the same page it was this machine's last one.)
const RUN_STAGES = ["exit", "panicEntered", "prompt", "end"];
const RUN_NEW = {
	sinceEntry: -1, entryKnown: true, entryHow: "", jitBeforeEntry: false,
	exit: null, panicEntered: null, prompt: null, end: null, stagesKnown: true,
	uncounted: false, stepToEnd: false, panicTextFrom: -1, jitPlanned: false, ffHeld: false,
	textSeen: 0, idleMs: 0, irq0: 0, irq0Known: true,
	// A3l: the stepping time of the count line and the instructions stepped
	// in it, which were the page's and stayed another boot's after a
	// Restore; where a Run to has stopped: [address, count] (a new list
	// each time, as the record's copies are short).
	countMs: 0, countSteps: 0, ranTo: [],
};

class StepperBase {
	constructor(emulator, kernelLo, kernelHi) {
		const cpu = emulator.v86.cpu;
		this.cpu = cpu;
		this.ex = cpu.wm.exports;
		if (!this.ex.mkb_read_imm8 || !this.ex.mkb_run)
			throw new Error("this v86.wasm has no step exports");
		this.res = this.ex.v86_malloc(8);
		this.kernelLo = kernelLo;
		this.kernelHi = kernelHi;
		this.steps = 0;          // instructions executed by this stepper
		this.sinceEntry = -1;    // steps when EIP first reached entryAt, -1 before
		// A3i: false after restoring an older page's record whose count
		// there is not the link entry's and this page does not know that one.
		this.entryKnown = true;
		// The kernel's entry: 1 MiB, or the link entry the fast-forward runs
		// to (Debian's 16 MiB: its bzImage's decompressor runs at 1 MiB, A3d).
		this.entryAt = kernelLo;
		this.unique = 0;         // distinct physical addresses executed
		this.uniqueKernel = 0;   // ... of which in [kernelLo, kernelHi)
		// A3c: seen holds addresses of another timeline (a restored snapshot,
		// a run that went another way), so a count taken from here is not
		// this point's: snapshot() marks it and the table says "not known".
		this.uniqueOff = false;
		this.lastPhys = -1;
		this.seen = new Uint8Array((cpu.mem8.length + 7) >> 3);
		this.seenHigh = new Set();
		// Observed jump paths: from * 2^32 + to -> [from, to, kind mask, count],
		// also listed per source and per target (the same arrays).
		this.jumps = new Map();
		this.jumpOut = new Map();
		this.jumpIn = new Map();
		this.jumpCount = 0;  // transfers recorded
		this.jPend = -1;     // the instruction whose transfer lands at the next fetch
		this.jPendKind = 0;
		this.jLast = -1;     // the last instruction stepped (since a gap)
		// v86's JIT ran code, which seen does not record: in the fast-forward
		// to the kernel entry, or at full speed.
		this.jitBeforeEntry = false;
		this.jitAfterEntry = false;
		this.text = new Uint8Array(VGA_WINDOW_BYTES);
		this.textSeen = 0;       // TEXT_* lines written so far
		this.vgaDirty = false;
		this.milestones = [];    // { text, found: null | {...} }
		this.countMs = 0;        // stepping time spent counting
		this.countSteps = 0;     // instructions stepped in that time
		this.ranTo = [];
		// How the entry was reached: "ff" (the fast-forward), "restored" or "".
		this.entryHow = "";
		// false after restoring an older record that does not say which
		// stages its run had reached.
		this.stagesKnown = true;
		// v86's own loop (real time) ran some of this run: the count misses
		// what it ran, so no count of the run from there on is known.
		this.uncounted = false;
		this.panicTextFrom = -1; // the JIT's slice with the panic's first line ended here
		this.exit = null;        // first exit/exit_group syscall: { code, ...snapshot }
		this.end = null;         // { kind: "panic" | "halt", ...snapshot }
		this.stepToEnd = false;  // A3b: endAhead() after the run went another way
		// A3j: what decides where this run goes, and whether it is the
		// untouched one (way.js, which fills it in: boot.js). jitAfterEntry
		// above is this machine's, for what it recorded.
		this.way = null;
		// The JIT is in the middle of what it runs: its last slice was the
		// last thing that ran and its hidden state was not reset since.
		this.jitMid = false;
		// That reset was one of the JIT's own checkpoints (reverse.js), which
		// the untouched run has too.
		this.jitPlanned = false;
		// "ff" or "ffto" while the fast-forward to the entry runs (the boot's,
		// a Run to's), "bp" while a Run to runs the JIT with breakpoints.
		this.within = "";
		this.runToNote = "";     // what the page knew of the targets as the last Run to started
		// The boot's fast-forward was held and has not gone on.
		this.ffHeld = false;
		this.panicEntered = null; // snapshot when EIP first entered panic()
		this.panicBudget = 50e6;  // instructions after that without an end
		this.lastTimers = 0;
		this.idleMs = 0;         // virtual time skipped while halted
		// Timer interrupts (IRQ0) v86's PIT raised: one per timer check,
		// however many of its periods have passed since the last one (pit.js
		// timer(): did_rollover, then one device_raise_irq). Stepping checks
		// every 1,024 instructions, the JIT between two slices, so the same
		// guest state can have another count: Debian+initrd's way to the entry
		// raises 4,221 in the fast-forward and 4,225 stepped, and the guest
		// takes the same 2. Stepping can pass over periods too (a short reload).
		this.irq0 = 0;
		this.irq0Known = true;   // A3g: false after restoring a record whose count may be wrong
		// Reverse execution (R2, reverse.js): after stepping back, the
		// instructions up to `ahead` (the furthest count reached) run again
		// without being recorded again (rerun); what was recorded after the
		// count stepped back to waits in `future` ({ steps, key, i, rec },
		// by count) until the count gets there.
		this.ahead = 0;
		this.future = [];
		// A3k: the run as it was at ahead (runTake), or null when the machine is there.
		this.tip = null;
		const raise = cpu.device_raise_irq;
		cpu.device_raise_irq = (irq) => {
			if (irq === 0)
				this.irq0++;
			raise(irq);
		};
		this.setSymbols([]);
		this.hookVga();
	}

	// Code symbols ({paddr, size, name}, sorted by paddr) for the symbol
	// history: which function the CPU is in and which ones it was in before.
	setSymbols(list) {
		this.symStart = list.map((s) => s.paddr);
		this.symEnd = list.map((s) => s.paddr + s.size);
		this.symName = list.map((s) => s.name);
		this.curSym = -2;      // index into the lists, -1 = no symbol, -2 = unknown
		this.curLo = 1;        // [curLo, curHi): addresses that stay in curSym
		this.curHi = 0;
		this.history = [];     // most recent last: { sym, last } (last = final EIP in it)
		this.panicSym = this.symName.indexOf("panic");
		this.resetGraph();
	}

	// Symbol graph: nodes are symbol indices, plus N = BIOS/setup (below
	// the kernel) and N + 1 = kernel-range code that is no symbol (e.g. the
	// relocation stub). Edges count transitions from -> to; "calls" are
	// the ones that land on the first byte of a symbol.
	resetGraph() {
		const n = this.symName.length + 2;
		this.nodeSteps = new Float64Array(n);   // instructions executed inside
		this.nodeFirst = new Float64Array(n).fill(-1); // step when first entered
		this.nodeOrder = [];                      // node ids in first-seen order
		this.nodeParent = new Int32Array(n).fill(-1); // node it was first entered from
		this.edges = new Map();                   // from * n + to -> { from, to, count, calls, first }
		this.recent = [];                         // last edge keys, newest last
		this.curNode = -1;
		this.graphVersion = 0;
		// Call stack reconstructed from the transitions (see stackEnter).
		this.entryKind = new Uint8Array(n); // 1: interrupt/exception entry stub
		for (let k = 0; k < this.symName.length; k++)
			if (/^(irq_entries_start|asm_|entry_INT80|nmi_stub)/.test(this.symName[k]))
				this.entryKind[k] = 1;
		// Per frame (Frames): first instruction (step index), the step after
		// its last one (-1 while open), symbol node, depth, parent frame,
		// interrupt flag, instructions in its closed children, ESP on arrival
		// at its first instruction, continuation flag, task (see taskOf), the
		// physical address of the instruction that entered it.
		this.fr = new Frames();
		// Tasks: a task is identified by the kernel stack it switches away
		// on (ESP >> 13, THREAD_SIZE is 8 KiB on i386). Task 0 is the boot
		// task (swapper: the boot stack, then init_task's own stack).
		this.task = 0;
		this.taskOf = new Map();   // stack region -> task
		this.taskCount = 1;
		this.taskRegion = [-1]; // task -> the stack region it switched away on (or started on)
		// task -> what onTaskLeave(task, step, dead) said as it last switched
		// away (the page sets it: vartasks.js varsTaskNow reads the leaving task's
		// task_struct, its name and pid, through current_task).
		this.taskSeen = [];
		this.contFrames = 0;
		// Task switches: step, incoming task, 1 when it left from inside
		// interrupt handling (preemption on an interrupt's return).
		this.swStep = [];
		this.swTask = [];
		this.swIrq = [];
		this.freshTask = false;
		this.tailEsp = -1;   // ESP __switch_to arrived with in a new task's switch tail
		this.suspended = new Map(); // task -> its open call chain, root first
		// Open frames per stack region (ESP >> 13: Linux's 8 KiB task and
		// IRQ stacks). `stack` is the lane of the current ESP; a lane's first
		// frame hangs below the frame that was running when ESP moved there.
		this.lanes = new Map();
		this.stack = [];
		this.lane = -1;
		this.lastTop = -1;  // top frame of the lane we came from
		if (this.espUnwind === undefined)
			this.espUnwind = true;
	}

	allOpen() {
		if (!this.lanes.size)
			return this.stack.slice();
		const out = [];
		for (const l of this.lanes.values())
			out.push(...l);
		return out;
	}

	// The CPU is halted with interrupts off: the machine has stopped.
	markHalt() {
		if (!this.end)
			this.end = { kind: this.panicEntered ? "panic" : "halt", ...this.snapshot() };
	}

	// v86's JIT runs (or ran) code the stepper does not see: seen misses it.
	// beforeEntry: the fast-forward to the kernel entry.
	noteJit(beforeEntry) {
		if (beforeEntry)
			this.jitBeforeEntry = true;
		else
			this.jitAfterEntry = true;
	}

	// No observed path across what the stepper did not run (the JIT, a
	// restored snapshot): the next instruction starts a new record.
	jumpForget() {
		this.jPend = -1;
		this.jLast = -1;
	}


	symLabel(i) {
		return i >= 0 ? this.symName[i] : i === -3 ? "(v86's JIT ran here: not recorded)" : "(no symbol)";
	}

	timers() {
		const cpu = this.cpu;
		const t = cpu.run_hardware_timers(cpu.acpi_enabled[0], performance.now());
		cpu.handle_irqs();
		return t;
	}

	halted() { return this.cpu.in_hlt[0] !== 0; }
	// hlt with IF clear: only an NMI or reset wakes it.
	dead() { return this.halted() && !(this.cpu.get_eflags() & 0x200); }

	// R2: the stepper is back at a count it has recorded past.
	behind() { return this.steps < this.ahead; }

	// A3l: the stop that the recorded run makes next (stepped back before
	// its prompt or its end), or Infinity.
	stopAhead() {
		return Math.min(Infinity, ...this.future.filter((f) => f.key === "prompt" || f.key === "end").map((f) => f.steps));
	}

	// A3b: this run has an end ahead of it, recorded or dropped when the run
	// went another way (a patch, a restored snapshot).
	endAhead() { return !this.end && (!!this.stepToEnd || this.future.some((f) => f.key === "end")); }

	// ---- the run's record (A3k, RUN_NEW) ----------------------------------------

	// The run as it is here. (Its lists only grow at their end and what is in
	// them does not change, so the copies are short.)
	runTake() {
		const run = { found: this.milestones.map((m) => m.found), text: this.text.slice(), way: this.wayCopy(this.way), entryPhase };
		for (const key of Object.keys(RUN_NEW))
			run[key] = this[key];
		run.port92 = this.cpu.io.ports[PORT_A20].read8.call(null);
		return run;
	}

	// The run becomes run: nothing of the one before it stays.
	runPut(run) {
		for (const [key, v] of Object.entries(RUN_NEW))
			this[key] = run[key] === undefined ? v : run[key];
		this.milestones.forEach((m, i) => { m.found = (run.found && run.found[i]) || null; });
		this.text.fill(0);
		if (run.text && run.text.length === this.text.length)
			this.text.set(run.text);
		this.way = this.wayCopy(run.way);
		if (typeof run.port92 === "number") // not in older records
			this.cpu.io.ports[PORT_A20].write8.call(null, run.port92);
		if (entryPhase !== !!run.entryPhase)
			setEntryPhase(!!run.entryPhase);
		this.vgaDirty = false;
	}

	wayCopy(way) {
		return way && { ...way, hist: way.hist.slice(), turns: way.turns.slice() };
	}

	// What a snapshot keeps of the run (meta.stop, with way.js's wayRecord):
	// all of it (whole), under the names older pages gave some of it.
	runRecord(way) {
		return { ...this.runTake(), whole: true, endAhead: this.endAhead(), irq0Exact: this.irq0Known, way };
	}

	// A snapshot was restored: run is its run. What was recorded ahead of the
	// machine was another's.
	runRestore(run) {
		this.future = [];
		this.ahead = 0;
		this.tip = null;
		this.runPut(run);
		this.uniqueOff = true;
	}

	// A3i: the count at the kernel's link entry after a Restore (at: the
	// true one, -1 before it, or null when not known): the counts from the entry of what
	// was reached so far follow it. An older page's record counted from
	// 1 MiB (Debian's decompressor), and the line and the table showed that
	// count under the link entry's name.
	entrySet(at) {
		this.entryKnown = at !== null;
		if (at !== null)
			this.sinceEntry = at;
		const fix = (rec) => (!rec || rec.jit || (typeof rec.sinceEntry !== "number" && !rec.entryUnknown) ? rec :
			{ ...rec, sinceEntry: at === null || at < 0 ? null : rec.steps - at, entryUnknown: at === null });
		for (const m of this.milestones)
			m.found = fix(m.found);
		for (const key of ["exit", "panicEntered", "end", "prompt"])
			this[key] = fix(this[key]);
	}

	// A3h: the JIT ran a slice (the stepper saw none of its instructions):
	// the lines it wrote that the stages look for are reached, at a count
	// the page does not know ("run by the JIT"), so a row does not say "not
	// reached" under a line the screen shows.
	jitMilestones() {
		if (!this.vgaDirty)
			return false;
		this.vgaDirty = false;
		let hit = false, screen = null;
		for (const m of this.milestones) {
			if (m.found)
				continue;
			screen = screen || this.screenText();
			if (screen.includes(m.text)) {
				m.found = { jit: true, ...this.snapshot() };
				hit = true;
			}
		}
		return hit;
	}

	// R2: the machine is about to go back to a checkpoint (reverse.js), coming
	// from count from: the run as it is at the furthest count is kept.
	tipKeep(from) {
		if (!this.tip)
			this.tip = this.runTake();
		this.ahead = Math.max(this.ahead, from);
	}

	// The checkpoint was restored: run is the run as it was there (A3k: also
	// a turn made at that very count before the checkpoint, and not one made
	// there after it). What was reached after it (the end, the prompt, the
	// exit, panic() entered, milestones) waits in this.future, its way in
	// this.tip; they come back as the count gets there. The recordings of
	// paths, symbols, calls and coverage stay as they were at the furthest
	// count. A count switched off, not gone on with, is gone.
	rewind(run) {
		const tip = this.tip;
		this.runPut(run);
		this.way.pick = null;
		tip.way.pick = null;
		this.future = [];
		const ahead = (key, rec, had, i) => {
			if (rec && !had)
				this.future.push({ steps: rec.steps, key, i, rec });
		};
		for (const key of RUN_STAGES)
			ahead(key, tip[key], run[key]);
		tip.found.forEach((rec, i) => ahead("milestone", rec, run.found[i], i));
		this.future.sort((a, b) => a.steps - b.steps);
		this.catchUp();
	}

	// R2: the re-run is at this.steps: what was recorded up to here comes
	// back. Returns the stop the first run made here: "end" (the panic's
	// last line, panicBudget), "prompt", "milestone", or "".
	catchUp() {
		let why = "";
		while (this.future.length && this.future[0].steps <= this.steps) {
			const f = this.future.shift();
			if (f.key === "milestone") {
				this.milestones[f.i].found = f.rec;
				why = why || "milestone";
			} else {
				this[f.key] = f.rec;
				if (f.key === "prompt")
					why = "prompt";
				else if (f.key === "end" && (f.rec.kind === "panic-text" || f.rec.kind === "panic-budget"))
					why = "end";
			}
		}
		return why;
	}

	// A3k: the same for the run's way and its entry: what was decided before
	// this count is the run's here; at the furthest count all of it is. What
	// was decided at a count is of the stretch that starts there.
	wayCatchUp() {
		const tip = this.tip;
		if (!tip)
			return;
		if (!this.behind()) {
			this.catchUp();
			this.future = [];
			this.tip = null;
			this.way = tip.way;
			for (const key of ["stepToEnd", "ffHeld", "panicTextFrom", "panicEntered", "sinceEntry", "entryKnown", "entryHow",
				"countMs", "countSteps", "ranTo"])
				this[key] = tip[key];
			if (entryPhase !== tip.entryPhase)
				setEntryPhase(tip.entryPhase);
			return;
		}
		for (const key of ["hist", "turns"])
			while (this.way[key].length < tip.way[key].length && tip.way[key][this.way[key].length].at < this.steps)
				this.way[key].push(tip.way[key][this.way[key].length]);
		// Its first move decided what its untouched run is.
		if (this.way.hist.length && !this.way.boot)
			Object.assign(this.way, { boot: tip.way.boot, ffBoot: tip.way.ffBoot, phase: tip.way.phase });
		if (tip.sinceEntry >= 0 && tip.sinceEntry <= this.steps) {
			this.sinceEntry = tip.sinceEntry;
			this.entryHow = tip.entryHow;
			if (entryPhase)
				setEntryPhase(false);
		}
	}

	// R2: the run goes another way from this count than it went before
	// (keys typed after stepping back, the JIT, another clock): the
	// recordings ahead are not its future. The calls and task switches
	// recorded after here are dropped and the open ones closed here, so the
	// Calls timeline stays one run; then a gap, as for a stretch the JIT
	// runs. Counts of paths, symbols and coverage keep what was stepped.
	branch() {
		if (!this.behind() && !this.future.length)
			return;
		const t = this.steps;
		this.uniqueOff = true;
		this.stepToEnd = this.stepToEnd || this.future.some((f) => f.key === "end");
		this.future = [];
		this.ahead = 0;
		this.tip = null;
		const fr = this.fr;
		let k = fr.n;
		while (k > 0 && fr.start(k - 1) > t)
			k--;
		fr.truncate(k);
		let s = this.swStep.length;
		while (s > 0 && this.swStep[s - 1] > t)
			s--;
		this.swStep.length = this.swTask.length = this.swIrq.length = s;
		this.task = s ? this.swTask[s - 1] : 0;
		this.contFrames = 0;
		fr.clearChildren();
		for (let f = 0; f < k; f++) {
			const e = fr.end(f);
			if (e < 0 || e > t)
				fr.setEnd(f, t);
			this.contFrames += fr.cont(f);
		}
		for (let f = 0; f < k; f++) {
			const p = fr.parent(f);
			if (p >= 0)
				fr.addChild(p, fr.end(f) - fr.start(f));
		}
		this.stack = [];
		this.lanes = new Map();
		this.lane = -1;
		this.lastTop = -1;
		this.suspended = new Map();
		this.freshTask = false;
		this.tailEsp = -1;
		this.markGap();
		this.graphVersion++;
	}

	checkMilestones(phys) {
		let hit = false;
		let screen = null;
		for (const m of this.milestones) {
			if (m.found)
				continue;
			screen = screen || this.screenText();
			if (screen.includes(m.text)) {
				m.found = this.snapshot(phys);
				hit = true;
			}
		}
		return hit;
	}

	// Counters as of now; phys = the instruction that just ran.
	snapshot(phys = this.lastPhys) {
		return {
			steps: this.steps,
			sinceEntry: this.sinceEntry < 0 || !this.entryKnown ? null : this.steps - this.sinceEntry,
			...(this.sinceEntry >= 0 && !this.entryKnown ? { entryUnknown: true } : {}),
			...(this.uncounted ? { uncounted: true } : {}),
			unique: this.unique,
			uniqueKernel: this.uniqueKernel,
			phys,
			// Stepped back, the counts are the furthest point's (A3c).
			...(this.uniqueOff || this.behind() ? { uniqueOff: true } : {}),
		};
	}

	regs() {
		const c = this.cpu;
		return {
			eip: c.get_real_eip() >>> 0,
			linear: c.instruction_pointer[0] >>> 0,
			eflags: c.get_eflags() >>> 0,
			eax: c.reg32[0] >>> 0, ecx: c.reg32[1] >>> 0, edx: c.reg32[2] >>> 0, ebx: c.reg32[3] >>> 0,
			esp: c.reg32[4] >>> 0, ebp: c.reg32[5] >>> 0, esi: c.reg32[6] >>> 0, edi: c.reg32[7] >>> 0,
			es: c.sreg[0], cs: c.sreg[1], ss: c.sreg[2], ds: c.sreg[3], fs: c.sreg[4], gs: c.sreg[5],
			cr0: c.cr[0] >>> 0, cr2: c.cr[2] >>> 0, cr3: c.cr[3] >>> 0, cr4: c.cr[4] >>> 0,
			cpl: c.cpl[0], is32: new Uint8Array(c.wasm_memory.buffer, 804, 1)[0],
			hlt: c.in_hlt[0] !== 0,
		};
	}

	// Physical address of the next instruction, or -1 when it is not mapped.
	// read_imm8 caches the translation of EIP's page (last_virt_eip,
	// eip_phys); for other pages the page tables are read here. A3k: v86's
	// own walk (translate_address_system_read) traps inside its wasm on a
	// page that is not mapped, and the machine went on wrongly after the
	// catch. Nothing draws so often, but a stop, a Step or a draw exactly
	// there did it: at the minified Linux's 2,121,749, init's first
	// instruction, init was then killed, and the kernel panicked 5,315
	// instructions early with no word of it (CI run 46383258824).
	nextPhys() {
		const c = this.cpu;
		const lin = c.instruction_pointer[0];
		if (!(c.cr[0] & 0x80000000))
			return lin >>> 0;
		if (((lin & ~0xfff) ^ c.last_virt_eip[0]) === 0)
			return (c.eip_phys[0] ^ lin) >>> 0;
		const phys = pageWalk(c, lin).phys;
		return phys === null ? -1 : phys;
	}
}

export { VGA_TEXT, VGA_TEXT_BYTES, VGA_WINDOW_BYTES, RUN_NEW, StepperBase };
