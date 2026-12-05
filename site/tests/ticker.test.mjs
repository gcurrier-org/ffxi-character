// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import test from "node:test";
import assert from "node:assert/strict";
import { activeEntries, formatWhen, entryParts, asOfText, emptyNote, safeUrl, NO_PERIOD_DAYS, TICKER_PAGES } from "../web/js/lib/ticker.js";

const T = (s) => Date.parse(s);
// ICU may name Berlin time "CET"/"CEST" or "GMT+1"/"GMT+2" depending on the build; compare on one spelling.
const norm = (s) => s.replace(/ CEST\b/g, " GMT+2").replace(/ CET\b/g, " GMT+1");
const DOC = {
  enabled: true, asOf: "2026-12-05T17:30:00Z",
  items: [
    { title: "Login", url: "https://sqex.to/a", published: "2026-12-04T08:00:00Z", periods: [
      { label: "Point distribution", start: "2026-12-11T08:00:00Z", end: "2027-01-04T14:00:00Z" },
      { label: "Point exchange", start: "2026-12-11T08:00:00Z", end: "2027-01-11T14:59:00Z" }] },
    { title: "Autumn", url: "https://www.playonline.com/pcd2/topics/ff11eu/detail/40477/detail.html", published: "2026-11-06T08:00:00Z", periods: [
      { label: "Phase 1", start: "2026-11-13T08:00:00Z", end: "2026-11-23T14:59:00Z" },
      { label: "Phase 2", start: "2026-11-29T08:00:00Z", end: "2026-12-09T14:59:00Z" }] },
  ],
};

test("expiry: phase 1 is gone, phase 2 is active, the login campaign is upcoming", () => {
  const e = activeEntries(DOC, T("2026-12-05T17:30:00Z"));
  assert.deepEqual(e.map((x) => [x.title, x.label, x.state]), [["Autumn", "Phase 2", "active"], ["Login", "Point distribution", "upcoming"], ["Login", "Point exchange", "upcoming"]]);
});

test("expiry: an entry drops out at its end instant, to the second", () => {
  const end = T("2026-12-09T14:59:00Z");
  assert.equal(activeEntries(DOC, end - 1).filter((x) => x.title === "Autumn").length, 1);
  assert.equal(activeEntries(DOC, end).filter((x) => x.title === "Autumn").length, 0);
  assert.equal(activeEntries(DOC, end + 1).length, 2);
});

test("expiry: everything expired -> nothing, and the bar says so", () => {
  const e = activeEntries(DOC, T("2027-02-01T00:00:00Z"));
  assert.deepEqual(e, []);
  assert.equal(emptyNote(DOC, e), "No active or upcoming campaigns listed");
  assert.equal(emptyNote({ asOf: null, items: [] }, []), "No campaign info yet");
  assert.equal(emptyNote(null, []), "No campaign info yet");
  assert.equal(emptyNote(DOC, [{}]), null);
});

test("an active entry starts to count as upcoming before its start and active after", () => {
  assert.equal(activeEntries(DOC, T("2026-12-11T07:59:59Z")).find((x) => x.label === "Point exchange").state, "upcoming");
  assert.equal(activeEntries(DOC, T("2026-12-11T08:00:00Z")).find((x) => x.label === "Point exchange").state, "active");
});

test("order: active first by soonest end, then upcoming by start", () => {
  const doc = { items: [
    { title: "B", url: "https://sqex.to/b", periods: [{ start: "2026-12-01T00:00:00Z", end: "2026-12-20T00:00:00Z" }] },
    { title: "A", url: "https://sqex.to/a", periods: [{ start: "2026-12-01T00:00:00Z", end: "2026-12-10T00:00:00Z" }] },
    { title: "D", url: "https://sqex.to/d", periods: [{ start: "2026-12-30T00:00:00Z", end: "2027-01-02T00:00:00Z" }] },
    { title: "C", url: "https://sqex.to/c", periods: [{ start: "2026-12-12T00:00:00Z", end: "2026-12-14T00:00:00Z" }] }] };
  assert.deepEqual(activeEntries(doc, T("2026-12-05T00:00:00Z")).map((x) => x.title), ["A", "B", "C", "D"]);
});

