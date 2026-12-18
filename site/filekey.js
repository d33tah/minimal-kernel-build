"use strict";

// Which kernel and initrd the page is about, known by their bytes: the
// identity that snapshots, bookmarks, recorded runs and the untouched runs'
// stops are kept with.

import { image, initrd, booted, kernels, emuRam, noDebugger, api } from "./page.js";
import { imageLabel, RB_SUFFIX } from "./buildmap.js";
import { rdFromKey, rdFamily, recDiff, recSay } from "./recdiff.js";
import { DEFAULT_CMDLINE, cmdline } from "./machtab.js";
import { bootRamNeed } from "./header.js";
import { kib } from "./util.js";

async function sha256Hex(bytes) {
	if (!(window.crypto && crypto.subtle))
		return null;
	const d = await crypto.subtle.digest("SHA-256", bytes);
	return Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, "0")).join("");
}

// The files the machine was powered on with; without one, those loaded.
const kernelFiles = () => booted || { image, initrd };

// A file's identity: the SHA-256 of its bytes, computed once for each file
// loaded (its array of bytes, which does not change). A3l: the key was kept
// for the kernel's and the initrd's sizes, so another initrd of the same
// size had the first one's, and its run's stop was kept under it.
const fileKeys = new WeakMap(); // bytes -> { key: null or text, wait: Promise of it }
function fileKey(f) {
	let k = fileKeys.get(f.bytes);
	if (!k) {
		k = { key: null };
		// No WebCrypto (an http: page that is not localhost): name and size
		// (which do not tell two files apart: keyIsBytes).
		k.wait = sha256Hex(f.bytes).then((x) => {
			k.key = x ? "sha256:" + x : "name:" + f.name + ":" + f.bytes.length;
			api.machine.snapKeyDone();
			return k.key;
		});
		fileKeys.set(f.bytes, k);
	}
	return k;
}
const keysOf = ({ image: img, initrd: ird }) => (img ? ird ? [img, ird] : [img] : []).map(fileKey);

// The identity of a kernel and its initrd (the machine's), or null while it
// is computed or without one; and a promise of it.
function snapKernelKey(files = kernelFiles()) {
	const keys = keysOf(files);
	return keys.length && keys.every((k) => k.key) ? keys.map((k) => k.key).join("+") : null;
}
const snapKeyWait = (files = kernelFiles()) => Promise.all(keysOf(files).map((k) => k.wait)).then((keys) => keys.join("+") || null);
// Whether a key is of the bytes, not of a name and a size.
const keyIsBytes = (key) => !/(^|\+)name:/.test(key);

// ---- what a record and a machine are, for recdiff.js (plan A3n) ------------

// The listed kernel of a name, and the initrd it brings.
const rdListed = (name) => kernels.find((k) => k.name === name) || null;
const rdOwn = (k) => (k && k.initrd ? k.initrd.split("/").pop() : null);

// The machine as it is (where: what the text calls it; withRam: its RAM
// size counts, as for a Restore).
function rdMachine(where = "this machine", withRam = false) {
	const { image: img, initrd: ird } = kernelFiles();
	const fk = (f) => (f ? fileKey(f).key : null);
	// (A bzImage from disk is no listed kernel, whatever its bytes: A3p.)
	const ent = img && !img.disk ? rdListed(img.from || img.name) : null;
	return { kernel: img ? img.name : "", initrd: ird ? ird.name : null, own: rdOwn(ent), entry: ent ? ent.name : null,
		kKey: fk(img), iKey: fk(ird), whole: snapKernelKey(), build: img ? imageLabel(img) : "", rebuilt: !!(img && img.build),
		...(withRam ? { ram: emuRam } : {}), dbg: noDebugger(), where };
}

// The initrd a Switch or a Replay boots for record rec on the listed kernel
// k (kernel.js loadKernel's want): "own", the one k brings, or "none", as
// rec was made; "keep": the one picked from disk stays (it is rec's, or the
// reason says to pick it). A3o: a switch kept a picked initrd also where
// the record was made with the kernel's own, and no step brought that back.
const rdWant = (rec, k) => (!rec ? "keep" : !rec.initrd ? "none" : rec.initrd === rdOwn(k) ? "own" : "keep");

// The machine a load of the listed kernel k would boot: its initrd, or one
// picked from disk, which stays (kernel.js), or (rec) the initrd rdWant
// says. Its kernel's bytes are known only where k's shipped kernel runs now
// (a record of another build seen on another kernel is placed by function and
// line after the switch, E8), the initrd's where it stays or is the one loaded.
function rdBootOf(k, where, rec = null) {
	const want = rdWant(rec, k), keep = want === "keep" && !!initrd && !initrd.entry;
	const ird = want === "none" ? null : keep ? initrd.name : rdOwn(k);
	// (A3s: by the listed entry running, not by the image's name.)
	const m = rdMachine(), same = m.entry === k.name && !m.rebuilt;
	const irdKnown = keep || (!!ird && !!initrd && initrd.entry === k.name);
	return { kernel: k.name, initrd: ird, own: rdOwn(k), entry: k.name, kKey: same ? m.kKey : null, iKey: irdKnown ? fileKey(initrd).key : null,
		whole: null, build: k.name + " (shipped)", rebuilt: false, dbg: noDebugger(), where };
}

