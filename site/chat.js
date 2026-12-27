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
//
// C2: with "Let the model use this page" on (the default), each request
// offers the model the page's tools (chattools.js). An answer that calls
// tools gets each call run in turn, shown in the conversation with its
// result, and the results go back in the next request, until an answer
// calls none (at most the rounds chosen in Settings, MAX_ROUNDS unless
// chosen; or no limit), Stop, or an error.

import { loadSettings, saveSettings, serviceOf, withService, missing } from "./chatpresets.js";
import { listModels, streamChat } from "./chatapi.js";
import { toolSpecs, runTool, unmark } from "./chattools.js";
import { chatView } from "./chatview.js";
import { makePageApi } from "./pageapi.js";

const SYSTEM = "You are the assistant of the web page \"Kernel in the browser\". The page boots a Linux kernel (a minified " +
	"Linux, Debian's 6.1 kernel) or a tiny hello kernel in v86, an x86 emulator compiled to WebAssembly, and lets the user " +
	"step through it with a debugger, look at its memory map, call graph and C source, and edit and rebuild the kernel. " +
	"Answer in the language of the user's question. Markdown is rendered.";
const TOOL_SYSTEM = " You can use the page through tools: the page API's (pick and boot a kernel, step, pause, read the " +
	"machine's state, symbols and source, search the source's text, edit the source, rebuild and boot, wait for something " +
	"to show; they wait for what they start and return the result), the DOM's (read_page, outline first; click, type and " +
	"select), run_js (JavaScript in the page; its argument api is the same page API, api.help() lists it), highlight to mark " +
	"elements, and present to show answers as Markdown or HTML blocks. Prefer the API's tools to clicking; use wait_for, not " +
	"sleeps. The user sees every call and its result. Look before you answer about what the page shows; show, do not only " +
	"tell, when a part of the page answers the question.";
// The page in short, with the kernels it has: what the model would
// otherwise find by probing (an operator's session took 77 calls).
const appMap = (kernels) => " The page: tabs #tab_machine, #tab_memory, #tab_page, #tab_debugger, #tab_calls, #tab_source, " +
	"#tab_snapshots, #tab_events, #tab_quests, #tab_settings, #tab_about. Machine tab: the screen #screen_container, the Kernel " +
	"menu #kernel (its values: " + (kernels.join(", ") || "none yet") + "), #boot, #dbg_pause, #dbg_continue, #dbg_stepn. Source " +
	"tab: file filter #cov_filter, your edits #ed_list, Rebuild and boot #rb_go with its status #rb_status. Source panel " +
	"#src_panel: Edit #src_edit, the editor #ed_text. Workflows: change the kernel's text = select_kernel, grep_source or " +
	"read_source, edit_source, rebuild_and_boot (until the new text); step = step or pause/resume, then machine_state.";
// How many earlier messages go with each question (a question's own tool
// calls and results all go with it).
const HISTORY = 40;
// A question that only asks the model to go on with the one before.
const GO_ON = /^\s*(please\s+)?(go on|continue|keep going|carry on|proceed|resume|next|ok(ay)?|yes|dalej|kontynuuj|rób dalej|jedź dalej|tak)\W*$/i;
// Rounds of tool calls per question before the chat stops asking.
const MAX_ROUNDS = 64;

let chat = null;

// The conversation as the API takes it: earlier questions (the last
// HISTORY messages, from a question on) and the last question with all its
// answers, tool calls and results. Without tools, the calls and results
// are left out (a service may refuse them without its tools list).
function apiMessages(log, tools) {
	const out = [];
	let last = 0;
	for (const m of log) {
		if (m.role === "user" && m.content) {
			last = out.length;
			out.push({ role: "user", content: m.content });
		} else if (m.role === "assistant") {
			const calls = tools && m.calls && m.calls.length ? m.calls : null;
			if (!m.content && !calls)
				continue;
			const x = { role: "assistant" };
			// Empty text is left out: the Anthropic API refuses an empty text block.
			if (m.content)
				x.content = m.content;
			if (calls)
				x.tool_calls = calls.map((c) => ({ id: c.id, type: "function", function: { name: c.name, arguments: c.args || "{}" } }));
			out.push(x);
		} else if (m.role === "tool" && tools)
			out.push({ role: "tool", tool_call_id: m.callId, content: m.text });
	}
	const earlier = out.slice(0, last).slice(-HISTORY);
	while (earlier.length && earlier[0].role !== "user")
		earlier.shift();
	const now = out.slice(last);
	// "Go on" after the round limit: the question it continues goes with it,
	// also when HISTORY left it out (a question's tool calls fill HISTORY
	// fast, and the model then forgot what it was doing).
	if (now.length && GO_ON.test(now[0].content)) {
		const task = out.slice(0, last).filter((m) => m.role === "user" && !GO_ON.test(m.content)).pop();
		if (task && !earlier.includes(task))
			now[0] = { role: "user", content: "(This goes on with my earlier question: " + task.content + ")\n\n" + now[0].content };
	}
	return [...earlier, ...now];
}

