"use strict";
// Why a bookmark's Switch, Restore or jump cannot work on the machine, and
// what to do about it (bookmarks.js shows it): each from what differs
// between the bookmark and the machine, or the machine a switch would boot
// (recdiff.js, plan A3n).

import { emulator } from "./page.js";
import { kib } from "./util.js";
import { rdMachine, rdSwitchCant, rdOfBm, rdListed, rdWithRam, rdRunNo, rdRunKnown, rdRunRamSay } from "./filekey.js";
import { recDiff, recSay, rdFamily } from "./recdiff.js";
import { bmSnap, bmSnapState } from "./bmdata.js";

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
		return bmDead(b) || "“" + rec.kernel + "” is not one of the listed kernels: load that bzImage from disk (Machine tab)" +
			(rec.initrd ? " with the initrd “" + rec.initrd + "”" : "") + bmLoadSay(b);
	return rdSwitchCant(rec, k) || bmDead(b);
}

// Why no step in this page gets to position b, or "" (one does, or none is
// known to fail). A3u: one whose snapshot (and run) were made at a RAM size
// this page refuses for its kernel (an older page's, 109c2558a): nothing a
// switch boots brings it back, so its Switch says why (a1a3dc60c:
// "Switching..." 120 s). A3v: also one whose snapshot is not in this browser
// (made without one, or opened from a link or an import) and whose run is of
// such a size: its row said "Its Switch in this list loads debian-6.1-686,
// then its Replay gets there again", and both were refused.
function bmDead(b) {
	if (b.kind !== "pos")
		return "";
	const rec = rdOfBm(b), { held: s, other } = bmSnap(b);
	const sNo = s ? rdWithRam(rec, s.ram).ramNo : null, runNo = b.t.run ? rdRunNo(b.t.run) : "";
	if (sNo && (!b.t.run || runNo))
		return "its snapshot was taken with " + kib(s.ram) + " of RAM, and this page does not boot " + sNo.kernel + " with that size (it needs " +
			kib(sNo.need) + "), so it cannot be restored here" + (b.t.run ? ", nor its run replayed" : "");
	return s || !runNo ? "" : runNo + (b.t.snap ? ", and its snapshot “" + (b.t.snapName || b.t.snap) + "” is " +
		(other ? "of another run" : "not in this browser") : "");
}

// The record of b where no step gets to it (A3v): true for its row (which
// says so once under its reasons), the text for a status line.
// (loadSay: the RAM caveat after "load that bzImage from disk", recdiff.js recTodo.)
const bmRecDead = (b, text) => {
	const d = bmDead(b);
	return { ...rdOfBm(b), ...(d ? { dead: text ? d : true } : {}), loadSay: bmLoadSay(b) };
};

// A3y: a position whose run was made on a bzImage from disk of no listed
// kernel's bytes: that this page cannot tell before the file is loaded
// whether it boots it with the run's RAM, or "".
const bmLoadSay = (b) => (b.kind === "pos" && b.t.run ? rdRunRamSay(b.t.run) : "");

// A row's last words where nothing gets to b, or "".
const bmDeadSay = (b) => (bmDead(b) ? "Nothing in this page gets to this position." : "");

// Why its Go or a link cannot open b, as its row says it, or "" (A3w: a link
// to such a position booted its kernel at another size and said "At ...",
// and so did Go on its row).
const bmGoDead = (b) => (bmDead(b) ? "“" + b.name + "” was not opened: " + bmDead(b) + ". " + bmDeadSay(b) : "");

// Whether b's snapshot held here was taken at a size this page refuses for
// its kernel (A3v: with no machine running, a boot refused, its row's
// Restore said "the machine goes back to this position").
const bmSnapNo = (b, held) => !!rdWithRam(rdOfBm(b), held.ram).ramNo;

// A3za: a snapshot of the same count that an older page tied to a bookmark,
// where one of them does not have its run to compare (bmdata.js bmSnap).
const bmSnapMay = (held) => "Its snapshot “" + held.name + "” may be of another run that had the same instruction count " +
	"(an older page saved one of them without its run).";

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
	const rec = bmRecDead(b, true), m = rdMachine(), d = bmFilesOf(rec, m);
	return d.includes("kernel") || d.includes("initrd") ? bmSayNot(b, rec, m, d) : "";
}

// Why b's snapshot (held, or null when this browser does not have it)
// cannot be restored on this machine: its files, its RAM, its browser; or
// "". on: its Restore is there and on (pressed, it says why again).
function bmSnapWhy(b, held, on) {
	// The bookmark's files, its snapshot's RAM.
	// (A3v: without it here, its run as this page can replay it.)
	const rec = held ? { ...rdWithRam(rdOfBm(b), held.ram), noun: "its snapshot" } :
		{ ...bmRecDead(b, false), snap: { name: b.t.snapName || b.t.snap, state: bmSnapState(b, null), other: bmSnap(b).other }, run: b.t.run, runNo: b.t.run ? rdRunNo(b.t.run) : "",
			runKnown: !b.t.run || rdRunKnown(b.t.run) };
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
	const rec = bmRecDead(b, false), m = rdMachine(), d = bmFilesOf(rec, m), listed = !!rdListed(rdFamily(rec.kernel));
	return d.length === 1 && d[0] === "kernel" && listed && !bmSwitchCant(b) ? "" : "Not for this machine: " + recSay(d, rec, m, listed) + ".";
}

export { bmSwitchCant, bmSwitchWhy, bmBuildSwitch, bmNotHere, bmSnapWhy, bmRowFilesWhy, bmDeadSay, bmGoDead, bmDead, bmSnapNo, bmSnapMay };
