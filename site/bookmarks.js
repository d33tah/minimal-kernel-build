"use strict";
// Bookmarks (K1): named places the user adds from many views and jumps
// back to. Uses the page's state and API (page.js: stepper, symbols, srcPanel, tab, ...) and
// S1's kernel identity (snapshots.js snapKernelKey).
//
// A bookmark: { id, name, kind, t, kernel, kernelKey, created, from }.
// kind and its target t:
//   code: { pa }           an instruction or address (Page listing, Code at EIP)
//   page: { page }         a 4 KiB page (Memory grid)
//   line: { path, line }   a source line (Source panel)
//   file: { path }         a whole source file (Source tab)
//   fn:   { pa, name }     a function (Calls box, call stack frame, Source tab)
//   pos:  { pa, eip, steps, icount, sym, snap, snapName }  the machine's position:
//         EIP's physical and virtual address, the stepper's count (the one
//         the Machine tab and snapshot names show), v86's instruction counter
//         (to find the snapshot of the same state) and the snapshot saved with
//         it, if any;
//         run: the run up to there (J4, replay.js), so Replay gets there again.
// kernelKey is S1's identity (SHA-256 of the bzImage and initrd): a
// bookmark is this kernel's when it matches, else another kernel's (listed
// apart with a switch). They are kept in localStorage (small JSON); without
// storage they last until the page is reloaded, and the list says so.
//
// Across builds (E8): build is the label of the build it was made on
// (buildmap.js; its kernel name less " (rebuilt here)" is the kernel the
// build was made from); a bookmark of another build of the
// same kernel (one rebuilt in the page, a hot patch, or the shipped one
// seen from a rebuild) is placed in this one by what stays: code and pos
// keep fn and off (the function holding the address and the offset into
// it) and src { path, line, fh, txt } (its C line, the version of that
// file's text and the line's text); line keeps fh and txt. Lines move
// through the diff of the two texts (bmPlace).
//
// bmdata.js has the list, its storage, the identity, the placing and the
// drafts; this file shows them: the marks, the dialog, jumps, links, the menu's list.

import { realNow } from "./clock.js";
import { $, escHtml, kib, inBoxes } from "./util.js";
import { state, image, stepper, emulator, runState, tab, selectedPage, grid, emuReady, emuRam, noDebugger, bootRefused, api, provide } from "./page.js";
import { setJumpHit, setJumpHitScroll } from "./jumps.js";
import { G } from "./graphdata.js";
import { graphTick } from "./graph.js";
import { srcPanel, openSourceLine, openSourceFile, renderSourcePanel } from "./source.js";
import { snapKernelName, snapshots, snapRefused } from "./snaprecord.js";
import { snapKeyWait, rdOfBm, rdListed, rdOwn, rdWant, rdSwitchBoot, rdLoads } from "./filekey.js";
import { saveSnapshot, restoreSnapshot, snapRestoreWhy, snapsListed, snapsLoaded } from "./snapshots.js";
import { replayRun, replayWhy, replayBoots, runStatus, runCheck } from "./replay.js";
import { hideTip } from "./tips.js";
import { DBG } from "./dbginfo.js";
import { buildFamily, recFamily, imageLabel } from "./buildmap.js";
import { srcOpen } from "./srcview.js";
import { setSettings, setStatus, addRam } from "./machtab.js";
import { rdFamily } from "./recdiff.js";
import { urlGet, urlHas, urlSet, urlDelete, urlSaved, urlRestore } from "./urlparams.js";
import { BM_KINDS, BM, bmSave, bmValid, bmKey, bmGroup, bmDiff, bmBrowser, bmPlace, bmTargetText } from "./bmdata.js";
import { bmSwitchCant, bmSwitchWhy, bmBuildSwitch, bmNotHere, bmSnapWhy, bmRowFilesWhy, bmDeadSay, bmGoDead, bmDead, bmSnapNo } from "./bmwhy.js";

// ---- marks --------------------------------------------------------------------

