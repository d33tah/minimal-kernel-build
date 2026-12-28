// The AI chat's tools (C2): what the model may do in the page, offered to it
// through OpenAI's tool calling (README.md, "AI chat"). The operator: the
// chat has full access to the page: it reads it, clicks, selects and types,
// runs JavaScript, and presents its answers in the page. chat.js shows
// every call and its result in the conversation.
//
// This module: the list the model gets (TOOLS: name, what it does, its
// parameters as a JSON schema that Gemini's and Anthropic's OpenAI-compatible
// APIs take too: only type, description, properties, required, enum and
// items, every object with a property), the page's DOM tools, run_js and
// highlight. The machine, symbols and source tools are chatpage.js's; the
// answer blocks that present draws are chatview.js's.

import { PAGE_TOOLS, runPageTool, ToolError } from "./chatpage.js";
import { STORE_KEY } from "./chatpresets.js";

const str = (description) => ({ type: "string", description });
const int = (description) => ({ type: "integer", description });
const bool = (description) => ({ type: "boolean", description });
const SEL = str("A CSS selector (document.querySelectorAll). Elements have ids: #tab_debugger, #panel_machine, #chat_text...");

const DOM_TOOLS = [
	{ name: "read_page", description: "Read the page: the visible text, the HTML, or an outline (one line per element that has an id, " +
		"a role, a heading or that can be clicked or typed into, with its selector) of the elements a selector matches. Start with " +
		"what=\"outline\" to find your way. The chat's own panel is left out unless the selector points into it.",
	parameters: { type: "object", properties: { selector: str("CSS selector, default \"body\""),
		what: { type: "string", enum: ["text", "html", "outline"], description: "default \"text\"" },
		max_chars: int("Longest result, default 8000") } } },
	{ name: "click", description: "Click an element as a user would (pointer and mouse events, then click).",
		parameters: { type: "object", properties: { selector: SEL, index: int("Which of the matched elements, default 0") },
			required: ["selector"] } },
	{ name: "type_text", description: "Type text into an input, textarea or contenteditable element (the page sees input and " +
		"change events, as from the keyboard). enter=true then presses Enter.",
	parameters: { type: "object", properties: { selector: SEL, text: str("The text"), append: bool("Add to what is there, " +
		"default false: replace it"), enter: bool("Press Enter after it") }, required: ["selector", "text"] } },
	{ name: "select", description: "Select something: an option of a <select> (by value or label), a checkbox or radio button " +
		"(checked true/false), or text in any other element (the whole element, or the first occurrence of text in it), as the " +
		"user's selection.",
	parameters: { type: "object", properties: { selector: SEL, value: str("For a <select>: the option's value or label"),
		checked: bool("For a checkbox or radio button, default true"), text: str("For other elements: the text to select") },
	required: ["selector"] } },
	{ name: "run_js", description: "Run JavaScript in the page, as the body of an async function: use return to give a value " +
		"(JSON-like values, elements and errors are described). Its argument api is the page API, the same as the other tools " +
		"(api.help() lists it; await api.grepSource({ pattern: \"x\" })...); window.MKB has the page's modules' exports, live, for " +
		"what the API lacks. console.log output comes back too.",
	parameters: { type: "object", properties: { code: str("The function body") }, required: ["code"] } },
	{ name: "highlight", description: "Mark elements of the page for the user (a coloured frame, scrolled into view) with an " +
		"optional note beside the first one. A new highlight replaces the old one; no selector clears it. For a source line, memory, " +
		"a call, a register or a table row use show_source, show_memory, show_call, show_register, show_row or show_event: they " +
		"mark only that item, keep it clear of this chat and say whether the user sees it.",
	parameters: { type: "object", properties: { selector: str("CSS selector of the elements to mark"), note: str("A short note") } } },
	{ name: "present", description: "Present an answer in the chat as a block of its own: Markdown, or an HTML page (shown in a " +
		"sandboxed frame: its scripts run there, without access to this page; good for tables, charts and drawings).",
	parameters: { type: "object", properties: { title: str("A title over the block"), markdown: str("Markdown text"),
		html: str("A whole HTML document or fragment") } } },
];

