// The page API's way to show things (C2d item 10; operator: "model chujowo
// nawiguje po stronie, nie wie jaką ma strukturę i jak w niej podświetlać
// rzeczy i do czego scrollować"). A real session marked the whole Source
// panel with a CSS selector instead of a line, opened tabs blindly and
// measured with run_js whether its narration covered the chat's X. Here:
// page_map lists every tab's regions (pageapimap.js LAYOUT), and one show
// verb per kind of item switches the tab, scrolls the item into view clear
// of the chat panel, the narration and the walkthrough, marks only it (a
// frame and a label; the last mark goes unless keep), and says what the
// user sees: the tab, the item's box, whether it is fully in view, what
// covers it, and its text.

import { ApiError, near, sleep, until } from "./pageapiutil.js";
import { LAYOUT, OVER, TAB_IDS } from "./pageapimap.js";
import { style } from "./pageapishow.js";

const LABEL = ["string", "A short label shown beside the mark (default: what it is)"];
const KEEP = ["boolean", "Keep the marks shown before (default: this one replaces them)"];
const TABLES = ["until", "snapshots", "edits"];

const VIEW_API = [
	{ name: "layout", tool: "page_map", kind: "query", args: { tab: [TAB_IDS, "Only this tab (default: all, the regions of the tab shown)"] },
		does: "The page's map: every tab, its regions (element ids) with what they hold and the show verb for their items, whether " +
			"each is visible now, and what lies over every tab (the Source panel, this chat, the narration, the walkthrough).",
		example: "api.layout({ tab: \"debugger\" })" },
	{ name: "showSource", tool: "show_source", kind: "action",
		args: { path: ["string", "A source file, like init/main.c"], line: ["integer", "The line"], end_line: ["integer", "The last line, " +
			"default line (at most 40 lines)"], label: LABEL, keep: KEEP }, required: ["path", "line"],
		does: "Show source lines to the user: the Source panel opens at them, scrolled clear of the chat, and marks only those lines.",
		example: "await api.showSource({ path: \"init/main.c\", line: 1460, label: \"run_init_process\" })" },
	{ name: "showMemory", tool: "show_memory", kind: "action",
		args: { address: ["string", "Hex: physical, or virtual (kernel 0xc0100000, user mode's, through the page tables now)"],
			length: ["integer", "Bytes, default 16"], as: [["listing", "map"], "listing: the Page tab's lines (instructions or hex rows), " +
				"default; map: the page's square in the Memory tab"], label: LABEL, keep: KEEP }, required: ["address"],
		does: "Show memory to the user: the Page tab at the page holding it with its lines marked, or its page in the Memory tab's grid.",
		example: "await api.showMemory({ address: \"0xc01b3fa4\", length: 32 })" },
	{ name: "showCall", tool: "show_call", kind: "action",
		args: { name: ["string", "A function's name, like kernel_execve"], nth: ["integer", "Which recorded call, default 1"],
			view: [["timeline", "tree"], "The Calls tab's view, default timeline"], label: LABEL, keep: KEEP }, required: ["name"],
		does: "Show a recorded call to the user: the Calls tab with the call selected and marked in the timeline (or its rows in the " +
			"call tree), its counts under the chart.", example: "await api.showCall({ name: \"kernel_execve\" })" },
	{ name: "showRegister", tool: "show_register", kind: "action",
		args: { name: ["string", "A register: EAX, ESP, EFLAGS, CS, CR0, CR3..."], label: LABEL, keep: KEEP }, required: ["name"],
		does: "Show a register to the user in the Debugger tab (the general ones, or the folded CPU state rows, unfolded).",
		example: "await api.showRegister({ name: \"CR3\" })" },
	{ name: "showRow", tool: "show_row", kind: "action",
		args: { table: [TABLES, "until: the Machine tab's Until table; snapshots; edits: the Source tab's edited files"],
			key: ["string", "The row: a line or milestone of the Until table (\"Still alive\", exit, end, now), a snapshot's name, id or " +
				"number, an edited file's path"], label: LABEL, keep: KEEP }, required: ["table", "key"],
		does: "Show a table's row to the user, in its tab.", example: "await api.showRow({ table: \"until\", key: \"Still alive\" })" },
	{ name: "showEvent", tool: "show_event", kind: "action",
		args: { n: ["integer", "The row of the Events tab's list, 1 the first"], label: LABEL, keep: KEEP }, required: ["n"],
		does: "Show a memory event (a row of the Events tab) to the user.", example: "await api.showEvent({ n: 1 })" },
];

