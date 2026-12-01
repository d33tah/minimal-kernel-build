"use strict";

// Which kernel and initrd the page is about, known by their bytes: the
// identity that snapshots, bookmarks, recorded runs and the untouched runs'
// stops are kept with.

import { image, initrd, booted, api } from "./page.js";

async function sha256Hex(bytes) {
	if (!(window.crypto && crypto.subtle))
		return null;
	const d = await crypto.subtle.digest("SHA-256", bytes);
	return Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, "0")).join("");
}

// The files the machine was powered on with; without one, those loaded.
const kernelFiles = () => booted || { image, initrd };

// A file's identity: the SHA-256 of its bytes, computed once for each file
// loaded (its array of bytes, which does not change). A3l: the key was kept
// for the kernel's and the initrd's sizes, so another initrd of the same
// size had the first one's, and its run's stop was kept under it.
const fileKeys = new WeakMap(); // bytes -> { key: null or text, wait: Promise of it }
function fileKey(f) {
	let k = fileKeys.get(f.bytes);
	if (!k) {
		k = { key: null };
		// No WebCrypto (an http: page that is not localhost): name and size
		// (which do not tell two files apart: keyIsBytes).
		k.wait = sha256Hex(f.bytes).then((x) => {
			k.key = x ? "sha256:" + x : "name:" + f.name + ":" + f.bytes.length;
			api.machine.snapKeyDone();
			return k.key;
		});
		fileKeys.set(f.bytes, k);
	}
	return k;
}
const keysOf = ({ image: img, initrd: ird }) => (img ? ird ? [img, ird] : [img] : []).map(fileKey);

// The identity of a kernel and its initrd (the machine's), or null while it
// is computed or without one; and a promise of it.
function snapKernelKey(files = kernelFiles()) {
	const keys = keysOf(files);
	return keys.length && keys.every((k) => k.key) ? keys.map((k) => k.key).join("+") : null;
}
const snapKeyWait = (files = kernelFiles()) => Promise.all(keysOf(files).map((k) => k.wait)).then((keys) => keys.join("+") || null);
// Whether a key is of the bytes, not of a name and a size.
const keyIsBytes = (key) => !/(^|\+)name:/.test(key);

export { sha256Hex, kernelFiles, snapKernelKey, snapKeyWait, keyIsBytes };
