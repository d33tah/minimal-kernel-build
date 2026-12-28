// The AI chat's counts (C2c): tokens and time. Nothing here touches the
// page or the network, so test_chatux.mjs runs it in Node with its own
// clock.
//
// Tokens: a service that streams says how many it counted when asked
// (stream_options.include_usage: a last event with "usage" and no choice),
// one that answers with one JSON body says it there. A service that says
// nothing gets an estimate (about 4 characters a token), which the chat
// marks as one.

// { prompt, completion } from an event or answer body with OpenAI's usage
// field (prompt_tokens, completion_tokens), or null.
function usageOf(j) {
	const u = j && j.usage;
	return u && typeof u.prompt_tokens === "number" && typeof u.completion_tokens === "number" ?
		{ prompt: u.prompt_tokens, completion: u.completion_tokens } : null;
}

const CHARS_PER_TOKEN = 4;

// An estimate for a request that got no usage: its messages and tools as
// sent, and the answer's text and calls (chatapi.js: text, and calls with
// a name and arguments as text).
function estimate(messages, tools, content, calls) {
	const sent = JSON.stringify([messages, tools]).length;
	const got = content.length + calls.reduce((n, c) => n + c.name.length + c.args.length, 0);
	return { prompt: Math.ceil(sent / CHARS_PER_TOKEN), completion: Math.ceil(got / CHARS_PER_TOKEN), estimate: true };
}

const ZERO = { prompt: 0, completion: 0, requests: 0, estimate: false };

// a + one request's usage (or another sum); estimate when any part was.
function addUsage(a, u) {
	if (!u)
		return a;
	return { prompt: a.prompt + u.prompt, completion: a.completion + u.completion, requests: a.requests + (u.requests || 1),
		estimate: a.estimate || !!u.estimate };
}

const grouped = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");

// "1,234 in, 56 out tokens", with "about" before an estimate.
function usageText(u) {
	return (u.estimate ? "about " : "") + grouped(u.prompt) + " in, " + grouped(u.completion) + " out tokens";
}

// m:ss of a time in milliseconds (minutes past 59 go on: 75:00).
function clockText(ms) {
	const s = Math.max(0, Math.floor(ms / 1000));
	return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
}

// What the chat is doing, in words: run is the store's run ({ since,
// phase, tool, round, calls, usage }), now the clock's time. The phase
// alone is what a screen reader hears (statusPhase); the time is for the
// eye and changes every second.
const PHASES = { wait: "Waiting for the answer", write: "Writing the answer", tool: "Running", retry: "Trying again" };
function statusPhase(run) {
	return run.phase === "tool" ? PHASES.tool + " " + run.tool : PHASES[run.phase];
}
function statusText(run, now) {
	const parts = [statusPhase(run), clockText(now - run.since)];
	if (run.round > 1 || run.calls)
		parts.push("round " + run.round + ", " + run.calls + (run.calls === 1 ? " tool call" : " tool calls"));
	if (run.usage && run.usage.requests)
		parts.push(usageText(run.usage) + " so far");
	if (run.last)
		parts.push("last request " + grouped(run.last) + " in");
	return parts.join(" \u00b7 ");
}

// The input of the conversation's last request (C2d item 9c: what each
// request costs as the history grows): "last request 12,345 in", or "".
function lastText(log) {
	const m = [...log].reverse().find((x) => x.usage);
	return m ? "last request " + (m.usage.estimate ? "about " : "") + grouped(m.usage.prompt) + " in" : "";
}

export { usageOf, estimate, ZERO, addUsage, usageText, clockText, statusPhase, statusText, lastText, CHARS_PER_TOKEN };
