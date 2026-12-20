"""Browser test suite bmrnd (test_browser.py --suites): random seeded
sequences of what a person does with kernels and bookmarks (plan A3s):
Kernel menu picks, RAM, an initrd from disk (two files of one name with
other bytes, and a kernel's own initrd), a bzImage from disk (a listed
kernel's bytes under its name or another, other bytes), a rebuild in the
page, the speed, clock and count controls, bookmarks with and without a
snapshot, Restore, Replay, Switch (the list's and the Snapshots tab's), the
advice of a row followed, a link opened in a fresh browser, Export and Import
into a fresh browser, a reload and a step back.

After each step (bmrndcheck.py has the invariants, from page state):
  (a) every bookmark row's reasons and its buttons' titles name exactly what
      differs between its record and the machine they name;
  (b) what a button or a row's advice says works, followed, lands: Restore
      restores the count and RAM, Replay matches at the bookmark, a Switch
      gets the bookmark's machine;
  (c) a reload gives the same machine (kernel bytes, RAM, initrd, command
      line, clock, speed, count, fast-forward), or says what it could not
      keep; a Kernel menu pick boots that kernel with its own command line,
      initrd and RAM and the tab's controls; the Kernel menu shows the kernel
      that runs;
  (d) the status line an action writes is in view (each seed has one of the
      sizes 390x844, 844x390, 1280x900).

--fuzz-seeds and --fuzz-from: other seeds (without the fixed cases).
MKB_BMRND_OPS="SEED:op op ...": only that seed with those ops (the form of
the fixed regression cases, FIXED)."""

import hashlib
import os
import random
import re
import time
import urllib.request
from urllib.parse import parse_qs, urlsplit

import jscov
from playwright.sync_api import Error as PlaywrightError
from tests.browser.bmapply import RUNNING, click_row, status, step_n
from tests.browser.bmfollow import advice, booted, file_of, follow, landed, pause, steps_of
from tests.browser.bmrndcheck import check_dead_said, check_disk_note, check_rows, check_snaps, check_text, boot_of, dead, in_view, kernel_differs, \
    listed, machine, restore_parts, short, shipped_entry
from tests.browser.bmrnddead import line_check, link_dead, op_go, op_linktab
from tests.browser.common import PHONE, bm_close_menu, bm_open_list, bm_state, report, show_tab, snap_click, wait_for
from tests.browser.bmrndfixed import FIXED
from tests.browser.rndops import initrd_file

# A3z, 15010 (a random seed as it runs, at 844x390; its ops as a fixed case draw other choices and pass): hello
# rebuilt, a record of debian-6.1-686 at 32 MB with a snapshot, then its refused Go as the last op. The note stays in
# the open menu over the tab bar, and the check after it clicked the Machine tab under the menu for 30 s (test fixed:
# the check closes the menu first, as a person does after reading the note; a refused Switch keeps its note so too).
# Where the site has no build kits (CI) its rebuild is another op.
# A3za, 19016: a replay, then a bookmark's Switch to debian-6.1-686-initrd, then a reload: the replay's ?cmdline= had
# stayed in the URL and the reload booted with it (page fixed; by hand: bmdeadlink.py dl_urlline).
SEEDS = (1, 2, 3, 15010, 19016)
SMALL = ("hello", "hello-os", "minified-linux")
DEB_I = "debian-6.1-686-initrd"
VIEWS = (("390x844", PHONE), ("844x390", dict(viewport={"width": 844, "height": 390}, device_scale_factor=2, is_mobile=True, has_touch=True)),
         ("1280x900", dict(viewport={"width": 1280, "height": 900})))
RAMS = (2097152, 4194304, 18874368, 33554432)
# (op, weight)
OPS = (("pick", 6), ("ram", 2), ("initrd", 3), ("disk", 3), ("step", 3), ("mark", 7), ("restore", 4), ("replay", 4), ("switch", 4),
       ("snapsw", 2), ("snaprestore", 2), ("follow", 5), ("link", 2), ("export", 1), ("reload", 4), ("back", 1), ("speed", 1), ("clock", 1), ("count", 1),
       ("rebuild", 1))
# The tab's controls' first values (the seed's URL).
TAB_JS = "() => ({ clock: document.getElementById('clock_mips').value, speed: MKB.prefSpeed, count: document.getElementById('count').checked })"
DISK_FILES = (("hello", "kernels/hello/bzImage", "hello", 0), ("mini", "kernels/minified-linux/bzImage", "mini.bin", 0),
              ("other", "kernels/hello-os/bzImage", "mine.bin", 16),
              # A3t: one bzImage of two listed kernels (debian-6.1-686 and -initrd): which one it is depends on its initrd.
              ("deb", "kernels/debian-6.1-686/bzImage", "deb.bin", 0),
              # A3u: the bytes of a listed kernel that has its own initrd and no entry without one (op_disk draws it
              # in place of "deb" from a second generator, so the seeds' other choices stay as they were).
              ("clang", "kernels/debian-6.1-686-clang/bzImage", "c.bin", 0))
CLANG = "debian-6.1-686-clang"


