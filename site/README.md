# Kernel in the browser: the page

`index.html` boots a bzImage in [v86](https://github.com/copy/v86) (pinned
version and checksums in `THIRD_PARTY.md`, `fetch-v86.sh` and
`gen-v86.sh`, which builds `v86.wasm` with `v86-det.patch`). HTML, ES
modules and CSS with relative URLs; one build step, the bundle below, and
React for the views moved to components (R3).

## Architecture

An overview; the sections after it have the details.

Layers, bottom up (each imports only from layers below it):

1. The machine: v86's `libv86.js` (a classic script, the global `V86`) and
   `v86.wasm`, whose step exports `v86patch.js` adds at load; `clock.js`,
   loaded before v86, gives it the page's virtual clock.
2. Models without DOM, most of them run by Node and the Workers too: the
   stepper (`stepper.js`, `stepbase.js`, the Calls frames in `frames.js`),
   jump paths (`jumps.js`), DWARF and CFI (`dwarf*.js`, `dwexpr.js`,
   `unwind.js`, `asmnames.js`), the build (`kgen.js`, `kit.js`, `wasi.js`,
   `clang.js`), hot patches' objects (`hpelf.js`), patches (`edpatch.js`), snapshots' records
   (`snaprecord.js`, `snapworker.js`).
3. State and API (`store.js`, `page.js`): the values the modules share,
   each a live binding with a setter that also updates the store and
   tells its subscribers, and `api` for the few calls that would close an
   import cycle. Nothing per instruction writes the store.
4. Controllers and views, one or more modules per tab, that draw into the
   page's elements by id and into canvases: Memory (`memview.js`,
   `memmap*.js`, `scan.js`), Page (`listing.js`, `jumpview.js`), Debugger
   (`debugui.js`, `vars*.js`, `varlocals.js`, `cpustate.js`), Calls
   (`graph*.js`, `calltree.js`), Source (`source.js`, `src*.js`,
   `srcedit.js`, `coverage.js`), Snapshots (`snapshots.js`,
   `snapdiff.js`, `replay.js`, `runfile.js`, `reverse.js`), Events (`memevents.js`,
   `mev*.js`), bookmarks, tips, the jump history.
5. React components (`*.jsx`, mounted by `shell.jsx`): the tab bar,
   Settings, Quests, Events, the Rebuild box and Patch running kernel
   (`hotpatch.jsx`). They read the store
   through `useStore(key)` (`ui.jsx`) or a controller's
   `subscribe`/`rev` (`QUESTS`, `MEV`, `RB`).
6. The entry: `app.js` (`init()`), and `debug.js`, which exposes every
   module's exports as `window.MKB` for the tests and the console.

Three kinds of markup:

- React components (above) for the parts whose content follows state.
- Static markup: the tabs' fixed elements are JSX in `markup/` that
  `build.mjs` renders to HTML at build time (`markup/html.js`) into
  `index.html` (from `index.src.html`); the page does not load these files.
  The views fill those elements by id.
- The Machine tab's components are rendered at build time as well
  (`markup/prerender.jsx`, react-dom/server in node) and hydrated at load: React
  takes over the elements index.html has (below, "React shell").
- Canvases: the VGA screen (v86), the Memory grid and live map, the Calls
  timeline, minimap and top graph, drawn by their modules.

Build: `build.mjs` bundles `app.js` and everything it imports (esbuild,
pinned in `package-lock.json`) into `app.bundle.js` with a source map,
the page's own code not minified, and writes `index.html`; `--check`
builds again and compares (the bytes are reproducible). The deploy stamps
`?v=<commit>` on every script URL and import (`stamp.py`); `check-pwa.py`
fails when `sw.js` does not precache a module the page imports. Workers load their
modules unbundled.

Coverage (jscov): every browser test run in CI's coverage jobs records
V8's precise coverage (`jscov.py`); `jscov/report.js` maps it through the
source map onto the source files and fails below the floors in
`jscov-baseline.json` or on a line that ran nowhere and is not listed,
with its reason, in `jscov-uncovered.tsv`. A row carries a hash of its
lines; `node site/jscov/relist.js` moves rows with their code after an
edit (the site job runs it with `--check`).

Tests: `test_browser.py` (Playwright, suites per feature, screenshots at
1280 and 390 px in light and dark), Node tests in the site job
(`test_frames.mjs`, `test_store.mjs`, `test_srcedit.mjs`, `test_dbgmerge.mjs`, `test_numfmt.mjs`, `test_chat.mjs`,
`jscov/test_lines.js`) and in their jobs (`test_kit.mjs`), the Python
checks of the generated data (`test_dwarf.py`, `test_jumps.py`,
`test_kernel_data.py`), `test_pwa_install.py`, and the static checks:
ESLint (`no-undef`, `no-unused-vars`, `import/no-cycle`, React's hooks
rules), `check-ids.py`, `check-text.py`, `check-legend.py`,
`check-pwa.py`. CI (`.github/workflows/pages.yml`) runs all of them; the
section "Testing" below lists them.

## Scripts: ES modules, no globals

Every script of the page is an ES module that imports what it uses by
name. `index.html` loads `clock.js` (first: v86 takes its clock when
`libv86.js` loads), v86's `libv86.js` (a classic script: the global `V86`)
and `app.bundle.js`: `app.js` with every module it imports (but
`clock.js`, which the bundle imports by its URL: one module, run once),
the React components (`*.jsx`) and React, bundled by `build.mjs`.

    cd site && npm ci && node build.mjs   # app.bundle.js, app.bundle.js.map, index.html

`build.mjs` runs esbuild (version pinned in `package-lock.json`, like
React) with the page's own code not minified, renamed or lowered: the
bundle is the modules' own code in import order, with a source map naming
the file and line of every piece. (Minifying its whitespace saved ~30 ms
of the boot but moved MCR's branch counts: 86 -> 83%, more branches found
through the map; tried and reverted in R3.) React's files are minified
before they go in (`minifyDeps`): React 19 ships its production code
unminified (react-dom-client 542 kB), and V8 parses that module function
on the main thread when the bundle first requires it, ~30 ms of every
load; jscov leaves React's files out, so its numbers do not move.
`build.mjs` also writes `index.html`: `index.src.html` (the page's
skeleton, edited by hand) with the tabs' static markup (`markup/`, below)
put into its empty elements. The same sources give the same bytes; the site job
checks that (`node build.mjs --check` builds again in memory and compares)
before it stamps and deploys the bundle and the page. The coverage report (jscov)
follows the source map, so its lines and the list of lines the tests do
not run are those of the source files, not of the bundle. The Workers load
their modules themselves, unbundled. A module imports only from
modules below it, so there is no import cycle (ESLint's import/no-cycle
checks it). The bundle's 85 modules by depth (1 + the deepest module a
module imports; R4, scratchpad tool layers.mjs):

    0  clock dwarfread dwexpr edpatch frames mevregions store util v86patch
    1  chatbutton clang dwarffuncs dwarftables kit page stepbase tips unwind
    2  dbgmerge dwarf dwarflocals header pwa scan
    3  asmnames dbginfo dwarftypes
    4  dbgimport jumps livedis mevview srclinks srctext
    5  fnfacts jumpview memevents srcswitch stepper symimport ui varseval
    6  fastforward genimport memmaplayout source varops vartasks
    7  cpustate graphdata memmapdraw srcedit
    8  graphlayout graphnav replay varlocals
    9  calltree reverse snaprecord vars
    10 events graph memmaplist snapdiff
    11 graphinit memmap rebuild snapshots
    12 bookmarks quests
    13 bminit coverage memview tabs
    14 listing
    15 debugui nav
    16 settings symview
    17 run shell
    18 boot runto
    19 kernel
    20 debug
    21 app

R4 split every module over ~800 lines by concern, moving code as it is
(whole statements and class or object members; a class's methods by
concern are a chain of classes, an object's are spread into it):
stepper.js into v86patch, frames, stepbase and stepper; graph.js into
graphdata, graphlayout, calltree, graphnav, graph and graphinit;
dwarf.js into dwarfread, dwarftables, dwarffuncs, dwarflocals,
dwarftypes and dwarf (DwarfReader extends DwarfReaderFuncs extends
DwarfReaderBase); unwind.js into dwexpr and unwind; source.js into
srctext, srclinks, srcswitch and source; vars.js into varseval,
vartasks, varlocals, varops and vars; memmap.js into memmaplayout,
memmapdraw, memmaplist and memmap (MMAP spreads MM_LAYOUT, MM_DRAW,
MM_LISTS); memevents.js into mevregions, mevview and memevents (MEV
spreads MEV_REGIONS, MEV_VIEW); snapshots.js into snaprecord, snapdiff
and snapshots; dbginfo.js into dbginfo and dbgimport; srcedit.js into
edpatch and srcedit; jumps.js into jumps and jumpview; bookmarks.js
into bookmarks and bminit. Each module's head comment says what it has
and where the rest went.

A2 split the files that had grown past 800 lines again: bookmarks.js
into bmdata (the list and its storage, the kernel a bookmark is for,
placing it in another build, the drafts) and bookmarks (the marks, the
dialog, jumps, links, the menu's list); dbginfo.js's function facts and
the code's tooltip into dbgfacts. The lint job runs `check-length.py`:
it fails when a site script (.js, .jsx, .mjs, .cjs) or a Python test file
(`test_*.py`, `tests/`) is over 800 lines (`--self-test` checks that it
does).

- `util.js`: small helpers and constants (`$`, `hex`, `withV`, `PAGE`...).
- `store.js` and `page.js`: the page's state store and API, below.
- What was app.js (4,200 lines until R2), by concern: `header.js` (the
  bzImage's boot header, the status line, the guest's RAM), `scan.js`
  (which pages hold data and changed), `memview.js` (the Memory tab: map,
  legend, page grid, the EIP's page), `listing.js` (the Page tab's
  listing, the yellow lines), `debugui.js` (the Debugger's drawing: code
  at EIP, registers, counters, clock and speed, the end, the run badge),
  `tabs.jsx` (the tab bar, tabs and the URL hash), `nav.js` (the jump history),
  `symview.js` (following EIP, jumpTo, openFunction, the symbols and call
  stack panels), `run.js` (the count from reset, v86's JIT loop, the
  stepping driver, pause and resume), `runto.js` (Step, Run to, the
  Debugger's controls), `boot.js`, `tips.js` (popovers), `kernel.js`
  (loading a kernel and its symbols.json and disasm.json). `app.js` is
  the entry: `init()` wires the page's controls and loads the first
  kernel. (It sets itself up before it waits for kernels.json: the page's
  load event comes after the controls exist, which the tests rely on. R3
  tried waiting for kernels.json first and fetching the kernel during
  the setup: ~20 ms earlier to the BIOS on d-claude, but the controls came
  after the load event.) A call to a module above the caller goes through the page API
  (`api.show.jumpTo`); state that a module below its owner reads or
  changes (the count, Run to, the scan's pages) is in `page.js`'s store.
- The AI chat (C1, "AI chat" below): `chatbutton.js` is in the bundle
  (the button; it imports the rest on its first click and hands it the
  bundle's React and `Store`); `chat.js`, `chatview.js`, `chatapi.js`,
  `chatnet.js`, `chatpresets.js`, `chatmd.js`, `chattools.js`,
  `chatpage.js`, `pageapi.js` and `chat.css` are loaded unbundled then. For the model's
  tools (C2) `app.js` hands `initChat` the page's `state`, `api`,
  `srcFile`, `SRC` and the Source panel's open functions, which the chat
  gets with React.
- `debug.js`: `window.MKB`, the page's one global of its own. The tests
  and the browser's console read any module's export through it, live
  (`MKB.stepper.steps`, `MKB.runState`, `MKB.G.layout`, `MKB.state`,
  `MKB.api.show.showTab`); `MKB.foo = x` calls the module's `setFoo` and
  throws when there is none (the tests put stand-ins in that way:
  `MKB.snapWorker = ...`). Nothing in the page reads it.
- The Workers (`dwarfworker.js`, `genworker.js`, `clangworker.js`,
  `snapworker.js`) are module Workers; `sw.js`, the service worker, is a
  classic script in its own global scope.
- Node runs the DWARF modules (`dwarf.js` and the `dwarf*.js` below it,
  `dwexpr.js`, `unwind.js`, `asmnames.js`), `kgen.js`, `wasi.js`, `kit.js`,
  `jumps.js`, `stepper.js` (with `frames.js`, `stepbase.js`,
  `v86patch.js`), `edpatch.js` and `store.js` as modules too
  (`package.json` has `"type": "module"`): `gen-dwarf.js`, `gen-src.js`
  and the `.mjs` tests import them.
- `stamp.py` (the deploy) puts `?v=<commit>` on the import specifiers as
  on index.html's tags (the bundle's import of `clock.js`, the Workers'
  imports), so a module is fetched and run once, under one URL;
  `check-pwa.py` follows the imports from index.html and fails when
  sw.js does not precache one of them.
- CI's job `lint` runs ESLint (`eslint.config.mjs`, versions pinned in
  `package-lock.json`): `no-undef` (a name nothing declares or imports),
  `no-implicit-globals`, no `window.foo = ...` or `Object.defineProperty(window, ...)`
  outside `debug.js`, and `import/no-cycle`. Locally: `cd site && npm ci &&
  npx eslint .`. The misc suite checks the page's own globals after a boot
  are exactly `MKB` and `V86` (React adds none), and that index.html loads
  only those three scripts.
- Code that runs per instruction (stepper.js's `Stepper.record`,
  `jumpAfter`, frames.js's `Frames` methods) reads only private consts: V8 folds
  a module's private `const` into optimized code, but loads an exported or
  imported binding through its cell on every use (a small method reading
  an exported const ran 3x slower than one reading a private one). So
  stepper.js exports its constants as one object, `STEP_CONST`, and a
  module that uses them copies them into its own consts
  (`const { FR_BITS } = STEP_CONST`), as stepper.js does with `JK` and
  `realNow`. Before this, R1's modules cost the Debian kernel ~3% of its
  step rate. R4's splits kept that: frames.js keeps its `FR_*` private,
  the Calls modules copy what their loops read from `STEP_CONST`, and
  only cold code (the constructor, the VGA hook) reads an imported const.

## Page state and API

`page.js` holds what the page's modules share, so that no module reaches
into another one above it (R2; the React shell of R3 builds on it).

State: `state` is a `Store` (`store.js`) of the page's values: the kernel
list and the loaded `image`, `initrd`, `symbols`, `disasm`; the
`emulator`, its RAM and readiness; the `stepper` and `runState`; the
shown `tab`, `selectedPage` and the Memory tab's `grid` and `pageClass`;
the count (`counting`, `countNote`,
`entryPhase`, `refSaved`), Run to (`runTo`, `runToLabel`, `runToFrom`,
`runToMoved`), the scan's `usedPages` and `changedPages`,
`wasmPatchError`, `jitLoopId`; `startPaused`, `prefSpeed`, `vmHasKeys`;
a few values of the drawing and the jump history (`prevRegs`, `flashes`,
`navBuilt`, `openFnWant`); and `machine` (below). For each, `page.js` exports a binding
(`stepper`, `runState`: modules read it as a variable, at no cost) and a
setter (`setStepper(s)`, not `stepper = s`, since an imported binding is
read-only). The setter changes the binding and the store, and the store
tells its listeners at once:

    const off = state.subscribe(renderRunBadge, ["machine"]); // fn(key)
    state.getSnapshot().runState  // a frozen object, the same one until a value changes
    off();                        // unsubscribe

`subscribe` and `getSnapshot` are what React's `useSyncExternalStore`
takes, unchanged. A listener that throws does not stop the others or the
setter; the error is reported after.

The machine's own state (registers, counters, the screen, memory)
changes per instruction and is not copied into the store: nothing per
instruction writes it. When the Debugger is drawn (`drawDebugUi`, at most
once per frame while running, and after each stop) the page calls
`publishMachine()`, which bumps `machine`; the views that show the
machine subscribe to that key and read the stepper and the emulator then.
The run badge (H1), the EIP's page in the Memory tab (M1) and, once the
Debugger tab was shown, its registers and CPU state (A1) do.

API: `api` holds the functions (and a few shared objects) that a module
calls in a module above it in the import order, grouped by concern:

| group | entries (examples) |
|---|---|
| `api.machine` | `boot`, `loadKernel`, `useImage`, `currentPhys`, `clockMips`, `FLAG_BITS`, `v86Restore`, snapshots' `snapWorker` |
| `api.memory` | `drawMaps`, `drawGrid`, `pageAt`, `pageLabel`, `symbolsInPage`, `MMAP` |
| `api.symbols` | `symbolAt`, `symButton`, `insnIndex`, `insnStart`, `unwindHere`, `kernelSymLookup`, `dbgHas`, `dbgFrames` |
| `api.source` | `srcLinkHtml`, `srcLinkEl`, `coverageFor`, `kfetch`, `genImport`, `covRun`, `rbSync` |
| `api.events` | `MEV` (memory events) |
| `api.step` | `pause`, `resume`, `pauseAll`, `runToTargets`, `runToLine`, `afterStop`, `revMark`, `REV` |
| `api.show` | `showTab`, `selectPage`, `inspect`, `navJump`, `jumpTo`, `openFunction`, `writeHash`, `updateDebugUi`, bookmarks' `bmTip` |

`page.js` lists every entry (`API_ENTRIES`); the module that has one
provides it when it loads (`provide({ jumpTo, openFunction })`, which
throws for a name the list does not have), and the caller calls it at run
time (`api.show.showTab("source")`). A test's stand-in is provided the
same way (`MKB.openFunction = f` calls `setOpenFunction`, which provides
it). The misc suite's `store` case checks the snapshot, the
subscriptions, `publishMachine` after a step, that unknown keys and
entries throw, and that every entry is provided after a boot;
`test_store.mjs` (the site job) checks `store.js` alone.

An entry exists only for a call that would close an import cycle: a
module that can import the function without one imports it (R4 made six
entries imports: `setStatus`, `ram`, `showHeader`, `hideTip`, `REF_KEY`,
`revStepBack`). Since every entry is provided before `init()` runs, the
page's modules call them without checking `typeof` first; only the
modules Node runs too (`stepper.js`, `jumps.js`, where nothing provides
them) check. ESLint's `no-unused-vars` (with a small local rule that
counts a JSX tag as a use) keeps unused imports, constants and helpers out.

## React shell

The views move to React components (R3), one at a time; a component file
is `*.jsx` and keeps its module's name (`tabs.jsx`, `settings.jsx`).
`shell.jsx` says which component takes over which element of
`index.html` (the element is there, empty: `#tabrow`, `#panel_settings`);
`app.js` mounts it in `init()`, synchronously (`flushSync`), so the
controls exist before the modules that are not components yet look them
up. Mounted at once: the tab bar (`TabBar`, tabs.jsx), the Machine tab
(the parts of machinepanel.jsx, hydrated: the tab shown at load; below) and the
Source panel (`SourceAside`, sourceaside.jsx, in the `#src_panel` aside
beside every tab; below). Mounted when the store's `tab` first names them
(`mountOnTab`): the Settings tab (`SettingsPanel`, settings.jsx), the
Quests tab (`QuestsPanel`, quests.jsx), the Events tab (`EventsPanel`,
events.jsx), and A1's Snapshots tab (`SnapshotsPanel`,
snapshotspanel.jsx), Page tab (`PagePanel`, pagepanel.jsx), Calls tab
(`CallsPanel`, callspanel.jsx), Debugger tab (`DebuggerPanel`,
debuggerpanel.jsx) and Source tab (`SourceTabPanel`, sourcepanel.jsx,
with the Rebuild and boot box, `RebuildPanel` of rebuild.jsx, and the hot
patch box, `HotPatchPanel` of hotpatch.jsx, inside): hidden at load,
their first render is work the boot does not need (their controllers,
`QUESTS`, `MEV`, `SNAP`, `PAGETAB`, `GV`, `COVV`, `EDV`..., run from the
start; the panel shows their state when it mounts). The build log's
`<pre>` is rebuild.jsx's own node (`RB.logEl`), written line by line as
the build runs and shown by the box (`DomNodes`) once the Source tab was
shown: a build started from the Source panel runs before that.

A1 turns the remaining tabs into such components, one tab per commit, in
the same way (the Snapshots tab first):

- The tab's file leaves `markup/` (`site/<name>.jsx`, no pragmas, out of
  `markup/static.js`); index.src.html keeps its empty element, and
  shell.jsx mounts it with `mountOnTab`.
- What the tab shows lives in a controller of its module, made with
  ui.jsx's `controller({ fields })`: the module sets fields and calls
  `changed()`, the component reads them through `useController(c)`
  (`useSyncExternalStore` on `rev`). `changed()` draws at once
  (`flushSync`) and does nothing more while the tab is not mounted. The
  Snapshots tab has three: `SNAP` (snapshots.js: status line, Save
  enabled, the name edited, Delete all armed), `DIFF` (snapdiff.js: the
  diff's status and the pickers' choices) and `RUN` (replay.js: the run
  box). Values a component can compute from module state (the table's
  rows, the store line, the diff) are computed when it renders.
- A status line or control of the tab that another module sets is one of
  those fields, set through the owner's function (boot.js calls
  `snapReady()` for Save; bookmarks.js and the table's Replay call
  `runStatus()`), so nothing is lost while the tab is not mounted. A value
  several tabs share goes into page.js's store with a setter.
- Handlers are props (`onClick={saveSnapshot}`); ids and data attributes
  stay as the tests read them. A test that reads the tab's DOM opens the
  tab first (show_tab), as a user would; it stays mounted after that
  (jitsnap and jitrev do this for the status lines they read).
- A frequent update (the run box after each slice of a replay) changes
  the controller only when what it shows differs; a part of the tab that
  changes often (the Calls status line, the variable under the pointer)
  is its own `memo` component on its own controller, so the rest of the
  tab is not drawn again with it.
- A canvas stays a canvas: the component renders it and its module draws
  it (by id or ref). The Page listing's `<pre>` is drawn the same way:
  the component renders it empty, listing.js writes its ~1,400 lines of
  HTML into it through the ref (`PAGETAB.el`), slow motion moves its marks
  in place and jumpview.js draws the arcs over it, as before; the title,
  notes, symbol index and controls around it are React. Code outside the
  tab reaches it through `listingEl()`, null until the tab is first shown.
  The Debugger's Code at EIP (`#context`) and its paths line
  (`#eip_jumps`) are drawn the same way (`DBGCODE.ctxEl`, `jumpsEl`):
  their lines are the HTML the Page listing's helpers make (insnHtml,
  jumpInlineHtml, srcLineHtml, diffBytesHtml), with the arcs over them.
- DOM nodes a module's helper builds for several views (a variable's
  declaration, a function's facts, a file:line chain) are shown with
  ui.jsx's `DomNodes`: also the Debugger's symbol, source, function, task
  and call stack rows (symview.js renderSymbols), the call frames'
  `<details>` (vars.js renderLocals) and each watch (vars.js
  renderWatches), drawn when their controller changes.
- What the stepper and the emulator hold (registers, CPU state) is read
  when the component renders after the store's `machine` changes
  (`publishMachine()`, from drawDebugUi, at most once per drawn frame):
  the Debugger's registers and CPU state sections (`useStore("machine")`).
  Nothing per instruction reaches React, and until the tab is first
  shown none of it is drawn: with minified Linux in slow motion (1k/s,
  the Debugger drawn every frame) the renderer's main thread worked
  157.7 ms per second on the Machine tab (the Debugger never shown)
  against 172.5 ms before R3 (43308392f, which drew the hidden registers
  and CPU state) and 169.0 ms before A1's Debugger (5d0bd7521), and
  206.1 / 220.5 / 213.3 ms with the Debugger shown (d-claude, 4 runs
  each, CDP TaskDuration over 10 s). The Debugger's status line
  (`dbgStatus()`: Run to, Step, a pause, a snapshot restored, a reverse
  step with its `data-rev`), the Run to field and Code at EIP's nodes are
  dbgtab.js's (`DBGSTATUS`, `DBGIN`, `DBGCODE`), which the modules that
  set them import, so a line written while the tab was never shown is
  there when it is. The Step count and the Run to field are uncontrolled
  inputs (`runToText()` reads the element once it exists: a test sets
  its value directly, a build moves its target).
- The Source tab (A1): the coverage tree is computed by coverage.js's
  `covRender()` into `COVV.view` (its rows, at most 1,500, each with its
  sums, its ★ and ☆, and an open function's facts as fnfacts.js's node)
  and drawn by the component; Your edits is drawn from srcedit.js's
  overlay on `EDV` (its status line a field). The lcov line is
  `COVV.exportStatus`.
- The Source panel (A1) is a component on srcview.js's `SRCV` (open, the
  view source.js last drew, `shown`, kept while the panel is closed so
  that opening the same file again changes nothing, the title's range,
  the line under the text), `SWV` (the file switcher; its rows are
  srcswitch.js's `srcSw`), `EDBAR` (the Edit button and the editor bar,
  drawn only when what they show differs) and `EDSTATE` (the editor bar's
  line, its own `memo` component, drawn at every key typed); the title,
  the outline and the picked line's addresses are `memo` components on
  what they show (the panel is drawn every second while stepping). It is
  mounted at load, in place of the two roots of its Rebuild and hot patch
  buttons before A1: every view's file:line links open it. The aside
  itself (`#src_panel`, the mount element) is shown and marked `editing`
  / `diffing` by the component (layout effects), and its keys (Enter and
  Space on its buttons before v86, Escape) are a listener the component
  adds to it. The file's text (`#src_body`: a whole file is thousands of
  lines of HTML, drawn again every second while stepping), the editor's
  line numbers (`#ed_gutter`) and the file's diff (`#ed_pdiff`) are
  written by source.js and srcedit.js through their refs (`SRCV.bodyEl`,
  `gutterEl`, `pdiffEl`), as the Page listing is. The editor's textarea
  (`#ed_text`) is srcedit.js's own node, made and wired at load and shown
  by the panel (`DomNodes`): React tracks the value of a textarea it
  draws and reads the whole text again at every key; its keys and input
  stop at the textarea (nothing above handles a textarea's: v86 and the
  page's shortcuts skip one). The title, the outline, the switcher, the
  picked line's addresses, the editor bar and the line under the text
  are React. Other modules ask `srcOpen()` instead of reading the aside's
  `hidden`. A disabled Rebuild and boot or Patch running kernel in the
  editor bar says why as text under it (`#rb_go_why`, `#hp_go_why`; a
  title alone is never seen on a phone). Measured on d-claude (minified
  Linux, fs/namei.c whole, 922 lines, renderSourcePanel in the page, 3
  loads): the text written as HTML took 23-25 ms each time; drawn as
  React elements (an experiment build) 37-42 ms the first time and 4-6 ms
  again for the same text: opening a file, the panel's critical path,
  stays HTML. The panel's open and typing speed after A1 are in "A1's
  measurements" below.
- The Machine tab (A1) is shown at load and holds the VGA screen, which
  v86 needs before the page's init: the screen (`#screen_container` with
  its text rows and canvas) is index.html's own. The tab's components are
  four parts (`MACHINE_PARTS`), each the root of the element of index.html
  it takes over: the box above the screen (`#machine_top`: status line,
  the header check's problems, the offline notes), the box over the
  screen (`#machine_overlay`: the "VM paused" overlay), the `.run` box
  beside it (`#machine_run`) and the kernel and boot section
  (`#machine_ctl`). build.mjs renders the parts at build time
  (markup/prerender.jsx: react-dom/server's renderToString in node, the modules
  the parts take their handlers from replaced by stubs, since a render
  calls none of them) and writes their HTML into those elements, so the
  browser lays the tab out while the bundle downloads; shell.jsx then
  hydrates them (`hydrate`, ui.jsx: React's hydrateRoot, in the background
  while init goes on). Hydrating, a part renders what its controller held
  at load (`useField`'s server snapshot: the fields as `controller()` got
  them), which is what the build-time render saw, so the markup matches;
  then it renders what the modules have set since. A mismatch would be a
  page error (React's #418), which suite boot fails on; it also checks
  that the served index.html has the parts. Until the command line's
  input is hydrated, `setCmdline` keeps the value for it. What it shows is
  machtab.js's: `MSET` (the
  kernel, RAM, speed and clock menus and the count box, controlled; the
  command line and the symbol offset are uncontrolled inputs read through
  their refs, a test sets the offset directly), `MHEAD` (status, problems,
  header line, offline notes: header.js, pwa.js), `MIMP` (the import
  statuses: symimport.js, genimport.js, srctext.js; the deployed build)
  and `MV`, the run part: drawDebugUi (at most once per drawn frame) and
  renderClock (four times a second) put each part (the state line, the
  buttons, the overlay, the clock, the counters, the end banner, the
  entry line, Step back) only when its text differs (`mvPut`), and each
  part is a `memo` component on its own field (ui.jsx `useField`), so a
  frame renders only what changed. Modules choose through functions
  (`setSettings`, `chooseSpeed`, `chooseKernel`, `setStatus`), and the
  Settings tab's speed, clock and count call the same ones. Measured on
  d-claude (hello at full speed, the page's own clock): hydrating the
  four parts takes 6.4 ms (1.7, 0.6, 2.5, 1.7 ms; mounting them anew took
  6.5-6.9 ms, and their layout came after the bundle) and the tab's
  renders until Hello is on the screen about 6 ms in 30 renders. What
  they cost the boot is in "A1's measurements" below.
  The menu toggle stays markup (markup/runbadge.jsx): its menu holds the
  bookmarks and Back and Forward, which bookmarks.js and nav.js fill by
  id; debugui.js draws its face and state from `MV`.
- A toggle another tab follows is a store value (`showSrc`, `liveDecodeOn`:
  the Debugger's Code at EIP and the C links read them).
- A listener React cannot give (a non-passive wheel, the canvas's
  pointer and keys, an input event a script sends, which does not bubble
  to React's root) is added by the component to its own element in an
  effect (`wireGraphCanvas`, the depth slider).

A1's measurements, at its close (0d88212ed, d-claude with no other load:
another agent's Android emulator was checked to use under 5% of a core
during each kept run; boottime.py and rate.py runs interleaved, the sites
stamped as the deploy does). Boot to Hello (boottime.py, cold: a new
browser context per load), the medians of 88 runs per site pooled from
5 runs of 16-24 reps (each run alone gave the same picture):

| kernel | 43308392f (bound's base) | 5d0bd7521 (before A1) | 0d88212ed (A1) |
| --- | --- | --- | --- |
| minified Linux | 925 ms | 946 ms (+2.2%) | 970 ms (+4.9%) |
| hello | 622 ms | 637 ms (+2.5%) | 657 ms (+5.7%) |

The difference was the Machine tab's first render: a build without it
(experiment, the tab left empty) boots in 907-929 / 585-618 ms, as
43308392f does. Its markup is now rendered at build time and hydrated
(above, "React shell"; 22a0b61f5 and 1f1dcaf1b). Measured after that
(d-claude idle, boottime.py interleaved, 144 runs per site pooled from
3 runs of 48 reps; the host's times were lower that day, so the table
gives that day's base):

| kernel | 43308392f | 0d88212ed (mounted) | hydrated |
| --- | --- | --- | --- |
| minified Linux | 616 ms | 644 ms (+5.3% against 611 ms in its run of 48) | 631 ms (+2.4%) |
| hello | 617 ms | 651 ms (+5.9% against 614 ms in its run of 48) | 639 ms (+3.5%) |

What is left is React's work while the boot runs: hydrating the parts
(6.4 ms) and their renders until Hello (about 30, 6 ms), with the
layout and paint of what they change. A build that hydrates 2 s after
the load (the tab shows its build-time state, "Loading kernel list...",
until then) boots as fast as 43308392f (hello 613 against 612 ms, 40
runs): every millisecond left is the tab being live during the boot.
Tried and not kept, each within the noise or slower: hydrating in one
go with flushSync (hello +4.8% against +3.7% in the same run), at the
first idle moment (requestIdleCallback: it comes while the kernel list
is fetched, before the boot, and gains nothing), `contain: layout
paint` on the run box and the kernel section, and a Memory map without
its Hilbert table at load (2.8 ms less script, no wall time).
Step rate
(rate.py, 8 reps, the Debugger shown): Debian 6.409 / 6.257 M/s (-2.4%),
minified 4.005 / 3.816 M/s (-4.7%), 43308392f / this; the minified
Linux's timed loop is 0.55 s and a garbage collection of the heap the
mounted tabs left lands in it: with `gc()` before the loop on both sides
(rate_gc.py) 4.010 / 4.103 M/s (+2.3%), with 5 s of waiting before it
instead of 1 s 4.033 / 3.858 (-4.3%, no collection while paused). The
UI's interaction speed is in "UI interaction speed" below.

Modules that still look up elements by id (`$("x")` or getElementById,
A1's list, checked again against the code at A1's close). Of A1's six
tabs only canvases, the VGA screen, the panels and mount boxes and the
popover's box are left; Memory, Events, the bookmarks, nav, the menu
toggle and About stay as they are (outside A1):

| module | elements of |
|---|---|
| app.js, run.js, scan.js, symview.js, boot.js | Memory (`pages`: a canvas; `scan`, `autoscan`, `footprint`) |
| boot.js, snaprecord.js, rebuild.jsx | the VGA screen (`screen_container`, `screen_text`: index.html's, v86 draws into it; boot.js empties it and hands it to v86, snaprecord.js reads its rows for a snapshot, rebuild.jsx scrolls it into view) |
| bminit.js, bookmarks.js | the bookmarks in the menu toggle (`bm_*`), the bookmark dialog, the menu (`runbadge_menu`, `runbadge_toggle`: its height and its toggle), Memory (`pages_box`), the Source panel's aside (`src_panel`: whether the focus is in it) |
| calltree.js, graph.js, graphnav.js | Calls (`graph_canvas`: a canvas) |
| debugui.js | the menu toggle (`runbadge*`: its face, state, Pause or Continue and new version notice; its menu holds the bookmarks and nav, which fill it by id), About (`build_subject`) |
| jumpview.js, tips.js | the popovers (`jump_pop`, `tip_pop`; tips.js watches the Page and Debugger panels and the Source panel's aside for its marks, and after a box with an open popover's mark is drawn again it finds that box by its id, any tab's, to put the popover on the new mark and mark it `aria-expanded`) |
| listing.js, symview.js | the Source panel's aside (`src_panel`: where it covers the listing on a phone) |
| memmap.js, memmapdraw.js, memmaplist.js, memview.js, mevview.js | Memory (`mm_map`, the grid: canvases, and the tab's lines), About's legend; memmap.js watches the Memory and Quests panels' `hidden` (the live map is in one of them) |
| nav.js | the menu toggle's Back and Forward (`nav_*`) |
| shell.jsx | the elements it mounts or hydrates components in (`tabrow`, `src_panel`, the Machine tab's `machine_top`, `machine_overlay`, `machine_run`, `machine_ctl`) |
| tabs.jsx | every tab's panel (`panel_<tab>`: index.html's element a tab's component is mounted in, or its build-time markup; `showTab` shows one and hides the others before the views that follow the tab draw) |

No module looks up an element of the Machine, Snapshots, Page, Debugger,
Calls or Source tab besides the tab's panel (tabs.jsx shows it, tips.js
watches the Page and Debugger panels), the VGA screen, the Calls canvas,
the boxes shell.jsx mounts into and the box of an open popover (tips.js),
or of the Source panel besides its aside (`#src_panel`, the element of index.html it is mounted in, read
for its place on screen and for the focus): the file's text, the editor's
textarea with its line numbers and the file's diff are written through
the refs the component gives (above).

A tab whose views draw themselves into elements by id (tables, listings,
canvases) is a component of its markup, written in JSX, in `markup/`:
Memory (memorypanel.jsx), About
(about.jsx with legend.jsx; `check-legend.py` reads the legend's samples there)
and the menu toggle with the bookmarks (runbadge.jsx). These files name another JSX runtime in their first
lines (`@jsxRuntime classic`, `@jsx h`): `markup/html.js`, whose `h()`
makes HTML. `build.mjs` runs them at build time (`markup/static.js` maps
element ids to components) and writes their HTML into `index.html`, so
the browser parses and lays out the tabs while the bundle downloads, as
before R3; the page does not load these files, and jscov does not report
them. The modules draw into those elements as before; nothing renders
them again. (React built the same elements one by one at every load,
about 20 ms of the way to the boot; put in with innerHTML by the bundle
they still cost their layout after the bundle ran, measured in R3.) The
props are React's (className, htmlFor, defaultValue, style objects), so
such a file becomes a React component by dropping its pragmas and moving
it out of `markup/`.

A view that draws when its tab is shown subscribes to the store's
`tabShows` (`markTabShown()`, which `showTab` calls each time, also for
the tab already shown: the Page tab draws again for another page):
listing.js's listing, memview.js's grid (and its bars and legend:
`drawMaps` keeps only the page classes up to date while the Memory tab is
hidden, R3; its first number formatting alone cost the boot ~15 ms),
memmap.js's place of the live
map (the Quests tab or the Memory tab), debugui.js's Code at EIP,
graph.js's drawing (started and stopped), coverage.js's tree. Quests and
Events follow `tab`. `showTab` only sets state (and shows the panel, the
keys and the hash); a view that throws does not stop the others.

A view whose state lives in a controller object (`QUESTS`, `MEV`, `RB`) keeps
it there: the controller computes what the tab shows (the quests' cards,
`MEV.view` with the table's rows) and calls its `changed()`, which bumps
`rev` and draws at once (`flushSync`: a test or a handler reads the DOM
right after `MEV.render()` or an answer); the component reads it through
`useSyncExternalStore(QUESTS.subscribe, () => QUESTS.rev)`. Quests
redraws only when what it shows differs from what was drawn
(`QUESTS.look()`), the Events table only when the log or a filter changed
(as before). Both follow the store's `tab` (`state.subscribe(..., ["tab"])`)
instead of being told by `showTab`.

A component reads the store with `useStore(key)` (`ui.jsx`:
`useSyncExternalStore` over `state.subscribe(fn, [key])` and
`state.get(key)`), so it renders again only when that key changes: the tab
bar on `tab` and `compactTabs`, Settings on `tab`, `compactTabs` and
`prefSpeed`. Nothing per instruction writes the store and `machine`
changes at most once per drawn frame, so the stepper's hot path never
reaches React. The canvases (the screen, the memory grid and map, the
Calls chart) stay canvases drawn from their modules.

React (`react`, `react-dom` 19.2.9) comes from npm through
`package-lock.json` into the bundle, production build, no CDN; it adds
no global (the misc suite's `globals` case). ESLint runs
`eslint-plugin-react-hooks` (rules of hooks, exhaustive deps and the
React Compiler's checks) on the `*.jsx` files.

### Boot time

`bench_boot.py` loads two or more built sites in turn (a new browser
context per load, `?speed=full`) and times page load to "Hello, World!"
and to "Still alive" on the VGA screen, for hello and the minified
Linux. It prints the median, quartiles and range per site and kernel,
each against the first site, and fails when one is more than `--limit`
(5%) slower. `--cpu` adds the renderer's CPU time (task and script) to
each mark, which varies less than the wall time; a run during which
other processes used more than `--busy` percent of a core is left out.
Usage: `site/bench_boot.py --reps 10 --cpu base=DIR new=DIR`.

B1 (2026-12-26, d-claude): 110310dc6 booted 6.7 to 9.6% slower than
43308392f. Most of it was not the page's own work. With DevTools attached
(Playwright, so every test and benchmark) Chromium records the stack of
each Error made and each fetch started, and V8 collects the source
positions of every function on that stack. While app.bundle.js is
evaluated its top-level function is on the stack, so that is the whole
1.6 MB bundle parsed again: 36 to 39 ms (V8.CollectSourcePositions in
the bundle's v8.evaluateModule), plus ~7 ms for React's module function.
43308392f (classic scripts) paid ~3 ms there. Now app.js calls init()
from a microtask, after the evaluation, and build.mjs makes React's five
sentinel Errors as plain objects of Error's prototype with no stack
(REACT_SENTINELS). The misc suite's `eval_stack` case
(tests/browser/evalstack.py) checks it with a trace: 45.9 ms before,
0 ms after. Also, the first `toLocaleString` call costs 13 to 23 ms (ICU
starts up), so util.js's `num()` and `kib()` group whole numbers
themselves (test_numfmt.mjs checks the text against toLocaleString for
547,154 numbers).

Measured with uibench's emu.py (10 interleaved runs per site, the CI
site artifacts of 43308392f and 110310dc6 and a build of these changes
stamped as 110310dc6; d-claude with another agent's jobs running, runs
where others used a core or more left out), medians:

| kernel, mark | 43308392f | 110310dc6 | B1 |
| --- | --- | --- | --- |
| hello, Hello | 629 ms | 701 ms (+11.4%) | 650 ms (+3.3%) |
| hello, Still alive | 633 ms | 718 ms (+13.4%) | 675 ms (+6.6%) |
| minified Linux, Hello | 955 ms | 1074 ms (+12.4%) | 1000 ms (+4.6%) |
| minified Linux, Still alive | 966 ms | 1088 ms (+12.6%) | 1015 ms (+5.1%) |

On a quieter host, 20 runs of the boots alone: hello -0.5% / -0.5%,
minified Linux +3.5% / +3.3% against 43308392f. The step rates in the
same 10 runs: stepped minified Linux 3.62 / 3.76 M/s (110310dc6 / B1),
stepped Debian 5.89 / 5.91 M/s, Debian under the JIT 341 / 342 MIPS.
What is left for the minified Linux, from timings of the page's
functions (8 runs): a reverse checkpoint every 2,000,000 instructions
after the kernel entry (A3, ~6 ms that 43308392f did not take) and, at
the stop, the run's RAM and screen hashes (A3, ~5 ms) with more garbage
collection.

### UI interaction speed (bench_ui.py)

`bench_ui.py` clicks through the same actions on two or more built
sites, runs alternating, and compares each with the first: tab switches,
Events filter chips, a wheel zoom on the Calls timeline, opening the
Source panel from a file:line link and typing in the Source editor
(minified Linux after Run to start_kernel; real mouse and keyboard
input). It reports the renderer main thread's CPU time each action
causes and the time to the end of the next frame. `--redraw` times the
Calls zoom and redraw alone in a loop in the page, without the noise of
a measuring window. Measured on d-claude (R5, 2026-11-17, idle host),
43308392f (before R1-R4: classic scripts, no React) against 27c798f20
(after R4), the CI site artifacts of both, 12 alternating runs each:

| action | work 43308392f | work 27c798f20 | next frame 43308392f | next frame 27c798f20 |
| --- | --- | --- | --- | --- |
| tab switch (8 tabs) | 53.82 ms | 52.16 ms (-3.1%) | 31.6 ms | 32.0 ms (+1.2%) |
| Events filter chip | 14.52 ms | 11.53 ms (-20.6%) | 13.7 ms | 11.2 ms (-18.1%) |
| Calls zoom (window) | 4.78 ms | 4.95 ms (+3.6%) | | |
| Calls zoom + redraw (`--redraw`) | 1.775 ms | 1.764 ms (-0.6%) | | |
| Source panel open | 16.22 ms | 15.91 ms (-1.9%) | 17.4 ms | 17.2 ms (-1.1%) |
| typing, per key | 3.21 ms | 3.26 ms (+1.4%) | 11.9 ms | 12.0 ms (+0.8%) |

At A1's close (2026-11-22, idle host, 27c798f20 against 0d88212ed, 12
alternating runs; `--redraw` 12 runs):

| action | work 27c798f20 | work 0d88212ed | next frame 27c798f20 | next frame 0d88212ed |
| --- | --- | --- | --- | --- |
| tab switch (8 tabs) | 55.19 ms | 54.36 ms (-1.5%) | 34.4 ms | 33.9 ms (-1.4%) |
| Events filter chip | 11.88 ms | 11.56 ms (-2.7%) | 12.1 ms | 10.9 ms (-9.8%) |
| Calls zoom (window) | 4.77 ms | 4.12 ms (-13.5%) | | |
| Calls zoom + redraw (`--redraw`) | 1.749 ms | 1.651 ms (-5.6%) | | |
| Source panel open | 15.77 ms | 16.11 ms (+2.2%) | 17.6 ms | 17.4 ms (-1.4%) |
| typing, per key | 3.18 ms | 3.29 ms (+3.5%) | 12.4 ms | 12.2 ms (-1.6%) |

The chunks' own runs on a loaded host (Source panel open next frame
+9.1%, typing +5.8%, Events chip +6.0%) did not repeat on the idle one.

Measured again after A1 (2026-11-22, idle host, 24 alternating runs, a
run kept only while no other load ran on the host): the Source panel open
was +9.7% work on 72f7dc95b (14.72 / 16.15 ms; per run medians 14.50 /
15.92 ms, quartiles 14.24-14.79 / 15.67-16.38): the close-out's +2.2%
did not repeat. A CPU profile of the opens showed the
outline reading the file's lines again at every open (its cache was on
the panel's view, a new object per open): 2-3 ms of each open, in
27c798f20 too. fileLines (source.js) keeps the last file's lines per
DWARF version since e5a070703:

| action | work 27c798f20 | work e5a070703 | next frame 27c798f20 | next frame e5a070703 |
| --- | --- | --- | --- | --- |
| tab switch (8 tabs) | 49.96 ms | 50.06 ms (+0.2%) | 30.4 ms | 30.4 ms (+0.1%) |
| Events filter chip | 11.13 ms | 11.08 ms (-0.4%) | 9.8 ms | 10.1 ms (+2.8%) |
| Calls zoom (window) | 4.65 ms | 3.96 ms (-15.0%) | | |
| Calls zoom + redraw (`--redraw`, 24 runs) | 1.776 ms | 1.644 ms (-7.4%) | | |
| Source panel open | 14.55 ms | 12.68 ms (-12.9%) | 17.4 ms | 17.3 ms (-0.9%) |
| typing, per key | 3.16 ms | 3.18 ms (+0.6%) | 11.7 ms | 12.0 ms (+2.6%) |

An earlier run of the same 12 pairs gave tab -3.8% / +2.8%, chip -21.2% /
-18.3%, Source panel -1.4% / -0.3%, typing -0.8% / -0.8% and the windowed
zoom +5.3%: that number moves more between runs than between the builds
(run medians 3.6 to 6.4 ms on either), so `--redraw` times the same
handler and redraw without the window (+0.9% there, -0.6% here). The next
frame is counted in whole frames of 16.7 ms, so it differs only where an
action crosses a frame boundary more or less often. Run it on an idle
machine: a kernel build next to it made the windows meaningless.

## Kernels and RAM

Every kernel starts with 2 MB of RAM. The menu also has 4, 18 and 32 MB, and
`?mem=BYTES` asks for any multiple of 4 KiB (e.g. `?mem=1052672` for
1028 KiB). The boot header check warns when the kernel's
`pref_address + init_size` lies past the end of RAM.

## Layout

The top bar holds only the title and the tab bar, so every tab gets the
rest of the height (suite tabs). The run state lives in the menu toggle at
the bottom right of every tab (H1, below). The tabs are each an emoji
(aria-hidden) and its
name, kept in the URL hash (`#machine`, `#memory`, `#page/0x100000`,
`#debugger`, `#calls`, `#source`, `#snapshots`, `#settings`, `#about`; the
old names `#graph` and `#coverage`, and `?tab=` with any of them when the
URL has no hash, open Calls and Source). The emoji show what each tab
holds: 🖥️ Machine (the computer), 🗺️ Memory (the map of RAM), 🔢 Page (one
page's bytes and code), 🐞 Debugger, 📊 Calls (the call chart), 📝 Source,
💾 Snapshots (saved state), ⚙️ Settings, ℹ️ About. ⚙️, ℹ️, 🖥️ and 🗺️ carry
U+FE0F so they never fall back to a text glyph; suite tabs draws each one
on a canvas in the tab's font and in a serif stack and checks it comes out
as a colour emoji (also checked once in Firefox and WebKit):

- **Machine.** Opens first. The status line (which kernel runs with how
  much RAM), warnings about the bzImage, the VGA screen, the run controls
  (Pause, Continue, Step, speed, clock, count, the state line) and the boot
  counters; then what runs and how it boots: the kernel and RAM menus, a
  bzImage from disk, Symbols, C source (for an imported vmlinux), initrd,
  cmdline, offset, Boot, the loaded bzImage's header line, the deployed
  build. All of it was in the top bar once (1,003 px tall at 390 px). The
  VM keeps running while another tab is shown: its screen is hidden, not
  taken out of the page, so v86 keeps drawing into it; keys go to the VM
  only while the Machine tab is shown (Alt+Left/Right go to the jump
  history until the screen is clicked again).
  `?kernel=`, `?mem=`, `?speed=`, `?cmdline=` work as before, and a
  bzImage or symbol file dropped on the page loads from any tab. The URL
  follows the kernel that boots (a Kernel menu pick, a Switch, a replay:
  `?kernel=` and `?mem=`), so a reload boots it again; a bzImage from disk
  is not kept after a reload, and the page then says which kernel it
  booted instead (A3p). `?cmdline=` is there only while it is the line of the
  kernel that runs (a replay's, the URL's own, or one typed for another
  kernel and carried along), and Back keeps the query of the machine that
  runs (A3za, suite bmapply's dl_urlline). A Replay whose kernel cannot be
  fetched, or is overtaken by another kernel picked, puts back the URL and
  the controls it had set, and no later boot replays it (dl_replaylost).
  A3zb: a Replay sets them once its kernel's files are fetched, right before
  its boot, so while they are fetched the menus and the URL are still the
  running machine's; a bookmark's Go or a link to a place in that machine
  meanwhile cancels the Replay, and the run's status says so (dl_replaygo);
  another kernel picked after its files came and before its boot boots with
  the settings of before (dl_replaylate). A3zc: a snapshot's Restore cancels
  it too (dl_replayrestore). A3zd: so does every control that boots a
  machine meanwhile: a snapshot's or a bookmark's Switch, a kernel picked in
  the Kernel menu (the Replay's own too), a bzImage from disk, and any other
  boot (an initrd picked, Enter in the command line); a RAM picked boots
  nothing and the Replay goes on at its run's RAM, and a run file replayed
  meanwhile is the replay that runs (dl_replayswitch). The bookmark list's note that the machine is at
  a bookmark ("At ...") goes once another machine runs or a snapshot is
  restored (dl_replaynote), and the From disk field names its file only
  while that file is the kernel (dl_diskname).

- **Memory.** The region bars and one square per 4 KiB page of guest RAM,
  coloured by region (IVT/BDA/EBDA, real-mode setup and command line, VGA
  window, BIOS ROMs, 32-bit kernel image, `init_size`, free RAM) and, when
  `kernels/<name>/symbols.json` exists, by ELF section of the kernel (text,
  rodata, data, bss, brk). "Scan memory" reads all of RAM with
  `emulator.read_memory()`: filled squares hold data, hollow ones are all
  zero, a dot marks pages that changed between the last two scans. The
  page keeps one copy of RAM as the latest scan saw it and updates it in
  place, copying only the pages that changed (two copies of Debian's 64
  MiB took 128 MiB, and each scan made another 64 MiB of garbage). The
  hover line names the page, its region, its first symbol and how many
  more there are. Clicking a page opens it in the Page tab.
- **Page.** One listing of the page in address order, like `objdump -d`
  mixed with `hexdump -C`: where `disasm.json` has an instruction, a line
  `address bytes instruction symbol+offset`; everywhere else hex rows of
  16, 8 or 4 bytes (whichever fits the width), repeated rows collapsed to
  `*`; each symbol start is a `name:` header with its size and section.
  Bytes that changed since the last memory scan are yellow (the page
  scans at every stop, every few frames while the CPU runs and on Scan,
  so they show while it runs), instructions whose bytes differ from the
  build are yellow lines that say why (below), and the next instruction is
  boxed while the CPU is paused or stepping. Memory operands are named
  from the DWARF (see "Memory operands"). Above the listing, a compact
  index of the page's symbols (the only symbol list) scrolls to each one.
  "live" re-reads the page every 500 ms.
- **Fast-forward.** With a symbol map (built-in or imported), every boot
  first runs to the kernel's real link entry (`startup_32`, else `_text`:
  0x100000 for the minified Linux, 0x1000000 for Debian) and stops exactly
  there, then continues at the selected speed. The first 2 million
  instructions (SeaBIOS, about 1.4 M) are stepped as before: v86 0.5.471
  cannot restore a snapshot taken while SeaBIOS is setting up PCI
  (pci.js set_state). After that v86's own `main_loop()` (the JIT) runs in
  slices of 20 million instructions, measured with v86's instruction
  counter (wasm memory offset 664; the JIT adds each block's instruction
  count when it leaves the block, the interpreter counts single
  instructions); each slice starts with an in-memory `save_state()`.
  After every `main_loop()` call (about 100,000 instructions) the page
  checks whether EIP is inside the target's code section; when it is, the
  slice's snapshot is restored and the stepper steps exactly to the
  target. The virtual clock follows the instruction counter during JIT
  slices, so timers fire at the same instruction counts. The stepper's
  count and the clock go back to the slice start before `restore_state()`,
  because v86 sets the TSC offset from the clock it reads there (D1). Until
  then they were put back after it, and the guest's TSC lagged the clock by
  however far the JIT had run past the slice start: Debian 1,420,143,700
  ticks (1.42 s, the 14.2 M instructions past it) in Chromium, and a
  varying number of 100,000-instruction chunks in Firefox and WebKit (D0
  saw those runs reach the entry with v86's counter off by multiples of
  about 100,008 and differ in RAM later). Debian 6.1:
  2,320,848,980 instructions to `startup_32` in about 16 s instead of
  214 s stepped, and stepping all of it gives exactly the same count, so
  v86's counter is exact over this span; from there `start_kernel`
  is 62,512 instructions, the same whether stepped or run with the JIT
  and a breakpoint. The minified Linux reaches its entry within the
  stepped part, so its counts do not change. Counts of fast-forwarded
  instructions come from v86's counter; unique EIPs and the timeline
  cover only stepped code (the decompressor run by the JIT is not in
  them). Run to in the Debugger uses the same machinery for kernel code:
  fast-forward to the entry when the kernel has not run yet, then a
  software breakpoint (HLT bytes over the target's first instruction,
  put back when the CPU stops on one; a guest that reads its own code
  there would see them. v86's HLT with interrupts enabled handles a due
  interrupt at once and the handler returns to the next byte, so with a
  single HLT the CPU ran on in the middle of the instruction: Run to
  kernel_execve in the -O0 minified Linux oopsed. The CPU now halts on
  the next HLT and EIP is set back to the target). The
  HLT goes in only once the target holds the build's instruction bytes
  (disasm.json); until then the page steps, stopping at the target. The
  minified Linux's vmlinux runs at 0x100000, where v86 loads its bzImage,
  and its boot code copies the payload into place (a `rep movs` 155
  instructions after the entry): a HLT written at the entry landed in the
  payload, and Run to rest_init ended halted in exc_page_fault after
  72,644 instructions (test_wp_bit's expected fault was no longer fixed
  up). Kernels without disasm.json (the Debian sample, whose vmlinux runs
  at 0x1000000) get the breakpoint right away.
  `?fastforward=0` turns all of it off.
- **Debian sample kernel.** The third kernel in the menu is Debian
  bookworm's `linux-image-6.1.0-50-686` 6.1.176-1 (non-PAE 686; packages,
  hashes and licence in THIRD_PARTY.md), with symbols from its -dbg
  package. The workflow downloads both packages from snapshot.debian.org
  (deb.debian.org as fallback), keeps them in the Actions cache, and runs
  `gen-symbols.py --trim` on the -dbg vmlinux: 48,165 symbols (all code
  and global data with a size, weak definitions such as
  `pgtable_cache_init` included; local data objects and export/tracing
  bookkeeping dropped), 5,201,697 bytes, 781,424 gzipped (117,560
  symbols, 13 MB, 1.6 MB gzipped untrimmed). `gen-dwarf.js` turns the
  same vmlinux's DWARF into `dwarf/` (see Debug info below), and
  `gen-src.js` ships the C source files that DWARF names (`src/`, see C
  source below). No disasm.json: the listing is disassembled live (below). Its `meta.json` gives the label
  "Debian 6.1 686 (no initrd: ends in a root-fs panic)", the command line
  `nokaslr console=tty0 cryptomgr.notests` and 64 MB of RAM (32 MB does
  not boot: it stays at the SeaBIOS banner). At full speed it prints its
  boot log and stops itself at "VFS: Unable to mount root fs on
  unknown-block(0,0)" after about 13 s. bullseye's 5.10.0-30-686 also
  works; `test_distro_symbols.py --version` checks either.
- **Debian sample with its initramfs.** The fourth entry, "Debian 6.1 686
  with its initramfs (BusyBox shell)", is the same bzImage and symbols
  with Debian's own initramfs: `gen-debian-initrd.sh` runs initramfs-tools'
  `mkinitramfs` in an i386 `debian:bookworm-slim` container (a workflow
  job of its own, cached by the script's hash and the kernel package's
  hash) with the kernel package and initramfs-tools, busybox, klibc,
  kmod and udev from the same snapshot.debian.org date, gzip and no
  kernel modules (MODULES=list; v86 has no disk here). The result is
  5.4 MB (Debian's default MODULES=most gives 25.7 MB, which the kernel
  cannot unpack in 128 MB: "No working init found"). The command line
  `nokaslr console=tty0 cryptomgr.notests break` stops Debian's init at
  the premount break, so it drops to the `(initramfs)` BusyBox prompt,
  which takes keyboard input in the screen. At full JIT speed (no count)
  that takes about 40 s from the page load on this machine; 96 and 128 MB
  of RAM both work (the entry uses 128 MB). The packages its files come
  from are listed in `kernels/debian-6.1-686-initrd/packages.txt` and
  THIRD_PARTY.md.
- **Generators in the browser** (plan E1). An imported vmlinux (offset
  auto) gets the files CI makes for the kernels in the list, made in the
  page: `genimport.js` hands the File to `genworker.js` (a Worker), which
  runs `kgen.js`, the generators CI runs too (`gen-dwarf.js` and
  `gen-src.js` are its command lines; `gen-symbols.py` and `gen-disasm.py`
  are ported line for line), with `llvm-nm -nS` and `llvm-objdump -d` of
  the page's `clang/clang.wasm` (E0a) on `wasi.js`: `symbols.json`
  (`--trim` above 20,000 symbols, as CI does for Debian), `disasm.json`
  (code up to 8 MiB; Debian has none, as shipped), `dwarf/` (line shards,
  `files.json`, `types.json`, locals, function facts, CFI shards) and, when
  the source tree is picked, `src/`. The kernel then switches to them
  as if shipped (`kfetch()` serves them to `dbginfo.js` and `source.js`),
  and IndexedDB keeps them for the bzImage, so a reload has them all.
  Measured on d-claude (i7-6700): the minified Linux -O0 in 1.8-2.9 s,
  Debian's 313 MB -dbg vmlinux in 55-77 s (DWARF 48 s Chromium, 67 s
  Firefox, 63 s WebKit; peak browser RSS 3.0-4.8 GB). `test_gen_worker.py`
  (gen-worker job): from the ELFs CI's generators read, every shipped
  kernel's files made in Chromium, Firefox and WebKit equal the site's
  byte for byte, with gzip as the one stated normalisation (`.gz` compared
  unpacked, the gzipped byte counts in the two index.json set to 0: zlib
  in Node and CompressionStream write other bytes for the same data, and
  so do Node 20 and 22). Suite genimport: the import, the coverage tree
  of a counted boot, the picked tree as `src/`, the reload, an offset by
  hand (nothing made) and a missing clang.wasm (the reason; DWARF read as
  needed).
- **Imported symbols.** "Symbols" next to "From disk" takes a
  `System.map` (`nm -n` text: hex address, type letter, name) or an
  unstripped `vmlinux` (ELF32: section headers, `.symtab`/`.strtab` and
  the PT_LOAD program headers are parsed in the browser, as
  `gen-symbols.py` does). They replace the kernel's `symbols.json` for
  everything that uses symbols (grid colours, Page symbol index, Debugger
  current/previous symbol, Calls, panic detection) and the kernel reboots.
  A System.map has no sizes: a symbol runs to the next one, capped at the
  end of its section; sections come from the type letters (T/t text, R/r
  rodata, D/d data, B/b bss; a weak definition W/V takes the section its
  address is in, else text for W and data for V) and the markers `_text`/`_etext`,
  `__start_rodata`, `_sdata`/`_edata`, `__bss_start`/`__bss_stop`,
  `__brk_base`/`__brk_limit`. Physical = virtual - offset; "auto" takes the
  ELF's PT_LOAD, or for a System.map puts `_text` at 0x100000 (where v86
  loads the 32-bit kernel; this is the detected offset shown, as a
  System.map has no bytes to match), else vaddr - 0xC0000000 for addresses
  above the i386 PAGE_OFFSET, else identity; a hex offset can be typed.
  Until the data files below are made, there is no disasm.json or shipped
  C source for imported symbols: the listing is disassembled live from
  guest memory (below). An ELF is read
  in File slices (headers, `.symtab`, `.strtab`), never whole; its DWARF,
  if any, gives file:line (Debug info below). A System.map or a vmlinux
  without `.debug_info` says that it has no line information. The map is remembered in localStorage
  per bzImage (SHA-256 of the image) when it fits; "forget symbols" drops
  it. A bzImage and a System.map dropped on the page together are loaded
  and booted. A file that is neither gives an error and the previous
  symbols stay. With imported symbols the bzImage's relocation stub, which
  runs at the addresses vmlinux code will occupy, is named after those
  vmlinux symbols (there is no build to compare its bytes with), so the
  call stacks in the Calls tab are one or two levels deeper at the start.
- **initrd and cmdline.** "initrd" passes a file to v86 as
  `initrd: {buffer}`, "cmdline" as `cmdline` (empty for the kernels on
  this page; remembered per bzImage SHA-256; `?cmdline=` sets it). v86
  0.5.471 always puts the initrd at 64 MiB (`INITRD_ADDRESS = 64 << 20` in
  src/kernel.js) and writes ramdisk_image/ramdisk_size into the header, so
  RAM must be larger than 64 MiB plus its size: loading one selects the
  smallest RAM size that fits (the menu goes to 64, 96, 128, 256 and 512 MB),
  the header check reports an error when it does not fit and a warning
  when it lies above the kernel's initrd_addr_max, and the memory map and
  grid show the initrd as its own region. hello and the minified Linux
  ignore a bootloader initrd (the minified Linux only unpacks its
  built-in initramfs); the page says so for those two. For other kernels
  it says which kernel the initrd is for and warns when that is not the
  loaded one: it skips the uncompressed early cpio (CPU microcode) Debian
  puts first, recognises gzip, zstd, xz, lz4, lzma and bzip2 by their
  magic, and for plain or gzip cpio (DecompressionStream) reads the
  releases under `lib/modules/` and the ELF class of `bin/busybox` or
  `sbin/udevadm`; otherwise it takes the release from the file name
  (`initrd.img-6.12.111+deb13-amd64`: 64-bit). It compares that with the
  release in the bzImage header's kernel_version string, e.g. "Warning:
  this initrd is for 6.12.111+deb13-amd64 (64-bit) (from its file name;
  zstd is not decoded here); the kernel is 6.1.0-50-686 (32-bit): it
  cannot run its programs." `?count=0` turns off the background count,
  for distro kernels at full speed.

  Tested with Alpine Linux 3.20 x86 netboot (not committed):
  `https://dl-cdn.alpinelinux.org/alpine/v3.20/releases/x86/netboot/vmlinuz-lts`
  (SHA-256 `ce1f6dad86646efaa980fed238c7ed7e4189fd90c30f99a3788df9c9429cc5c9`,
  7,729,664 bytes, Linux 6.6.134) and `initramfs-lts` (SHA-256
  `894bb68e7e9148149d2f729bec893ce9279b6e653198c62a6361107c2c5c798b`,
  21,751,929 bytes) at 96 MB with `console=tty0`: the kernel log is on
  the VGA console after about 5 s at full speed, then the kernel stops
  in `apic_intr_mode_init` / `setup_IO_APIC` (v86's APIC); with
  `nolapic noapic` it gets to the NMI self-test (`test_nmi_ipi`) and
  hangs there after about 25 s of kernel time. `MKB_THIRD_PARTY=dir`
  runs this case in `test_browser.py`. The same directory has
  `System.map-6.6.134-0-lts` (SHA-256
  `525d25b83b31cf71d6ea5b22fdaf815bbe34009a0e5d71ee9bfbeffdb2a23867`) for
  the symbol import.
- **Live disassembly.** Where there is no disasm.json (imported symbols,
  kernels from disk, the Debian sample, BIOS and setup code) the Page
  listing and the Debugger's code window disassemble guest memory in the
  browser with iced-x86 1.21.0 (MIT; fetched by `fetch-v86.sh` into
  `iced/`, SHA-256 checked, loaded only when needed; its npm build is
  for Node, so `livedis.js` runs it with a small `require()` shim and
  instantiates the wasm asynchronously). AT&T syntax with size suffixes,
  like llvm-objdump. Decoding starts at the containing code symbol's first
  byte so instruction boundaries are right; text outside any symbol
  starts at the page start and its first lines are marked as maybe
  misaligned. Code below the kernel entry, or while the CPU is in real
  mode, decodes as 16-bit; the listing says which. "live decode" in the
  Page tab uses it for our kernels too (it shows what runs, including
  code that differs from the build); on the minified Linux's start_kernel
  all 29 instructions agree with disasm.json up to number formatting. On
  Debian the first instruction of a function is the ftrace call the
  kernel patched into a 5-byte NOP at boot; the live listing shows the
  NOP, llvm-objdump on the -dbg vmlinux the call.
- **Branch targets.** A direct call, jmp or jcc names its target as
  llvm-objdump does (`calll 0xC10596E0 <__fentry__>`,
  `jae 0xC1D8D012 <hyperv_init+0x304>`) in every listing: disasm.json
  has llvm-objdump's names, and the live decoder adds them from the
  symbols (the smallest sized symbol holding the target, or a sizeless
  one exactly there: asmnames.js `asmTargetName`), so the Debian sample
  and every import get them too. Targets outside every symbol (the
  BIOS, setup code) and real-mode code (segment-relative) get none.
  The name opens the target in the Page tab when clicked; its tooltip,
  made when hovered, is the target's address, inline chain and the
  callee's function facts (prototype, defined at, frame), the same text
  as every other symbol tooltip (`dbgTitle`). One render path
  (vars.js `insnHtml`) for both listings and both text sources.
- **Debug info.** file:line and the inlined-at chain of any address come
  from the kernel's DWARF (`dwarf.js`, one decoder and one lookup for
  everything below). Shipped kernels have `kernels/<name>/dwarf/`, made in
  CI by `gen-dwarf.js` from a -g ELF: every compile unit's line program
  and its function and inlined-call address ranges (with the call
  site's file:line), merged into one table, cut into shards of 64 KiB of
  physical address space (`<hex>.bin`, LEB128, its own string table) plus
  `index.json`. The page fetches a shard the first time it needs an
  address in it. Line rows count only inside their compile unit's address
  ranges, as in llvm-symbolizer, so padding between objects has no line.
  An imported unstripped vmlinux is read by `dwarfworker.js` (a Worker,
  File slices only): the ELF headers and the small `.debug_*` sections
  first, then the one compile unit covering an address (found through
  `.debug_aranges`, or each unit's root DIE where there is none, as with
  clang) and its line program. DWARF 2 to 5 with GCC's forms (strp,
  line_strp, ref4, implicit_const, sec_offset, `.debug_ranges`) and
  clang's (strx1-4, addrx, rnglistx, loclistx, ref_addr and the
  str_offsets/addr/rnglists bases); `.rel.debug_*` is ignored (a vmlinux is
  ET_EXEC). Decoded units are kept in IndexedDB per bzImage, so after a
  reload the addresses decoded before still answer; others ask for the
  file again. Paths are shown relative to the kernel tree (without
  DW_AT_comp_dir, or Debian's prefix-mapped build directory).
  Where it shows: the Debugger's "source" rows (the C line at EIP, then
  "inlined into F at file:line" per level), the "call stack" row (unwound
  at a pause, see Backtraces below, with the frames the stepper
  reconstructed as the fallback; each at its instruction: EIP for the
  top, the call for the others; the title has the whole chain), the titles of "previous" and "path", the
  C lines of both listings, and in the Calls tab the hover text and the
  detail of a timeline frame ("called from" and "entry", each with its
  chain) and the title of a call-tree name. "no line information" is
  said where the line table has no line (padding, assembly without -g,
  line 0); "reading DWARF…" while a shard or unit loads. Wherever a C
  location or line is shown on the page (both listings, the Debugger's
  source rows, the source panel, the call stack, the Calls detail), the
  file:line or line number has one colour and the C text another: one
  class pair, `.srcloc` and `.srctext` (tokens `--src-loc` and
  `--src-text`, light and dark). Hover titles are plain text drawn by the
  browser and cannot be coloured. Every file:line shown outside the Source panel
  is a link to it (one helper, `source.js` srcLinkEl and srcLinkHtml):
  the state line (paused: the function and line at EIP; its text is cut
  with an ellipsis on a narrow screen, the link stays whole), the Run to
  status and its copy in the "VM paused" overlay on the screen, the source row and its inline
  chain, the call stack, the Code at EIP and Page listing C lines, the
  locals' frame headers, the function facts (defined at, starts at) in
  the Debugger, Source and Calls tabs, a watch's or hovered byte's
  "defined at", and the Calls detail. It opens the panel at that line,
  picked, outlined and scrolled into view: in the function around the
  link's address when that line is in its inline chain (the call site of
  an inlined call opens the caller), else the whole file; an imported
  vmlinux has no file list, so a declaration opens in its function. A
  file without text opens too and says why. Links are buttons: Tab,
  Enter or Space (handled before v86, which takes every key on the page
  for the VM), Escape closes the panel and gives the focus back, and the
  focus stays on a link when its view is drawn again. Hover titles are
  browser text and hold no links. Sizes: minified
  Linux 79,141 bytes in 2 shards (42,859 gzipped), hello 105 bytes, Debian
  9,618,203 bytes in 153 shards (4.8 MB gzipped, about 32 KB per shard;
  1,081,481 line rows, 465,287 function and inlined-call ranges;
  `gen-dwarf.js` takes about 11 s and 0.8 GB). `test_dwarf.py` compares a
  generated directory with `llvm-symbolizer --inlines --functions=short`
  at random code addresses (half inside functions, half anywhere): the
  workflow fails on any difference (local runs: minified 19,696/19,696,
  Debian 49,999/49,999).
- **Backtraces (call frame information).** At a pause the Debugger's
  "call stack" is unwound from the registers and the stack (unwind.js,
  one evaluator for every kernel). `gen-dwarf.js` writes the -g ELF's
  `.debug_frame` (or `.eh_frame`) as `dwarf/cfi-<hex>.bin`, the FDEs of
  each 64 KiB with their CIEs and their CFA programs as bytes, fetched
  when a backtrace passes there; an imported vmlinux's is parsed whole by
  the Worker (2 MB for Debian) and kept in IndexedDB. Each frame is found
  by one method and labelled with it: EIP (the registers), CFI (the CFA
  rule and saved registers of the function inside it: DW_CFA_def_cfa*,
  offset, restore, remember/restore_state, register, val_offset,
  expression rules through a DWARF expression evaluator, e.g. GCC's
  realigned-stack `DW_OP_breg5 EBP-4, DW_OP_deref`), pt_regs (where the
  return address is in assembly entry code that called C with ESP at its
  saved registers, i.e. interrupts, exceptions and `int $0x80`: the
  interrupted EIP, ESP and registers come from pt_regs and unwinding goes
  on there; from user mode the last frame is "user space"), entry ESP
  (assembly without CFI whose call the stepper recorded: the return
  address at that ESP), EBP chain (the frame-pointer chain, Debian is
  built with frame pointers; a function without a frame of its own may be
  missing) and recorded (where unwinding stops, the frames below come
  from the stack the stepper recorded, the ESP heuristic). A
  stack switch (IRQ stacks) is allowed, a CFA that goes down on the same
  8 KiB stack stops the unwind; `ret_from_fork` and `startup_32` end it.
  The row's text (as `llvm-dwarfdump` prints it), the CFA and the reason
  for a fallback are in each frame's title; the note after the frames
  says where and why unwinding ended. Caller frames are at their call
  instruction (return address - 1 without a disassembly). Callee-saved
  registers without a rule keep their value, EAX/ECX/EDX are unknown in
  callers. Sizes: minified Linux 9,429 bytes in 2 shards (3,438
  gzipped), hello 23 bytes, Debian 1,511,034 bytes in 153 shards (389,638
  gzipped, 44,711 FDEs, 2,138 CIEs).
- **Variables.** Global and static variables (static locals too) with
  their DWARF types: `gen-dwarf.js` also writes `dwarf/types.json` (dwarf.js
  `DwarfTypes`). Every variable whose location is a fixed address
  (DW_OP_addr or DW_OP_addrx, optionally + DW_OP_plus_uconst) inside the
  loaded image, with its physical address, size, section and whether it is
  external, per-CPU (in `.data..percpu`) or a static local (with its
  function where DWARF names it); and only the types those variables reach,
  each kept once: GCC repeats every type in every compile unit, so named
  structs, unions and enums are keyed by name, size and declaring
  file:line, the rest by structure. A declaration points to the definition
  of the same name. GCC's `long unsigned int` and friends print the way C
  and gdb write them. Debian: 28,757 variables, 16,026 types, 2,411,771
  bytes (592,275 gzipped), 29 s in `gen-dwarf.js`; minified Linux: 134
  variables, 421 types, 29,033 bytes; hello has no C variables. The page
  fetches `types.json` the first time it is needed (the Variables panel,
  a hover in a hex row, the listing of a page with data symbols). For an
  imported vmlinux a second Worker reads every compile unit once (a
  vmlinux has no name index; the first Worker keeps answering file:line
  meanwhile) and builds the same data, kept in IndexedDB per bzImage.
  Where it shows: the Debugger's Variables section (watch expressions:
  `name`, `Function::name`, `file.c::name`, then `.member`, `->member`, `[index]`, a
  leading `*`; structs and arrays open on a tap, at most 64 elements at a
  time; enums by name, char arrays and `char *` as strings, bit fields,
  pointers with what they point at and a tap opens the Page tab there; a
  per-CPU variable shows CPU 0's copy once `__per_cpu_offset[0]` is set,
  else says it shows the template; variables in `.init.*` say they are
  freed after boot; the list is remembered per kernel in this browser),
  the Page listing (pointing at or tapping a byte of a hex row names the
  variable and member path, e.g. `init_task.comm[3]`, its type and value,
  other members of a union at the same bytes, padding and bit fields; a
  tap offers "Watch" for the path) and the label line of each data
  symbol, which carries its type. Values are read from guest RAM when
  drawn. Where each variable is defined: `types.json` (format 2) also
  carries DW_AT_decl_file and DW_AT_decl_line of every variable, each
  attribute through the declaration or abstract origin when the
  definition leaves it out (as gdb reads them; GCC leaves out of a
  definition what its declaration already says); the paths are listed
  once (`files`), each variable adds a file index and a line. The import
  Worker builds the same. A watch says "defined at file:line", a button
  that opens the Source panel at that line (`gen-src.js` also ships the
  files that only hold data, such as init/init_task.c; generated ones
  say they were made during the build); the hovered or tapped byte's text
  in the Page listing and the tooltip of every memory operand the
  listings name (A1) say it too. When several units define a variable at
  its address (a `__weak` definition and the one the linker kept; DWARF
  does not say which is which) all of them are listed. For a name
  several variables share (Debian: 580 names, `__func__` 1,360 times,
  `_acpi_module_name` 107) the watch's note lists the other definitions
  with their file:line and address (20 at most, then how many more), and
  `file.c::name` (also gdb's `'file.c'::name`) picks the one defined in
  that file, by path or unique suffix (`acpica/utglobal.c::name`); a file
  no definition names, or a suffix several files end with, is refused
  with the list, like the Source panel's file:line. `test_dwarf.py --vars
  N` (`gen-dwarf.js --vars`, the page's `dwVarDecls`/`dwVarsPick`) checks
  N variables, half of them sharing their name: gdb's symbol at the
  variable's address (global, file static, or a static local in its
  function's block) is declared at a file:line the page lists, else
  llvm-dwarfdump --name's DIEs at that address name the same places;
  gdb's `&'file.c'::name` is the address the page picks for the path and
  for its shortest unique suffix; an unknown and an ambiguous file are
  refused (Debian 2,000 sampled in CI, minified all 134). Sizes:
  Debian's `types.json` grows by 348,832 bytes (98,169 gzipped; 152
  variables have more than one definition at their address), the
  minified Linux's by 2,478 (817 gzipped); the C source adds the files
  only variables name: 49 for Debian (484,295 bytes gzipped; 17 more are
  made by the build and say so), 7 for the minified Linux (1,811).
  `test_dwarf.py --types N` checks N random bytes inside variables:
  gdb on the -g ELF must evaluate the path the page names to an lvalue
  holding the byte, with the same type (as `whatis` prints it) and size,
  and the variable's type and size must match too; variables gdb cannot
  find by name (statics of inner blocks or of functions that only exist
  inlined, several statics of one name) are checked by the ELF symbol at
  their address instead (local runs: minified 3,000/3,000, Debian
  8,263/8,263 plus 1,737 by ELF symbol).
  clang (the editable Debian, plan E6) adds three things GCC does not:
  a static local's ELF symbol is `function.name`, the next ones of that
  name in the function (one per inner block: WARN_ONCE's `__msg`,
  `_rs`) `function.name.N`, which gdb prints as `function..msg` and
  whose `Function::name` finds the first; a global that only ever holds
  two values is kept in one byte (LLVM GlobalOpt), its location
  `DW_OP_addrx, DW_OP_deref_size 1, DW_OP_lit0, DW_OP_not, DW_OP_mul,
  DW_OP_lit1, DW_OP_plus, DW_OP_stack_value` (the value: 1 - the byte):
  `types.json` keeps it with flag 8, its size the bytes kept, and
  `shrunk` [address, k, c], and the Variables panel shows byte * k + c;
  a struct split into members at addresses of their own
  (`__futex_data.0`, `.1`: `DW_OP_addrx, DW_OP_piece 4, ...`) is one
  entry per piece (flag 16, `pieces` [address, offset]), named with the
  member path, not watched (it says why). Before, `types.json` lacked
  them (940 shrunk globals, 72 pieces) and memory operands at them had
  no name. The checks read
  `DW_OP_addrx` through the unit's `.debug_addr` and accept a name the
  ELF symbol at the address confirms; on the clang Debian (d-claude, the
  -g vmlinux built as CI does): `--types 4000` 3,768/3,768 plus 232 by
  ELF symbol (105 in shrunk globals), `--operands 4000` 4,000/4,000,
  `--vars 2000` 0 problems; in the debian-clang job with 2,000 each.
- **Parameters and locals.** At a pause, every frame the call stack
  unwound gets the parameters and local variables the DWARF has at its
  address (EIP, or a caller's call instruction), in the Debugger's
  "Parameters and locals" section: per frame its inlined calls (innermost
  first) and then the function, like gdb's backtrace, each with the
  variables of the lexical blocks around that address. `gen-dwarf.js`
  writes `dwarf/locals-<hex>.json.gz` per 64 KiB of code (dwarf.js
  `dwarfScopeGroups`): one group per function with its scopes (function,
  lexical blocks, inlined calls; address ranges), each variable's name,
  type (an id of `types.json`, which now also holds the types of
  parameters and locals) and location (a DWARF expression, a location
  list, a constant, or none). The scope rules are gdb's: a lexical block
  without code gives its variables to the block around it, and a
  function, inlined call or block with an abstract origin also has the
  origin's parameters and variables none of its own children refers to
  (optimized out there; clang's blocks without DW_AT_abstract_origin
  match the origin's by position, as gdb does). Values are read from that
  frame's registers and stack (unwind.js `dwLocation`, sharing the DWARF
  expression evaluator with the unwinder): a register, memory at an
  offset of the frame base (DW_OP_call_frame_cfa is the CFA from the call
  frame information; clang's DW_OP_reg4 ESP is ESP's value), a computed
  value (DW_OP_stack_value), a constant (DW_AT_const_value,
  DW_OP_implicit_value) or pieces of these, shown with the Variables
  panel's rows (structs, arrays, pointers); the location follows each
  value. Not shown as values, each with the reason: no location
  (optimized out), no entry in the location list at that address, a
  caller's EAX/ECX/EDX (not saved across calls), a value only described
  at the function's entry (DW_OP_entry_value; with -mregparm=3 the first
  three arguments arrive in EAX, EDX and ECX: gdb finds some of these
  through the caller's call-site information, the page does not),
  implicit pointers, frames below where unwinding stopped. Sizes: Debian
  41,582 functions, 1,029,770 variables, 87,534,189 bytes of JSON in 153
  shards, 16,006,242 gzipped (largest 669,648), only the shards of the
  frames shown are fetched; minified Linux 439 functions, 8,022
  variables, 84,344 bytes in 2 shards; hello 208 bytes. `types.json`
  grew with the local types: Debian 2,411,771 -> 3,415,202 bytes
  (592,275 -> 869,215 gzipped, 30,992 types), minified 29,033 -> 34,443.
  An imported vmlinux: the Worker that reads the variables (every unit,
  now with their locals' types) stays and decodes a compile unit's
  scopes when a frame is in it; they are kept in IndexedDB like the
  units. `test_dwarf.py --locals N` checks N random addresses inside
  functions against gdb's `info scope` on the -g ELF: the same parameters
  and locals for the innermost frame, each with the same kind of
  location there (none, which register, a constant, pieces, other;
  local runs: minified 4,669/4,669 and 4,692/4,692, Debian 4,810/4,810;
  labels, types and enumerators gdb also lists are left out, and
  addresses where gdb's own `info scope` fails).
- **Memory operands.** Every listing (the Page tab's merged hex and asm,
  the Debugger) names the memory operands it can after the instruction,
  in one colour, with a tooltip saying what the name is (asmnames.js
  `asmOperandNames`, one helper for both listings and for
  `gen-dwarf.js --operands`): `movl 0xc011c028, %eax <lpj_fine>`,
  `movw $0x720, -0x3fee3e00 <vc0.vc_video_erase_char>`,
  `movl %fs:0xC1E5E6E0, %eax <__stack_chk_guard>` (a per-CPU variable:
  %fs selects this CPU's copy, the name is the template's),
  `movl (%esp), %eax <type>`, `leal -0x1C(%ebp), %eax <&command_line>`.
  Absolute addresses get the variable and member path there (the
  Variables panel's `dwWhere`), else the ELF symbol (`<sym+0x10>`). A
  stack slot (`disp(%esp)`, `disp(%ebp)`) is named without registers:
  the base register gets a made-up value, the CFA follows from it where
  the CFI row there defines the CFA with that register, and a parameter
  or local whose location there is memory at that address
  (DW_OP_fbreg through the frame base, DW_OP_breg4/5) is named, with the
  member path inside it. At a pause the instruction at EIP is computed
  from the registers (any base and index), and stack slots of EIP's
  function get their real address in the tooltip. A variable's address
  plus registers (`-0x3fef0fa0(,%edx,4)`) is named after the variable at
  the displacement with the registers after it (`<vector_irq[0]+%edx*4>`); a
  `lea` names the address (`<&x>`). Not named: an offset through a
  pointer register (the register's type is not known), callers' stack
  slots, real-mode code (segment-relative), and anything with no
  variable or symbol there (spill slots, outgoing arguments, heap). The
  listing's info line counts the named operands. `test_dwarf.py
  --operands N` checks N random instructions with a memory operand
  against gdb: absolute ones against `info symbol` (variable or symbol
  and offset), stack slots against the address gdb computes for each
  parameter and local on a core with EIP at that instruction (gdb's own
  CFI unwinder, frame base and location lists; ESP and EBP made up far
  apart), and the page's member path at that byte (local runs: minified
  1,948/1,948, 631 absolute and 1,317 on the stack, 494 of those named;
  Debian 2,000/2,000, 370 of 1,000 stack operands named; gdb names none
  the page does not). The operands suite does the same at real pauses:
  minified memblock_add_range+0x2b (`(%esp)` is `type`) and Debian
  start_kernel+0x20 (`-0x1c(%ebp)` is `command_line`), checking every
  name with an address in the Debugger and in the whole Page listing
  against gdb on a core of the pause, and that both listings name the
  same lines alike. No new data files: it uses the types, CFI and locals
  shards the other features fetch.
- **Another file in the Source panel** (F1). The panel's 📂 Files button
  opens a file switcher under its title: with the filter empty it lists
  the files of the call stack at a pause (EIP's inline chain first, then
  every unwound frame's), the files opened recently for this kernel
  (localStorage, eight per kernel) and then every file the kernel's
  debug info (files.json) or its shipped source knows; each row says how
  many of its lines with code ran, counted like the Source tab, or "no
  code", or why its text is missing. Typing filters by basename and path
  (exact name first, then a name prefix, a substring of the name, of the
  path, and the letters in order); the arrows, Page Up/Down and Enter
  pick, Escape closes. The path in the title is a breadcrumb: a
  directory lists its subdirectories and files in the switcher (with a
  row to go up), the file name of a function view opens the whole file.
  A file opens whole, with the same marks and line numbers, scrolled to
  its first line that ran; a line still lists its addresses and Run to.
  Under the title, "ƒ N functions in this file" jumps to a function's
  first line in the file (or to its code in the Page tab when the file
  has no line of it), and "N headers inlined here" opens a file whose
  code is inlined into this file's lines. Each switch and jump is a
  Back/Forward entry, and the hash keeps the file and line
  (`#debugger~src=init/main.c:133`), so a reload or a link opens it
  again. A file without shipped text says why and still lists its
  functions; with an imported vmlinux the switcher lists the C and
  assembly files of the picked source folder or .tar, shown without
  line marks (an import has no file list).
- **Bookmarks** (K1, bookmarks.js). Named places to come back to, added
  from an instruction (Page listing, Code at EIP), a page of the Memory
  grid, a line of the Source panel, a file or function of the Source
  tab, a box of the Calls tab, a frame of the call stack, or the
  machine's position (EIP and the instruction count the Machine tab
  shows, with a snapshot saved alongside if you tick it, or the snapshot
  of this run at this point if one exists). Each place has a ☆ button; a right click (Shift+right
  click keeps the browser's menu) or a long press on a line, square, box
  or frame, and the B key over it (or on the tab's place) do the same.
  A small dialog asks for the name, with a default: symbol+offset,
  file:line, the page and its region, the function, or kernel @count
  symbol. The list is in the menu toggle's menu (★ Bookmarks), so it is
  one tap away on every tab next to Back and Forward: name, kind and
  target, a filter, rename (✎, Enter saves, Escape cancels), delete (✕,
  with Undo), a link (🔗, copied on a click) and Export / Import of a
  JSON file. A click jumps there as one Back/Forward entry: the Page tab
  at the instruction (outlined) or page, the Source panel at the line or
  the whole file, a function as the Calls tab's double click opens it.
  Bookmarks are kept in localStorage (`mkb-bookmarks`) with the kernel's
  identity from the Snapshots tab (SHA-256 of the bzImage and initrd);
  those of another kernel are listed apart with a Switch, which loads it
  and then jumps. Without storage they last until a
  reload and the list says so. A link (`?kernel=NAME#bm=...`, the
  bookmark as base64url JSON) opens the same place for anyone, after
  the kernel boots, and adds the bookmark to their list. A ★ (gold,
  with a popover naming the bookmark) marks the bookmarked line,
  square, frame, Source tab row and Calls box.
  A bookmark's Restore, Replay, Switch and link either do it or say why
  not in the list (A3m; before, some said it only in the Snapshots tab or
  nowhere): a snapshot taken at another RAM size (the row and Restore name
  the size; the Switch of another kernel's bookmark boots it at that
  size), a snapshot deleted (Restore is off and the row says so), a
  kernel with an initrd (the Switch finds the kernel by its name before
  " + initrd", and says to pick or clear the initrd where the machine
  would boot with another one), a run that cannot be replayed here (the
  list stays open with the reason, also for a run of another initrd),
  and a link that cannot land (another kernel or initrd, no debugger:
  the list opens and says so at once, where the jump waited and ended
  without a word). Suite `bmapply`.
  Each of those reasons, and the Snapshots tab's and Replay's, comes from
  one comparison of the record with the machine it would apply to
  (`recdiff.js`, A3n): the kernel (another one), its build (other bytes
  of the same kernel: rebuilt in the page, or another version), the
  initrd (another name, none on one side, or the same name with other
  bytes), the RAM size, the debugger and the browser the snapshot is in.
  The text names exactly what differs, with both sides, and what to do;
  every step it names does what it says when it is done (A3o; suite
  `bmapply`'s `bmfollow.py` does each one with the page's controls: A3n's
  "clear the initrd" booted no initrd where the kernel's own was meant).
  A Switch (and a Replay) boots the kernel with the initrd the record was
  made with where that is the kernel's own (the site's `initrd.img`) or
  none, and at its snapshot's RAM size; an initrd picked from disk stays,
  so a record of one says to pick it first. Where only the initrd differs
  the Switch boots the kernel running again (also one rebuilt in the page).
  A kernel rebuilt in the page is had by rebuilding with the same edits
  (on another kernel: pick its kernel first; its row says why its Switch
  cannot), the same bytes under another file name are the same kernel
  (A3p: except two listed kernels, which are each their bytes with their
  own command line, initrd and RAM: debian-6.1-686 and
  debian-6.1-686-initrd share one bzImage), and a shipped kernel's row
  seen on a rebuild has a Switch to the shipped one. A bzImage from disk
  named as a listed kernel is called "NAME (from disk)", and no bzImage
  from disk is called shipped. A run of one (no symbols, so no
  fast-forward to the kernel entry) is replayed without the fast-forward,
  also on the listed kernel of its bytes. Rows of this kernel with another
  initrd are listed under their own heading. A Switch that cannot open its bookmark (or make a snapshot
  restorable, in the Snapshots tab) says why in its title, and one that
  expires without its kernel stops that load: the page stays on the
  kernel it runs. The list is drawn again when a boot's debugger starts.
  A replay whose files are known to differ is refused before it boots, and
  a replay that ends differently names only the files that differ. A
  bookmark keeps the browser it was made in: a snapshot missing here was
  deleted, or is in the other browser (an import, a link). A Switch puts
  its kernel and the jump into the URL (`?kernel=`, `?bm=`) until it
  lands, so a reload goes on with it; a link's jump does the same. The
  note under the list is asked again when the list is drawn: a reason that
  no longer holds goes. A Step back holds the reverse history from its
  press on: a Restore pressed while the step back still pauses the
  machine says a step back is running (it ran at the same time, and the
  step back then moved the restored machine), and no step back starts
  while a snapshot is being restored.
  A position is tied to a snapshot only where `runsame.js` finds both to be
  of one run at one point (A3za): the same settings (command line, clock,
  `?rtc=`, `?seed=`), the same keys, hot patches and clock changes put in, the
  same stretches stepped or run by the JIT, and the same RAM, screen, EIP and
  time. Another run can have the same count: its snapshot was tied, and
  Restore gave its machine under "Restored". With no snapshot of this run the
  dialog offers to save one. On real time a snapshot keeps the same record
  (`meta.here`) without a run to replay. A bookmark of an older page (no
  `t.own`) at the count of its snapshot is compared when the list is drawn:
  where the runs differ, Restore is off and the row says in what, and that its
  Replay gets there; where one of them does not have its run, Restore stays and
  the row says that the snapshot may be of another run. Suite `bmtie`.
  A link also boots its kernel, and the Page tab stays at the link's place
  while that machine runs on by itself (A3za: it followed EIP), until Pause,
  Step, Continue, Run to, a step back or a Restore, or another page or tab;
  its line stays in view when the listing or the notes above it are drawn
  again, and on a small phone the window scrolls the listing up first (A3zb,
  bmtie bt_place_phone, with mobile emulation), and after a later change of
  the layout while the machine draws nothing, such as a phone turned (A3zc,
  bt_place_stopped). At any size the window scrolls the line itself into
  view where the listing cannot (A3zd: a line near the page's end with the
  listing at its end, at 1280x900, halted or running). A link whose kernel cannot
  be fetched says so at once, and the Kernel and RAM menus and the status
  line show the machine that runs on. A link in this tab (only its `#bm=`
  new) to a bookmark of another kernel than the URL's is refused over a
  running machine without a boot (A3zb: over a hello rebuilt here it booted
  the shipped hello first; rebuildmap dl_rebuilt_other).
- **Line to address.** Clicking a line in the Source panel (or a C line
  of a listing, which opens the panel at that line) lists the addresses
  of its code above the source: every range whose line table row is that
  line, in every function it was inlined into ("inlined into X"), and
  every range of a function inlined by a call on that line, each a
  button that opens the Page tab there, with its symbol+offset, size and
  which addresses are breakpoint addresses. A line that continues a
  multi-line statement shows its first line's code; a line without code
  says so. "Run to file:line" (the panel's button, or `init/main.c:973`
  or `main.c:973` typed in the Debugger's Run to field) stops at the
  first of the line's breakpoint addresses the kernel reaches: the
  line table's is_stmt rows of that line (one per run of rows of the
  same line, as debuggers do; a row that only continues an is_stmt row
  of the same line in the same sequence is not a new stop) and the start
  of each range of code inlined by a call on it (its first row names
  the inlined function's line). Run to uses the same JIT and breakpoint
  rules as an address (HLT bytes at all of them when they are in the
  entry's code section, only once the build's code is there; otherwise
  the JIT to the entry, then stepping until any of them). Data: the line
  shards (format MKBD 2) carry the is_stmt flag per row and the breakpoint
  addresses inside rows (`dwarftables.js dwarfTable`, `dwarfFileCode`); the page
  reads the shards files.json lists for the file. An imported vmlinux:
  the Worker finds the compile units whose line program names the file
  and decodes them one at a time (the result is kept per file until the
  next import). `test_dwarf.py --lines N` (`gen-dwarf.js --lines`) checks
  the lines llvm-symbolizer names at N random addresses: each address is
  in a listed range, the first and last byte of listed ranges and the
  start of listed inlined calls are that line for llvm-symbolizer, every
  breakpoint address is an is_stmt row of the line in llvm-dwarfdump
  --debug-line, and every is_stmt row of the line is a breakpoint address
  unless it continues one (local runs: minified 1,458/1,458 lines,
  Debian 1,878/1,878). Shard sizes grew by 490 B for the minified Linux
  (+459 B gzip) and 99,957 B for Debian (+120,363 B gzip, about 0.8 KB per
  64 KiB shard).
- **Function facts.** What DW_TAG_subprogram says about a function: its
  prototype (return type, parameters with names and types, `...`; `(void)`
  for a prototyped function without parameters), where it is declared
  (DW_AT_decl_file:decl_line, a button that opens the Source panel
  there), external or static (DW_AT_external), whether it was declared
  inline and whether the compiler inlined it (DW_AT_inline; DWARF does not
  record `noinline` or `__always_inline` themselves), whether it returns
  (DW_AT_noreturn), its out-of-line code (one entry per DW_TAG_subprogram
  with code: a static inline helper can have one per compile unit, GCC's
  .isra/.constprop clones are listed with the function they come from, a
  .cold part as a second range) with the line its first instruction
  belongs to (what gdb's `info line NAME` gives) and the frame the call
  frame information gives it (how far below the CFA ESP goes, which
  registers it saves at which CFA offset; for a frame-pointer function,
  where the CFA becomes EBP+8, since the CFI does not say how far below
  EBP its frame goes), and every inlined copy (a DW_TAG_inlined_subroutine
  with code), counted and listed on demand as buttons to the Page tab with
  the function each one is in. Assembly the DWARF only names (GNU as -g)
  says that it has no prototype or declaration. Shown in the Debugger's
  "function" row for every function of the inline chain at EIP (the
  innermost first, the last one the function whose code it is), in the
  Source tab under a function row's arrow, in the Calls tab's detail of
  a tapped box, on the Page listing's label line of a function (its
  prototype, the rest in the title) and in every symbol tooltip that names
  the code at an address (call stack, path, previous, call tree, Calls
  boxes). Data: `dwarffuncs.js DwarfFuncs` collects them with the types (one
  entry per name and declaration, the parameters of the DIE that declares
  them, type ids of types.json); `gen-dwarf.js` writes
  `funcs-<k>.json.gz` shards by a hash of the name (~100 KB of JSON each),
  the page fetches the one a name hashes to; an imported vmlinux gets them
  from the Worker's pass over every unit with the variables (kept in
  IndexedDB with them). The frame is computed on the page from the CFI
  shards (`unwind.js cfiFrameInfo`). `test_dwarf.py --funcs N`
  (`gen-dwarf.js --funcs`) checks N functions, half with code of their own,
  half only inlined: prototypes, declarations and the counts of inlined and
  out-of-line copies against llvm-dwarfdump --name; for the ones with code
  gdb's ptype, its symbol's file:line and whether gdb's global symbol of
  that name is this one; their frames against llvm-dwarfdump
  --debug-frame; up to 20 listed inlined copies each against
  llvm-symbolizer --inlines; and, for the kernels built here, every
  function's inlined copy count against a full llvm-dwarfdump (local runs:
  minified all 1,159 functions, Debian 1,000 sampled, hello 2, no
  problems).
- **Source tab** (coverage; formerly Coverage). All the kernel's code as a tree of directories, files
  and functions, each with lines run / lines with code and instructions
  run / instructions, a bar, sortable (name, lines run %, lines not run,
  lines with code, instructions run %) and filterable; a file opens in the
  Source panel whole, every line with code marked ran or not; a function
  opens the Page tab; "lcov" downloads an lcov tracefile (DA:line,1 or 0,
  ran or not, no counts). The totals come with the kernel:
  `gen-dwarf.js` writes `dwarf/files.json` (every file with its number of
  lines with code and the shards holding them; every DWARF function, i.e.
  outermost range, with its file, its lines in that file, its instruction
  count and its address ranges; instruction starts from `llvm-objdump -d`
  of the same ELF, `$OBJDUMP` overrides). Lines are counted per line row
  of the shards (dwarf.js `dwarfEachLine`), every frame with a line, so a
  line of inlined code and the line of its call both count; the page counts
  what ran the same way, so a file's numbers in the tree and in the Source
  panel are equal. What ran is the stepper's record (`Stepper.seen`, the
  same as the listing tint, with the same rule about code v86's JIT ran);
  the line rows are read only from the shards holding a recorded address.
  A statement written over several lines (`asm volatile("..."` with its
  strings, outputs and clobbers on the next lines, a call with its
  arguments below it) has line rows on some of its lines only, usually the
  first. The Source panel shows its other lines with ┆ and the status of
  the statement (ran when any of its lines with code ran); the function
  view is widened to whole statements. These continuation lines are not
  counted anywhere: the panel, the tree and the lcov export count lines
  with code of their own in the line table, so their numbers stay equal.
  The statements come from the C text (source.js `srcStatements`: ends at
  `;`, `{` or `}` outside parentheses, after an if/for/while/switch
  header, a label, else/do; strings, characters, comments and preprocessor
  lines with backslash continuations skipped; a `{` after `=`, `,` or
  inside parentheses is an initializer or statement expression).
  Debian: 3,183 files, 41,389 functions, 583,569 lines with code,
  3,030,508 instructions (2,941,867 in functions), `files.json` 2,159,580
  bytes (649,441 gzipped), fetched when the tab opens; minified Linux: 188
  files, 439 functions, 4,465 lines, 17,449 instructions, 23,810 bytes. An
  imported vmlinux has the tree once its data files are made in the
  browser (Generators in the browser, below).
- **C source.** "C source" prints the C line above the instructions it
  compiled to in the Page listing and the Debugger's code window, like
  `objdump -S` (dim `file.c:123`, printed again when the code returns to
  a line, "[f inlined into g]" for inlined code, the chain in its title).
  The text of the lines comes from `kernels/<name>/src/`, written by
  `gen-src.js` for every sample kernel: each file the DWARF shards name
  (line rows and inlined-call sites), gzipped (`<path>.gz`), and
  `index.json` with the list, where the tree comes from, why a file is
  missing (a compiler header outside the tree, a file made by the build)
  and how a regenerated one was made. The page fetches a file the first
  time a line of it is shown and gunzips it with DecompressionStream (or
  takes it as is when the server already decoded it); "reading file…"
  until then. `gen-src.js` fails when a line the DWARF names is past the
  end of its file (not the tree the kernel was built from) and prints how
  many inlined calls have a call line naming the inlined function.
  Trees: the minified Linux and hello from the `-g` copies below (minified
  188 files, 748,753 bytes, 279,917 gzipped; hello 1 file); Debian from its
  source package: `gen-debian-source.sh` unpacks `linux_6.1.176.orig.tar.xz`
  (137,945,728 bytes), applies the 165 patches of `debian/patches/series`
  from `linux_6.1.176-1.debian.tar.xz` (the 686 flavour builds featureset
  "none", that series alone; one of them adds
  `drivers/firmware/efi/secureboot.c`) and regenerates the two headers
  the build makes and the DWARF names, with the kernel's own tools:
  `arch/x86/include/generated/asm/syscalls_32.h` (`scripts/syscalltbl.sh
  --abis i386`) and `security/selinux/flask.h` (`genheaders`); both
  tarballs are SHA-256 pinned (from the `.dsc`) and cached. Debian: 3,183
  files, 57,548,912 bytes, 15,548,524 gzipped (about 4.9 KB a file); 85%
  of its 421,041 inlined calls (minified: 84%) have a call line naming
  the function (macros and multi-line calls are the rest); about 10 s in
  CI. For an imported vmlinux (or a bzImage from disk with one) the page
  shows file:line and a "C source" picker: a folder (webkitdirectory) or
  an uncompressed .tar (ustar, pax path records, GNU long names: only the
  512-byte headers are read when it is picked, each file is a File slice
  read when a line of it is shown); the tree may sit one level down
  (`linux-6.1.176/...`). A .tar.gz/.xz is refused with the reason (it
  would have to be decompressed whole). Nothing picked is remembered.
  Tapping a C line opens the whole function in a side panel with live line
  coverage: the panel's lines are those of the function in that file
  (from its DWARF line rows, two lines before the first), a line has
  code when a line row of the function maps to it (directly or as the
  call site of inlined code) and is marked executed when an instruction
  started in one of those rows' address ranges while stepping (the
  stepper's unique-EIP bitmap). The workflow builds `-g` copies
  (`KCFLAGS="-g -O0"` and `KCFLAGS=-g` for the two minified Linux builds,
  `OPT=-O0 CC="clang -g"` and `CC="clang -g"` for the two hello builds) next to
  the gate kernels and fails unless their code is byte-identical
  (`check-code-identity.py`: the `llvm-objcopy -O binary` images and the
  bzImages are equal except inside note sections, i.e. the 20-byte GNU
  build-id, which hashes the debug info too; the plain image must be the
  one inside the shipped bzImage; `--self-test` checks that a flipped code
  byte fails); `gen-dwarf.js` and `gen-src.js` read those, for the minified
  Linux and hello alike. The -g build takes about 11 s locally (9 s
  without -g).
- **Unoptimized hello.** The page's "hello" entry is built with `-O0`
  (`make -C hello LLVM=1 OPT=-O0`; `OPT` is a make variable of
  hello/Makefile, default `-Os`). At `-O0` every parameter and local
  lives in its stack slot for its whole scope, so the Debugger shows a
  value for each of them at every instruction (the hello suite steps
  through all of hello_main and put_line and finds no "optimized out").
  The `-Os` build that hello/Makefile makes by default is the "hello-os"
  entry (labelled as such in the kernel menu): there put_line is inlined
  twice and its `s` has no location, which the page says ("optimized
  out"). Sizes: bzImage 2,784 bytes at `-O0` (`kernel.bin` 215 bytes),
  2,688 at `-Os` (128 bytes).
- **Unoptimized minified Linux.** The page's "minified-linux" entry is
  built by the workflow from the same minified/ sources with `-O0`: a
  copy of the tree gets `site/unoptimized.patch` and `make LLVM=1
  KCFLAGS=-O0` (LTO kept); its own boot in qemu must show both gate
  lines on the screen (`qemu_screen_check.py`). The product build is not touched: `make vm` still builds and
  gates the `-Os` kernel, which the page offers as "minified-linux-os"
  ("minified Linux, -Os (product build; optimized out)"). The patch adds
  two things `-Os` gets from the optimizer: upstream's `#ifdef
  __OPTIMIZE__` guard around `__compiletime_assert` (at `-O0` a
  BUILD_BUG_ON that folds to true still calls the undefined error
  function and the link fails), and definitions of `overflowuid` /
  `overflowgid` (65534) in fs/binfmt_elf.c (their definitions went with
  kernel/sys.c; `-Os` folds the reads away). The C source the page shows
  for this entry is the patched copy. `-O1`, `-Og`, clang 21's
  `-fextend-variable-liveness` and `-fno-inline` variants were measured
  first (ai/plans/site-unoptimized-debug.md, U0): they leave 40 to 53%
  of (variable, statement address) pairs without a location, `-O0`
  none. At `-O0` the parameters and locals of the minified Linux all
  have a location for their whole scope (llvm-dwarfdump --statistics:
  100% of parameter and local bytes covered, 74% / 44% at `-Os`); the
  unoptimized suite runs to start_kernel, setup_arch, kmem_cache_init,
  kmem_cache_alloc, rest_init, kernel_init, kernel_execve and vfs_write,
  single-steps into their calls and finds no "optimized out" at any
  address it reads (the `-Os` entry, walked the same way, shows them).
  Sizes (`-O0` / `-Os`): bzImage 190,256 / 91,568 bytes; vmlinux text
  146,686 / 50,007, data 35,764 / 29,808; symbols.json + disasm.json
  2,169,952 / 813,402 (375,291 / 169,853 gzipped: static inline helpers
  are out of line at `-O0`); locals shards 48,384 / 83,814 gzipped (the
  `-Os` ones carry location lists). The build takes about 8 s locally.
- **Executed code.** The Page listing tints the instructions that have
  not executed in this boot (a lavender background, the "tinted" key next
  to the listing's counts gives how many). An instruction counts as
  executed when the stepper stepped one starting at its physical address
  (the same unique-EIP bitmap as the C source coverage, an O(1) bit test
  per instruction). Only stepped code is recorded: before anything is
  stepped nothing is tinted; pages below the kernel entry are not tinted
  after a fast-forward (BIOS, setup and the decompressor ran on v86's
  JIT); once the JIT has run after the kernel entry (full speed) the key
  says tinted code may have run. Code that ran at the same address before
  the kernel was in place (the bzImage's own code at 1 MiB) counts as
  executed.
- **Jump paths.** Every asm listing (the Page listing and the Debugger's
  code at EIP) shows, after each instruction, its control transfers that
  are not a fall-through to the next instruction: `←n` paths into it,
  `→n` paths out of it, `·k×` the transfers observed along them while
  stepping. A tap lists them (kind, source or target as symbol+offset
  with a button that opens it in the Page tab, its file:line link, static
  or observed with the count). Without a tap, above each instruction a
  path reaches, `← n paths in:` names its first sources (three, two on a
  narrow screen): the source's mnemonic or the kind (interrupt,
  exception), symbol+offset as llvm-objdump writes a target, file:line
  and the count, then `+k more` for the list. `↑` and `↓` mark a source
  earlier or later in the same function but outside the listing, `↗` one
  in another function, and those get a stub at the edge of the arc
  gutter (dotted, into the line from above, below, or from a circle for
  another function). After a jump or call whose target is outside the
  listing a `↑`, `↓` or `↗` button goes there (its name is already in the
  instruction's text); targets known only at run time are named after the
  instruction (`→ retl to allocate_slab+0x18e slub.c:135 ×150`). Kinds: jmp, the taken side of a jcc, call,
  ret, loop/jecxz, int, iret, far jumps, calls and returns,
  sysenter/sysexit, indirect jumps and calls, ud2, and the exceptions and
  interrupts that enter a handler. Static paths come from the
  disassembly (`jumps.js` reads each instruction's text: one reader for
  `disasm.json` and for code decoded live, where it knows only the paths
  inside the decoded range and says so); it runs once per kernel when a
  listing first needs it (about 20 to 40 ms for the `-O0` minified Linux's
  48,069 instructions). ret, iret, indirect jumps and calls and interrupts
  have no static target (`→?` until one is observed). Observed paths are
  recorded by the stepper (`Stepper.jumpRecord`): after each instruction
  it looks at the opcode (prefixes skipped; ModRM.reg for 0xff) and where
  EIP went; a transfer is recorded with its kind at the next fetch, a
  plain instruction whose next EIP is more than 15 bytes away raised an
  exception, an EIP that changed while the timers ran is an interrupt
  (from the last instruction), and an sti with interrupts off counts for
  the instruction after it, which v86 runs in the same step. Code v86's
  JIT runs records nothing; the Page tab's note, each list and the
  Debugger say when the JIT has run. `⊘` marks an instruction no path is
  known to reach: no jump or call goes there, its address is nowhere in
  the kernel, an instruction ends right before it and does not fall
  through (jmp, ret, iret; ud2, int and every call fall through, a call
  to a noreturn function too), and the stepper has not run it, seen a path into it or
  stopped at it. gen-disasm.py lists the addresses the image holds in
  disasm.json's `taken`: aligned 32-bit words of the data sections
  (function pointers, switch jump tables), 32 bits inside another
  instruction (`movl $fn`, `pushl $fn`, `leal fn`), `__ex_table` fixups,
  and the stubs of an array whose start is taken, at a common stride
  after each jmp (early_idt_handler_array + i * 9). Their lists and the
  Debugger say how they are reached. Nothing known before an instruction
  (the first of a section or of a live decode, padding llvm-objdump
  decoded over it) means no `⊘`. What is left is alignment padding after
  a ret or jmp and, in the -Os minified Linux, functions nothing calls or
  points to (107: start_thread, oops_begin, put_pid, ...). Without
  disasm.json (Debian, an imported vmlinux, code outside the build) the
  static paths come only from the instructions decoded live, so `⊘`, the
  lists and the Debugger then say that jumps and calls from other code
  are not known, and the first instruction of each function symbol counts
  as reached (its callers are outside the decode). The stubs of Linux's
  entry stub arrays are known there by name (early_idt_handler_array,
  irq_entries_start, spurious_entries_start: jumps.js JUMP_STUB_ARRAYS):
  the first instruction after each jmp inside one has no `⊘`, and the
  Debugger and its list say "stub k of early_idt_handler_array, entered
  as early_idt_handler_array + k × 9" and which function puts those
  addresses in the IDT (with disasm.json too). The marks of the
  listings explain themselves in the page's popover (the one the "?"
  markers use, data-tip instead of a title attribute, which a touch
  screen never shows): a tap, Enter or Space on `⊘`, a gutter stub, the
  EIP mark or the tint key shows it, a tap elsewhere or Esc closes it;
  buttons that act on a tap (↑ ↓ ↗, names, ←n, file:line) show theirs on
  hover, Tab focus and a long press. The listeners are delegated, so
  marks drawn later work too, and an open popover moves to the same mark
  when its listing is drawn again. Tab moves the focus through the page
  unless the VM screen was clicked last (v86 otherwise takes it).
  Jumps (jmp, jcc,
  loop, indirect jmp) between two
  instructions of the same listing are drawn as arcs left of the
  addresses, like `objdump --visualize-jumps`: shorter arcs nearer the
  code, grey when not taken while stepping, in the accent colour when
  taken, dashed when observed only; up to 10 columns (4 on a phone), and
  the note says how many did not fit. Under the code at EIP the Debugger
  lists EIP's own paths in and out. The Calls tab lists no instructions,
  so it has no arcs.
- **Debugger.** Step N, Run to address, the registers (EIP, ESP, EBP,
  EAX..EDI, EFLAGS decoded, CS/DS/SS/ES, CR0, CR3, CPL, mode, physical EIP;
  changed ones marked), the current symbol (range, size, offset of EIP),
  the previous symbol (the one the CPU ran before entering the current
  one, and where it left it), a path of the last few symbols
  (`idt_setup_from_table <- setup_arch <- ...`), and the code around EIP:
  about 6 instructions before and 10 after from `disasm.json`, with
  `symbol+offset` and bytes that differ in guest memory marked. Outside
  the kernel image, or where the code is not vmlinux's yet (the bzImage
  relocation stub), it says so and shows the raw bytes at EIP. The symbol
  history is recorded by the stepper only (stepping, slow motion, count,
  Run to), not at full JIT speed. Symbols and lines open in the Page tab.
- **Machine state (Debugger tab, cpustate.js).** Collapsible sections
  read from the pinned v86's CPU object and devices: segment registers
  with v86's hidden descriptor cache (base, limit in bytes, access byte;
  D/B only for CS and SS; v86 keeps no granularity bit, and no access byte
  for TR and LDTR); GDTR, IDTR, LDTR, TR with "view GDT" and "view IDT"
  (descriptors decoded from guest memory through the page tables; IDT
  gates with the handler's symbol, e.g. gate 0x80 -> entry_INT80_32);
  CR0, CR2, CR3, CR4 decoded, EFER; DR0-DR7 decoded (v86 stores them but
  raises no debug exceptions from them); the MSRs v86 implements
  (SYSENTER_CS/ESP/EIP, APIC_BASE, PAT, EFER; MISC_ENABLE is a fixed 1;
  MTRRs are not emulated; the TSC is computed on each rdtsc, so it is
  shown only when a state save stored it); x87 control/status/tag words,
  ST0-ST7, FIP/FDP, MM0-MM7, XMM0-XMM7, MXCSR ("not used yet" while
  empty); interrupts and timers: IF, both 8259 PICs (IMR, IRR, ISR, vector
  base, ELCR; v86 keeps the enabled mask, the IMR is its inverse), the
  8254 channels (mode, reload with its rate, the count it last started
  from: v86 computes the running count from the elapsed time), a note
  that there is no local APIC or IOAPIC (v86 has them only with ACPI,
  which the page does not enable), the RTC; paging: the mode, a translate box (hex address or
  symbol name -> each level's entry and flags -> physical address and
  symbol) and a page-directory viewer (present PDEs as runs). At the end
  of the minified Linux's boot: CR4 PSE PGE, the GDT's 0x60 is the flat
  32-bit kernel code segment, the master PIC's IMR 0xfa equals the
  kernel's cached_irq_mask, PIT channel 0 reloads 4773 (HZ=250). The
  runto suite also checks the tools on the paused machine: translate by
  name, the page-directory run holding start_kernel and a hole in it, PAE
  (no shipped kernel enables it) on hand-made tables in RAM (a 4 KiB and
  a 2 MiB page, a missing PDPTE, PDE and PTE, a page table past the end
  of RAM), a hand-made 2-level page directory whose entries make runs,
  paging off, the GDT and IDT views of a table at an unmapped address, an
  IDT with a gate to code no symbol covers, a gate not present and a
  trap gate of DPL 3, MMX and SSE rows once a register holds a value.

- **Calls** (formerly Graph). The call structure of the boot, reconstructed from the
  symbol transitions the stepper records (stepping, slow motion, Run to,
  the background count with `?speed=full`; not at full JIT speed): a jump
  to the first byte of a symbol is a call, a jump into the middle of a
  symbol on the stack a return to it, a jump into an entry stub
  (`irq_entries_start`, `asm_*`) an interrupt or exception; a jump into the
  middle of a symbol not on the stack (a tail jump, a task switch)
  replaces the top frame. Code without a symbol (BIOS, setup, the
  relocation stub) gets no frame; its instructions count to the caller's
  self time.

  The frames are kept in typed-array columns (`Frames` in frames.js,
  `stepper.fr`), in chunks of 65,536 frames: start as a 32-bit offset
  from its chunk's first frame, end as a 32-bit offset from the start,
  instructions in closed children, ESP, symbol, parent, entry address,
  16-bit depth and task, and one byte of flags (interrupt, continuation,
  no entry address): 33 bytes a frame, and growing adds a chunk instead
  of copying (plain arrays took about 60 bytes a frame and twice that
  while one grew: 398 MB for Debian's 6.6 million frames). A value that
  does not fit its column (a count past 2^32, a depth past 2^16) is kept
  in an overflow map, so every value reads back as it was recorded. All
  readers (Calls, call stack, unwinder, tests) use `fr.n` and
  `fr.start(k)`, `fr.end(k)` (-1 while open), `fr.node(k)`, `fr.depth(k)`,
  `fr.parent(k)`, `fr.irq(k)`, `fr.cont(k)`, `fr.child(k)`, `fr.esp(k)`,
  `fr.task(k)`, `fr.from(k)`; a read past the end gives undefined. Scans
  over every frame (the timeline layout and drawing, call tree, Top 30,
  task names, depth) go chunk by chunk (`fr.chunkCount()`,
  `fr.chunkLen(c)`, `fr.parentsOf(c)`, `fr.nodesOf(c)`, `fr.flagsOf(c)`,
  and the stored columns `fr.baseOf`, `startsRaw`, `endsRaw`, `depthsRaw`,
  `tasksRaw`, which `frStartAt`, `frEndAt` and `frSmallAt` turn into
  values only for the frames a view uses), and walks up the parents use
  the unchecked `fr.parentOf(k)` and `fr.nodeOf(k)`: read one call at a
  time these views took two to three times as long as with plain arrays.
  Top 30 keeps the callers of the frame it scans in a `FramePath` (the
  path from the root, symbols counted on it, the shown frames on it)
  instead of walking up the parents of every frame, the call tree maps
  frames to its nodes in an Int32Array, and the timeline's loop over all
  frames calls no function per frame (drawTimeline is too big for V8 to
  inline its helpers): with 2.7 million Debian frames every one of these
  views is faster than it was with plain arrays. Restoring a snapshot closes the
  calls open at that moment first: closed later, at the snapshot's
  earlier count, they ended before they began (negative counts in the
  Calls tab). The
  timeline layout keeps a 16-bit row per frame (32-bit only for a run
  deeper than 32,766 calls) and a head flag, 3 bytes a frame, in buffers
  it reuses when it is made again (at every redraw while a run goes on
  with Calls open); the deepest row below each frame (2 bytes more) only
  once a depth cap asks for it. Tests:
  `site/test_frames.mjs` (site job: random pushes, ends, truncations and
  overflow values against a plain-array model, and 33 bytes a frame) and
  suite framegold (fixed runs of the minified Linux and Debian, then a
  step back and branch, then on: the frames and the call tree, top
  graph, timeline layout, summary, task names, callers and callees and
  counts against `site/testdata/frames-golden.json`, made before the
  frames moved to typed arrays; at most 36 bytes a frame with a million
  frames or more; and framegold_snapshot: a snapshot saved, stepped on,
  restored and stepped on again leaves no call ending before its start).

  ESP unwinding (default; `?unwind=0` turns it off): every frame records
  the ESP it arrived with (just below its return address for a call).
  At each transition, the outermost frame of the current stack whose ESP
  lies below the current ESP has returned, and everything above it with
  it; a call arriving at the ESP of an open frame replaces it (a sibling
  that returned elsewhere, or a tail call). Frames are kept per stack
  region (ESP >> 13, Linux's 8 KiB task and IRQ stacks): a stack change
  inside a task (IRQ stacks, the early switch from the boot stack to the
  kernel's own) hangs the new stack's calls below the code that switched;
  a task switch (through `__switch_to_asm`) suspends the task it leaves.
  A task is identified by the kernel stack it switches away on (ESP >>
  13; the boot task keeps its boot-stack calls). Its open calls end at
  the switch and their chain is saved; when the task runs again, the
  chain is reopened as continuation frames (same symbols, ESPs and
  stacks), so what it runs next hangs under its real callers. A
  continuation counts its instructions like the call it continues but is
  not another call in the call tree, Top 30 or the sandwich. A new task
  starts at the root (ret_from_fork); a task that switches away from
  `do_task_dead` is gone, and a new task may reuse its stack. Every other
  open frame also ends at a switch, so tasks never overlap. Before, a
  task switch closed the calls of the task it left and the task resumed
  without callers: on Debian 6.1 (to its root-fs panic, 265 million
  instructions from the entry) 8,242 root frames, among them 1,150
  `__switch_to`, 1,071 `__schedule` and 430 `__cond_resched`, and 18 of
  the 19 `__trace_early_add_event_dirs` calls detached from
  `event_trace_init`; now 80 tasks with one root each (79 `ret_from_fork`
  and `startup_32`) plus 1,089 continuation roots (the same in every run on the virtual clock), no scheduler code as a
  root, all 19 calls under `event_trace_init`, and the roots cover all
  but 5,216 of the 265.3 million instructions (no overlap). A jump into the middle of
  a symbol that is not on the stack (a cold path, a function falling
  through into the next symbol) goes below the running call when that call
  lives above ESP, and replaces it otherwise: replacing it always split
  start_kernel into pieces at its first such jump (in
  `determine_cpu_tsc_frequencies` -> `tsc_early_init`) and left holes in
  the timeline. Symbol transitions alone missed returns (tail calls, returns into
  functions not on the stack, task switches, interrupts returning on
  another stack) and left frames open. Call depth (max / p99 over all
  calls) on the minified Linux went from 27 / 21 to 13 / 12; on Debian
  5.10.0-30-686 (System.map, `cryptomgr.notests nokaslr`, 2.2 billion
  instructions to its root-fs panic, about 6 million calls) from 216 /
  179 to 63 / 32. start_kernel's inclusive count on the minified Linux
  is 565,589 instructions instead of 588,949: the 23,360 instructions the
  init task's kernel_init thread runs after the first task switch no
  longer count as start_kernel's. Three views:
  - *Timeline* (default): an icicle chart, x = instructions from the
    kernel entry, y = call depth, one box per call, labelled when at least
    40 px wide, coloured by the top directory of the source file of its
    first instruction (DWARF, where its shard is loaded already: colouring
    never fetches, and the minified Linux and hello load their few shards
    up front) or a name guess, interrupts grey. Calls narrower than
    a pixel are merged per pixel column (in the colour of the call that
    covers most of it, more opaque the more of it is covered) instead of
    being dropped, which made dense stretches of tiny calls look empty
    until zoomed in; the covered columns of every row are the same as at
    8x zoom (a test checks this). Hovering a merged block shows how many
    calls it holds, and tapping it zooms into them; a strip with the
    whole run on top (drag in it to move the window), drag to pan, wheel
    or pinch to zoom. "Transpose" puts time downwards and depth across
    (for deep stacks on wide screens), "Flame" puts the root at the
    bottom. All tasks share the rows (one CPU: they never overlap), and a
    resumed task's continuations line up under the same callers. A thin
    slate-blue line marks each task switch, with the incoming task's
    name on a strip above the rows (see *Task names* below; labels that
    would overlap are left out; hover or tap one for the task and where
    its name comes from); switches from inside interrupt handling are
    hidden with "hide interrupts".
    "chains" (on) draws a call whose caller has a single call and
    almost no own instructions in the caller's box as "a › b › c". The
    depth slider caps the rows shown and marks deeper calls "+N". The
    search box highlights matching boxes and dims the rest. Tap a box for
    its inclusive/self counts, steps, callers, the callers and callees of
    its function aggregated over all its calls (sandwich), and "Focus",
    which re-roots the view at that call with a breadcrumb back to the
    root. A double click on a box (a double tap on a touch screen, or
    Enter on the chart with a box selected; the arrow keys move the
    selection: Up the caller, Down a callee, Left and Right along the
    row) opens its function in the code browser: the Page tab at its
    first instruction with the symbol's header line above it, and the
    Source panel at the function's line when the DWARF has one (the
    frame of the inline chain that is the function itself), as one
    history entry (one open per double click or tap, also when the open
    itself is slow), so Back returns to the Calls tab with the same
    window, scroll, selection, focus and orientation. Boxes with no
    symbol (BIOS and setup code, kernel code without a symbol), the
    merged columns (a press zooms into them) and the empty area do
    nothing. Rows scrolled out of view keep the
    names of the calls above the window's middle in a strip at the top.
    "follow" keeps the current step and the running call's row in view in
    slow motion, scrolling only when it leaves the visible band; a manual
    pan turns it off.
  - *Call tree*: like `perf report --children` (inclusive %, self %,
    calls), sorted by inclusive count, collapsible, with a search box; the
    root is the whole run from the kernel entry. With more than one task
    the outermost calls sit under one row per task ("task 1: init (pid
    1)", like perf's `--sort comm`); the JSON export carries the task
    number on those nodes.
  - *Top 30*: the 30 symbols with the largest inclusive count (recursion
    counted once), call edges between them (calls through hidden symbols
    are attributed to the nearest shown caller), layered by how many shown
    symbols are above them; edges pointing up are dashed. A double
    click on a symbol opens it as in the timeline.
  *Task names*: a task is named "comm (pid N)" from its `task_struct`,
  read from guest RAM with the member offsets from the kernel's DWARF
  (the types of D3: `current_task`'s type, so a kernel whose
  `task_struct` was cut down still works). The running task is read
  through the per-CPU `current_task` (CPU 0's copy). When a task switches
  away the stepper notes the `task_struct` that `current_task` still
  names at that moment (`__switch_to` sets the next task after the stack
  switch the stepper sees); while the task lives (its stack region still
  belongs to it) that `task_struct` is read again at every look, so a
  name changed by exec shows (the minified Linux's pid 1 starts with its
  parent's name "swapper" and is "init" once it has run /init). Tasks
  that switched away before the types were loaded are found in the task
  list (`init_task.tasks`, by `task_struct.stack`) when the kernel has
  that list (Debian yes; the minified Linux's `task_struct` has no
  `tasks` member, but its two tasks are the boot task, which is
  `init_task`, and the running one). A task that exited keeps the name
  it had when it last switched away. Without DWARF types (hello, an
  imported System.map) or before the kernel's own code runs, the old
  guess is shown and the tooltip says why: the boot task, else the
  task's thread function. The Debugger shows the running task on a
  "task" row above the call stack (comm, pid, `task_struct` address,
  "Watch" puts `*current_task` in Variables). The browser test reads the
  same fields with gdb's offsets (`ptype` of the -g ELF) from guest RAM
  itself and compares: the running task, every live task, and for
  Debian every task on the task list.
  "hide interrupts" (on by default) hides interrupt and exception frames
  (in the call tree: one "(interrupt and exception handling)" entry).
  JSON has the transitions and the call tree, DOT the transitions. For the
  minified Linux at `?speed=full` (before it dropped calibrate_delay):
  2,024 calls, 264 symbols, 723 transitions; now 1,751 calls, 245
  symbols, 665 transitions.
- **Snapshots.** "Save snapshot" calls `emulator.save_state()`, sends the
  state (transferred, not copied) to snapworker.js, which compresses it
  with LZ4 and stores it in IndexedDB (`mkb-snapshots`, one record per
  snapshot with the compressed state as a Blob), so snapshots survive a
  reload (snapshots.js). The LZ4 blocks come from lz4-wasm 0.9.2 (lz4_flex
  in WebAssembly, vendored in `site/lz4/`); lz4frame.js writes the LZ4
  frame format around them (4 MiB independent blocks, content size), so a
  download, `.v86state.lz4`, is read by `lz4 -d`. lz4_flex has one
  compressor, LZ4's fast one: what `lz4 -1`, the tool's default, runs; each
  row says "LZ4 level 1, N ms; save_state M ms" and the status line repeats
  it. Snapshots stored before this change are gzip
  (`CompressionStream("gzip")`, zlib's default level 6, which the stream
  API cannot change); they are still listed ("gzip level 6"), restored,
  diffed and downloaded as `.v86state.gz`. If the Worker cannot compress,
  the state is kept raw and the status says why. lz4js 0.2.0, the pure-JS
  LZ4 tried first, was dropped: `lz4 -d` refuses its 4 MiB blocks (a
  match too close to a block's end) and it compressed at a third of this
  speed.
  Measured (C1; Chromium 145 and Firefox 146 under Playwright on the 8-core
  test host, which another browser shared; medians of 3; state taken at
  Run to `hello_main` / `start_kernel`; compress and decompress times are
  the Worker's, gzip's were on the page):

  | kernel, RAM | state | gzip: size, compress, decompress | LZ4: size, compress, decompress | Save to listed (Chromium) |
  |---|---|---|---|---|
  | hello, 2 MiB | 1,495,016 | 94,168, 24 ms, 8 ms | 122,717, 2 ms, 8 ms | 46 -> 25 ms |
  | minified Linux, 2 MiB | 1,785,880 | 191,331, 36 ms, 13 ms | 266,922, 7 ms, 9 ms | 55 -> 30 ms |
  | Debian, 64 MiB | 23,009,252 | 14,107,828, 949 ms, 160 ms | 16,806,605, 148 ms, 113 ms | 1,116 -> 228 ms |
  | Debian + initrd, 128 MiB | 28,450,788 | 19,513,050, 1,190 ms, 185 ms | 22,264,056, 155 ms, 138 ms | 1,348 -> 284 ms |

  Firefox 146: Debian 64 MiB gzip 1,699 ms, LZ4 567 ms (Save to listed
  1,972 -> 884 ms); decompress 270 and 284 ms. LZ4 files are 19% (Debian)
  to 40% (minified Linux) larger. `save_state()` itself took 46 to 74 ms
  (Chromium) and Restore's `restore_state()` 0.4 to 0.6 s for Debian with
  either codec; no Save made a main-thread task over 50 ms with either. Each gets a default name
  (kernel, the instruction count, the symbol at EIP, the time); tapping
  the name renames it (Enter or leaving the field saves, Esc cancels).
  Each is tied to the kernel it was taken with: the SHA-256 of the bzImage
  (and of the initrd, if any). Snapshots of another kernel are listed with
  "Switch to NAME" instead of Restore. Each row shows size, raw size and
  ratio, and has Restore (decompressed in the Worker; the stepper's count
  and the page's clock set back to the snapshot's, then
  `emulator.restore_state()`, then v86's instruction counter set back to the
  snapshot's: v86 does not keep it in the state), Download and Delete; "Delete all" asks twice.
  Every count the page shows is the stepper's: the Machine tab's count line
  and counters table, the run badge's menu, the Reverse line, snapshot
  names and rows, the diff summary and the "This position" bookmark (X2).
  v86's instruction_counter runs a few dozen ahead of it (86 or 87 at the
  first Hello lines of hello and the minified Linux); a snapshot and a
  position bookmark keep it too, for Restore, Replay and to tie a bookmark
  to the snapshot of the same state. Until X2 the snapshot and bookmark
  names showed v86's number; names saved then keep it, and a bookmark
  saved then (it has no stepper count) lists with v86's number. The
  line under Save shows how many are stored, their total, the count for
  this kernel and `navigator.storage.estimate()`; the first store calls
  `navigator.storage.persist()`. A write that fails (QuotaExceededError, or
  no IndexedDB at all: a private window, blocked site data) keeps the
  snapshot in memory (the last 8) and says so.
  Restoring found a v86 0.5.471 bug: `CPU.set_state` assigns
  `last_result`, `fpu_status_word` and `mxcsr` to plain arrays instead of
  writing them into wasm memory, so the lazily computed flags (ZF, SF, PF)
  of a restored CPU came from the result before the restore (EFLAGS 0x2
  instead of 0x57 in the test). `v86RestoreFix` (cpustate.js) copies them
  into wasm memory after every `restore_state()`, also the fast-forward's.
  A second one (B1): `PCI.set_state` moves the I/O ports of every BAR slot
  whose saved value has bit 0 set through `pci_bars[slot]`, but the IDE
  controller has no BAR for a channel without a disk and its config space
  keeps the initial I/O bit there until SeaBIOS writes the BAR. A state
  saved at power-on (the reset vector) threw "Cannot read properties of
  undefined (reading 'original_bar')". `v86PciFix` (cpustate.js) puts an
  empty BAR in each missing slot while `set_state` runs; `v86Restore` does
  both fixes around every `restore_state()`.
  A snapshot is a point on the virtual-clock timeline (D1): v86's PIT and
  RTC keep absolute times in the state and `set_tsc` derives the TSC offset
  from the clock at the moment of the restore, so the snapshot records
  `CLOCK.now()` and the stepper's count, and Restore puts both back before
  `restore_state()`. Before that the clock ran on from where the machine
  was when Restore was pressed, and stepping on from a restored snapshot
  gave other timer interrupts than the first time (minified Linux, 500,000
  steps after a restore: 2 IRQ0 instead of 1). Snapshots saved before D1
  have no clock and restore as before.
  Delta snapshots (R1). The page keeps two 32-bit hashes per 4 KiB page
  (FNV-1a and a multiply-xorshift over the page's 1,024 words) of the last
  snapshot saved or restored. The Worker computes them for every save from
  the state itself, so the page's main thread does no more than
  `save_state()`. The next save of the same kernel and RAM size compares
  the hashes and stores a delta: v86's state with `[77]`/`[78]` holding
  only the pages whose hashes changed (a page that became zero included)
  and the info block's `mkb_delta_of` naming the base; CPU, devices and
  VGA memory stay v86's own buffers. A save is full when there is no base
  (the first snapshot after a load, another kernel, another RAM size, a
  base kept in memory only while this browser stores), after 31 deltas in
  a chain, or when more pages changed than the state has non-zero pages.
  Restore, Download and the diff rebuild a delta in the Worker: the full
  snapshot's RAM, each delta's pages on top in order, then the delta's own
  state with v86's `[77]`/`[78]` for that RAM, which `restore_state()`
  reads, so a download is a full state that `lz4 -d` reads. The hashes of
  the restored RAM come back with it, and the next save is a delta of the
  restored snapshot. A diff of a delta and its base compares only the
  delta's pages. Deleting a base first rebuilds each delta of it: a delta
  of the base's base with the pages that differ from it, or a full
  snapshot when the deleted one was full. The row says "delta of #N: K
  pages changed" and the raw size of the delta's state next to the full
  state's; the storage line counts the deltas. Snapshots stored before R1
  are full and stay as they are.
  Measured (R1; Chromium under Playwright on d-claude, 4 cores; Debian with
  64 MiB, JIT fast-forward to `startup_32`, then stepped; one save after
  every 10 M instructions, then every 1 M): the full snapshot is 17,282,308
  bytes stored (23.5 MB state, Worker 97 ms); the ten deltas 10 M apart
  are 40 KB to 5.3 MB (18 to 1,878 pages, median 226), 13.0 MB together;
  the same ten saves as full snapshots (before R1) were 16.8 to 17.4 MB
  each, 172.0 MB together. Worker 15 to 83 ms per delta, 79 to 105 ms per
  full save; the
  deltas 1 M apart are 31 to 33 KB (14 to 18 pages). Restore: 322 ms for
  the full snapshot, 335 ms one delta deep, 433 ms 5 deep, 531 ms 10 deep,
  557 ms 15 deep, each with the RAM's SHA-256 as at the save. The download
  of the 15th delta (the full state rebuilt and compressed again) takes
  316 ms in the Worker and is 17,404,608 bytes.
- Reverse execution in stepped mode (R2, reverse.js): Step back (the run
  bar, and the Debugger's Step back with the instruction count) and Back to
  (reverse continue to the Run to field's function, address or file:line).
  While the page steps the CPU on the virtual clock it keeps a checkpoint
  before a slice whenever half a second of stepping has run since the last
  one (`?revk=N`: every N instructions): v86's `save_state()` packed in the
  snapshot Worker as an R1 delta of the checkpoint before (every 8th one
  full), plus what lives outside v86's state (the count, the clock's base,
  count and rate exactly, J2's RTC start and generator, v86's instruction
  counter, the VGA text and lines the stepper mirrors, idle time, IRQ0
  count, the input log's length). The last 32 (at most 256 MiB packed) stay
  in memory; the oldest group of 8 goes first. Step back restores the last
  checkpoint at or before the target and steps forward to it; Back to runs
  each stretch between checkpoints again from the newest back, watching for
  the addresses, and stops at the last hit before now (the start of the
  history when there is none). Below the furthest count reached the
  stepper re-runs (Stepper.rerun) without recording again: the coverage,
  jump paths, symbols and Calls stay as they were at the furthest count and
  are not counted twice; the end, the prompt, panic() entered, exit and the
  milestone lines come back as the count reaches them, with the stops they
  made. While stepped back the Debugger's "previous", path and recorded
  call stack (the frames below the unwound ones) are not shown, and the
  Calls timeline still ends at the furthest count with now marked. Keys
  typed in the stretch go in again at their counts (replay.js INPUT.redo).
  Typing, the JIT or a clock change after stepping back go another way from
  there: the checkpoints, calls and task switches recorded ahead are
  dropped and the open calls closed there (a gap, as for a stretch the JIT
  runs). The history starts anew after a Run to with breakpoints or the
  fast-forward ran the JIT, a replay ran it, a snapshot restored, a clock
  change, a new machine; real time keeps none. Stepped checkpoints are not
  kept for the count at full speed (the JIT takes over from it). v86 0.5.471's `set_tsc` sets a restored
  TSC off by the offset in effect before the restore: after stepping back,
  SeaBIOS's TSC calibration came out one different and a byte of its data
  differed further on. And as shipped a restored machine does not run on
  under the JIT as the original did (R3: v86's JIT walks a page's entry
  points in hash-map order, and every new map takes the next hash key, so
  the order depends on how many maps came before; compiled code that is
  already there changes where the JIT's slices end too, so timer interrupts
  land elsewhere). The page's `v86.wasm` is built from v86's source with
  `v86-det.patch` (`gen-v86.sh`, R4): hash maps with a fixed hasher,
  `set_tsc` from the clock (a restore with the clock put back first gives
  the TSC as saved; its extrapolation of repeated readings off from there) and `jit_reset_hidden()`, which puts the JIT's cache,
  maps and free table indices, the TLB and the TSC's extrapolation into one
  canonical state. The page calls it after every restore (stepping back, a
  snapshot's Restore, the fast-forward's slice) and after every snapshot it
  saves, and logs it in the run (J4) so a replay resets at the same count.
  From a snapshot the JIT then runs as it did from there the first time:
  every slice end equal from Debian at 1.0e9 to 2.55e9 and Debian+initrd at
  2.5e9 to 3.3e9, restored in the same page, a reloaded one or a fresh page
  that booted to the point itself (test suite `jitsnap`). A JIT run after
  stepping back or after a Restore no longer taints the run's replay.
- Reverse execution at JIT speed (R5). While the JIT runs on the virtual
  clock (jitLoop) the page keeps checkpoints too: one where a stretch the
  JIT runs starts after stepping, then one about every 3 s of JIT running
  (`?revjitk=N`: every N instructions), each a `save_state()` followed by
  `jit_reset_hidden()`, logged with the run (J4) as a snapshot's reset is.
  The 3 s is an estimate from what the JIT did (2.2 ms per million
  instructions, 1.2 ms per thousand calls of compiled code, from
  `v86-det.patch`'s `jit_stats()`, and at most 1.5e9 instructions apart):
  with measured time the resets, and with them the JIT's slice ends, came
  at other counts every run. Until R6 the estimate took 4 ms per million
  and at most 500 M: the bzImage decompressor (2.2 ms per million on
  d-claude) got a checkpoint every second.
  The page also notes which stretches of the run the JIT ran and which
  were stepped (`REV.segs`). Step back restores the last checkpoint at or
  before the target and runs each stretch again the way it ran: the JIT
  stopped at the very instruction by the patch's instruction budget
  (`jit_set_budget`: compiled code does not enter a basic block that would
  cross the target, cycle_internal interprets the rest with v86's counter
  left where compiled code reads the clock from, and main_loop runs no
  timers there unless the slice ends there anyway), or stepping. Step and
  Continue while stepped back where the JIT ran ahead go forward on the
  recorded run the same way (the stepper would run another timeline); Run
  to and typing go another way from there. Back to looks for its addresses
  in the stretches that were stepped only and says how many instructions
  the JIT ran unwatched. Measured (gate, d-claude, Chromium): from a
  checkpoint at 2.0e9 on Debian and at 3.0e9 on Debian+initrd (initramfs
  user mode, where R3's stepper reproduced 0 of 150 JIT slices) to 9
  targets each (the slice end minus 1 and minus 1,000, and 7 inside the
  window), the state reached by restore plus budget equals a second such
  run, a page that ran straight there without a restore, and a run with the
  budget at the start of the stop's compiled call followed by v86's
  interpreter in JS (registers, EFLAGS, segment registers, CR0-4, RAM,
  clock, and the whole `save_state()`); the budget at a slice end gives the
  live run's state there. The budget costs the JIT about 8% (Debian reset to
  2.5e9: 366 and 367 MIPS without, 340 and 338 with), the slice ends and
  RAM unchanged.
  Diff: pick two snapshots of this kernel, or one and "now" (a
  `save_state()` taken for the diff). snapworker.js decompresses and
  compares them in a Worker (the page's main thread only does what Save
  does). After an answer the Worker keeps no decoded state: a diff keeps
  both sides' bytes of the pages it lists (what the hexdump and the Page
  tab ask for), where it kept two snapshots and "now" decoded before (128
  MiB after a Debian diff with now). It reads v86's state layout (src/state.js of v86 0.5.471): a
  16-byte header of four int32 (magic 0x86768676, version 6, total length,
  JSON length), the JSON `{ buffer_infos: [{ offset, length }], state }`,
  then the buffers from the next 4-byte boundary at their offsets; a typed
  array in `state` is `{ __state_type__, buffer_id }`. The CPU's array
  (src/cpu.js `get_state`): [0] RAM size, [2] segment bases, [10] CR0-7,
  [26]/[27] flags and the pending-flags mask, [37] the linear EIP, [39] the
  eight general registers, [40] the selectors, [77] the non-zero pages
  packed in order, [78] their bitmap (bit p & 7 of byte p >> 3). RAM and
  the registers come from the state; EFLAGS from `get_eflags()` at save
  time when flags are pending; the instruction count, EIP's symbol and the
  VGA text lines from what the page read at save time. The diff shows the
  instruction counts and EIP symbols, the registers that changed (old and
  new), the screen lines that changed, and the changed 4 KiB pages grouped
  by memory-map region or ELF section with their symbols and the bytes
  changed per page. "hexdump" shows the page's two sides next to each other
  (rows without a change left out; yellow bytes differ); "Page tab" opens
  the page with that side's bytes (the boxed line is that side's EIP, yellow
  bytes differ from the other side) and a note with "Show live memory";
  Back returns to the diff. With 64 MiB of RAM at a 4x CPU throttle the
  longest main-thread task of a diff was 51 ms (suite snapdiff).
- **Settings.** Everything the page remembers in this browser, each with
  an explanation:
  - "Compact tabs: emoji only" (`mkb-compact-tabs`): the tab buttons show
    only their emoji, the name is their tooltip (hover, keyboard focus,
    long press) and their accessible name. On by default at 400 px and
    less, where the names take three rows; there the nine emoji share one
    row (38 px each at 390 px, 30 px at 320 px). Off on wider screens.
  - Speed after the kernel entry (`mkb-speed`), clock (`mkb-mips`) and
    count (`mkb-count`): the same controls as in the Machine tab, which
    remembers a change made there too; `?speed=`, `?mips=` and `?count=0`
    override them for one visit.
  - Remembered for each kernel, listed from localStorage with a Forget
    button each: imported symbols (`mkb-map-<SHA-256>`; forgetting the
    current kernel's reboots it with its own symbols), command lines
    (`mkb-cmdline-<SHA-256>`; the current kernel's goes back to its
    default for the next Boot), watch expressions (`mkb-watch:<kernel>`),
    the measured instruction count to Still alive for the ETA
    (`mkb-ref-<kernel>-<clock>`, written once per boot), and the decoded
    DWARF of imported vmlinux files in IndexedDB (`mkb-dwarf`). Any other
    `mkb-` key is listed too, as kept by this page.
  - "Reset all settings" forgets all of it and goes back to the defaults.
    The service worker's offline copy of the site stays.
- **About.** What the page is, how the counting works, and the legend:
  a sample of every colour and mark of the page drawn with the classes
  the page itself uses (so light and dark and later style changes stay
  in step), with what it means and where it appears. The memory region
  and section swatches and the Calls tab's subsystem colours are drawn from
  the same tables as the Memory tab and the Calls tab. Code at EIP and the
  Page listing link to it ("Legend"); the link is a jump, so Back returns.
  `check-legend.py` (run with the site build) fails when style.css gives
  a class a colour, background, outline, stroke, dash, decoration,
  opacity or italics and the legend has no sample of it, unless the
  script names it page furniture with a reason, or when a colour token
  is defined and unused.

**Yellow lines.** An instruction line in Code at EIP or the Page listing
is yellow when guest memory holds other bytes there than the build's
disassembly (disasm.json). Its bytes are a mark with a popover (hover,
tap, Enter) that names the case, decided in `diffTip` (listing.js):
vmlinux is not in place yet: the minified Linux's bzImage loads a
121-byte relocation stub at 0x100000 with vmlinux right after it, and
the stub moves vmlinux down over itself right after the kernel entry,
so until then every instruction of the kernel is yellow (the build's
bytes are found 0x79 bytes higher; the shift is read once from the
bzImage and disasm.json, 0 for hello); a Run to breakpoint: the fast Run
to writes HLT bytes over the target instruction while the JIT runs to
it (fastforward.js `ffBreaks`) and puts them back when it stops; zero
memory; anything else is a change at run time (patched code, freed
`.init` memory reused, a stray write). The probe behind this: on hello
nothing ever differs; on both minified builds 47,521 of 48,069
instructions differ at the reset vector and at the entry, none at
start_kernel or at the end of the boot (nothing is patched and
`.init.text` is not overwritten). Yellow bytes on a line that is otherwise the
build's (or in a hex row) changed since the last memory scan and say
so; while stepping the Page tab follows EIP, so they show for example
in slow motion over the relocation stub, right after it moved vmlinux. Live decode compares nothing (it
shows what is in memory), and a kernel without disasm.json (Debian, an
imported vmlinux) has no yellow lines. Yellow registers in the Debugger
changed since they were last shown.

**Back and Forward.** Every jump you make is an entry of the browser's
history: a symbol, address or branch target link, a jump source's "go
there", a file:line (Source panel), a Source panel address, the symbol
index, the page arrows, a page of the Memory grid, a call stack frame, a
Code at EIP line, a Source tab function or file, a Calls node, Run to
file:line from the Source panel. Each entry keeps the view you left: the
tab, the page, the listing's scroll and marked instruction, the Source
panel (open or closed, file, picked line, scroll) and the window's
scroll; it is captured again when you leave it, so Forward returns to it
as you left it. Back and Forward are in the menu of the toggle at the
bottom right (H1, below), enabled once there is a view to go to, and
their tooltips name the view they go to (`Back to
hello_main+0x1e`). Alt+Left and Alt+Right do the same unless the VM
screen was clicked last (then the keys are the VM's), and so do the
mouse's back button and a phone's back gesture: all of them go through
`popstate` in the same document, so the VM keeps running. The first jump
also turns the entry the page was loaded in into a guard: going back past
the first view shows it again instead of leaving the page; a second back
leaves. Following EIP while stepping only replaces the hash and adds no
entry. The navhist suite (test_browser.py) makes one jump of each kind in
hello, goes back through all of them by every means and forward again,
compares each view, and checks stepping, the VM screen's keys, back past
the start with the VM running, and a 390 px phone: after each jump and
each Back, and with the listing scrolled into the strip above the open
Source panel, the buttons cover no text of a listing line on screen (light
and dark). On 7967b0fc8 they covered the right end of the lines there.

**The menu toggle (H1).** One small fixed button at the bottom right of
every tab (`#runbadge_toggle`; left of the Source panel, on a phone above
it, and the listings keep its column free) shows at a glance what the VM
does: three bars (it opens a menu), a dot and a word. The dot is green and
pulses while the CPU runs, with the speed under it (1/s up to full); blue
and pulsing while the boot fast-forwards with the JIT (JIT); hollow when
paused (paused); a grey square when the kernel halted at the end of its run
(halted); a red square at a kernel panic (panic); dotted before a kernel
boots (off). Under `prefers-reduced-motion` the dot does not pulse; the
shape, the colour and the word still tell the states apart. It is drawn
with the Debugger's redraw (drawDebugUi), so it adds no work per
instruction. A click or tap opens its menu: the run state in words with the
instructions stepped from reset (a click opens the Machine tab), Pause or
Continue, the "new version" notice of the PWA with Reload (the toggle gets
a pink dot then, so the notice shows on every tab), and Back and Forward.
The toggle has aria-expanded; Esc closes the menu and gives the focus back
to the toggle, and so does a press anywhere outside it. It replaces the
always-visible Back and Forward box (N1) and the one-line run status next
to the tab bar (U5). The About tab's legend has a sample of each state.
Suite runbadge checks it.

**EIP in the Memory tab (M1).** The square of the page that holds the next
instruction gets a blue box (`#pages_eip`, the listings' EIP colour with a
ring of the background, so it reads on every region colour) and the page
ESP points into a dashed one (`#pages_esp`, the stack). Both addresses are
physical, the one the Debugger shows: CS base + EIP (SS base + ESP) through
the page tables once paging is on, the linear address before. An EIP and an
ESP label sit left of their rows (in a gutter, away from the menu toggle),
with a popover on hover, tap or Enter. The region bars get a frame around
the region holding EIP and a tick where it is. The line above the grid says
`EIP 0xc0126280 (phys 0x00126280) start_kernel, page 0x126 · ESP ...`; the
symbol+offset and page is a button that opens the Page tab at EIP (Back
returns), and the stack's page opens the Page tab at ESP. The boxes are
elements over the canvas: following EIP moves them and redraws nothing
else; they are drawn with the Debugger's redraw (drawDebugUi) and only while
the Memory tab is shown. At full speed (JIT) the line says so and the marks
come back when the CPU stops. The About tab's legend has a sample of each
mark. Suite memeip checks it.

## Offline and installing

The page is a Progressive Web App: browsers offer to install it (Chrome's
"Install app", "Add to Home Screen" on a phone), and after one visit it
works without a network.

- `manifest.webmanifest`: name, start_url and scope `./` (the site's
  directory, `/minimal-kernel-build/` on Pages), standalone display, the
  light theme's background colour, icons of 192 and 512 px and a maskable
  512 px one (`icons/`, drawn by `gen-icons.py`: a chip with a prompt in
  the dark theme's colours). index.html has a theme-color for light and
  one for dark.
- `sw.js`, the service worker, at the site's root so its scope is the
  whole site. At install it keeps the app shell (index.html, the scripts,
  style.css, kernels.json, v86 with its wasm and BIOSes, the manifest and
  icons) and the bzImage, symbols.json and disasm.json of hello, hello-os
  and both minified Linux builds, about 6.6 MB: those kernels boot offline
  even if only one of them was opened. Four requests at a time, so the
  precache does not crowd out the page's own loads. Everything else (DWARF shards, C
  source, Debian's bzImage and initrd, the iced disassembler) is kept when
  the page first fetches it, unless the origin's storage is 80 % full
  (then the file is not kept and nothing else changes).
- One cache pair per deploy (`mkb-shell-<commit>`, `mkb-data-<commit>`).
  The workflow's `stamp.py` puts the commit into sw.js (`const V`) and
  `?v=<commit>` on every script and stylesheet of index.html, so a deploy
  is a new service worker; once it takes over it deletes the other
  deploys' caches. Files with this deploy's stamp come from the cache
  first; the page itself (a navigation), version.json and anything
  unstamped come from the network first, the cache only offline, so a
  deploy is never hidden behind a cached page. A local checkout (`V =
  "dev"`, nothing stamped) is network first for every file. A Range
  request answered from the cache gets the bytes it asks for (206).
- Offline, a file that was never fetched online gets a 503 from the
  worker; the page says "... is not available offline yet" in the top
  bar (`#pwa_notes`) and, for a kernel, in the status line.
- Updates (`pwa.js`): the page compares version.json with its own stamp
  when it loads, when it comes back online or into view, and every 5
  minutes. A newer deploy shows "A new version of this page is deployed
  (build ...)" with Reload, which lets the new worker take over (its
  caches replace the old ones) and reloads. A page that is already the
  new deploy lets the new worker take over silently.
- `check-pwa.py` (workflow, site job, after stamping): every precached
  file exists in the site, every script and stylesheet of index.html is
  precached with the stamp the page asks for, sw.js's commit is
  version.json's, and the manifest is installable under the Pages
  subpath (start_url and scope resolve to the site's directory, each icon
  a PNG of the size it claims).

### Installing it for real (test_pwa_install.py)

Headless Chromium never offers to install a page, and its
`Page.getInstallabilityErrors` answers `[]` even for a page with no
manifest, so the `pwa` suite cannot tell an installable page from one
that is not. `test_pwa_install.py` runs Chromium with a window under Xvfb,
a fresh profile per case, `--bypass-app-banner-engagement-checks`, and
asks for four pieces of evidence:

1. `beforeinstallprompt` fires (caught by an init script);
2. `Page.getInstallabilityErrors` is empty and `Page.getAppManifest`
   parses the manifest with no errors or warnings, scope and start_url
   the site's directory;
3. `PWA.install` installs it, `PWA.getOsAppState` knows its manifest id,
   and `chrome://web-app-internals` lists it with our name, scope,
   start_url, manifest id, display standalone and the three icons;
4. `PWA.launch` opens it in its own window: `(display-mode: standalone)`
   matches there and hello boots to "Hello, World!". The case saves the
   app's page and an Xvfb screenshot of the whole display
   (`test-screenshots/pwa-install-*`), which shows the app window with
   its own title bar and no tab strip or address bar.

Plus the site's own requirement: a service worker controls the page.
Two details of the DevTools protocol: the `PWA` domain answers "wasn't
found" over `--remote-debugging-port` (it works over Playwright's pipe),
and `PWA.install` records the user's choice as "open in a browser tab", so
the test sets "open in a window" (`PWA.changeAppUserSettings`) before the
launch, as the install dialog does by default.

Without `--base` it serves a deployed copy of the site (as the `pwa`
suite does) at `http://localhost:PORT/minimal-kernel-build/` and four
broken copies, each of which must fail for its own reason, or the test
fails as not discriminating:

| copy | Chromium 148 and 156 | the test says |
|---|---|---|
| the site | installs, launches standalone | pass |
| manifest link removed | no beforeinstallprompt, installability error `no-manifest`, no manifest URL | fail |
| icons 404 | no beforeinstallprompt, installability error `no-acceptable-icon` (`PWA.install` still installs it with a generated icon); the service worker does not install (its precache has the icons) | fail |
| service worker never registered | installs and launches: Chromium no longer needs a service worker or fetch handler to offer the install | fail on our own check (no service worker controls the page) |
| start_url `../elsewhere/` | manifest warning "property 'scope' ignored", scope and start_url /elsewhere/, `PWA.launch` refuses the site's URL | fail |

    xvfb-run -a site/test_pwa_install.py
    xvfb-run -a site/test_pwa_install.py --base https://d33.pl/minimal-kernel-build
    xvfb-run -a site/test_pwa_install.py --chromium /usr/bin/chromium --only site,icons-404

The workflow's `pwa-install` job runs both (the local copies with
Playwright's Chromium, then the live site once deployed) with
`xvfb-run`. Checked on host d-claude (Debian 13) with Debian's Chromium
156.0.8078.79 and Playwright 1.60's Chromium 148.0.7778.96, the same
results with both; that host has no colour emoji font, so the tab emoji
are boxes in its screenshots.

## Stepping and boot counters

v86 0.5.471 runs guest code in `main_loop()`, at least 100,003 instructions
per call, mostly through its JIT, and exports no single-step function
(neither `v86.wasm` nor `v86-debug.wasm`; `cycle_internal` and
`do_many_cycles_native` are inlined into `main_loop`). Its release
`v86.wasm` still has a name section, which names two internal functions:
`v86::cpu::cpu::read_imm8` (fetch the byte at EIP through the TLB / page
walk, raise #PF on a fault, EIP += 1) and `v86::gen::interpreter::run`
(execute one instruction given its first byte). `v86patch.js` adds both to
the module's export section when the page loads it (`patchV86Wasm`, about
20 ms; the code section is untouched, so the checksum in `gen-v86.sh`
still covers what runs; the build keeps npm's v0 symbol names, which these
lookups need) and `Stepper.run()` does per instruction what
v86's interpreter loop `jit_run_interpreted` does: `previous_ip = eip`,
`read_imm8`, `run(opcode | is_32 << 8)`, `instruction_counter += 1`.
Timers and interrupts run every 1024 instructions and whenever the CPU
halts, as `main_loop` does. With the v86 loop stopped (`emulator.stop()`),
JavaScript drives the CPU:

- **Default boot.** BIOS, option ROM and the real-mode setup are stepped
  as fast as JavaScript can (about 1.4 million instructions, 0.3 s) up to
  the kernel's 32-bit entry at 0x100000 (where v86 puts the 32-bit part,
  whatever `code32_start` says; it is 0x100000 for both kernels). The top
  bar then says "Entered the kernel at 0x100000 after N instructions from
  reset", the speed switches to 1k instructions per second and the
  counters count live from there: hello reaches "Still alive" after 432
  instructions (154 for the -Os hello-os; it prints below the BIOS text instead of clearing the
  screen, see hello/README.md), a fraction of a second; the minified Linux needs about 723,000
  at -O0 (about 12 minutes; the -Os minified-linux-os about 132,000, 2 minutes 12 s),
  so the Machine tab shows an ETA (from the count this
  browser last measured, else a built-in estimate) and the symbol the CPU
  is in.
- **Full speed.** `?speed=full`, or picking "full" (the menu says what it
  does: "full (stepped)" or "full (JIT)", see "what decides a run", way.js; the choice is
  kept in `localStorage`; `?speed=` overrides it): with **count** on, the
  whole boot is stepped in the background from the reset vector until
  "Hello, World!" and "Still alive" are both in VGA text memory at 0xb8000
  (the page wraps v86's MMIO write handlers for 0xa0000-0xbffff and keeps
  a copy of the text page), at about 4-7 million instructions per second
  in headless Chromium, then v86's JIT runs.
- **speed**: full (v86's JIT; counted on the virtual clock) or 10M, 1M, 100k, 10k, 1k,
  100, 10 or 1 instructions per second. The Machine tab shows the speed
  actually reached, from v86's instruction counter (JIT and stepping
  alike) sampled 4 times a second, over a window (4 s in slow motion,
  where one drawing of a new page's listing can hold a phone's main
  thread for 2 s, 1 s otherwise) that starts
  at the last Boot, Pause, Continue, speed change, kernel entry or the
  tab being shown again; for the first half of the window it says
  "measuring" (a one-second window showed "0/s" at 1/s while running,
  and the fast-forward's rate right after the entry). Continue and a speed
  picked while running run the first instruction at once. JavaScript stepping tops out around 5M/s on a
  fast desktop, so 10M/s shows about that; 1M/s and up run in the message
  loop and redraw 10 times a second. In a hidden tab (no animation
  frames) the slow stepping runs on a timer with the step credit of the
  time that passed, so it keeps the set rate where the browser runs the
  timer at least once a second; when a phone freezes the tab it stops
  and goes on when shown again. The step credit counts the real time
  since the last frame, however long drawing took (at most a second's
  worth at once). Stepped speeds update the screen, the registers and
  counters when an instruction has executed (and 4 times a second for
  the clock); the views that follow EIP (the grid's flashes, the Page
  tab on the page holding EIP, Code at EIP) are drawn when an
  instruction has executed since their last drawing, at most 5 times a
  second and after a pause as long as the last drawing took, so drawing
  takes at most half of the main thread. Stepping as fast as it can (a
  Run to that steps, counting, the way to the kernel entry) draws them
  too, every 300 ms or twice as long as the last drawing took, so Code at
  EIP and the Page tab never keep the box where the run started while the
  count goes on. RAM is re-scanned then (every 250 ms above 4 MB) so the
  pages written since flash in the grid. Where EIP is inside an
  instruction of the build's disassembly (the bytes there differ: the
  bzImage's relocation stub runs over vmlinux's startup_32 right after
  the entry) the Page tab boxes that instruction with a dashed outline and
  its tooltip says why; Code at EIP decodes those bytes live.
  Inside one page the Page tab moves its EIP mark and untints what has
  executed; it draws the whole listing again (observed counts) every
  4 s or six times as long as a drawing took, and when the page or its
  bytes change. When the run still falls below half the set speed the
  state line says so: "slow motion 1/s (reaching 0.4/s: too fast for
  this device)". At full speed (the JIT) the kernel's end, hlt with
  interrupts off, pauses the page with the end as stepping does (it
  showed "running (full speed, JIT)" at 0/s), and a fast-forward shows
  "speed: measuring" until it has a rate.
- **Pause / Continue / Step / Step N / Run to.** Run to takes a hex
  address, physical or kernel-virtual (minus the virtual-physical offset
  of `symbols.json`, 0xC0000000 for the minified Linux, 0 for hello), and
  stops before executing the instruction there; or a source line,
  file:line, and stops at the first of its breakpoint addresses (see
  "Line to address"); or a function name, and stops at the first
  instruction of every code symbol with that name. A target the CPU
  cannot stop at is refused and the CPU stays paused: a name that is no
  symbol (the message lists similar names: `hello` names `hello_main`),
  an address in the kernel's data (`.rodata`, `.data`, `.bss`) or inside
  an instruction of the build's disassembly. These used to run on to the
  end of the boot without a word (on a phone the screen then showed
  "Still alive"). A Run to that reaches the end without its target says
  so, and the paused screen's overlay shows the same note as the status
  line. Run to from a target goes on to its next hit (it used to stay put
  with the JIT). A stepped Run to checks the first instruction of every
  stepping slice: a slice that ended right before the target (time
  budget, or the slice that put "Hello, World!" on the screen) used to
  step over it. Suite `runto_phone` checks all of this on a 390 px touch
  phone at 1 and 10 instructions a second and on a desktop, and
  `--base URL` runs it against the deployed site. `?paused=1` starts
  paused at the reset vector.

The end of the kernel: both kernels' init ends; hello runs `cli; hlt`,
the minified Linux's init calls exit(0) and the kernel then panics
("Attempted to kill init!", not printed without printk). The stepper
notes the first `int 0x80` with EAX 1 (exit) or 252 (exit_group) and its
EBX, and records when EIP first enters `panic` (from the symbols) as the
"panic() entered" milestone, without stopping: a printk kernel still
prints its panic message. The run ends when the CPU halts with
interrupts off (the minified Linux's panic() halts: "Kernel panic (init
exited with code 0) after N instructions from the kernel entry. Machine
stopped here.", one instruction after the panic() entry; hello: "Halted:
hlt with interrupts off ..."), when "---[ end Kernel panic" appears on
the screen (below), or 50 million instructions after the panic() entry
with neither ("panic() entered, no end-of-panic text ...";
`?panicbudget=` changes the budget).

Distro kernels end with `---[ end Kernel panic - not syncing: ... ]---`
and then spin. The stepper's copy of VGA text memory covers the whole
32 KiB window at 0xb8000 (vgacon scrolls by moving the display start),
and its write hook checks each character as it is written: the "-" that
completes the line, the ":" after "Kernel panic - not syncing" and the
space after "(initramfs)" at the start of a row (Debian's initramfs
shell). Stepping stops at the instruction that writes the panic line's
last character, pauses, stops counting and shows "Kernel panic:
<message> (stopped where its last line was written)". The prompt pauses
the machine once, at the first halt after it (the shell waits for input),
with an "(initramfs) prompt" row in the counters. At full JIT speed on the
virtual clock the page runs the stepper from the slice (about 100,000
instructions) in which "Kernel panic - not syncing" appears, so the stop
is the same instruction; the prompt stops at the end of the first slice
that ends halted after it, or the stepper runs on to the next halt. So
the counts at these stops are the same in every run (test suite
`exactstop`); until J3 the page polled the screen 4 times a second and
the stop varied by up to ~1 M instructions (D0). With the "real time"
clock at full speed (v86's own loop) the page still checks 4 times a
second and stops where the run has got to ("(stopped by the page)").
Debian's 6.1 686 without an initrd ("VFS: Unable to mount root fs on
unknown-block(0,0)") stops 264,979,927 instructions after its entry when
stepped and 261,561,134 at full JIT speed (the JIT delivers timer
interrupts at its slice ends, so it is another timeline); with its
initramfs the prompt stops at 1,116,037,045 and 1,002,205,228. Under the
JIT the "panic() entered" row says "run by the JIT": the stepper takes over
inside panic().

The Machine tab shows which build is deployed: the workflow writes
`version.json` (commit SHA, commit date, subject, run id and number),
fetched with the same `?v=` stamp; without it the page says "local
build". The About tab shows the commit subject.

The counters: instructions from the first instruction at physical
0x100000 (the main column) and from reset until each line appears, until
exit() and until the end (panic or halt), and distinct physical addresses
executed, split into the kernel range (0x100000 to 0x100000 + `init_size`)
and the rest (SeaBIOS, VGA BIOS, the linuxboot option ROM, the real-mode
setup at 0x80000).

What "exact" means here: each count is the number of interpreter calls in
the run on screen. A `rep` string instruction counts once per v86 entry,
and v86 runs at most a page of iterations per entry (qemu's trace below
counts it once).

### Virtual time

v86 takes all device time (PIT, RTC, ACPI and APIC timers, TSC) from one
function, `v86.microtick`, which libv86.js sets at load time to
`performance.now.bind(performance)`. `clock.js`, loaded before libv86.js,
replaces `performance.now` with its own clock (the page times itself with
the saved original). While the stepper drives the CPU the clock is
virtual, like qemu's `-icount`: now = steps / (rate x 1000) ms, with the
rate set by the **clock** menu (10, 100 or 1000 instructions per
microsecond, default 10; `?mips=`; remembered). When the CPU halts with
interrupts on, the stepper moves the clock to the next timer event. A new
machine starts at virtual time 0, so device setup sees the same
timestamps every run. At full JIT speed on the virtual clock the page runs
v86's `main_loop()` itself, one slice (about 100,000 instructions) at a
time, the clock follows v86's instruction counter, and compiled code goes
live only between two slices (v86 instantiates its wasm asynchronously, so
as shipped a block goes live at a moment of wall time, which moves where
slices end and so where timer interrupts land). The page compiles each
block with `new WebAssembly.Module()` when v86 hands it over, so it is
ready when the next slice starts (R6: waiting for the asynchronous
instantiation there took about 1.4 s of an 8 s Debian boot). A full-speed run from the
same start repeats exactly, at the same speed as v86's own loop or faster
(Debian to 2.5e9 instructions in Chromium: 270-284 vs 239 MIPS; test suite
`jitdet`, which runs Debian on to its exact end-of-panic stop). "real time" in the menu restores v86's wall clock while stepping
and v86's own loop at full speed. The Machine tab shows the time and how many times
the PIT raised IRQ0.

The guest's other inputs from the browser follow the virtual clock too
(`clock.js` GUEST). v86's RTC reads `Date.now()` (at construction, in every
`timer()` call and on register B writes); on the virtual clock it runs from
a start date (`?rtc=` ISO 8601, default 2026-01-01T00:00:00Z) plus the
virtual time, so SeaBIOS's tick count at 0x46C and the kernel's date are the
same every run. RDRAND (v86's `get_rand_int`, `crypto.getRandomValues()`) and
the NE2000's MAC address come from a generator (mulberry32) started from
`?seed=` (default 1). The Machine tab shows the RTC, its start date and the
seed; a snapshot keeps the start date and the generator's state, and Restore
puts them back. With the real-time clock the guest gets the browser's date
and random numbers. Before this (D0) the stepped small kernels differed only
in the BIOS tick count, and Debian 30 M instructions after its entry in about
50 pages of RAM (test suite `guestin`).

The keyboard is the last input that comes at a moment of wall time: v86's
keyboard adapter hands each scancode to the PS/2 controller during the DOM
event. On the virtual clock `replay.js` (J4) holds the scancodes and puts
them in at the next boundary: before the next JIT slice (`jitLoop`), the next
stepper slice (`driverTick`, Step, the exact stops) or a Continue. Each batch
is logged with the stepper's count and the virtual time (a halted CPU lets
time pass without instructions, so the count alone does not name the
moment), and the log notes where the run switched between the JIT and
stepping (two different timelines, D1). A run is the boot settings (kernel,
RAM, command line, clock, speed, count, the RTC start date and seed), the log
and where it ended (count, clock, v86's counter, EIP, a hash of RAM and of
the VGA text). The Snapshots tab downloads it as `.mkbrun.json` and replays
it or a file; snapshots and position bookmarks keep the run up to them and
have their own Replay. Replay boots the same kernel with those settings,
stops each stepper slice at the next logged input (JIT slices end at those
counts anyway), goes on past the stops the run went on past (the initramfs
prompt), stops at the run's end and says whether count, EIP, RAM and screen
match. A JIT Run to (breakpoints) or a clock change mark the run as
replayable only up to there. The log also holds where v86's hidden JIT
state was reset (a snapshot saved or restored, stepping back: R4), and a
replay resets it at the same count. Runs recorded before R4 (version 1,
npm's v86 build) do not replay. With the
real-time clock nothing is recorded (test suite `replay`).

Before (real time): the minified Linux unmasks only IRQ0 (PIT, HZ=250),
so at 1k instructions/s the guest got a timer interrupt every few
instructions, and `calibrate_delay()` (which loops until jiffies advance)
made every count depend on the stepping speed: from the entry to "Hello,
World!" 454,040 and 607,884 in two full-speed runs, 274k single-stepped,
558k-1.18M in earlier runs; SeaBIOS (which waits on time) varied the
from-reset count by thousands. After (virtual, 10/us): the same numbers
at every stepping speed (full background count, 1M/s, 100k/s, 1k/s) and
on every reload; `test_browser.py` checks this. The kernel then still ran
`calibrate_delay()`, so its count depended on the rate (652,351 to
"Hello, World!" at 10/us, 4.1 million at 100/us, 24.1 million at
1000/us). The current minified Linux no longer does: 131,287 from the
entry to "Hello, World!" at 10, 100 and 1000 instructions per
microsecond alike (only the from-reset count, SeaBIOS's waits, changes:
1,538,758 / 1,873,311 / 5,228,820). At 1k/s its boot takes about 2
minutes 12 s from the entry.

Measured in headless Chromium (2 MB, virtual clock 10/us; identical in
every run):

| kernel | until | from 1 MiB | unique EIPs kernel / other | from reset | IRQ0 |
|---|---|---|---|---|---|
| hello (-O0) | Hello, World! | 234 | 43 / 7,770 | 1,405,984 | |
| hello (-O0) | Still alive | 432 | 52 / 7,770 | 1,406,182 | |
| hello (-O0) | halted | 441 | not measured | 1,406,191 | 2 |
| hello-os (-Os) | Hello, World! | 86 | 17 / 7,770 | 1,405,836 | |
| hello-os (-Os) | Still alive | 154 | 25 / 7,770 | 1,405,904 | |
| hello-os (-Os) | halted | 159 | 27 / 7,770 | 1,405,909 | 2 |
| minified Linux (-O0) | Hello, World! | 721,292 | 29,236 / 8,176 | 2,128,763 | |
| minified Linux (-O0) | Still alive | 723,158 | 29,377 / 8,181 | 2,130,629 | |
| minified Linux (-O0) | exit(0) | 723,554 | 29,377 / 8,183 | 2,131,025 | |
| minified Linux (-O0) | panic, stopped (hlt) | 723,660 | 29,403 / 8,184 | 2,131,131 | |
| minified Linux | Hello, World! | 131,287 | 10,026 / 8,171 | 1,538,758 | |
| minified Linux | Still alive | 132,006 | 10,111 / 8,171 | 1,539,477 | |
| minified Linux | exit(0) | 132,146 | 10,113 / 8,171 | 1,539,617 | |
| minified Linux | panic() entered | 132,198 | 10,121 / 8,171 | 1,539,669 | |
| minified Linux | panic, stopped (hlt) | 132,199 | 10,123 / 8,171 | 1,539,670 | 2 |

(The "minified Linux" rows without -O0 are the -Os product build, now
the minified-linux-os entry. The kernel was rebuilt since the qemu
cross-check below: 486 build, panic halts.)

### Cross-check with qemu

The runs below used real time on both sides. The comparable mode to the
page's virtual clock is qemu's `-icount shift=N` (2^N ns per
instruction; shift=7 is 7.8 instructions per microsecond, close to the
page's 10/us), not repeated here.

`qemu-system-i386 -m 2M -kernel bzImage -d exec,nochain -accel
tcg,one-insn-per-tb=on -D fifo` (QEMU 10.0.13) logs one line per executed
instruction with its linear PC. Two qemu runs per kernel; a script read the log from a FIFO (no
file on disk), mapped Linux virtual PCs to physical (minus
0xC0000000) and stopped at the same point as v86: the k-th execution of the
address whose store completed each line in v86. qemu runs its own SeaBIOS
build (Debian's) and v86 its own, so only the kernel part is comparable.

| kernel | until | qemu from reset | qemu from 1 MiB | v86 from 1 MiB | unique kernel EIPs qemu / v86 |
|---|---|---|---|---|---|
| hello-os (-Os) | Hello, World! | 5,812,951 | 86 | 86 | 17 / 17 |
| hello-os (-Os) | Still alive | 5,813,019 | 154 | 154 | 25 / 25 |
| minified Linux | Hello, World! | 6,039,379-6,041,101 | 224,766-227,330 | 273,966 (single steps) | 10,666 / 10,638 |
| minified Linux | Still alive | 6,040,512-6,042,036 | 225,899-228,265 | 274,894 (single steps) | 10,752 / 10,723 |

hello (re-measured after it stopped clearing the screen; the -Os build, now hello-os): the 154 kernel instructions are the same sequence in both. Linux:
the first instructions at 1 MiB are the bzImage's relocation stub, not
vmlinux; its `std; rep movsl` copies about 97 KB, which v86 enters once
per page (12 entries) and qemu logs once, so the raw sequences part at
instruction 29. With consecutive repeats of one address collapsed, the
two runs are the same for the first 17,558 instructions and part in
`early_identify_cpu` (the emulators report different CPUs). Kernel
addresses only qemu ran: 48 (17 of them in
`determine_cpu_tsc_frequencies`, the rest in the timer tick and paths that
depend on timing); only v86: 19 (8 in `early_identify_cpu`). Without
`calibrate_delay` and `delay_loop`, qemu ran 186,520 kernel instructions
until "Still alive" and v86 161,041; the rest of the gap is timer
interrupts and the CPU and TSC detection. qemu's count before the kernel
is about 4x v86's: different SeaBIOS builds and option ROMs, and both
wait on real time.

The scripts (`v86ref.py`, `qtrace.py`) are not in the repository; the
qemu runs used `timeout 120` and a FIFO, so no trace touched the disk.

## Memory events (M1)

Who touches which physical address, and when. `memevents.js` keeps a log of
three kinds of events:

- **cpu**: the CPU's accesses to physical addresses outside RAM
  (memory-mapped I/O: the legacy video window, the local APIC and I/O APIC,
  PCI BARs and expansion ROMs, the SVGA framebuffer, BIOS aliases). They
  come from `v86.wasm` (`src/rust/mev.rs` in `v86-det.patch`), reported from
  the interpreter and from compiled code alike, with the value read or
  written, EIP and EIP's physical address (shown as function and
  `file:line` where the kernel has symbols and DWARF).
- **device**: every RAM access of a device: DMA in both directions, the
  descriptors and rings a device reads and writes (IDE's PRD table,
  virtio's queues) and the 8237's transfers. v86's devices reach RAM only
  through `cpu.js`'s `dma_*` functions now (the patch's JS part: no device
  touches `mem8` itself); bulk transfers carry the byte count and a hash.
  v86 emulates no MSI.
- **emulator**: RAM written by the emulator itself through `emu_*`: the
  BIOS images, the kernel loader (real-mode part, protected-mode part,
  command line, initrd), a snapshot's restore and the page's own writes
  (`write_memory`, the fast Run to's breakpoints). The loader's writes are
  the first events, at count 0.

The position is the stepper's instruction count before the instruction
that caused the event. Compiled code adds a whole block to v86's counter,
so the patch has it store how many instructions of the current call ran
before an instruction that calls out (a memory slow path, an instruction
implemented by a function, port I/O); `mev_now()` is then exact in compiled
code, interpreted runs, the budget's interpreted tail and stepping. A Step
back to an event's position stops right before its instruction. The cost
with the list closed: one store before such calls (no call, no event); the
memory events code itself is off.

Region names come only from standards the guest itself uses, and each says
which: the IBM PC memory map (video memory windows, video BIOS, option
ROMs, system BIOS, interrupt vector table, BIOS data area), the BIOS's INT
15h E820h answers (observed at the real-mode `iret` of the guest's call),
PCI configuration mechanism #1 on ports 0xCF8/0xCFC (vendor and device,
the class code named after the PCI class table, BARs with their all-ones
size probe, expansion ROMs), the ACPI MADT and HPET tables or the Intel
MultiProcessor Specification's table when the firmware has them (v86's
SeaBIOS has the MP table, no ACPI), and IA32_APIC_BASE's power-up value.
An address no standard has named yet says so. What the guest told is kept
as observations with their positions (`MEV.obs`, `MEV.facts`): the order
in which the OS sized each BAR, every E820 entry.

The log is columnar and a ring (up to 262,144 events, the oldest dropped
first) in position order. `MEV.query({ from, to, page, initiator, write,
region, limit })` gives the matching indices, `MEV.event(i)` one event.
A Step back or a restored snapshot drops the events from the restored
count on (and the observations, so region names are as they were then);
running on records the same events again. The emulator's events at that
count that came before the machine ran on from it stay: they made the
restored state (the loader's writes before instruction 0 when instruction
0's checkpoint is restored; suite memtabs checks them in the log and the
Events table after such a rewind).

The Events tab (M4, below) shows them; it records from its first opening
on. `?memevents=1` records from the load and opens the tab.

**Checking mode** (`?memcheck=N`): every N instructions every 4 KiB RAM page
is hashed (`mev_hash_pages`, in wasm). A page that changed with no CPU
write and no device or emulator event in that interval is a failure
(`MEV.check.failures`: page, interval). The CPU's writes: `v86.wasm` marks
the pages for which it makes a TLB entry for writing (every CPU write to
RAM needs one, compiled code too) and its physical writes (page tables'
accessed and dirty bits, the BIOS alias at 0xFFF00000), and empties the
TLB at each interval. The test (`test_browser.py`, suite `memevents`) runs
it to the end of hello, the minified Linux (-O0 and -Os) and Debian, and
writes one byte behind the API's back, which must be the only failure.

## Live memory map (M2)

The Memory tab's "Live memory map" (`memmap.js`, closed by default, its
state remembered in this browser; `?memmap=1` opens it) draws the whole
32-bit physical address space on a Hilbert curve of 128 x 128 cells, so
addresses next to each other stay next to each other on the square. It is
cut at every region `MEV` knows and at the end of RAM: each region gets at
least 16 cells, RAM shares 60% of the rest by size and the other regions
the remainder by the square root of their size (a 16 MiB framebuffer
would otherwise dwarf 2 MiB of RAM), and stretches no standard names get
24 hatched cells each. Every label names its standard.

While it is open the page records memory events (the same log as the
list) and lights each event's cells in its initiator's colour, fading in
about a second: the CPU outside RAM with a pulse from the cell of the code
that did it (a ring marks it), a device in RAM from its PCI region (or the
map's edge), the emulator as a drop poured along the curve (the loader
places the kernel before the first instruction). The CPU's RAM writes are
not events; the map reads v86.wasm's checking-mode bitmap every frame (the
pages that got a TLB entry made for writing, which only a write makes;
`mev_track_begin` empties the TLB) and lights those pages too. Beside the
map, the colour text memory at 0xB8000 is drawn from the log's writes (CGA
layout, code page 437, the CGA palette): the characters appear as the
guest paints them, and the window follows the last row written. The story
lists, in position order, who touched each region first (per initiator
and source: the region of the code, the device, the emulator's reason)
with the function and file:line, and what the guest learned from the
standards (`MEV.facts`).

Time: live, the map follows the log; the slider moves through it event by
event; Replay plays it from the first event (the whole log in 20 s at 1x;
0.25x and 4x); Live goes back. A step back cuts the log and the map
follows. A click on a cell (or the keyboard: arrows, PageUp/PageDown by
region, Home/End, Enter) lists its events with "go there" (a step back to
the instruction) and file:line links. "Only first touch" lights each
region once per initiator and source, with callouts for the newest.

Cost: closed, nothing is recorded or drawn (the jitdet floor is unchanged).
Shown, live drawing is limited to about 20 frames a second; Debian at full
JIT speed to 2.5e9 instructions on d-claude ran at 0.91 times the speed
with the map closed (330.7 against 363.1 MIPS, 3.4 ms a frame). The test
(`test_browser.py`, suite `memmap`) checks the layout, the text rebuilt
from the log against the stepper's mirror of the screen, the story on the
minified Linux and Debian, Replay's drop, the slider, a click, the
keyboard, go there, only first touch, closing, that the events equal the
list's, and the cost. Labels wrap at spaces into lines of at most about
45% of the map's width and are never cut short (`MMAP.labelsDrawn` keeps
what was drawn; the suite checks it at 1280 and 390 px), and the text
inset after the BIOS's writes keeps its cleared cells black (only painted
characters glow).

## Quests (M3)

The Quests tab (`quests.js`, M4: before that a panel of the Memory tab;
`?quests=1` opens it) are seven challenges about the standards a PC boots
with. The page checks each one itself, from the memory events
(`memevents.js`), the machine's state and the live memory map:

| quest | standard | solved by | kernels |
|---|---|---|---|
| The loader's delivery | Linux x86 boot protocol | typing the bytes the loader put in RAM (command line, real-mode and protected-mode parts, initrd: the emulator's writes at instruction 0) | all |
| Read the ROM's signature | option ROM header | typing the video BIOS's length (0x55 0xAA, then 512-byte blocks at 0xC0002) | all |
| Where does RAM end? | E820 | clicking the map cell of the last usable byte (or typing it) | those that call INT 15h E820h (not hello) |
| First paint | IBM PC text mode memory | stepping back to the first write into 0xB8000 by code running from RAM | all; needs the events from the first instruction |
| Who is on the bus? | PCI class codes | picking the base class of a device the OS read the class code of | Debian |
| Size a BAR | PCI BAR sizing | typing the size of the first BAR the OS sized | Debian |
| Find the I/O APIC | MultiProcessor Specification | clicking the I/O APIC on the map once the OS touched it | Debian |

"The OS" is what runs after the first E820 call: the BIOS makes none, so
the PCI accesses before it are the BIOS's. A quest the kernel cannot give
says so once the run has ended ("try Debian"); before that it waits. Each
quest has a hint (its region blinks on the map for 8 s: `MMAP.hint`), a
paragraph on its standard with a link to the specification or a
reputable page, a progress bar per kernel, a burst and a short note when
one is solved, and Start over. Solved quests are stored per kernel in
`localStorage` (`mkb-quests`); without storage they are kept until the
page is closed and a note says so. While the run is watched for quests the page
records memory events; `MEV.since` says from which instruction the log
has no gap, and "First paint" offers Boot again when it is not 0. No DMA
quest: no kernel here makes a device write RAM.

The test (`test_browser.py`, suite `quests`) solves every quest as a user
would: on the minified Linux the loader's bytes read from the map's cells
(equal to the bzImage's size plus the command line), the ROM's length
from the Page tab (vgabios.bin agrees), the end of usable RAM from the
story's E820 lines (a wrong cell first), the first paint through its story
line's go there (it names vgacon); wrong and malformed answers, the hint
on the map, the celebration, the reload, Start over, a late opening with
Boot again, no storage, 390 px light and dark; on Debian the PCI class (a
wrong choice first), the first BAR the OS sized and the I/O APIC (its hint
blinks the MP table's pointer).

## Events and Quests tabs (M4)

Operator 2026-11-15: "quests powinien być nową zakładką, events też i jest
nieczytelne". The memory events and the quests have tabs of their own
(📋 Events, 🎯 Quests, after Snapshots: before them the Source tab would sit
under the open Source panel at 1280 px; Memory keeps the page grid and the
live memory map). `#events`, `#quests`, `?tab=events`, `?tab=quests` open them;
without a hash `?quests=1` opens Quests and `?memevents=1` Events (a hash
wins). While the Quests tab is shown the live memory map moves beside its
cards (`MMAP.place`; sticky at 1100 px and wider), since its quests are
answered on the map, and goes back to the Memory tab after.

Opening the Events tab starts recording (`MEV.need("list")`, the Record
box); it goes on while other tabs are shown, until the user clears Record,
which then stays cleared. Opening the Quests tab turns on "Watch this run
for quests" (remembered, as the open panel was before). The table is drawn
only while its tab is shown, and only when the log, the filters or the
debug info changed.

The events table (`memevents.js`, `MEV.render`): columns Step, Who,
Access, Address, Size, Value, Region (named by), Code. Each row's left edge
and its Who swatch have the initiator's colour of the live memory map, each
region the map's region-kind swatch. Consecutive events with the same
initiator, access, size, region and source (the CPU's: the function of the
code, or the region the code runs from) are one row with their count;
writes into the IBM PC text memory are spelled out as text (⏎ where the
writes move to another place on the screen). Filter chips by initiator,
read/write and region (the regions in the log), a search box (function,
region, standard, address, text), and "group repeats". Every address opens
its page in the Page tab, "map" shows it on the live memory map, "rewind"
steps back to the instruction; the standard under each region has a
popover saying what that standard is. Below: the regions the guest's
standards name (table) and what the guest learned. At 760 px and less the
rows become cards with their column names, the chips one scrolling row
per filter.

Quest cards say their state in words (To do, Solved, Needs Debian, Boot
again first, Waiting for the run), a card this kernel cannot give is
dashed at full contrast, the key values in the texts are set off as code,
and the hint button is "Show me".

The test (`test_browser.py`, suite `memtabs`): the deep links above with
the map's place; the hash of a tab click; recording while the Machine tab
is shown (hello paused, then run to its end with the Events tab hidden),
Record cleared stays cleared; column names, a grouped CPU row spelling
"Hello, World! ⏎ Still alive" from `put_line hello.c:17`, the chips, the
search, ungrouped rows; the address to the Page tab, map to the cell in
the text memory, rewind; a kernel switch to the minified Linux (a new log
with "Still alive", the quests counted for it, its cards for Debian with
their chip at full opacity); every text cell 13 px or more (quest texts
14 px) with a WCAG contrast of 4.5 or more in light and dark; at 390 px the
eleven emoji in one row of 30 px buttons, rows as cards, no horizontal
scroll, light and dark.


## Debug info: help, sizes, times and tests

Every element the debug features put on the page has an explanation a
first-time user can reach: a "?" next to it (tap or hover; the same text
for keyboard users) or a title on the row or item. The Debugger's
"source", "task", "call stack", "previous" and "path" rows, the method tag
of each call stack frame and of each "Parameters and locals" frame (EIP,
CFI, pt_regs, entry ESP, EBP chain, recorded), the C source toggle and
picker, the Variables watch field, the Source tab's filter and lcov export,
the Source panel's legend (its first line), and the symbol offset field.
The firstlook suite checks this for every kernel (see below).

Things a first-time user runs into, and what the page says:
- Run to while paused at the reset vector runs BIOS, setup and the
  decompressor on v86's JIT, then sets a breakpoint (code in the entry's
  section) or steps from the kernel entry (other sections such as
  .init.text: start_kernel; a breakpoint there could hit memory that is
  freed and reused after boot). Debian's Run to start_kernel took 18 to
  30 s here instead of about 4 minutes of stepping.
- Code the JIT ran is not recorded: the symbol history marks the gap
  ("(v86's JIT ran here: not recorded)") and the Source tab says its
  counts are incomplete when the JIT ran kernel code.
- An imported vmlinux has no coverage tree (the tab says why; lcov is
  disabled) until its data files are made in the browser, and no C text
  until its source folder or .tar is picked.

Download sizes per kernel and feature (CI run 42270272424; bytes on disk,
"gzip" is `gzip -6` of the file, about what Pages sends; `.json.gz` and
`src/*.gz` are already compressed). Everything under `dwarf/` and `src/`
is fetched lazily, a shard or file the first time an address or line in
it is shown.

hello rows: the -O0 build (the -Os hello-os: bzImage 2,688 bytes, symbols.json + disasm.json 1,876, CFI / locals shards 23 / 208).

| kernel | file | files | bytes | gzip | fetched when |
|---|---|---:|---:|---:|---|
| hello | bzImage | 1 | 2,784 | 438 | boot |
| hello | symbols.json + disasm.json | 2 | 3,376 | 1,107 | boot |
| hello | line and inline shards (D1) | 2 | 553 | 394 | first address shown |
| hello | C source (D2) | 2 | 675 | 669 | first line shown |
| hello | types.json (D3) | 1 | 139 | 138 | Variables, hover, data page |
| hello | files.json (V2) | 1 | 199 | 184 | Source tab |
| hello | CFI (D5) / locals (D4) shards | 1 / 1 | 51 / 134 | 73 / 134 | a pause |
| hello | function facts (A3) | 1 | 160 | 137 | a function's facts shown (Debugger, Source, Calls, tooltips) |
| minified Linux | bzImage | 1 | 91,568 | 36,993 | boot |
| minified Linux | symbols.json + disasm.json | 2 | 813,399 | 172,920 | boot |
| minified Linux | line and inline shards | 3 | 79,521 | 42,914 | first address shown |
| minified Linux | C source | 196 | 287,038 | 283,377 | per file shown |
| minified Linux | types.json | 1 | 37,048 | 12,379 | Variables, hover, data page |
| minified Linux | files.json | 1 | 24,152 | 8,478 | Source tab |
| minified Linux | CFI shards | 2 | 9,429 | 3,674 | a pause |
| minified Linux | locals shards | 2 | 84,605 | 84,605 | a pause |
| minified Linux | function facts shards | 1 | 107,313 | 28,960 | a function's facts shown |
| Debian 6.1 686 | bzImage | 1 | 5,707,712 | 5,681,498 | boot |
| Debian 6.1 686 | symbols.json | 1 | 5,179,791 | 804,023 | boot |
| Debian 6.1 686 | line and inline shards | 154 | 9,620,444 | 4,885,707 | per 64 KiB of code shown |
| Debian 6.1 686 | C source | 3,233 | 16,098,216 | 16,026,134 | per file shown |
| Debian 6.1 686 | types.json | 1 | 3,766,465 | 978,361 | Variables, hover, data page |
| Debian 6.1 686 | files.json | 1 | 2,159,580 | 651,741 | Source tab |
| Debian 6.1 686 | CFI shards | 153 | 1,511,034 | 455,261 | per frame of a pause |
| Debian 6.1 686 | locals shards | 153 | 16,069,116 | 16,069,116 | per frame of a pause |
| Debian 6.1 686 | function facts shards | 83 | 9,305,209 | 3,442,705 | per function name shown (32 to 61 KB each) |
| Debian with its initramfs | initrd.img (the rest is the Debian entry's) | 1 | 5,435,993 | 5,402,522 | boot |

What a typical first session fetches (local measurement: open the page
paused, Run to a function, Watch the first quick variable, open the Page
tab and the Source panel at EIP, then the Source tab; files and gzip
bytes of the debug data, then the total with bzImage, symbols and
disassembly):

| kernel, Run to | line shards | C source | types.json | CFI | locals | files.json | total gzip |
|---|---:|---:|---:|---:|---:|---:|---:|
| hello, hello_main | 2: 334 | 2: 669 | 119 | 1: 41 | 1: 210 | 153 | 2.6 KB |
| minified Linux, tty_write | 3: 42,914 | 44: 68,607 | 11,562 | 1: 2,480 | 1: 65,364 | 8,478 | 409 KB |
| Debian 6.1 686, start_kernel | 5: 113,038 | 24: 112,153 | 879,672 | 2: 5,276 | 2: 108,505 | 651,741 | 8.4 MB (5.7 MB of it the bzImage) |

Times. CI (same run): the kernels job 2.6 min, of which the Debian step
70 s (gen-dwarf.js: decode 2.2 s, table 1.0 s, writing 153 line shards
25 s, files.json 7.3 s, types.json and locals 17.6 s, CFI 0.1 s;
gen-debian-source.sh and gen-src.js the rest) and the -g builds 4 s
(minified) and under 1 s (hello); the site job 22 s; the four
browser-test jobs 4.4, 4.8, 4.5 and 6.2 min wall (suites: debian 160 s,
tasks 312 s, types 167 s, boot 99 s, the others under 45 s each).
Imports (CI, Chromium): an unstripped minified -g vmlinux (676 KB) gives
file:line at once and its Variables types pass takes 1.0 s; Debian's
-dbg vmlinux (313 MB) gives file:line after 3.3 s (only the ELF headers,
the small sections and one compile unit are read) and the Variables
types pass takes 20.1 s in its own Worker; both are kept in IndexedDB.

Which test covers which feature (CI job: `kernels`, `site`, or the
browser-test matrix job named by its suites):

| feature | tests | CI job |
|---|---|---|
| D1 file:line and inline chains | `test_dwarf.py` (Debian 5,000, minified 5,000, hello 500 random addresses vs llvm-symbolizer --inlines); suites dwarf (minified, hello: Debugger, listing, call stack, Calls vs llvm-symbolizer), debian (start_kernel 12 EIPs), dwarf_import (imported minified -g and Debian -dbg vmlinux, after a reload from IndexedDB; the minified one's parameters and locals at start_kernel + 6 steps, decoded in the browser, equal the shipped DWARF's) | kernels; debian,dwarf,dwarf_import,... |
| D2 C source | `gen-src.js` (fails on a line past EOF), `test_kernel_data.py` (every src/ file listed); suites dwarf (line texts), debian (Source panel, files fetched), dwarf_import (a pax, a GNU and a ustar tar with a directory path in the ustar prefix field, each indexing as many files as Python's tarfile lists, a folder through its button; a .tar.gz and a file that is not a tar refused with the reason, a folder without the kernel's files named in Code at EIP's line; the Source panel's switcher lists a picked file no line table names and opens it whole; start_kernel's "defined at" in the Calls tab opens its function with the declaration line, whose text is the file's) | kernels; site; debian,dwarf,dwarf_import,... |
| D3 types and globals | `test_dwarf.py --types` (vs gdb; on hello too, whose only variables are unnamed string literals: it says there is nothing to check); suite types (watches vs gdb, among them `current_task->comm` and `init_task.comm[1]`; a member that does not exist, `->` on a number, a member of an int and an unreadable suffix each say why in the watch's row; hover byte paths, pointer to page, Debian import JSON-identical; `vars_edges`: a bit field and a member inside anonymous members vs gdb, a row of a two-dimensional array opened (its elements vs gdb), an index past the end, past the end of RAM, a pointer to a function (gdb's whatis), `*p` and `p[0]`, a static local by its function, an .init.data, a per-CPU (template or CPU 0's copy as gdb's `__per_cpu_offset[0]` says) and a flexible array, a variable whose DIE has no file, the errors of a non-name, an unknown name, a NULL pointer and a member of a bit field; the task row's Watch, a + suggestion, Enter, an empty field, an opened row closed staying closed after Refresh, at most 40 name suggestions, a stored watch list that is not JSON; in the Page listing the ASCII column, a byte in no variable, a union's other member, a per-CPU template and a click that unpins) | kernels; types,covtree,unwind |
| V1 C line colours | suite dwarf (`src_colour_check`: loc and text colours differ, contrast at least 4.5, light and dark, every view) | debian,dwarf,dwarf_import,... |
| V2 coverage browser | suites covtree (tree sums, files.json, Source panel whole file, lcov; each sort order; paused at the reset vector: totals only; line shards held back: the tree and the lcov export wait, then the export without the shard that answered HTTP 404 and the tree saying why the lines run are unknown), debian (Debian tree, shards fetched; a filter matching more than 1,500 rows draws 1,500 and says how many more, as files.json counts them) | types,covtree,unwind; debian,... |
| V3 multi-line statements | suite covtree (`multiline_case`: asm statements in string_32.c and irqflags.h, counts equal in panel, tree, lcov) | types,covtree,unwind |
| D5 CFI unwinding | `test_dwarf.py --cfi` (vs llvm-dwarfdump rows), `--eh-frame`; suite unwind (frames vs gdb backtrace of a core, import); suite cfi (a hand-written assembly fixture, .eh_frame and .debug_frame, with the CFA rules and operations compilers rarely emit, opened through dwarfworker.js like an import: every row vs llvm-dwarfdump, the frame summary, unwind() through each kind of rule and its stop reasons (entry code whose pt_regs cannot be read or are not pt_regs too); .eh_frame built byte by byte into a copy: a version 1 "zPLR" CIE, uleb128, sleb128, pc-relative sdata2 and udata2 FDE pointers, DW_CFA_expression and DW_CFA_restore of a CIE rule (rows vs llvm-dwarfdump, unwind through them), DW_CFA_GNU_negative_offset_extended (vs GNU readelf), CFA expressions with DW_OP_const_type and seven that give no CFA, each with its reason, constant CFAs on two stacks that make a loop, DW_OP_deref in a CFA and in a register rule, an unknown opcode, an unsupported augmentation, pointer encoding and application, 64-bit CFI and no CFI at all) | kernels; types,covtree,unwind,...,cfi |
| V3 DWARF across compile units | suite dwarf_lto (a GCC link-time-optimized fixture, a.c's helper inlined into b.c's entry: the code's unit refers to each function's and variable's DIE in its source file's unit with DW_FORM_ref_addr; opened through dwarfworker.js like an import: entry's and helper's file:line and prototype, helper's inlined call, counter's file:line, type and address, entry's static local calls (its DIE in entry's nameless concrete DIE: named by its function, at gdb's address, declared where llvm-dwarfdump says), the parameters and locals at the inlined call (names, types, optimized out) equal gdb's, llvm-dwarfdump's and llvm-nm's. With subprogramAt, declAt or typeAt of dwarf.js returning nothing it fails) | types,covtree,unwind,...,cfi,dwarf_lto |
| V3 DWARF 2 to 4 and GCC's extensions | suite dwarf_forms (one C file built by GCC as DWARF 2, 3, 4 and 5 (also with DW_LLE_GNU_view_pair location lists, which neither gdb nor llvm-dwarfdump reads: the page must say what it says for the same code without them) and by clang as DWARF 4 and 5, and a C++ file by g++ (methods and a static data member defined outside their class: DW_AT_specification; their file:line and address equal gdb's, the varargs method is one), with bit fields, an enum, a union, qualified arrays, a varargs and a noreturn function, a declared then defined variable, an inlined call with a block, a static local, long long and double values, -mregparm=3 entry values and SSE registers; each opened through dwarfworker.js like an import: the frames at every byte of its code equal llvm-symbolizer --inlines, the code of each line of m.c is that line, every CFI row equals llvm-dwarfdump's, each function's type, file:line and noreturn/varargs flags, each variable's type (a pointer to a varargs function too), address and file:line, the static local picked by its function's name, the bit field layout, enumerator values and the member at every byte of a struct equal gdb's, the parameters and locals at every byte equal gdb's info scope by kind of location, every location expression's text equals llvm-dwarfdump's; a file the line tables do not name and locals asked before the types say so; DWARF written by hand (llvm-mc: DW_FORM_indirect, .debug_loc and .debug_ranges lists with a base address selection, DW_FORM_block4 with DW_OP_plus_uconst, an enumerator value as a block, DW_LNS_fixed_advance_pc, DW_LNS_set_isa and an opcode the header declares, a DWARF 5 unit without line program, DW_FORM_ref_addr, DW_LLE_start_length and DW_LLE_default_location, DW_FORM_data16): frames, code of each line, f's type and file:line, second's address, an enum's values, every location and the locals as llvm-symbolizer, gdb and llvm-dwarfdump read them, the values of variables located by DW_OP_implicit_value and by pieces of a register and a constant equal gdb's on a core file, a 4-bit piece, DW_OP_regx and an unknown operation give no value in both, and without .debug_loc or .debug_loclists the variables have no location; broken inputs (not an ELF, an x86-64 object, no -g, DWARF version 6, 64-bit DWARF, an unknown form, a bad abbreviation code, unknown range and location list entries) give their error; the import as the page uses it (dbginfo.js, "Symbols" with offset 0xc0000000, a fixture of two units): frames at every byte of three functions equal llvm-symbolizer's, the code of a line, a line without code, an unknown file, the parameters and locals (gdb's info scope), the tooltip's inline chain and function facts, the CFI source; after a reload with one unit, no variables, no CFI read: what each lookup says; after IndexedDB lost the units; a broken unit's frames, line code and variables, a DWARF version 6 import; after a reload with the variables, the locals of m.c and the CFI read: a unit's locals not read, the CFI row back; when its debug info cannot be had: each shipped file failing (HTTP 404), index.json still on its way or without some parts, a bzImage from disk, the reader Worker's script not loading (first or second Worker), no IndexedDB; hello_main's rows by dbgFunction, none for assembly or no code) | types,covtree,unwind,...,cfi,dwarf_lto,dwarf_forms |
| D4 parameters and locals | `test_dwarf.py --locals` (vs gdb info scope; where gdb also lists, as optimized out, the variables of a block whose concrete copy clang emits without DW_AT_abstract_origin, out of scope or twice, llvm-dwarfdump decides), `--inline-blocks` (a block's variables listed exactly inside the block, at every instruction of an inlined call built here); suites unwind (values vs gdb on a core, import), hello | kernels; types,covtree,unwind; boot,... |
| D6 task names | suites tasks (Debian, every task vs task_struct read with gdb's offsets), tasks_minified (also with types.json held back until the end of the run: the same names once it arrives, and a byte of init_task in the Page listing says the variables are being read, then names its member) | tasks; boot,... |
| Panic budget while stepping | suite misc (`panic_budget_stepped`: the minified Linux stepped from the reset vector with `?panicbudget=2` stops 2 instructions after panic() is entered (the counters' panic() entry plus 2) and the banner says so; stepped back 3,000 and forward again, the re-run stops at "Hello, World!", "Still alive" and that end, at the counters' counts, with the same banner) | boot,... |
| Calls tab controls | suite tasks_minified (`graph_controls`, the minified Linux's whole run, every canvas text recorded: a click on the task switch label shows the switch's count from the entry and the task drawn on the label; a click on merged sub-pixel calls zooms to their range plus 5% and draws them as boxes; Fit shows the run; the wheel zooms about the pointer and a pinch from 100 to 300 px zooms 3x, neither in Top 30; a cancelled touch leaves no pointer; a 60 px drag upwards draws the top row's call as the first sticky label; transposed with depth 3, the "+N" marks and no deeper rows; a transposed drag moves time by the dragged share of the height and scrolls the columns; "hide interrupts" off draws the interrupt boxes and drops the selection; "chains" off draws no "a › b" label; Enter with nothing selected opens nothing; arrow keys from no selection, Up at the top row and Ctrl+Left; the info's Page tab button; two presses 15 px apart open the function and the click right after it does not reach the page; a call tree toggle opens and closes, a search matching more than 2,000 paths shows 2,001 rows and says so; a right click on a Top 30 box bookmarks its function, drawn with a ★; the JSON export's blob URL no longer loads after 10 s); suite misc (`follow_case`: at 1k/s inside one function, a drag stops following and ticking "follow" again moves the window with the run, its span kept; the call tree is rebuilt after 2 s and not before); suite graphopen (at the reset vector, 1280 px, an arrow key on the empty timeline selects nothing) | boot,...; speedasm,... |
| D7 minified and hello parity | `check-code-identity.py --self-test` (-g build's code equals the shipped kernel), `test_kernel_data.py` (every kernel has every feature's files); suite hello | kernels; site; boot,... |
| A1 memory operands named | `test_dwarf.py --operands` (absolute vs gdb info symbol, stack slots vs gdb on a core at the instruction); suite operands (minified and Debian pauses: names with an address vs gdb on a core of the pause, Debugger and Page tab alike, tooltips, 390 px) | kernels; tasks,operands |
| A2 line to address | `test_dwarf.py --lines` (listed ranges and inlined calls vs llvm-symbolizer, breakpoint addresses vs llvm-dwarfdump is_stmt rows; Debian 2,000, minified 3,000, hello 200 sampled addresses), `test_kernel_data.py` (shards in MKBD 2, breakpoint count); suite lineaddr (minified and Debian: Source panel list, its Run to and a typed main.c:LINE stop where llvm-symbolizer names the line, incl. a line whose code is all inlined; list jumps to the Page tab; the listing's C line lists the same; current.h's get_current() line (78 inlined copies) lists 40 and counts the rest, every copy that line for llvm-symbolizer; import of the minified -g vmlinux gives the same breakpoints and Run to works; 390 px light and dark) | kernels; site; types,covtree,unwind,lineaddr |
| A3 function facts | `test_dwarf.py --funcs` (prototypes, declarations, copy counts vs llvm-dwarfdump --name; ptype, file:line, external vs gdb; frames vs llvm-dwarfdump --debug-frame; inlined copies vs llvm-symbolizer; all copy counts vs a full llvm-dwarfdump for the kernels built here; Debian 1,000, minified 2,000, hello 200 functions), `test_kernel_data.py` (every funcs shard, function count); suite fnfacts (minified and Debian: start_kernel's row vs gdb ptype, symbol, global symbol, info line and llvm-dwarfdump's frame; an inlined copy in it: every function of the chain as llvm-symbolizer names it, the inlined one's prototype and copy count vs llvm-dwarfdump, its copy listed; defined-at opens the Source panel; call stack tooltip, Page label line, Source tab detail and Calls detail say the same; import of the minified -g vmlinux gives identical facts; 390 px light and dark) | kernels; site; types,covtree,unwind,lineaddr,fnfacts |
| A5 variables defined at | `test_dwarf.py --vars` (defined-at vs gdb's symbol at the address, static locals gdb cannot find by name vs llvm-dwarfdump --name; `&'file'::name` vs the page's pick by path and shortest suffix; unknown and ambiguous files refused; Debian 2,000, minified 134, hello: nothing to check), `test_kernel_data.py` (types.json format 2, every file index valid, every file a variable is defined in shipped in src/ or said to be missing); suite types (watch "defined at" vs gdb and the Source panel line, other definitions listed, file::name vs gdb, refusals, hover text, operand tooltips, Worker's import JSON-identical incl. files; boxed EIP line's underscores drawn, light and dark; 390 px) | kernels; site; types,covtree,unwind,lineaddr,fnfacts,branches |
| A4 branch targets named | suite branches (Debian start_kernel and setup_arch pages, minified with live decode on, imported minified -g vmlinux: every direct branch to a symbol's code named, equal to gdb info symbol; live names equal disasm.json's llvm-objdump names line for line; Debugger and Page tab alike; callee tooltip prototype vs gdb ptype; click opens the target; BIOS page unnamed; 390 px light and dark) | types,covtree,unwind,lineaddr,fnfacts,branches |
| D8 help and first look | `check-ids.py` (no duplicate ids); suite firstlook (every kernel incl. Debian with its initramfs and an imported vmlinux: explanations present, entry line, JIT gap, Source tab notes, no sideways scroll at 390 px light and dark) | site; boot,...,firstlook |
| Run to on a phone | suite runto_phone (hello at 390 px touch, 1/s, 10/s and desktop: Boot, Pause, Run to a function stops at its first instruction; `hello`, `.rodata` and mid-instruction targets refused in the status and the paused overlay with the CPU still paused; a Run to right after the slice that printed "Hello, World!" stops there, stepped and with the JIT; light and dark screenshots); `--base https://d33.pl/minimal-kernel-build` for the live site | tasks,operands,runto_phone,srclinks |
| C1 file:line links | suite srclinks (minified Linux paused in code inlined into setup_arch: each kind of link in the Debugger, Page listing, hovered byte, Calls detail and Source tab facts opens its file with its line picked and in view; no plain file:line text anywhere on the page after a Run to and on the Page, Calls and Source tabs (the overlay's copy of the status opens too); after a Run to the state line names the function at EIP with the source row's line; Enter opens one and moves the focus, Escape gives it back; a tap on a 390 px phone, and on the state line's link at a stop in a function with a long name (the link inside the viewport and the state line's box); light and dark at 1280 and 390 px) | tasks,operands,runto_phone,srclinks |
| Screen after a pause | suite debugger, check "screen after a pause" (requestAnimationFrame starved: hello stepped past Hello, World! while paused and minified Linux after its end stop at full speed still show the text on the screen; CI once caught the Debian panic stop without its last line) | boot,symbols,debugger,... |
| B2 jump sources inline | suite jumps (hello and minified Linux, after the walk, at 1280 and 390 px with no click: a taken jcc's target, a loop head, the function with the most callers in other pages (minified Linux: panic, 32 paths in), a return site and its ret, a timer interrupt's entry (minified Linux) and Code at EIP at the Run to's function entry: the line above reads `← n paths in` with n from jumps.js, whose static sources equal the decoded bytes' (test_jumps.decode); the sources shown are jumps.js's first ones, each with llvm-objdump's symbol+offset, the source's mnemonic (static) or kind (observed) and its count, marked in view, up, down or another function, with a gutter stub for each way out of view, and `+k more` for the rest; the ret names `retl to` its observed return site; a call to a function out of view has its stub; `+k more` lists all paths and a named source opens the Page tab there; no horizontal scroll; screenshots light and dark) | tasks,operands,runto_phone,srclinks,unoptimized,jumps |
| J1 jump paths | `test_jumps.py` (every instruction of hello, hello-os and both minified Linux builds: kind, target and fall-through from jumps.js over disasm.json equal a decode of the ELF's bytes from a fresh llvm-objdump run, the decoder agrees with objdump's mnemonics, and every target's static sources are the same); suite jumps (hello: 300 single steps from hello_main; minified Linux: from rest_init to the end of the boot, about 95,000 single steps with timer interrupts, iret and an exception: the recorded paths equal the non-fall-through pairs of the stepper's own EIP sequence, count for count, with a fitting kind; a taken jcc's target shows `←n·k×` and its list (source, count, file:line), go there opens the Page tab at the source, Enter and Escape, a second click on the badge and the list's Close button close it, the paths out of a return list the observed targets or (none observed, minified Linux) say none was seen, the taken arc drawn, underscores of the list's names drawn; EIP's paths at a function entry name the static call; the JIT note; 390 px light and dark) | kernels; tasks,operands,runto_phone,srclinks,unoptimized,jumps |
| J2 live-decode scope | suite jumps, case jumps_live (Debian 6.1 686 and an imported vmlinux on the minified Linux, Run to start_kernel: the ⊘ titles of Code at EIP and the Page listing, the Page note, the list notes and the Debugger's paths at EIP say "no direct path" only with the scope of the instructions decoded live, never "nothing jumps or calls here"; Debian's first text page that no sized code symbol covers (.altinstr_aux) is decoded from its start and says its first lines may be misaligned; hello with disasm.json keeps the whole-disassembly wording) | tasks,operands,runto_phone,srclinks,unoptimized,jumps |
| Z1 ⊘ only where no path leads | `test_jumps.py` (every instruction of the four built kernels: the page's ⊘ set, jumpPaths over disasm.json, equals one computed from the ELF alone: no direct jump or call target, an instruction ends before it and does not fall through, not an aligned data word, not a number in llvm-objdump's operand text, not an `__ex_table` fixup, not a stub of Linux's early_idt_handler_array, irq_entries_start or spurious_entries_start; prints what the marks left are: -O0 minified Linux 1,637, all padding; -Os 440: 333 padding, 107 functions nothing calls); suite nopath (hello, hello-os and both minified Linux builds: paused at the start the EIP line has no ⊘; Run to start_kernel or hello_main, then up to 2,000,000 single steps: no instruction that ran or has an observed path in carries ⊘, Code at EIP at the first stop on an instruction reached only indirectly (minified -O0: the jump table of clear_all_debug_regs, -Os: cpu_init+0xc2) has no ⊘, nor the Page listings of those, and the ⊘ title says what it rests on; screenshots 1280 and 390 px, light and dark); suite jumps, case jumps_live (no ⊘ on the first instruction decoded live nor on function entries). On 7f4ebd019 all of these fail: 87 (-O0) and 55 (-Os) wrong marks, startup_32 and EIP marked | kernels; nopath; jumps |
| L1 legend and yellow lines | `check-legend.py` (every class style.css colours has a sample in the About tab's legend or a page-furniture reason, every colour token is used); suite legend, case legend (minified Linux: entry, Scan, Run to start_kernel, 300 steps, Page listing, Source panel, Source tab, Memory: every coloured class drawn is in the legend, 17 samples compared with the drawn element's computed colour, background, outline, italics, opacity, stroke and dash in light and dark, the memory and Calls swatches equal the page's tables, the Legend links of Code at EIP and the Page tab show it and Back returns; screenshots 1280 and 390 px, light and dark, no horizontal scroll); case yellow (both minified builds, 64 MiB: at the entry every yellow line of Code at EIP and the Page listing names the relocation stub and the 0x79 shift, checked against the shift found in the bzImage file by the test and the build's bytes read from guest memory there; hover, Enter and a 390 px tap show it without moving lines; nothing is yellow after start_kernel; during a fast Run to its HLT breakpoint line is yellow and says so, after it ends it is plain; in slow motion over the relocation stub the Page listing marks the bytes it moved since the last memory scan, and those lines say so). On 6525404db they fail: no legend, no explanation on any yellow line | debian,dwarf,dwarf_import,runto,initramfs,coverage,navhist,tipmarks,legend |
| T1 popovers on the listing marks | suite tipmarks (hello and minified Linux, Run to hello_main / start_kernel and 30 steps: no ⊘, ←n, ↑ ↓ ↗, name, file:line, C line, EIP-inside line or tint key in the Page listing or Code at EIP relies on a title; at 1280 px hover on ⊘ shows the popover, its first line says what ⊘ means, then the whole disassembly and what ran; it fits on screen and moves no line; Enter, Space and Esc on a focused ⊘; a click pins it and it stays on the mark when the listing is drawn again; tint key, ←n (a click still opens its list), EIP mark, Tab focus and hover on a jump end, hover on a gutter stub; at 390 px touch a tap on ⊘, a long press on a jump end shows its popover without going there, a plain tap still goes there, taps on the EIP mark and a stub; screenshots light and dark); case tipmarks_live (Debian at 390 px, Run to start_kernel, a tap on a live-decode ⊘ says only the instructions decoded live are known). On b9cc4387d it fails: no popover on any mark | debian,dwarf,dwarf_import,runto,initramfs,coverage,navhist,tipmarks |
| Z2 stub arrays in a live decode | suite jumps, case jumps_live (Debian 6.1 686 and an imported vmlinux on the minified Linux, Run to start_kernel, then the Page listing at early_idt_handler_array, irq_entries_start and spurious_entries_start when the symbol table has them: no ⊘ on any instruction there that is not int3 or nop padding; for each stub after a jmp Paths at EIP names the array, "array + k × stride" and the function that fills the IDT). On ede4e171f it fails: ⊘ on the stubs of early_idt_handler_array (Debian 0x1d86011, 0x1d8601a, ...; imported 11 stubs) and no text on how the stubs are reached | tasks,operands,runto_phone,srclinks,unoptimized,jumps |
| J3 no em-dashes | `check-text.py` (no U+2014 in the page's .js, .html, .css and README); suite srclinks (the Source panel's title after every file:line click has none) | site; tasks,operands,runto_phone,srclinks,unoptimized,jumps |
| B1 run state under random clicks | suite runstate (minified Linux at 1/s: Boot pressed twice while the boot fast-forwards to the entry, on a desktop in one task and as two taps at 390 px, must end with the new machine running at 1/s and no page error; Run to start_kernel pressed twice at once during that fast-forward must stop at start_kernel; then a seeded random-click fuzzer with fixed seeds, desktop and 390 px touch, hello and minified Linux, speeds 1/s to full, clock, kernel, Boot, Pause, Continue, Step, Run to targets, tabs, the overlay, listing lines, jump lists, file:line links, the Source panel, Memory pages, Snapshots and keys: after every action, paused means Pause disabled, Continue enabled unless the run ended and the overlay shown; running means the opposite and, at 1/s and 10/s, an instruction within 3.5 s; a fast-forward moves within 10 s; "off" lasts under 30 s; no page error. `--fuzz-seeds N --fuzz-from S --fuzz-actions A` runs more seeds locally) | runstate |
| B1 speed line at slow speeds | suite speedline (minified Linux at 1/s on a desktop, at 1/s and 10/s at 390 px touch with the CPU 5x slower: the speed line sampled every 100 ms for about 60 s through Pause and Continue, a speed change, the tab hidden 6 s with the run going on, frozen 8 s and shown again; while running it shows the set rate within a factor of two or "measuring", never 0/s, and the count moves at a third of the set rate or more) | speedline |
| B3 slow motion with an asm listing open | suite speedasm (390 px touch with CDP CPU throttling, the tab opened after the kernel entry and watched for 25 s: the minified Linux's Page tab on the kernel-text page holding EIP, about 1,400 instructions, at 4x and 6x, 1/s and 10/s; its Debugger tab (Code at EIP) at 6x, 1/s and 10/s; hello's Page tab at 4x and 1/s. The speed line never shows 0/s and, once the 4 s speed window has passed since the tab was opened (its first drawing holds the main thread up to 2 s at 6x), the set rate within a factor of two; the count moves at a third of the set rate or more; the listing or Code at EIP is drawn at most once per executed instruction plus a full refresh every few seconds; long tasks take under 70 % of the wall time. On 900b6cc2e the Page tab at 4x made 5 instructions in 25 s at 1/s with "speed 0/s") and suite runstate (its phone runs under 4x CPU throttling, with the Page and Debugger tabs watched 3 to 8 s among the actions, and "speed 0/s" while running is a broken invariant: its seeds 2 and 5 found the JIT left running at 0/s after the kernel's end) | speedasm, runstate |
| R1 the asm views follow EIP | suites followeip and followfuzz. FOLLOW_EIP_JS watches the page: every drawing of Code at EIP and of the Page listing must box the line holding EIP, and once an instruction has executed the view on screen must show the new EIP within max(1 s, twice its last drawing plus 400 ms), while stepping at any speed and paused (not under the JIT or in a hidden tab). Fixed sequences on the minified Linux (-O0 and -Os) and hello, Debugger and Page tabs, CPU 1x and 4x: 1/s from the entry, 10/s, 1k/s, Pause, Step, Step 100, Continue, a Run to that steps to the end of the run, then Boot at full speed (counted, then the JIT) to the end. Then a seeded fuzzer of tab switches, speeds, Pause, Step, Run to, the Source panel, Back and Forward, links, kernel switch, Boot during the fast-forward, a hidden tab and CPU throttling. On d3a2553f0 5 of the 12 sequences fail: Code at EIP kept the box where a stepped Run to or the counted boot had started (0x100000) for over a second while the count went on (minified Linux, CPU 4x), and the Page listing marked nothing while the relocation stub ran inside startup_32's instructions (both minified builds, 1x and 4x) | followeip, followfuzz |
| U3 tab names, emoji, compact tabs, Machine tab | suite tabs (hello, light and dark at 1280 and 390 px: the eight tabs with an aria-hidden emoji each, distinct, and the word as accessible name; no tab or About text calls a tab Graph or Coverage; #graph, #coverage, ?tab=graph and ?tab=coverage open Calls and Source with the hash rewritten; the kernel, RAM, file, symbol, initrd, cmdline and offset controls, Boot, the header and build lines and the setting are in the Machine tab, the screen, run bar, counters, status and state line in the top bar; picking hello-os and Boot with 4 MB from the Machine tab boot it; a bzImage dropped on the About tab boots; compact tabs hide the words, keep aria-label and tooltip, the hover shows the name, a click opens the tab, the choice survives a reload both ways, off by default at 1280 px, on by default at 390 px with the bar in one row; the top bar at 390 px is shorter than the 1,003 px it had before; no horizontal scroll). On 8dc5c89c7 it fails: no emoji, Graph and Coverage, no Machine tab, no compact setting, top bar 1,003 px | debian,...,legend,tabs |
| U4 Settings tab, literal emoji | suite tabs (the nine tabs in order with Settings before About and the emoji 🖥️ 🗺️ 🔢 🐞 📊 📝 💾 ⚙️ ℹ️, each drawn as a colour emoji in two font stacks; #settings and ?tab=settings open Settings; Compact tabs, speed, clock, count, the per-kernel list and Reset are in the Settings tab and the Machine tab has no Settings section or checkbox; with a watch list, a cmdline set by Boot, another bzImage's symbols, an unknown mkb- key and an IndexedDB DWARF entry stored, every mkb- key in localStorage and the IndexedDB entry have a row with an explanation; speed, clock and count set in Settings change the top bar's controls and survive a reload, the top bar's speed shows in Settings; entries whose value is not JSON say so with "?" and "none"; Forget removes each entry with its effect (the watch list empties, the cmdline goes back to the default, the other bzImage's DWARF goes, the running kernel's imported System.map gives way to its own symbols); Reset all settings, also with a key written while it waits for IndexedDB, leaves no mkb- key and no IndexedDB entry and restores compact off, 1k/s, 10/us, count on; the compact bar is one row at 390 px light and dark; no horizontal scroll on Settings; in a browser that keeps no data (localStorage throws, no IndexedDB) Settings says nothing is remembered and its speed, clock, count and compact tabs still apply to the page). On feddeeea8 it fails: no Settings tab, the old emoji, Compact tabs in the Machine tab | debian,...,legend,tabs |
| U5 everything above the tabs in Machine | suite tabs (at 1280 and 390 px, light and dark: no element drawn in the header besides the title, the tab bar and the run status, the header at most 140 px; the first load without a hash opens Machine with the screen showing "Hello, World!", #memory still opens Memory; the status line, warnings, screen, overlay, run bar, state line, counters and notes are in the Machine tab; hello at 10/s: on the Page tab the run status counts on and says 10/s like the VM, the screen is hidden but stays in the page and "Hello, World!" reaches it meanwhile, Pause and Continue in the run status pause and resume the VM, a click on it opens Machine with the new text shown; the minified Linux at 1k/s on the Debugger tab counts on, at least 500 in 2 s) and suite initramfs (after the Page tab and back, keys typed on the screen reach the Debian (initramfs) shell). On d78451a41 it fails: the screen and run bar in the header (373 px at 1280, 660 at 390), Memory first, no run status | debian,...,legend,tabs |
| H1 the menu toggle | suite runbadge (hello at 1280 and 390 px, light and dark: paused, 1/s from the menu's Continue on the Debugger tab with the count rising, paused again from the menu, halted at full speed; the face says paused / 1/s / halted, the dot pulses only while running, its colour differs running and paused, the accessible name says the state; the toggle is fixed in the bottom right corner, 40 to 64 px wide, no horizontal scroll, the header has no run status any more; the menu opens on a click or tap with Back and Forward disabled before any jump (tooltip "no earlier view"), the state in words with the count and Continue or Pause, stays on screen, and closes on Esc (focus back on the toggle) or a tap outside; Enter on the focused toggle opens it; the state in words opens Machine; a new deploy (pwaNewer) puts a mark on the toggle and the notice with Reload in the menu on the About tab; the toggle covers no listing line of the Page tab in light and dark; reduced motion: running at 10/s and paused without animation, still told apart; the minified Linux at 1k/s and then at full speed into its own panic, and Debian at full speed (the JIT) and its panic text, at 1280 light and 390 dark; the About legend has a sample of the six states); suite navhist (Back and Forward through the menu, Alt+Left/Right with the menu closed) and suite tabs (the run status is the toggle). On 941db9ec1 it fails: no menu toggle | speedasm,runbadge; debian,...,navhist,...,tabs |
| M1 EIP in the Memory tab | suite memeip (hello at 1280 and 390 px, light and dark; the minified Linux -O0 at 1280 light and 390 dark, -Os at 1280 dark and 390 light: at the reset vector, the kernel entry (Run to 0x100000), stepping at 1/s and 1k/s on the Memory tab with every drawing of the mark checked in the same task against the CPU, after Pause and Step, after Run to start_kernel, after the end at full speed (the minified Linux's panic, hello's halt): exactly one square has the EIP mark and it is the page of the CPU's EIP read independently (CS base + EIP, then the page tables from guest RAM, PSE and PAE), the ESP mark on the stack's page, the line names EIP, phys, the symbol (or the relocation stub) and the page, one All RAM segment framed with a tick, the First MiB bar marked when EIP is below 1 MiB, the mark's colour is no region or section colour, no horizontal scroll; the EIP label's popover on hover and tap; the line opens the Page tab with EIP boxed and Back returns, its stack link the page of ESP (read from the CPU) and Back returns; the menu toggle covers neither the mark nor its label; a kernel switch and Boot: the mark follows the new machine; the About legend has the samples; case memory controls, hello at 1280 px with 2 MiB + 64 KiB of RAM: Enter and Space on a legend entry highlight its pages and say how many, a click on a bar segment does too, a "?" clicked twice opens and closes its popover, the hover line names a page and is empty over an empty cell of the last row, the Page tab's previous and next buttons, Step after hello's halt says there is nothing to step, a #page~src= link that is not valid percent-encoding opens the Page tab without the Source panel); suite legend (the samples look like the drawn marks, light and dark); suite speedasm (the Memory tab at 10/s, 6x CPU throttling, 390 px: no stall, the mark follows). On 309a260ef it fails: no square has the EIP mark | speedasm,runbadge,memeip; debian,...,legend,... |
| P1a one copy of RAM for the scans | suite scanpages (hello paused at the reset vector, the test writes guest RAM itself and compares against its own copies: two scans in a row report 0 changed; one byte, the last word, a page zeroed, a zero page written, two words swapped and two words changed by +31 and -1 are reported, a byte written and put back is not; the non-zero count and the pages equal RAM's; the grid's changed marks are on exactly those pages; the selected page marks 1 byte since the last scan and the scan draws it with 1 byte since the previous one; a page selected after the scan and written then marks 2 bytes; a page written and then selected marks its byte since the last scan, and the next scan draws it since the previous one; a scan keeps the same single copy of RAM; screenshots of Memory and Page at 1280 and 390 px); suite legend, case yellow (bytes the relocation stub moved, on the page it jumps to) | memmap,scanpages; debian,...,legend |
| G1 double click opens a function | suite graphopen (hello at 1280 light and 390 dark, the minified Linux at 1280 dark and 390 light: Run to hello_main / start_kernel and 40 / 3,000 steps, then in the Calls tab a single click or tap on the function's box selects it and stays there, its hover text and info mention the double click; a double click (icicle and Flame), a double tap at 390 px, Enter on the chart and a double click in Top 30 open the Page tab at the function's first instruction with its header line in view and the Source panel at it in its file (boot/hello.c, init/main.c), one history entry; Back (the menu's button, Alt+Left, the browser's back) returns to the Calls tab with the same window, scroll, selection, focus and orientation and the panel closed; ArrowDown and ArrowUp move to a callee and back; a double click or tap on the empty area opens nothing; no horizontal scroll; case graphopen loading, hello with its DWARF line shard held back: the double click opens the Page tab at once and the Source panel when the shard arrives with the function's first instruction still in view in the listing (it used to scroll to EIP's line when the shard came after the jump's 1 s scroll hold), and not at all when the user has gone to another tab by then). On b6e78dd9a it fails: the double click re-roots the chart and the Page tab does not open | speedasm,runbadge,memeip,graphopen,srcfiles |
| F1 another file in the Source panel | suite srcfiles (hello at 1280 light and 390 dark, the minified Linux at 1280 dark and 390 light: Run to hello_main / start_kernel and 40 / 3,000 steps, the panel opened from a C line of Code at EIP (at 1280 a click on its C text, not its link), the title's file name opens the whole file and Back returns; the switcher lists the call stack's files with EIP's first, the recent ones with that file, and exactly the files of files.json and the shipped source; filtering "hello.c" / "main.c" lists the file, picking it opens the whole file with one history entry and the hash keeping it; its ● lines equal the lines llvm-symbolizer --inlines gives for every instruction start the stepper recorded, and the switcher's count says the same; a drag selecting a line's text does not pick it (1280); every files.json function of the file is in the outline and a jump puts the line llvm-symbolizer gives for its first instruction in view, its first option goes nowhere; the directory breadcrumb lists exactly that directory's files and subdirectories, its Up row the top directory's and a directory row that one (1280); a header inlined into init/main.c opens; Back returns to the function view with its scroll, Forward to the file; keyboard only (Enter on 📂 Files, typing, arrows, Enter; a filter matching nothing says so and the arrows and Enter do nothing); a reload reopens the file; the switcher fits the panel at 390 px, no horizontal scroll; screenshots light and dark). On 21801480a it fails: the panel has no file switcher | speedasm,runbadge,memeip,graphopen,srcfiles |
| K1 bookmarks | suite bookmarks (hello at 1280 light and 390 dark, the minified Linux at 1280 dark and 390 light: Run to hello_main / start_kernel and 40 / 3,000 steps; bookmarks added from Code at EIP (☆), a call stack frame (its ☆), a Page listing line (right click at 1280, long press at 390, and the B key over a line at 1280), the function's label line in the listing (right click at 1280, long press at 390: a bookmark of the function; FAILED at 390 on 6d112bde5, the touch reached the whole listing), a Memory grid square (right click or long press), a picked Source panel line (☆), the Source tab's file row (☆), the Calls box of the function (selected + ☆ at 1280, long press at 390) and the machine's position (the menu's ☆): each dialog's default name, the stored target equal to EIP, the line, the square, the frame's function's symbols.json address, the file:line; Escape cancels; the ★ with a popover naming it on the line, square, frame, file row and Calls box; a rename in the list; after a reload every bookmark is listed with its name as this kernel's and each jump lands (the address's line on screen in the Page tab, the page, the Source panel line in view, the whole file, the function's first instruction) as one history entry that Back undoes; the filter and Tab, Enter; a delete; the export's JSON imported into a fresh context restores the list; the bookmark's link opens the function in a fresh context; on hello-os the hello bookmarks are listed for another kernel and the switch loads hello; menu and dialog inside the viewport, no horizontal scroll; screenshots light and dark; and on hello paused at 1280: B in the About, Page and Memory tabs, an import of a file that is no JSON, of JSON without bookmarks and of a list with one new, one present and one unreadable entry, delete and Undo, another page of the site following a change (storage event), a link that cannot be read, a link from another build of hello, the switch for a kernel not listed, storing failing (quota) and a browser keeping no data; case unreachable, hello to its end at 1280 light: the Memory tab's ☆ offers EIP's page, a position bookmark, a snapshot and the run's file; the bookmark's 🔗 copies its link (the clipboard holds it) or, refused, says to copy it from the context menu, and its link opened again finds it listed; Shift + right click on a page square opens no dialog; Import opens its file dialog and refuses a file that is no JSON; then hello-os paused (the Page tab's ☆ offers a line of EIP's page, the Calls tab's with nothing picked has nothing to add) with hello's bzImage at 404: the snapshot's Switch and Replay, Replay a file, the bookmark's jump and its Replay each say "kernels/hello/bzImage: HTTP 404" and hello-os keeps running; the Switch and the jump say so where they were started and the jump is dropped, FAILS on 0e4bd70a3: "Switching to hello..." stayed). On b9eeb8822 it fails: there is no ☆ button | snapdiff,bookmarks |
| R1 delta snapshots | suite deltasnap (hello at 390 dark and the minified Linux at 1280 light: a full snapshot at the kernel entry, then 10 saves a few steps apart, each a delta of the one before (base and depth on the row) storing exactly the pages v86's RAM changed in, smaller than the full one, the row saying "delta of #N: K pages changed" and the storage line "10 deltas"; after a reload snapshots 10, 4, 0, 7 and 1 restore to v86's RAM SHA-256, registers and instruction count at their saves; the diff of 3 and its delta 4 compares only the delta's pages and lists the pages v86's RAM changed, as does 0 to 10 across the chain; the download of delta 10 is a full v86 state (Python LZ4 decoder and `lz4 -d`) holding v86's RAM; deleting 5 makes 6 a delta of 4 with the union of both pages, deleting 0 makes 1 full, and after another reload 6, 10, 1 and 3 still restore exactly; a save right after restoring 3 is a delta of 3 with 0 pages; no horizontal scroll. A 64 MiB hello machine with 24 MiB of data: 36 pages changed and one zeroed give a 37-page delta under 1% of the full snapshot, no main-thread task over 200 ms while saving it, and Restore of the delta gives the RAM back. FAILS on 311c0d540: every save is full) | snapdiff,bookmarks,deltasnap |
| C1 snapshots compressed with LZ4 | suite snapdiff (every save of the S1 runs: the row says LZ4 level 1 with its time; hello's download is `*.v86state.lz4`, decoded by an independent Python LZ4 frame decoder that enforces the block end rules and by `lz4 -d` (installed in CI), and its RAM is v86's. A gzip record stored the S1 way still lists as "gzip level 6", restores to its EIP, registers and instruction count, diffs empty against an LZ4 snapshot of the same state, and downloads as `.v86state.gz`. A 64 MiB machine with 24 MiB of filled RAM at 1280 and 390 px: LZ4 level 1 row, no main-thread task over 200 ms while saving, smaller than the state, Restore gives the RAM back. FAILS on a29205d9b: no LZ4 row, no snapUnpack) | snapdiff |
| S1 named snapshots, kept across reloads, diff | suite snapdiff (hello at 1280 light and 390 dark, the minified Linux at 1280 dark and 390 light: Run to the kernel entry, save A, step 60 / 3,000, save B, guest RAM and registers read from v86 at both points; default names name the kernel and the count; rename B with Enter, a rename of A cancelled with Esc; hello: the download (gzip until C1, an LZ4 frame since) parsed in Python (v86 state layout) holds v86's RAM at B; reload: both listed with names, sizes, "stored" and the matching kernel; diff A to B lists exactly the changed pages and bytes per page, the changed registers with v86's values, the changed screen lines and both instruction counts; the hexdump marks exactly the changed bytes; the snapshot Worker then holds the listed pages of both sides only (P1d), and a page the diff does not list reads the same on both sides from the snapshots decoded again; "Page tab" shows B's bytes with a note, Back returns; Restore B after the reload gives B's EIP, registers, instruction count and screen, with last_result, the FPU status word and MXCSR back in wasm memory; B to now is empty right after it; Delete survives a reload; no horizontal scroll. Without IndexedDB the snapshot stays in memory with a note; with a quota below the site's usage the save says QuotaExceededError and keeps it in memory, not listed after a reload; Delete all asks twice and empties the store. A hello snapshot under hello-os says "for another kernel" with no Restore and a switch that brings Restore back, at 1280 and 390 px. 2 and 64 MiB of RAM at a 4x CPU throttle: no main-thread task over 200 ms while diffing two snapshots and one and now. FAILS on 7c1a58dbd. Case edges (hello at 1280): a store at a newer database version keeps the snapshot in memory and names the VersionError; in memory only, 9 saves keep the last 8; without the LZ4 module (404, no service worker) a save is kept raw ("not compressed"), restores and downloads as v86's plain state; Delete all's second press expires after 5 s; a rename shows at once in the diff and in the Page tab's note of a snapshot's page (FAILS on c28854dba: both kept the old name); Show live memory puts back v86's bytes; stored records of a kernel not in the list (its switch says to load it from disk), of hello-os at 3 MiB (the switch adds 3,072 KiB to the RAM menu and boots it) and of a delta whose base is gone (Download and Restore say so); Restore at another RAM size names the size to boot with. Case corrupt (hello at 1280): records written into IndexedDB beside a saved full snapshot and a delta of it, read after a reload: Restore of each names what is wrong (no LZ4 frame, FLG 48, a header checksum one off, a block whose match points before the output, a content size its block does not decode to, a frame of 100 stored bytes for 200, LZ4 bytes and a raw record that are not a v86 state, a v86 state of version 5, a delta of a "full" record that is a delta, a delta of another base) and leaves v86's RAM, registers and count as they were; the diff of that "full" delta fails with its reason and Delete of a base whose delta cannot be rebuilt keeps it and says why; Enter on an unchanged name is no rename; a 2 MiB snapshot diffed with hello at its end on 4 MiB lists exactly the pages above 2 MiB that hold bytes (counted from v86's RAM) and the hexdump of one shows zeros against v86's bytes, all 256 rows on "all rows", and the Page tab shows that page as the snapshot had it (zeros, its name, renamed at once); after the site's IndexedDB is cleared under the open page, Delete, Rename and Save say the database connection is closing and keep the snapshots in memory; with snapworker.js at 404 a save is kept raw and Restore says the snapshot worker failed) | snapdiff |
| D1 a restored snapshot replays | suite snapdiff, case replay (hello at 390 dark from 600,000 instructions, the minified Linux at 1280 light from 1,500,000, virtual clock 10/us: save, step 600,000 / 500,000, note EIP, registers, EFLAGS, the SHA-256 of RAM, the clock and the IRQ0 count; step 777 more, Restore: the count and the clock are the snapshot's; step as many again: all equal the first time). FAILS on e1730dcaa: count and clock run on from the Restore, the IRQ0 count after it differs (hello 3 vs 1, minified 2 vs 1). Suite debian: after the fast-forward to startup_32 the guest TSC equals the virtual clock (1 ms = 10^6 ticks; was 1,420,143,700 behind on e1730dcaa) | snapdiff,bookmarks; debian,dwarf,dwarf_import,runto,initramfs,coverage,navhist,tipmarks,legend,tabs,pwa |
| J2 the guest's date and random numbers on the virtual clock | suite guestin, no init script freezing Date or crypto (hello twice, 1280 light and 390 dark: the same RAM, the BIOS tick count at 0x46C that of 2026-01-01 00:00:00; `?rtc=2031-02-03T04:05:06Z&seed=7`: tick count 267,744 + a few, the Machine tab shows both; real time: the RTC reads the browser's date; a snapshot saved with `?rtc=`/`?seed=5` and restored after a reload with others puts back the start date, seed and generator state; Debian stepped 30,000,000 instructions after its entry twice: the same EIP, clock and RAM; Debian with its initramfs at full speed: `hwclock -u` and `date -u` at the prompt print the start date plus the virtual time, and two hwclock readings move with the virtual clock; case edges, hello at 1280 dark with the browser in Asia/Kolkata: an RTC alarm set through register B is at that time on the `?rtc=` day, the periodic and update interrupts start at the guest's date, VMware's GETTIME gives the guest's date and a zone offset of 0, the page's Date is the browser's again after; `?rtc=yesterday&seed=lots` are named on the Machine tab and the defaults used; a snapshot saved on real time restores there with the clock back at the snapshot's, and after a reload on the virtual clock the guest's date goes on from the RTC's at the save, the run says a snapshot without an input log was restored and the note over the screen names the Restore, FAILS on 8c05ba7fe: it said "Paused at the reset vector."). FAILS on 01b4e4d15 (tick counts and RAM differ, Debian RAM differs, the shell prints the browser's date); suite jitdet now runs without its init scripts and FAILS on 01b4e4d15 (minified and Debian RAM differ) | jitdet,guestin |
| J3 exact end stops | suite exactstop (Debian and Debian with its initramfs, each 3 times at 1280 light, 390 dark and 1280 dark, counted stepping `speed=full&count=1` and J1's full JIT speed `count=0`, virtual clock 10/us: the stop is the panic text (marked exact) or the prompt with the CPU halted, and v86's count, steps, EIP, RAM SHA-256, IRQ0, virtual time, the end or prompt row and under the JIT the slice-chain hash are the same in all 3; the count line's rate after the fast-forward, hello 1280 light and Debian 390 dark, is at most 100 M/s); suite jitdet runs Debian on to its exact panic-text stop. FAILS on df0fc50ed (stepped and JIT: the counts, EIP and RAM at both stops differ in every run, the prompt stop is not at a halt; the count line says 251.1 M/s for hello and 239263.1 M/s for Debian) | exactstop |
| J4 record and replay guest input | suite replay. Minified Linux stepped at 1k/s (390 light): keys typed at moments of wall time are logged, a snapshot and then a position bookmark keep the run, the snapshot's Replay and the bookmark's Replay boot again and end at the same count, v86 counter, EIP, RAM SHA-256, virtual time and screen. Debian with its initramfs at J1's full speed (1280 light): keys typed while paused at the prompt are held (14 scancodes for 7 keys), a Step there, a command typed while it runs; the log has the modes JIT, stepped, JIT; the downloaded run and the snapshot's run match the page; Replay in the page and the downloaded file replayed in a fresh 390 dark page started on hello end in the same state, with the command's output on the screen and the page's verdict "match". FAILS on 53f6f94f3 (nothing is held or logged, no Replay). Case refused (minified Linux at 1280 light, run to its end at 1M/s): a file that is not JSON, a run of another format, of format version 0, of a kernel not in the list and on a clock the page does not offer each say why and leave the URL as it was (FAILS on 51e78fcd5: the refused clock left the run's settings in the URL, so a reload booted with them); the run's replay, paused while it steps (20x CPU throttle) and then stepped, says "Replay stopped by Step at instruction N" and taints the run there. Case tampered (hello at 1280 light, its run downloaded at its end): edited runs without an end, on the real-time clock and with an unreadable log entry are refused with the reason; one for another build of hello (another kernel key) is refused before it boots (A3n); one with another RAM hash at its end and its last log entry a microsecond later replays and says "Replay differs from the recording (RAM; 1 input not at its recorded moment)"; one recorded on 3 MiB adds 3,072 KiB to the RAM menu, boots with it and differs in RAM. Case during (hello at 1280 dark, its run stepped from the reset vector, replayed at a 20x CPU throttle): 4 scancodes typed while the replay is paused are not given to the guest and the continued replay matches and says it ignored them; Step back while the next replay is paused stops it ("Replay stopped by Step back at instruction N") and steps back one; Back to a name that is no symbol says what Run to says, with Back to throughout (FAILS on 4e3e1ef8f: "Run to takes ..." in the Back to note) | jitdet,guestin,replay |
| R2 reverse execution | suite reverse. hello (390 dark, 1280 light) and the minified Linux (1280 light, 390 dark) stepped from the reset vector with a checkpoint every 20,000 instructions, Debian stepped from `startup_32` (JIT before it) with the page's own interval: forward to E, noting the machine at E-deep, E-1000, E-1 and E and every call in the last 20,000 instructions; Step back 1 (run bar), Step back 999 and Step back to E-deep (Debugger) each give the count, EIP, registers, segment registers, EFLAGS, CR0-CR4, v86's counter, clock, IRQ0 count, halt state, RAM SHA-256 and VGA text of the forward run there, 1 and 1,000 within 1 s; the recordings (coverage, paths, symbols, calls, task switches, milestones) unchanged; forward to E again: the same machine and recordings; back 100 and on to E + 30 (the re-run catches up at E and records on), then back 30 is the machine at E; Back to the function called most, twice: its last two calls with their registers; no jump history entries; a key typed after stepping back drops what was ahead; the JIT drops the history (Step back disabled, the line says why). Case trim (A3n, hello at 1280 light, a checkpoint every 1,000): exactly 32 checkpoints, Step back into the oldest group (its checkpoint cached), stepped past the newest: the 33rd trims the oldest group with the cached checkpoint, the cache goes, and Step back 700 after it is the machine recorded there. Debian with its initramfs at the prompt: "echo r2" typed and stepped until r2 is on the screen, Step back to before the keys (the keys waiting, r2 not on the screen), forward again: the same machine and input log. FAILS on 677f8a0fc (no Step back); after stepping back and forward again on hello the RAM differed by one SeaBIOS byte until the TSC fix | reverse |
| R3 every restore has the TSC as saved; a replay keeps the prompt stop | suite snapdiff, case replay tsc (hello at 1280 light saved at 1,300,000, 100,000 steps across SeaBIOS's TSC calibration, Restore, the same steps: the same RAM SHA-256; FAILS on bcb03313f: RAM differs, v86's set_tsc left the TSC off by the offset before the Restore). Suite replay, case prompt edge (hello paused: the step count of its first hlt; reloaded, stepped to 1 and 2 before it, the prompt text marked seen: run(1) / run(2) end on the hlt with "prompt" there; FAILS on bcb03313f: "count", the stop a replay lost when a recorded key was due at the prompt's hlt) and the Debian+initrd JIT replay with the exact fast-forward restore (the prompt then comes from stepping) | snapdiff,bookmarks,deltasnap; jitdet,guestin,replay |
| R4 the patched v86, a snapshot repeats the JIT run | suite jitsnap. The page's `v86.wasm` has the SHA-256 of the `gen-v86.sh` build and exports `jit_reset_hidden`, and stepper.js adds its step exports to it. Debian (1.0e9 to 2.55e9) and Debian+initrd (2.5e9 to 3.3e9) at 1280 light, on J1's det JIT from a pause: the page's Save at A, the run on to B (X1); Restore in the same page (X2), in a reloaded page from IndexedDB (X3), and a fresh page that boots to A, saves and restores (X4), each run to B: every slice end (count, EIP, registers and EFLAGS, IRQ0 count) and the end's RAM, registers and clock equal to X1's, and the guest's TSC on the virtual clock (within 1 ms, read twice at the same count) right after each restore and at the ends (it once came out nearly doubled after a reset: suite debian, CI run 43013630565). Debian+initrd at 390 dark: Pause past 2.5e9, Save (the log gets the reset), Continue to the (initramfs) prompt, Restore, Continue to the prompt again: the same count, EIP, RAM, registers and clock, no taint, Replay from boot matches. On 2f26f8c5d (npm's v86.wasm) it FAILS (see PROGRESS R4) | jitsnap |
| R5 reverse execution at JIT speed | suite jitrev. Debian at full speed paused past 2.5e9 (1280 light, `?revjitk=40000000`), Debian+initrd paused past 3.2e9 in the initramfs scripts (390 dark) and at its (initramfs) prompt (1280 light, the last stretch stepped by the exact stop): Step back is enabled with JIT checkpoints in the history; Step back 1 (run bar) and Step back 999 (Debugger) land at N-1 and N-1,000 within 10 s; Step 999 and Step 1 forward again give the registers, segment registers, EFLAGS, CR0-CR4, v86's counter, clock, IRQ0 count, halt state, RAM SHA-256 and VGA text stepped back to at N-1 and the live run's at the pause N; Back to over the JIT's stretches says it did not look there; forward from the history's start to N-1 again the same; Replay from boot (the Snapshots tab's button) of the run ending at N-1, and of the one ending at N-1,000, matches (EIP, RAM, screen, clock, counter) with the same registers. FAILS on 0eb730a31 (Step back disabled after the JIT ran) | jitrev |
| R6 the det JIT at v86's speed again | suite jitdet: Debian at full speed on the virtual clock (1280 light, 390 dark) waits for none of its compiled blocks in Chromium (FAILS on fcbabc36c: it waited for 112 of 137) and keeps its speed at 0.9 of v86's own loop or more. Suite jitrev, Debian+initrd at the (initramfs) prompt: Step back 1 from the hlt of the idle loop's "sti; hlt" lands on the sti, 2 back, and the status says why (it FAILED once the prompt came at that halt: "Stepped back 0 instructions", the machine still at the hlt). Case sti_irq: Debian paused where a slice of the JIT ended right after an sti's step and the timer's interrupt came in (2,520,692,931): Step back 1 and Step again give the paused machine (FAILS on dabd868e4: the interrupt was missing) | jitdet,guestin,replay; jitrev |
| X1 the page says what is deterministic | `check-text.py` also fails on stale claims in the page sources (its STALE list: SeaBIOS waiting on real time, the minified Linux calibrating its delay loop, counts that vary from run to run) (FAILS on 8ec1bc839: the count tooltip, the About tab and this README). The count tooltip and the About tab now say that on the virtual clock every count is the same in every run, stepped and at full JIT speed, and what still changes with the real-time clock | site |
| X2 one instruction count | suites snapdiff ("one count": hello 390 dark, the minified Linux 1280 light) and bookmarks ("one count": hello 1280 light, the minified Linux 390 dark): paused after Run to `hello_main` / `start_kernel` and 40 / 3,000 steps, the Machine tab's counters "now" row, its count line and the run badge give one count N (hello 1,405,793, v86's counter 1,405,880; minified 1,467,846, v86's 1,467,933); the snapshot's default name says @N, its row "instruction N", the diff to now "instruction N → N", the "This position" bookmark's default name @N and its row "after N instructions", tied to that snapshot; none shows v86's number; a position bookmark stored without the stepper's count (before X2) lists after a reload with v86's number. The bookmarks suite's position bookmark holds both counts. FAILS on c0bf0be0e (every name and row says v86's count, 87 higher) | snapdiff,bookmarks |
| B1 a power-on snapshot restores | suite snapdiff (hello at 1280 light and 390 dark, the minified Linux at 1280 dark, started paused at the reset vector F000:FFF0: the IDE controller's BAR0 and BAR1 have no BAR and the I/O bit set; Save snapshot there, Run to hello_main / start_kernel, Restore: no error, the registers, the instruction count and every RAM page are the snapshot's and the machine is paused; then Run to the same target stops there and hello prints Still alive; no page error, no horizontal scroll; screenshots after Restore and after the boot). FAILS on eb8579e5c: "restore_state failed: TypeError: Cannot read properties of undefined (reading 'original_bar')", the count and 22 pages wrong, a wasm "unreachable" page error | snapdiff |
| B2 one double tap is one open | suite graphopen (each of its four runs, after the double click or tap above: the same double click (1280 px) or double tap (390 px) on the function's box twice more, once with the open itself taking 900 ms longer (a wrapper around openFunction busy-waits after it) and once with the CPU 10x slower through CDP; each opens the function exactly once and adds one history entry, and Back returns to the Calls tab as it was). FAILS on 250ee59e1: with the 900 ms open every run opens twice, at 390 px that is two history entries (before (0, 2), after (2, 3)); the canvas's dblclick opened it, then the timer of the pointerup double-press detection opened it again because the 600 ms guard counted from the start of the open | speedasm,runbadge,memeip,graphopen,srcfiles |
| V3 no stale machine state | suite misc (`header_check_case`: hello booted with the debugger, the machine-state sections open in the Debugger, then booted again with a v86.wasm the page cannot patch: the Debugger shows no machine state; booted again with the page's v86.wasm: the sections are back and the CR0 row is this CPU's). FAILS on b8cd70deb: the Debugger still showed the previous machine's segments, control registers and FPU | boot,... |
| P1 installable, offline, update notice | suite pwa (locally the site is deployed twice into a temporary directory with `stamp.py`, served with Pages' caching; offline means the server answers nothing and the context is offline): the manifest is linked and parses, start_url and scope resolve to the site's directory, the icons load at their declared sizes (192, 512, maskable), theme-color for light and dark; Chromium's own parse of the manifest (CDP Page.getAppManifest) meets its install criteria (Page.getInstallabilityErrors is checked too, but Chromium 145 answers [] even for a page without a manifest); a service worker controls the page after the first visit and answers fetches; its version and cache names are the deployed commit. Online, hello paused: Run to hello_main, call stack, locals, Page listing and boot/hello.c in the Source panel. Offline: a reload boots hello to "Hello, World!", the minified Linux (never opened online) boots too, the same Debugger, Page and Source checks pass, Debian (never fetched) says "not available offline yet" with no page error. A second deploy (another commit in sw.js, version.json and the stamps, a marker in app.js): coming back online shows the update notice; Reload, pressed while the new worker still installs (one file of its precache is held back until Reload is pressed) and with no version.json check while it reloads, runs the new app.js under the new worker with only the new deploy's caches, and the notice does not show on it; then the new worker answers Range requests from its cache (206, a suffix range, 416 past the end), leaves a POST to the server, does not keep a precached file twice, keeps a fetched file only while the origin's storage has room (CDP quota override), and offline again boots hello and notes a file never fetched, leaves a request to another origin to the network (it fails, no 503) and, with index.html gone from its cache, answers the navigation with its own 503 offline page. Screenshots of the notes light and dark at 1280 and 390 px, no horizontal scroll. With `--base` the offline part aborts every request of the context and the new deploy is a version.json routed to another commit. Locally also (case edges): without sw.js the page warns `service worker:` in the console and boots with no controller and no note; a worker that never answers the version question still takes the page (after 3 s), and a version.json that is not JSON shows no notice; from an insecure origin (http://mkb.test routed to the server: no service worker API) hello boots with no note; a new deploy whose sw.js is missing: the old worker serves its page online without keeping it (offline the old deploy's page boots), and Reload from the old page reaches the new deploy; a second tab of a new deploy (its worker installed and waiting) activates its worker, and the first tab, of the old deploy, shows the notice naming the new build while the new tab does not. On 039c91717 it fails: no manifest, no service worker | debian,...,tabs,pwa |
| P2 a real install | `test_pwa_install.py` in the `pwa-install` job (headful Chromium under Xvfb: beforeinstallprompt, no installability errors or manifest warnings, PWA.install, chrome://web-app-internals, PWA.launch standalone, hello boots in the app window; four broken copies (no manifest link, icons 404, no service worker, start_url outside the scope) must each fail for their own reason), then against the live site | pwa-install |
| K1 boot check reads the screen | `test_qemu_screen_check.py` (the kernels job's -O0 boot output of run 42539920959, where curses drew "H", a backspace, escapes, a cursor-right and "ello, World!": the bytes lack "Hello, World!" and an expect pattern on them ends without a match, while the replayed 80x25 screen shows "Hello, World!" and "Still alive" on rows 9 and 10 for every read size from 1 byte up; output cut before "Still alive", the strings in the wrong order, overwritten or cleared text fail); `qemu_screen_check.py` boots hello and hello-os (18M and the low image at 1M) and the -O0 minified Linux in the workflow | kernels |
| U1/U2 unoptimized builds | qemu boot of the -O0 hello and minified Linux with both gate lines on the screen (`qemu_screen_check.py`); `check-code-identity.py` for each -O0 and -Os pair; `test_dwarf.py` on both builds of each; suite hello (every instruction of hello_main and put_line), suite unoptimized (minified Linux: eight Run to stops, single steps into calls, no "optimized out" at any address read, values vs gdb at each stop; the -Os entry must show some) | kernels; tasks,operands,runto_phone,srclinks,unoptimized; boot,... |
| E9b init.nasm found from the Source tab | suite srcfind (from the default page, no URL parameters and no page API: the Kernel menu's minified Linux, the Source tab, `init.nasm` typed in the filter, the `elo/init.nasm` row marked "no code" with no counts, a click on its name at 1280 px light and a tap on the row's middle at 390 px dark opens the Source panel on it with its text; at 390 px a tap on the middle of `init/`'s row, on its counts, opens and closes it; screenshots light and dark at both widths). On 6dd704043 it fails: no `elo/init.nasm` row, the tap on the row's middle does nothing | srcfind,panelfit,chattools,chatpageapi |
| A1b tabs beside the Source panel | suite panelfit (1280 px light: hello's `boot/hello.c` opened from the tree, then the Kernel menu's minified Linux closes the panel (it stayed on "boot/hello.c: not shipped"); with the panel open every element of the Machine tab (hello halted, the minified Linux counted at full speed) and of the Snapshots tab with a snapshot ends left of the panel and none runs past a box that clips or scrolls it, a snapshot's name at least 8 characters wide; 390 px dark, touch: the same for the Machine tab with the sheet closed and open and the Snapshots tab). On 6dd704043 it fails: 24 to 28 elements of the Machine tab under the panel (the counter table scrolled in its box, the run state's file:line cut), at 390 px the table's last column cut, the Snapshots table 958 px wide with the name 5 characters wide. The fix: the run box goes under the screen when less than 25rem is left, the counter headings wrap, the run state takes a line of its own when less than 14rem is left, and the Snapshots table becomes cards in a box under 60rem (container query) | srcfind,panelfit,chattools,chatpageapi |
| C1 AI chat panel | suite chat, against the local OpenAI-compatible server of `tests/browser/chat_mock.py` (another port: the requests are cross-origin, CORS applies; no real service or key). Lazy: after hello's boot no chat file was fetched and `#chat_root` is empty; a first click whose `chat.js` is refused marks the button "could not be loaded", the next click loads it; the button sits right above the menu toggle in its column at 1280 and 390 px, beside the Source panel and above the phone's sheet. Settings: the eleven presets; Custom URL's address, key and model and OpenRouter's key kept per preset across reloads; Load models (sorted, `models/` dropped; empty list, HTML, no CORS headers and a refused key each say so); Forget key removes the key from the field and from localStorage. 1280 light and 390 dark: an answer seen part way while it streams (Send turned into Queue beside a Stop button, C2c) that ends as Markdown (bold, code, lists, a code block, a table, a heading, a quote, a rule, links; a `javascript:` link stays text); the request's key, model, `stream: true`, system message and earlier messages; Stop of a slow answer (text kept, "Stopped.", the server saw the connection close) and of one that has not started; 401, 403 with the hint, no CORS headers, a closed port; Clear; Esc; the panel inside the window (the whole screen on a phone), the buttons left free on a desktop. Edges (1280 light): broken settings in localStorage, incomplete settings open Settings and keep the question, Enter sends, one JSON answer, an empty answer, an error event, no `[DONE]`, 404 (plain text), 429, 500, a 502 whose body ends early, an address that is not a URL, storage that refuses (the note says so; Forget key does not claim it forgot). Keys: the OpenRouter and Anthropic presets' real addresses answered by a route in the browser get only their own key (Anthropic also as `x-api-key` with its browser header); no request carries another service's key. On 110310dc6 it fails: no chat button. `test_chat.mjs` (site job): presets and storage, headers, errors, the event-stream reader (lines cut across chunks, CRLF, comments, `[DONE]`, error events) and the Markdown renderer | quests,memtabs,chat |
| C2 the AI chat's tools | suite chattools, against `chat_mock.py` playing tool-call scripts (`server.scripts`: the question "script:NAME", one list of calls per round) and checking each request as the services are known to (every call answered by a tool message, ids, arguments as text; Anthropic: no empty text; Gemini: the schema subset), refusing it with a 400 otherwise. The checks read each call's effect from the page (its store through `window.MKB`, the DOM, the selection, localStorage) and the results the next request carried. Page (1280 light, hello): `read_page` of the Debugger tab button against its text, `machine_state` (kernel, EIP equal to the stepper's, the screen's "Still alive"), `click` on the Debugger tab, `find_symbol` by name and by address (`hello_main+0x5`, its C line), `read_source` (lines equal to `srcFile`'s, the file list), `open_tab` (the tabs in order: debugger, source, settings, machine), `type_text` and `select` into the Source tab's React filter and sort (COV.q, COV.sort), the compact tabs checkbox (class and localStorage), `run_js` (a value, console output, a throw), `highlight` with a note, `open_source` (the panel at `boot/hello.c:3`), `present` Markdown and HTML (sandboxed frame: its script runs, `parent.document` gives SecurityError, the page's title unchanged, the frame's height follows its content), a text selection ("Still alive"); 20 lines in the conversation in order with arguments and results; Clear removes the marks. Variants: Anthropic (text before the calls, arguments in pieces, the text sent back), Gemini (whole calls without an index, finish_reason stop), every call numbered 0, one JSON answer: same effects and ids. Errors: an unknown tool, arguments that are not JSON, no element, a bad selector, typing into a button, no such option, an empty present, a bad address, no such tab or file each come back as an error result; Ollama's 400 and OpenRouter's 404 for tools say the model takes no tool calls; tools off (no tools and no tool messages sent, the answer comes; a model calling tools anyway gets a note); Stop while `run_js` waits (that call stopped, the next not run, no request after, the next question accepted); 64 rounds by default, a 16-round limit chosen (16 requests, a note naming the calls not run, the next question accepted); Settings' tool rounds: 16, 32, 64, 128 or no limit (kept in `mkb-chat`), with no limit a 20-round script runs to its end (21 requests, no note) and Stop ends an endless one after 25 rounds (no request after). Edges: a disabled button, a contenteditable, a readonly field, Enter sending a form, text selections, HTML and a cut outline, `run_js` values (an element, an Error, bigints, functions, Maps, Sets, typed arrays, a cycle, a value JSON refuses, a thrown number), arguments that are an array; without a debugger, with seven symbols, no symbols and no source list (set through `MKB.state`); a source file that stays loading while the machine is paused gives up after 10 s (`performance.now` is the paused virtual clock there). Phone (390 dark): tool lines and blocks inside the panel, the screen marked. Network: no CORS headers on 127.0.0.1 (CORS and `OLLAMA_ORIGINS` named), a closed port, `chatnet.js`'s address spaces and its granted / denied / undecided / unknown permission, public service, mixed content and abort cases, and a page on a public host name (Chromium's `--ip-address-space-overrides`) calling 127.0.0.1: the Local Network Access message, the server got nothing. On 9241906fc every case fails (no tools are offered, no `chatnet.js`). `test_chat.mjs`: tool calls merged from OpenAI, Gemini and index-0 pieces, the tools in the request, the schema subset, no-tools errors (400, 404, 422), the conversation sent (history cut at a question, empty text left out, no tools: no calls, "go on" sent with the question it continues), keys hidden in a result in every form | srcfind,panelfit,chattools,chatpageapi |
| C2c the AI chat's UX | suite chatux (`tests/browser/chatux.py`, `chatuxb.py`), against `chat_mock.py` (token counts when a request asks for them; `/nousage/` never counts, `/strict/` refuses `stream_options`; "brief" streams 3 s) and network failures made by a Playwright route. Models (1280 light, 390 dark): a click on the Model field lists every model (asked for on the click), typing filters, Down/Up/Enter pick (Up wraps), Esc closes the list only, an id not listed is kept as typed, the arrow lists all again, another address drops the list. Settings (both sizes): the summary of what is kept ("API key saved", never the key; the conversation's message count), Back, Esc and Done return with every message, storage that refuses says so. Retry (1280 light): two network failures after an answer: one automatic retry note, then an error line with Retry and no Settings button, the view stays, the wording blames no data-center address; Retry sends the same conversation; one failure: the second try answers; a failure in a tool loop: Retry goes on from the tool result (the tool ran once); Stop during the 2 s wait; a closed port first: Retry and Settings buttons, Settings only on a click. Queue (both sizes): two messages sent while a tool runs are listed as queued and go with the next request after the tool result (roles ... assistant, tool, user, user), nothing aborted, two requests; one sent while the answer streams starts the next question; take back; Stop puts it in the box. Busy (both sizes): `data-busy`, `aria-busy`, the label, the turning ring with the panel closed, the status line's seconds (2 s on), the tool and round, its role=status part the phase only, cleared after an answer, an error and Stop; still with reduced motion. Bubble (both sizes): alpha 0.85 and a blur, every text of the conversation and Settings at 4.5:1 or more over black and over white; Peek folds the panel (C2d); the model's marks with the pointer away (1280). Usage (both sizes): one answer's prompt tokens equal the mock's count, a two-round question sums three requests, the total; no counts: "about"; `stream_options` refused once then never sent. Trace (1280 light): the downloaded JSON's head, messages, the tool call's arguments, result and time, usage equal to the page's, no key of any service. Tool calls (both sizes): all, one line (folded, opens on a click), hidden (the count under the answer), kept across a reload. On f8044c837 every case fails (no list, no summary, no Retry, no queue, no busy state, an opaque panel, no counts, no trace, no setting). `test_chatux.mjs`: counts and estimates, the status line on a fake clock, which errors are sent again, a refused `stream_options` (400 and 422), the trace (no key), the Settings summary, each question's sums | chatux |
| C2b the page API | suite chatpageapi (hello, 1280 light, the chat's tools against `chat_mock.py`): the system message's map of the page with the kernel names; list_kernels; select_kernel "minified" refused with "did you mean: minified-linux"; select_kernel hello and boot wait for a new boot and "Still alive"; pause, step; grep_source finds "still alive" in boot/hello.c, read_source's find filters paths only; edit_source with the editor open (the textarea, the Source tab's list and `srcOverlay` show it; a text not there names the closest line); list_edits with its patch; wait_for seen and timed out (it says what the screen shows); run_js's `api`; build_status; revert_edit (editor and list back). On 976e42930 it fails (no such tools). Keys (1280 light): run_js's `localStorage` has no `mkb-chat`; the key read through `window.localStorage`, as base64, or put in the page's title and read with read_page comes back hidden, never in a request or the conversation; a 20,011-character result is cut at 8,000. Suite chatbuild (kit job: kits and clang.wasm): edit_source, rebuild_and_boot of hello until "Still rebuilt" (the page's screen and `#rb_status` done agree); a compile error back with clang's message; an `#include <linux/kernel.h>` the kit lacks: clang's "file not found" (not a bare "unreachable executed"), `missing_headers` and a note; revert. On the minified Linux, init/main.c and kernel/panic.c both broken: one rebuild fails naming both objects, with each one's messages. `test_pageapi.mjs` (site job): every entry described and implemented, its tool, each query and action against a fake page (the UI function called, the result, errors with suggestions, Stop) | srcfind,panelfit,chattools,chatpageapi |
| C2d the chat keeps to its task | suite chatkeep (`tests/browser/chatkeep.py`, `chatkeepb.py`, against `chat_mock.py`). Overlays (1280x720 and 1280x900 light, with and without a walkthrough; 390 dark with Peek): the narration box and the walkthrough never cover the chat's header buttons (`elementFromPoint` at each button) nor each other, the page's `overlays()` hook agrees, and so after a resize to 1100x640, closing and reopening the chat, and closing the walkthrough (the chat back to its height). Peek (1280 light, 390 dark, reduced motion): every text of the conversation on a surface of alpha 0.9 or more, the page behind blurred, contrast 4.5 or more; Peek folds the panel to its header and status line (the page under it clickable), Esc or a second click unfolds it at the same scroll; a 0.15 s animation, none with reduced motion. Repeats: the second identical failed call carries a hint, the third is not run, a success clears it; narrate seconds 0 keeps the box until the next one, which waits out the first one's reading time, and the title stays. Goal: the system message of every request has the task, a message sent while the model works and the plan, shown in the log as a plan block; a new question says "No plan yet". History: results older than 8 rounds go shortened, the requests stop growing, the footer and status line give the last request's size, Trace keeps every result in full and the system prompt with its version. Tour (minified-linux, the operator's 2026-12-28 request replayed): the plan, every stop shown with show_source (its line in `#src_panel`, the only mark, labelled with the function, seen by the user), a nonzero narration time, the header buttons free, Back to inside the stepped stretch; screenshots of 3 stops. On ad68976a6 it fails (no hook, no fold, no plan tool, no hints, nothing shortened). `test_chatkeep.mjs` (site job): the task, the plan, repeats, shortening, the prompt's sections, reading time, the trace | chatkeep |

## In-browser toolchain

`clang/clang.wasm` is clang and ld.lld 22.1.0 (with llvm-ar, llvm-nm,
llvm-objcopy, llvm-objdump, llvm-readobj and llvm-strip in the same
multicall module) with the x86 backend, built for wasm32-wasip1 by
`gen-clang-wasm.sh` (pins, licences and SHA-256 in `THIRD_PARTY.md`). It
is the compiler and linker for rebuilding a kernel in the page. The E0
spike (plan site-edit-rebuild, PROGRESS) compiled hello, minified Linux
and Debian 6.1 files and linked their kernels with it in Chromium,
Firefox and Node, byte-identical to a native clang/lld of the same
commit. `clang-wasm.yml` builds it when the script changes (about two
hours), caches it by the script's hash and checks every file
(`gen-clang-wasm.sh --check`, plus a changed licence file that must fail
the check); the Pages workflow calls it and deploys `clang/`. The service
worker does not precache it (77 MB); the page fetches it only when a
`ClangWorker` loads it.

The page runs it in a Worker (plan step E0c). `clang.js` (loaded by
`index.html`) is the API the editor and the rebuild call: `new
ClangWorker()`, `load()` (fetch and compile `clang/clang.wasm`, no deploy
stamp, so the HTTP cache keeps it across deploys), `write([[path,
bytes or text]])`, `read(paths)`, `remove(paths)`, `list()` and
`run(argv, { cwd, env, stdin, outputs })`, which answers the tool's exit
code, stdout, stderr, the requested output files, the Worker's time and
the wasm memory at the exit. `clangworker.js` keeps the in-memory file system
for the Worker's life and runs each tool (argv[0]: clang, ld.lld,
llvm-ar, ...) on a fresh instance. `wasi.js` is the WASI preview1 layer,
written here for this module instead of a third-party shim: the E0 spike's
@bjorn3/browser_wasi_shim copied a whole file on every write that extended
it (43% of a Chromium profile); here a file is a buffer that grows by
doubling plus a length, and the hot calls (fd_read, fd_write, fd_seek,
fd_pread) make no BigInt beyond the 64-bit arguments WebAssembly passes.
The build directory is preopened as "/" and as its absolute path with
PWD set to it, like `check-wasm-objects.mjs` does with Node's WASI, so
relative paths and `DW_AT_comp_dir` are what the native build saw. A
WASI call it does not have answers ENOSYS, so a module that imports more
still instantiates.
llvm-objcopy and llvm-strip write their output and then set its mode
with fchmod, which wasi-libc answers with ENOSYS without asking the WASI
layer, so they failed with "Function not implemented" after writing the
file (found in E0c, under Node's WASI too). `gen-clang-wasm.sh` applies
one patch to the pinned source: on WASI, LLVM's `setPermissions(FD)`
does nothing and succeeds (WASI preview1 has no file modes).

The kernel builds' host tools run in the same Worker (plan step E0d):
`gen-host-tools.py` builds them for wasm32-wasip1 with the wasi-sdk that
`gen-clang-wasm.sh` pins, from each kernel's own source and with the
compile command its build used (kbuild's `.cmd` file of the tool, or
`make -n` for hello): `scripts/kallsyms`, `scripts/sorttable`,
`scripts/recordmcount` (it rewrites Debian's objects after the compile:
the clang build's config has `FTRACE_MCOUNT_USE_RECORDMCOUNT`, where
Debian's GCC build records mcount calls in the compiler),
`arch/x86/tools/relocs`, `arch/x86/boot/tools/build` and
`arch/x86/boot/compressed/mkpiggy` of the Debian tree (the minified
Linux has only the last two), hello's `tools/build`, and nasm 2.16.03
from its release tarball (SHA-256 of the tarball and of `nasm.wasm`
pinned; `--check`). `hosttools/wasi-shim.c` is linked into each: mmap
that writes a shared mapping back at munmap (sorttable sorts vmlinux in
place), a thread function run to its end in `pthread_create` and the one
`popen` sorttable makes (grep and awk on System.map); the kernel sources
stay unchanged. `ClangWorker.load(url, name)` loads such a module under
a name and `run(argv, { module: name })` runs it; `mkdir(paths)` makes
the directories a tool writes into.
`capture-host-tools.py` records, after a full build, what each native
tool read and wrote: it puts a wrapper in place of each tool (and of
nasm, ld.lld, llvm-objcopy and llvm-nm in PATH), deletes the files that
come before the steps of interest, runs the build's own command again
and then checks that the bzImage came out the same. The clang-worker
job runs every recorded run again in the page's Worker in Chromium,
Firefox and WebKit (`test_clang_worker.py --tool-fixtures`): every file
written and the stdout must equal CI's bytes, for hello -O0 and -Os
(nasm, ld.lld, llvm-objcopy, llvm-nm, tools/build), the minified Linux
-O0 and -Os (llvm-objcopy, mkpiggy, tools/build) and Debian built with
clang (recordmcount on `fs/open.o` and `kernel/sched/core.o`, kallsyms,
sorttable, relocs, llvm-objcopy, mkpiggy, tools/build); per tool, its
first run again with its largest input cut to half must fail or write
other bytes.

`test_clang_worker.py` (CI job `clang-worker`, Chromium, Firefox and
WebKit) feeds a page's `ClangWorker` the inputs of CI's own compiles and
checks the objects byte for byte against CI's: `check-wasm-objects.mjs
--own-wasi --fixture=DIR` (kernels and debian-clang jobs) runs each
compile under `wasi.js` in Node, reading the build directory's files as
clang opens them, and writes per object its argv, directory and every
file read, with the SHA-256 of the build's object (or of the native
clang's rerun). Fixtures: hello and hello -Os, plain and -g;
`fs/namei.o` and `init/main.o` of the minified Linux -O0 and -Os, plain
and -g; Debian's `fs/open.o` and `kernel/sched/core.o`. On the first one
it also checks that another `-O` level and an edited source give other
bytes and the source written back gives CI's again, runs ld.lld -r,
llvm-objcopy -O binary to stdout and to a file (the same bytes), llvm-ar
and llvm-nm, and the API's
failures (a run before load, a 404 module, a Worker that does not start,
terminate with a request pending). `testdata/wasi-probe.c`, built in the
job by the wasi-sdk that `gen-clang-wasm.sh` pins, runs in a ClangWorker
of its own and checks the WASI calls the way wasi-libc makes them (stdin,
clocks, files that grow, shrink and have holes, append, seek, directories
and readdir, rename, unlink, rmdir, and the errors: EEXIST, ENOENT,
EISDIR, ENOTDIR, ENOTEMPTY, ENOTSUP for links and sleeping); the kbuild
host tools of step E0d are such programs. Node's WASI fails 5 of its
53 checks (it has symlinks and sleeps), so the probe tells layers apart. It prints the times and the peak RSS
of the browser; `--json` keeps them, `--firefox-profile` profiles
Firefox (Gecko profiler) and prints where the Worker's thread spent its
samples, `--no-automation` starts Firefox (or `--firefox-binary`) without
Playwright on a page that runs the same checks by itself and posts the
result. Measured (PROGRESS of plan step E0c): Debian's
`kernel/sched/core.c` takes 5.0-7.8 s in Chromium, Firefox and WebKit,
and 98% of Firefox's samples are in clang's own wasm code (wasi.js 0.1%).
The Firefox of Playwright 1.60 (Firefox 150, its own build) took 24 s:
it has no optimizing wasm compiler (with the baseline compiler off it
answers "no WebAssembly compiler available"), with or without Playwright
attached; Mozilla's Firefox 150 and 160 and Playwright's newer Firefox
159 do not have that problem.

CI builds the kernels with the native clang/lld 22.1.0 of
`gen-clang-native.sh`: the same source and pins as `clang.wasm`, the same
tools in one llvm-driver binary, a Release build for x86_64 Linux,
written as a reproducible tar whose SHA-256 the script pins (`--check`
also fails when its pins differ from `gen-clang-wasm.sh`'s).
`clang-native.yml` builds and caches it like `clang-wasm.yml`; the
kernels job unpacks it to `/opt/clang-22` and puts its `bin/` first in
PATH (Debian's llvm package stays for llvm-dwarfdump and
llvm-symbolizer). `check-wasm-objects.mjs` runs `clang.wasm` under Node's
WASI on the exact command line of a build's object (kbuild's `.cmd`, or
`make -n` for hello) in the build directory and fails unless the object
is byte-identical: in CI for hello and hello -Os, the minified Linux -O0
and -Os, each plain and -g, and for the `debian-clang` job, which builds
Debian 6.1 686 from its source package and config with the same clang
(`gen-debian-clang.sh`, LLVM=1, bzImage), boots it in qemu to the root-fs
panic and checks four of its objects (kbuild's recordmcount rewrites the
kernel's objects after the compile, so `fs/open.o` and
`kernel/sched/core.o` are compared with the native clang's output of the
same command, `--native-rerun`; the decompressor's `misc.o` and
`string.o` with the build's). Its `--self-test` compiles the first object
at another `-O` level and must see a difference.

### Editing the source (srcedit.js)

The Source panel's Edit turns the file shown into an editor: a
`<textarea>` (no wrapping, Tab inserts a tab, Escape gives the focus back
to Edit, Ctrl+S saves at once) with a column of line numbers scrolled with
it. Measured before choosing: CodeMirror 6 (`codemirror` 6.0.1,
`@codemirror/lang-cpp` 6.0.2, esbuild 0.24.0, minified IIFE) is 518,778 B
(166,662 B gzip -9) with its basic setup and C highlighting, 278,914 B
(90,386 B gzip) with only the view, the state and the default keymap,
against 862,628 B (270,353 B gzip) for all of the page's own scripts. The
textarea costs nothing, keeps the browser's undo, selection, IME and phone
keyboard, and opens Debian's `kernel/sched/core.c` (11,293 lines) in about
0.6 s; what it lacks is highlighting.

Edits are an overlay over the tree the kernel was built from: IndexedDB
`mkb-srcedit`, store `edits`, key [kernel, path], value
`{ kernel, path, base, text }` (base: the text the edit started from, null
for a new file; text null: deleted); a file typed back to its base is no
longer an edit. Without IndexedDB they stay in memory and the page says
they go with a reload. The listings, the Debugger and the panel's own view
keep the built text (their line numbers and coverage belong to that
build); the panel says when its file has edits. Rebuild and boot
(rebuild.js, below) builds a kernel from the edits: then the built text
is the edited one. The Source tab's "Your
edits" lists the changed files (+added -removed lines) with a diff and a
revert each (a revert takes a second press within 5 s), downloads all of
them as `<kernel>-edits.patch`, a git patch with a/ and b/ paths relative
to the kernel's tree (`git apply` in the tree), and applies an uploaded
unified diff (git diff or diff -u, with or without a/ b/, new and deleted
files, "\ No newline at end of file") to the edits: each hunk at its line
or the nearest place its old lines are, every file or none.

`srcOverlay` is the API for the in-browser build (E3, E4), for the shown
kernel: `ready` (a promise: the stored edits are read), `paths()` (the
changed files, sorted), `read(path)` (the text with the overlay applied;
null when deleted or not in the tree), `original(path)` (the built text;
null for a new file), `write(path, text)`, `revert(path)`, `patch()` and
`apply(patchText)`.

Tests: `test_srcedit.mjs` (site job) runs the diff, the patch writer and
the patch reader against git on random texts and edits (lines added,
removed, changed, the last newline taken or given, new and deleted files):
each patch srcedit.js writes must `git apply` to the edited text, and each
patch git writes must give it through srcedit.js. Suite `srcedit` of
`test_browser.py` edits hello's `boot/hello.c` (at 1280 px light and 390 px
dark), the minified Linux's `init/main.c` plus a header and a new file
(1280 dark, 390 light) and Debian's `kernel/sched/core.c`: the editor holds
the shipped text with one number per line, typed text and Tab land in it
(also while the Machine tab has the VM's keys), the numbers follow the
scroll, the downloaded patch `git apply`s on the shipped files, a git
patch with one stale hunk changes nothing and names the file, the good one
applies, a reload keeps everything, typing the shipped text back drops the
edit, Revert and Revert all need two presses; and once without IndexedDB.

### Build kits (gen-kit.py, kit.js)

A build kit is what the page needs to build a kernel again (plan step
E3), made in the kernels job from the -g build of hello, hello -Os, the
minified Linux -O0 and -Os (`gen-kits.sh`, deployed as `kits/`):

- the objects of the -g build, each with its compile command and the
  files it includes (kbuild's `.cmd` files: `cmd_OBJ` up to the first
  `;`, `deps_OBJ`; hello: the compile run again with `-MD`); the plain
  build's objects are not shipped: the -g bzImage is the one the page
  boots (hello's byte for byte; the minified Linux's but the 20 bytes of
  its build-id note, a hash over the -g ELF: `check-code-identity.py`,
  and the kit's `shipped.differs` says where)
- every source and header those objects include, and the files the
  steps read (linker scripts, `usr/initramfs_data.cpio`, kbuild's
  generated headers)
- the steps after the compile as the build ran them: `gen-kit.py` puts
  wrappers in place of clang, ld.lld, llvm-ar, llvm-nm, llvm-objcopy,
  nasm, sed and cat (and of the tree's host tools), touches every object
  (kbuild) or deletes the outputs (hello) and runs the build's own
  command again. Each run records its argv, the files it read and wrote
  and where its stdin and stdout went; the steps that lead to vmlinux
  (hello: `kernel.elf`) and the bzImage are kept in order: the thin
  archives, the LTO `ld -r` and the final link, `nm | sed` for
  `voffset.h` and `zoffset.h`, objcopy, kbuild's `{ cat; size_append; }`
  (step `cat-size`), mkpiggy, the compiles that read a file a step made
  (`piggy.o`, `header.o`), tools/build; hello's `0x$(nm | sed)` argument
  is a variable of the step. The kit is `kits/NAME.json` (format in
  `gen-kit.py`) plus `kits/blobs/SHA256.gz` (every file and object,
  gzipped, fetched only when a build needs it) and `SHA256.wasm` (the host
  tools of `gen-host-tools.py`, nasm).

`kit.js` (loaded by `index.html`) runs a kit on a `ClangWorker`:
`kitSource("kits/")`, `kitBuild(cc, kit, src, { compile, edits, keep })`
with `compile` false (CI's objects, then the steps), `"all"` (every object
from the sources first) or `"changed"` (the objects that include a file of
`edits`, from `kitUsers(kit)`, the map file -> objects). sed, cat and
cat-size run in JavaScript (`kitSed`: the GNU sed subset the kits use,
checked against GNU sed on `testdata/sed-cases.json`); clang.wasm cannot
start a process, so a `.S` compile runs the jobs `clang -###` lists
(`clang -cc1 -E`, then `clang -cc1as`) itself. Every blob is checked
against its SHA-256 and every step's output against CI's. A fetch that
gets a server error is tried again after 0.5, 1 and 2 s (GitHub Pages
answered 503 to one of the 32 parallel blob fetches in E3's live check).

The kits do not make kbuild's generated headers again (`autoconf.h`,
`asm-offsets.h`, `bounds.h`, the syscall tables): they are files of the
kit as CI made them (listed by `gen-kit.py`, kind 1 in the kit), and an
edit that should change one of them (a struct field asm-offsets reads) is
not rebuilt; vdso2c (no vdso in these kernels) would be a host tool in
wasm when that matters.

The minified Linux's /init is rebuilt (plan E9). `minified/elo/init.nasm`
is assembled by `nasm -f bin` (`elo/Makefile`; the binary `elo/init` is
committed) and `usr/gen_initramfs.sh` packs every file of `elo/` (`init`,
`init.nasm`, `Makefile`, with their mode and owner) plus `/dev` and
`/dev/console` into `usr/initramfs_data.cpio` with `usr/gen_init_cpio`;
`usr/initramfs_data.S` puts it into vmlinux with `.incbin`. Its kit has
two generators (`gen` in the kit, `gen-kit.py --gen-nasm
elo/init=elo/init.nasm --initramfs usr/initramfs_data.cpio=elo`): the nasm
command, with the pinned nasm 2.16.03 in wasm that hello's kit uses
(`gen-host-tools.py nasm`, SHA-256 and licence checked by `--check`), and
gen_init_cpio's input lines as the script writes them (mode and owner
read from CI's checkout). The cpio is written by `kitcpio.js`, a
JavaScript port of `gen_init_cpio.c` (newc, every mtime 0, inodes from
721, the trailer and the padding to 512 bytes). `gen-kit.py` checks both
when it makes the kit: nasm's output is the tree's `elo/init` and its
Python `newc()` of the lines is CI's cpio. In the page a generator runs
when one of its inputs is edited, or with "compile every object"; what it
makes counts as an edit, so `usr/initramfs_data.o` (the cpio's only user)
is compiled again and the link steps follow. An assembly error stops the
build with nasm's `elo/init.nasm:LINE: error: ...` in the messages box and
the log, like a compile error. `gen-src.js --extra elo/init.nasm` lists
the file in the minified kernels' `src/` (no DWARF names it; a note says
what it is); a rebuilt kernel's `src/` made in the page lists it too.
How to find it (E9b): pick minified Linux in the Machine tab's Kernel
menu, open the Source tab, type `init.nasm` in its filter (or open
`elo/`) and tap the `init.nasm` row: the Source panel opens on it, then
Edit. The tree lists such files (coverage.js `covTree`, from
`SRC.extra`) under their directory, marked "no code" in place of the
counts; with the panel open, its Files lists them too. A tap anywhere on
a row outside its buttons does what its arrow does (a file without
functions opens), so on a phone the row's middle works as well as its
name. The page shows no symbols or
disassembly of userspace programs, /init included: the symbols, the
listings and the DWARF are vmlinux's (the shipped /init has none either).
Neither kernel compresses its image (hello has no decompressor, the
minified Linux's `vmlinux.bin.raw` is the raw image with its size), so no
compressor runs in the page; the editable Debian's gzip is kgzip in wasm
(below).

Tests: `test_kit.mjs --unit` (kitSed against GNU sed, kitUsers, the
errors, kitCpio against `gen_init_cpio` compiled with cc on three input
lists and five refused lines) and `--build` (the kernels job, Node 20,
wasi.js and clang.wasm: every kit from CI's objects and again from the
sources, every object, step and generator output, vmlinux and bzImage
CI's bytes; an edit of `init/main.c` or `boot/hello.c` gives other
products; for the minified Linux, the string /init prints edited: /init
and the cpio made again, only `usr/initramfs_data.o` compiled, the string
in the bzImage; `elo/init.nasm` unchanged as an edit: every product CI's
bytes; an undefined symbol: `elo/init.nasm:45: error:`). `test_kit.py` (job `kit`):
Chromium, Firefox and WebKit, the same builds in the page plus hello
with "Hello, World!" edited to "Hello, Kit!!!", synthetic kits for the
errors, the `.S` path and a cpio generator (its bytes against
`gen-kit.py`'s `newc()`, a refused line, a missing file), and qemu boots of the bzImages the browsers
wrote (each browser's bytes equal). `gen-kit.py --budget TREE` estimates
a kit of a built kbuild tree (the debian-clang job prints Debian's).

### The editable Debian (plan E6)

The kernel list has "Debian 6.1 686 from source, clang (editable)"
(`debian-6.1-686-clang`): Debian's source package 6.1.176-1 and the
config of `linux-image-6.1.0-50-686`, built by the debian-clang job with
the native clang/lld 22.1.0 that clang.wasm is made from
(`gen-debian-clang.sh`, `LLVM=1`, bzImage only), booted with Debian's
initramfs and `break` to the `(initramfs)` prompt. The shipped Debian
sample stays Debian's own GCC-built binary. Its kernels.json entry has
`"editable": true`: the suites that pick "a Debian with an initramfs"
(replay, exactstop, guestin, jitsnap, initramfs, misc) mean Debian's own
kernel and skip it. What differs from Debian's
config (`config.diff` in the job's artifact): what olddefconfig drops for
clang (DRM_AMD_DC, FORTIFY_SOURCE, mcount by the compiler -> recordmcount,
...), the empty certificate lists (Debian's certificates are not in the
source), and gzip in place of XZ: the page compresses the image with
kgzip (`hosttools/kgzip.c` over the pinned zlib 1.3.1, built for the
build host and for wasm32-wasip1 by `gen-host-tools.py kgzip`; the build
runs with `KGZIP=kgzip`), at tens of MB/s where XZ in wasm would take
tens of seconds. `KALLSYMS_EXTRA_PASS=1` keeps the number of kallsyms
links fixed. Its release is 6.1.176 (Debian's is 6.1.0-50-686), so the
initramfs does not load Debian's GCC-built modules into it.

Its build kit is made like the minified Linux's, with what this build
adds: the objects of vmlinux and of the boot image have no debug
sections (`gen-kit.py --strip`: 342.7 MB of -g objects -> 39.2 MB; make
links them again and `check-code-identity.py` proves the code equal to
the -g build's, reading the gzip payload of the bzImage); grep runs in
the page (`kitGrep`: `scripts/mksysmap`'s `nm -n | grep -v`); kbuild's
recordmcount runs after a compile in the page (an object's `post` step,
`--recordmcount`); sorttable reads System.map through its popen of grep
(`--tool-input`); the data files of the kernel (symbols, DWARF shards,
source) come from the -g vmlinux. Size: 5269 files (71 MB, 19.2 MB
gzipped), 2242 objects (31.5 MB, 12.2 MB gzipped), host tools 0.4 MB,
`kits/debian-6.1-686-clang.json` 0.9 MB gzipped: 32 MB on the site,
fetched only when this kernel is rebuilt. The job is cached by the hash
of everything it is made from (`deps-hash.py` follows the imports of its
Node tools): an unchanged input skips its ~25 minutes.

A rebuild in the page (d-claude, i7-6700, Chromium 159): link only
(CI's bytes) 29 s: fetch 33 MiB in 5.6 s, the 271 steps (three kallsyms
links, the final link, sorttable, relocs, kgzip, mkpiggy, the boot code,
tools/build) in 23 s; an edit of init/main.c 31 s to the bzImage
(compiling init/main.o and recordmcount 4.5 s). Memory: the largest wasm
memory of a run is ld.lld's 123 MiB (the -g link took 764 MiB in E0);
the browser's processes together (PSS) go from 540 MiB with the page
idle to 1.86 GB at most, the renderer with the Worker 1.4 GB. So: a
desktop or laptop with 4 GB of RAM and about 2 GB free for the browser;
not a phone. The -g link (all objects with DWARF, 156 MB gzipped to
fetch, about 3.4 GB of browser memory in E0) is not offered.

While the page builds, the machine is paused (it ran at full speed in the
same tab and made Debian's link ten times slower on 2 cores); it runs again
when the build fails, and the built kernel boots anyway. An unchanged
rebuild of this kit (CI's bytes, the page's bzImage) takes the shipped
kernel's data files as they are: its ELF has no DWARF of its own.

What the rebuilt kernel's debugger shows: its symbols and disassembly,
made in this browser, and the DWARF of every unit from two sources
(`dbgmerge.js`). The objects compiled in the page keep their debug
sections, so the rebuilt ELF has their DWARF, made into data files here;
the other units have none in the rebuilt ELF, and CI's DWARF of the
shipped kernel (the -g build of the same code) is used for them, moved to
the new addresses. Each symbol of the shipped kernel is paired with the
rebuilt kernel's symbol of the same name and size, runs of pairs moved by
the same amount become intervals, and the line rows, ranges, call frame
information, parameters and locals (with their location lists and
DW_OP_addr), the function facts, the variables and files.json of a 64 KiB
shard of the new addresses are made from CI's shards of the old ones,
shifted, plus the compiled units' own rows. The code of the compiled units
comes from their own DWARF only. The Variables list is CI's, moved, plus
every variable of the compiled units that CI's list lacks at its address
(a global the edit added, or one whose size changed): its type and the
types that type reaches are copied from the compiled units' type table
into CI's with new ids (the two tables number their types differently),
its section and file are named in CI's lists (`test_dbgmerge.mjs`, and
the watches of the new globals in suite `rebuild_debian`). The Source
panel reads the build's tree (the kit's files with your edits), so the
file list keeps every file.

What can differ from a -g build of the edited tree: a symbol whose name
appears a different number of times in the two kernels, or whose size
changed in an object that was not compiled here, is not paired (its code
has no DWARF in the rebuilt kernel); the lines-with-code count of a file
that both sources list (a header the edited unit includes) is the larger
of the two.

Tests: test_kit.mjs (debian-clang job, Node): link only gives CI's
vmlinux and bzImage, an edit compiles one object, init/main.c compiled
again (with recordmcount) is CI's -g object. `test_kit.py --debian` (kit
job, Chromium and Firefox): the same in the page's Worker plus a header
edit, the times and the memory; the edited bzImage boots in qemu to
"Run /init as init (edited in the page)" and `(initramfs)`. Suite
`rebuild_debian` (kit job): the clicks of a user, below.

### Rebuild and boot (rebuild.js)

How to try it: pick hello in the kernel list, open the Source tab, tap
`hello.c` (or any C line in a listing), press Edit, change a string or add
a function, press **Rebuild and boot** (in the editor's bar, or under "Your
edits" in the Source tab). The page builds the kernel again with your
edits, boots it in the Machine tab and then makes its debug data.

`rebuild.js` (plan step E4) runs the shown kernel's build kit (kit.js)
with the edits of srcedit.js's overlay (`kitBuild` with `compile:
"changed"`: the objects that include an edited file are compiled by
clang.wasm, the others are CI's; "compile every object": `"all"`). Each
build runs in a new `ClangWorker` (terminated after it). The status line
and a progress bar follow kitBuild's `onstep` events (loading clang.wasm,
fetching the kit's blobs, each object compiled, each link step); the
editor's button shows the percentage. Then:

- the bzImage replaces the kernel (`useImage`, the same RAM), named
  `<kernel> (rebuilt here)`, with `image.from` (the kernel whose source it
  is: its edits, its kit, the next Rebuild) and `image.edits` (the text
  of each file it was built from)
- the ELF of the build (hello's `kernel.elf`, the minified Linux's
  `vmlinux`, with DWARF) is imported as an unstripped vmlinux would be:
  its symbols at once (`applySymbols`), its DWARF read as needed
  (`dbgImport`) until genimport.js has made symbols.json, disasm.json and
  the DWARF shards in a Worker; nothing is kept in IndexedDB or
  localStorage for it (an unchanged rebuild has the shipped kernel's SHA-256)
- the source tree is the kit's files with the edits in place, given to
  source.js as a picked tree, so genimport.js makes `src/` from it: the
  listings, the Source panel, the coverage tree and the Debugger read the
  edited text at the lines the new DWARF names
- the kernel boots in the Machine tab (on a phone the Source panel's sheet
  is closed for the screen)

The build log (plan step E4a): "Build log" under the status opens a
`<pre>` that fills while the build runs: each compile and link step as a
shell command line (arguments quoted as a POSIX shell takes them), then
what it printed (clang's warnings and errors, red when it failed) and
`exit N, T s` with where its stdout went (a file, or the next step: a pipe
or the shell's `$(...)`); `# ` lines are the page's notes (the kit read,
clang.wasm loaded, the kit's files fetched, the phases' times and the
products' SHA-256 at the end, or why it failed). kit.js gives the
commands as `onstep` events `command` (before) and `output` (after, also
for a failure). The log follows its end while it is scrolled to the end,
stays after the build (also after an error) until the next one, and "Copy
the log" puts its text on the clipboard (without clipboard access it
selects it).

The status says which bytes came out: "identical to CI's build" with the
SHA-256 of each product (the kit's `products`) when nothing changed them,
else the new bzImage's hash next to CI's. A step that fails (clang's
errors, a link error) shows its messages under the status in the Source
tab and the running kernel stays. An edit the kit cannot build with (a
deleted file, a file that is not in the kit) is refused with its name.
Download bzImage / Download ELF save the products. "Back to the shipped
kernel" loads the kernel from the list again. Only the kernels of
`kits/index.json` have the button (hello, hello -Os, the minified Linux
-O0 and -Os, the editable Debian); for others it says why. Nothing of the rebuilt kernel
survives a reload.

Test: suite `rebuild` of `test_browser.py` (job `kit`, which has the kits
and clang.wasm). At 1280 px it opens `boot/hello.c` from the Source tab's
file list, presses Edit, types a new function `e4_marker` (7 lines above
`hello_main`) and a new string that calls it, and presses the editor's
Rebuild and boot: the progress names each phase and only grows, the
Machine tab shows the new string, `e4_marker` is in the symbols at the
address of the downloaded ELF's `.symtab`, the DWARF lines of
`e4_marker` and `hello_main` are the edited file's, the source the
listings read is the edited text, the Page listing at `e4_marker` shows
`return 4;`, the coverage tree's `hello.c` has more lines with code than
the shipped one and lines run; a compile error shows clang's message in
the Source tab and keeps the kernel; Revert all and a rebuild of every
object give the bzImage the page ships and the kit's `kernel.elf` byte for
byte; Back to the shipped kernel. At 390 px (touch, dark) the editor's
button, the screen after the rebuild, the Source tab; and a site without
`kits/index.json` says why there is no rebuild. Then the edges: a kit list
without hello (the reason names the kernels it has), a new file and a
deleted file refused by name, and another kernel chosen while the build
runs (its kit held back): built, not booted. Screenshots light and dark
of each. At 390 px the run state toggle covers no word of the Rebuild and
boot row with the window scrolled so the row is level with it (on a phone
the box keeps the toggle's column free, like the listings). kits/index.json answered 503 twice and
then the list: the button is enabled after the third request; always 503:
four requests, then "kits/index.json: HTTP 503" (E5a; kitFetch, the same
retry as the kit's own files). At 1280 px with the Source panel and the
build log open, nothing of the page runs past the panel's edge.

**Nothing under the Source panel (E5a, suite overlap).** At wider screens
with the Source panel open, the page (header, tabs, every tab) keeps to the
left of the panel (`body` padding as wide as the panel). Since the panel
changes the column's width, the Page listing is drawn again when it opens
or closes; it keeps the line it showed (or the jump's target it was asked
to show, also when drawing the panel takes long on a slow host:
listingHold/listingKeep). The menu toggle floats as before (H1): left of
the panel, right above the sheet on a phone. E5a first put it on an opaque
bar across the bottom (on a phone, and across the page's column while the
panel is open); the operator asked for that bar to go, so it went. The
suite opens hello and walks every tab, the window scrolled from top to end
in steps: at 390 px (also with the Source sheet open, Machine, Source and
Page) and at 1280 px with and without the Source panel the page never
scrolls sideways (what the toggle lies over is recorded, not checked); at
1280 px with the panel open no element of the header or the tabs runs past
the panel's edge (inside a scroll box: its visible part); the Page listing
scrolled to its middle still shows its line after the panel opens and after
it closes. Screenshots overlap-390-machine, overlap-390-sheet and
overlap-1280-panel, light and dark. On 3f805207f it fails with 46 to 182
elements under the panel.

The status line ends with the time of the build and of its phases
(fetching the kit, compiling, linking). Suite `rebuild_linux` (plan step
E5, also in job `kit`) does the same clicks on the minified Linux -O0 at
1280 px (light) and -Os at 390 px (touch, dark), started with
`speed=full`: open `init/main.c` from the file list, Edit, add a string
and a `kernel_write` of it to the console in `console_on_rootfs` (printk
prints nothing in this kernel, /dev/console does), Rebuild and boot. The
page compiles `init/main.o` (exactly the kit's users of `init/main.c`),
runs the 44 link steps (the LTO `ld -r`, the boot code, tools/build),
boots it, and the screen shows the string before /init's `Hello, World!`
and `Still alive`; the data files are made in the page (symbols,
disassembly, DWARF, source), `kernel_init` and `console_on_rootfs` have
the edited file's line numbers in the DWARF, the source the listings read
and the Source panel are the edited text, the downloaded bzImage holds
the string. Then an edit of `include/linux/tty_driver.h`: the objects
compiled are exactly the users of the two edited files in the kit's
dependency map. Then Revert all and "compile every object": 127 objects
compiled, vmlinux and bzImage are the kit's bytes and the bzImage is the
shipped one but for the 20-byte build-id (`kit.shipped.differs`). It
reports the seconds from the press to the string on the screen and to the
data files.

Suite `rebuild_init` (plan E9, job `kit`) edits the minified Linux's
/init at 1280 px (-O0, light) and 390 px (-Os, touch, dark): the Source
panel opened from the file list, Files, `init.nasm`, its note ("the
source of /init"), Edit, `'Hello, World!'` typed over with `'Hello from
an edited /init!'`, Rebuild and boot. The progress says "Making elo/init
(nasm, 1 of 2)" and "Making usr/initramfs_data.cpio (gen_init_cpio, 2 of
2)", the build log has the nasm command and gen_init_cpio's input lines
(47 commands: 2 generators, 1 compile, 44 link steps), exactly
`usr/initramfs_data.o` is compiled, the screen shows the new string and
then `Still alive` (no `Hello, World!`), the downloaded bzImage holds it
and the rebuilt kernel's `src/` (made in the page) lists `elo/init.nasm`
with the edited text. Then `mov eax, [nosuchlabel]` added after the first
`int 0x80`: not built, "elo/init: nasm failed", the messages box has
``elo/init.nasm:45: error: symbol `nosuchlabel' not defined``, the log has
`exit 1` and no clang command, the machine keeps the kernel it ran.
`rebuild_linux`'s unchanged rebuild of every object runs both generators
and still gives CI's bytes. On d-claude (`speed=full`): built in 6.7 s
(-O0) and 7.8 s (-Os), the new string on the screen 7.6 s and 8.6 s after
the press (edit to boot).

Suite `rebuild_debian` (plan E6, job `kit`) does it on the editable
Debian at 1280 px: boots it with `speed=full` to `(initramfs)`, edits
`init/main.c` (`Run %s as init process` -> `Run %s as init (edited in
the page)`, and a function `e6_moved` added at its end, which moves the
code after `init/main.o`), Rebuild and boot: exactly `init/main.o` compiled
(recordmcount after it), 273 link steps, the screen shows `Run /init as
init (edited in the page)` and then `(initramfs)`, the data files are made
here and the edited line is in the DWARF lines of `run_init_process` and
`kernel_init`. `do_sys_open` (fs/open.c, not compiled, 16 bytes further
on) has, at the same offsets, the shipped kernel's line rows (each row's
inline chain), parameters and locals (name, type, whether it has a
location there) and CFI rows; `kernel_init` and `e6_moved` have lines and
locals; the Source tab lists every one of the shipped kernel's 3,180 files
(on eafff2367, before CI's DWARF was moved: no DWARF for `do_sys_open`, 37
files). `rebuild` (hello's untouched `put_line`, its lines moved down by
the inserted ones) and `rebuild_linux` (`filp_open` in fs/open.c) check
the same, though their kits keep the objects' DWARF. Back to the shipped kernel, a
header that few objects include (`include/linux/assoc_array_priv.h`):
exactly its users and `init/main.o` are compiled. Back again, Revert all,
Rebuild and boot: 0 objects compiled, vmlinux and bzImage are the kit's
bytes and the bzImage is the page's. On d-claude (shared, with a second
browser running for part of it): the shipped kernel at `(initramfs)` 216 s
after the page opened; the edit built in 65 s (fetching 9 s, compiling
5 s, linking 30 s, clang.wasm and the data files the rest) and its line on
the screen 233 s after the press: the boot in v86 is most of the
edit-to-boot time.

The build log is tested in both suites: while the build still runs the
log already holds command lines (a MutationObserver records the log and
the build's state each time it grows); after it, the log holds clang and
ld.lld command lines with `exit 0` and `# Done in`; for the minified
Linux, opened during the build, it has one command per compiled object
and per link step (45) and stayed scrolled to its end as it grew; the
compile error's log has clang's `error: expected expression`, `exit 1`
and no link command; Copy puts the whole text on the clipboard, and with
the clipboard refused it selects it; at 390 px it fits the screen.
Screenshots `rebuild-*-buildlog-{light,dark}`.

### Patch running kernel (hotpatch.jsx, hpelf.js)

How to try it: pick hello with `?paused=1` (or press Pause at any time),
open `boot/hello.c` in the Source panel, Edit, change `put_line` (say
`(unsigned char)(*s++ ^ 0x20)`), wait a moment for "Ready" under the
Source tab's "Patch running kernel" (the same button is in the editor's
bar), press it, then Continue: the lines come out with their case swapped,
without a reboot.

While the machine is paused and exactly one C file of the shown kernel
differs from the code it runs (the shipped text, a rebuilt kernel's edit
or an earlier patch's), the page checks the edit in the background: the
file's object is compiled twice by clang.wasm with the kit's own command
line (`hpArgv`: no LTO, so the minified Linux's bitcode objects become
machine code, and `-ffunction-sections`, so references between functions
are relocations), once with the running text and once with the edit, in a
`ClangWorker` kept for the next check. `hpPlan` compares the two objects:

- per function: its bytes with the relocated places blanked, plus what
  each relocation points at (a symbol, a function and offset, a string by
  its text, a variable and offset). A function that inlines an edited
  one changes too and is replaced with it; in a section of several
  functions (`.init.text`: the assembler resolved the calls inside it)
  the functions after the edit count as changed;
- per data section: size, symbols and contents (relocations by what they
  point at); global constants by their bytes.

It refuses, and the button stays disabled with the reason under it: data
added, removed or initialised differently ("a patch replaces code
only"), a removed global function, a changed signature (the declaration
text of the function in the two sources, `hpProto`), a function that uses
what the kernel set up at boot (static keys in `__jump_table`, as
`pr_debug` does; `__ex_table`; static call, retpoline and return thunk
sites; dynamic debug descriptors), no room left, and from the running
machine: a function the kernel also inlined elsewhere (its DWARF's
inlined copies outside the replaced functions), a jump target the CPU is
stopped inside, reserved memory not mapped where the code expects it,
and a replaced function whose running code is not what its source
compiles to here (`hpVerify`: the kernel's bytes against the object's,
except the relocated places and the sites the kernel patched at boot).
That last check matters for the minified Linux, which is linked with LTO:
LLVM gives its internal functions the fastcc convention (arguments in ECX
and EDX), so most of its functions differ from a compile of their unit
without LTO, and a call the replaced code did not make is refused there
(its callee may take its arguments elsewhere). Its functions that do
match include `do_exit`, `kernel_init` and `rest_init`.
Alternatives, BUG/WARN entries and SMP lock prefixes keep their compiled
instructions, which are valid on any CPU (the status notes it).

The plan lays the changed and the new functions out in the reserved
memory with the read-only data they use (string literals, switch tables),
copied; relocations point at the copies for the replaced functions and at
the running kernel's addresses for everything else (its symbols.json;
for Debian's trimmed symbols the static variables come from types.json,
by name and file; a name LTO promoted to `name.llvm.N` counts as
`name`); calls of `mcount`/`__fentry__` become 5-byte NOPs, as the
kernel's ftrace made them at boot. Pressing the button writes the code
and a 5-byte `jmp rel32` at each old entry (`emulator.write_memory`: the
JIT drops its code of those pages; M1 records them as the emulator's
writes).

The reserved memory is physical 0x60000-0x7FFFF (128 KiB) of conventional
memory, mapped by Linux at PAGE_OFFSET + address: Linux reserves the
whole first megabyte from its allocator (`memblock_reserve(0, SZ_1M)` in
`setup_arch`, kept in the minified tree), its BIOS corruption check scans
only the first 64 KiB, v86 puts the real-mode setup and the command line
at 0x90000 and up, the BIOS keeps its data below 0x1000 and from the
EBDA up, and hello only uses its image and stack at 1 MiB. No kernel
binary and no command line changed. Suite `hotpatch` checks that the
range is zero when each kernel is paused for its first patch (hello at
`hello_main`, the minified Linux at `start_kernel`, Debian at its
`(initramfs)` prompt) and still holds the patch's bytes after the new
code ran. Patches fill it in turn; a boot empties it.

A patch is part of the run (`replay.js` `inputPatch`): logged at the
instruction count where it was made with its bytes, like typed keys (J4).
A replay writes it at the same count; stepping back over it restores the
memory without it and stepping forward again writes it again; a snapshot
carries the log, so restoring one taken before a patch gives a machine
without it and one taken after gives the patch. The page derives the
patches the machine has from its log (`hpSync`): the list under the
button, the reserved bytes in use, the text each file now runs, and the
symbols of the copies (`put_line (patch 1)`) for the listings, the Calls
and the Debugger. Suite `hotpatch` checks each of these on hello, the
minified Linux and Debian rebuilt from source: the patch in the run's log
at its count, Step back and Step over it, the two snapshots restored, and
a replay of the patched run from boot that matches.

A patch made after stepping back starts another timeline: the checkpoints
and recordings ahead of it are dropped (`revBranch`), because they hold
memory without the patch. A machine stopped at exactly a logged patch's
count has the patch (`inputPatchHere`), so a snapshot taken there keeps it.
The JIT cannot see the lines on the screen or `panic()`, so a run with an
end ahead of it, recorded or dropped by going another way, is stepped up to
that end (`endAhead`) and reports the same stages; a snapshot keeps the
stages its run had reached and whether an end was ahead (`stagesNow`), also
for a restore after the page was reloaded. The count at full speed
keeps a checkpoint every 8 usual spacings, so Debian's Step back works at
its prompt with the default settings. A replay that reaches a CPU halted
for good puts in the inputs logged at that count before it compares the
end, so a patch made at a run's stop replays (A3zc, `hr_stop_replay`).
Suite `hprun` (job `kit`) drives these through the page.

A restored snapshot goes on as its run did. A stepped run and a run under
the JIT get their timer interrupts at different instructions, so a run that
was being counted (or was stepped back into a counted stretch) is stepped
again up to its next stop: Debian reaches its prompt at the same count with
the same RAM, registers, clock and IRQ0 count (`stop.stepped` in the
snapshot). The stepper's record of executed addresses is not in a snapshot
and holds what later runs added, so after a restore, a step back or another
way the unique EIP cells say "not known" for stages reached from there. Keys
typed while the machine is stopped wait for Continue, and the overlay says
so. Suite `restored` (job `kit`) drives these through the page.

Before the kernel entry the JIT runs the boot in slices. Pause there keeps
the slice, and Continue goes on with it, so the run is the one that was not
paused.
Save refuses that stretch and says why: a restored machine has no JIT state
and cannot repeat the slices. A step, keys or a patch made at such a pause
start another run, stepped from there. "From 1 MiB" counts from the entry
the fast-forward runs to (Debian's 16 MiB), and a stage after a restored
point shows as not reached until the run gets there. (A speed, count or
clock picked there counts from the entry on, plan A3j.) Suite `preentry` (job
`kit`) drives these through the page.

Snapshots stored by older versions of the page can come from that stretch.
Their records have no `stop.jitBeforeEntry`, and `snapRefused` (snaprecord.js)
turns off Restore and Replay on their rows, with the reason, when they cannot
repeat their run: a boot with the fast-forward, or a boot started paused and
counted at full speed. Older snapshots after the entry, and those of a paused
boot that was uncounted or slower, keep working.

Which records are from before the entry is decided from facts a record
cannot get wrong (plan A3f). Pages before A3e set `sinceEntry` at the first
instruction at 1 MiB, the bzImage's 32-bit entry. That is the kernel's own
entry only for a kernel linked there (hello, the minified Linux). Debian's
entry is at 16 MiB, after the decompressor: a snapshot of 658155e08 at
182,380,564 instructions says `sinceEntry` 1,475,578, and the entry is at
390,976,943. For such a kernel the saved CR0 decides: paging still off means
the kernel has not started, unless the count is at or past an entry this
page has seen for the same kernel and boot settings (paging comes on 56,000
instructions after Debian's entry, 16,000 after the minified Linux's; hello
never turns it on). A bookmark that holds such a snapshot offers neither
Restore nor Replay and says why on its row.

A run that ends on the fast-forward cannot be replayed: the JIT runs that
part in slices, and a replay cannot stop at the same instruction. Download
run and Replay at a pause there refuse as Save does, and a run saved there
(a bookmark's) carries `preEntry: true`, which `runCheck` (replay.js)
refuses. A run file of an older page has no such mark: its replay is refused
when its boot's fast-forward reaches the entry past the run's end, with the
machine left as any boot with those settings is there, the count on, so
Continue goes on as that boot (Debian's prompt at 1,446,429,767). Suite
`preentry_old` (job `kit`) makes the older records with 658155e08's own
buttons, served on the same origin (CI builds that page from git), and
drives the rest through the page.

Whether a restored run is stepped or runs under the JIT is decided as for
the run it was saved from (plan A3g). `stop.endAhead` in the record says
whether that run had an end ahead to step to; the machine's own end,
recorded by a run on from the snapshot, no longer counts. Before, a Run to
start_kernel with the count off on the minified Linux, Save, Continue ended
under the JIT at 2,129,295, and Restore + Continue stepped to 2,129,674 with
other RAM. Records from before A3b have no `endAhead` and keep the old rule.

The IRQ0 count is the PIT's raises of IRQ0 in this run (a hook on
`device_raise_irq`). The fast-forward reaches the kernel entry inside a JIT
slice, restores the slice's start and steps to the entry: the raises of that
stretch were counted twice (Debian: 15, its prompt said 25,664; a log of
every raise shows 25,649 in a fast-forward boot and in a `?fastforward=0`
boot alike). The count now goes back with the slice. A record says whether
its count is right (`stop.irq0Exact`); for an older one the count is right
only for a boot without the fast-forward, and otherwise the clock line says
"IRQ0 count not known" after its Restore.

At 390 px, and beside the Source panel, the Diff writes the picked names out
under its pickers, where a select cuts a long one. A window resized or turned
to the phone layout with the Source sheet open brings the overlay's reason,
the run buttons and Step back's reason above the sheet, as showing the
Machine tab does, and beside the panel the run controls keep the menu
toggle's column free (it covered the speed picker at 844x390). Suite
`restoreway` (job `kit`) drives these through the page.

A stop does not change the way a run goes on (plan A3h). A boot that steps to
the kernel entry (the entry phase: any speed but full at boot, speed full
picked while paused) goes on stepping from there with the count off too, and
a Run to, Step or Pause and Continue keep that: Continue decided anew and ran
the JIT, another run (the minified Linux halted at 2,129,295 for its panic at
2,129,674, every stage "not reached"; Debian's prompt at 1,508,693,176 with
IRQ0 9,164 for 1,446,429,767 and 25,649). The record keeps it
(`stop.stepAtFull`), so Restore after a reload goes the same way. A
count or clock picked decides again (a speed: below). A run that goes on with the JIT (speed
full at boot) is another run after a Step or a stepped Run to, as stepping and
the JIT deliver the timer's interrupts at other instructions; Continue says
so on the count line. Under the JIT the stages whose line the screen shows
say "run by the JIT", and exit() and panic() "not known (JIT)".

The kernel entry is the link entry from the symbols with or without the
fast-forward (Debian's `startup_32` at 16 MiB, after its bzImage's
decompressor at 1 MiB): `?fastforward=0` said 0x100000 after 1,475,578 and
the fast-forward 0x1000000 after 390,976,943, and the table's "from 1 MiB"
counted from either; the column is now "from entry". Restore of a snapshot
past the entry writes the entry line (it stayed empty until the end after a
reload).

Step back from where the JIT stopped restores the newest checkpoint, whose
state comes back from the Worker with its packing: rebuilding it there from
its chain of deltas took 7.9 s of the 11 s that Debian+initrd's Step back 1
at the prompt took (d-claude). At 390 px and beside the Source panel the
lines under the run controls keep the menu toggle's column free (the panic
badge sat over the end banner), and beside the panel the counters table too,
compact, its k/o counts wrapping after the slash. Showing the Machine tab
with the Source sheet open brings the speed picker above the sheet too where
it fits. Suite `sameway` (job `kit`) drives these through the page.

A speed picked keeps the run's way or the page says it changes (plan A3i). A
run the page has only stepped so far is stepped on when "full (JIT)" is
picked, and the count line says so: the JIT from a pause there was another
run with nothing said (the minified Linux stepped at 100k/s, paused at 1.6 M:
halted at 2,129,295 for its panic at 2,129,674; with a stepped Run to do_exit
first the end matched, under "another run" and "Halted"). A run the JIT ran
(`jitRan`, kept in the record) is another run when a slower speed steps it
and again when the JIT goes on; the same when the count is switched off at
full speed. The count line says so each time, also after a Run to that runs
the JIT with breakpoints in a stepped run; the lines the JIT wrote there are
"run by the JIT" (the next step took them for its own). A speed picked on
the fast-forward to the entry changes nothing about this.

A run stepped on at full speed keeps reverse checkpoints, as far apart as
the count's. A first visit to Debian+initrd with full speed picked and the
count off had none at its prompt, and Step back was off because the history
"starts when the page steps the CPU".

Records say whether they know the count at the link entry
(`stop.entryKnown`). An older one of a kernel not linked at 1 MiB may hold
the count at 1 MiB (658155e08: Debian's decompressor at 1,475,578). Restore
then takes the entry this page has seen for the same kernel and boot
settings; without one, the entry line and the "from entry" cells say "not
known", and the Calls tab counts from reset.

The Source tab's coverage tree picks its narrow columns by its own width (a
container query): beside the panel at 844x390 its name column was 0 px. With
the Source sheet open at 390 px the page scrolls 60 px further, so the menu
toggle covers nothing at its end (it sat over the build line's "· run").
Suite `pickway` (job `kit`) drives these through the page, `preentry_old`
the older record.

What decides a run is kept in one place, `stepper.way` (way.js, plan A3j),
in place of `stepAtFull`, `steppedOff` and `jitRan` above, and what the page
says about a run is derived from it: whether this is the untouched run (the
same boot, let run to its stop), what Continue would make of it, what full
speed is, and which stages the JIT may have run. Besides the boot settings
and the inputs in the log (keys, patches) a run is decided by:

- its way, stretch by stretch: the fast-forward to the entry, stepping, the
  JIT in slices, a Run to with the JIT and breakpoints, v86's own loop on
  real time. Where stepping pauses and how fast it goes decide nothing, nor
  does a Pause between two slices of the JIT;
- where the JIT's slices end: where it started, and the resets of v86's
  hidden JIT state. A Save, a Restore, and a Step back to a stepped
  checkpoint reset it, and so do the JIT's own checkpoints, at counts that
  follow from the last reset (`REV.resetAt`, `REV.jitMs`; `?revjitk=` moves
  them), so the untouched run has those too. A saved and a restored run
  have them at the same counts;
- the clock: its rate, where each rate began, and real time;
- how it goes on: whether the count steps it up to the stop, and whether the
  JIT may run it at full speed with the count off (a boot that way, the
  count switched off at full speed, or past the stop).

A control that is picked changes nothing until the machine moves. The clock
is set in `clockGo` (run.js) when it does, on the fast-forward at the kernel
entry; before, picking another clock dropped the JIT's checkpoints at once
(Debian's prompt at 1,516,509,139 after picking one and picking it back, for
1,508,693,176), and real time ran on while paused. Every stretch the machine
runs goes through `wayMoved`, which compares it with the untouched run's
there. A difference is a turn (`way.turns`), kept with its count and
reason (what it makes of the run: below). `wayPending` is the turn Continue would make: it is said while the
machine is paused and gone when the control is picked back. A count
switched off and on again goes on counting; once the JIT has run, the count
line says that the count starts with the next boot. Saving in the middle
of what the JIT runs is a turn. Saving stepped back does not reset the JIT's
state any more: Continue goes forward on the recorded run from a checkpoint,
and that reset in its log made it another run. A Pause while the stepper
runs to the JIT's exact stop goes on stepping there. A Run to from a pause
on the fast-forward goes on with the fast-forward's own slices. A Restore
pauses a running machine first. Past its stop the untouched run has ended,
and nothing is a turn.

Snapshots (`meta.stop.way`), run files, bookmarks and replays (`run.way`)
keep it, and a Restore puts back the snapshot's clock too: another one
picked is said and counts from Continue. A replay that matched goes on as its
run does (no JIT checkpoint until one is due). For an older record `wayOld`
reads its log, its clock change and, since A3i, `stop.jitRan`. One saved
under the JIT was reset by its Save. What such a record does not say is said
to be not known.

The IRQ0 count is the number of times v86's PIT raised IRQ0, however the
run got there (plan A3k; A3j's page added periods, see below). v86 raises it
once per timer check, however many of its periods have passed. Stepping
checks every 1,024 instructions, the JIT and the fast-forward between two
slices, which can be longer than a period (549,254 instructions at 10/µs, the
BIOS's 54.9 ms). So two ways to the same state can raise it a different
number of times. Measured on Debian+initrd with a hook on each raise: the
fast-forward raises 4,221 times on the way to the kernel entry, stepping
4,225, with the same RAM, registers and clock, and the guest takes the same 2
of them (30,808 and 30,812 at the prompt; `pickway` checks both). Stepping
can pass over periods too, when the guest has set a short reload. Records of
A3j's page hold the raises and the periods added (`irq0Merged`), so the page
shows their raises.

What belongs to a run has one record (plan A3k, `RUN_NEW` in stepbase.js):
its way, the stages it has reached, its end and prompt, its kernel entry, the
IRQ0 count, the screen's text, and what of these is not known.
`Stepper.runTake` takes all of it and `runPut` puts all of it back, and
nothing else copies these fields. Snapshots (`meta.stop`, `whole`),
checkpoints of the reverse history (`cp.run`) and the start of the
fast-forward's slice keep it. Stepped back, `Stepper.tip` holds the run as
it was at the furthest count; its stages and way come back as the count gets
to them, and all of it at that count, and another way drops it. Each place
had copied its own choice of fields before, and the rest stayed another
run's. Found by the tests below on 6276ca3ff:

- Restore kept this machine's end and prompt ("Kernel panic ... after
  -2,967,859 instructions", "end: not reached" on a halted CPU);
- turns were kept by their count, so stepped back to where the clock had been
  changed, the machine ran on at the new clock and the page did not say so,
  and a Save there lost the change. The checkpoint now has the turns made
  before it, also at its own count;
- the fast-forward went back to its slice's start with the screen's text
  from past its target: at 1000/µs the minified Linux runs to its end in that
  slice, and "Hello, World!" was found at 2,000,001, before the kernel;
- a replay to a halted end showed no end, and stepped back inside the JIT's
  slice that wrote the lines, their rows said "not reached";
- v86 keeps the byte of its port 0x92 (the A20 gate) in a closure that
  `save_state()` does not have. SeaBIOS reads it at each call of 16-bit code:
  a snapshot saved in the BIOS and restored after a reload was another run
  with nothing said (first different at 1,070,840 at 10/µs, `in al, 0x92`
  reading 0 for 2). The record has it (`port92`). Older records do not: there
  a Restore leaves it as it is.

A stored record's data is a Blob. It looks as if the browser can still be
taking a large one's bytes from the page after IndexedDB's put is done, and
a page closed then loses them (a guess from what follows). Debian's 29 MB
record saved by 8be32daf3's or 6276ca3ff's page, with the page closed right
after "Saved", was listed and could not be read ("The requested file could
not be read"). With 6276ca3ff's page, closed 3 s later it could, and so it
could in all 7 tries that let the page have its service worker, closed at
once (with service workers blocked, 11 of 11 were lost; why is not known). The page now reads a byte of the stored record before it says
"Saved". Suite `wholerun_debian` blocks service workers and closes the page
at once. (Records lost by an older page stay listed, and Restore says that
it failed. This page's records read back without the change too, so the
suite fails on 6276ca3ff and not on this page without it.)

The page reads the guest's page tables itself (pagewalk.js), also for
`Stepper.nextPhys`, the physical address of the next instruction, which most
drawing asks for. v86's own walk traps inside its wasm on a page that is not
mapped, and the machine went on wrongly after that. A stop or a draw exactly
at such an instruction made another run. The minified Linux has one: init's
first instruction, at 2,121,749 at 10/µs. Asked there, init was killed and
the kernel panicked 5,315 instructions early with nothing said. The same
5,315 were missing in CI run 46383258824 (suite ways).

Older records have no end and no prompt. Where their state or their way says
that the run had got there (a CPU halted for good, the panic's last line on
the screen, a stop in the way), it is shown, with the count where it is
known. Nothing is taken from the machine that restores them.

Changes between two virtual clocks are in the input log (`clock`), so a
replay makes them. A change keeps the clock before it (`was`). While the
machine has not moved with the new clock, picking the old one restores it
exactly, also after stepping back to it, and the run is the one before the
change. A replay keeps its own turns: if it leaves its recording, the page
says what this machine ran.

A change of clock and a hot patch make another run, and the count line says
"This is another run". Any other turn only moves the moments at which the
timer is checked, and the run can come back to the untouched one's state.
The JIT's slices end where compiled blocks do. One Step at the minified
Linux's reset vector still ends the first slice at 100,005, as the untouched
run's does, and everything after it is the same; Debian's entry stepped to
start_kernel, then the JIT, ends as the JIT from the entry does. Before the
stop the page cannot tell, and says "This can be another run". Keys typed
before the stop can make another run, too. At its stop the page compares the
count, EIP, registers, RAM, screen and clock with the untouched run's, and
then says that this is another run or that it stopped in the same state. It
knows the untouched run's stop from two places (stops.js):

- `stops.json`, which the site ships: every kernel of the list with its own
  RAM, command line, date and seed, on each virtual clock, stepped, run by
  the JIT, and run by the JIT from a paused reset vector. `gen-stops.py`
  boots each of them in the built page (jobs `stops` and `stops-all`), and
  other runners boot each one again (job `stops-check`): another state or
  another key fails CI. It needs no storage.
- this browser's own untouched runs, up to 40 boots (`mkb-stops-2` in
  localStorage, per deployed build), for every other boot. They go before
  the shipped ones.

Where neither knows it (another RAM size, command line or initrd, a rebuilt
kernel or one from disk, not seen here), it stays "can be". The key of a
stop has the SHA-256 of the kernel's and the initrd's bytes and every setting
that decides the run (filekey.js, replay.js `STOP_KEYS`). It is the key of
the files the machine was powered on with (`booted`), also while other ones
load. It was kept for the files' sizes: another initrd of the same size had
the first one's key, and its stop was kept under it. Stops under the old name
`mkb-stops` are not read. Without WebCrypto there is no hash, and no stop is
kept or compared. The count line says at which instruction a run was
hot-patched, from the log, so also after a Save, a reload, a Restore and a
Replay.

`wayPlan` (way.js) is the one place that decides what Continue does: the
fast-forward held there goes on, a run stepped back first goes along its
recording, and then the machine is stepped or the JIT runs it. `resume`
(run.js) does it, and the notice, the speed menu and "stays the same run"
are read from it. So they know what is recorded ahead of a run stepped back:
a hot patch that Continue makes again is named with its instruction, and
back from the JIT's end nothing is foretold. Another clock picked there, or
keys typed, go in where the machine stands, also where the JIT ran the part
ahead (A3za: there Continue and Step went along the recorded run first, at its
old clock, under the menu's new one). Back at the reset vector the clock
picked is the boot's. Behind a recorded end the machine is then stepped,
also with the count off, because the JIT does not see the stages up to an
end: the menu says "full (stepped)" and the notice "and it is stepped"
(bmtie's bt_jitclock compares both with what Continue ran). A recorded prompt or end stops
Continue and Step there. (Debian's prompt did not where the JIT had run up to
it: Debian+initrd 1,000 instructions back, Debian clang 200,000 back.) A
replay paused before the kernel entry goes on with the fast-forward.

v86's own loop (real time at full speed) runs instructions the page does not
count. From there on the run's counts say "not counted": rows, end, menu and
snapshots, also after a Restore (`uncounted`). When the JIT ran past the
entry unseen, "from entry" says "not known", and the end's count is the one
from reset (it was called "from the kernel entry"). A Restore counts as the
saved run did, and sets the count box as it was at the Save, also where the
run is not counted on (at its end, or past what the JIT ran). The stepping
time in the count line is the run's and comes back with it. The box is off
where a boot is not counted, also at a slow speed. Unique EIPs are known
where the page stepped all of the run up to there, else "not known".
A3zd: the look at the halt also reads the screen, so a stage line that the
own loop wrote just before it halted is "run by the JIT" there, as at any
other look (wholerun case wr_real_missed; rndway seed 23055 had its rows
"not reached" under lines the screen showed, 1 run in 12).

Run to with the JIT holds v86's timers while the CPU is halted on one of its
breakpoints. v86's HLT runs them at once, and a due IRQ0 returned past a
one-byte breakpoint: at 1,192,493,660 Debian's run_init_process ran on over
the rest of its first instruction, so Run to never stopped. Debian's
rest_init had run already (at 462,775,005). Such a Run to now stops at the
prompt or the end, and the page says when an instruction at the target ran
before, when a Run to of this run has stopped there (`ranTo`), or that it
does not know.

Without the debugger (v86.wasm exports no interpreter) v86's own loop runs
the machine. The tabs say that the debugger is off, not that no machine
runs. A replay is refused, and a snapshot's name says "not counted".

Suites `wholerun`, `willrun` and their `_debian` ones check these through the
page (`hprun` with a compiled patch). Suite `stops` checks the verdicts of a
first visit. Suites
`rndway` (minified Linux) and `rndway_debian` run seeded random sequences of
3 to 8 controls (rndops.py), then Continue. They check the rows, end, entry,
menus, count line and IRQ0 after every control, and the end and the notice
against the untouched run of the same boot. At each Continue they compare
what the page said it would do with what ran, seen by hooks on v86's loop and
the stepper. They check that a Restore brings the count box and stepping time
back and that no key has two stops. Half the seeds start in a browser that
has seen the untouched run; every 25th has no debugger. The test keeps its
own record of which boot and initrd each machine, snapshot, bookmark and run
file is of. `--fuzz-from` and
`--fuzz-seeds` run other seeds, `MKB_RND_OPS` other steps. Which snapshot a
bookmark may be tied to comes from the test's own digest of both machines, and
a machine that moved from a pause must have run at the clock picked
(rndtie.py, A3za; a snapshot saved while the machine ran gets its digest at
its first Restore onto a paused machine, A3zc). On real time there
is no untouched run, so only the texts are checked.

Suite `bmrnd` (plan A3s) runs seeded random sequences of what a person does
with kernels and bookmarks: Kernel menu picks, RAM, initrds and bzImages from
disk, a rebuild (where the site has its build kits), the speed, clock and
count controls, bookmarks with and without a snapshot, Restore, Replay,
Switch, a row's advice followed, a link and an Export opened in a fresh
browser, a link opened in the same tab (only its `#bm=` new), a reload and a
step back. After a same-tab link that booted nothing, the next step that
moves the machine (a link, Go, Restore, Switch, Replay or Boot) must take the
link's status line away. After each step it checks, from page state
(the bytes running hashed in the page, RAM, initrd, command line), that every
reason a row or a button gives is true of the machine it names and that a
Restore reason names all that differs; that what a button or an advice says
works when done; that a reload gives the same machine and a Kernel menu pick
boots that kernel with its own settings; that the Kernel menu shows the kernel
that runs; and that each status line is in view at the seed's size (390x844,
844x390 or 1280x900). CI runs a few seeds (`SEEDS`, among them found ones that
only their own random draws repeat) and the fixed cases of what it found
(`FIXED`); run about a hundred with `--fuzz-from N --fuzz-seeds 100` before a
push. `MKB_BMRND_OPS="SEED:op op ..."` runs one seed with those steps.

Two static checks run before the browser tests. `check-urlparams.mjs` (job
`lint`) fails when a page script reads or writes the page's URL query anywhere
but `urlparams.js`, whose table gives each parameter one scope (the machine
that runs, every boot of the tab, the page load, a bookmark jump) and the
modules that may write it. It reads each script's syntax tree (espree, with
eslint-scope for which names are the browser's globals). Its scope (plan A3y)
is what a syntax tree decides soundly: direct reads and writes of `location`,
`history`, `document.URL`, `documentURI` and `baseURI`; the same reached
through `window`, `document`, `globalThis`, `self`, `top`, `parent`, `frames`,
`opener`, `defaultView`, `ownerDocument`, `contentWindow`, `view` (its
`.location` only) and their aliases, destructurings and computed keys; and
page URLs built as strings (`'index.html' + q`, `'?...' + q`) only where they
are passed to those. Out of scope, because the browser tests cover them and a
lint cannot decide them without flagging ordinary code: URLs the DOM resolves
(`a.href = u`, JSX `href={u}`, `a.search` after a relative `href`,
`form.action`, `img.src`, a meta refresh), network URLs, strings run as code,
and nodes that are a window only at run time (`el.parentNode`, `ev.target`, a
`.document` member of a plain object). The header of both scripts lists each
form, and the self-test runs every in-scope plant of the verifiers (A3u to
A3y), the ordinary code they gave (`window.top !== window.self`,
`ed.view.history.undo()`, a `'?mips=10'` help text) and prints the
out-of-scope plants with their reason. `check-kernels.py` (job `site`) lists the entries
of `kernels.json` that share a bzImage, an initrd or a command line, and fails
on two entries that are the same machine and on a shared bzImage or initrd
without its browser test cases named in `SHARED`.

Beside the Source panel the Quests tab has one column up to 1835 px, and the
About tab's legend follows its own width. The Machine tab's lines keep the
menu toggle's column free at every width. Suites `ways` and `ways_debian`
drive a table of speed, clock, count, Step, Step back, Run to, Save, Restore
and reload through the page's own controls, and compare each end (count, EIP,
RAM, registers, clock, IRQ0) and what the page says with the untouched run
of the same boot. Suite `oldway` (job `kit`) does it with records that 658155e08,
8be32daf3 (the last page before A3j) and 6276ca3ff made with their own buttons. Suite
`narrow` checks every tab at three sizes, with and without the panel, and
`pickway` compares Debian+initrd's two ways.

Tests: `test_hotpatch.mjs` (job `kernels`, Node and clang.wasm): hello's
`put_line` and `hello_main` (a new string, the call to the kernel's
`put_line`), the minified Linux's `console_on_rootfs` (a `kernel_write`
of a new line; with LTO refused), and refusals (a variable added, a
signature changed, a comment only, no room), and the copies' line rows;
on d-claude also Debian (`fs/proc/version.c`
patched; `run_init_process` refused for its `pr_debug` static keys).
Suite `hotpatch` (job `kit`): the cases in the comment of
`tests/browser/hotpatch.py`, with the edit-to-effect times.

### Places across builds (buildmap.js, plan E8)

A rebuild moves code and lines: an edit adds lines, the functions after
it get other addresses. What the user marked keeps its meaning by what
stays across builds, with the edit's line shifts:

- Builds. Each Rebuild and boot of a kernel is a numbered build of it
  (`image.build`: its number, time, and a hash of the text of each edited
  file and of the kit's own text of the same files). Its label ("build 2
  of hello (made here at 14:05:09 from your boot/hello.c)") is what the
  bookmarks, snapshots and runs made on it say they belong to. The
  shipped kernel and every build of it are one family (`image.from`).
- Lines. A line counted on one text of a file moves to another through
  the diff of the two texts (`lineMap`, edpatch.js's Myers diff): above
  the edit it keeps its number, below it moves by what the edit added or
  removed, a line the edit changed or removed says so. The page keeps the
  texts it saw in this session by hash; without the old text (a bookmark
  from before a reload whose build is gone) the line's own text is looked
  for near its old number.
- Bookmarks keep, with the address, the function and the offset into it,
  the C line with the hash of its file's text and the line's text.
  Another build's bookmarks are listed under "Other builds of hello" and
  placed in this one: a function by its name, an instruction at the same
  offset in its function when the function kept its size, else at the
  first breakpoint address of its moved C line inside it, a line through
  the diff; the ★ marks, going there and a link from another build use
  that place, and the row says how it was placed or why it is not in this
  build.
- The Debugger's Run to target (its breakpoint): a `file:line` of an
  edited file moves with the edit when the build boots, an address moves
  with its function; the status under Rebuild and boot says so.
- Coverage. Before a build boots (and before "Back to the shipped
  kernel") the page keeps what ran in the kernel shown (`covKeep`), from
  the line tables it has read (the coverage tree reads those of the code
  that ran; fetching them at the switch would hold it and redraw a big
  tree once per table, so a record says how many it lacks). The Source
  tab's coverage tree has "compare with" to pick one of those earlier
  builds: every file and function shows the lines that ran there and +
  (only here) and − (only there), the old lines moved to this text; the
  Source panel marks ◌ a line that ran there and not here.
- Snapshots and runs record their build. A snapshot of another build of
  the kernel shown says which one and offers no Restore (the bytes
  differ); rebuilding with the same edits gives the same bzImage, and then
  it restores. A replay of another build's run is refused with the same
  reason.
- After a hot patch the Source panel shows the text the machine runs: the
  last patch's text of that file (`srctext.js` `SRC_OVER`, with a note
  naming the patch and its functions), and the kernel's own line rows of
  that file are moved to it (`dbginfo.js` `DBG.remap`: each line table
  copied with those lines moved; lines the patch replaced get none), as
  are the rows of earlier patches of the file. Frames, the panel, the
  coverage, Run to `file:line` (which now includes the copies' code) and
  the line bookmarks all count lines of the one text shown.

Suite `rebuildmap` (job `kit`): the cases in the comment of
`tests/browser/rebuildmap.py`.

## AI chat

The button above the menu toggle (bottom right, a speech bubble and
"chat") opens a chat with a language model the user picks, through any
OpenAI-compatible API, called by the browser itself: the page has no
server of its own between the user and the service.

- Settings: the service (presets OpenRouter, Refuseless, OpenAI,
  Anthropic, Gemini through its OpenAI-compatible address, Groq, Mistral,
  DeepSeek, xAI, Together, or Custom URL for any other address, a local
  server included), the API key and the model. The Model field is a
  list (`chatmodels.js`): a click on it or its arrow shows every model
  of the service's `/models` (asked for on that click when not loaded
  yet; Load models / Reload asks again), typing filters it, Down, Up and
  Enter pick, Esc closes the list only, and an id that is not listed is
  used as typed. Settings opens with what is kept (service, model, "API
  key saved" but never the key, tools on or off) and says that the
  conversation waits behind it; Back at its top, Done at its end and Esc
  return to the conversation.
  Each service keeps its own key, model and (Custom URL) address in
  localStorage (`mkb-chat`); a key is sent only to the address of the
  service it was typed for (`chatpresets.js` keeps a preset's address in
  code, never in storage). Forget key removes it from the field and from
  storage. Settings opens by itself when something is missing and says
  what (only then: a failed request never switches to it).
- The conversation: Enter sends (Shift+Enter: a new line), the answer
  streams in (server-sent events; a service that answers with one JSON
  body works too); Stop, beside Send, ends it. A message sent while the
  model works (Send says Queue then) is listed as queued and goes to
  the model with its next request: after the results of the tool round
  that runs, without stopping it; several go in their order; when the
  answer comes first, the queued messages start the next question. A
  queued message can be taken back (into the box); Stop puts queued
  messages back into the box. Answers are
  rendered as Markdown by `chatmd.js` (paragraphs, headings, code blocks,
  lists, quotes, tables, links that open in a new tab; only http, https
  and mailto links): the answer's text only ever becomes text nodes, so a
  model cannot put markup or script into the page. Each question goes
  with a system message saying what the page is and the last 40 messages.
  Clear empties the conversation; Esc or the button closes the panel.
- Errors say what to try (`chatapi.js`, `chatnet.js`): no answer the
  page can read (below), 401 (the key), 403 (the key's access, or the
  service blocks this network or web pages; Refuseless answered 403 from
  data-center addresses), 404, 429, a service or model that takes no
  tools (below) and the service's own words for the rest. What is
  known about the services from a browser: OpenRouter, Gemini, xAI,
  DeepSeek and Anthropic (with its `anthropic-dangerous-direct-browser-access`
  header, which the preset sends) answer web pages; OpenAI does not let a
  page read its error bodies. None of this was tried with a real key here.
- The page's tools (C2): with "Let the model use this page" on in
  Settings (the default; kept in `mkb-chat`), each request offers the
  model OpenAI-style tools (`chattools.js`, `chatpage.js`): `read_page`
  (the text, HTML or an outline with selectors of what a CSS selector
  matches; the chat's own panel left out), `click` (pointer and mouse
  events, then a click), `type_text` (into an input, textarea or
  contenteditable, through the prototype's value setter so React sees
  it, then input and change events; Enter if asked), `select` (an option,
  a checkbox or radio button, or text as the user's selection), `run_js`
  (the body of an async function; its value, its console output or what
  it threw comes back; `window.MKB` has the page's modules), `highlight`
  (a frame around elements and a note beside the first one), `present`
  (a Markdown block, or HTML in a frame with `sandbox="allow-scripts"`:
  its scripts run without access to the page), `machine_state` (kernel,
  run state, instructions, registers, the function and C line at EIP, the
  screen's text), `find_symbol`, `read_source`, `open_tab` and
  `open_source`. The machine tools read the page's own store and API,
  which `app.js` hands to the chat. Every call is a line of the
  conversation with its arguments and its result; the result goes back
  to the model, which may call more, up to 64 rounds per question (Settings:
  16, 32, 128, or no limit: until the model answers without calling tools;
  at the limit a note names the calls not run); Stop stops waiting for the
  call that runs and runs no more. A result goes to the model cut at 8,000
  characters, with a note of its full length. A question that only says
  to go on ("go on", "continue", "dalej") is sent with the question it
  continues when the history (the last 40 messages) has left that out.
- The API keys and the page's code: what run_js runs sees as
  `localStorage` and `sessionStorage` the page's storage without the
  chat's `mkb-chat` entry, and every tool result has each kept key
  (as text, JSON, URI, base64 or reversed) replaced by "[an API key,
  hidden from the model]" before the model or the conversation gets it.
  This keeps the key out of what the model reads. Code the model runs is
  still the page's own JavaScript, so it could send the key elsewhere
  itself, or return it in a form the guard does not know. The parameter
  schemas use only `type`, `description`, `properties`, `required`,
  `enum` and `items`, each object with a property (what Gemini's
  OpenAI-compatible API takes); an answer's text with no calls is sent
  back without a `content` field (Anthropic refuses an empty text block)
  and a result is never empty. Calls are put together from the stream
  as OpenAI sends them (by index, the arguments in pieces), as Gemini does
  (each call whole, without an index, `finish_reason` "stop"), with every
  call numbered 0, or in one JSON answer. A service or model without tool
  calling usually refuses the tools (Ollama: 400 "does not support
  tools", OpenRouter: 404 "No endpoints found that support tool use"):
  the chat then says the model cannot use the page and that turning the
  tools off in Settings gives a chat without them. With them off, requests
  carry no tools and no earlier calls.
- The page API (`pageapi.js`, loaded with the chat): one description
  (`API`: each entry's kind, typed arguments, what it does, an example;
  `api.help()` as text, `api.describe()` as data) and its implementation
  over the page's own functions, which `app.js` hands over: queries
  `state`, `screen`, `kernels`, `symbols`, `readSource` (a file's lines, or
  the file list filtered by path), `grepSource` (the files' contents,
  matching lines with numbers, C, headers, assembly and nasm alike, with
  your edits), `edits`, `buildStatus`; actions `selectKernel` (the Kernel
  menu's `chooseKernel`), `boot` (Boot), `step`, `pause`, `resume` (the
  debugger's), `edit` and `revertEdit` (the editor's overlay,
  `srcOverlay.edit`: the open editor, the Source tab's list and the
  rebuild see the change), `rebuild` (Rebuild and boot, `rbRun`),
  `waitFor`, `openTab`, `openSource`. Actions that start something wait
  for its end by default (a new boot, then optionally a text on the
  screen; a build done or failed, with the messages of every object that
  did not compile, and the headers missing from the build kit) and stop at a
  timeout or at the chat's Stop. Errors name what was wrong and the
  closest names (a kernel, a tab, a file, a symbol, the lines nearest a
  text to replace). The chat's tools are made from it (`chatpage.js`: the
  entries with a tool name, same arguments); run_js gets it as its `api`
  argument. C2b added, in its parts: `pageapidbg.js`: `runTo` and
  `backTo` (the Debugger's Run to and Back to, `runto.js runToGo` and
  `reverse.js revBackTo`: the same refusals and status line; they wait for
  the stop and say where it is and whether the target was reached),
  `breakpoints` (targets for `runTo` without one), `boot({ pause_at })`
  (paused at the reset vector, then Run to), `resume({ speed })`,
  `hotPatch`, `snapshots` (list, save, restore), `readMemory`,
  `memoryMap`, `buildLog`; `pageapicalls.js`: `callers` and `callees`
  (static call sites from `disasm.json` through `jumps.js jumpsFor`, with
  C file:line, and the counts recorded in this run), `calls` (the
  recorded call tree, the stacks that led to a function, the calls just
  before one), `callPath` (the way from A to B: a function, file:line, an
  address or a text on the screen; the recorded path through returns,
  task switches and system calls from user mode, and the shortest static
  path over direct calls), `selectCall` (the Calls tab at that call);
  `pageapishow.js`: `narrate` (a box over every tab), `presentPath` and
  `walkthrough` (the path as a list over the page: each hop opens its line
  in the Source panel, Run to or Back to takes the debugger there;
  `pageapi.css`, loaded with the first one). `pageapimap.js` is the page's
  map in the chat's system message; suite chatdebug checks that every id it
  names is on the page. `selectKernel` and `boot` wait until v86 is set up
  and the boot's fast-forward is over, `state` always says `running`,
  `readSource` with a path and `find` shows the lines around the text (a
  miss names the closest lines), `grepSource` says it is case-insensitive
  and when a plain text looks like a regular expression, `revertEdit`
  says which lines came back, `openTab` checks that the panel shows.
  C2d (from the operator's chat dumps of 2026-12-28): `pageapirun.js`:
  `until` of `selectKernel` and `boot` takes the boot's milestones
  (`decompressor`, `start_kernel`, `init`: kernel_execve ran, `user`: a
  system call from user mode, `hello`, `idle`: the run ended or the CPU
  waits in hlt after init), a function name or an Until table line; any
  other text is refused before anything boots, with the list. A milestone
  the JIT passed (which records nothing) counts as reached when a later one
  is. A run that ends or pauses first says so at once with its end, never
  after the timeout; `boot` takes `pause_at` or `until`, not both, and a
  function stopped at by `pause_at` counts as reached. `state` gives
  `phase` (bios, decompressor, kernel,
  user, idle, ended), `milestones` and `end` (kind, the end banner's text,
  the exit code, whether it is the normal end: minified's /init exits
  with code 0, so the kernel panics); `step`, `resume` and `runTo` on an
  ended machine are refused with what to do. `readMemory` takes virtual
  addresses (the page tables now, else the kernel's map) and names RAM's
  physical range when it cannot. `calls` and `selectCall` say when a
  function exists but was not recorded (the recorded window, how to
  record it), and `near` never suggests the name asked for. A read of a
  file you edited (`readSource`, `openSource`, `grepSource`) says whether
  the running kernel was built from the edit (`readSource({ built: true })`
  gives the running text); the Source panel's title marks it ("edited,
  not built"). `pageapiview.js`: `layout` (the chat's `page_map`: every
  tab's regions from `pageapimap.js` LAYOUT, what they hold, the show verb
  for their items, whether each is visible now, and what lies over every
  tab), and the show verbs `showSource`, `showMemory` (the Page tab's
  lines, or the page's square in the Memory tab), `showCall` (a box over
  the call in the timeline, or the call tree's rows), `showRegister`,
  `showRow` (the Until table, snapshots, edits) and `showEvent`: each
  switches the tab, scrolls the item into view, then into the stretch of
  the window that the chat panel, the narration, the walkthrough and the
  Source panel leave free, marks only it with a label (`.mkbmark`,
  `.mkbmarklabel`, `.mkbbox` in `pageapi.css`; the last marks go unless
  `keep`; marks come back when the panel is drawn again), and says what
  the user sees: the tab, the item's box, whether it is fully in view,
  what covers it, its text. Suites chatshow (hello: every verb, the
  marks read from the DOM, 1280 light and 390 dark) and chatend
  (minified-linux: the dump replayed).
- The page API for page scripts: `await MKB.pageApi()` (`pagehost.js`,
  in the bundle) loads `pageapi.js` and gives the same API object the chat
  and run_js use (one per page: the same breakpoints, narration and
  walkthrough). `MKB.api` is a different object: the modules' own registry
  (`page.js`).
- No answer the page can read (`chatnet.js`): the browser only says the
  request failed, so the chat asks the address again with a `no-cors` GET
  of `/models` (no key, nothing read). Answered: the server is up but
  sends no CORS headers for this page (for a server on this computer or
  network: Ollama with `OLLAMA_ORIGINS=<the page's origin>`, LM Studio
  with CORS on). Not answered: for a server on the internet, the address
  is wrong or the service is down; for one on this computer or the local
  network called from this page on the internet, Chromium's Local Network
  Access may have kept the request from leaving (Chrome and Edge ask the
  user before a public page reaches `localhost`, `127.0.0.1` or a private
  address; without a yes the request fails as if nothing listened), and
  the browser's `local-network-access` permission says which: granted
  (nothing listens), denied (allow "Local network access" in the site's
  settings) or not decided (either). An https page may also not call an
  `http://` address of another machine (mixed content); `http://localhost`
  is allowed.
- While the chat works (the panel open or closed) its button shows a
  turning ring (still with reduced motion), `aria-busy` and the label
  "AI chat (working on an answer)". The status line under the
  conversation says what it waits for ("Waiting for the answer",
  "Writing the answer", "Running run_js", "Trying again"), the time
  since the question, the round and tool calls, and the tokens so far;
  a screen reader hears the phase only, not each second.
- Tokens: requests ask for the service's counts (`stream_options:
  {include_usage: true}`; a service that refuses the field with a 400 or
  422 naming it is asked again without it, and not asked with it again
  while the page is open). Each answer ends with the tokens of its
  question (every request of its tool rounds), the line under the
  conversation has the total. A service that sends no counts gets an
  estimate of 4 characters a token, marked "about" (`chatusage.js`).
- A request that fails in a way that may pass (no answer the page can
  read, a broken stream, 5xx, 408) is sent again once after 2 s when
  nothing of its answer came; failing again it leaves an error line with
  Retry, which sends the conversation as it is (in a tool loop: on from
  the last tool result, nothing run twice). When the same address
  answered earlier in the page, a failure is called a passing one (no
  hints about data-center addresses). A Settings button is added when the
  settings may be at fault (the key, access, a 404, no tools, or an
  address that never answered).
- Trace (`chattrace.js`): downloads the conversation as JSON
  (`chat-trace-YYYYMMDD-HHMMSS.json`): every message with its time and
  duration, tool calls with arguments, status and result, presented
  blocks, token counts per request and in total, the service's name,
  address and model and the chat's settings; no key (none is a field,
  and every kept key is replaced in the text as in tool results).
- Tool calls in the conversation (Settings, kept in `mkb-chat`): every
  call with its arguments and result (the default), one line per call
  (a click shows the rest), or hidden (the answer's line says how many).
- The panel is see-through: the page's background at 85% with a 6 px
  blur behind; every text of the conversation sits on a near-opaque
  surface (bubbles, notes, tool lines, the plan), so page text never
  mixes with the chat's, and the log fades at its edges; every text
  keeps 4.5:1 over black and over white behind it (suites chatux and
  chatkeep measure it). With a mouse, while the model's marks are on the
  page and the pointer is away from the panel, the panel is a tint (the
  page still blurred behind it). Peek folds the panel to its header bar
  and status line where it was (the page under it free to see and
  click); Peek again or Esc unfolds it at the same place in the
  conversation (a 0.15 s transition, none with reduced motion).
- Keeping the model on its task (C2d, `chatkeep.js`): every request
  carries, after the system prompt, the user's task (the question that
  started the work; "go on" stands for the one it continues), the
  messages the user added while the model worked, and the model's plan
  (the `plan` tool: steps and the step now, shown in the conversation
  as one block it updates). A call repeated with the same arguments
  after it failed gets a note that it failed before and with what; a
  third time it is not run. Tool results older than 8 rounds go to the
  model as their first line (the conversation and the trace keep them
  whole); the line under the conversation and the status line say the
  last request's input tokens.
- The system prompt is `chatprompt.js`, versioned (`PROMPT_VERSION`,
  saved with its text in the trace): the page tab by tab with the calls
  that drive each, the machine's facts (a minified boot ends with "Kernel
  panic (init exited with code 0)" and a halt, normally; JIT runs have no
  reverse history), recipes (the path from A to B, the last N functions
  before X, a tour: plan, then per stop narrate, move, show the line,
  explain), narration rules and honesty.
- Narration and the walkthrough (`overlays.js`): narrate's box stays at
  the top in the middle when that is clear of the chat's panel and the
  walkthrough, else it goes beside the panel (never over its header
  buttons); the walkthrough stays at the bottom left, narrower, above the
  panel or at the top of its column with the panel shorter under it, so
  on a wide screen the two never cover each other. Both move with the
  window, the panel and the Source panel. A narration keeps its reading
  time (about 180 words a minute plus 2 s, when seconds is left out) and
  the next one waits for it; a narration without a title keeps the shown
  one (a tour's header). `api.overlays()` says where both are and what
  they cover (the test hook; narrate's result says where it went).
- Local servers (Ollama, LM Studio, llama.cpp's server) from the live
  site: in Chrome or Edge allow the local network access prompt (or the
  site's "Local network access" setting), and let the
  server answer this origin: `OLLAMA_ORIGINS=https://d33.pl ollama serve`.
  A page served from this computer itself (`http://localhost`) needs no
  permission.
- MCP servers (C3, `chatmcp.js`): Settings has an "MCP servers" section
  to add [Model Context Protocol](https://modelcontextprotocol.io)
  servers (an address and, if the server needs one, an auth header such
  as `Authorization`). A connected server's tools join the model's tool
  list under the names `mcp_<server>_<tool>` (the server's own name
  sanitised, so a page tool and an MCP tool never clash), with their own
  JSON-Schema parameters cut to the subset the services take. A call to
  one runs `tools/call` over that server's connection; its result shows
  in the conversation like a page tool's, through the same guard (the
  auth header value, like an API key, is hidden from the model, and the
  text is cut at 8,000 characters). The auth header is sent only to its
  own server's address, and never to the model's service.
  The operator asked for no proxy, so the page talks to each server
  straight from the browser, with the official MCP TypeScript SDK client
  (`Client`, `StreamableHTTPClientTransport`, `SSEClientTransport`)
  bundled in `chatvendor/mcp.min.js` (`THIRD_PARTY.md`), loaded only when
  a server is set up, never at boot. The current Streamable HTTP
  transport is used; an address ending in `/sse` uses the older SSE
  transport, and a Streamable HTTP server that answers the first POST
  404 or 405 falls back to SSE. Only a server a web page can reach works:
  it must send CORS headers for this page's origin (`chatnet.js`'s words
  say so when it does not), and a stdio server (a command to run, not a
  URL) cannot be reached from a page at all; both are reported in the
  section as not supported, with no tools added. Which kinds work:
  - a Streamable HTTP or SSE server with CORS (`Access-Control-Allow-Origin`
    for the page's origin, and `Mcp-Session-Id` exposed) works, whether
    public or on this computer (with the Local Network Access allowance
    the chat describes for local model servers);
  - a server without CORS headers, or one reached only over stdio, does
    not; run such a server behind a Streamable HTTP endpoint with CORS,
    or start a local one in HTTP mode with the page's origin allowed.
- Harness (C3 experiment, Settings "Harness": built-in or ai-sdk, kept in
  `mkb-chat`, default built-in): the same OpenAI-compatible tool loop run
  two ways. "built-in" is `chat.js`'s own loop (`rounds()`). "ai-sdk" runs
  it with the [Vercel AI SDK](https://ai-sdk.dev) instead (`chataisdk.js`,
  `aiSdkTurn`): the SDK drives the request, the streaming and the tool
  loop, while the tools stay thin wrappers over the same `MKB.api` the
  built-in harness calls, so presets, settings, the error hints, Stop, MCP
  and the secret guard (keys hidden, results cut at 8,000 characters) are
  the same under both. The operator asked for no proxy, so the SDK runs
  entirely in the browser, bundled into `chatvendor/aisdk.min.js`
  (`THIRD_PARTY.md`), imported by `chataisdk.js` only on the first ai-sdk
  turn, never at boot. built-in stays the default: on the two operator
  scenarios (a rebuild and a five-tool narrated tour) both harnesses reach
  the same answer in the same tool-call count with no extra round, and the
  SDK is a lazy chunk about 121 KiB gzipped that the built-in loop does
  not need. The SDK wraps a 5xx after its own retries, so an ai-sdk 500
  reads as a generic stream error, not "500"; every other error reads the
  same under both.
- Loading: the page's bundle holds only `chatbutton.js`. The first click
  imports `chat.js` (and through it `chatview.js`, `chatsettings.js`,
  `chatmodels.js`, `chatusage.js`, `chattrace.js`, `chatapi.js`,
  `chatnet.js`, `chatpresets.js`, `chatmd.js`, `chattools.js`,
  `chatpage.js`, `chatmcp.js`, `chataisdk.js`, `pageapi.js`) and
  `chat.css`, unbundled, and hands them the bundle's React and `Store`:
  the boot fetches, parses and runs none of the chat. The MCP client
  (`chatvendor/mcp.min.js`) is imported by `chatmcp.js` only once an MCP
  server is configured; the AI SDK (`chatvendor/aisdk.min.js`) by
  `chataisdk.js` only on the first ai-sdk turn. If the files cannot be
  loaded, the button says so in its title and the next click tries again.
- Layout: on a desktop the panel opens left of the button column, above
  the bottom edge (left of the Source panel when that is open); on a
  phone (640 px or less) it takes the whole screen with its own close
  button. Colours are the page's, light and dark.

Tests: suites chat, chattools, chatux, chatkeep, chatmcp and chataisdk
(rows C1, C2, C2c, C2d and C3 in the table above), `test_chat.mjs`,
`test_chatux.mjs` and `test_chatkeep.mjs`.

## Testing

    site/fetch-v86.sh
    site/gen-v86.sh    # v86.wasm: Docker, about 5 minutes
    site/gen-clang-wasm.sh    # clang.wasm: Docker, about 2 hours
    site/gen-symbols.py minified/vmlinux site/kernels/minified-linux/symbols.json minified-linux
    site/gen-symbols.py hello/boot/high/kernel.elf site/kernels/hello/symbols.json hello
    (dwarf/ and src/: see the workflow's "Debug-info builds" step)
    site/gen-kernels.sh
    site/test_kernel_data.py
    python3 site/test_browser.py
    python3 site/test_browser.py --suites debian,dwarf,dwarf_import,types

`test_browser.py` holds the command line, the `SUITES` table and `main`;
each suite's code is in `tests/browser/NAME.py` (`suite_NAME` and what only
it uses; `tasks.py` has tasks and tasks_minified). A suite too long for one
file has its parts next to it (`misc_import.py`, `snapdiff_run.py`,
`dwarf_forms_ui.py`, ...), whose shared code is in its first part. Code two
suites share is in the module of the earlier one in `SUITES`; code three or
more use (or `main` and two) is in `tests/browser/common.py`. A new suite:
a new module with `suite_NAME(ctx)`, a row in `SUITES`, and its name in one
of the workflow's browser-test groups. `test_dwarf.py` is laid out the
same way: its `main` there, each option's check in `tests/dwarf/` (`types.py`
for --types, `cfi.py` for --cfi and --eh-frame, ...), the readers several
use in `tests/dwarf/common.py`. No file there is over 800 lines.

`test_kernel_data.py` (also in the workflow's site job) fails when a
kernel in kernels.json lacks a file one of the debug features fetches:
symbols, line and inline shards, C source, types, the coverage tree's
files.json, CFI and locals shards, and the task_struct layout (hello and
hello-os, which have no tasks, must have none). The hello suite checks the
hello kernels' features in the page. hello (-O0): Run to hello_main, then
one step at a time to its hlt; at each of the addresses no parameter or
local of any frame is optimized out, and at the statement boundaries row,
s and p are the guest's values (the BIOS cursor row, the addresses of the
two strings, the VGA cell) with the call stack put_line <- hello_main <-
startup_32. hello-os (-Os): the values from the DWARF location lists
(registers) and put_line's s shown as optimized out. Both: the Source tab's tree
and the honest "no variables" and "no current_task" lines.

### Coverage of the page's JavaScript (jscov)

With `MKB_JSCOV=DIR` set, test_browser.py and test_pwa_install.py collect
V8 precise coverage (`site/jscov.py`): their Chromium also opens a
DevTools port, and a second CDP connection attaches to every page, popup,
Worker and the service worker before it runs, starts block coverage and
takes it every 30 s, before Playwright closes or navigates a page, when
the page navigates by itself (location.reload(), location.href: its
beforeunload pauses in the debugger while the collector takes; the new
document can be in another renderer process, without the old one's
coverage: in CI run 43438427659 pwaReload showed as never run although the
pwa suite clicks Reload), and before the
page terminates a Worker. Only the site's top-level scripts are
kept (not v86/, iced/, lz4/, nor the node tools gen-dwarf.js and
gen-src.js). The page runs `app.bundle.js` (build.mjs): the report maps
its ranges back through `app.bundle.js.map` to the modules and components
it holds (React's own files are left out), and merges them with the same
files run unbundled in the Workers; so every line, file and row of the
list below is a line of `app.js`, `tabs.jsx`, ..., never of the bundle.
The report needs the bundle and its map as the tests ran them: built
(`node site/build.mjs`, the same bytes as the deployed one) and stamped.
`site/jscov/report.js` (monocart-coverage-reports, pinned with
its SHA-512 integrity hashes in `site/jscov/package-lock.json`) merges the
raw files of every job into an HTML report and `summary.json` (lines,
functions, branches per file, every function that never ran and the
uncovered line ranges, `uncoveredLines`):

    MKB_JSCOV=/tmp/jscov python3 site/test_browser.py --suites hello
    npm ci --prefix site/jscov --ignore-scripts
    node site/jscov/report.js --src site --out /tmp/jscov-report /tmp/jscov
    python3 site/test_jscov.py   # self-test on a fixture page

The browser-test matrix runs each group twice, plain and with coverage. The
coverage run makes JavaScript up to ~3x slower, so timing-bound assertions can
fail there without the code being wrong; its step is `continue-on-error` and it
exists only to feed jscov. So the **plain** job is the only pass/fail gate, and
a coverage job can end green with failing cases in its log: "plain red, coverage
green" is never a flake to wave away -- a red plain job is a real failure, open
its log. `test_jscov.py`'s `exit_code_guard` runs `test_browser.py
--self-check-exit` with and without `MKB_JSCOV` and asserts the runner exits
non-zero on a failing suite both ways, so the plain gate can never silently stop
reflecting failures.

Which lines ran is decided from the raw ranges themselves
(`site/jscov/lines.js`): a line ran when a word of code on it (not a
comment, not punctuation) has a count above 0 under V8's rule (the
innermost range holding it gives its count); in the bundle a word counts
for the source line of the map segment that starts at it. A line with no
such word in any copy (a lone `}`) keeps MCR's verdict. MCR alone called a
line "partly run" whenever no single unrun range covered all of it, also
when nothing on it ran (`case 0x12: st.push(x); break; // dup`: the
comment is outside the range; `case 1: case 2: return 3;`: one range per
label), and merging a file's mapped copy (the bundle) with a plain copy (a
Worker's) it lost the lines the Worker ran in a function the page never
called. Both showed with the bundle (R3: 12 rows made "sometimes:", run in
no CI run before or after, and unwind.js lines that ran only in the dwarf
Worker); a Worker's copy of a file the bundle holds now goes in through a
source map onto itself, and `site/jscov/test_lines.js` (in the jscov job)
checks both with V8 coverage of a real esbuild bundle.

A function V8 reports without its blocks (it ran, but which branches is
not known) counts as run and its lines do not. The collector's close line
counts those per target type, and `raw-*.trace.txt` beside each raw file
lists attaches, detaches, pauses, takes and answers in order. Functions
V8 did not compile itself while block coverage was on report no blocks
(Chromium 158), so Chromium runs with `--v8-cache-options=none` (the
site's service worker caches its scripts at install and Chromium loads
those with a code cache: in CI run 43509415990 every function of a page
reloaded under it came without blocks) and
`--js-flags=--no-compilation-cache` (a document loaded again in the same
renderer reuses the functions compiled for the one before, seen with the
Debugger domain off). The self-test's reload, of a script its service
worker serves from its cache, fails without the first.

The service worker runs when Playwright's own session runs it (the
collector's Runtime.runIfWaitingForDebugger does not start it), and
Playwright runs it at once. When that came before the collector's
coverage start, Chromium had compiled all of sw.js (it compiles a service
worker eagerly) without block counters, and every function of that
worker reported no blocks: 13 of 13 in most coverage jobs of run
43528247799, different jobs in different runs, so sw.js measured 72% in
one run and 92% in another. With MKB_JSCOV set, `install()` loads
`jscov.HOLD_SW_JS` into Playwright's driver (`NODE_OPTIONS=--require`):
Playwright's run of a new service worker waits until the browser has the
collector's coverage start (a file per target in a temporary directory),
at most 20 s; the driver prints `JSCOV_HOOK_OK` when the patch is in. The
self-test handles the service worker's attach a second late and fails
without it (sw.js without block detail: the untaken return covered, the
never-called function not listed). A worker Chromium stops and starts
again loads its V8 code cache from the install and still reports no
blocks; that happens only where a test stops it or restarts the browser
(pwa-install), the same in every run.

Block coverage slows the page's own JavaScript: stepping a Debian boot
again for a Step back took 679 ms instead of 199 ms (3.4x; binary block
coverage, callCount off, 719 ms), so the wall-clock bounds of reverse,
snapdiff, exactstop and tasks fail under it. A whole counted Debian run
is about 20 times slower (d-claude, plan E6: 35-50 thousand instructions
stepped per second against 0.5-1 million; the same with callCount off;
without the Debugger domain it still had no end in 900 s), so the tasks
case on Debian never reached its end in the coverage job (900 or 1,800 s)
and vartasks.js's per-file floor held only when another job happened to
run its Debian code. Under coverage the case now opens that page under
`jscov.hold()`, on the Machine tab, and calls `jscov.release()` at the end
of the run, then opens the Calls tab: the page and its Workers run
without coverage until then, and the checks after it (the call tree, the
task names from task_struct) are measured with blocks; what was compiled
before has no block counters and is left out (it would count every line
of a function as run). On d-claude the case then took 105 s and its
coverage alone gives vartasks.js 107 of 115 lines (93%). The self-test
opens a page the same way. CI therefore runs every
browser-test group twice: plain, with every assertion, and with coverage,
where a failing test step does not fail the job. The coverage jobs and
pwa-install upload their raw coverage;
the jscov job runs the self-test (a never-called function, one nested in
it, a Worker's and the service worker's functions and an untaken else must
show as uncovered, the called ones as covered, also one a page runs just
before it leaves for another site by itself, and the untaken return of a
function that runs only after a reload), merges, writes the table
into the job summary, uploads the report (artifact `jscov-report`) and
fails when a total is below `site/jscov-baseline.json` or a file's lines
are below its `fileLines` (80).

### The list of lines the tests do not run

`site/jscov-uncovered.tsv` says, per block, why each line that never runs
in the tests does not. It must be true at every commit: the jscov job
(`report.js --uncovered site/jscov-uncovered.tsv --require-listed`) fails
on an uncovered line the list does not name, on a listed line that ran,
on a row whose code moved or changed, and on a row whose reason is still
`TODO`. The job output and the job summary name each such line as
`file:lines` and say how to fix it. A row is

    file<TAB>line ranges<TAB>code<TAB>reason

where `code` is the first 8 hex digits of the SHA-256 of the line before
the block and the block's lines, each trimmed (`site/jscov/listed.js`).
With it a row knows its code without a coverage run:
`node site/jscov/relist.js` renumbers the rows after lines were added or
removed above them, and `relist.js --check` (the site job runs it) fails
when a row moved, when its code changed or is gone, or when it says TODO.

How to keep it green when you change a site script (every track):

- Before each commit that changes a `site/*.js` file, run
  `node site/jscov/relist.js` and commit the list with the code. That is
  all when the change only moved listed blocks.
- New code: give it a test that runs it (the e2e suites, with a real
  assertion of its effect). Code that the tests cannot run needs a row
  with the reason, written by hand.
- After the push, if the jscov job fails: `gh run download RUN -n
  jscov-report`. Its `uncovered-candidates.tsv` is the list made true
  for that run: moved rows renumbered, lines that ran taken out of their
  rows (rows whose lines all ran dropped), and one `TODO` row per new
  uncovered block. Add tests for the TODO blocks where you can (then
  drop the row), write the reason for the others, look at rows the job
  called changed (`relist.js --rehash FILE:LINES` prints a row's lines and
  code), copy the file over `site/jscov-uncovered.tsv` and push.
- A line that runs in some runs and not in others (timing, a race the
  test does not pin) gets a reason that starts with `sometimes:` and
  names the test; it is not reported when it runs. Prefer a test that
  runs it every time.
- Locally, without CI: the coverage suites as above
  (`MKB_JSCOV=/tmp/jscov python3 site/test_browser.py --suites NAME`),
  then `node site/jscov/report.js --src site --out /tmp/jscov-report
  --uncovered site/jscov-uncovered.tsv /tmp/jscov`; only the files that
  suite runs are meaningful in that report.

The suites (`SUITES` in test_browser.py) run in four parallel CI jobs
(the workflow's browser-test matrix), grouped by their measured times;
each prints `suite NAME: N s`.

The tab bar wraps on narrow screens (every tab a 32 px target; at 400 px
and less compact tabs keep it to one row); the touch
case checks every tab is inside a 390 px viewport, the last one opens,
and a touch swipe outside the graph scrolls the page. A determinism case
boots hello at 1k/s and at full speed and Linux at full speed twice and
at 1M/s, and checks the counts are identical.
A coverage case opens start_kernel's page paused at the reset vector
(nothing tinted, the key says nothing was stepped), then after a counted
boot (`?speed=full`) in both colour schemes at 1280 and 390 px: the first
instruction of start_kernel is not tinted, die() is, no hex row is, and
the page has no horizontal scroll.

Cases: hello and hello-os at 2 MB with the default boot (the entry marker,
the switch to 1k/s, 234 (-O0) and 86 (-Os) instructions from the entry to
"Hello, World!", the "Halted" banner), Linux at 2 MB, 18 MB and 2180 KiB with `?speed=full`
(the panic banner with "init exited with code 0"), and Linux with the default
boot for a few seconds (entry marker, 1k/s, the counter grows by about
3,000 in 3 s, ETA and current symbol in the Machine tab, the speed choice
remembered across a reload). For every kernel case it checks the gate lines on the screen, the boot counters (both lines
counted, Linux from 1 MiB larger than hello), the page scan, the Page tab
(opened from the grid, in the URL hash, kept on reload; instruction lines
in the 1 MiB page; instruction lines and hex rows in the page where .text
ends; one symbol index and `name:` headers, no second symbol table;
instructions still there after scans and auto-scan; an all-zero page
collapsed to `*`), no horizontal scroll on any tab at 390, 800, 1000 and
1280 px, and a snapshot round trip (save, gzip smaller, blank the screen,
restore, both lines back). For Linux it runs to `start_kernel`, steps
50 at a time and checks the code window's boxed line is EIP, the current
symbol contains EIP and a previous symbol differs from it. For each
kernel it then starts paused
(`?paused=1`): Step 10 changes EIP and marks changed registers and counts
exactly 10, Run to 0x100000 stops there, and 1k/s slow motion advances
the counter over 2 s and flashes at least one written page in the grid.
The runto suite's case also checks Enter in the Step N field and each
reason a Run to is refused (a misspelt name with the similar ones, a
data symbol, a data address typed as a word, free text, an address past
4 GiB), with the machine left where it was.
The import case boots the minified Linux with its own System.map
(`llvm-nm -n`) and with the vmlinux ELF instead of symbols.json: Run to
start_kernel names start_kernel in the Debugger as with symbols.json, a
counted boot has a start_kernel frame holding most of the run and detects
the panic, the listing is decoded live, a malformed file gives an error and
keeps the symbols, nothing scrolls sideways at 390 px. The import-edges
case gives the page symbol files built in the test that it must refuse,
each with its reason (an x86-64 ELF, an ELF cut after 20 bytes, one
without section headers, a stripped one, one whose only symbols are in a
section that is not loaded or in no PT_LOAD, a one-line System.map, an
offset that is not hex), System.maps without section markers placed by
each automatic rule and by hand (every symbol's physical address and
size, a weak one too, and the sections from the symbols' extent), an ELF
with an offset by hand, and a bzImage dropped together with its
System.map, then Forget (with neither symbols nor DWARF the Debugger
names no memory operands). The initrd case loads a 512-byte newc cpio built in the test with the
minified Linux and checks RAM was raised, its bytes are at 64 MiB in
guest RAM, the note about our kernels, the initrd region in the map and
grid, the RAM error at 32 MB and "no initrd". The header-check case
loads bzImages built from hello's with a broken header (not a bzImage,
protocol 2.01 with LOADED_HIGH clear, a 32-bit part larger than 2 MB of
RAM, an init_size past the RAM, an initrd_addr_max below the initrd, an
init_size no listed RAM holds) and checks each line of the header check
against the numbers in the file, the RAM picked for it, and that Boot
starts nothing when the kernel or the initrd does not fit in RAM (v86
threw "offset is out of bounds" there before). With a v86.wasm the page
cannot patch (no debugger) the Debugger shows no machine state, and with
the debugger back the state is this machine's. For a bzImage without a
kernel_version the initrd note says what a zstd initrd and one with a
broken gzip stream are for (from their file names), a cpio cut inside its
first header and one without its trailer (its lib/modules release). The
fetch-failure case
also checks a kernel picked in the Machine tab that answers 404,
kernels.json missing or empty (Boot then does nothing), hello without
symbols.json or disasm.json (missing, not JSON, not listed): it still
runs and Run to says it has no symbols, version.json unreachable ("local
build"), an uncaught exception in the status line, and an entry's own
initrd dropped when another kernel is picked. The panic-text case writes the panic line through the VGA MMIO handlers
of a running page and checks the machine pauses with the banner, and on
the real-time clock at full speed (v86's own loop; the machine spinning
at start_kernel, the clock switched from virtual to real time while the
page's JIT runs) the "(initramfs) " prompt pauses it once and the panic
line stops it, neither exact. A panic line without its end line under
the page's JIT: the stepper takes over to the kernel's own panic, or on
a spin stops after the panic budget (`?panicbudget=`) and says so; Step
10^15 on the spin stops after 5 s; counting gives up past its time
limit, or stops when count is switched off, and the JIT runs the boot to
its end; a v86.wasm the page cannot patch boots without the debugger,
which says why; with
`MKB_DISTRO_CACHE` (the cache of `test_distro_symbols.py`) the Debian
kernel is booted without an initrd and must stop itself. When a `debian*` kernel is in kernels.json (CI, or locally after
copying it there) the Debian case checks its defaults, waits for the
end-of-panic stop with "end Kernel panic" on the screen, and, on a fresh
paused boot, runs to start_kernel (about 3.5 minutes of stepping) and
checks the Debugger names it, then steps 11 times and checks the
source rows against llvm-symbolizer on the -dbg vmlinux and that the
start_kernel listing has init/main.c lines with their text; tapping one
opens start_kernel in the source panel with some but not all lines
executed, and at most 100 of its 3,183 source files were fetched. With the C source
(every kernel built here, and Debian) the DWARF cases also check the
text: the line at the entry of start_kernel / hello_main names it, and
at least half the call lines of inlined code name the inlined function. The DWARF case (minified
Linux, hello) runs to start_kernel / hello_main, steps to 12 (5) EIPs and
compares the Debugger's source rows with `llvm-symbolizer --inlines` on
the -g ELF (`$MKB_DEBUG_ELF_DIR/<kernel>.elf`, required in CI), needs at
least one EIP in inlined code, call stack and timeline frame titles with
file:line, C lines in the listing, and takes screenshots light and dark
at 1280 and 390 px; then, light and dark, in every view with C lines the
computed colours of `.srcloc` and `.srctext` differ, are the same in all
views, change with the theme and are at least 4.5:1 against the
background behind them. The DWARF import case imports the minified Linux's -g
vmlinux, compares at 6 EIPs, reloads and gets the same answers from
IndexedDB, checks a vmlinux without DWARF says so, shows file:line only
and the C source picker until a source is picked, refuses a .tar.gz with
the reason and gets the lines' text (equal to the files') from a pax
.tar, a GNU .tar and a folder that hold the tree one level down, and imports Debian's
300 MB -dbg vmlinux and compares 40 random addresses. The types case
(minified Linux, Debian) runs to start_kernel and checks the Variables
section: watches of init_task.comm, jiffies_64 and others equal gdb's
print of the ELF's own data, init_task opens with `.comm = "swapper"`, a
pointer member opens the Page tab at its target; in the Page listing
init_task's label line says `struct task_struct` and 25 bytes near it,
pointed at with the mouse, name a variable path that gdb evaluates to an
lvalue holding the byte; a tap offers a working watch; screenshots light
and dark at 1280 and 390 px. The same case checks where variables are
defined: init_task's watch says the file:line of gdb's symbol and opens
it in the Source panel on the line that defines init_task; Debian's
`_acpi_module_name` (107 file statics) lists the other definitions, and
two of them picked by path and by unique suffix give the address gdb's
`&'file'::name` gives; `nosuch/file.c::init_task` and a basename two
files share are refused; the hovered byte of init_task and every global
operand on start_kernel's page say "defined at" with types.json's place
(gdb's for up to 8 of them). It also checks the Debugger's boxed EIP line
draws the underscores of its names (`start_kernel+0x0`): in a screenshot
decoded in the page, some pixel row between the box's outline rows has
ink across the cell of every `_`, light and dark. The types import case imports the minified
Linux's and Debian's -g vmlinux and checks the Worker's variables equal
the shipped `types.json`, also after a reload (IndexedDB). The coverage tree case boots the minified Linux counted and checks the
Source tab: the root and every directory are the sums of their files and
equal `files.json`, init/main.c has lines that ran, die() has none,
start_kernel's instructions run equal the untinted instructions of its
listing, sorting and the filter work, the Source panel's whole-file view of
init/main.c has the tree's numbers, the lcov export has the same totals,
a function opens the Page tab; screenshots light and dark at 1280 and 390
px. The multi-line case (same suite) opens the asm statements of strlen
(arch/x86/lib/string_32.c) and native_save_fl (irqflags.h, inlined) in the
Source panel, whole file and function view at a copy that ran: every line
of the statement shows as run, the lines after the first as continuation
lines that are not counted; strlen's own copy, which does not run, shows
the whole statement as not run; the file's counts in the panel, the tree
and the lcov export are equal; `srcStatements` is checked on a snippet
with strings, comments, a #define, headers, a label and initializers. The Debian case also opens the tree at start_kernel and checks it came
without fetching most shards. The unwind case pauses the minified Linux
in memblock_add_range (start_kernel's call chain) and in tty_write (a
system call from user space), and Debian in timer_interrupt (an interrupt
arriving in kernel code), each at the entry and a few steps in: every
frame has a method label, timer_interrupt and tty_write have a pt_regs
frame, the unwind reaches the start of the stack, and the frames CFI
found equal gdb's backtrace of an ELF core file made of the same
registers and stack pages (gdb starting again from each pt_regs frame's
registers, as it does not cross entry code); only the CFI shards of the
frames are fetched; screenshots light and dark at 1280 and 390 px. The
unwind import case imports the minified Linux's -g vmlinux and gets the
same frames as the shipped shards, and after a reload the same CFI rows
from IndexedDB. At each of those pauses the Parameters and locals section
has one entry per unwound frame, every variable shows a value with its
location or the reason it has none, and over the frames CFI found the
values equal gdb's on the same core file (each inlined call and function
with the same variables; a scalar both read is equal; one gdb finds
optimized out the page does not show; gdb's own extra, entry values it
resolves through call sites, are counted); the import gives the same
section as the shipped shards, and the same variables after a reload. `test_dwarf.py --cfi N` compares the row at N random
addresses (half inside FDEs) with the rows `llvm-dwarfdump --debug-frame`
evaluates (local: minified 4,918/4,918, Debian 20,000/20,000 of which 211
with DWARF expressions), and `test_dwarf.py --eh-frame` does the same on
the `.eh_frame` of a small program built with GCC and clang. A last case serves two "deploys" with `Cache-Control: max-age=600` (as
GitHub Pages does) and checks a reload runs the new `app.js`. Screenshots
(desktop and 390 px) go to `site/test-screenshots/`.

## End-to-end check with a real distro kernel

`site/test_distro_symbols.py` downloads Debian bullseye's
`linux-image-5.10.0-30-686` and its `-dbg` package (SHA-256 checked, cached in
`$MKB_DISTRO_CACHE`, ~770 MB), boots the kernel on the page with
`nokaslr console=tty0`, imports the real `System.map` and then the unstripped
`vmlinux`, pauses the CPU four times and requires that every pause inside the
kernel shows the same function as `llvm-symbolizer` on the `-dbg` vmlinux.
Pauses that land in the bzImage's decompressor (below 0xC0000000) are reported
but not counted. Pass `--url https://d33.pl/minimal-kernel-build/` to check a
deploy. It is not in CI because of the download size.
