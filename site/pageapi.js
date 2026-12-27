// The page API (C2): what a program, the AI chat or run_js may ask the page
// and tell it to do, with structured results (README.md, "Page API"). Each
// entry goes through the page's own functions, the ones its buttons call
// (app.js hands them over: host.page), so the views follow: the Kernel
// menu's chooseKernel, Boot, the debugger's Step, Pause and Continue, the
// Source panel's edit overlay (srcedit.js srcOverlay.edit, which the editor
// and the list of edits show), Rebuild and boot (rebuild.jsx rbRun). The
// actions that take time wait for their end by default (a kernel booted, a
// rebuild done) and give up at a timeout. Errors are ApiError: the message
// says what was wrong and, where there are names to pick from, the closest
// ones.
//
// API describes every entry (kind, arguments with their types, what it
// does, an example); help() and describe() give it to whoever asks, and
// the chat's tools are made from it (chatpage.js): the same names, the
// same arguments. Loaded with the chat (chatbutton.js), not at boot.

class ApiError extends Error {
	constructor(message, suggestions = []) {
		super(message + (suggestions.length ? "; did you mean: " + suggestions.join(", ") + "?" : ""));
		this.name = "ApiError";
		this.suggestions = suggestions;
	}
}

const hex = (v) => "0x" + (v >>> 0).toString(16);
const stopped = () => new DOMException("stopped", "AbortError");

// ms of real time (setTimeout; performance.now is the machine's virtual
// clock, clock.js, which stands still while it is paused).
function sleep(ms, signal) {
	return new Promise((resolve, reject) => {
		if (signal && signal.aborted)
			return reject(stopped());
		const t = setTimeout(resolve, ms);
		if (signal)
			signal.addEventListener("abort", () => {
				clearTimeout(t);
				reject(stopped());
			}, { once: true });
	});
}

// cond() true within about ms (counted in sleeps of step ms).
async function until(cond, ms, signal, step = 100) {
	for (let waited = 0; ; waited += step) {
		if (cond())
			return true;
		if (waited >= ms)
			return false;
		await sleep(step, signal);
	}
}

// fn() until it is not { state: "loading" } (DWARF and source files load on
// first use), at most about ms.
async function settled(fn, ms, signal) {
	let r = fn();
	for (let waited = 0; r && r.state === "loading" && waited < ms; waited += 100) {
		await sleep(100, signal);
		r = fn();
	}
	return r;
}

function editDistance(a, b) {
	let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
	for (let i = 1; i <= a.length; i++) {
		const cur = [i];
		for (let j = 1; j <= b.length; j++)
			cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
		prev = cur;
	}
	return prev[b.length];
}

// The names of list closest to q: containing it first, then by edit
// distance (of the same length give or take a few), at most n.
function near(q, list, n = 5) {
	const w = String(q || "").toLowerCase().trim();
	if (!w)
		return [];
	const scored = [];
	for (const name of list) {
		const l = name.toLowerCase();
		let score;
		if (l.includes(w) || w.includes(l))
			score = Math.abs(l.length - w.length) / 100;
		else if (Math.abs(l.length - w.length) <= 3 && w.length <= 64) {
			const d = editDistance(w, l);
			if (d > Math.max(2, w.length / 3))
				continue;
			score = 1 + d;
		} else
			continue;
		scored.push([score, name]);
	}
	return scored.sort((x, y) => x[0] - y[0] || (x[1] < y[1] ? -1 : 1)).slice(0, n).map((x) => x[1]);
}

// The lines of a file closest to a text not found in it: the longest run of
// characters they share with it (a word of it at least), at most n.
function closestLines(text, lines, n = 3) {
	const w = String(text).trim().split("\n")[0].slice(0, 200).toLowerCase();
	const common = (l) => {
		let best = 0, prev = new Array(w.length + 1).fill(0);
		for (let i = 1; i <= l.length; i++) {
			const cur = [0];
			for (let j = 1; j <= w.length; j++) {
				cur[j] = l[i - 1] === w[j - 1] ? prev[j - 1] + 1 : 0;
				best = Math.max(best, cur[j]);
			}
			prev = cur;
		}
		return best;
	};
	return lines.map((l, i) => [common(l.slice(0, 300).toLowerCase()), i]).filter(([c]) => c >= Math.min(5, w.length))
		.sort((x, y) => y[0] - x[0] || x[1] - y[1]).slice(0, n).map(([, i]) => "line " + (i + 1) + ": " + lines[i].trim());
}

