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

function appMap(kernels) {
	const k = kernels.join(", ") || "none yet";
	return " The page: tabs " + TAB_IDS.map((t) => "#tab_" + t).join(", ") + " (their panels #panel_<name>). " +
		MAP.map((m) => (m.when ? "With " + m.when + ": " : "The " + m.tab + " tab: ") + m.what.replace("KERNELS", k) + " (" +
			m.ids.map((i) => "#" + i).join(", ") + ").").join(" ") +
		" Shown over every tab: narrate's box and present_path's walkthrough. Workflows: change the kernel's text = select_kernel, " +
		"grep_source or read_source, edit_source, rebuild_and_boot (until the new text); run to a function = run_to (breakpoints " +
		"for several), back_to to go back; step = step or pause/resume, then machine_state; who calls what = callers, callees, " +
		"calls (recorded: resume at a stepping speed first); the way from A to B = call_path, then present_path to show it, " +
		"narrate to explain while you show; select_call shows a call in the Calls tab.";
}

export { MAP, TAB_IDS, appMap };