const TOOLS = [...DOM_TOOLS, ...PAGE_TOOLS];

// The tools as OpenAI's request takes them.
const toolSpecs = () => TOOLS.map((t) => ({ type: "function", function: { name: t.name, description: t.description,
	parameters: t.parameters } }));

function elements(selector, inChat = false) {
	let list;
	try {
		list = [...document.querySelectorAll(selector || "body")];
	} catch (e) {
		throw new ToolError("not a CSS selector the browser takes: " + selector);
	}
	return inChat ? list : list.filter((el) => !el.closest("#chat_root") || String(selector).includes("chat"));
}

function one(selector, index = 0) {
	const list = elements(selector, true);
	if (!list.length)
		throw new ToolError("no element matches " + selector);
	const el = list[Math.max(0, Math.min(list.length - 1, index | 0))];
	return [el, list.length];
}

// "button#tab_debugger.tab[role=tab] "Debugger"": what the model can find
// the element by, and its text.
function describe(el) {
	const cls = [...el.classList].slice(0, 3).map((c) => "." + c).join("");
	const role = el.getAttribute("role") ? "[role=" + el.getAttribute("role") + "]" : "";
	const text = (el.innerText || el.value || el.getAttribute("aria-label") || el.title || "").trim().replace(/\s+/g, " ");
	return el.tagName.toLowerCase() + (el.id ? "#" + el.id : "") + cls + role + (text ? ' "' + text.slice(0, 60) + '"' : "");
}

const shown = (el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden";
const ACTIVE = "a[href], button, input, select, textarea, summary, [role=button], [role=tab], [role=link], [role=checkbox], " +
	"[contenteditable=true], [tabindex]";

// One line per element worth naming, indented by depth.
function outline(root, lines, limit) {
	const walk = (el, depth) => {
		if (lines.length >= limit || el.id === "chat_root" && root.id !== "chat_root" || /^(SCRIPT|STYLE|TEMPLATE|SVG)$/i.test(el.tagName))
			return;
		if (el !== root && !shown(el))
			return;
		const named = el.id || el.matches(ACTIVE) || /^H[1-6]$/.test(el.tagName) || el.getAttribute("role");
		if (named)
			lines.push("  ".repeat(depth) + describe(el) + (el.disabled ? " (disabled)" : ""));
		for (const k of el.children)
			walk(k, depth + (named ? 1 : 0));
	};
	walk(root, 0);
}

const cut = (s, max) => (s.length > max ? s.slice(0, max) + "\n... (cut: " + s.length + " characters in all)" : s);

function readPage({ selector = "body", what = "text", max_chars: max = 8000 }) {
	const list = elements(selector).slice(0, 20);
	if (!list.length)
		throw new ToolError("no element matches " + selector);
	const parts = list.map((el) => {
		if (what === "html")
			return el.outerHTML;
		if (what === "outline") {
			const lines = [];
			outline(el, lines, 400);
			return lines.join("\n");
		}
		if (el === document.body)
			return [...el.children].filter((k) => k.id !== "chat_root" && shown(k)).map((k) => k.innerText.trim()).filter(Boolean).join("\n");
		return el.innerText;
	});
	return cut((list.length > 1 ? list.length + " elements:\n" : "") + parts.join("\n----\n"), Math.max(200, max));
}

function pointer(el) {
	const r = el.getBoundingClientRect(), at = { bubbles: true, cancelable: true, composed: true, clientX: r.left + r.width / 2,
		clientY: r.top + r.height / 2, button: 0 };
	el.dispatchEvent(new PointerEvent("pointerdown", { ...at, pointerType: "mouse", isPrimary: true }));
	el.dispatchEvent(new MouseEvent("mousedown", at));
	if (typeof el.focus === "function")
		el.focus({ preventScroll: true });
	el.dispatchEvent(new PointerEvent("pointerup", { ...at, pointerType: "mouse", isPrimary: true }));
	el.dispatchEvent(new MouseEvent("mouseup", at));
	el.click();
}

function click({ selector, index = 0 }) {
	const [el, n] = one(selector, index);
	if (el.disabled)
		throw new ToolError("the element is disabled: " + describe(el));
	el.scrollIntoView({ block: "nearest" });
	pointer(el);
	return "clicked " + describe(el) + (n > 1 ? " (" + (index + 1) + " of " + n + " matches)" : "");
}

// A value set through the element's prototype setter: React keeps the
// value it last saw on the element itself and would not see the change.
function setValue(el, v) {
	const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : el instanceof HTMLSelectElement ?
		HTMLSelectElement.prototype : HTMLInputElement.prototype;
	Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v);
}

