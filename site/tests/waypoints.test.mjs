// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import test from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import { registeredWaypoints, waypointOffsetSet, waypointAttunedIds, WP_AUCTION_OFFSETS, WP_ENIGMATIC_OFFSETS, WP_LOWER_JEUNO_ID } from "../web/js/lib/joins.js";
import { normalizeState } from "../web/js/lib/state.js";
import { evalPredicate, buildGraph, findRoutes } from "../web/js/routing/engine.js";
import { json, SITE, TRAVEL, ref } from "./helpers.mjs";

const fx = (f) => json(path.join(SITE, "tests", "fixtures", f));
import { EX } from "./helpers.mjs";
const ex = (f) => json(path.join(EX, f));
const cat = json(path.join(TRAVEL, "catalog_wp.json"));
const zones = ref("zones.json");
const man = json(path.join(TRAVEL, "_manifest.json"));
const ds = {};
for (const d of man.datasets) ds[d.file.replace(/\.json$/, "")] = json(path.join(TRAVEL, d.file));
const graph = buildGraph(ds);
const okBlock = fx("travel.waypoints-ok.json");
const joinEnum = (ds.enums.records || []).find((r) => r.id === "waypointJoin");

test("22:29:57 travel data: 50 catalog_wp rows, 25 rules, 6 enums; join is by lsbOffset", () => {
  assert.equal(man.generatedAt, "2026-11-28T22:29:57+01:00");
  assert.equal(ds.catalog_wp.records.length, 50);
  assert.equal(ds.rules.records.length, 25);
  assert.equal(ds.enums.records.length, 6);
  assert.ok(ds.rules.records.some((r) => r.id === "rule:wp_join_lsbOffset"));
  assert.ok(joinEnum);
  assert.equal(joinEnum.values.joinField, "lsbOffset");
  assert.deepEqual(joinEnum.values.ignoredAuctionHouseOffsets, [4, 20]);
  assert.deepEqual(joinEnum.values.nonRoutableEnigmaticDeviceOffsets, [128, 129, 130, 131]);
  assert.equal(joinEnum.values.lowerJeunoId, WP_LOWER_JEUNO_ID);
  assert.deepEqual([...WP_AUCTION_OFFSETS].sort((a, b) => a - b), [4, 20]);
  assert.deepEqual([...WP_ENIGMATIC_OFFSETS].sort((a, b) => a - b), [128, 129, 130, 131]);
  const missing = cat.records.filter((r) => !Number.isInteger(r.lsbOffset));
  assert.deepEqual(missing.map((r) => r.id), ["wp:lower-jeuno"]);
  assert.equal(cat.records.find((r) => r.id === "wp:9").lsbOffset, 15); // must not join offset 9 to wp:9
  for (const off of [4, 20, 128, 129, 130, 131]) {
    assert.equal(cat.records.some((r) => r.lsbOffset === off), false, `catalog must not contain ignored offset ${off}`);
  }
});

test("example travel.json waypoints are not_received / registeredOffsets null → unknown, not none; Lower Jeuno stays usable", () => {
  const t = ex("travel.json");
  assert.equal(t.waypoints.status, "not_received");
  assert.equal(t.waypoints.registeredOffsets, null);
  const s = normalizeState({ travel: t, catalogWp: cat });
  assert.equal(s.waypointsAttuned, null);
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: "wp:0" }, s), "unknown");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: WP_LOWER_JEUNO_ID }, s), "yes");
  const j = registeredWaypoints(t.waypoints, cat, zones);
  assert.equal(j.rows, null);
  assert.equal(j.registered, null);
  assert.equal(j.total, 50);
});

test("missing waypoints block or registeredOffsets null with status ok is unknown, not none", () => {
  assert.equal(normalizeState({ travel: {}, catalogWp: cat }).waypointsAttuned, null);
  assert.equal(normalizeState({ catalogWp: cat }).waypointsAttuned, null);
  const nullOff = { status: "ok", capturedAt: "2000-01-01T12:00:00+00:00", menuId: 5005, raw: null, registeredOffsets: null };
  assert.equal(waypointOffsetSet(nullOff), null);
  const s = normalizeState({ travel: { waypoints: nullOff }, catalogWp: cat });
  assert.equal(s.waypointsAttuned, null);
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: "wp:0" }, s), "unknown");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: WP_LOWER_JEUNO_ID }, s), "yes");
  const j = registeredWaypoints(nullOff, cat, zones);
  assert.equal(j.rows, null);
});

