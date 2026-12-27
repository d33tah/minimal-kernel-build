// The AI chat's panel (C1): React components on the chat's store (chat.js),
// written with createElement: these modules are loaded unbundled on the
// first click of the chat button, so the page's bundle hands them its React
// (chatbutton.js) instead of a second copy coming with them.
//
// Two views: the conversation (the log, the text box, Send that turns into
// Stop while an answer streams) and Settings (service, address, key with
// Forget key, model with Load models). The panel is a dialog over the page
// at the bottom right; on a phone it takes the whole screen.
//
// C2: each tool call the model makes is a line of the conversation (the
// tool, its arguments, then its result), and what it presents a block:
// Markdown, or HTML in a sandboxed frame (scripts run there, with no access
// to the page: no allow-same-origin) whose height follows its content.

import { PRESETS, ROUND_CHOICES, DEFAULT_ROUNDS, serviceOf } from "./chatpresets.js";
import { mdRender } from "./chatmd.js";

const argsText = (t) => {
	try {
		return JSON.stringify(JSON.parse(t || "{}"));
	} catch (e) {
		return t;
	}
};

// The frame's page: the model's HTML, the page's light or dark colours, and
// a script that tells the panel the height of its content (the body's, with
// its margins and a scrolling width's room: the document's own height is at
// least the frame's, so it could only grow).
const frameDoc = (html) => "<!DOCTYPE html><html><head><meta charset=\"utf-8\"><style>:root { color-scheme: light dark; } " +
	"body { margin: 8px; font: 14px/1.4 system-ui, sans-serif; display: flow-root; }</style></head><body>" + html +
	"<script>(function () { var b = document.body, s = function () { parent.postMessage({ mkbChatFrame: 1, height: " +
	"b.getBoundingClientRect().height + 16 + (document.documentElement.scrollWidth > innerWidth ? 16 : 0) }, \"*\"); }; " +
	"new ResizeObserver(s).observe(b); addEventListener(\"load\", s); s(); })();</script></body></html>";

const STATUS = { waiting: "waiting...", running: "running..." };

