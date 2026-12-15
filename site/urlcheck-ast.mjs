// The page's URL outside urlparams.js, checked on the syntax tree (A3w..A3y).
//
// Scope (plan A3y). In scope: what a syntax tree decides soundly.
//  - direct reads and writes of location, history (and navigation, the
//    Navigation API), document.URL, document.documentURI and any .baseURI;
//  - the same reached through window, document, globalThis, self, top,
//    parent, frames, opener (globals), and through .defaultView,
//    .ownerDocument, .contentWindow, .contentDocument, el.getRootNode() and
//    .view (any object), with their aliases (a name given one), their
//    destructurings and computed keys, and Reflect.* on them;
//  - the performance entries that hold the page's URL (performance.getEntries*,
//    PerformanceObserver);
//  - string building of page URLs ('index.html' + q, '?...' + q, `?k=${x}`)
//    only where passed to those: a history entry's URL, location.hash,
//    new URL(path, location.href); every other use of location, open() and
//    window.open() fails whatever its value.
// Out of scope, with the reason (the browser tests cover these):
//  - DOM-resolved URLs: a link's or a form's URL read or written (a.href,
//    a.search after a relative assignment, form.action, button.formAction,
//    img.src, iframe.src, setAttribute("href" | "action"), JSX href={u} and
//    action, attributes.href.value, form.submit()) and markup the DOM turns
//    into a navigation (a meta refresh, httpEquiv): the URL is made by the
//    DOM at run time from a value the source does not fix, and links with a
//    variable URL are ordinary code;
//  - network URLs (fetch, Request, XMLHttpRequest, EventSource and their
//    .url / .responseURL): they carry the URL of a request;
//  - strings run as code (eval, Function, setTimeout("..."), data: imports,
//    document.write, handlers in innerHTML): a static check cannot see into
//    a string; the CSP and review cover them;
//  - a node that may be a window only at run time (el.parentNode, ev.target,
//    ev.currentTarget, ev.source, rec.document on a plain object) and the
//    members of .view other than .location (an editor's view.history, a
//    panel's view.open): catching them flags ordinary objects with the same
//    member names;
//  - a window reached by a member (not a global) passed on as a value to a
//    function other than Reflect.*: the value is not followed across calls.
// A form listed out of scope is not reopened.
//
// How: a script is parsed with espree and its names resolved with
// eslint-scope, so a name is a global (window, location, ...) only where no
// declaration of the script binds it. Outside urlparams.js:
//  - location (also window.location, self.location, ...): read .hash,
//    .origin, .pathname, call .reload(), write .hash with a value that does
//    not start with "?", and new URL("path", location.href) with a path
//    literal that is not empty and does not start with "#" or "?";
//  - window, self, globalThis, top, parent, frames, opener, document: by a
//    member of their own (window.addEventListener) other than location,
//    URL, documentURI, baseURI, defaultView, open; compared with === / !==;
//    typeof; never as another value (given a name, passed, spread, a
//    computed member);
//  - a window or document reached by .defaultView, .ownerDocument,
//    .contentWindow, .contentDocument, getRootNode() (or a name given one,
//    or its .document): never its location, URL, documentURI, baseURI,
//    open, history, navigation or a computed member, never destructured to
//    these, never passed to Reflect; .view: never its location;
//  - history.pushState / replaceState: called by their name, the URL (third
//    argument) starts with "#"; history itself by its members only;
//    history.state.url / .href / .search never;
//  - never: navigation, open(), PerformanceObserver, performance.getEntries*,
//    .documentURI, .baseURI;
// and the exact texts ALLOW gives a file (each with why). Problems are
// reported as "FILE:LINE: reads or writes the page's URL itself (TEXT): ...".

import * as espree from "espree";
import * as eslintScope from "eslint-scope";

// The names that are the page's window or document.
const WIN = new Set(["window", "self", "globalThis", "top", "parent", "frames", "opener", "document"]);
// Globals with rules of their own (window.NAME is the same as NAME).
const SPECIAL = new Set(["location", "history", "navigation", "open", "Reflect", "performance", "PerformanceObserver"]);
// Members of window or document that are the page's URL or another window's.
const WIN_BAD = new Set(["location", "URL", "documentURI", "baseURI", "defaultView", "open"]);
// Globals not allowed at all (open: a navigation of the page or of a new one).
const BANNED = new Set(["navigation", "open", "PerformanceObserver"]);
// Member names not allowed on any object (every node's baseURI is the document's).
const BAD_PROP = new Set(["documentURI", "baseURI"]);
// The location's members that read no query.
const LOC_READ = new Set(["hash", "origin", "pathname"]);
// Members that are a window or a document on any object (DOM names only).
const WINISH = new Set(["defaultView", "ownerDocument", "contentWindow", "contentDocument"]);
// Members of such a window or document that are the page's URL or lead to it.
const WIN_URL = new Set(["location", "URL", "documentURI", "baseURI", "open", "history", "navigation"]);
// The performance members that hold the page's URL (its navigation entry).
const PERF_BAD = new Set(["getEntries", "getEntriesByType", "getEntriesByName"]);
// Equality operators: a window compared is no value passed on.
const EQ = new Set(["===", "!==", "==", "!="]);