// This kernel's bookmarks by target: code and pos by address, fn by its
// start, page by number, line by "path:line", file by path.
function bmMarks() {
	// Another build's bookmarks are placed through the DWARF and the texts
	// (dbgChanged also follows a text loaded).
	const key = bmKey() + "|" + BM.list.length + "|" + BM.version + "|" + DBG.version + "|" + buildFamily();
	if (BM.marks && BM.marks.key === key)
		return BM.marks;
	const m = { key, code: new Map(), fn: new Map(), page: new Map(), line: new Map(), file: new Map() };
	const add = (map, k, b) => map.set(k, (map.get(k) || []).concat(b.name));
	for (const b of BM.list) {
		if (bmGroup(b) === "other")
			continue;
		// Another build's: where bmPlace puts it here (E8).
		const p = bmPlace(b);
		if (p.gone)
			continue;
		const t = p.t;
		if (b.kind === "code" || b.kind === "pos")
			add(m.code, t.pa, b);
		else if (b.kind === "fn")
			add(m.fn, t.pa, b);
		else if (b.kind === "page")
			add(m.page, t.page, b);
		else if (b.kind === "line")
			add(m.line, t.path + ":" + t.line, b);
		else if (b.kind === "file")
			add(m.file, t.path, b);
	}
	BM.marks = m;
	return m;
}

const bmTip = (names) => "Bookmark" + (names.length > 1 ? "s " : " ") + names.map((n) => "“" + n + "”").join(", ") +
	". The menu (bottom right) lists the bookmarks; pick one there to come back here.";

function bmStarHtml(names) {
	return names ? ' <span class="bmstar tipmark" tabindex="0" role="button" aria-label="' + escHtml(bmTip(names)) + '" data-tip="' +
		escHtml(bmTip(names)) + '">★</span>' : "";
}

function bmStarEl(names) {
	const s = document.createElement("span");
	s.className = "bmstar tipmark";
	s.tabIndex = 0;
	s.setAttribute("role", "button");
	s.setAttribute("aria-label", bmTip(names));
	s.dataset.tip = bmTip(names);
	s.textContent = "★";
	return s;
}

// The ★ of an instruction line (code at pa) or a symbol header (a function at pa).
const bmCodeStar = (pa) => (BM.list.length ? bmStarHtml(bmMarks().code.get(pa)) : "");
const bmFnStar = (pa) => (BM.list.length ? bmStarHtml(bmMarks().fn.get(pa)) : "");
const bmLineStar = (path, line) => (BM.list.length ? bmStarHtml(bmMarks().line.get(path + ":" + line)) : "");
// For the Calls tab: the names of the bookmarks of the function at pa, or undefined.
const bmFnNames = (pa) => (BM.list.length ? bmMarks().fn.get(pa) : undefined);

// A small ☆ button that adds a bookmark for draft() (a function: the target
// may change before the click).
function bmAddButton(draft, label) {
	const b = document.createElement("button");
	b.type = "button";
	b.className = "bmadd";
	b.textContent = "☆";
	b.title = label;
	b.setAttribute("aria-label", label);
	b.addEventListener("click", (ev) => {
		ev.stopPropagation();
		bmAsk(draft());
	});
	return b;
}

// The ★ of bookmarked pages over the Memory grid, positioned like M1's EIP box.
function bmRenderPages() {
	const box = $("pages_box");
	if (!box)
		return;
	for (const e of box.querySelectorAll(".bmpage"))
		e.remove();
	if (!BM.list.length || !grid.pages)
		return;
	const rows = Math.ceil(grid.pages / grid.cols);
	for (const [p, names] of bmMarks().page) {
		if (p >= grid.pages)
			continue;
		const s = bmStarEl(names);
		s.classList.add("bmpage");
		s.dataset.page = p;
		api.memory.memCellStyle(s, p, rows);
		box.append(s);
	}
}

// ---- the add dialog -------------------------------------------------------------

function bmAsk(draft) {
	if (!draft) {
		bmNote("Nothing to bookmark here: pick a line, a page, a box or a frame first.");
		return;
	}
	hideTip();
	api.show.runBadgeOpen(false);
	BM.draft = draft;
	const d = $("bm_dialog");
	d.dataset.kind = draft.kind;
	$("bm_what").textContent = BM_KINDS[draft.kind] + ": " + bmTargetText(draft);
	$("bm_name").value = draft.name;
	$("bm_snap_l").hidden = draft.kind !== "pos" || !!draft.t.snap || !emulator;
	$("bm_snap").checked = false;
	d.hidden = false;
	$("bm_name").focus();
	$("bm_name").select();
}

function bmDialogClose() {
	$("bm_dialog").hidden = true;
	BM.draft = null;
}

