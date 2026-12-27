// The AI chat's requests (C1): an OpenAI-compatible /chat/completions with
// streaming (server-sent events) and /models, from the browser straight to
// the chosen service (README.md, "AI chat"). Every request is built from one
// service (chatpresets.js serviceOf): its address and its key only.
//
// A failed request throws a ChatError whose message says what happened and
// what to try: the network, CORS or the browser's Local Network Access (the
// browser gives the page no answer it can read; chatnet.js tells them
// apart), 401 (the key), 403 (the key's access or the connection), a
// service or model that takes no tools (C2), and the service's own words
// for the rest.
//
// C2: a request may carry the page's tools (chattools.js); the answer is
// then text, tool calls, or both. The calls come in pieces in the stream
// (OpenAI: by index, the arguments a few characters at a time) or whole
// (Gemini: each call in one piece, without an index), and are put together
// here.
//
// C2c: a streamed request asks for the token counts (stream_options
// include_usage); a service that refuses that field (a 400 or 422 naming
// it) is asked again without it, and not asked with it again while the
// page is open. The answer carries the counts the service sent, or an
// estimate (chatusage.js). transient() says which errors are worth sending
// again as they are.

import { whyNoAnswer } from "./chatnet.js";
import { usageOf, estimate } from "./chatusage.js";

class ChatError extends Error {
	constructor(message, kind, status = 0) {
		super(message);
		this.name = "ChatError";
		this.kind = kind; // "network", "auth", "forbidden", "notools", "http", "stream", "empty"
		this.status = status;
	}
}

// The request headers of a service: its key (as a bearer token, and under
// the preset's own header name too when it has one) and the preset's extras.
function headersFor(svc, json = false) {
	const h = { ...(svc.preset.headers || {}) };
	if (svc.key) {
		h.Authorization = "Bearer " + svc.key;
		if (svc.preset.keyHeader)
			h[svc.preset.keyHeader] = svc.key;
	}
	if (json)
		h["Content-Type"] = "application/json";
	return h;
}

// The service's words in an error body: OpenAI's {error: {message}}, a bare
// {error: "..."}, {message}, {detail}, or Gemini's [{error: ...}].
function reasonOf(body) {
	const x = Array.isArray(body) ? body[0] : body;
	if (!x || typeof x !== "object")
		return typeof x === "string" ? x.slice(0, 300) : "";
	const m = (x.error && typeof x.error === "object" ? x.error.message : x.error) || x.message || x.detail;
	return typeof m === "string" ? m.slice(0, 300) : "";
}

// A ChatError for an answer that is not ok. tools: the request carried tools;
// a refusal that names them (Ollama: "... does not support tools", OpenRouter:
// "No endpoints found that support tool use") says the model cannot use them.
function httpError(svc, status, body, tools = false) {
	const name = svc.preset.name, said = reasonOf(body), tail = said ? ' It said: "' + said + '"' : "";
	if (tools && status >= 400 && status < 500 && status !== 401 && status !== 429 && /\btools?\b|function.?call/i.test(said))
		return new ChatError(name + " or the model " + (svc.model || "picked") + " does not take tool calls, so the model cannot use " +
			"this page. Pick a model that supports tools (function calling), or turn off \"Let the model use this page\" in " +
			"Settings to chat without them." + tail, "notools", status);
	if (status === 401)
		return new ChatError(name + " refused the API key (401). Check the key in Settings." + tail, "auth", status);
	if (status === 403)
		return new ChatError(name + " refused the request (403): the key may have no access to this model, or the service " +
			"blocks requests from this network or from web pages." + (svc.preset.hint ? " " + svc.preset.hint : "") + tail,
			"forbidden", status);
	if (status === 404)
		return new ChatError(name + " has no such address or model (404): check the address and the model." + tail, "http", status);
	if (status === 429)
		return new ChatError(name + " says too many requests or no credit left (429). Wait a little or check the account." + tail,
			"http", status);
	return new ChatError(name + " answered with an error (" + status + ")." + tail, "http", status);
}