class Seed:
    """One seed's browser page and what the test knows: the records of its
    bookmarks (the machine each was made on, from page state), the tab's
    controls as the person set them, the files it loaded."""

    def __init__(self, ctx, seed, ks, own_sha, fixed=None):
        self.ctx, self.seed, self.ks, self.own_sha = ctx, seed, ks, own_sha
        self.rng = random.Random(seed)
        # (A second generator for choices added later, so that the first one's stream, which the fixed cases
        # replay, stays as it was.)
        self.alt, self.fixed = random.Random(seed + 1000003), fixed is not None
        self.view, self.ctx_kw = VIEWS[seed % len(VIEWS)]
        self.phone = self.ctx_kw.get("is_mobile", False)
        self.base = ctx.base
        self.recs, self.problems, self.r, self.log = [], [], {}, []
        self.files, self.edits, self.tab = {}, 0, None
        self.kits = kits_there(self.base)

    def new_page(self):
        c = self.ctx.browser.new_context(**self.ctx_kw, service_workers="block", accept_downloads=True)
        return c, c.new_page()

    def file(self, key):
        if key not in self.files:
            k, path, name, extra = next(x for x in DISK_FILES if x[0] == key)
            f = file_of(self.base, path, name)
            self.files[key] = {**f, "buffer": f["buffer"] + bytes(extra)}
        return self.files[key]

    def ifile(self, what):
        """An initrd from disk: same.img of A or B, or (own) debian-6.1-686-initrd's own initrd.img."""
        if what != "own":
            return initrd_file(what)
        if "own-initrd" not in self.files:
            self.files["own-initrd"] = file_of(self.base, self.ks[DEB_I]["initrd"], "initrd.img")
        return self.files["own-initrd"]

    def cur(self):
        pause(self.page)
        return machine(self.page)

    def check(self, tag):
        """The invariants after a step: the Kernel menu, every row."""
        # A3z, seed 15010: a refused Go, Switch or Restore keeps its note in the open menu, which at 844x390 lies over
        # the tab bar; as a person who has read it, close it first (the click on the Machine tab hit the menu's rows).
        bm_close_menu(self.page)
        cur = self.cur()
        if cur["menu"] != cur["name"]:
            self.problems.append(f"{tag}: the Kernel menu shows {cur['menu']!r}, and {cur['name']!r} runs")
        check_rows(self.page, self.recs, cur, self.ks, self.own_sha, self.problems, tag, self.phone)
        bm_close_menu(self.page)
        check_snaps(self.page, self.recs, cur, self.problems, tag)
        check_disk_note(self.page, cur, self.ks, self.own_sha, self.problems, tag)
        return cur


def kits_there(base):
    """Whether this site has the build kits a rebuild in the page needs (CI's browser tests serve a site without them)."""
    try:
        with urllib.request.urlopen(f"{base}/kits/hello.json", timeout=30) as f:
            return f.status == 200
    except OSError:
        return False


def own_initrds(base, ks):
    """The SHA-256 of each listed kernel's own initrd (the small ones are all a seed may pick)."""
    out = {}
    for k in ks.values():
        if k.get("initrd") and k["name"] in (DEB_I, CLANG):
            with urllib.request.urlopen(f"{base}/{k['initrd']}", timeout=300) as f:
                out[k["name"]] = hashlib.sha256(f.read()).hexdigest()
    return out


def rec_of(s, b, cur, at):
    snap = b["t"].get("snap") if b["kind"] == "pos" else None
    # (Made on a bzImage from disk: the listed entry of its bytes and initrd, bmrndcheck.py kernel_differs.)
    k = shipped_entry(s.ks, cur, s.own_sha) if cur["disk"] else None
    return {**cur, "id": b["id"], "label": b["name"], "snap": snap, "at": at, "run": bool(b["t"].get("run")), "b": b, "entry": k["name"] if k else None,
            "ifile": s.last_ifile if cur["i"] and not cur["ientry"] else None, "kfile": s.last_kfile if cur["disk"] else None,
            "edit": s.last_edit if cur["rebuilt"] else None}


# ---- the ops ---------------------------------------------------------------------------


def op_pick(s, tag):
    cur = s.cur()
    pool = list(SMALL) + ([DEB_I] if s.rng.random() < 0.15 else [])
    k = s.rng.choice([x for x in pool if x in s.ks and x != cur["name"]])
    show_tab(s.page, "machine")
    booted(s.page, lambda: s.page.select_option("#kernel", k))
    s.page.wait_for_function(RUNNING, arg=k, timeout=300000)
    now = s.cur()
    disk_ird = cur["i"] if cur["i"] and not cur["ientry"] else None
    own = s.own_sha.get(k)
    want = {"name": k, "k": s.ks[k].get("sha256"), "i": disk_ird or own, "cmdline": s.ks[k].get("cmdline", "nokaslr cryptomgr.notests")}
    got = {x: now[x] for x in want}
    if got != want:
        s.problems.append(f"{tag}: {k} picked in the Kernel menu booted {short(got)} (want {short(want)})")
    ram_ok = now["ram"] > 64 << 20 if disk_ird else now["ram"] == s.ks[k].get("ram", 2097152)
    if not ram_ok:
        s.problems.append(f"{tag}: {k} picked booted with {now['ram']:,} bytes of RAM (want {s.ks[k].get('ram', 2097152):,}, or more than 64 MiB with an initrd from disk)")
    sets = {x: now[x] for x in ("clock", "speed", "count")}
    if sets != s.tab or now["ff"] != s.ff:
        s.problems.append(f"{tag}: {k} picked booted with {sets}, fast-forward {now['ff']} (want the tab's {s.tab}, {s.ff})")
    return k


