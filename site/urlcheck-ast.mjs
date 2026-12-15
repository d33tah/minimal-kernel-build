// The page's URL outside urlparams.js, checked on the syntax tree (A3w, A3x).
//
// What it guarantees: the page's own code reads or writes the page's URL
// (its query, the location, a history entry's URL, document.URL and the
// like) only through urlparams.js. Out of scope, with the reason:
//  - network URLs (fetch, Request, XMLHttpRequest, EventSource and their
//    .url / .responseURL): they carry the URL of a request; the page's
//    query is not in them, and a fetch of "" is a network read;
//  - strings run as code (eval, Function, data: imports, document.write,
//    handlers in innerHTML): the CSP and review cover them, a static check
//    cannot see into a string (eval, Function and setTimeout("...") are
//    still flagged, as a courtesy);
//  - DOM attribute writes through generic APIs with a computed name or
//    object (Reflect.set, el[k] = v, attributes[i], an object built
//    elsewhere and passed to Object.assign) and computed members of objects
//    that are not known to be a window or a document: the name is not in
//    the source.
//
// How: a script is parsed with espree and its names resolved with
// eslint-scope, so a name is a global (window, location, ...) only where no
// declaration of the script binds it. Outside urlparams.js the page's URL
// may be used only in these ways:
//  - location (also window.location, self.location, ...): .hash, .origin,
//    .pathname, .reload(), and new URL("path", location.href) with a path
//    literal that is not empty and does not start with "#" or "?";
//  - window, self, globalThis, top, parent, frames, opener, document: by a
//    member of their own (window.addEventListener) other than location,
//    URL, documentURI, baseURI, defaultView, open; never as a value (given a
//    name, passed, spread, a computed member) except typeof;
//  - a window or document reached otherwise (ev.view, el.ownerDocument,
//    .defaultView, .contentWindow, .contentDocument, el.getRootNode(), a
//    name given one of these): never its location, URL, documentURI,
//    baseURI, open, history, navigation or a computed member, never
//    destructured to these, never passed to Reflect;
//  - history.pushState / replaceState: the URL (third argument) starts with
//    "#"; history itself by its members only;
//  - a link's or a form's URL (.href, .action, .formAction, the JSX
//    attribute, setAttribute / setAttributeNS, Object.assign with a literal
//    object, attributes.href.value): a value that starts with "#", a
//    scheme (data:, https:, ...) or a relative path without "?", or a blob
//    URL; never "" or a "?..." query;
//  - never: navigation, URLSearchParams, Function, eval, PerformanceObserver,
//    .documentURI, .baseURI, .URL of anything but a window, .submit(),
//    .requestSubmit(), .httpEquiv, performance.getEntries*, Reflect on a
//    global, a string with http-equiv, a string starting with "?name=" with
//    no space in it (a message naming a parameter has spaces),
//    history.state.url;
// and the exact texts ALLOW gives a file (each with why). Problems are
// reported as "FILE:LINE: reads or writes the page's URL itself (TEXT): ...".

import * as espree from "espree";
import * as eslintScope from "eslint-scope";

// The names that are the page's window or document.
const WIN = new Set(["window", "self", "globalThis", "top", "parent", "frames", "opener", "document"]);
// Globals with rules of their own (window.NAME is the same as NAME).
const SPECIAL = new Set(["location", "history", "navigation", "URLSearchParams", "Function", "eval", "Reflect", "performance",
	"PerformanceObserver"]);
// Members of window or document that are the page's URL or another window's.
const WIN_BAD = new Set(["location", "URL", "documentURI", "baseURI", "defaultView", "open"]);
// Globals not allowed at all.
const BANNED = new Set(["navigation", "URLSearchParams", "Function", "eval", "PerformanceObserver"]);
// Member names not allowed on any object (every node has a baseURI; a form submits to the page's URL).
const BAD_PROP = new Set(["documentURI", "baseURI", "submit", "requestSubmit", "httpEquiv"]);
// The location's members that read no query.
const LOC_READ = new Set(["hash", "origin", "pathname"]);
// Members that are a window or a document (ev.view, el.ownerDocument, ...).
// (Not parent, top, frames, self: common names of the page's own data, r.frames[0]; on a global window judge sees them.)
const WINISH = new Set(["view", "defaultView", "ownerDocument", "contentWindow", "contentDocument", "document"]);
// Members of such a window or document that are the page's URL or lead to it.
const WIN_URL = new Set(["location", "URL", "documentURI", "baseURI", "open", "history", "navigation"]);
// The performance members that hold the page's URL (its navigation entry).
const PERF_BAD = new Set(["getEntries", "getEntriesByType", "getEntriesByName"]);
// Names of a link's or a form's URL.
const LINK = /^(href|action|formaction)$/i;