const TABS = ["machine", "memory", "page", "debugger", "calls", "source", "snapshots", "events", "quests", "settings", "about"];

// ---- the entries -------------------------------------------------------------

// args: name -> [type, description] (type: string, integer, number,
// boolean, or a list of strings: one of them).
const API = [
	{ name: "help", kind: "query", args: { name: ["string", "One entry's name, default all"] },
		does: "This list: every query and action with its arguments, what it does and an example.", example: "api.help()" },
	{ name: "state", tool: "machine_state", kind: "query", args: { screen: ["boolean", "Include the screen's text, default true"] },
		does: "The emulated machine now: the kernel, whether it runs, instructions executed, the registers, the function and C line " +
			"at EIP, and the text on its screen.", example: "await api.state({ screen: false })" },
	{ name: "screen", kind: "query", args: {}, does: "The text on the machine's screen.", example: "api.screen().text" },
	{ name: "kernels", tool: "list_kernels", kind: "query", args: { find: ["string", "Only those whose name or label contains this"] },
		does: "The kernels of the Kernel menu (their names are what select_kernel takes) and the one loaded.", example: "api.kernels()" },
	{ name: "selectKernel", tool: "select_kernel", kind: "action",
		args: { kernel: ["string", "A kernel's name from list_kernels, like hello or minified-linux"],
			wait: ["boolean", "Wait until it booted, default true"],
			until: ["string", "Also wait until the screen shows this text"], timeout: ["number", "Seconds to wait, default 90"] },
		required: ["kernel"], does: "Pick a kernel in the Kernel menu (Machine tab): it is loaded and booted, as by the user.",
		example: "await api.selectKernel({ kernel: \"minified-linux\", until: \"Still alive\" })" },
	{ name: "boot", tool: "boot", kind: "action",
		args: { wait: ["boolean", "Wait until it booted, default true"], until: ["string", "Also wait until the screen shows this text"],
			timeout: ["number", "Seconds to wait, default 90"] },
		does: "Press Boot (Machine tab): the loaded kernel boots again.", example: "await api.boot({ until: \"Hello\" })" },
	{ name: "step", tool: "step", kind: "action", args: { count: ["integer", "Instructions to execute, default 1"] },
		does: "Pause the machine if it runs and execute instructions one by one (the debugger's Step).", example: "await api.step({ count: 10 })" },
	{ name: "pause", tool: "pause", kind: "action", args: { screen: ["boolean", "Include the screen's text, default false"] },
		does: "Pause the machine (the debugger's Pause): where it stopped.", example: "await api.pause()" },
	{ name: "resume", tool: "resume", kind: "action", args: { wait: ["number", "Seconds to let it run before answering, default 0.2"] },
		does: "Let the machine run again (the debugger's Continue).", example: "await api.resume({ wait: 2 })" },
	{ name: "symbols", tool: "find_symbol", kind: "query",
		args: { name: ["string", "Part of a symbol's name"], address: ["string", "An address, hex like 0x100010 or decimal"],
			max: ["integer", "Most names listed, default 30"] },
		does: "The kernel's symbols: those whose name contains a text, or the one at an address (physical), with address, size and " +
			"C source line.", example: "await api.symbols({ name: \"hello_main\" })" },
	{ name: "readSource", tool: "read_source", kind: "query",
		args: { path: ["string", "File path as the debugger names it, like boot/hello.c or elo/init.nasm"],
			from: ["integer", "First line, default 1"], to: ["integer", "Last line, default from + 199"],
			find: ["string", "Without a path: list only the files whose PATH contains this (it does not search their text: grep_source does)"] },
		does: "The kernel's source as the page shows it (C, headers, assembly, nasm), with your edits: lines of a file, or without a " +
			"path the list of files.", example: "await api.readSource({ path: \"boot/hello.c\", from: 1, to: 40 })" },
	{ name: "grepSource", tool: "grep_source", kind: "query",
		args: { pattern: ["string", "Text to look for in the files' contents"], regex: ["boolean", "pattern is a regular expression"],
			path: ["string", "Only files whose path contains this, like init/ or .nasm"], max: ["integer", "Most lines listed, default 100"] },
		required: ["pattern"], does: "Search the contents of the kernel's source files (with your edits): matching lines with file and " +
			"line number.", example: "await api.grepSource({ pattern: \"Still alive\" })" },
	{ name: "edits", tool: "list_edits", kind: "query", args: { diff: ["boolean", "Include the edits as a patch (git diff), default false"] },
		does: "Your edits of the loaded kernel's source: the changed files.",
		example: "await api.edits()" },
	{ name: "edit", tool: "edit_source", kind: "action",
		args: { path: ["string", "File path, like boot/hello.c"], find: ["string", "Text to replace (must occur once unless all)"],
			replace: ["string", "Its replacement, default empty"], all: ["boolean", "Replace every occurrence of find"],
			line: ["integer", "Instead of find: the first line to replace"], end_line: ["integer", "The last line to replace, default line"],
			text: ["string", "With line: the new text of those lines (empty deletes them)"] },
		required: ["path"], does: "Edit a source file as the Source panel's editor does: kept as an edit of the loaded kernel, shown " +
			"in the editor and the Source tab's list, built by rebuild_and_boot.",
		example: "await api.edit({ path: \"boot/hello.c\", find: \"Still alive\", replace: \"Still here\" })" },
	{ name: "revertEdit", tool: "revert_edit", kind: "action", args: { path: ["string", "A changed file"] }, required: ["path"],
		does: "Undo the edits of a file (the Source tab's Revert).", example: "await api.revertEdit({ path: \"boot/hello.c\" })" },
	{ name: "buildStatus", tool: "build_status", kind: "query",
		args: { errors: ["boolean", "Include the compiler's messages of a failed build, default true"] },
		does: "Rebuild and boot's state: whether the loaded kernel can be rebuilt, a build running, its status line and errors.",
		example: "api.buildStatus()" },
	{ name: "rebuild", tool: "rebuild_and_boot", kind: "action",
		args: { wait: ["boolean", "Wait until it is built and booted, default true"], until: ["string", "Also wait until the screen " +
			"shows this text"], timeout: ["number", "Seconds to wait, default 600"] },
		does: "Rebuild and boot (Source tab): the loaded kernel built again in this browser with your edits, then booted. Gives the " +
			"final status, the compiler's errors if it failed, and the screen.", example: "await api.rebuild({ until: \"Still here\" })" },
	{ name: "waitFor", tool: "wait_for", kind: "action",
		args: { selector: ["string", "CSS selector, default body (the chat's panel left out)"], text: ["string", "Text the elements show"],
			gone: ["boolean", "Wait until it is not there any more"], timeout: ["number", "Seconds, default 10, at most 600"] },
		does: "Wait until an element (or a text in it) is there, or gone; use it instead of sleeping in run_js.",
		example: "await api.waitFor({ selector: \"#screen_container\", text: \"Still alive\", timeout: 30 })" },
	{ name: "openTab", tool: "open_tab", kind: "action", args: { tab: [TABS, "The tab"] }, required: ["tab"],
		does: "Show one of the page's tabs: " + TABS.join(", ") + ".", example: "api.openTab({ tab: \"source\" })" },
	{ name: "openSource", tool: "open_source", kind: "action", args: { path: ["string", "File path"], line: ["integer", "Line number"] },
		required: ["path"], does: "Open a source file in the page's Source panel, at a line (the user sees it).",
		example: "api.openSource({ path: \"boot/hello.c\", line: 30 })" },
];