// fetch() of one of the service's addresses; a rejected fetch (no answer the
// page may read: a wrong address, the service down, no CORS headers, or the
// browser's Local Network Access) and an answer that is not ok become
// ChatErrors. An abort stays an AbortError. net: whyNoAnswer's options (the
// page's location and permissions; Node's tests give their own).
async function call(svc, path, init, fetchImpl, net = {}, tools = false) {
	let r;
	try {
		r = await fetchImpl(svc.url + path, init);
	} catch (e) {
		if (e && e.name === "AbortError")
			throw e;
		throw new ChatError(await whyNoAnswer(svc, { fetchImpl, signal: init.signal, ...net }), "network");
	}
	if (!r.ok) {
		let body = null;
		try {
			const text = await r.text();
			try {
				body = JSON.parse(text);
			} catch (e) {
				body = text;
			}
		} catch (e) {
			body = null;
		}
		throw httpError(svc, r.status, body, tools);
	}
	return r;
}

// The service's model ids, sorted (Gemini's "models/x" as "x").
async function listModels(svc, { fetchImpl = fetch, signal, net } = {}) {
	const r = await call(svc, "/models", { headers: headersFor(svc), signal }, fetchImpl, net);
	let j;
	try {
		j = await r.json();
	} catch (e) {
		throw new ChatError(svc.preset.name + " answered /models with something that is not JSON.", "http", r.status);
	}
	const list = Array.isArray(j) ? j : Array.isArray(j && j.data) ? j.data : Array.isArray(j && j.models) ? j.models : [];
	const ids = list.map((m) => (typeof m === "string" ? m : m && (m.id || m.name))).filter((id) => typeof id === "string")
		.map((id) => id.replace(/^models\//, ""));
	return [...new Set(ids)].sort();
}

// The choices[0] of each event of an event-stream body, as they come. Lines
// are cut on \n (a \r before it dropped); "data: [DONE]" ends it; a data line
// with an error object throws; lines that are not data (comments, event:),
// data that is not JSON and events without a choice are skipped.
// onUsage(usage) gets the token counts of an event that has them.
async function* sseChoices(stream, svc, onUsage = null) {
	const reader = stream.getReader(), dec = new TextDecoder();
	let buf = "";
	try {
		for (;;) {
			const { done, value } = await reader.read();
			buf += done ? dec.decode() + "\n" : dec.decode(value, { stream: true });
			const lines = buf.split("\n");
			buf = lines.pop();
			for (const raw of lines) {
				const line = raw.replace(/\r$/, "");
				if (!line.startsWith("data:"))
					continue;
				const data = line.slice(5).trim();
				if (data === "[DONE]")
					return;
				let j;
				try {
					j = JSON.parse(data);
				} catch (e) {
					continue;
				}
				if (j && j.error)
					throw new ChatError(svc.preset.name + " stopped the answer with an error: " + (reasonOf(j) || "no reason given"), "stream");
				const u = onUsage && usageOf(j);
				if (u)
					onUsage(u);
				const c = j && Array.isArray(j.choices) && j.choices[0];
				if (c && typeof c === "object")
					yield c;
			}
			if (done)
				return;
		}
	} finally {
		reader.releaseLock();
	}
}

// Adds a delta's tool-call pieces to calls ({ index, id, name, args }).
// A piece belongs to the call of its index; one without an index (Gemini)
// to the call of its id, or to the last call unless it names a function of
// its own; a piece with another id than its index's call starts a new call
// (services that number every call 0). Arguments come as text in pieces, or
// (some servers) as an object.
function mergeCalls(calls, pieces) {
	for (const d of pieces) {
		if (!d || typeof d !== "object")
			continue;
		const f = d.function && typeof d.function === "object" ? d.function : {};
		const hasIx = typeof d.index === "number";
		let c = hasIx ? calls.find((x) => x.index === d.index) : d.id ? calls.find((x) => x.id === d.id) : calls[calls.length - 1];
		if (c && d.id && c.id && d.id !== c.id)
			c = null;
		if (c && !hasIx && !d.id && f.name && c.name)
			c = null;
		if (!c) {
			c = { index: hasIx ? d.index : -1 - calls.length, id: "", name: "", args: "" };
			calls.push(c);
		}
		if (typeof d.id === "string" && d.id && !c.id)
			c.id = d.id;
		if (typeof f.name === "string" && f.name && !c.name)
			c.name = f.name;
		if (typeof f.arguments === "string")
			c.args += f.arguments;
		else if (f.arguments && typeof f.arguments === "object")
			c.args = JSON.stringify(f.arguments);
	}
}

let callSeq = 0;

// The calls as they go back to the service: each with an id (one the
// service gave none gets its own) and a name.
const finishCalls = (calls) => calls.filter((c) => c.name).map((c) => ({ id: c.id || "call_page_" + ++callSeq, name: c.name,
	args: c.args }));

// The addresses that refused stream_options (while the page is open).
const plainStream = new Set();

// Send the conversation, with tools (OpenAI's "tools" list) when given;
// onDelta(text) gets each piece of the answer's text as it comes (a service
// that does not stream gives it all at once). Resolves with { content,
// calls: [{ id, name, args }], usage: { prompt, completion, estimate } };
// throws a ChatError, or an AbortError after signal's abort (the text so
// far went to onDelta).
async function streamChat(svc, messages, { fetchImpl = fetch, signal, onDelta = () => {}, tools = null, net } = {}) {
	const body = { model: svc.model, messages, stream: true };
	if (tools && tools.length)
		body.tools = tools;
	const send = (b) => call(svc, "/chat/completions", { method: "POST", headers: headersFor(svc, true), signal,
		body: JSON.stringify(b) }, fetchImpl, net, !!b.tools);
	let r;
	if (plainStream.has(svc.url))
		r = await send(body);
	else
		try {
			r = await send({ ...body, stream_options: { include_usage: true } });
		} catch (e) {
			if (!(e instanceof ChatError) || (e.status !== 400 && e.status !== 422) || !/stream_options|include_usage/i.test(e.message))
				throw e;
			plainStream.add(svc.url);
			r = await send(body);
		}
	let content = "", usage = null;
	const calls = [];
	const take = (c) => {
		const m = (c.delta && typeof c.delta === "object" ? c.delta : c.message) || {};
		if (typeof m.content === "string" && m.content) {
			content += m.content;
			onDelta(m.content);
		}
		if (Array.isArray(m.tool_calls))
			mergeCalls(calls, m.tool_calls);
	};
	if (!(r.headers.get("content-type") || "").includes("text/event-stream")) {
		const j = await r.json().catch(() => null);
		const c = j && Array.isArray(j.choices) && j.choices[0];
		if (c && typeof c === "object")
			take(c);
		usage = usageOf(j);
	} else
		for await (const c of sseChoices(r.body, svc, (u) => { usage = u; }))
			take(c);
	const done = finishCalls(calls);
	if (!content && !done.length)
		throw new ChatError(svc.preset.name + " sent an empty answer. Try another model.", "empty");
	return { content, calls: done, usage: usage ? { ...usage, estimate: false } : estimate(messages, body.tools, content, done) };
}

// Whether sending the same request again may well work: no answer the page
// could read, a stream that broke, a server error (5xx) or 408. Not: the
// key, access, the address or model, no tools, or a 429 (too many or no
// credit: sending again at once does not help).
function transient(e) {
	return !!e && (e.kind === "network" || e.kind === "stream" || (e.kind === "http" && (e.status >= 500 || e.status === 408)));
}

export { ChatError, headersFor, reasonOf, httpError, listModels, sseChoices, mergeCalls, streamChat, transient, plainStream };
