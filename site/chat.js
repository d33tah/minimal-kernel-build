// The AI chat (C1): the chat button (chatbutton.js, in the page's bundle)
// imports this module on its first click and calls openChat. Loaded then,
// not at boot: none of the chat's code or style is fetched or run before
// (README.md, "AI chat").
//
// The chat's state is a store (store.js's Store, handed over by
// chatbutton.js with React, so the page's own copy) that the panel's
// components read (chatview.js): whether it is open, which view, the
// settings (kept in localStorage, chatpresets.js), the conversation,
// whether an answer is streaming, the model list and the Settings note.

import { loadSettings, saveSettings, serviceOf, withService, missing } from "./chatpresets.js";
import { listModels, streamChat } from "./chatapi.js";
import { chatView } from "./chatview.js";

const SYSTEM = "You are the assistant of the web page \"Kernel in the browser\". The page boots a Linux kernel (a minified " +
	"Linux, Debian's 6.1 kernel) or a tiny hello kernel in v86, an x86 emulator compiled to WebAssembly, and lets the user " +
	"step through it with a debugger, look at its memory map, call graph and C source, and edit and rebuild the kernel. " +
	"Answer in the language of the user's question. Markdown is rendered.";
// How many earlier messages go with each question.
const HISTORY = 40;

let chat = null;

function makeChat(host) {
	const { React, createRoot, flushSync, Store, root, button, storage = localStorage, fetchImpl } = host;
	const store = new Store({ open: false, view: "log", settings: loadSettings(storage), log: [], busy: false,
		models: { preset: "", ids: [], loading: false }, note: "" });
	let nextId = 1, abort = null, modelsAbort = null;
	const set = (k, v) => flushSync(() => store.set(k, v));
	const svc = () => serviceOf(store.get("settings"));
	const push = (m) => {
		const msg = { id: nextId++, ...m };
		set("log", [...store.get("log"), msg]);
		return msg.id;
	};
	const change = (id, fields) => set("log", store.get("log").map((m) => (m.id === id ? { ...m, ...fields } : m)));
	// New settings, kept in localStorage; the note says what happened (or
	// that this browser does not let the page keep them).
	const keep = (settings, note) => {
		set("settings", settings);
		set("note", saveSettings(storage, settings) ? note() :
			"This browser does not let the page keep the settings (or forget a key it kept): they last until the page is closed.");
	};
	const focus = () => {
		const el = document.getElementById(store.get("view") === "settings" ? (missingField() || "chat_preset") : "chat_text");
		if (el)
			el.focus();
	};
	const missingField = () => {
		const s = svc();
		return !s.url || !/^https?:\/\//i.test(s.url) ? "chat_url" : !s.key && s.preset.id !== "custom" ? "chat_key" : !s.model ? "chat_model" : "";
	};

	const c = {
		store,
		draft: "",
		open() {
			set("open", true);
			button.setAttribute("aria-expanded", "true");
			if (missing(svc()))
				set("view", "settings");
			focus();
		},
		close(refocus = false) {
			set("open", false);
			button.setAttribute("aria-expanded", "false");
			if (refocus)
				button.focus();
		},
		toggle() {
			if (store.get("open"))
				c.close();
			else
				c.open();
		},
		showView(v) {
			set("view", v);
			if (v === "settings")
				set("note", missing(svc()));
			focus();
		},
		setPreset(id) {
			if (modelsAbort)
				modelsAbort.abort();
			keep({ ...store.get("settings"), preset: id }, () => missing(svc()));
		},
		setField(name, value) {
			const s = store.get("settings");
			keep(withService(s, s.preset, { [name]: name === "url" ? value : value.trim() }), () => "");
		},
		forgetKey() {
			const s = store.get("settings");
			keep(withService(s, s.preset, { key: "" }), () => "The " + svc().preset.name + " key is forgotten: it is no longer kept in this browser.");
		},
		async loadModels() {
			const s = svc(), mine = modelsAbort = new AbortController();
			set("models", { preset: s.preset.id, ids: [], loading: true });
			set("note", "Asking " + s.preset.name + " for its models...");
			try {
				const ids = await listModels(s, { fetchImpl, signal: mine.signal });
				set("models", { preset: s.preset.id, ids, loading: false });
				set("note", ids.length ? ids.length + " models: pick one in the Model field (type to filter)." :
					s.preset.name + " listed no models: type the model's id.");
			} catch (e) {
				set("models", { preset: s.preset.id, ids: [], loading: false });
				if (e.name !== "AbortError")
					set("note", e.message);
			}
		},
		// Send a question; false when there is nothing to send or the
		// settings are not complete (Settings opens, saying what is missing).
		send(question) {
			const q = String(question || "").trim();
			if (!q || store.get("busy"))
				return false;
			const s = svc(), why = missing(s);
			if (why) {
				c.showView("settings");
				set("note", why);
				return false;
			}
			const earlier = store.get("log").filter((m) => (m.role === "user" || m.role === "assistant") && m.content)
				.slice(-HISTORY).map((m) => ({ role: m.role, content: m.content }));
			push({ role: "user", content: q });
			const id = push({ role: "assistant", content: "" });
			const mine = abort = new AbortController();
			set("busy", true);
			let text = "";
			streamChat(s, [{ role: "system", content: SYSTEM }, ...earlier, { role: "user", content: q }], {
				fetchImpl, signal: mine.signal,
				onDelta: (t) => {
					text += t;
					change(id, { content: text });
				},
			}).catch((e) => {
				if (e.name === "AbortError") {
					if (text)
						change(id, { stopped: true });
					else {
						set("log", store.get("log").filter((m) => m.id !== id));
						push({ role: "note", content: "Stopped before an answer came." });
					}
					return;
				}
				if (!text)
					set("log", store.get("log").filter((m) => m.id !== id));
				push({ role: "error", content: e.message || String(e) });
			}).finally(() => {
				if (abort === mine)
					abort = null;
				set("busy", false);
			});
			return true;
		},
		stop() {
			if (abort)
				abort.abort();
		},
		clear() {
			c.stop();
			set("log", []);
			c.draft = "";
			focus();
		},
	};
	const Panel = chatView(React, c);
	const r = createRoot(root);
	flushSync(() => r.render(React.createElement(Panel)));
	return c;
}

// The chat button's click: the panel (made on the first click) opens, or closes.
function openChat(host) {
	if (!chat)
		chat = makeChat(host);
	chat.toggle();
	return chat;
}

export { openChat, SYSTEM };
