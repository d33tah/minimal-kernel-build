// Vendor the AI chat's browser libraries (C3) into site/chatvendor/.
//
// Two bundles, each built for the browser with esbuild (the same bundler and
// version as build.mjs), imported lazily and only when needed, never at boot:
//
//   mcp.min.js    the official Model Context Protocol TypeScript SDK client
//                 (@modelcontextprotocol/sdk): Client, StreamableHTTPClient-
//                 Transport, SSEClientTransport; chatmcp.js imports it when the
//                 user has an MCP server set up.
//   aisdk.min.js  the Vercel AI SDK (ai + @ai-sdk/openai-compatible): streamText,
//                 tool, jsonSchema, stepCountIs, createOpenAICompatible;
//                 chataisdk.js imports it when the "AI SDK" harness is picked
//                 (the C3 harness experiment; built-in is the default).
//
// The page talks to the servers/services straight from the browser (no proxy),
// so both run in the page. Pin and licence: site/THIRD_PARTY.md.
//
//   node gen-chatvendor.mjs            build both bundles from a fresh pinned
//                                      install in a temp dir per bundle (needs
//                                      npm and network, and esbuild from
//                                      site/node_modules)
//   node gen-chatvendor.mjs --check    offline: the files in chatvendor/ have
//                                      the SHA-256 recorded below (CI runs this)
//
// The build is not reproduced in CI (the committed files are the source of
// truth, checked by their SHA-256, as site/gen-lz4.py does); re-run the build
// when moving a pin and record the new hashes here and in THIRD_PARTY.md. Each
// bundle is built from its own install, so one does not pull another's deps.

