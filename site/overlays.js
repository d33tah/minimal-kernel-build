// Where the boxes the page API puts over the page go (C2d item 1): the
// narration box (pageapishow.js narrate, #mkb_narrate) and the path's
// walkthrough (#mkb_walk), clear of the AI chat's panel (#chat_panel).
// The operator: "nie zasłoń mi przycisku X w górnym prawym bo czasem
// obserwuję Twój chain of thought": the narration, at the top in the
// middle, lay over the panel's header buttons when the window was not tall
// (and a model then promised to move it, which it cannot). On a wide
// screen the walkthrough and the panel must not cover each other either.
//
// The narration stays at the top in the middle when that is clear of the
// panel and the walkthrough; otherwise it goes to the middle of the free
// strip left of the panel, right of it, above or below it (the first that
// fits), else anywhere clear of the panel's header at least. The
// walkthrough stays at the bottom left when that is clear of the panel;
// otherwise it gets narrower to fit left of the panel, or goes to the top
// left above the panel, or (no room beside nor above: the Source panel
// takes half the window) at the top of the panel's column with the panel
// made shorter under it. On a phone the panel fills the screen and both
// boxes are under it (it is over them), so they never cover its buttons.
//
// overlayLayout() is the test hook (api.overlays()): every box, where it
// is and what it covers; narrate's result says where its box went.

const M = 8; // the gap kept around the boxes (px)
const NARRATE_MAX = 544; // 34rem, as pageapi.css
const MIN_W = 220; // the narrowest narration box worth showing
const WALK_W = 384; // 24rem, as pageapi.css

const rect = (el) => {
	const r = el.getBoundingClientRect();
	return { left: Math.round(r.left), top: Math.round(r.top), right: Math.round(r.right), bottom: Math.round(r.bottom) };
};
const meets = (a, b, m = 0) => !!a && !!b && a.left < b.right + m && b.left < a.right + m && a.top < b.bottom + m && b.top < a.bottom + m;
const shown = (el) => !!el && !el.hidden && el.getClientRects().length > 0;
const byId = (id) => document.getElementById(id);
// The chat's panel over the whole window (a phone): the boxes stay under it.
const fills = (c) => !!c && c.left <= 1 && c.top <= 1 && c.right >= innerWidth - 1 && c.bottom >= innerHeight - 1;

function panelBox() {
	const p = byId("chat_panel");
	return shown(p) ? rect(p) : null;
}

// The panel's header buttons (X, Settings, Peek...), what must never be covered.
function headBox() {
	const h = document.querySelector("#chat_panel .chathead");
	return h && shown(byId("chat_panel")) ? rect(h) : null;
}

function placeWalk(w) {
	const panel = byId("chat_panel");
	Object.assign(w.style, { left: "", top: "", bottom: "", width: "", maxHeight: "" });
	if (panel && panel.dataset.squeezed) {
		panel.style.maxHeight = "";
		delete panel.dataset.squeezed;
	}
	const c = panelBox();
	let place = "bottom left";
	if (fills(c))
		place = "under the chat (it fills the window)";
	else if (c && meets(rect(w), c, M)) {
		if (c.left - 2 * M >= 240) {
			w.style.width = Math.min(WALK_W, c.left - 2 * M) + "px";
			place = "bottom left, narrower";
		} else if (c.top - 2 * M >= 260) {
			Object.assign(w.style, { top: M + "px", bottom: "auto", maxHeight: c.top - 2 * M + "px" });
			place = "top left, above the chat";
		} else if (innerHeight - c.bottom - 2 * M >= 200) {
			// The panel folded by Peek at the top (a phone): below its bar.
			Object.assign(w.style, { top: c.bottom + M + "px", bottom: "auto", maxHeight: Math.min(innerHeight * 0.45,
				innerHeight - c.bottom - 2 * M) + "px" });
			place = "below the chat";
		} else {
			Object.assign(w.style, { left: c.left + "px", width: c.right - c.left + "px", top: M + "px", bottom: "auto",
				maxHeight: Math.min(360, Math.round(innerHeight * 0.4)) + "px" });
			panel.style.maxHeight = Math.max(160, innerHeight - rect(w).bottom - 2 * M) + "px";
			panel.dataset.squeezed = "1";
			place = "top of the chat's column, the chat shorter";
		}
	}
	w.dataset.place = place;
	return place;
}

// The free strips around a box b in the window, in the order they are tried.
const strips = (b) => [
	{ name: "left of", left: 0, right: b.left, top: 0, bottom: innerHeight },
	{ name: "right of", left: b.right, right: innerWidth, top: 0, bottom: innerHeight },
	{ name: "above", left: 0, right: innerWidth, top: 0, bottom: b.top },
	{ name: "below", left: 0, right: innerWidth, top: b.bottom, bottom: innerHeight },
];