const $ = (id) => document.getElementById(id);
const shownEl = (e) => !!e && !e.hidden && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== "hidden";
const boxOf = (r) => ({ left: Math.round(r.left), top: Math.round(r.top), width: Math.round(r.width), height: Math.round(r.height) });
const motion = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");

// What can lie over an item: [element, name] of those shown.
function overlays() {
	const list = [["chat_panel", "the chat panel"], ["mkb_narrate", "the narration box"], ["mkb_walk", "the walkthrough"],
		["src_panel", "the Source panel"], ["runbadge", "the run menu toggle"]].map(([id, n]) => [$(id), n]);
	const top = document.querySelector(".top");
	if (top && getComputedStyle(top).position === "sticky")
		list.push([top, "the page's top bar"]);
	return list.filter(([e]) => shownEl(e));
}

function union(els) {
	const rs = els.map((e) => e.getBoundingClientRect()).filter((r) => r.width || r.height);
	if (!rs.length)
		return null;
	const l = Math.min(...rs.map((r) => r.left)), t = Math.min(...rs.map((r) => r.top));
	return { left: l, top: t, right: Math.max(...rs.map((r) => r.right)), bottom: Math.max(...rs.map((r) => r.bottom)),
		get width() { return this.right - this.left; }, get height() { return this.bottom - this.top; } };
}

const overlap = (a, b) => Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) *
	Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));

// The part of the window an element's scrolling ancestors let it show.
function clipOf(el) {
	let c = { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
	for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
		const s = getComputedStyle(p);
		if (/(auto|scroll|hidden)/.test(s.overflowY + s.overflowX)) {
			const r = p.getBoundingClientRect();
			c = { left: Math.max(c.left, r.left), top: Math.max(c.top, r.top), right: Math.min(c.right, r.right), bottom: Math.min(c.bottom, r.bottom) };
		}
	}
	return c;
}

function scroller(el) {
	for (let p = el.parentElement; p && p !== document.body; p = p.parentElement)
		if (/(auto|scroll)/.test(getComputedStyle(p).overflowY) && p.scrollHeight > p.clientHeight)
			return p;
	return null;
}

// Until the element stands still (a smooth scroll ended), at most 1.5 s.
async function settle(el, signal) {
	let was = null, same = 0;
	for (let i = 0; i < 30 && same < 2; i++) {
		await sleep(50, signal);
		const t = el.getBoundingClientRect().top;
		same = t === was ? same + 1 : 0;
		was = t;
	}
}

// What covers box (not el's own panel): the overlays' names.
const coveredBy = (box, el) => overlays().filter(([o]) => !o.contains(el) && overlap(box, o.getBoundingClientRect()) > 0).map(([, n]) => n);

// The largest stretch of el's clip free of the overlays over box's columns.
// The stretch of area (what a scroller shows) free of the overlays over
// box's columns: the largest, if box fits in it.
function freeBand(box, el, clip) {
	const cuts = overlays().filter(([o]) => !o.contains(el)).map(([o]) => o.getBoundingClientRect())
		.filter((r) => r.right > box.left && r.left < box.right).map((r) => [r.top, r.bottom]).sort((a, b) => a[0] - b[0]);
	let best = null, at = clip.top;
	for (const [t, b] of [...cuts, [clip.bottom, clip.bottom]]) {
		if (t > at && (!best || t - at > best[1] - best[0]))
			best = [at, Math.min(t, clip.bottom)];
		at = Math.max(at, b);
	}
	return best && best[1] - best[0] >= Math.min(box.height, 24) ? best : null;
}

const inside = (box, c) => box.left >= c.left - 1 && box.top >= c.top - 1 && box.right <= c.right + 1 && box.bottom <= c.bottom + 1;

// The room added under the page when it ends too soon to scroll an item
// clear of the chat (gone with the marks).
let spacer = null;
const dropSpacer = () => {
	if (spacer)
		spacer.remove();
	spacer = null;
};

