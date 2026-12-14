// The page's URL outside urlparams.js, checked on the syntax tree (A3w): a
// script is parsed with espree and its names resolved with eslint-scope, so
// a name is a global (window, location, ...) only where no declaration of
// the script binds it. Outside urlparams.js the page's URL may be used only
// in these ways:
//  - location (also window.location, self.location, ...): .hash, .origin,
//    .pathname, .reload(), and new URL("path", location.href) with a path
//    literal that is not empty and does not start with "#" or "?";
//  - window, self, globalThis, top, parent, frames, opener, document: by a
//    member of their own (window.addEventListener) other than location,
//    URL, documentURI, baseURI, defaultView, open; never as a value (given a
//    name, passed, spread, a computed member) except typeof;
//  - history.pushState / replaceState: the URL (third argument) a "#..."
//    literal; history itself by its members only;
//  - never: navigation, URLSearchParams, Function, eval, .searchParams,
//    .documentURI, .baseURI, .defaultView, .submit(), .requestSubmit(),
//    .httpEquiv, performance other than .now / .memory, Reflect on a global,
//    a string with http-equiv or starting with "?name=", an assignment to
//    .href or .action, .location of any object, .search of a URL or of the
//    location, history.state.url;
// and the exact texts ALLOW gives a file (each with why). Problems are
// reported as "FILE:LINE: reads or writes the page's URL itself (TEXT): ...".

import * as espree from "espree";
import * as eslintScope from "eslint-scope";

// The names that are the page's window or document.
const WIN = new Set(["window", "self", "globalThis", "top", "parent", "frames", "opener", "document"]);
// Globals with rules of their own (window.NAME is the same as NAME).
const SPECIAL = new Set(["location", "history", "navigation", "URLSearchParams", "Function", "eval", "Reflect", "performance"]);
// Members of window or document that are the page's URL or another window's.
const WIN_BAD = new Set(["location", "URL", "documentURI", "baseURI", "defaultView", "open"]);
// Globals not allowed at all.
const BANNED = new Set(["navigation", "URLSearchParams", "Function", "eval"]);
// Member names not allowed on any object.
const BAD_PROP = new Set(["searchParams", "documentURI", "baseURI", "defaultView", "submit", "requestSubmit", "httpEquiv"]);
// The location's members that read no query.
const LOC_READ = new Set(["hash", "origin", "pathname"]);
// Names that may not be destructured (a URL's or the location's parts).
const BAD_KEY = new Set(["location", "search", "searchParams", "href", "URL", "documentURI", "baseURI", "defaultView"]);

