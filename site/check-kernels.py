#!/usr/bin/env python3
"""Fail when listed kernels share files in a way the page's rules are not checked against.

The page keeps three identities of a kernel apart (plan A3s; recdiff.js): the
listed entry of kernels.json (its bytes with its own command line, initrd and
RAM), the bzImage's bytes, and a file's name. Rules over bytes broke where two
entries share a bzImage (A3o: "same SHA-256 = same kernel" booted
debian-6.1-686 for debian-6.1-686-initrd). This lists the entries of
kernels.json that share bzImage bytes, an initrd or a command line, and fails:
  - on two entries that are the same machine (same bytes, initrd, command
    line and RAM): the page could not tell them apart;
  - on a group of entries sharing bzImage bytes or an initrd that SHARED does
    not name, or whose browser test cases (tests/browser/*.py functions) are
    not there: such a group needs its cases written first;
  - on a group in SHARED that kernels.json no longer has (drop it).
Entries that share only a command line are listed, not checked: no rule of the
page decides by a command line alone.

Usage: site/check-kernels.py [--kernels FILE]   (default: kernels.json next to this script)
       site/check-kernels.py --self-test
"""
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The kernels.json default command line (machtab.js) and RAM (header.js, 2 MiB).
DEFAULT_CMDLINE = "nokaslr cryptomgr.notests"
DEFAULT_RAM = 2 * 1024 * 1024

# Each group of entries sharing a file ("bzImage" bytes or "initrd"), and the
# suites' cases that walk the page's rules over it.
SHARED = {
    ("bzImage", ("debian-6.1-686", "debian-6.1-686-initrd")): (
        "bmentry.py:pa_shared", "bmcarry.py:qa_deb686", "bmfollow.py:fo_own"),
    # (One initrd.img's bytes, two paths: a bzImage from disk with it is the entry of that bzImage.)
    ("initrd", ("debian-6.1-686-clang", "debian-6.1-686-initrd")): (
        "bmident.py:ta_clangnote", "bmident.py:ta_debinitrd"),
}


def groups(kernels):
    """{(kind, (names...)): value} for each value two or more entries share."""
    by = {"bzImage": {}, "initrd": {}, "cmdline": {}}
    for k in kernels:
        by["bzImage"].setdefault(k.get("sha256") or "path:" + k["path"], []).append(k["name"])
        if k.get("initrd"):
            # (By its bytes: A3u, the verifier found debian-6.1-686-clang's and debian-6.1-686-initrd's initrd.img
            # the same bytes under two paths, which a check by path did not list.)
            by["initrd"].setdefault(k.get("initrd_sha256") or "path:" + k["initrd"], []).append(k["name"])
        by["cmdline"].setdefault(k.get("cmdline", DEFAULT_CMDLINE), []).append(k["name"])
    return {(kind, tuple(sorted(names))): v for kind, m in by.items() for v, names in m.items() if len(names) > 1}


def machine(k):
    ird = (k.get("initrd_sha256") or "path:" + k["initrd"]) if k.get("initrd") else None
    return (k.get("sha256") or "path:" + k["path"], ird, k.get("cmdline", DEFAULT_CMDLINE), k.get("ram", DEFAULT_RAM))


def case_there(tests, ref):
    f, fn = ref.split(":")
    p = tests / f
    return p.exists() and re.search(rf"^def {re.escape(fn)}\(", p.read_text(), re.M) is not None


def check(kernels, shared, tests):
    out, seen = [], {}
    for k in kernels:
        m = machine(k)
        if m in seen:
            out.append(f"{seen[m]} and {k['name']} are the same machine (bytes, initrd, command line, RAM): the page cannot tell them apart")
        seen.setdefault(m, k["name"])
    found = groups(kernels)
    for (kind, names), v in sorted(found.items()):
        if kind == "cmdline":
            continue
        cases = shared.get((kind, names))
        if cases is None:
            out.append(f"{', '.join(names)} share their {kind}: add the group to SHARED in check-kernels.py with the browser "
                       "test cases that walk Switch, Restore, Replay and links between them")
            continue
        for ref in cases:
            if not case_there(tests, ref):
                out.append(f"SHARED {kind} {names}: test case {ref} is not in {tests}")
    for key in shared:
        if key not in found:
            out.append(f"SHARED {key}: kernels.json has no such group any more: drop it")
    return out


def self_test():
    a = {"name": "a", "path": "kernels/a/bzImage", "sha256": "1" * 64}
    b = {"name": "b", "path": "kernels/a/bzImage", "sha256": "1" * 64, "initrd": "kernels/b/initrd.img", "cmdline": "x"}
    c = {"name": "c", "path": "kernels/c/bzImage", "sha256": "2" * 64}
    with tempfile.TemporaryDirectory() as d:
        tests = Path(d)
        (tests / "t.py").write_text("def case_ab(browser):\n    pass\n")
        cases = [
            ([a, b, c], {("bzImage", ("a", "b")): ("t.py:case_ab",)}, None),
            ([a, b, c], {}, "share their bzImage"),
            ([a, b, c], {("bzImage", ("a", "b")): ("t.py:nosuch",)}, "is not in"),
            ([a, c], {("bzImage", ("a", "b")): ("t.py:case_ab",)}, "drop it"),
            ([a, {**a, "name": "a2"}], {("bzImage", ("a", "a2")): ("t.py:case_ab",)}, "same machine"),
            # A3u: one initrd's bytes under two paths (live: debian-6.1-686-clang and debian-6.1-686-initrd).
            ([{**b, "initrd_sha256": "3" * 64}, {**c, "initrd": "kernels/c/initrd.img", "initrd_sha256": "3" * 64}],
             {}, "share their initrd"),
            ([{**b, "initrd_sha256": "3" * 64}, {**c, "initrd": "kernels/c/initrd.img", "initrd_sha256": "3" * 64}],
             {("initrd", ("b", "c")): ("t.py:case_ab",)}, None),
            ([{**b, "initrd_sha256": "3" * 64}, {**b, "name": "b2", "initrd": "kernels/b2/initrd.img", "initrd_sha256": "3" * 64}],
             {("bzImage", ("b", "b2")): ("t.py:case_ab",), ("initrd", ("b", "b2")): ("t.py:case_ab",)}, "same machine"),
        ]
        bad = 0
        for kernels, shared, want in cases:
            got = check(kernels, shared, tests)
            if (want is None and got) or (want is not None and not any(want in x for x in got)):
                print(f"self-test: {[k['name'] for k in kernels]} {shared}: {got} (want {want or 'no problem'})", file=sys.stderr)
                bad += 1
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kernels", default=str(HERE / "kernels.json"))
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        bad = self_test()
        print("self-test: " + (f"{bad} failed" if bad else "ok"))
        return 1 if bad else 0
    kernels = json.loads(Path(args.kernels).read_text())["kernels"]
    for (kind, names), v in sorted(groups(kernels).items()):
        print(f"shared {kind}: {', '.join(names)} ({v[:24]})")
    out = check(kernels, SHARED, HERE / "tests" / "browser")
    for x in out:
        print(x, file=sys.stderr)
    print(f"{len(kernels)} kernels: " + (f"{len(out)} problems" if out else "ok"))
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main())