def op_ram(s, tag):
    cur = s.cur()
    # (An initrd sits at 64 MiB: none of these sizes boots with one.)
    if cur["i"]:
        return None
    v = s.rng.choice([x for x in RAMS if x != cur["ram"]])
    show_tab(s.page, "machine")
    s.page.select_option("#memory", str(v))
    # (A3t, seeds 4049 and 4076: a compressed kernel whose decompressor writes past the end of RAM is not booted;
    # at 18 MB debian-6.1-686 made v86 kill the tab.)
    h = s.page.evaluate("(({ version, payload, payload_length, pref_address, init_size }) => ({ version, payload, payload_length, "
                        "pref_address, init_size }))(MKB.image.hdr)")
    need = 0x100000 + h["payload"]
    if h["version"] >= 0x20a and h["pref_address"] >= 0x100000:
        need = max(need, h["pref_address"] + h["init_size"])
    if 0x100000 + h["payload"] > v or (h["version"] >= 0x208 and h["payload_length"] and need > v):
        s.page.evaluate("window.WAS = MKB.stepper")
        s.page.click("#boot")
        wait_for(lambda: (s.page.text_content("#status") or "").startswith("Not booted: "), 30)
        said = s.page.text_content("#status") or ""
        if s.page.evaluate("!!MKB.stepper") or "Pick more RAM" not in said or f"{v // 1024:,} KiB" not in said:
            s.problems.append(f"{tag}: {v:,} picked for {cur['name']} (needs {need:,}) and Boot pressed: {said!r} (want no boot, saying why)")
        # (As a user would: more RAM, the smallest size that fits.)
        v = min(x for x in (*RAMS, 67108864, 134217728) if x >= need)
        s.page.select_option("#memory", str(v))
        booted(s.page, lambda: s.page.click("#boot"))
        if s.cur()["ram"] != v:
            s.problems.append(f"{tag}: {v:,} picked after the refusal and Boot pressed: the machine has {s.cur()['ram']:,}")
        return f"refused, then {v}"
    booted(s.page, lambda: s.page.click("#boot"))
    if s.cur()["ram"] != v:
        s.problems.append(f"{tag}: {v:,} picked and Boot pressed: the machine has {s.cur()['ram']:,}")
    return v


def op_initrd(s, tag):
    cur = s.cur()
    what = s.rng.choice(["A", "B", "A", "B"] + (["clear"] if cur["i"] else []) + (["own"] if DEB_I in s.ks else []))
    show_tab(s.page, "machine")
    if what == "clear":
        booted(s.page, lambda: s.page.click("#initrd_clear"))
    else:
        booted(s.page, lambda: s.page.set_input_files("#initrd_file", s.ifile(what)))
        s.last_ifile = what
    now = s.cur()
    want = None if what == "clear" else hashlib.sha256(s.ifile(what)["buffer"]).hexdigest()
    if now["i"] != want:
        s.problems.append(f"{tag}: initrd {what}: the machine has {now['iname']!r} {str(now['i'])[:12]}")
    return what


def op_disk(s, tag):
    key = s.rng.choice([x[0] for x in DISK_FILES if x[0] != "clang"])
    # (Not in the fixed cases: they replay what a seed did before c.bin was there.)
    if key == "deb" and CLANG in s.ks and not s.fixed and s.alt.random() < 0.5:
        key = "clang"
    f = s.file(key)
    show_tab(s.page, "machine")
    booted(s.page, lambda: s.page.set_input_files("#file", f))
    s.last_kfile = key
    now = s.cur()
    if not now["disk"] or now["k"] != hashlib.sha256(f["buffer"]).hexdigest():
        s.problems.append(f"{tag}: {f['name']} from disk: the machine is {short(now)}")
    return f["name"]


def op_step(s, tag):
    n = s.rng.randint(300, 3000)
    step_n(s.page, n)
    return n


def op_mark(s, tag):
    snap = s.rng.random() < 0.6
    if s.cur()["k"] is None:
        return None
    # (A new position: the dialog offers no second snapshot of one that has one.)
    step_n(s.page, s.rng.randint(300, 3000))
    at = s.page.evaluate("MKB.stepper.steps")
    cur = s.cur()
    label = f"m{len(s.recs) + 1}"
    b = mark_here(s.page, label, snap)
    if snap:
        wait_for(lambda: s.page.evaluate("(id) => (MKB.snapshots.find((x) => x.id === id) || {}).where === 'stored'", b["t"].get("snap")), 60)
    bm_close_menu(s.page)
    s.recs.append(rec_of(s, b, cur, at))
    return f"{label} at {at:,}" + (" with snapshot" if snap else "")