// n at the top of strip s, in its middle, if it fits and meets none of avoid.
function tryStrip(n, s, avoid) {
	const room = s.right - s.left - 2 * M;
	if (room < MIN_W)
		return false;
	Object.assign(n.style, { transform: "none", maxWidth: Math.min(NARRATE_MAX, room) + "px", top: s.top + M + "px", left: "0px", bottom: "auto" });
	const w = n.offsetWidth, h = n.offsetHeight;
	if (s.top + M + h > s.bottom - M)
		return false;
	n.style.left = Math.round(s.left + (s.right - s.left - w) / 2) + "px";
	return !avoid.some((a) => meets(rect(n), a, M / 2));
}

function placeNarrate(n) {
	Object.assign(n.style, { left: "", top: "", bottom: "", transform: "", maxWidth: "" });
	const c = panelBox(), w = shown(byId("mkb_walk")) ? rect(byId("mkb_walk")) : null;
	let place = matchMedia("(max-width: 640px)").matches ? "bottom" : "top";
	if (fills(c))
		place = "under the chat (it fills the window)";
	else {
		const avoid = [c, w].filter(Boolean);
		if (avoid.some((a) => meets(rect(n), a, M / 2))) {
			place = "";
			for (const o of avoid)
				for (const s of strips(o))
					if (!place && tryStrip(n, s, avoid))
						place = "top, " + s.name + " the " + (o === c ? "chat" : "walkthrough");
			// No room clear of everything: clear of the chat's header buttons at least.
			const head = headBox();
			for (const s of head ? strips(head) : [])
				if (!place && tryStrip(n, s, [head, w].filter(Boolean)))
					place = "over the chat's conversation, " + s.name + " its buttons";
			if (!place) {
				Object.assign(n.style, { left: "", top: "", bottom: "", transform: "", maxWidth: "" });
				place = "top (over the chat: no room)";
			}
		}
	}
	n.dataset.place = place;
	return place;
}

let frame = 0;

// Place both boxes now (the walkthrough first: the narration avoids it).
function placeOverlays() {
	cancelAnimationFrame(frame);
	frame = 0;
	const w = byId("mkb_walk"), n = byId("mkb_narrate");
	if (w)
		placeWalk(w);
	else {
		const panel = byId("chat_panel");
		if (panel && panel.dataset.squeezed) {
			panel.style.maxHeight = "";
			delete panel.dataset.squeezed;
		}
	}
	if (n)
		placeNarrate(n);
}

const later = () => {
	if (!frame)
		frame = requestAnimationFrame(placeOverlays);
};

let watching = null;

// Place them again when the window, the chat's panel or a box changes
// (the panel opens, closes, peeks; the Source panel opens and the chat's
// panel moves; a box's text changes its size). Once is enough.
function watchOverlays() {
	if (watching)
		return;
	const sizes = new ResizeObserver(later);
	const seen = new WeakSet();
	const observe = () => {
		for (const id of ["chat_panel", "mkb_narrate", "mkb_walk"]) {
			const el = byId(id);
			if (el && !seen.has(el)) {
				seen.add(el);
				sizes.observe(el);
			}
		}
	};
	watching = new MutationObserver(() => {
		observe();
		later();
	});
	watching.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["hidden", "data-peek", "data-view"] });
	addEventListener("resize", later);
	observe();
}

// The test hook: the chat's panel and its buttons, each box, where it went
// and whether it lies over the panel or its buttons (or under the panel).
function overlayLayout() {
	const c = panelBox(), head = headBox();
	const buttons = c ? [...document.querySelectorAll("#chat_panel .chathead button")].filter(shown).map((b) => ({ id: b.id, box: rect(b) })) : [];
	const one = (id) => {
		const el = byId(id);
		if (!shown(el))
			return null;
		const b = rect(el), under = !!c && Number(getComputedStyle(el).zIndex) < Number(getComputedStyle(byId("chat_panel")).zIndex);
		return { box: b, place: el.dataset.place || "", seconds: el.dataset.seconds, over_chat: !under && meets(b, c),
			over_chat_buttons: !under && buttons.some((x) => meets(b, x.box)), under_chat: under && meets(b, c) };
	};
	const narrate = one("mkb_narrate"), walk = one("mkb_walk");
	return { window: [innerWidth, innerHeight], chat: c ? { box: c, header: head, buttons } : null, narrate, walk,
		walk_meets_narrate: !!narrate && !!walk && meets(narrate.box, walk.box) };
}

export { placeOverlays, watchOverlays, overlayLayout };
