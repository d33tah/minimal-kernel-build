// The AI chat's button (C1), bottom right above the menu toggle. The chat
// itself (chat.js and the modules it imports, chat.css) is not in the
// page's bundle: the first click imports it, so the boot fetches and runs
// none of it. This module hands it the bundle's React and store class
// (README.md, "AI chat"), and (C2) what app.js gives initChat for the
// model's tools: the page's store, API and source functions.

import * as React from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { $, withV } from "./util.js";
import { Store } from "./store.js";

let loading = null, tries = 0;

// chat.css before the panel is drawn (a panel without its style would
// flash over the page); a stylesheet that does not load does not stop it.
function chatStyle() {
	return new Promise((resolve) => {
		const l = document.createElement("link");
		l.rel = "stylesheet";
		l.href = withV("chat.css");
		l.onload = l.onerror = () => resolve();
		document.head.append(l);
	});
}

// The browser keeps a module that failed to load as failed (the HTML
// module map): a retry asks for the same file under another URL.
function chatModule() {
	if (!loading) {
		const url = withV("./chat.js");
		loading = Promise.all([import(tries ? url + (url.includes("?") ? "&" : "?") + "retry=" + tries : url), chatStyle()])
			.then(([m]) => m);
		tries++;
	}
	return loading;
}

function initChat(page) {
	const b = $("chat_open");
	b.addEventListener("click", async () => {
		b.dataset.state = "loading";
		try {
			const m = await chatModule();
			m.openChat({ React, createRoot, flushSync, Store, root: $("chat_root"), button: b, page });
			b.dataset.state = "ready";
		} catch (e) {
			loading = null; // the next click tries again
			b.dataset.state = "failed";
			b.title = "The chat could not be loaded (" + (e && e.message ? e.message : e) + "). Click to try again.";
		}
	});
}

export { initChat };
