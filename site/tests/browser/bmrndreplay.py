"""Suite bmrnd's Replay of a row (bmrnd.py runs it), and the helpers its ops share: a record picked, its row, the
machine compared with it."""

import re

from tests.browser.bmapply import status
from tests.browser.bmrndcheck import check_dead_said, check_text, boot_of, in_view, kernel_differs, short
from tests.browser.common import bm_close_menu, bm_open_list, show_tab, wait_for

# A3zb, seed 22065: a bzImage fetched while window.HOLD_BZ (a time) is ahead waits until then (Seed.new_page adds it
# to each seed's page; op_replay holds its Replay's fetch, so a check that does not wait for the replay meets it
# still loading every time, where before it met the machine before the boot or after it by chance).
FETCH_HOLD_JS = """(() => { const f = window.fetch;
  window.fetch = function (u, ...a) { const w = (window.HOLD_BZ || 0) - Date.now();
    return w > 0 && /bzImage/.test(String(u)) ? new Promise((r) => setTimeout(r, w)).then(() => f.call(this, u, ...a)) : f.call(this, u, ...a); }; })()"""
# The Replay started: its run waits for its boot, or a replay began after the click (replay.js INPUT).
STARTED_JS = "() => !!MKB.INPUT.next || MKB.INPUT.replay !== window.RP_WAS"
# A replay whose boot is still to come (a check of the machine then sees the one before it, or one half booted).
PENDING_JS = "() => !!MKB.INPUT.next"


def pick_rec(s, cond):
    ok = [x for x in s.recs if cond(x)]
    return s.rng.choice(ok) if ok else None


def row_of(s, rec):
    """rec's row as the list shows it (the menu closed again: an op that then does nothing leaves the page as it was)."""
    bm_open_list(s.page, False)
    try:
        return row_read(s, rec)
    finally:
        bm_close_menu(s.page)


def row_read(s, rec):
    return next((x for x in s.page.evaluate("""() => [...document.querySelectorAll('#bm_list .bmrow')].map((l) => ({ id: l.dataset.id,
      restore: l.querySelector('.bmrestore') ? !l.querySelector('.bmrestore').disabled && !/^Restore (cannot work here|is off)/.test(l.querySelector('.bmrestore').title) : null,
      replay: !!l.querySelector('.bmreplay') && !l.querySelector('.bmreplay').disabled,
      sw: !!l.querySelector('.bmswitch'), why: (l.querySelector('.bmwhy') || {}).textContent || '' }))""") if x["id"] == rec["id"]), None)


def same_machine(s, rec, tag, ram=True):
    """(b): the machine is rec's (its kernel bytes, initrd and, for a snapshot, RAM)."""
    now = s.cur()
    bad = kernel_differs(rec, now) or rec["i"] != now["i"] or (ram and rec["snap"] and rec["ram"] != now["ram"])
    if bad:
        s.problems.append(f"{tag}: the machine is {short(now)}, not the bookmark's {short(rec)}")
    return not bad


def op_replay(s, tag):
    """A row's Replay: refused, it says why in the list; started, it matches at the bookmark. A3zb, seed 22065: the
    test took the note an earlier refused Replay had left in the list ("Cannot replay “m1”") for this one's refusal,
    did not wait, and checked the rows while m3's replay booted minified-linux over mini.bin; it tells the two apart
    by the page's replay state now, and a refusal by its own note, written by this click."""
    rec = pick_rec(s, lambda x: x["run"])
    row = rec and row_of(s, rec)
    if not row or not row["replay"]:
        return None
    cur = s.cur()
    bm_open_list(s.page, False)
    s.page.evaluate("() => { window.RP_WAS = MKB.INPUT.replay; window.HOLD_BZ = Date.now() + 3000; document.getElementById('bm_status').textContent = ''; }")
    s.page.click(f'#bm_list .bmrow[data-id="{rec["id"]}"] .bmreplay')
    mine = f"Cannot replay “{rec['label']}”"
    wait_for(lambda: s.page.evaluate(STARTED_JS) or status(s.page).startswith(mine), 10, 0.1)
    if not s.page.evaluate(STARTED_JS):
        said = status(s.page)
        if not said.startswith(mine):
            s.problems.append(f"{tag}: the Replay of {rec['label']!r} neither started nor said why not: the list says {said!r}")
            return "error"
        check_text(said, rec, cur, boot_of(s.ks, s.own_sha, rec, cur), s.problems, tag + " Replay's reason")
        check_dead_said(said, rec, s.problems, tag + " Replay's reason")
        in_view(s.page, "bm_status", s.problems, tag + " Replay's reason")
        return rec["label"] + ": " + said[:80]
    show_tab(s.page, "snapshots")
    wait_for(lambda: not s.page.evaluate(PENDING_JS) and
             re.search(r"Replay matched|Replay differs|Cannot replay|Replay failed|did not start", s.page.inner_text("#run_status")), 600, 0.2)
    said = s.page.inner_text("#run_status")[:300]
    if not said.startswith("Replay matched"):
        s.problems.append(f"{tag}: Replay of {rec['label']!r} on {short(cur)}: {said!r}")
    elif s.page.evaluate("MKB.stepper.steps") != rec["at"]:
        s.problems.append(f"{tag}: Replay of {rec['label']!r} matched at {s.page.evaluate('MKB.stepper.steps'):,}, the bookmark is at {rec['at']:,}")
    same_machine(s, rec, tag + " after the Replay", ram=False)
    return rec["label"] + " replayed"