function chatView(React, chat) {
	const h = React.createElement;
	const { useSyncExternalStore, useLayoutEffect, useEffect, useRef, useState } = React;
	const useChat = () => useSyncExternalStore(chat.store.subscribe, chat.store.getSnapshot);

	function Frame({ html, title }) {
		const ref = useRef(null), [height, setHeight] = useState(120);
		useEffect(() => {
			const on = (ev) => {
				if (ref.current && ev.source === ref.current.contentWindow && ev.data && typeof ev.data.height === "number")
					setHeight(Math.max(40, Math.min(600, Math.ceil(ev.data.height) + 2)));
			};
			addEventListener("message", on);
			return () => removeEventListener("message", on);
		}, []);
		return h("iframe", { ref, className: "chatframe", sandbox: "allow-scripts", srcDoc: frameDoc(html), title: title ||
			"Presented by the model", style: { height: height + "px" } });
	}

	function Tool({ m }) {
		return h("li", { className: "chatmsg chattool", "data-role": "tool", "data-tool": m.name, "data-status": m.status },
			h("div", { className: "chattoolhead" }, h("b", null, "Tool: " + m.name), " ", h("code", null, argsText(m.args).slice(0, 400))),
			h("pre", { className: "chattoolout" }, STATUS[m.status] || m.text));
	}

	function Message({ m, busy }) {
		if (m.role === "user")
			return h("li", { className: "chatmsg chatuser", "data-role": "user" }, m.content);
		if (m.role === "error")
			return h("li", { className: "chatmsg chaterr", "data-role": "error", role: "alert" }, m.content);
		if (m.role === "note")
			return h("li", { className: "chatmsg chatnote", "data-role": "note" }, m.content);
		if (m.role === "tool")
			return h(Tool, { m });
		if (m.role === "present")
			return h("li", { className: "chatmsg chatbot chatpresent", "data-role": "present" }, m.title ? h("h4", null, m.title) : null,
				m.markdown ? mdRender(m.markdown, h) : null, m.html ? h(Frame, { html: m.html, title: m.title }) : null);
		if (!m.content && m.calls && m.calls.length)
			return null;
		return h("li", { className: "chatmsg chatbot", "data-role": "assistant", "data-done": busy ? "0" : "1" },
			m.content ? mdRender(m.content, h) : h("p", { className: "chatwait" }, "Waiting for the answer..."),
			m.stopped ? h("p", { className: "chatstopped" }, "Stopped.") : null);
	}

	function Log() {
		const s = useChat(), ref = useRef(null), atEnd = useRef(true);
		useLayoutEffect(() => {
			const el = ref.current;
			if (el && atEnd.current)
				el.scrollTop = el.scrollHeight;
		});
		const onScroll = (ev) => {
			const el = ev.currentTarget;
			atEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
		};
		const last = s.log.length - 1;
		return h("ol", { id: "chat_log", className: "chatlog", ref, onScroll, "aria-live": "polite", "aria-label": "Conversation" },
			s.log.length ? s.log.map((m, i) => h(Message, { key: m.id, m, busy: s.busy && i === last })) :
				h("li", { className: "chatmsg chatnote chatempty" }, "Ask about the kernel, the emulator or anything this page shows. " +
					"The answer comes from the service picked in Settings."));
	}

	function Composer() {
		const s = useChat(), ref = useRef(null);
		const send = () => {
			if (chat.send(ref.current.value))
				ref.current.value = chat.draft = "";
		};
		const onKey = (ev) => {
			if (ev.key === "Enter" && !ev.shiftKey && !ev.nativeEvent.isComposing) {
				ev.preventDefault();
				if (!s.busy)
					send();
			}
		};
		return h("form", { className: "chatform", onSubmit: (ev) => { ev.preventDefault(); if (s.busy) chat.stop(); else send(); } },
			h("textarea", { id: "chat_text", ref, rows: 2, placeholder: "Ask something (Enter sends, Shift+Enter: new line)",
				"aria-label": "Message", onKeyDown: onKey, defaultValue: chat.draft, onInput: (ev) => { chat.draft = ev.target.value; } }),
			h("button", { id: "chat_send", type: "submit", className: s.busy ? "chatstop" : "chatgo" }, s.busy ? "Stop" : "Send"));
	}

	function Settings() {
		const s = useChat(), svc = serviceOf(s.settings), custom = svc.preset.id === "custom";
		const field = (name) => (ev) => chat.setField(name, ev.target.value);
		const models = s.models.preset === svc.preset.id ? s.models.ids : [];
		return h("form", { className: "chatsettings", noValidate: true, onSubmit: (ev) => { ev.preventDefault(); chat.showView("log"); } },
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
			h("label", null, "Model ",
				h("span", { className: "chatrow" },
					h("input", { id: "chat_model", list: "chat_models", value: svc.model, autoComplete: "off", spellCheck: false,
						autoCapitalize: "none", placeholder: "a model id", onChange: field("model") }),
					h("button", { id: "chat_load", type: "button", disabled: !svc.url || s.models.loading, onClick: () => chat.loadModels() },
						s.models.loading ? "Loading..." : "Load models"))),
			h("datalist", { id: "chat_models" }, models.map((id) => h("option", { key: id, value: id }))),
			h("label", { className: "chatcheck" }, h("input", { id: "chat_tools", type: "checkbox", checked: s.settings.tools,
				onChange: (ev) => chat.setTools(ev.target.checked) }), " Let the model use this page: read it, click, type, run " +
				"JavaScript, and show its answers in it (needs a model with tool calling)"),
			h("label", null, "Tool rounds per question ",
				h("select", { id: "chat_rounds", value: String(s.settings.rounds), disabled: !s.settings.tools,
					onChange: (ev) => chat.setRounds(Number(ev.target.value)) },
				ROUND_CHOICES.map((n) => h("option", { key: n, value: String(n) }, n ? String(n) + (n === DEFAULT_ROUNDS ? " (default)" : "") :
					"no limit: until the model answers without tools (Stop ends it)")))),
			h("p", { id: "chat_note", className: "chatnoteline", role: "status" }, s.note),
			h("p", { className: "chathelp" }, "The key is kept in this browser (localStorage), one per service, and is sent only to " +
				"the address above. The conversation, and what the model reads of this page, goes to that service too."),
			h("button", { id: "chat_done", type: "submit" }, "Done"));
	}

	function Panel() {
		const s = useChat(), svc = serviceOf(s.settings), settings = s.view === "settings";
		const onKey = (ev) => {
			if (ev.key === "Escape") {
				ev.preventDefault();
				chat.close(true);
			}
		};
		return h("section", { id: "chat_panel", className: "chatpanel", role: "dialog", "aria-label": "AI chat", hidden: !s.open,
			"data-view": s.view, "data-busy": s.busy ? "1" : "0", onKeyDown: onKey },
		h("header", { className: "chathead" },
			h("b", { className: "chattitle" }, settings ? "AI chat: settings" : "AI chat"),
			h("span", { id: "chat_service", className: "chatsvc" }, svc.preset.name + (svc.model ? ": " + svc.model : "")),
			h("span", { className: "chattools" },
				settings ? null : h("button", { id: "chat_clear", type: "button", onClick: () => chat.clear(), disabled: !s.log.length },
					"Clear"),
				h("button", { id: "chat_setup", type: "button", "aria-pressed": settings ? "true" : "false",
					onClick: () => chat.showView(settings ? "log" : "settings") }, "Settings"),
				h("button", { id: "chat_close", type: "button", "aria-label": "Close the chat", title: "Close the chat (Esc)",
					onClick: () => chat.close(true) }, "\u2715"))),
		settings ? h(Settings) : h(React.Fragment, null, h(Log), h(Composer)));
	}

	return Panel;
}

export { chatView };
