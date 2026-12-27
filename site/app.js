"use strict";

// The page's entry (index.html loads it): init() wires the page's controls
// to the modules that do the work, reads the URL's options and loads the
// first kernel. What the page does is in the modules it imports (README.md,
// "Scripts: ES modules, no globals"); what they share is page.js's state
// store and API.

// Its own exports, for window.MKB (debug.js).
import * as app from "./app.js";

import { PAGE, $, withV } from "./util.js";
import { setStartPaused, setPrefSpeed, kernels, tab, selectedPage, setKernels, image, emulator, state, api } from "./page.js";
import { exposeMKB } from "./debug.js";
import { initJumps } from "./jumpview.js";
import { renderGraphInfo } from "./graph.js";
import { initGraph } from "./graphinit.js";
import { dbgOnChange } from "./dbginfo.js";
import { initSource, openSourceFile, openSourceLine } from "./source.js";
import { srcFile, SRC } from "./srctext.js";
import { initSrcEdit, srcOverlay } from "./srcedit.js";
import { initCoverage } from "./coverage.js";
import { initImport, setCmdlineFromUrl, showImported } from "./symimport.js";
import { MEV } from "./memevents.js";
import { MMAP } from "./memmap.js";
import { QUESTS } from "./quests.jsx";
import { setupVars } from "./vars.js";
import { initSnapshots } from "./snapshots.js";
import { initReplay, replayOvertaken } from "./replay.js";
import { rdOfBm, rdBootOf, rdMachine } from "./filekey.js";
import { recDiff } from "./recdiff.js";
import { initStops } from "./stops.js";
import { initReverse } from "./reverse.js";
import { initBookmarks } from "./bminit.js";
import { bmLinkDead } from "./bookmarks.js";
import { BM } from "./bmdata.js";
import { ramOfEntry } from "./header.js";
import { initRebuild, rbRun, RB } from "./rebuild.jsx";
import { initHotPatch } from "./hotpatch.jsx";
import { MHEAD, setStatus } from "./machtab.js";
import { setAutoscan, scan } from "./scan.js";
import { initLegend, drawMaps, pageAt, showHover } from "./memview.js";
import { selectPage } from "./listing.js";
import { watchPanicText, watchJitEnd, sampleSpeed, SPEED_SAMPLE_MS, loadVersion, updateDebugUi, initRunBadge,
	SPEED_KEY, MIPS_KEY, renderContext, COUNT_KEY, syncSrcToggle } from "./debugui.js";
import { initCompactTabs, initPhoneLayout, readHash } from "./tabs.jsx";
import { initNav } from "./nav.js";
import { listingStale } from "./symview.js";
import { onVisibility } from "./run.js";
import { prefetchWasm } from "./boot.js";
import { initTips } from "./tips.js";
import { loadKernel, loading, linkLineDone, urlLoadFailed, chooseKernel, bootPressed } from "./kernel.js";
import { SPEEDS, CLOCKS, setSettings, addRam } from "./machtab.js";
import { mountShell } from "./shell.jsx";
import { rsLoad } from "./replayset.js";
import { initChat } from "./chatbutton.js";
import { doStep, machPause, machContinue } from "./runto.js";
import { urlGet, urlHas } from "./urlparams.js";

