"""Browser test suite stops (test_browser.py --suites): where the site's own
boots stop untouched comes with the page (stops.json, made by gen-stops.py,
plan A3l), so a first visit's verdict at the stop is definite: the same
state or another run, never "can be". gen-stops.py --check boots every one
again in CI's job stops-check."""

import contextlib
import importlib.util
import io
import json
import pathlib
import tempfile

from tests.browser.common import SITE, kernel_entries, show_tab, wait_for
from tests.browser.hprun import DEBIAN, MINI, steps
from tests.browser.rndway import stored_stops
from tests.browser.ways import still
from tests.browser.wholerun import Page, boot, run_cases

SAME, ANOTHER, CAN = "in the same state", "This is another run", "can be another run"
WORDS = (SAME, ANOTHER, CAN)
# No storage at all, as with a browser that blocks site data.
BLOCKED = """() => { Object.defineProperty(window, 'localStorage', { get() { throw new DOMException('blocked', 'SecurityError'); } }); }"""
POISON = """() => { if (!localStorage.getItem('mkb-stops')) localStorage.setItem('mkb-stops', '[["any key", "any state"]]'); }"""


def gen_stops():
    spec = importlib.util.spec_from_file_location("gen_stops", SITE / "gen-stops.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def shipped(page):
    return page.evaluate("fetch('stops.json').then((r) => r.json())")["stops"]


def verdict(row, what, want, r):
    """The word the count line has at the stop (one of WORDS, none other)."""
    said = row.view()["count"]
    r[what] = [steps(row.page), said[:300]]
    got = [w for w in WORDS if w in said]
    if got != ([want] if want else []):
        row.bad(f"{what} at {steps(row.page):,}: {said[:500]!r}, want {want or 'nothing'!r}")


def st_complete(browser, base, problems, r):
    """Every kernel of the list, on each virtual clock, in each way, once."""
    gen = gen_stops()
    with Page(browser, base, MINI, boot(paused=1), problems, "stops.json") as row:
        stops = shipped(row.page)
        clocks = row.page.evaluate("MKB.CLOCKS.map(([v]) => v).filter((v) => v !== 'real')")
        want = [f"{k} {c} {w}" for k, c, w in gen.boots(list(kernel_entries()), gen.WAYS, clocks)]
        have = [s["boot"] for s in stops]
        r["boots"] = len(have)
        r["bytes"] = row.page.evaluate("fetch('stops.json').then((r) => r.text()).then((t) => t.length)")
        if sorted(have) != sorted(want) or len({s["key"] for s in stops}) != len(stops):
            row.bad(f"missing {sorted(set(want) - set(have))}, not wanted {sorted(set(have) - set(want))}, {len(stops)} boots")
        if gen.page_clocks() != clocks:
            row.bad(f"gen-stops.py has the clocks {gen.page_clocks()}, the page {clocks}")
        mine = row.page.evaluate("MKB.snapKeyWait()")
        keys = [json.loads(s["key"]) for s in stops if s["boot"].startswith(MINI + " ")]
        if not keys or any(k[0] != mine for k in keys):
            row.bad(f"the minified Linux's keys are of {[k[0] for k in keys][:2]}, its bytes are {mine}")


def st_first_visit(browser, base, problems, r):
    """The boots of w3, a01 and a33 to a35, and runs that differ, on a first
    visit: definite at the stop; before it "can be" at most."""
    for name, b, ops, want in (
            ("w3: one Step at the reset vector", boot(paused=1, count=0), ["step", "toend"], SAME),
            ("the same at 100/µs", boot(paused=1, count=0, clock="100"), ["step", "toend"], None),
            ("a34: 100 Steps, Save, reload, Restore", boot(paused=1, count=0), ["stepn:100", "toend", "save", "reload", "restore:0"], None),
            ("untouched JIT", boot(count=0), ["toend"], ""),
            ("untouched, counted", boot(), ["toend"], ""),
            ("JIT from reset, Run to", boot(paused=1, count=0), ["runto:start_kernel", "toend"], ANOTHER),
            ("stepped, clock 100", boot(paused=1, speed="1000000"), ["run:600", "clock:100", "toend"], ANOTHER)):
        with Page(browser, base, MINI, b, problems, name) as row:
            for op in ops:
                row.act(op, 120)
            if want is None:  # equal or not: the state decides, "can be" never
                said = row.view()["count"]
                r[name] = [steps(row.page), said[:300]]
                if CAN in said or not (SAME in said or ANOTHER in said):
                    row.bad(f"at {steps(row.page):,}: {said[:400]!r}")
            else:
                verdict(row, name, want, r)


def st_blocked(browser, base, problems, r):
    """The same with the browser's storage blocked."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.add_init_script(f"({BLOCKED})()")
    try:
        for name, ops, want in (("untouched", ["toend"], "Counted"), ("one Step", ["step", "toend"], SAME),
                                ("Run to", ["runto:start_kernel", "toend"], ANOTHER)):
            with Page(browser, base, MINI, boot(paused=1, count=0), problems, f"storage blocked, {name}", ctx) as row:
                for op in ops:
                    if op == "toend":
                        show_tab(row.page, "machine")
                        row.page.click("#dbg_continue")
                        row.stop(120)
                    else:
                        row.do_op(op, *op.partition(":")[::2], 120)
                said = row.page.text_content("#count_text")
                r[name] = said[:200]
                if want not in said or CAN in said:
                    row.bad(f"{said[:400]!r}, want {want!r}")
    finally:
        ctx.close()


def st_old_entries(browser, base, problems, r):
    """What older pages kept, under keys that could name other bytes, is gone."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.add_init_script(f"({POISON})()")
    try:
        with Page(browser, base, MINI, boot(paused=1, count=0), problems, "older entries", ctx) as row:
            r["kept"] = stored_stops(row.page)
            if any(k == "any key" for k, _ in r["kept"]):
                row.bad(f"an older page's entries are still there: {r['kept']}")
    finally:
        ctx.close()


def st_old_verdict(browser, base, problems, r):
    """A snapshot of a page before A3l with a verdict that can rest on
    another initrd's stop (here the wrong one): it is compared again."""
    with Page(browser, base, MINI, boot(paused=1, count=0), problems, "an older verdict") as row:
        for op in ("step", "toend", "save"):
            row.act(op, 120)
        row.page.evaluate("(id) => { const w = MKB.snapById(id).meta.stop.way; delete w.box; w.stop = { ...w.stop, same: false }; }", row.saved[0])
        row.act("restore:0", 60)
        verdict(row, "restored", SAME, r)


def st_not_shipped(browser, base, problems, r):
    """A boot the site does not ship (another RAM size) and this browser has
    not seen says "can be", and so does every boot without stops.json; one
    seen here is definite."""
    for name, b, body, want in (("18 MB", boot(paused=1, count=0, ram=18874368), None, CAN),
                                ("no stops.json", boot(paused=1, count=0), (404, ""), CAN),
                                ("a broken stops.json", boot(paused=1, count=0), (200, "{"), CAN)):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
        if body:
            ctx.route("**/stops.json*", lambda route, _, b=body: route.fulfill(status=b[0], body=b[1]))
        try:
            with Page(browser, base, MINI, b, problems, name, ctx) as row:
                for op in ("step", "toend"):
                    row.act(op, 120)
                verdict(row, name, want, r)
                with Page(browser, base, MINI, b, problems, name + ", untouched", ctx) as ref:
                    ref.act("toend", 120)
                row.page.bring_to_front()
                wait_for(lambda: CAN not in row.page.text_content("#count_text"), 5, 0.1)
                said = row.view()["count"]
                r[name + ", seen"] = said[:200]
                if CAN in said or not (SAME in said or ANOTHER in said):
                    row.bad(f"the untouched run was seen here: {said[:400]!r}")
        finally:
            ctx.close()


def st_checks(browser, base, problems, r):
    """gen-stops.py fails on another state, another key, a boot that is not
    shipped, and a part that is missing or there twice."""
    gen = gen_stops()
    a = {"boot": "hello 10 jit", "key": "[1]", "state": "[2]"}
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        for what, ship, got, bad in (("the same", [a], [a], 0), ("another state", [a], [{**a, "state": "[3]"}], 1),
                                     ("another key", [a], [{**a, "key": "[0]"}], 1), ("not shipped", [], [a], 1)):
            n = gen.check(ship, got)
            r[what] = n
            if n != bad:
                problems.append(f"gen-stops.py --check, {what}: {n} reported, want {bad}")
        with tempfile.TemporaryDirectory() as d:
            for what, stops in (("a missing boot", [a]), ("a boot twice", [a, a])):
                f = pathlib.Path(d) / "part.json"
                f.write_text(json.dumps({"stops": stops}))
                try:
                    gen.merge([f], ["hello"], ["10"])
                    problems.append(f"gen-stops.py --merge accepts {what}")
                except SystemExit as e:
                    r[what] = str(e)[:120]


def st_debian(browser, base, problems, r):
    """dm20 on a first visit: Debian's JIT paused on the fast-forward, Run to
    start_kernel, Continue stops where the untouched run does."""
    with Page(browser, base, DEBIAN, boot(count=0), problems, "dm20") as row:
        wait_for(lambda: steps(row.page) > 1e8, 300, 0.01)
        row.pause()
        still(row.page)
        for op in ("runto:start_kernel", "toend"):
            row.act(op, 900)
        verdict(row, "dm20", SAME, r)


def suite_stops(ctx):
    return run_cases(ctx, "stops", (st_complete, st_first_visit, st_blocked, st_old_entries, st_old_verdict, st_not_shipped, st_checks))


def suite_stops_debian(ctx):
    return run_cases(ctx, "stops_debian", (st_debian,))
