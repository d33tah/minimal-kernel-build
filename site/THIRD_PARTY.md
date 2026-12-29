# Third-party files used by the page

`fetch-v86.sh` downloads v86's BIOSes and licence and iced-x86 into
`site/v86/` and `site/iced/` at build time (never committed) and checks
each against a SHA-256 recorded in the script. `gen-v86.sh` builds
`v86.wasm` and `libv86.js` from v86's source with `v86-det.patch` and checks
their SHA-256 (the workflow's `v86` job builds them, the site job checks
them again).
lz4-wasm is committed in `site/lz4/`.

| file | source | pin | licence |
|---|---|---|---|
| `libv86.js` | built by `gen-v86.sh` from [copy/v86](https://github.com/copy/v86) with `v86-det.patch` (its JS part, M1: the memory events API in `cpu.js`, `dma_*` for the devices in `ide.js`, `dma.js`, `virtio.js`, `virtio_balloon.js`, `emu_*` for the loader in `kernel.js`, the BIOS images, a snapshot's restore and `starter.js`'s `write_memory`, the `mev_cpu` import) with Closure Compiler [v20210601](https://repo1.maven.org/maven2/com/google/javascript/closure-compiler/v20210601/) (the version v86's Makefile fetches; jar SHA-256 `64f161c65a3dba42c9a4f5a79db335ac0e757fcba486cd7928205ac4c258ef08`) on `openjdk-21-jre-headless` `21.0.3+9-1ubuntu1` in the same Docker image; SHA-256 recorded in `gen-v86.sh` (`LIBV86_SHA256`). Every build also compiles the unpatched JS the same way and checks that it is npm 0.5.471's `build/libv86.js` byte for byte (SHA-256 `1b41074f7a5604f528dac6842baf7afccd79d7370b97ea3241944c275b67bec1`) | commit `94faf3d6b19ecabc53a4010aaa24252fa6a162e2` (the commit npm 0.5.471 was built from) | BSD-2-Clause, `v86/LICENSE.v86` (from the npm package 0.5.471) |
| `v86.wasm` | built by `gen-v86.sh` from [copy/v86](https://github.com/copy/v86) with `v86-det.patch` (this repository: hash maps with a fixed hasher, `set_tsc` from the clock, the export `jit_reset_hidden`, R4; the instruction budget `jit_set_budget` and the counters `jit_stats`, R5; memory events, M1: `src/rust/mev.rs`, the CPU's accesses outside RAM reported with their exact position from compiled code too, `mev_now`, the checking mode's page marks and hashes) in Docker: `ubuntu:24.04@sha256:fe81560990fae86dc4743202b2cb4d3df98d0bcf949173cecef15ce1127ef852`, clang-18, lld-18 and their LLVM libraries at `1:18.1.3-1ubuntu1` and nodejs at `18.19.1+dfsg-6ubuntu5` (the versions of Ubuntu's apt snapshot `20261101T000000Z`; from the archive while it has them, else from that snapshot), Rust 1.90.0, `RUSTFLAGS=-C symbol-mangling-version=v0`; SHA-256 recorded in `gen-v86.sh` (`SHA256`; two builds on one machine, one on another, and the workflow's `v86` job, which builds it on every run and uses its cached build of the same script and patch, SHA-256 checked, only when the build cannot download its toolchain) | commit `94faf3d6b19ecabc53a4010aaa24252fa6a162e2` (the commit npm 0.5.471 was built from) | BSD-2-Clause (v86), the patch under the same terms |
| `iced/iced_x86.js`, `iced/iced_x86_bg.wasm` | npm package [`iced-x86`](https://www.npmjs.com/package/iced-x86) (github.com/icedland/iced), loaded only when a listing needs live disassembly | version 1.21.0 (published 2024-01-20) | MIT, copied to `iced/LICENSE.iced` |
| `lz4/lz4_wasm_bg.wasm` | npm package [`lz4-wasm`](https://www.npmjs.com/package/lz4-wasm) (lz4_flex's LZ4 block compressor built to WebAssembly, github.com/PSeitz/lz4_flex, `lz4-wasm/`; package gitHead `08ab363930b22745fdbf3c015224a1710d2c4369`), unmodified, written by `gen-lz4.py` (sha512 of the tarball and SHA-256 of each file pinned there; `gen-lz4.py --check` runs in CI). The package's JS glue is an ES module for bundlers and is not used: `lz4frame.js` (this repository) instantiates the module and writes the LZ4 frame format around its blocks. Compresses snapshots in `snapworker.js` | version 0.9.2 (published 2022-04-27) | MIT or Apache-2.0, copied to `lz4/LICENSE_MIT` and `lz4/LICENSE_APACHE` (the package's own files; `package.json` says MIT) |
| `seabios.bin`, `vgabios.bin` | [copy/v86](https://github.com/copy/v86) `bios/` | commit `94faf3d6b19ecabc53a4010aaa24252fa6a162e2` (the commit npm 0.5.471 was built from) | SeaBIOS and its VGA BIOS: LGPL-3.0, copied to `v86/COPYING.LESSER` |

To move the pin, change `V86_NPM_VERSION`, `V86_COMMIT` and the checksums in
`fetch-v86.sh` and `V86_COMMIT`, the patch, `NPM_LIBV86_SHA256`, `SHA256` and
`LIBV86_SHA256` in `gen-v86.sh` together (and `JITSNAP_SHA256` in
`test_browser.py`), and the table above.

The page itself (`index.html`, `app.js`, `stepper.js`, `livedis.js`, `style.css`, ...) uses
no other libraries. `stepper.js` adds two exports to `v86.wasm` in the
browser after the file is fetched (`read_imm8` and the
interpreter's `run`, found by name in the module's name section); the
code itself is not modified.

## In-browser toolchain (clang.wasm)

`gen-clang-wasm.sh` builds `clang/clang.wasm`: LLVM's multicall binary
(clang, ld.lld, llvm-ar, llvm-nm, llvm-objcopy, llvm-objdump,
llvm-readobj, llvm-strip; argv[0] picks the tool) with the x86 backend
only, for wasm32-wasip1, for rebuilding kernels in the page. Built in CI
by `.github/workflows/clang-wasm.yml` (also called by the Pages workflow),
cached by the script's hash, never committed; every file in `clang/` is
checked against a SHA-256 recorded in the script (`--check`).

| file | source | pin | licence |
|---|---|---|---|
| `clang/clang.wasm` | [YoWASP/llvm-project](https://github.com/YoWASP/llvm-project) (LLVM 22.1.0 with YoWASP's WASI patches), built after YoWASP's `build.sh` recipe (MinSizeRel, no threads, 8 MiB stack, 4 GiB max memory, no LTO) with `LLVM_TARGETS_TO_BUILD=X86` and the llvm-driver, by [wasi-sdk 29](https://github.com/WebAssembly/wasi-sdk/releases/tag/wasi-sdk-29) (`wasi-sdk-29.0-x86_64-linux.tar.gz`, SHA-256 `87d1d1a2879d139cdc624b968efad3d4a97b8078cdff95e63ac88ecafd1a0171`; its wasi-libc `ac020b86fd44`, libc++, libc++abi and compiler-rt builtins from LLVM 21.1.4 are linked in), in Docker `debian:trixie@sha256:9c6e381421d0f48d1b8133e573f33c185ee16cbf505eda9c4a8a4791b25ea8a6` with cmake 3.31.6-2, ninja-build 1.12.1-1, g++-14 14.2.0-19 and python3 3.13.5-1 (from snapshot.debian.org `20261113T000000Z` when the archive no longer has them); SHA-256 `4f4bd4b16f41b0d4263c2ed33442311315837eab0d08d81be1c300a9fe9255fe` with the patch below (this script on d-claude; the clang-wasm workflow builds it again whenever the script changes and must get the same; without the patch the E0 spike, d-claude and CI all gave `8b619cdac1f34d4cc29e667b3115ae168a0bdd514866f6e22c5e98020b755827`) | commit `97196c8eeb1d495fa43bb8af2fb26af5ef5b89fb` (branch `llvmorg-22.1.0+wasm`; `clang --version` says 22.1.0) | Apache-2.0 WITH LLVM-exception: `clang/LICENSE.llvm`, `.clang`, `.lld` and `.libcxx`, `.libcxxabi`, `.compiler-rt` (the wasi-sdk runtime libraries); third-party code in LLVM's Support library: `LICENSE.blake3` (CC0-1.0 or Apache-2.0), `LICENSE.regex` (BSD, Henry Spencer's regex), `LICENSE.xxhash` (BSD-2-Clause), `LICENSE.md5` (public domain or a cut-down BSD licence), `LICENSE.unicode` and `LICENSE.unicode-convertutf` (Unicode licence); wasi-libc: `LICENSE.wasi-libc` (Apache-2.0 WITH LLVM-exception or Apache-2.0 or MIT: `LICENSE.wasi-libc-apache-llvm`, `-apache`, `-mit`; dlmalloc CC0), `LICENSE.wasi-libc-cloudlibc` (BSD-2-Clause), `LICENSE.wasi-libc-musl` (MIT) |

To move the pin, change `LLVM_COMMIT`, the wasi-sdk and Debian pins and the
checksums in `gen-clang-wasm.sh` together, and the table above.

`clang.wasm` is built from that commit with one patch (in
`gen-clang-wasm.sh`, under the same licence): on WASI, LLVM's
`setPermissions(FD)` succeeds without calling fchmod, which wasi-libc
answers with ENOSYS (llvm-objcopy and llvm-strip failed after writing
their output).

## Kernel build host tools in wasm

`gen-host-tools.py` builds the host tools of the kernel builds for
wasm32-wasip1 (plan step E0d); CI builds them in the kernels and
debian-clang jobs and the clang-worker job runs them in the browsers.
The page's rebuild fetches them from `kits/blobs/` (`SHA256.wasm`); nasm
assembles hello's boot code and the minified Linux's /init (plan E9), and
its licence is deployed as `kits/LICENSE.nasm`. Pinned in the script:

| file | source | pin | licence |
|---|---|---|---|
| `nasm.wasm` | [NASM](https://www.nasm.us/) 2.16.03 release tarball `nasm-2.16.03.tar.xz` (SHA-256 `1412a1c760bbd05db026b6c0d1657affd6631cd0a63cddb6f73cc6d4aa616148`), configured for wasm32-wasip1, stripped, built by wasi-sdk 29 (pinned above) with SOURCE_DATE_EPOCH=0 (nasm -v prints __DATE__) | SHA-256 `0b0afa818c430f4914a8e9c3cc1067b5af4e74cf95219e123abad42707862447`, built in `debian:trixie` (the kernels job's container; the same bytes in CI and on d-claude; `--check`) | BSD-2-Clause, the tarball's `LICENSE` copied to `LICENSE.nasm` (SHA-256 `1563996c52e220e15ef2418e67d39488255aa8c28c89e617074d3afe3ee329e0`) |
| `<elf.h>` used to compile the kernel tools | musl's `include/elf.h` in wasi-libc `ac020b86fd44` (the wasi-libc of wasi-sdk 29; wasi-libc does not install it) | SHA-256 `ebfb1791bae850a20dbd4ede3908365d63a38c3677f89397d36ea5a706ec6f4a` | MIT (`clang/LICENSE.wasi-libc-musl`) |
| `kitcpio.js` (the page's gen_init_cpio) | a JavaScript port of this repository's `minified/usr/gen_init_cpio.c` | `test_kit.mjs --unit` compares its archives with the C tool's | GPL-2.0 (the Linux kernel) |
| `kallsyms`, `sorttable`, `recordmcount`, `relocs`, `build`, `mkpiggy` | each kernel tree's own source (`scripts/`, `arch/x86/tools/`, `arch/x86/boot/`): this repository's `minified/` and `hello/`, and Debian's source package pinned below | the kernel source they are built from | GPL-2.0 (the Linux kernel) |

Each module links wasi-libc and the compiler-rt builtins of wasi-sdk 29
(licences as for `clang.wasm` above) and `hosttools/wasi-shim.c` (this
repository).

## Debian sample kernel

The workflow downloads two Debian bookworm packages (from
snapshot.debian.org, with deb.debian.org as fallback; SHA-256 checked;
cached in the Actions cache, never committed) and deploys the kernel image
and a symbol list made from the debug package:

| package | version | SHA-256 | used |
|---|---|---|---|
| `linux-image-6.1.0-50-686` | 6.1.176-1 | `526c469c5148a2b61c4241c3f6575427096575e0ffef9541b6729351c600b3e4` | `boot/vmlinuz-6.1.0-50-686`, deployed as `kernels/debian-6.1-686/bzImage` |
| `linux-image-6.1.0-50-686-dbg` | 6.1.176-1 | `4625e3cd446ff2ade7776492bfdecd60b2fb6a72b8b99a97e04f0e472dfeeb84` | `usr/lib/debug/boot/vmlinux-6.1.0-50-686`, read by `gen-symbols.py --trim` into `kernels/debian-6.1-686/symbols.json` (only symbol names, addresses and sizes) |

Licence: GPL-2.0 (the Linux kernel; Debian's packaging is under the same
terms). Corresponding source: the Debian source package `linux` version
6.1.176-1 (the signed image is built from it through
`linux-signed-i386` 6.1.176+1):
<https://snapshot.debian.org/package/linux/6.1.176-1/> and
<https://sources.debian.org/src/linux/6.1.176-1/>.

## Debian initramfs for the Debian sample

`gen-debian-initrd.sh` (run by the workflow, never committed) builds
`kernels/debian-6.1-686-initrd/initrd.img` with Debian's initramfs-tools
in an i386 `debian:bookworm-slim` container, from the kernel package
above and Debian bookworm packages of the same snapshot.debian.org date
(20260704T211317Z). It writes `packages.txt` next to it: every binary
package whose files are in the initramfs, with its version and source
package. For the current build:

| binary package | version | source package | licence |
|---|---|---|---|
| busybox | 1:1.35.0-4+deb12u1+b1 | [busybox](https://snapshot.debian.org/package/busybox/1%3A1.35.0-4%2Bdeb12u1/) | GPL-2.0 |
| klibc-utils, libklibc | 2.0.12-1 | [klibc](https://snapshot.debian.org/package/klibc/2.0.12-1/) | BSD-3-Clause and GPL-2.0 |
| initramfs-tools-core | 0.142+deb12u3 | [initramfs-tools](https://snapshot.debian.org/package/initramfs-tools/0.142%2Bdeb12u3/) | GPL-2.0+ |
| udev | 252.39-1~deb12u2 | [systemd](https://snapshot.debian.org/package/systemd/252.39-1~deb12u2/) | GPL-2.0+ (udev), LGPL-2.1+ |
| kmod, libkmod2 | 30+20221128-1 | [kmod](https://snapshot.debian.org/package/kmod/30%2B20221128-1/) | GPL-2.0+ (tools), LGPL-2.1+ (library) |
| libc6, libc-bin | 2.36-9+deb12u14 | [glibc](https://snapshot.debian.org/package/glibc/2.36-9%2Bdeb12u14/) | LGPL-2.1+ |
| util-linux, libblkid1 | 2.38.1-5+deb12u3 | [util-linux](https://snapshot.debian.org/package/util-linux/2.38.1-5%2Bdeb12u3/) | GPL-2.0+, LGPL-2.1+ (libblkid) |
| libacl1 | 2.3.1-3 | [acl](https://snapshot.debian.org/package/acl/2.3.1-3/) | LGPL-2.1+ |
| libcap2 | 1:2.66-4+deb12u3+b1 | [libcap2](https://snapshot.debian.org/package/libcap2/1%3A2.66-4%2Bdeb12u3/) | BSD-3-Clause or GPL-2.0 |
| liblzma5 | 5.4.1-1+deb12u2 | [xz-utils](https://snapshot.debian.org/package/xz-utils/5.4.1-1%2Bdeb12u2/) | public domain (liblzma) |
| libpcre2-8-0 | 10.42-1+deb12u2 | [pcre2](https://snapshot.debian.org/package/pcre2/10.42-1%2Bdeb12u2/) | BSD-3-Clause |
| libselinux1 | 3.4-1+b6 | [libselinux](https://snapshot.debian.org/package/libselinux/3.4-1/) | public domain |
| libssl3 | 3.0.20-1~deb12u1 | [openssl](https://snapshot.debian.org/package/openssl/3.0.20-1~deb12u1/) | Apache-2.0 |
| libzstd1 | 1.5.4+dfsg2-5 | [libzstd](https://snapshot.debian.org/package/libzstd/1.5.4%2Bdfsg2-5/) | BSD-3-Clause or GPL-2.0 |
| linux-image-6.1.0-50-686 | 6.1.176-1 | linux (see above) | GPL-2.0 (only modules.* index files, no modules) |

Each package's full copyright file is `/usr/share/doc/<package>/copyright`
in the package; the source packages are linked above (also on
<https://sources.debian.org/>).


## MCP browser client (AI chat)

`chatvendor/mcp.min.js` is the official [Model Context Protocol
TypeScript SDK](https://github.com/modelcontextprotocol/typescript-sdk)
client (`Client`, `StreamableHTTPClientTransport`, `SSEClientTransport`),
bundled for the browser so the AI chat can use tools from MCP servers the
user adds. The page talks to those servers straight from the browser (no
proxy), so the client runs in the page; `chatmcp.js` imports this file,
and only when a server is set up, never at boot. Built by
`site/gen-chatvendor.mjs` with esbuild (the bundler and version of
`build.mjs`, `site/package.json`), not rebuilt in CI: the committed
files are the source of truth, checked by their SHA-256 (`node
gen-chatvendor.mjs --check`, in the site job), as `gen-lz4.py` does.
`chatvendor/LICENSES` carries each bundled package's own licence file.

| file | source | pin | licence |
|---|---|---|---|
| `chatvendor/mcp.min.js` | esbuild bundle (minified, browser, ESM) of `@modelcontextprotocol/sdk`'s `client/index.js`, `client/streamableHttp.js` and `client/sse.js` and the packages they pull in (`zod`, `ajv`, `ajv-formats`, `content-type`, `eventsource`, `eventsource-parser`, `fast-deep-equal`, `fast-uri`, `json-schema-traverse`, `pkce-challenge`, `zod-to-json-schema`); SHA-256 recorded in `gen-chatvendor.mjs` (`FILES`) | [`@modelcontextprotocol/sdk`](https://www.npmjs.com/package/@modelcontextprotocol/sdk) version 1.32.3 (its dependency tree as npm resolved it at build time) | MIT (the SDK); the bundled packages are MIT, BSD-2-Clause, BSD-3-Clause or ISC, each package's own licence in `chatvendor/LICENSES` |

To move the pin, change the version in `gen-chatvendor.mjs` (`PINS`),
rebuild (`node gen-chatvendor.mjs`), and set the new SHA-256 in
`gen-chatvendor.mjs` (`FILES`) and the version here.

## Vercel AI SDK (AI chat harness)

`chatvendor/aisdk.min.js` is the [Vercel AI SDK](https://ai-sdk.dev)
(`ai` with `@ai-sdk/openai-compatible`), bundled for the browser so the AI
chat's second harness (Settings "Harness": ai-sdk; the default stays the
chat's own loop) can run the OpenAI-compatible tool loop with the SDK
instead of by hand. As with the MCP client, the page talks to the service
straight from the browser (no proxy), so the SDK runs in the page;
`chataisdk.js` imports this file, and only on the first ai-sdk turn, never
at boot. It is the same `gen-chatvendor.mjs` build and `--check` as above;
`chatvendor/LICENSES.aisdk` carries each bundled package's own licence.

| file | source | pin | licence |
|---|---|---|---|
| `chatvendor/aisdk.min.js` | esbuild bundle (minified, browser, ESM) of `ai`'s `streamText`, `tool`, `jsonSchema`, `stepCountIs` and `APICallError` and `@ai-sdk/openai-compatible`'s `createOpenAICompatible`, with the packages they pull in (`@ai-sdk/gateway`, `@ai-sdk/provider`, `@ai-sdk/provider-utils`, `@vercel/oidc`, `@workflow/serde`, `eventsource-parser`, `zod`); SHA-256 recorded in `gen-chatvendor.mjs` (`FILES`) | [`ai`](https://www.npmjs.com/package/ai) 7.1.22, [`@ai-sdk/openai-compatible`](https://www.npmjs.com/package/@ai-sdk/openai-compatible) 3.0.112, [`zod`](https://www.npmjs.com/package/zod) 4.1.12 (their dependency tree as npm resolved it at build time) | Apache-2.0 (the AI SDK); the bundled packages are Apache-2.0, MIT or ISC, each package's own licence in `chatvendor/LICENSES.aisdk` |

To move the pin, change the versions in `gen-chatvendor.mjs` (`BUNDLES`),
rebuild (`node gen-chatvendor.mjs`), and set the new SHA-256 in
`gen-chatvendor.mjs` (`FILES`) and the versions here.
