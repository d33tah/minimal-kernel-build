// Where a run is (C2d items 2, 3 and 9a): the boot's milestones, the phase
// the machine is in, and how a run ended. A real session asked
// select_kernel for minified-linux "until" "init", a word its screen never
// shows, waited 120 s for a boot that had ended normally ("Kernel panic
// (init exited with code 0)", the CPU halted in native_halt), read that as
// a hang and spent about 30 calls on it; resume on the ended machine did
// nothing and said nothing. Here until takes milestones (or a function, or
// a line the Until table counts to), a word that is none of them is refused
// at once with the list, a run that ends first says so with its end, and
// step, resume and run_to on an ended machine are refused with what to do.

import { ApiError, near } from "./pageapiutil.js";

// The kernel's protected-mode code starts here (a bzImage's decompressor;
// startup_32 in a kernel without one).
const KERNEL_AT = 0x100000;

const STAGES = [
	{ name: "decompressor", does: "the 32-bit code at 1 MiB started (a bzImage's decompressor; startup_32 in a kernel without one)" },
	{ name: "start_kernel", fn: "start_kernel", does: "start_kernel() ran (Linux)" },
	{ name: "init", fn: "kernel_execve", does: "the kernel started /init: kernel_execve() ran (Linux)" },
	{ name: "user", fn: "kernel_execve", does: "the CPU ran user mode (CPL 3): /init made its first system call" },
	{ name: "hello", line: "Hello, World!", does: "\"Hello, World!\" is on the screen" },
	{ name: "idle", does: "the boot is over: the kernel ended (a panic, or hlt with interrupts off), or the CPU waits in hlt after " +
		"init with the screen unchanged for a second" },
];
const STAGE_NAMES = STAGES.map((s) => s.name);
// The lines of the Until table an until may name (boot.js MILESTONES).
const LINES = STAGES.filter((s) => s.line).map((s) => s.line).concat(["Still alive"]);
const UNTIL_ABOUT = "A milestone (" + STAGE_NAMES.join(", ") + "), a function name (it ran) or a line the Until table counts to " +
	"(\"Still alive\"); the machine keeps running (pause_at stops it)";

