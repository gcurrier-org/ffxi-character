// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { siteRefuseAdvice, writeRefuseText, isAllowedPageOrigin, siteAddress, headerGet } from "../web/js/lib/site-errors.js";

const page = "http://127.0.0.1:8765";
const site = "http://127.0.0.1:8765";
const ver = "0.5.7";
const uvicorn = { server: "uvicorn" };
const matching = { server: "uvicorn", "X-Site-Version": ver };

describe("isAllowedPageOrigin", () => {
  it("accepts 127.0.0.1 and localhost on the page port", () => {
    assert.equal(isAllowedPageOrigin("http://127.0.0.1:8765", { port: "8765" }), true);
    assert.equal(isAllowedPageOrigin("http://localhost:8765", { port: "8765" }), true);
    assert.equal(isAllowedPageOrigin("HTTP://LOCALHOST:8765", { port: "8765" }), true);
    assert.equal(isAllowedPageOrigin("http://evil.example", { port: "8765" }), false);
    assert.equal(isAllowedPageOrigin("http://127.0.0.1:9999", { port: "8765" }), false);
    assert.equal(isAllowedPageOrigin("null", { port: "8765" }), false);
  });
});

describe("headerGet", () => {
  it("reads Fetch-like and plain maps case-insensitively", () => {
    assert.equal(headerGet({ "X-Site-Version": "0.5.7" }, "x-site-version"), "0.5.7");
    assert.equal(headerGet({ get: (n) => n.toLowerCase() === "server" ? "uvicorn" : null }, "Server"), "uvicorn");
  });
});

