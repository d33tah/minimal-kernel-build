"""The invariants of suite bmrnd (bmrnd.py, plan A3s): what a machine and a
record are, taken from page state (the bytes running, hashed in the page;
its RAM, initrd and command line), never from the texts' code; which parts
differ between them; and the checks of every text that names what differs.

A text (a bookmark row's reasons, a Switch's, Restore's or Replay's title, a
status line) is read as clauses, one per part it says differs, each with the
machine it compares with ("this machine", "the switch's boot", "the replay's
boot", recdiff.js RD_WHY). Each clause must be true of that machine, and a
Restore reason must name every part that keeps the snapshot from restoring
here."""

import json
import re
import urllib.request

from tests.browser.common import BM_NOTE_JS, bm_open_list

DEFAULT_CMDLINE = "nokaslr cryptomgr.notests"  # machtab.js
WHERE = r"(this machine|the switch's boot|the replay's boot)"
# One clause per part (recdiff.js RD_WHY): (part, regular expression).
CLAUSES = (
    ("kernel", re.compile(r"is for (?P<rec>.+?), and " + WHERE + r" has (?P<has>.+?)(?=; |\. |\.$|, then |$)")),
    ("build", re.compile(r"was made on (?P<rec>.+?), and " + WHERE + r" has (?P<has>.+?)(?=; |\. |\.$|, then |$)")),
    ("initrd", re.compile(r"made without an initrd, and " + WHERE + r" has “(?P<has>[^”]+)”")),
    ("initrd", re.compile(r"made with the initrd “(?P<rec>[^”]+)”, and " + WHERE + r" has (?:none|“(?P<has>[^”]+)”)")),
    ("initrd", re.compile(r"initrd “(?P<rec>[^”]+)” had other bytes than the “(?P<has>[^”]+)” " + WHERE + r" has")),
    ("ram", re.compile(r"taken with (?P<rec>[\d,]+) KiB of RAM, and " + WHERE + r" has (?P<has>[\d,]+) KiB")),
    # (A3v: a size this page refuses for its kernel, said whether or not the machine's size differs.)
    ("ramno", re.compile(r"taken with (?P<rec>[\d,]+) KiB of RAM(?:, and " + WHERE + r" has [\d,]+ KiB)?; this page does not boot")),
    ("browser", re.compile(r"snapshot “[^”]*” (?:was deleted from this browser|was taken in another browser|is not in this browser)")),
)
# The part a clause counts as (a build is the kernel's; a refused size, the RAM's).
PART_OF = {"build": "kernel", "ramno": "ram"}
# The page's machine: the files the machine was powered on with, hashed; its RAM, command line, settings and Kernel menu.
MACHINE_JS = """async () => { const h = async (b) => !b ? null : Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', b)),
    (x) => x.toString(16).padStart(2, '0')).join('');
  const f = MKB.booted || { image: MKB.image, initrd: MKB.initrd }, im = f.image, ir = f.initrd;
  if (!im) return null;
  return { name: im.name, from: im.from || null, disk: !!im.disk, rebuilt: !!im.build, k: await h(im.bytes),
    i: ir ? await h(ir.bytes) : null, iname: ir ? ir.name : null, ientry: ir ? ir.entry || null : null, ram: MKB.emuRam,
    cmdline: MKB.booted ? MKB.booted.cmdline : null, ff: MKB.booted ? MKB.booted.ff : null, menu: document.getElementById('kernel').value,
    clock: document.getElementById('clock_mips').value, speed: MKB.prefSpeed, count: document.getElementById('count').checked,
    snaps: MKB.snapshots.map((s) => s.id) }; }"""
