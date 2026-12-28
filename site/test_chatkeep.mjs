// C2d (track B): what keeps the chat's model on its task, in Node: the task
// and plan sent with each request, the note on a repeated failing call, old
// tool results shortened, the system prompt's file and version, a
// narration's reading time, the last request's size. The page's side
// (Peek, the boxes clear of the panel, the tour) is suite chatkeep's.

import assert from "node:assert/strict";
import { PLAN_TOOL, taskOf, planOf, planLines, pinned, canon, repeats, shorten, KEEP_ROUNDS, SHORT_OVER } from "./chatkeep.js";
import { PROMPT_VERSION, systemPrompt } from "./chatprompt.js";
import { apiMessages } from "./chat.js";
import { readingSeconds } from "./pageapishow.js";
import { statusText, lastText } from "./chatusage.js";
import { traceOf } from "./chattrace.js";
import { serviceOf, loadSettings } from "./chatpresets.js";
import { appMap } from "./pageapimap.js";

// The task: the question that started the work; a message injected while the model worked does not replace it
// (the operator's "nie zasłoń mi przycisku X" in the middle of a tour); "go on" stands for the question it continues.
const tour = "Take control and give me a tour of the last 3 functions before /init";
const log = [{ role: "user", content: "hello" }, { role: "assistant", content: "hi" }, { role: "user", content: tour },
	{ role: "assistant", content: "", calls: [{ id: "a", name: "narrate", args: "{}" }] }, { role: "tool", callId: "a", text: "ok" },
	{ role: "user", content: "do not cover the X button", injected: true }];
assert.deepEqual(taskOf(log), { task: tour, added: ["do not cover the X button"] }, "an injected message is added, the task stays");
assert.deepEqual(taskOf([...log, { role: "note", content: "Stopped" }, { role: "user", content: "go on" }]),
	{ task: tour, added: ["do not cover the X button"] }, "go on keeps the task");
assert.deepEqual(taskOf([...log, { role: "user", content: "now something else" }]), { task: "now something else", added: [] });
assert.equal(taskOf([]), null);
assert.equal(pinned([], null), "");

// The plan tool: steps as lines (numbers and bullets dropped), the step now; moving on keeps the steps.
assert.equal(PLAN_TOOL.name, "plan");
assert.deepEqual(Object.keys(PLAN_TOOL.parameters.properties), ["steps", "current"]);
const p1 = planOf({ steps: "1. kernel_init\n- kernel_init_freeable\n\n* console_on_rootfs\nkernel_execve" }, null);
assert.deepEqual(p1, { steps: ["kernel_init", "kernel_init_freeable", "console_on_rootfs", "kernel_execve"], current: 1 });
const p2 = planOf({ current: 3 }, p1);
assert.deepEqual(p2, { steps: p1.steps, current: 3 });
assert.equal(planOf({}, p2).current, 3, "no arguments: the plan as it was");
assert.equal(planOf({ current: 99 }, p1).current, 5, "past the last: done");
assert.throws(() => planOf({}, null), /plan needs steps/);
assert.equal(planLines(p2), "1. kernel_init  (done)\n2. kernel_init_freeable  (done)\n3. console_on_rootfs  <- now\n4. kernel_execve");
assert.ok(planLines(planOf({ current: 5 }, p1)).endsWith("All steps done."));

// Each request's system message: the prompt, then the task, the added messages and the plan.
const pin = pinned(log, p2);
for (const want of ["# The task now", "\"" + tour + "\"", "- \"do not cover the X button\"", "3. console_on_rootfs  <- now"])
	assert.ok(pin.includes(want), "pinned has " + want + ": " + pin);
assert.ok(pinned(log, null).includes("No plan yet: for a task of more than two steps call plan first."));

// The system prompt: its own file, versioned; what the operator's tour lacked (8a-e).
assert.match(PROMPT_VERSION, /^mkb-chat-prompt \d+ \(\d{4}-\d\d-\d\d\)$/);
const sys = systemPrompt({ tools: true, map: appMap(["hello", "minified-linux"]) });
for (const want of ["Machine:", "Memory and Page:", "Debugger:", "Calls:", "Source:", "Snapshots:", "Kernel panic (init exited with code 0)",
	"native_halt", "normal end of a minified boot", "kernel_execve", "2 MiB", "reverse history", "save a snapshot there", "call_path",
	"present_path", "Never answer it by booting until a string", "calls with before", "first call plan", "open_source",
	"Keep one title for a whole tour", "180 words a minute", "Never pass 0 for tour text", "Never claim", "cannot change the page's layout",
	"in the language of the user's", "show_source the lines", "show_call", "show_memory", "show_register", "show_row", "show_event",
	"page_map", "never mark a whole panel", "until's milestones", "The screen never shows the word \"init\"", "machine_state's end",
	"Kernel menu (its values: hello, minified-linux)", "api.help()", "Never repeat the same call"])
	assert.ok(sys.includes(want), "the system prompt says " + want);
assert.ok(!systemPrompt({ tools: false }).includes("# Your tools"), "without tools no tool text");
assert.ok(!/\u2014/.test(sys), "no em-dash");

