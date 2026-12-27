"use strict";
// Worker: the page's toolchain, clang/clang.wasm (clang, ld.lld and the
// llvm tools 22.1.0 for i386/x86_64, wasm32-wasip1), on an in-memory file
// system that lives as long as the Worker (wasi.js). clang.js is the
// page's side. Each message has an id, each answer the same id:
//
//   { op: "load", url, name }       -> { bytes }: fetch and compile the module, kept as
//                                      name (clang.wasm: "clang"; a host tool: its own)
//   { op: "write", files }          -> { written: n }: files [[path, Uint8Array | string]]
//                                      (the arrays are kept, not copied)
//   { op: "read", paths }           -> { files: [[path, Uint8Array | null]] } (copies)
//   { op: "remove", paths }         -> { removed: n }
//   { op: "mkdir", paths }          -> { made: n }: directories, parents made as needed
//   { op: "list" }                  -> { files: [[path, size]], bytes }
//   { op: "run", args, cwd, env, stdin, outputs, module }
//                                   -> { code, stdout, stderr (text), stdoutBytes (Uint8Array),
//                                        instantiateMs, mem,
//                                        files: [[path, Uint8Array | null]] (outputs) }
//                                      one run of a fresh instance of the module named
//                                      module (default "clang"; in clang.wasm args[0]
//                                      picks the tool), cwd is the build directory (absolute), stdin
//                                      bytes or text (default: empty), mem
//                                      the wasm memory at the exit in bytes
//                                      (clang trapping: code 134, see trapped)
//   any failure                     -> { error }
// Every answer but an error also has ms, the time the Worker took for it
// (the page's own clock may be the virtual one of clock.js).
//
// "run" is synchronous inside the Worker: messages sent meanwhile wait.

import { MemFS, wasiRun } from "./wasi.js";

const fs = new MemFS();
const modules = new Map();

// clang.wasm stops at a wasm trap ("unreachable") after an #include it
// cannot find, and wasi.js then has no exit code or stderr to give. The run
// as exit 134 with clang's own message: the same compile again as -M -MG
// (missing headers listed, not fatal) names the headers that are not on
// the file system, and the #include line of each in the files it read.
function trapped(mod, opts, err) {
	const enc = new TextEncoder(), dec = new TextDecoder();
	// Its own dependency outputs (kbuild's -Wp,-MMD,file) left out: -M writes the list to stdout.
	const args = opts.args.filter((a, i, all) => !["-c", "-o", "-MF"].includes(a) && !["-o", "-MF"].includes(all[i - 1]) && !/^-(Wp,)?-?MM?D/.test(a));
	const m = wasiRun(mod, fs, { ...opts, args: args.concat(["-M", "-MG"]) });
	const deps = dec.decode(m.stdout).replace(/\\\n/g, " ").replace(/^[^:]*:/, "").trim().split(/\s+/);
	const abs = (p) => new URL(p, "file://" + opts.cwd + "/").pathname;
	const text = (p) => dec.decode(fs.readFile(abs(p)) || new Uint8Array(0)).split("\n");
	const lines = deps.filter((p) => !fs.readFile(abs(p))).map((h) => {
		const inc = new RegExp("^\\s*#\\s*include\\s*[<\"]" + h.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "[>\"]");
		// Where it is included (a macro's #include: the source, line 0).
		const [p, k] = deps.map((d) => [d, text(d).findIndex((l) => inc.test(l))]).filter((x) => x[1] >= 0).concat([[deps[0], -1]])[0];
		return p + ":" + (k + 1) + ":" + (String(text(p)[k]).search(/[<"]/) + 1) + ": fatal error: '" + h + "' file not found";
	});
	lines.push("clang stopped: wasm trap (" + err.message + ")");
	return { code: 134, stdout: new Uint8Array(0), stderr: enc.encode(lines.join("\n") + "\n"), mem: 0, instantiateMs: 0 };
}

const ops = {
	async load({ url, name }) {
		const resp = await fetch(url);
		if (!resp.ok)
			throw new Error(url + ": HTTP " + resp.status);
		modules.set(name, await WebAssembly.compileStreaming(resp));
		return { bytes: Number(resp.headers.get("content-length")) };
	},
	write({ files }) {
		for (const [path, data] of files)
			fs.writeFile(path, data);
		return { written: files.length };
	},
	read({ paths }) {
		return { files: paths.map((p) => [p, fs.readFile(p)]) };
	},
	remove({ paths }) {
		return { removed: paths.filter((p) => fs.remove(p)).length };
	},
	mkdir({ paths }) {
		for (const p of paths)
			fs.mkdirs(MemFS.parts(p));
		return { made: paths.length };
	},
	list() {
		const files = fs.list();
		return { files, bytes: files.reduce((s, f) => s + f[1], 0) };
	},
	run({ args, cwd, env, stdin, outputs, module }) {
		const mod = modules.get(module);
		if (!mod)
			throw new Error(module === "clang" ? "clang.wasm is not loaded" : "no module " + module + " is loaded");
		const opts = { args, cwd, env, stdin: typeof stdin === "string" ? new TextEncoder().encode(stdin) : stdin };
		let r;
		try {
			r = wasiRun(mod, fs, opts);
		} catch (err) {
			if (!(err instanceof WebAssembly.RuntimeError) || module !== "clang")
				throw err;
			r = trapped(mod, opts, err);
		}
		const dec = new TextDecoder();
		return {
			code: r.code, stdout: dec.decode(r.stdout), stderr: dec.decode(r.stderr), stdoutBytes: r.stdout,
			instantiateMs: r.instantiateMs, mem: r.mem,
			files: (outputs || []).map((p) => [p, fs.readFile(p)]),
		};
	},
};

self.onmessage = async (e) => {
	const { id, op } = e.data;
	const t = performance.now();
	try {
		const answer = await ops[op](e.data);
		answer.id = id;
		answer.ms = performance.now() - t;
		const transfer = (answer.files || []).filter((f) => f[1] instanceof Uint8Array).map((f) => f[1].buffer);
		if (answer.stdoutBytes)
			transfer.push(answer.stdoutBytes.buffer);
		self.postMessage(answer, transfer);
	} catch (err) {
		self.postMessage({ id, error: String(err && err.message || err) });
	}
};
