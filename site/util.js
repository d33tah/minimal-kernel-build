// Small helpers and constants every part of the page uses (moved out of
// app.js so the modules below it can import them).

// Where v86 0.5.471 puts a bzImage's 32-bit part (src/kernel.js,
// load_kernel): at 1 MiB whatever loadflags/code32_start say; header.js has
// the other addresses.
const V86_KERNEL_ADDR = 0x100000;
const PAGE = 4096;
// v86 0.5.471 src/kernel.js load_kernel: "Put the initrd at the 64 MB
// boundary" (INITRD_ADDRESS = 64 << 20), whatever the RAM size, and sets
// ramdisk_image/ramdisk_size in the header to it.
const V86_INITRD_ADDR = 64 << 20;

// The workflow stamps the script tags and the modules' imports with
// ?v=<commit>; data fetched by the page gets the same stamp, so a cached
// older deploy is never mixed in. (This module is imported as util.js?v=...)
const VERSION = new URL(import.meta.url).searchParams.get("v");
const withV = (url) => (VERSION ? url + (url.includes("?") ? "&" : "?") + "v=" + encodeURIComponent(VERSION) : url);

const $ = (id) => document.getElementById(id);
const hex = (n) => "0x" + n.toString(16);
// A whole number with the thousands separated ("1,234,567"), as
// toLocaleString("en") writes it. B1: without ICU for whole numbers: the
// page's first toLocaleString takes 13 to 23 ms (ICU's number formats are
// made then), and the boot's own status lines are all whole numbers.
// test_numfmt.mjs holds both to toLocaleString's text.
function groups(n) {
	const s = String(n < 0 ? -n : n);
	let out = s.length > 3 ? s.slice(0, (s.length - 1) % 3 + 1) : s;
	for (let k = out.length; k < s.length; k += 3)
		out += "," + s.slice(k, k + 3);
	return n < 0 ? "-" + out : out;
}
const num = (n) => (n === null || n === undefined ? "-" :
	Number.isSafeInteger(n) && !Object.is(n, -0) ? groups(n) : n.toLocaleString("en"));
// Bytes, from 1 KiB on in KiB with one decimal at most (rounded half up:
// toLocaleString's halfExpand; a whole n gives the KiB exactly in a double).
function kib(n) {
	if (n < 1024)
		return n + " bytes";
	if (!Number.isSafeInteger(n) || !Number.isSafeInteger(n * 10 + 512))
		return (n / 1024).toLocaleString("en", { maximumFractionDigits: 1 }) + " KiB";
	const tenths = Math.floor((n * 10 + 512) / 1024);
	return groups(Math.floor(tenths / 10)) + (tenths % 10 ? "." + (tenths % 10) : "") + " KiB";
}
const h8 = (n) => (n >>> 0).toString(16).padStart(8, "0");
const h4 = (n) => n.toString(16).padStart(4, "0");

const asciiOf = (b) => (b >= 0x20 && b < 0x7f ? String.fromCharCode(b) : ".");
const esc = (c) => (c === "<" ? "&lt;" : c === ">" ? "&gt;" : c === "&" ? "&amp;" : c);
const escHtml = (t) => t.replace(/[<>&"]/g, (c) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;", '"': "&quot;" })[c]);

// Why a fetch failed: sw.js answers 503 with X-MKB-Offline for a file it
// does not have while offline.
function httpWhy(resp) {
	return resp.headers.get("X-MKB-Offline") ? "not available offline yet (open it once while online)" : "HTTP " + resp.status;
}

// A status line an action wrote (id), scrolled into view below the sticky
// header where its tab is shown, on the next frame (once it is drawn). A3r,
// A3t: the Snapshots tab's lines are above its table, and after a row's
// Switch, Restore or Replay further down they were out of view (at 844x390
// under the header).
function statusInView(id) {
	requestAnimationFrame(() => {
		const el = $(id), bar = document.querySelector(".top");
		if (!el || !bar || !el.getClientRects().length)
			return;
		// (The header is sticky only on a wide window: on a phone it scrolls
		// away and its bottom is above the window, 0 is the edge.)
		const head = Math.max(0, bar.getBoundingClientRect().bottom), r = el.getBoundingClientRect();
		if (r.top < head || r.bottom > innerHeight) {
			el.style.scrollMarginTop = Math.ceil(head) + 8 + "px";
			el.scrollIntoView({ block: "start" });
		}
	});
}

// el in view inside each scrolling box of ids (the inner one first): its
// end, or its start where it is taller than the box (A3v).
function inBoxes(el, ids) {
	for (const id of ids) {
		const m = $(id), r = el.getBoundingClientRect(), b = m.getBoundingClientRect();
		if (r.bottom > b.bottom)
			m.scrollTop += Math.min(r.bottom - b.bottom, r.top - b.top);
	}
}

export { V86_KERNEL_ADDR, PAGE, V86_INITRD_ADDR, VERSION, withV, $, hex, kib, num, h8, h4, asciiOf, esc,
	escHtml, httpWhy, statusInView, inBoxes };
