// The AI chat's C2c modules without a browser: token counts and the status
// line on a fake clock (chatusage.js), the trace (chattrace.js), which
// errors are sent again and the refused stream_options (chatapi.js), the
// Settings summary (chatsettings.js) and each answer's sums (chatview.js).
// The panel itself: suite chatux (tests/browser/chatux.py, chatuxb.py).
// Usage: node site/test_chatux.mjs
import assert from "node:assert/strict";
import { usageOf, estimate, ZERO, addUsage, usageText, clockText, statusPhase, statusText } from "./chatusage.js";
import { traceOf, traceName, FORMAT } from "./chattrace.js";
import { ChatError, streamChat, transient, plainStream } from "./chatapi.js";
import { serviceOf, withService, loadSettings } from "./chatpresets.js";
import { savedText } from "./chatsettings.js";
import { answerSums } from "./chatview.js";

class Mem {
	getItem() {
		return null;
	}
}

// ---- chatusage.js ----
assert.deepEqual(usageOf({ choices: [], usage: { prompt_tokens: 12, completion_tokens: 3, total_tokens: 15 } }), { prompt: 12, completion: 3 });
assert.deepEqual(usageOf({ x_groq: { usage: { prompt_tokens: 5, completion_tokens: 1 } } }), { prompt: 5, completion: 1 }, "Groq's place");
assert.deepEqual(usageOf({ usage: { input_tokens: 7, output_tokens: 2 } }), { prompt: 7, completion: 2 }, "input/output names");
assert.deepEqual(usageOf({ usage: { completion_tokens: 4 } }), { prompt: 0, completion: 4 });
for (const x of [null, "x", {}, { usage: null }, { usage: { prompt_tokens: -1, completion_tokens: "3" } }, { usage: 5 }])
	assert.equal(usageOf(x), null, JSON.stringify(x));
assert.deepEqual(estimate([{ role: "user", content: "hello" }], null, "a reply", []), { prompt: 9, completion: 2, estimate: true });
assert.deepEqual(estimate(null, [{ t: 1 }], "", [{ name: "run_js", args: "{}" }]), { prompt: 3, completion: 2, estimate: true });
let u = addUsage(ZERO, { prompt: 1000, completion: 50 });
u = addUsage(u, null);
u = addUsage(u, { prompt: 234, completion: 6, estimate: true });
assert.deepEqual(u, { prompt: 1234, completion: 56, requests: 2, estimate: true });
assert.deepEqual(addUsage(u, u).requests, 4, "a sum added counts its requests");
assert.equal(usageText(u), "about 1,234 in, 56 out tokens");
assert.equal(usageText({ prompt: 1234567, completion: 0 }), "1,234,567 in, 0 out tokens");
assert.deepEqual([0, 999, 1000, 59999, 60000, 754000, 3600000, 3725000, -5].map(clockText),
	["0:00", "0:00", "0:01", "0:59", "1:00", "12:34", "1:00:00", "1:02:05", "0:00"]);
// The status line on a fake clock: what it says 0, 12 and 75 seconds after the question.
const t0 = 1_800_000_000_000, run = { since: t0, phase: "wait", tool: "", round: 1, calls: 0, usage: { ...ZERO } };
assert.equal(statusText(run, t0), "Waiting for the answer \u00b7 0:00");
assert.equal(statusText(run, t0 + 12_400), "Waiting for the answer \u00b7 0:12");
const later = { ...run, phase: "tool", tool: "run_js", round: 2, calls: 1, usage: { prompt: 2040, completion: 20, requests: 1, estimate: false } };
assert.equal(statusText(later, t0 + 75_000), "Running run_js \u00b7 1:15 \u00b7 round 2, 1 tool call \u00b7 2,040 in, 20 out tokens so far");
assert.equal(statusText({ ...later, phase: "write", calls: 3 }, t0 + 75_000).split(" \u00b7 ")[2], "round 2, 3 tool calls");
assert.deepEqual(["wait", "write", "retry", "tool", "?"].map((phase) => statusPhase({ phase, tool: "click" })),
	["Waiting for the answer", "Writing the answer", "Trying again", "Running click", "Waiting for the answer"], "the phase: no digits to announce");

