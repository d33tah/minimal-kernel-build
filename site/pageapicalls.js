// The page API's call graph (C2b; operator: "chcę też żeby model mógł
// swobodnie obserwować call sites / call graph"): static callers, callees
// and call sites from the build's disassembly (jumps.js jumpsFor: every
// direct call, and the jumps to a function's first instruction, tail
// calls), and the calls the page recorded while it stepped (the Calls tab's
// frames: counts, instructions, the call tree, the stacks that led to a
// function). call_path is the way from A to B (operator: "zaprezentuj mi
// jak wygląda ścieżka od A do B"): the recorded one, across returns, task
// switches and system calls, and the static one over direct calls.
// select_call shows a call in the Calls tab (a real session clicked rows
// that did nothing).

import { ApiError, hex, near, settled } from "./pageapiutil.js";

const FN = ["string", "A function's name, like kernel_execve"];

const CALLS_API = [
	{ name: "callers", tool: "callers", kind: "query", args: { name: FN, max: ["integer", "Most listed, default 30"] }, required: ["name"],
		does: "Who calls a function: statically, every call site in the build's code (address, the caller, C file:line), and as " +
			"recorded in this run (how often each caller called it).", example: "await api.callers({ name: \"kernel_execve\" })" },
	{ name: "callees", tool: "callees", kind: "query", args: { name: FN, max: ["integer", "Most listed, default 30"] }, required: ["name"],
		does: "What a function calls: its call sites in the build's code (direct calls with their targets, indirect calls counted) " +
			"and the calls recorded in this run.", example: "await api.callees({ name: \"kernel_init\" })" },
	{ name: "calls", tool: "calls", kind: "query",
		args: { root: ["string", "Show the call tree under this function's first recorded call (default: the whole run)"],
			path_to: ["string", "Instead: every recorded call stack that led to this function, with counts"],
			before: ["string", "Instead: the last calls made before the first call of this function"],
			last: ["integer", "With before: how many, default 5"], depth: ["integer", "Levels of the tree, default 3"],
			max: ["integer", "Most rows, default 40"] },
		does: "The calls this run recorded while the page stepped it (the Calls tab: counts, inclusive and self instructions, " +
			"when): a part of the call tree, the stacks that led to a function, or the calls just before one. Runs at full JIT speed " +
			"are not recorded: resume with a stepping speed first.", example: "await api.calls({ path_to: \"kernel_execve\" })" },
	{ name: "callPath", tool: "call_path", kind: "query",
		args: { from: ["string", "Where the path starts: a function, file:line, a hex address, or a text the screen shows"],
			to: ["string", "Where it ends: the same kinds, e.g. \"Hello, World!\" (the moment it appeared on the screen)"],
			static: ["boolean", "Only the static path over direct calls (default: the recorded one, and the static one too)"] },
		required: ["from", "to"],
		does: "The way from A to B, one hop per call: the recorded path (each hop's function, where it was called from with C " +
			"file:line, its first line, the instruction count when it ran, through returns, task switches and system calls) and " +
			"the shortest static path over direct calls. present_path shows it to the user as a walkthrough.",
		example: "await api.callPath({ from: \"start_kernel\", to: \"Hello, World!\" })" },
	{ name: "selectCall", tool: "select_call", kind: "action",
		args: { name: FN, view: [["timeline", "tree"], "The Calls tab's view, default timeline"], nth: ["integer", "Which call, default 1"] },
		required: ["name"],
		does: "Show a function's call in the Calls tab: the timeline zoomed to it and selected (its counts, callers and callees " +
			"under the chart), or the call tree searched for it.", example: "await api.selectCall({ name: \"kernel_execve\" })" },
];

// The build's calls, per kernel's disassembly: per function its call sites.
let staticOf = null;

