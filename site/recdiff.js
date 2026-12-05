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
//   ram: its snapshot's RAM size (a Restore), else undefined;
//   snap: its snapshot { name, state: "here", "gone" (deleted from this
//   browser), "elsewhere" (made in another one) or "unknown" }, or null;
//   run: its recorded run, if any; noun: what the texts call it ("it").
// A machine: { kernel, initrd, own, kKey, iKey, build, rebuilt, ram, dbg, where }
//   own: the initrd the listed kernel of that name brings ("initrd.img"), or null;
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

// What differs: the parts, in RD_PARTS order.
function recDiff(rec, m) {
	const out = [];
	if (rdFamily(rec.kernel) !== rdFamily(m.kernel))
		out.push("kernel");
	// (A key of another form that differs where the names do not: the kernel's.)
	else if (rdSame(rec.kKey, m.kKey) ? rec.kKey !== m.kKey : rec.kernel !== m.kernel ||
		(!!rec.odd && !!m.whole && rec.whole !== m.whole && (rec.initrd || null) === (m.initrd || null)))
		out.push("build");
	if ((rec.initrd || null) !== (m.initrd || null) || (rec.initrd && rdOther(rec.iKey, m.iKey)))
		out.push("initrd");
	if (rec.ram !== undefined && m.ram !== undefined && rec.ram !== m.ram)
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
	ram: (rec, m) => rdIt(rec) + " was taken with " + kib(rec.ram) + " of RAM, and " + m.where + " has " + kib(m.ram),
	debugger: (rec, m) => m.dbg.replace(/^T/, "t"),
	browser: (rec) => rdIts(rec) + " snapshot “" + rec.snap.name + "” " + (rec.snap.state === "gone" ? "was deleted from this browser" :
		rec.snap.state === "elsewhere" ? "was taken in another browser (snapshots stay in the browser that took them)" :
			"is not in this browser (deleted, or taken in another one)"),
};

// What to do about each part, where something can be done; listed: the
// record's kernel is one of the listed kernels.
const RD_TODO = {
	kernel: (rec, m, listed) => (listed ? "its Switch in this list loads " + rdFamily(rec.kernel) : "load that bzImage from disk (Machine tab)"),
	build: (rec, m, listed) => (rec.rebuilt ? "rebuild and boot with that build's edits (the same edits give the same bytes)" :
		m.rebuilt && listed ? "its Switch in this list loads the shipped " + rdFamily(rec.kernel) : "load that build's bzImage from disk (Machine tab)"),
	// The initrd a listed kernel brings (rec.own) is the site's: it cannot be
	// picked from disk, a load of that kernel brings it (also its Switch, where
	// the kernel differs too), once one picked from disk is cleared.
	initrd: (rec, m, listed, parts) => !rec.initrd ? "clear the initrd (Machine tab)" :
		rec.initrd === rec.own ? (m.initrd && m.initrd !== m.own ? "clear the initrd “" + m.initrd + "” (Machine tab): " + rdFamily(rec.kernel) +
			" boots with its own “" + rec.own + "”" : parts.includes("kernel") ? "" : "pick " + rdFamily(rec.kernel) +
			" in the Kernel menu (Machine tab): it boots with its own “" + rec.own + "”") :
			rec.initrd === m.initrd ? "pick the file “" + rec.initrd + "” it was made with (Machine tab)" : "pick the initrd “" + rec.initrd + "” (Machine tab)",
	ram: () => "boot with that size (Machine tab)",
	debugger: () => "",
	browser: (rec) => (rec.run ? "its Replay gets there again" : ""),
};

// What to do comes in this order: an initrd is picked or cleared on the
// kernel running, and a switch keeps it.
const RD_TODO_ORDER = ["initrd", "kernel", "build", "ram", "debugger", "browser"];

// The reason and what to do, as one text: "why; why. Todo, then todo"
// (the caller ends the sentence), or "" when nothing differs.
function recSay(parts, rec, m, listed = false) {
	if (!parts.length)
		return "";
	const t = RD_TODO_ORDER.filter((p) => parts.includes(p)).map((p) => RD_TODO[p](rec, m, listed, parts)).filter(Boolean).join(", then ");
	return parts.map((p) => RD_WHY[p](rec, m)).join("; ") + (t ? ". " + t[0].toUpperCase() + t.slice(1) : "");
}

export { RD_RB, RD_PARTS, RD_WHY, RD_TODO, rdFamily, rdKeyParts, rdFromKey, recDiff, recSay };
