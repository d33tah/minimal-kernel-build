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

import { prefSpeed, setPrefSpeed } from "./page.js";
import { MSET, setSettings } from "./machtab.js";

const RS_KEY = "mkb-replay-settings";
const RS_URL = ["mips", "speed", "count", "rtc", "seed", "paused", "panicbudget"];

// { url: { key: [before, replay's] }, ctl: { speed, clock, count: before }, boot: "next" | "own" }
let rs = null;

const rsUrl = () => new URLSearchParams(location.search);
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

// What is there before a replay sets its settings: rsHold's argument.
function rsBefore() {
	rsDrop();
	const p = rsUrl();
	return { url: Object.fromEntries(RS_URL.map((k) => [k, p.get(k)])), ctl: rsControls() };
}

// The replay has set its settings (was: rsBefore()): the next boot is its own.
function rsHold(was) {
	const p = rsUrl();
	rs = { url: Object.fromEntries(RS_URL.map((k) => [k, [was.url[k], p.get(k)]])), ctl: was.ctl, boot: "next" };
	rsSave();
}

// The person picked a control (runto.js): their pick stays after the replay.
function rsPicked(name) {
	if (rs && name in rs.ctl) {
		delete rs.ctl[name];
		rsSave();
	}
}

// Back to what was there before the replay.
function rsDrop() {
	if (!rs)
		return;
	const p = rsUrl();
	for (const [k, [before]] of Object.entries(rs.url)) {
		if (before === null)
			p.delete(k);
		else
			p.set(k, before);
	}
	history.replaceState(history.state, "", "?" + p.toString() + location.hash);
	const c = rs.ctl;
	if ("speed" in c)
		setPrefSpeed(c.speed);
	setSettings({ ...("clock" in c ? { clock: c.clock } : {}), ...("count" in c ? { count: c.count } : {}) });
	rs = null;
	rsSave();
}

// A machine is powered on (boot.js, before it reads its settings).
function rsBoot() {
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
	const p = rsUrl();
	if (got && got.url && got.ctl && Object.entries(got.url).every(([k, v]) => Array.isArray(v) && p.get(k) === v[1]))
		rs = { ...got, boot: "next" };
	else
		rs = null;
	rsSave();
}

export { rsBefore, rsHold, rsPicked, rsBoot, rsLoad };