function makeCalls(page, core) {
	const { snap } = core;

	function stepperOrWhy() {
		const st = snap().stepper;
		if (!st)
			throw new ApiError("no debugger, so no recorded calls: boot a kernel");
		if (!st.fr || !st.fr.n)
			throw new ApiError("no calls recorded yet: the page records them while it steps (resume at a stepping speed, " +
				"run_to, step); at full JIT speed it records none");
		return st;
	}

	const codeSyms = () => core.symList().filter((s) => s.size > 0 && /^[Tt]$/.test(s.type || "T")).sort((a, b) => a.paddr - b.paddr);

	function fnNamed(name) {
		const list = codeSyms(), q = String(name || "").trim(), hit = list.filter((s) => s.name === q);
		if (!hit.length)
			throw new ApiError("no function " + JSON.stringify(q) + " in " + (snap().image ? snap().image.name : "this kernel") +
				" (it may be compiled out or inlined)", near(q, list.map((s) => s.name), 6));
		return hit;
	}

	// The static call graph: calls[i] = [site, target paddr, kind] of code
	// symbol i, and who calls each entry.
	function graph() {
		const d = snap().disasm;
		if (!d || !d.insns || !d.insns.length)
			throw new ApiError("no disassembly for this kernel, so no static call graph");
		if (staticOf && staticOf.d === d && staticOf.syms === snap().symbols)
			return staticOf;
		const S = page.jumpsFor(d.insns), syms = codeSyms(), byEntry = new Map(syms.map((s, i) => [s.paddr, i]));
		const out = syms.map(() => []), into = new Map();
		let j = 0;
		for (let i = 0; i < S.insns.length; i++) {
			const pa = S.insns[i][0];
			while (j < syms.length && syms[j].paddr + syms[j].size <= pa)
				j++;
			if (j >= syms.length)
				break;
			if (pa < syms[j].paddr)
				continue;
			const k = S.kind[i], t = S.target[i];
			const call = k === page.JK.call, tail = k === page.JK.jmp && t >= 0 && byEntry.has(t) && t !== syms[j].paddr;
			if (call || k === page.JK.icall || tail) {
				out[j].push([pa, t, call || tail ? (tail ? "tail call (jmp)" : "call") : "indirect call"]);
				if (t >= 0 && (call || tail)) {
					const l = into.get(t);
					if (l)
						l.push([pa, j]);
					else
						into.set(t, [[pa, j]]);
				}
			}
		}
		staticOf = { d, syms: snap().symbols, list: syms, byEntry, out, into };
		return staticOf;
	}

	async function where(pa, signal) {
		const r = await settled(() => page.api.symbols.dbgFrames(pa), 3000, signal);
		const f = r && r.state === "ok" && r.frames[r.frames.length - 1];
		return f && f.file ? { file: f.file, line: f.line, text: f.file + ":" + f.line } : null;
	}

	// ---- recorded ---------------------------------------------------------------

	const nodesNamed = (st, name) => {
		const q = String(name).trim(), out = new Set();
		st.symName.forEach((n, i) => { if (n === q) out.add(i); });
		return out;
	};
	const endOf = (st, k) => page.fEnd(st, k);
	const rel = (st, t) => t - page.runStart();

	function framesOf(st, nodes) {
		const ks = [];
		for (let k = 0; k < st.fr.n; k++)
			if (nodes.has(st.fr.node(k)))
				ks.push(k);
		return ks;
	}

	// The innermost frame running at step t (of a task, or any).
	function innermostAt(st, t, task) {
		let best = -1;
		for (let k = 0; k < st.fr.n && st.fr.start(k) <= t; k++)
			if (endOf(st, k) > t && (task === undefined || st.fr.task(k) === task))
				best = k;
		return best;
	}

	// A task's innermost call at step t: the one running then, or (the task
	// suspended: its calls end at the switch and go on as continuations) the
	// innermost of those that ended last before t.
	function lastOfTask(st, t, task) {
		let run = -1, ended = -1, endedAt = -1;
		for (let k = 0; k < st.fr.n && st.fr.start(k) < t; k++) {
			if (st.fr.task(k) !== task)
				continue;
			const e = endOf(st, k);
			if (e > t)
				run = k;
			else if (e >= endedAt) {
				ended = k;
				endedAt = e;
			}
		}
		return run >= 0 ? run : ended;
	}

	function chain(st, k) {
		const c = [];
		for (let p = k; p >= 0 && c.length < 200; p = st.fr.parent(p))
			c.unshift(p);
		return c;
	}

	function recorded(st, name, max) {
		const nodes = nodesNamed(st, name);
		const edges = [...st.edges.values()];
		const list = (pick, other) => edges.filter((e) => nodes.has(pick(e))).map((e) => ({ name: st.nodeName(other(e)), calls: e.calls,
			transitions: e.count, first_step: rel(st, e.first) })).sort((a, b) => b.calls - a.calls || b.transitions - a.transitions).slice(0, max);
		const ks = framesOf(st, nodes).filter((k) => !st.fr.cont(k));
		const incl = ks.reduce((n, k) => n + endOf(st, k) - st.fr.start(k), 0);
		return { calls: ks.length, inclusive_instructions: incl, first_call_step: ks.length ? rel(st, st.fr.start(ks[0])) : undefined,
			last_call_step: ks.length ? rel(st, st.fr.start(ks[ks.length - 1])) : undefined, callers: list((e) => e.to, (e) => e.from),
			callees: list((e) => e.from, (e) => e.to) };
	}

	const recordedOrWhy = (name, max) => {
		try {
			return recorded(stepperOrWhy(), name, max);
		} catch (e) {
			return { note: e.message };
		}
	};

	async function callers({ name, max = 30 } = {}, { signal } = {}) {
		const fns = fnNamed(name), g = graph(), n = Math.max(1, Math.min(200, max | 0 || 30));
		const sites = fns.flatMap((f) => g.into.get(f.paddr) || []);
		const rows = [];
		for (const [pa, j] of sites.slice(0, n))
			rows.push({ caller: g.list[j].name, call_site: hex(pa), source: rows.length < 12 ? ((await where(pa, signal)) || {}).text : undefined });
		const r = recordedOrWhy(name, n);
		return { function: name, entry: hex(fns[0].paddr), static_call_sites: sites.length, callers: rows,
			note: sites.length ? undefined : "no direct call in the code: it is called through a pointer (an initcall, an " +
				"operations table, a new thread) or from assembly", recorded: { calls: r.calls, callers: r.callers, note: r.note } };
	}

	async function callees({ name, max = 30 } = {}, { signal } = {}) {
		const fns = fnNamed(name), g = graph(), n = Math.max(1, Math.min(200, max | 0 || 30));
		const sites = fns.flatMap((f) => g.out[g.byEntry.get(f.paddr)] || []);
		const rows = [];
		for (const [pa, t, kind] of sites.filter((x) => x[1] >= 0).slice(0, n)) {
			const s = g.byEntry.has(t) ? g.list[g.byEntry.get(t)] : null;
			rows.push({ callee: s ? s.name : core.symbolText(t) || hex(t), kind, call_site: hex(pa),
				source: rows.length < 12 ? ((await where(pa, signal)) || {}).text : undefined });
		}
		const r = recordedOrWhy(name, n);
		return { function: name, static_calls: rows, indirect_calls: sites.filter((x) => x[2] === "indirect call").length,
			recorded: { calls: r.calls, callees: r.callees, note: r.note } };
	}

	// A name without a recorded call (C2d item 9d: "no recorded call of
	// kernel_init; did you mean: kernel_init"): no such function, or one the
	// run did not record, with the part it recorded and how to record it.
	function notRecorded(st, name) {
		const q = String(name).trim(), kernel = snap().image ? snap().image.name : "this kernel";
		if (!codeSyms().some((s) => s.name === q))
			return new ApiError("no function " + JSON.stringify(q) + " in " + kernel, near(q, codeSyms().map((s) => s.name), 5));
		const from = st.fr.n ? rel(st, st.fr.start(0)) : 0;
		return new ApiError(q + " is a function of " + kernel + ", but no call of it was recorded in this run: the page recorded " +
			st.fr.n.toLocaleString("en") + " calls, from instruction " + from.toLocaleString("en") + " to " + rel(st, st.steps)
			.toLocaleString("en") + " (from the kernel entry)" + (st.jitAfterEntry ? ", and the JIT ran parts of it, which have no calls" : "") +
			". To record it: boot again with pause_at at a function before it, then resume with speed 10000000 (stepped, recorded) " +
			"until it has run; the JIT (speed full, a Run to with the JIT) records no calls");
	}

	function tree(st, name, depth, max) {
		let root = page.buildTree(st);
		if (name) {
			const find = (t) => (t.name === name ? t : [...t.kids.values()].reduce((x, c) => x || find(c), null));
			root = find(root);
			if (!root)
				throw notRecorded(st, name);
		}
		const rows = [];
		const add = (t, d) => {
			if (rows.length >= max)
				return;
			rows.push("  ".repeat(d) + t.name + "  incl " + t.incl + ", self " + t.self + ", calls " + t.calls);
			if (d < depth)
				for (const c of [...t.kids.values()].sort((a, b) => b.incl - a.incl))
					add(c, d + 1);
		};
		add(root, 0);
		return { root: root.name, tree: rows.join("\n"), more: rows.length >= max ? "cut at " + max + " rows: raise max or lower depth" : undefined };
	}

	function stacksTo(st, name, max) {
		const nodes = nodesNamed(st, name);
		if (!nodes.size)
			throw notRecorded(st, name);
		const counts = new Map();
		for (const k of framesOf(st, nodes)) {
			if (st.fr.cont(k))
				continue;
			const key = chain(st, k).map((x) => st.nodeName(st.fr.node(x))).join(" > ");
			const c = counts.get(key) || { stack: key, calls: 0, first_step: rel(st, st.fr.start(k)), task: st.fr.task(k) };
			c.calls++;
			counts.set(key, c);
		}
		const list = [...counts.values()].sort((a, b) => b.calls - a.calls).slice(0, max);
		if (!list.length)
			throw notRecorded(st, name);
		return { function: name, stacks: list };
	}

	function callsBefore(st, name, last) {
		const ks = framesOf(st, nodesNamed(st, name));
		if (!ks.length)
			throw notRecorded(st, name);
		const k0 = ks[0], out = [];
		for (let k = k0 - 1; k >= 0 && out.length < last; k--) {
			if (st.fr.irq(k) || st.fr.cont(k))
				continue;
			out.unshift({ function: st.nodeName(st.fr.node(k)), step: rel(st, st.fr.start(k)), depth: st.fr.depth(k),
				instructions: endOf(st, k) - st.fr.start(k), caller: st.fr.parent(k) >= 0 ? st.nodeName(st.fr.node(st.fr.parent(k))) : null });
		}
		return { before: name, at_step: rel(st, st.fr.start(k0)), stack: chain(st, k0).map((x) => st.nodeName(st.fr.node(x))).join(" > "),
			calls: out };
	}

	function calls({ root, path_to: to, before, last = 5, depth = 3, max = 40 } = {}) {
		const st = stepperOrWhy(), n = Math.max(1, Math.min(400, max | 0 || 40));
		if (to)
			return stacksTo(st, String(to).trim(), n);
		if (before)
			return callsBefore(st, String(before).trim(), Math.max(1, Math.min(50, last | 0 || 5)));
		return tree(st, root ? String(root).trim() : "", Math.max(0, Math.min(20, depth | 0 || 3)), n);
	}

	// ---- from A to B ------------------------------------------------------------

	// An end of a path: { label, nodes, addrs, time, user }.
	async function endpoint(text) {
		const t = String(text || "").trim(), st = snap().stepper;
		if (!t)
			throw new ApiError("call_path needs from and to");
		// A line on the screen (Stepper.milestones): when it appeared, also where
		// the machine was stepped back since (then it waits in st.future).
		const low = t.toLowerCase().replace(/[!.]+$/, "");
		const mi = st && !/^[A-Za-z_][\w.]*(\(\))?$/.test(t) ? st.milestones.findIndex((x) => x.text.toLowerCase().includes(low) ||
			t.toLowerCase().includes(x.text.toLowerCase())) : -1;
		if (mi >= 0) {
			const m = st.milestones[mi], f = (st.future || []).find((x) => x.key === "milestone" && x.i === mi), rec = m.found || (f && f.rec);
			if (!rec || rec.jit)
				throw new ApiError(JSON.stringify(m.text) + (rec ? " appeared while the JIT ran, so the page did not record when" :
					" has not appeared on the screen in this run yet") + ": let the run get there stepped (resume with a stepping speed)");
			return { label: JSON.stringify(m.text) + " on the screen", nodes: new Set(), addrs: new Set(), time: rec.steps, phys: rec.phys };
		}
		if (/^panic$/i.test(t))
			return endpoint("panic()");
		const fn = /^([A-Za-z_][\w.]*)(\(\))?$/.exec(t);
		if (fn) {
			const fns = fnNamed(fn[1]);
			return { label: fn[1], nodes: st ? nodesNamed(st, fn[1]) : new Set(), addrs: new Set(), entries: fns.map((f) => f.paddr), fn: fn[1] };
		}
		const want = await page.api.step.runToTargets(t);
		if (want.targets) {
			const s = page.api.symbols.symbolAt(codeSyms(), want.targets[0]);
			return { label: want.label, nodes: s && st ? nodesNamed(st, s.name) : new Set(), addrs: new Set(want.targets),
				entries: s ? [s.paddr] : [], fn: s ? s.name : null };
		}
		// A line of code the debug info does not cover (elo/init.nasm: the user's
		// program): the path's entry from user mode (a system call) stands for it.
		if (/:\d+$/.test(t))
			return { label: t, nodes: new Set(), addrs: new Set(), user: true, note: t + " has no line table here (" + want.why.replace(/^Run to [^:]+: /, "") +
				"): the way into the kernel from user mode (int 0x80, a system call) stands for it" };
		throw new ApiError(want.why.replace(/^Run to/, "call_path"));
	}

	// A frame entered from user mode: an interrupt or system call whose
	// return address is in no kernel symbol (int 0x80 in elo/init).
	const isUserEntry = (st, k) => !!st.fr.irq(k) && st.fr.from(k) >= 0 && !core.symbolText(st.fr.from(k));

	async function hop(st, k, how, signal) {
		const node = st.fr.node(k), name = st.nodeName(node), from = st.fr.from(k);
		const entry = node < st.symName.length ? st.symStart[node] : -1;
		const at = entry >= 0 ? await where(entry, signal) : null, site = from >= 0 ? await where(from, signal) : null;
		return { function: name, how, step: rel(st, st.fr.start(k)), depth: st.fr.depth(k), task: st.fr.task(k),
			instructions: endOf(st, k) - st.fr.start(k), entry: entry >= 0 ? hex(entry) : undefined, file: at ? at.file : undefined,
			line: at ? at.line : undefined, called_from: from >= 0 ? hex(from) + (site ? " " + site.text : from >= 0 && !core.symbolText(from) ?
				" (user mode)" : "") : undefined };
	}

	// A task's way to step t: its first top-level call (ret_from_fork, or
	// startup_32 for the boot's), then each time the call it made last
	// before t of those that ran a twentieth of their caller's instructions
	// or more, at most depth calls (ret_from_fork > kernel_init >
	// kernel_execve before the program it started ran, not the short
	// syscall_exit_to_user_mode after it).
	function lead(st, task, t, depth = 3) {
		let k = -1;
		for (let q = 0; q < st.fr.n && st.fr.start(q) < t; q++)
			if (st.fr.parent(q) < 0 && st.fr.task(q) === task && !st.fr.irq(q)) {
				k = q;
				break;
			}
		const out = [];
		while (k >= 0 && out.length < depth) {
			out.push(k);
			let next = -1;
			const big = (endOf(st, k) - st.fr.start(k)) / 20;
			for (let q = k + 1; q < st.fr.n && st.fr.start(q) < Math.min(t, endOf(st, k)); q++)
				if (st.fr.parent(q) === k && !st.fr.irq(q) && endOf(st, q) - st.fr.start(q) >= big)
					next = q;
			k = next;
		}
		return out;
	}

	async function recordedPath(A, B, signal) {
		const st = stepperOrWhy();
		const ksA = A.user ? [] : framesOf(st, A.nodes).concat(A.addrs.size ? [...Array(st.fr.n).keys()].filter((k) => A.addrs.has(st.fr.from(k))) : [])
			.sort((x, y) => x - y);
		let kB;
		if (B.time !== undefined)
			kB = innermostAt(st, B.time);
		else {
			const ksB = framesOf(st, B.nodes), after = ksA.length ? st.fr.start(ksA[0]) : -1;
			kB = ksB.find((k) => st.fr.start(k) >= after);
			if (kB === undefined)
				kB = ksB.length ? ksB[0] : -1;
		}
		if (kB < 0)
			throw new ApiError(B.label + " is not in the recorded part of this run (" + core.runNote(st) + ")");
		// Above an entry from user mode nothing called B: the frames there are
		// the kernel's before it returned to the program (left open by the
		// recording), so B's own part starts at that entry.
		const full = chain(st, kB);
		let u = -1;
		full.forEach((k, j) => { if (isUserEntry(st, k)) u = j; });
		const cB = u > 0 ? full.slice(u) : full, how = (k, j, first) => (isUserEntry(st, k) ? "system call from user mode" : j ? "calls" : first);
		const matchA = (k) => (A.user ? isUserEntry(st, k) : A.nodes.has(st.fr.node(k)) || A.addrs.has(st.fr.from(k)));
		const plan = [], i = cB.findIndex(matchA);
		if (i >= 0)
			cB.slice(i).forEach((k, j) => plan.push([k, j ? how(k, j) : A.user ? "system call from user mode" : "start"]));
		else {
			const before = ksA.filter((k) => st.fr.start(k) < st.fr.start(kB));
			const kA = before.length ? before[before.length - 1] : ksA[0];
			if (kA === undefined)
				throw new ApiError(A.label + " is not in the recorded part of this run (" + core.runNote(st) + ")");
			const cA = chain(st, kA);
			let c = 0;
			while (c < cA.length && c < cB.length && cA[c] === cB[c])
				c++;
			if (c) {
				cA.slice(c).reverse().forEach((k, j) => plan.push([k, j ? "returned to its caller" : "start"]));
				plan.push([cB[c - 1], "back in"]);
				cB.slice(c).forEach((k) => plan.push([k, how(k, 1)]));
			} else {
				// Different top-level calls: another task, or user mode between. A's
				// task when B's task first ran (its chain from A on, or whole), then
				// B's task's way there, then B's part.
				const tB = st.fr.start(cB[0]), taskB = st.fr.task(cB[0]), taskA = st.fr.task(kA);
				plan.push([kA, "start"]);
				if (taskA !== taskB) {
					const l = lead(st, taskB, tB), x = lastOfTask(st, l.length ? st.fr.start(l[0]) : tB, taskA);
					const cX = x >= 0 ? chain(st, x) : [], from = cX.indexOf(kA);
					(from >= 0 ? cX.slice(from + 1) : cX).forEach((k, j) => plan.push([k, from >= 0 || j ? "calls" : "then, in its task"]));
					l.forEach((k, j) => plan.push([k, j ? "calls" : "task switch: task " + taskB + " runs"]));
				} else if (u > 0)
					lead(st, taskB, tB).filter((k) => k !== kA).forEach((k, j) => plan.push([k, j ? "calls" : "then"]));
				cB.forEach((k, j) => plan.push([k, how(k, j, u > 0 ? "then, back from user mode" : "then")]));
			}
		}
		const hops = [];
		for (const [k, h] of plan.slice(0, 60))
			hops.push(await hop(st, k, h, signal));
		return { hops, more: plan.length > 60 ? plan.length - 60 : undefined };
	}

	async function staticPath(A, B, signal) {
		const g = graph(), from = (A.entries || []).map((p) => g.byEntry.get(p)).filter((x) => x !== undefined);
		const goal = new Set(B.entries || (B.phys !== undefined ? [((page.api.symbols.symbolAt(codeSyms(), B.phys)) || {}).paddr] : []));
		if (!from.length || !goal.size)
			return { note: "no static path: " + (!from.length ? A.label : B.label) + " is not a function of the build" };
		const prev = new Map(from.map((i) => [i, null])), queue = [...from];
		let end = -1;
		while (queue.length && end < 0) {
			const i = queue.shift();
			if (goal.has(g.list[i].paddr)) {
				end = i;
				break;
			}
			if (prev.size > 200000)
				break;
			for (const [pa, t] of g.out[i]) {
				const j = g.byEntry.get(t);
				if (j !== undefined && !prev.has(j)) {
					prev.set(j, [i, pa]);
					queue.push(j);
				}
			}
		}
		if (end < 0)
			return { note: "no path of direct calls from " + A.label + " to " + B.label + ": the way goes through a function pointer, " +
				"a new task (kernel_thread, an initcall), user mode or assembly; the recorded path shows it" };
		const hops = [];
		for (let i = end, n = 0; i !== null && n < 40; n++) {
			const p = prev.get(i), s = g.list[i], at = await where(s.paddr, signal), site = p ? await where(p[1], signal) : null;
			hops.unshift({ function: s.name, entry: hex(s.paddr), file: at ? at.file : undefined, line: at ? at.line : undefined,
				called_from: p ? hex(p[1]) + (site ? " " + site.text : "") : undefined });
			i = p ? p[0] : null;
		}
		return { hops };
	}

	async function callPath({ from, to, static: only = false } = {}, { signal } = {}) {
		const A = await endpoint(from), B = await endpoint(to);
		const out = { from: A.label, to: B.label, notes: [A.note, B.note].filter(Boolean) };
		if (!only)
			try {
				out.recorded = await recordedPath(A, B, signal);
			} catch (e) {
				if (e && e.name === "AbortError")
					throw e;
				out.recorded = { note: e.message };
			}
		out.static = await staticPath(A, B, signal).catch((e) => ({ note: e.message }));
		if (!out.notes.length)
			delete out.notes;
		return out;
	}

	function selectCall({ name, view = "timeline", nth = 1 } = {}) {
		const st = stepperOrWhy(), ks = framesOf(st, nodesNamed(st, String(name).trim())).filter((k) => !st.fr.cont(k));
		if (!ks.length)
			throw notRecorded(st, name);
		page.api.show.showTab("calls");
		const G = page.G;
		if (view === "tree") {
			page.graphView("tree");
			page.graphSearch(String(name).trim());
			return { tab: snap().tab, view: "tree", searched: name, calls: ks.length };
		}
		const k = ks[Math.max(0, Math.min(ks.length - 1, (nth | 0 || 1) - 1))];
		if (G.view !== "timeline")
			page.graphView("timeline");
		const s = st.fr.start(k), e = endOf(st, k), pad = Math.max(10, (e - s) * 0.15);
		Object.assign(G, { selected: k, selSwitch: -1, x0: s - pad, x1: e + pad, userMoved: true, follow: false, focus: -1, dirty: true });
		page.renderGraphInfo();
		const m = page.graphInfo().m;
		return { tab: snap().tab, view: "timeline", call: (nth | 0 || 1) + " of " + ks.length, step: rel(st, s), instructions: e - s,
			info: m ? (m.name || "") + (m.text || "") : undefined };
	}

	return { callers, callees, calls, callPath, selectCall };
}

// A path's hop as one line, and call_path's result as text (the chat's:
// 60 hops as JSON were cut at the tool result's 8,000 characters).
const hopLine = (h, i) => (i + 1) + ". " + (h.how ? "[" + h.how + "] " : "") + h.function + (h.file ? " " + h.file + ":" + h.line : "") +
	(h.called_from ? ", called from " + h.called_from : "") + (h.step !== undefined ? ", at instruction " + h.step : "") +
	(h.instructions !== undefined ? ", " + h.instructions + " instructions" : "") + (h.task ? ", task " + h.task : "");

function pathText(r) {
	const part = (title, p) => (!p ? "" : "\n" + title + (p.hops ? " (" + p.hops.length + " hops" + (p.more ? ", " + p.more + " more" : "") +
		"):\n" + p.hops.map(hopLine).join("\n") : ": " + p.note));
	return "from " + r.from + " to " + r.to + (r.notes ? "\nnote: " + r.notes.join("; ") : "") + part("recorded path", r.recorded) +
		part("static path over direct calls", r.static);
}

export { CALLS_API, makeCalls, hopLine, pathText };