// ---- chatapi.js: what is sent again, the counts, a refused stream_options ----
assert.deepEqual([new ChatError("x", "network"), new ChatError("x", "stream"), new ChatError("x", "http", 500), new ChatError("x", "http", 502),
	new ChatError("x", "http", 408)].map(transient), [true, true, true, true, true]);
assert.deepEqual([new ChatError("x", "auth", 401), new ChatError("x", "forbidden", 403), new ChatError("x", "http", 404), new ChatError("x", "http", 429),
	new ChatError("x", "notools", 400), new ChatError("x", "empty"), null, new Error("x")].map(transient), [false, false, false, false, false, false, false, false]);
const enc = new TextEncoder();
const sse = (events) => new Response(new ReadableStream({ start(c) {
	for (const e of events)
		c.enqueue(enc.encode("data: " + JSON.stringify(e) + "\n\n"));
	c.enqueue(enc.encode("data: [DONE]\n\n"));
	c.close();
} }), { headers: { "content-type": "text/event-stream" } });
function fake(...answers) {
	const f = async (url, init) => {
		f.calls.push(JSON.parse(init.body));
		return answers.shift();
	};
	f.calls = [];
	return f;
}
const custom = serviceOf(withService({ ...loadSettings(new Mem()), preset: "custom" }, "custom", { url: "http://h/v1", model: "m" }));
let f = fake(sse([{ choices: [{ delta: { content: "Hi" } }] }, { choices: [], usage: { prompt_tokens: 11, completion_tokens: 2 } }]));
assert.deepEqual((await streamChat(custom, [], { fetchImpl: f })).usage, { prompt: 11, completion: 2, estimate: false }, "the counts sent");
f = fake(new Response(JSON.stringify({ choices: [{ message: { content: "whole" } }], usage: { prompt_tokens: 3, completion_tokens: 1 } }),
	{ headers: { "content-type": "application/json" } }));
assert.deepEqual((await streamChat(custom, [], { fetchImpl: f })).usage, { prompt: 3, completion: 1, estimate: false }, "one JSON answer's counts");
const refuse = (status) => new Response(JSON.stringify({ error: { message: "Unrecognized request argument supplied: stream_options" } }), { status });
f = fake(refuse(400), sse([{ choices: [{ delta: { content: "ok" } }] }]), sse([{ choices: [{ delta: { content: "again" } }] }]));
assert.equal((await streamChat(custom, [], { fetchImpl: f })).content, "ok");
assert.equal((await streamChat(custom, [], { fetchImpl: f })).content, "again");
assert.deepEqual(f.calls.map((b) => "stream_options" in b), [true, false, false], "refused once: asked again without, then never with");
assert.ok(plainStream.has("http://h/v1"));
const other = serviceOf(withService({ ...loadSettings(new Mem()), preset: "custom" }, "custom", { url: "http://h2/v1", model: "m" }));
f = fake(new Response(JSON.stringify({ error: { message: "bad model" } }), { status: 400 }));
await assert.rejects(streamChat(other, [], { fetchImpl: f }), (e) => e.status === 400 && f.calls.length === 1, "another 400 is not sent again");
f = fake(refuse(422), sse([{ choices: [{ delta: { content: "ok" } }] }]));
assert.equal((await streamChat(other, [], { fetchImpl: f })).content, "ok", "a 422 naming it too");

