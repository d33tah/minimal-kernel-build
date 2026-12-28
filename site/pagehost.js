// What the page API (pageapi.js and its parts, C2/C2b) works the page
// through: the functions the page's own buttons call and the state they
// read, handed over in one object. The chat (chatbutton.js) and window.MKB's
// pageApi() get the same object, so the same API: one set of breakpoints,
// one narration box, one walkthrough.
//
// pageApi() loads pageapi.js on its first call (it is not in the bundle,
// as the chat is not: nothing of it runs at boot) and gives the API, the
// one run_js passes as api: await MKB.pageApi() in a page script or the
// console (README.md, "Page API").

import { state, api, setStartPaused } from "./page.js";
import { withV } from "./util.js";
import { openSourceFile, openSourceLine } from "./source.js";
import { srcFile, SRC } from "./srctext.js";
import { srcOverlay } from "./srcedit.js";
import { rbRun, RB } from "./rebuild.jsx";
import { HP, hpPatches, hpRun } from "./hotpatch.jsx";
import { SNAP, saveSnapshot, restoreSnapshot, snapRestoreWhy } from "./snapshots.js";
import { snapshots } from "./snaprecord.js";
import { loading, chooseKernel, bootPressed } from "./kernel.js";
import { doStep, machPause, machContinue, runToGo, chooseSpeed } from "./runto.js";
import { REV, revBackTo } from "./reverse.js";
import { DBGSTATUS, dbgStatusText, setRunToText } from "./dbgtab.js";
import { G, buildTree, fEnd, recTo, runStart } from "./graphdata.js";
import { graphView, graphSearch } from "./graphinit.js";
import { renderGraphInfo, focusFrame, GINFO } from "./graph.js";
import { jumpsFor, JK } from "./jumps.js";
import { SPEEDS, MSET } from "./machtab.js";
import { ffActive } from "./fastforward.js";
import { pageWalk } from "./pagewalk.js";
import { endText } from "./debugui.js";

const PAGE_HOST = Object.freeze({
	state, api, srcFile, srcInfo: () => SRC, openSourceFile, openSourceLine, chooseKernel, bootPressed, loading, doStep, machPause,
	machContinue, srcOverlay, rebuild: rbRun, rb: () => RB,
	// C2b: Run to and Back to with the Debugger's own code, its status line.
	runToGo, revBackTo, rev: () => REV, dbgStatusText, dbgSaid: () => DBGSTATUS.said, setRunToText, setStartPaused, chooseSpeed,
	speeds: SPEEDS.map(([v]) => v), speedNow: () => MSET.speed, ffActive: () => ffActive,
	// The Calls tab: its state and views, the recorded call tree.
	G, buildTree, fEnd, recTo, runStart, graphView, graphSearch, renderGraphInfo, focusFrame, graphInfo: () => GINFO,
	// The build's static paths (disasm.json's calls and jumps).
	jumpsFor, JK,
	// Patch running kernel, snapshots, the build log.
	hp: () => HP, hpPatches, hpRun, snap: () => SNAP, snapshots: () => snapshots, saveSnapshot, restoreSnapshot, snapRestoreWhy,
	buildLog: () => RB.logEl.textContent,
	// C2d: virtual addresses (read_memory, show_memory), the run end banner's text (machine_state).
	pageWalk, endText,
	withV,
});

let made = null;

// The module chat.js imports: the same URL, stamped as stamp.py stamps
// chat.js's imports (withV), so the same module and the same API object (a
// plain "./pageapi.js" is another module on the deployed site: another set
// of breakpoints, narration and walkthrough). Not a literal, so esbuild
// leaves the import to the browser.
const PAGEAPI = "./pageapi.js";

function pageApi() {
	if (!made)
		made = import(withV(PAGEAPI)).then((m) => m.makePageApi(PAGE_HOST)).catch((e) => {
			made = null; // the next call tries again
			throw e;
		});
	return made;
}

export { PAGE_HOST, pageApi };
