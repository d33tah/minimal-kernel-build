"""Browser test suite bmtie (test_browser.py --suites; plan A3za): the
snapshot a position's bookmark is tied to is of the same run, so its
Restore gives the machine that was marked.

Until 6fd1b89ed the page tied a bookmark to any snapshot of the same
kernel, count and RAM. Two runs with another command line, hot patch,
typed keys, clock, ?rtc= or ?seed= reach the same count, and Restore then
gave the other run's machine under the note "Restored". Each case here
makes run A with a snapshot, then run B to the same count with one thing
changed. The test decides what must be tied from what it did and from its
own digest of the machine (RAM, registers, clock, devices), never from the
page's tie. B's dialog must offer a snapshot of its own (the case saves
it), and Restore must give B. The same run twice stays tied. Bookmarks and
snapshots of older pages, without the record or with a wrong tie, come in
through the browser's storage.

Also here (A3za): a clock picked after a step back in a JIT run, a link
that also boots its kernel (the Page tab stays at its place), and a link
whose kernel cannot be fetched (said at once)."""

import os
import re
import time

from tests.browser.bmapply import RUNNING, click_row, opened, row, status, step_n
from tests.browser.bmdeadlink import PHONE, link_of
from tests.browser.bmfollow import booted, pause
from tests.browser.common import bm_close_menu, bm_open_list, bm_state, show_tab, snap_save, snap_wait_rows, wait_for
from tests.browser.hprun import MINI
from tests.browser.rndops import PATCH_JS
from tests.browser.ways import still
from tests.browser.wholerun import run_cases

HELLO_Q = "kernel=hello&paused=1&mips=10"
N = 60000  # in the BIOS: every run of hello gets there
# The machine, read by the test: what a Restore has to bring back.
DIGEST_JS = """async () => { const st = MKB.stepper, c = st.cpu, d = c.devices, C = MKB.CLOCK;
  const sha = await crypto.subtle.digest('SHA-256', c.mem8.slice());
  return { steps: st.steps, eip: c.instruction_pointer[0] >>> 0, regs: Array.from(c.reg32, (x) => x >>> 0).join(','),
    ram: Array.from(new Uint8Array(sha), (b) => b.toString(16).padStart(2, '0')).join(''), clock: C.virtual ? C.now() : 'real', rate: C.virtual ? C.mips : 'real',
    rtc: d.rtc.rtc_time, guest: JSON.stringify(MKB.GUEST.state()),
    typed: MKB.INPUT.log.filter((e) => e.keys).reduce((n, e) => n + e.keys.length, 0) }; }"""
# The dialog of This position, saved under a name: what it offered, the bookmark.
DIALOG_JS = "() => ({ offers: document.getElementById('bm_snap').getClientRects().length > 0, what: document.getElementById('bm_what').textContent })"


def mark_at(page, name, snap):
    """☆ This position. (the bookmark, whether the dialog offered a snapshot)"""
    bm_open_list(page, False)
    n0 = len(bm_state(page)["list"])
    page.click("#bm_here")
    page.wait_for_selector("#bm_dialog:not([hidden])")
    page.fill("#bm_name", name)
    d = page.evaluate(DIALOG_JS)
    if snap and d["offers"]:
        page.check("#bm_snap")
    page.click("#bm_save")
    wait_for(lambda: len(bm_state(page)["list"]) == n0 + 1 and (not (snap and d["offers"]) or bm_state(page)["list"][-1]["t"].get("snap")), 60)
    page.wait_for_timeout(500)
    b = bm_state(page)["list"][-1]
    bm_close_menu(page)
    return b, d


def boot_again(page):
    bm_close_menu(page)
    show_tab(page, "machine")
    booted(page, lambda: page.click("#boot"))
    pause(page)


def differs(a, b):
    return [k for k in a if a[k] != b[k]]


def restored(page, b):
    """b's Restore: its note and the machine after it."""
    click_row(page, b, "bmrestore")
    wait_for(lambda: re.match(r"Restored|.*(not restored|failed|cannot)", status(page)), 60)
    page.wait_for_timeout(500)
    note = status(page)
    still(page)
    bm_close_menu(page)
    return note, page.evaluate(DIGEST_JS)


def other_run(page, problems, r, a, snap_a, what):
    """The machine is run B's, at the count of A's snapshot. B's mark is not tied to it, and its own snapshot restores B."""
    b_is = page.evaluate(DIGEST_JS)
    r[what] = {"steps": [a["steps"], b_is["steps"]], "differs": differs(a, b_is)}
    if a["steps"] != b_is["steps"] or not differs(a, b_is):
        problems.append(f"{what}: the case itself: A at {a['steps']:,}, B at {b_is['steps']:,}, differing in {differs(a, b_is)}")
    b, d = mark_at(page, "B " + what, True)
    r[what].update({"tied": b["t"].get("snapName"), "offers": d["offers"]})
    if b["t"].get("snap") == snap_a or not d["offers"] or ", snapshot " in d["what"]:
        problems.append(f"{what}: run B's bookmark is tied to run A's snapshot {b['t'].get('snapName')!r}, the dialog offers a snapshot of its own: "
                        f"{d['offers']}, and says {d['what']!r}")
    boot_again(page)
    note, got = restored(page, b)
    r[what]["restored"] = note[:120]
    if not note.startswith("Restored") or differs(b_is, got):
        problems.append(f"{what}: Restore of run B's bookmark differs from B in {differs(b_is, got)}, from A in {differs(a, got)}; its note: {note!r}")
    return b


