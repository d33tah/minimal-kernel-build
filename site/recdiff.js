"use strict";
// What differs between a record (a bookmark, a snapshot, a recorded run)
// and a machine: the one running, or the one an action would boot. Every
// reason the bookmarks list, Restore, Replay, Switch and a link give comes
// from this one comparison (plan A3n: earlier each message guessed from one
// field, and named the build where only the initrd's bytes differed, the
// kernel where only the initrd did, "pick that initrd" for the site's own).
// No page state here: bookmarks.js, snapshots.js and replay.js describe
// the record and the machine (suite bmapply walks every combination).
//
// A record: { kernel, initrd, own, kKey, iKey, build, rebuilt, ram, snap, run, noun }
//   kernel, initrd: the names it was made with (initrd null without one);
//   own: the initrd the listed kernel of that name brings, or null;
//   kKey, iKey: the files' identities (filekey.js: "sha256:..." or, without
//   WebCrypto, "name:file:size"), null where not known;
//   build: the label of the build it was made on (buildmap.js), or "";
//   rebuilt: made on a kernel rebuilt in the page;
//   ram: its snapshot's RAM size (a Restore), else undefined; ramNo: this
//   page does not boot its kernel with that size, { kernel, need } (filekey.js rdWithRam);
//   ramKnown: false where that least size is not known;
//   runNo: its run cannot be replayed at its RAM size; dead: no step gets
//   to it here (bmwhy.js bmDead: a text, or true where the row says it);
//   snap: its snapshot { name, state: "here", "gone" (deleted from this
//   browser), "elsewhere" (made in another one), "unknown", or "other" (it
//   is here, but of another run: other, what that differs in) }, or null;
//   run: its recorded run, if any; noun: what the texts call it ("it");
//   entry: the listed kernel it was made on (its family), or null.
// A machine: { kernel, initrd, own, kKey, iKey, build, rebuilt, ram, dbg, where, entry }
//   own: the initrd the listed kernel of that name brings ("initrd.img"), or null;
//   entry: the listed kernel it runs (or rebuilt), null for one from disk;
//   dbg: why the debugger is off (page.js noDebugger), or "";
//   where: what the text calls it ("this machine", "the replay's boot").

import { kib } from "./util.js";

const RD_RB = " (rebuilt here)"; // buildmap.js RB_SUFFIX (no page imports here)
// The parts in the order the texts name them.
const RD_PARTS = ["kernel", "build", "initrd", "ram", "debugger", "browser"];

const rdFamily = (name) => String(name || "").replace(RD_RB, "");
const rdKind = (key) => (typeof key === "string" ? key.slice(0, key.indexOf(":") + 1) : "");

// "sha256:a+sha256:b" -> ["sha256:a", "sha256:b"]; a key of another form
// (an old page's, a made-up one) -> null.
function rdKeyParts(key) {
	if (typeof key !== "string")
		return null;
	const p = key.split(/\+(?=sha256:|name:)/);
	return p.length <= 2 && p.every((x) => /^(sha256|name):./.test(x)) ? p : null;
}

// A record's fields from its kernel name ("name + initrd", snapKernelName)
// and its whole key.
function rdFromKey(kernelName, key) {
	const [kernel, initrd = null] = String(kernelName || "").split(" + ");
	const p = rdKeyParts(key);
	// A key of another form (odd) is compared whole: it then decides only
	// between "the same" and "another build".
	return { kernel, initrd, kKey: p ? p[0] : null, iKey: p && p[1] ? p[1] : null, whole: key || null, odd: !!key && !p };
}

// Two identities differ: only when both are known and of the same kind
// (a SHA-256 and a name with a size cannot be compared).
const rdSame = (a, b) => !!a && !!b && rdKind(a) === rdKind(b);
const rdOther = (a, b) => rdSame(a, b) && a !== b;

// The three identities of a kernel (plan A3s), each decided here only:
// - the listed entry (kernels.json): its bytes with its own command line,
//   initrd and RAM (debian-6.1-686 and debian-6.1-686-initrd share a bzImage);
//   null where one side is not a listed kernel (a bzImage from disk);
// - the bytes: by the files' keys (A3o: the same bytes are the same kernel,
//   whatever the file is called); null where they cannot be compared;
// - the file name: only what a file is called (a bzImage from disk, a record
//   of an older page), used where neither of the others decides.
const rdEntrySame = (a, b) => (a.entry && b.entry ? a.entry === b.entry : null);
const rdBytesSame = (a, b) => (rdSame(a.kKey, b.kKey) ? a.kKey === b.kKey : null);
const rdNameSame = (a, b) => rdFamily(a.kernel) === rdFamily(b.kernel);

