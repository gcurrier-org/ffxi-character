// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Partial refresh (site 0.7.9): which files changed, who depends on them, the wait while you are busy, and CharacterData.refresh().
import test from "node:test";
import assert from "node:assert/strict";
import { sectionSig, manifestChanges, touches, pick, updatedText, InteractionGuard, whenIdle, IDLE_MS } from "../web/js/lib/partial.js";
import { CharacterData } from "../web/js/lib/data.js";
import { Watcher } from "../web/js/lib/autorefresh.js";
import { captureUi, restoreUi, captureFocus, restoreFocus } from "../web/js/lib/uistate.js";

test("sectionSig: same content -> same text; a status or content change -> different", () => {
  const a = { entry: { key: "trusts", path: "trusts.json", status: "ok", updatedAt: "1" }, data: { trustIds: [1, 2] }, error: null };
  const b = { ...a, entry: { ...a.entry, updatedAt: "2" } };   // the manifest time alone is not a content change
  assert.equal(sectionSig(a), sectionSig(b));
  assert.notEqual(sectionSig(a), sectionSig({ ...a, data: { trustIds: [1, 2, 3] } }));
  assert.notEqual(sectionSig(a), sectionSig({ ...a, entry: { ...a.entry, status: "stale" } }));
  assert.notEqual(sectionSig(a), sectionSig({ entry: null, data: null, error: "missing" }));
});

test("manifestChanges: added, removed and moved entries", () => {
  const m1 = { files: [{ key: "a", path: "a.json", status: "ok", updatedAt: "1" }, { key: "b", path: "b.json", status: "ok", updatedAt: "1" }] };
  const m2 = { files: [{ key: "a", path: "a.json", status: "ok", updatedAt: "1" }, { key: "b", path: "b.json", status: "stale", updatedAt: "1" }, { key: "bag.safe", path: "bags/safe.json" }] };
  assert.deepEqual([...manifestChanges(m1, m2)].sort(), ["b", "bag.safe"]);
  assert.deepEqual([...manifestChanges(m2, m1)].sort(), ["b", "bag.safe"]);
  assert.equal(manifestChanges(m1, m1).size, 0);
});

test("touches / pick: exact keys and prefixes", () => {
  const ch = new Set(["currencies", "bag.wardrobe3"]);
  assert.equal(touches(ch, ["trusts", "status"]), false);
  assert.equal(touches(ch, ["currencies"]), true);
  assert.equal(touches(ch, ["bag."]), true);
  assert.deepEqual([...pick(ch, ["bag."])], ["bag.wardrobe3"]);
});

test("updatedText: plain and calm", () => {
  const t = new Date(2026, 11, 6, 23, 44).getTime();
  assert.equal(updatedText(t, []), "Data checked 23:44: nothing on this page changed");
  assert.equal(updatedText(t, ["trust lists", "lineups"]), "Updated 23:44: trust lists, lineups");
});

test("InteractionGuard: busy right after a click or key, while a button is held, and while a drop-down seems open", () => {
  let now = 0;
  const g = new InteractionGuard({ now: () => now });
  assert.equal(g.busy(), false);
  g.note("keydown", { tagName: "INPUT" });
  assert.equal(g.busy(), true);
  now += IDLE_MS + 1;
  assert.equal(g.busy(), false);
  g.note("pointerdown", { tagName: "DIV" });
  now += 10000;
  assert.equal(g.busy(), true, "held");
  g.note("pointerup", { tagName: "DIV" });
  now += IDLE_MS + 1;
  assert.equal(g.busy(), false);
  g.note("pointerdown", { tagName: "SELECT" });
  g.note("pointerup", { tagName: "SELECT" });
  now += 5000;
  assert.equal(g.busy(), true, "the list of a select just clicked may be open");
  g.note("change", { tagName: "SELECT" });
  now += IDLE_MS + 1;
  assert.equal(g.busy(), false, "a pick closes it");
  g.note("pointerdown", { tagName: "SELECT" }); g.note("pointerup", { tagName: "SELECT" });
  now += 60000;
  assert.equal(g.busy(), false, "an open list holds a redraw back only so long");
});

test("whenIdle: waits while busy, runs once, can be cancelled", () => {
  const timers = [];
  let busy = true, ran = 0;
  const g = { busy: () => busy };
  const opts = { stepMs: 300, setTimer: (f) => { timers.push(f); return timers.length; }, clearTimer: () => {} };
  whenIdle(g, () => ran++, opts);
  assert.equal(ran, 0);
  timers.shift()();
  assert.equal(ran, 0);
  busy = false;
  timers.shift()();
  assert.equal(ran, 1);
  assert.equal(timers.length, 0);
  busy = true;
  const cancel = whenIdle(g, () => ran++, opts);
  cancel();
  busy = false;
  timers.shift()();
  assert.equal(ran, 1);
});

test("Watcher.resume: watching goes on after an in-place update", async () => {
  const timers = [];
  const changes = [];
  const answers = [{ state: "version", version: "b" }, { state: "same" }, { state: "version", version: "c" }];
  const w = new Watcher({ key: "k", baseline: "a", fetchVersion: async () => answers.shift(), onChange: (v, o) => changes.push([v, o]),
    setTimer: (fn) => { const t = { fn, live: true }; timers.push(t); return t; }, clearTimer: (t) => { if (t) t.live = false; } });
  const fire = async () => { const t = timers.filter((x) => x.live).at(-1); t.live = false; await t.fn(); };
  w.start();
  await fire();
  assert.deepEqual(changes, [["b", "a"]]);
  assert.equal(timers.filter((t) => t.live).length, 0);
  w.resume();
  await fire();
  await fire();
  assert.deepEqual(changes, [["b", "a"], ["c", "b"]]);
});