def run_a(page, act=None):
    """Run A: its digest at the count, with a snapshot there (its id)."""
    if act:
        act()
    a = page.evaluate(DIGEST_JS)
    snap_save(page, 1, False)
    return a, page.evaluate("MKB.snapshots.at(-1).id")


def new_page(browser, **kw):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block", **kw)
    return ctx, ctx.new_page()


def type_keys(page, text):
    """Keys for the guest, typed on its screen."""
    show_tab(page, "machine")
    page.click("#screen_container", position={"x": 4, "y": 4})
    page.keyboard.type(text, delay=30)
    page.wait_for_timeout(300)


def bt_cmdline(browser, base, problems, r):
    """The verifier's case: hello to its halt with one command line and a snapshot, then with another."""
    ctx, page = new_page(browser)
    try:
        opened(page, f"{base}/index.html?{HELLO_Q}&speed=full", "hello")
        for who in "AB":
            show_tab(page, "machine")
            page.fill("#cmdline", "nokaslr bmtie=run" + who * 3)
            boot_again(page)
            show_tab(page, "machine")
            page.click("#dbg_continue")
            wait_for(lambda: page.evaluate("!!MKB.stepper.end && MKB.runState === 'paused'"), 120)
            still(page)
            if who == "A":
                a, sid = run_a(page)
        other_run(page, problems, r, a, sid, "command line")
        page.fill("#cmdline", "nokaslr")
    finally:
        ctx.close()


def bt_settings(browser, base, problems, r):
    """The clock's rate, ?rtc= and ?seed= of a later boot in the same browser."""
    ctx, page = new_page(browser)
    try:
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        a, sid = run_a(page, lambda: step_n(page, N))
        for what, q in (("clock", "kernel=hello&paused=1&mips=1000"), ("rtc", HELLO_Q + "&rtc=2001-02-03T04:05:06Z"), ("seed", HELLO_Q + "&seed=9")):
            opened(page, f"{base}/index.html?{q}", "hello")
            show_tab(page, "snapshots")
            wait_for(lambda: page.evaluate("MKB.snapshots.length") >= 1, 20)
            step_n(page, N)
            other_run(page, problems, r, a, sid, what)
        # A clock picked on the way: the boot's settings are A's.
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        wait_for(lambda: page.evaluate("MKB.snapshots.length") >= 1, 20)
        step_n(page, N - 5000)
        show_tab(page, "machine")
        page.select_option("#clock_mips", "1000")
        step_n(page, 5000)
        other_run(page, problems, r, a, sid, "clock picked on the way")
    finally:
        ctx.close()


def bt_inputs(browser, base, problems, r):
    """Keys typed on the way, and a hot patch at the snapshot's count."""
    ctx, page = new_page(browser)
    try:
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        a, sid = run_a(page, lambda: step_n(page, N))
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        step_n(page, N - 5000)
        type_keys(page, "ab")
        step_n(page, 5000)
        other_run(page, problems, r, a, sid, "keys")
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        step_n(page, N)
        page.evaluate(PATCH_JS)
        still(page)
        other_run(page, problems, r, a, sid, "hot patch")
    finally:
        ctx.close()


def bt_same(browser, base, problems, r):
    """The same run stays tied: marked right after the Save, after a Restore of it, and run again from a new boot to the same
    count; also on the real-time clock right after the Save."""
    ctx, page = new_page(browser)
    try:
        for tag, q in (("10 per µs", HELLO_Q), ("real time", "kernel=hello&paused=1&mips=real")):
            opened(page, f"{base}/index.html?{q}", "hello")
            wait_for(lambda: page.evaluate("MKB.snapsListed()"), 20)
            have = page.evaluate("MKB.snapshots.length")
            step_n(page, N)
            a = page.evaluate(DIGEST_JS)
            snap_save(page, have + 1, False)
            sid = page.evaluate("MKB.snapshots.at(-1).id")
            b, marks = None, [("right after the Save", None)]
            if tag != "real time":
                marks += [("after its Restore", "restore"), ("run again", "again")]
            for what, how in marks:
                if how == "restore":
                    note, got = restored(page, b)
                    if differs(a, got):
                        problems.append(f"{tag}, {what}: the machine differs in {differs(a, got)}: {note!r}")
                elif how == "again":
                    opened(page, f"{base}/index.html?{q}", "hello")
                    wait_for(lambda: page.evaluate("MKB.snapshots.length") > have, 20)
                    step_n(page, N)
                    if differs(a, page.evaluate(DIGEST_JS)):
                        problems.append(f"{tag}, {what}: the case itself: the run again differs in {differs(a, page.evaluate(DIGEST_JS))}")
                b, d = mark_at(page, f"{tag}, {what}", True)
                r[f"{tag}, {what}"] = [b["t"].get("snapName"), d["offers"]]
                if b["t"].get("snap") != sid or d["offers"]:
                    problems.append(f"{tag}, {what}: the same run's bookmark is tied to {b['t'].get('snapName')!r} (want its snapshot), "
                                    f"the dialog offers another: {d['offers']}")
    finally:
        ctx.close()


