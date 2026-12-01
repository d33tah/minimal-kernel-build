#!/usr/bin/env python3
"""Make and check stops.json: where the site's own boots stop, untouched
(stops.js reads it, way.js compares with it).

Each boot is run in the built page itself, in Chromium with empty storage,
from its start to its stop. The page then keeps the stop in localStorage
([key, state]), and that entry is what goes into the file. The key has the
SHA-256 of the kernel and of its initrd and every setting that decides the
run. Nothing is written by hand: CI makes the parts (--out, one job per
group of kernels), puts them together (--merge, which fails when a boot is
missing), and boots every one again on another runner (--check, which fails
when the page gets to another state or asks for another key).

The boots: every kernel of kernels.json, every virtual clock of the page,
and three ways: "step" (the count on: stepped from the kernel entry),
"jit" (the count off) and "jit0" (the count off, started paused at the
reset vector, so without the fast-forward). RAM, command line, date and
seed are the page's own for that kernel.

Usage:
  site/gen-stops.py --kernels hello,hello-os --ways jit,step --out part.json
  site/gen-stops.py --merge part*.json --out site/stops.json
  site/gen-stops.py --kernels ... --ways ... --check site/stops.json
--base URL: a served page (default: this directory is served).
"""
import argparse
import json
import sys
import time
from pathlib import Path

SITE = Path(__file__).resolve().parent
WAYS = {"step": "&count=1", "jit": "&count=0", "jit0": "&count=0&paused=1"}
STOP_SECONDS = 5400
STOPPED = "(!!MKB.stepper.prompt || !!MKB.stepper.end) && MKB.runState === 'paused' && !MKB.ffActive && !MKB.REV.busy"


def boots(kernels, ways, clocks):
    return [(k, c, w) for k in kernels for c in clocks for w in ways]


def run_boot(browser, base, kernel, clock, way):
    """The untouched boot's stop, as the page keeps it: {boot, key, state}."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    # The page must not know a stop of this boot beforehand.
    ctx.route("**/stops.json*", lambda route: route.fulfill(status=404, body=""))
    try:
        page = ctx.new_page()
        page.goto(f"{base}/index.html?kernel={kernel}&speed=full&mips={clock}{WAYS[way]}")
        page.wait_for_function("(n) => window.MKB && MKB.stepper && MKB.image && MKB.image.name === n && MKB.runState !== 'off'",
                               arg=kernel, timeout=300000)
        if "paused=1" in WAYS[way]:
            page.click("#dbg_continue")
        page.wait_for_function(STOPPED, timeout=STOP_SECONDS * 1000, polling=500)
        kept = []
        for _ in range(60):  # the stop is kept once the files' hashes are there
            kept = page.evaluate("JSON.parse(localStorage.getItem(MKB.STOPS_KEY) || '[]')")
            if kept:
                break
            time.sleep(0.5)
        if len(kept) != 1:
            raise SystemExit(f"{kernel} at {clock}/us, {way}: {len(kept)} stops kept, want 1")
        version = page.evaluate("MKB.VERSION") or ""
        key, state = kept[0]
        if not key.startswith(version + " "):
            raise SystemExit(f"{kernel} at {clock}/us, {way}: the key is not of this page ({version}): {key}")
        return {"boot": f"{kernel} {clock} {way}", "key": key[len(version) + 1:], "state": state}
    finally:
        ctx.close()


def run_all(args, entries, clocks):
    from playwright.sync_api import sync_playwright

    from tests.browser.common import serve
    httpd = None if args.base else serve()
    base = args.base.rstrip("/") if args.base else f"http://127.0.0.1:{httpd.server_address[1]}"
    kernels = args.kernels.split(",") if args.kernels else entries
    ways = args.ways.split(",") if args.ways else list(WAYS)
    unknown = [x for x in kernels if x not in entries] + [x for x in ways if x not in WAYS]
    if unknown:
        raise SystemExit("unknown kernels or ways: " + ", ".join(unknown))
    out = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for kernel, clock, way in boots(kernels, ways, clocks):
            t0 = time.monotonic()
            s = run_boot(browser, base, kernel, clock, way)
            print(f"{s['boot']}: stops at {json.loads(s['state'])[0]:,}, {time.monotonic() - t0:.0f} s", flush=True)
            out.append(s)
        browser.close()
    if httpd:
        httpd.shutdown()
    return out


def page_clocks():
    """The page's virtual clocks (machtab.js CLOCKS)."""
    import re
    text = (SITE / "machtab.js").read_text()
    found = re.search(r"const CLOCKS = (\[.*\]);", text)
    return [v for v, _ in json.loads(found[1]) if v != "real"]


def merge(parts, entries, clocks):
    """All boots, each once, under different keys."""
    stops = [s for f in parts for s in json.loads(Path(f).read_text())["stops"]]
    have = [s["boot"] for s in stops]
    want = [f"{k} {c} {w}" for k, c, w in boots(entries, WAYS, clocks)]
    missing, extra = [b for b in want if b not in have], [b for b in have if b not in want or have.count(b) > 1]
    if missing or extra:
        raise SystemExit(f"missing boots: {missing}; not wanted or twice: {sorted(set(extra))}")
    if len({s["key"] for s in stops}) != len(stops):
        raise SystemExit("two boots have the same key")
    return sorted(stops, key=lambda s: want.index(s["boot"]))


def check(shipped, got):
    """Each boot run again has the shipped key and gets to the shipped state."""
    by_boot = {s["boot"]: s for s in shipped}
    bad = 0
    for s in got:
        w = by_boot.get(s["boot"])
        what = "not shipped" if not w else "another key" if w["key"] != s["key"] else "another state" if w["state"] != s["state"] else ""
        if what:
            bad += 1
            print(f"{s['boot']}: {what}\n  shipped {w}\n  reached {s}", file=sys.stderr)
    print(f"{len(got)} boots run again, {bad} not as shipped")
    return bad


def write(path, stops):
    text = json.dumps({"stops": stops}, separators=(",", ":")).replace('},{"boot"', '},\n{"boot"') + "\n"
    Path(path).write_text(text)
    print(f"{path}: {len(stops)} stops, {len(text):,} bytes")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--kernels", help="comma-separated (default: all of kernels.json)")
    ap.add_argument("--ways", help="comma-separated, of: " + ", ".join(WAYS))
    ap.add_argument("--base", help="a served page instead of this directory")
    ap.add_argument("--out", help="the file to write")
    ap.add_argument("--merge", nargs="+", help="parts to put together into --out")
    ap.add_argument("--check", help="a stops.json: run its boots again and compare")
    args = ap.parse_args()
    if bool(args.out) == bool(args.check):
        ap.error("give --out or --check")
    entries = [k["name"] for k in json.loads((SITE / "kernels.json").read_text())["kernels"]]
    clocks = page_clocks()
    if args.merge:
        write(args.out, merge(args.merge, entries, clocks))
        return 0
    got = run_all(args, entries, clocks)
    if args.check:
        return 1 if check(json.loads(Path(args.check).read_text())["stops"], got) else 0
    write(args.out, got)
    return 0


if __name__ == "__main__":
    sys.exit(main())
