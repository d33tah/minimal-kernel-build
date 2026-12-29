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
//
// C2c (the operator's requests): the chat button shows that the chat
// works (also with the panel closed); the status line under the
// conversation says what it waits for, for how long, the rounds and the
// tokens so far; each answer says its tokens and the conversation its
// total; a request that fails in a way that may pass (chatapi.js
// transient) is sent once more by itself, then the error stays in the
// conversation with Retry (the view never switches to Settings; a service
// that answered before in this page is not blamed for its network); a
// message sent while the model works waits in a queue and goes with the
// next request (after the tool results of the round that runs, without
// stopping it), or starts the next question when the answer came first;
// Download trace saves the conversation as JSON without the key.

import { loadSettings, saveSettings, serviceOf, withService, missing, TOOL_LOG_CHOICES, HARNESS_CHOICES } from "./chatpresets.js";
import { listModels, streamChat, transient } from "./chatapi.js";
import { toolSpecs, runTool, unmark, guard } from "./chattools.js";
import { chatView } from "./chatview.js";
import { makePageApi } from "./pageapi.js";
import { traceOf, downloadTrace } from "./chattrace.js";
import { appMap } from "./pageapimap.js";
import { systemPrompt, PROMPT_VERSION } from "./chatprompt.js";
import { PLAN_TOOL, GO_ON, pinned, planOf, planLines, repeats, shorten } from "./chatkeep.js";
import { makeMcp } from "./chatmcp.js";
import { aiSdkTurn } from "./chataisdk.js";

// C2d (the operator: "jak mu pomóc się nie gubić?"): the system prompt is
// chatprompt.js's (versioned, saved in the trace), with the page's map
// (pageapimap.js: what a model would otherwise find by probing) and the
// user's task, the messages added and the model's plan (chatkeep.js) after
// it in every request; a call repeated after it failed gets a note (and is
// not run a third time); old tool results go shortened.
// How many earlier messages go with each question (a question's own tool
// calls and results all go with it).
const HISTORY = 40;
// Rounds of tool calls per question before the chat stops asking.
const MAX_ROUNDS = 64;
// The wait before a failed request is sent once more by itself (ms).
const RETRY_WAIT = 2000;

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
	return tools ? shorten([...earlier, ...now]) : [...earlier, ...now];
}

let chat = null;

// A wait of ms that an abort of signal ends (with an AbortError).
const pause = (ms, signal) => new Promise((resolve, reject) => {
	const t = setTimeout(resolve, ms);
	signal.addEventListener("abort", () => {
		clearTimeout(t);
		reject(new DOMException("stopped", "AbortError"));
	}, { once: true });
});

