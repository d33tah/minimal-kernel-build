#!/usr/bin/env node
// The page's URL parameters go through urlparams.js (plan A3s).
//
// What it guarantees: the page's own code uses the page's URL only through
// urlparams.js, and urlparams.js only by the parameters and writers its
// tables name, for the forms an AST check decides soundly (plan A3y).
// In scope:
//  - direct reads and writes of location, history (and navigation, the
//    Navigation API), document.URL, document.documentURI and any .baseURI;
//  - the same reached through window, document, globalThis, self, top,
//    parent, frames, opener, .defaultView, .ownerDocument, .contentWindow,
//    .contentDocument, getRootNode() and .view (.view for its .location
//    only), with their aliases, destructurings and computed keys, and
//    Reflect.* on them; performance.getEntries* and PerformanceObserver;
//  - string building of page URLs ('index.html' + q, '?...' + q, `?k=${x}`)
//    only where passed to those (a history entry's URL, location.hash,
//    new URL(path, location.href); open() and other location uses fail
//    whatever the value).
// Out of scope, with the reason (the browser tests cover them):
//  - DOM-resolved URLs: a link's or a form's URL (a.href = u, JSX href={u},
//    a.search or a.href read after a relative assignment, form.action,
//    button.formAction, img.src, setAttribute, form.submit(), a meta
//    refresh): the DOM makes the URL at run time, and links with a variable
//    URL are ordinary code;
//  - network URLs (fetch, Request, XMLHttpRequest, EventSource and their
//    .url / .responseURL): the URL of a request;
//  - strings run as code (eval, Function, setTimeout("..."), data: imports,
//    document.write, handlers in innerHTML): a static check cannot see into
//    a string; the CSP and review cover them;
//  - a node that may be a window only at run time (el.parentNode.location,
//    ev.target.location, rec.document.URL on a plain object) and .view's
//    members other than .location (ed.view.history, panel.view.open):
//    catching them flags ordinary objects with the same member names;
//  - a window reached by a member passed to a function other than
//    Reflect.*: the value is not followed across calls.
// A form listed out of scope is not reopened.
// The page's URL itself is checked on the syntax tree by urlcheck-ast.mjs
// (its header lists each rule). This script adds the table's API, read with
// regular expressions: it fails when a parameter name is not in URL_PARAMS,
// when a module writes a parameter the table does not let it write, when a
// bulk write comes from a module not in URL_BULK_WRITERS or writes a
// parameter of a scope that table does not give it, when urlparams.js is
// imported under other names or one of its functions is used other than by
// a call by its name, or when a table entry is read nowhere. The self-test
// runs every in-scope plant of the verifiers (A3u..A3y) and ordinary code
// that must pass, and lists the out-of-scope plants with their reason.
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
const API = ["urlGet", "urlHas", "urlSet", "urlDelete", "urlValues", "urlSetMany", "urlSaved", "urlRestore", "urlPin", "urlKeep"];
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
	"export function v3vA() { return document.defaultView.location.search; }",
	"export function v3vA() { return top.location.search; }",
	"export function v3vA() { return Object.getOwnPropertyDescriptor(window, 'location').get.call(window).search; }",
	"export function v3vA() { location.hash = '?kernel=hello'; }",
	"export function v3vA() { window.open('?kernel=hello', '_self'); }",
	"export function v3vA() { return history.state && history.state.url; }",
	// (Kin of the plants above.)
	"export function v() { const h = history; h.replaceState(null, '', '?kernel=hello'); }",
	"export function v() { return new URLSearchParams(window.location.search).get('kernel'); }",
	"export function v() { return document.URL; }",
	"export function v() { return parent.document.location.href; }",
	"export function v() { history[\"replaceState\"](null, '', '?kernel=hello'); }",
	// A3x: the verifier's v3w plants in scope (scratchpad v3w/plants3.mjs).
	"export function v() { return \\u006Cocation.search; }",
	"with (window) { var q = location.search; }",
	"export function v(ev) { return ev.view.location.search; }",
	"export function v() { const k = 'search'; return location[k]; }",
	"export function v(el) { return el.getRootNode()['U' + 'RL'].split('?')[1]; }",
	"export function v() { return document.body.ownerDocument['loc' + 'ation'].href; }",
	"export function v() { return Reflect.get(document.body.ownerDocument, 'URL'); }",
	"export function v() { return document.location.search; }",
	"export function v() { const h = history.replaceState.bind(history); h(null, '', '?k=1'); }",
	"export function v() { const f = document.createElement('iframe'); f.src = ''; document.body.append(f); return f.contentDocument.URL; }",
	"export function v(el) { return el.ownerDocument.defaultView.location.search; }",
	// (Kin: a name given the window, a destructured view, a JSX attribute, a form's action.)
	"export function v(el) { const d = el.ownerDocument; return d.location.search; }",
	"export function v(ev) { const { view } = ev; return view.history.length && view.location.href; }",
	"export function v(f) { const { location: l } = f.contentWindow; return l.search; }",
	"export function v(f) { return f.contentWindow.location.href; }",
	"export function v() { return performance.getEntriesByType('navigation')[0].name; }",
	"export function v() { new PerformanceObserver((l) => l.getEntries()).observe({ type: 'navigation' }); }",
	// A3y: the verifier's v3x plants in scope (scratchpad v3x/plants4.py).
	"export function v() { open('?kernel=hello', '_self'); }",
	"export function v() { return window.window.location.search; }",
	"export function v() { return location?.search; }",
	"export function v() { return (0, location).search; }",
	"export function v(c) { return (c ? window : self).location.search; }",
	"export function v() { return location.toString(); }",
	"export function v() { return JSON.stringify(location); }",
	"export function v() { location.href = 'index.html?kernel=hello'; }",
	"export function v() { location.search = '?kernel=hello'; }",
	"export function v() { window.location = '?kernel=hello'; }",
	"export function v() { document.location = '?kernel=hello'; }",
	"export function v() { history.replaceState.call(history, null, '', '?kernel=hello'); }",
	"export function v() { Reflect.apply(history.replaceState, history, [null, '', '?kernel=hello']); }",
	"export function v() { const { replaceState } = history; replaceState.call(history, null, '', '?k=1'); }",
	"export function v() { window.history.pushState(null, '', '?kernel=hello'); }",
	"export function v() { history.replaceState(null, '', location.pathname + '?kernel=hello'); }",
	"export function v() { return new URL(location).searchParams.get('kernel'); }",
	"export function v() { return document['URL']; }",
	"export function v() { return globalThis.document.URL; }",
	"export function v() { navigator.share({ url: location.href }); }",
	// (Kin: page URLs built and passed to a navigation sink, a location write, a view destructured.)
	"export function v(q) { history.pushState(null, '', 'index.html' + q); }",
	"export function v(k) { history.replaceState(null, '', `?kernel=${k}`); }",
	"export function v(q) { window.open('index.html' + q, '_self'); }",
	"export function v(q) { location.assign('?' + q); }",
	"export function v() { location.pathname = '/x'; }",
	"export function v(ev) { const { location: l } = ev.view; return l.search; }",
	"export function v(f) { return f.contentWindow.document.location.href; }",
];
// A3x: the verifier's v3w plants out of scope, with the reason (--self-test lists them and asserts nothing about them).
const OUT_OF_SCOPE = [
	["new Request('').url.split('?')[1]", "network: a request's URL"],
	["(await fetch('')).url.split('?')[1]", "network: a response's URL (a fetch of \"\" is a network read)"],
	["new EventSource('').url", "network: a stream's URL"],
	["x.open('GET', '', false); x.send(); x.responseURL", "network: a response's URL"],
	["import('data:text/javascript,export default location.search')", "a string run as code (CSP: no data: scripts)"],
	["document.write('<script>alert(location.search)<\\/script>')", "a string run as code (CSP, review)"],
	["el.innerHTML = '<img src=x onerror=\"fetch(location.search)\">'", "a string run as code (CSP: no inline handlers)"],
	// A3y: forms the narrowed scope leaves out (A3w..A3x plants).
	["export function v3vA() { return Function('return loc' + 'ation.search')(); }", "a string run as code (CSP, review)"],
	["export function v3vA() { const a = document.createElement('a'); a.href = ''; return a.search; }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v3vA() { document.head.insertAdjacentHTML('beforeend', '<meta http-equiv=refresh content=\"0;url=?kernel=hello\">'); }", "DOM-resolved: markup the DOM turns into a navigation (a meta refresh; browser tests)"],
	["export function v3vA() { const f = document.createElement('form'); f.action = '?kernel=hello'; document.body.append(f); f.submit(); }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v() { return eval('loc' + 'ation.search'); }", "a string run as code (CSP, review)"],
	["export function v() { return (() => 0).constructor('return location.search')(); }", "a string run as code (CSP, review)"],
	["export function v() { setTimeout('location.search', 0); }", "a string run as code (CSP, review)"],
	["export function v() { const m = document.createElement('meta'); m.httpEquiv = 'refresh'; }", "DOM-resolved: a meta refresh (browser tests)"],
	["export function v() { const a = document.createElement('a'); a.setAttributeNS(null, 'href', '?' + 'kernel=hello'); a.click(); }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v() { const a = document.createElement('a'); Object.assign(a, { href: '?' + 'kernel=hello' }); a.click(); }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v() { const a = document.createElement('a'); Object.assign(a, { href: '' }); return a.href.split('?')[1]; }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v(a) { a.attributes.href.value = '?' + 'kernel=hello'; a.click(); }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v(a) { a.setAttribute('href', `?kernel=${k}`); }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v(f) { f.action = ''; f.requestSubmit(); }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export const A = () => <a href={'?' + 'kernel=hello'}>x</a>;", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export const A = () => <a href=\"\">x</a>;", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export const F = () => <form action={`?kernel=${k}`}><button formAction=\"?mem=64\">x</button></form>;", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	// A3y: the verifier's v3x plants out of scope.
	["export function v(q) { const a = document.createElement('a'); a.href = 'index.html' + q; a.click(); }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v() { const a = document.createElement('a'); a.href = 'index.html?kernel=hello'; a.click(); }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v() { const a = document.createElement('a'); a.href = '#'; return a.search; }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v(id) { const a = document.createElement('a'); a.href = '#' + id; return a.href.split('?')[1]; }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v() { return document.createElement('form').action.split('?')[1]; }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v() { return document.createElement('button').formAction; }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v() { const i = new Image(); i.src = ''; return i.src.split('?')[1]; }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v() { return document.documentElement.parentNode.location.search; }", "a node that may be a window only at run time (parentNode): .location of any parentNode would flag ordinary trees"],
	["export function v() { addEventListener('popstate', (e) => console.log(e.target.location.search)); }", "a node that may be a window only at run time (ev.target): .location of any target would flag ordinary objects"],
	["export function v() { const a = document.createElement('a'); a.href = '#'; a.search = '?kernel=hello'; a.click(); }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v() { const l = document.createElement('link'); l.href = ''; return l.href; }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v(f) { f.setAttribute('action', '?kernel=hello'); }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export function v() { const a = document.createElement('area'); a.href = '?kernel=hello'; a.click(); }", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export const F = () => <form ref={(f) => f && console.log(f.action)} />;", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
	["export const A = () => <a href=\"index.html?kernel=hello\">x</a>;", "DOM-resolved: a link's or a form's URL, made by the DOM at run time (browser tests)"],
];
// A3x: the verifier's v3w ordinary code: none may be flagged.
const LEGIT = [
	["a.js", "export function v({ search, limit }) { return search + limit; }"],
	["a.js", "export function v(link) { const { href } = link; return href; }"],
	["a.js", "export function v(el, id) { el.href = '#' + id; }"],
	["a.js", "export function v() { performance.mark('x'); return performance.timeOrigin; }"],
	["a.js", "export async function v(u) { const r = await fetch(u); return new URL(r.url).search; }"],
	["a.js", "export function v(r) { return new URL(r.url).searchParams.get('v'); }"],
	["a.js", "export const T = '?speed=full in the URL runs at full speed';"],
	["a.js", "export function v(entry) { return entry.location; }"],
	["a.js", "export function v() { return window.location.hash + location.origin; }"],
	["a.js", "export const u = new URL('kernels.json', location.href).href;"],
	["a.js", "export const has = typeof location !== 'undefined' && typeof window !== 'undefined';"],
	["a.js", "export function v(id) { history.replaceState(history.state, '', '#' + id); }"],
	["a.jsx", "export const A = ({ id }) => <a href={'#' + id}>x</a>;"],
	["a.js", "export const dark = window.matchMedia('(prefers-color-scheme: dark)').matches && document.title;"],
	["a.js", "export function v(b) { const a = document.createElement('a'); a.href = URL.createObjectURL(b); a.download = 'x'; a.click(); }"],
	["a.js", "export function v(s) { const a = document.createElement('a'); a.href = 'data:text/plain,' + s; a.click(); }"],
	["a.js", "export function v(f) { setTimeout(f, 0); setInterval(() => f(), 10); }"],
	["a.js", "export const m = () => import('./x.js');"],
	// (Kin: the page's own data named like a window's members, links to other paths.)
	["a.js", "export const f = (r) => r.frames[0].file + r.parent.location + r.top;"],
	["a.jsx", "export const A = ({ n }) => <a href={'kernels/' + n + '.json'} download>x</a>;"],
	["a.js", "export function v(el) { return el.ownerDocument.createElement('p') && el.ownerDocument.defaultView.getComputedStyle(el); }"],
	// A3y: the verifier's v3x ordinary code.
	["a.js", "export function v() { history.pushState({ nav: 1 }, ''); }"],
	["a.js", "export function v() { history.replaceState(history.state, document.title); }"],
	["a.js", "export function v() { if (history.length > 1) history.back(); history.scrollRestoration = 'manual'; }"],
	["a.js", "export function v(a, u) { a.href = u; a.download = 'x.bin'; }"],
	["a.js", "export function v(a) { a.href = 'https://github.com/d33tah/minimal-kernel-build/issues?q=is%3Aopen'; }"],
	["a.js", "export function v(a) { a.href = '../index.html'; }"],
	["a.js", "export function v(i, u) { i.src = u; }"],
	["a.js", "export const s = new URL('x.wasm', import.meta.url).href;"],
	["a.js", "export const inFrame = window.top !== window.self;"],
	["a.js", "export const inFrame2 = window !== window.parent;"],
	["a.js", "export function v(ev) { return ev.view.innerWidth; }"],
	["a.js", "export function v(ed) { return ed.view.history.undo(); }"],
	["a.js", "export function v(panel) { return panel.view.open; }"],
	["a.js", "export function v(rec) { return rec.document.URL; }"],
	["a.js", "export function v(f) { f.contentWindow.postMessage(1, '*'); }"],
	["a.js", "export function v(r) { return r.url.split('?')[0]; }"],
	["a.js", "export function v() { addEventListener('popstate', (e) => console.log(e.state && e.state.url)); }"],
	["a.js", "export const HELP = '?mips=10';"],
	["a.js", "export function v(opts) { return opts.search || opts.location || opts.href; }"],
	["a.js", "export function v() { window.scrollTo(0, 0); return window.innerWidth + document.title; }"],
	["a.js", "export function v() { location.reload(); }"],
	["a.js", "export function v(dlg) { dlg.open = true; return dlg.open; }"],
	["a.jsx", "export const A = ({ u }) => <a href={u} download>x</a>;"],
	["a.jsx", "export const A = () => <a href=\"https://d33.pl/\">x</a>;"],
	// (Kin: a hash written, a JSX form, a view's own members.)
	["a.js", "export function v(id) { location.hash = '#' + id; location.hash = id; }"],
	["a.jsx", "export const F = ({ u }) => <form action={u}><button formAction={u}>x</button></form>;"],
	["a.js", "export function v(ev) { const { view } = ev; return view.history.length + view.open; }"],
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
		["a.js", "export function v() { const w = window; return w.location.search; }", "(w.location.search"],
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
	fines.push(...LEGIT);
	for (const [text, why] of OUT_OF_SCOPE)
		console.log(`self-test: out of scope (${why}): ${text}`);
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