async function bmDialogSave() {
	const d = BM.draft;
	if (!d)
		return;
	const name = $("bm_name").value.trim() || d.name;
	const withSnap = d.kind === "pos" && !$("bm_snap_l").hidden && $("bm_snap").checked;
	bmDialogClose();
	// made: this browser (A3n: where its snapshot is).
	const b = { id: "b" + Date.now().toString(36) + Math.floor(Math.random() * 36 ** 4).toString(36), name, kind: d.kind, t: { ...d.t },
		kernel: snapKernelName(), kernelKey: bmKey(), build: imageLabel(), created: Date.now(), made: bmBrowser() };
	const wait = snapKeyWait(); // (the files as they are now)
	BM.list.push(b);
	bmSave();
	bmNote("Added “" + name + "”.");
	if (!b.kernelKey) {
		b.kernelKey = await wait;
		bmSave();
	}
	if (withSnap) {
		const before = snapshots.length ? snapshots[snapshots.length - 1] : null;
		await saveSnapshot();
		const s = snapshots.length ? snapshots[snapshots.length - 1] : null;
		if (s && s !== before) {
			b.t.snap = s.id;
			b.t.snapName = s.name;
			bmSave();
		}
	}
}

// ---- jumps --------------------------------------------------------------------

// Go to b's place: one history entry (Back returns). Another kernel's
// bookmark loads that kernel first and goes there when it runs.
function bmGo(b) {
	if (bmGroup(b) === "other") {
		bmSwitch(b);
		return;
	}
	// A3w: a position no step gets to: not "At" it (the view moved to its EIP).
	if (bmGoDead(b)) {
		bmNote(bmGoDead(b), () => bmGoDead(b));
		return;
	}
	// Another build's bookmark: where it is in this build (E8).
	const p = bmPlace(b);
	if (p.gone) {
		bmNote("“" + b.name + "” (" + bmTargetText(b) + ") is not in this build: " + p.gone + ".");
		return;
	}
	api.show.runBadgeOpen(false);
	const t = p.t;
	switch (b.kind) {
	case "code":
	case "pos":
		api.show.navJump(() => {
			setJumpHit(t.pa);
			setJumpHitScroll(true);
			api.show.jumpTo(t.pa);
		});
		break;
	case "page":
		api.show.selectPage(t.page);
		break;
	case "line":
		openSourceLine(t.path, t.line);
		break;
	case "file":
		openSourceFile(t.path);
		break;
	case "fn":
		api.show.openFunction(t.pa, t.name, true);
		break;
	}
	// A3y: a link that booted nothing before is not what the status line is about now.
	api.machine.linkLineDone();
	bmNote("At “" + b.name + "” (" + bmTargetText({ ...b, t }) + ")" + (p.how ? ", made on " + (b.build || "another build of " + recFamily(b)) +
		": placed " + p.how : "") + ".");
}

// Load the kernel b is for, then go to b. A3m: b.kernel is "name + initrd"
// for one booted with an initrd (snapKernelName). A3n: the URL holds the
// switch (?kernel=, ?bm=) until it lands, so a reload goes on with it (it
// booted the kernel before and dropped the jump without a word).
function bmSwitch(b) {
	const why = bmSwitchWhy(b);
	if (why) {
		bmNote(why, () => bmSwitchWhy(b));
		return;
	}
	const rec = rdOfBm(b), k = rdListed(rdFamily(rec.kernel));
	// Its snapshot is restored at the RAM size it was taken with (A3u: one this page
	// refuses for that kernel has no Switch, bmwhy.js bmRamNo).
	const s = b.kind === "pos" && b.t.snap ? snapshots.find((x) => x.id === b.t.snap) : null;
	if (s)
		addRam(s.ram);
	// A3o: with the initrd it was made with where that is the kernel's own
	// or none; the image running is booted again where it is b's.
	const want = rdWant(rec, k), reuse = rdSwitchBoot(rec, k, "").reuse;
	BM.pending = { b, until: realNow() + 120000, from: emulator, url: urlSaved(), load: !reuse, refused: bootRefused ? bootRefused.n : 0 };
	bmPendingUrl(b, reuse ? null : k.name, s ? s.ram : null);
	if (reuse) {
		bmNote("Booting " + image.name + (want === "none" ? " without an initrd" : " with its own “" + rdOwn(k) + "”") + " for “" + b.name + "”...");
		api.machine.bootWithInitrd(k, want, s ? s.ram : 0);
		return;
	}
	setSettings({ kernel: k.name });
	bmNote("Switching to " + k.name + (s ? " with " + kib(s.ram) + " of RAM" : "") + " for “" + b.name + "”...");
	api.machine.loadKernel(k, s ? String(s.ram) : undefined, want).catch((e) => {
		setStatus(String(e));
		if (BM.pending && BM.pending.b === b)
			bmPendingDone(true);
		bmNote("Switching to " + k.name + " for “" + b.name + "” failed: " + ((e && e.message) || e) + ".");
	});
}