// Into view: the anchor centred in its scroller, then the item (rect())
// moved into the free stretch when it is out of view or something covers
// it: by its scroller, then the window, then the window with room added
// under the page.
async function bring(at, rect, signal) {
	// (at() is the anchor now: a panel drawn again while it scrolls has new elements.)
	let el = at();
	for (let k = 0; k < 3; k++) {
		el.scrollIntoView({ block: "center", inline: "nearest", behavior: motion() });
		await settle(el, signal);
		if (at() === el)
			break;
		el = at();
	}
	let box = rect();
	const sc = scroller(el), view = { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
	const off = (by) => {
		if (!box || (inside(box, clipOf(el)) && !coveredBy(box, el).length))
			return 0;
		let area = view;
		if (by === sc) {
			const r = sc.getBoundingClientRect(), c = clipOf(sc);
			area = { left: r.left, top: Math.max(r.top, c.top), right: r.right, bottom: Math.min(r.bottom, c.bottom) };
		}
		const band = freeBand(box, el, area);
		// (Taller than the stretch: its start at the stretch's top.)
		if (!band)
			return 0;
		return Math.round(box.height > band[1] - band[0] ? box.top - band[0] - 4 : box.top + box.height / 2 - (band[0] + band[1]) / 2);
	};
	for (const by of [sc, "page", "room"]) {
		el = at();
		const d = by ? off(by) : 0;
		if (Math.abs(d) < 2 || !by)
			continue;
		if (by === "room") {
			if (d < 0)
				break;
			// The window scrolls to the page's content height less its own; a short page none at all.
			const left = Math.ceil(scrollY + d + innerHeight - (document.body.getBoundingClientRect().bottom + scrollY) + 16);
			if (left > 0) {
				spacer = spacer || Object.assign(document.createElement("div"), { className: "mkbspacer" });
				spacer.style.height = (parseFloat(spacer.style.height) || 0) + left + "px";
				document.body.append(spacer);
			}
		}
		if (typeof by === "string")
			scrollBy({ top: d, behavior: motion() });
		else
			by.scrollBy({ top: d, behavior: motion() });
		await settle(el, signal);
		box = rect();
	}
	return box;
}

function makeView(page, core, parts) {
	const { snap } = core;
	const marks = []; // { find, label, root, obs, els, place }

	function placeAll() {
		for (const m of marks) {
			if (m.place)
				m.place();
			const el = m.box || m.els[0];
			if (!m.label || !el)
				continue;
			// Right of the items when it fits before the Source panel or the window's edge (the lines around stay
			// readable), beside the first one; else above it, else below.
			const all = union(m.box ? [m.box] : m.els) || el.getBoundingClientRect(), f = el.getBoundingClientRect(), sp = $("src_panel");
			const edge = sp && shownEl(sp) && !sp.contains(el) && sp.getBoundingClientRect().left >= all.right ? sp.getBoundingClientRect().left : innerWidth;
			const w = m.label.offsetWidth, h = m.label.offsetHeight, right = all.right + 8 + w <= edge - 4, r = right ? { ...f.toJSON(), right: all.right } : f;
			m.label.style.left = (right ? r.right + 8 : Math.max(4, Math.min(r.left, innerWidth - w - 4))) + "px";
			m.label.style.top = (right ? r.top + (r.height - h) / 2 : Math.max(4, r.top - h - 4 >= 4 ? r.top - h - 4 : r.bottom + 4)) + "px";
			m.label.hidden = r.bottom < 0 || r.top > innerHeight;
		}
	}
	let ticking = false;
	const onMove = () => {
		if (!ticking) {
			ticking = true;
			requestAnimationFrame(() => {
				ticking = false;
				placeAll();
			});
		}
	};

	function clear() {
		for (const m of marks.splice(0)) {
			if (m.obs)
				m.obs.disconnect();
			for (const e of m.els)
				e.classList.remove("mkbmark");
			if (m.label)
				m.label.remove();
			if (m.box)
				m.box.remove();
		}
		dropSpacer();
		removeEventListener("scroll", onMove, true);
		removeEventListener("resize", onMove);
	}

	// Marks what find() gives, again whenever its root is drawn anew (the
	// Source panel is written again every second while the machine steps).
	function mark(find, text, root, box) {
		const m = { find, els: [], label: null, root, box };
		const apply = () => {
			m.els = find();
			for (const e of m.els)
				if (!e.classList.contains("mkbmark"))
					e.classList.add("mkbmark");
			onMove();
		};
		if (text) {
			m.label = Object.assign(document.createElement("div"), { className: "mkbmarklabel", textContent: String(text).slice(0, 80) });
			m.label.setAttribute("role", "note");
			document.body.append(m.label);
		}
		if (box) {
			m.place = box.place;
			document.body.append(box.el);
			m.box = box.el;
		}
		apply();
		if (root) {
			m.obs = new MutationObserver(() => {
				if (m.els.some((e) => !e.isConnected || !e.classList.contains("mkbmark")))
					apply();
			});
			m.obs.observe(root, { childList: true, subtree: true });
		}
		if (marks.length === 0) {
			addEventListener("scroll", onMove, true);
			addEventListener("resize", onMove);
		}
		marks.push(m);
		return m;
	}

	// The common part: clear (unless keep), wait for the items, bring them
	// into view, mark them, say what the user sees. find: the elements
	// marked; box: a frame drawn over a canvas instead ({ el, place,
	// anchor }: the canvas scrolled to).
	async function present({ find, root, what, label, keep, text, box: custom }, signal) {
		await style(page);
		if (!keep)
			clear();
		let els = [];
		await until(() => (els = find()).length > 0, 10000, signal, 100);
		if (!els.length)
			throw new ApiError(what + " is not on the page (the tab now: " + snap().tab + ")");
		const m = mark(custom ? () => [] : find, label === undefined ? what : label, root, custom);
		const now = () => (m.els.length ? m.els : find());
		const anchor = () => (custom ? els[0] : now()[0] || els[0]), rect = () => {
			if (custom)
				custom.place();
			return union(custom ? [custom.el] : now());
		};
		let box = await bring(anchor, rect, signal);
		placeAll();
		box = rect() || box;
		const inView = !!box && inside(box, clipOf(anchor())), cov = box ? coveredBy(box, anchor()) : [];
		return { tab: snap().tab, shown: what, box: box ? boxOf(box) : null, visible: inView && !cov.length, fully_in_view: inView,
			covered_by: cov.length ? cov.join(", ") : undefined, label: m.label ? m.label.textContent : undefined,
			text: (text ? text(now()) : now().map((e) => e.innerText.trim()).join("\n")).slice(0, 1500) };
	}

	function layout({ tab } = {}) {
		if (tab && !TAB_IDS.includes(tab))
			throw new ApiError("no tab " + tab + "; the tabs: " + TAB_IDS.join(", "), near(tab, TAB_IDS, 2));
		const now = snap().tab, region = (r) => {
			const e = $(r.id), s = shownEl(e), b = s ? e.getBoundingClientRect() : null;
			return { id: r.id, does: r.does, holds: r.holds, show_with: r.show, visible: s && b.bottom > 0 && b.top < innerHeight };
		};
		return { tab_now: now, tabs: LAYOUT.filter((t) => !tab || t.tab === tab).map((t) => ({ tab: t.tab, does: t.does, shown: t.tab === now,
			regions: t.tab === now || tab ? t.regions.map(region) : t.regions.map((r) => r.id + (r.show ? " (" + r.show + ")" : "")).join(", ") })),
		over_every_tab: OVER.map(region), note: "Show an item with its show verb (show_with): it switches the tab, scrolls the item " +
			"clear of this chat and marks only it. Each tab's panel is #panel_<tab>." };
	}

	const tabTo = async (t, signal) => {
		if (snap().tab !== t) {
			page.api.show.showTab(t);
			await until(() => shownEl($("panel_" + t)), 3000, signal, 50);
		}
	};

	async function showSource({ path, line, end_line: endLine, label, keep } = {}, { signal } = {}) {
		const p = String(path || "").trim(), a = line | 0;
		if (!p || a < 1)
			throw new ApiError("show_source needs a path and a line");
		const have = page.srcInfo().have, all = [...(have || []), ...page.srcOverlay.paths()];
		if (have && !all.includes(p))
			throw new ApiError("no source file " + p, near(p, all, 5));
		const b = Math.min(a + 39, Math.max(a, endLine | 0 || a));
		page.openSourceLine(p, a);
		const body = () => $("src_body");
		if (!await until(() => { const e = body(); return !!e && e.dataset.file === p && e.dataset.state === "ok"; }, 30000, signal, 100)) {
			const e = body();
			throw new ApiError("the Source panel did not show " + p + ": " + (e ? e.textContent.slice(0, 200) : "no panel"));
		}
		const rows = () => [...body().querySelectorAll("[data-line]")].filter((r) => Number(r.dataset.line) >= a && Number(r.dataset.line) <= b);
		if (!rows().length)
			throw new ApiError(p + " has no line " + a + " in the Source panel (" + body().querySelectorAll("[data-line]").length + " lines shown)");
		const out = await present({ find: rows, root: body(), what: p + ":" + a + (b > a ? "-" + b : ""), label, keep,
			text: (els) => els.map((r) => r.dataset.line + "  " + ((r.querySelector(".srctext") || r).textContent)).join("\n") }, signal);
		const ed = $("src_edited");
		if (ed)
			out.edited = ed.dataset.built === "1" ? "the running kernel was rebuilt from your edit of this file" :
				"you edited this file, the running kernel was not built from it: the panel shows the running text";
		return { ...out, panel: "the Source panel" };
	}

	async function showMemory({ address, length = 16, as = "listing", label, keep } = {}, { signal } = {}) {
		if (!snap().emulator)
			throw new ApiError("no machine runs: boot one");
		const v = core.physOf(address), pa = v.pa, n = Math.max(1, Math.min(4096, length | 0 || 16)), pg = pa >>> 12;
		const where = (v.virtual !== undefined ? "virtual 0x" + v.virtual.toString(16) + " = " : "") + "physical 0x" + pa.toString(16);
		let out;
		if (as === "map") {
			await tabTo("memory", signal);
			const cv = $("pages"), el = Object.assign(document.createElement("div"), { className: "mkbbox" });
			const place = () => {
				const r = cv.getBoundingClientRect(), cols = Number(cv.dataset.cols) || 32, cell = Number(cv.dataset.cell) || 14;
				Object.assign(el.style, { left: r.left + (pg % cols) * cell + "px", top: r.top + Math.floor(pg / cols) * cell + "px",
					width: cell + "px", height: cell + "px" });
			};
			place();
			out = await present({ find: () => [cv], what: "page 0x" + (pg * 4096).toString(16) + " (" + where + ")", label, keep,
				box: { el, place }, text: () => "the square of page 0x" + (pg * 4096).toString(16) + " in the grid" }, signal);
		} else {
			page.api.show.selectPage(pg);
			const box = () => $("listing");
			await until(() => !!box() && Number(box().dataset.page) === pg && box().querySelector("[data-addr]"), 10000, signal, 100);
			const lines = () => {
				const all = [...box().querySelectorAll(".ins[data-addr], [data-row][data-addr]")].sort((x, y) => x.dataset.addr - y.dataset.addr);
				return all.filter((e, i) => {
					const s = Number(e.dataset.addr), end = e.dataset.end ? Number(e.dataset.end) : all[i + 1] ? Number(all[i + 1].dataset.addr) : s + 16;
					return s < pa + n && end > pa;
				}).slice(0, 64);
			};
			out = await present({ find: lines, root: box(), what: n + " bytes at " + where, label, keep }, signal);
		}
		return { ...out, physical: "0x" + pa.toString(16), virtual: v.virtual !== undefined ? "0x" + v.virtual.toString(16) : undefined };
	}

	async function showCall({ name, nth = 1, view = "timeline", label, keep } = {}, { signal } = {}) {
		const q = String(name || "").trim(), r = parts.selectCall({ name: q, view, nth });
		if (view === "tree") {
			const rows = () => [...document.querySelectorAll("#graph_tree .trow[data-name]")].filter((e) => e.dataset.name === q).slice(0, 8);
			return { ...await present({ find: rows, root: $("graph_tree"), what: "the call tree's rows of " + q, label, keep }, signal), calls: r.calls };
		}
		const G = page.G, cv = $("graph_canvas"), el = Object.assign(document.createElement("div"), { className: "mkbbox" });
		const place = () => {
			const c = cv.getBoundingClientRect(), hit = (G.rects || []).find((x) => x[0] === G.selected);
			el.hidden = !hit;
			if (hit)
				Object.assign(el.style, { left: c.left + Math.max(0, hit[1]) + "px", top: c.top + hit[2] + "px",
					width: Math.max(4, Math.min(hit[3], c.width - Math.max(0, hit[1]))) + "px", height: hit[4] + "px" });
		};
		await until(() => (G.rects || []).some((x) => x[0] === G.selected), 3000, signal, 50);
		place();
		const out = await present({ find: () => [cv], what: "call " + r.call + " of " + q, label, keep, box: { el, place },
			text: () => ($("graph_info").innerText || "").trim() }, signal);
		return { ...out, call: r.call, step: r.step, instructions: r.instructions };
	}

	async function showRegister({ name, label, keep } = {}, { signal } = {}) {
		const q = String(name || "").trim().toUpperCase();
		if (!snap().stepper)
			throw new ApiError("no debugger, so no registers: boot a kernel");
		await tabTo("debugger", signal);
		const find = () => [...document.querySelectorAll("#regs [data-reg], #cpu_state [data-reg]")].filter((e) => e.dataset.reg.toUpperCase() === q);
		if (!find().length) {
			for (const d of document.querySelectorAll("#cpu_state details"))
				if (!d.open)
					d.open = true;
			await until(() => find().length > 0, 1500, signal, 50);
		}
		if (!find().length) {
			const names = [...document.querySelectorAll("#regs [data-reg], #cpu_state [data-reg]")].map((e) => e.dataset.reg);
			throw new ApiError("no register " + q + " in the Debugger tab", near(q, names, 6));
		}
		return present({ find: () => find().slice(0, 1), root: $("panel_debugger"), what: "register " + q, label, keep }, signal);
	}

	async function showRow({ table, key, label, keep } = {}, { signal } = {}) {
		const k = String(key || "").trim();
		if (!TABLES.includes(table))
			throw new ApiError("no table " + table + "; the tables: " + TABLES.join(", "), near(table, TABLES, 2));
		const spec = {
			until: ["machine", "#counters tr[data-milestone]", (e) => e.dataset.milestone],
			snapshots: ["snapshots", "#snapshots tbody tr[data-id]", (e) => e.dataset.id + "\n" + ((e.querySelector(".snapname") || {}).textContent || "")],
			edits: ["source", "#ed_list li[data-path]", (e) => e.dataset.path],
		}[table];
		await tabTo(spec[0], signal);
		const all = () => [...document.querySelectorAll(spec[1])];
		const find = () => {
			const rows = all(), hit = rows.filter((e) => spec[2](e).toLowerCase().split("\n").includes(k.toLowerCase()));
			return hit.length ? hit.slice(0, 1) : /^\d+$/.test(k) && table === "snapshots" && rows[Number(k) - 1] ? [rows[Number(k) - 1]] : [];
		};
		await until(() => find().length > 0, 3000, signal, 100);
		if (!find().length)
			throw new ApiError("no row " + JSON.stringify(k) + " in " + table, near(k, all().flatMap((e) => spec[2](e).split("\n")).filter(Boolean), 6));
		return present({ find, root: document.querySelector(spec[1].split(" ")[0]), what: table + " row " + k, label, keep }, signal);
	}

	async function showEvent({ n, label, keep } = {}, { signal } = {}) {
		const i = n | 0;
		await tabTo("events", signal);
		const rows = () => [...document.querySelectorAll("#mev_rows tr.mev-row")];
		await until(() => rows().length >= i, 3000, signal, 100);
		if (i < 1 || i > rows().length)
			throw new ApiError("no event " + n + ": the Events tab lists " + rows().length);
		return present({ find: () => [rows()[i - 1]].filter(Boolean), root: $("mev_rows"), what: "event " + i, label, keep,
			text: (els) => els.map((e) => e.innerText.replace(/\s+/g, " ").trim()).join("\n") }, signal);
	}

	return { layout, showSource, showMemory, showCall, showRegister, showRow, showEvent };
}

export { VIEW_API, makeView };
