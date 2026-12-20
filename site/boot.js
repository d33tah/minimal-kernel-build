"use strict";

// Booting the machine: v86 with the patched wasm, the stepper, the run
// from the reset vector.

import { CLOCK, GUEST, realNow } from "./clock.js";
import { withV, $, V86_KERNEL_ADDR, V86_INITRD_ADDR, kib } from "./util.js";
import { wasmPatchError, setWasmPatchError, image, setStepper, setEmuReady, setRunState, emulator, setUsedPages,
	setChangedPages, setEmuRam, initrd, booted, setBooted, setEmulator, emuRam, stepper, prefSpeed, setEntryPhase,
	setCounting, setCountStart, startPaused, disasm, setStartPaused, kernels, bootRefused, setBootRefused,
	api, provide } from "./page.js";
import { patchV86Wasm } from "./v86patch.js";
import { Stepper } from "./stepper.js";
import { graphReset } from "./graph.js";
import { initrdNote, cmdlineNow } from "./symimport.js";
import { setFfActive, ffEnabled, ffNextBoot, ffTarget, jitDetInstall, ffRun, ffAbort, ffInfo } from "./fastforward.js";
import { MEV } from "./memevents.js";
import { varsTaskNow } from "./vartasks.js";
import { setPageSnapView, setSnapDiff, renderSnapDiff } from "./snapdiff.js";
import { snapReady, renderSnapshots } from "./snapshots.js";
import { snapEntrySeen } from "./snaprecord.js";
import { INPUT, inputBoot, replayActive, replayLost, replayEndsBeforeEntry, runStatus, runLabel } from "./replay.js";
import { rsBoot, rsRefused } from "./replayset.js";
import { urlGet, urlSet, urlValues } from "./urlparams.js";
import { ram, checkImage, kernelEnd, decompressorPastRam, bootRamNeed, ramNoText, ramMenuFit, ramOfLoad } from "./header.js";
import { setScanCopy, setAutoscan } from "./scan.js";
import { computePageClasses, drawGrid } from "./memview.js";
import { setLive, inspect, insnIndex } from "./listing.js";
import { updateDebugUi, clockMips, finishEntry } from "./debugui.js";
import { MSET, MHEAD, setSettings, cmdline, setStatus } from "./machtab.js";
import { vmKeys } from "./tabs.jsx";
import { wayNew } from "./way.js";
import { codeSymbols, afterStop } from "./symview.js";
import { stopDriver, resetCounters, resume } from "./run.js";
import { dbgStatus } from "./dbgtab.js";

// v86.wasm with two internal functions exported for stepping (stepper.js).
// If the patch fails the page still boots, without the debugger
// (wasmPatchError).
// The first boot's bytes are fetched as the page starts (prefetchWasm,
// app.js), while it sets itself up; a later boot fetches them again.
let wasmEarly = null;

function prefetchWasm() {
	wasmEarly = fetch(withV("v86/v86.wasm")).then((r) => (r.ok ? r.arrayBuffer() : null)).catch(() => null);
}

async function loadWasm(env) {
	let bytes = null;
	if (wasmEarly) {
		bytes = await wasmEarly;
		wasmEarly = null;
	}
	if (!bytes)
		bytes = await (await fetch(withV("v86/v86.wasm"))).arrayBuffer();
	let code = bytes;
	try {
		code = patchV86Wasm(bytes).bytes;
		setWasmPatchError(null);
	} catch (e) {
		setWasmPatchError(String(e));
	}
	const { instance } = await WebAssembly.instantiate(code, env);
	return instance.exports;
}

// Boot can be pressed again before the last one is done: each call waits
// for every older machine to be destroyed, and only the newest call goes
// on (two at once left two machines and a fast-forward of the old one
// running on the new one's state: "fast-forwarding", nothing running).
let bootGen = 0;
let destroying = Promise.resolve();