def stored_marks(page, edit, arg):
    """The bookmarks in the browser's storage changed by edit(list, arg), then a reload (an older page's records)."""
    bm_close_menu(page)
    page.evaluate("([f, a]) => { const l = JSON.parse(localStorage.getItem('mkb-bookmarks'));"
                  " (0, eval)('(' + f + ')')(l.bookmarks, a); localStorage.setItem('mkb-bookmarks', JSON.stringify(l)); }", [edit, arg])


OLD_WRONG_JS = "(l, a) => { const b = l.find((x) => x.id === a.b); b.t = { ...b.t, snap: a.snap, snapName: a.name }; delete b.t.own; }"
OLD_NORUN_JS = "(l, a) => { const b = l.find((x) => x.id === a.b); delete b.t.run; delete b.t.own; }"


def bt_old(browser, base, problems, r):
    """Bookmarks an older page saved: one tied to another run's snapshot (its Restore is off and the row says what differs
    and that its Replay gets there), one tied to its own (Restore works), and one without its run (it works and
    the row says that the snapshot may be of another run)."""
    ctx, page = new_page(browser)
    try:
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        a, sid = run_a(page, lambda: step_n(page, N))
        own, _ = mark_at(page, "A own", True)
        name = page.evaluate("MKB.snapshots.at(-1).name")
        opened(page, f"{base}/index.html?{HELLO_Q}&cmdline=nokaslr%20bmtie=runBBB", "hello")
        step_n(page, N)
        b_is = page.evaluate(DIGEST_JS)
        b, _ = mark_at(page, "B wrong tie", False)
        stored_marks(page, OLD_WRONG_JS, {"b": b["id"], "snap": sid, "name": name})
        stored_marks(page, OLD_NORUN_JS, {"b": own["id"]})
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        show_tab(page, "snapshots")
        snap_wait_rows(page, 1)
        wait_for(lambda: page.evaluate("MKB.snapsListed() && !!MKB.snapKernelKey()"), 20)
        page.wait_for_timeout(500)
        got = r["B's row"] = row(page, b)
        text = r["B's row says"] = page.evaluate("(id) => document.querySelector('#bm_list .bmrow[data-id=\"' + id + '\"] .bmwhat').textContent", b["id"])
        if got["restore"] != "off" or "another run" not in got["why"] or "command line" not in got["why"] or "its Replay gets there again" not in \
                got["why"].replace("Its", "its") or ", snapshot " in text:
            problems.append(f"an old bookmark tied to another run's snapshot: its row {got}, {text!r} (want Restore off, that the snapshot is of "
                            "another run with another command line, and its Replay)")
        click_row(page, b, "bmreplay")
        show_tab(page, "snapshots")
        wait_for(lambda: re.search(r"Replay matched|Replay differs|Cannot replay|Replay failed", page.inner_text("#run_status")), 120, 0.2)
        still(page)
        if differs(b_is, page.evaluate(DIGEST_JS)):
            problems.append(f"the Replay its row names differs from B in {differs(b_is, page.evaluate(DIGEST_JS))}: {page.inner_text('#run_status')[:200]!r}")
        got = r["A's row, no run kept"] = row(page, own)
        if got["restore"] != "on" or "may be of another run" not in got["why"]:
            problems.append(f"an old bookmark without its run: its row {got} (want Restore on, and that its snapshot may be of another run)")
        note, now = restored(page, own)
        if differs(a, now):
            problems.append(f"an old bookmark without its run: Restore differs from A in {differs(a, now)}: {note!r}")
    finally:
        ctx.close()


# ---- item 2: a clock picked after a step back in a JIT run ---------------------

CLOCK_JS = "() => [MKB.stepper.steps, MKB.CLOCK.mips, document.getElementById('count_text').textContent]"


def to_end(page):
    show_tab(page, "machine")
    page.click("#dbg_continue")
    wait_for(lambda: page.evaluate("!!MKB.stepper.end && MKB.runState === 'paused' && !MKB.REV.busy"), 180)
    still(page)