// The URL of a jump under way: the switch's kernel and RAM (kernel null: a
// link's, whose URL has them) and the jump (?bm=, a link's data), or (b
// null) the URL without the jump.
function bmPendingUrl(b, kernel, ram) {
	if (b) {
		if (kernel) {
			urlSet("kernel", kernel);
			urlSet("mem", ram ? String(ram) : null);
		}
		urlSet("bm", bmB64(JSON.stringify(bmLinkData(b))));
	} else
		urlDelete("bm");
}

// The pending jump ended (landed, or said why not): the URL drops it; one
// that failed to load its kernel gets its URL back (the reload boots that).
function bmPendingDone(failed = false) {
	const p = BM.pending;
	BM.pending = null;
	if (failed && p && p.url !== undefined)
		urlRestore(p.url);
	else if (urlHas("bm"))
		bmPendingUrl(null);
}

// A pending jump (a link, a switch) once its kernel runs and is known.
// A3m: one that could not land waited and ended without a word (the
// machine of another initrd, no debugger); now the list opens and says why.
// p.from: the machine before a switch, whose files are not the ones asked for.
function bmPendingTick() {
	const p = BM.pending;
	if (!p)
		return;
	// A3w: no step gets to it (a link's, a reload's): said at once, nothing booted for it.
	const dead = snapsListed() ? bmGoDead(p.b) : "";
	if (dead) {
		BM.linkDead = p.from === null ? dead : "";
		bmPendingDone();
		bmShow(dead, () => bmGoDead(p.b));
		return;
	}
	if (realNow() > p.until) {
		// A3o: a switch's kernel that comes later is not booted (it booted
		// under the old URL and a note that the bookmark was not opened).
		if (p.load && emulator === p.from)
			api.machine.loadCancel();
		bmPendingDone(true);
		bmShow("“" + p.b.name + "” was not opened: its kernel did not start running in time.");
		return;
	}
	// A3u: its boot was refused (boot.js: the kernel does not fit in that
	// RAM): said at once (a1a3dc60c waited 120 s, a link for ever).
	if (bootRefused && bootRefused.n !== p.refused) {
		bmPendingDone(true);
		bmShow("“" + p.b.name + "” was not opened: " + bootRefused.why + ".");
		return;
	}
	if (noDebugger() && emulator !== p.from) {
		bmPendingDone();
		bmShow("“" + p.b.name + "” was not opened: " + noDebugger().replace(/^T/, "t") + ".");
		return;
	}
	if (!emulator || !emuReady || !emuRam || !image || !stepper || runState === "off")
		return;
	// A3z: a link in this tab over hello rebuilt here waits for app.js's boot (it said "not in this one").
	if (p.over && emulator === p.over)
		return;
	const key = bmKey();
	if (!key)
		return;
	// A3n: the files that differ (recdiff.js); another build of the same
	// kernel is placed by function and line (E8).
	const d = bmDiff(p.b);
	if (d.includes("kernel") || d.includes("initrd")) {
		if (emulator === p.from)
			return;
		bmPendingDone();
		bmShow(bmNotHere(p.b), () => bmNotHere(p.b));
		return;
	}
	bmPendingDone();
	const b = BM.list.find((x) => x.id === p.b.id) || p.b;
	if (d.includes("build")) {
		// Another build of the link's kernel: placed by name and line (E8), said so.
		bmGo(b);
		const pl = bmPlace(b);
		bmNote("“" + b.name + "” was made with another build of " + recFamily(b) + ": " +
			(pl.gone ? "it is not in this one (" + pl.gone + ")." : "placed " + (pl.how || "at the same place") + " (" + bmTargetText({ ...b, t: pl.t }) + ")."));
		return;
	}
	bmGo(b);
}

// ---- links --------------------------------------------------------------------

const bmB64 = (s) => btoa(String.fromCharCode(...new TextEncoder().encode(s))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const bmUnB64 = (s) => new TextDecoder().decode(Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0)));

// A link's data (mb: the browser it was made in, A3n).
const bmLinkData = (b) => ({ n: b.name, k: b.kind, t: b.t, kn: b.kernel, kk: b.kernelKey, bd: b.build, ...(b.made ? { mb: b.made } : {}) });

function bmLink(b) {
	return location.origin + location.pathname + "?kernel=" + encodeURIComponent(b.kernel.split(" + ")[0]) + "#bm=" + bmB64(JSON.stringify(bmLinkData(b)));
}

