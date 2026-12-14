"use strict";
// The bookmarks list's Export and Import (bookmarks.js has the list; moved
// here in A3w for the 800-line limit).

import { download } from "./graph.js";
import { BM, bmSave, bmValid } from "./bmdata.js";
import { bmNote } from "./bookmarks.js";

function bmExport() {
	download("mkb-bookmarks.json", JSON.stringify({ format: "mkb-bookmarks", version: 1, exported: new Date().toISOString(), bookmarks: BM.list }, null, 1),
		"application/json");
	bmNote("Exported " + BM.list.length + " bookmarks to mkb-bookmarks.json.");
}

async function bmImport(file) {
	let j = null;
	try {
		j = JSON.parse(await file.text());
	} catch (e) {
		bmNote(file.name + " is not a bookmarks file: " + ((e && e.message) || e) + ".");
		return;
	}
	const list = j && Array.isArray(j.bookmarks) ? j.bookmarks : Array.isArray(j) ? j : null;
	if (!list) {
		bmNote(file.name + " has no bookmarks (an export of this page has a \"bookmarks\" list).");
		return;
	}
	let added = 0, had = 0, bad = 0;
	for (const b of list) {
		if (!bmValid(b)) {
			bad++;
			continue;
		}
		if (BM.list.some((x) => x.id === b.id || (x.kind === b.kind && JSON.stringify(x.t) === JSON.stringify(b.t) && x.kernelKey === b.kernelKey && x.name === b.name))) {
			had++;
			continue;
		}
		BM.list.push({ ...b, id: b.id || "b" + Date.now().toString(36) + added });
		added++;
	}
	bmSave();
	bmNote("Imported " + added + " bookmarks from " + file.name + (had ? ", " + had + " were here already" : "") + (bad ? ", " + bad + " unreadable" : "") + ".");
}

export { bmExport, bmImport };