def bt_jitclock(browser, base, problems, r):
    """The minified Linux run by the JIT to its end at 10/µs, stepped back, 1000/µs picked: Continue and Step go on with that
    clock and the page says so, as in a stepped run (it went along the recorded 10/µs run to 2,129,385 under a menu of
    1000/µs). Back at the reset vector the clock is the boot's: the end is that of a boot at 1000/µs. Replayed, the same."""
    ctx, page = new_page(browser)
    q = f"kernel={MINI}&speed=full&count=0&paused=1"
    try:
        opened(page, f"{base}/index.html?{q}&mips=1000", MINI)
        to_end(page)
        fast = r["a boot at 1000/µs ends at"] = page.evaluate("MKB.stepper.steps")
        for what in ("back 1,000", "back 1,000, Step 100", "back to 0", "back 1,000, keys", "back 1,000, no pick"):
            opened(page, f"{base}/index.html?{q}&mips=10", MINI)
            to_end(page)
            slow = page.evaluate("MKB.stepper.steps")
            show_tab(page, "debugger")
            page.fill("#dbg_n", "1000")
            page.click("#dbg_backn")
            page.wait_for_timeout(500)
            still(page)
            if what == "back to 0":
                page.fill("#dbg_addr", "start_kernel")  # (the JIT ran it: not found, so the history's start)
                page.click("#dbg_backto")
                page.wait_for_timeout(500)
                still(page)
            at = page.evaluate("MKB.stepper.steps")
            if "no pick" not in what:
                show_tab(page, "machine")
                page.select_option("#clock_mips", "1000")
                page.wait_for_timeout(300)
            if "keys" in what:
                type_keys(page, "a")
            told = page.evaluate(CLOCK_JS)[2]
            if "Step 100" in what:
                step_n(page, 100)
                got = page.evaluate(CLOCK_JS)
                if got[0] != at + 100 or got[1] != 1000:
                    problems.append(f"{what}: at {at:,} with 1000/µs picked, Step 100 went to {got[0]:,} at {got[1]}/µs (want {at + 100:,} at 1000/µs)")
            # What the speed menu says full speed does, and what Continue then ran (the way's stretches from there).
            label = page.evaluate("document.querySelector('#dbg_speed option[value=full]').textContent")
            to_end(page)
            end, mips, said = page.evaluate(CLOCK_JS)
            ran = page.evaluate("(n) => MKB.stepper.way.hist.filter((e) => e.at >= n && e.kind !== 'stop').map((e) => e.kind)", at)
            r[what] = {"back at": at, "told": told[:160], "end": end, "mips": mips, "said": said[:160], "menu": label, "ran": ran}
            want = ["jit"] if not at else [] if "no pick" in what else ["step"]
            if ran != want or label != ("full (JIT)" if want != ["step"] else "full (stepped)"):
                problems.append(f"{what}: the speed menu says {label!r}, and the machine ran {ran} from {at:,} (want {want})")
            if what in ("back 1,000", "back to 0") and (", and it is stepped." in told) != (want == ["step"]):
                problems.append(f"{what}: the notice says {told[:300]!r} (want it to say whether it is stepped)")
            if "no pick" in what:
                if end != slow or mips != 10:
                    problems.append(f"{what}: the recorded run ended at {slow:,}, again at {end:,} ({mips}/µs)")
                continue
            if mips != 1000:
                problems.append(f"{what}: 1000/µs picked at {at:,}, Continue ran to {end:,} at {mips}/µs: {said[:300]!r}")
            if at and ("clock changes to 1000" not in told or "clock set to 1000" not in said):
                problems.append(f"{what}: the clock's change is not said: before {told[:300]!r}, at the end {said[:300]!r}")
            if not at and end != fast:
                problems.append(f"{what}: from the reset vector at 1000/µs it ended at {end:,}, a boot with that clock at {fast:,}")
            state = page.evaluate(DIGEST_JS)
            show_tab(page, "snapshots")
            page.evaluate("document.getElementById('run_status').setAttribute('data-replay', '')")
            page.click("#run_replay")
            wait_for(lambda: page.get_attribute("#run_status", "data-replay") in ("match", "differ", "stopped", "error"), 180, 0.1)
            still(page)
            # (v86 keeps the RTC's date as of its last timer check, and slices end elsewhere in a replay.)
            other = [k for k in differs(state, page.evaluate(DIGEST_JS)) if k != "rtc"]
            if page.get_attribute("#run_status", "data-replay") != "match" or other:
                problems.append(f"{what}: its Replay: {page.inner_text('#run_status')[:300]!r}, differs in {other}")
    finally:
        ctx.close()


# ---- item 3: a link that also boots shows its place ------------------------------

PLACE_JS = """() => { const at = MKB.jumpHit, box = document.getElementById('listing').getBoundingClientRect();
  const e = document.querySelector('#listing [data-addr="' + at + '"]'), q = e && e.getBoundingClientRect(), st = MKB.stepper;
  return { tab: MKB.tab, page: MKB.selectedPage, want: at >>> 12, eip: st ? st.nextPhys() : -1, steps: st ? st.steps : -1, run: MKB.runState,
    seen: !!(q && q.height && q.top >= box.top - 2 && q.bottom <= Math.min(box.bottom, innerHeight) + 2) }; }"""


def at_place(page, pa, problems, r, what):
    got = r[what] = page.evaluate(PLACE_JS)
    if got["tab"] != "page" or got["page"] != pa >> 12 or got["want"] != pa >> 12 or not got["seen"]:
        problems.append(f"{what}: the Page tab shows page {got['page']:#x}, its line in view: {got['seen']} (want {pa:#x}): {got}")


def settled(page, kernel, secs=90):
    """The kernel booted from a link has run on to where it stops or steps slowly past its entry."""
    page.wait_for_function(RUNNING, arg=kernel, timeout=300000)
    wait_for(lambda: page.evaluate("!MKB.BM.pending && (!!MKB.stepper.end || (MKB.stepper.sinceEntry >= 0 && !MKB.ffActive))"), secs, 0.2)
    page.wait_for_timeout(2500)