// A link's #bm=...: add the bookmark (once) and go there when its kernel
// runs. The hash becomes the Machine tab's. True when the hash was one.
// A3n: also a switch's ?bm= after a reload (bmSwitch), once per page.
function bmFromHash() {
	const q = !BM.urlRead && urlGet("bm");
	BM.urlRead = true;
	if (!location.hash.startsWith("#bm=") && !q)
		return false;
	let b = null;
	try {
		const d = JSON.parse(bmUnB64(q || location.hash.slice(4)));
		b = { id: "b" + Date.now().toString(36) + Math.floor(Math.random() * 36 ** 4).toString(36), name: String(d.n), kind: d.k, t: d.t,
			kernel: String(d.kn || ""), kernelKey: d.kk || null, ...(d.bd ? { build: String(d.bd) } : {}), ...(d.mb ? { made: String(d.mb) } : {}),
			created: Date.now(), from: "link" };
	} catch (e) {
		b = null;
	}
	if (!q)
		history.replaceState(history.state, "", "#machine");
	// (A link's jump goes on after a reload too: the URL keeps it.)
	// (A3x: app.js boots its kernel as for a fresh tab where only the hash is new.)
	if (!q && bmValid(b)) {
		bmPendingUrl(b, null, null);
		BM.linkTab = true;
	}
	if (!bmValid(b)) {
		bmPendingUrl(null);
		bmNote("The link's bookmark could not be read.");
		return true;
	}
	const same = BM.list.find((x) => x.kind === b.kind && JSON.stringify(x.t) === JSON.stringify(b.t) && x.kernelKey === b.kernelKey);
	if (same)
		b = same;
	else {
		BM.list.push(b);
		bmSave();
	}
	// (No machine to wait out: the one running, or the URL's first boot, is the link's.)
	// (A refused boot with no machine since, as at a reload: that one is the link's.)
	BM.pending = { b, until: realNow() + (q ? 120000 : 300000), from: null, refused: bootRefused ? bootRefused.n - (emulator ? 0 : 1) : 0 };
	bmNote(q ? "After the reload, “" + b.name + "” opens when its kernel runs." :
		"Opened “" + b.name + "” from a link" + (same ? "" : "; it is in your bookmarks now") + ".");
	return true;
}

// A3w: a link's position no step in this page gets to (its run made at a RAM
// size this page refuses for its kernel, its snapshot not in this browser):
// once the kernels and the stored snapshots are known, the list says why at
// once and app.js boots nothing for it (it booted the link's kernel at
// another size, and the note said "At ..."). Its reason, or "".
async function bmLinkDead() {
	// (The stored snapshots are read from IndexedDB at the start: at most 10 s.)
	await (BM.pending ? Promise.race([snapsLoaded, new Promise((r) => setTimeout(r, 10000))]) : null);
	BM.linkDead = "";
	bmPendingTick();
	return BM.linkDead || "";
}

// ---- the list (in the menu toggle's menu) ---------------------------------------

// again: for a reason (why something cannot be done), the function that
// says it now; the list asks it again when it is drawn (A3n: after a boot
// at the size it named the note still said "boot with that size").
function bmNote(text, again = null) {
	const el = $("bm_status");
	if (!el)
		return;
	el.textContent = text;
	BM.undo = null;
	BM.noteAgain = again;
	// A3m: the menu scrolls the note into view (at 844x390 it showed only
	// the rows).
	inBoxes(el, ["runbadge_menu"]);
}

// The same, with the menu and the list opened to show it (a jump or a
// replay that ended after the menu was closed).
function bmShow(text, again = null) {
	api.show.runBadgeOpen(true);
	bmListOpen(true);
	bmNote(text, again);
}

// The note's reason as it is now: another one, or none once it no longer holds.
function bmNoteAgain() {
	const el = $("bm_status");
	if (!BM.noteAgain || !el)
		return;
	const t = BM.noteAgain();
	if (t !== el.textContent)
		el.textContent = t;
	if (!t)
		BM.noteAgain = null;
}

function bmDelete(b) {
	const i = BM.list.indexOf(b);
	if (i < 0)
		return;
	BM.list.splice(i, 1);
	bmSave();
	bmNote("Deleted “" + b.name + "”. ");
	BM.undo = { b, i };
	const u = document.createElement("button");
	u.type = "button";
	u.textContent = "Undo";
	u.addEventListener("click", () => {
		BM.list.splice(Math.min(BM.undo.i, BM.list.length), 0, BM.undo.b);
		bmNote("“" + BM.undo.b.name + "” is back.");
		bmSave();
	});
	$("bm_status").append(u);
}

