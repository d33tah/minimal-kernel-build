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
assert.deepEqual(await api.openSource({ path: "boot/hello.c", line: 4 }), { path: "boot/hello.c", line: 4 });

// Actions: a kernel picked through the Kernel menu's function, waited for.
await assert.rejects(api.selectKernel({ kernel: "minified" }),
	/no kernel "minified" in the Kernel menu \(it has hello, minified-linux\); did you mean: minified-linux\?/);
const sel = await api.selectKernel({ kernel: "hello", until: "Still alive", timeout: 5 });
assert.deepEqual(sel, { kernel: "hello", booted: true, run_state: "paused", debugger: "off", screen: fake.screen });
assert.deepEqual(fake.calls.at(-1), ["chooseKernel", "hello"]);
// C2d item 2: until is a milestone, a function or an Until table's line; another text is refused before anything boots.
const nCalls = fake.calls.length;
await assert.rejects(api.selectKernel({ kernel: "hello", until: "Hello, World! xd" }), (e) =>
	/^until "Hello, World! xd" is not a milestone: until takes decompressor \(.*\), start_kernel \(.*, idle \(.*\), a function name, or a line the Until table counts to \(Hello, World!, Still alive\)\. For other text on the screen: wait_for/
		.test(e.message) && /did you mean: Hello, World!, hello\?$/.test(e.message));
assert.equal(fake.calls.length, nCalls, "nothing booted");
const was = [fake.screen, snapshot.runState];
[fake.screen, snapshot.runState] = ["SeaBIOS", "running"];
await assert.rejects(api.selectKernel({ kernel: "hello", until: "Still alive", timeout: 1 }),
	/ApiError: booted, but the screen did not show "Still alive" within 1 s; it shows: SeaBIOS; now: running, milestones reached: none$/);
[fake.screen, snapshot.runState] = was;
await assert.rejects(api.selectKernel({ kernel: "hello", until: "never", timeout: 1 }),
	/ApiError: "never" is not a milestone or a function of hello; the milestones: /);
await assert.rejects(api.boot({ until: "init", timeout: 5 }), /no debugger on this machine, so its milestones are not known/);
const nBoot = fake.calls.length;
await assert.rejects(api.boot({ until: "init", pause_at: "start_kernel" }), /ApiError: boot takes pause_at or until, not both: with pause_at the machine stops there; then resume or run_to$/);
assert.equal(fake.calls.length, nBoot, "refused before booting");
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

// ---- C2d: a minified Linux run that ended, as in the 2026-12-28 dump ----------------
// (Its numbers: the end at 2,129,674 instructions, init exited with code 0, the CPU halted in native_halt.)
const LINUX_SYMS = [["startup_32", 0x100000], ["start_kernel", 0x101000], ["kernel_init", 0x102000], ["kernel_execve", 0x1113b0],
	["native_halt", 0x11d430], ["do_nothing_fn", 0x120000]].map(([name, paddr]) => ({ name, paddr, vaddr: paddr + 0xc0000000, size: 64, type: "t" }));
const fr = [[0, 1407471, -1, 0], [1, 1450000, -1, 0], [3, 2121000, -1, 0], [4, 2121760, 0x8048060, 1]];
const linux = { steps: 2129674, sinceEntry: 1407471, exit: { code: 0, steps: 2125000 }, end: { kind: "panic", steps: 2129674 },
	milestones: [{ text: "Hello, World!", found: { steps: 2121800 } }, { text: "Still alive", found: { steps: 2122000 } }],
	symName: LINUX_SYMS.map((s) => s.name), symStart: LINUX_SYMS.map((s) => s.paddr), executed: () => false, nextPhys: () => 0x11d431,
	regs: () => ({ eip: 0xc011d431, esp: 0xc01b3f54, ebp: 0, eax: 0, ebx: 0, ecx: 0, edx: 5, esi: 0, edi: 0, eflags: 0x96, cr0: 0x80050033,
		cr3: 0x1a7000, cs: 0x60, ds: 0x7b, ss: 0x68, cpl: 0, hlt: true }),
	fr: { n: fr.length, node: (k) => fr[k][0], start: (k) => fr[k][1], from: (k) => fr[k][2], irq: (k) => fr[k][3], cont: () => 0, task: () => 0,
		parent: () => -1, depth: () => 0 } };
const mem = new Uint8Array(2097152);
mem.set([0x4b, 0x45, 0x52, 0x4e], 0x1b3fa4);
Object.assign(page, { endText: () => "Kernel panic (init exited with code 0) after 722,203 instructions from the kernel entry. Machine stopped here.",
	pageWalk: (cpu, a) => (a === 0x8048000 ? { phys: 0x1ff800, steps: [{}], page: "4 KiB" } : { phys: null, steps: [{}] }), runStart: () => 0,
	buildTree: () => ({ name: "(run)", kids: new Map() }), dbgStatusText: () => "Paused." });
page.api.step = { runToTargets: async (t) => ({ targets: [0x101000], label: t }) };
Object.assign(snapshot, { stepper: linux, emulator: { v86: { cpu: { mem8: mem, cr: [0x80050033, 0, 0, 0x1a7000] } } }, runState: "paused",
	symbols: { symbols: LINUX_SYMS } });
bootAs("minified-linux");
// Item 9a and 3: the phase, the milestones and the end with its text; never "did not show ... within N s".
const lst = await api.state({ screen: false });
assert.equal(lst.phase, "ended");
assert.deepEqual(lst.milestones.map((m) => [m.name, m.reached, m.at_instruction]), [["decompressor", true, 1407471],
	["start_kernel", true, 1450000], ["init", true, 2121000], ["user", true, 2121760], ["hello", true, 2121800], ["idle", true, 2129674]]);
assert.deepEqual([lst.end.kind, lst.end.exit_code, lst.end.normal, lst.end.at_instruction], ["panic", 0, true, 2129674]);
assert.match(lst.end.text, /^Kernel panic \(init exited with code 0\)/);
assert.match(lst.boot, /^finished: \/init exited with code 0, so the kernel panicked and halted: the normal end of a minified boot$/);
// Item 9a: step, resume and run_to on the ended machine refused at once, with what to do.
const ENDED = /^ApiError: the machine has ended \(Kernel panic \(init exited with code 0\) .*\): (step|resume|run_to) cannot run it on; boot again \(boot\), restore a snapshot \(snapshots\) or go back \(back_to\)$/;
await assert.rejects(api.resume({ wait: 0 }), ENDED);
await assert.rejects(api.step({ count: 5 }), ENDED);
await assert.rejects(api.runTo({ target: "start_kernel" }), ENDED);
// Item 2: select_kernel minified-linux until "init" succeeds on such a run; a function that never ran says the run ended first.
const toInit = await api.selectKernel({ kernel: "minified-linux", until: "init", timeout: 5 });
assert.deepEqual([toInit.kernel, toInit.phase, toInit.milestones.find((m) => m.name === "init").at_instruction], ["minified-linux", "ended", 2121000]);
assert.match(toInit.boot, /normal end of a minified boot/);
await assert.rejects(api.selectKernel({ kernel: "minified-linux", until: "do_nothing_fn", timeout: 5 }),
	/ApiError: the run ended before do_nothing_fn: Kernel panic \(init exited with code 0\) .*; now: ended, milestones reached: decompressor, start_kernel, init, user, hello, idle\. A function the JIT ran is not recorded: run_to do_nothing_fn steps to it$/);
// The JIT ran start_kernel (another run of it, without its frame): implied by the later ones.
const frames = (list) => ({ ...linux.fr, n: list.length, node: (k) => list[k][0], start: (k) => list[k][1], from: (k) => list[k][2],
	irq: (k) => list[k][3] });
snapshot.stepper = { ...linux, fr: frames(fr.filter((f) => f[0] !== 1)) };
const implied = (await api.state({ screen: false })).milestones.find((m) => m.name === "start_kernel");
assert.deepEqual([implied.reached, implied.at_instruction], [true, undefined]);
assert.match(implied.how, /^implied: init was reached/);
// A machine paused before the until says so (not a silent wait to the timeout).
fake.screen = "SeaBIOS";
snapshot.stepper = { ...linux, end: null, exit: null, steps: 1500000, fr: frames(fr.slice(0, 1)),
	milestones: linux.milestones.map((m) => ({ text: m.text, found: null })), regs: () => ({ ...linux.regs(), hlt: false, eflags: 0x202 }) };
await assert.rejects(api.selectKernel({ kernel: "minified-linux", until: "hello", timeout: 30 }),
	/ApiError: the machine is paused before hello \(the Debugger says: Paused\.\): resume it, or run_to; now: kernel, milestones reached: decompressor$/);
assert.equal((await api.state({ screen: false })).phase, "kernel");
// Stopped at start_kernel's first instruction (pause_at, Run to): reached, before its frame is made.
snapshot.stepper = { ...snapshot.stepper, nextPhys: () => 0x101000 };
assert.deepEqual((await api.state({ screen: false })).milestones.find((m) => m.name === "start_kernel"),
	{ name: "start_kernel", reached: true, at_instruction: 1500000, how: undefined });
snapshot.stepper = linux;
// Item 9d: a function the build has and the run did not record is said so, never "did you mean" itself.
assert.deepEqual(near("kernel_init", ["kernel_init", "kernel_initx", "kernel_init"]), ["kernel_initx"]);
assert.throws(() => api.calls({ root: "kernel_init" }), (e) => /^kernel_init is a function of minified-linux, but no call of it was recorded in this run: the page recorded 4 calls, from instruction 1,407,471 to 2,129,674 \(from the kernel entry\)\. To record it: /
	.test(e.message) && !/did you mean/.test(e.message));
assert.throws(() => api.calls({ root: "kernel_inti" }), /ApiError: no function "kernel_inti" in minified-linux; did you mean: kernel_init\?$/);
assert.throws(() => api.selectCall({ name: "kernel_init" }), /ApiError: kernel_init is a function of minified-linux, but no call of it was recorded/);
// Item 9e: read_memory takes virtual addresses: the kernel's map, or the page tables now; else it names RAM's physical range.
const vm = api.readMemory({ address: "0xc01b3fa4", length: 4 });
assert.deepEqual([vm.address, vm.virtual, vm.length], ["0x1b3fa4", "0xc01b3fa4", 4]);
assert.match(vm.translated, /^kernel virtual: the kernel's map, physical = virtual - 0xc0000000$/);
assert.match(vm.dump, /^0x1b3fa4\s+4b 45 52 4e\s+KERN$/);
const um = api.readMemory({ address: "0x8048000", length: 4096 });
assert.deepEqual([um.address, um.length], ["0x1ff800", 2048], "through the page tables, cut at the end of RAM");
assert.match(um.translated, /^virtual, through the page tables now \(CR3 0x1a7000\)$/);
assert.throws(() => api.readMemory({ address: "0x7ff00000" }),
	/ApiError: 0x7ff00000 is not in the machine's RAM \(2 MiB, physical 0x0-0x1fffff\), not mapped by the page tables now \(CR3 0x1a7000\), and not in the kernel's map \(0xc0000000-0xc01fffff\)$/);
// Item 9f: an edited file read says the running kernel was not built from it; rebuilt from it, says so.
fake.edits.set("elo/init.nasm", "db 'Hello, World! xd'");
const rs = await api.readSource({ path: "elo/init.nasm" });
assert.deepEqual(rs.lines, ["db 'Hello, World! xd'"]);
assert.match(rs.edited, /^edited in this browser, not in the running build: the machine runs the text it was built from/);
const rsb = await api.readSource({ path: "elo/init.nasm", built: true });
assert.deepEqual(rsb.lines, ["db 'Still alive'"]);
assert.match(rsb.edited, /^you edited it; these are the lines the running kernel was built from$/);
assert.match((await api.openSource({ path: "elo/init.nasm", line: 1 })).edited, /not in the running build/);
assert.match((await api.grepSource({ pattern: "xd" })).note, /^the lines of elo\/init\.nasm are your edit's/);
snapshot.image.edits = { "elo/init.nasm": "db 'Hello, World! xd'" };
assert.match((await api.readSource({ path: "elo/init.nasm" })).edited, /^edited in this browser; the running kernel was rebuilt here from this text$/);
fake.edits.delete("elo/init.nasm");
Object.assign(snapshot, { stepper: null, emulator: null });

// Stop: a wait ends at the signal's abort.
const ac = new AbortController();
const waiting = api.selectKernel({ kernel: "minified-linux", until: "Still alive", timeout: 60 }, { signal: ac.signal });
setTimeout(() => ac.abort(), 400);
await assert.rejects(waiting, (e) => e.name === "AbortError");

console.log("test_pageapi.mjs: " + API.length + " entries described and implemented, their tools, queries, actions, errors and Stop pass");
