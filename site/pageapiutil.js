// The page API's helpers (pageapi.js and its parts): its error, waits
// counted in real time, and the names closest to a wrong one.

class ApiError extends Error {
	constructor(message, suggestions = []) {
		super(message + (suggestions.length ? "; did you mean: " + suggestions.join(", ") + "?" : ""));
		this.name = "ApiError";
		this.suggestions = suggestions;
	}
}

const hex = (v) => "0x" + (v >>> 0).toString(16);
const stopped = () => new DOMException("stopped", "AbortError");

// ms of real time (setTimeout; performance.now is the machine's virtual
// clock, clock.js, which stands still while it is paused).
function sleep(ms, signal) {
	return new Promise((resolve, reject) => {
		if (signal && signal.aborted)
			return reject(stopped());
		const t = setTimeout(resolve, ms);
		if (signal)
			signal.addEventListener("abort", () => {
				clearTimeout(t);
				reject(stopped());
			}, { once: true });
	});
}

// cond() true within about ms (counted in sleeps of step ms).
async function until(cond, ms, signal, step = 100) {
	for (let waited = 0; ; waited += step) {
		if (cond())
			return true;
		if (waited >= ms)
			return false;
		await sleep(step, signal);
	}
}

// fn() until it is not { state: "loading" } (DWARF and source files load on
// first use), at most about ms.
async function settled(fn, ms, signal) {
	let r = fn();
	for (let waited = 0; r && r.state === "loading" && waited < ms; waited += 100) {
		await sleep(100, signal);
		r = fn();
	}
	return r;
}

function editDistance(a, b) {
	let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
	for (let i = 1; i <= a.length; i++) {
		const cur = [i];
		for (let j = 1; j <= b.length; j++)
			cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
		prev = cur;
	}
	return prev[b.length];
}

// The names of list closest to q: containing it first, then by edit
// distance (of the same length give or take a few), at most n. Never q
// itself (C2d item 9d: "no recorded call of kernel_init; did you mean:
// kernel_init"): an error about a name that exists says so in its words.
function near(q, list, n = 5) {
	const w = String(q || "").toLowerCase().trim(), exact = String(q || "").trim();
	if (!w)
		return [];
	const scored = [];
	for (const name of new Set(list)) {
		if (name === exact)
			continue;
		const l = name.toLowerCase();
		let score;
		if (l.includes(w) || w.includes(l))
			score = Math.abs(l.length - w.length) / 100;
		else if (Math.abs(l.length - w.length) <= 3 && w.length <= 64) {
			const d = editDistance(w, l);
			if (d > Math.max(2, w.length / 3))
				continue;
			score = 1 + d;
		} else
			continue;
		scored.push([score, name]);
	}
	return scored.sort((x, y) => x[0] - y[0] || (x[1] < y[1] ? -1 : 1)).slice(0, n).map((x) => x[1]);
}

// The lines of a file closest to a text not found in it: the longest run of
// characters they share with it (a word of it at least), at most n.
function closestLines(text, lines, n = 3) {
	const w = String(text).trim().split("\n")[0].slice(0, 200).toLowerCase();
	const common = (l) => {
		let best = 0, prev = new Array(w.length + 1).fill(0);
		for (let i = 1; i <= l.length; i++) {
			const cur = [0];
			for (let j = 1; j <= w.length; j++) {
				cur[j] = l[i - 1] === w[j - 1] ? prev[j - 1] + 1 : 0;
				best = Math.max(best, cur[j]);
			}
			prev = cur;
		}
		return best;
	};
	return lines.map((l, i) => [common(l.slice(0, 300).toLowerCase()), i]).filter(([c]) => c >= Math.min(5, w.length))
		.sort((x, y) => y[0] - x[0] || x[1] - y[1]).slice(0, n).map(([, i]) => "line " + (i + 1) + ": " + lines[i].trim());
}

export { ApiError, hex, stopped, sleep, until, settled, near, closestLines };
