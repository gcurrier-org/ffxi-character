// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
/** Shared refusal text for Notes uploads and Scoring saves. No DOM; safe to unit-test. */

export function siteAddress(loc = typeof window !== "undefined" ? window.location : { port: "8765" }) {
  return `http://127.0.0.1:${loc.port || "8765"}`;
}

/** True when `origin` is one of the addresses this site is served at (127.0.0.1 or localhost, same port). */
export function isAllowedPageOrigin(origin, loc = typeof window !== "undefined" ? window.location : { port: "8765" }) {
  const port = (loc && loc.port) || "8765";
  const allowed = new Set([`http://127.0.0.1:${port}`, `http://localhost:${port}`]);
  return allowed.has(String(origin || "").trim().replace(/\/$/, "").toLowerCase());
}

/** Read a header from a Fetch Headers object or a plain map. */
export function headerGet(headers, name) {
  if (!headers) return "";
  if (typeof headers.get === "function") return headers.get(name) || "";
  const want = String(name).toLowerCase();
  for (const [k, v] of Object.entries(headers)) {
    if (String(k).toLowerCase() === want) return v == null ? "" : String(v);
  }
  return "";
}

function isUvicorn(headers) {
  return /\buvicorn\b/i.test(headerGet(headers, "server"));
}

/**
 * Plain advice for a failed write (upload, mkdir, delete, scoring save).
 * `opts`: { status, error, pageOrigin, siteOrigin, relPath, isDir, headers, pageVersion, expected, found, knownRoute }.
 *
 * "Out of date" is used ONLY when the response proves it:
 *   - X-Site-Version is present and differs from the page's build version, or
 *   - 404/405 on a known route AND the response has neither X-Site-Version nor "server: uvicorn"
 *     (the old stdlib server).
 * 409 count-mismatch says the folder changed (expected N, found M).
 * Any other status is the status code plus the server's reason verbatim.
 */
export function siteRefuseAdvice({
  status,
  error = "",
  pageOrigin,
  siteOrigin,
  relPath = "",
  isDir = false,
  headers = null,
  pageVersion = "",
  expected,
  found,
  knownRoute = true,
} = {}) {
  const err = error || "";
  const siteVer = headerGet(headers, "X-Site-Version");
  const page = pageOrigin || "";
  const site = siteOrigin || "http://127.0.0.1:8765";

  // A 403 always shows its real reason. A page-only version bump must not
  // hide "bad origin" / "bad host" behind an "out of date" message.
  if (status !== 403 && siteVer && pageVersion && siteVer !== pageVersion) {
    return "the site server is out of date — restart start-site.bat.";
  }
  if ((status === 404 || status === 405) && knownRoute && !siteVer && !isUvicorn(headers)) {
    return "the site server is out of date — restart start-site.bat.";
  }

  if (status === 409 && (err === "count mismatch" || expected != null || found != null)) {
    if (expected != null && found != null) {
      return `the folder changed since you looked (expected ${expected} items, found ${found}) — refresh and try again`;
    }
    if (expected != null) {
      return `the folder changed since you looked (expected ${expected} items) — refresh and try again`;
    }
    return "the folder changed since you looked — refresh and try again";
  }

  if (err === "bad origin" || err === "bad host") {
    if (page && !isAllowedPageOrigin(page, { port: (site.split(":").pop() || "8765") })) {
      return `the server refused it because the page's address (${page}) isn't this site's address (${site}). Open the site at ${site}.`;
    }
  }

  if (err && status) return `${status} ${err}`;
  if (err) return err;
  if (status) return String(status);
  return "the request failed.";
}

/** Notes upload / mkdir / delete line. */
export function writeRefuseText(fileName, status, body, pageOrigin, site, extra = {}) {
  const err = (body && body.error) || "";
  const advice = siteRefuseAdvice({
    status,
    error: err,
    pageOrigin,
    siteOrigin: site,
    relPath: extra.relPath || fileName || "",
    isDir: !!extra.isDir,
    headers: extra.headers || null,
    pageVersion: extra.pageVersion || "",
    expected: extra.expected != null ? extra.expected : (body && body.expected),
    found: extra.found != null ? extra.found : (body && body.found),
    knownRoute: extra.knownRoute !== false,
  });
  const verb = extra.verb || "not added";
  return `${fileName}: ${verb}: ${advice}`;
}
