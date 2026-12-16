"""Suite bmrnd's ops on a record no step gets to (plan A3w; bmrnd.py runs them): its Go, and its link in a fresh
browser. Such a record is made by op_oldrec (bmrnd.py): debian-6.1-686 or its bzImage from disk at 32 MB, a size this
page refuses for that kernel, as an older page (109c2558a) made it."""

from tests.browser.bmapply import click_row, status
from tests.browser.bmrndcheck import NOTHING, ROWS_JS, check_dead, check_dead_said, dead, in_view, rows_fit
from tests.browser.common import bm_close_menu, bm_open_list, bm_state, wait_for


def link_dead(s, p, rec, tag):
    """A3w (verifier v3v/s/link-L1-opened): a link to a position no step gets to, in a fresh browser (its run made at a
    size this page refuses, its snapshot not there), boots nothing and says why at once, as its row does; it booted
    the kernel at another size and said "At ..."."""
    wait_for(lambda: p.evaluate("!!(window.MKB && MKB.kernels.length && MKB.BM && !MKB.BM.pending)") and status(p), 120, 0.3)
    p.wait_for_timeout(1500)
    said = status(p)
    on = p.evaluate("!!MKB.emulator")
    if on or "not opened" not in said or NOTHING not in said:
        s.problems.append(f"{tag}: the link of {rec['label']!r} (no step gets to it) in a fresh browser: {said!r}, a machine "
                          f"{'booted' if on else 'not booted'} (want none booted, and why)")
    check_dead_said(said, rec, s.problems, tag + " the link's note")
    in_view(p, "bm_status", s.problems, tag + " the link's note")
    lid = next((x["id"] for x in bm_state(p)["list"] if x["name"] == rec["label"]), rec["id"])
    bm_open_list(p, s.phone)
    rows_fit(p, s.problems, tag + " the link's page")
    row = next((x for x in p.evaluate(ROWS_JS) if x["id"] == lid), None)
    if not row:
        s.problems.append(f"{tag}: the link of {rec['label']!r}: no row for it")
    else:
        check_dead(row, rec, s.problems, tag + " the link's row")
    return rec["label"] + " (no step gets to it): " + said[:80]


# The ops that boot, restore, replay or open a position: each that moved the machine replaces the line a link that
# booted nothing left (A3y).
# The machine a link left, and a count of the snapshots restored into it since (emulator.restore_state, which a
# Restore calls; cpustate.js).
LINKED_JS = """() => { window.LINKED = MKB.stepper; window.RESTORES = 0; const em = MKB.emulator;
  if (em && !em.mkbCounted) { const f = em.restore_state.bind(em); em.restore_state = (...a) => { window.RESTORES++; return f(...a); };
    em.mkbCounted = true; } }"""
CHANGERS = {"go", "pick", "ram", "initrd", "disk", "restore", "replay", "switch", "snapsw", "snaprestore", "follow", "reload", "rebuild", "linktab",
            "oldrec"}


def op_linktab(s, tag):
    """A3y: a bookmark's link opened in the seed's own tab (only its #bm= new: the tab keeps its ?kernel=). One no step
    gets to boots nothing and its status line says why (verifier v3x/s/h2/hash-L1-E1-L0-E2-3-E2: that line stayed over
    a machine a later link had moved); line_check then follows the line."""
    if not s.recs:
        return None
    rec = s.rng.choice(s.recs)
    bm_open_list(s.page, False)
    href = s.page.evaluate("(id) => document.querySelector('#bm_list .bmrow[data-id=\"' + id + '\"] a.bmlink').href", rec["id"])
    bm_close_menu(s.page)
    s.page.evaluate("window.WAS = MKB.stepper; window.WASAT = MKB.stepper && MKB.stepper.steps; document.getElementById('bm_status').textContent = ''")
    s.page.evaluate("(h) => { location.hash = h; }", href.split("#", 1)[1])
    wait_for(lambda: s.page.evaluate("!!(MKB.BM && !MKB.BM.pending && MKB.stepper && MKB.emuReady)") and status(s.page), 300, 0.3)
    s.page.wait_for_timeout(800)
    said, line = status(s.page), s.page.text_content("#status") or ""
    if not dead(rec):
        return rec["label"] + " (in this tab): " + said[:80]
    if f"“{rec['label']}” was not opened" not in line or "Nothing was booted for it." not in line or \
            s.page.evaluate("MKB.stepper !== window.WAS || MKB.stepper.steps !== window.WASAT"):
        s.problems.append(f"{tag}: the link of {rec['label']!r} (no step gets to it) in this tab: the status line {line!r}, "
                          f"the machine {'moved' if s.page.evaluate('MKB.stepper !== window.WAS') else 'as it was'} (want why, nothing booted)")
    check_dead_said(said, rec, s.problems, tag + " the link's note")
    # (What the next op does to the machine: a new machine, another count, a position gone to, a snapshot restored.)
    s.page.evaluate(LINKED_JS)
    s.linkline = rec["label"]
    return rec["label"] + " (in this tab, no step gets to it): " + line[:80]


def line_check(s, op, tag):
    """A3y: after a link in this tab that booted nothing (op_linktab), the first op that moves the machine (boots,
    restores, replays or goes to a position) replaces its status line, which named that link over a machine it had
    nothing to do with."""
    label = getattr(s, "linkline", None)
    if not label:
        return
    page = s.page
    if op not in CHANGERS:
        # (A step or Continue moves the machine and leaves the line: what is checked is the next op that changes it.)
        page.evaluate(LINKED_JS)
        return
    if op == "linktab" and f"“{label}” was not opened" in (page.text_content("#status") or "") and \
            page.evaluate("MKB.stepper === window.LINKED && !window.RESTORES"):
        return  # (the same link again, or another one that booted nothing and named this one: op_linktab checked it)
    # (A new machine, a snapshot restored or "At" a position. Not the count: a running machine moves without an op.
    # Not the Snapshots tab's data-restored either: it names the last snapshot restored, and a Restore that is off
    # moved nothing (seed 14163).)
    how = page.evaluate("[!MKB.stepper || MKB.stepper !== window.LINKED, window.RESTORES || 0]")
    how.append(status(page)[:60])
    if not (how[0] or how[1] or how[2].startswith("At “")):
        return
    s.linkline = None
    line = page.text_content("#status") or ""
    if f"“{label}” was not opened" in line or "Nothing was booted for it" in line:
        s.problems.append(f"{tag}: the status line still says {line!r} after {op} moved the machine ({how}) (want it replaced)")


def op_go(s, tag):
    """A3w: the name (Go) of a row no step gets to: says why at once, as the row does, boots nothing and is not "At"
    it (on debian-6.1-686 at 64 MB it moved the view to its EIP and said "At ...")."""
    ok = [x for x in s.recs if dead(x)]
    if not ok:
        return None
    rec = s.rng.choice(ok)
    s.page.evaluate("window.WAS = MKB.stepper; document.getElementById('bm_status').textContent = ''")
    click_row(s.page, rec["b"], "bmgo")
    wait_for(lambda: status(s.page) and s.page.evaluate("!MKB.BM.pending"), 30)
    s.page.wait_for_timeout(500)
    said = status(s.page)
    if said.startswith("At “") or "not opened" not in said or s.page.evaluate("MKB.stepper !== window.WAS"):
        s.problems.append(f"{tag}: Go of {rec['label']!r} (no step gets to it): {said!r} (want why, and nothing booted)")
    check_dead_said(said, rec, s.problems, tag + " Go's note")
    in_view(s.page, "bm_status", s.problems, tag + " Go's note")
    return rec["label"] + " (Go refused): " + said[:80]