// A3p: the URL names the kernel that boots (and its RAM where that kernel
// is new to the URL), so a reload boots it again: a Kernel menu pick or a
// Snapshots tab Switch kept ?kernel= of the kernel before, and a replay
// named its run's kernel where it booted another of the same bytes. A
// kernel rebuilt in the page is its kernel's (a reload boots the shipped
// one); one from disk is named, and a reload says it is not kept (app.js).
// A3q: also a new RAM size of the same kernel (a reload booted 2 MB after
// "boot with that size" or an initrd's 96 MB), and ?cmdline= goes with the
// kernel it was given for (symimport.js). A3r: an initrd picked from disk
// is named (?initrd=), so a reload, which cannot pick it again, says so
// (app.js; it booted at that initrd's RAM without it and without a word).
function urlFollow() {
	const name = image.from || image.name;
	const same = (urlGet("kernel") || (kernels[0] && kernels[0].name)) === name;
	const entry = kernels.find((k) => k.name === name) || null;
	const mem = String(emuRam), loadRam = ramOfLoad(image.hdr, entry);
	// A3s: and "?initrd=" (empty) for a kernel with its own initrd booted without one
	// (initrd cleared): a reload booted it with its own initrd again.
	const ird = booted.initrd ? (booted.initrd.entry ? null : booted.initrd.name) : entry && entry.initrd && !image.disk ? "" : null;
	const memSame = (urlGet("mem") || loadRam) === mem;
	// (The note is about the first boot after the page loaded.)
	if (MHEAD.urlInitrd && MHEAD.urlInitrd.boots++ > 0) {
		MHEAD.urlInitrd = null;
		MHEAD.changed();
	}
	// A3za (bmrnd seed 19016): asked at every boot: a bookmark's Switch has
	// named its kernel in the URL already, and a replay's ?cmdline= of the
	// kernel before stayed next to it, for a reload to boot that one with.
	const line = cmdlineNow(name, !!image.disk, booted.cmdline);
	if (same && memSame && urlGet("initrd") === ird && urlGet("cmdline") === line)
		return;
	if (!same)
		urlSet("kernel", name);
	urlSet("cmdline", line);
	if (!same || !memSame)
		urlSet("mem", mem);
	urlSet("initrd", ird);
}

// Why the kernel and initrd loaded do not boot with the RAM picked, or null:
// { why (to follow "was not opened: "), status (the status line) }. v86
// throws a RangeError copying a kernel or an initrd past the end of RAM, and
// (A3t) a compressed kernel whose decompressor writes past the end of RAM
// cannot run in it: at 18 MB debian-6.1-686 made v86 kill the tab.
function bootRefusal() {
	const need = bootRamNeed(image.hdr), past = decompressorPastRam(image.hdr, ram());
	if (V86_KERNEL_ADDR + image.hdr.payload > ram() || (initrd && V86_INITRD_ADDR + initrd.bytes.length > ram()))
		return { why: need > ram() ? ramNoText(image.name, need, ram()) : "this page does not boot the initrd “" + initrd.name + "” with " + kib(ram()) +
			" of RAM: v86 puts it at 64 MiB, so it needs more than " + kib(V86_INITRD_ADDR + initrd.bytes.length),
		status: "Not booted: " + image.name + " or its initrd does not fit in " + kib(ram()) + " of RAM (the header check says why). Pick more RAM." };
	if (past)
		return { why: ramNoText(image.name, need, ram()), status: "Not booted: " + image.name + " is compressed, and its decompressor writes up to " +
			kib(past) + " of memory, past the " + kib(ram()) + " of RAM (the header check says why). Pick more RAM" +
			(ramMenuFit(need) ? ": " + ramMenuFit(need) + " or more in the RAM menu." : ".") };
	return null;
}

