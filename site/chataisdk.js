// The AI chat's other harness (C3 experiment): the same OpenAI-compatible tool
// loop as the built-in one (chat.js rounds()), but run by the Vercel AI SDK
// instead of by hand. The operator asked to try an existing browser-capable JS
// agent harness; this is it, behind Settings' "Harness: Built-in | AI SDK"
// (chatpresets.js), the built-in one the default (README.md, "AI chat: harness").
//
// No proxy or backend of ours (the operator's rule): the SDK runs entirely in
// the browser. ai + @ai-sdk/openai-compatible are bundled for the browser in
// chatvendor/aisdk.min.js (site/gen-chatvendor.mjs, THIRD_PARTY.md), imported
// only when this harness is picked, never at boot. The provider talks straight
// to the chosen service (chatpresets.js) with our own headers (chatapi.js
// headersFor: the key as a bearer token, a preset's own header and extras).
//
// The page's tools, the MCP servers' tools and the plan tool are given to the
// SDK as thin wrappers (tool({ ... execute })) over the same code the built-in
// harness runs (chat.js onTool: chattools runTool, chatmcp, the plan), so
// presets, settings, error hints, streaming, Stop, MCP and the chat's secret
// guard (key redaction + the result cut) all stay the same. The SDK runs the
// multi-step loop (stopWhen: stepCountIs(the round limit)); its stream is
// mapped back to the conversation through the same hooks chat.js uses.

import { withV } from "./util.js";
import { ChatError, httpError, headersFor } from "./chatapi.js";
import { whyNoAnswer } from "./chatnet.js";

let vendor = null;
// The AI SDK bundle, loaded on first use (and kept).
function loadVendor() {
	if (!vendor)
		vendor = import(withV("./chatvendor/aisdk.min.js"));
	return vendor;
}

// The service's error body, parsed if it is JSON (the SDK keeps the raw text).
function parseBody(text) {
	try {
		return typeof text === "string" && text ? JSON.parse(text) : null;
	} catch (e) {
		return text;
	}
}

// Map an AI SDK error to the chat's own ChatError, so the hints match the
// built-in harness (chatapi.js). tools: the request carried tools (the
// "no tool calls" hint). An HTTP answer (a numeric statusCode) goes through
// httpError; a rejected fetch (no answer the page can read) through
// whyNoAnswer; anything else keeps its message as a stream error. An abort is
// handled by the caller (it never reaches here).
async function mapError(e, svc, tools, fetchImpl, signal) {
	if (e && typeof e.statusCode === "number")
		return httpError(svc, e.statusCode, parseBody(e.responseBody), tools);
	const msg = e && e.message ? e.message : String(e);
	if ((e && e.name === "TypeError") || /fetch|network|load failed|cors|failed to fetch/i.test(msg))
		return new ChatError(await whyNoAnswer(svc, { fetchImpl, signal }), "network");
	return new ChatError(svc.preset.name + " stopped the answer with an error: " + msg, "stream");
}

// The conversation as the SDK takes it (ModelMessages) from the wire messages
// the chat builds (chat.js apiMessages: OpenAI's shape). The SDK turns these
// back into exactly that wire shape for the request, so nothing is lost.
// A system message (apiMessages never puts one here; system is passed on its
// own) falls through and is left out.
function toModelMessages(wire) {
	const out = [];
	for (const m of wire) {
		if (m.role === "user")
			out.push({ role: "user", content: String(m.content || "") });
		else if (m.role === "assistant") {
			const parts = [];
			if (m.content)
				parts.push({ type: "text", text: String(m.content) });
			for (const c of m.tool_calls || []) {
				let input = {};
				try {
					input = c.function && c.function.arguments ? JSON.parse(c.function.arguments) : {};
				} catch (e) {
					input = {};
				}
				parts.push({ type: "tool-call", toolCallId: c.id, toolName: c.function.name, input });
			}
			out.push({ role: "assistant", content: parts.length ? parts : String(m.content || "") });
		} else if (m.role === "tool")
			out.push({ role: "tool", content: [{ type: "tool-result", toolCallId: m.tool_call_id,
				toolName: m.name || "tool", output: { type: "text", value: String(m.content || "") } }] });
	}
	return out;
}

let seq = 0;