function bmEditName(b, row) {
	const go = row.querySelector(".bmgo");
	const inp = document.createElement("input");
	inp.className = "bmedit";
	inp.value = b.name;
	inp.setAttribute("aria-label", "New name for “" + b.name + "”");
	let done = false;
	const finish = (save) => {
		if (done)
			return;
		done = true;
		const v = inp.value.trim();
		if (save && v && v !== b.name) {
			b.name = v;
			bmSave();
		} else
			bmRender();
		const again = $("bm_list").querySelector('.bmrow[data-id="' + b.id + '"] .bmgo');
		if (again)
			again.focus();
	};
	inp.addEventListener("keydown", (ev) => {
		if (ev.key === "Enter" || ev.key === "Escape") {
			ev.preventDefault();
			ev.stopPropagation();
			finish(ev.key === "Enter");
		}
	});
	inp.addEventListener("blur", () => finish(true));
	go.replaceWith(inp);
	inp.focus();
	inp.select();
}

function bmRowEl(b, group) {
	const li = document.createElement("li");
	li.className = "bmrow";
	Object.assign(li.dataset, { id: b.id, kind: b.kind, group });
	const go = document.createElement("button");
	go.type = "button";
	go.className = "bmgo";
	go.textContent = b.name;
	// Another build's: where it is here, and on which build it was made (E8).
	const pl = group === "build" ? bmPlace(b) : null;
	const here = pl && !pl.gone ? bmTargetText({ ...b, t: pl.t }) : bmTargetText(b), loads = rdLoads(b.kernel, b.kernelKey);
	// A3w: where no step gets to it, or its Switch cannot open it, why (it read "Switch to ... and go to ...", refused).
	const dead = bmDead(b), cant = group === "other" ? bmSwitchCant(b) : dead;
	go.title = cant ? "It cannot open this bookmark here: " + cant + "." : group === "other" ? "Switch to " + loads.name + " and go to " + bmTargetText(b) :
		"Go to " + here;
	go.addEventListener("click", () => bmGo(b));
	const what = document.createElement("span");
	what.className = "bmwhat";
	what.textContent = BM_KINDS[b.kind] + " · " + here + (group === "other" ? " · " + loads.said : "") +
		(pl ? " · made on " + (loads.name !== b.kernel ? loads.said : b.build || "another build of " + recFamily(b)) + (pl.gone ? ", not in this build: " + pl.gone : pl.how ? ", placed " + pl.how : "") : "") +
		(b.from === "link" ? " · from a link" : "");
	if (pl)
		li.dataset.placed = pl.gone ? "gone" : bmTargetText({ ...b, t: pl.t });
	const acts = document.createElement("span");
	acts.className = "bmacts";
	// A3o: also a shipped kernel's row seen on a rebuild (its Restore's
	// reason says to use it).
	if (group === "other" || (group === "build" && bmBuildSwitch(b))) {
		const sw = document.createElement("button");
		sw.type = "button";
		sw.className = "bmswitch";
		// A3n: "Switch to <kernel>" took the name's room (the row's text names the kernel).
		sw.textContent = "Switch";
		// A3o: one that cannot open it says why (pressed, it says it again).
		const cant = bmSwitchCant(b);
		sw.title = cant ? "It cannot open this bookmark here: " + cant + "." : "Load " + (group === "build" ? "the shipped " + rdFamily(loads.name) : loads.name) +
			" (the Machine tab's kernel) and go to this bookmark";
		sw.setAttribute("aria-label", "Switch to " + loads.name + " for “" + b.name + "”");
		sw.addEventListener("click", () => bmSwitch(b));
		acts.append(sw);
	}
	// A3e: a position whose snapshot cannot replay offers neither.
	const held = b.kind === "pos" && b.t.snap ? snapshots.find((x) => x.id === b.t.snap) : null;
	const refused = held ? snapRefused(held) : "";
	// A3f: and a run no replay can repeat (one that ends on the fast-forward
	// to the kernel entry) offers no Replay; the row says why.
	const runWhy = b.kind === "pos" && b.t.run ? refused || runCheck(b.t.run) : "";
	// A3n: one that cannot run on this machine says why too (Replay said it
	// only when pressed), and Replay stays on to say it again, as Restore.
	const runHere = b.kind === "pos" && b.t.run && !runWhy ? replayWhy(b.t.run) : "";
	// A3m: why its snapshot cannot be restored here (the row said nothing,
	// and Restore did nothing: another RAM size, a snapshot deleted). A3n:
	// from what differs (recdiff.js). A3v: with no machine running, one of a
	// size this page refuses too (bmwhy.js bmSnapNo).
	const snapWhy = b.kind !== "pos" || !b.t.snap || refused || !snapsListed() || (group === "this" && held && !emulator && !bmSnapNo(b, held)) ? "" :
		bmSnapWhy(b, held, group === "this" && !!held);
	// A3n: a row for other files says why, where it is more than another
	// listed kernel (its Switch): another initrd, a kernel not listed.
	const filesWhy = group !== "other" || snapWhy ? "" : bmRowFilesWhy(b);
	if (b.kind === "pos" && b.t.snap && group === "this" && (held || snapWhy)) {
		const r = document.createElement("button");
		r.type = "button";
		r.className = "bmrestore";
		r.textContent = "Restore";
		r.disabled = !!refused || !held;
		r.title = refused || snapWhy || "Restore the snapshot “" + held.name + "” (Snapshots tab): the machine goes back to this position";
		r.addEventListener("click", () => {
			const why = snapRestoreWhy(held);
			bmNote(why || "Restoring “" + held.name + "”...", why ? () => snapRestoreWhy(held) : null);
			restoreSnapshot(held).then((t) => (why ? null : bmNote(t)));
		});
		acts.append(r);
	}
	if (b.kind === "pos" && b.t.run) {
		const p = document.createElement("button");
		p.type = "button";
		p.className = "bmreplay";
		p.textContent = "Replay";
		p.disabled = !!runWhy;
		p.title = (runWhy && runWhy !== refused ? "Cannot replay: " + runWhy + "." : runWhy) || (runHere ? "Cannot replay here: " + runHere + "." : "") ||
			"Boot " + replayBoots(b.t.run) + " again and replay the run that got here (the same keys at the same instruction counts), to " +
			b.t.run.end.at.toLocaleString("en") + " instructions";
		p.addEventListener("click", () => {
			// A3m: a replay refused here says why in this list (it was said only
			// in the Snapshots tab), and so does one that fails on the way.
			const why = replayWhy(b.t.run);
			if (why) {
				bmNote("Cannot replay “" + b.name + "”: " + why + ".", () => (replayWhy(b.t.run) ? "Cannot replay “" + b.name + "”: " + replayWhy(b.t.run) + "." : ""));
				return;
			}
			api.show.runBadgeOpen(false);
			replayRun(b.t.run).catch((e) => {
				runStatus("Replay failed: " + e, "error");
				bmShow("Replay of “" + b.name + "” failed: " + ((e && e.message) || e) + ".");
			});
		});
		acts.append(p);
	}
	const link = document.createElement("a");
	link.className = "bmlink";
	link.href = bmLink(b);
	link.textContent = "🔗";
	link.title = dead ? "A link to this bookmark (copy it to share; it adds the bookmark for whoever opens it). " + bmDeadSay(b) :
		"A link that opens this place (copy it to share; it adds the bookmark for whoever opens it)";
	link.setAttribute("aria-label", "Link to “" + b.name + "”");
	link.addEventListener("click", (ev) => {
		// The link itself is for copying; a click goes there in this page.
		ev.preventDefault();
		if (navigator.clipboard)
			navigator.clipboard.writeText(link.href).then(() => bmNote("Copied the link to “" + b.name + "”."), () => bmNote("Copy the link from its context menu."));
	});
	const ren = document.createElement("button");
	ren.type = "button";
	ren.className = "bmren";
	ren.textContent = "✎";
	ren.title = "Rename (Enter saves, Escape cancels)";
	ren.setAttribute("aria-label", "Rename “" + b.name + "”");
	ren.addEventListener("click", () => bmEditName(b, li));
	const del = document.createElement("button");
	del.type = "button";
	del.className = "bmdel";
	del.textContent = "✕";
	del.title = "Delete";
	del.setAttribute("aria-label", "Delete “" + b.name + "”");
	del.addEventListener("click", () => bmDelete(b));
	acts.append(link, ren, del);
	li.append(go, what, acts);
	// A3v: where no step gets to it, the row says so once, last.
	if (runWhy || refused || snapWhy || filesWhy || runHere || dead) {
		const why = document.createElement("span");
		why.className = "bmwhy";
		why.textContent = [refused || (runWhy ? "Replay is off: " + runWhy + "." : ""), snapWhy, filesWhy, runHere ? "Replay cannot run here: " + runHere + "." : "", bmDeadSay(b)]
			.filter(Boolean).join(" ");
		li.append(why);
	}
	return li;
}

