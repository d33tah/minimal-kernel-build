// The AI chat's tools on the machine and the debugger (C2): the machine's
// state, symbols, the C source, and opening a tab or a source file
// (README.md, "AI chat"). They read the page's store and API that app.js
// hands to the chat (chatbutton.js, host.page): the same objects the page's
// own views read, not a copy. chattools.js has the DOM tools and the list.

class ToolError extends Error {}

const str = (description) => ({ type: "string", description });
const int = (description) => ({ type: "integer", description });
const TABS = ["machine", "memory", "page", "debugger", "calls", "source", "snapshots", "events", "quests", "settings", "about"];

const PAGE_TOOLS = [
	{ name: "machine_state", description: "The emulated machine now: the kernel, whether it runs, instructions executed, the " +
		"registers, the function and C line at EIP, and the text on its screen.",
	parameters: { type: "object", properties: { screen: { type: "boolean", description: "Include the screen's text, default true" } } } },
	{ name: "find_symbol", description: "The kernel's symbols: those whose name contains a text, or the one at an address " +
		"(physical, hex like 0x100010), with address, size and C source line.",
	parameters: { type: "object", properties: { name: str("Part of a symbol's name"), address: str("An address, hex or decimal"),
		max: int("Most names listed, default 30") } } },
	{ name: "read_source", description: "The kernel's C source the page shows: lines of a file (path as the debugger names it, " +
		"like boot/hello.c), or without a path the list of files (those containing find).",
	parameters: { type: "object", properties: { path: str("File path"), from: int("First line, default 1"),
		to: int("Last line, default from + 199"), find: str("Without a path: only files whose path contains this") } } },
	{ name: "open_tab", description: "Show one of the page's tabs: " + TABS.join(", ") + ".",
		parameters: { type: "object", properties: { tab: { type: "string", enum: TABS, description: "The tab" } }, required: ["tab"] } },
	{ name: "open_source", description: "Open a C file in the page's Source panel, at a line (the user sees it).",
		parameters: { type: "object", properties: { path: str("File path"), line: int("Line number") }, required: ["path"] } },
];

const hex = (v) => "0x" + (v >>> 0).toString(16);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// fn() until it is not { state: "loading" } (DWARF and source files load on
// first use), at most about ms. Counted in sleeps: performance.now is the
// machine's virtual clock (clock.js), which stands still while it is paused.
async function settled(fn, ms) {
	let r = fn();
	for (let waited = 0; r && r.state === "loading" && waited < ms; waited += 100) {
		await sleep(100);
		r = fn();
	}
	return r;
}

async function lineAt(page, pa) {
	const r = await settled(() => page.api.symbols.dbgFrames(pa), 3000);
	if (!r || r.state !== "ok")
		return r && r.why ? "(" + r.why + ")" : "(no line information)";
	return r.frames.map((f) => (f.func ? f.func + " at " : "") + f.file + ":" + f.line).join(", inlined into ");
}

const symList = (page) => {
	const s = page.state.getSnapshot().symbols;
	return s && Array.isArray(s.symbols) ? s.symbols : [];
};

function symbolText(page, a) {
	const s = page.api.symbols.symbolAt(symList(page), a);
	return s ? s.name + (a > s.paddr ? "+" + hex(a - s.paddr) : "") : "";
}

async function machineState({ screen = true }, page) {
	const s = page.state.getSnapshot(), st = s.stepper;
	const out = { kernel: s.image ? s.image.name : null, powered_on: !!s.booted, run_state: s.runState, ram_mib: s.emuRam / 1048576,
		tab: s.tab };
	if (st) {
		const r = st.regs(), pa = st.nextPhys();
		out.instructions = st.steps;
		out.registers = Object.fromEntries(["eip", "esp", "ebp", "eax", "ebx", "ecx", "edx", "esi", "edi", "eflags", "cr0", "cr3"]
			.map((k) => [k, hex(r[k])]));
		Object.assign(out.registers, { cs: hex(r.cs), ds: hex(r.ds), ss: hex(r.ss), cpl: r.cpl, halted: r.hlt });
		out.eip_physical = pa < 0 ? "unmapped" : hex(pa);
		if (pa >= 0) {
			out.function_at_eip = symbolText(page, pa) || "(no symbol)";
			out.source_at_eip = await lineAt(page, pa);
		}
	} else
		out.debugger = s.emulator ? "off: " + (s.wasmPatchError || "it did not start") : "no machine runs";
	const scr = document.getElementById("screen_container");
	if (screen && scr)
		out.screen = scr.innerText.replace(/\s+$/gm, "").trim().slice(-3000);
	return JSON.stringify(out, null, 1);
}