def bt_place(browser, base, problems, r):
    """The link of a position of hello in the BIOS, and of minified Linux's start_kernel, each in a fresh tab at the page's own
    speed: once the machine has run past it the Page tab still shows the link's place (it followed EIP to 0x100000). Pause or
    Step there shows EIP again; the row's Go shows the place."""
    ctx, page = new_page(browser)
    try:
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        step_n(page, 600)
        n2, _ = mark_at(page, "N2 hello", False)
        links = [("hello", n2["t"]["pa"], link_of(page, n2))]
        opened(page, f"{base}/index.html?kernel={MINI}&paused=1", MINI)
        show_tab(page, "source")
        pa = page.evaluate("MKB.symbols.symbols.find((x) => x.name === 'start_kernel').paddr")
        page.evaluate("(p) => MKB.selectPage(p >>> 12)", pa)
        page.wait_for_selector(f'#listing .ins[data-addr="{pa}"]', timeout=60000)
        page.wait_for_timeout(1000)
        page.click(f'#listing .ins[data-addr="{pa}"]', button="right")
        page.wait_for_selector("#bm_dialog:not([hidden])")
        page.click("#bm_save")
        page.wait_for_timeout(300)
        links.append((MINI, pa, link_of(page, bm_state(page)["list"][-1])))
    finally:
        ctx.close()
    for kernel, pa, href in links:
        for q in ("", "&paused=1"):
            ctx, page = new_page(browser)
            tag = f"{kernel}{q}"
            try:
                page.goto(href.replace("#", q + "#", 1))
                if q:
                    page.wait_for_function(RUNNING, arg=kernel, timeout=300000)
                    page.wait_for_timeout(3000)
                else:
                    settled(page, kernel)
                r[tag + " note"] = status(page)[:120]
                at_place(page, pa, problems, r, f"{tag}: the link")
                # A run control shows where the machine is again.
                n0 = page.evaluate("MKB.stepper.steps")
                if page.evaluate("!MKB.stepper.end"):
                    if page.evaluate("MKB.runState") != "paused":
                        pause(page)
                    else:
                        show_tab(page, "machine")
                        page.click("#dbg_step")
                        wait_for(lambda: page.evaluate("MKB.stepper.steps") > n0, 20)
                        still(page)
                    show_tab(page, "page")
                    page.wait_for_timeout(500)
                    got = r[f"{tag}: after the control"] = page.evaluate(PLACE_JS)
                    if got["page"] != got["eip"] >> 12:
                        problems.append(f"{tag}: after Pause or Step the Page tab shows page {got['page']:#x}, EIP is {got['eip']:#x}")
                bm_open_list(page, False)
                click_row(page, {"id": page.evaluate("MKB.BM.list.at(-1).id")}, "bmgo")
                page.wait_for_timeout(1500)
                at_place(page, pa, problems, r, f"{tag}: the row's Go")
            finally:
                ctx.close()


def sk_link(browser, base):
    """The link of minified Linux's start_kernel (an instruction's bookmark): (its address, the link)."""
    ctx, page = new_page(browser)
    try:
        opened(page, f"{base}/index.html?kernel={MINI}&paused=1", MINI)
        show_tab(page, "source")
        pa = page.evaluate("MKB.symbols.symbols.find((x) => x.name === 'start_kernel').paddr")
        page.evaluate("(p) => MKB.selectPage(p >>> 12)", pa)
        page.wait_for_selector(f'#listing .ins[data-addr="{pa}"]', timeout=60000)
        page.wait_for_timeout(1000)
        page.click(f'#listing .ins[data-addr="{pa}"]', button="right")
        page.wait_for_selector("#bm_dialog:not([hidden])")
        page.click("#bm_save")
        page.wait_for_timeout(300)
        return pa, link_of(page, bm_state(page)["list"][-1])
    finally:
        ctx.close()


def bt_place_phone(browser, base, problems, r):
    """A3zb item 1 (verifier v3za/s/h7/place2-SK-390x844-dark-phone-1.5s, -6s): start_kernel's link in a fresh tab on a
    phone (mobile emulation: touch, a device scale of 2). At 1.5 s its line was at the bottom edge of the window, and by
    3 s a later drawing of the listing and of the notes above it had put it out of view while the machine stepped on.
    Its line is in view at each look from 1.5 s to 12 s after the tab got there."""
    pa, href = sk_link(browser, base)
    for size, scheme in (("390x844", "dark"), ("360x640", "light")):
        w, h = (int(x) for x in size.split("x"))
        ctx = browser.new_context(viewport={"width": w, "height": h}, color_scheme=scheme, service_workers="block", **PHONE)
        tag = f"phone {size} {scheme}"
        try:
            page = ctx.new_page()
            page.goto(href)
            wait_for(lambda: page.evaluate(f"!!(window.MKB && MKB.tab === 'page' && MKB.selectedPage === {pa >> 12} && !MKB.BM.pending)"), 300, 0.1)
            seen = r[tag] = []
            t0 = time.monotonic()
            for at in (1.5, 3, 4.5, 6, 9, 12):
                page.wait_for_timeout(max(0, (t0 + at - time.monotonic()) * 1000))
                got = page.evaluate(PLACE_JS)
                seen.append([at, got["seen"], got["page"], got["run"]])
                if not got["seen"] or got["page"] != pa >> 12 or got["tab"] != "page":
                    problems.append(f"{tag}: {at} s after start_kernel's link got to the Page tab its line is out of view: {got}")
                    break
            # A later change above the listing that pushes the line just below the window's bottom: it comes back into view.
            page.evaluate("(at) => { const l = document.getElementById('listing'), e = l.querySelector('[data-addr=\"' + at + '\"]'); "
                          "const d = document.createElement('div'); d.id = 'a3zb_grow'; d.style.height = Math.round(innerHeight - e.getBoundingClientRect().top + 4) + 'px'; "
                          "l.parentElement.insertBefore(d, l); }", pa)
            r[tag + ", grown"] = page.evaluate("[document.getElementById('a3zb_grow').offsetHeight, document.getElementById('listing').getBoundingClientRect().top]")
            ok = wait_for(lambda: page.evaluate(PLACE_JS)["seen"], 15, 0.2)
            got = r[tag + ", taller above"] = page.evaluate(PLACE_JS)
            if not ok or got["page"] != pa >> 12:
                problems.append(f"{tag}: after the part above the listing grew, start_kernel's line stays out of view: {got}")
        finally:
            ctx.close()


