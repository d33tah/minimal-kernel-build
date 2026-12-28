// The page API's debugger part (C2b): Run to and Back to with the Debugger's
// own code (runto.js runToGo, reverse.js revBackTo: the same refusals, the
// same status line), breakpoints for Run to, Patch running kernel,
// snapshots, the machine's memory and the build log. A real session drove
// Run to by clicking #dbg_runto and waited for a word the status line never
// prints; these wait for the stop and say where it is.

import { ApiError, hex, until, near } from "./pageapiutil.js";

const TARGET = ["string", "A function name (start_kernel), a hex address (0x100010: physical, or kernel virtual) or file:line " +
	"(init/main.c:1000, elo/init.nasm:44)"];

const DBG_API = [
	{ name: "runTo", tool: "run_to", kind: "action",
		args: { target: [TARGET[0], TARGET[1] + "; without it, the breakpoints"], timeout: ["number", "Seconds to wait for the stop, default 120"] },
		does: "The Debugger's Run to: the machine runs until the CPU is at the target (or at one of the breakpoints), then is paused " +
			"there. Gives where it stopped (function, C line), whether a target was reached, and the Debugger's status line.",
		example: "await api.runTo({ target: \"start_kernel\" })" },
	{ name: "backTo", tool: "back_to", kind: "action", args: { target: TARGET }, required: ["target"],
		does: "The Debugger's Back to (reverse continue): back to the last time before now the CPU was at the target, in the " +
			"stretches the page stepped. Gives where it is then and the status line.", example: "await api.backTo({ target: \"do_one_initcall\" })" },
	{ name: "breakpoints", tool: "breakpoints", kind: "action",
		args: { add: [TARGET[0], "A target to add: " + TARGET[1]], remove: ["string", "A target to remove"], clear: ["boolean", "Remove them all"] },
		does: "The breakpoints run_to without a target stops at: add one, remove one, clear them, or (no arguments) list them with " +
			"their addresses. A target the CPU cannot stop at (no such symbol, data, the middle of an instruction) is refused with why.",
		example: "await api.breakpoints({ add: \"kernel_execve\" })" },
	{ name: "hotPatch", tool: "hot_patch", kind: "action",
		args: { apply: ["boolean", "Patch now (the Patch running kernel button); default false: only say whether it can"] },
		does: "Patch running kernel (Source tab): your edit of one C file put into the paused machine without a reboot. Gives whether " +
			"it can (and why not), its status and the patches made.", example: "await api.hotPatch({ apply: true })" },
	{ name: "snapshots", tool: "snapshots", kind: "action",
		args: { save: ["boolean", "Save a snapshot of the machine now"], restore: ["string", "Restore the snapshot with this name, id or number in the list (1 is the oldest)"] },
		does: "The Snapshots tab: the snapshots (name, id, kernel, when), save one, or restore one.", example: "await api.snapshots({ save: true })" },
	{ name: "readMemory", tool: "read_memory", kind: "query",
		args: { address: ["string", "Hex like 0xb8000: physical when it is in RAM, else virtual (kernel 0xc0100000, user mode's, through " +
			"the page tables now)"], symbol: ["string", "Instead of address: a symbol (its size is " +
			"the default length)"], length: ["integer", "Bytes, default 64, at most 4096"] },
		does: "Bytes of the machine's physical memory as hex and ASCII, with the symbol and section there.",
		example: "await api.readMemory({ address: \"0xb8000\", length: 160 })" },
	{ name: "memoryMap", tool: "memory_map", kind: "query", args: { find: ["string", "Only the sections whose name contains this"] },
		does: "The machine's RAM size and the kernel's sections (name, physical address, size, kind).", example: "api.memoryMap()" },
	{ name: "buildLog", tool: "build_log", kind: "query",
		args: { tail: ["integer", "The last lines, default 60"], find: ["string", "Only the lines containing this"] },
		does: "The build log of the last Rebuild and boot (the commands it ran, as the Source tab's Build log shows them).",
		example: "api.buildLog({ find: \"clang\" })" },
];