// Which kernel part differs: "kernel", "build" (the same kernel or file of
// other bytes) or "".
function rdKernelPart(rec, m) {
	const entry = rdEntrySame(rec, m), bytes = rdBytesSame(rec, m);
	if (entry === false)
		return "kernel";
	if (bytes === true)
		return "";
	if (entry === true)
		return bytes === false || rec.rebuilt !== m.rebuilt || rdOddOther(rec, m) ? "build" : "";
	// (A file of the same name: other bytes are another build of it.)
	return !rdNameSame(rec, m) ? "kernel" : bytes === false || (bytes === null && (rec.kernel !== m.kernel || rdOddOther(rec, m))) ? "build" : "";
}
// A record's key of another form (an old page's) that differs from the machine's whole key.
const rdOddOther = (rec, m) => !!rec.odd && !!m.whole && rec.whole !== m.whole && (rec.initrd || null) === (m.initrd || null);

// What differs: the parts, in RD_PARTS order.
function recDiff(rec, m) {
	const out = [], k = rdKernelPart(rec, m);
	if (k)
		out.push(k);
	// (A3u: by its bytes where both are known: a renamed copy of an initrd is that initrd.)
	const sameBytes = !!rec.initrd && !!m.initrd && rdKind(rec.iKey) === "sha256:" && rec.iKey === m.iKey;
	if (!sameBytes && ((rec.initrd || null) !== (m.initrd || null) || (rec.initrd && rdOther(rec.iKey, m.iKey))))
		out.push("initrd");
	if (rec.ram !== undefined && (rec.ramNo || (m.ram !== undefined && rec.ram !== m.ram)))
		out.push("ram");
	if (m.dbg)
		out.push("debugger");
	if (rec.snap && rec.snap.state !== "here")
		out.push("browser");
	return out;
}

// A record's build as the texts say it.
const rdBuildOf = (rec) => rec.build || (rec.rebuilt ? "a build of " + rdFamily(rec.kernel) + " made in the page" : "another build of " + rdFamily(rec.kernel));

// Why: each part that differs, said with both sides (rec.noun: what the
// record is called, "it" by default).
const rdIt = (rec) => rec.noun || "it";
const rdIts = (rec) => (rec.noun ? rec.noun + "'s" : "its");
const RD_WHY = {
	kernel: (rec, m) => rdIt(rec) + " is for " + rec.kernel + ", and " + m.where + " has " + (m.kernel || "no kernel"),
	build: (rec, m) => rdIt(rec) + " was made on " + rdBuildOf(rec) + ", and " + m.where + " has " + (m.build || m.kernel),
	initrd: (rec, m) => !rec.initrd ? rdIt(rec) + " was made without an initrd, and " + m.where + " has “" + m.initrd + "”" :
		!m.initrd ? rdIt(rec) + " was made with the initrd “" + rec.initrd + "”, and " + m.where + " has none" :
			rec.initrd !== m.initrd ? rdIt(rec) + " was made with the initrd “" + rec.initrd + "”, and " + m.where + " has “" + m.initrd + "”" :
				rdIts(rec) + " initrd “" + rec.initrd + "” had other bytes than the “" + m.initrd + "” " + m.where + " has (another file of that name)",
	// (A3u: a size this page no longer boots its kernel with: no step can give it.
	// A3v: the machine's size only where it differs; bmrnd seed 7108 read
	// "taken with 32,768 KiB of RAM, and this machine has 32,768 KiB".)
	ram: (rec, m) => rdIt(rec) + " was taken with " + kib(rec.ram) + " of RAM" + (m.ram !== undefined && m.ram !== rec.ram ? ", and " + m.where + " has " + kib(m.ram) : "") +
		(!rec.ramNo ? "" : "; this page does not boot " + rec.ramNo.kernel + " with that size (it needs " + kib(rec.ramNo.need) + "), so it cannot be restored here"),
	debugger: (rec, m) => m.dbg.replace(/^T/, "t"),
	browser: (rec) => rdIts(rec) + " snapshot “" + rec.snap.name + "” " + (rec.snap.state === "gone" ? "was deleted from this browser" :
		rec.snap.state === "elsewhere" ? "was taken in another browser (snapshots stay in the browser that took them)" :
			rec.snap.state === "other" ? "is of another run that had the same instruction count (" + rec.snap.other.join(", ") + ")" :
				"is not in this browser (deleted, or taken in another one)"),
};

