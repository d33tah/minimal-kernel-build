#!/usr/bin/env python3
"""Boot-time check: page load to "Hello, World!" and "Still alive" on several builds of the site, interleaved.

usage: site/bench_boot.py [--reps N] [--kernels K,K] [--limit PCT] [--cpu] [--json OUT] LABEL=SITEDIR [LABEL=SITEDIR ...]

A SITEDIR is a built site with its kernels (the CI artifact "site", stamped as the deploy does); the
first LABEL is the baseline the others are compared with. Runs alternate between the sites (A B, then
B A, ...), one browser at a time. Needs: pip install playwright && playwright install chromium.

Per run (a fresh context, service workers blocked, 1280x900): page.goto of
index.html?kernel=K&speed=full, then the wall time until the VGA screen's text has "Hello, World!"
(hello) and then "Still alive" (alive), polled every 20 ms. With --cpu, also the renderer main
thread's CPU until each (CDP Performance TaskDuration and ScriptDuration, threadTicks; enabling the
domain costs the page a little, so compare --cpu runs only with --cpu runs). Each run also records
the CPU that processes outside this script's own tree used meanwhile (% of one core); a run where
that is at or above --busy (default 50) is left out of the summary (another job on the host).

Summary per kernel and metric: the median over the kept runs, its change against the baseline, the
quartiles and the range. Exit status 1 when a site's median hello or alive time is more than --limit
percent (default 5) above the baseline's for any kernel: the regression check for a change that
touches the boot's path (README.md, "Boot time").
"""

import argparse
import json
import os
import pathlib
import statistics
import sys
import time

from playwright.sync_api import sync_playwright

from tests.browser.common import serve

SCREEN_HAS = "(s) => (document.getElementById('screen_text').textContent || '').includes(s)"
HZ = os.sysconf("SC_CLK_TCK")


def procs():
    """pid -> (parent pid, user+system ticks) of every process."""
    out = {}
    for p in os.listdir("/proc"):
        if not p.isdigit():
            continue
        try:
            s = pathlib.Path(f"/proc/{p}/stat").read_text()
        except OSError:
            continue
        f = s[s.rindex(")") + 2:].split()
        out[int(p)] = (int(f[1]), int(f[11]) + int(f[12]))
    return out


def own(pr):
    me, grew = {os.getpid()}, True
    while grew:
        grew = False
        for pid, (pp, _) in pr.items():
            if pp in me and pid not in me:
                me.add(pid)
                grew = True
    return me


def others_cpu(p0, p1, seconds):
    me = own(p0) | own(p1)
    ticks = sum(v[1] - p0[k][1] for k, v in p1.items() if k in p0 and k not in me)
    return round(ticks / HZ / seconds * 100, 1)


def metrics(cdp):
    m = {x["name"]: x["value"] for x in cdp.send("Performance.getMetrics")["metrics"]}
    return round(m["TaskDuration"] * 1000, 1), round(m["ScriptDuration"] * 1000, 1)


def boot(browser, base, kernel, cpu):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)[:200]))
    try:
        cdp = None
        if cpu:
            cdp = ctx.new_cdp_session(page)
            cdp.send("Performance.enable", {"timeDomain": "threadTicks"})
        r = {}
        t0 = time.monotonic()
        page.goto(f"{base}/index.html?kernel={kernel}&speed=full", timeout=120000)
        for key, text in (("hello", "Hello, World!"), ("alive", "Still alive")):
            page.wait_for_function(SCREEN_HAS, arg=text, timeout=300000, polling=20)
            r[key] = round((time.monotonic() - t0) * 1000, 1)
            if cdp:
                r[key + "_task"], r[key + "_script"] = metrics(cdp)
        r["errors"] = errors[:2]
        return r
    finally:
        ctx.close()


def quart(v):
    v = sorted(v)
    q = statistics.quantiles(v, n=4) if len(v) > 1 else [v[0]] * 3
    return statistics.median(v), q[0], q[2], v[0], v[-1]


def main():
    ap = argparse.ArgumentParser(description="boot-time check (see the docstring)")
    ap.add_argument("sites", nargs="+", help="LABEL=SITEDIR; the first is the baseline")
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--kernels", default="hello,minified-linux")
    ap.add_argument("--limit", type=float, default=5.0, help="allowed slowdown of a median, percent")
    ap.add_argument("--busy", type=float, default=50.0, help="leave out runs where other processes used this % of a core")
    ap.add_argument("--cpu", action="store_true", help="also the main thread's CPU until each line")
    ap.add_argument("--json", help="append every sample here (JSON lines)")
    args = ap.parse_args()
    sites = [a.split("=", 1) for a in args.sites]
    kernels = args.kernels.split(",")
    urls = {lab: f"http://127.0.0.1:{serve(pathlib.Path(d)).server_address[1]}" for lab, d in sites}
    rows = []
    out = open(args.json, "a") if args.json else None
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for rep in range(args.reps):
            for kernel in kernels:
                for lab, _ in (sites if rep % 2 == 0 else sites[::-1]):
                    p0, t0 = procs(), time.monotonic()
                    try:
                        r = boot(browser, urls[lab], kernel, args.cpu)
                    except Exception as e:  # noqa: BLE001 - the run is kept as failed, the others go on
                        r = {"failed": str(e)[:300]}
                    rec = {"rep": rep, "kernel": kernel, "site": lab,
                           "others_cpu_pct": others_cpu(p0, procs(), time.monotonic() - t0), **r}
                    rows.append(rec)
                    print(json.dumps(rec), flush=True)
                    if out:
                        out.write(json.dumps(rec) + "\n")
                        out.flush()
        browser.close()
    kept = [r for r in rows if "failed" not in r and r["others_cpu_pct"] < args.busy]
    for r in rows:
        if r not in kept:
            print("left out:", r["rep"], r["kernel"], r["site"], r.get("failed", ""), r["others_cpu_pct"])
    keys = ["hello", "alive"] + (["hello_task", "hello_script", "alive_task", "alive_script"] if args.cpu else [])
    base, slow = sites[0][0], []
    for kernel in kernels:
        for key in keys:
            b = None
            line = [f"{kernel:15} {key:12}"]
            for lab, _ in sites:
                v = [r[key] for r in kept if r["kernel"] == kernel and r["site"] == lab]
                if not v:
                    line.append(f"| {lab} no runs")
                    if key in ("hello", "alive"):
                        slow.append(f"{lab} {kernel} {key}: no runs")
                    continue
                med, q1, q3, lo, hi = quart(v)
                b = med if lab == base else b
                pct = (med / b - 1) * 100 if b else 0.0
                line.append(f"| {lab} n={len(v)} med {med:7.1f} ({pct:+.1f}%) IQR {q1:.1f}-{q3:.1f} range {lo:.1f}-{hi:.1f}")
                if lab != base and key in ("hello", "alive") and pct > args.limit:
                    slow.append(f"{lab} {kernel} {key}: {pct:+.1f}% against {base}")
            print(" ".join(line))
    if slow:
        print(f"FAIL: more than {args.limit}% slower: " + "; ".join(slow))
        sys.exit(1)
    print(f"PASS: every site within {args.limit}% of {base}")


if __name__ == "__main__":
    main()
