// The page API's showing part (C2b): a narration box and a path's
// walkthrough, both over the page on every tab (a real session built its
// own toast inside the Machine tab's screen, which no other tab showed).
// They are the page's own elements, fixed in the window, outside the tab
// panels and the chat's panel; their style is pageapi.css, loaded with the
// first one. The walkthrough is a list of a path's hops (call_path): each
// opens its function's line in the Source panel, says how it was reached
// and can take the debugger there (Run to, or Back to for a hop the run has
// passed).

import { ApiError } from "./pageapiutil.js";
import { hopLine } from "./pageapicalls.js";
import { placeOverlays, watchOverlays, overlayLayout } from "./overlays.js";

// A narration's reading time (s): about 180 words a minute, plus 2 s to
// notice it, 3 s at least, a minute at most.
const WORDS_PER_MINUTE = 180;
function readingSeconds(text) {
	const words = String(text).trim().split(/\s+/).filter(Boolean).length;
	return Math.round(Math.min(60, Math.max(3, (words * 60) / WORDS_PER_MINUTE + 2)));
}

// A wait of ms that signal's abort ends with an AbortError.
const sleep = (ms, signal) => new Promise((resolve, reject) => {
	signal?.throwIfAborted();
	const t = setTimeout(resolve, ms);
	if (signal)
		signal.addEventListener("abort", () => {
			clearTimeout(t);
			reject(new DOMException("stopped", "AbortError"));
		}, { once: true });
});

const SHOW_API = [
	{ name: "narrate", tool: "narrate", kind: "action",
		args: { text: ["string", "What to say (plain text, 1-3 sentences); empty clears the box"],
			title: ["string", "A short title, the box's header; left out: the shown box keeps its title (one title for a whole tour)"],
			seconds: ["number", "How long it stays; leave it out: the text's reading time (about 180 words a minute plus 2 s); 0: until " +
				"the next narrate"], wait: ["boolean", "Return only when the user had the reading time, default false"] },
		does: "Show a narration box over the page, on every tab, for a demo, a tour or a walkthrough: the user reads it while you " +
			"open tabs and run things (they may have closed the chat). A new one replaces the old one once the old one's reading time " +
			"has passed (this call waits for that). The page places the box: at the top in the middle, or beside the chat's panel " +
			"when the panel is there, never over the panel's buttons; you cannot move it, nor the chat's panel. The result says " +
			"where it is.", example: "api.narrate({ title: \"Tour\", text: \"The kernel starts here.\" })" },
	{ name: "overlays", kind: "query", args: {},
		does: "Where the narration box and the walkthrough are, and whether they lie over the chat's panel or its buttons.",
		example: "api.overlays()" },
	{ name: "presentPath", tool: "present_path", kind: "action",
		args: { from: ["string", "As call_path takes it"], to: ["string", "As call_path takes it"], title: ["string", "Its title"],
			notes: ["string", "Your words per hop: lines \"function: note\""], static: ["boolean", "Show the static path, not the recorded one"] },
		required: ["from", "to"],
		does: "Show the path from A to B (call_path) to the user as a walkthrough over the page: one button per hop that opens its " +
			"line in the Source panel and says how it was reached, Previous and Next, and Go there (the debugger runs to that " +
			"function, or back to it). Gives the hops.", example: "await api.presentPath({ from: \"startup_32\", to: \"Hello, World!\" })" },
	{ name: "walkthrough", tool: "walkthrough", kind: "action",
		args: { hop: ["integer", "Open this hop (1 is the first)"], go: ["boolean", "Also take the debugger there"], close: ["boolean", "Close it"] },
		does: "Move the walkthrough present_path showed: open a hop (as the user's click does), take the debugger there, or close it.",
		example: "await api.walkthrough({ hop: 3 })" },
];

let styled = null;

function style(page) {
	if (!styled)
		styled = new Promise((resolve) => {
			const l = document.createElement("link");
			l.rel = "stylesheet";
			l.href = page.withV ? page.withV("pageapi.css") : "pageapi.css";
			l.onload = l.onerror = () => resolve();
			document.head.append(l);
		});
	return styled;
}

