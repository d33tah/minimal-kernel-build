"use strict";

// Where untouched runs stop (A3l): [key, state] as texts (way.js wayStopped
// makes the key, replay.js runStopped what is in it: the SHA-256 of the
// kernel's and the initrd's bytes and everything else that decides the run;
// the state is the machine's at the stop). From two places:
//   - this browser's own runs, in localStorage, for the page's version only;
//   - stops.json, which the site ships for its own boots. gen-stops.py makes
//     it in CI with this page, and CI boots each of them again and compares
//     (test_browser.py stops). It is read once, without storage. A page
//     without it (a local build) knows the first ones only.
// (Pages up to A3k kept them under "mkb-stops", with a key that could name
// another initrd of the same size: those are not read.)

import { VERSION, withV } from "./util.js";
import { api } from "./page.js";

const STOPS_KEY = "mkb-stops-2"; // in localStorage: [[key, state], ...]
const STOPS_OLD = "mkb-stops";
const STOPS_MAX = 40;

let shipped = new Map();

function seen() {
	try {
		const list = JSON.parse(localStorage.getItem(STOPS_KEY));
		return Array.isArray(list) ? list : [];
	} catch (e) {
		return []; // no storage: only the shipped ones are known
	}
}

const seenKey = (key) => (VERSION || "") + " " + key;

// The state at the untouched run's stop, or null.
function stopKnown(key) {
	const own = seen().find(([k]) => k === seenKey(key));
	return own ? own[1] : shipped.get(key) ?? null;
}

// The untouched run of key stopped here in this browser.
function stopKeep(key, state) {
	const k = seenKey(key), list = seen(), known = list.find(([x]) => x === k);
	if (known && known[1] === state)
		return;
	try {
		localStorage.setItem(STOPS_KEY, JSON.stringify([...list.filter(([x]) => x !== k), [k, state]].slice(-STOPS_MAX)));
	} catch (e) {
		// no storage: not known to the next run
	}
}

async function initStops() {
	try {
		localStorage.removeItem(STOPS_OLD);
	} catch (e) {
		// no storage: there are none
	}
	try {
		const r = await fetch(withV("stops.json"));
		if (!r.ok)
			return;
		shipped = new Map((await r.json()).stops.map((s) => [s.key, s.state]));
		api.show.updateDebugUi(); // a run can have stopped meanwhile
	} catch (e) {
		console.warn("stops.json:", e);
	}
}

// Another tab has seen where an untouched run stops.
window.addEventListener("storage", (ev) => {
	if (ev.key === STOPS_KEY)
		api.show.updateDebugUi();
});

export { STOPS_KEY, stopKnown, stopKeep, initStops };
