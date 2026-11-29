"""Browser test suite oldway (test_browser.py --suites): records that older
pages made with their own buttons, which do not say what decides where
their run goes (way.js, plan A3j): this page goes on as the run was, and
says what it is or that it is not known.

The older pages are built from git: 658155e08 (MKB_OLD_PAGE) and 8be32daf3,
the last one before A3j (MKB_A3I_PAGE): their site directories with
app.bundle.js, index.html, style.css, sw.js and snapworker.js, served on the
same origin, so this page opens the storage they wrote."""

import os
import shutil
import tempfile
import time

import jscov
from tests.browser.common import report, show_tab, snap_rows, wait_for
from tests.browser.hprun import DEBIAN, MINI, steps
from tests.browser.pickway import ANOTHER
from tests.browser.preentry_old import TYPES
from tests.browser.restored import SAME, STATE_JS, restore
from tests.browser.ways import DEBIAN_ENTRY, DP, P, Row, play, still

NOT_KNOWN = "Not known whether this is the untouched run"


def old_row(ctx, base, old, kernel, query, problems, tag, ops):
    """The older page in old on a page of ctx, with ops done: its Row."""
    def route(rt):
        path = rt.request.url.split("?")[0][len(base) + 1:] or "index.html"
        local, ext = os.path.join(old, path), os.path.splitext(path)[1]
        if "/" not in path and os.path.isfile(local) and ext in TYPES:
            rt.fulfill(status=200, content_type=TYPES[ext], body=open(local, "rb").read())
        else:
            rt.continue_()

    page = ctx.new_page()
    page.route(f"{base}/**", route)
    # What that page says is not judged.
    row = Row(page, base, kernel, query, [], tag)
    row.open()
    if page.evaluate("fetch('app.bundle.js').then((x) => x.text()).then((t) => t.includes('wayRecord'))"):
        problems.append(f"{tag}: the page served is this one (test setup)")
        raise RuntimeError("test setup")
    for op in ops:
        row.do(op, 1500)
    return row


def ends(row, secs=1500):
    row.do("end", secs)
    return {**row.page.evaluate(STATE_JS), "said": row.said()["count"]}


def restored(ctx, base, kernel, query, setup, rid, problems, tag):
    """This page, the record rid restored in it."""
    page = ctx.new_page()
    row = Row(page, base, kernel, query, problems, tag)
    row.open()
    for op in setup:
        row.do(op, 600)
    show_tab(page, "snapshots")
    wait_for(lambda: rid in {x["id"] for x in snap_rows(page)["rows"] if x["kernel"] == "match"}, 120)
    restore(page, rid)
    still(page)
    return row


def ow_stepped(browser, base, old, sha, problems, r):
    """The minified Linux stepped at 100k/s with the count off, saved by the
    older page: its log says it was only stepped. Restored with full speed
    picked it steps on to the untouched run's end, not called another run."""
    tag = f"{sha}: a stepped run's record"
    ref = play(browser, base, "slow", ["end"], problems, tag + " (untouched)", 600)
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block", accept_downloads=True)
    try:
        old_page = old_row(ctx, base, old, MINI, "&paused=1", problems, tag, ["count:off", "speed:100000"] + P + ["save"])
        rid, at = old_page.saved[0], steps(old_page.page)
        old_page.page.close()
        row = restored(ctx, base, MINI, "&paused=1", ["count:off", "speed:full"], rid, problems, tag)
        if steps(row.page) != at:
            problems.append(f"{tag}: restored at {steps(row.page)}, saved at {at}")
        s = row.said()
        got = ends(row)
        r["stepped"] = {"menu": s["full"], "end": got["steps"], "said": got["said"][:400]}
        if s["full"] != "full (stepped)":
            problems.append(f"{tag}: restored, the speed menu says {s['full']!r}")
        differs = [k for k in SAME if got[k] != ref[k]]
        if differs or ANOTHER in got["said"] or NOT_KNOWN in got["said"]:
            problems.append(f"{tag}: differs in {differs}: {got['said'][:400]!r}")
    finally:
        ctx.close()


# What an older page's log and stop facts say of other runs of the
# minified Linux, saved with its own buttons: the URL's parameters, what is
# done there, and what this page says once it is restored, in the record of
# 658155e08 (which does not say whether a Run to ran the JIT) and 8be32daf3
# (which does): "another", "not known" or "" (neither).
OLD_LOGS = {
    "a stepped Run to": ("&paused=1", ["count:off", "speed:full", "runto:start_kernel", "save"], ("not known", "")),
    "a Run to with the JIT": ("&paused=1", ["count:off", "speed:100000", *P, "runto:do_exit", "save"], ("not known", "another")),
    "another clock": ("&paused=1", ["count:off", "speed:100000", *P, "clock:100", "cont", "wait:700", "pause", "save"], ("another", "another")),
    "the count off, then the JIT": ("&paused=1", ["speed:100000", *P, "speed:full", "count:off", "end", "save"], ("another", "another")),
    "real time": ("&paused=1&speed=full&mips=real", ["count:off", "cont", "wait:4000", "save"], ("", "")),
}