const el = (tag, props = {}, ...kids) => {
	const e = document.createElement(tag);
	for (const [k, v] of Object.entries(props))
		if (k === "dataset")
			Object.assign(e.dataset, v);
		else if (k.startsWith("on"))
			e.addEventListener(k.slice(2), v);
		else if (v !== undefined && v !== null)
			e.setAttribute(k, v);
	e.append(...kids.filter((x) => x !== null && x !== undefined));
	return e;
};

function makeShow(page, core, parts) {
	let timer = 0;
	const W = { box: null, hops: [], at: -1, notes: new Map(), title: "" };

	// The shown narration's title, and until when (ms, Date.now()) its text is being read.
	const N = { title: "", readUntil: 0 };

	async function narrate({ text = "", title, seconds, wait = false } = {}, { signal } = {}) {
		await style(page);
		let box = document.getElementById("mkb_narrate");
		const t = String(text).slice(0, 600);
		if (!t.trim()) {
			clearTimeout(timer);
			if (box)
				box.remove();
			N.title = "";
			N.readUntil = 0;
			placeOverlays();
			return { shown: false };
		}
		// The shown text gets its reading time before this one replaces it.
		const waited = box ? Math.max(0, N.readUntil - Date.now()) : 0;
		if (waited)
			await sleep(waited, signal);
		box = document.getElementById("mkb_narrate");
		clearTimeout(timer);
		if (!box) {
			box = el("div", { id: "mkb_narrate", class: "mkbnarrate", role: "status", "aria-live": "polite" });
			document.body.append(box);
		}
		const head = title === undefined || title === null ? N.title : String(title);
		N.title = head;
		const read = readingSeconds(head + " " + t), s = Number(seconds);
		const keep = seconds === 0 || s === 0 ? 0 : seconds === undefined || seconds === null || seconds === "" || !Number.isFinite(s) ? read :
			Math.min(Math.max(read, s), 600);
		box.replaceChildren(...(head ? [el("strong", {}, head), " "] : []), t);
		box.dataset.seconds = keep ? String(keep) : "until the next";
		box.dataset.reading = String(read);
		N.readUntil = Date.now() + read * 1000;
		if (keep) {
			const mine = box;
			timer = setTimeout(() => {
				mine.remove();
				placeOverlays();
			}, keep * 1000);
		}
		placeOverlays();
		watchOverlays();
		const out = { shown: true, text: box.textContent, title: head, seconds: keep || "until the next", reading_seconds: read,
			place: box.dataset.place };
		if (waited)
			out.waited_for_the_previous = Math.round(waited / 100) / 10;
		if (/over the chat/.test(box.dataset.place))
			out.note = "no room clear of the chat's panel: the user can close the chat or press Peek";
		if (wait)
			await sleep(read * 1000, signal);
		return out;
	}

	const hopText = (h) => h.function + (h.file ? "  " + h.file + ":" + h.line : "");

	// Where the debugger is in the run: a hop at or before it is behind.
	const now = () => {
		const st = core.snap().stepper;
		return st ? st.steps - page.runStart() : -1;
	};

	async function goTo(h) {
		const target = h.entry || h.function;
		return h.step !== undefined && h.step < now() ? parts.backTo({ target }) : parts.runTo({ target });
	}

	function drawHop() {
		const h = W.hops[W.at], box = W.box;
		if (!box || !h)
			return;
		for (const b of box.querySelectorAll(".mkbwalk-hops button"))
			b.setAttribute("aria-current", Number(b.dataset.i) === W.at ? "step" : "false");
		const how = [h.how, h.called_from ? "called from " + h.called_from : "", h.step !== undefined ? "at instruction " +
			h.step.toLocaleString("en") + " from the entry" : "", h.instructions !== undefined ? h.instructions.toLocaleString("en") +
			" instructions inside" : ""].filter(Boolean).join("; ");
		box.querySelector(".mkbwalk-detail").replaceChildren(el("strong", {}, (W.at + 1) + ". " + h.function), " " + how + ".",
			...(W.notes.get(h.function) ? [el("br"), W.notes.get(h.function)] : []));
		box.querySelector(".mkbwalk-prev").disabled = W.at <= 0;
		box.querySelector(".mkbwalk-next").disabled = W.at >= W.hops.length - 1;
		box.querySelector(".mkbwalk-go").textContent = h.step !== undefined && h.step < now() ? "Back to here" : "Run to here";
		box.querySelector(".mkbwalk-go").disabled = !core.snap().stepper || !(h.entry || h.function);
	}

	function openHop(i) {
		W.at = Math.max(0, Math.min(W.hops.length - 1, i));
		const h = W.hops[W.at];
		if (h && h.file)
			page.openSourceLine(h.file, h.line);
		drawHop();
		return h;
	}

	function closeWalk() {
		if (W.box)
			W.box.remove();
		W.box = null;
		W.hops = [];
		W.at = -1;
		placeOverlays();
	}

	function drawWalk() {
		if (W.box)
			W.box.remove();
		const list = el("ol", { class: "mkbwalk-hops" }, ...W.hops.map((h, i) => el("li", {}, el("button", { type: "button", dataset: { i },
			onclick: () => openHop(i) }, hopText(h)))));
		const say = el("p", { class: "mkbwalk-say", role: "status", "aria-live": "polite" });
		const go = el("button", { type: "button", class: "mkbwalk-go", onclick: async () => {
			say.textContent = "Going there...";
			try {
				const r = await goTo(W.hops[W.at]);
				say.textContent = r.status || (r.reached ? "There." : "Stopped elsewhere.");
			} catch (e) {
				say.textContent = e.message;
			}
			drawHop();
		} }, "Run to here");
		W.box = el("section", { id: "mkb_walk", class: "mkbwalk", "aria-label": "Walkthrough: " + W.title },
			el("div", { class: "mkbwalk-head" }, el("strong", {}, W.title),
				el("button", { type: "button", class: "mkbwalk-close", "aria-label": "Close the walkthrough", onclick: closeWalk }, "×")),
			list, el("p", { class: "mkbwalk-detail" }),
			el("div", { class: "mkbwalk-bar" }, el("button", { type: "button", class: "mkbwalk-prev", onclick: () => openHop(W.at - 1) }, "Previous"),
				el("button", { type: "button", class: "mkbwalk-next", onclick: () => openHop(W.at + 1) }, "Next"), go), say);
		W.box.addEventListener("keydown", (ev) => {
			if (ev.key === "Escape")
				closeWalk();
		});
		document.body.append(W.box);
		placeOverlays();
		watchOverlays();
	}

	async function presentPath({ from, to, title, notes = "", static: only = false } = {}, { signal } = {}) {
		await style(page);
		const r = await parts.callPath({ from, to, static: only }, { signal });
		const rec = r.recorded && r.recorded.hops, sta = r.static && r.static.hops;
		const hops = only ? sta : rec && rec.length ? rec : sta;
		if (!hops || !hops.length)
			throw new ApiError("no path to show: " + [r.recorded && r.recorded.note, r.static && r.static.note].filter(Boolean).join("; "));
		W.hops = hops;
		W.title = String(title || "From " + r.from + " to " + r.to) + (hops === sta ? " (static, direct calls)" : "");
		W.notes = new Map(String(notes).split("\n").map((l) => /^\s*([\w.$]+)\s*:\s*(.+)$/.exec(l)).filter(Boolean).map((m) => [m[1], m[2]]));
		drawWalk();
		openHop(0);
		return { shown: hops.length + " hops", kind: hops === sta ? "static" : "recorded", title: W.title,
			hops: hops.map(hopLine).join("\n"),
			notes: r.notes };
	}

	async function walkthrough({ hop, go = false, close = false } = {}) {
		if (close) {
			closeWalk();
			return { closed: true };
		}
		if (!W.box)
			throw new ApiError("no walkthrough is shown: present_path shows one");
		const h = openHop(hop ? (hop | 0) - 1 : W.at);
		const out = { hop: W.at + 1, of: W.hops.length, function: h.function, source: h.file ? h.file + ":" + h.line : undefined };
		if (go)
			out.debugger = await goTo(h);
		drawHop();
		return out;
	}

	return { narrate, presentPath, walkthrough, overlays: overlayLayout };
}

export { SHOW_API, makeShow, readingSeconds, style };
