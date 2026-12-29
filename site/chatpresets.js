// The AI chat's services (C1): an OpenAI-compatible endpoint per preset, and
// what the page remembers of each one in localStorage (README.md, "AI chat").
//
// Each preset keeps its own key, model and (Custom URL only) address: a key
// typed for one service is only ever sent to that service's address (the
// request is built from the chosen preset alone, chatapi.js). Nothing here
// touches the network.

// The services. url: the API base (requests go to url + "/chat/completions"
// and url + "/models"); headers: what the service needs besides the bearer
// key; hint: what to try when it refuses a request from a web page.
const PRESETS = [
	{ id: "openrouter", name: "OpenRouter", url: "https://openrouter.ai/api/v1", model: "openrouter/auto" },
	{ id: "refuseless", name: "Refuseless", url: "https://api.refuseless.com/v1",
		hint: "Refuseless has refused requests from data-center IP addresses (a Cloudflare 403); from a home connection it answers." },
	{ id: "openai", name: "OpenAI", url: "https://api.openai.com/v1",
		hint: "OpenAI does not let a web page read its error answers, so the page cannot say why: check the key and the model." },
	{ id: "anthropic", name: "Anthropic", url: "https://api.anthropic.com/v1", keyHeader: "x-api-key",
		headers: { "anthropic-version": "2023-06-01", "anthropic-dangerous-direct-browser-access": "true" } },
	{ id: "gemini", name: "Gemini (OpenAI-compatible)", url: "https://generativelanguage.googleapis.com/v1beta/openai" },
	{ id: "groq", name: "Groq", url: "https://api.groq.com/openai/v1" },
	{ id: "mistral", name: "Mistral", url: "https://api.mistral.ai/v1" },
	{ id: "deepseek", name: "DeepSeek", url: "https://api.deepseek.com/v1" },
	{ id: "xai", name: "xAI", url: "https://api.x.ai/v1" },
	{ id: "together", name: "Together", url: "https://api.together.xyz/v1" },
	{ id: "custom", name: "Custom URL", url: "" },
];

const STORE_KEY = "mkb-chat";

const presetOf = (id) => PRESETS.find((p) => p.id === id) || PRESETS[0];

// "https://host/v1/" or ".../v1/chat/completions" -> "https://host/v1".
function cleanUrl(url) {
	return String(url || "").trim().replace(/\/chat\/completions\/?$/, "").replace(/\/+$/, "");
}

// The rounds of tool calls one question may take (0: no limit, until the
// model answers without calling tools, or Stop).
const ROUND_CHOICES = [16, 32, 64, 128, 0];
// The default: 64 (C2: a real session to change and rebuild a kernel took 77
// calls, another 271, with 16 the user had to say "go on" again and again).
const DEFAULT_ROUNDS = 64;

// How the conversation shows the model's tool calls (C2c): "all" (each call,
// its arguments and its result), "line" (one line per call, the rest
// folded) or "none" (a count per answer).
const TOOL_LOG_CHOICES = ["all", "line", "none"];

// Which harness runs the tool loop (C3 experiment): "built-in" (chat.js's own
// loop) or "ai-sdk" (the Vercel AI SDK, chataisdk.js). Built-in is the default
// (it adds no third-party runtime; the AI SDK is a lazy chunk loaded only when
// picked). README.md "AI chat: harness".
const HARNESS_CHOICES = ["built-in", "ai-sdk"];
const DEFAULT_HARNESS = "built-in";

// One MCP server as kept (C3): { id, url, header: { name, value } | null }.
// A broken entry is dropped.
function cleanMcp(list) {
	if (!Array.isArray(list))
		return [];
	const out = [];
	for (const s of list) {
		if (!s || typeof s !== "object" || typeof s.url !== "string" || !s.url.trim())
			continue;
		const h = s.header && typeof s.header === "object" && s.header.name ?
			{ name: String(s.header.name), value: String(s.header.value || "") } : null;
		out.push({ id: typeof s.id === "string" && s.id ? s.id : "mcp" + (out.length + 1) + "-" + Date.now(),
			url: s.url.trim(), header: h });
	}
	return out;
}

// What is kept: { preset, tools, rounds, toolLog, services: { id: { key, model, url } }, mcp: [...] };
// tools (C2): the model may use the page, on unless turned off; rounds: one of
// ROUND_CHOICES, DEFAULT_ROUNDS unless chosen; toolLog: one of TOOL_LOG_CHOICES,
// "all" unless chosen; mcp (C3): the MCP servers the user added. A broken or
// foreign value reads as nothing kept.
function loadSettings(storage) {
	let v = null;
	try {
		v = JSON.parse(storage.getItem(STORE_KEY));
	} catch (e) {
		v = null;
	}
	const services = {};
	if (v && typeof v.services === "object" && v.services)
		for (const p of PRESETS) {
			const s = v.services[p.id];
			if (s && typeof s === "object")
				services[p.id] = { key: String(s.key || ""), model: String(s.model || ""), url: p.id === "custom" ? String(s.url || "") : "" };
		}
	return { preset: v && PRESETS.some((p) => p.id === v.preset) ? v.preset : PRESETS[0].id, tools: !(v && v.tools === false),
		rounds: v && ROUND_CHOICES.includes(v.rounds) ? v.rounds : DEFAULT_ROUNDS,
		toolLog: v && TOOL_LOG_CHOICES.includes(v.toolLog) ? v.toolLog : TOOL_LOG_CHOICES[0], services,
		harness: v && HARNESS_CHOICES.includes(v.harness) ? v.harness : DEFAULT_HARNESS,
		mcp: cleanMcp(v && v.mcp) };
}

function saveSettings(storage, settings) {
	try {
		storage.setItem(STORE_KEY, JSON.stringify(settings));
		return true;
	} catch (e) {
		return false; // storage full or blocked: kept for this page only
	}
}

// The service the settings name, with its defaults filled in (typed: the
// Custom URL as typed, url: as requests use it).
function serviceOf(settings, id = settings.preset) {
	const p = presetOf(id), s = settings.services[p.id] || {};
	return { preset: p, key: s.key || "", model: s.model || p.model || "", url: p.id === "custom" ? cleanUrl(s.url) : p.url,
		typed: p.id === "custom" ? s.url || "" : p.url };
}

// A copy of the settings with one service's fields changed.
function withService(settings, id, fields) {
	const p = presetOf(id), old = settings.services[p.id] || { key: "", model: "", url: "" };
	const next = { ...old, ...fields };
	if (p.id !== "custom")
		next.url = "";
	return { ...settings, services: { ...settings.services, [p.id]: next } };
}

// What the chat still needs before it can send, in words ("" when ready).
function missing(svc) {
	if (!svc.url)
		return "Settings: type the service's address.";
	if (!/^https?:\/\//i.test(svc.url))
		return "Settings: the address must start with https:// (or http:// for a server on this computer).";
	if (!svc.key && svc.preset.id !== "custom")
		return "Settings: type your " + svc.preset.name + " API key.";
	if (!svc.model)
		return "Settings: pick a model (Load models lists the service's).";
	return "";
}

export { PRESETS, STORE_KEY, ROUND_CHOICES, DEFAULT_ROUNDS, TOOL_LOG_CHOICES, HARNESS_CHOICES, DEFAULT_HARNESS, presetOf, cleanUrl, cleanMcp, loadSettings, saveSettings, serviceOf, withService, missing };