// Run one question's whole tool loop with the AI SDK. Resolves when the model
// answers without calling tools (or the round limit is reached); throws a
// ChatError the chat shows, or an AbortError after a Stop. The hooks mutate the
// conversation the way chat.js's built-in loop does:
//   stepStart(round)   a new model turn is starting
//   text(chunk)        a piece of the answer's text
//   toolCall(call)     the model called a tool ({ id, name, args: JSON string })
//   toolResult(call,r) the call's result ({ ok, text, block })
//   usage(u)           one request's token counts ({ prompt, completion, estimate })
//   capHit()           the round limit stopped the loop with tools still wanted
// onTool(call) runs the call and returns { ok, text, block } (the same code the
// built-in harness runs); its text is what the model sees.
async function aiSdkTurn({ svc, system, wire, toolDefs, onTool, hooks, limit, signal, fetchImpl, net = {} }) {
	const { streamText, tool, jsonSchema, stepCountIs, createOpenAICompatible } = await loadVendor();
	const tools = !!(toolDefs && toolDefs.length);
	const sdkTools = {};
	for (const d of toolDefs || []) {
		sdkTools[d.name] = tool({
			description: d.description || d.name,
			inputSchema: jsonSchema(d.parameters && typeof d.parameters === "object" && d.parameters.type ?
				d.parameters : { type: "object", properties: {} }),
			execute: async (input, opts) => {
				const call = { id: (opts && opts.toolCallId) || "call_aisdk_" + ++seq, name: d.name,
					args: JSON.stringify(input == null ? {} : input) };
				hooks.toolCall(call);
				const r = await onTool(call);
				hooks.toolResult(call, r);
				// The model sees the result text (an error result too, as the built-in
				// harness sends it); never an empty string (the API refuses one).
				return r.text || "(nothing)";
			},
		});
	}

	// stream_options.include_usage, so the service sends token counts (the mock
	// and most services take it); a service that refuses it (a 400/422 naming it)
	// is retried without it, as the built-in harness does.
	const run = async (includeUsage) => {
		const provider = createOpenAICompatible({ name: svc.preset.name || "service", baseURL: svc.url,
			headers: headersFor(svc), fetch: fetchImpl, includeUsage });
		return streamText({ model: provider.chatModel(svc.model), system, messages: toModelMessages(wire),
			tools: tools ? sdkTools : undefined, stopWhen: stepCountIs(limit > 0 ? limit : 1e9),
			abortSignal: signal, maxRetries: 2 });
	};
	let round = 0, produced = false, lastFinish = "";
	const errors = [];
	const consume = async (res) => {
		for await (const part of res.fullStream) {
			if (part.type === "start-step")
				hooks.stepStart(++round);
			else if (part.type === "text-delta") {
				if (part.text) {
					produced = true;
					hooks.text(part.text);
				}
			} else if (part.type === "tool-call" || part.type === "tool-result")
				produced = true; // the tool wrappers already drove the hooks
			else if (part.type === "finish-step") {
				lastFinish = part.finishReason || "";
				const u = part.usage || {};
				hooks.usage({ prompt: u.inputTokens || 0, completion: u.outputTokens || 0,
					estimate: typeof u.inputTokens !== "number" });
			} else if (part.type === "error")
				errors.push(part.error);
		}
	};
	// One attempt: start the stream (streamText never rejects here; its errors
	// come as stream parts) and read it. The result's own promises are swallowed
	// so they never reject unheard; a reject mid-stream (a dropped connection) is
	// kept in errors and surfaced below.
	const attempt = async (includeUsage) => {
		const res = await run(includeUsage);
		res.text.catch(() => {});
		res.totalUsage.catch(() => {});
		res.finishReason.catch(() => {});
		try {
			await consume(res);
		} catch (e) {
			errors.push(e);
		}
	};
	await attempt(true);

	// A 400/422 that names stream_options: retry once without include_usage (the
	// built-in harness does the same), reusing the same path.
	const soFault = () => errors.find((e) => e && typeof e.statusCode === "number" && (e.statusCode === 400 || e.statusCode === 422) &&
		/stream_options|include_usage/i.test((e.responseBody || e.message || "") + ""));
	if (!produced && !(signal && signal.aborted) && soFault()) {
		errors.length = 0;
		await attempt(false);
	}

	if (signal && signal.aborted || errors.some((e) => e && (e.name === "AbortError" || e.name === "TimeoutError")))
		throw new DOMException("stopped", "AbortError");
	// Nothing came and something broke: surface it (an HTTP answer first, then a
	// network failure). A benign mid-stream parse error with text still produced
	// is ignored (the built-in harness skips such lines too).
	if (!produced && errors.length) {
		const http = errors.find((e) => e && typeof e.statusCode === "number");
		throw await mapError(http || errors[0], svc, tools, fetchImpl, signal);
	}
	if (limit > 0 && lastFinish === "tool-calls")
		hooks.capHit();
}

export { aiSdkTurn, toModelMessages, mapError };