// Exact texts allowed in a file (the text of the flagged node or of a node
// around it), and why.
export const ALLOW = {
	"clang.js": { "new URL(url, location.href)": "the URL of clang's own files, resolved against the page" },
	"kit.js": { "new URL(base, location.href)": "the kit's base URL, resolved against the page" },
	"nav.js": { "url = location.href": "the URL as it is, put back unchanged as a history entry (a jump's own entry)" },
	"snapworker.js": { "self.location.search": "the worker's own URL's ?v= cache-buster, passed on to its wasm (not the page's)" },
	"sw.js": { "\"?v=\"": "the deploy stamp of the files the service worker caches" },
	"machinepanel.jsx": {
		"href={b.url}": "the deployed build's commit on the repository (debugui.js: repo + \"/commit/\" + sha)",
		"href={b.runUrl}": "the deployed build's CI run (debugui.js: repo + \"/actions/runs/\" + id)",
	},
	"quests.jsx": { "href={q.link[0]}": "a quest's source link (an https: URL in the quest table)" },
	"livedis.js": {
		"new Function(\"module\", \"exports\", \"require\", \"__dirname\", body)": "the site's own wasm-bindgen glue file, run as a CommonJS module",
	},
	"debug.js": {
		"Object.defineProperty(window, \"MKB\", { value: Object.freeze(mkb), enumerable: false })": "the page's one debug handle (window.MKB)",
	},
	"clock.js": {
		"performance.now.bind(performance)": "the real clock kept before performance.now is swapped",
		"\"?rtc=\"": "a message naming the parameter",
		"\"?seed=\"": "a message naming the parameter",
	},
	"bookmarks.js": {
		"link.href = bmLink(b)": "a bookmark's link (its URL made by bmLink)",
		"\"?kernel=\"": "bmLink: a bookmark's link to another page load (the page's own URL is not changed)",
	},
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
	// A node whose value may be a window or a document: a global of WIN, a
	// WINISH member (ev.view, el.ownerDocument), el.getRootNode(), or a name
	// given one of these (also by destructuring: const { view } = ev).
	const windowish = (n, depth = 0) => {
		if (!n || depth > 4)
			return false;
		if (n.type === "Identifier") {
			if (globals.has(n))
				return WIN.has(n.name);
			const v = vars.get(n);
			if (!v)
				return false;
			if (v.defs.some((d) => d.name.parent && d.name.parent.type === "Property" && d.name.parent.value === d.name
				&& WINISH.has(keyName(d.name.parent))))
				return true;
			return v.references.some((r) => r.writeExpr && r.writeExpr !== n && windowish(r.writeExpr, depth + 1));
		}
		if (n.type === "MemberExpression")
			return WINISH.has(propName(n));
		if (n.type === "CallExpression")
			return n.callee.type === "MemberExpression" && propName(n.callee) === "getRootNode";
		return false;
	};
	// A window or a document not named by a global (judge sees those).
	const otherWindow = (n) => globalOf(n) === null && windowish(n);
	// The known start of a string value: { p, full } (full: p is all of it), else null.
	const prefix = (n) => {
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
	};
	// A value that is no URL of this page with a query: "#...", a scheme (data:, https:),
	// a relative path without "?", or a blob URL.
	const linkOk = (v) => {
		if (v && v.type === "CallExpression" && v.callee.type === "MemberExpression" && v.callee.object.type === "Identifier"
			&& v.callee.object.name === "URL" && propName(v.callee) === "createObjectURL")
			return true;
		const x = v ? prefix(v) : { p: "", full: true };
		if (!x || (x.full && x.p === "") || x.p.startsWith("?"))
			return false;
		return x.p.startsWith("#") || /^[a-z][a-z0-9+.-]*:/i.test(x.p) || (x.p !== "" && !x.p.split("#")[0].includes("?"));
	};
	const LINK_WHY = "a link or a form's URL written: \"#...\", a scheme or a path here; the query through urlparams.js";
	const linkWrite = (at, v) => {
		if (!linkOk(v))
			bad(at, near(at), LINK_WHY);
	};

	const judge = (n, g) => {
		const up = n.parent, pn = isMember(up, n) ? propName(up) : null;
		// (typeof NAME reads no value.)
		if (up.type === "UnaryExpression" && up.operator === "typeof")
			return;
		if (WIN.has(g)) {
			if (isMember(up, n) && !up.computed && !WIN_BAD.has(pn))
				return;
			bad(n, near(n), "the window or document only by a member of its own, never as a value; the query through urlparams.js");
		} else if (g === "location") {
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
			if (call && !call.arguments.some((x) => (x.type === "Identifier" && globals.has(x)) || windowish(x)))
				return;
			bad(n, near(n), "Reflect on a global, a window or a document");
		} else if (BANNED.has(g))
			bad(n, g, "use urlparams.js");
	};

	for (const n of all) {
		if (n.type === "Identifier" && globals.has(n)) {
			const [e, g] = effective(n);
			if (WIN.has(g) || SPECIAL.has(g))
				judge(e, g);
			if ((g === "setTimeout" || g === "setInterval") && isCallee(n) && n.parent.arguments[0]
				&& ["Literal", "TemplateLiteral", "BinaryExpression"].includes(n.parent.arguments[0].type))
				bad(n, near(n), "code in a string (eval)");
		} else if (n.type === "MemberExpression") {
			const pn = propName(n);
			// (A window or a document reached by a member or a call: ev.view.location, el.getRootNode()["U" + "RL"].)
			const other = otherWindow(n.object);
			if (pn === null) {
				if (n.computed && ((n.object.type === "Identifier" && globals.has(n.object) && (n.object.name === "location" || n.object.name === "history"))
					|| other))
					bad(n, near(n), QUERY);
				continue;
			}
			// (A member of a global, window.location or history.pushState: judged above as the global it names.)
			const of = globalOf(n.object);
			if (BAD_PROP.has(pn) || (pn === "URL" && !WIN.has(of)))
				bad(n, pn, "use urlparams.js");
			else if (other && WIN_URL.has(pn))
				bad(n, near(n), QUERY);
			else if ((pn === "pushState" || pn === "replaceState") && of !== "history")
				bad(n, near(n), "history.pushState / replaceState of the global history only");
			else if (n.computed && ["location", "href", "search", "URL", "pushState", "replaceState", "assign", "replace"].includes(pn))
				bad(n, near(n), QUERY);
			const asg = n.parent.type === "AssignmentExpression" && n.parent.left === n ? n.parent : null;
			if (asg && (LINK.test(pn) || (pn === "value" && n.object.type === "MemberExpression" && LINK.test(propName(n.object) || "")
				&& n.object.object.type === "MemberExpression" && propName(n.object.object) === "attributes")))
				linkWrite(asg, asg.right);
			if (pn === "constructor" && isCallee(n))
				bad(n, near(n), "a constructor called by .constructor (Function)");
		} else if (n.type === "ObjectPattern") {
			// (Destructured from a window or a document: const { location } = ev.view.)
			const from = n.parent.type === "VariableDeclarator" ? n.parent.init : n.parent.type === "AssignmentExpression" ? n.parent.right : null;
			if (from && otherWindow(from))
				for (const q of n.properties)
					if (q.type === "Property" && (WIN_URL.has(keyName(q)) || keyName(q) === null))
						bad(q, src(q), QUERY);
		} else if (n.type === "CallExpression" && n.callee.type === "MemberExpression"
			&& (propName(n.callee) === "setAttribute" || propName(n.callee) === "setAttributeNS")) {
			const i = propName(n.callee) === "setAttributeNS" ? 1 : 0, a = n.arguments[i];
			if (strLit(a) && /^http-equiv$/i.test(a.value))
				bad(n, near(n), "a meta http-equiv (a refresh to another URL)");
			else if (strLit(a) && LINK.test(a.value))
				linkWrite(n, n.arguments[i + 1]);
		} else if (n.type === "CallExpression" && n.callee.type === "MemberExpression" && n.callee.object.type === "Identifier"
			&& n.callee.object.name === "Object" && globals.has(n.callee.object) && propName(n.callee) === "assign") {
			for (const o of n.arguments.slice(1))
				if (o.type === "ObjectExpression")
					for (const q of o.properties)
						if (q.type === "Property" && LINK.test(keyName(q) || ""))
							linkWrite(n, q.value);
		} else if (n.type === "JSXAttribute" && n.name.type === "JSXIdentifier" && LINK.test(n.name.name)) {
			linkWrite(n, n.value && n.value.type === "JSXExpressionContainer" ? n.value.expression : n.value);
		} else if (n.type === "ImportExpression" && !strLit(n.source)) {
			bad(n, near(n), "a module imported by a computed name");
		} else if ((strLit(n) || n.type === "TemplateElement")) {
			const v = strLit(n) ? n.value : n.value.cooked || "";
			const first = n.type !== "TemplateElement" || n.parent.quasis[0] === n;
			if (/http-equiv/i.test(v))
				bad(n, near(n), "a meta http-equiv (a refresh to another URL)");
			else if (first && /^\?[\w-]+=/.test(v) && !/\s/.test(v))
				bad(n, near(n), "a query string written by hand: the query through urlparams.js");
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
