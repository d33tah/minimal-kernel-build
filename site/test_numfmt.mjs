// util.js's num() and kib() (B1: whole numbers without ICU) against the
// text toLocaleString("en") writes, which they stand for: whole numbers of
// every size and sign, numbers around each grouping and KiB rounding
// boundary, random ones, and what still goes to toLocaleString (fractions,
// -0, NaN, Infinity, BigInt, past the safe integers).
// Usage: node site/test_numfmt.mjs
import assert from "node:assert/strict";
import { num, kib } from "./util.js";

const want = (n) => (n === null || n === undefined ? "-" : n.toLocaleString("en"));
const wantKib = (n) => (n < 1024 ? n + " bytes" : (n / 1024).toLocaleString("en", { maximumFractionDigits: 1 }) + " KiB");

// A fixed sequence (xorshift), so a failure is the same at every run.
let seed = 0x9e3779b9;
function rnd() {
	seed ^= seed << 13;
	seed ^= seed >>> 17;
	seed ^= seed << 5;
	return (seed >>> 0) / 2 ** 32;
}

let checked = 0;
const same = (n) => {
	assert.equal(num(n), want(n), `num(${String(n)})`);
	checked++;
};
const sameKib = (n) => {
	assert.equal(kib(n), wantKib(n), `kib(${String(n)})`);
	checked++;
};

for (let n = -2000; n <= 20000; n++)
	same(n);
for (let p = 1; p <= 15; p++)
	for (const d of [-2, -1, 0, 1, 2]) {
		same(10 ** p + d);
		same(-(10 ** p + d));
	}
for (const n of [Number.MAX_SAFE_INTEGER, -Number.MAX_SAFE_INTEGER, 2 ** 32, 2 ** 32 - 1, 2 ** 31, 4294967295, 1e15])
	same(n);
for (let k = 0; k < 20000; k++) {
	const n = Math.floor(rnd() * 2 ** (1 + Math.floor(rnd() * 53)));
	same(n);
	same(-n);
}
// Not whole numbers or not Numbers: toLocaleString's own text.
for (const n of [0.5, 1234.5678, -1234.5678, 1e-7, -0, NaN, Infinity, -Infinity, 2 ** 53, 1e21, 1e300, 12345678901234567890n, -5n, null, undefined])
	same(n);

for (let n = -5; n <= 300000; n++)
	sameKib(n);
for (let m = 1; m < 5000; m++)
	for (const d of [-1, 0, 1]) {
		sameKib(m * 1024 + d);
		// Around a tenth's halfway point: m KiB + (k + 0.5) / 10 KiB.
		for (let k = 0; k < 10; k++)
			sameKib(Math.round(m * 1024 + (k + 0.5) * 102.4) + d);
	}
for (let k = 0; k < 20000; k++)
	sameKib(Math.floor(rnd() * 2 ** (10 + Math.floor(rnd() * 43))));
for (const n of [2 ** 49, 2 ** 50, 2 ** 52, Number.MAX_SAFE_INTEGER, 1e16, 1024.5, 1536.75, 2 ** 20 + 0.25])
	sameKib(n);

console.log(`test_numfmt.mjs: num() and kib() wrote toLocaleString("en")'s text for ${checked} numbers`);
