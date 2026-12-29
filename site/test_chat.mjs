// The AI chat's modules without a browser (C1): what is kept per service
// (chatpresets.js), the requests and their errors and the event-stream
// reader (chatapi.js, against a fake fetch), and the Markdown renderer
// (chatmd.js, with an h that writes HTML); C2: tool calls put together from
// the stream, the tools' schemas, the no-tools errors and the conversation
// as it is sent (chat.js apiMessages). The panel itself, a real server and
// CORS: the chat and chattools suites (tests/browser/chat.py, chattools.py).
// Usage: node site/test_chat.mjs
import assert from "node:assert/strict";
import { PRESETS, STORE_KEY, ROUND_CHOICES, DEFAULT_ROUNDS, cleanUrl, loadSettings, saveSettings, serviceOf, withService, missing } from "./chatpresets.js";
import { ChatError, headersFor, listModels, sseChoices, mergeCalls, streamChat, reasonOf } from "./chatapi.js";
import { mdRender, mdBlocks, safeHref } from "./chatmd.js";
import { apiMessages, MAX_ROUNDS } from "./chat.js";
import { toolSpecs, hideKeys, RESULT_MAX } from "./chattools.js";

class Mem {
	constructor(v = {}) {
		this.v = { ...v };
	}
	getItem(k) {
		return k in this.v ? this.v[k] : null;
	}
	setItem(k, x) {
		if (this.full)
			throw new Error("QuotaExceededError");
		this.v[k] = String(x);
	}
}

// ---- chatpresets.js ----
assert.deepEqual(PRESETS.map((p) => p.name), ["OpenRouter", "Refuseless", "OpenAI", "Anthropic", "Gemini (OpenAI-compatible)", "Groq",
	"Mistral", "DeepSeek", "xAI", "Together", "Custom URL"], "the presets the plan names, in its order");
for (const p of PRESETS)
	assert.ok(p.id === "custom" ? p.url === "" : /^https:\/\/[^/]+\/.*[^/]$/.test(p.url), p.id + ": an https base without a final /");
assert.equal(cleanUrl(" http://127.0.0.1:8080/v1/chat/completions/ "), "http://127.0.0.1:8080/v1");
assert.equal(cleanUrl("https://h/v1///"), "https://h/v1");
assert.equal(cleanUrl(null), "");

const fresh = loadSettings(new Mem());
assert.deepEqual(fresh, { preset: "openrouter", tools: true, rounds: 64, toolLog: "all", harness: "built-in", services: {}, mcp: [] },
	"nothing kept: OpenRouter, no service, tools on, 64 rounds, every tool call shown, built-in harness, no MCP servers");
// C3: the harness choice is one of the two, the built-in one by default.
const harnessOf = (v) => loadSettings(new Mem({ [STORE_KEY]: JSON.stringify({ harness: v, services: {} }) })).harness;
assert.deepEqual([harnessOf("ai-sdk"), harnessOf("built-in"), harnessOf("nope"), harnessOf(1), harnessOf(null)],
	["ai-sdk", "built-in", "built-in", "built-in", "built-in"], "harness: built-in or ai-sdk, else built-in");
// C3: the MCP servers kept, broken entries dropped, an auth header read.
const mcpKept = loadSettings(new Mem({ [STORE_KEY]: JSON.stringify({ services: {}, mcp: [
	{ id: "a", url: "https://host/mcp" }, { id: "b", url: "https://x/mcp", header: { name: "Authorization", value: "Bearer t" } },
	{ url: "" }, { nope: 1 }, "bad"] }) })).mcp;
assert.deepEqual(mcpKept, [{ id: "a", url: "https://host/mcp", header: null },
	{ id: "b", url: "https://x/mcp", header: { name: "Authorization", value: "Bearer t" } }],
	"MCP servers: good entries kept with their header, broken ones dropped");
assert.deepEqual(loadSettings(new Mem({ [STORE_KEY]: JSON.stringify({ services: {}, mcp: "nope" }) })).mcp, [],
	"a broken mcp value reads as no servers");
