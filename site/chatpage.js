// The AI chat's tools on the machine, the source, the edits and the
// rebuild (C2): thin wrappers over the page API (pageapi.js), one tool per
// entry that has a tool name, with the same arguments; the result goes to
// the model as text (JSON, or the source's numbered lines). chattools.js
// has the DOM tools and the list.

import { API, ApiError } from "./pageapi.js";
import { pathText } from "./pageapicalls.js";

const ToolError = ApiError;

// An argument's JSON schema (the subset Gemini takes: type, description, enum).
const schema = ([type, description]) => (Array.isArray(type) ? { type: "string", enum: type, description } : { type, description });

const PAGE_TOOLS = API.filter((e) => e.tool).map((e) => ({ name: e.tool, description: e.does,
	parameters: { type: "object", properties: Object.fromEntries(Object.entries(e.args).map(([k, a]) => [k, schema(a)])),
		...(e.required ? { required: e.required } : {}) } }));

const BY_TOOL = new Map(API.filter((e) => e.tool).map((e) => [e.tool, e]));

// The text a result goes to the model as: what the tools gave before the
// API (C2's first slice), the rest as JSON.
const TEXT = {
	machine_state: (r) => JSON.stringify(r, null, 1),
	find_symbol: (r) => (typeof r === "string" ? r : JSON.stringify(r)),
	read_source: (r) => (r.files ? r.count + " files" + (r.find ? " containing " + JSON.stringify(r.find) : "") + ":\n" + r.files.join("\n") +
		(r.more ? "\n..." : "") : r.path + ", lines " + r.from + "-" + r.to + " of " + r.total + (r.edited ? " (" + r.edited + ")" : "") +
		":\n" + r.lines.map((t, i) => String(r.from + i).padStart(5) + "  " + t).join("\n")),
	open_tab: (r) => "showing the " + r.tab + " tab",
	open_source: (r) => "opened " + r.path + (r.line ? " at line " + r.line : "") + " in the Source panel" + (r.edited ? "; " + r.edited : ""),
	call_path: pathText,
	present_path: (r) => "shown over the page: a walkthrough of " + r.shown + " (" + r.kind + "), " + r.title + ":\n" + r.hops +
		(r.notes ? "\nnote: " + r.notes.join("; ") : ""),
	edit_source: (r) => "edited " + r.path + ", now lines " + r.changed[0] + "-" + r.changed[1] + " (and two around):\n" + r.lines +
		"\nchanged files: " + r.edits.join(", "),
};

// One of PAGE_TOOLS (chattools.js runTool checks the name): its result text.
async function runPageTool(name, args, host, signal) {
	const r = await host.api[BY_TOOL.get(name).name](args, { signal });
	return (TEXT[name] || ((x) => JSON.stringify(x, null, 1)))(r);
}

export { PAGE_TOOLS, runPageTool, ToolError };