function key(el, name) {
	const at = { key: name, code: name, keyCode: name === "Enter" ? 13 : 0, bubbles: true, cancelable: true };
	const go = el.dispatchEvent(new KeyboardEvent("keydown", at));
	el.dispatchEvent(new KeyboardEvent("keyup", at));
	return go;
}

function typeText({ selector, text, append = false, enter = false }) {
	const [el] = one(selector);
	const t = String(text);
	if (el.isContentEditable) {
		el.focus();
		el.textContent = append ? el.textContent + t : t;
	} else if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
		if (el.disabled || el.readOnly)
			throw new ToolError("the element does not take text: " + describe(el));
		el.focus();
		setValue(el, append ? el.value + t : t);
	} else
		throw new ToolError("not an input, textarea or contenteditable element: " + describe(el));
	el.dispatchEvent(new InputEvent("input", { bubbles: true, data: t, inputType: "insertText" }));
	el.dispatchEvent(new Event("change", { bubbles: true }));
	// Enter in a form's one-line field sends the form, unless the page took the key.
	if (enter && key(el, "Enter") && el instanceof HTMLInputElement && el.form)
		el.form.requestSubmit();
	return "typed into " + describe(el) + ": now " + JSON.stringify(el.isContentEditable ? el.textContent : el.value);
}

// The range of the first occurrence of text in el's text (across text nodes).
function rangeOf(el, text) {
	const nodes = [], walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
	let all = "";
	while (walker.nextNode()) {
		nodes.push([walker.currentNode, all.length]);
		all += walker.currentNode.data;
	}
	const at = all.indexOf(text);
	if (at < 0)
		throw new ToolError("the element's text has no " + JSON.stringify(text) + ": " + describe(el));
	const place = (pos) => {
		const [node, start] = nodes.filter(([, s]) => s <= pos).pop();
		return [node, pos - start];
	};
	const r = document.createRange();
	r.setStart(...place(at));
	r.setEnd(...place(at + text.length));
	return r;
}

function select({ selector, value, checked = true, text }) {
	const [el] = one(selector);
	if (el instanceof HTMLSelectElement) {
		const want = String(value === undefined ? "" : value).toLowerCase();
		const o = [...el.options].find((x) => x.value.toLowerCase() === want) || [...el.options].find((x) => x.label.toLowerCase() === want);
		if (!o)
			throw new ToolError("no option " + JSON.stringify(value) + " in " + describe(el) + "; the options: " +
				[...el.options].map((x) => x.value + (x.label !== x.value ? " (" + x.label + ")" : "")).join(", "));
		el.focus();
		setValue(el, o.value);
		el.dispatchEvent(new Event("input", { bubbles: true }));
		el.dispatchEvent(new Event("change", { bubbles: true }));
		return "selected " + JSON.stringify(o.value) + " (" + o.label + ") in " + describe(el);
	}
	if (el instanceof HTMLInputElement && (el.type === "checkbox" || el.type === "radio")) {
		if (el.checked !== !!checked)
			pointer(el);
		return (el.checked ? "checked " : "unchecked ") + describe(el);
	}
	const r = text ? rangeOf(el, String(text)) : document.createRange();
	if (!text)
		r.selectNodeContents(el);
	const sel = getSelection();
	sel.removeAllRanges();
	sel.addRange(r);
	el.scrollIntoView({ block: "nearest" });
	return "selected the text " + JSON.stringify(sel.toString().slice(0, 200)) + " in " + describe(el);
}