const roundsOf = (v) => loadSettings(new Mem({ [STORE_KEY]: JSON.stringify({ rounds: v, services: {} }) })).rounds;
assert.deepEqual([roundsOf(0), roundsOf(64), roundsOf(7), roundsOf("0"), roundsOf(null), roundsOf(-1)], [0, 64, 64, 64, 64, 64],
	"rounds: one of the choices (0: no limit), else 64");
assert.equal(loadSettings(new Mem({ [STORE_KEY]: JSON.stringify({ tools: false, services: {} }) })).tools, false, "tools off is kept");
assert.equal(loadSettings(new Mem({ [STORE_KEY]: JSON.stringify({ tools: "no", services: {} }) })).tools, true, "only false turns them off");
assert.deepEqual(loadSettings(new Mem({ [STORE_KEY]: "{not json" })), fresh, "broken JSON reads as nothing kept");
assert.deepEqual(loadSettings(new Mem({ [STORE_KEY]: JSON.stringify({ preset: "nope", services: { evil: { key: "k" }, groq: 5 } }) })),
	fresh, "unknown presets and services dropped");
let s = withService(fresh, "openrouter", { key: "or-key", model: "m1", url: "https://evil.example/v1" });
assert.equal(s.services.openrouter.url, "", "a preset's address is never kept (only Custom URL's)");
s = withService({ ...s, preset: "custom" }, "custom", { url: "http://127.0.0.1:9/v1/", key: "" });
const mem = new Mem();
assert.equal(saveSettings(mem, s), true);
const back = loadSettings(mem);
assert.deepEqual(back, s, "kept and read back as they were");
assert.equal(serviceOf(back).url, "http://127.0.0.1:9/v1", "the Custom URL cleaned for requests");
assert.equal(serviceOf(back).typed, "http://127.0.0.1:9/v1/", "and shown as typed");
assert.equal(serviceOf(back, "openrouter").key, "or-key", "each service keeps its own key");
assert.equal(serviceOf(back, "groq").key, "", "a service never set has no key");
assert.equal(serviceOf(back, "openrouter").url, "https://openrouter.ai/api/v1");
assert.equal(serviceOf(back, "openrouter").model, "m1");
assert.equal(serviceOf(fresh).model, "openrouter/auto", "OpenRouter's default model");
const full = new Mem();
full.full = true;
assert.equal(saveSettings(full, s), false, "a storage that refuses: false, no throw");
assert.match(missing(serviceOf(fresh)), /OpenRouter API key/);
assert.match(missing(serviceOf(withService(fresh, "groq", { key: "k" }), "groq")), /model/);
assert.equal(missing(serviceOf(withService(fresh, "groq", { key: "k", model: "x" }), "groq")), "");
assert.match(missing(serviceOf({ preset: "custom", services: {} })), /address/);
assert.match(missing(serviceOf(withService(fresh, "custom", { url: "ftp://x/v1", model: "m" }), "custom")), /https:\/\//);
assert.equal(missing(serviceOf(withService(fresh, "custom", { url: "http://localhost:1/v1", model: "m" }), "custom")), "",
	"Custom URL needs no key (a local server)");

// ---- chatapi.js ----
const anth = serviceOf(withService(fresh, "anthropic", { key: "sk-ant", model: "c" }), "anthropic");
assert.deepEqual(headersFor(anth, true), { "anthropic-version": "2023-06-01", "anthropic-dangerous-direct-browser-access": "true",
	Authorization: "Bearer sk-ant", "x-api-key": "sk-ant", "Content-Type": "application/json" });
const nokey = serviceOf(withService(fresh, "custom", { url: "http://h/v1", model: "m" }), "custom");
assert.deepEqual(headersFor(nokey), {}, "no key: no Authorization header");
assert.equal(reasonOf({ error: { message: "bad key" } }), "bad key");
assert.equal(reasonOf([{ error: { message: "gem" } }]), "gem");
assert.equal(reasonOf({ detail: "d" }), "d");
assert.equal(reasonOf("plain"), "plain");
assert.equal(reasonOf(null), "");

const enc = new TextEncoder();
function stream(chunks) {
	return new ReadableStream({
		start(c) {
			for (const x of chunks)
				c.enqueue(enc.encode(x));
			c.close();
		},
	});
}
const ev = (t) => "data: " + JSON.stringify({ choices: [{ delta: { content: t } }] }) + "\n\n";
async function all(gen) {
	const out = [];
	for await (const t of gen)
		out.push(t);
	return out;
}
const groq = serviceOf(withService(fresh, "groq", { key: "gk", model: "llama" }), "groq");
// A line cut across chunks, CRLF, a comment, an event: line, data that is not JSON, an empty delta, a role-only delta.
const whole = ev("Hel") + ": keep-alive\n\nevent: x\ndata: {oops\n\n" + 'data: {"choices":[{"delta":{"role":"assistant"}}]}\r\n\r\n' +
	ev("lo") + ev("") + ev(" **w**") + "data: [DONE]\n\n" + ev("after done");
const cuts = [];
for (let i = 0; i < whole.length; i += 7)
	cuts.push(whole.slice(i, i + 7));
const texts = async (gen) => (await all(gen)).map((c) => c.delta && c.delta.content).filter(Boolean);
assert.deepEqual(await texts(sseChoices(stream(cuts), groq)), ["Hel", "lo", " **w**"], "pieces in order, [DONE] ends");
assert.deepEqual(await texts(sseChoices(stream([ev("a"), ev("b").trimEnd()]), groq)), ["a", "b"], "a last line without a newline");
assert.equal((await all(sseChoices(stream(['data: {"choices":[]}\n\n', 'data: {"x":1}\n\n', ev("c")]), groq))).length, 1,
	"events without a choice are skipped");
await assert.rejects(all(sseChoices(stream([ev("a"), 'data: {"error":{"message":"overloaded"}}\n\n']), groq)),
	(e) => e instanceof ChatError && e.kind === "stream" && /Groq stopped the answer with an error: overloaded/.test(e.message));

// A fake fetch: records each call, answers with what the test gives.
function fake(answer) {
	const calls = [];
	const f = async (url, init) => {
		calls.push({ url, init });
		return typeof answer === "function" ? answer(url, init) : answer;
	};
	f.calls = calls;
	return f;
}
const json = (status, body, type = "application/json") => new Response(typeof body === "string" ? body : JSON.stringify(body),
	{ status, headers: { "content-type": type } });

let f = fake(json(200, { data: [{ id: "b" }, { id: "models/a" }, { id: "b" }, { name: "c" }, { x: 1 }] }));
assert.deepEqual(await listModels(groq, { fetchImpl: f }), ["a", "b", "c"], "ids sorted, models/ dropped, repeats once");
assert.equal(f.calls[0].url, "https://api.groq.com/openai/v1/models");
assert.equal(f.calls[0].init.headers.Authorization, "Bearer gk");
assert.deepEqual(await listModels(groq, { fetchImpl: fake(json(200, ["x", "y"])) }), ["x", "y"], "a bare list");
assert.deepEqual(await listModels(groq, { fetchImpl: fake(json(200, { models: [{ name: "models/g" }] })) }), ["g"]);
assert.deepEqual(await listModels(groq, { fetchImpl: fake(json(200, { other: 1 })) }), [], "no list: none");
await assert.rejects(listModels(groq, { fetchImpl: fake(json(200, "<html>", "text/html")) }), /not JSON/);

const cases = [
	[401, { error: { message: "Invalid key" } }, "auth", /Groq refused the API key \(401\)\. Check the key in Settings\. It said: "Invalid key"/],
	[403, { error: "forbidden here" }, "forbidden", /refused the request \(403\).*blocks requests from this network.*"forbidden here"/],
	[404, "no route", "http", /no such address or model \(404\).*"no route"/],
	[429, {}, "http", /too many requests or no credit left \(429\)/],
	[500, "", "http", /answered with an error \(500\)\.$/],
];
for (const [status, body, kind, re] of cases)
	await assert.rejects(listModels(groq, { fetchImpl: fake(json(status, body)) }),
		(e) => e instanceof ChatError && e.kind === kind && e.status === status && re.test(e.message), "status " + status);
const refu = serviceOf(withService(fresh, "refuseless", { key: "rk", model: "m" }), "refuseless");
await assert.rejects(listModels(refu, { fetchImpl: fake(json(403, {})) }), /data-center IP addresses/, "Refuseless's 403 hint");
await assert.rejects(listModels(groq, { fetchImpl: async () => { throw new TypeError("Failed to fetch"); } }),
	(e) => e.kind === "network" && /^No answer the page can read from api\.groq\.com\. Nothing answered there/.test(e.message));
// The second try (no-cors) is answered: the service is up, its answers are not for web pages.
let nth = 0;
await assert.rejects(listModels(groq, { fetchImpl: async (u, init) => { if (nth++ === 0) throw new TypeError("x"); return { init }; } }),
	(e) => e.kind === "network" && /The server answered, but it does not let web pages read its answers \(CORS\)\.$/.test(e.message));
const openai = serviceOf(withService(fresh, "openai", { key: "ok", model: "m" }), "openai");
await assert.rejects(listModels(openai, { fetchImpl: async () => { throw new TypeError("x"); } }), /OpenAI does not let a web page read/);
const abortErr = new DOMException("aborted", "AbortError");
await assert.rejects(listModels(groq, { fetchImpl: async () => { throw abortErr; } }), (e) => e === abortErr, "an abort stays one");
const badBody = new Response(new ReadableStream({ start(c) { c.error(new Error("cut")); } }), { status: 502 });
await assert.rejects(listModels(groq, { fetchImpl: fake(badBody) }), /\(502\)/, "an unreadable error body");

const got = [];
f = fake(new Response(stream([ev("Hi"), ev(" there"), "data: [DONE]\n\n"]), { headers: { "content-type": "text/event-stream; charset=utf-8" } }));
assert.deepEqual(await streamChat(groq, [{ role: "user", content: "q" }], { fetchImpl: f, onDelta: (t) => got.push(t) }),
	{ content: "Hi there", calls: [], usage: { prompt: 10, completion: 2, estimate: true } }, "no counts sent: an estimate (C2c)");
assert.deepEqual(got, ["Hi", " there"]);
assert.equal(f.calls[0].url, "https://api.groq.com/openai/v1/chat/completions");
assert.equal(f.calls[0].init.method, "POST");
assert.deepEqual(JSON.parse(f.calls[0].init.body), { model: "llama", messages: [{ role: "user", content: "q" }], stream: true,
	stream_options: { include_usage: true } });
assert.equal(f.calls[0].init.headers["Content-Type"], "application/json");
got.length = 0;
assert.equal((await streamChat(groq, [], { fetchImpl: fake(json(200, { choices: [{ message: { content: "whole" } }] })),
	onDelta: (t) => got.push(t) })).content, "whole", "a service that does not stream");
assert.deepEqual(got, ["whole"]);
await assert.rejects(streamChat(groq, [], { fetchImpl: fake(json(200, { choices: [] })) }), (e) => e.kind === "empty" && /empty answer/.test(e.message));
await assert.rejects(streamChat(groq, [], { fetchImpl: fake(json(200, "x", "text/plain")) }), (e) => e.kind === "empty");
await assert.rejects(streamChat(groq, [], { fetchImpl: fake(new Response(stream(["data: [DONE]\n\n"]),
	{ headers: { "content-type": "text/event-stream" } })) }), (e) => e.kind === "empty");

// ---- C2: tool calls ----
const merged = (pieces) => {
	const calls = [];
	for (const p of pieces)
		mergeCalls(calls, p);
	return calls.map(({ id, name, args }) => [id, name, args]);
};
assert.deepEqual(merged([[{ index: 0, id: "a", type: "function", function: { name: "click", arguments: "" } }],
	[{ index: 0, function: { arguments: '{"sel' } }], [{ index: 0, function: { arguments: 'ector":"#x"}' } }],
	[{ index: 1, id: "b", function: { name: "read_page", arguments: "{}" } }]]),
[["a", "click", '{"selector":"#x"}'], ["b", "read_page", "{}"]], "OpenAI: by index, arguments in pieces");
assert.deepEqual(merged([[{ id: "g1", function: { name: "click", arguments: "{}" } }], [{ id: "g2", function: { name: "open_tab",
	arguments: { tab: "memory" } } }]]), [["g1", "click", "{}"], ["g2", "open_tab", '{"tab":"memory"}']],
"Gemini: whole calls without an index; arguments as an object");
assert.deepEqual(merged([[{ index: 0, id: "z1", function: { name: "a", arguments: "{}" } }], [{ index: 0, id: "z2", function: { name: "b",
	arguments: "{}" } }]]), [["z1", "a", "{}"], ["z2", "b", "{}"]], "every call numbered 0: told apart by id");
assert.deepEqual(merged([[{ function: { name: "a", arguments: "{" } }], [{ function: { arguments: "}" } }], [{ function: { name: "b" } }],
	[null, 5]]), [["", "a", "{}"], ["", "b", ""]], "no index and no id: a new name starts a new call");
f = fake(new Response(stream(['data: {"choices":[{"delta":{"content":"Looking."}}]}\n\n',
	'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","type":"function","function":{"name":"click","arguments":"{}"}}]}}]}\n\n',
	'data: {"choices":[{"delta":{"tool_calls":[{"index":1,"type":"function","function":{"name":"run_js","arguments":"{}"}}]}}]}\n\n',
	"data: [DONE]\n\n"]), { headers: { "content-type": "text/event-stream" } }));
const tools = toolSpecs();
const withTools = await streamChat(groq, [], { fetchImpl: f, tools });
assert.equal(withTools.content, "Looking.");
assert.deepEqual(withTools.calls.map((c) => [c.name, /^c1$|^call_page_\d+$/.test(c.id)]), [["click", true], ["run_js", true]],
	"a call the service gave no id gets one");
assert.deepEqual(JSON.parse(f.calls[0].init.body).tools, tools, "the tools go with the request");
assert.deepEqual(tools.map((t) => t.function.name), ["read_page", "click", "type_text", "select", "run_js", "highlight", "present",
	"machine_state", "list_kernels", "select_kernel", "boot", "step", "pause", "resume", "find_symbol", "read_source", "grep_source",
	"list_edits", "edit_source", "revert_edit", "build_status", "rebuild_and_boot", "wait_for", "open_tab", "open_source",
	// C2b
	"run_to", "back_to", "breakpoints", "hot_patch", "snapshots", "read_memory", "memory_map", "build_log", "callers", "callees", "calls",
	"call_path", "select_call", "narrate", "present_path", "walkthrough",
	// C2d
	"page_map", "show_source", "show_memory", "show_call", "show_register", "show_row", "show_event"]);
const KEYS = new Set(["type", "description", "properties", "required", "enum", "items"]);
const plain = (s) => Object.keys(s).every((k) => KEYS.has(k)) && (s.type !== "object" || (Object.keys(s.properties || {}).length > 0 &&
	Object.values(s.properties).every(plain)));
for (const t of tools)
	assert.ok(t.type === "function" && /^[a-z_]{1,64}$/.test(t.function.name) && plain(t.function.parameters), t.function.name +
		": a schema in the subset Gemini takes");
for (const [status, said] of [[400, "registry.ollama.ai/library/x does not support tools"], [404, "No endpoints found that support tool use."],
	[422, "function calling is not enabled"]])
	await assert.rejects(streamChat(groq, [], { fetchImpl: fake(json(status, { error: { message: said } })), tools }),
		(e) => e.kind === "notools" && e.message.includes("does not take tool calls") && e.message.includes(said), "no tools: " + status);
await assert.rejects(streamChat(groq, [], { fetchImpl: fake(json(400, { error: { message: "does not support tools" } })) }),
	(e) => e.kind === "http", "a request without tools is not told about tools");
await assert.rejects(streamChat(groq, [], { fetchImpl: fake(json(401, { error: { message: "tools key" } })), tools }), (e) => e.kind === "auth");

// The conversation as it goes to the service: earlier questions cut at HISTORY from a question on, the
// last question whole; empty text left out; without tools no calls and no tool messages.
const turn = (k) => [{ role: "user", content: "q" + k }, { role: "assistant", content: "", calls: [{ id: "i" + k, name: "click", args: "" }] },
	{ role: "tool", callId: "i" + k, text: "r" + k }, { role: "assistant", content: "a" + k }];
const log = [...Array(12).keys()].flatMap(turn);
const sent = apiMessages(log, true);
assert.equal(sent[0].role, "user", "starts with a question");
assert.ok(sent.length <= 40 + 4 && sent.length > 36, "about HISTORY earlier messages and the last question: " + sent.length);
assert.deepEqual(sent.slice(-4), [{ role: "user", content: "q11" }, { role: "assistant", tool_calls: [{ id: "i11", type: "function",
	function: { name: "click", arguments: "{}" } }] }, { role: "tool", tool_call_id: "i11", content: "r11" }, { role: "assistant", content: "a11" }]);
const short = apiMessages([...Array(20).keys()].flatMap((k) => turn(k).slice(0, 3)), true);
assert.deepEqual([short.length, short[0].role, short[0].content], [42, "user", "q6"], "a cut at a tool message moves to the next question");
assert.deepEqual(apiMessages(turn(0), false), [{ role: "user", content: "q0" }, { role: "assistant", content: "a0" }], "without tools");
assert.equal(MAX_ROUNDS, 64);
assert.equal(DEFAULT_ROUNDS, MAX_ROUNDS, "the default rounds are the chat's limit");
assert.ok(ROUND_CHOICES.includes(DEFAULT_ROUNDS));
// "Go on" after a long question: the question it continues goes with it although HISTORY left it out.
const longTask = [{ role: "user", content: "Change the hello string and rebuild" }, ...[...Array(30).keys()].flatMap((k) => turn(k).slice(1, 3)),
	{ role: "note", content: "Stopped after 64 rounds" }, { role: "user", content: "go on" }];
const goOn = apiMessages(longTask, true);
assert.equal(goOn.at(-1).content, "(This goes on with my earlier question: Change the hello string and rebuild)\n\ngo on", "go on keeps the task");
assert.equal(apiMessages([...turn(0), { role: "user", content: "go on" }], true).at(-1).content, "go on",
	"the task still in the history is not repeated");
assert.equal(apiMessages([...longTask.slice(0, -1), { role: "user", content: "now something else" }], true).at(-1).content,
	"now something else", "a new question is its own task");
// Tool results: API keys hidden in every form, then cut at RESULT_MAX.
const key = "sk-or-v1-0123456789abcdef";
assert.equal(hideKeys(`a ${key} b ${btoa(key)} c ${[...key].reverse().join("")} d ${encodeURIComponent(key)} e`, [key, "", "short"]),
	"a [an API key, hidden from the model] b [an API key, hidden from the model] c [an API key, hidden from the model] d " +
	"[an API key, hidden from the model] e");
assert.equal(RESULT_MAX, 8000);

// ---- chatmd.js ----
const VOID = new Set(["br", "hr"]);
function h(type, props, ...kids) {
	const attrs = Object.entries(props || {}).filter(([k, v]) => k !== "key" && v !== undefined)
		.map(([k, v]) => " " + (k === "className" ? "class" : k) + '="' + v + '"').join("");
	const inner = kids.flat().map((k) => (typeof k === "string" ? k.replace(/&/g, "&amp;").replace(/</g, "&lt;") : k.html)).join("");
	return { html: VOID.has(type) ? "<" + type + attrs + ">" : "<" + type + attrs + ">" + inner + "</" + type + ">" };
}
const md = (t) => mdRender(t, h).map((e) => e.html).join("");
assert.equal(md("Hello **bold** and *it* and _it2_ and ~~old~~ and `a<b`"),
	"<p>Hello <strong>bold</strong> and <em>it</em> and <em>it2</em> and <del>old</del> and <code>a&lt;b</code></p>");
assert.equal(md("line one\nline two\n\nnext"), "<p>line one<br>line two</p><p>next</p>", "a newline is a line break");
assert.equal(md("# Title\n### Small"), "<h3>Title</h3><h5>Small</h5>", "headings two levels down (the panel's own title is above)");
assert.equal(md("```c\nint x = 1 < 2;\n\n**not bold**\n```\nafter"),
	'<pre class="chatcode"><code data-lang="c">int x = 1 &lt; 2;\n\n**not bold**</code></pre><p>after</p>');
assert.equal(md("```\nstill streaming"), '<pre class="chatcode"><code>still streaming</code></pre>', "an unclosed fence runs to the end");
assert.equal(md("- one\n- **two**\n  more\n* other"), "<ul><li>one</li><li><strong>two</strong><br>more</li><li>other</li></ul>");
assert.equal(md("3. c\n4. d"), '<ol start="3"><li>c</li><li>d</li></ol>');
assert.equal(md("1. a\n- b"), "<ol><li>a</li></ol><ul><li>b</li></ul>", "a list of the other kind starts a new list");
assert.equal(md("text\n- item"), "<p>text</p><ul><li>item</li></ul>");
assert.equal(md("> quoted *x*\n> more"), "<blockquote><p>quoted <em>x</em><br>more</p></blockquote>");
assert.equal(md("a\n---\nb"), "<p>a</p><hr><p>b</p>");
assert.equal(md("| A | B |\n|---|:-:|\n| 1 | `x` |\n| 2 |\n\nafter"),
	'<div class="chattable"><table><thead><tr><th>A</th><th>B</th></tr></thead><tbody><tr><td>1</td><td><code>x</code></td></tr>' +
	"<tr><td>2</td><td></td></tr></tbody></table></div><p>after</p>");
assert.equal(md("a | b without a separator"), "<p>a | b without a separator</p>");
assert.equal(md("[site](https://d33.pl/x) and https://example.com/a_b."),
	'<p><a href="https://d33.pl/x" target="_blank" rel="noopener noreferrer">site</a> and ' +
	'<a href="https://example.com/a_b" target="_blank" rel="noopener noreferrer">https://example.com/a_b</a>.</p>');
assert.equal(md("[x](javascript:alert(1)) [y](mailto:a@b.c)"),
	'<p>[x](javascript:alert(1)) <a href="mailto:a@b.c" target="_blank" rel="noopener noreferrer">y</a></p>', "only http(s) and mailto links");
assert.equal(md("<img src=x onerror=alert(1)> & <b>"), "<p>&lt;img src=x onerror=alert(1)> &amp; &lt;b></p>", "markup stays text");
assert.equal(md("snake_case_name and 2*3*4"), "<p>snake_case_name and 2*3*4</p>", "no italics inside words or between digits");
assert.equal(md("``a ` b``"), "<p><code>a ` b</code></p>");
assert.equal(md(""), "");
assert.equal(safeHref("JAVASCRIPT:x"), null);
assert.equal(mdBlocks("x\r\ny").length, 1, "CRLF");

console.log("test_chat.mjs: presets and storage, requests, errors, the event-stream reader, tool calls, the conversation sent " +
	"and the Markdown renderer pass");