async function init() {
	// The kernel list and v86.wasm are fetched while the page sets itself up.
	prefetchWasm();
	const kernelsJson = fetch(withV("kernels.json")).then((r) => r.json());
	// The React components first (shell.jsx): their controls exist from here on.
	mountShell();
	rsLoad(); // a reload of a replay's page boots with its settings once
	MEV.panel();
	MMAP.init(); // memmap.js
	QUESTS.init(); // quests.js
	// ?mem=BYTES may name any multiple of 4 KiB, for probing the minimum.
	let memParam = null;
	const m = Number(urlGet("mem"));
	if (Number.isInteger(m) && m > 0 && m % PAGE === 0) {
		memParam = String(m);
		addRam(memParam);
	}
	setStartPaused(urlGet("paused") === "1");
	const options = SPEEDS.map(([v]) => v);
	let stored = null;
	try {
		stored = localStorage.getItem(SPEED_KEY);
	} catch (e) {
		stored = null;
	}
	setPrefSpeed([urlGet("speed"), stored, "1000"].find((v) => options.includes(v)));
	const clocks = CLOCKS.map(([v]) => v);
	let storedMips = null;
	try {
		storedMips = localStorage.getItem(MIPS_KEY);
	} catch (e) {
		storedMips = null;
	}
	setSettings({ clock: [urlGet("mips"), storedMips, "10"].find((v) => clocks.includes(v)) });
	initTips();
	initLegend();
	drawMaps();
	initReverse();
	initGraph();
	initImport();
	setInterval(watchPanicText, 250);
	setInterval(watchJitEnd, 250);
	setInterval(sampleSpeed, SPEED_SAMPLE_MS);
	document.addEventListener("visibilitychange", onVisibility);
	document.addEventListener("resume", onVisibility);
	loadVersion();
	let storedCount = null;
	try {
		storedCount = localStorage.getItem(COUNT_KEY);
	} catch (e) {
		storedCount = null;
	}
	if (urlGet("count") === "0" || (!urlHas("count") && storedCount === "0"))
		setSettings({ count: false });
	initSource();
	initSrcEdit();
	initRebuild();
	initHotPatch();
	initJumps();
	initCoverage();
	setupVars();
	dbgOnChange(() => {
		syncSrcToggle();
		showImported();
		if (tab === "debugger")
			renderContext();
		if (tab === "page")
			listingStale();
		renderGraphInfo();
	});
	updateDebugUi();
	initCompactTabs();
	initPhoneLayout();
	initBookmarks(); // before the menu: its keys in the dialog first
	initRunBadge();
	// The chat button only: the chat loads on its first click. Its page API
	// (pageapi.js, C2) and tools go through these: the UI's own functions.
	initChat({ state, api, srcFile, srcInfo: () => SRC, openSourceFile, openSourceLine, chooseKernel, bootPressed, loading,
		doStep, machPause, machContinue, srcOverlay, rebuild: rbRun, rb: () => RB });
	window.addEventListener("hashchange", () => {
		readHash();
		linkInTab();
	});
	readHash();
	initNav();
	$("scan").addEventListener("click", () => scan());
	$("autoscan").addEventListener("change", setAutoscan);
	initSnapshots();
	initReplay();
	initStops();
	const canvas = $("pages");
	canvas.addEventListener("click", (ev) => {
		const p = pageAt(ev);
		if (p >= 0)
			selectPage(p);
	});
	canvas.addEventListener("mousemove", (ev) => showHover(pageAt(ev)));
	canvas.addEventListener("mouseleave", () => showHover(selectedPage));

	try {
		setKernels((await kernelsJson).kernels);
	} catch (e) {
		setStatus("No kernels.json (" + e + "). Load a bzImage from disk.");
		return;
	}
	const asked = urlGet("kernel"), wanted = kernels.find((k) => k.name === asked) || kernels[0];
	setSettings({ kernels: kernels.map((k) => [k.name, k.label || k.name]), kernel: wanted ? wanted.name : "" });
	if (!wanted) {
		setStatus("kernels.json lists no kernels. Load a bzImage from disk.");
		return;
	}
	// A3p: the URL names the kernel that ran (boot.js): one from disk is not
	// kept after a reload, and the reload booted the first listed kernel
	// without a word.
	if (asked && asked !== wanted.name) {
		MHEAD.urlMiss = { kernel: wanted.name, asked, text: urlMissSay(asked, wanted.name) };
		MHEAD.changed();
	}
	// A3r: and an initrd from disk named (boot.js urlFollow).
	// A3s: a kernel with its own initrd boots with that one (it said "no initrd").
	if (urlGet("initrd")) {
		const own = wanted.initrd ? "“" + wanted.initrd.split("/").pop() + "”, the initrd " + wanted.name + " comes with" : "no initrd";
		MHEAD.urlInitrd = { boots: 0, text: "“" + urlGet("initrd") + "” in the URL is an initrd that was picked from disk, and a file from disk " +
			"is not kept after a reload, so this boot has " + own + ". Pick that file again (initrd, Machine tab) to boot with it." };
		MHEAD.changed();
	}
	// ?cmdline= is the command line of the kernel the URL names, and of a
	// bzImage loaded from disk (A3q: not of other listed kernels).
	if (urlHas("cmdline") && (!asked || asked === wanted.name))
		setCmdlineFromUrl(urlGet("cmdline"), wanted.name, true);
	// "?initrd=" (empty): the kernel named booted without its own initrd (boot.js urlFollow).
	// (?mem= too: A3u, the RAM of a bzImage from disk, refused for the first listed kernel.)
	const named = !asked || asked === wanted.name;
	// (A3x: the RAM menu shows the size the load boots, also before it is here.)
	setSettings({ ram: (named && memParam) || ramOfEntry(wanted) });
	BM.linkTab = false;
	await urlBoot(wanted, named ? memParam : null, urlGet("initrd") === "" && named ? "none" : undefined);
}