test("no readable end: shown as 'end time not stated' while the post is recent, then dropped", () => {
  const doc = { items: [{ title: "X", url: "https://sqex.to/x", published: "2026-12-01T00:00:00Z", periods: [{ label: "", start: null, end: null }] },
                        { title: "Y", url: "https://sqex.to/y", published: "2026-12-01T00:00:00Z", periods: [] }] };
  const e = activeEntries(doc, T("2026-12-05T00:00:00Z"));
  assert.deepEqual(e.map((x) => [x.title, x.state, x.end]), [["X", "open", null], ["Y", "open", null]]);
  assert.equal(entryParts(e[0], { timeZone: "UTC", locale: "en-GB" }).when, "end time not stated");
  assert.equal(activeEntries(doc, T("2026-12-01T00:00:00Z") + (NO_PERIOD_DAYS + 1) * 86400000).length, 0);
});

test("malformed items are ignored, not fatal", () => {
  assert.deepEqual(activeEntries(null, 0), []);
  assert.deepEqual(activeEntries({ items: [null, 5, { title: 1 }, { title: "T", url: "https://sqex.to/t", periods: "x", published: "garbage" }] }, 0).map((x) => x.title), ["T"]);
});

test("formatWhen: Berlin, either side of the autumn DST change (CEST -> CET)", () => {
  // 2026-10-25 01:00Z is the instant Berlin goes from 03:00 CEST back to 02:00 CET
  assert.equal(norm(formatWhen("2026-10-25T00:59:00Z", { timeZone: "Europe/Berlin", locale: "en-GB" })), "Sun 25 Oct, 02:59 GMT+2");
  assert.equal(norm(formatWhen("2026-10-25T01:00:00Z", { timeZone: "Europe/Berlin", locale: "en-GB" })), "Sun 25 Oct, 02:00 GMT+1");
  assert.equal(norm(formatWhen("2026-12-09T14:59:00Z", { timeZone: "Europe/Berlin", locale: "en-GB" })), "Wed 9 Dec, 15:59 GMT+1");
});

test("formatWhen: Berlin, spring DST change (CET -> CEST) and UTC / Los Angeles", () => {
  assert.equal(norm(formatWhen("2026-03-29T00:59:00Z", { timeZone: "Europe/Berlin", locale: "en-GB" })), "Sun 29 Mar, 01:59 GMT+1");
  assert.equal(norm(formatWhen("2026-03-29T01:00:00Z", { timeZone: "Europe/Berlin", locale: "en-GB" })), "Sun 29 Mar, 03:00 GMT+2");
  assert.equal(norm(formatWhen("2026-12-09T14:59:00Z", { timeZone: "UTC", locale: "en-GB" })), "Wed 9 Dec, 14:59 UTC");
  assert.match(formatWhen("2026-11-01T08:59:00Z", { timeZone: "America/Los_Angeles", locale: "en-GB" }), /^Sun 1 Nov, 01:59 (PDT|GMT-7)$/);
  assert.match(formatWhen("2026-11-01T09:00:00Z", { timeZone: "America/Los_Angeles", locale: "en-GB" }), /^Sun 1 Nov, 01:00 (PST|GMT-8)$/);
  assert.equal(norm(formatWhen("garbage", {})), "");
});

test("entryParts and asOfText", () => {
  const f = { timeZone: "Europe/Berlin", locale: "en-GB" };
  const [active, upcoming] = activeEntries(DOC, T("2026-12-05T17:30:00Z"));
  assert.deepEqual(entryParts(active, f).label + "|" + norm(entryParts(active, f).when), "Phase 2|ends Wed 9 Dec, 15:59 GMT+1");
  assert.equal(entryParts(upcoming, f).label + "|" + norm(entryParts(upcoming, f).when), "Point distribution|starts Fri 11 Dec, 09:00 GMT+1 · ends Mon 4 Jan, 15:00 GMT+1");
  assert.equal(norm(asOfText("2026-12-05T17:30:00Z", f)), "Campaigns as of 5 Dec, 18:30 GMT+1");
  assert.equal(asOfText(null, f), "");
});

test("safeUrl only lets official https links through; the ticker is on the character pages, not Notes", () => {
  assert.equal(safeUrl("https://sqex.to/N3YQR"), "https://sqex.to/N3YQR");
  assert.ok(safeUrl("https://www.playonline.com/pcd2/topics/ff11eu/detail/40477/detail.html"));
  for (const bad of ["http://sqex.to/a", "javascript:alert(1)", "https://evil.example/", "https://sqex.to.evil.example/", "nonsense", ""]) assert.equal(safeUrl(bad), null, bad);
  assert.ok(!TICKER_PAGES.includes("notes") && TICKER_PAGES.includes("stats") && TICKER_PAGES.includes("index"));
});
