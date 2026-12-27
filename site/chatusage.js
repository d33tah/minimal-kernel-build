// The AI chat's counts (C2c): tokens and time. Nothing here touches the
// page or the network, so test_chatux.mjs runs it in Node with its own
// clock.
//
// Tokens: a service that streams says how many it counted when asked
// (stream_options.include_usage: a last event with "usage" and no choice;
// Groq also as x_groq.usage), one that answers with one JSON body says it
// there. A service that says nothing gets an estimate (about 4 characters
// a token), which the chat marks as one.

const num = (x) => (typeof x === "number" && isFinite(x) && x >= 0 ? Math.round(x) : null);

// { prompt, completion } from an event or answer body that has a usage
// field (OpenAI's prompt_tokens/completion_tokens, or input_tokens/
// output_tokens), or null.
function usageOf(j) {
	const u = j && typeof j === "object" ? j.usage || (j.x_groq && j.x_groq.usage) : null;
	if (!u || typeof u !== "object")
		return null;
	const prompt = num(u.prompt_tokens) ?? num(u.input_tokens), completion = num(u.completion_tokens) ?? num(u.output_tokens);
	return prompt === null && completion === null ? null : { prompt: prompt || 0, completion: completion || 0 };
}

const CHARS_PER_TOKEN = 4;

// An estimate for a request that got no usage: its messages and tools as
// sent, and the answer's text and calls.
function estimate(messages, tools, content, calls) {
	const sent = JSON.stringify(messages || []).length + (tools ? JSON.stringify(tools).length : 0);
	const got = String(content || "").length + (calls || []).reduce((n, c) => n + (c.name || "").length + (c.args || "").length, 0);
	return { prompt: Math.ceil(sent / CHARS_PER_TOKEN), completion: Math.ceil(got / CHARS_PER_TOKEN), estimate: true };
}

const ZERO = { prompt: 0, completion: 0, requests: 0, estimate: false };

// a + one request's usage (or another sum); estimate when any part was.
function addUsage(a, u) {
	if (!u)
		return a;
	return { prompt: a.prompt + (u.prompt || 0), completion: a.completion + (u.completion || 0), requests: a.requests + (u.requests || 1),
		estimate: a.estimate || !!u.estimate };
}

const grouped = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");

// "1,234 in, 56 out tokens", with "about" before an estimate.
function usageText(u) {
	return (u.estimate ? "about " : "") + grouped(u.prompt) + " in, " + grouped(u.completion) + " out tokens";
}

// m:ss (h:mm:ss from an hour on) of a time in milliseconds.
function clockText(ms) {
	const s = Math.max(0, Math.floor(ms / 1000)), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, ss = String(s % 60).padStart(2, "0");
	return h ? h + ":" + String(m).padStart(2, "0") + ":" + ss : m + ":" + ss;
}

// What the chat is doing, in words: run is the store's run ({ since,
// phase, tool, round, calls, usage }), now the clock's time. The phase
// alone is what a screen reader hears (statusPhase); the time is for the
// eye and changes every second.
const PHASES = { wait: "Waiting for the answer", write: "Writing the answer", tool: "Running", retry: "Trying again" };
function statusPhase(run) {
	return run.phase === "tool" ? PHASES.tool + " " + run.tool : PHASES[run.phase] || PHASES.wait;
}
function statusText(run, now) {
	const parts = [statusPhase(run), clockText(now - run.since)];
	if (run.round > 1 || run.calls)
		parts.push("round " + run.round + ", " + run.calls + (run.calls === 1 ? " tool call" : " tool calls"));
	if (run.usage && run.usage.requests)
		parts.push(usageText(run.usage) + " so far");
	return parts.join(" \u00b7 ");
}

export { usageOf, estimate, ZERO, addUsage, usageText, clockText, statusPhase, statusText, CHARS_PER_TOKEN };
