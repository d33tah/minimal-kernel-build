"""Suite bmapply's cases of the row layout and of the walk over what can
differ (plan A3n; bmapply.py runs them)."""

from tests.browser.bmapply import import_marks, opened
from tests.browser.common import bm_open_list


# The name's button of a row: its width and whether a click at its middle reaches it.
NAME_JS = """(id) => { const g = document.querySelector('#bm_list .bmrow[data-id="' + id + '"] .bmgo'); if (!g) return null; g.scrollIntoView({ block: 'center' });
  const r = g.getBoundingClientRect(), e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  return { width: Math.round(r.width), height: Math.round(r.height), reached: !!e && (e === g || g.contains(e)), text: g.textContent }; }"""


def ba_layout(browser, base, problems, r):
    """A3n item 7 (verifier d2-debinitrd-act-bmswitch-13798): a row "For
    another kernel" of debian-6.1-686-initrd + initrd.img: the name keeps
    its room next to the Switch at 390, 844x390 and 1280 (500594d2d: "di1"
    one letter wide, covered by the button)."""
    for w, h in ((390, 844), (844, 390), (1280, 900)):
        ctx = browser.new_context(viewport={"width": w, "height": h}, service_workers="block")
        try:
            page = ctx.new_page()
            opened(page, f"{base}/index.html?kernel=hello&paused=1", "hello")
            deb = {"id": "bdi1", "name": "di1", "kind": "code", "t": {"pa": 0x1000000}, "kernel": "debian-6.1-686-initrd + initrd.img",
                   "kernelKey": None}
            longer = {**deb, "id": "blong", "name": "a much longer bookmark name"}
            import_marks(page, [deb, longer])
            bm_open_list(page, False)
            for x in (deb, longer):
                got = page.evaluate(NAME_JS, x["id"])
                r[f"{w}x{h} {x['name']}"] = got
                if not got or not got["reached"] or got["width"] < min(120, w // 3):
                    problems.append(f"at {w}x{h} the name {x['name']!r} of a row for another kernel: {got} (want it reachable, 120 px or a third of the width)")
            no_side(page, problems, f"{w}x{h}")
        finally:
            ctx.close()


def no_side(page, problems, what):
    if page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"):
        problems.append(f"{what}: the page scrolls sideways")


# A3n: the walk over what can differ (recdiff.js), each combination's text
# checked to name exactly the parts that differ, with both sides' values.
WALK_JS = """() => {
  const fail = [], P = MKB.RD_PARTS;
  const kib32 = 32 << 20, kib2 = 2 << 20;
  const K = [["same", {}, {}, [], []],
    ["kernel listed", {}, { kernel: "hello-os", kKey: "sha256:bb", build: "hello-os (shipped)" }, ["kernel"], ["is for hello", "has hello-os", "Switch in this list loads hello"]],
    ["kernel not listed", { kernel: "mine", kKey: "sha256:cc", build: "mine (shipped)" }, {}, ["kernel"], ["is for mine", "has hello", "load that bzImage from disk"]],
    ["build rebuilt", { kernel: "hello (rebuilt here)", rebuilt: true, kKey: "sha256:dd", build: "build 1 of hello (made here)" }, {}, ["build"],
      ["made on build 1 of hello (made here)", "has hello (shipped)", "Rebuild and boot with that build's edits"]],
    ["build bytes", { kKey: "sha256:ee", build: "" }, {}, ["build"], ["made on another build of hello", "has hello (shipped)", "load that build's bzImage"]],
    // A3o: a rebuilt kernel's record on another kernel: no Switch makes its bytes.
    ["kernel rebuilt", { kernel: "hello (rebuilt here)", rebuilt: true, kKey: "sha256:dd", build: "build 1 of hello (made here)" },
      { kernel: "hello-os", kKey: "sha256:bb", build: "hello-os (shipped)" }, ["kernel"],
      ["is for hello (rebuilt here)", "has hello-os", "ick hello in the Kernel menu (Machine tab), then rebuild and boot with that build's edits"]],
    // A3o: a shipped kernel's record on a rebuild: its Switch loads the shipped one.
    ["build on a rebuild", {}, { kernel: "hello (rebuilt here)", rebuilt: true, kKey: "sha256:ff", build: "build 2 of hello (made here)" }, ["build"],
      ["made on hello (shipped)", "has build 2 of hello (made here)", "Switch in this list loads the shipped hello"]]];
  const I = [["same", {}, {}, [], []],
    ["names", { initrd: "a.img", iKey: "sha256:11" }, { initrd: "b.img", iKey: "sha256:22" }, ["initrd"], ["initrd “a.img”", "has “b.img”", "ick the initrd “a.img”"]],
    ["rec none", {}, { initrd: "b.img", iKey: "sha256:22" }, ["initrd"], ["without an initrd", "has “b.img”"]],
    ["machine none", { initrd: "a.img", iKey: "sha256:11" }, {}, ["initrd"], ["initrd “a.img”", "has none", "ick the initrd “a.img”"]],
    ["bytes", { initrd: "a.img", iKey: "sha256:11" }, { initrd: "a.img", iKey: "sha256:22" }, ["initrd"], ["“a.img” had other bytes than the “a.img”", "ick the file “a.img” it was made with"]],
    ["own", { initrd: "initrd.img", iKey: null, own: "initrd.img" }, { initrd: "my.img", iKey: "sha256:33" }, ["initrd"], ["initrd “initrd.img”", "has “my.img”"]],
    ["own cleared", { initrd: "initrd.img", iKey: null, own: "initrd.img" }, {}, ["initrd"], ["initrd “initrd.img”", "has none"]]];
  const R = [["same", { ram: kib2 }, { ram: kib2 }, [], []], ["ram", { ram: kib32 }, { ram: kib2 }, ["ram"], ["32,768 KiB of RAM", "has 2,048 KiB"]]];
  const D = [["on", {}, {}, [], []], ["off", {}, { dbg: "The debugger is off (a test)" }, ["debugger"], ["the debugger is off (a test)"]]];
  const B = [["here", {}, {}, [], []],
    ["gone", { snap: { name: "s1", state: "gone" } }, {}, ["browser"], ["snapshot “s1” was deleted from this browser"]],
    ["elsewhere", { snap: { name: "s1", state: "elsewhere" }, run: {} }, {}, ["browser"], ["snapshot “s1” was taken in another browser", "Replay gets there again"]],
    ["unknown", { snap: { name: "s1", state: "unknown" } }, {}, ["browser"], ["snapshot “s1” is not in this browser (deleted, or taken in another one)"]]];
  // What only each part's text says.
  const MARK = { kernel: " is for ", build: " made on ", initrd: "initrd", ram: " of RAM", debugger: "debugger is off", browser: "snapshot “" };
  let n = 0;
  for (const k of K) for (const i of I) for (const r of R) for (const d of D) for (const b of B) {
    // (A kernel's own initrd is of a listed kernel.)
    if (k[0] === "kernel not listed" && i[0].startsWith("own")) continue;
    const rec = { kernel: "hello", initrd: null, kKey: "sha256:aa", iKey: null, build: "hello (shipped)", rebuilt: false };
    const m = { kernel: "hello", initrd: null, own: null, kKey: "sha256:aa", iKey: null, build: "hello (shipped)", rebuilt: false, dbg: "", where: "this machine" };
    const want = [], says = [];
    for (const [, a, x, w, s] of [k, i, r, d, b]) { Object.assign(rec, a); Object.assign(m, x); want.push(...w); says.push(...s); }
    const order = P.filter((p) => want.includes(p));
    const got = MKB.recDiff(rec, m), text = MKB.recSay(got, rec, m, k[0] !== "kernel not listed");
    const name = [k, i, r, d, b].map((x) => x[0]).join(" / ");
    n++;
    if (JSON.stringify(got) !== JSON.stringify(order)) fail.push(name + ": parts " + JSON.stringify(got) + ", want " + JSON.stringify(order));
    for (const s of says) if (!text.toLowerCase().includes(s.toLowerCase())) fail.push(name + ": the text does not say " + JSON.stringify(s) + ": " + text);
    for (const p of P) if (!order.includes(p) && text.includes(MARK[p])) fail.push(name + ": the text names " + p + ", which does not differ: " + text);
    if (!order.length && text) fail.push(name + ": nothing differs and the text is " + JSON.stringify(text));
    // A3o: what to do is a step that does it. The Switch: where the kernel differs (not one rebuilt in the
    // page), a shipped build seen on a rebuild, and a kernel's own initrd on the same kernel; it boots the
    // own initrd or none and the snapshot's RAM, so no step says to clear the initrd or boot with that size
    // then; "the Kernel menu" only for a kernel to rebuild (another kernel than the one picked there).
    const own = i[0].startsWith("own");
    const sw = k[0] === "kernel listed" || k[0] === "build on a rebuild" || (own && k[0] === "same");
    const wantSw = sw ? ["Switch in this list"] : [];
    if (sw && r[0] === "ram") wantSw.push("32,768 KiB of RAM");
    if (sw && own) wantSw.push("with its own “initrd.img”");
    if (sw && i[0] === "rec none") wantSw.push("without an initrd");
    for (const s of wantSw) if (!text.includes(s)) fail.push(name + ": the Switch's step does not say " + JSON.stringify(s) + ": " + text);
    if (sw && /oot with that size|lear the initrd/.test(text)) fail.push(name + ": a step the Switch does: " + text);
    if (!sw && order.includes("ram") && !text.includes("oot with that size")) fail.push(name + ": no step for the RAM: " + text);
    if (!sw && i[0] === "rec none" && !text.includes("lear the initrd")) fail.push(name + ": no step for the initrd: " + text);
    if (text.includes("Kernel menu") !== (k[0] === "kernel rebuilt")) fail.push(name + ": the Kernel menu: " + text);
  }
  return { n, fail: fail.slice(0, 20), failed: fail.length };
}"""


def ba_walk(browser, base, problems, r):
    """A3n: every combination of what can differ between a record and a
    machine (kernel listed or not, a build rebuilt here or of other bytes,
    an initrd of another name, none on either side, the same name with other
    bytes, a kernel's own; RAM; the debugger; the snapshot's browser): the
    parts the page's comparison finds and its text name exactly what
    differs, with both sides' values (500594d2d has no such comparison)."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
    try:
        page = ctx.new_page()
        opened(page, f"{base}/index.html?kernel=hello&paused=1", "hello")
        got = page.evaluate("typeof MKB.recDiff === 'function'") and page.evaluate(WALK_JS)
        r["walk"] = got
        if not got:
            problems.append("the page has no comparison of what differs (MKB.recDiff)")
        elif got["failed"] or got["n"] != (7 * 7 - 2) * 2 * 2 * 4:
            problems.append(f"{got['failed']} of {got['n']} combinations: {got['fail']}")
    finally:
        ctx.close()