# The held line in the part of the listing that can be seen: under the sticky top bar, inside the window.
SHOWN_JS = """() => { const at = MKB.jumpHit, l = document.getElementById('listing'), e = l.querySelector('.jhit[data-addr="' + at + '"]');
  const b = l.getBoundingClientRect(), bar = document.querySelector('.top').getBoundingClientRect().bottom, q = e && e.getBoundingClientRect();
  const top = Math.max(b.top, bar), bottom = Math.min(b.top + l.clientHeight, innerHeight);
  return { tab: MKB.tab, page: MKB.selectedPage, run: MKB.runState, dead: !!(MKB.stepper && (MKB.stepper.end || MKB.stepper.dead())), line: q ? [Math.round(q.top), Math.round(q.bottom)] : null,
    band: [Math.round(top), Math.round(bottom)], seen: !!(q && q.height && q.top >= top - 2 && q.bottom <= bottom + 2) }; }"""


# A block put right above the listing, of a height that pushes the held line just below the window's bottom.
GROW_JS = """(at) => { const l = document.getElementById('listing'), e = l.querySelector('[data-addr="' + at + '"]');
  const d = document.createElement('div'); d.style.height = Math.max(40, Math.round(innerHeight - e.getBoundingClientRect().top + 4)) + 'px';
  l.parentElement.insertBefore(d, l); }"""


def place_kept(browser, problems, r, tag, href, pa, size, scheme, halt):
    """href (a link to the instruction at pa) in a fresh tab at size (a phone below 600 px wide, with mobile emulation); with
    halt, once the machine halted for good (it draws nothing more), else while it runs: the held line is in view at first,
    after the phone turned and back, and after a block grown above the listing."""
    w, h = (int(x) for x in size.split("x"))
    ctx = browser.new_context(viewport={"width": w, "height": h}, color_scheme=scheme, service_workers="block", **(PHONE if w < 600 else {}))
    tag = f"{tag} {size} {scheme}"
    try:
        page = ctx.new_page()
        page.goto(href)
        wait_for(lambda: page.evaluate(f"!!(window.MKB && MKB.tab === 'page' && MKB.selectedPage === {pa >> 12} && !MKB.BM.pending)"), 300, 0.1)
        if halt and not wait_for(lambda: page.evaluate(SHOWN_JS)["dead"], 120, 0.3):
            problems.append(f"{tag}: the machine did not halt: {page.evaluate(SHOWN_JS)}")
            return
        page.wait_for_timeout(2000)
        acts = [("at first", None)]
        if w < 600:
            acts += [(f"turned to {h}x{w}", lambda: page.set_viewport_size({"width": h, "height": w})),
                     (f"turned back to {size}", lambda: page.set_viewport_size({"width": w, "height": h}))]
        acts.append(("a block grown above the listing", lambda: page.evaluate(GROW_JS, pa)))
        for what, act in acts:
            if act:
                act()
            ok = wait_for(lambda: page.evaluate(SHOWN_JS)["seen"], 5, 0.2)
            got = r[f"{tag}: {what}"] = page.evaluate(SHOWN_JS)
            if not ok or got["page"] != pa >> 12 or got["tab"] != "page" or (halt and not got["dead"]):
                problems.append(f"{tag}: {what}: the held line out of view 5 s later: {got}")
            if not halt and (got["dead"] or got["run"] == "paused"):
                problems.append(f"{tag}: {what}: the case itself: the machine no longer runs: {got}")
    finally:
        ctx.close()


def bt_place_stopped(browser, base, problems, r):
    """A3zc item 4 (verifier v3zb/s/h1/place-N2-390x844-light-phone-turned): N2's link (hello in the BIOS) in a fresh tab on
    a phone; hello halts for good and draws nothing more. The phone turned to 844x390 put the held line out of view, and
    a block grown above the listing while stopped was not corrected either. The line comes back into view after each.
    A3zd item 1 (verifier v3zc/s/h4/placediag-N2-1280x900-light-02-grown, s/h3/place-N2-1280x900-dark-04-running-grown):
    the same at 1280x900, light and dark, where the listing was scrolled to its end already and the window scrolled only
    when under 120 px of the listing showed (225 did): N2's line stayed under the window's bottom. And while the machine
    runs: start_kernel's link (the minified Linux steps on) at 1280x900 with the block grown."""
    ctx, page = new_page(browser)
    try:
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        step_n(page, 600)
        b, _ = mark_at(page, "N2 hello", False)
        href, pa = link_of(page, b), b["t"]["pa"]
    finally:
        ctx.close()
    for size, scheme in (("390x844", "light"), ("390x844", "dark"), ("1280x900", "light"), ("1280x900", "dark")):
        place_kept(browser, problems, r, "N2 stopped", href, pa, size, scheme, True)
    # A3ze item 6: N2 while hello still runs (stepped at 10 a second from its entry at about 1,405,9xx, halted at
    # 1,406,191 some 20 s later), its line near its page's end: the case that failed at 1280 on 81a3776ff
    # (start_kernel's line is not near its page's end, so that case passed there).
    slow = href.replace("#", "&speed=10&fastforward=0&mips=10#", 1)
    for scheme in ("light", "dark"):
        place_kept(browser, problems, r, "N2 running", slow, pa, "1280x900", scheme, False)
    pa, href = sk_link(browser, base)
    for scheme in ("light", "dark"):
        place_kept(browser, problems, r, "start_kernel running", href, pa, "1280x900", scheme, False)


