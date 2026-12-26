// The AI chat's requests (C1): an OpenAI-compatible /chat/completions with
// streaming (server-sent events) and /models, from the browser straight to
// the chosen service (README.md, "AI chat"). Every request is built from one
// service (chatpresets.js serviceOf): its address and its key only.
//
// A failed request throws a ChatError whose message says what happened and
// what to try: the network or CORS (the browser gives the page no answer it
// can read), 401 (the key), 403 (the key's access or the connection), and
// the service's own words for the rest.

class ChatError extends Error {
	constructor(message, kind, status = 0) {
		super(message);
		this.name = "ChatError";
		this.kind = kind; // "network", "auth", "forbidden", "http", "stream", "empty"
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

const hostOf = (url) => {
	try {
		return new URL(url).host;
	} catch (e) {
		return url;
	}
};

// The service's words in an error body: OpenAI's {error: {message}}, a bare
// {error: "..."}, {message}, {detail}, or Gemini's [{error: ...}].
function reasonOf(body) {
	const x = Array.isArray(body) ? body[0] : body;
	if (!x || typeof x !== "object")
		return typeof x === "string" ? x.slice(0, 300) : "";
	const m = (x.error && typeof x.error === "object" ? x.error.message : x.error) || x.message || x.detail;
	return typeof m === "string" ? m.slice(0, 300) : "";
}

// A ChatError for an answer that is not ok.
function httpError(svc, status, body) {
	const name = svc.preset.name, said = reasonOf(body), tail = said ? ' It said: "' + said + '"' : "";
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
// page may read: a wrong address, the service down, or no CORS headers) and
// an answer that is not ok become ChatErrors. An abort stays an AbortError.
async function call(svc, path, init, fetchImpl) {
	let r;
	try {
		r = await fetchImpl(svc.url + path, init);
	} catch (e) {
		if (e && e.name === "AbortError")
			throw e;
		throw new ChatError("No answer the page can read from " + hostOf(svc.url) + ". The address may be wrong or the service " +
			"down, or it does not let web pages call it (CORS)." + (svc.preset.hint ? " " + svc.preset.hint : ""), "network");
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
		throw httpError(svc, r.status, body);
	}
	return r;
}

// The service's model ids, sorted (Gemini's "models/x" as "x").
async function listModels(svc, { fetchImpl = fetch, signal } = {}) {
	const r = await call(svc, "/models", { headers: headersFor(svc), signal }, fetchImpl);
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

// The text pieces of an event-stream body, as they come. Lines are cut on
// \n (a \r before it dropped); "data: [DONE]" ends it; a data line with an
// error object throws; lines that are not data (comments, event:) and data
// that is not JSON are skipped.
async function* sseDeltas(stream, svc) {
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
				const c = j && j.choices && j.choices[0];
				const t = c && ((c.delta && c.delta.content) || (c.message && c.message.content));
				if (typeof t === "string" && t)
					yield t;
			}
			if (done)
				return;
		}
	} finally {
		reader.releaseLock();
	}
}

// Send the conversation; onDelta(text) gets each piece of the answer as it
// comes (a service that does not stream gives it all at once). Resolves
// with the whole answer; throws a ChatError, or an AbortError after
// signal's abort (the text so far went to onDelta).
async function streamChat(svc, messages, { fetchImpl = fetch, signal, onDelta = () => {} } = {}) {
	const r = await call(svc, "/chat/completions", { method: "POST", headers: headersFor(svc, true), signal,
		body: JSON.stringify({ model: svc.model, messages, stream: true }) }, fetchImpl);
	let all = "";
	if (!(r.headers.get("content-type") || "").includes("text/event-stream")) {
		const j = await r.json().catch(() => null);
		const t = j && j.choices && j.choices[0] && j.choices[0].message && j.choices[0].message.content;
		all = typeof t === "string" ? t : "";
		if (all)
			onDelta(all);
	} else
		for await (const t of sseDeltas(r.body, svc)) {
			all += t;
			onDelta(t);
		}
	if (!all)
		throw new ChatError(svc.preset.name + " sent an empty answer. Try another model.", "empty");
	return all;
}

export { ChatError, headersFor, reasonOf, httpError, listModels, sseDeltas, streamChat };