def op_oldrec(s, tag):
    """A3v: a record an older page (109c2558a) made at a RAM size this page refuses for its kernel: debian-6.1-686
    (listed, or its bzImage from disk as deb.bin) at 32 MB, the header check's refusal passed by for one boot (as
    bmramno.py), paused at the reset vector, stepped, marked with or without a snapshot. Then the kernel before."""
    deb = "debian-6.1-686"
    before = s.cur()
    # (An initrd from disk sits at 64 MiB and stays with a kernel picked: no 32 MB boot with one.)
    if deb not in s.ks or not s.ks[deb].get("min_ram") or before["i"]:
        return None
    disk, snap = s.alt.random() < 0.5, s.alt.random() < 0.5
    show_tab(s.page, "machine")
    if disk:
        booted(s.page, lambda: s.page.set_input_files("#file", s.file("deb")))
        s.last_kfile = "deb"
    else:
        booted(s.page, lambda: s.page.select_option("#kernel", deb))
    s.page.select_option("#memory", "33554432")
    s.page.evaluate("MKB.image.hdr.payload_length = 0")
    s.page.evaluate("MKB.startPaused = true")
    booted(s.page, lambda: s.page.click("#boot"))
    pause(s.page)
    step_n(s.page, s.rng.randint(300, 3000))
    at = s.page.evaluate("MKB.stepper.steps")
    cur = s.cur()
    label = f"m{len(s.recs) + 1}"
    b = mark_here(s.page, label, snap)
    if snap:
        wait_for(lambda: s.page.evaluate("(id) => (MKB.snapshots.find((x) => x.id === id) || {}).where === 'stored'", b["t"].get("snap")), 60)
    bm_close_menu(s.page)
    s.recs.append({**rec_of(s, b, cur, at), "ramno": True})
    back = before["name"] if before["name"] in SMALL else "hello"
    show_tab(s.page, "machine")
    booted(s.page, lambda: s.page.select_option("#kernel", back))
    s.page.wait_for_function(RUNNING, arg=back, timeout=300000)
    return f"{label} at {at:,} of {'deb.bin' if disk else deb} at 32 MB" + (" with snapshot" if snap else "") + f", then {back}"


def mark_here(page, name, snap):
    """☆ This position, named; with a snapshot where asked and the dialog offers one (a position that has a
    snapshot, such as a halted machine's end marked again, keeps that one)."""
    bm_open_list(page, False)
    n0 = len(bm_state(page)["list"])
    page.click("#bm_here")
    page.wait_for_selector("#bm_dialog:not([hidden])")
    page.fill("#bm_name", name)
    if snap and page.is_visible("#bm_snap"):
        page.check("#bm_snap")
    else:
        snap = False
    page.click("#bm_save")
    wait_for(lambda: len(bm_state(page)["list"]) == n0 + 1 and (not snap or bm_state(page)["list"][-1]["t"].get("snap")), 60)
    return bm_state(page)["list"][-1]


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


def restore_here(s, rec, tag):
    click_row(s.page, rec["b"], "bmrestore")
    ok = wait_for(lambda: status(s.page).startswith("Restored") and s.page.evaluate("MKB.stepper.steps") == rec["at"], 60)
    in_view(s.page, "bm_status", s.problems, tag + " Restore's note")
    if not ok:
        s.problems.append(f"{tag}: Restore of {rec['label']!r}: {status(s.page)!r}, count {s.page.evaluate('MKB.stepper.steps'):,} (want {rec['at']:,})")
    elif s.cur()["ram"] != rec["ram"]:
        s.problems.append(f"{tag}: Restore of {rec['label']!r} left {s.cur()['ram']:,} bytes of RAM (want {rec['ram']:,})")
    return ok


def op_restore(s, tag):
    rec = pick_rec(s, lambda x: x["snap"])
    row = rec and row_of(s, rec)
    if not row or row["restore"] is None:
        return None
    if row["restore"]:
        restore_here(s, rec, tag)
        return rec["label"] + " restored"
    # Off: pressed, it says why again where it was pressed.
    cur = s.cur()
    click_row(s.page, rec["b"], "bmrestore")
    wait_for(lambda: status(s.page).startswith(("Restore", "Restoring")), 10)
    check_text(status(s.page), rec, cur, boot_of(s.ks, s.own_sha, rec, cur), s.problems, tag + " Restore's note")
    check_dead_said(status(s.page), rec, s.problems, tag + " Restore's note")
    in_view(s.page, "bm_status", s.problems, tag + " Restore's note")
    return rec["label"] + " (Restore off): " + status(s.page)[:80]


def op_replay(s, tag):
    rec = pick_rec(s, lambda x: x["run"])
    row = rec and row_of(s, rec)
    if not row or not row["replay"]:
        return None
    cur = s.cur()
    bm_open_list(s.page, False)
    s.page.click(f'#bm_list .bmrow[data-id="{rec["id"]}"] .bmreplay')
    s.page.wait_for_timeout(300)
    if status(s.page).startswith("Cannot replay"):
        check_text(status(s.page), rec, cur, boot_of(s.ks, s.own_sha, rec, cur), s.problems, tag + " Replay's reason")
        check_dead_said(status(s.page), rec, s.problems, tag + " Replay's reason")
        in_view(s.page, "bm_status", s.problems, tag + " Replay's reason")
        return rec["label"] + ": " + status(s.page)[:80]
    show_tab(s.page, "snapshots")
    wait_for(lambda: re.search(r"Replay matched|Replay differs|Cannot replay|Replay failed", s.page.inner_text("#run_status")), 600, 0.2)
    said = s.page.inner_text("#run_status")[:300]
    if not said.startswith("Replay matched"):
        s.problems.append(f"{tag}: Replay of {rec['label']!r} on {short(cur)}: {said!r}")
    elif s.page.evaluate("MKB.stepper.steps") != rec["at"]:
        s.problems.append(f"{tag}: Replay of {rec['label']!r} matched at {s.page.evaluate('MKB.stepper.steps'):,}, the bookmark is at {rec['at']:,}")
    same_machine(s, rec, tag + " after the Replay", ram=False)
    return rec["label"] + " replayed"