function makeDbg(page, core) {
	const { snap, where } = core;
	const bps = []; // { target, label, targets }

	function needStepper() {
		if (!snap().stepper)
			throw new ApiError("no debugger: " + (snap().emulator ? "it is off for this machine" : "no machine runs; boot one (boot or select_kernel)"));
	}

	// What the Run to field takes, as the Run to button reads it.
	async function resolve(text) {
		const want = await page.api.step.runToTargets(String(text).trim());
		if (!want.targets) {
			const names = (snap().symbols && snap().symbols.symbols || []).map((s) => s.name);
			throw new ApiError(want.why, /^[A-Za-z_]\w*$/.test(text) && !/similar:/.test(want.why) ? near(text, names, 5) : []);
		}
		return want;
	}

	// Until the machine stands still after a Run to started: paused, with a
	// status line written after the start (or one that is not "Running to").
	async function stopped(said, ms, signal) {
		return until(() => {
			const s = snap();
			if (!s.stepper || s.runState === "off")
				return true;
			return s.runState === "paused" && !page.rev().busy && (page.dbgSaid() > said || !/^Running to /.test(page.dbgStatusText()));
		}, ms, signal);
	}

	async function runTo({ target, timeout = 120 } = {}, { signal } = {}) {
		needStepper();
		let want;
		if (target)
			want = await resolve(target);
		else if (bps.length)
			want = { targets: [...new Set(bps.flatMap((b) => b.targets))], label: "the breakpoints (" + bps.map((b) => b.target).join(", ") + ")" };
		else
			throw new ApiError("run_to needs a target, or breakpoints set with breakpoints");
		core.runAt.refuseEnded("run_to");
		if (page.rev().busy)
			throw new ApiError("a step back runs: wait for it (wait_for) and try again");
		await page.runToGo(want);
		const said = page.dbgSaid(), ms = Math.min(Math.max(1, Number(timeout) || 120), 3600) * 1000;
		const done = await stopped(said, ms, signal);
		const out = { target: want.label, ...await where(signal), status: page.dbgStatusText() };
		const st = snap().stepper, at = st ? st.nextPhys() : -1;
		out.reached = want.targets.includes(at);
		const hit = bps.filter((b) => b.targets.includes(at)).map((b) => b.target);
		if (!target && hit.length)
			out.breakpoint = hit.join(", ");
		if (!done)
			out.note = "still running after " + ms / 1000 + " s: pause stops it, or wait_for, then machine_state";
		return out;
	}

	async function backTo({ target } = {}, { signal } = {}) {
		needStepper();
		if (!target)
			throw new ApiError("back_to needs a target");
		const want = await resolve(target);
		if (page.rev().busy)
			throw new ApiError("a step back runs already: wait for it and try again");
		page.setRunToText(String(target).trim());
		await page.revBackTo(want.targets, want.label);
		const st = snap().stepper;
		return { target: want.label, ...await where(signal), reached: !!st && want.targets.includes(st.nextPhys()),
			status: page.dbgStatusText() };
	}

	const bpList = () => ({ breakpoints: bps.map((b) => ({ target: b.target, label: b.label, addresses: b.targets.slice(0, 8).map(hex),
		more: b.targets.length > 8 ? b.targets.length - 8 : undefined })) });

	async function breakpoints({ add, remove, clear = false } = {}) {
		if (clear)
			bps.length = 0;
		if (remove) {
			const i = bps.findIndex((b) => b.target === String(remove).trim());
			if (i < 0)
				throw new ApiError("no breakpoint " + JSON.stringify(remove), near(remove, bps.map((b) => b.target), 3));
			bps.splice(i, 1);
		}
		if (add) {
			const t = String(add).trim();
			if (!bps.some((b) => b.target === t)) {
				const want = await resolve(t);
				bps.push({ target: t, label: want.label, targets: want.targets });
			}
		}
		return bpList();
	}

	function hpState() {
		const hp = page.hp();
		return { can: hp.can.ok, why: hp.can.ok ? undefined : hp.can.why, busy: hp.busy, state: hp.state, status: hp.status,
			patches: page.hpPatches().map((p) => ({ n: p.n, at_instruction: p.at, path: p.path, functions: (p.funcs || []).map((f) => f.name) })) };
	}

	async function hotPatch({ apply = false } = {}, { signal } = {}) {
		if (!apply)
			return hpState();
		const hp = page.hp();
		if (!hp.can.ok)
			throw new ApiError("Patch running kernel cannot run: " + (hp.can.why || hp.status || "not now"));
		await page.hpRun();
		await until(() => !page.hp().busy, 600000, signal, 250);
		return hpState();
	}

	const snapRow = (s) => ({ id: s.id, name: s.name, kernel: s.kernel, saved: new Date(s.time).toISOString(), where: s.where });

	async function snapshots({ save = false, restore } = {}, { signal } = {}) {
		if (save) {
			if (!snap().emulator)
				throw new ApiError("no machine to save: boot one");
			const n = page.snapshots().length;
			await page.saveSnapshot();
			await until(() => !page.snap().saving, 120000, signal, 100);
			if (page.snapshots().length === n)
				throw new ApiError("not saved: " + (page.snap().status || "the Snapshots tab says why"));
		}
		if (restore) {
			const list = page.snapshots(), q = String(restore);
			const s = list.find((x) => String(x.id) === q || x.name === q) || (/^\d+$/.test(q) ? list[Number(q) - 1] : undefined);
			if (!s)
				throw new ApiError("no snapshot " + JSON.stringify(q), near(q, list.map((x) => x.name), 3));
			const why = page.snapRestoreWhy(s);
			if (why)
				throw new ApiError(why);
			await page.restoreSnapshot(s);
			await until(() => !page.rev().restoring, 120000, signal, 100);
		}
		return { snapshots: page.snapshots().slice(-50).map(snapRow), status: page.snap().status || undefined,
			machine: restore ? await where(signal) : undefined };
	}

	const sectionAt = (pa) => ((snap().symbols && snap().symbols.sections) || []).find((s) => pa >= s.paddr && pa < s.paddr + s.size);

	// The kernel's virtual - physical (its symbols'), 0 when they are the same.
	const kernelOffset = () => {
		const s = core.symList()[0];
		return s && s.vaddr > s.paddr ? (s.vaddr - s.paddr) >>> 0 : 0;
	};

	// An address the model gives (C2d item 9e: read_memory refused the kernel
	// virtual 0xc01b3fa4 as "not in the machine's RAM"): physical when it is
	// in RAM, else virtual, through the page tables the CPU uses now (CR3),
	// else the kernel's own map. { pa, virtual, how, pageEnd }.
	function physOf(text) {
		const cpu = snap().emulator.v86.cpu, ram = cpu.mem8.length, a = core.parseAddr(String(text || "").trim()) >>> 0;
		if (a < ram)
			return { pa: a };
		const w = page.pageWalk(cpu, a);
		if (w.phys !== null && w.phys < ram && w.steps.length)
			return { pa: w.phys, virtual: a, how: "virtual, through the page tables now (CR3 " + hex(cpu.cr[3]) + ")",
				pageEnd: w.phys + (w.page === "4 KiB" ? 0x1000 - (a & 0xfff) : 0x200000) };
		const off = kernelOffset();
		if (off && a >= off && a - off < ram)
			return { pa: a - off, virtual: a, how: "kernel virtual: the kernel's map, physical = virtual - " + hex(off) };
		throw new ApiError(hex(a) + " is not in the machine's RAM (" + ram / 1048576 + " MiB, physical 0x0-" + hex(ram - 1) + "), " +
			(cpu.cr[0] & 0x80000000 ? "not mapped by the page tables now (CR3 " + hex(cpu.cr[3]) + ")" : "and paging is off") +
			(off ? ", and not in the kernel's map (" + hex(off) + "-" + hex(off + ram - 1) + ")" : ""));
	}

	function readMemory({ address, symbol, length } = {}) {
		const em = snap().emulator, mem = em && em.v86 && em.v86.cpu && em.v86.cpu.mem8;
		if (!mem)
			throw new ApiError("no machine runs: boot one");
		let at, n = length | 0, v = {};
		if (symbol) {
			const list = core.symList(), s = list.find((x) => x.name === symbol);
			if (!s)
				throw new ApiError("no symbol " + symbol, near(symbol, list.map((x) => x.name), 5));
			at = s.paddr;
			n = n || s.size || 64;
		} else {
			v = physOf(address);
			at = v.pa;
		}
		n = Math.max(1, Math.min(4096, n || 64, v.pageEnd ? v.pageEnd - at : Infinity));
		const bytes = mem.subarray(at, Math.min(mem.length, at + n)), rows = [];
		for (let o = 0; o < bytes.length; o += 16) {
			const b = [...bytes.subarray(o, o + 16)];
			rows.push(hex(at + o).padEnd(11) + b.map((x) => x.toString(16).padStart(2, "0")).join(" ").padEnd(48) + "  " +
				b.map((x) => (x >= 32 && x < 127 ? String.fromCharCode(x) : ".")).join(""));
		}
		const sec = sectionAt(at);
		return { address: hex(at), virtual: v.virtual !== undefined ? hex(v.virtual) : undefined, translated: v.how,
			length: bytes.length, symbol: core.symbolText(at) || undefined, section: sec ? sec.name : undefined,
			dump: rows.join("\n"), note: at < 0xc0000 && at + bytes.length > 0xa0000 ? "0xa0000-0xbffff is the VGA card's memory, which " +
				"v86 keeps apart from RAM: these bytes are not the screen (the screen query, or machine_state, has its text)" : undefined };
	}

	function memoryMap({ find = "" } = {}) {
		const s = snap(), q = String(find).toLowerCase();
		return { ram_mib: s.emuRam / 1048576, kernel: s.image ? s.image.name : null,
			sections: ((s.symbols && s.symbols.sections) || []).filter((x) => x.size > 0 && x.name.toLowerCase().includes(q)).map((x) => ({ name: x.name, address: hex(x.paddr),
				size: x.size, kind: x.class })) };
	}

	function buildLog({ tail = 60, find = "" } = {}) {
		const all = String(page.buildLog() || "").split("\n").filter((l) => l.trim());
		if (!all.length)
			return { lines: [], note: "no build log: nothing was rebuilt in this page yet (rebuild_and_boot)" };
		const q = String(find).toLowerCase(), picked = all.filter((l) => !q || l.toLowerCase().includes(q));
		const n = Math.max(1, Math.min(400, tail | 0 || 60));
		return { total: all.length, matched: q ? picked.length : undefined, lines: picked.slice(-n).map((l) => l.slice(0, 400)) };
	}

	core.physOf = physOf; // show_memory's too (pageapiview.js)
	return { runTo, backTo, breakpoints, hotPatch, snapshots, readMemory, memoryMap, buildLog };
}

export { DBG_API, makeDbg };
