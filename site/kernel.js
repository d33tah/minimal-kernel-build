"use strict";

// Loading a kernel: its bzImage, symbols.json and disasm.json.

import { kib, withV, httpWhy } from "./util.js";
import { image, setImage, setSymbols, setDisasm, initrd, setInitrd, kernels, emulator, emuRam, api, provide } from "./page.js";
import { DBG, dbgUseShards, dbgFresh } from "./dbginfo.js";
import { SRC, srcUseShipped, srcFresh, srcChanged } from "./srctext.js";
import { MSET, MHEAD, setSettings, ramHas, setStatus } from "./machtab.js";
import { ramForInitrd, initrdNote, showImported, restoreImported, restoreCmdline, analyzeInitrd } from "./symimport.js";
import { renderSnapshots } from "./snapshots.js";
import { ram, parseHeader, showHeader, ramOfLoad } from "./header.js";
import { drawMaps } from "./memview.js";
import { syncSrcToggle } from "./debugui.js";
import { boot } from "./boot.js";
import { rdDiskEntry } from "./filekey.js";

function reportError(err) {
	setStatus("Emulator error: " + err + (image ? " (" + image.name + ", " + kib(ram()) + " RAM)" : ""));
}
window.addEventListener("error", (e) => {
	// Benign: a resize re-render changed the layout within the same frame.
	if (!/ResizeObserver loop/.test(e.message))
		reportError(e.message);
});
window.addEventListener("unhandledrejection", (e) => reportError(e.reason));

// A bzImage from disk named as a listed kernel is "<name> (from disk)"
// (A3p: hello-os's bytes in a file called hello were said to be hello
// (shipped), and its bookmarks and runs were listed kernels' ones).
const DISK_SUFFIX = " (from disk)";
const diskName = (name) => (kernels.some((k) => k.name === name) ? name + DISK_SUFFIX : name);

// Every kernel starts with 2 MB; the header check says when that is too little.
// disk: a bzImage from disk (no listed kernel, whatever its bytes).
function useImage(name, buffer, memFromUrl, syms, disk = false) {
	const bytes = new Uint8Array(buffer);
	if (MHEAD.urlMiss && MHEAD.urlMiss.kernel !== name)
		MHEAD.urlMiss = null;
	setImage({ name, bytes, hdr: parseHeader(bytes), ...(disk ? { disk: true } : {}) });
	// A3zc: the From disk field names the file only while that file is the kernel (a Replay that booted hello left mini.bin).
	if (!disk && document.getElementById("file"))
		document.getElementById("file").value = "";
	diskNote();
	setSymbols(syms || null);
	setSettings({ ram: memFromUrl || ramOfLoad(image.hdr, null) });
	ramForInitrd(); // keeps a loaded initrd: v86 needs RAM above 64 MiB + its size
	initrdNote();
	showHeader();
	drawMaps();
	renderSnapshots(); // which snapshots are for this kernel
}

// symbols.json is optional: without it the grid shows regions only.
async function loadSymbols(entry) {
	if (!entry.symbols)
		return null;
	try {
		const resp = await fetch(withV(entry.symbols));
		if (!resp.ok)
			return null;
		const s = await resp.json();
		s.symbols.sort((a, b) => a.paddr - b.paddr || a.name.localeCompare(b.name));
		return s;
	} catch (e) {
		console.warn("symbols:", e);
		return null;
	}
}

async function loadDisasm(entry) {
	if (!entry.disasm)
		return null;
	try {
		const resp = await fetch(withV(entry.disasm));
		return resp.ok ? await resp.json() : null;
	} catch (e) {
		console.warn("disasm:", e);
		return null;
	}
}