def op_switch(s, tag):
    rec = pick_rec(s, lambda x: True)
    row = rec and row_of(s, rec)
    if not row or not row["sw"]:
        return None
    cur = s.cur()
    s.page.evaluate("window.WAS = MKB.stepper")
    click_row(s.page, rec["b"], "bmswitch")
    wait_for(lambda: s.page.evaluate("!MKB.BM.pending && MKB.stepper && MKB.stepper !== window.WAS && MKB.emuReady") or
             re.search(r"not opened|not one of the listed|cannot|failed", status(s.page)), 300, 0.2)
    said = status(s.page)
    in_view(s.page, "bm_status", s.problems, tag + " Switch's note")
    if re.search(r"not opened|not one of the listed|cannot|failed", said):
        check_text(said, rec, cur, boot_of(s.ks, s.own_sha, rec, cur), s.problems, tag + " Switch's note")
        # (A3v: where no step gets to it, it says why and offers none.)
        check_dead_said(said, rec, s.problems, tag + " Switch's note")
        if not steps_of(advice(said)) and not dead(rec):
            s.problems.append(f"{tag}: the Switch of {rec['label']!r} did not open it and says nothing to do: {said!r}")
        return rec["label"] + ": " + said[:80]
    if dead(rec):
        s.problems.append(f"{tag}: the Switch of {rec['label']!r} (no step gets to it here) opened it: {said!r}")
    wait_for(lambda: status(s.page).startswith("At “"), 30)
    same_machine(s, rec, tag + " after the Switch")
    if rec["snap"] and s.cur()["k"] == rec["k"]:
        if row_of(s, rec)["restore"]:
            restore_here(s, rec, tag + " after the Switch")
    return rec["label"] + " switched"


def op_snapsw(s, tag):
    rec = pick_rec(s, lambda x: x["snap"])
    if not rec:
        return None
    show_tab(s.page, "snapshots")
    sel = f"#snapshots tr[data-id='{rec['snap']}'] button.snapswitch"
    if not s.page.locator(sel).count():
        return None
    cur = s.cur()
    show_tab(s.page, "snapshots")
    # A3t: its text and title name the kernel it loads: of a bzImage from disk, the listed kernel of its bytes.
    k = shipped_entry(s.ks, rec, s.own_sha)
    sw = s.page.evaluate("(s) => { const b = document.querySelector(s); return [b.textContent, b.title]; }", sel)
    if k and not sw[1].startswith("It cannot") and not (sw[0].startswith(f"Switch to {k['name']}") and sw[1].startswith(f"Load {k['name']} ")):
        s.problems.append(f"{tag}: the Snapshots tab's Switch of {rec['label']!r} ({short(rec)}) says {sw!r} (want it to load {k['name']})")
    s.page.evaluate("window.WAS = MKB.stepper")
    snap_click(s.page, sel, s.phone)
    wait_for(lambda: re.search(r"Switched to|can be restored|Booting .* at|\.$", s.page.inner_text("#snap_status") or ""), 120, 0.2)
    wait_for(lambda: not re.search(r"^(Switching|Booting)", s.page.inner_text("#snap_status")), 120, 0.2)
    s.page.wait_for_timeout(800)
    said = s.page.inner_text("#snap_status")
    in_view(s.page, "snap_status", s.problems, tag + " the Snapshots tab's Switch")
    check_text(said, rec, cur, boot_of(s.ks, s.own_sha, rec, cur), s.problems, tag + " the Snapshots tab's Switch")
    check_dead_said(said, rec, s.problems, tag + " the Snapshots tab's Switch")
    if said.startswith("Switched to"):
        # A3t: the machine it booted is the snapshot's: its kernel's bytes, its initrd, its RAM.
        now = s.cur()
        if [now["k"], now["i"], now["ram"]] != [rec["k"], rec["i"], rec["ram"]]:
            s.problems.append(f"{tag}: the Snapshots tab's Switch of {rec['label']!r} said {said[:80]!r} and booted {short(now)} "
                              f"(the snapshot's machine is {short(rec)})")
    return rec["label"] + ": " + said[:80]


def op_snaprestore(s, tag):
    """A3t: the Snapshots tab's Restore of a row: its status in view, naming the kernel as the row's cell does."""
    rec = pick_rec(s, lambda x: x["snap"])
    if not rec:
        return None
    show_tab(s.page, "snapshots")
    sel = f"#snapshots tr[data-id='{rec['snap']}']"
    if not s.page.locator(sel + " button.restore:not([disabled])").count():
        return None
    cell = s.page.evaluate("(s) => document.querySelector(s + ' td[data-label=\"kernel, RAM\"]').textContent", sel)
    cur = s.cur()
    show_tab(s.page, "snapshots")
    snap_click(s.page, sel + " button.restore", s.phone)
    wait_for(lambda: re.search(r"^Restored|failed|cannot", s.page.inner_text("#snap_status") or ""), 60, 0.2)
    s.page.wait_for_timeout(800)
    said = s.page.inner_text("#snap_status")
    in_view(s.page, "snap_status", s.problems, tag + " the Snapshots tab's Restore")
    name = cell.rsplit(", ", 1)[0]
    # (Its button is on for a snapshot of this kernel; one of other RAM or initrd says why it does not restore.)
    want = restore_parts(rec, cur)
    if said.startswith("Restored") and f"({name})" not in said:
        s.problems.append(f"{tag}: the Snapshots tab's Restore of {rec['label']!r} says {said!r} (want the kernel as its row names it: {name!r})")
    if said.startswith("Restored") != (not want):
        s.problems.append(f"{tag}: the Snapshots tab's Restore of {rec['label']!r} says {said!r}, and {sorted(want) or 'nothing'} keeps it "
                          f"from restoring here (record {short(rec)}, machine {short(cur)})")
    elif want:
        check_text(said, rec, cur, boot_of(s.ks, s.own_sha, rec, cur), s.problems, tag + " the Snapshots tab's Restore")
    return rec["label"] + ": " + said[:80]