# Every bookmark row: its group, buttons, reasons and titles.
# A3w: each row of the open bookmarks list scrolled into view (its list, box and menu scroll): whole in the window and
# in every box that clips it, its name and buttons under no other element. The boxes' scroll is put back. At 844x390
# and 568x320 the list was squeezed to ~54 px, and no row was whole.
BM_ROWS_JS = """() => { const m = document.getElementById('runbadge_menu'); if (!m || m.hidden) return null;
  const clips = (e) => { const out = []; for (let p = e.parentElement; p && p !== document.body; p = p.parentElement)
      if (/(auto|scroll|hidden)/.test(getComputedStyle(p).overflowY)) out.push(p); return out; };
  const keep = [...document.querySelectorAll('#runbadge_menu, #bm_box, #bm_list')].map((x) => [x, x.scrollTop]);
  const rows = [...document.querySelectorAll('#bm_list .bmrow')].filter((l) => l.getClientRects().length), bad = [];
  let whole = 0;
  for (const l of rows) {
    l.scrollIntoView({ block: 'nearest' });
    const r = l.getBoundingClientRect();
    const cut = clips(l).filter((p) => { const q = p.getBoundingClientRect(); return r.top < q.top - 1 || r.bottom > q.bottom + 1; })
      .map((p) => p.id || p.className);
    if (r.top < -1 || r.bottom > innerHeight + 1) cut.push('window');
    const under = [...l.querySelectorAll('.bmgo, .bmacts button, .bmacts a')].filter((b) => { const q = b.getBoundingClientRect();
      const at = document.elementFromPoint(q.left + q.width / 2, q.top + q.height / 2); return !at || !(at === b || b.contains(at)); })
      .map((b) => b.className);
    if (!cut.length && !under.length) whole++;
    else bad.push({ id: l.dataset.id, height: Math.round(r.height), cut, under });
  }
  for (const [x, t] of keep) x.scrollTop = t;
  return { rows: rows.length, whole, bad: bad.slice(0, 4), menu: Math.round(m.getBoundingClientRect().height), height: innerHeight }; }"""
ROWS_JS = """() => [...document.querySelectorAll('#bm_list .bmrow')].map((l) => {
  const b = (c) => { const x = l.querySelector('.' + c); return x ? { on: !x.disabled, title: x.title } : null; };
  const w = l.querySelector('.bmwhy');
  return { id: l.dataset.id, group: l.dataset.group, restore: b('bmrestore'), replay: b('bmreplay'), sw: b('bmswitch'), go: b('bmgo'),
    link: b('bmlink'), why: w ? w.textContent : '', what: (l.querySelector('.bmwhat') || {}).textContent || '' }; })"""
# Where a status line is: in the window (and below the sticky header); the list's note: common.py BM_NOTE_JS.
IN_VIEW_JS = """(id) => { const e = document.getElementById(id); if (!e || !e.getClientRects().length) return null;
  const r = e.getBoundingClientRect(), head = document.querySelector('.top').getBoundingClientRect().bottom;
  return { ok: r.height > 0 && r.top >= head - 1 && r.top >= -1 && r.bottom <= innerHeight + 1, top: Math.round(r.top), bottom: Math.round(r.bottom),
    head: Math.round(head), height: innerHeight, text: e.textContent.slice(0, 120) }; }"""


def listed(base):
    """kernels.json's entries by name, with their own initrd's SHA-256 (fetched) where they have one."""
    with urllib.request.urlopen(f"{base}/kernels.json", timeout=60) as f:
        ks = {k["name"]: k for k in json.load(f)["kernels"]}
    return ks


def machine(page):
    return page.evaluate(MACHINE_JS)


def entry_of(m):
    """The listed entry a machine (or a record made on it) runs, or None (a bzImage from disk, a kernel rebuilt here)."""
    return None if m["disk"] or m["rebuilt"] else (m["from"] or m["name"])


def shipped_entry(ks, m, own_sha):
    """The listed kernel of m's bytes (a record of a bzImage from disk counts as it): of two of one bzImage, the one
    whose own initrd m had, else one without; or None."""
    if m["rebuilt"]:
        return None
    if entry_of(m):
        return ks.get(entry_of(m))
    same = [k for k in ks.values() if k.get("sha256") == m["k"]]
    return next((k for k in same if own_sha.get(k["name"]) == m["i"]), None) or next((k for k in same if not k.get("initrd")), None) or \
        (same[0] if same else None)