function makeRun(page, core) {
	const { snap } = core;
	// Per stepper: the frames scanned so far for a stage, and what was found.
	const seen = new WeakMap();
	let screenWas = "", screenSince = 0;

	const codeAddrs = (name) => core.symList().filter((s) => s.name === name && s.size > 0).map((s) => s.paddr);
	const applies = (s) => !s.fn || codeAddrs(s.fn).length > 0;
	const kernelName = () => (snap().image ? snap().image.name : "this kernel");

	function memo(st) {
		if (!seen.has(st))
			seen.set(st, { fn: new Map(), user: null, userK: 0 });
		return seen.get(st);
	}

	// A function's first recorded call: { at } (instructions from reset), {}
	// when only the stepped addresses say it ran, else null.
	// (A step back truncates the frames: what was found after it, or scanned
	// past their end, is looked for again.)
	const stale = (k, found, st) => k > st.fr.n || (!!found && found.at > st.steps);

	function ranFn(st, name) {
		const m = memo(st);
		let hit = m.fn.get(name);
		if (hit && stale(hit.k, hit.found, st))
			hit = null;
		if (hit && hit.found)
			return hit.found;
		const scan = hit || { k: 0, found: null, nodes: new Set(st.symName.map((n, i) => (n === name ? i : -1)).filter((i) => i >= 0)) };
		m.fn.set(name, scan);
		for (; scan.k < st.fr.n && !scan.found; scan.k++)
			if (scan.nodes.has(st.fr.node(scan.k)))
				scan.found = { at: st.fr.start(scan.k) };
		if (scan.found)
			return scan.found;
		// (Stopped at its first instruction, as Run to and pause_at leave it: reached, its frame not made yet.)
		const at = codeAddrs(name);
		if (st.nextPhys && at.includes(st.nextPhys()))
			return { at: st.steps };
		return at.some((pa) => st.executed(pa)) ? {} : null;
	}

	// User mode ran: CPL 3 now, the exit system call, or a call entered from
	// outside the kernel's symbols (int 0x80 in /init).
	function ranUser(st) {
		const m = memo(st);
		if (stale(m.userK, m.user, st))
			Object.assign(m, { user: null, userK: 0 });
		if (m.user)
			return m.user;
		for (; m.userK < st.fr.n && !m.user; m.userK++) {
			const k = m.userK, from = st.fr.from(k);
			if (st.fr.irq(k) && from >= 0 && !core.symbolText(from))
				m.user = { at: st.fr.start(k) };
		}
		if (m.user)
			return m.user;
		if (st.exit)
			return { at: st.exit.steps };
		return st.regs().cpl === 3 ? { at: st.steps } : null;
	}

	// The machine has come to its end (and stands there: a step back is
	// before it).
	const ended = () => {
		const st = snap().stepper;
		return !!st && !!st.end && st.steps >= st.end.steps;
	};

	function stable(text) {
		if (text !== screenWas) {
			screenWas = text;
			screenSince = Date.now();
		}
		return Date.now() - screenSince >= 1000;
	}

	// A stage seen directly: { at } or {} (no instruction count), else null.
	function direct(st, s) {
		if (s.name === "decompressor")
			return st.sinceEntry >= 0 ? { at: st.sinceEntry } : st.executed(KERNEL_AT) ? {} : null;
		if (s.name === "user")
			return ranUser(st);
		if (s.fn)
			return ranFn(st, s.fn);
		if (s.line) {
			const m = st.milestones.find((x) => x.text === s.line);
			return m && m.found ? (m.found.jit ? {} : { at: m.found.steps }) : core.screen().text.includes(s.line) ? {} : null;
		}
		if (ended())
			return { at: st.end.steps };
		const r = st.regs();
		const after = applies(STAGES[2]) ? !!direct(st, STAGES[2]) || !!ranUser(st) : !!direct(st, STAGES[4]);
		return r.hlt && (r.eflags & 0x200) && after && stable(core.screen().text) ? {} : null;
	}

	// Every stage of this kernel: reached (seen, or a later one was), when.
	function milestones() {
		const st = snap().stepper;
		if (!st)
			return undefined;
		const list = STAGES.filter(applies), got = list.map((s) => direct(st, s));
		return list.map((s, i) => {
			const later = got.slice(i + 1).findIndex(Boolean);
			const r = got[i] || (later >= 0 ? {} : null);
			return { name: s.name, reached: !!r, at_instruction: r && r.at !== undefined ? r.at : undefined,
				how: !got[i] && r ? "implied: " + list[i + 1 + later].name + " was reached (the JIT ran this part, which the page does not " +
					"record)" : undefined };
		});
	}

	function phase() {
		const st = snap().stepper;
		if (!st)
			return undefined;
		const r = st.regs(), pa = st.nextPhys();
		if (ended())
			return "ended";
		if (r.cpl === 3)
			return "user";
		if (!(r.cr0 & 1) || (pa >= 0 && pa < KERNEL_AT))
			return "bios";
		if (st.sinceEntry < 0)
			return "decompressor";
		if (r.hlt && (r.eflags & 0x200) && (milestones().find((m) => m.name === "init" || m.name === "hello") || {}).reached)
			return "idle";
		return "kernel";
	}

	// How the run ended: { kind, text, at_instruction, normal, note }.
	function end() {
		if (!ended())
			return undefined;
		const st = snap().stepper, e = st.end, code = st.exit ? st.exit.code : undefined;
		const out = { kind: e.kind, text: page.endText(), at_instruction: e.steps, exit_code: code };
		if (e.kind === "panic" && code === 0) {
			out.normal = true;
			out.note = "/init exited with code 0, so the kernel panicked and halted: the normal end of a minified boot";
		} else if (e.kind === "halt") {
			out.normal = true;
			out.note = "hlt with interrupts off: the kernel stopped for good, as the hello kernels end";
		} else {
			out.normal = false;
			out.note = e.kind === "panic" ? "the kernel panicked" + (code !== undefined ? " after /init exited with code " + code : "") :
				"the kernel panicked: " + (e.message || "no end-of-panic text");
		}
		return out;
	}

	const reachedText = () => (milestones() || []).filter((m) => m.reached).map((m) => m.name).join(", ") || "none";

	// select_kernel's and boot's until, checked before anything runs: a
	// milestone, a function name or a line of the Until table, else refused.
	function untilCheck(text) {
		const t = String(text || "").trim();
		if (!t)
			return null;
		if (STAGE_NAMES.includes(t) || LINES.includes(t) || /^[A-Za-z_][\w.]*$/.test(t))
			return t;
		throw new ApiError("until " + JSON.stringify(t) + " is not a milestone: until takes " + STAGES.map((s) => s.name + " (" + s.does +
			")").join(", ") + ", a function name, or a line the Until table counts to (" + LINES.join(", ") + "). For other text on the " +
			"screen: wait_for with selector #screen_container", near(t, STAGE_NAMES.concat(LINES), 3));
	}

	// The booted kernel's test for an until: () => { at } or {} once reached.
	function untilTest(t) {
		const st = snap().stepper;
		const s = STAGES.find((x) => x.name === t);
		if (s) {
			if (!st)
				throw new ApiError("no debugger on this machine, so its milestones are not known: wait_for a text on the screen " +
					"(selector #screen_container) instead");
			if (!applies(s))
				throw new ApiError(t + " is not a milestone of " + kernelName() + " (it has no " + s.fn + "); its milestones: " +
					STAGES.filter(applies).map((x) => x.name).join(", "));
			return () => (milestones().find((m) => m.name === t) || {}).reached;
		}
		const m = st && st.milestones.find((x) => x.text === t);
		if (m || t === "Still alive")
			return () => (m && m.found) || core.screen().text.includes(t);
		if (!codeAddrs(t).length)
			throw new ApiError(JSON.stringify(t) + " is not a milestone or a function of " + kernelName() + "; the milestones: " +
				STAGES.filter(applies).map((x) => x.name).join(", "), near(t, core.symList().map((x) => x.name), 5));
		return () => !!st && !!ranFn(st, t);
	}

	// Waits for an until after the boot: the result's progress part, or an
	// error that says why it is not reached (the run ended first, or the
	// time is up) with where the machine is.
	async function untilWait(t, ms, signal, until) {
		const test = untilTest(t);
		let paused = 0;
		const ok = await until(() => {
			if (test())
				return true;
			paused = snap().runState === "paused" && !ended() ? paused + 1 : 0;
			return ended() || paused > 20;
		}, ms, signal);
		if (ok && test())
			return progress();
		const where = "now: " + (phase() || snap().runState) + ", milestones reached: " + reachedText(), line = LINES.includes(t);
		if (ended())
			throw new ApiError("the run ended before " + t + ": " + page.endText() + " (" + end().note + "); " + where +
				(line || STAGES.some((s) => s.name === t) ? "" : ". A function the JIT ran is not recorded: run_to " + t + " steps to it"));
		if (line && paused <= 20)
			throw new ApiError("booted, but the screen did not show " + JSON.stringify(t) + " within " + ms / 1000 + " s; it shows: " +
				core.screen().text.slice(-400) + "; " + where);
		if (paused > 20)
			throw new ApiError("the machine is paused before " + t + " (" + (snap().stepper ? "the Debugger says: " + page.dbgStatusText() :
				"no debugger") + "): resume it, or run_to; " + where);
		throw new ApiError(t + " not reached within " + ms / 1000 + " s; " + where);
	}

	// The part of machine_state and of a boot's result about the run.
	function progress() {
		if (!snap().stepper)
			return {};
		const out = { phase: phase(), milestones: milestones() }, e = end();
		if (e)
			Object.assign(out, { end: e, boot: "finished: " + e.note });
		return out;
	}

	// step, resume and run_to on an ended machine: refused with what to do.
	function refuseEnded(what) {
		if (ended())
			throw new ApiError("the machine has ended (" + page.endText() + "): " + what + " cannot run it on; boot again (boot), " +
				"restore a snapshot (snapshots) or go back (back_to)");
	}

	return { untilCheck, untilWait, progress, refuseEnded, ended, milestones, phase, end };
}

export { STAGES, UNTIL_ABOUT, makeRun };
