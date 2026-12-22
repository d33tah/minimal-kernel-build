"use strict";
// The note under the bookmark list (#bm_status): what was just done, or why
// it could not be (bookmarks.js and bmfile.js write it).

import { $, inBoxes } from "./util.js";
import { stepper } from "./page.js";
import { BM } from "./bmdata.js";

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

// A3zc: a note that the machine is at a place holds until another machine
// runs (a boot, a replay) or a snapshot is restored, then it goes (hello
// was replayed to 600 under "At “MB mini” ..."). bookmarks.js bmPendingTick
// asks it again every 300 ms, also while the list is closed.
function bmNoteAt(text) {
	const st = stepper, n = BM.restores;
	BM.notePlace = () => (stepper === st && BM.restores === n ? text : "");
	bmNote(text, BM.notePlace);
}

export { bmNote, bmNoteAgain, bmNoteAt };
