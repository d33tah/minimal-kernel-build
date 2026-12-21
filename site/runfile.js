"use strict";
// The run box's Download run, Replay and run file (the Snapshots tab,
// snapshotspanel.jsx): the run up to now as a JSON file, and a run replayed
// from now or from a file (replay.js replayRun). Out of replay.js (A3zb: its
// length).

import { stepper } from "./page.js";
import { ffOnTheWay } from "./fastforward.js";
import { runNow, runStatus, replayRun } from "./replay.js";

function runFileName(run) {
	return run.kernel.replace(/[^\w.-]+/g, "_") + "-" + run.end.at + ".mkbrun.json";
}

function downloadRun() {
	// A3f: as Save (snapshots.js), nothing of a point it could not repeat.
	if (ffOnTheWay(stepper)) {
		runStatus("Not downloaded: this point is on the fast-forward to the kernel entry. The JIT runs that part in slices a replay " +
			"cannot stop inside, so a replay of this run would differ. Press Continue and download after the kernel entry.", "error");
		return;
	}
	const run = runNow();
	if (!run)
		return;
	const a = document.createElement("a");
	a.href = URL.createObjectURL(new Blob([JSON.stringify(run)], { type: "application/json" }));
	a.download = runFileName(run);
	a.click();
	setTimeout(() => URL.revokeObjectURL(a.href), 10000);
	runStatus("Downloaded " + a.download + ": " + run.log.length + " log entries, ends at instruction " + run.end.at.toLocaleString("en") + ".", "");
}

// Replay (the run box's button): this run from boot.
function replayNow() {
	const run = runNow();
	if (run)
		replayRun(run).catch((e) => runStatus("Replay failed: " + e, "error"));
}

// The file input's change: the run in the file picked.
async function replayFile(input) {
	const f = input.files[0];
	if (!f)
		return;
	let run = null;
	try {
		run = JSON.parse(await f.text());
	} catch (e) {
		runStatus("Cannot replay " + f.name + ": not JSON (" + e.message + ").", "error");
		return;
	} finally {
		input.value = "";
	}
	replayRun(run).catch((e) => runStatus("Replay failed: " + e, "error"));
}

export { downloadRun, replayNow, replayFile };
