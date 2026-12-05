"use strict";
// Why a bookmark's Switch, Restore or jump cannot work on the machine, and
// what to do about it (bookmarks.js shows it): each from what differs
// between the bookmark and the machine, or the machine a switch would boot
// (recdiff.js, plan A3n).

import { image, emulator } from "./page.js";
import { rdMachine, rdBootOf, rdOfBm, rdListed } from "./filekey.js";
import { recDiff, recSay, rdFamily } from "./recdiff.js";
import { bmSnapState } from "./bmdata.js";

// The files that differ (kernel, build, initrd), and why b was not opened
// on machine m with what to do.
const bmFilesOf = (rec, m) => recDiff(rec, m).filter((p) => p === "kernel" || p === "build" || p === "initrd");
const bmSayNot = (b, rec, m, d) => "“" + b.name + "” was not opened: " + recSay(d, rec, m, !!rdListed(rdFamily(rec.kernel))) + ".";

// Why a switch cannot open b, or "" (it can). A3n: from what the switch's
// boot would differ in (a switch keeps an initrd picked from disk): it said
// "pick that initrd" for a kernel's own (the site's) initrd and "not one of
// the listed kernels" for a kernel rebuilt in the page.
function bmSwitchWhy(b) {
	const rec = rdOfBm(b), k = rdListed(rdFamily(rec.kernel));
	if (!k)
		return "“" + rec.kernel + "” is not one of the listed kernels: load that bzImage from disk (Machine tab)" + (rec.initrd ? " with the initrd “" + rec.initrd + "”" : "") +
			" to use “" + b.name + "”.";
	const boot = rdBootOf(k, "the switch's boot"), d = bmFilesOf(rec, boot);
	// An initrd from disk is picked on the kernel running and kept by the switch.
	return !d.length ? "" : bmSayNot(b, rec, boot, d).slice(0, -1) + (image && image.name !== k.name && d.includes("initrd") ? ", then use its Switch again." : ".");
}

// Why the machine is not b's, and what to do about it ("" once it is).
function bmNotHere(b) {
	const rec = rdOfBm(b), m = rdMachine(), d = bmFilesOf(rec, m);
	return d.includes("kernel") || d.includes("initrd") ? bmSayNot(b, rec, m, d) : "";
}

// Why b's snapshot (held, or null when this browser does not have it)
// cannot be restored on this machine: its files, its RAM, its browser; or
// "". on: its Restore is there and on (pressed, it says why again).
function bmSnapWhy(b, held, on) {
	// The bookmark's files, its snapshot's RAM.
	const rec = held ? { ...rdOfBm(b), ram: held.ram, noun: "its snapshot" } :
		{ ...rdOfBm(b), snap: { name: b.t.snapName || b.t.snap, state: bmSnapState(b, null) }, run: b.t.run };
	const m = rdMachine("this machine", !!held && !!emulator), d = recDiff(rec, m).filter((p) => p !== "debugger");
	const listed = !!rdListed(rdFamily(rec.kernel));
	// Another listed kernel: its Switch boots it at the snapshot's RAM.
	if (listed && d.includes("kernel") && d.every((p) => p === "kernel" || p === "ram"))
		return "";
	return d.length ? (on ? "Restore cannot work here: " : "Restore is off: ") + recSay(d, rec, m, listed) + "." : "";
}

// Why a row of another kernel's or initrd's bookmark cannot be used here,
// where its Switch is not all there is to it.
function bmRowFilesWhy(b) {
	const rec = rdOfBm(b), m = rdMachine(), d = bmFilesOf(rec, m), listed = !!rdListed(rdFamily(rec.kernel));
	return d.length === 1 && d[0] === "kernel" && listed ? "" : "Not for this machine: " + recSay(d, rec, m, listed) + ".";
}

export { bmSwitchWhy, bmNotHere, bmSnapWhy, bmRowFilesWhy };
