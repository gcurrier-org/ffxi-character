// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Engine tests use a SYNTHETIC graph (made-up zone ids 1001..1006). It is test scaffolding only,
// not travel data, and is never shipped in web/ref.
import test from "node:test";
import assert from "node:assert/strict";
import { findRoutes, buildGraph, evalPredicate, INTERFACE_VERSION, DEFAULT_PRIMARY_AVOID } from "../web/js/routing/engine.js";
import { normalizeState } from "../web/js/lib/state.js";
import { data } from "./helpers.mjs";

const state0 = () => normalizeState({ status: data("status.json"), travel: data("travel.json"), spells: data("spells.json"),
  keyItems: data("key_items.json"), currencies: data("currencies.json"), bags: [data("bags/inventory.json")], equipment: data("equipment.json") });

test("interface version and default avoid list match website.md v0.3", () => {
  assert.equal(INTERFACE_VERSION, 2);
  assert.deepEqual(DEFAULT_PRIMARY_AVOID, ["special_currency", "gil_fare", "airship_ferry", "never:jugner_s_maw", "mog_garden"]);
});

test("no travel dataset -> ok:false with reason", () => {
  const g = buildGraph({ catalog_hp: { records: [] }, catalog_sg: { records: [] } });
  const r = findRoutes(g, state0(), { from: 230, to: 231 });
  assert.deepEqual(r, { ok: false, routes: [], alternatives: [], reason: "no travel dataset loaded" });
});

test("state: hp:/sg: typed ids, sg uses offsets, not_received -> null", () => {
  const s = state0();
  const tr = data("travel.json");
  assert.equal(s.homePoints.size, tr.homePoints.registeredIndexes.length);
  assert.ok(s.survivalGuides.has(`sg:${tr.survivalGuides.registeredOffsets[0]}`));
  assert.equal(s.waypointsAttuned, null);
  assert.equal(s.visitedZones, null);
  assert.equal(s.homePointSet, null); // homePointSet not_received
  assert.equal(s.zoneId, null);
  assert.deepEqual([...s.maws].sort((a, b) => a - b), [101, 104, 110, 119]);
  assert.equal(s.currencyAliases.tabs, "valor_points");
});

test("predicates are three-valued", () => {
  const s = state0();
  const spell = data("spells.json").spellIds[0];
  assert.equal(evalPredicate({ type: "spell_learned", id: spell }, s), "yes");
  assert.equal(evalPredicate({ type: "spell_learned", id: 999999 }, s), "no");
  assert.equal(evalPredicate({ type: "home_point_set", zone: 230 }, s), "unknown");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "waypoint", id: "wp:1" }, s), "unknown");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:104" }, s), "yes");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:999" }, s), "unknown"); // not listed = unknown
  assert.equal(evalPredicate({ type: "currency_min", key: "tabs", min: 50 }, s), "yes"); // alias -> valor_points (312 in the fixture)
  assert.equal(evalPredicate({ type: "currency_min", key: "gil", min: 10 ** 9 }, s), "no");
  assert.equal(evalPredicate({ type: "job_level", job: 4, min: 75, side: "main" }, s), "yes");
  assert.equal(evalPredicate({ type: "job_level", job: 5, min: 50, side: "sub" }, s), "no");
  assert.equal(evalPredicate({ type: "manual", text: "party" }, s), "unknown");
  assert.equal(evalPredicate({ type: "quest_completed", log: "x", id: null }, s), "unknown");
  assert.equal(evalPredicate({ type: "all", of: [{ type: "main_level", min: 1 }, { type: "manual" }] }, s), "unknown");
  assert.equal(evalPredicate({ type: "all", of: [{ type: "main_level", min: 1 }, { type: "main_level", min: 100 }] }, s), "no");
  assert.equal(evalPredicate({ type: "any", of: [{ type: "manual" }, { type: "main_level", min: 1 }] }, s), "yes");
  assert.equal(evalPredicate({ type: "not", of: { type: "manual" } }, s), "unknown");
  assert.equal(evalPredicate({ type: "nation", id: 1 }, s), "yes");   // the fixture character is Bastok
  assert.equal(evalPredicate({ type: "nation", id: 0 }, s), "no");
});

// synthetic graph
const W = (a, b, extra = {}) => ({ id: `walk:${a}-${b}`, from: a, to: b, method: "walk", twoWay: true, kind: "line", cost: { steps: 1 }, tags: [], ...extra });
function synth({ sgRegistered = true } = {}) {
  const ds = {
    edges_walk: { records: [W(1001, 1002), W(1002, 1003), W(1003, 1004), W(1004, 1005), W(1002, 1006, { twoWay: false, kind: "one_way_drop" })] },
    edges_transport: { records: [{ id: "ship:x", from: 1001, to: 1005, method: "airship", twoWay: true, tags: ["airship_ferry"], cost: { gil: 200, seconds: 1 } }] },
    edges_unity: { records: [{ id: "unity:1", from: "*", to: 1005, method: "unity", tags: ["special_currency"], cost: { currency: { unity_accolades: 100 }, seconds: 1 } }] },
    networks: { records: [{ id: "hub:sg", kind: "network", method: "sg", members: "catalog_sg", memberRequires: [{ type: "survival_guide_registered", id: "{member}" }],
      cost: { payOptions: [{ gil: 1000 }, { currency: { valor_points: 50 } }], seconds: null }, tags: [] }] },
    catalog_sg: { records: [{ id: "sg:900", offset: 900, zoneId: 1001 }, { id: "sg:901", offset: 901, zoneId: 1004 }] },
    catalog_hp: { records: [] },
  };
  const s = state0();
  s.survivalGuides = new Set(sgRegistered ? ["sg:900", "sg:901"] : ["sg:900"]);
  return { g: buildGraph(ds), s };
}