// The latest kernel asked for: a load overtaken by another pick stops at
// its next step (A3b: hello's late files replaced the picked kernel's).
let loadGen = 0;
const LOAD_GONE = Symbol("overtaken by another kernel");
// A new load's step: awaits p, and ends the load if another one started.
function loadStep() {
	const gen = ++loadGen;
	return async (p) => {
		const v = await p;
		if (gen !== loadGen)
			throw LOAD_GONE;
		return v;
	};
}
const loadEnded = (e) => {
	if (e !== LOAD_GONE)
		throw e;
};

// The load of a listed kernel under way (its loadGen), or 0 (A3x: Boot
// pressed while the first kernel was fetched started a second load).
let loadBusy = 0;
const loading = () => loadBusy !== 0;

// want (filekey.js rdWant): "own", entry's own initrd also where one was
// picked from disk; "none", no initrd; else the rule below. ready: called
// once the files are fetched, before the image is used (A3zb: a Replay sets
// its run's settings there, not while the machine before it still runs).
function loadKernel(entry, memFromUrl, want, ready = null) {
	const step = loadStep(), gen = loadGen;
	loadBusy = gen;
	return loadKernelSteps(entry, memFromUrl, step, want, ready).catch(loadEnded).catch((e) => {
		// (One overtaken by another pick says nothing, however it ended.)
		if (gen === loadGen)
			loadFailed(entry, e);
	}).finally(() => {
		if (loadBusy === gen)
			loadBusy = 0;
	});
}

// A3za: a load that failed (the kernel could not be fetched): the Kernel
// menu shows the one running again, and a link's jump that waits for it
// ends at once (bookmarks.js bmPendingTick; it said so after 290 s).
let loadFail = { n: 0, why: "" };
const loadFails = () => loadFail;
function loadFailed(entry, e) {
	loadFail = { n: loadFail.n + 1, why: "loading " + entry.name + " failed: " + ((e && e.message) || e) };
	if (image)
		setSettings({ kernel: image.name });
	// (A Replay's, whose reason is in the Snapshots tab, left "Fetching ..." here; a pick and a Switch write theirs over it.)
	const runs = runningSay();
	setStatus(runs ? "L" + loadFail.why.slice(1) + ". " + runs : String(e));
	throw e;
}

// A3o: a load that is not wanted any more (a bookmark's switch that
// expired) stops at its next step, and the page says what runs.
function loadCancel() {
	loadGen++;
	loadBusy = 0;
	if (image)
		setSettings({ kernel: image.name });
	setStatus(runningSay());
}

const runningSay = () => (emulator && image ? "Running " + image.name + " with " + kib(emuRam) + "." : "");

// A3y: the status line of a link that booted nothing (app.js urlBoot: "...
// Nothing was booted for it"), once a later link, Go or Restore moves the
// machine without a boot (a boot writes its own): it says what runs. After
// links L1, E1, L0 and E2 in one tab it still named L0 over a running E2.
function linkLineDone() {
	const t = MHEAD.linkLine;
	MHEAD.linkLine = "";
	if (t && MHEAD.status === t)
		setStatus(runningSay());
}

// The URL's kernel (a link's, the first one) that could not be loaded
// (loadFailed says why). The RAM menu had the size it would have booted with.
function urlLoadFailed() {
	if (runningSay())
		setSettings({ ram: String(emuRam) });
}

// entry's own initrd, fetched (step: the load's), as the initrd.
async function ownInitrd(entry, step) {
	setStatus("Fetching " + entry.initrd + "...");
	const r = await step(fetch(withV(entry.initrd)));
	if (!r.ok)
		throw new Error(entry.initrd + ": " + httpWhy(r));
	const name = entry.initrd.split("/").pop();
	const bytes = new Uint8Array(await step(r.arrayBuffer()));
	const info = await step(analyzeInitrd(bytes, name));
	setInitrd({ name, bytes, entry: entry.name, info });
}