function makeChat(host) {
	const { React, createRoot, flushSync, Store, root, button, storage = localStorage, fetchImpl } = host;
	if (host.page && !host.api)
		host.api = makePageApi(host.page);
	// The API keys (kept and in the settings now): never in what a tool
	// returns to the model (chattools.js runTool).
	host.secrets = () => [...Object.values(loadSettings(storage).services), ...Object.values(store.get("settings").services)].map((s) => s.key);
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
	const drop = (id) => set("log", store.get("log").filter((m) => m.id !== id));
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

	// One question's rounds: ask, run the tools the answer calls, ask again.
	async function rounds(s, tools, limit, signal) {
		for (let round = 1; ; round++) {
			const id = push({ role: "assistant", content: "" });
			let text = "";
			const kernels = host.page ? (host.page.state.getSnapshot().kernels || []).map((k) => k.name) : [];
			const msgs = [{ role: "system", content: SYSTEM + (tools ? TOOL_SYSTEM + appMap(kernels) : "") },
				...apiMessages(store.get("log"), tools)];
			const a = await streamChat(s, msgs, { fetchImpl, signal, tools: tools ? toolSpecs() : null,
				onDelta: (t) => {
					text += t;
					change(id, { content: text });
				} });
			change(id, { content: a.content, calls: a.calls });
			if (!a.calls.length)
				return;
			if (!tools) {
				// Not kept as calls: a later request with tools would carry calls without results.
				if (a.content)
					change(id, { calls: [] });
				else
					drop(id);
				push({ role: "note", content: "The model asked to use the page's tools, which are off in Settings." });
				return;
			}
			const ids = a.calls.map((c) => push({ role: "tool", callId: c.id, name: c.name, args: c.args, status: "waiting", text: "" }));
			if (limit && round >= limit) {
				for (const t of ids)
					change(t, { status: "error", text: "not run: the chat stops after " + limit + " rounds of tool calls" });
				push({ role: "note", content: "Stopped after " + limit + " rounds of tool calls (not run: " +
					a.calls.map((x) => x.name).join(", ") + "): ask again to go on, or allow more rounds in Settings." });
				return;
			}
			for (let i = 0; i < a.calls.length; i++) {
				change(ids[i], { status: "running" });
				const r = await runTool(a.calls[i], host, signal);
				change(ids[i], { status: r.ok ? "ok" : "error", text: r.text });
				if (r.block)
					push({ role: "present", ...r.block });
			}
		}
	}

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
		setTools(on) {
			keep({ ...store.get("settings"), tools: !!on }, () => (on ? "The model may use this page: read it, click, type and run " +
				"JavaScript in it. Every call is shown in the conversation." : "The model gets no tools: it only answers in words."));
		},
		setRounds(n) {
			keep({ ...store.get("settings"), rounds: n }, () => (n ? "The model may call tools in up to " + n + " rounds per " +
				"question." : "The model may call tools until it answers without them; Stop ends it at any time."));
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
			push({ role: "user", content: q });
			const mine = abort = new AbortController();
			set("busy", true);
			rounds(s, store.get("settings").tools, store.get("settings").rounds, mine.signal).catch((e) => {
				const log = store.get("log"), a = [...log].reverse().find((m) => m.role === "assistant");
				const empty = a && !a.content && !(a.calls && a.calls.length);
				for (const m of log)
					if (m.role === "tool" && (m.status === "waiting" || m.status === "running"))
						change(m.id, { status: "error", text: m.status === "waiting" ? "not run: stopped by the user" :
							"stopped by the user before it ended (it may still finish in the page)" });
				if (e.name === "AbortError") {
					if (a && a.content)
						change(a.id, { stopped: true });
					else if (empty) {
						drop(a.id);
						push({ role: "note", content: "Stopped before an answer came." });
					} else
						push({ role: "note", content: "Stopped while the model used the page." });
					return;
				}
				if (empty)
					drop(a.id);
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
			unmark();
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

export { openChat, apiMessages, appMap, SYSTEM, TOOL_SYSTEM, MAX_ROUNDS };
