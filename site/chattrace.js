// The AI chat's trace (C2c): the whole conversation as one JSON file the
// user downloads (Download trace): every message, each tool call with its
// arguments and its result, the times, the token counts, the service's
// name, address and model and the chat's settings. Never an API key: the
// key is not one of the fields, and every key the chat keeps is replaced
// in the file's text (chattools.js hideKeys, as in what the model reads).

import { hideKeys } from "./chattools.js";
import { addUsage, ZERO } from "./chatusage.js";

const FORMAT = "mkb-chat-trace";
const iso = (t) => (typeof t === "number" ? new Date(t).toISOString() : null);

// One message of the log as the trace has it.
function entry(m) {
	const x = { role: m.role, at: iso(m.t) };
	if (typeof m.end === "number" && typeof m.t === "number")
		x.ms = m.end - m.t;
	if (m.role === "tool")
		Object.assign(x, { call_id: m.callId, name: m.name, arguments: m.args || "", status: m.status, result: m.text });
	else if (m.role === "present")
		Object.assign(x, { title: m.title || "", markdown: m.markdown || "", html: m.html || "" });
	else
		x.content = m.content || "";
	if (m.calls && m.calls.length)
		x.tool_calls = m.calls.map((c) => ({ id: c.id, name: c.name, arguments: c.args || "" }));
	if (m.usage)
		x.usage = { prompt_tokens: m.usage.prompt, completion_tokens: m.usage.completion, estimate: !!m.usage.estimate };
	if (m.role === "assistant")
		x.stopped = !!m.stopped;
	return x;
}

// The trace of a conversation: log (the chat's messages), svc (the service
// in use: chatpresets.js serviceOf), settings, keys (every kept key), page
// (where the page is and its build), now (the time it is saved).
// system: the system prompt last sent and its version (chatprompt.js, C2d).
function traceOf({ log, svc, settings, keys, page = {}, now = Date.now(), system = null }) {
	const usage = log.reduce((u, m) => addUsage(u, m.usage), ZERO);
	const t = {
		format: FORMAT, version: 1, saved: iso(now), page,
		service: { preset: svc.preset.id, name: svc.preset.name, url: svc.url, model: svc.model },
		settings: { tools: settings.tools, rounds: settings.rounds, tool_log: settings.toolLog },
		system_prompt: system ? { version: system.version, text: system.text } : null,
		usage: { prompt_tokens: usage.prompt, completion_tokens: usage.completion, requests: usage.requests, estimate: usage.estimate },
		messages: log.map(entry),
	};
	return JSON.parse(hideKeys(JSON.stringify(t), keys));
}

// The file's name: chat-trace-20261227-221530.json (local time).
function traceName(now = Date.now()) {
	const d = new Date(now), p = (n) => String(n).padStart(2, "0");
	return "chat-trace-" + d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + "-" + p(d.getHours()) + p(d.getMinutes()) +
		p(d.getSeconds()) + ".json";
}

// The browser saves the trace as a file.
function downloadTrace(trace, now = Date.now()) {
	const url = URL.createObjectURL(new Blob([JSON.stringify(trace, null, 1)], { type: "application/json" }));
	const a = document.createElement("a");
	a.href = url;
	a.download = traceName(now);
	document.body.append(a);
	a.click();
	a.remove();
	setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export { FORMAT, traceOf, traceName, downloadTrace };