function parseAddr(t) {
	const v = /^0x[0-9a-f]+$/i.test(t) ? parseInt(t, 16) : /^\d+$/.test(t) ? Number(t) : NaN;
	if (!Number.isFinite(v))
		throw new ToolError("not an address: " + t + " (hex like 0x100010, or decimal)");
	return v;
}

async function findSymbol({ name, address, max = 30 }, page) {
	const list = symList(page);
	if (!list.length)
		throw new ToolError("this kernel has no symbols loaded");
	if (address !== undefined && address !== "") {
		const a = parseAddr(String(address).trim());
		const s = page.api.symbols.symbolAt(list, a);
		if (!s)
			return "no symbol with a size contains " + hex(a);
		return JSON.stringify({ name: s.name, address: hex(s.paddr), size: s.size, offset: hex(a - s.paddr), type: s.type,
			source: await lineAt(page, a) });
	}
	const q = String(name || "").toLowerCase();
	const hits = list.filter((s) => s.name.toLowerCase().includes(q));
	hits.sort((x, y) => (x.name.toLowerCase() === q ? -1 : 0) - (y.name.toLowerCase() === q ? -1 : 0));
	const rows = [];
	for (const s of hits.slice(0, Math.max(1, Math.min(200, max | 0 || 30))))
		rows.push({ name: s.name, address: hex(s.paddr), size: s.size, type: s.type, source: rows.length < 5 ? await lineAt(page, s.paddr) :
			undefined });
	return JSON.stringify({ matches: hits.length, symbols: rows });
}

async function readSource({ path, from = 1, to, find }, page) {
	const src = page.srcInfo();
	if (!path) {
		if (!src.have)
			throw new ToolError("no C source list for this kernel: " + (src.why || "not loaded yet"));
		const q = String(find || "").toLowerCase(), files = [...src.have].filter((f) => f.toLowerCase().includes(q));
		return files.length + " files" + (q ? " containing " + JSON.stringify(find) : "") + ":\n" + files.slice(0, 300).join("\n") +
			(files.length > 300 ? "\n..." : "");
	}
	const f = await settled(() => page.srcFile(String(path)), 10000);
	if (f.state === "loading")
		throw new ToolError(path + " is still loading: try again");
	if (f.state !== "ok") {
		const base = String(path).split("/").pop();
		const like = src.have ? [...src.have].filter((x) => x.endsWith("/" + base) || x === base).slice(0, 10) : [];
		throw new ToolError(f.why + (like.length ? "; files of that name: " + like.join(", ") : ""));
	}
	const a = Math.max(1, from | 0), b = Math.min(f.lines.length, Math.max(a, to | 0 || a + 199), a + 399);
	const lines = f.lines.slice(a - 1, b).map((t, i) => String(a + i).padStart(5) + "  " + t);
	return path + ", lines " + a + "-" + b + " of " + f.lines.length + ":\n" + lines.join("\n");
}

function openTab({ tab }, page) {
	if (!TABS.includes(tab))
		throw new ToolError("no tab " + tab + "; the tabs: " + TABS.join(", "));
	page.api.show.showTab(tab);
	return "showing the " + page.state.getSnapshot().tab + " tab";
}

function openSource({ path, line }, page) {
	if (line)
		page.openSourceLine(String(path), line | 0);
	else
		page.openSourceFile(String(path));
	return "opened " + path + (line ? " at line " + line : "") + " in the Source panel";
}

const RUN = { machine_state: machineState, find_symbol: findSymbol, read_source: readSource, open_tab: openTab, open_source: openSource };

// One of PAGE_TOOLS (chattools.js runTool checks the name): its result text.
function runPageTool(name, args, host) {
	return RUN[name](args, host.page);
}

export { PAGE_TOOLS, runPageTool, ToolError };
