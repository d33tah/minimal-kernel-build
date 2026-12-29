// The AI chat's Settings view (C1, chatview.js's before C2c): service,
// address, key with Forget key, model (chatmodels.js), the page's tools,
// tool rounds and how tool calls show.
//
// C2c, the operator: "going into Settings after setting it up makes it
// unclear: have I lost my settings? Pressing Settings again to get back is
// not obvious". So the view opens with what is kept (service, model, a
// key saved or not, never the key itself) and that the conversation waits
// behind it, a Back button at its top and Done at its end both return to
// the conversation, and so does Esc. Every change is kept at once (the
// summary says where: this browser, or only until the page closes).

import { PRESETS, ROUND_CHOICES, DEFAULT_ROUNDS, serviceOf } from "./chatpresets.js";
// HARNESS_NAMES below lists the choices in the select; the ids come from chatpresets.js.
import { modelPicker } from "./chatmodels.js";

const TOOL_LOG_NAMES = { all: "every call, its arguments and its result", line: "one line per call (click it for the rest)",
	none: "hidden: a count under each answer" };

// The harness choices (C3 experiment): the built-in loop (no third-party code)
// or the Vercel AI SDK (a lazy chunk loaded only when picked).
const HARNESS_NAMES = { "built-in": "Built-in (default, no third-party code)",
	"ai-sdk": "AI SDK (Vercel ai + openai-compatible, loaded on use)" };

// The summary's words: what is kept for the service in use.
function savedText(svc, settings, kept, messages) {
	const where = kept ? "Saved in this browser" : "Kept until the page is closed (this browser does not let the page save them)";
	const key = svc.preset.id === "custom" && !svc.key ? "no API key" : svc.key ? "API key saved" : "no API key yet";
	const what = [svc.preset.name, svc.model ? "model " + svc.model : "no model yet", key,
		settings.tools ? "page tools on" : "page tools off"].join(", ");
	return [where + ": " + what + ".", messages ? "Your conversation (" + messages + (messages === 1 ? " message" : " messages") +
		") is kept: Back returns to it." : ""];
}

// The state of one configured MCP server, in words, for its row.
const MCP_STATE = { connecting: "connecting...", connected: "connected", unsupported: "not supported", error: "error" };
function mcpStateText(st) {
	if (!st)
		return "not connected yet";
	if (st.state === "connected")
		return "connected: " + st.tools + (st.tools === 1 ? " tool" : " tools");
	return (MCP_STATE[st.state] || st.state) + (st.error ? ": " + st.error : "");
}

// The MCP servers section of Settings (C3): the servers the user added, each
// with its state, a Remove button, and a row to add one (URL and an optional
// auth header). A server's tools join the model's list; the page connects to
// it straight from the browser (no proxy).
function mcpSection(React, chat) {
	const h = React.createElement;
	const { useRef, useState } = React;
	return function Mcp({ servers, status }) {
		const url = useRef(null), hname = useRef(null), hval = useRef(null);
		const byId = new Map((status || []).map((s) => [s.id, s]));
		const n = servers ? servers.length : 0;
		// Collapsed by default (open once the user has servers): Settings stays
		// short for the common case with no MCP, so no control spills the panel.
		const [open, setOpen] = useState(n > 0);
		const add = () => {
			const u = url.current.value.trim();
			if (!u)
				return;
			chat.mcpAdd(u, hname.current.value.trim() ? { name: hname.current.value.trim(), value: hval.current.value } : null);
			url.current.value = hname.current.value = hval.current.value = "";
			setOpen(true);
		};
		return h("div", { className: "chatmcp", id: "chat_mcp", "data-open": open ? "1" : "" },
			h("button", { type: "button", className: "chatmcphead", id: "chat_mcp_head",
				"aria-expanded": open ? "true" : "false", onClick: () => setOpen(!open) },
				"MCP servers" + (n ? " (" + n + ")" : "")),
			open ? h("p", { className: "chathelp" }, "Add a Model Context Protocol server (Streamable HTTP or SSE, reachable from a web page: " +
				"it must send CORS headers). Its tools join the model's tool list. The page connects straight from your browser, so a stdio " +
				"server (a command) and a server without CORS do not work; the README lists which kinds do.") : null,
			open && servers && servers.length ? h("ul", { className: "chatmcplist", id: "chat_mcp_list" },
				servers.map((sv) => {
					const st = byId.get(sv.id);
					return h("li", { key: sv.id, className: "chatmcprow", "data-state": st ? st.state : "",
						"data-url": sv.url },
						h("span", { className: "chatmcpurl" }, sv.url, sv.header ? h("span", { className: "chatmcpauth" },
							" (header " + sv.header.name + ")") : null),
						h("span", { className: "chatmcpstate" }, mcpStateText(st)),
						h("button", { type: "button", className: "chatmcpdel", "aria-label": "Remove this MCP server",
							onClick: () => chat.mcpRemove(sv.id) }, "Remove"));
				})) : null,
			open ? h("div", { className: "chatmcpadd" },
				h("input", { id: "chat_mcp_url", type: "url", inputMode: "url", ref: url, autoComplete: "off", spellCheck: false,
					placeholder: "https://host/mcp (Streamable HTTP) or .../sse" }),
				h("span", { className: "chatrow" },
					h("input", { id: "chat_mcp_hname", type: "text", ref: hname, autoComplete: "off", spellCheck: false,
						placeholder: "auth header name (optional, e.g. Authorization)" }),
					h("input", { id: "chat_mcp_hval", type: "password", ref: hval, autoComplete: "off", spellCheck: false,
						placeholder: "value (e.g. Bearer ...)" })),
				h("span", { className: "chatrow" },
					h("button", { id: "chat_mcp_add", type: "button", onClick: add }, "Add server"),
					servers && servers.length ? h("button", { id: "chat_mcp_connect", type: "button",
						onClick: () => chat.mcpConnect() }, "Reconnect") : null)) : null);
	};
}