// The image running booted again with the initrd want says for the listed
// kernel entry (a bookmark's or a snapshot's Switch where only the initrd
// differs, a replay's boot), at RAM size ram when given; ready as for
// loadKernel.
async function bootWithInitrd(entry, want, ram, ready = null) {
	const step = loadStep();
	try {
		if (want === "none")
			setInitrd(null);
		else if (want === "own" && !(initrd && initrd.entry === entry.name))
			await ownInitrd(entry, step);
	} catch (e) {
		loadEnded(e);
		return;
	}
	if (ready)
		ready();
	if (ram)
		setSettings({ ram: String(ram) });
	else
		ramForInitrd();
	initrdNote();
	showHeader();
	drawMaps();
	await boot();
}

async function loadKernelSteps(entry, memFromUrl, step, want, ready) {
	api.source.srcKernelSwitch(entry.name);
	setStatus("Fetching " + entry.path + "...");
	// The bzImage, its disassembly and its symbols are fetched at once (each
	// one alone was a round trip on the way to the boot); they are used in
	// the same order as before.
	const respP = fetch(withV(entry.path)).catch((e) => {
		throw new Error(entry.path + ": " + e.message); // (no answer: "Failed to fetch")
	}), disasmP = loadDisasm(entry), symbolsP = loadSymbols(entry);
	const resp = await step(respP);
	if (!resp.ok)
		throw new Error(entry.path + ": " + httpWhy(resp));
	const bytesP = resp.arrayBuffer();
	setDisasm(await step(disasmP));
	await step(srcUseShipped(entry));
	dbgUseShards(entry);
	syncSrcToggle();
	// kernels.json may give a kernel its own RAM size (meta.json "ram").
	const ramDefault = entry.ram && ramHas(entry.ram) ? String(entry.ram) : null;
	// kernels.json "initrd": the initrd that comes with this entry. One the
	// user loaded stays; one from another entry goes.
	if (want === "none")
		setInitrd(null);
	else if (entry.initrd && (want === "own" || !initrd || initrd.entry))
		await ownInitrd(entry, step);
	else if (!entry.initrd && initrd && initrd.entry)
		setInitrd(null);
	const kernelBytes = await step(bytesP), syms = await step(symbolsP);
	if (ready)
		ready();
	useImage(entry.name, kernelBytes, memFromUrl || ramDefault, syms);
	showImported();
	await step(restoreImported());
	await step(restoreCmdline());
	await boot();
}

// The source and DWARF shards kernels.json lists for entry, for the shown
// image (an unchanged rebuild of a kit without debug sections is the
// shipped kernel's bytes: rebuild.jsx, plan E6).
async function shippedDebugFor(entry) {
	await srcUseShipped(entry);
	dbgUseShards(entry);
	syncSrcToggle();
}

// The Machine tab's Kernel menu: that kernel, loaded and booted.
function chooseKernel(name) {
	// A3zd: a Replay whose kernel is still fetched does not start (hello picked during a Replay of hello replayed over it).
	api.step.replayOvertaken(name + " was picked in the Kernel menu", "");
	setSettings({ kernel: name });
	const k = kernels.find((x) => x.name === name);
	if (k)
		loadKernel(k).catch((e) => setStatus(String(e)));
}

// The Machine tab's Boot: the kernel loaded, booted again. A3w: with none
// loaded yet (a link to a position no step gets to booted none), the Kernel
// menu's (it did nothing). A3x: at the RAM menu's size (it booted the
// kernel's own size whatever was picked), and nothing while a kernel is
// still being fetched (that load boots it).
function bootPressed() {
	if (loading())
		return null;
	const k = !image && kernels.find((x) => x.name === MSET.kernel);
	return k ? loadKernel(k, MSET.ram) : boot();
}

// The RAM menu: the header check and the memory map again (Boot uses it).
function chooseRam(v) {
	setSettings({ ram: v });
	showHeader();
	drawMaps();
}

// From disk: a bzImage file, booted (without disasm.json, C source or
// DWARF, until its vmlinux is imported).
function bootFromDisk(f) {
	api.step.replayOvertaken("“" + diskName(f.name) + "” was loaded from disk", ""); // (A3zd: as chooseKernel)
	return bootFromDiskSteps(f, loadStep()).catch(loadEnded);
}