// Exact texts allowed in a file (the text of the flagged node or of a node
// around it), and why.
export const ALLOW = {
	"clang.js": { "new URL(url, location.href)": "the URL of clang's own files, resolved against the page" },
	"kit.js": { "new URL(base, location.href)": "the kit's base URL, resolved against the page" },
	"nav.js": { "url = location.href": "the URL as it is, put back unchanged as a history entry (a jump's own entry)" },
	"snapworker.js": { "self.location.search": "the worker's own URL's ?v= cache-buster, passed on to its wasm (not the page's)" },
	"debug.js": {
		"Object.defineProperty(window, \"MKB\", { value: Object.freeze(mkb), enumerable: false })": "the page's one debug handle (window.MKB)",
	},
	"clock.js": { "performance.now.bind(performance)": "the real clock kept before performance.now is swapped" },
};
// history.pushState / replaceState URLs (the third argument's exact text) that
// are not a "#..." literal, and why.
export const HISTORY_OK = {
	"nav.js": { url: "the URL as it was, put back unchanged (a jump's own entry)", "navHashNow()": "a hash (#...) of the view" },
	"tabs.jsx": { h: "navHashNow(): a hash (#...) of the view" },
};

// The value of a member's name: an identifier, or a string or a template
// without ${} in brackets; null for any other computed name.
function propName(m) {
	const p = m.property;
	if (!m.computed)
		return p.type === "Identifier" ? p.name : null;
	if (p.type === "Literal" && typeof p.value === "string")
		return p.value;
	if (p.type === "TemplateLiteral" && !p.expressions.length)
		return p.quasis[0].value.cooked;
	return null;
}

// The value of a pattern's or an object's key (as propName).
function keyName(p) {
	if (!p.computed)
		return p.key.type === "Identifier" ? p.key.name : (typeof p.key.value === "string" ? p.key.value : null);
	return p.key.type === "Literal" && typeof p.key.value === "string" ? p.key.value : null;
}

const isMember = (n, obj) => n && n.type === "MemberExpression" && n.object === obj;
const isCallee = (n) => n.parent && (n.parent.type === "CallExpression" || n.parent.type === "NewExpression") && n.parent.callee === n;
const strLit = (n) => n && n.type === "Literal" && typeof n.value === "string";

function parse(name, text) {
	const opts = { ecmaVersion: "latest", range: true, loc: true, ecmaFeatures: { jsx: /\.jsx$/.test(name) } };
	try {
		return { ast: espree.parse(text, { ...opts, sourceType: "module" }), sourceType: "module" };
	} catch (e) {
		try {
			return { ast: espree.parse(text, { ...opts, sourceType: "script" }), sourceType: "script" };
		} catch {
			return { error: e };
		}
	}
}

// Each node's parent, and the nodes in source order.
function link(ast) {
	const all = [];
	const walk = (n, parent) => {
		n.parent = parent;
		all.push(n);
		for (const k of espree.VisitorKeys[n.type] || Object.keys(n).filter((x) => x !== "parent")) {
			const v = n[k];
			for (const c of Array.isArray(v) ? v : [v])
				if (c && typeof c.type === "string")
					walk(c, n);
		}
	};
	walk(ast, null);
	return all;
}

// The known start of a string value: { p, full } (full: p is all of it), else null.
function prefix(n) {
	if (strLit(n))
		return { p: n.value, full: true };
	if (n.type === "TemplateLiteral")
		return { p: n.quasis[0].value.cooked || "", full: !n.expressions.length };
	if (n.type === "BinaryExpression" && n.operator === "+") {
		const l = prefix(n.left);
		if (!l || !l.full)
			return l;
		const r = prefix(n.right);
		return r ? { p: l.p + r.p, full: r.full } : (l.p ? { p: l.p, full: false } : null);
	}
	return null;
}

