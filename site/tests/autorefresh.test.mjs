// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import test from "node:test";
import assert from "node:assert/strict";
import { Watcher, fetchVersion, baselineOf, versionUrl, packRefresh, takeState, noteText, refreshedText, clock, POLL_MS, FAIL_LIMIT } from "../web/js/lib/autorefresh.js";
import { captureUi, restoreUi } from "../web/js/lib/uistate.js";

// ---- fake timers: a queue we run by hand
function rig(script, opts = {}) {
  const timers = [];
  const calls = [];
  const events = { changes: [], health: [] };
  const answers = [...script];
  const w = new Watcher({
    key: "scratchy", baseline: opts.baseline, intervalMs: 3000,
    fetchVersion: async (key, known) => { calls.push([key, known]); const a = answers.length > 1 ? answers.shift() : answers[0]; if (a instanceof Error) throw a; return a; },
    onChange: (v, old) => events.changes.push([v, old]),
    onHealth: (ok) => events.health.push(ok),
    setTimer: (fn, ms) => { const t = { fn, ms, live: true }; timers.push(t); return t; },
    clearTimer: (t) => { if (t) t.live = false; },
    isVisible: opts.isVisible,
  });
  const fire = async () => { const t = timers.filter((x) => x.live).at(-1); assert.ok(t, "no live timer"); t.live = false; await t.fn(); await Promise.resolve(); await Promise.resolve(); };
  return { w, timers, calls, events, fire };
}
const V = (version) => ({ state: "version", version });
const SAME = { state: "same" };

test("polls every 3 s and never reloads while the version is unchanged", async () => {
  const r = rig([SAME], { baseline: "a" });
  r.w.start();
  assert.equal(r.timers.at(-1).ms, POLL_MS);
  assert.equal(POLL_MS, 3000);
  for (let i = 0; i < 6; i++) await r.fire();
  assert.equal(r.events.changes.length, 0);
  assert.equal(r.calls.length, 6);
  assert.ok(r.calls.every(([k, known]) => k === "scratchy" && known === "a"));   // the known version goes out for If-None-Match
});

test("a plain answer carrying the same version is not a change either", async () => {
  const r = rig([V("a")], { baseline: "a" });
  r.w.start();
  await r.fire(); await r.fire();
  assert.equal(r.events.changes.length, 0);
});

test("a different version fires onChange once, with new and old, and polling stops", async () => {
  const r = rig([SAME, V("b"), V("c")], { baseline: "a" });
  r.w.start();
  await r.fire();
  assert.equal(r.events.changes.length, 0);
  await r.fire();
  assert.deepEqual(r.events.changes, [["b", "a"]]);
  assert.equal(r.timers.filter((t) => t.live).length, 0);   // no further polls: the page is reloading
  assert.equal(r.calls.length, 2);
});

test("no baseline yet (could not ask at load): the first answer becomes the baseline, the next change fires", async () => {
  const r = rig([V("a"), SAME, V("b")], { baseline: undefined });
  r.w.start();
  await r.fire();
  assert.equal(r.events.changes.length, 0);
  assert.equal(r.calls[0][1], null);
  await r.fire();
  await r.fire();
  assert.deepEqual(r.events.changes, [["b", "a"]]);
});

test("no data at load (null baseline): data appearing is a change; staying empty is not", async () => {
  const r = rig([{ state: "none" }, { state: "none" }, V("x")], { baseline: null });
  r.w.start();
  await r.fire(); await r.fire();
  assert.equal(r.events.changes.length, 0);
  await r.fire();
  assert.deepEqual(r.events.changes, [["x", null]]);
});

test("data going away after load is a change too (the page then says what is missing)", async () => {
  const r = rig([{ state: "none" }], { baseline: "a" });
  r.w.start();
  await r.fire();
  assert.deepEqual(r.events.changes, [[null, "a"]]);
});

test("errors change nothing; the notice fires after FAIL_LIMIT in a row and clears on the next good answer", async () => {
  const r = rig([{ state: "error" }, { state: "error" }, { state: "error" }, { state: "error" }, SAME], { baseline: "a" });
  r.w.start();
  assert.equal(FAIL_LIMIT, 3);
  await r.fire(); await r.fire();
  assert.deepEqual(r.events.health, []);
  await r.fire();
  assert.deepEqual(r.events.health, [false]);
  await r.fire();
  assert.deepEqual(r.events.health, [false]);               // once, not on every failed poll
  await r.fire();
  assert.deepEqual(r.events.health, [false, true]);
  assert.equal(r.events.changes.length, 0);
});