def op_follow(s, tag):
    rec = pick_rec(s, lambda x: True)
    row = rec and row_of(s, rec)
    if not row or not steps_of(advice(row["why"])):
        return None
    text = advice(row["why"])
    files = {s.ifile(rec["ifile"])["name"]: s.ifile(rec["ifile"])} if rec["ifile"] else {}
    disk = s.file(rec["kfile"]) if rec["kfile"] else None
    rebuild = (lambda: do_rebuild(s, rec["edit"], tag)) if rec["edit"] is not None and s.kits else None
    if any(k == "rebuild" for k, _ in steps_of(text)) and not rebuild:
        return None
    done = follow(s.page, text, rec["b"], s.problems, tag, files, disk=disk, rebuild=rebuild)
    # A3v: each step offered is followed; where the row then offers the next (a bzImage from disk loaded: then
    # whether a size boots it is known), that one too, a few times.
    for _ in range(2):
        row = row_of(s, rec)
        nxt = advice(row["why"]) if row and not s.problems and not any(k == "replay" for k in done) else ""
        if not steps_of(nxt) or any(k == "rebuild" for k, _ in steps_of(nxt)):
            break
        done += follow(s.page, nxt, rec["b"], s.problems, tag + " (next)", files, disk=disk)
    if any(k in ("replay",) for k in done):
        return rec["label"] + " followed " + str(done)
    if landed(s.page, rec["b"], s.problems, tag, s.r):
        same_machine(s, rec, tag + " after following " + str(done))
        if rec["snap"] and row_of(s, rec)["restore"]:
            restore_here(s, rec, tag + " after following")
    return rec["label"] + " followed " + str(done)


def op_link(s, tag, cond=lambda x: True):
    rec = pick_rec(s, cond)
    if not rec:
        return None
    bm_open_list(s.page, False)
    href = s.page.evaluate("(id) => document.querySelector('#bm_list .bmrow[data-id=\"' + id + '\"] a.bmlink').href", rec["id"])
    bm_close_menu(s.page)
    c, p = s.new_page()
    try:
        p.goto(href)
        # (A3w: a position no step gets to in a fresh browser, its run made at a size this page refuses: nothing boots.)
        if rec.get("ramno") and rec["run"]:
            return link_dead(s, p, rec, tag)
        wait_for(lambda: p.evaluate("!!(window.MKB && MKB.stepper && MKB.emuReady && MKB.BM && !MKB.BM.pending)"), 300, 0.3)
        p.wait_for_timeout(1000)
        said = p.text_content("#bm_status") or ""
        cur = machine(p)
        if "not opened" in said or "could not" in said:
            check_text(said, rec, cur, boot_of(s.ks, s.own_sha, rec, cur), s.problems, tag + " the link's note")
            check_dead_said(said, rec, s.problems, tag + " the link's note")
            in_view(p, "bm_status", s.problems, tag + " the link's note")
        elif "was made with another build of" in said:
            # (E8: a bookmark of another build of this kernel is placed by function and line.)
            if not kernel_differs(rec, cur):
                s.problems.append(f"{tag}: the link of {rec['label']!r} says another build ({said!r}) on {short(cur)} (made on {short(rec)})")
        elif said.startswith("At “"):
            if kernel_differs(rec, cur) or rec["i"] != cur["i"]:
                s.problems.append(f"{tag}: the link of {rec['label']!r} says {said!r} on {short(cur)} (made on {short(rec)})")
        else:
            s.problems.append(f"{tag}: the link of {rec['label']!r} in a fresh browser: {said!r} on {short(cur)}")
        # (A3v: its row there, where no step gets to it: the link's row said "Its Replay gets there again".)
        # (The link's bookmark is a new one there, of a new id.)
        if dead(rec):
            lid = next((x["id"] for x in bm_state(p)["list"] if x["name"] == rec["label"]), rec["id"])
            check_rows(p, [{**rec, "id": lid}], cur, s.ks, s.own_sha, s.problems, tag + " the link's page", s.phone)
        return rec["label"] + ": " + said[:80]
    finally:
        c.close()


def op_export(s, tag):
    if not s.recs:
        return None
    bm_open_list(s.page, False)
    with s.page.expect_download() as dl:
        s.page.click("#bm_export")
    path = dl.value.path()
    bm_close_menu(s.page)
    c, p = s.new_page()
    try:
        k = s.rng.choice([x for x in SMALL if x in s.ks])
        p.goto(f"{s.base}/index.html?kernel={k}&paused=1&mips={s.tab['clock']}")
        p.wait_for_function(RUNNING, arg=k, timeout=300000)
        bm_open_list(p, False)
        p.set_input_files("#bm_import_file", path)
        wait_for(lambda: status(p).startswith("Imported"), 20)
        cur = machine(p)
        check_rows(p, s.recs, cur, s.ks, s.own_sha, s.problems, tag + " imported on " + k, s.phone)
        return f"imported on {k}"
    finally:
        c.close()


