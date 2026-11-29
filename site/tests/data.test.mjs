// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
import test from "node:test";
import assert from "node:assert/strict";
import { fetchJSON, isIgnoredPath, selectCharacter, CharacterData } from "../web/js/lib/data.js";
import { data } from "./helpers.mjs";

const resp = (status, body) => ({ ok: status >= 200 && status < 300, status, text: async () => body });
const noSleep = async () => {};

test("parse failure is retried once, then succeeds", async () => {
  const calls = [];
  const f = async (u) => { calls.push(u); return calls.length === 1 ? resp(200, '{"half":') : resp(200, '{"ok":1}'); };
  const slept = [];
  const out = await fetchJSON("/data/x.json", { fetchImpl: f, sleep: async (ms) => slept.push(ms) });
  assert.deepEqual(out, { ok: 1 });
  assert.equal(calls.length, 2);
  assert.deepEqual(slept, [500]);
});

test("two parse failures -> error kind parse, exactly 2 attempts", async () => {
  let n = 0;
  await assert.rejects(fetchJSON("/a.json", { fetchImpl: async () => { n++; return resp(200, "{"); }, sleep: noSleep }), (e) => e.kind === "parse");
  assert.equal(n, 2);
});

test("network error retried once", async () => {
  let n = 0;
  const out = await fetchJSON("/a.json", { fetchImpl: async () => { if (n++ === 0) throw new TypeError("fail"); return resp(200, "[1]"); }, sleep: noSleep });
  assert.deepEqual(out, [1]);
});

test("HTTP 500 retried, 404 not retried", async () => {
  let n = 0;
  await fetchJSON("/a.json", { fetchImpl: async () => (n++ === 0 ? resp(500, "") : resp(200, "{}")), sleep: noSleep });
  assert.equal(n, 2);
  n = 0;
  await assert.rejects(fetchJSON("/a.json", { fetchImpl: async () => { n++; return resp(404, ""); }, sleep: noSleep }), (e) => e.status === 404);
  assert.equal(n, 1);
});

test(".tmp / .old are ignored and never fetched", async () => {
  assert.ok(isIgnoredPath("status.json.tmp") && isIgnoredPath("x.json.old") && isIgnoredPath("X.TMP"));
  assert.ok(!isIgnoredPath("status.json"));
  let n = 0;
  await assert.rejects(fetchJSON("/data/Testchar-data/status.json.tmp", { fetchImpl: async () => { n++; return resp(200, "{}"); } }));
  assert.equal(n, 0);
});

test("selectCharacter: url, stored, first; unknown url -> null", () => {
  const list = [{ key: "a" }, { key: "b" }];
  assert.equal(selectCharacter(list, "b", "a").key, "b");
  assert.equal(selectCharacter(list, null, "b").key, "b");
  assert.equal(selectCharacter(list, null, null).key, "a");
  assert.equal(selectCharacter(list, "zzz", "a"), null);
  assert.equal(selectCharacter(list, "B", "a").key, "b");
  assert.equal(selectCharacter(list, null, "A").key, "a");
  assert.equal(selectCharacter([], null, null), null);
});

test("CharacterData reads manifest then only listed paths; skips .tmp entries; missing = absent", async () => {
  const chars = data("../characters.json").characters;
  const man = data("manifest.json");
  man.files.push({ key: "bag.bogus", path: "bags/bogus.json.tmp", status: "ok" });
  const fetched = [];
  const f = async (u) => { fetched.push(u); if (u.endsWith("manifest.json")) return resp(200, JSON.stringify(man)); if (u.endsWith("status.json")) return resp(200, '{"a":1}'); return resp(404, ""); };
  const cd = new CharacterData(chars[0], { fetchImpl: f, sleep: noSleep });
  await cd.loadManifest();
  assert.equal(fetched[0], "/data/Testchar-data/manifest.json");
  const st = await cd.section("status");
  assert.deepEqual(st.data, { a: 1 });
  const ab = await cd.section("abilities");
  assert.equal(ab.data, null);
  assert.equal(ab.error, "missing");
  assert.equal(cd.entries("bag.").length, 18); // bogus .tmp entry excluded
  assert.ok(!fetched.some((u) => u.includes("abilities")));
});