test("primary uses SG with gil payOption; paid shortcuts in alternatives", () => {
  const { g, s } = synth();
  const r = findRoutes(g, s, { from: 1001, to: 1005 });
  assert.ok(r.ok);
  const best = r.routes[0];
  assert.deepEqual(best.steps.map((x) => x.method), ["sg", "walk"]);
  assert.deepEqual(best.steps[0].pay, { gil: 1000 }); // never Tabs when currency off
  assert.ok(r.routes.every((rt) => rt.steps.every((x) => !["airship", "unity"].includes(x.method))));
  const altMethods = r.alternatives.map((a) => a.steps.map((x) => x.method).join(","));
  assert.ok(altMethods.some((m) => m.includes("airship") || m.includes("unity")), JSON.stringify(altMethods));
});

test("toggles: airshipFerry on folds airship into primary; SG off avoids sg", () => {
  const { g, s } = synth();
  const r = findRoutes(g, s, { from: 1001, to: 1005, options: { airshipFerry: true } });
  assert.ok(r.routes.some((rt) => rt.steps.some((x) => x.method === "airship")));
  const r2 = findRoutes(g, s, { from: 1001, to: 1005, options: { useSurvivalGuides: false } });
  assert.ok(r2.routes.every((rt) => rt.steps.every((x) => x.method !== "sg")));
  assert.deepEqual(r2.routes[0].steps.map((x) => x.method), ["walk", "walk", "walk", "walk"]);
});

test("unregistered SG is not used (requirement 'no')", () => {
  const { g, s } = synth({ sgRegistered: false });
  const r = findRoutes(g, s, { from: 1001, to: 1005 });
  assert.ok(r.routes[0].steps.every((x) => x.method !== "sg"));
});

test("unknown requirement hidden unless allowUnverified; then marked unverified", () => {
  const { g, s } = synth();
  s.survivalGuides = null; // not captured
  const r = findRoutes(g, s, { from: 1001, to: 1005 });
  assert.ok(r.routes.every((rt) => rt.steps.every((x) => x.method !== "sg")));
  const r2 = findRoutes(g, s, { from: 1001, to: 1005, options: { allowUnverified: true } });
  const sgRoute = r2.routes.find((rt) => rt.steps.some((x) => x.method === "sg"));
  assert.ok(sgRoute && sgRoute.unverified.length > 0);
});

test("one-way drop is not walked backwards; kind is flagged", () => {
  const { g, s } = synth();
  const r = findRoutes(g, s, { from: 1001, to: 1006, options: { useSurvivalGuides: false } });
  assert.equal(r.routes[0].steps.at(-1).kind, "one_way_drop");
  const back = findRoutes(g, s, { from: 1006, to: 1001, options: { useSurvivalGuides: false } });
  assert.equal(back.routes.length, 0);
});

test("hard excludes: jugner maw tag and Mog Garden never routed, even as alternatives", () => {
  const ds = { edges_walk: { records: [W(1001, 1002, { tags: ["never:jugner_s_maw"] }), W(1001, 280)] } };
  const g = buildGraph(ds);
  const r = findRoutes(g, state0(), { from: 1001, to: 1002, options: { allowUnverified: true } });
  assert.equal(r.ok, false);
  assert.equal(r.alternatives.length, 0);
  assert.equal(findRoutes(g, state0(), { from: 1001, to: 280 }).ok, false);
});

test("job_level any uses current main job level when jobLevels is not captured", () => {
  const s = state0();
  assert.equal(s.jobs.levels, undefined);
  // Testchar is BLM 75 / RDM 37: side "any" uses main level 75, not the job id
  assert.equal(evalPredicate({ type: "job_level", job: 3, min: 36, side: "any" }, s), "yes");
  assert.equal(evalPredicate({ type: "job_level", job: 4, min: 17, side: "any" }, s), "yes");
  assert.equal(evalPredicate({ type: "job_level", job: 4, min: 100, side: "any" }, s), "no");
  // side main/sub still require the matching job id
  assert.equal(evalPredicate({ type: "job_level", job: 4, min: 75, side: "main" }, s), "yes");
  assert.equal(evalPredicate({ type: "job_level", job: 3, min: 36, side: "main" }, s), "no");
  assert.equal(evalPredicate({ type: "job_level", job: 5, min: 36, side: "sub" }, s), "yes");
  assert.equal(evalPredicate({ type: "job_level", job: 3, min: 36, side: "sub" }, s), "no");
});

test("job_level any uses jobLevels when that table is captured", () => {
  const s = state0();
  s.jobs = { ...s.jobs, levels: new Map([[5, 99], [3, 20], [4, 10]]) };
  assert.equal(evalPredicate({ type: "job_level", job: 3, min: 36, side: "any" }, s), "no"); // WHM 20 in the table
  assert.equal(evalPredicate({ type: "job_level", job: 4, min: 17, side: "any" }, s), "no");
  assert.equal(evalPredicate({ type: "job_level", job: 5, min: 99, side: "any" }, s), "yes");
});