// A bzImage from disk has no disassembly, C source or DWARF (diskNote says
// what to do).
function diskFresh() {
	setDisasm(null);
	srcFresh(null, DISK_NO_SRC);
	dbgFresh(null, DISK_NO_DBG + ": import its unstripped vmlinux for file:line");
	syncSrcToggle();
}

// A3r: a bzImage from disk with the bytes of a listed kernel's shipped one
// (kernels.json "sha256") runs without those too, and the Machine tab and
// the Debugger's and Source tab's reasons say to pick that kernel for them
// (they said to import its unstripped vmlinux, which comes with no listed
// kernel). A3t: which listed kernel is decided with the initrd and command
// line loaded (filekey.js rdDiskEntry), each time one of them or a file's
// hash changes (useImage, boot.js, snapshots.js snapKeyDone).
const DISK_NO_SRC = "no C source for a bzImage from disk", DISK_NO_DBG = "no debug info for a bzImage from disk";
function diskNote() {
	const k = rdDiskEntry(), name = image ? image.name : "";
	// A3u: an entry with its own initrd, the file loaded without one: that
	// entry boots with its initrd, so the step that makes it this machine
	// clears it (the clang kernel's bytes alone landed under "another initrd").
	const clear = k && k.initrd && !initrd ? ", then clear the initrd (Machine tab) to run it without one, as now" : "";
	const said = k ? "“" + name + "” has the bytes of the listed kernel " + k.name + ". A bzImage from disk runs without symbols, DWARF, " +
		"C source and the fast-forward to the kernel entry: pick " + k.name + " in the Kernel menu to run it with them" + clear + "." : "";
	if (said !== MHEAD.diskSame) {
		MHEAD.diskSame = said;
		MHEAD.changed();
	}
	// (Not over the reasons of debug info or source imported for it.)
	const pick = k ? "; this file has the bytes of " + k.name + ": pick " + k.name + " in the Kernel menu (Machine tab) for its " : "";
	const src = DISK_NO_SRC + (pick ? pick + "C source" : ""), dbg = DISK_NO_DBG + (pick ? pick + "debug info" : ": import its unstripped vmlinux for file:line");
	if (!image || !image.disk || (SRC.why === src && DBG.why === dbg))
		return;
	if (SRC.mode === null && SRC.why.startsWith(DISK_NO_SRC))
		SRC.why = src;
	if (DBG.mode === null && DBG.why.startsWith(DISK_NO_DBG))
		DBG.why = dbg;
	srcChanged(); // (the debug info's listeners too)
}

async function bootFromDiskSteps(f, step) {
	const name = diskName(f.name);
	api.source.srcKernelSwitch(name);
	const buffer = await step(f.arrayBuffer());
	diskFresh();
	useImage(name, buffer, undefined, undefined, true);
	// A3q: the Kernel menu shows it (it showed the listed kernel picked last,
	// and picking that one did nothing), and Rebuild is said for it (its
	// debug info was dropped before it loaded: Rebuild kept the last kernel's
	// title and built "hello (from disk)").
	setSettings({ kernel: name });
	api.source.rbSync();
	showImported();
	await step(restoreImported());
	await step(restoreCmdline());
	await boot();
}

// The page API's entries of this module (page.js).
provide({ loadKernel, loadCancel, loadFails, linkLineDone, bootWithInitrd, useImage, diskName, diskFresh, diskNote });

export { LOAD_GONE, DISK_SUFFIX, diskName, diskFresh, diskNote, loadStep, loadKernel, loadCancel, urlLoadFailed, linkLineDone, loading, bootWithInitrd, useImage, loadSymbols, loadDisasm,
	shippedDebugFor, chooseKernel, chooseRam, bootFromDisk, bootPressed };