// A call repeated with the same arguments (in any key order) after it failed: a note, then not run.
assert.equal(canon("{\"b\":1,\"a\":{\"y\":2,\"x\":1}}"), canon(" {\"a\":{\"x\":1,\"y\":2},\"b\":1}"));
assert.equal(canon(""), "{}");
assert.equal(canon("{bad"), "{bad");
const rep = repeats(), call = { name: "select_kernel", args: "{\"kernel\":\"minified-linux\",\"until\":\"init\"}" };
const fail = { ok: false, text: "error: minified-linux did not show \"init\" within 120 s\nscreen: ..." };
assert.equal(rep.before(call), null);
assert.deepEqual(rep.after(call, fail), fail, "the first failure as it is");
const second = rep.after({ ...call, args: "{\"until\":\"init\",\"kernel\":\"minified-linux\"}" }, fail);
assert.ok(second.text.startsWith(fail.text) && second.text.includes("this exact call failed before in this task with: minified-linux did " +
	"not show \"init\" within 120 s. Repeating it will not help"), second.text);
const third = rep.before(call);
assert.ok(third && !third.ok && third.text.startsWith("error: not run: this exact call (same tool, same arguments) failed 2 times"), third.text);
assert.equal(rep.before({ ...call, args: "{\"kernel\":\"minified-linux\"}" }), null, "other arguments run");
const rep2 = repeats();
rep2.after(call, fail);
assert.deepEqual(rep2.after(call, { ok: true, text: "booted" }), { ok: true, text: "booted" }, "a success clears it");
assert.equal(rep2.before(call), null);
assert.deepEqual(rep2.after(call, fail), fail, "after a success a failure is a first one again");

// Old tool results go as their first line: the last KEEP_ROUNDS rounds whole, short ones whole.
assert.equal(KEEP_ROUNDS, 8);
const long = (k) => "result " + k + " first line\n" + "x".repeat(SHORT_OVER);
const msgs = [{ role: "user", content: "q" }, ...[...Array(12).keys()].flatMap((k) => [
	{ role: "assistant", tool_calls: [{ id: "c" + k, type: "function", function: { name: "run_js", arguments: "{}" } }] },
	{ role: "tool", tool_call_id: "c" + k, content: k === 1 ? "short" : long(k) }])];
const cut = shorten(msgs);
const tools = cut.filter((m) => m.role === "tool").map((m) => m.content);
assert.equal(tools[0], "[an older result, shortened by the chat: result 0 first line (" + long(0).length + " characters in all; call the " +
	"tool again if you need it)]");
assert.equal(tools[1], "short");
assert.ok(tools.slice(2, 4).every((t) => t.startsWith("[an older result")), "rounds 3-4 of 12 shortened");
assert.deepEqual(tools.slice(4), [...Array(8).keys()].map((k) => long(k + 4)), "the last 8 rounds whole");
assert.equal(msgs[2].content, long(0), "the messages given are not changed");
// apiMessages shortens with tools on; the log keeps the whole text.
const chatLog = [{ role: "user", content: "q" }, ...[...Array(10).keys()].flatMap((k) => [
	{ role: "assistant", content: "", calls: [{ id: "c" + k, name: "run_js", args: "{}" }] }, { role: "tool", callId: "c" + k, text: long(k) }])];
const sent = apiMessages(chatLog, true).filter((m) => m.role === "tool");
assert.ok(sent[0].content.startsWith("[an older result") && sent[1].content.startsWith("[an older result") && sent[2].content === long(2));
assert.equal(chatLog[2].text, long(0));

// narrate's default time: the reading time, about 180 words a minute plus 2 s, 3 s at least, 60 at most.
assert.equal(readingSeconds("Hi."), 3);
assert.equal(readingSeconds(Array(30).fill("word").join(" ")), 12);
assert.equal(readingSeconds(Array(900).fill("w").join(" ")), 60);

// The last request's input (the footer): the status line and the conversation's line.
assert.equal(statusText({ phase: "wait", since: 0, round: 3, calls: 4, usage: { prompt: 30000, completion: 50, requests: 2 }, last: 18500 }, 61000),
	"Waiting for the answer \u00b7 1:01 \u00b7 round 3, 4 tool calls \u00b7 30,000 in, 50 out tokens so far \u00b7 last request 18,500 in");
assert.equal(lastText([{ role: "assistant", usage: { prompt: 12000, completion: 3 } }, { role: "tool" }, { role: "assistant",
	usage: { prompt: 21345, completion: 9 } }, { role: "tool" }]), "last request 21,345 in");
assert.equal(lastText([{ role: "assistant", usage: { prompt: 5, completion: 1, estimate: true } }]), "last request about 5 in");
assert.equal(lastText([]), "");

// The trace saves the system prompt sent and its version.
const st = { getItem: () => null, setItem: () => {} };
const t = traceOf({ log: [], svc: serviceOf(loadSettings(st)), settings: loadSettings(st), keys: [], now: 0,
	system: { version: PROMPT_VERSION, text: sys } });
assert.deepEqual(t.system_prompt, { version: PROMPT_VERSION, text: sys });
assert.equal(traceOf({ log: [], svc: serviceOf(loadSettings(st)), settings: loadSettings(st), keys: [], now: 0 }).system_prompt, null);

console.log("test_chatkeep: task, plan, repeats, shortened history, system prompt " + PROMPT_VERSION + ", reading time, last request, trace: ok");