function bmRender() {
	const ul = $("bm_list");
	if (!ul)
		return;
	const q = BM.q.toLowerCase();
	ul.textContent = "";
	// A3o: "other" rows of this kernel with another initrd are listed under
	// their own heading (they were "For another kernel").
	const groups = { this: [], build: [], initrd: [], buildInitrd: [], other: [] };
	for (const b of BM.list) {
		const g = bmGroup(b), d = g === "other" ? bmDiff(b) : [];
		groups[g !== "other" || d.includes("kernel") ? g : d.includes("build") ? "buildInitrd" : "initrd"].push(b);
	}
	let shown = 0;
	for (const g of ["this", "build", "initrd", "buildInitrd", "other"]) {
		if (!groups[g].length)
			continue;
		const h = document.createElement("li");
		h.className = "bmghead";
		h.textContent = g === "this" ? "This kernel (" + (snapKernelName() || "none") + ")" :
			g === "build" ? "Other builds of " + buildFamily() + " (placed in this one by function and line)" :
				g === "initrd" ? "For " + (image ? image.name : "this kernel") + " with another initrd" :
					g === "buildInitrd" ? "For another build of " + (image ? rdFamily(image.name) : "this kernel") + " with another initrd" : "For another kernel";
		ul.append(h);
		let n = 0;
		for (const b of groups[g]) {
			const li = bmRowEl(b, g === "this" || g === "build" ? g : "other");
			li.hidden = !!q && !b.name.toLowerCase().includes(q);
			if (!li.hidden)
				n++;
			ul.append(li);
		}
		h.hidden = !n;
		shown += n;
	}
	if (!shown) {
		const e = document.createElement("li");
		e.className = "bmempty";
		e.textContent = BM.list.length ? "No bookmark matches “" + BM.q + "”." :
			"No bookmarks yet. Add one with a ☆ button, a right click (a long press on a touch screen) on a line, page, box or frame, or the B key.";
		ul.append(e);
	}
	ul.dataset.count = BM.list.length;
	const mine = groups.this.length + groups.build.length, others = groups.initrd.length + groups.buildInitrd.length + groups.other.length;
	$("bm_count").textContent = mine ? "(" + mine + (others ? " + " + others : "") + ")" : others ? "(0 + " + others + ")" : "";
	$("bm_store").textContent = BM.stored ? "" : "Not kept after a reload: " + BM.why + ".";
	$("bm_store").hidden = BM.stored;
	bmNoteAgain();
}