// What to do. A3o: each step is one a user can do here and that does it
// (suite bmapply's bmfollow.py does each): "clear the initrd" booted no
// initrd where the kernel's own was meant, and "pick it in the Kernel menu"
// named the kernel picked there already.
//
// Whether a Switch is what to do (listed: the record's kernel is one of the
// listed kernels, and the text is said where its Switch is). A Switch boots
// that kernel with the initrd the record was made with when that is the
// kernel's own or none (filekey.js rdSwitchBoot), and at its snapshot's RAM:
// not a kernel rebuilt in the page (only its edits make its bytes) or a
// build of other bytes.
function rdSwitches(parts, rec, m, listed) {
	if (!listed)
		return false;
	if (parts.includes("kernel") || parts.includes("build"))
		return !rec.rebuilt && (parts.includes("kernel") || m.rebuilt);
	// The same kernel: the Switch boots it again with its own initrd.
	return parts.includes("initrd") && !!rec.initrd && rec.initrd === rec.own;
}

// The Switch's step: what it loads, with what initrd and RAM.
function rdSwitchSay(parts, rec, m) {
	const ird = !parts.includes("initrd") ? "" : !rec.initrd ? " without an initrd" : rec.initrd === rec.own ? " with its own “" + rec.own + "”" : "";
	return "its Switch in this list " + (parts.includes("kernel") || parts.includes("build") ? "loads " : "boots ") +
		(parts.includes("build") ? "the shipped " : "") + rdFamily(rec.kernel) + ird + (parts.includes("ram") ? (ird ? " and " : " with ") + kib(rec.ram) + " of RAM" : "");
}

const RD_REBUILD = "rebuild and boot with that build's edits (the same edits give the same bytes)";

// The steps, in the order to do them: an initrd from disk is picked on the
// kernel running, and a switch keeps it.
function recTodo(parts, rec, m, listed) {
	// A3u: a snapshot of a size this page refuses for its kernel: no step
	// restores it here (RD_WHY.ram says so; it said "boot with that size").
	// A3v: nor anything for a position no step gets to here (rec.dead: its
	// snapshot not restorable here and its run not replayable at its RAM; the
	// row said "Its Switch in this list loads ..., then its Replay gets there
	// again", and both were refused).
	if (rec.ramNo || rec.dead)
		return "";
	const out = [], sw = rdSwitches(parts, rec, m, listed);
	if (parts.includes("initrd") && rec.initrd && rec.initrd !== rec.own)
		out.push(rec.initrd === m.initrd ? "pick the file “" + rec.initrd + "” it was made with (Machine tab)" : "pick the initrd “" + rec.initrd + "” (Machine tab)");
	// One made without an initrd, on the kernel running: none is booted.
	if (parts.includes("initrd") && !rec.initrd && !sw)
		out.push("clear the initrd (Machine tab)");
	// (A3y: with the RAM caveat where the size is not known before the file is
	// loaded, unless the Replay step below says it.)
	const replays = parts.includes("browser") && rec.run && !rec.runNo;
	if (sw)
		out.push(rdSwitchSay(parts, rec, m));
	else if (parts.includes("kernel"))
		out.push(!listed ? "load that bzImage from disk (Machine tab)" + (replays ? "" : rec.loadSay || "") :
			"pick " + rdFamily(rec.kernel) + " in the Kernel menu (Machine tab), then " + RD_REBUILD);
	else if (parts.includes("build"))
		out.push(rec.rebuilt ? RD_REBUILD : "load that build's bzImage from disk (Machine tab)");
	// (A kernel's own initrd where no Switch brings it: a build to make
	// first; then its row says the Switch.)
	// (A3v: not where the size is not known, a bzImage from disk not loaded:
	// loaded, its row knows whether this page boots it with that size.)
	if (parts.includes("ram") && !sw && (rec.ramKnown !== false || !out.length))
		out.push("boot with that size (Machine tab)");
	// (A3v: rec.runNo, a run this page cannot replay at its RAM size. A3x:
	// rec.runKnown false, its kernel's least RAM not known before the file is
	// loaded: "its Replay gets there again" was a dead end at a size refused.)
	if (replays)
		out.push(rec.runKnown === false ? "its Replay gets there if this page boots that bzImage with " + kib(rec.run.ram) +
			" of RAM, which it cannot tell before the file is loaded" : "its Replay gets there again");
	return out.join(", then ");
}

// The reason and what to do, as one text: "why; why. Todo, then todo"
// (the caller ends the sentence), or "" when nothing differs. A3v: where no
// step gets to it, rec.dead as a text says why (a status line; a row, with
// rec.dead true, says it once under its reasons).
function recSay(parts, rec, m, listed = false) {
	if (!parts.length)
		return "";
	const t = recTodo(parts, rec, m, listed) || (typeof rec.dead === "string" ? rec.dead : "");
	return parts.map((p) => RD_WHY[p](rec, m)).join("; ") + (t ? ". " + t[0].toUpperCase() + t.slice(1) : "");
}

export { RD_RB, RD_PARTS, RD_WHY, rdFamily, rdKeyParts, rdFromKey, recDiff, recSay, rdSwitches };