def kernel_differs(rec, m):
    """Another kernel or build: other bytes, or two listed entries that differ (one bzImage, two entries). A record
    made on a bzImage from disk is the listed entry of its bytes and initrd (rec["entry"], bmrnd.py rec_of: A3t,
    filekey.js rdEntryOf); a machine running one from disk is no listed entry (A3p), and is compared by its bytes.
    (A3u, seed 5019: deb.bin made without an initrd is debian-6.1-686, which debian-6.1-686-initrd is not.)"""
    re_, me = rec.get("entry") or entry_of(rec), entry_of(m)
    return rec["k"] != m["k"] or (re_ is not None and me is not None and re_ != me)


def initrd_differs(rec, m):
    return rec["i"] != m["i"]


def boot_of(ks, own_sha, rec, cur):
    """The machine a Switch (or a Replay) boots for rec on machine cur, as filekey.js rdSwitchBoot says it should:
    the listed kernel of rec, or cur's image again where rec is of it; the initrd rec was made with where that
    is none or the kernel's own, else one picked from disk stays. A run of a kernel rebuilt here: the image running
    (replay.js replayWhy; A3u, seed 5006: the model had none, and took the replay's boot of another build for not
    there). None: no listed kernel to load."""
    k = shipped_entry(ks, rec, own_sha)
    reuse = not kernel_differs(rec, cur)
    if not reuse and not k and not rec["rebuilt"]:
        return None
    own = own_sha.get(k["name"]) if k else None
    base = dict(cur) if reuse or not k else {"name": k["name"], "from": None, "disk": False, "rebuilt": False, "k": k.get("sha256"),
                                     "ram": rec.get("ram"), "cmdline": k.get("cmdline", DEFAULT_CMDLINE)}
    disk_ird = cur["i"] if cur["i"] and not cur["ientry"] else None
    if not k:
        # (No listed kernel of rec: its image is booted again with the initrd it has, replay.js replayRun "keep".)
        ird = (cur["i"], cur["iname"])
    elif rec["i"] is None:
        ird = (None, None)
    elif own and rec["i"] == own:
        ird = (own, k["initrd"].split("/")[-1])
    elif disk_ird:
        ird = (disk_ird, cur["iname"])
    elif reuse:
        ird = (cur["i"], cur["iname"])
    else:
        ird = (own, k["initrd"].split("/")[-1]) if own else (None, None)
    base.update({"i": ird[0], "iname": ird[1], "ientry": None})
    return base


def clauses(text):
    """[(part, where, match)] of each reason clause in text."""
    out = []
    for part, rx in CLAUSES:
        for m in rx.finditer(text or ""):
            where = next((g for g in m.groups() if g in ("this machine", "the switch's boot", "the replay's boot")), "this machine")
            out.append((part, where, m))
    return out


def snap_here(rec, cur):
    return bool(rec.get("snap")) and rec["snap"] in cur["snaps"]


def part_true(part, rec, m, cur):
    if m is None:
        return False
    if part in ("kernel", "build"):
        return kernel_differs(rec, m)
    if part == "initrd":
        return initrd_differs(rec, m)
    if part == "ram":
        return rec.get("ram") is not None and m.get("ram") is not None and rec["ram"] != m["ram"]
    if part == "browser":
        return bool(rec.get("snap")) and not snap_here(rec, cur)
    if part == "ramno":
        return bool(rec.get("ramno"))
    return True