// ---- chattrace.js ----
const key = "sk-trace-0123456789";
const svc = serviceOf(withService({ ...loadSettings(new Mem()), preset: "custom" }, "custom", { url: "http://h/v1", model: "m1", key }));
const log = [
	{ id: 1, role: "user", content: "q with " + key, t: t0 },
	{ id: 2, role: "assistant", content: "", calls: [{ id: "c1", name: "run_js", args: "{\"code\":\"1\"}" }], usage: { prompt: 10, completion: 2,
		estimate: false }, t: t0 + 1, end: t0 + 900 },
	{ id: 3, role: "tool", callId: "c1", name: "run_js", args: "{\"code\":\"1\"}", status: "ok", text: "1", t: t0 + 901, end: t0 + 950 },
	{ id: 4, role: "present", title: "T", markdown: "**m**", t: t0 + 951 },
	{ id: 5, role: "assistant", content: "done", usage: { prompt: 20, completion: 3, estimate: true }, t: t0 + 960, end: t0 + 1200, stopped: true },
	{ id: 6, role: "error", content: "oops", retry: true, t: t0 + 1300 },
];
const tr = traceOf({ log, svc, settings: { tools: true, rounds: 64, toolLog: "line" }, keys: [key], page: { url: "http://x/" }, now: t0 + 2000 });
const text = JSON.stringify(tr);
assert.ok(!text.includes(key), "no key in the trace");
assert.ok(!("key" in tr.service));
assert.equal(tr.format, FORMAT);
assert.equal(tr.saved, new Date(t0 + 2000).toISOString());
assert.deepEqual(tr.service, { preset: "custom", name: "Custom URL", url: "http://h/v1", model: "m1" });
assert.deepEqual(tr.settings, { tools: true, rounds: 64, tool_log: "line" });
assert.deepEqual(tr.usage, { prompt_tokens: 30, completion_tokens: 5, requests: 2, estimate: true });
assert.deepEqual(tr.messages.map((m) => m.role), ["user", "assistant", "tool", "present", "assistant", "error"]);
assert.equal(tr.messages[0].content, "q with [an API key, hidden from the model]");
assert.deepEqual(tr.messages[1].tool_calls, [{ id: "c1", name: "run_js", arguments: "{\"code\":\"1\"}" }]);
assert.equal(tr.messages[1].ms, 899);
assert.deepEqual(tr.messages[2], { role: "tool", at: new Date(t0 + 901).toISOString(), ms: 49, call_id: "c1", name: "run_js",
	arguments: "{\"code\":\"1\"}", status: "ok", result: "1" });
assert.deepEqual(tr.messages[3], { role: "present", at: new Date(t0 + 951).toISOString(), title: "T", markdown: "**m**", html: "" });
assert.equal(tr.messages[4].stopped, true);
assert.deepEqual(tr.messages[4].usage, { prompt_tokens: 20, completion_tokens: 3, estimate: true });
assert.equal(traceOf({ log: [{ role: "note", content: "n" }], svc, settings: {}, keys: [] }).messages[0].at, null, "a message without a time");
assert.match(traceName(new Date(2026, 11, 27, 9, 5, 7).getTime()), /^chat-trace-20261227-090507\.json$/);

// ---- chatsettings.js: the summary ----
assert.deepEqual(savedText(svc, { tools: true }, true, 3), ["Saved in this browser: Custom URL, model m1, API key saved, page tools on.",
	"Your conversation (3 messages) is kept: Back returns to it."]);
const bare = serviceOf(loadSettings(new Mem()));
assert.deepEqual(savedText(bare, { tools: false }, false, 1), ["Kept until the page is closed (this browser does not let the page save them): " +
	"OpenRouter, model openrouter/auto, no API key yet, page tools off.", "Your conversation (1 message) is kept: Back returns to it."]);
const nomodel = serviceOf(withService({ ...loadSettings(new Mem()), preset: "custom" }, "custom", { url: "http://h/v1" }));
assert.deepEqual(savedText(nomodel, { tools: true }, true, 0), ["Saved in this browser: Custom URL, no model yet, no API key, page tools on.", ""]);

// ---- chatview.js: each question's sums ----
const q = (id, injected) => ({ id, role: "user", content: "q", injected });
const a = (id, content, usage) => ({ id, role: "assistant", content, usage });
const sums = answerSums([q(1), a(2, "", { prompt: 1, completion: 1 }), { id: 3, role: "tool" }, q(4, true), a(5, "x", { prompt: 2, completion: 2 }),
	q(6), a(7, "y", { prompt: 5, completion: 1 }), q(8), a(9, "", null)], false);
assert.deepEqual([...sums.keys()], [5, 7], "an answer with text ends its question (a question sent while it worked is part of it)");
assert.deepEqual(sums.get(5), { usage: { prompt: 3, completion: 3, requests: 2, estimate: false }, calls: 1 });
assert.equal(answerSums([q(1), a(2, "partial", { prompt: 1, completion: 1 })], true).size, 0, "nothing while the last question runs");

console.log("test_chatux.mjs: token counts, the status line on a fake clock, retries, stream_options, the trace, the Settings summary pass");
