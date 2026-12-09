#!/usr/bin/env python3
"""Fail when a kernel the browser suites hold counts of has other bytes than
the ones pinned in tests/browser/kernel-pins.json (plan A3t).

CI builds debian-6.1-686-clang from source and caches the result by its
inputs; a change of an input (a site module its Node tools import) built it
again on another runner with other bytes (8ae0f6105124 instead of
83c203402b49), the Debian suites failed on their counts, and the deploy, which
does not wait for the browser tests, served those bytes for about 7 hours.
This check runs where the kernel is built (before the cache keeps it) and in
the site job (before anything is deployed).

Usage: site/check-kernel-pins.py --file NAME PATH   (PATH's bytes are kernel NAME's)
       site/check-kernel-pins.py --kernels FILE      (every pinned kernel in a kernels.json)
       site/check-kernel-pins.py --self-test
"""
import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

PINS = Path(__file__).resolve().parent / "tests" / "browser" / "kernel-pins.json"


def pins(path=PINS):
    return json.loads(Path(path).read_text())["kernels"]


def why(name, got, pin):
    return (f"{name}: its bzImage has the SHA-256 {got}, and the suites hold counts of {pin['sha256']} "
            f"({'; '.join(pin['suites'])}). A build with other bytes is not deployed: put the inputs of its build back, "
            f"or change {PINS.name} and those counts together.")


def check_file(name, path, ps):
    pin = ps.get(name)
    if not pin:
        return [f"{name}: not in {PINS.name}"]
    got = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return [] if got == pin["sha256"] else [why(name, got, pin)]


def check_kernels(kernels, ps):
    by = {k["name"]: k for k in kernels}
    out = []
    for name, pin in ps.items():
        k = by.get(name)
        if not k:
            out.append(f"{name}: pinned in {PINS.name}, and kernels.json does not list it")
        elif k.get("sha256") != pin["sha256"]:
            out.append(why(name, k.get("sha256"), pin))
    return out


def self_test():
    ps = {"k": {"sha256": hashlib.sha256(b"pinned").hexdigest(), "suites": ["s"]}}
    bad = 0
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "bzImage"
        cases = [(b"pinned", "k", None), (b"rebuilt", "k", "the suites hold counts of"), (b"pinned", "other", "not in")]
        for data, name, want in cases:
            f.write_bytes(data)
            got = check_file(name, f, ps)
            if (want is None and got) or (want is not None and not any(want in x for x in got)):
                print(f"self-test: file {data!r} as {name}: {got} (want {want or 'no problem'})", file=sys.stderr)
                bad += 1
    for kernels, want in (([{"name": "k", "sha256": ps["k"]["sha256"]}], None),
                          ([{"name": "k", "sha256": "8ae0f6105124"}], "the suites hold counts of"),
                          ([{"name": "j", "sha256": "1"}], "does not list it")):
        got = check_kernels(kernels, ps)
        if (want is None and got) or (want is not None and not any(want in x for x in got)):
            print(f"self-test: kernels {kernels}: {got} (want {want or 'no problem'})", file=sys.stderr)
            bad += 1
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", nargs=2, metavar=("NAME", "PATH"))
    ap.add_argument("--kernels")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        bad = self_test()
        print("self-test: " + (f"{bad} failed" if bad else "ok"))
        return 1 if bad else 0
    if args.file:
        out = check_file(args.file[0], args.file[1], pins())
    elif args.kernels:
        out = check_kernels(json.loads(Path(args.kernels).read_text())["kernels"], pins())
    else:
        ap.error("give --file NAME PATH, --kernels FILE or --self-test")
    for x in out:
        print(x, file=sys.stderr)
    print("kernel pins: " + (f"{len(out)} problems" if out else "ok"))
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main())