test("a failure that is followed by the same version does not count as a change (server restart)", async () => {
  const r = rig([{ state: "error" }, V("a")], { baseline: "a" });
  r.w.start();
  await r.fire(); await r.fire();
  assert.equal(r.events.changes.length, 0);
});

test("hidden page: no request; becoming visible polls at once", async () => {
  let visible = false;
  const r = rig([V("b")], { baseline: "a", isVisible: () => visible });
  r.w.start();
  await r.fire(); await r.fire();
  assert.equal(r.calls.length, 0);
  visible = true;
  r.w.setVisible(true);
  await Promise.resolve(); await Promise.resolve(); await Promise.resolve();
  assert.equal(r.calls.length, 1);
  assert.deepEqual(r.events.changes, [["b", "a"]]);
});

test("two ticks never overlap", async () => {
  let release;
  const gate = new Promise((res) => { release = res; });
  const calls = [];
  const w = new Watcher({ key: "k", baseline: "a", fetchVersion: async () => { calls.push(1); await gate; return SAME; }, onChange() {}, setTimer: () => ({}), clearTimer() {} });
  const p1 = w.tick();
  const p2 = w.tick();
  release();
  await Promise.all([p1, p2]);
  assert.equal(calls.length, 1);
});

test("stop() ends polling", async () => {
  const r = rig([V("b")], { baseline: "a" });
  r.w.start();
  r.w.stop();
  assert.equal(r.timers.filter((t) => t.live).length, 0);
  await r.w.tick();
  assert.equal(r.calls.length, 0);
});

test("fetchVersion: 304 = same, 404 = none, 200 = version, anything else = error; sends If-None-Match", async () => {
  const seen = [];
  const mk = (status, body) => async (url, init) => { seen.push([url, init.headers, init.cache]); return { status, ok: status >= 200 && status < 300, text: async () => body }; };
  assert.deepEqual(await fetchVersion("testchar", "abc", { fetchImpl: mk(304, "") }), { state: "same" });
  assert.deepEqual(seen[0], ["/api/version/testchar", { "If-None-Match": '"abc"' }, "no-store"]);
  assert.deepEqual(await fetchVersion("x", null, { fetchImpl: mk(404, "{}") }), { state: "none" });
  assert.deepEqual(seen[1][1], {});
  assert.deepEqual(await fetchVersion("x", null, { fetchImpl: mk(200, '{"version":"v1"}') }), { state: "version", version: "v1" });
  assert.deepEqual(await fetchVersion("x", null, { fetchImpl: mk(500, "") }), { state: "error" });
  assert.deepEqual(await fetchVersion("x", null, { fetchImpl: mk(200, "not json") }), { state: "error" });
  assert.deepEqual(await fetchVersion("x", null, { fetchImpl: mk(200, '{"version":""}') }), { state: "error" });
  assert.deepEqual(await fetchVersion("x", null, { fetchImpl: async () => { throw new Error("down"); } }), { state: "error" });
  assert.equal(versionUrl(null), "/api/version");
  assert.equal(versionUrl("a b"), "/api/version/a%20b");
});

test("baselineOf: version, none (null) or unknown (undefined)", () => {
  assert.equal(baselineOf(V("a")), "a");
  assert.equal(baselineOf({ state: "none" }), null);
  assert.equal(baselineOf({ state: "error" }), undefined);
  assert.equal(baselineOf(undefined), undefined);
});

test("the note and the one-shot snapshot belong to one page and character, and expire", () => {
  const at = new Date(2026, 11, 4, 23, 44, 12).getTime();
  const rec = packRefresh({ page: "stats", char: "testchar", at, ui: { y: 10 } });
  assert.deepEqual(takeState(rec.state, "stats", "testchar", at + 2000), { y: 10 });
  assert.equal(takeState(rec.state, "stats", "other", at + 2000), null);
  assert.equal(takeState(rec.state, "trusts", "testchar", at + 2000), null);
  assert.equal(takeState(rec.state, "stats", "testchar", at + 61_000), null);        // an old snapshot is not replayed
  assert.equal(takeState("{broken", "stats", "testchar", at), null);
  assert.equal(takeState(null, "stats", "testchar", at), null);
  assert.equal(noteText(rec.note, "stats", "testchar", at + 5000), "Page refreshed 23:44: new data from the addon");
  assert.equal(noteText(rec.note, "stats", "testchar", at + 31 * 60_000), "");
  assert.equal(noteText(rec.note, "stats", "other", at + 5000), "");
  const none = packRefresh({ page: "index", char: null, at, ui: {} });
  assert.match(noteText(none.note, "index", null, at), /^Page refreshed 23:44/);
  assert.equal(refreshedText(at), "Page refreshed 23:44: new data from the addon");
  assert.equal(clock(new Date(2026, 0, 1, 7, 5).getTime()), "07:05");
});