describe("siteRefuseAdvice", () => {
  it("A same-origin 403 from uvicorn: a same-origin 403 from uvicorn is the status and reason, not 'out of date'", () => {
    const t = siteRefuseAdvice({
      status: 403, error: "bad origin", pageOrigin: page, siteOrigin: site,
      headers: uvicorn, pageVersion: ver, isDir: true, knownRoute: true,
    });
    assert.equal(t, "403 bad origin");
    assert.equal(t.includes("out of date"), false);
    const missing = siteRefuseAdvice({
      status: 403, error: "missing site header", pageOrigin: page, siteOrigin: site,
      headers: uvicorn, pageVersion: ver,
    });
    assert.equal(missing, "403 missing site header");
    assert.equal(missing.includes("out of date"), false);
    const emptyBody = siteRefuseAdvice({
      status: 403, error: "", pageOrigin: page, siteOrigin: site,
      headers: uvicorn, pageVersion: ver,
    });
    assert.equal(emptyBody, "403");
    assert.equal(emptyBody.includes("out of date"), false);
  });

  it("never calls a 403 out of date, even when X-Site-Version differs from the page", () => {
    const t = siteRefuseAdvice({
      status: 403, error: "bad origin", pageOrigin: page, siteOrigin: site,
      headers: { server: "uvicorn", "X-Site-Version": "0.5.0" }, pageVersion: ver,
    });
    assert.equal(t, "403 bad origin");
    assert.equal(t.includes("out of date"), false);
  });

  it("says out of date when X-Site-Version differs from the page on a non-403 response", () => {
    const t = siteRefuseAdvice({
      status: 405, error: "method not allowed", pageOrigin: page, siteOrigin: site,
      headers: { server: "uvicorn", "X-Site-Version": "0.5.0" }, pageVersion: ver,
    });
    assert.match(t, /site server is out of date — restart start-site\.bat/);
  });

  it("says out of date for 404/405 on a known route only when both X-Site-Version and server: uvicorn are missing (old stdlib server)", () => {
    const old405 = siteRefuseAdvice({
      status: 405, error: "method not allowed", pageOrigin: page, siteOrigin: site,
      headers: {}, pageVersion: ver, knownRoute: true,
    });
    assert.match(old405, /site server is out of date — restart start-site\.bat/);
    const old404 = siteRefuseAdvice({
      status: 404, error: "not found", pageOrigin: page, siteOrigin: site,
      knownRoute: true,
    });
    assert.match(old404, /site server is out of date — restart start-site\.bat/);
    const live405 = siteRefuseAdvice({
      status: 405, error: "method not allowed", pageOrigin: page, siteOrigin: site,
      headers: uvicorn, pageVersion: ver, knownRoute: true,
    });
    assert.equal(live405, "405 method not allowed");
    const live404 = siteRefuseAdvice({
      status: 404, error: "not found", pageOrigin: page, siteOrigin: site,
      headers: matching, pageVersion: ver, knownRoute: true,
    });
    assert.equal(live404, "404 not found");
  });

  it("names an origin mismatch only when the page origin really differs", () => {
    const t = siteRefuseAdvice({ status: 403, error: "bad origin", pageOrigin: "http://evil.example", siteOrigin: site, headers: uvicorn, pageVersion: ver });
    assert.match(t, /page's address \(http:\/\/evil\.example\) isn't this site's address \(http:\/\/127\.0\.0\.1:8765\)/);
    assert.match(t, /Open the site at http:\/\/127\.0\.0\.1:8765/);
    assert.equal(t.includes("out of date"), false);
  });

  it("does not call a same-origin 403 an address mismatch or out of date", () => {
    const t = siteRefuseAdvice({ status: 403, error: "bad origin", pageOrigin: page, siteOrigin: site, headers: uvicorn, pageVersion: ver });
    assert.equal(t.includes("isn't this site's address"), false);
    assert.equal(t.includes("out of date"), false);
    assert.equal(t, "403 bad origin");
  });

  it("treats localhost as an allowed page origin, not a mismatch", () => {
    const t = siteRefuseAdvice({ status: 403, error: "bad host", pageOrigin: "http://localhost:8765", siteOrigin: site, headers: uvicorn, pageVersion: ver });
    assert.equal(t.includes("isn't this site's address"), false);
    assert.equal(t, "403 bad host");
  });

  it("explains a 409 expect-count mismatch in plain words", () => {
    const both = siteRefuseAdvice({ status: 409, error: "count mismatch", expected: 12, found: 10, headers: uvicorn, pageVersion: ver });
    assert.equal(both, "the folder changed since you looked (expected 12 items, found 10) — refresh and try again");
    const onlyExp = siteRefuseAdvice({ status: 409, error: "count mismatch", expected: 12, headers: uvicorn, pageVersion: ver });
    assert.equal(onlyExp, "the folder changed since you looked (expected 12 items) — refresh and try again");
  });

  it("does not treat 409 already exists as a count mismatch", () => {
    const t = siteRefuseAdvice({ status: 409, error: "already exists", headers: uvicorn, pageVersion: ver });
    assert.equal(t, "409 already exists");
  });

  it("shows the status and the server's reason verbatim for ordinary failures", () => {
    assert.equal(siteRefuseAdvice({ status: 415, error: "file type not allowed", relPath: "evil.exe", headers: uvicorn, pageVersion: ver }), "415 file type not allowed");
    assert.equal(siteRefuseAdvice({ status: 413, error: "file too large", headers: uvicorn, pageVersion: ver }), "413 file too large");
    assert.equal(siteRefuseAdvice({ status: 400, error: "bad filename", relPath: "CON.txt", headers: uvicorn, pageVersion: ver }), "400 bad filename");
    assert.equal(siteRefuseAdvice({ status: 404, error: "unknown character", headers: uvicorn, pageVersion: ver }), "404 unknown character");
    assert.equal(siteRefuseAdvice({ status: 411, error: "Content-Length required", headers: uvicorn, pageVersion: ver }), "411 Content-Length required");
    assert.equal(siteRefuseAdvice({ status: 400, error: "bad path", relPath: "maps/east.png", headers: uvicorn, pageVersion: ver }), "400 bad path");
    assert.equal(siteRefuseAdvice({ status: 415, error: "file type not allowed", relPath: "maps", isDir: true, headers: uvicorn, pageVersion: ver }), "415 file type not allowed");
  });
});

describe("writeRefuseText", () => {
  it("Altepa folder delete: 403 from the running uvicorn is not called out of date", () => {
    const t = writeRefuseText("Altepa", 403, { error: "bad origin" }, page, site, {
      verb: "not deleted", isDir: true, headers: uvicorn, pageVersion: ver,
    });
    assert.equal(t, "Altepa: not deleted: 403 bad origin");
  });

  it("uses the 409 body counts when the server sends them", () => {
    const t = writeRefuseText("Altepa", 409, { error: "count mismatch", expected: 12, found: 14 }, page, site, {
      verb: "not deleted", isDir: true, headers: uvicorn, pageVersion: ver,
    });
    assert.equal(t, "Altepa: not deleted: the folder changed since you looked (expected 12 items, found 14) — refresh and try again");
  });

  it("falls back to the client's expect count when the live server only says count mismatch", () => {
    const t = writeRefuseText("zz-del-test", 409, { error: "count mismatch" }, page, site, {
      verb: "not deleted", isDir: true, headers: uvicorn, pageVersion: ver, expected: 5,
    });
    assert.equal(t, "zz-del-test: not deleted: the folder changed since you looked (expected 5 items) — refresh and try again");
  });

  it("prefixes the item for an ordinary mkdir refusal on the current server", () => {
    const t = writeRefuseText("maps", 415, { error: "file type not allowed" }, page, site, { isDir: true, headers: uvicorn, pageVersion: ver });
    assert.equal(t, "maps: not added: 415 file type not allowed");
  });

  it("uses a delete verb when asked", () => {
    const t = writeRefuseText("Maps", 405, { error: "method not allowed" }, page, site, { verb: "not deleted", isDir: true, headers: uvicorn, pageVersion: ver });
    assert.equal(t, "Maps: not deleted: 405 method not allowed");
  });
});

describe("siteAddress", () => {
  it("uses the page port", () => {
    assert.equal(siteAddress({ port: "8765" }), "http://127.0.0.1:8765");
    assert.equal(siteAddress({ port: "9000" }), "http://127.0.0.1:9000");
    assert.equal(siteAddress({ port: "" }), "http://127.0.0.1:8765");
  });
});