def op_reload(s, tag):
    before = s.cur()
    url = s.page.url
    # The controls a reload boots with: the tab's (as the person set them; a Restore's count box and a replay's
    # recorded clock changes belong to that run), or right after a replay the replay's (its URL's: replayset.js).
    before.update(s.tab)
    if s.page.evaluate("(() => { try { return !!sessionStorage.getItem('mkb-replay-settings'); } catch (e) { return false; } })()"):
        q = parse_qs(urlsplit(url).query)
        before.update({**({"clock": q["mips"][0]} if "mips" in q else {}), **({"speed": q["speed"][0]} if "speed" in q else {}),
                       **({"count": q["count"][0] == "1"} if "count" in q else {})})
    s.page.reload()
    wait_for(lambda: s.page.evaluate("!!(window.MKB && MKB.stepper && MKB.emuReady && MKB.runState !== 'off')"), 300, 0.3)
    now = s.cur()
    notes = s.page.text_content("#pwa_notes") or ""
    if before["disk"]:
        if "is not one of the listed kernels" not in notes:
            s.problems.append(f"{tag}: a reload of {before['name']!r} (from disk) booted {now['name']!r} and says nothing: {notes[:200]!r}")
        return "reload: from disk not kept"
    keep = ["clock", "speed", "count", "ff", "ram", "cmdline"] + ([] if before["rebuilt"] else ["k"])
    if before["i"] and not before["ientry"]:
        # (It boots the kernel's own initrd where it has one, else none; the note says which.)
        own = s.own_sha.get(now["name"])
        said = "“" + now["iname"] + "”" if now["iname"] else "no initrd"
        if before["iname"] not in notes or now["i"] != own or "this boot has " + said not in notes:
            s.problems.append(f"{tag}: a reload after the initrd {before['iname']!r} from disk: {short(now)}, notes {notes[:300]!r}")
    else:
        keep.append("i")
    bad = {k: [before[k], now[k]] for k in keep if before[k] != now[k]}
    if bad:
        s.problems.append(f"{tag}: a reload of {url.split('?')[-1]!r} changed {bad}")
    return "reload"


def op_back(s, tag):
    pause(s.page)
    if not s.page.is_visible("#dbg_back") or not s.page.is_enabled("#dbg_back"):
        return None
    n = s.page.evaluate("MKB.stepper.steps")
    s.page.click("#dbg_back")
    wait_for(lambda: s.page.evaluate("MKB.stepper.steps") == n - 1 and s.page.evaluate("!MKB.REV.busy"), 60)
    if s.page.evaluate("MKB.stepper.steps") != n - 1:
        s.problems.append(f"{tag}: Step back from {n:,}: {s.page.evaluate('MKB.stepper.steps'):,}")
    return f"back from {n:,}"


def op_control(s, tag, which):
    show_tab(s.page, "machine")
    if which == "speed":
        v = s.rng.choice([x for x in ("1000", "100000", "full") if x != s.page.input_value("#dbg_speed")])
        s.page.select_option("#dbg_speed", v)
    elif which == "clock":
        v = s.rng.choice([x for x in ("10", "100", "1000") if x != s.page.input_value("#clock_mips")])
        s.page.select_option("#clock_mips", v)
    else:
        v = not s.page.is_checked("#count")
        s.page.click("#count")
    pause(s.page)
    # (Only the control picked: the others may still be a replay's, which the next boot puts back.)
    key = {"speed": "speed", "clock": "clock", "count": "count"}[which]
    s.tab[key] = s.page.evaluate(TAB_JS)[key]
    return f"{which} {v}"


def do_rebuild(s, edit, tag):
    from tests.browser.rebuildmap import RBM_AFTER, edit_text, rebuild, shipped_text
    text = shipped_text(s.base).replace(RBM_AFTER, RBM_AFTER + f"int bmrnd_extra(void);\n\nint bmrnd_extra(void)\n{{\n\treturn {edit};\n}}\n\n")
    show_tab(s.page, "source")
    # The page numbers its builds of hello (buildmap.js BLD.n); the image running may be the shipped one.
    n = (s.page.evaluate("(() => { const b = MKB.BLD && MKB.BLD.n && MKB.BLD.n.get('hello'); return typeof b === 'number' ? b : "
                         "Array.isArray(b) ? b.length : 0; })()") or 0) + 1
    if not edit_text(s.page, text, s.problems, tag):
        return False
    said = []
    if rebuild(s.page, n, said, tag, s.r):
        s.last_edit = edit
        return True
    # (Its build number is not the one counted here: the image running tells whether the rebuild booted.)
    if wait_for(lambda: s.page.evaluate("!!(MKB.image && MKB.image.build) && MKB.GEN.state === 'done' && MKB.GEN.image === MKB.image"), 120):
        s.last_edit = edit
        return True
    s.problems.extend(said)
    return False


def op_rebuild(s, tag):
    if not s.kits or s.cur()["name"] != "hello":
        return None
    s.edits += 1
    from tests.browser.common import srcedit_ready
    show_tab(s.page, "source")
    srcedit_ready(s.page, "hello")
    return "rebuilt" if do_rebuild(s, 100 + s.edits, tag) else "rebuild failed"


OP_FNS = {"pick": op_pick, "ram": op_ram, "initrd": op_initrd, "disk": op_disk, "step": op_step, "mark": op_mark, "restore": op_restore,
          "replay": op_replay, "switch": op_switch, "snapsw": op_snapsw, "snaprestore": op_snaprestore,
          "follow": op_follow, "link": op_link, "export": op_export, "oldrec": op_oldrec, "go": op_go, "linktab": op_linktab,
          "linkdead": lambda s, t: op_link(s, t, dead),
          "reload": op_reload, "back": op_back, "rebuild": op_rebuild,
          "speed": lambda s, t: op_control(s, t, "speed"), "clock": lambda s, t: op_control(s, t, "clock"),
          "count": lambda s, t: op_control(s, t, "count")}


