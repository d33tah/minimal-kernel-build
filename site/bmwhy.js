"use strict";
// Why a bookmark's Switch, Restore or jump cannot work on the machine, and
// what to do about it (bookmarks.js shows it): each from what differs
// between the bookmark and the machine, or the machine a switch would boot
// (recdiff.js, plan A3n).

import { emulator } from "./page.js";
import { kib } from "./util.js";
import { snapshots } from "./snaprecord.js";
import { rdMachine, rdSwitchCant, rdOfBm, rdListed, rdWithRam, rdRunRamNo } from "./filekey.js";
import { recDiff, recSay, rdFamily } from "./recdiff.js";
import { bmSnapState } from "./bmdata.js";

// The files that differ (kernel, build, initrd), and why b was not opened
// on machine m with what to do.
const bmFilesOf = (rec, m) => recDiff(rec, m).filter((p) => p === "kernel" || p === "build" || p === "initrd");
const bmSayNot = (b, rec, m, d) => "“" + b.name + "” was not opened: " + recSay(d, rec, m, !!rdListed(rdFamily(rec.kernel))) + ".";

// Why a switch cannot open b and what to do, or "" (it can). A3n: from
// what the switch's boot would differ in (a switch keeps an initrd picked
// from disk): it said "pick that initrd" for a kernel's own (the site's)
// initrd and "not one of the listed kernels" for a kernel rebuilt in the
// page. A3o: a switch boots the kernel's own initrd or none where b was
// made so (filekey.js rdSwitchBoot); a kernel rebuilt in the page is said
// against the machine running (its row offered Switch without a word).
// A3p: the same text as the Snapshots tab's Switch (filekey.js rdSwitchCant).
function bmSwitchCant(b) {
	const rec = rdOfBm(b), k = rdListed(rdFamily(rec.kernel));
	if (!k)
		return "“" + rec.kernel + "” is not one of the listed kernels: load that bzImage from disk (Machine tab)" + (rec.initrd ? " with the initrd “" + rec.initrd + "”" : "");
	return rdSwitchCant(rec, k) || bmRamNo(b, rec, k);
}

// A3u: a position whose snapshot (and run) were made at a RAM size this page
// refuses for kernel k (an older page's, 109c2558a): nothing a switch boots
// brings it back, so its Switch says why (a1a3dc60c: "Switching..." 120 s).
function bmRamNo(b, rec, k) {
	const s = b.kind === "pos" && b.t.snap ? snapshots.find((x) => x.id === b.t.snap) : null;
	const sNo = s ? rdWithRam(rec, s.ram).ramNo : null, runNo = b.t.run ? rdRunRamNo(b.t.run, k) : "";
	if (sNo && (!b.t.run || runNo))
		return "its snapshot was taken with " + kib(s.ram) + " of RAM, and this page does not boot " + sNo.kernel + " with that size (it needs " +
			kib(sNo.need) + "), so it cannot be restored here" + (b.t.run ? ", nor its run replayed" : "");
	return !s && runNo ? runNo : "";
}

function bmSwitchWhy(b) {
	const c = bmSwitchCant(b);
	return !c ? "" : rdListed(rdFamily(rdOfBm(b).kernel)) ? "“" + b.name + "” was not opened: " + c + "." : c + " to use “" + b.name + "”.";
}

// A row of another build that can have a Switch: a shipped kernel's
// bookmark seen on one rebuilt in the page (its Switch loads the shipped one).
function bmBuildSwitch(b) {
	const rec = rdOfBm(b);
	return !rec.rebuilt && !!rdListed(rdFamily(rec.kernel)) && rdMachine().rebuilt;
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
	const rec = held ? { ...rdWithRam(rdOfBm(b), held.ram), noun: "its snapshot" } :
		{ ...rdOfBm(b), snap: { name: b.t.snapName || b.t.snap, state: bmSnapState(b, null) }, run: b.t.run };
	const m = rdMachine("this machine", !!held && !!emulator), d = recDiff(rec, m).filter((p) => p !== "debugger");
	const listed = !!rdListed(rdFamily(rec.kernel));
	// Another listed kernel: its Switch boots it at the snapshot's RAM (A3u:
	// unless this page refuses that size for it; the row then says so).
	if (listed && !rec.rebuilt && d.includes("kernel") && d.every((p) => p === "kernel" || (p === "ram" && !rec.ramNo)))
		return "";
	return d.length ? (on ? "Restore cannot work here: " : "Restore is off: ") + recSay(d, rec, m, listed) + "." : "";
}

// Why a row of another kernel's or initrd's bookmark cannot be used here,
// where its Switch is not all there is to it.
function bmRowFilesWhy(b) {
	const rec = rdOfBm(b), m = rdMachine(), d = bmFilesOf(rec, m), listed = !!rdListed(rdFamily(rec.kernel));
	return d.length === 1 && d[0] === "kernel" && listed && !bmSwitchCant(b) ? "" : "Not for this machine: " + recSay(d, rec, m, listed) + ".";
}

export { bmSwitchCant, bmSwitchWhy, bmBuildSwitch, bmNotHere, bmSnapWhy, bmRowFilesWhy };
