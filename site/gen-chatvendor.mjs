// Vendor the browser MCP client (C3) into site/chatvendor/.
//
// The AI chat can use tools from MCP servers the user adds (chatmcp.js). The
// client is the official Model Context Protocol TypeScript SDK
// (@modelcontextprotocol/sdk), bundled for the browser with esbuild (the
// same bundler and version as build.mjs): Client, StreamableHTTPClientTransport
// and SSEClientTransport, which chatmcp.js imports. The page talks to MCP
// servers straight from the browser (no proxy), so the client runs in the
// page; it is loaded only when the user has an MCP server set up, never at
// boot. Pin and licence: site/THIRD_PARTY.md.
//
//   node gen-chatvendor.mjs            build chatvendor/ from a fresh pinned
//                                      install in a temp dir (needs npm and
//                                      network, and esbuild from site/node_modules)
//   node gen-chatvendor.mjs --modules DIR
//                                      build, resolving the MCP SDK from an
//                                      existing DIR/node_modules instead
//   node gen-chatvendor.mjs --check    offline: the files in chatvendor/ have
//                                      the SHA-256 recorded below (CI runs this)
//
// The build is not reproduced in CI (the committed files are the source of
// truth, checked by their SHA-256, as site/gen-lz4.py does); re-run the build
// when moving the pin and record the new hashes here and in THIRD_PARTY.md.

import { createHash } from "node:crypto";
import { readFileSync, writeFileSync, mkdirSync, mkdtempSync, readdirSync, existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";
import { tmpdir } from "node:os";
import path from "node:path";

const SITE = path.dirname(fileURLToPath(import.meta.url));
const DIR = path.join(SITE, "chatvendor");

// The pinned versions (the direct packages; their dependency tree is npm's at
// build time). esbuild is site/package.json's devDependency.
const PINS = {
	"@modelcontextprotocol/sdk": "1.32.3",
};

// The SHA-256 of each committed file (set by a build; CI checks these).
const FILES = {
	"mcp.min.js": "643b4af2692357615e0450804c3251c7c644da172370a7d2e3aa5a21994676eb",
	"LICENSES": "e847478b1eda706fef63592825c79a8498217539472f858b378dd9eb4a5755a9",
};

const sha = (b) => createHash("sha256").update(b).digest("hex");

// The vendor entry: what chatmcp.js imports. One ESM file with the client and
// both transports (the current Streamable HTTP, and SSE for older servers).
const ENTRY = [
	'export { Client } from "@modelcontextprotocol/sdk/client/index.js";',
	'export { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js";',
	'export { SSEClientTransport } from "@modelcontextprotocol/sdk/client/sse.js";',
].join("\n");

function modulesDir() {
	const i = process.argv.indexOf("--modules");
	if (i >= 0 && process.argv[i + 1])
		return path.resolve(process.argv[i + 1], "node_modules");
	const tmp = mkdtempSync(path.join(tmpdir(), "mkb-chatvendor-"));
	writeFileSync(path.join(tmp, "package.json"), JSON.stringify({ name: "mkb-chatvendor-build", private: true,
		dependencies: PINS }, null, 2));
	console.log("installing", Object.entries(PINS).map(([k, v]) => k + "@" + v).join(", "), "in", tmp);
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

async function build() {
	const esbuild = await import("esbuild");
	const modules = modulesDir();
	mkdirSync(DIR, { recursive: true });
	const tmp = mkdtempSync(path.join(tmpdir(), "mkb-vendor-entry-"));
	const entryPath = path.join(tmp, "vendor-entry.js");
	writeFileSync(entryPath, ENTRY);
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
		outfile: path.join(DIR, "mcp.min.js"),
	});
	if (r.errors.length)
		process.exit(1);
	const pkgs = bundledPackages(r.metafile, modules);
	const header = ["Licences of the third-party code bundled into chatvendor/mcp.min.js",
		"(the Model Context Protocol browser client; built by site/gen-chatvendor.mjs).",
		"Pin and overview: site/THIRD_PARTY.md.", "",
		"Bundled packages:", ...pkgs.map((p) => "  " + p.name + "@" + p.version), "", ""];
	const body = pkgs.map((p) => "=".repeat(72) + "\n" + p.name + "@" + p.version + "\n" + "=".repeat(72) + "\n\n" +
		licenseText(modules, p.name)).join("\n\n");
	writeFileSync(path.join(DIR, "LICENSES"), header.join("\n") + body + "\n");
	const out = {};
	for (const name of Object.keys(FILES)) {
		const b = readFileSync(path.join(DIR, name));
		out[name] = sha(b);
		console.log(`${name}: ${b.length} bytes, sha256 ${out[name]}`);
	}
	console.log("\nPinned packages:", Object.entries(PINS).map(([k, v]) => k + "@" + v).join(", "));
	console.log("Bundled:", pkgs.map((p) => p.name + "@" + p.version).join(", "));
	console.log("Set FILES in gen-chatvendor.mjs and the row in THIRD_PARTY.md to these hashes.");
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
			Object.entries(PINS).map(([k, v]) => k + "@" + v).join(", ") + ")");
	process.exit(bad.length ? 1 : 0);
}

if (process.argv.includes("--check"))
	check();
else
	build();