def shot(s, name):
    """The page where a seed found a problem (the suite's --shots folder)."""
    try:
        s.page.screenshot(path=str(s.ctx.shots / (name + ".png")))
    except PlaywrightError:
        pass


def run_seed(ctx, seed, ks, own_sha, fixed=None):
    s = Seed(ctx, seed, ks, own_sha, fixed)
    s.last_ifile = s.last_kfile = s.last_edit = None
    t0 = time.monotonic()
    names, weights = zip(*OPS)
    ops = (fixed or "").split() or list(s.rng.choices(names, weights, k=s.rng.randint(9, 14)))
    # A3v: a record of an older page at a size this page refuses, in some seeds (drawn from the second generator,
    # so the fixed cases' ops stay as they were).
    if fixed is None and s.alt.random() < 0.4:
        at = s.alt.randrange(len(ops) // 2 + 1)
        ops.insert(at, "oldrec")
        # A3w: then a Go and a link of such a record (from a third generator: the second one's choices stay as they were).
        third = random.Random(seed + 2000003)
        ops.insert(third.randrange(at + 1, len(ops) + 1), "go")
        ops.insert(third.randrange(at + 1, len(ops) + 1), "linkdead")
    # A3y: links opened in the seed's own tab, after such a record where there is one (a fourth generator).
    fourth = random.Random(seed + 3000017)
    if fixed is None and fourth.random() < 0.6:
        first = ops.index("oldrec") + 1 if "oldrec" in ops else len(ops) // 3
        for _ in range(2):
            ops.insert(fourth.randrange(first, len(ops) + 1), "linktab")
    k = s.rng.choice([x for x in SMALL if x in ks])
    clock, speed = s.rng.choice(["10", "100"]), s.rng.choice(["1000", "100000", "full"])
    url = f"{s.base}/index.html?kernel={k}&paused=1&mips={clock}&speed={speed}" + ("&count=0" if s.rng.random() < 0.3 else "")
    s.r["start"] = url.split("?")[-1]
    s.r["view"] = s.view
    c, s.page = s.new_page()
    try:
        s.page.goto(url)
        s.page.wait_for_function(RUNNING, arg=k, timeout=300000)
        s.tab = s.page.evaluate(TAB_JS)
        s.ff = s.page.evaluate("MKB.booted.ff")
        for i, op in enumerate(ops):
            tag = f"seed {seed} op {i + 1} {op}"
            # (An op with nothing to do here, such as a Restore before any bookmark: another one, a few times.)
            for _ in range(1 if fixed else 4):
                try:
                    got = OP_FNS[op](s, tag)
                except (PlaywrightError, TimeoutError) as e:
                    m = str(e)
                    s.problems.append(f"{tag}: {type(e).__name__}: {m[:300]}{' ... ' + m[-700:] if len(m) > 1000 else m[300:]}")
                    got = "error"
                if s.problems:
                    shot(s, f"bmrnd-{seed}-{i + 1}-{op}")
                if got is not None or s.problems:
                    break
                op = s.rng.choices(names, weights)[0]
                tag = f"seed {seed} op {i + 1} {op}"
            s.log.append(f"{op}: {got}" if got is not None else f"{op}: (nothing to do)")
            if s.problems:
                break
            line_check(s, op, tag)
            s.check(tag)
            # MKB_BMRND_TRACE=1: the controls, the URL and the test's model of the tab after each step.
            if os.environ.get("MKB_BMRND_TRACE"):
                s.r[f"op {i + 1} {op}"] = [s.page.evaluate(TAB_JS), s.page.evaluate("location.search"), dict(s.tab)]
            if s.problems:
                shot(s, f"bmrnd-{seed}-{i + 1}-check")
                break
    except Exception as e:  # noqa: BLE001 (a seed that fails leaves the others)
        s.problems.append(f"seed {seed}: {type(e).__name__}: {str(e)[:500]}")
    finally:
        c.close()
    s.r["ops"] = " | ".join(s.log)
    return report("bmrnd", s.problems, s.r, seed=seed, seconds=round(time.monotonic() - t0), **({"fixed": fixed} if fixed else {}))


def suite_bmrnd(ctx):
    ks = listed(ctx.base)
    own_sha = own_initrds(ctx.base, ks)
    seeds = range(ctx.args.fuzz_from, ctx.args.fuzz_from + ctx.args.fuzz_seeds) if ctx.args.fuzz_seeds else SEEDS
    # MKB_BMRND_OPS: one seed's ops given ("SEED:op op ..."), instead of the seeds and the fixed cases.
    given = os.environ.get("MKB_BMRND_OPS", "")
    runs = [(int(given.split(":")[0]), given.split(":", 1)[1])] if given else \
        [(seed, None) for seed in seeds] + ([] if ctx.args.fuzz_seeds else list(FIXED))
    failed, bad, t0 = False, [], time.monotonic()
    # (Each seed boots many machines; under coverage the e2e suites cover the same code.)
    jscov.hold()
    try:
        for seed, fixed in runs:
            if run_seed(ctx, seed, ks, own_sha, fixed):
                failed = True
                bad.append(seed if not fixed else f"{seed}:{fixed}")
    finally:
        jscov.release()
    print(f"bmrnd: failed seeds {bad}, {time.monotonic() - t0:.0f} s", flush=True)
    return failed