def ow_logs(browser, base, old, sha, problems, r):
    """OLD_LOGS: what this page says of each record."""
    for name, (query, ops, wants) in OLD_LOGS.items():
        tag, want = f"{sha}: {name}", wants[sha != "658155e08"]
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block", accept_downloads=True)
        try:
            old_page = old_row(ctx, base, old, MINI, query, problems, tag, ops)
            rid = old_page.saved[0]
            old_page.page.close()
            row = restored(ctx, base, MINI, "&paused=1&mips=10", ["count:off", "speed:full"], rid, problems, tag)
            said = row.said()["count"]
            r[name] = said[:400]
            got = "another" if ANOTHER in said else "not known" if NOT_KNOWN in said else ""
            if got != want or (want and "stays the same run" in said) or "Nothing has run yet" in said:
                problems.append(f"{tag}: restored, want {want!r}: {said[:400]!r}")
        finally:
            ctx.close()


def ow_spacing(browser, base, problems, r):
    """This page's record of a run the JIT ran, restored where ?revjitk=
    keeps the JIT's checkpoints at other counts: said to be another run."""
    tag = "the JIT's checkpoints at other counts"
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        row = Row(ctx.new_page(), base, MINI, "&paused=1&speed=full", problems, tag)
        row.open()
        for op in ("count:off", "end", "save"):
            row.do(op, 600)
        for query, want in (("&paused=1&speed=full", False), ("&paused=1&speed=full&revjitk=200000", True)):
            said = restored(ctx, base, MINI, query, [], row.saved[0], problems, tag).said()["count"]
            r[query] = said[:300]
            if (ANOTHER in said and "?revjitk=" in said) != want:
                problems.append(f"{tag}: restored with {query}: {said[:400]!r}")
    finally:
        ctx.close()


def ow_irq0(ctx, base, rid, irq0, problems, tag, r):
    """8be32daf3's record at Debian's prompt, whose IRQ0 count was not known
    (ow_restored): once this page's own record of the same boot is stored,
    a page that has not booted it knows the count, irq0."""
    jscov.hold()
    try:
        own = Row(ctx.new_page(), base, DEBIAN, "&speed=full&count=0", problems, tag)
        own.open()
        for op in DP + ["save"]:
            own.do(op, 1500)
    finally:
        jscov.release()
    row = restored(ctx, base, DEBIAN, "&paused=1", ["count:off", "speed:full"], rid, problems, tag)
    r["prompt, with a newer record"] = line = row.page.text_content("#vclock")
    if f"IRQ0 \u00d7{irq0:,}" not in line:
        problems.append(f"{tag}: the prompt's record with a newer record of its boot: {line!r}, want {irq0:,}")


def ow_restored(ctx, base, records, sha, problems, tag, r):
    """Debian's records restored in a page with coverage (it only restores).
    658155e08 left the fast-forward at the pause: the JIT's first stretch
    began there, not at the kernel entry."""
    page_row = restored(ctx, base, DEBIAN, "&paused=1", ["count:off", "speed:full"], records["saved"], problems, tag)
    for name, want, text in (("saved", ANOTHER, "a snapshot saved at"), ("prompt", NOT_KNOWN, ""),
                             ("count off", ANOTHER, "run by the JIT from " if sha == "658155e08" else
                              f"run by the JIT from the kernel entry, {DEBIAN_ENTRY:,} (as after a boot at full speed with the count off)")):
        page = page_row.page
        restore(page, records[name])
        still(page)
        show_tab(page, "snapshots")
        if not page.inner_text("#snap_status").startswith("Restored"):
            problems.append(f"{tag}: {name}: {page.inner_text('#snap_status')[:300]!r}")
            continue
        s = page_row.said()
        line = page.text_content("#vclock")
        r[f"{name}, restored"] = {"said": s["count"][:400], "menu": s["full"], "line": line}
        if want not in s["count"] or text not in s["count"] or (want == NOT_KNOWN and ANOTHER in s["count"]) or s["full"] != "full (JIT)":
            problems.append(f"{tag}: {name}, restored, menu {s['full']!r}: {s['count'][:500]!r}")
        if sha == "658155e08" and "the kernel entry," in s["count"]:
            problems.append(f"{tag}: {name}: not at the kernel entry: {s['count'][:500]!r}")
        if "IRQ0 count not known" not in line:
            problems.append(f"{tag}: {name}, restored in a page that has not booted it: {line!r}")


