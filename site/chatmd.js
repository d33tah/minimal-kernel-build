// Markdown of the AI chat's answers (C1), rendered as elements with h
// (React's createElement, or any function of the same shape: test_chat.mjs).
// No HTML of the answer is ever parsed: its text only becomes text nodes,
// so a model cannot put markup or script into the page this way.
//
// Blocks: paragraphs (a single newline is a line break), # headings, ```
// fenced code (an unclosed fence, while the answer streams, runs to the
// end), > quotes, - * + and 1. lists (one level; an indented line goes on
// the item), | tables, --- rules. Inline: `code`, **bold**, *italic* and
// _italic_ (not inside a word: snake_case and 2*3*4 stay), ~~struck~~, [links](https://...) and bare https:// addresses.
// Links open in a new tab; only http, https and mailto addresses become links.

const FENCE = /^ {0,3}(`{3,}|~{3,})\s*([\w+-]*)/;
const HEADING = /^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$/;
const RULE = /^ {0,3}([-*_])(\s*\1){2,}\s*$/;
const QUOTE = /^ {0,3}>\s?/;
const ITEM = /^ {0,3}([-*+]|\d{1,9}[.)])\s+/;
const TABLE_SEP = /^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$/;

const safeHref = (url) => (/^(https?:|mailto:)/i.test(url) ? url : null);

function cells(line) {
	return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
}

// Lines -> blocks: { t: "p" | "h" | "code" | "quote" | "ul" | "ol" | "hr" | "table", ... }.
function mdBlocks(text) {
	const lines = String(text).replace(/\r\n?/g, "\n").split("\n");
	const out = [];
	let i = 0;
	while (i < lines.length) {
		const line = lines[i];
		let m;
		if (!line.trim()) {
			i++;
		} else if ((m = FENCE.exec(line))) {
			const body = [];
			const close = new RegExp("^ {0,3}" + m[1][0] + "{" + m[1].length + ",}\\s*$");
			for (i++; i < lines.length && !close.test(lines[i]); i++)
				body.push(lines[i]);
			i++;
			out.push({ t: "code", lang: m[2], text: body.join("\n") });
		} else if ((m = HEADING.exec(line))) {
			out.push({ t: "h", level: m[1].length, text: m[2] });
			i++;
		} else if (RULE.test(line)) {
			out.push({ t: "hr" });
			i++;
		} else if (QUOTE.test(line)) {
			const body = [];
			for (; i < lines.length && QUOTE.test(lines[i]); i++)
				body.push(lines[i].replace(QUOTE, ""));
			out.push({ t: "quote", blocks: mdBlocks(body.join("\n")) });
		} else if ((m = ITEM.exec(line))) {
			const ordered = /\d/.test(m[1]), items = [];
			const start = ordered ? parseInt(m[1], 10) : 1;
			while (i < lines.length) {
				const im = ITEM.exec(lines[i]);
				if (im && /\d/.test(im[1]) === ordered)
					items.push(lines[i].slice(im[0].length));
				else if (items.length && /^\s{2,}\S/.test(lines[i]) && !ITEM.test(lines[i]))
					items[items.length - 1] += "\n" + lines[i].trim();
				else
					break;
				i++;
			}
			out.push({ t: ordered ? "ol" : "ul", start, items });
		} else if (line.includes("|") && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1]) && lines[i + 1].includes("-")) {
			const head = cells(line), rows = [];
			for (i += 2; i < lines.length && lines[i].includes("|") && lines[i].trim(); i++)
				rows.push(cells(lines[i]));
			out.push({ t: "table", head, rows });
		} else {
			const body = [];
			for (; i < lines.length && lines[i].trim() && !FENCE.test(lines[i]) && !HEADING.test(lines[i]) && !QUOTE.test(lines[i]) &&
				!RULE.test(lines[i]) && !(body.length && ITEM.test(lines[i])); i++)
				body.push(lines[i].trim());
			out.push({ t: "p", text: body.join("\n") });
		}
	}
	return out;
}

// Inline markup of one block's text -> children for h.
const INLINE = /(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)|\*\*(\S(?:[\s\S]*?\S)?)\*\*|__(\S(?:[\s\S]*?\S)?)__|~~(\S(?:[\s\S]*?\S)?)~~|(?<!\w)\*(\S(?:[\s\S]*?\S)?)\*(?!\w)|(?<![\w])_(\S(?:[\s\S]*?\S)?)_(?![\w])|\[([^\]\n]+)\]\(\s*<?([^\s)>]+)>?(?:\s+"[^"]*")?\s*\)|(https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"])|\n/g;

function mdInline(text, h, key = "i") {
	const out = [];
	let last = 0, n = 0;
	const k = () => key + "." + n++;
	for (const m of String(text).matchAll(INLINE)) {
		if (m.index > last)
			out.push(text.slice(last, m.index));
		last = m.index + m[0].length;
		if (m[1])
			out.push(h("code", { key: k() }, m[2].replace(/^ (.*) $/, "$1")));
		else if (m[3] !== undefined || m[4] !== undefined)
			out.push(h("strong", { key: k() }, ...mdInline(m[3] !== undefined ? m[3] : m[4], h, key + "b" + n)));
		else if (m[5] !== undefined)
			out.push(h("del", { key: k() }, ...mdInline(m[5], h, key + "s" + n)));
		else if (m[6] !== undefined || m[7] !== undefined)
			out.push(h("em", { key: k() }, ...mdInline(m[6] !== undefined ? m[6] : m[7], h, key + "e" + n)));
		else if (m[8] !== undefined) {
			const href = safeHref(m[9]);
			out.push(href ? h("a", { key: k(), href, target: "_blank", rel: "noopener noreferrer" }, ...mdInline(m[8], h, key + "a" + n))
				: m[0]);
		} else if (m[10] !== undefined)
			out.push(h("a", { key: k(), href: m[10], target: "_blank", rel: "noopener noreferrer" }, m[10]));
		else
			out.push(h("br", { key: k() }));
	}
	if (last < text.length)
		out.push(text.slice(last));
	return out;
}

function mdBlock(b, h, key) {
	switch (b.t) {
	case "code":
		return h("pre", { key, className: "chatcode" }, h("code", { "data-lang": b.lang || undefined }, b.text));
	case "h":
		return h("h" + Math.min(6, b.level + 2), { key }, ...mdInline(b.text, h, key));
	case "hr":
		return h("hr", { key });
	case "quote":
		return h("blockquote", { key }, ...b.blocks.map((c, j) => mdBlock(c, h, key + "q" + j)));
	case "ul":
	case "ol":
		return h(b.t, { key, start: b.t === "ol" && b.start !== 1 ? b.start : undefined },
			...b.items.map((it, j) => h("li", { key: key + "l" + j }, ...mdInline(it, h, key + "l" + j))));
	case "table":
		return h("div", { key, className: "chattable" }, h("table", null,
			h("thead", null, h("tr", null, ...b.head.map((c, j) => h("th", { key: j }, ...mdInline(c, h, key + "h" + j))))),
			h("tbody", null, ...b.rows.map((r, j) => h("tr", { key: j },
				...b.head.map((_, c) => h("td", { key: c }, ...mdInline(r[c] || "", h, key + "r" + j + "c" + c))))))));
	default:
		return h("p", { key }, ...mdInline(b.text, h, key));
	}
}

// The whole text -> an array of elements.
function mdRender(text, h) {
	return mdBlocks(text).map((b, j) => mdBlock(b, h, "b" + j));
}

export { mdBlocks, mdInline, mdRender, safeHref };
