#!/usr/bin/env node
// The page's URL parameters go through urlparams.js (plan A3s). Fails when a
// page script outside urlparams.js reads or writes the page's query
// (location.search, URLSearchParams, a "?" written with history), when a
// parameter name is not in URL_PARAMS, when a module writes a parameter the
// table does not let it write, when a bulk write comes from a module not in
// URL_BULK_WRITERS or writes a parameter of a scope that table does not give
// it, when urlparams.js is imported under other names or one of its functions
// is used other than by a call by its name, or when a table entry is read
// nowhere. The table's API is read with regular expressions; the page's URL
// itself is checked on the syntax tree by urlcheck-ast.mjs (A3w: the regular
// expressions and the small lexer of A3t..A3v found only the ways tried so
// far; the verifier's next 25 plants went through). The self-test holds
// every way past it found so far.
//
// Usage: node site/check-urlparams.mjs [--root DIR]   (default: this script's directory)
//        node site/check-urlparams.mjs --self-test    (each kind of breach fails, the site passes)

import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { URL_SCOPES, URL_PARAMS, URL_BULK_WRITERS } from "./urlparams.js";
import { checkUrlAst, unusedAllow } from "./urlcheck-ast.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const OWN = "urlparams.js";
const API = ["urlGet", "urlHas", "urlSet", "urlDelete", "urlValues", "urlSetMany", "urlSaved", "urlRestore"];
const CALL = /\b(urlGet|urlHas|urlSet|urlDelete)\(\s*([^,)\s]+)/g;
const VALUES = /\burlValues\(/g;
const BULK = /\b(urlSetMany|urlRestore)\(/g;
// An import of urlparams.js (its names may be renamed there: " as ").
const IMPORT = /\bimport\s*(\{[^}]*\}|\*\s*as\s+\w+)\s*from\s*["']\.\/urlparams\.js["']/g;
// An API name used other than by a call by its own name (A3t: `const put = urlSet; put("kernel", ...)` went through).
const ALIAS = new RegExp(`\\b(${API.join("|")})\\b(?!\\s*\\()`, "g");

// The text of a script without its comments (strings and regular expressions kept as they are).
function code(text) {
	return text.split("\n").map((line) => {
		const t = line.trimStart();
		return t.startsWith("//") || t.startsWith("*") || t.startsWith("/*") ? "" : line.replace(/\s\/\/ .*$/, "");
	}).join("\n");
}

// The problems of one script (name: its file name, text: its source).
function checkFile(name, text, reads, used = new Set()) {
	const out = [], src = code(text), lineOf = (i) => src.slice(0, i).split("\n").length;
	if (name === OWN)
		return out;
	// The page's URL itself, on the syntax tree (urlcheck-ast.mjs).
	out.push(...checkUrlAst(name, text, used));
	// The API by its own names only: no renamed or namespace import, no alias.
	const imports = [...src.matchAll(IMPORT)];
	for (const m of imports)
		if (/\bas\b/.test(m[1]))
			out.push(`${name}:${lineOf(m.index)}: imports urlparams.js under other names (${m[1].replace(/\s+/g, " ")}): import its functions by their own names`);
	const rest = imports.reduce((t, m) => t.slice(0, m.index) + " ".repeat(m[0].length) + t.slice(m.index + m[0].length), src);
	for (const m of rest.matchAll(ALIAS))
		out.push(`${name}:${lineOf(m.index)}: ${m[1]} used other than by a call by its name (an alias, a value passed on): call it where the parameter is named`);
	for (const m of src.matchAll(CALL)) {
		const [, fn, arg] = m, at = `${name}:${lineOf(m.index)}`;
		const lit = /^"([a-z0-9_]+)"$/.exec(arg);
		if (!lit) {
			out.push(`${at}: ${fn}(${arg}): the parameter must be named by a string literal`);
			continue;
		}
		const p = URL_PARAMS[lit[1]];
		if (!p) {
			out.push(`${at}: ?${lit[1]}= is not in urlparams.js URL_PARAMS`);
			continue;
		}
		if (fn === "urlGet" || fn === "urlHas")
			reads.add(lit[1]);
		else if (!p.writers.includes(name))
			out.push(`${at}: ${name} writes ?${lit[1]}= (scope ${p.scope}); URL_PARAMS lets only ${p.writers.join(", ") || "no module"} write it`);
	}
	// urlValues(LIST): the list's names count as read where LIST is a literal array in the file.
	for (const m of src.matchAll(VALUES)) {
		const arg = src.slice(m.index + m[0].length).split(")")[0].trim();
		const list = /^\[([^\]]*)\]$/.exec(arg) || (/^\w+$/.test(arg) ? new RegExp("const " + arg + " = \\[([^\\]]*)\\]").exec(src) : null);
		if (!list) {
			out.push(`${name}:${lineOf(m.index)}: urlValues(${arg}): give a literal array, or a const array of literals in this file`);
			continue;
		}
		for (const s of list[1].matchAll(/"([^"]*)"/g)) {
			if (!URL_PARAMS[s[1]])
				out.push(`${name}:${lineOf(m.index)}: ?${s[1]}= is not in urlparams.js URL_PARAMS`);
			else
				reads.add(s[1]);
		}
	}
	for (const m of src.matchAll(BULK)) {
		const at = `${name}:${lineOf(m.index)}`, scopes = URL_BULK_WRITERS[name];
		if (!scopes) {
			out.push(`${at}: ${m[1]}() from a module not in urlparams.js URL_BULK_WRITERS`);
			continue;
		}
		if (m[1] !== "urlSetMany")
			continue;
		// A3t: the names it writes, each of a scope the module may write in bulk (a plant writing ?kernel=
		// from replayset.js went through): a literal object's keys, else the names of the module's
		// urlValues() lists (what it read is all it can put back).
		const arg = src.slice(m.index + m[0].length);
		const lit = /^\s*\{([^{}]*)\}\s*\)/.exec(arg);
		// (And any parameter's name written as a string in the call.)
		const call = arg.split(";")[0], named = [...call.matchAll(/["'`]([a-z0-9_]+)["'`]/g)].map((x) => x[1]).filter((k) => URL_PARAMS[k]);
		const names = lit ? [...lit[1].matchAll(/(?:^|,)\s*["']?([a-z0-9_]+)["']?\s*:/g)].map((x) => x[1]) : valuesNames(src).concat(named);
		if (lit && /\.\.\.|\[/.test(lit[1]))
			out.push(`${at}: urlSetMany({...}) with a spread or a computed name: name each parameter`);
		if (!lit && !names.length)
			out.push(`${at}: urlSetMany(${arg.split(")")[0].trim()}): give a literal object, or read the names with urlValues(LIST) in this file`);
		for (const k of names) {
			const p = URL_PARAMS[k];
			if (p && !scopes.includes(p.scope))
				out.push(`${at}: urlSetMany writes ?${k}= (scope ${p.scope}); URL_BULK_WRITERS lets ${name} write only ${scopes.join(", ")} in bulk`);
			else if (!p)
				out.push(`${at}: ?${k}= is not in urlparams.js URL_PARAMS`);
		}
	}
	return out;
}

// The names of a file's urlValues(LIST) lists (literal arrays, or const arrays of literals in the file).
function valuesNames(src) {
	const out = [];
	for (const m of src.matchAll(VALUES)) {
		const arg = src.slice(m.index + m[0].length).split(")")[0].trim();
		const list = /^\[([^\]]*)\]$/.exec(arg) || (/^\w+$/.test(arg) ? new RegExp("const " + arg + " = \\[([^\\]]*)\\]").exec(src) : null);
		if (list)
			out.push(...[...list[1].matchAll(/"([^"]*)"/g)].map((s) => s[1]));
	}
	return out;
}

function checkTable() {
	const out = [];
	for (const [k, p] of Object.entries(URL_PARAMS)) {
		if (!URL_SCOPES.includes(p.scope))
			out.push(`URL_PARAMS.${k}: scope ${p.scope} is not one of ${URL_SCOPES.join(", ")}`);
		if (!Array.isArray(p.writers))
			out.push(`URL_PARAMS.${k}: no writers list`);
	}
	for (const [f, scopes] of Object.entries(URL_BULK_WRITERS))
		for (const s of scopes)
			if (!URL_SCOPES.includes(s))
				out.push(`URL_BULK_WRITERS["${f}"]: scope ${s} is not one of ${URL_SCOPES.join(", ")}`);
	return out;
}

function checkSite(root) {
	const files = execFileSync("git", ["-C", root, "ls-files", "-z", "--", "."], { encoding: "utf8" }).split("\0")
		.filter((f) => /^(?:markup\/)?[^/]+\.(js|jsx)$/.test(f) && f !== "app.bundle.js");
	const reads = new Set(), used = new Set(), out = [...checkTable()];
	for (const f of files)
		out.push(...checkFile(f, readFileSync(join(root, f), "utf8"), reads, used));
	out.push(...unusedAllow(used, files));
	for (const k of Object.keys(URL_PARAMS))
		if (!reads.has(k))
			out.push(`URL_PARAMS.${k}: read by no module (urlGet, urlHas or urlValues): drop it`);
	return { files: files.length, out };
}

// The verifier's plants (A3u: scratchpad v3v/plants.py; A3v: v3v/plants2.py).
const PLANTS = [
	"export function v3uA() { const { search } = location; return search; }",
	"export function v3uA() { const { href } = window.location; return href; }",
	"export function v3uA() { const loc = location; return loc.search; }",
	"export function v3uA() { const w = window; return w.location.search; }",
	"export function v3uA() { const u = '?kernel=hello'; history.replaceState(null, '', u); }",
	"export function v3uA() { return String(location).split('?')[1]; }",
	"export function v3uA() { return `${location}`.split('?')[1]; }",
	"export function v3uA() { return document.baseURI.split('?')[1]; }",
	"export function v3uA() { const [l] = [location]; return l.search; }",
	"export function v3uA() { return { ...location }.search; }",
	"import * as U from './urlparams.js';\nexport function v3uA() { U.urlSet('kernel', 'hello'); }",
	"export function v3uA(x) { history.pushState({}, '', x); }",
	"export function v3uA() { return navigation.currentEntry.url.split('?')[1]; }",
	"export function v3vA() { return document.baseURI.split('?')[1]; }",
	"export function v3vA() { const [l] = [location]; return l.search; }",
	"export function v3vA() { return { ...location }.search; }",
	"export function v3vA() { return navigation.currentEntry.url.split('?')[1]; }",
	"export function v3vA() { const w = window; return w.location.search; }",
	"export function v3vA() { return location.host; }",
	"export function v3vA() { const { location: l } = window; return l.search; }",
	"export function v3vA() { const {location:l} = self; return l.href; }",
	"export function v3vA() { return window[\"location\"].search; }",
	"export function v3vA() { return globalThis[`location`][`search`]; }",
	"export function v3vA() { return self['loc' + 'ation'].href.split('?')[1]; }",
	"export function v3vA() { return Reflect.get(window, 'location').search; }",
	"export function v3vA() { return new URL('', location.href).search; }",
	"export function v3vA() { return new URL('#x', location.href).search; }",
	"export function v3vA() { return performance.getEntriesByType('navigation')[0].name.split('?')[1]; }",
	"export function v3vA() { return Function('return loc' + 'ation.search')(); }",
	"export function v3vA() { return document.defaultView.location.search; }",
	"export function v3vA() { return top.location.search; }",
	"export function v3vA() { return Object.getOwnPropertyDescriptor(window, 'location').get.call(window).search; }",
	"export function v3vA() { location.hash = '?kernel=hello'; }",
	"export function v3vA() { const a = document.createElement('a'); a.href = ''; return a.search; }",
	"export function v3vA() { window.open('?kernel=hello', '_self'); }",
	"export function v3vA() { document.head.insertAdjacentHTML('beforeend', '<meta http-equiv=refresh content=\"0;url=?kernel=hello\">'); }",
	"export function v3vA() { const f = document.createElement('form'); f.action = '?kernel=hello'; document.body.append(f); f.submit(); }",
	"export function v3vA() { return history.state && history.state.url; }",
	// (Kin of the plants above.)
	"export function v() { return eval('loc' + 'ation.search'); }",
	"export function v() { const h = history; h.replaceState(null, '', '?kernel=hello'); }",
	"export function v() { return new URLSearchParams(window.location.search).get('kernel'); }",
	"export function v() { return (() => 0).constructor('return location.search')(); }",
	"export function v() { setTimeout('location.search', 0); }",
	"export function v() { return document.URL; }",
	"export function v() { return parent.document.location.href; }",
	"export function v() { history[\"replaceState\"](null, '', '?kernel=hello'); }",
	"export function v() { const m = document.createElement('meta'); m.httpEquiv = 'refresh'; }",
];

function selfTest() {
	const cases = [
		["a.js", "const q = new URLSearchParams(location.search);", "reads or writes the page's URL itself"],
		["a.js", "history.replaceState(null, \"\", \"?\" + p);", "reads or writes the page's URL itself"],
		["a.js", "urlGet(\"nosuch\");", "is not in urlparams.js URL_PARAMS"],
		["a.js", "urlGet(name);", "must be named by a string literal"],
		["a.js", "urlSet(\"kernel\", \"hello\");", "lets only"],
		["a.js", "urlSetMany({ speed: null });", "URL_BULK_WRITERS"],
		["a.js", "const L = [\"nosuch\"];\nurlValues(L);", "is not in urlparams.js URL_PARAMS"],
		// A3t: the verifier's plants that went through, and their kin.
		["replayset.js", "urlSetMany({ kernel: k });", "URL_BULK_WRITERS lets replayset.js write only"],
		["replayset.js", "const RS_URL = [\"mips\", \"kernel\"];\nconst v = urlValues(RS_URL);\nurlSetMany(Object.fromEntries(Object.entries(v)));",
			"urlSetMany writes ?kernel="],
		["replayset.js", "urlSetMany(Object.fromEntries([[\"kernel\", k]]));", "urlSetMany writes ?kernel="],
		["replayset.js", "urlSetMany({ ...was, speed: null });", "spread or a computed name"],
		["replayset.js", "urlSetMany(x);", "give a literal object"],
		["a.js", "const q = location.href.split(\"?\")[1];", "reads or writes the page's URL itself"],
		["a.js", "const put = urlSet;\nput(\"kernel\", \"hello\");", "used other than by a call by its name"],
		["a.js", "import { urlSet as put } from \"./urlparams.js\";\nput(\"kernel\", \"hello\");", "imports urlparams.js under other names"],
		["a.js", "import * as U from \"./urlparams.js\";\nU.urlSet(\"kernel\", \"hello\");", "imports urlparams.js under other names"],
		["a.js", "history.replaceState(null, \"\", `?kernel=${k}`);", "reads or writes the page's URL itself"],
		["a.js", "const s = new URL(location.href).search;", "reads or writes the page's URL itself"],
		["a.js", "const u = document.URL;", "reads or writes the page's URL itself"],
		["a.js", "const u = \"\" + location;", "reads or writes the page's URL itself"],
		["a.js", "location.assign(\"?kernel=hello\");", "reads or writes the page's URL itself"],
		// A3u: the verifier's plants that went through the A3t check.
		["a.js", "const { search } = location;", "reads or writes the page's URL itself"],
		["a.js", "const { href: h } = window.location;", "reads or writes the page's URL itself"],
		["a.js", "const loc = location;\nconst q = loc.search;", "reads or writes the page's URL itself"],
		["a.js", "const loc = window.location\nconst q = loc.search", "reads or writes the page's URL itself"],
		["a.js", "readQuery(location);", "reads or writes the page's URL itself"],
		["a.js", "const s = String(location);", "reads or writes the page's URL itself"],
		["a.js", "const s = `${location}`;", "reads or writes the page's URL itself"],
		["a.js", "const s = `${window.location}`.split(\"?\")[1];", "reads or writes the page's URL itself"],
		["a.js", "history.replaceState(null, \"\", u);", "writes the page's URL itself"],
		["a.js", "history.pushState({ a: 1, b: [2, 3] }, \"\", base + q);", "writes the page's URL itself"],
		["tabs.jsx", "history.replaceState(null, \"\", u);", "writes the page's URL itself"],
		// A3v: the verifier's plants that went through the A3u check, and kin the whitelist catches.
		["a.js", "export function v() { return document.baseURI.split('?')[1]; }", "(baseURI)"],
		["a.js", "export function v() { const [l] = [location]; return l.search; }", "(location]"],
		["a.js", "export function v() { return { ...location }.search; }", "(location }"],
		["a.js", "export function v() { return navigation.currentEntry.url.split('?')[1]; }", "(navigation)"],
		["a.js", "export function v() { const w = window; return w.location.search; }", "(location.search"],
		["a.js", "const s = window.document.documentURI;", "documentURI)"],
		["a.js", "const h = location.host + location.port;", "(location.host"],
		["a.js", "const q = `x${location.host}`;", "(location.host"],
		// (The A3v lexer's cases: a regular expression with a quote, a division, a template's ${...}.)
		["a.js", "const r = /[\"']/, h = location.host;", "(location.host"],
		["a.js", "const r = a / 2, h = location.host;", "(location.host"],
		["a.js", "const t = `a ${b ? `c` : d} e`, h = location.host;", "(location.host"],
	];
	// A3w: the verifier's plants (v3u, v3v), each put in a page module: every one must be flagged.
	for (const text of PLANTS)
		cases.push(["bmwhy.js", text, text.includes("urlparams.js") ? "imports urlparams.js under other names" : "reads or writes the page's URL itself"]);
	let bad = 0;
	for (const [name, text, want] of cases) {
		const got = checkFile(name, text, new Set());
		if (!got.some((x) => x.includes(want))) {
			console.error(`self-test: ${JSON.stringify(text)} gave ${JSON.stringify(got)}, want "${want}"`);
			bad++;
		}
	}
	const fines = [
		["boot.js", "// location.search in a comment\nimport { urlGet, urlSet } from \"./urlparams.js\";\nurlSet(\"kernel\", name);\nurlGet(\"mem\");"],
		["replayset.js", "const RS_URL = [\"mips\", \"rtc\"];\nconst v = urlValues(RS_URL);\nurlSetMany(Object.fromEntries(Object.entries(v)));\nurlSetMany({ speed: null, seed: \"1\" });"],
		["kit.js", "const at = (p) => new URL(p, new URL(base, location.href)).href;"],
		["nav.js", "const before = navCapture(), url = location.href;\nhistory.pushState({ nav: 0 }, \"\", url);"],
		["bookmarks.js", "function bmLink(k) {\n\treturn location.origin + location.pathname + \"?kernel=\" + k;\n}"],
		["bookmarks.js", "history.replaceState(history.state, \"\", \"#machine\");"],
		["tabs.jsx", "const h = navHashNow();\nhistory.replaceState(history.state, \"\", h);"],
		["nav.js", "history.replaceState({ nav: -1, id: NAV_ID }, \"\", url);\nhistory.pushState({ nav: navAt, id: NAV_ID }, \"\", navHashNow());"],
		["kitcpio.js", "e = { type: \"file\", name: w[1], location: w[2] };\nconst b = files.get(e.location);"],
		// A3v: the word in text, a regular expression or a template's text is no use of the URL.
		["a.js", "const t = \"its location here is \" + x;\nconst r = /location\\.search/;\nconst u = `the location ${x} is`;"],
		["tabs.jsx", "if (location.hash !== h)\n\tlocation.reload();\nconst o = location.origin + location.pathname;"],
		// A3w: names bound in the script are not the globals; a window's own members; a search of the page's own objects.
		["a.js", "const location = { search: 1 };\nexport const s = location.search;\nfunction f(window) { return window[k]; }"],
		["a.js", "window.addEventListener(\"load\", f);\nself.postMessage(x);\nif (typeof window !== \"undefined\") document.title = t;"],
		["a.js", "const w = new URL(\"clang/clang.wasm\", location.href).href;\nconst t = performance.now();"],
		["mevview.js", "const g = { search: \"\" };\nif (!g.search.includes(f)) g.search = [a, b].join(\" \");"],
		["a.jsx", "export const A = () => <a href=\"#machine\" className=\"x\">{location.hash}</a>;"],
		["a.js", "a.href = URL.createObjectURL(blob);\na.download = name;"],
	];
	for (const [name, text] of fines) {
		const fine = checkFile(name, text, new Set());
		if (fine.length) {
			console.error("self-test: allowed code failed: " + JSON.stringify(fine));
			bad++;
		}
	}
	return bad;
}

const args = process.argv.slice(2);
if (args.includes("--self-test")) {
	const bad = selfTest();
	console.log(bad ? `self-test: ${bad} failed` : "self-test: ok");
	process.exit(bad ? 1 : 0);
}
const ri = args.indexOf("--root");
const { files, out } = checkSite(ri >= 0 ? args[ri + 1] : HERE);
for (const x of out)
	console.error(x);
console.log(`${files} scripts, ${Object.keys(URL_PARAMS).length} URL parameters: ${out.length ? out.length + " problems" : "ok"}`);
process.exit(out.length ? 1 : 0);