// Exact texts allowed in a file (the text of the flagged node or of a node
// around it), and why.
export const ALLOW = {
	"clang.js": { "new URL(url, location.href)": "the URL of clang's own files, resolved against the page" },
	"kit.js": {
		"new URL(base, location.href)": "the kit's base URL, resolved against the page",
		"e.location": "a cpio entry's own field",
	},
	"nav.js": { "url = location.href": "the URL as it is, put back unchanged as a history entry (a jump's own entry)" },
	"snapworker.js": { "self.location.search": "the worker's own URL's ?v= cache-buster, passed on to its wasm (not the page's)" },
	"util.js": { "new URL(import.meta.url).searchParams": "the module's own import URL (?v=<commit>), not the page's" },
	"sw.js": {
		"\"?v=\"": "the deploy stamp of the files the service worker caches",
		"url.searchParams": "a fetched request's URL (its ?v= stamp), not the page's",
	},
	"livedis.js": {
		"new Function(\"module\", \"exports\", \"require\", \"__dirname\", body)": "the site's own wasm-bindgen glue file, run as a CommonJS module",
	},
	"kitcpio.js": { "e.location": "a cpio entry's own field" },
	"dwarf.js": { "AT.location": "a DWARF attribute's name" },
	"dwarffuncs.js": { "AT.location": "a DWARF attribute's name" },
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
	// A node whose value may be the location or a URL (for .search).
	const urlish = (n, depth = 0) => {
		if (!n || depth > 4)
			return false;
		if (n.type === "NewExpression" && n.callee.type === "Identifier" && n.callee.name === "URL")
			return true;
		if (n.type === "CallExpression" && n.callee.type === "MemberExpression" && propName(n.callee) === "createElement")
			return true;
		if (n.type === "MemberExpression" && ["location", "href"].includes(propName(n)))
			return true;
		if (n.type === "Identifier") {
			if (globals.has(n))
				return n.name === "location" || WIN.has(n.name);
			const v = vars.get(n);
			return !!v && v.references.some((r) => r.writeExpr && r.writeExpr !== n && urlish(r.writeExpr, depth + 1));
		}
		return false;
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
			const u = a[2], ut = src(u);
			if (strLit(u) && u.value.startsWith("#"))
				return;
			if (HISTORY_OK[name] && Object.hasOwn(HISTORY_OK[name], ut)) {
				used.add(`${name}\0history\0${ut}`);
				return;
			}
			bad(up, `${src(up)}..., ${ut}`, "a hash (\"#...\") only, the query through urlparams.js");
		} else if (g === "performance") {
			if (isMember(up, n) && !up.computed && (pn === "now" || pn === "memory"))
				return;
			bad(n, near(n), "performance.now and .memory only (its navigation entries hold the URL)");
		} else if (g === "Reflect") {
			const call = isMember(up, n) && isCallee(up) ? up.parent : null;
			if (call && !call.arguments.some((x) => x.type === "Identifier" && globals.has(x)))
				return;
			bad(n, near(n), "Reflect on a global");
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
			if (pn === null) {
				if (n.computed && n.object.type === "Identifier" && globals.has(n.object) && (n.object.name === "location" || n.object.name === "history"))
					bad(n, near(n), QUERY);
				continue;
			}
			// (A member of a global, window.location or history.pushState: judged above as the global it names.)
			const of = globalOf(n.object);
			if (BAD_PROP.has(pn) || (pn === "URL" && !WIN.has(of)))
				bad(n, pn, "use urlparams.js");
			else if (pn === "location" && !WIN.has(of))
				bad(n, near(n.property), QUERY);
			else if (pn === "search" && !isCallee(n) && urlish(n.object))
				bad(n, near(n), QUERY);
			else if ((pn === "pushState" || pn === "replaceState") && of !== "history")
				bad(n, near(n), "history.pushState / replaceState of the global history only");
			else if (n.computed && ["location", "href", "search", "URL", "pushState", "replaceState", "assign", "replace"].includes(pn))
				bad(n, near(n), QUERY);
			if ((pn === "href" || pn === "action" || pn === "formAction") && n.parent.type === "AssignmentExpression" && n.parent.left === n) {
				const r = n.parent.right;
				const blob = r.type === "CallExpression" && r.callee.type === "MemberExpression" && r.callee.object.type === "Identifier"
					&& r.callee.object.name === "URL" && propName(r.callee) === "createObjectURL";
				if (!blob)
					bad(n.parent, src(n.parent), "a link or a form's URL written: the query through urlparams.js");
			}
			if (pn === "constructor" && isCallee(n))
				bad(n, near(n), "a constructor called by .constructor (Function)");
		} else if (n.type === "ObjectPattern") {
			for (const q of n.properties)
				if (q.type === "Property" && BAD_KEY.has(keyName(q)))
					bad(q, src(q), QUERY);
		} else if (n.type === "CallExpression" && n.callee.type === "MemberExpression" && propName(n.callee) === "setAttribute"
			&& strLit(n.arguments[0]) && /^(href|action|formaction|http-equiv)$/i.test(n.arguments[0].value)) {
			bad(n, near(n), "a link or a form's URL written: the query through urlparams.js");
		} else if (n.type === "ImportExpression" && !strLit(n.source)) {
			bad(n, near(n), "a module imported by a computed name");
		} else if ((strLit(n) || n.type === "TemplateElement")) {
			const v = strLit(n) ? n.value : n.value.cooked || "";
			const first = n.type !== "TemplateElement" || n.parent.quasis[0] === n;
			if (/http-equiv/i.test(v))
				bad(n, near(n), "a meta http-equiv (a refresh to another URL)");
			else if (first && /^\?[\w-]+=/.test(v))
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
