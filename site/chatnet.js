// Why the AI chat got no answer it can read (C2): a fetch the browser
// rejected says nothing about the reason (README.md, "AI chat"), so the
// chat asks again in a way that tells the cases apart.
//
// A "no-cors" GET of the service's /models: when the server answers it
// (an opaque answer, nothing the page may read), the server is up and the
// browser withheld its answer from the page: no CORS headers for it. When
// that fails too, either nothing listens there or the browser did not let
// the request go: Chromium's Local Network Access keeps a page on the
// internet from reaching this computer and the local network until the
// user allows it (a prompt, or the site's settings), and the request
// fails as if nothing answered. The page cannot see which, but it can see
// where it and the service are and the browser's "local-network-access"
// permission, which is what the message goes by.

// "loopback" (this computer), "local" (the local network), "public", or
// "" for no host name.
function addressSpace(host) {
	const h = String(host || "").toLowerCase().replace(/^\[|\]$/g, "");
	if (!h)
		return "";
	if (h === "localhost" || h.endsWith(".localhost") || /^127\./.test(h) || h === "::1" || h === "0.0.0.0")
		return "loopback";
	if (/^10\./.test(h) || /^192\.168\./.test(h) || /^172\.(1[6-9]|2\d|3[01])\./.test(h) || /^169\.254\./.test(h) ||
		/^f[cd][0-9a-f]{0,2}:/.test(h) || /^fe80:/.test(h) || h.endsWith(".local") || h.endsWith(".lan") || !/[.:]/.test(h))
		return "local";
	return "public";
}

const urlOf = (url) => {
	try {
		return new URL(url);
	} catch (e) {
		return null;
	}
};

// The browser's answer to the permission query, or "" (no such permission
// here: another browser, or an older Chromium).
async function lnaPermission(permissions) {
	try {
		return (await permissions.query({ name: "local-network-access" })).state;
	} catch (e) {
		return "";
	}
}

// Why the request to svc.url got no answer the page can read, in words that
// start with "No answer the page can read from <host>." (an AbortError of
// signal is thrown on). where and permissions: the page's location and the
// browser's permissions (Node's tests give their own).
const NOWHERE = { hostname: "", origin: "", protocol: "" };
const here = () => (typeof document === "object" && /^https?:/.test(document.location.origin) ? new URL(document.location.origin) :
	NOWHERE);
async function whyNoAnswer(svc, { fetchImpl = fetch, signal, where = here(),
	permissions = globalThis.navigator && globalThis.navigator.permissions } = {}) {
	const u = urlOf(svc.url), host = u ? u.host : svc.url, head = "No answer the page can read from " + host + ". ";
	const hint = svc.preset.hint ? " " + svc.preset.hint : "";
	if (!u)
		return head + "The address is not one the browser can use: check it in Settings.";
	let reached = false;
	try {
		await fetchImpl(svc.url + "/models", { mode: "no-cors", cache: "no-store", signal });
		reached = true;
	} catch (e) {
		if (e && e.name === "AbortError")
			throw e;
	}
	const space = addressSpace(u.hostname), mine = addressSpace(where.hostname), near = space === "loopback" || space === "local";
	if (reached)
		return head + "The server answered, but it does not let web pages read its answers (CORS)." + (near ?
			" A server on your computer or network has to allow this page's origin, " + where.origin + ": for Ollama start it with " +
			"OLLAMA_ORIGINS=" + where.origin + ", in LM Studio turn on CORS in the server's settings." : hint);
	if (!near || mine === "loopback" || mine === "local")
		return head + "Nothing answered there: the address may be wrong, or the service is down or does not answer this network." + hint;
	const perm = await lnaPermission(permissions);
	if (perm === "granted")
		return head + "Nothing answered there: is the server running, and on this address and port?";
	const mixed = where.protocol === "https:" && u.protocol === "http:" && space === "local" ?
		" An https page may not call an http:// address of another machine either (mixed content): give the server https, or " +
		"run it on this computer (http://localhost is allowed)." : "";
	const cors = " The server must also let this page call it (CORS): for Ollama, start it with OLLAMA_ORIGINS=" + where.origin + ".";
	if (perm === "denied")
		return head + "This browser keeps the page from reaching your computer and local network: Local Network Access is " +
			"blocked for " + where.origin + ". Allow \"Local network access\" in the site's settings (the icon left of the " +
			"address), then send again." + mixed + cors;
	return head + "Either no server listens there (is it running, on this address and port?), or the browser keeps a page " +
		"on the internet from reaching your computer and local network (Local Network Access in Chrome and Edge): allow it " +
		"when the browser asks, or allow \"Local network access\" in the site's settings (the icon left of the address), then " +
		"send again." + mixed + cors;
}

export { addressSpace, whyNoAnswer };
