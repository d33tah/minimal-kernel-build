#!/usr/bin/env node
// The page's URL parameters go through urlparams.js (plan A3s). Fails when a
// page script outside urlparams.js reads or writes the page's query
// (location.search, URLSearchParams, a "?" written with history), when a
// parameter name is not in URL_PARAMS, when a module writes a parameter the
// table does not let it write, when a bulk write comes from a module not in
// URL_BULK_WRITERS or writes a parameter of a scope that table does not give
// it, when urlparams.js is imported under other names or one of its functions
// is used other than by a call by its name, or when a table entry is read
// nowhere. It reads the text with regular expressions (not a parser): the
// self-test holds every way past it found so far.
//
// Usage: node site/check-urlparams.mjs [--root DIR]   (default: this script's directory)
//        node site/check-urlparams.mjs --self-test    (each kind of breach fails, the site passes)

import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { URL_SCOPES, URL_PARAMS, URL_BULK_WRITERS } from "./urlparams.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const OWN = "urlparams.js";
// Scripts that read a URL that is not the page's: their own module or worker
// URL (?v=<commit>), or a fetched request's.
const OTHER_URL = {
	"util.js": "the module's own import URL (?v=)",
	"sw.js": "the requests the service worker answers",
	"snapworker.js": "the worker's own URL, passed on to its wasm",
};
// The page's own URL read or written another way. A3t: the verifier's plants
// that went through: location.href.split("?"), new URL(location.href).search,
// a replaceState of a template literal with "?".
// A3u: and the verifier's next plants: location destructured or given another
// name (`const { search } = location`, `const loc = location`), String(location),
// `${location}`, a URL in a variable written with history (HISTORY below).
const LOC = String.raw`(?:(?:window|self|globalThis|document)\.)?location`;
const RAW = [/\blocation\.search\b/, /\bURLSearchParams\b/, /\.searchParams\b/, /\b(?:replaceState|pushState)\([^;]*?[`"'][^`"'\n]*\?/,
	/\blocation\.(?:href|search)\s*=[^=]/, /\blocation\.href\b/, /\bdocument\.(?:URL|documentURI)\b/, /\blocation\s*\[/,
	/\blocation\.(?:toString|assign|replace)\(/, /\blocation\s*\+|\+\s*(?:window\.|self\.)?location\b(?!\.)/,
	// location as a value: given a name, destructured, passed, returned, in a template literal.
	new RegExp(String.raw`(?:[=(,:?]|\breturn|\$\{)\s*${LOC}\s*(?:[;,)}\]]|$)`, "m"), new RegExp(String.raw`\}\s*=\s*${LOC}\b`)];
// history.replaceState / pushState: the URL is its third argument. One that is
// not a literal hash ("#...") is the page's URL written another way, except
// these (file: the argument's exact text, and why).
const HISTORY = /\b(?:replaceState|pushState)\(/g;
const HISTORY_OK = {
	"nav.js": { url: "the URL as it was, put back unchanged (a jump's own entry)", "navHashNow()": "a hash (#...) of the view" },
	"tabs.jsx": { h: "navHashNow(): a hash (#...) of the view" },
};
// Uses of the whole URL that read no parameter: a base for new URL(path, base)
// (any script), and (by file) the exact text and why.
const RAW_BASE = /,\s*location\.href\s*\)/g;
const RAW_OK = {
	"nav.js": [["url = location.href", "the URL as it is, put back unchanged as a history entry (a jump's own entry)"]],
};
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
function checkFile(name, text, reads) {
	const out = [], src = code(text), lineOf = (i) => src.slice(0, i).split("\n").length;
	if (name === OWN)
		return out;
	if (!OTHER_URL[name]) {
		// (The allowed texts blanked to spaces: the line numbers stay.)
		let raw = src.replace(RAW_BASE, (t) => " ".repeat(t.length - 1) + ")");
		for (const [t] of RAW_OK[name] || [])
			raw = raw.split(t).join(" ".repeat(t.length));
		for (const rx of RAW) {
			const m = rx.exec(raw);
			if (m)
				out.push(`${name}:${lineOf(m.index)}: reads or writes the page's URL itself (${m[0].trim()}): use urlparams.js`);
		}
		for (const m of raw.matchAll(HISTORY)) {
			const url = lastArg(raw, m.index + m[0].length);
			if (url !== null && !/^(["'`])#[^"'`$]*\1$/.test(url) && !(HISTORY_OK[name] && url in HISTORY_OK[name]))
				out.push(`${name}:${lineOf(m.index)}: writes the page's URL itself (${m[0]}..., ${url}): a hash ("#...") only, the query through urlparams.js`);
		}
	}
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

// The text of the last argument of the call whose arguments start at text[i]
// (after its "("), trimmed; null when it has fewer than three. Brackets and
// strings are skipped over (not a parser: enough for a history call).
function lastArg(text, i) {
	const args = [];
	let depth = 0, start = i, quote = null;
	for (; i < text.length; i++) {
		const c = text[i];
		if (quote) {
			if (c === "\\")
				i++;
			else if (c === quote)
				quote = null;
		} else if (c === "\"" || c === "'" || c === "`")
			quote = c;
		else if ("([{".includes(c))
			depth++;
		else if (depth > 0 && ")]}".includes(c))
			depth--;
		else if (depth === 0 && (c === "," || c === ")")) {
			args.push(text.slice(start, i).trim());
			start = i + 1;
			if (c === ")")
				break;
		}
	}
	return args.length >= 3 ? args[args.length - 1] : null;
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
		.filter((f) => /^[^/]+\.(js|jsx)$/.test(f) && f !== "app.bundle.js");
	const reads = new Set(), out = [...checkTable()];
	for (const f of files)
		out.push(...checkFile(f, readFileSync(join(root, f), "utf8"), reads));
	for (const k of Object.keys(URL_PARAMS))
		if (!reads.has(k))
			out.push(`URL_PARAMS.${k}: read by no module (urlGet, urlHas or urlValues): drop it`);
	return { files: files.length, out };
}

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
	];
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
		["bookmarks.js", "return location.origin + location.pathname + \"?kernel=\" + k;"],
		["bookmarks.js", "history.replaceState(history.state, \"\", \"#machine\");"],
		["tabs.jsx", "const h = navHashNow();\nhistory.replaceState(history.state, \"\", h);"],
		["nav.js", "history.replaceState({ nav: -1, id: NAV_ID }, \"\", url);\nhistory.pushState({ nav: navAt, id: NAV_ID }, \"\", navHashNow());"],
		["kitcpio.js", "e = { type: \"file\", name: w[1], location: w[2] };\nconst b = files.get(e.location);"],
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