import { createHash } from "node:crypto";
import { readFileSync, writeFileSync, mkdirSync, mkdtempSync, readdirSync, existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";
import { tmpdir } from "node:os";
import path from "node:path";

const SITE = path.dirname(fileURLToPath(import.meta.url));
const DIR = path.join(SITE, "chatvendor");

// The bundles: each with its own pinned direct packages (their dependency tree
// is npm's at build time), its esbuild entry (what the chat module imports),
// and its output and licence file names. esbuild is site/package.json's
// devDependency.
const BUNDLES = [
	{
		out: "mcp.min.js",
		licenses: "LICENSES",
		title: "the Model Context Protocol browser client",
		by: "site/gen-chatvendor.mjs",
		pins: { "@modelcontextprotocol/sdk": "1.32.3" },
		entry: [
			'export { Client } from "@modelcontextprotocol/sdk/client/index.js";',
			'export { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";',
			'export { SSEClientTransport } from "@modelcontextprotocol/sdk/client/sse.js";',
		].join("\n"),
	},
	{
		out: "aisdk.min.js",
		licenses: "LICENSES.aisdk",
		title: "the Vercel AI SDK (ai + @ai-sdk/openai-compatible)",
		by: "site/gen-chatvendor.mjs",
		pins: { "ai": "7.1.22", "@ai-sdk/openai-compatible": "3.0.112", "zod": "4.1.12" },
		entry: [
			'export { streamText, tool, jsonSchema, stepCountIs, APICallError } from "ai";',
			'export { createOpenAICompatible } from "@ai-sdk/openai-compatible";',
		].join("\n"),
	},
];

// The SHA-256 of each committed file (set by a build; CI checks these).
const FILES = {
	"mcp.min.js": "643b4af2692357615e0450804c3251c7c644da172370a7d2e3aa5a21994676eb",
	"LICENSES": "e847478b1eda706fef63592825c79a8498217539472f858b378dd9eb4a5755a9",
	"aisdk.min.js": "69835088206130235521fe7008e6cb69e5f8bd48dadee529a3e1b1f1090b48a6",
	"LICENSES.aisdk": "1695b081fecf83a23bba4a691045b5748e27f1b13d2e31be40fc98edad051c6f",
};

const sha = (b) => createHash("sha256").update(b).digest("hex");

function installPins(pins) {
	const tmp = mkdtempSync(path.join(tmpdir(), "mkb-chatvendor-"));
	writeFileSync(path.join(tmp, "package.json"), JSON.stringify({ name: "mkb-chatvendor-build", private: true,
		dependencies: pins }, null, 2));
	console.log("installing", Object.entries(pins).map(([k, v]) => k + "@" + v).join(", "), "in", tmp);
	execFileSync("npm", ["install", "--no-audit", "--no-fund", "--prefix", tmp], { stdio: "inherit" });
	return path.join(tmp, "node_modules");
}

// The packages esbuild bundled, newest-first by name, with the version from
// each one's package.json, read from the build's node_modules (metafile input
// paths, e.g. "../../tmp/.../node_modules/zod/.../index.js").
function bundledPackages(metafile, modules) {
	const names = new Set();
	for (const f of Object.keys(metafile.inputs)) {
		const m = f.match(/node_modules\/((?:@[^/]+\/[^/]+)|[^/]+)\//);
		if (m)
			names.add(m[1]);
	}
	return [...names].sort().map((name) => {
		let version = "?";
		try {
			version = JSON.parse(readFileSync(path.join(modules, name, "package.json"), "utf8")).version;
		} catch (e) {
			version = "?";
		}
		return { name, version };
	});
}

// Each bundled package's own licence file, concatenated: the licences the
// browser bundle carries (MIT needs its notice kept in copies).
const LICENSE_NAMES = ["LICENSE", "LICENSE.md", "LICENSE.txt", "license", "LICENSE-MIT", "COPYING"];
function licenseText(modules, name) {
	const dir = path.join(modules, name);
	for (const n of LICENSE_NAMES)
		if (existsSync(path.join(dir, n)))
			return readFileSync(path.join(dir, n), "utf8").trim();
	const f = readdirSync(dir).find((x) => /^licen[sc]e/i.test(x));
	return f ? readFileSync(path.join(dir, f), "utf8").trim() : "(no licence file in the package)";
}

async function buildBundle(esbuild, b) {
	const modules = installPins(b.pins);
	mkdirSync(DIR, { recursive: true });
	const tmp = mkdtempSync(path.join(tmpdir(), "mkb-vendor-entry-"));
	const entryPath = path.join(tmp, "vendor-entry.js");
	writeFileSync(entryPath, b.entry);
	const r = await esbuild.build({
		absWorkingDir: SITE,
		entryPoints: [entryPath],
		bundle: true,
		format: "esm",
		platform: "browser",
		target: "esnext",
		minify: true,
		charset: "utf8",
		legalComments: "none",
		metafile: true,
		nodePaths: [modules],
		define: { "process.env.NODE_ENV": '"production"' },
		logLevel: "warning",
		outfile: path.join(DIR, b.out),
	});
	if (r.errors.length)
		process.exit(1);
	const pkgs = bundledPackages(r.metafile, modules);
	const header = ["Licences of the third-party code bundled into chatvendor/" + b.out,
		"(" + b.title + "; built by " + b.by + ").",
		"Pin and overview: site/THIRD_PARTY.md.", "",
		"Bundled packages:", ...pkgs.map((p) => "  " + p.name + "@" + p.version), "", ""];
	const body = pkgs.map((p) => "=".repeat(72) + "\n" + p.name + "@" + p.version + "\n" + "=".repeat(72) + "\n\n" +
		licenseText(modules, p.name)).join("\n\n");
	writeFileSync(path.join(DIR, b.licenses), header.join("\n") + body + "\n");
	console.log("\n" + b.out + " pinned:", Object.entries(b.pins).map(([k, v]) => k + "@" + v).join(", "));
	console.log(b.out + " bundled:", pkgs.map((p) => p.name + "@" + p.version).join(", "));
	return [b.out, b.licenses];
}

async function build() {
	const esbuild = await import("esbuild");
	const names = [];
	for (const b of BUNDLES)
		names.push(...await buildBundle(esbuild, b));
	console.log("");
	for (const name of names) {
		const bytes = readFileSync(path.join(DIR, name));
		console.log(`${name}: ${bytes.length} bytes, sha256 ${sha(bytes)}`);
	}
	console.log("\nSet FILES in gen-chatvendor.mjs and the rows in THIRD_PARTY.md to these hashes.");
}

function check() {
	const bad = [];
	for (const [name, want] of Object.entries(FILES)) {
		let got = null;
		try {
			got = sha(readFileSync(path.join(DIR, name)));
		} catch (e) {
			got = null;
		}
		if (!got)
			bad.push(`chatvendor/${name}: missing`);
		else if (got !== want)
			bad.push(`chatvendor/${name}: ${got} (pinned ${want})`);
	}
	for (const b of bad)
		console.error(b);
	if (!bad.length)
		console.log(`chatvendor/: ${Object.keys(FILES).length} files as pinned (` +
			BUNDLES.map((b) => Object.entries(b.pins).map(([k, v]) => k + "@" + v).join(", ")).join("; ") + ")");
	process.exit(bad.length ? 1 : 0);
}

if (process.argv.includes("--check"))
	check();
else
	build();