// ---- UI state: a tiny fake DOM
function node(props) {
  return Object.assign({ events: [], getAttribute(n) { return this.attrs?.[n] ?? null; }, dispatchEvent(e) { this.events.push(e.type); return true; } }, props);
}
function doc({ fields = [], details = [], panels = [] }) {
  return { querySelectorAll(sel) { return sel === "details" ? details : sel === ".tabpanel" ? panels : fields; } };
}
const det = (text, open) => node({ open, querySelector: () => ({ textContent: text }) });

test("captureUi: keyed fields only, checkboxes as booleans, files and passwords skipped, details and scroll recorded", () => {
  const d = doc({
    fields: [
      node({ type: "search", value: "Echo", attrs: { id: "global-search" } }),
      node({ type: "checkbox", checked: true, attrs: { id: "show-zero" } }),
      node({ type: "search", value: "Cure", attrs: { "aria-label": "Filter currencies" } }),
      node({ type: "file", value: "x", attrs: { id: "note-file" } }),
      node({ type: "password", value: "x", attrs: { id: "pw" } }),
      node({ type: "text", value: "no key" }),
      node({ type: "select-one", value: "BLM", attrs: { id: "lineup-job" } }),
    ],
    details: [det("White Mage (WHM) · level 50", true), det("Black Mage (BLM)", false)],
    panels: [node({ scrollTop: 0 }), node({ scrollTop: 321.4 })],
  });
  const s = captureUi(d, { scrollY: 87.2 });
  assert.deepEqual(s.fields, [{ k: "#global-search", v: "Echo" }, { k: "#show-zero", c: true }, { k: "aria:Filter currencies", v: "Cure" }, { k: "#lineup-job", v: "BLM" }]);
  assert.deepEqual(s.details, [{ k: "White Mage (WHM) · level 50", open: true }, { k: "Black Mage (BLM)", open: false }]);
  assert.deepEqual([s.y, s.panels], [87, [0, 321]]);
});

test("restoreUi: puts values back, fires events only for what changed, reports not-done until everything exists", () => {
  const search = node({ type: "search", value: "", attrs: { id: "global-search" } });
  const zero = node({ type: "checkbox", checked: false, attrs: { id: "show-zero" } });
  const same = node({ type: "select-one", value: "BLM", attrs: { id: "lineup-job" } });
  const d1 = node({ open: false, querySelector: () => ({ textContent: "White Mage (WHM)" }) });
  const panel = node({ scrollTop: 0 });
  const win = { scrollY: 0, scrollTo(x, y) { this.scrollY = y; } };
  const snap = { y: 80, fields: [{ k: "#global-search", v: "Echo" }, { k: "#show-zero", c: true }, { k: "#lineup-job", v: "BLM" }, { k: "#later", v: "x" }],
    details: [{ k: "White Mage (WHM)", open: true }], panels: [0, 200] };
  let done = restoreUi(snap, doc({ fields: [search, zero, same], details: [d1], panels: [panel] }), win);
  assert.equal(done, false);                          // #later and the second panel are not drawn yet
  assert.equal(search.value, "Echo");
  assert.deepEqual(search.events, ["input", "change"]);   // changed: the page redraws from it
  assert.deepEqual(same.events, []);                      // already right: left alone
  assert.equal(zero.checked, true);
  assert.equal(d1.open, true);
  assert.equal(win.scrollY, 80);
  const later = node({ type: "text", value: "", attrs: { id: "later" } });
  const panel2 = node({ scrollTop: 0 });
  done = restoreUi(snap, doc({ fields: [search, zero, same, later], details: [d1], panels: [panel, panel2] }), win);
  assert.equal(done, true);
  assert.equal(later.value, "x");
  assert.equal(panel2.scrollTop, 200);
  assert.equal(restoreUi(null, doc({}), win), true);
});
