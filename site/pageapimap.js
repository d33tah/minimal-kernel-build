// The page in short for the model (C2, C2b item 11): its tabs and the ids
// of their main controls, the kernels, and how the common things are done,
// in the chat's system message. A real session took 77 calls to find
// what this says. MAP is also what suite chatpageapi checks: every id
// named here is on the page, in its tab (its "when" says when the element
// is there only after something).

const MAP = [
	{ tab: "machine", what: "the screen, the Kernel menu (its values: KERNELS), Boot, the run controls and speed",
		ids: ["screen_container", "kernel", "boot", "dbg_pause", "dbg_continue", "dbg_speed"] },
	{ tab: "debugger", what: "Step with its count, Run to and Back to with their field (a function, hex address or file:line), Step " +
		"back, the status line", ids: ["dbg_n", "dbg_stepn", "dbg_addr", "dbg_runto", "dbg_backto", "dbg_backn", "dbg_status"] },
	{ tab: "calls", what: "the recorded calls: views, search, the chart or tree, the selected call's counts, callers and callees",
		ids: ["gview_timeline", "gview_tree", "gview_top", "graph_search", "graph_canvas", "graph_status", "graph_info"] },
	{ tab: "source", what: "the file filter, your edits, Rebuild and boot with its status, Patch running kernel",
		ids: ["cov_filter", "ed_list", "rb_go", "rb_status", "hp_go", "hp_status"] },
	{ tab: "snapshots", what: "Save and the list's status", ids: ["snap_save", "snap_status"] },
	{ tab: "source", what: "the Source panel once a file is open (open_source), its Edit button, the editor after Edit",
		ids: ["src_panel", "src_edit", "ed_text"], when: "a file open, then Edit pressed" },
];

const TAB_IDS = ["machine", "memory", "page", "debugger", "calls", "source", "snapshots", "events", "quests", "settings", "about"];

// The page's layout for page_map (C2d item 10a; operator: "model chujowo
// nawiguje po stronie, nie wie jaką ma strukturę i jak w niej podświetlać
// rzeczy i do czego scrollować"): per tab its regions, each an element id
// with what it is, what it holds and the show verb that points at one of
// its items; then what lies over every tab. Suite chatshow checks that
// every id is on the page.
const R = (id, does, holds, show) => ({ id, does, holds, show });
const LAYOUT = [
	{ tab: "machine", does: "the emulated machine", regions: [R("screen_container", "the machine's screen (VGA text)", "text lines"),
		R("machine_run", "Pause, Continue, Step, Step back and the speed", "buttons"),
		R("counters", "the Until table: instructions until each line, exit(), the end, now", "rows", "show_row table until"),
		R("end_banner", "how the run ended", "a line"), R("machine_ctl", "the Kernel menu, RAM, files, command line, Boot", "controls")] },
	{ tab: "memory", does: "the physical memory", regions: [R("map_all", "the RAM's regions as a bar", "regions"),
		R("pages", "every 4 KiB page as a square", "pages", "show_memory as map"), R("mem_eip", "the pages of EIP and ESP", "links"),
		R("mm", "memory regions over time (Replay)", "a map")] },
	{ tab: "page", does: "one 4 KiB page as a listing", regions: [R("page_title", "which page", "a title"),
		R("listing", "the page's instructions with their C lines, or its bytes as hex rows", "lines", "show_memory")] },
	{ tab: "debugger", does: "where the CPU is", regions: [R("dbg_status", "the Debugger's status line", "a line"),
		R("regs", "the general registers, EFLAGS and segments", "registers", "show_register"),
		R("cpu_state", "control, segment, debug, FPU, IRQ and paging registers (folded)", "registers", "show_register"),
		R("call_stack", "the call stack at EIP", "frames"), R("context", "the code at EIP with its C lines", "lines")] },
	{ tab: "calls", does: "the calls recorded while the page stepped", regions: [
		R("graph_canvas", "the timeline of calls (or the Top 30 chart)", "call boxes", "show_call"),
		R("graph_tree", "the call tree (Call tree view)", "rows", "show_call view tree"),
		R("graph_info", "the selected call: counts, callers, callees", "text"), R("graph_status", "what was recorded", "a line")] },
	{ tab: "source", does: "the source files, your edits and the rebuild", regions: [R("cov_tree", "the files with their coverage", "rows"),
		R("ed_list", "your edited files", "rows", "show_row table edits"), R("rb_status", "Rebuild and boot's status", "a line")] },
	{ tab: "snapshots", does: "saved machines", regions: [R("snap_save", "Save snapshot", "a button"),
		R("snapshots", "the saved snapshots", "rows", "show_row table snapshots")] },
	{ tab: "events", does: "memory events: who wrote and read where", regions: [R("mev_status", "what is recorded", "a line"),
		R("mev_table", "the events", "rows", "show_event")] },
	{ tab: "quests", does: "guided tasks", regions: [R("qs_list", "the quests", "rows")] },
	{ tab: "settings", does: "speed, clock and stored data", regions: [R("set_speed", "the speed setting", "a menu")] },
	{ tab: "about", does: "what the page is, the deployed build", regions: [R("build_subject", "the deployed commit", "a line")] },
];
const OVER = [R("src_panel", "the Source panel: a file's lines, beside every tab (the right half; the whole screen on a phone)", "lines",
	"show_source"), R("chat_panel", "this chat's panel (bottom right; Peek folds it)", "messages"),
	R("mkb_narrate", "narrate's box", "text"), R("mkb_walk", "present_path's walkthrough", "hops"),
	R("runbadge", "the run menu toggle (bottom right)", "a button")];

function appMap(kernels) {
	const k = kernels.join(", ") || "none yet";
	return " The page: tabs " + TAB_IDS.map((t) => "#tab_" + t).join(", ") + " (their panels #panel_<name>). " +
		MAP.map((m) => (m.when ? "With " + m.when + ": " : "The " + m.tab + " tab: ") + m.what.replace("KERNELS", k) + " (" +
			m.ids.map((i) => "#" + i).join(", ") + ").").join(" ") +
		" Shown over every tab: narrate's box and present_path's walkthrough. Workflows: change the kernel's text = select_kernel, " +
		"grep_source or read_source, edit_source, rebuild_and_boot (until the new text); run to a function = run_to (breakpoints " +
		"for several), back_to to go back; step = step or pause/resume, then machine_state; who calls what = callers, callees, " +
		"calls (recorded: resume at a stepping speed first); the way from A to B = call_path, then present_path to show it, " +
		"narrate to explain while you show; select_call shows a call in the Calls tab. To show the user one item, use a show verb, " +
		"never a CSS selector: show_source (a line), show_memory, show_call, show_register, show_row (Until table, snapshots, edits), " +
		"show_event; each switches the tab, scrolls the item clear of this chat and the narration, marks only it with a label and " +
		"says whether the user sees it. page_map lists the regions of every tab. until (select_kernel, boot) takes milestones: " +
		"decompressor, start_kernel, init, user, hello, idle.";
}

export { MAP, TAB_IDS, LAYOUT, OVER, appMap };