const typeText = (t) => (Array.isArray(t) ? "one of " + t.join(", ") : t);

function describe() {
	return API.map((e) => ({ name: e.name, kind: e.kind, tool: e.tool || null, does: e.does, example: e.example,
		args: Object.entries(e.args).map(([k, [t, d]]) => ({ name: k, type: typeText(t), required: (e.required || []).includes(k),
			about: d })) }));
}

function help({ name } = {}) {
	const list = describe().filter((e) => !name || e.name === name);
	if (!list.length)
		throw new ApiError("no entry " + name, near(name, API.map((e) => e.name)));
	return list.map((e) => e.name + "(" + e.args.map((a) => a.name + (a.required ? "" : "?") + ": " + a.type).join(", ") + ") [" +
		e.kind + "]: " + e.does + " Example: " + e.example).join("\n");
}

// ---- the machine ------------------------------------------------------------

function makePageApi(page) {
	const snap = () => page.state.getSnapshot();
	const symList = () => {
		const s = snap().symbols;
		return s && Array.isArray(s.symbols) ? s.symbols : [];
	};

	async function lineAt(pa, signal) {
		const r = await settled(() => page.api.symbols.dbgFrames(pa), 3000, signal);
		if (!r || r.state !== "ok")
			return r && r.why ? "(" + r.why + ")" : "(no line information)";
		return r.frames.map((f) => (f.func ? f.func + " at " : "") + f.file + ":" + f.line).join(", inlined into ");
	}

	function symbolText(a) {
		const s = page.api.symbols.symbolAt(symList(), a);
		return s ? s.name + (a > s.paddr ? "+" + hex(a - s.paddr) : "") : "";
	}

	function screen() {
		const scr = document.getElementById("screen_container");
		return { text: scr ? scr.innerText.replace(/\s+$/gm, "").trim().slice(-3000) : "" };
	}

	async function state({ screen: withScreen = true } = {}, { signal } = {}) {
		const s = snap(), st = s.stepper;
		const out = { kernel: s.image ? s.image.name : null, powered_on: !!s.booted, run_state: s.runState, ram_mib: s.emuRam / 1048576,
			tab: s.tab, loading: !!page.loading() };
		if (st) {
			const r = st.regs(), pa = st.nextPhys();
			out.instructions = st.steps;
			out.registers = Object.fromEntries(["eip", "esp", "ebp", "eax", "ebx", "ecx", "edx", "esi", "edi", "eflags", "cr0", "cr3"]
				.map((k) => [k, hex(r[k])]));
			Object.assign(out.registers, { cs: hex(r.cs), ds: hex(r.ds), ss: hex(r.ss), cpl: r.cpl, halted: r.hlt });
			out.eip_physical = pa < 0 ? "unmapped" : hex(pa);
			if (pa >= 0) {
				out.function_at_eip = symbolText(pa) || "(no symbol)";
				out.source_at_eip = await lineAt(pa, signal);
			}
		} else
			out.debugger = s.emulator ? "off: " + (s.wasmPatchError || "it did not start") : "no machine runs";
		if (withScreen && document.getElementById("screen_container"))
			out.screen = screen().text;
		return out;
	}

	function kernels({ find = "" } = {}) {
		const s = snap(), q = String(find).toLowerCase();
		return { loaded: s.image ? s.image.name : null, kernels: (s.kernels || []).map((k) => ({ name: k.name, label: k.label || "" }))
			.filter((k) => (k.name + " " + k.label).toLowerCase().includes(q)) };
	}

	// Until the kernel shown has booted (booted is a new object at each boot,
	// boot.js), then until the screen shows text.
	async function booted(test, { until: text, timeout = 90 }, signal, what) {
		const ms = Math.min(Math.max(1, Number(timeout) || 90), 1200) * 1000;
		if (!await until(() => { const s = snap(); return !page.loading() && s.booted && test(s); }, ms, signal))
			throw new ApiError(what + " did not boot within " + ms / 1000 + " s (now: " + (snap().image ? snap().image.name : "no kernel") +
				", " + snap().runState + ")");
		if (text && !await until(() => screen().text.includes(text), ms, signal))
			throw new ApiError("booted, but the screen did not show " + JSON.stringify(text) + " within " + ms / 1000 + " s; it shows: " +
				screen().text.slice(-300));
		const s = snap();
		return { kernel: s.image.name, booted: true, run_state: s.runState, screen: screen().text };
	}

	async function selectKernel({ kernel, wait = true, until: text, timeout } = {}, { signal } = {}) {
		const names = (snap().kernels || []).map((k) => k.name);
		if (!names.includes(kernel))
			throw new ApiError("no kernel " + JSON.stringify(kernel) + " in the Kernel menu (it has " + names.join(", ") + ")",
				near(kernel, names, 3));
		const before = snap().booted;
		page.chooseKernel(kernel);
		if (!wait)
			return { kernel, booting: true };
		return booted((s) => s.booted !== before && s.image && s.image.name === kernel && s.booted.image === s.image, { until: text, timeout },
			signal, kernel);
	}

	async function boot({ wait = true, until: text, timeout } = {}, { signal } = {}) {
		if (!snap().image && !(snap().kernels || []).length)
			throw new ApiError("no kernel to boot: pick one with select_kernel");
		const before = snap().booted;
		page.bootPressed();
		if (!wait)
			return { booting: true };
		return booted((s) => s.booted !== before, { until: text, timeout }, signal, "the kernel");
	}

	async function where(signal) {
		const s = await state({ screen: false }, { signal });
		return { run_state: s.run_state, instructions: s.instructions, eip: s.registers && s.registers.eip,
			function_at_eip: s.function_at_eip, source_at_eip: s.source_at_eip, debugger: s.debugger };
	}

	async function step({ count = 1 } = {}, { signal } = {}) {
		if (!snap().stepper)
			throw new ApiError("no debugger to step with: " + ((await state({ screen: false })).debugger || "no machine"));
		await page.doStep(Math.max(1, Math.min(1e7, count | 0 || 1)));
		return where(signal);
	}

	async function pause({ screen: withScreen = false } = {}, { signal } = {}) {
		await page.machPause();
		const out = await where(signal);
		if (withScreen)
			out.screen = screen().text;
		return out;
	}

	async function resume({ wait = 0.2 } = {}, { signal } = {}) {
		page.machContinue();
		await sleep(Math.min(Math.max(0, Number(wait) || 0), 600) * 1000, signal);
		return { run_state: snap().runState };
	}

	// ---- symbols and source ---------------------------------------------------

	function parseAddr(t) {
		const v = /^0x[0-9a-f]+$/i.test(t) ? parseInt(t, 16) : /^\d+$/.test(t) ? Number(t) : NaN;
		if (!Number.isFinite(v))
			throw new ApiError("not an address: " + t + " (hex like 0x100010, or decimal)");
		return v;
	}

	async function symbols({ name, address, max = 30 } = {}, { signal } = {}) {
		const list = symList();
		if (!list.length)
			throw new ApiError("this kernel has no symbols loaded");
		if (address !== undefined && address !== "") {
			const a = parseAddr(String(address).trim());
			const s = page.api.symbols.symbolAt(list, a);
			if (!s)
				return "no symbol with a size contains " + hex(a);
			return { name: s.name, address: hex(s.paddr), size: s.size, offset: hex(a - s.paddr), type: s.type,
				source: await lineAt(a, signal) };
		}
		const q = String(name || "").toLowerCase();
		const hits = list.filter((s) => s.name.toLowerCase().includes(q));
		hits.sort((x, y) => (x.name.toLowerCase() === q ? -1 : 0) - (y.name.toLowerCase() === q ? -1 : 0));
		const rows = [];
		for (const s of hits.slice(0, Math.max(1, Math.min(200, max | 0 || 30))))
			rows.push({ name: s.name, address: hex(s.paddr), size: s.size, type: s.type, source: rows.length < 5 ?
				await lineAt(s.paddr, signal) : undefined });
		const out = { matches: hits.length, symbols: rows };
		if (!hits.length)
			out.note = "no symbol of " + (snap().image ? snap().image.name : "this kernel") + " contains " + JSON.stringify(name) +
				" (it may be compiled out of this kernel); closest: " + (near(name, list.map((s) => s.name), 8).join(", ") || "none");
		return out;
	}

	const files = () => {
		const src = page.srcInfo();
		return src.have ? [...src.have] : [];
	};

	// A file's text with the edits (srcOverlay), else as shipped.
	async function textOf(path, signal) {
		const edited = page.srcOverlay.paths().includes(path);
		if (edited) {
			const t = await page.srcOverlay.read(path);
			return t === null ? null : t.split("\n");
		}
		const f = await settled(() => page.srcFile(String(path)), 10000, signal);
		if (f.state === "loading")
			throw new ApiError(path + " is still loading: try again");
		if (f.state !== "ok") {
			const base = String(path).split("/").pop();
			const like = files().filter((x) => x.endsWith("/" + base) || x === base);
			throw new ApiError(f.why, (like.length ? like : near(path, files())).slice(0, 8));
		}
		return f.lines;
	}

	async function readSource({ path, from = 1, to, find } = {}, { signal } = {}) {
		const src = page.srcInfo();
		if (!path) {
			if (!src.have)
				throw new ApiError("no source list for this kernel: " + (src.why || "not loaded yet"));
			const q = String(find || "").toLowerCase(), list = files().filter((f) => f.toLowerCase().includes(q));
			return { find: find || "", count: list.length, files: list.slice(0, 300), more: list.length > 300 };
		}
		const lines = await textOf(String(path), signal);
		if (lines === null)
			throw new ApiError(path + " is deleted by your edits");
		const a = Math.max(1, from | 0), b = Math.min(lines.length, Math.max(a, to | 0 || a + 199), a + 399);
		return { path, from: a, to: b, total: lines.length, lines: lines.slice(a - 1, b) };
	}

	async function grepSource({ pattern, regex = false, path = "", max = 100 } = {}, { signal } = {}) {
		if (!pattern)
			throw new ApiError("grep_source needs a pattern");
		let re;
		try {
			re = new RegExp(regex ? String(pattern) : String(pattern).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "i");
		} catch (e) {
			throw new ApiError("not a regular expression: " + e.message);
		}
		const all = [...new Set([...files(), ...page.srcOverlay.paths()])].filter((f) => f.toLowerCase().includes(String(path).toLowerCase()));
		if (!all.length)
			throw new ApiError(path ? "no source file's path contains " + JSON.stringify(path) : "no source files for this kernel");
		const limit = Math.max(1, Math.min(1000, max | 0 || 100)), read = all.slice(0, 400), hits = [];
		let searched = 0;
		for (const f of read) {
			let lines;
			try {
				lines = await textOf(f, signal);
			} catch (e) {
				if (e && e.name === "AbortError")
					throw e;
				continue;
			}
			searched++;
			(lines || []).forEach((l, i) => {
				if (hits.length < limit && re.test(l))
					hits.push({ path: f, line: i + 1, text: l.slice(0, 300) });
			});
			if (hits.length >= limit)
				break;
		}
		return { pattern, files: all.length, searched, matches: hits,
			note: all.length > read.length ? "only the first " + read.length + " files searched: narrow it with path" : undefined };
	}

	// ---- edits and the rebuild ------------------------------------------------

	function edits({ diff = false } = {}) {
		const out = { kernel: snap().image ? snap().image.name : null, files: page.srcOverlay.paths() };
		if (diff)
			out.patch = page.srcOverlay.patch().slice(0, 20000);
		return out;
	}

	async function edit({ path, find, replace = "", all = false, line, end_line: endLine, text } = {}, { signal } = {}) {
		if (!path)
			throw new ApiError("edit_source needs a path");
		const lines = await textOf(String(path), signal);
		if (lines === null)
			throw new ApiError(path + " is deleted by your edits");
		const cur = lines.join("\n");
		let next, first, last;
		if (find !== undefined && find !== "") {
			const f = String(find), n = cur.split(f).length - 1;
			if (!n) {
				throw new ApiError("the text to find is not in " + path, closestLines(f, lines));
			}
			if (n > 1 && !all)
				throw new ApiError(JSON.stringify(f) + " occurs " + n + " times in " + path + ": give more of the text around it, or all: true");
			next = all ? cur.split(f).join(String(replace)) : cur.replace(f, () => String(replace));
			first = cur.slice(0, cur.indexOf(f)).split("\n").length;
			last = first + String(replace).split("\n").length - 1;
		} else if (line) {
			const a = line | 0, b = endLine ? endLine | 0 : a;
			if (a < 1 || b < a || b > lines.length)
				throw new ApiError("lines " + a + "-" + b + " are not in " + path + " (it has " + lines.length + ")");
			const put = text === undefined || text === "" ? [] : String(text).split("\n");
			next = [...lines.slice(0, a - 1), ...put, ...lines.slice(b)].join("\n");
			first = a;
			last = a + Math.max(put.length, 1) - 1;
		} else
			throw new ApiError("edit_source needs find (and replace) or line (and text)");
		await page.srcOverlay.edit(String(path), next);
		const now = next.split("\n"), a = Math.max(1, first - 2), b = Math.min(now.length, last + 2);
		return { path, changed: [first, last], lines: now.slice(a - 1, b).map((l, i) => String(a + i).padStart(5) + "  " + l).join("\n"),
			edits: page.srcOverlay.paths() };
	}

	async function revertEdit({ path } = {}) {
		const list = page.srcOverlay.paths();
		if (!list.includes(path))
			throw new ApiError(path + " has no edits (" + (list.length ? "changed: " + list.join(", ") : "nothing is changed") + ")",
				near(path, list, 3));
		await page.srcOverlay.revert(path);
		return edits();
	}

	function buildStatus({ errors = true } = {}) {
		const rb = page.rb();
		// A header the build kit does not have: the kit holds only the files the
		// shipped build read (kbuild's deps), so an #include of another fails.
		const missing = [...new Set([...String(rb.errors || "").matchAll(/^(\S+?):\d+:\d+: fatal error: '([^']+)' file not found/gm)]
			.map((m) => m[2] + " (included by " + m[1] + ")"))];
		return { kernel: snap().image ? snap().image.name : null, can: rb.can.ok, why: rb.can.ok ? undefined : rb.can.why, busy: rb.busy,
			state: rb.state || "", status: rb.status, errors: errors && rb.errors ? String(rb.errors).slice(0, 4000) : undefined,
			missing_headers: missing.length ? missing : undefined,
			note: missing.length ? "not in the build kit: it has only the files the shipped build read, so include only headers the file " +
				"already includes (or that another file of this kernel includes), or declare what you need in the file itself" : undefined,
			edits: page.srcOverlay.paths() };
	}

	async function rebuild({ wait = true, until: text, timeout = 600 } = {}, { signal } = {}) {
		const rb = page.rb();
		if (!rb.can.ok)
			throw new ApiError("Rebuild and boot cannot run: " + rb.can.why);
		const run = page.rebuild();
		if (!wait)
			return buildStatus();
		const ms = Math.min(Math.max(1, Number(timeout) || 600), 3600) * 1000;
		await sleep(50, signal);
		if (!await until(() => !rb.busy && (rb.state === "done" || rb.state === "failed"), ms, signal, 250))
			throw new ApiError("the rebuild did not end within " + ms / 1000 + " s: " + rb.status);
		await Promise.race([run, sleep(5000, signal)]);
		const out = buildStatus();
		if (rb.state === "done") {
			await until(() => !page.loading() && snap().booted && snap().booted.image === snap().image, 30000, signal);
			if (text && !await until(() => screen().text.includes(text), ms, signal))
				out.note = "the screen did not show " + JSON.stringify(text);
			out.screen = screen().text;
		}
		return out;
	}

	// ---- the page -------------------------------------------------------------

	function matched(selector) {
		let list;
		try {
			list = [...document.querySelectorAll(selector || "body")];
		} catch (e) {
			throw new ApiError("not a CSS selector the browser takes: " + selector);
		}
		return list.filter((el) => !el.closest("#chat_root") || String(selector).includes("chat"));
	}

	const bodyText = (el) => (el === document.body ? [...el.children].filter((k) => k.id !== "chat_root").map((k) => k.innerText)
		.join("\n") : el.innerText) || "";

	async function waitFor({ selector = "body", text, gone = false, timeout = 10 } = {}, { signal } = {}) {
		const ms = Math.min(Math.max(0.1, Number(timeout) || 10), 600) * 1000;
		const there = () => {
			const els = matched(selector);
			return text ? els.some((el) => bodyText(el).includes(String(text))) : els.length > 0;
		};
		let waited = 0;
		const ok = await until(() => there() !== !!gone || (waited += 100, false), ms, signal);
		if (!ok) {
			const els = matched(selector);
			throw new ApiError((text ? JSON.stringify(text) + (gone ? " still in " : " not in ") : (gone ? "still " : "nothing matches ")) +
				selector + " after " + ms / 1000 + " s" + (els.length ? "; it shows: " + bodyText(els[0]).trim().slice(-300) : ""));
		}
		return { selector, text, gone: !!gone, waited_s: waited / 1000 };
	}

	function openTab({ tab } = {}) {
		if (!TABS.includes(tab))
			throw new ApiError("no tab " + tab + "; the tabs: " + TABS.join(", "), near(tab, TABS, 2));
		page.api.show.showTab(tab);
		return { tab: snap().tab };
	}

	function openSource({ path, line } = {}) {
		if (line)
			page.openSourceLine(String(path), line | 0);
		else
			page.openSourceFile(String(path));
		return { path, line: line ? line | 0 : null };
	}

	const api = { help, describe, state, screen, kernels, selectKernel, boot, step, pause, resume, symbols, readSource, grepSource, edits,
		edit, revertEdit, buildStatus, rebuild, waitFor, openTab, openSource };
	return Object.freeze(api);
}

export { API, ApiError, TABS, makePageApi, near, help, describe };