function makeChat(host) {
	const { React, createRoot, flushSync, Store, root, button, storage = localStorage, fetchImpl, now = () => Date.now() } = host;
	if (host.page && !host.api)
		host.api = makePageApi(host.page);
	// The API keys (kept and in the settings now) and the MCP auth-header
	// values: never in what a tool returns to the model (chattools.js runTool),
	// nor in a trace.
	host.secrets = () => [...Object.values(loadSettings(storage).services), ...Object.values(store.get("settings").services)]
		.map((s) => s.key).concat(host.mcp ? host.mcp.secrets() : []);
	const store = new Store({ open: false, view: "log", settings: loadSettings(storage), kept: true, log: [], queue: [], busy: false,
		run: null, marked: false, peek: false, models: { preset: "", ids: [], loading: false }, note: "", plan: null, peekTop: null,
		mcpStatus: [] });
	let nextId = 1, abort = null, modelsAbort = null, planId = 0, lastSystem = "", logTop = 0;
	// The addresses that answered in this page: a failure there is a
	// temporary one, not a wrong address or a network the service refuses.
	const worked = new Set();
	const set = (k, v) => flushSync(() => store.set(k, v));
	const svc = () => serviceOf(store.get("settings"));
	const push = (m) => {
		const msg = { id: nextId++, t: now(), ...m };
		set("log", [...store.get("log"), msg]);
		return msg.id;
	};
	const change = (id, fields) => set("log", store.get("log").map((m) => (m.id === id ? { ...m, ...fields } : m)));
	const drop = (id) => set("log", store.get("log").filter((m) => m.id !== id));
	// C3: the MCP servers' client (chatmcp.js). It keeps the connections; its
	// tools join the model's list, and its status shows in Settings.
	if (!host.mcp)
		host.mcp = makeMcp({ fetchImpl, onStatus: (list) => set("mcpStatus", list),
			onNote: (text) => push({ role: "note", content: text }) });
	const run = (fields) => set("run", { ...store.get("run"), ...fields });
	// Busy: the panel's Send/Stop, and the chat button (seen with the panel closed too).
	const busy = (on) => {
		set("busy", on);
		button.dataset.busy = on ? "1" : "0";
		button.setAttribute("aria-busy", on ? "true" : "false");
		button.setAttribute("aria-label", on ? "AI chat (working on an answer)" : "AI chat");
	};
	// New settings, kept in localStorage; the note says what happened (or
	// that this browser does not let the page keep them).
	const keep = (settings, note) => {
		set("settings", settings);
		const ok = saveSettings(storage, settings);
		set("kept", ok);
		set("note", ok ? note() :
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
	// The queued messages go into the conversation as questions (in order).
	const inject = () => {
		const q = store.get("queue");
		if (!q.length)
			return false;
		set("queue", []);
		for (const m of q)
			push({ role: "user", content: m.content, injected: true });
		return true;
	};

	// One request, sent once more after RETRY_WAIT when it failed in a way
	// that may pass and nothing of the answer came.
	async function ask(s, msgs, tools, signal, id) {
		let text = "";
		for (let attempt = 0; ; attempt++) {
			try {
				const a = await streamChat(s, msgs, { fetchImpl, signal, tools: tools ? [...toolSpecs(),
					...(host.mcp ? host.mcp.toolSpecs() : []), { type: "function", function: PLAN_TOOL }] : null,
					onDelta: (t) => {
						text += t;
						if (store.get("run").phase !== "write")
							run({ phase: "write" });
						change(id, { content: text });
					} });
				worked.add(s.url);
				return a;
			} catch (e) {
				if (attempt || text || !transient(e))
					throw e;
				run({ phase: "retry" });
				const n = push({ role: "note", content: "The request failed (" + (e.message || String(e)).split(". ")[0] +
					"): sending it again in " + RETRY_WAIT / 1000 + " s." });
				try {
					await pause(RETRY_WAIT, signal);
				} catch (x) {
					change(n, { content: store.get("log").find((m) => m.id === n).content.replace(/sending it again in .*$/, "stopped before sending it again.") });
					throw x;
				}
				change(n, { content: store.get("log").find((m) => m.id === n).content.replace(/sending it again in .*$/, "sent it again.") });
				run({ phase: "wait" });
			}
		}
	}

	// One question's rounds: ask, run the tools the answer calls, ask again;
	// queued messages go in before each request; one queued when the answer
	// came starts the next question.
	// The plan tool: the plan kept (store "plan"), shown as one block of the
	// conversation that each new plan of the task updates.
	function setPlan(call) {
		let args;
		try {
			args = JSON.parse(call.args && call.args.trim() ? call.args : "{}");
			const p = planOf(args && typeof args === "object" ? args : {}, store.get("plan"));
			set("plan", p);
			if (planId && store.get("log").some((m) => m.id === planId))
				change(planId, { ...p, content: planLines(p) });
			else
				planId = push({ role: "plan", ...p, content: planLines(p) });
			return { ok: true, text: "the plan is kept and shown to the user:\n" + planLines(p) };
		} catch (e) {
			return { ok: false, text: "error: " + e.message };
		}
	}

	// An MCP tool's result, with the same guard as the page's tools: API keys
	// and MCP auth headers hidden, the text cut at the result limit.
	const mcpResult = (r) => ({ ...r, text: guard(String(r.text || "(nothing)"), host) });

	// The AI SDK harness (C3 experiment, chataisdk.js): the same tool loop, run
	// by the Vercel AI SDK instead of by hand (Settings "Harness: AI SDK"). One
	// SDK turn per question (the SDK runs its own rounds internally); queued
	// messages go in at a turn boundary. The hooks drive the conversation the
	// same way the built-in loop below does, so the panel, Stop, the status
	// line, usage, the secret guard, MCP and the plan tool are unchanged.
	async function aiSdkRounds(s, tools, limit, signal) {
		const again = repeats();
		if (tools && host.mcp && store.get("settings").mcp && store.get("settings").mcp.length)
			await host.mcp.sync(store.get("settings").mcp);
		for (;;) {
			inject();
			const kernels = host.page ? (host.page.state.getSnapshot().kernels || []).map((k) => k.name) : [];
			lastSystem = systemPrompt({ tools, map: appMap(kernels) }) + (tools ? pinned(store.get("log"), store.get("plan")) : "");
			const wire = apiMessages(store.get("log"), tools);
			const specs = tools ? [...toolSpecs(), ...(host.mcp ? host.mcp.toolSpecs() : []), { type: "function", function: PLAN_TOOL }] : [];
			const toolDefs = specs.map((x) => x.function);
			let cur = 0;
			const ensure = () => (cur = cur || push({ role: "assistant", content: "" }));
			await aiSdkTurn({
				svc: s, system: lastSystem, wire, toolDefs, limit, signal, fetchImpl, net: {},
				onTool: async (call) => again.before(call) || again.after(call, call.name === PLAN_TOOL.name ? setPlan(call) :
					host.mcp && host.mcp.isMcp(call.name) ? mcpResult(await host.mcp.call(call)) : await runTool(call, host, signal)),
				hooks: {
					stepStart: (round) => {
						cur = 0;
						run({ round, phase: "wait", tool: "" });
					},
					text: (chunk) => {
						const id = ensure(), m = store.get("log").find((x) => x.id === id);
						change(id, { content: (m ? m.content : "") + chunk });
						if (store.get("run").phase !== "write")
							run({ phase: "write" });
					},
					toolCall: (call) => {
						const id = ensure(), m = store.get("log").find((x) => x.id === id);
						change(id, { calls: [...(m && m.calls ? m.calls : []), { id: call.id, name: call.name, args: call.args }] });
						run({ phase: "tool", tool: call.name });
						call.logId = push({ role: "tool", callId: call.id, name: call.name, args: call.args, status: "running", text: "", t: now() });
					},
					toolResult: (call, r) => {
						change(call.logId, { status: r.ok ? "ok" : "error", text: r.text, end: now() });
						run({ calls: store.get("run").calls + 1 });
						if (r.block)
							push({ role: "present", ...r.block });
						set("marked", !!document.querySelector("[data-chat-mark]"));
					},
					usage: (u) => {
						const r0 = store.get("run");
						run({ usage: { prompt: r0.usage.prompt + u.prompt, completion: r0.usage.completion + u.completion,
							requests: r0.usage.requests + 1, estimate: r0.usage.estimate || u.estimate }, last: u.prompt });
						if (cur)
							change(cur, { usage: u, end: now() });
					},
					capHit: () => push({ role: "note", content: "Stopped after " + limit + " rounds of tool calls: ask again to go " +
						"on, or allow more rounds in Settings." }),
				},
			});
			if (!store.get("queue").length)
				return;
		}
	}

	async function rounds(s, tools, limit, signal) {
		if (store.get("settings").harness === "ai-sdk")
			return aiSdkRounds(s, tools, limit, signal);
		const again = repeats();
		// C3: connect the MCP servers (if any) before the first request, so
		// their tools are in the list; already-connected ones are kept.
		if (tools && host.mcp && store.get("settings").mcp && store.get("settings").mcp.length)
			await host.mcp.sync(store.get("settings").mcp);
		for (let round = 1; ; round++) {
			inject();
			run({ round, phase: "wait", tool: "" });
			const id = push({ role: "assistant", content: "" });
			const kernels = host.page ? (host.page.state.getSnapshot().kernels || []).map((k) => k.name) : [];
			lastSystem = systemPrompt({ tools, map: appMap(kernels) }) + (tools ? pinned(store.get("log"), store.get("plan")) : "");
			const msgs = [{ role: "system", content: lastSystem }, ...apiMessages(store.get("log"), tools)];
			const a = await ask(s, msgs, tools, signal, id);
			change(id, { content: a.content, calls: a.calls, usage: a.usage, end: now() });
			const r0 = store.get("run");
			run({ usage: { prompt: r0.usage.prompt + a.usage.prompt, completion: r0.usage.completion + a.usage.completion,
				requests: r0.usage.requests + 1, estimate: r0.usage.estimate || a.usage.estimate }, last: a.usage.prompt });
			if (!a.calls.length || !tools) {
				if (a.calls.length) {
					// Not kept as calls: a later request with tools would carry calls without results.
					if (a.content)
						change(id, { calls: [] });
					else
						drop(id);
					push({ role: "note", content: "The model asked to use the page's tools, which are off in Settings." });
				}
				if (!store.get("queue").length)
					return;
				round = 0; // the queued messages: the next question
				continue;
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
				change(ids[i], { status: "running", t: now() });
				run({ phase: "tool", tool: a.calls[i].name });
				const call = a.calls[i];
				const r = again.before(call) || again.after(call, call.name === PLAN_TOOL.name ? setPlan(call) :
					host.mcp && host.mcp.isMcp(call.name) ? mcpResult(await host.mcp.call(call)) : await runTool(call, host, signal));
				change(ids[i], { status: r.ok ? "ok" : "error", text: r.text, end: now() });
				run({ calls: store.get("run").calls + 1 });
				if (r.block)
					push({ role: "present", ...r.block });
			}
			set("marked", !!document.querySelector("[data-chat-mark]"));
		}
	}

	// The error line of a failed request: Retry, and a Settings button when
	// the settings may be what is wrong (never a switch to Settings).
	function failed(e, s) {
		const again = e.kind === "network" && worked.has(s.url);
		const text = again ? "No answer from " + s.preset.name + " this time, though it answered earlier in this conversation: " +
			"most likely a passing failure of the service or of the network. Retry sends the question again." : e.message || String(e);
		const setup = !again && (["auth", "forbidden", "notools"].includes(e.kind) || e.status === 404 || !worked.has(s.url));
		push({ role: "error", content: text, retry: true, setup });
	}

	// Run the rounds of the conversation as it is (a new question, or Retry).
	function start(s) {
		const mine = abort = new AbortController();
		set("run", { since: now(), phase: "wait", tool: "", round: 1, calls: 0, usage: { prompt: 0, completion: 0, requests: 0, estimate: false } });
		busy(true);
		rounds(s, store.get("settings").tools, store.get("settings").rounds, mine.signal).catch((e) => {
			const log = store.get("log"), a = [...log].reverse().find((m) => m.role === "assistant");
			const empty = a && !a.content && !(a.calls && a.calls.length);
			for (const m of log)
				if (m.role === "tool" && (m.status === "waiting" || m.status === "running"))
					change(m.id, { status: "error", text: m.status === "waiting" ? "not run: stopped by the user" :
						"stopped by the user before it ended (it may still finish in the page)", end: now() });
			const q = store.get("queue");
			if (q.length) {
				// Not sent: back in the message box.
				set("queue", []);
				c.draft = [...q.map((m) => m.content), c.draft].filter(Boolean).join("\n\n");
				const box = document.getElementById("chat_text");
				if (box)
					box.value = c.draft;
			}
			if (e.name === "AbortError") {
				if (a && a.content)
					change(a.id, { stopped: true, end: now() });
				else if (empty) {
					drop(a.id);
					push({ role: "note", content: "Stopped before an answer came." });
				} else
					push({ role: "note", content: "Stopped while the model used the page." });
				return;
			}
			if (empty)
				drop(a.id);
			failed(e, s);
		}).finally(() => {
			if (abort === mine)
				abort = null;
			set("run", null);
			busy(false);
		});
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
			if (name === "url") {
				// Another address, another list.
				if (modelsAbort)
					modelsAbort.abort();
				set("models", { preset: "", ids: [], loading: false });
			}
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
		setToolLog(v) {
			if (TOOL_LOG_CHOICES.includes(v))
				keep({ ...store.get("settings"), toolLog: v }, () => "");
		},
		setHarness(v) {
			if (HARNESS_CHOICES.includes(v))
				keep({ ...store.get("settings"), harness: v }, () => (v === "ai-sdk" ? "The tool loop runs on the Vercel AI SDK " +
					"(loaded on first use). Built-in is the default." : "The tool loop runs on the built-in harness (no third-party code)."));
		},
		// C3: the MCP servers. Add one (url, optional auth header), remove one,
		// or connect/refresh them. Each change is kept and the servers synced.
		mcpAdd(url, header) {
			const u = String(url || "").trim();
			if (!u)
				return;
			const h = header && header.name ? { name: String(header.name).trim(), value: String(header.value || "") } : null;
			const server = { id: "mcp" + nextId++ + "-" + now(), url: u, header: h };
			keep({ ...store.get("settings"), mcp: [...store.get("settings").mcp, server] },
				() => "Added the MCP server " + u + "; connecting...");
			host.mcp.sync(store.get("settings").mcp);
		},
		mcpRemove(id) {
			keep({ ...store.get("settings"), mcp: store.get("settings").mcp.filter((s) => s.id !== id) },
				() => "Removed the MCP server.");
			host.mcp.sync(store.get("settings").mcp);
		},
		mcpConnect() {
			set("note", "Connecting to the MCP servers...");
			host.mcp.reconnect(store.get("settings").mcp);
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
				set("note", ids.length ? ids.length + " models: click the Model field to see them all, or type to filter." :
					s.preset.name + " listed no models: type the model's id.");
			} catch (e) {
				set("models", { preset: s.preset.id, ids: [], loading: false });
				if (e.name !== "AbortError")
					set("note", e.message);
			}
		},
		// Send a question; false when there is nothing to send or the
		// settings are not complete (Settings opens, saying what is missing).
		// While the model works the question waits in the queue.
		send(question) {
			const q = String(question || "").trim();
			if (!q)
				return false;
			if (store.get("busy")) {
				set("queue", [...store.get("queue"), { id: nextId++, content: q, t: now() }]);
				return true;
			}
			const s = svc(), why = missing(s);
			if (why) {
				c.showView("settings");
				set("note", why);
				return false;
			}
			// A new task drops the plan of the one before; "go on" keeps it.
			if (!GO_ON.test(q)) {
				set("plan", null);
				planId = 0;
			}
			push({ role: "user", content: q });
			start(s);
			return true;
		},
		// Take a queued message back (into the box when it is empty).
		unqueue(id) {
			const m = store.get("queue").find((x) => x.id === id);
			set("queue", store.get("queue").filter((x) => x.id !== id));
			if (m && !c.draft) {
				c.draft = m.content;
				const box = document.getElementById("chat_text");
				if (box)
					box.value = m.content;
			}
		},
		// Send the conversation again as it was when a request failed.
		retry() {
			// Its button is only on the last line, an error, while nothing runs.
			const log = store.get("log");
			drop(log[log.length - 1].id);
			start(svc());
		},
		stop() {
			if (abort)
				abort.abort();
		},
		// Peek (C2d item 7): the panel folds to its header and status line, the
		// page under it free; again (or Esc) unfolds it at the same place in
		// the conversation.
		peek(on = !store.get("peek")) {
			const log = document.getElementById("chat_log"), panel = document.getElementById("chat_panel");
			if (on && log)
				logTop = log.scrollTop;
			// Folded, the header stays where it was.
			if (on && panel)
				set("peekTop", Math.round(panel.getBoundingClientRect().top));
			set("peek", on);
			const back = document.getElementById("chat_log");
			if (!on && back)
				back.scrollTop = logTop;
		},
		trace() {
			const kernels = host.page ? (host.page.state.getSnapshot().kernels || []).map((k) => k.name) : [];
			const t = traceOf({ log: store.get("log"), svc: svc(), settings: store.get("settings"), keys: host.secrets(),
				page: { url: location.origin + location.pathname, title: document.title }, now: now(),
				system: { version: PROMPT_VERSION, text: lastSystem || systemPrompt({ tools: store.get("settings").tools, map: appMap(kernels) }) } });
			downloadTrace(t, now());
			return t;
		},
		clear() {
			c.stop();
			unmark();
			set("marked", false);
			set("log", []);
			set("plan", null);
			planId = 0;
			c.draft = "";
			focus();
		},
	};
	const Panel = chatView(React, c);
	const r = createRoot(root);
	flushSync(() => r.render(React.createElement(Panel)));
	// C3: reconnect the MCP servers kept from a past visit, so their tools and
	// their state are ready without waiting for the first question.
	if (store.get("settings").mcp && store.get("settings").mcp.length)
		host.mcp.sync(store.get("settings").mcp);
	return c;
}

// The chat button's click: the panel (made on the first click) opens, or closes.
function openChat(host) {
	if (!chat)
		chat = makeChat(host);
	chat.toggle();
	return chat;
}

export { openChat, apiMessages, appMap, MAX_ROUNDS, RETRY_WAIT };