def check_text(text, rec, cur, boot, problems, tag):
    """Every clause of text is true of the machine it names; the set of parts it names."""
    named = set()
    for part, where, m in clauses(text):
        against = cur if where == "this machine" else boot
        named.add(PART_OF.get(part, part))
        if not part_true(part, rec, against, cur):
            problems.append(f"{tag}: says {part} differs from {where} ({m.group(0)!r}), which is not so: record {short(rec)}, "
                            f"{where} {short(against)}; text {text!r}")
        elif part in ("kernel", "build") and where == "this machine" and (cur["from"] or cur["name"].split(" (")[0]) not in m.group("has"):
            problems.append(f"{tag}: names this machine's kernel {m.group('has')!r}, and it runs {cur['name']!r}: {text!r}")
        elif part == "initrd" and where == "this machine" and m.groupdict().get("has") and m.group("has") != cur["iname"]:
            problems.append(f"{tag}: names this machine's initrd {m.group('has')!r}, and it has {cur['iname']!r}: {text!r}")
        elif part == "ram" and where == "this machine" and int(m.group("has").replace(",", "")) * 1024 != cur["ram"]:
            problems.append(f"{tag}: names this machine's RAM {m.group('has')} KiB, and it has {cur['ram']:,} bytes: {text!r}")
    return named


def short(m):
    if not m:
        return m
    return {k: (v[:12] if isinstance(v, str) and k in ("k", "i") else v) for k, v in m.items() if k not in ("snaps", "menu")}


def restore_parts(rec, cur):
    """What keeps rec's snapshot from restoring on cur (recdiff.js parts, build counted as kernel). Its RAM size
    counts only where the snapshot is in this browser (one that is not cannot be restored at any size here; its
    Replay boots with the run's RAM)."""
    out = set()
    if kernel_differs(rec, cur):
        out.add("kernel")
    if initrd_differs(rec, cur):
        out.add("initrd")
    if not snap_here(rec, cur):
        out.add("browser")
    elif rec.get("ram") != cur["ram"] or rec.get("ramno"):
        out.add("ram")
    return out


REASON_SPLIT = re.compile(r" (?=(?:Replay is off|Restore is off|Restore cannot work here|Not for this machine|Replay cannot run here): )")


def check_rows(page, recs, cur, ks, own_sha, problems, tag, phone=False):
    """Invariant (a) on every row of the bookmarks list; (A3w) each row can be scrolled into view whole."""
    bm_open_list(page, phone)
    rows_fit(page, problems, tag)
    rows = {r["id"]: r for r in page.evaluate(ROWS_JS)}
    for rec in recs:
        row = rows.get(rec["id"])
        if not row:
            problems.append(f"{tag}: the bookmark {rec['label']!r} has no row")
            continue
        t = f"{tag} row {rec['label']!r}"
        files = kernel_differs(rec, cur) or initrd_differs(rec, cur)
        if (row["group"] == "this") == files or (initrd_differs(rec, cur) and row["group"] != "other"):
            problems.append(f"{t}: listed under {row['group']!r}, and its files {'differ' if files else 'are this machine'}s "
                            f"(record {short(rec)}, machine {short(cur)})")
        boot = boot_of(ks, own_sha, rec, cur)
        check_names(row, rec, cur, ks, own_sha, problems, t)
        reasons = REASON_SPLIT.split(row["why"]) if row["why"] else []
        for x in reasons + [b["title"] for b in (row["sw"], row["restore"], row["replay"]) if b]:
            check_text(x, rec, cur, boot, problems, t)
        if rec.get("snap"):
            snap = next((x for x in reasons if x.startswith(("Restore is off", "Restore cannot work here"))), "")
            if row["restore"] and row["restore"]["title"].startswith(("Restore is off", "Restore cannot work here")):
                snap = row["restore"]["title"]
            want = restore_parts(rec, cur)
            # (Another listed kernel whose Switch boots it at the snapshot's RAM: the row says no more.)
            silent = row["sw"] is not None and row["sw"]["on"] and want <= {"kernel", "ram"} and "kernel" in want and boot is not None
            named = {PART_OF.get(p, p) for p, _, _ in clauses(snap)}
            if snap and named != want:
                problems.append(f"{t}: its Restore reason names {sorted(named)}, and what keeps it from restoring here is {sorted(want)}: {snap!r}")
            if not snap and want and not silent:
                problems.append(f"{t}: no Restore reason, and {sorted(want)} keep its snapshot from restoring here (row {row})")
            if not want and (not row["restore"] or not row["restore"]["on"]):
                problems.append(f"{t}: nothing keeps its snapshot from restoring here, and its Restore is {row['restore']}")
        if rec.get("ramno"):
            check_dead(row, rec, problems, t)
        not_here = next((x for x in reasons if x.startswith("Not for this machine")), "")
        if not_here:
            want = ({"kernel"} if kernel_differs(rec, cur) else set()) | ({"initrd"} if initrd_differs(rec, cur) else set())
            named = {PART_OF.get(p, p) for p, _, _ in clauses(not_here)}
            if named != want:
                problems.append(f"{t}: “Not for this machine” names {sorted(named)}, and {sorted(want)} differ: {not_here!r}")
    return rows