def ow_jit(browser, base, old, sha, problems, r):
    """Debian under the JIT: the run file that the older page downloaded at a
    pause replays to its end and goes on to the untouched run's prompt (what
    was done to it before is not known); its Save after that reset the
    JIT's state, so the restored run is another one, and the page says so.
    The record's IRQ0 count from its fast-forward boot is not known to a
    page that has not seen that boot."""
    tag = f"{sha}: a JIT run's records"
    tmp = tempfile.mkdtemp(prefix="mkb-oldway-")
    held = [True]
    jscov.hold()  # Debian's boots (under coverage about 20 times slower)
    try:
        ref = play(browser, base, "Debian JIT", ["stop"], problems, tag + " (untouched)", 1500)
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block", accept_downloads=True)
        try:
            old_page = old_row(ctx, base, old, DEBIAN, "&speed=full&count=0", problems, tag, DP + ["download", "save"])
            rid, at = old_page.saved[0], steps(old_page.page)
            run_file = os.path.join(tmp, "old.mkbrun.json")
            shutil.copy(old_page.file, run_file)
            old_page.page.close()

            row = restored(ctx, base, DEBIAN, "&paused=1", ["count:off", "speed:full"], rid, problems, tag)
            line = row.page.text_content("#vclock")
            s = row.said()
            r["saved, restored"] = {"at": at, "line": line, "menu": s["full"], "said": s["count"][:400]}
            if steps(row.page) != at or ANOTHER not in s["count"] or s["full"] != "full (JIT)":
                problems.append(f"{tag}: restored at {steps(row.page)} (saved at {at}), menu {s['full']!r}: {s['count'][:400]!r}")
            if "IRQ0 count not known" not in line:
                problems.append(f"{tag}: restored in a page that has not booted it: {line!r}")
            got = ends(row)
            r["saved, end"] = {"steps": got["steps"], "said": got["said"][:300]}
            if all(got[k] == ref[k] for k in SAME) or ANOTHER not in got["said"]:
                problems.append(f"{tag}: the restored run ended at {got['steps']} (untouched {ref['steps']}): {got['said'][:400]!r}")
            row.page.close()

            page = ctx.new_page()
            row = Row(page, base, DEBIAN, "&paused=1", problems, tag)
            row.open()
            row.file = run_file
            row.do("replayfile", 1500)
            s = row.said()
            r["replayed"] = {"at": steps(page), "menu": s["full"], "said": s["count"][:400]}
            if NOT_KNOWN not in s["count"] or ANOTHER in s["count"] or s["full"] != "full (JIT)":
                problems.append(f"{tag}: replayed, menu {s['full']!r}: {s['count'][:400]!r}")
            got = ends(row)
            r["replayed, end"] = {"steps": got["steps"], "ram": got["ram"], "said": got["said"][:300]}
            differs = [f"{k} {got[k]} for {ref[k]}" for k in SAME if got[k] != ref[k]]
            if differs:
                problems.append(f"{tag}: the replayed run went on to another end: {differs}")
            row.page.close()
            # Saved again at its prompt, and a boot counted until its count
            # was switched off on the fast-forward. Their pages stay open: in
            # Playwright's temporary context a record's Blob could not be read
            # when the page that saved it was closed and no other was open.
            records = {"saved": rid}
            old_page = old_row(ctx, base, old, DEBIAN, "&speed=full&count=0", problems, tag, ["stop", "save"])
            records["prompt"] = old_page.saved[0]
            old_page = old_row(ctx, base, old, DEBIAN, "&speed=full&count=1", problems, tag, ["pauseff", "count:off", "cont"] + DP + ["save"])
            records["count off"] = old_page.saved[0]
            jscov.release()
            held[0] = False
            ow_restored(ctx, base, records, sha, problems, tag, r)
            if sha != "658155e08":
                ow_irq0(ctx, base, records["prompt"], ref["irq0"], problems, tag, r)
        finally:
            ctx.close()
    finally:
        if held[0]:
            jscov.release()
        shutil.rmtree(tmp, ignore_errors=True)


def suite_oldway(ctx):
    failed = False
    for sha, env in (("658155e08", "MKB_OLD_PAGE"), ("8be32daf3", "MKB_A3I_PAGE")):
        old = os.environ.get(env, "")
        for name, fn in (("ow_stepped", ow_stepped), ("ow_logs", ow_logs), ("ow_jit", ow_jit)):
            problems, r = [], {}
            t0 = time.monotonic()
            if not os.path.isfile(os.path.join(old, "app.bundle.js")):
                problems.append(f"{env} does not hold the page of {sha} (app.bundle.js)")
            else:
                try:
                    fn(ctx.browser, ctx.base, old, sha, problems, r)
                except Exception as e:  # noqa: BLE001 (the results so far are reported)
                    problems.append(f"{type(e).__name__}: {str(e)[:600]}")
            failed |= report("oldway", problems, r, case=f"{name} {sha}", seconds=round(time.monotonic() - t0))
    problems, r = [], {}
    try:
        ow_spacing(ctx.browser, ctx.base, problems, r)
    except Exception as e:  # noqa: BLE001 (the results so far are reported)
        problems.append(f"{type(e).__name__}: {str(e)[:600]}")
    return report("oldway", problems, r, case="ow_spacing") | failed
