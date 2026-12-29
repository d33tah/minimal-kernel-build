// The AI chat's MCP servers (C3): tools from Model Context Protocol servers
// the user adds in Settings join the model's tool list, next to the page's own
// (README.md, "AI chat: MCP servers"). The operator: no proxy or backend of
// ours, so the page talks to each MCP server straight from the browser.
//
// The client is the official MCP TypeScript SDK, bundled for the browser in
// chatvendor/mcp.min.js (site/gen-chatvendor.mjs, THIRD_PARTY.md); it is
// imported only when a server is set up, never at boot. The transport is the
// current Streamable HTTP; a URL that ends in /sse uses the older SSE
// transport, and a Streamable HTTP connection the server answers 404/405 on
// falls back to SSE. Only HTTP(S) servers work from a page: a stdio server
// (a command, not a URL), and a server without CORS headers, are reported as
// unsupported, with the same words the chat uses for a service it cannot
// reach (chatnet.js).
//
// A server's tools are offered to the model under the name
// "mcp_<server>_<tool>" (its own name sanitised, so a page tool and an MCP
// tool never clash); chat.js runs an "mcp_" call by calling the server. An
// optional auth header (e.g. Authorization) goes on every request to that
// server and nowhere else; its value is a secret, kept out of the model's
// reach and the trace like an API key (chat.js host.secrets).

import { withV } from "./util.js";
import { whyNoAnswer } from "./chatnet.js";

// How long one connect+list attempt may take before the server counts as not
// answering (a hung cross-origin request or an SDK retry must not hang the row).
const CONNECT_TIMEOUT = 12000;
// How long the failure probe (whyNoAnswer) may take before a generic message.
const PROBE_TIMEOUT = 6000;

let vendor = null;
// The browser MCP client, loaded on first use (and kept).
function loadVendor() {
	if (!vendor)
		vendor = import(withV("./chatvendor/mcp.min.js"));
	return vendor;
}

// A server's host for its label, or the address itself when it is not a URL
// (a stdio command): never throws.
function safeHost(url) {
	try {
		return new URL(url).host;
	} catch (e) {
		return String(url);
	}
}

