#!/usr/bin/env node
// The page's URL parameters go through urlparams.js (plan A3s). Fails when a
// page script outside urlparams.js reads or writes the page's query
// (location.search, URLSearchParams, a "?" written with history), when a
// parameter name is not in URL_PARAMS, when a module writes a parameter the
// table does not let it write, when a bulk write comes from a module not in
// URL_BULK_WRITERS, or when a table entry is read nowhere.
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
const RAW = [/\blocation\.search\b/, /\bURLSearchParams\b/, /\.searchParams\b/, /\b(?:replaceState|pushState)\([^)]*"\?"/, /\blocation\.(?:href|search)\s*=[^=]/];
const CALL = /\b(urlGet|urlHas|urlSet|urlDelete)\(\s*([^,)\s]+)/g;
const VALUES = /\burlValues\(/g;
const BULK = /\b(urlSetMany|urlRestore)\(/g;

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
		for (const rx of RAW) {
			const m = rx.exec(src);
			if (m)
				out.push(`${name}:${lineOf(m.index)}: reads or writes the page's URL itself (${m[0].trim()}): use urlparams.js`);
		}
	}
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
	for (const m of src.matchAll(BULK))
		if (!URL_BULK_WRITERS[name])
			out.push(`${name}:${lineOf(m.index)}: ${m[1]}() from a module not in urlparams.js URL_BULK_WRITERS`);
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
	];
	let bad = 0;
	for (const [name, text, want] of cases) {
		const got = checkFile(name, text, new Set());
		if (!got.some((x) => x.includes(want))) {
			console.error(`self-test: ${JSON.stringify(text)} gave ${JSON.stringify(got)}, want "${want}"`);
			bad++;
		}
	}
	const fine = checkFile("boot.js", "// location.search in a comment\nurlSet(\"kernel\", name);\nurlGet(\"mem\");", new Set());
	if (fine.length) {
		console.error("self-test: allowed code failed: " + JSON.stringify(fine));
		bad++;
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
