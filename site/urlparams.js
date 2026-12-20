"use strict";
// The page's URL parameters (plan A3s): one table, each parameter with one
// scope and the modules that may write it. Every read and write of the page's
// own URL query goes through this module; site/check-urlparams.mjs (CI, job
// lint) fails on a parameter read or written anywhere else, on a name that is
// not in the table, and on a write from a module the table does not name.
//
// The scopes:
//   machine: says which machine runs: the kernel, its RAM, an initrd from disk
//     and the command line of the kernel named. boot.js urlFollow writes them
//     at each boot, so a reload boots that machine again (a bookmark's switch
//     and a replay write them first, for the boot they start).
//   tab: read at every boot of the tab. A replay sets them for its own boot
//     and a reload of it only (replayset.js).
//   load: read once, when the page loads: the first boot's pause, the first
//     values of the speed, clock and count controls, the tab and the panels
//     to open, test knobs. A control's later pick drops its parameter (runto.js:
//     the remembered pick is what a reload then uses).
//   jump: a bookmark's jump under way (bookmarks.js), dropped when it lands.

const URL_SCOPES = ["machine", "tab", "load", "jump"];

const URL_PARAMS = Object.freeze({
	kernel: { scope: "machine", writers: ["boot.js", "bookmarks.js", "replay.js"] },
	mem: { scope: "machine", writers: ["boot.js", "bookmarks.js", "replay.js"] },
	initrd: { scope: "machine", writers: ["boot.js"] },
	cmdline: { scope: "machine", writers: ["boot.js", "replay.js"] },
	fastforward: { scope: "tab", writers: [] },
	rtc: { scope: "tab", writers: ["replay.js"] },
	seed: { scope: "tab", writers: ["replay.js"] },
	panicbudget: { scope: "tab", writers: ["replay.js"] },
	unwind: { scope: "tab", writers: [] },
	sound: { scope: "tab", writers: [] },
	paused: { scope: "load", writers: ["replay.js"] },
	speed: { scope: "load", writers: ["replay.js", "runto.js"] },
	mips: { scope: "load", writers: ["replay.js", "runto.js"] },
	count: { scope: "load", writers: ["replay.js", "runto.js"] },
	tab: { scope: "load", writers: [] },
	quests: { scope: "load", writers: [] },
	memevents: { scope: "load", writers: [] },
	memmap: { scope: "load", writers: [] },
	memcheck: { scope: "load", writers: [] },
	revk: { scope: "load", writers: [] },
	revjitk: { scope: "load", writers: [] },
	bm: { scope: "jump", writers: ["bookmarks.js"] },
});

// Modules that write several parameters by a list (urlSetMany) or put back a
// query saved before (urlRestore), and the scopes they may write that way:
// replay.js sets its run's settings, replayset.js puts back what they
// replaced, bookmarks.js and replay.js the URL of before a switch or a
// replay whose kernel did not load.
const URL_BULK_WRITERS = Object.freeze({ "replay.js": ["machine", "tab", "load"], "replayset.js": ["tab", "load"], "bookmarks.js": ["machine", "jump"] });

// (The names are checked against URL_PARAMS by check-urlparams.mjs, before
// the page runs.)
const urlQuery = () => new URLSearchParams(location.search);
function urlPut(p, name, value) {
	if (value === null || value === undefined)
		p.delete(name);
	else
		p.set(name, String(value));
}
function urlWrite(p) {
	history.replaceState(history.state, "", "?" + p.toString() + location.hash);
	urlPin();
}

// A3za: the query as this page last had it. A history entry keeps the query
// of its own time, and Back to it (nav.js) brought that back over the machine
// that runs: a reload, or a link's #bm=, then booted the kernel of before.
let pinned = null;
const urlPin = () => { pinned = location.search; };
function urlKeep() {
	if (location.search !== pinned)
		urlRestore(pinned);
}

// The value of ?name= (a string), or null.
const urlGet = (name) => urlQuery().get(name);
const urlHas = (name) => urlQuery().has(name);

// ?name=value, or (value null or undefined) no ?name=.
function urlSet(name, value) {
	const p = urlQuery();
	urlPut(p, name, value);
	urlWrite(p);
}

const urlDelete = (name) => urlSet(name, null);

// The parameters names (a list) as { name: value or null }.
function urlValues(names) {
	const p = urlQuery();
	return Object.fromEntries(names.map((k) => [k, p.get(k)]));
}

// Each { name: value or null } (urlSet's), in one write.
function urlSetMany(values) {
	const p = urlQuery();
	for (const [k, v] of Object.entries(values))
		urlPut(p, k, v);
	urlWrite(p);
}

// The query as it is (for urlRestore), and a saved one put back.
const urlSaved = () => location.search;
function urlRestore(saved) {
	history.replaceState(history.state, "", (saved || "?") + location.hash);
	urlPin();
}

export { URL_SCOPES, URL_PARAMS, URL_BULK_WRITERS, urlGet, urlHas, urlSet, urlDelete, urlValues, urlSetMany, urlSaved, urlRestore, urlPin, urlKeep };