test("registeredOffsets [] (menu seen, none learned) is a real empty list, not unknown", () => {
  const empty = { status: "ok", capturedAt: "2000-01-01T12:00:00+00:00", menuId: 5005, raw: Array(8).fill("0x00000000"), registeredOffsets: [] };
  const attuned = waypointAttunedIds(waypointOffsetSet(empty), cat);
  assert.ok(attuned instanceof Set);
  assert.ok(!attuned.has(WP_LOWER_JEUNO_ID)); // never joined
  assert.equal(attuned.size, 0);
  const s = normalizeState({ travel: { waypoints: empty }, catalogWp: cat });
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: "wp:0" }, s), "no");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: WP_LOWER_JEUNO_ID }, s), "yes");
  const j = registeredWaypoints(empty, cat, zones);
  assert.equal(j.rows.find((r) => r.id === WP_LOWER_JEUNO_ID).alwaysAvailable, true);
  assert.equal(j.registered, 1); // only always-available Lower Jeuno
});

test("example offsets join by lsbOffset; offsets 4 and 20 ignored; 128 is enigmatic; wp:9 needs 15", () => {
  const j = registeredWaypoints(okBlock, cat, zones);
  assert.equal(j.status, "ok");
  assert.ok(!j.rows.some((r) => r.lsbOffset === 4 || r.lsbOffset === 20));
  const byId = Object.fromEntries(j.rows.map((r) => [r.id, r]));
  assert.equal(byId["wp:0"].registered, true);
  assert.equal(byId["wp:9"].registered, true); // lsbOffset 15 is in the list
  const only9 = { status: "ok", capturedAt: okBlock.capturedAt, menuId: 5005, raw: okBlock.raw, registeredOffsets: [9] };
  const j9 = registeredWaypoints(only9, cat, zones);
  assert.equal(j9.rows.find((r) => r.id === "wp:9").registered, false);
  assert.ok(!j9.attuned.has("wp:9"));
  assert.ok(j9.orphans.includes(9) || !cat.records.some((r) => r.lsbOffset === 9));

  assert.deepEqual(j.enigmatic.map((r) => r.lsbOffset), [128]);
  assert.ok(!j.attuned.has(WP_LOWER_JEUNO_ID)); // never joined
  assert.ok(j.attuned.has("wp:0"));
  assert.ok(j.attuned.has("wp:9"));
  assert.deepEqual(j.orphans, []);
  // listed offsets minus 4 and 20 (AH) and 128 (enigmatic), plus always-available Lower Jeuno (not joined).
  assert.equal(j.registered, okBlock.registeredOffsets.length - 3 + 1);
  assert.equal(j.total, 50);
  const s = normalizeState({ travel: { waypoints: okBlock }, catalogWp: cat });
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: "wp:0" }, s), "yes");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: "wp:9" }, s), "yes");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: "wp:19" }, s), "no"); // Ceizak bivouac #1, offset 33, not in the list
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: WP_LOWER_JEUNO_ID }, s), "yes");
});

test("manual add/remove, if present, apply to offsets", () => {
  const block = { ...okBlock, registeredOffsets: [0], manual: { add: [15], remove: [0] } };
  const s = normalizeState({ travel: { waypoints: block }, catalogWp: cat });
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: "wp:0" }, s), "no");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: "wp:9" }, s), "yes");
});

test("attuned waypoints are usable routes (Western Adoulin to Eastern Adoulin)", () => {
  const s = normalizeState({
    status: ex("status.json"), travel: { ...ex("travel.json"), waypoints: okBlock },
    spells: ex("spells.json"), keyItems: ex("key_items.json"), currencies: ex("currencies.json"),
    catalogWp: cat,
  });
  assert.equal(evalPredicate({ type: "key_item", id: 2156 }, s), "yes");
  const r = findRoutes(graph, s, { from: 256, to: 257, options: { waypointCurrency: true, useHomePoints: false, useSurvivalGuides: false } });
  const hit = [...(r.routes || []), ...(r.alternatives || [])].flatMap((rt) => rt.steps).find((st) => st.method === "waypoint");
  assert.ok(r.ok || hit, r.reason);
  assert.ok(hit, "expected a waypoint step once offsets are joined");
});

test("Lower Jeuno is usable even when the Waypoint list has not been captured", () => {
  const s = normalizeState({
    status: ex("status.json"), travel: ex("travel.json"),
    spells: ex("spells.json"), keyItems: ex("key_items.json"), currencies: ex("currencies.json"),
    catalogWp: cat,
  });
  assert.equal(s.waypointsAttuned, null);
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: WP_LOWER_JEUNO_ID }, s), "yes");
});