// After any change: the list, the marks in every view.
function bmChanged() {
	BM.version = (BM.version || 0) + 1;
	BM.marks = null;
	bmRender();
	bmRenderPages();
	if (tab === "page" && selectedPage >= 0)
		api.show.inspect();
	if (tab === "debugger")
		api.show.renderContext();
	if (srcPanel && srcOpen())
		renderSourcePanel();
	if (tab === "source")
		api.source.covRender();
	G.dirty = true;
	if (tab === "calls")
		graphTick();
}

// The menu grows upward from its bottom edge (above the toggle, or beside
// it in a short window: style.css): it may take the room above that.
function bmMenuFit() {
	const m = $("runbadge_menu");
	if (m.hidden)
		return;
	m.style.maxHeight = Math.max(160, m.getBoundingClientRect().bottom - 8) + "px";
}

function bmListOpen(open) {
	$("bm_box").hidden = !open;
	$("bm_open").setAttribute("aria-expanded", open ? "true" : "false");
	if (open)
		bmRender();
	bmMenuFit();
}

BM.changed = bmChanged;
// A3m: the snapshots or the machine changed (snapshots.js renderSnapshots:
// a snapshot deleted, a boot at another RAM size): the open list's Restore
// and reasons follow, unless a name is being edited in it.
BM.snapsChanged = () => {
	if (!$("bm_box").hidden && !$("bm_list").querySelector(".bmedit"))
		bmRender();
};
// A3o: and once a boot's debugger starts (a row drawn while a replay's
// boot had none yet said "the debugger is off" until the next change).
// Drawn after the boot's step that changed it is done.
let bmDrawLater = false;
state.subscribe(() => {
	if (bmDrawLater)
		return;
	bmDrawLater = true;
	setTimeout(() => {
		bmDrawLater = false;
		BM.snapsChanged();
	}, 0);
}, ["stepper", "emuReady", "emulator", "initrd", "image"]);
provide({ bmLineStar, bmFnNames, bmTip });

export { bmMarks, bmTip, bmStarEl, bmCodeStar, bmFnStar, bmFnNames, bmAddButton, bmRenderPages, bmAsk, bmDialogClose,
	bmDialogSave, bmPendingTick, bmFromHash, bmLinkDead, bmNote, bmRender, bmChanged, bmMenuFit, bmListOpen };