// The machine a Switch for rec boots (k: the listed kernel of rec's name):
// the image running, booted again with rec's initrd, where rec is of that
// image (no kernel or build differs: also a kernel rebuilt here, or loaded
// from disk); else a load of k.
function rdSwitchBoot(rec, k, where) {
	const m = rdMachine(where);
	if (recDiff(rec, m).some((p) => p === "kernel" || p === "build"))
		return { boot: rdBootOf(k, where, rec), reuse: false };
	const want = rdWant(rec, k);
	if (want === "keep")
		return { boot: m, reuse: true };
	const ird = want === "none" ? null : rdOwn(k);
	return { boot: { ...m, initrd: ird, iKey: ird && initrd && initrd.entry === k.name ? m.iKey : null }, reuse: true };
}

// Why a Switch cannot make record rec (a bookmark's, a snapshot's) of the
// listed kernel k this machine's and what to do, or "" (it can). A kernel
// rebuilt in the page is said against the machine running (only its edits
// make its bytes). A3p: one function for the bookmarks and the Snapshots
// tab (the tab's said "not one of the listed kernels" for a rebuilt kernel
// and left out "then use its Switch again").
function rdSwitchCant(rec, k) {
	const files = (m) => recDiff(rec, m).filter((p) => p === "kernel" || p === "build" || p === "initrd");
	if (rec.rebuilt) {
		const m = rdMachine(), d = files(m);
		if (d.includes("kernel") || d.includes("build"))
			return recSay(d, rec, m, true);
	}
	const { boot } = rdSwitchBoot(rec, k, "the switch's boot"), d = files(boot);
	// An initrd from disk is picked on the kernel running and kept by the switch.
	// (Not k's shipped kernel running: the initrd picked, its Switch still loads k.)
	const m = rdMachine();
	return !d.length ? "" : recSay(d, rec, boot, true) + ((m.entry !== k.name || m.rebuilt) && d.includes("initrd") ? ", then use its Switch again" : "");
}

// The listed entry a kernel's files are, or null: the one whose shipped
// bzImage has the bytes of kKey (kernels.json "sha256"). Of two entries of
// one bzImage (debian-6.1-686 and debian-6.1-686-initrd), the one whose own
// initrd is ird ({ name, key }: by its bytes, kernels.json "initrd_sha256",
// else by its name), else one without an initrd of its own; then the one of
// the command line given. A3t: the Machine tab's note on a bzImage from disk
// decided before an initrd was picked and ignored it ("pick debian-6.1-686"
// with -initrd's initrd.img loaded, while a bookmark made there said
// -initrd); the note, a record's row, its Switch and what that loads all
// come from this function now.
function rdEntryOf(kKey, ird, cmdline = null) {
	const sha = typeof kKey === "string" && kKey.startsWith("sha256:") ? kKey.slice(7) : "";
	const ks = sha ? kernels.filter((k) => k.sha256 === sha) : [];
	const isOwn = (k) => !!ird && !!k.initrd && (k.initrd_sha256 && /^sha256:/.test(ird.key || "") ? ird.key === "sha256:" + k.initrd_sha256 : ird.name === rdOwn(k));
	const mine = ks.filter(isOwn), bare = ks.filter((k) => !k.initrd);
	const pool = mine.length ? mine : bare.length ? bare : ks;
	return pool.find((k) => cmdline !== null && (k.cmdline || DEFAULT_CMDLINE) === cmdline) || pool[0] || null;
}

// The listed entry the files loaded now are (the next boot's: the Machine
// tab's kernel, initrd and command line), where the kernel is a bzImage from
// disk; null for a listed or rebuilt kernel, or while a file's hash is computed.
function rdDiskEntry() {
	if (!image || !image.disk)
		return null;
	const kKey = fileKey(image).key, iKey = initrd ? fileKey(initrd).key : null;
	if (!kKey || (initrd && !iKey))
		return null;
	return rdEntryOf(kKey, initrd ? { name: initrd.name, key: iKey } : null, cmdline());
}

