// What keeps the chat's model on its task (C2d items 4, 5, 9c), from the
// operator's 2026-12-28 dumps ("jak mu pomóc się nie gubić?"): plain
// functions on the conversation, no page and no network, so test_chatkeep.mjs
// runs them in Node.
//
// - The task: the question that started the work (a "go on" stands for the
//   question it continues) and the messages the user added while the model
//   worked go with every request in the system message, with the model's
//   plan (the plan tool, also shown in the chat). An injected side message
//   ("do not cover the X") once made a model forget the tour it gave.
// - Repeats: a call the model makes again with the same arguments after it
//   failed gets a note that it failed before and with what; after two such
//   failures it is not run at all (a model retried one failing call several
//   times in a row).
// - History: tool results older than KEEP_ROUNDS rounds go as one line
//   (the log and the trace keep them whole): one session sent about 20,000
//   tokens with each of its 63 requests.

const str = (description) => ({ type: "string", description });
const int = (description) => ({ type: "integer", description });

const PLAN_TOOL = { name: "plan", description: "Write or update your plan for the user's task: its steps, one per line, and the step " +
	"you are on. The user sees it in the chat, and it comes back to you with every request with the task itself, so you keep to it " +
	"(also when the user adds a message meanwhile). Call it first for a task of more than two steps (a tour: one step per stop), and " +
	"again with current when you move on or change the plan.",
parameters: { type: "object", properties: { steps: str("The steps, one per line, short; leave out to keep the steps and only move on"),
	current: int("The step you are on now (1 is the first); one past the last when the task is done") } } };

// A question that only asks the model to go on with the one before.
const GO_ON = /^\s*(please\s+)?(go on|continue|keep going|carry on|proceed|resume|next|ok(ay)?|yes|dalej|kontynuuj|rób dalej|jedź dalej|tak)\W*$/i;

// The task now: { task (the user's words), added (messages sent while the
// model worked, after the task) } from the chat's log, or null.
function taskOf(log) {
	const users = log.filter((m) => m.role === "user" && m.content);
	let k = users.length - 1;
	while (k >= 0 && users[k].injected)
		k--;
	if (k < 0)
		return null;
	const added = users.slice(k + 1).map((m) => m.content);
	let t = k;
	while (t > 0 && (users[t].injected || GO_ON.test(users[t].content)))
		t--;
	const between = users.slice(t + 1, k + 1).map((m) => m.content).filter((c) => !GO_ON.test(c));
	return { task: users[t].content, added: [...between, ...added] };
}

// A plan as the plan tool's arguments make it: { steps: [text], current }.
// An earlier plan's steps stay when steps is left out.
function planOf(args, before) {
	const steps = typeof args.steps === "string" ? args.steps.split("\n").map((s) => s.replace(/^\s*(\d+[.)]|[-*])\s*/, "").trim())
		.filter(Boolean) : before ? before.steps : [];
	if (!steps.length)
		throw new Error("plan needs steps (one per line)");
	const cur = Number.isInteger(args.current) ? args.current : before && !args.steps ? before.current : 1;
	return { steps: steps.slice(0, 40), current: Math.max(1, Math.min(steps.length + 1, cur)) };
}

const planLines = (p) => p.steps.map((s, i) => (i + 1) + ". " + s + (i + 1 === p.current ? "  <- now" : i + 1 < p.current ? "  (done)" : ""))
	.join("\n") + (p.current > p.steps.length ? "\nAll steps done." : "");

const cap = (s, n) => (s.length > n ? s.slice(0, n) + "..." : s);

// What goes after the system prompt with each request: the task, the
// messages added, the plan.
function pinned(log, plan) {
	const t = taskOf(log);
	if (!t)
		return "";
	let out = "\n\n# The task now\nThe user's task, in their words (keep to it until it is done or they change it): \"" + cap(t.task, 2000) + "\"";
	if (t.added.length)
		out += "\nMessages they added while you worked (answer them, then go on with the task unless they change it):\n" +
			t.added.map((a) => "- \"" + cap(a, 500) + "\"").join("\n");
	out += plan ? "\nYour plan (the plan tool):\n" + planLines(plan) : "\nNo plan yet: for a task of more than two steps call plan first.";
	return out;
}

// Arguments as one text whatever the order of their keys.
function canon(args) {
	const sort = (v) => (Array.isArray(v) ? v.map(sort) : v && typeof v === "object" ?
		Object.fromEntries(Object.keys(v).sort().map((k) => [k, sort(v[k])])) : v);
	try {
		return JSON.stringify(sort(JSON.parse(args && args.trim() ? args : "{}")));
	} catch (e) {
		return String(args);
	}
}

const firstLine = (t) => cap(String(t).replace(/^error:\s*/, "").split("\n")[0], 300);

// The calls that failed in this task, by tool and arguments: before a call
// says whether to run it, after it what to add to a failed result.
function repeats() {
	const failed = new Map();
	const key = (c) => c.name + " " + canon(c.args);
	return {
		// null: run it; or the result to give instead (it failed twice already).
		before(c) {
			const f = failed.get(key(c));
			return f && f.n >= 2 ? { ok: false, text: "error: not run: this exact call (same tool, same arguments) failed " + f.n +
				" times in this task, last with: " + f.first + ". Running it again will not help: change the approach (other " +
				"arguments, another tool, or machine_state to see where the machine is)." } : null;
		},
		// The result as the model gets it.
		after(c, r) {
			const k = key(c), f = failed.get(k);
			if (r.ok) {
				failed.delete(k);
				return r;
			}
			failed.set(k, { n: f ? f.n + 1 : 1, first: f ? f.first : firstLine(r.text) });
			return f ? { ...r, text: r.text + "\n\n(The chat: this exact call failed before in this task with: " + f.first + ". Repeating " +
				"it will not help: change the approach, use other arguments or another tool, or check machine_state first.)" } : r;
		},
	};
}

// Tool results of the last KEEP_ROUNDS rounds go whole; an older one longer
// than SHORT_OVER characters goes as its first line.
const KEEP_ROUNDS = 8;
const SHORT_OVER = 400;

// msgs: the messages as the API takes them (chat.js apiMessages); a copy
// with the old long tool results shortened.
function shorten(msgs, keep = KEEP_ROUNDS) {
	const roundOf = new Map();
	let rounds = 0;
	for (const m of msgs)
		if (m.role === "assistant" && m.tool_calls) {
			rounds++;
			for (const c of m.tool_calls)
				roundOf.set(c.id, rounds);
		}
	return msgs.map((m) => {
		if (m.role !== "tool" || rounds - (roundOf.get(m.tool_call_id) || rounds) < keep || m.content.length <= SHORT_OVER)
			return m;
		return { ...m, content: "[an older result, shortened by the chat: " + cap(m.content.split("\n")[0], 160) + " (" + m.content.length +
			" characters in all; call the tool again if you need it)]" };
	});
}

export { PLAN_TOOL, GO_ON, taskOf, planOf, planLines, pinned, canon, repeats, shorten, KEEP_ROUNDS, SHORT_OVER };