# A3v: what the advice of a row or a status offers, by kind (bmfollow.py STEPS), and a title that offers its
# button's action; for a record no step gets to, each is refused when followed.
OFFERS = (("switch", re.compile(r"[Ii]ts Switch in this list|use its Switch again")), ("size", re.compile(r"[Bb]oot with that size")),
          ("replay", re.compile(r"[Ii]ts Replay gets there again")), ("size", re.compile(r"with [\d,]+ KiB of RAM to restore")))
# (A3w: and the name's Go, "Switch to ... and go to ..." or "Go to ...", and the link's "opens this place".)
TITLE_OFFERS = (("sw", re.compile(r"^Load ")), ("replay", re.compile(r"^Boot ")), ("restore", re.compile(r"^Restore the snapshot")),
                ("go", re.compile(r"^(Switch to |Go to )")), ("link", re.compile(r"opens this place")))
NOTHING = "Nothing in this page gets to this position."


def offers(text):
    """The kinds of step text offers."""
    return [k for k, rx in OFFERS if rx.search(text or "")]


def dead(rec):
    """A3v: no step gets to rec here: made (bmrnd.py op_oldrec) at a RAM size the page refuses for its kernel, so
    neither its snapshot nor its run brings it back (one with neither is not said so)."""
    return bool(rec.get("ramno")) and (rec.get("run") or bool(rec.get("snap")))


def check_dead(row, rec, problems, t):
    """A3v: the row of a record no step gets to offers no step and no button whose title offers what it refuses,
    and says that nothing gets there."""
    if not dead(rec):
        return
    bad = offers(row["why"]) + [k for k, rx in TITLE_OFFERS if row[k] and rx.search(row[k]["title"])] + \
        [x for b in (row["sw"], row["restore"], row["replay"], row["go"], row["link"]) if b for x in offers(b["title"])]
    if bad:
        problems.append(f"{t}: no step gets to it here (made at {rec['ram']:,} bytes of RAM, which this page refuses), and its row offers "
                        f"{bad}: {row}")
    if NOTHING not in row["why"] or "this page does not boot" not in row["why"]:
        problems.append(f"{t}: no step gets to it here, and its row does not say why and so: {row['why']!r}")


def check_dead_said(text, rec, problems, tag):
    """A3v: a status line about a record no step gets to: says why, offers nothing."""
    if dead(rec) and (offers(text) or "this page does not boot" not in text):
        problems.append(f"{tag}: no step gets to it here, and the status says {text!r} (want why, and no step this page refuses)")


SNAPS_JS = """() => [...document.querySelectorAll('#snapshots tbody tr')].map((t) => { const b = (c) => { const x = t.querySelector('button.' + c);
  return x ? { on: !x.disabled, title: x.title } : null; }; return { id: t.dataset.id, sw: b('snapswitch'), restore: b('restore'), replay: b('snapreplay') }; })"""


