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
//
// C2c: Settings is chatsettings.js's. Tool calls show in full, as one
// line each (the rest folded), or not at all (a count under the answer),
// as chosen there. Each answer ends with its tokens; under the
// conversation the status line (what the chat waits for, the time, rounds
// and tokens so far) and the conversation's total. A failed request's line
// has Retry; messages sent while the model works are listed as queued
// (each can be taken back). Send stays Send; Stop is its own button. The
// panel is see-through (chat.css), more so with Peek or, with a pointer,
// while the model's marks are on the page and the pointer is outside it.

import { serviceOf } from "./chatpresets.js";
import { mdRender } from "./chatmd.js";
import { settingsView } from "./chatsettings.js";
import { addUsage, usageText, statusText, statusPhase, lastText, ZERO } from "./chatusage.js";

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

// The usage and the hidden tool calls of each question's last answer: for
// each assistant message id that ends a question (the next message is a
// question, or the log ends and nothing runs), the sum of its question's
// requests and how many tool calls it made.
function answerSums(log, busy) {
	const out = new Map();
	let u = ZERO, calls = 0, lastAnswer = null;
	const close = () => {
		if (lastAnswer !== null && u.requests)
			out.set(lastAnswer, { usage: u, calls });
		u = ZERO;
		calls = 0;
		lastAnswer = null;
	};
	for (const m of log) {
		if (m.role === "user" && !m.injected)
			close();
		else if (m.role === "assistant") {
			u = addUsage(u, m.usage);
			if (m.content)
				lastAnswer = m.id;
		} else if (m.role === "tool")
			calls++;
	}
	if (!busy)
		close();
	return out;
}

