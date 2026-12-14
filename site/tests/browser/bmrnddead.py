"""Suite bmrnd's ops on a record no step gets to (plan A3w; bmrnd.py runs them): its Go, and its link in a fresh
browser. Such a record is made by op_oldrec (bmrnd.py): debian-6.1-686 or its bzImage from disk at 32 MB, a size this
page refuses for that kernel, as an older page (109c2558a) made it."""

from tests.browser.bmapply import click_row, status
from tests.browser.bmrndcheck import NOTHING, ROWS_JS, check_dead, check_dead_said, dead, in_view, rows_fit
from tests.browser.common import bm_open_list, bm_state, wait_for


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