// The URL's kernel booted. A3w: none for a link to a position that no step
// in this page gets to (the bookmarks list says why); Boot then starts the
// Kernel menu's kernel at the RAM menu's size. A3x: a link opened in this tab
// with only its #bm= new (no reload) goes the same way as in a fresh tab
// (after a link that booted nothing, the next one waited for ever, and the
// status line still named the first link).
async function urlBoot(wanted, mem, want) {
	const link = BM.pending && BM.pending.from === null && emulator ? BM.pending : null;
	// A3zb: a link in this tab to the machine running (its kernel the URL's)
	// is later than a Replay whose kernel is still fetched: the Replay does
	// not start (it booted after the link had landed, under the link's note).
	if (link && image && image.name === urlGet("kernel") && !recDiff(rdOfBm(link.b), rdMachine()).includes("kernel"))
		replayOvertaken("“" + link.b.name + "” was opened from a link");
	// A3z: a link's jump waits for the machine booted or on its way below where
	// the one running is not the URL's kernel, such as hello rebuilt here (it
	// was judged against that one: "not in this one", and never opened).
	// A3zb: not one of another kernel than the URL's, which no boot of that
	// kernel opens (it booted the shipped hello over a rebuilt one, then
	// said the link was not opened): it is judged against the machine running.
	if (link && (loading() || !(image && image.name === urlGet("kernel"))) && !recDiff(rdOfBm(link.b), rdBootOf(wanted, "")).includes("kernel"))
		link.over = emulator;
	const dead = await bmLinkDead();
	if (dead) {
		if (!image)
			setSettings({ kernel: wanted.name, ram: mem || ramOfEntry(wanted) });
		// A3y: and the URL's notes say what was booted for it, that is nothing
		// (the note under this line said "so hello was booted").
		if (MHEAD.urlMiss && MHEAD.urlMiss.asked && !image) {
			MHEAD.urlMiss = { ...MHEAD.urlMiss, text: urlMissSay(MHEAD.urlMiss.asked, "") };
			MHEAD.changed();
		}
		MHEAD.linkLine = dead + " Nothing was booted for it" + (image ? "." : ": Boot (Machine tab) starts " + wanted.name + " with the RAM menu's size.");
		setStatus(MHEAD.linkLine);
		return;
	}
	// (A link that booted nothing before is not the one the status line is about now.)
	linkLineDone();
	// (The machine running the URL's kernel, or the one on its way, is the
	// link's; and a link over a running machine that landed there or was
	// refused boots nothing.)
	if (loading() || (image && image.name === urlGet("kernel")) || (link && !link.over && BM.pending !== link))
		return;
	// A3y (bmrnd seed 14156): the Kernel and RAM menus show what this boots,
	// as at the start (a link in this tab over a rebuilt hello booted the
	// listed one and the menu still said "hello (rebuilt here)").
	setSettings({ kernel: wanted.name, ram: mem || ramOfEntry(wanted) });
	await loadKernel(wanted, mem, want).catch(urlLoadFailed);
}

// The note on a URL that names a kernel not listed (a bzImage from disk; A3p):
// booted, the listed kernel booted in its place, or "" where nothing was
// booted (A3y: a link no step gets to).
function urlMissSay(asked, booted) {
	return "“" + asked + "” in the URL is not one of the listed kernels (a bzImage from disk is not kept after a reload)" +
		(booted ? ", so " + booted + " was booted" : "") + ". Load that bzImage from disk (Machine tab) to run it again.";
}

// A hash change that was a link's #bm=: its kernel, as at the start (once
// the kernels are known; before that init() does it).
function linkInTab() {
	if (!BM.linkTab || !kernels.length)
		return;
	BM.linkTab = false;
	const asked = urlGet("kernel");
	urlBoot(kernels.find((k) => k.name === asked) || kernels[0], null);
}

// window.MKB, the page's one global (debug.js).
exposeMKB(app);

// init() in a microtask, once the bundle's evaluation is over, not from
// inside it (B1). With DevTools attached (the tests' Playwright too),
// Chromium records the stack of each fetch, and V8 then collects the
// source positions of every function on it: called from the bundle's top
// level, that is all of app.bundle.js parsed again, ~36 ms on d-claude's
// boot to "Hello, World!".
queueMicrotask(() => init().catch((e) => setStatus(String(e))));