// Boot the kernel and initrd loaded. Resolves to why it was not booted
// (bootRefusal), or to "" or undefined.
async function boot() {
	if (!image)
		return;
	replayLost(image.from || image.name); // A3za: a replay this boot is not of (another kernel picked while its own was fetched)
	rsBoot(); // a replay's settings: its own boot's only
	const gen = ++bootGen;
	stopDriver();
	// A fast-forward of the old machine stops at its next check (st !== stepper).
	setStepper(null);
	setEmuReady(false);
	setRunState("off");
	setFfActive(false);
	if (emulator) {
		const old = emulator;
		setEmulator(null);
		setBooted(null);
		destroying = destroying.then(() => old.destroy()).catch((e) => console.warn("destroy:", e));
	}
	updateDebugUi();
	await destroying;
	if (gen !== bootGen)
		return;
	$("scan").disabled = true;
	snapReady(false);
	$("footprint").textContent = "";
	setScanCopy(null);
	setUsedPages(null);
	setChangedPages(null);
	// A snapshot's page or diff belongs to the machine it was read from.
	setPageSnapView(null);
	setSnapDiff(null);
	renderSnapDiff();
	setEmuRam(ram());
	$("screen_text").textContent = ""; // v86's text rows (index.html's screen)
	resetCounters();
	updateDebugUi();
	const fatal = checkImage(image.hdr, ram()).some(([level]) => level === "error");
	const refused = bootRefusal();
	if (refused) {
		// A3u: what waited for this boot (a bookmark's switch or link, a
		// replay) ends at once and says why (it waited 120 s, or for ever).
		setBootRefused({ n: (bootRefused ? bootRefused.n : 0) + 1, why: refused.why });
		setStatus(refused.status);
		// A replay's run and the settings it held for this boot are dropped
		// (a1a3dc60c: "Booting ... to replay it..." stayed, and the next
		// boot of any kernel replayed the run with them).
		if (INPUT.next) {
			runStatus("Cannot replay " + runLabel(INPUT.next) + ": its boot was refused: " + refused.why + ".", "error");
			INPUT.next = null;
			rsRefused();
		}
		return refused.why;
	}
	setStatus("Booting " + image.name + " with " + kib(ram()) + "...");
	try {
		// A new machine starts at virtual time 0 (or real time).
		CLOCK.reset(clockMips() || 10);
		// (GUEST.reset reads them with get(); clock.js stays as it is: a change of it is a
		// new cache key of CI's Debian clang build, deps-hash.py.)
		GUEST.reset(new Map(Object.entries(urlValues(["rtc", "seed"]))));
		if (!clockMips())
			CLOCK.set(false, null);
		setBooted({ image, initrd, cmdline: cmdline(), ff: ffNextBoot() });
		// (A bzImage from disk: which listed kernel its files are, with this initrd.)
		api.machine.diskNote();
		urlFollow();
		setEmulator(new V86({
			memory_size: emuRam,
			vga_memory_size: 256 * 1024,
			screen_container: $("screen_container"),
			wasm_fn: loadWasm,
			bios: { url: withV("v86/seabios.bin") },
			vga_bios: { url: withV("v86/vgabios.bin") },
			bzimage: { buffer: image.bytes.buffer.slice(0) },
			cmdline: booted.cmdline,
			initrd: initrd ? { buffer: initrd.bytes.buffer.slice(initrd.bytes.byteOffset, initrd.bytes.byteOffset + initrd.bytes.length) } : undefined,
			autostart: false,
			disable_mouse: true,
			// The kernels make no sound on purpose: the minified Linux only touches
			// port 0x61 to gate PIT channel 2 for TSC calibration (speaker data
			// bit cleared), but v86's speaker emulation still clicks while that
			// channel runs. ?sound=1 turns the emulated PC speaker back on.
			disable_speaker: urlGet("sound") !== "1",
		}));
	} catch (e) {
		setBooted(null);
		setStatus("v86 refused to start: " + e);
		return;
	}
	const em = emulator;
	em.add_listener("emulator-loaded", () => {
		if (em !== emulator)
			return;
		GUEST.install(em.v86.cpu);
		setEmuReady(true);
		vmKeys();
		setStatus("Running " + image.name + " with " + kib(ram()) +
			(fatal ? ". The header check predicts this will not work." : "."));
		$("scan").disabled = false;
		snapReady(true);
		try {
			setStepper(new Stepper(em, V86_KERNEL_ADDR, kernelEnd(image.hdr)));
			stepper.way = wayNew();
			stepper.milestones = MILESTONES.map((text) => ({ text, found: null }));
			stepper.setSymbols(codeSymbols());
			// A3h: the kernel's entry is its link entry from the symbols with or
			// without the fast-forward (Debian's startup_32 at 16 MiB, after its
			// bzImage's decompressor at 1 MiB), so the entry and the counts from
			// it are the same thing both ways.
			const entry = ffTarget();
			if (entry)
				stepper.entryAt = entry.phys;
			stepper.onTaskLeave = varsTaskNow;
			// ?unwind=0: the old reconstruction from symbol transitions only.
			stepper.espUnwind = urlGet("unwind") !== "0";
			// ?panicbudget=N: instructions after panic() entry before giving up.
			stepper.panicBudget = Number(urlGet("panicbudget")) || 50e6;
			// Before vmlinux is in place (the bzImage's relocation stub also runs
			// at 1 MiB) the address of EIP belongs to a vmlinux symbol only by
			// coincidence: name a symbol only when the bytes at EIP are the
			// build's instruction bytes.
			const symbolOf = stepper.symbolOf.bind(stepper);
			const mem = em.v86.cpu.mem8;
			stepper.symbolOf = (phys) => {
				const i = symbolOf(phys);
				if (i < 0 || !disasm)
					return i;
				const k = insnIndex(phys), ins = disasm.insns;
				if (k >= ins.length || ins[k][0] !== phys)
					return -1;
				const raw = ins[k][1];
				for (let b = 0; b < raw.length / 2; b++)
					if (mem[phys + b] !== parseInt(raw.substr(b * 2, 2), 16))
						return -1;
				return i;
			};
		} catch (e) {
			setStepper(null);
			dbgStatus("No debugger: " + (wasmPatchError || e));
		}
		graphReset(stepper);
		if (stepper) {
			CLOCK.set(!!clockMips(), stepper);
			jitDetInstall(stepper, em);
		}
		MEV.install(em, stepper); // memevents.js: before the BIOS's first instruction
		inputBoot(em); // keys go in between slices, logged (J4)
		// Default: step BIOS and setup at full stepping speed to the kernel
		// entry, then continue at prefSpeed (1k/s) and count live. With
		// "full", count the whole boot in the background, then run the JIT.
		// A3k: without the stepper v86's own loop runs it, at full speed.
		setSettings({ speed: stepper ? prefSpeed : "full" });
		setEntryPhase(!!stepper && prefSpeed !== "full");
		setCounting(!!stepper && MSET.count);
		initrdNote();
		setCountStart(realNow());
		setAutoscan();
		setLive();
		computePageClasses();
		drawGrid();
		inspect();
		if (startPaused && stepper) {
			setStartPaused(false);
			setRunState("paused");
			dbgStatus("Paused at the reset vector.");
			afterStop();
			if (replayActive())
				resume(true); // the replayed run went on from here
		} else if (stepper && ffEnabled() && ffTarget()) {
			// BIOS, setup and the decompressor at JIT speed, then exactly to
			// the kernel's link entry; from there as before.
			const t = ffTarget();
			setRunState("paused");
			ffRun(t.phys, t.name, (ok) => {
				if (em !== emulator)
					return;
				if (ffAbort) {
					afterStop();
					return;
				}
				if (!ok)
					dbgStatus("Fast-forward did not reach " + t.name + "; stepping from here." +
						(ffInfo && ffInfo.error ? " " + ffInfo.error : ""));
				else {
					finishEntry();
					// Where this kernel and boot enter: older snapshots are
					// judged by it (A3f, snaprecord.js).
					snapEntrySeen(stepper.sinceEntry);
					renderSnapshots();
				}
				if (replayEndsBeforeEntry())
					return;
				resume();
			}, () => INPUT.log.length + INPUT.pending.length);
		} else {
			resume();
		}
	});
}

// The lines whose first appearance the stepper counts to (Stepper.milestones).
const MILESTONES = ["Hello, World!", "Still alive"];

// The page API's entries of this module (page.js).
provide({ boot });

export { boot, prefetchWasm };