// A bookmark, a snapshot and a recorded run as records (own: the initrd
// its kernel's listed entry brings). A3q: one made on a bzImage from disk
// with a listed kernel's bytes is that kernel's (seen on another kernel it
// said "not one of the listed kernels" and its Switch refused).
function rdRec(kernelName, key, build) {
	const r = rdFromKey(kernelName, key), rebuilt = r.kernel.includes(RB_SUFFIX);
	let k = rdListed(r.kernel.replace(RB_SUFFIX, ""));
	if (!k && !rebuilt && (k = rdEntryOf(r.kKey, r.initrd ? { name: r.initrd, key: r.iKey } : null)))
		r.kernel = k.name;
	// A3u: an initrd of another name with the bytes of the kernel's own is
	// its own (a renamed copy: the Switch asked to pick that file again).
	if (k && k.initrd_sha256 && r.initrd && r.iKey === "sha256:" + k.initrd_sha256)
		r.initrd = rdOwn(k);
	return { ...r, own: rdOwn(k), entry: k ? k.name : null, build: build || "", rebuilt };
}
// The kernel a Switch loads for a record made on kernel name (with key), and
// name as a row says it. A3r: one of a bzImage from disk with a listed
// kernel's bytes loads that kernel ("Load mini.bin" loaded minified-linux).
function rdLoads(name, key) {
	const rec = rdRec(name, key, ""), k = rdListed(rdFamily(rec.kernel)), own = String(name).split(" + ")[0];
	const as = k && k.name !== rdFamily(own) ? k.name : "";
	// (A3u: with the initrd it loads, the kernel's own where a renamed copy of it was picked.)
	return { name: as ? as + (rec.initrd ? " + " + rec.initrd : "") : name, said: as ? name + ", with the bytes of " + as : name };
}
const rdOfBm = (b) => rdRec(b.kernel, b.kernelKey, b.build);
const rdOfSnap = (s) => rdWithRam(rdRec(s.kernel, s.kernelKey, s.build), s.ram);

// A3u: a record (rec) with its snapshot's RAM size, and (ramNo) whether this
// page refuses to boot its kernel with that size: { kernel, need }, or null.
// An older page (109c2558a) booted debian-6.1-686 at 32 MB; a1a3dc60c
// refuses a compressed kernel whose decompressor writes past the end of RAM.
// The kernel's least RAM: from the header of the image loaded where rec is of
// its bytes, else kernels.json "min_ram" of rec's listed kernel; not known
// otherwise (the boot then refuses and says why, boot.js).
// A3v: ramKnown, whether that size is known (a bzImage from disk of no listed
// kernel's bytes, not loaded: not known, so no text says to boot with a size).
function rdWithRam(rec, ram) {
	const n = rdNeed(rec);
	return { ...rec, ram, ramNo: n.need > ram ? { kernel: n.kernel, need: n.need } : null, ramKnown: n.known };
}
// The least RAM this page boots rec's kernel with, by the rule above: { kernel, need, known }.
function rdNeed(rec) {
	const own = image && fileKey(image).key, same = !!own && /^sha256:/.test(own) && own === rec.kKey;
	const k = rdListed(rec.entry || rdFamily(rec.kernel));
	if (same)
		return { kernel: image.from || image.name, need: bootRamNeed(image.hdr), known: true };
	return k && typeof k.min_ram === "number" ? { kernel: k.name, need: k.min_ram, known: true } : { kernel: rec.kernel, need: 0, known: false };
}
const rdOfRun = (run) => ({ ...rdRec(run.kernel + (run.initrd ? " + " + run.initrd : ""), run.kernelKey, run.kernelBuild), noun: "the run" });
// A3v: why run cannot be replayed at its RAM size wherever it boots (its
// kernel's least RAM, rdNeed), or "". A bookmark whose run this says and
// whose snapshot cannot be restored here has nothing that gets to it.
function rdRunNo(run) {
	const n = rdNeed(rdOfRun(run));
	return n.need > run.ram ? "the run was made with " + kib(run.ram) + " of RAM, and this page does not boot " + n.kernel + " with that size (it needs " +
		kib(n.need) + "), so it cannot be replayed here" : "";
}
// A3x: whether this page knows the least RAM of run's kernel (not for a
// bzImage from disk of no listed kernel's bytes until it is loaded).
const rdRunKnown = (run) => rdNeed(rdOfRun(run)).known;
// A3y: after "load that bzImage from disk", the RAM caveat where that size is
// not known before the file is loaded (what: "its run", "it"), or "" (the M0
// row and the M0 and M1 link notes said only "Load that bzImage from disk").
// A3z: after a semicolon, not in brackets: it follows "(Machine tab)" (the
// mod.bin row's titles read "(Machine tab) (its run was made ...)").
const rdRamUnknownSay = (what, ram) => "; " + what + " was made with " + kib(ram) +
	" of RAM, and this page cannot tell before the file is loaded whether it boots that bzImage with that size";
const rdRunRamSay = (run) => (run && !rdRunKnown(run) ? rdRamUnknownSay("its run", run.ram) : "");

export { sha256Hex, kernelFiles, snapKernelKey, snapKeyWait, keyIsBytes, rdListed, rdOwn, rdMachine, rdWant, rdBootOf, rdSwitchBoot, rdSwitchCant, rdDiskEntry,
	rdLoads, rdOfBm, rdOfSnap, rdOfRun, rdWithRam, rdRunNo, rdRunKnown, rdRamUnknownSay, rdRunRamSay };