// A short, safe slug for a server, for the tool-name prefix (letters, digits
// and _; the services' tool-name rule is [A-Za-z0-9_-]{1,64}).
function slugOf(label, fallback) {
	const s = String(label || "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 20);
	return s || "s" + fallback;
}

// A JSON Schema cut down to the subset the services take (type, description,
// properties, required, enum, items; an object schema needs properties).
const SCHEMA_KEYS = ["type", "description", "properties", "required", "enum", "items"];
function cleanSchema(s) {
	if (!s || typeof s !== "object" || Array.isArray(s))
		return { type: "string" };
	const out = {};
	for (const k of SCHEMA_KEYS)
		if (k in s)
			out[k] = s[k];
	if (!out.type)
		out.type = out.properties ? "object" : out.enum ? "string" : "string";
	if (out.type === "object") {
		const props = out.properties && typeof out.properties === "object" ? out.properties : {};
		out.properties = Object.fromEntries(Object.entries(props).map(([k, v]) => [k, cleanSchema(v)]));
		if (Array.isArray(out.required))
			out.required = out.required.filter((k) => k in out.properties);
		else
			delete out.required;
	} else if (out.type === "array" && out.items)
		out.items = cleanSchema(out.items);
	if (typeof out.description !== "string")
		delete out.description;
	return out;
}

// Why a connection failed, in the user's words: a stdio/non-HTTP address, or a
// fetch the browser rejected (CORS, Local Network Access, nothing there),
// asked again through chatnet.js. Other errors keep the client's message.
async function failReason(server, e, fetchImpl) {
	const url = String(server.url || "");
	if (!/^https?:\/\//i.test(url))
		return { state: "unsupported", error: "Not an HTTP(S) address: a stdio MCP server (a command to run) cannot be reached from " +
			"a web page. Use a server that speaks Streamable HTTP or SSE over http(s)." };
	const msg = e && e.message ? e.message : String(e);
	if (/fetch|network|load failed|cors/i.test(msg) || (e && e.name === "TypeError")) {
		// whyNoAnswer probes the server to classify the failure; bound it so a
		// server that keeps the probe open cannot leave the row "connecting".
		let timer;
		const fallback = new Promise((resolve) => {
			timer = setTimeout(() => resolve("No answer the page can read from " + safeHost(url) + ". The server did not answer in " +
				"time: it may be down, or it does not let web pages read its answers (CORS)."), PROBE_TIMEOUT);
		});
		const why = await Promise.race([whyNoAnswer({ url: url.replace(/\/$/, ""), preset: { name: "the MCP server" } }, { fetchImpl }),
			fallback]).finally(() => clearTimeout(timer));
		return { state: "unsupported", error: why };
	}
	return { state: "error", error: msg };
}

// Make the MCP manager. onStatus(list) is called whenever a server's state
// changes (chat.js mirrors it into the store for Settings); onNote(text) adds
// a line to the conversation.
function makeMcp({ fetchImpl, onStatus = () => {}, onNote = () => {} } = {}) {
	// id -> { server, state, error, tools: [{exposed, name, description, schema}], client, transport, label }
	const conns = new Map();
	const report = () => onStatus([...conns.values()].map((c) => ({ id: c.server.id, url: c.server.url, label: c.label,
		state: c.state, error: c.error || "", tools: c.tools ? c.tools.length : 0,
		names: c.tools ? c.tools.map((t) => t.exposed) : [] })));

	async function connectOne(server, idx) {
		const headers = server.header && server.header.name ? { [server.header.name]: server.header.value } : {};
		const opts = { requestInit: Object.keys(headers).length ? { headers } : undefined };
		if (fetchImpl)
			opts.fetch = fetchImpl;
		const { Client, StreamableHTTPClientTransport, SSEClientTransport } = await loadVendor();
		const client = new Client({ name: "minimal-kernel-build", version: "1.0.0" });
		const url = new URL(server.url);
		const sse = /\/sse\/?$/.test(url.pathname);
		const make = (kind) => (kind === "sse" ? new SSEClientTransport(url, opts) : new StreamableHTTPClientTransport(url, opts));
		let transport = make(sse ? "sse" : "http");
		const body = async () => {
			try {
				await client.connect(transport);
			} catch (e) {
				// A Streamable HTTP server that is really an old SSE one answers the
				// POST 404/405: try SSE once before giving up.
				if (!sse && /\b40[45]\b/.test(e && e.message ? e.message : "")) {
					try {
						await client.close();
					} catch (x) { /* ignore */ }
					transport = make("sse");
					await client.connect(transport);
				} else
					throw e;
			}
			const info = client.getServerVersion && client.getServerVersion();
			const label = (info && info.name) || url.host;
			const slug = slugOf(label, idx);
			const listed = (await client.listTools()).tools || [];
			const tools = listed.map((t) => ({ name: t.name, exposed: "mcp_" + slug + "_" + t.name,
				description: (t.description || t.name) + " (MCP server " + label + ")", schema: cleanSchema(t.inputSchema) }));
			return { client, transport, label, tools };
		};
		// Bound the attempt: a server that keeps a cross-origin request open, or
		// an SDK retry, must not leave the row "connecting" for long. On timeout
		// classify it like a failed fetch (whyNoAnswer: CORS, nothing there, ...).
		let timer;
		try {
			return await Promise.race([body(), new Promise((_resolve, reject) => {
				timer = setTimeout(() => reject(new TypeError("the MCP server did not answer in time (network)")), CONNECT_TIMEOUT);
			})]);
		} catch (e) {
			// Fire and forget: closing a client whose connect is still pending can
			// itself block (it awaits that request), which would hang the row.
			Promise.resolve().then(() => client.close()).catch(() => {});
			throw e;
		} finally {
			clearTimeout(timer);
		}
	}

	// Connect the servers in `servers` (config list), closing ones no longer
	// there and (re)connecting new or changed ones. Resolves when all settle.
	async function sync(servers) {
		const want = new Map((servers || []).filter((s) => s && s.url).map((s) => [s.id, s]));
		for (const [id, c] of [...conns]) {
			const s = want.get(id);
			if (!s || JSON.stringify(s) !== JSON.stringify(c.server)) {
				if (c.client)
					try {
						await c.client.close();
					} catch (e) { /* ignore */ }
				conns.delete(id);
			}
		}
		let idx = 0;
		const jobs = [];
		for (const [id, server] of want) {
			idx++;
			// Already tracked with the same config (the loop above dropped any
			// whose config changed): leave it be. Re-running this for a settled
			// failure, or one still connecting, would flip the row back to
			// "connecting" every time another server is added. reconnect() is the
			// way to retry.
			if (conns.has(id))
				continue;
			conns.set(id, { server, state: "connecting", error: "", tools: null, label: safeHost(server.url) });
			report();
			const myIdx = idx;
			jobs.push((async () => {
				try {
					const c = await connectOne(server, myIdx);
					conns.set(id, { server, state: "connected", error: "", tools: c.tools, client: c.client, transport: c.transport,
						label: c.label });
					onNote("Connected to the MCP server " + c.label + ": " + c.tools.length +
						(c.tools.length === 1 ? " tool" : " tools") + (c.tools.length ? " (" + c.tools.map((t) => t.name).join(", ") + ")" : "") + ".");
				} catch (e) {
					const r = await failReason(server, e, fetchImpl);
					conns.set(id, { server, state: r.state, error: r.error, tools: null, label: safeHost(server.url) });
					onNote("The MCP server " + server.url + " could not be used: " + r.error);
				}
				report();
			})());
		}
		await Promise.all(jobs);
		report();
	}

	// The explicit "Reconnect" button: drop every server that is not currently
	// connected so a settled failure (or a stuck "connecting") is attempted
	// again, then sync. Connected servers are kept as they are.
	async function reconnect(servers) {
		for (const [id, c] of [...conns])
			if (c.state !== "connected")
				conns.delete(id);
		return sync(servers);
	}

	const connected = () => [...conns.values()].filter((c) => c.state === "connected");
	const find = (exposed) => {
		for (const c of connected())
			for (const t of c.tools)
				if (t.exposed === exposed)
					return { conn: c, tool: t };
		return null;
	};

	return {
		sync,
		reconnect,
		// The OpenAI tool specs for every connected server's tools.
		toolSpecs: () => connected().flatMap((c) => c.tools.map((t) => ({ type: "function",
			function: { name: t.exposed, description: t.description, parameters: t.schema } }))),
		isMcp: (name) => !!find(name),
		// Run one MCP tool call (chat.js runs it in place of runTool).
		async call(callObj) {
			const hit = find(callObj.name);
			if (!hit)
				return { ok: false, text: "error: no MCP tool " + callObj.name };
			let args;
			try {
				args = callObj.args && callObj.args.trim() ? JSON.parse(callObj.args) : {};
				if (!args || typeof args !== "object" || Array.isArray(args))
					throw new Error("not an object");
			} catch (e) {
				return { ok: false, text: "error: the arguments are not a JSON object (" + e.message + "): " + callObj.args.slice(0, 200) };
			}
			try {
				const res = await hit.conn.client.callTool({ name: hit.tool.name, arguments: args });
				const parts = Array.isArray(res.content) ? res.content : [];
				const text = parts.map((p) => (p && p.type === "text" ? p.text : p && p.type ? "[" + p.type + "]" : "")).join("\n").trim() ||
					JSON.stringify(res.content || res);
				return { ok: !res.isError, text: res.isError ? "the MCP tool reported an error: " + text : text };
			} catch (e) {
				return { ok: false, text: "error: the MCP server " + hit.conn.label + " failed to run " + hit.tool.name + ": " +
					(e && e.message ? e.message : String(e)) };
			}
		},
		// The auth header values, to hide from the model and the trace.
		secrets: () => [...conns.values()].map((c) => c.server.header && c.server.header.value).filter(Boolean),
	};
}

export { makeMcp, cleanSchema, slugOf };