def check_snaps(page, recs, cur, problems, tag):
    """A3v: the Snapshots tab's row of each snapshot no step restores here: no title offers what its button refuses
    (its Replay said "Boot debian-6.1-686 again and replay ..." on a snapshot of 32 MB)."""
    want = [x for x in recs if dead(x) and x.get("snap") and x["snap"] in cur["snaps"]]
    if not want:
        return
    page.click("#tab_snapshots")
    page.wait_for_timeout(500)
    rows = {r["id"]: r for r in page.evaluate(SNAPS_JS)}
    for rec in want:
        r = rows.get(rec["snap"])
        bad = r and [k for k, rx in TITLE_OFFERS if r.get(k) and rx.search(r[k]["title"])] + [x for b in (r["sw"], r["restore"], r["replay"]) if b
                                                                                         for x in offers(b["title"])]
        if r and (bad or (r["replay"] and "this page does not boot" not in r["replay"]["title"])):
            problems.append(f"{tag}: the Snapshots tab's row of {rec['label']!r} (no step restores it here) offers {bad}: {r}")


NOTE_JS = "(document.getElementById('disk_same_note') || {}).textContent || ''"


def check_disk_note(page, cur, ks, own_sha, problems, tag):
    """A3t: a bzImage from disk with a listed kernel's bytes: the Machine tab's note names that kernel (of two of
    one bzImage, the one whose own initrd the machine has); one with no listed kernel's bytes, none."""
    if not cur["disk"]:
        return
    k, note = shipped_entry(ks, cur, own_sha), page.evaluate(NOTE_JS)
    if k and f"pick {k['name']} in the Kernel menu" not in note:
        problems.append(f"{tag}: {cur['name']!r} from disk ({short(cur)}) has the bytes of {k['name']}, and the Machine tab's note says {note!r}")
    # A3u (verifier h2/cn-live-note-followed): that kernel picked boots its own initrd; a machine without one gets
    # there only when the note also says to clear it.
    if k and k.get("initrd") and not cur["i"] and "clear the initrd" not in note:
        problems.append(f"{tag}: {cur['name']!r} from disk without an initrd has the bytes of {k['name']}, which boots its own initrd, "
                        f"and the Machine tab's note does not say to clear it: {note!r}")
    if not k and "pick " in note:
        problems.append(f"{tag}: {cur['name']!r} from disk has no listed kernel's bytes, and the Machine tab's note says {note!r}")


def check_names(row, rec, cur, ks, own_sha, problems, t):
    """A3t: the row of a bookmark made on a bzImage from disk names the listed kernel of its bytes, and its Switch
    loads that kernel (a plant that named the file went through). A3v (seed 7200): one seen on a rebuild too; and
    every record here was made by this page, which tracks builds."""
    if "made before builds were tracked" in row["what"]:
        problems.append(f"{t}: made by this page, and its row says {row['what']!r}")
    k = shipped_entry(ks, rec, own_sha) if rec["disk"] else None
    if not k or row["group"] == "this":
        return
    if k["name"] != rec["name"] and f"with the bytes of {k['name']}" not in row["what"]:
        problems.append(f"{t}: made on {rec['name']!r} from disk with the bytes of {k['name']}, and its row says {row['what']!r}")
    title = row["sw"]["title"] if row["sw"] else ""
    if title.startswith("Load ") and kernel_differs(rec, cur) and not re.match(rf"Load (the shipped )?{re.escape(k['name'])}( \+ [^ ]+)? \(", title):
        problems.append(f"{t}: made on {rec['name']!r} from disk with the bytes of {k['name']}, and its Switch says {title!r}")


def rows_fit(page, problems, tag):
    """A3w: every row of the open list can be scrolled into view whole, its buttons under nothing (common.py BM_ROWS_JS)."""
    got = page.evaluate(BM_ROWS_JS)
    if got and got["whole"] != got["rows"]:
        problems.append(f"{tag}: {got['rows'] - got['whole']} of {got['rows']} bookmark rows cannot be scrolled into view whole: {got}")
    return got


def in_view(page, el, problems, tag):
    """Invariant (d): the status line el (an id) is in view (A3v: the list's note also over none of the menu's
    other controls, common.py BM_NOTE_JS)."""
    got = page.evaluate(BM_NOTE_JS) if el == "bm_status" else page.evaluate(IN_VIEW_JS, el)
    if got is not None and not got["ok"]:
        problems.append(f"{tag}: the status line #{el} is out of view: {got}")
    return got