// The URL problems of one script (name: its path in site/, text: its source).
// used (optional): a Set the ALLOW / HISTORY_OK entries that matched go into.
export function checkUrlAst(name, text, used = new Set()) {
	const p = parse(name, text);
	if (p.error)
		return [`${name}:${p.error.lineNumber || 1}: does not parse (${p.error.message}): the URL check needs the syntax tree`];
	const { ast, sourceType } = p;
	const sm = eslintScope.analyze(ast, { ecmaVersion: espree.latestEcmaVersion, sourceType, childVisitorKeys: espree.VisitorKeys,
		fallback: "iteration" });
	const all = link(ast);
	const globals = new Set(sm.globalScope.through.map((r) => r.identifier));
	// Each identifier's variable (for an identifier read where the URL may be).
	const vars = new Map();
	for (const s of sm.scopes)
		for (const r of s.references)
			if (r.resolved)
				vars.set(r.identifier, r.resolved);
	const src = (n) => text.slice(n.range[0], n.range[1]);
	const allow = ALLOW[name] || {}, out = [], seen = new Set();
	const ok = (n) => {
		for (let a = n; a && a.type !== "Program"; a = a.parent)
			if (Object.hasOwn(allow, src(a))) {
				used.add(`${name}\0${src(a)}`);
				return true;
			}
		return false;
	};
	const bad = (n, what, why) => {
		if (ok(n))
			return;
		const msg = `${name}:${n.loc.start.line}: reads or writes the page's URL itself (${what}): ${why}`;
		if (!seen.has(msg)) {
			seen.add(msg);
			out.push(msg);
		}
	};
	const near = (n) => text.slice(n.range[0], n.range[1] + 12).split("\n")[0];
	const QUERY = "only location.hash, .origin, .pathname, .reload() and new URL(path, location.href) here; the query through urlparams.js";

	// The global a node is: an identifier not bound in the script, or a
	// window's member of that name (window.location, self.document.URL).
	// Returns [node, name] of the outermost such member.
	const effective = (id) => {
		let n = id, g = id.name;
		while (WIN.has(g) && isMember(n.parent, n) && !n.parent.computed) {
			const k = n.parent.property.name;
			if (!WIN.has(k) && !SPECIAL.has(k))
				break;
			n = n.parent;
			g = k;
		}
		return [n, g];
	};
	// The global a node is (window, location, history, ... or window.history), else null.
	const globalOf = (n) => {
		if (n.type === "Identifier")
			return globals.has(n) ? n.name : null;
		if (n.type !== "MemberExpression" || n.computed)
			return null;
		const g = globalOf(n.object), k = n.property.name;
		return WIN.has(g) && (WIN.has(k) || SPECIAL.has(k)) ? k : null;
	};
	// What a node's value may be: 2 a window or a document (a global of WIN, a
	// WINISH member, el.getRootNode(), the .document of one of these), 1 a
	// .view (a window only for its .location), 0 neither. A name given one
	// counts as it (also by destructuring: const { view } = ev).
	const windowish = (n, depth = 0) => {
		if (!n || depth > 4)
			return 0;
		if (n.type === "ChainExpression")
			return windowish(n.expression, depth);
		if (n.type === "Identifier") {
			if (globals.has(n))
				return WIN.has(n.name) ? 2 : 0;
			const v = vars.get(n);
			if (!v)
				return 0;
			let w = 0;
			for (const d of v.defs)
				if (d.name.parent && d.name.parent.type === "Property" && d.name.parent.value === d.name) {
					const k = keyName(d.name.parent);
					w = Math.max(w, WINISH.has(k) ? 2 : k === "view" ? 1 : 0);
				}
			for (const r of v.references)
				if (r.writeExpr && r.writeExpr !== n)
					w = Math.max(w, windowish(r.writeExpr, depth + 1));
			return w;
		}
		if (n.type === "MemberExpression") {
			const k = propName(n);
			if (WINISH.has(k))
				return 2;
			if (k === "view")
				return 1;
			return k === "document" && windowish(n.object, depth + 1) === 2 ? 2 : 0;
		}
		if (n.type === "CallExpression")
			return n.callee.type === "MemberExpression" && propName(n.callee) === "getRootNode" ? 2 : 0;
		return 0;
	};
	// A window or a document not named by a global (judge sees those).
	const otherWindow = (n) => (globalOf(n) === null ? windowish(n) : 0);

	const judge = (n, g) => {
		const up = n.parent, pn = isMember(up, n) ? propName(up) : null;
		// (typeof NAME reads no value.)
		if (up.type === "UnaryExpression" && up.operator === "typeof")
			return;
		if (WIN.has(g)) {
			if (isMember(up, n) && !up.computed && !WIN_BAD.has(pn))
				return;
			// (window.top !== window.self: a comparison passes no value on.)
			if (up.type === "BinaryExpression" && EQ.has(up.operator))
				return;
			bad(n, near(n), "the window or document only by a member of its own, never as a value; the query through urlparams.js");
		} else if (g === "location") {
			const asg = isMember(up, n) && up.parent.type === "AssignmentExpression" && up.parent.left === up ? up.parent : null;
			if (asg) {
				const v = prefix(asg.right);
				if (pn === "hash" && !up.computed && asg.operator === "=" && !(v && v.p.startsWith("?")))
					return;
				bad(asg, near(asg), "location written: only its hash, with a value that is no query; the query through urlparams.js");
				return;
			}
			if (isMember(up, n) && !up.computed && LOC_READ.has(pn) && !isCallee(up))
				return;
			if (isMember(up, n) && !up.computed && pn === "reload" && isCallee(up) && !up.parent.arguments.length)
				return;
			const nu = up.parent;
			if (isMember(up, n) && !up.computed && pn === "href" && nu.type === "NewExpression" && nu.callee.type === "Identifier"
				&& nu.callee.name === "URL" && globals.has(nu.callee) && nu.arguments.length === 2 && nu.arguments[1] === up
				&& strLit(nu.arguments[0]) && nu.arguments[0].value && !/^[#?]/.test(nu.arguments[0].value))
				return;
			bad(n, near(n), QUERY);
		} else if (g === "history") {
			if (!isMember(up, n) || up.computed) {
				bad(n, near(n), "history by its members only");
				return;
			}
			if (pn === "state" && isMember(up.parent, up) && ["url", "href", "search"].includes(propName(up.parent)))
				bad(up.parent, src(up.parent), "a URL kept in the history state: the query through urlparams.js");
			if (pn !== "pushState" && pn !== "replaceState")
				return;
			if (!isCallee(up)) {
				bad(up, src(up), "history." + pn + " called by its name only");
				return;
			}
			const a = up.parent.arguments;
			if (a.length < 3)
				return;
			const u = a[2], ut = src(u), up2 = prefix(u);
			if (up2 && up2.p.startsWith("#"))
				return;
			if (HISTORY_OK[name] && Object.hasOwn(HISTORY_OK[name], ut)) {
				used.add(`${name}\0history\0${ut}`);
				return;
			}
			bad(up, `${src(up)}..., ${ut}`, "a hash (\"#...\") only, the query through urlparams.js");
		} else if (g === "performance") {
			if (isMember(up, n) && !up.computed && !PERF_BAD.has(pn))
				return;
			bad(n, near(n), "performance by its members other than getEntries* (its navigation entry holds the URL)");
		} else if (g === "Reflect") {
			const call = isMember(up, n) && isCallee(up) ? up.parent : null;
			if (call && !call.arguments.some((x) => (x.type === "Identifier" && globals.has(x)) || windowish(x) === 2))
				return;
			bad(n, near(n), "Reflect on a global, a window or a document");
		} else if (BANNED.has(g))
			bad(n, g === "open" ? near(n) : g, g === "open" ? "open(): a navigation; the query through urlparams.js" : "use urlparams.js");
	};

	for (const n of all) {
		if (n.type === "Identifier" && globals.has(n)) {
			const [e, g] = effective(n);
			if (WIN.has(g) || SPECIAL.has(g))
				judge(e, g);
		} else if (n.type === "MemberExpression") {
			const pn = propName(n);
			// (A window or a document reached by a member or a call: el.ownerDocument.location, ev.view.location.)
			const other = otherWindow(n.object);
			if (pn === null) {
				if (n.computed && ((n.object.type === "Identifier" && globals.has(n.object) && (n.object.name === "location" || n.object.name === "history"))
					|| other === 2))
					bad(n, near(n), QUERY);
				continue;
			}
			if (BAD_PROP.has(pn))
				bad(n, pn, "use urlparams.js");
			else if ((other === 2 && WIN_URL.has(pn)) || (other === 1 && pn === "location"))
				bad(n, near(n), QUERY);
		} else if (n.type === "ObjectPattern") {
			// (Destructured from a window or a document: const { location } = ev.view.)
			const from = n.parent.type === "VariableDeclarator" ? n.parent.init : n.parent.type === "AssignmentExpression" ? n.parent.right : null;
			const w = from ? otherWindow(from) : 0;
			for (const q of w ? n.properties : [])
				if (q.type === "Property" && (w === 2 ? WIN_URL.has(keyName(q)) || keyName(q) === null : keyName(q) === "location"))
					bad(q, src(q), QUERY);
		}
	}
	return out;
}

// The ALLOW and HISTORY_OK entries no script used (stale entries widen the check).
export function unusedAllow(used, files) {
	const out = [];
	for (const [f, texts] of Object.entries(ALLOW))
		if (files.includes(f))
			for (const t of Object.keys(texts))
				if (!used.has(`${f}\0${t}`))
					out.push(`urlcheck-ast.mjs ALLOW["${f}"]: ${JSON.stringify(t)} is in no code of ${f}: drop it`);
	for (const [f, texts] of Object.entries(HISTORY_OK))
		if (files.includes(f))
			for (const t of Object.keys(texts))
				if (!used.has(`${f}\0history\0${t}`))
					out.push(`urlcheck-ast.mjs HISTORY_OK["${f}"]: ${JSON.stringify(t)} is in no history call of ${f}: drop it`);
	return out;
}