// A value as text the model can read: JSON where it can be, elements
// described, cycles, functions, Maps, Sets, typed arrays and bigints named.
function valueText(v) {
	if (v === undefined)
		return "undefined";
	if (v instanceof Element)
		return describe(v) + "\n" + v.outerHTML.slice(0, 2000);
	if (v instanceof Error)
		return v.name + ": " + v.message;
	const seen = new WeakSet();
	try {
		return JSON.stringify(v, (k, x) => {
			if (typeof x === "bigint")
				return x.toString() + "n";
			if (typeof x === "function")
				return "[function " + (x.name || "anonymous") + "]";
			if (x instanceof Element)
				return "[element " + describe(x) + "]";
			if (x instanceof Map)
				return { Map: [...x.entries()].slice(0, 100) };
			if (x instanceof Set)
				return { Set: [...x].slice(0, 100) };
			if (ArrayBuffer.isView(x))
				return { [x.constructor.name]: Array.from(x.slice(0, 64)), length: x.length };
			if (x && typeof x === "object") {
				if (seen.has(x))
					return "[seen above]";
				seen.add(x);
			}
			return x;
		}, 1);
	} catch (e) {
		return String(v);
	}
}

const AsyncFunction = (async () => {}).constructor;

// The storage run_js's code sees as localStorage and sessionStorage: the
// page's, without the chat's own entry (its API keys). Code that goes
// around it (window.localStorage) still gets no key back to the model:
// runTool hides the keys in every result.
function keyless(st) {
	const mine = (k) => String(k) === STORE_KEY;
	const keys = () => Object.keys(st).filter((k) => !mine(k));
	return {
		getItem: (k) => (mine(k) ? null : st.getItem(k)),
		setItem: (k, v) => {
			if (mine(k))
				throw new ToolError("the chat's settings are not for page code");
			st.setItem(k, v);
		},
		removeItem: (k) => (mine(k) ? undefined : st.removeItem(k)),
		key: (i) => keys()[i] ?? null,
		get length() {
			return keys().length;
		},
		clear: () => keys().forEach((k) => st.removeItem(k)),
	};
}

// What one tool result may be at most (characters); more is cut, with a
// note (one run_js result was 80 KB).
const RESULT_MAX = 8000;
const HIDDEN = "[an API key, hidden from the model]";

// Text with every key in keys (8 characters or more) replaced, also as
// JSON, URI, base64 or reversed text.
function hideKeys(text, keys) {
	let out = text;
	for (const k of (keys || []).filter((x) => x && x.length >= 8)) {
		const b64 = btoa(String.fromCharCode(...new TextEncoder().encode(k)));
		for (const f of [k, JSON.stringify(k).slice(1, -1), encodeURIComponent(k), [...k].reverse().join(""), b64, b64.replace(/=+$/, "")])
			out = out.split(f).join(HIDDEN);
	}
	return out;
}

// A result as it goes to the model: keys hidden, then cut at RESULT_MAX.
function guard(text, host) {
	const t = hideKeys(text, host && host.secrets ? host.secrets() : []);
	return t.length > RESULT_MAX ? t.slice(0, RESULT_MAX) + "\n... (cut: " + t.length + " characters in all; ask for less, e.g. a part or a " +
		"line range)" : t;
}

async function runJs({ code }, host) {
	const logs = [], kept = {};
	for (const k of ["log", "info", "warn", "error"]) {
		kept[k] = console[k];
		console[k] = (...a) => {
			logs.push(k + ": " + a.map((x) => (typeof x === "string" ? x : valueText(x))).join(" "));
			kept[k].apply(console, a);
		};
	}
	let out;
	try {
		out = "returned " + valueText(await new AsyncFunction("api", "localStorage", "sessionStorage", String(code))(host && host.api,
			keyless(globalThis.localStorage), keyless(globalThis.sessionStorage)));
	} catch (e) {
		out = "threw " + (e && e.name ? e.name + ": " + e.message + (e.stack ? "\n" + String(e.stack).split("\n").slice(1, 4).join("\n") :
			"") : valueText(e));
	} finally {
		Object.assign(console, kept);
	}
	return (logs.length ? "console:\n" + logs.join("\n") + "\n" : "") + out;
}