// ---- CharacterData.refresh against a fake server
function fakeServer(files) {
  const fetchImpl = async (url) => {
    const rel = url.replace(/^\/api\/character\/testchar\//, "");
    const key = rel === "sections" ? "manifest.json" : (rel.startsWith("bag.") ? "bags/" + rel.slice(4) + ".json" : rel + ".json");
    const target = (rel in files) ? rel : key;
    if (!(target in files)) return { ok: false, status: 404, text: async () => "" };
    return { ok: true, status: 200, text: async () => JSON.stringify(files[target]) };
  };
  return fetchImpl;
}

test("CharacterData.refresh: only the used files are read again; only real content changes count", async () => {
  const files = {
    "manifest.json": { files: [{ key: "trusts", path: "trusts.json", status: "ok", updatedAt: "1" }, { key: "status", path: "status.json", status: "ok", updatedAt: "1" },
      { key: "currencies", path: "currencies.json", status: "ok", updatedAt: "1" }, { key: "bag.inventory", path: "bags/inventory.json", status: "ok", updatedAt: "1" }] },
    "trusts.json": { trustIds: [1, 2] }, "status.json": { zone: { id: 243 } }, "currencies.json": { a: 1 }, "bags/inventory.json": { items: [] },
  };
  const reads = [];
  const f = fakeServer(files);
  const fetchImpl = async (url) => { reads.push(url); return f(url); };
  const d = new CharacterData({ key: "testchar", dataDir: "Testchar-data" }, { fetchImpl, sleep: async () => {} });
  await d.loadManifest();
  await d.section("trusts");
  await d.section("status");
  // the addon rewrites everything; only status really changed, trusts got a new manifest time only
  files["manifest.json"].files[0].updatedAt = "2";
  files["status.json"] = { zone: { id: 230 } };
  files["currencies.json"] = { a: 2 };
  reads.length = 0;
  const r = await d.refresh();
  assert.deepEqual([...r.changed], ["status"]);
  assert.ok(!reads.some((u) => u.includes("currencies")), "a file this page never read is not fetched");
  assert.ok(r.manifestKeys.has("trusts"));
  assert.deepEqual((await d.section("status")).data, { zone: { id: 230 } });
  // nothing changed at all
  assert.equal((await d.refresh()).changed.size, 0);
  // a bag appears under a watched prefix
  d.entries("bag.");
  files["manifest.json"].files.push({ key: "bag.safe", path: "bags/safe.json", status: "ok", updatedAt: "3" });
  files["bags/safe.json"] = { items: [] };
  assert.ok((await d.refresh()).changed.has("bag.safe"));
  // a manifest that cannot be read keeps the old data
  delete files["manifest.json"];
  assert.equal(await d.refresh(), null);
  assert.deepEqual((await d.section("status")).data, { zone: { id: 230 } });
});

// ---- focus and caret, and picks that are no longer valid (tiny fake DOM)
function fakeDoc() {
  const doc = { activeElement: null, body: {} };
  const mk = (tag, attrs = {}, extra = {}) => ({ tagName: tag, getAttribute: (k) => attrs[k] ?? null, type: attrs.type || "", ownerDocument: doc,
    focus() { doc.activeElement = this; }, setSelectionRange(s, e) { this.selectionStart = s; this.selectionEnd = e; }, ...extra });
  return { doc, mk };
}

test("captureFocus / restoreFocus: the focused field and its caret come back on a rebuilt field", () => {
  const { doc, mk } = fakeDoc();
  const a = mk("INPUT", { "aria-label": "Search trusts", type: "search" }, { value: "sha", selectionStart: 2, selectionEnd: 2 });
  const root = { ownerDocument: doc, contains: () => true, querySelectorAll: () => [a] };
  a.focus();
  const f = captureFocus(root);
  assert.deepEqual(f, { k: "aria:Search trusts", s: 2, e: 2 });
  const b = mk("INPUT", { "aria-label": "Search trusts", type: "search" }, { value: "sha", selectionStart: 3, selectionEnd: 3 });
  doc.activeElement = null;
  const root2 = { ownerDocument: doc, contains: () => true, querySelectorAll: () => [b] };
  assert.equal(restoreFocus(f, root2), true);
  assert.equal(doc.activeElement, b);
  assert.equal(b.selectionStart, 2);
});

test("restoreUi: a select keeps your pick only while the new data still offers it", () => {
  const { doc, mk } = fakeDoc();
  const sel = mk("SELECT", { id: "route-to" }, { value: "235", options: [{ value: "" }, { value: "235" }] });
  const root = { ownerDocument: doc, contains: () => true, querySelectorAll: (q) => (q.includes("select") ? [sel] : []) };
  const snap = captureUi(root, null);
  sel.value = "";
  restoreUi(snap, root, null);
  assert.equal(sel.value, "235");
  sel.options = [{ value: "" }, { value: "236" }];
  sel.value = "";
  restoreUi(snap, root, null);
  assert.equal(sel.value, "", "not offered any more: left at the page's default");
});
