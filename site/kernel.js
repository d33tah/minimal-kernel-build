"use strict";

// Loading a kernel: its bzImage, symbols.json and disasm.json.

import { kib, withV, httpWhy } from "./util.js";
import { image, setImage, setSymbols, setDisasm, initrd, setInitrd, kernels, emulator, emuRam, api, provide } from "./page.js";
import { dbgUseShards, dbgFresh } from "./dbginfo.js";
import { srcUseShipped, srcFresh } from "./srctext.js";
import { MHEAD, setSettings, ramHas, ramSizes, setStatus } from "./machtab.js";
import { ramForInitrd, initrdNote, showImported, restoreImported, restoreCmdline, analyzeInitrd } from "./symimport.js";
import { renderSnapshots } from "./snapshots.js";
import { ram, parseHeader, DEFAULT_RAM, showHeader, kernelEnd } from "./header.js";
import { drawMaps } from "./memview.js";
import { syncSrcToggle } from "./debugui.js";
import { boot } from "./boot.js";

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
	if (MHEAD.urlMiss && MHEAD.urlMiss.kernel !== name) {
		MHEAD.urlMiss = null;
		MHEAD.changed();
	}
	setImage({ name, bytes, hdr: parseHeader(bytes), ...(disk ? { disk: true } : {}) });
	setSymbols(syms || null);
	let mem = memFromUrl || String(DEFAULT_RAM);
	// A kernel that needs more than the default (a distro kernel decompresses
	// to 16 MiB and beyond) gets the smallest listed size that fits it.
	if (!memFromUrl) {
		const need = kernelEnd(image.hdr);
		const opts = ramSizes().sort((a, b) => a - b);
		const fit = opts.find((v) => v >= need);
		if (need > DEFAULT_RAM)
			mem = String(fit || opts[opts.length - 1]);
	}
	setSettings({ ram: mem });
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

// want (filekey.js rdWant): "own", entry's own initrd also where one was
// picked from disk; "none", no initrd; else the rule below.
function loadKernel(entry, memFromUrl, want) {
	return loadKernelSteps(entry, memFromUrl, loadStep(), want).catch(loadEnded);
}

// A3o: a load that is not wanted any more (a bookmark's switch that
// expired) stops at its next step, and the page says what runs.
function loadCancel() {
	loadGen++;
	if (image)
		setSettings({ kernel: image.from || image.name });
	setStatus(emulator && image ? "Running " + image.name + " with " + kib(emuRam) + "." : "");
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
// differs, a replay's boot), at RAM size ram when given.
async function bootWithInitrd(entry, want, ram) {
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
	if (ram)
		setSettings({ ram: String(ram) });
	else
		ramForInitrd();
	initrdNote();
	showHeader();
	drawMaps();
	await boot();
}

async function loadKernelSteps(entry, memFromUrl, step, want) {
	api.source.srcKernelSwitch(entry.name);
	setStatus("Fetching " + entry.path + "...");
	// The bzImage, its disassembly and its symbols are fetched at once (each
	// one alone was a round trip on the way to the boot); they are used in
	// the same order as before.
	const respP = fetch(withV(entry.path)), disasmP = loadDisasm(entry), symbolsP = loadSymbols(entry);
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
	setSettings({ kernel: name });
	const k = kernels.find((x) => x.name === name);
	if (k)
		loadKernel(k).catch((e) => setStatus(String(e)));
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
	return bootFromDiskSteps(f, loadStep()).catch(loadEnded);
}

async function bootFromDiskSteps(f, step) {
	const name = diskName(f.name);
	api.source.srcKernelSwitch(name);
	setDisasm(null);
	srcFresh(null, "no C source for a bzImage from disk");
	dbgFresh(null, "no debug info for a bzImage from disk: import its unstripped vmlinux for file:line");
	syncSrcToggle();
	useImage(name, await step(f.arrayBuffer()), undefined, undefined, true);
	showImported();
	await step(restoreImported());
	await step(restoreCmdline());
	await boot();
}

// The page API's entries of this module (page.js).
provide({ loadKernel, loadCancel, bootWithInitrd, useImage, diskName });

export { LOAD_GONE, DISK_SUFFIX, diskName, loadStep, loadKernel, loadCancel, bootWithInitrd, useImage, loadSymbols, loadDisasm, shippedDebugFor, chooseKernel, chooseRam, bootFromDisk };