function chatView(React, chat) {
	const h = React.createElement;
	const { useSyncExternalStore, useLayoutEffect, useEffect, useRef, useState } = React;
	const useChat = () => useSyncExternalStore(chat.store.subscribe, chat.store.getSnapshot);
	const Settings = settingsView(React, chat);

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

	function Tool({ m, mode }) {
		const head = [h("b", { key: "b" }, "Tool: " + m.name), " ", h("code", { key: "c" }, argsText(m.args).slice(0, mode === "line" ? 80 : 400))];
		const out = h("pre", { className: "chattoolout" }, STATUS[m.status] || m.text);
		const li = { className: "chatmsg chattool", "data-role": "tool", "data-tool": m.name, "data-status": m.status, "data-mode": mode };
		if (mode === "line")
			return h("li", li, h("details", null, h("summary", { className: "chattoolhead" }, ...head, " ",
				h("span", { className: "chattoolst" }, m.status === "ok" ? "\u2713" : m.status === "error" ? "failed" : STATUS[m.status])), out));
		return h("li", li, h("div", { className: "chattoolhead" }, ...head), out);
	}

	function Foot({ sum, mode }) {
		if (!sum)
			return null;
		const bits = [(sum.usage.requests > 1 ? sum.usage.requests + " requests, " : "") + usageText(sum.usage)];
		if (mode === "none" && sum.calls)
			bits.push(sum.calls + (sum.calls === 1 ? " tool call" : " tool calls") + " (hidden: Settings shows them)");
		return h("p", { className: "chatusage", "data-usage": JSON.stringify(sum.usage), title: sum.usage.estimate ?
			"The service sent no counts: estimated at 4 characters a token" : "As the service counted them" }, bits.join(" \u00b7 "));
	}

	function Message({ m, busy, sum, mode, lastOne }) {
		if (m.role === "user")
			return h("li", { className: "chatmsg chatuser", "data-role": "user", "data-injected": m.injected ? "1" : null }, m.content,
				m.injected ? h("span", { className: "chatinj" }, "sent while the model worked") : null);
		if (m.role === "error")
			return h("li", { className: "chatmsg chaterr", "data-role": "error", role: "alert" }, h("span", null, m.content),
				lastOne && !busy ? h("span", { className: "chaterrbtns" },
					h("button", { id: "chat_retry", type: "button", onClick: () => chat.retry() }, "Retry"),
					m.setup ? h("button", { id: "chat_err_setup", type: "button", onClick: () => chat.showView("settings") }, "Settings") : null) :
					null);
		if (m.role === "note")
			return h("li", { className: "chatmsg chatnote", "data-role": "note" }, m.content);
		// A plan the model keeps (C2d): its steps, the one it is on marked.
		if (m.role === "plan")
			return h("li", { className: "chatmsg chatplan", "data-role": "plan", "data-current": m.current },
				h("b", null, "Plan"), h("ol", null, ...m.steps.map((t, i) => h("li", { key: i, "aria-current": i + 1 === m.current ? "step" : null,
					className: i + 1 < m.current ? "chatdone" : null }, t))));
		// The plan's own call: the block above shows it (a failed one shows).
		if (m.role === "tool" && m.name === "plan" && m.status === "ok")
			return null;
		if (m.role === "tool")
			return mode === "none" ? null : h(Tool, { m, mode });
		if (m.role === "present")
			return h("li", { className: "chatmsg chatbot chatpresent", "data-role": "present" }, m.title ? h("h4", null, m.title) : null,
				m.markdown ? mdRender(m.markdown, h) : null, m.html ? h(Frame, { html: m.html, title: m.title }) : null);
		if (!m.content && m.calls && m.calls.length)
			return null;
		return h("li", { className: "chatmsg chatbot", "data-role": "assistant", "data-done": busy && lastOne ? "0" : "1" },
			m.content ? mdRender(m.content, h) : h("p", { className: "chatwait" }, "Waiting for the answer..."),
			m.stopped ? h("p", { className: "chatstopped" }, "Stopped.") : null, h(Foot, { sum, mode }));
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
		const last = s.log.length - 1, sums = answerSums(s.log, s.busy), mode = s.settings.toolLog;
		return h("ol", { id: "chat_log", className: "chatlog", ref, onScroll, "aria-live": "polite", "aria-label": "Conversation" },
			s.log.length || s.queue.length ? [...s.log.map((m, i) => h(Message, { key: m.id, m, busy: s.busy, sum: sums.get(m.id), mode,
				lastOne: i === last })),
			...s.queue.map((q) => h("li", { key: "q" + q.id, className: "chatmsg chatuser chatqueued", "data-role": "queued" }, q.content,
				h("span", { className: "chatinj" }, "queued: goes to the model with its next request"),
				h("button", { type: "button", className: "chatunq", "aria-label": "Take this message back", title: "Take it back",
					onClick: () => chat.unqueue(q.id) }, "\u2715")))] :
				h("li", { className: "chatmsg chatnote chatempty" }, "Ask about the kernel, the emulator or anything this page shows. " +
					"The answer comes from the service picked in Settings."));
	}

	// The status line: the phase for screen readers (it changes now and
	// then), the time and counts for the eye (every second).
	function Status() {
		const s = useChat(), [, tick] = useState(0);
		useEffect(() => {
			if (!s.run)
				return undefined;
			const t = setInterval(() => tick((n) => n + 1), 1000);
			return () => clearInterval(t);
		}, [!!s.run]);
		const total = s.log.reduce((u, m) => addUsage(u, m.usage), ZERO);
		return h("div", { className: "chatfoot" },
			s.run ? h("p", { id: "chat_status", className: "chatstatus", "data-phase": s.run.phase },
				h("span", { className: "chatspin", "aria-hidden": "true" }),
				h("span", { className: "chatsr", role: "status" }, statusPhase(s.run)),
				h("span", { "aria-hidden": "true" }, statusText(s.run, Date.now()))) : null,
			total.requests ? h("p", { id: "chat_usage", className: "chattotal", "data-usage": JSON.stringify(total) },
				"Conversation: " + usageText(total) + " \u00b7 " + lastText(s.log)) : null);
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
				send();
			}
		};
		return h("form", { className: "chatform", onSubmit: (ev) => { ev.preventDefault(); send(); } },
			h("textarea", { id: "chat_text", ref, rows: 2, placeholder: s.busy ? "Add a message: it goes in with the next request" :
				"Ask something (Enter sends, Shift+Enter: new line)", "aria-label": "Message", onKeyDown: onKey, defaultValue: chat.draft,
			onInput: (ev) => { chat.draft = ev.target.value; } }),
			h("span", { className: "chatbtns" },
				h("button", { id: "chat_send", type: "submit", className: "chatgo", title: s.busy ? "Queue the message: the model gets it " +
					"with its next request, without stopping" : "Send" }, s.busy ? "Queue" : "Send"),
				s.busy ? h("button", { id: "chat_stop", type: "button", className: "chatstop", onClick: () => chat.stop() }, "Stop") : null));
	}

	function Panel() {
		const s = useChat(), svc = serviceOf(s.settings), settings = s.view === "settings";
		const onKey = (ev) => {
			if (ev.key === "Escape") {
				ev.preventDefault();
				if (s.peek)
					chat.peek(false);
				else if (settings)
					chat.showView("log");
				else
					chat.close(true);
			}
		};
		return h("section", { id: "chat_panel", className: "chatpanel", role: "dialog", "aria-label": "AI chat", hidden: !s.open,
			"data-view": s.view, "data-busy": s.busy ? "1" : "0", "data-peek": s.peek ? "1" : s.marked ? "auto" : "0", onKeyDown: onKey,
			style: s.peek && typeof s.peekTop === "number" ? { top: s.peekTop + "px" } : undefined },
		h("header", { className: "chathead" },
			h("b", { className: "chattitle" }, settings ? "AI chat: settings" : "AI chat"),
			h("span", { id: "chat_service", className: "chatsvc" }, svc.preset.name + (svc.model ? ": " + svc.model : "")),
			h("span", { className: "chattools" },
				settings ? null : h("button", { id: "chat_clear", type: "button", onClick: () => chat.clear(), disabled: !s.log.length },
					"Clear"),
				settings ? null : h("button", { id: "chat_trace", type: "button", onClick: () => chat.trace(), disabled: !s.log.length,
					title: "Download the conversation as JSON: messages, tool calls and results, times, tokens (never the API key)" }, "Trace"),
				h("button", { id: "chat_peek", type: "button", "aria-pressed": s.peek ? "true" : "false", onClick: () => chat.peek(),
					title: s.peek ? "Unfold the chat (Esc)" : "Fold the chat to this bar: the page under it is free (again, or Esc: back)" }, "Peek"),
				h("button", { id: "chat_setup", type: "button", "aria-pressed": settings ? "true" : "false",
					onClick: () => chat.showView(settings ? "log" : "settings") }, "Settings"),
				h("button", { id: "chat_close", type: "button", "aria-label": "Close the chat", title: "Close the chat (Esc)",
					onClick: () => chat.close(true) }, "\u2715"))),
		settings ? h(Settings) : h(React.Fragment, null, h(Log), h(Status), h(Composer)));
	}

	return Panel;
}

export { chatView, answerSums };
