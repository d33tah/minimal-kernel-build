"""B1: the bundle's evaluation records no stack (suite misc, case eval_stack).

With DevTools attached (Playwright is), Chromium records the stack of every
Error made and every fetch started, and V8 then collects the source
positions of each function on that stack: while app.bundle.js is being
evaluated its top-level function is on it, and its positions are those of
the whole 1.6 MB bundle (V8.CollectSourcePositions ~36 ms on d-claude, on
the boot's path; React's five sentinel Errors and init()'s fetches did it).
The case loads the page with a Chromium trace of V8's compile events and
sums the V8.CollectSourcePositions inside the bundle's v8.evaluateModule.
Under site/jscov.py (the coverage runs) the case always passes: with the
Debugger domain on, V8 keeps every function's source positions as it
compiles it, so there is nothing to collect; the plain runs check it.
"""

import gzip
import json
import os
import tempfile


# The bundle's own small functions take ~0.1 ms each; one parse of the top
# level takes tens of ms.
EVAL_CSP_MAX_MS = 3.0
CATS = ["devtools.timeline", "v8", "disabled-by-default-v8.compile", "toplevel"]


def bundle_eval_csp(events):
    """(ms of V8.CollectSourcePositions inside v8.evaluateModule of
    app.bundle.js, how many, the evaluations found) on the thread that
    evaluated it."""
    evals = [e for e in events if e.get("name") == "v8.evaluateModule" and e.get("ph") == "X"
             and "app.bundle.js" in json.dumps(e.get("args", {}))]
    ms, n = 0.0, 0
    for ev in evals:
        for e in events:
            if (e.get("name") == "V8.CollectSourcePositions" and e.get("ph") == "X" and e.get("pid") == ev["pid"]
                    and e.get("tid") == ev["tid"] and ev["ts"] <= e["ts"] < ev["ts"] + ev["dur"]):
                ms += e["dur"] / 1000
                n += 1
    return ms, n, len(evals)


def eval_stack_case(browser, base):
    problems, r = [], {}
    page = browser.new_page()
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "trace.json")
        browser.start_tracing(page=page, path=path, categories=CATS)
        page.goto(base + "/index.html?kernel=hello&speed=full")
        page.wait_for_function("() => (document.getElementById('screen_text').textContent || '').includes('Hello, World!')",
                               timeout=60000)
        browser.stop_tracing()
        page.close()
        with open(path, "rb") as f:
            raw = f.read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    d = json.loads(raw)
    ms, n, evals = bundle_eval_csp(d["traceEvents"] if isinstance(d, dict) else d)
    r.update({"csp_ms": round(ms, 2), "csp_events": n, "evaluations": evals})
    if evals != 1:
        problems.append(f"{evals} v8.evaluateModule of app.bundle.js in the trace, want 1 (trace categories {CATS})")
    elif ms > EVAL_CSP_MAX_MS:
        problems.append(f"the bundle's evaluation collected source positions for {ms:.1f} ms ({n} times), want at most "
                        f"{EVAL_CSP_MAX_MS} ms: something there makes an Error or starts a fetch (app.js init, build.mjs "
                        "REACT_SENTINELS)")
    return problems, r
