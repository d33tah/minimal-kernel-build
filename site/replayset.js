"use strict";
// The boot settings a replay sets (replay.js replayRun) belong to its own
// boot and to a reload of it (plan A3r). They are in the URL (?mips=,
// ?speed=, ?count=, ?rtc=, ?seed=, ?paused=, ?panicbudget= are read at
// boot and on a reload) and in the controls (speed, clock, count). Any
// later boot in the tab (a Kernel menu pick, Boot, a Switch) first puts
// back what was there before the replay: the URL's values, and each
// control the person has not picked since. They went to every later boot
// of the tab before: a hello-os picked after a replay of a run made at
// 100/µs, count off and seed 7 booted with those.
//
// The record is kept for the tab in sessionStorage, so that the boot after
// a reload of the replay's page is the replay's too, and the next one after
// that puts the settings back.

import { prefSpeed, setPrefSpeed, startPaused, setStartPaused } from "./page.js";
import { MSET, setSettings } from "./machtab.js";
import { urlValues, urlSetMany } from "./urlparams.js";
import { setFfNext } from "./fastforward.js";

const RS_KEY = "mkb-replay-settings";
const RS_URL = ["mips", "speed", "count", "rtc", "seed", "paused", "panicbudget"];
// A control and the URL parameter of its first value (urlparams.js, scope load).
const RS_CTL_URL = { speed: "speed", clock: "mips", count: "count" };

// { url: { key: [before, replay's] }, ctl: { speed, clock, count: before }, boot: "next" | "own" }
let rs = null;

const rsControls = () => ({ speed: prefSpeed, clock: MSET.clock, count: MSET.count });

function rsSave() {
	try {
		if (rs)
			sessionStorage.setItem(RS_KEY, JSON.stringify(rs));
		else
			sessionStorage.removeItem(RS_KEY);
	} catch (e) {
		// No storage: a reload of the replay's page keeps its settings for every boot.
	}
}

// A3s: a snapshot's Restore sets the count box to its run's (snapshots.js);
// the next boot puts back the box of before, as it does a replay's settings
// (a Kernel menu pick after a Restore booted with the restored run's box,
// and a reload with the one the person had picked).
let boxBefore = null;
function rsRestoredBox() {
	if (boxBefore === null)
		boxBefore = MSET.count;
}
function rsBoxBack() {
	if (boxBefore !== null)
		setSettings({ count: boxBefore });
	boxBefore = null;
}

// What is there before a replay sets its settings: rsHold's argument.
function rsBefore() {
	rsBoxBack();
	rsDrop();
	return { url: urlValues(RS_URL), ctl: rsControls(), paused: startPaused };
}

// The replay has set its settings (was: rsBefore()): the next boot is its
// own. ff: its fast-forward setting (fastforward.js setFfNext; not in the
// URL), which a reload of its page boots with again (A3s: the reload of a
// replay of a run made without the fast-forward fast-forwarded).
function rsHold(was, ff) {
	const now = urlValues(RS_URL);
	rs = { url: Object.fromEntries(RS_URL.map((k) => [k, [was.url[k], now[k]]])), ctl: was.ctl, ff, boot: "next", paused: was.paused };
	rsSave();
}

// A3u: the replay's boot was refused (boot.js: its kernel does not fit in
// the run's RAM). Its settings go back at once, and the page's start paused
// too (a1a3dc60c kept them all, and the run, for the next boot of any kernel).
function rsRefused() {
	if (rs && typeof rs.paused === "boolean")
		setStartPaused(rs.paused);
	setFfNext(null);
	rsDrop();
}

// The person picked a control (runto.js): their pick stays after the replay,
// and the URL's value of before the replay is not put back over it (A3s).
function rsPicked(name) {
	if (name === "count")
		boxBefore = null;
	if (rs &&(name in rs.ctl || RS_CTL_URL[name] in rs.url)) {
		delete rs.ctl[name];
		delete rs.url[RS_CTL_URL[name]];
		rsSave();
	}
}

// Back to what was there before the replay.
function rsDrop() {
	if (!rs)
		return;
	urlSetMany(Object.fromEntries(Object.entries(rs.url).map(([k, [before]]) => [k, before])));
	const c = rs.ctl;
	if ("speed" in c)
		setPrefSpeed(c.speed);
	setSettings({ ...("clock" in c ? { clock: c.clock } : {}), ...("count" in c ? { count: c.count } : {}) });
	rs = null;
	rsSave();
}

// A machine is powered on (boot.js, before it reads its settings).
function rsBoot() {
	rsBoxBack();
	if (!rs)
		return;
	if (rs.boot === "next") {
		rs.boot = "own";
		rsSave();
	} else
		rsDrop();
}

// The page is loaded (app.js): a reload of the replay's page (its URL still
// has the replay's values) boots with them once more; another URL in this
// tab drops the record.
function rsLoad() {
	let got = null;
	try {
		got = JSON.parse(sessionStorage.getItem(RS_KEY) || "null");
	} catch (e) {
		got = null;
	}
	const now = urlValues(RS_URL);
	if (got && got.url && got.ctl && Object.entries(got.url).every(([k, v]) => Array.isArray(v) && RS_URL.includes(k) && now[k] === v[1])) {
		rs = { ...got, boot: "next" };
		if (typeof rs.ff === "boolean")
			setFfNext(rs.ff);
	} else
		rs = null;
	rsSave();
}

export { rsBefore, rsHold, rsPicked, rsBoot, rsLoad, rsRestoredBox, rsRefused };