function settingsView(React, chat) {
	const h = React.createElement;
	const { useSyncExternalStore } = React;
	const useChat = () => useSyncExternalStore(chat.store.subscribe, chat.store.getSnapshot);
	const ModelField = modelPicker(React, chat);
	const Mcp = mcpSection(React, chat);

	return function Settings() {
		const s = useChat(), svc = serviceOf(s.settings), custom = svc.preset.id === "custom";
		const field = (name) => (ev) => chat.setField(name, ev.target.value);
		const models = s.models.preset === svc.preset.id ? s.models.ids : [];
		const [saved, talk] = savedText(svc, s.settings, s.kept, s.log.length);
		const back = () => chat.showView("log");
		// The fields scroll in .chatsetfields; the Done bar is a footer below
		// that scroller (not a sticky overlay inside it), so it never cuts off a
		// control at the fold (C1 regression F1, 2026-12-29). Every control is
		// reachable by scrolling and clear of the Done bar (suite chat's
		// layout_check scrolls each one into view to prove it).
		return h("form", { className: "chatsettings", noValidate: true, onSubmit: (ev) => { ev.preventDefault(); back(); } },
			h("div", { className: "chatsetfields" },
				h("div", { className: "chatsavedrow" },
					h("button", { id: "chat_back", type: "button", onClick: back, title: "Back to the conversation (Esc)" }, "\u2190 Back"),
					h("p", { id: "chat_saved", className: "chatsaved", "data-kept": s.kept ? "1" : "0" }, saved, talk ? h("br") : null, talk)),
				h("label", null, "Service ",
					h("select", { id: "chat_preset", value: svc.preset.id, onChange: (ev) => chat.setPreset(ev.target.value) },
						PRESETS.map((p) => h("option", { key: p.id, value: p.id }, p.name)))),
				h("label", null, "Address (OpenAI-compatible API) ",
					h("input", { id: "chat_url", type: "url", inputMode: "url", value: svc.typed, readOnly: !custom, autoComplete: "off",
						spellCheck: false, placeholder: custom ? "https://host/v1" : "", onChange: field("url") })),
				h("label", null, "API key ",
					h("span", { className: "chatrow" },
						h("input", { id: "chat_key", type: "password", value: svc.key, autoComplete: "off", spellCheck: false,
							placeholder: custom ? "none, or the server's key" : "your " + svc.preset.name + " key", onChange: field("key") }),
						h("button", { id: "chat_forget", type: "button", disabled: !svc.key, onClick: () => chat.forgetKey() }, "Forget key"))),
				h("label", { htmlFor: "chat_model" }, "Model "),
				h("span", { className: "chatrow chatmodelrow" },
					h(ModelField, { svc, models, loading: s.models.loading }),
					h("button", { id: "chat_load", type: "button", disabled: !svc.url || s.models.loading, onClick: () => chat.loadModels() },
						s.models.loading ? "Loading..." : models.length ? "Reload" : "Load models")),
				h("label", { className: "chatcheck" }, h("input", { id: "chat_tools", type: "checkbox", checked: s.settings.tools,
					onChange: (ev) => chat.setTools(ev.target.checked) }), " Let the model use this page: read it, click, type, run " +
					"JavaScript, and show its answers in it (needs a model with tool calling)"),
				h("label", null, "Tool rounds per question ",
					h("select", { id: "chat_rounds", value: String(s.settings.rounds), disabled: !s.settings.tools,
						onChange: (ev) => chat.setRounds(Number(ev.target.value)) },
					ROUND_CHOICES.map((n) => h("option", { key: n, value: String(n) }, n ? String(n) + (n === DEFAULT_ROUNDS ? " (default)" : "") :
						"no limit: until the model answers without tools (Stop ends it)")))),
				h("label", null, "Tool calls in the conversation ",
					h("select", { id: "chat_toollog", value: s.settings.toolLog, onChange: (ev) => chat.setToolLog(ev.target.value) },
						Object.entries(TOOL_LOG_NAMES).map(([k, v]) => h("option", { key: k, value: k }, v)))),
				h("label", null, "Harness ",
					h("select", { id: "chat_harness", value: s.settings.harness, onChange: (ev) => chat.setHarness(ev.target.value) },
						Object.entries(HARNESS_NAMES).map(([k, v]) => h("option", { key: k, value: k }, v)))),
				h(Mcp, { servers: s.settings.mcp, status: s.mcpStatus }),
				h("p", { id: "chat_note", className: "chatnoteline", role: "status" }, s.note),
				h("p", { className: "chathelp" }, "The key is kept in this browser (localStorage), one per service, and is sent only to " +
					"the address above. The conversation, and what the model reads of this page, goes to that service too.")),
			h("div", { className: "chatdonebar" }, h("button", { id: "chat_done", type: "submit" }, "Done")));
	};
}

export { settingsView, savedText, TOOL_LOG_NAMES };