USER_SCROLL_JS = "(dy) => window.scrollTo(0, Math.max(0, scrollY + dy))"
SCROLLY_JS = "() => Math.round(scrollY)"


def bt_place_userscroll(browser, base, problems, r):
    """A3ze item 2 (verifier v3zd/s/h7/snapback-sk-1280x600-light-02-1-after): start_kernel's link in a fresh tab, the
    minified Linux steps on; a block grown above the listing, so the held line brought the window down to it. Then the
    person scrolls the window back up by keys (Home, PageUp, the up arrow, Shift+Space) or by its scrollbar (headless
    Chromium draws none: a window.scrollTo of the test's, which the page did not make). The page pulled the window back
    to the line within 100 to 300 ms; a wheel or a touch had released the hold. The window stays where the person put it
    for 3 s, and after a later change of the layout (a block added at the page's end)."""
    pa, href = sk_link(browser, base)
    ways = [("1280x600", "light", k) for k in ("Home", "PageUp", "ArrowUp", "Shift+Space", "scrollbar")] + \
        [("1280x600", "dark", "scrollbar"), ("390x844", "dark", "scrollbar")]
    for size, scheme, how in ways:
        w, h = (int(x) for x in size.split("x"))
        ctx = browser.new_context(viewport={"width": w, "height": h}, color_scheme=scheme, service_workers="block", **(PHONE if w < 600 else {}))
        tag = f"{size} {scheme} {how}"
        try:
            page = ctx.new_page()
            page.goto(href)
            wait_for(lambda: page.evaluate(f"!!(window.MKB && MKB.tab === 'page' && MKB.selectedPage === {pa >> 12} && !MKB.BM.pending)"), 300, 0.1)
            page.wait_for_timeout(2000)
            page.evaluate(GROW_JS, pa)
            ok = wait_for(lambda: page.evaluate(SHOWN_JS)["seen"] and page.evaluate(SCROLLY_JS) > 60, 10, 0.2)
            page.wait_for_timeout(1000)
            y0, got = page.evaluate(SCROLLY_JS), page.evaluate(SHOWN_JS)
            if not ok or got["run"] == "paused" or got["page"] != pa >> 12:
                problems.append(f"{tag}: the case itself: the hold did not bring the window down to the line, or the machine stopped: {y0}, {got}")
                continue
            # Every scrollY from here on (the page pulled the window back within 100 to 300 ms: a later look missed the scroll).
            page.evaluate("() => { window.A3ZE_YS = []; addEventListener('scroll', () => A3ZE_YS.push(Math.round(scrollY)), { passive: true }); }")
            if how == "scrollbar":
                page.evaluate(USER_SCROLL_JS, -y0)
            else:
                page.evaluate("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
                for _ in range(40 if how == "ArrowUp" else 3):
                    page.keyboard.press(how)
            page.wait_for_timeout(1000)
            ys = page.evaluate("A3ZE_YS.slice()")
            y1 = min(ys or [y0])
            seen = [y0, y1]
            for _ in range(6):
                page.wait_for_timeout(500)
                seen.append(page.evaluate(SCROLLY_JS))
            page.evaluate("() => { const d = document.createElement('div'); d.style.height = '40px'; d.textContent = 'a3ze'; document.body.appendChild(d); }")
            page.wait_for_timeout(2000)
            seen.append(page.evaluate(SCROLLY_JS))
            r[tag] = {"scrollY": seen, "scroll events": page.evaluate("A3ZE_YS.slice(0, 40)"), "run": page.evaluate("MKB.runState")}
            if y0 - y1 < 30:
                problems.append(f"{tag}: the case itself: the person's scroll did not move the window up: scrollY {seen}, scroll events {ys[:20]}")
            elif max(abs(y - y1) for y in seen[2:]) > 30:
                problems.append(f"{tag}: the window was pulled back to the held line after the person scrolled it: scrollY {seen}, scroll events "
                                f"{ys[:20]} (held {y0}, then the person's {y1}; want it to stay at {y1})")
        finally:
            ctx.close()


# ---- item 4: a link whose kernel cannot be fetched ---------------------------------

NOFETCH_JS = """() => ({ note: document.getElementById('bm_status').textContent, shown: document.getElementById('bm_status').getClientRects().length > 0,
  status: document.getElementById('status').textContent, menu: document.getElementById('kernel').value, ram: Number(document.getElementById('memory').value),
  runs: MKB.image && MKB.image.name, emuRam: MKB.emuRam, kernel: new URLSearchParams(location.search).get('kernel'), same: MKB.stepper === window.WAS })"""


def bt_nofetch(browser, base, problems, r):
    """The link's bzImage cannot be fetched (the network is gone): the list says at once that it was not opened and why, in a
    fresh tab. After the network is back, the same link opens it. Over a kernel from disk (mini.bin runs, its URL
    ?kernel=mini.bin), the link's #bm= alone is refused at once (it is for hello), and the row's Switch whose bzImage cannot
    be fetched says so at once; the machine, its menus and its URL stay. Then the Switch, the network back, opens it.
    (A3zb: the old setup here wrote ?kernel=hello over mini.bin without a navigation, a state no browser makes.)"""
    from tests.browser.bmfollow import file_of
    ctx, page = new_page(browser)
    try:
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        step_n(page, 600)
        b, _ = mark_at(page, "N2 hello", False)
        href = link_of(page, b)
    finally:
        ctx.close()
    ctx, page = new_page(browser)
    tab = "a fresh tab"
    try:
        ctx.route("**/kernels/hello/bzImage*", lambda route: route.abort())
        page.goto(href)
        ok = wait_for(lambda: page.evaluate("!!(window.MKB && MKB.kernels.length && !MKB.BM.pending)") and "was not opened" in status(page), 20, 0.2)
        got = r[tab] = page.evaluate(NOFETCH_JS)
        if not ok or not got["shown"] or "hello" not in got["note"] or "failed" not in got["note"]:
            problems.append(f"{tab}: 20 s after a link whose bzImage cannot be fetched: {got} (want the list to say it was not opened and why)")
        ctx.unroute("**/kernels/hello/bzImage*")
        page.evaluate("(h) => { location.hash = ''; location.hash = h; }", href.split("#", 1)[1])
        ok = wait_for(lambda: page.evaluate(RUNNING, "hello") and page.evaluate("!MKB.BM.pending") and status(page).startswith("At “N2 hello”"), 60, 0.3)
        r[tab + ", fetched again"] = status(page)[:100]
        if not ok:
            problems.append(f"{tab}: the link again, its bzImage there: {status(page)!r} (want it opened)")
    finally:
        ctx.close()
    ctx, page = new_page(browser)
    tab = "over a kernel from disk"
    try:
        opened(page, f"{base}/index.html?{HELLO_Q}", "hello")
        booted(page, lambda: page.set_input_files("#file", file_of(base, f"kernels/{MINI}/bzImage", "mini.bin")))
        pause(page)
        before = page.evaluate("[MKB.image.name, MKB.emuRam]")
        page.evaluate("window.WAS = MKB.stepper")
        ctx.route("**/kernels/hello/bzImage*", lambda route: route.abort())
        page.evaluate("(h) => { location.hash = h; }", href.split("#", 1)[1])
        ok = wait_for(lambda: page.evaluate("!MKB.BM.pending") and "was not opened" in status(page), 20, 0.2)
        got = r[tab + ": the link"] = page.evaluate(NOFETCH_JS)
        if not ok or not got["shown"] or "is for hello" not in got["note"] or not got["same"] or [got["runs"], got["emuRam"]] != before or \
                got["menu"] != before[0] or got["kernel"] != before[0]:
            problems.append(f"{tab}: N2's link (#bm= only) over {before}: {got} (want it refused at once, for hello; the machine, menus and URL kept)")
        n2 = {"id": page.evaluate("MKB.BM.list.at(-1).id")}  # (the link's bookmark in this browser)
        click_row(page, n2, "bmswitch")
        ok = wait_for(lambda: "failed" in status(page) and page.evaluate("!MKB.BM.pending"), 20, 0.2)
        page.wait_for_timeout(300)
        got = r[tab + ": its Switch"] = page.evaluate(NOFETCH_JS)
        if not ok or not got["shown"] or not got["same"] or [got["runs"], got["emuRam"]] != before or got["menu"] != before[0] or got["ram"] != before[1] or \
                got["kernel"] != before[0]:
            problems.append(f"{tab}: N2's Switch, hello's bzImage not fetched: {got} (want it said at once; mini.bin, its menus and URL kept)")
        ctx.unroute("**/kernels/hello/bzImage*")
        click_row(page, n2, "bmswitch")
        ok = wait_for(lambda: page.evaluate(RUNNING, "hello") and page.evaluate("!MKB.BM.pending") and status(page).startswith("At “N2 hello”"), 90, 0.3)
        r[tab + ", fetched again"] = status(page)[:100]
        if not ok:
            problems.append(f"{tab}: N2's Switch again, its bzImage there: {status(page)!r} (want it opened)")
    finally:
        ctx.close()
    # A kernel picked in the menu that cannot be fetched: the menu goes back to what runs.
    ctx, page = new_page(browser)
    try:
        opened(page, f"{base}/index.html?kernel=hello&paused=1", "hello")
        ctx.route(f"**/kernels/{MINI}/bzImage*", lambda route: route.abort())
        page.select_option("#kernel", MINI)
        wait_for(lambda: "Error" in (page.text_content("#status") or ""), 30)
        page.wait_for_timeout(300)
        got = r["picked"] = [page.text_content("#status"), page.evaluate("document.getElementById('kernel').value"), page.evaluate("MKB.image.name")]
        if got[1:] != ["hello", "hello"]:
            problems.append(f"a kernel picked that cannot be fetched: [status, the menu, the machine] {got} (want the menu on the machine's)")
    finally:
        ctx.close()


def suite_bmtie(ctx):
    only = [x for x in os.environ.get("MKB_BMTIE_ONLY", "").split(",") if x]
    cases = (bt_cmdline, bt_settings, bt_inputs, bt_same, bt_old, bt_jitclock, bt_place, bt_place_phone, bt_place_stopped, bt_place_userscroll, bt_nofetch)
    return run_cases(ctx, "bmtie", tuple(c for c in cases if not only or c.__name__ in only))