// The note beside the first marked element: fixed in the window, below the
// element (above it when there is no room), inside the window, moved with
// the element as the page scrolls.
let noteAt = null;

function placeNote(n, el) {
	const r = el.getBoundingClientRect(), w = n.offsetWidth, nh = n.offsetHeight;
	n.style.left = Math.max(4, Math.min(r.left, innerWidth - w - 4)) + "px";
	n.style.top = Math.max(4, r.bottom + 6 + nh <= innerHeight ? r.bottom + 6 : r.top - nh - 6) + "px";
}

function unmark() {
	for (const el of document.querySelectorAll("[data-chat-mark]"))
		el.removeAttribute("data-chat-mark");
	for (const el of document.querySelectorAll(".chatmarknote"))
		el.remove();
	if (noteAt) {
		removeEventListener("scroll", noteAt, true);
		removeEventListener("resize", noteAt);
		noteAt = null;
	}
}

function highlight({ selector, note }) {
	unmark();
	if (!selector)
		return "the marks are cleared";
	const list = elements(selector).slice(0, 50);
	if (!list.length)
		throw new ToolError("no element matches " + selector);
	for (const el of list)
		el.setAttribute("data-chat-mark", "");
	list[0].scrollIntoView({ block: "center" });
	if (note) {
		const n = document.createElement("div");
		n.className = "chatmarknote";
		n.setAttribute("role", "note");
		n.textContent = String(note);
		document.body.append(n);
		noteAt = () => placeNote(n, list[0]);
		noteAt();
		addEventListener("scroll", noteAt, true);
		addEventListener("resize", noteAt);
	}
	return "marked " + list.length + ": " + list.slice(0, 10).map(describe).join("; ");
}

const RUN = { read_page: readPage, click, type_text: typeText, select, run_js: runJs, highlight };

// Run one call: { ok, text } (text goes back to the model, never empty: the
// Anthropic API refuses an empty tool result), and present's block. Stops
// waiting at signal's abort (the call itself may still finish).
async function runTool(call, host, signal) {
	let args;
	try {
		args = call.args.trim() ? JSON.parse(call.args) : {};
		if (!args || typeof args !== "object" || Array.isArray(args))
			throw new Error("not an object");
	} catch (e) {
		return { ok: false, text: "error: the arguments are not a JSON object (" + e.message + "): " + call.args.slice(0, 200) };
	}
	if (call.name === "present") {
		if (!args.markdown && !args.html)
			return { ok: false, text: "error: present needs markdown or html" };
		return { ok: true, text: "shown in the chat", block: { title: String(args.title || ""), markdown: args.markdown ?
			String(args.markdown) : "", html: args.html ? String(args.html) : "" } };
	}
	const fn = RUN[call.name];
	if (!fn && !PAGE_TOOLS.some((t) => t.name === call.name))
		return { ok: false, text: "error: no tool " + call.name + "; the tools: " + TOOLS.map((t) => t.name).join(", ") };
	const stop = new Promise((resolve, reject) => {
		if (signal.aborted)
			reject(new DOMException("stopped", "AbortError"));
		signal.addEventListener("abort", () => reject(new DOMException("stopped", "AbortError")), { once: true });
	});
	stop.catch(() => {}); // a Stop after the call ended rejects it with no one waiting
	try {
		const text = await Promise.race([fn ? fn(args, host) : runPageTool(call.name, args, host, signal), stop]);
		return { ok: true, text: guard(String(text) || "(nothing)", host) };
	} catch (e) {
		if (e && e.name === "AbortError")
			throw e;
		return { ok: false, text: guard("error: " + (e instanceof ToolError ? e.message : (e && e.name) + ": " + (e && e.message)), host) };
	}
}

export { TOOLS, toolSpecs, runTool, unmark, hideKeys, guard, RESULT_MAX };
