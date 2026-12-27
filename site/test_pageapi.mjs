// The page API's contract without a browser (C2, pageapi.js): every entry
// described (kind, typed arguments, an example) and implemented, the chat's
// tools made from it, and each query and action against a fake page: what
// it calls of the page (the UI's functions), what it returns, its errors
// and their suggestions. The real page: suite chattools (api case) and
// chatbuild (edit, rebuild and boot).
// Usage: node site/test_pageapi.mjs
import assert from "node:assert/strict";
import { API, ApiError, makePageApi, near, help, describe } from "./pageapi.js";
import { PAGE_TOOLS } from "./chatpage.js";

// ---- the description ---------------------------------------------------------
const TYPES = new Set(["string", "integer", "number", "boolean"]);
const names = API.map((e) => e.name);
assert.equal(new Set(names).size, names.length, "one entry per name");
for (const e of API) {
	assert.ok(["query", "action"].includes(e.kind) && e.does && e.example.includes("api." + e.name), e.name + ": kind, what, example");
	for (const [k, [t, d]] of Object.entries(e.args))
		assert.ok((TYPES.has(t) || Array.isArray(t)) && d, e.name + "." + k + ": a type and a description");
	for (const k of e.required || [])
		assert.ok(k in e.args, e.name + ": required " + k + " is an argument");
}
assert.deepEqual(describe().map((e) => e.name), names);
assert.match(help({ name: "edit" }), /^edit\(path: string, find\?: string, .* \[action\]: Edit a source file .* Example: await api\.edit/);
assert.equal(help().split("\n").length, API.length);
assert.throws(() => help({ name: "rebuld" }), /no entry rebuld; did you mean: rebuild\?/);
const tooled = API.filter((e) => e.tool);
assert.deepEqual(PAGE_TOOLS.map((t) => t.name), tooled.map((e) => e.tool), "a tool per entry with a tool name");
for (const t of PAGE_TOOLS)
	assert.ok(Object.keys(t.parameters.properties).length > 0, t.name + ": a parameter (Gemini refuses an object without)");
assert.deepEqual(PAGE_TOOLS.find((t) => t.name === "open_tab").parameters.properties.tab.enum.slice(0, 2), ["machine", "memory"]);
assert.match(PAGE_TOOLS.find((t) => t.name === "read_source").parameters.properties.find.description, /PATH contains .* does not search/);

// ---- near --------------------------------------------------------------------
assert.deepEqual(near("minified", ["hello", "minified-linux", "minified-linux-os", "debian-6.1-686"]), ["minified-linux", "minified-linux-os"]);
assert.deepEqual(near("helo", ["hello", "hello-os", "debian"]), ["hello"]);
assert.deepEqual(near("printk", ["_printk", "vprintk_emit", "putchar"]), ["_printk", "vprintk_emit"]);
assert.deepEqual(near("", ["a"]), []);

// ---- a fake page ---------------------------------------------------------------
// eslint-disable-next-line no-restricted-syntax -- Node has no document: the screen's element, faked
globalThis.document = { getElementById: (id) => (id === "screen_container" ? { innerText: fake.screen } : id === "panel_" + snapshot.tab &&
	snapshot.tab !== "about" ? { hidden: false, getClientRects: () => [1] } : null), querySelectorAll: () => [] };
// eslint-disable-next-line no-restricted-syntax -- and the style the panel is shown with
globalThis.getComputedStyle = () => ({ visibility: "visible" });
const HELLO = ["/* hello */", "void hello_main(void)", "{", "\tput_line(0, \"Hello, World!\");", "\tput_line(1, \"Still alive\");", "}"];
const fake = { screen: "SeaBIOS\nHello, World!\nStill alive", calls: [], edits: new Map(), loadingLeft: 0 };
const snapshot = { kernels: [{ name: "hello", label: "hello (-O0)" }, { name: "minified-linux", label: "minified Linux" }], image: null,
	booted: null, runState: "paused", emuRam: 2097152, tab: "machine", stepper: null, emulator: null, emuReady: true,
	symbols: { symbols: [{ name: "hello_main", paddr: 0x100010, size: 81, type: "T" }, { name: "put_line", paddr: 0x100070, size: 40, type: "t" }] } };
const bootAs = (name) => {
	snapshot.image = { name };
	snapshot.booted = { image: snapshot.image };
};
const RB = { can: { ok: true }, busy: false, state: "", status: "Rebuild and boot builds hello.", errors: null };
const page = {
	state: { getSnapshot: () => snapshot },
	api: { symbols: { symbolAt: (list, a) => list.find((s) => a >= s.paddr && a < s.paddr + s.size) || null,
		dbgFrames: () => ({ state: "ok", frames: [{ func: "hello_main", file: "boot/hello.c", line: 4 }] }) },
	show: { showTab: (t) => { snapshot.tab = t; } } },
	srcFile: (p) => (p === "boot/hello.c" ? { state: "ok", lines: HELLO } : p === "elo/init.nasm" ? { state: "ok", lines: ["db 'Still alive'"] } :
		{ state: "none", why: p + ": not shipped" }),
	srcInfo: () => ({ have: new Set(["boot/hello.c", "elo/init.nasm", "include/hello.h"]) }),
	openSourceFile: (p) => fake.calls.push(["openSourceFile", p]),
	openSourceLine: (p, l) => fake.calls.push(["openSourceLine", p, l]),
	chooseKernel: (name) => {
		fake.calls.push(["chooseKernel", name]);
		fake.loadingLeft = 3;
		setTimeout(() => bootAs(name), 150);
	},
	bootPressed: () => {
		fake.calls.push(["bootPressed"]);
		setTimeout(() => bootAs(snapshot.image.name), 100);
	},
	loading: () => fake.loadingLeft > 0 && fake.loadingLeft-- > 0,
	doStep: async (n) => fake.calls.push(["doStep", n]),
	machPause: async () => fake.calls.push(["machPause"]),
	machContinue: () => {
		fake.calls.push(["machContinue"]);
		snapshot.runState = "jit";
	},
	srcOverlay: {
		paths: () => [...fake.edits.keys()].sort(),
		read: async (p) => fake.edits.get(p),
		edit: async (p, t) => {
			fake.calls.push(["edit", p]);
			fake.edits.set(p, t);
		},
		revert: async (p) => fake.edits.delete(p),
		patch: () => [...fake.edits.keys()].map((p) => "--- a/" + p + "\n").join(""),
	},
	rebuild: async () => {
		fake.calls.push(["rebuild"]);
		RB.busy = true;
		RB.state = "running";
		await new Promise((r) => setTimeout(r, 300));
		RB.busy = false;
		if (fake.edits.get("boot/hello.c").includes("syntax error")) {
			RB.state = "failed";
			RB.status = "Not built: clang failed (its messages below).";
			RB.errors = "boot/hello.c:5:2: error: expected expression";
			return;
		}
		RB.state = "done";
		RB.status = "Rebuilt and booted.";
		bootAs("hello (rebuilt here)");
		fake.screen = "Hello, World!\nStill here";
	},
	rb: () => RB,
};
const api = makePageApi(page);
assert.ok(Object.isFrozen(api));
assert.deepEqual(Object.keys(api).sort(), [...names, "describe"].sort(), "every entry implemented");

// Queries.
assert.deepEqual(api.kernels(), { loaded: null, kernels: [{ name: "hello", label: "hello (-O0)" }, { name: "minified-linux", label: "minified Linux" }] });
assert.deepEqual(api.kernels({ find: "minified" }).kernels.map((k) => k.name), ["minified-linux"]);
assert.equal(api.screen().text, "SeaBIOS\nHello, World!\nStill alive");
const st0 = await api.state();
assert.equal(st0.debugger, "no machine runs");
assert.equal(st0.running, false, "C2b: running or the registers, always");
assert.match(st0.machine, /^none: boot a kernel/);
assert.equal(st0.screen, fake.screen);
assert.deepEqual(await api.readSource({ find: ".nasm" }), { find: ".nasm", count: 1, files: ["elo/init.nasm"], more: false });
assert.deepEqual(await api.readSource({ path: "boot/hello.c", from: 4, to: 5 }), { path: "boot/hello.c", from: 4, to: 5, total: 6,
	lines: HELLO.slice(3, 5) });
// C2b item 12: with a path, find is a text in the file; a miss says so.
const found = await api.readSource({ path: "boot/hello.c", find: "still ALIVE" });
assert.deepEqual([found.found_at, found.from, found.lines.at(-1)], [5, 1, "}"]);
await assert.rejects(api.readSource({ path: "boot/hello.c", find: "Still alve", from: 2 }),
	/"Still alve" is not in boot\/hello\.c from line 2 \(6 lines\); did you mean: line 5: put_line\(1, "Still alive"\);\?/);
await assert.rejects(api.readSource({ path: "boot/helo.c" }), (e) => e instanceof ApiError && /not shipped; did you mean: boot\/hello\.c/.test(e.message));
const g = await api.grepSource({ pattern: "still ALIVE" });
assert.deepEqual(g.matches, [{ path: "boot/hello.c", line: 5, text: "\tput_line(1, \"Still alive\");" },
	{ path: "elo/init.nasm", line: 1, text: "db 'Still alive'" }], "contents, any case, non-C files too");
assert.equal(g.searched, 2, "include/hello.h is not shipped: skipped");
assert.deepEqual((await api.grepSource({ pattern: "put_line\\(\\d", regex: true, path: ".c" })).matches.map((m) => m.line), [4, 5]);
await assert.rejects(api.grepSource({ pattern: "(", regex: true }), /not a regular expression/);
// C2b item 10: a plain text that looks like a regular expression is said to.
const reLike = await api.grepSource({ pattern: "put_line.*Still" });
assert.deepEqual([reLike.matches.length, reLike.case_insensitive], [0, true]);
assert.match(reLike.note, /looks like a regular expression: give regex: true/);
assert.equal((await api.grepSource({ pattern: "Hello" })).note, undefined);
await assert.rejects(api.grepSource({ pattern: "x", path: "zzz" }), /no source file's path contains "zzz"/);
const sym = await api.symbols({ address: "0x100015" });
assert.deepEqual(sym, { name: "hello_main", address: "0x100010", size: 81, offset: "0x5", type: "T", source: "hello_main at boot/hello.c:4" });
const none = await api.symbols({ name: "put_lin3" });
assert.equal(none.matches, 0);
assert.match(none.note, /no symbol of this kernel contains "put_lin3" \(it may be compiled out of this kernel\); closest: put_line/);
await assert.rejects(api.openTab({ tab: "sorce" }), /no tab sorce; the tabs: machine, .*; did you mean: source\?/);
assert.deepEqual(await api.openTab({ tab: "source" }), { tab: "source", visible: true });
// C2b item 14: a tab whose panel does not show is said not to (the fake about panel has none).
await assert.rejects(api.openTab({ tab: "about" }), /the about tab was asked for, but its panel #panel_about is not shown/);
assert.deepEqual(api.openSource({ path: "boot/hello.c", line: 4 }), { path: "boot/hello.c", line: 4 });

// Actions: a kernel picked through the Kernel menu's function, waited for.
await assert.rejects(api.selectKernel({ kernel: "minified" }),
	/no kernel "minified" in the Kernel menu \(it has hello, minified-linux\); did you mean: minified-linux\?/);
const sel = await api.selectKernel({ kernel: "hello", until: "Still alive", timeout: 5 });
assert.deepEqual(sel, { kernel: "hello", booted: true, run_state: "paused", debugger: "off", screen: fake.screen });
assert.deepEqual(fake.calls.at(-1), ["chooseKernel", "hello"]);
await assert.rejects(api.selectKernel({ kernel: "hello", until: "never", timeout: 1 }), /the screen did not show "never" within 1 s/);
assert.equal((await api.boot({ timeout: 5 })).kernel, "hello");
assert.deepEqual(fake.calls.at(-1), ["bootPressed"]);
await assert.rejects(api.step(), /no debugger to step with: no machine runs/);
assert.equal((await api.resume({ wait: 0 })).run_state, "jit");

// Edits through srcOverlay.edit; errors say what is there.
await assert.rejects(api.edit({ path: "boot/hello.c", find: "Still alve", replace: "x" }),
	/the text to find is not in boot\/hello\.c; did you mean: line 5: put_line\(1, "Still alive"\);\?/);
await assert.rejects(api.edit({ path: "boot/hello.c", find: "put_line", replace: "x" }), /occurs 2 times in boot\/hello\.c/);
await assert.rejects(api.edit({ path: "boot/hello.c" }), /needs find \(and replace\) or line \(and text\)/);
await assert.rejects(api.edit({ path: "boot/hello.c", line: 9 }), /lines 9-9 are not in boot\/hello\.c \(it has 6\)/);
const ed = await api.edit({ path: "boot/hello.c", find: "Still alive", replace: "Still here" });
assert.deepEqual(ed.changed, [5, 5]);
assert.deepEqual(ed.edits, ["boot/hello.c"]);
assert.equal(fake.edits.get("boot/hello.c").split("\n")[4], "\tput_line(1, \"Still here\");");
assert.equal(ed.lines, "    3  {\n    4  \tput_line(0, \"Hello, World!\");\n    5  \tput_line(1, \"Still here\");\n    6  }");
const ed2 = await api.edit({ path: "boot/hello.c", line: 1, text: "/* hello, edited */\n/* two */" });
assert.deepEqual(ed2.changed, [1, 2]);
assert.equal(fake.edits.get("boot/hello.c").split("\n").length, 7, "the edit builds on the last one");
assert.deepEqual((await api.readSource({ path: "boot/hello.c", from: 2, to: 2 })).lines, ["/* two */"], "read_source shows the edit");
assert.deepEqual(api.edits({ diff: true }), { kernel: "hello", files: ["boot/hello.c"], patch: "--- a/boot/hello.c\n" });
await assert.rejects(api.revertEdit({ path: "boot/hello" }), /boot\/hello has no edits \(changed: boot\/hello\.c\); did you mean: boot\/hello\.c\?/);
// C2b item 12: revert_edit says which lines came back.
fake.edits.set("include/x.h", null);
const keep = fake.edits.get("boot/hello.c");
fake.edits.set("boot/hello.c", HELLO.join("\n").replace("Hello, World!", "Hi"));
const rv = await api.revertEdit({ path: "boot/hello.c" });
assert.equal(rv.restored, "lines 4-4 restored (1 lines; the edit had 1 there)");
assert.deepEqual(rv.files, ["include/x.h"]);
fake.edits.delete("include/x.h");
fake.edits.set("boot/hello.c", keep);

// Rebuild and boot: waited for, its result and the screen; a failure with the compiler's messages.
const rb = await api.rebuild({ until: "Still here", timeout: 10 });
assert.equal(rb.state, "done");
assert.equal(rb.kernel, "hello (rebuilt here)");
assert.equal(rb.screen, "Hello, World!\nStill here");
fake.edits.set("boot/hello.c", "syntax error");
const bad = await api.rebuild({ timeout: 10 });
assert.deepEqual([bad.state, bad.errors, bad.screen], ["failed", "boot/hello.c:5:2: error: expected expression", undefined]);
assert.equal(api.buildStatus({ errors: false }).errors, undefined);
RB.can = { ok: false, why: "hello (from disk) is a bzImage from disk" };
await assert.rejects(api.rebuild(), /Rebuild and boot cannot run: hello \(from disk\) is a bzImage from disk/);

// Stop: a wait ends at the signal's abort.
const ac = new AbortController();
const waiting = api.selectKernel({ kernel: "minified-linux", until: "never", timeout: 60 }, { signal: ac.signal });
setTimeout(() => ac.abort(), 400);
await assert.rejects(waiting, (e) => e.name === "AbortError");

console.log("test_pageapi.mjs: " + API.length + " entries described and implemented, their tools, queries, actions, errors and Stop pass");
