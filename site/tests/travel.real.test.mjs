// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
// Loads Route Navigator's real travel datasets (read-only, never modified) and routes against
// Addie's spec example examples/travel.json (+ the other example files).
import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { buildGraph, findRoutes, ACCESS_PROVEN_LABEL, MOUNT_ALLOWED_LABEL, MOUNT_OBSERVED_LABEL, UNCHECKED_REQUIREMENT_LABEL, SOURCE_PRECEDENCE, SOURCE_KINDS, sourceKindLabel, mountObserved, mountNote, traversalMount, resolveEndpoint } from "../web/js/routing/engine.js";
import { normalizeState } from "../web/js/lib/state.js";
import { TRAVEL, json } from "./helpers.mjs";

import { EX } from "./helpers.mjs";
const ex = (f) => json(path.join(EX, f));
const man = json(path.join(TRAVEL, "_manifest.json"));
const ds = {};
for (const d of man.datasets) ds[d.file.replace(/\.json$/, "")] = json(path.join(TRAVEL, d.file));
const graph = buildGraph(ds);
const bags = ["inventory", "safe", "storage", "satchel", "sack", "case", "wardrobe", "wardrobe2"].map((b) => ex(`bags/${b}.json`));
const mkState = () => normalizeState({ status: ex("status.json"), travel: ex("travel.json"), spells: ex("spells.json"), keyItems: ex("key_items.json"),
  currencies: ex("currencies.json"), bags, equipment: ex("equipment.json") });
const ids = (r) => r.steps.map((s) => s.edgeId);

test("manifest files load, envelope + precedence + sha256 match", () => {
  assert.ok(man.datasets.length >= 14);
  assert.equal(man.generatedAt, "2026-11-28T22:29:57+01:00");
  assert.equal(ds.catalog_wp.records.length, 50);
  assert.equal(ds.rules.records.length, 25);
  assert.equal(ds.enums.records.length, 6);
  for (const d of man.datasets) {
    const raw = readFileSync(path.join(TRAVEL, d.file));
    const env = JSON.parse(raw);
    assert.equal(env.schema, "ffxi-ref/1", d.file);
    assert.deepEqual(env.precedence, SOURCE_PRECEDENCE, d.file);
    for (const src of env.sources || []) assert.ok(src.kind in SOURCE_KINDS, `${d.file} source kind ${src.kind}`);
    if (d.sha256) assert.equal(createHash("sha256").update(raw).digest("hex"), d.sha256, `${d.file} sha256`);
    for (const r of Array.isArray(env.records) ? env.records : []) if (r.unconfirmed !== undefined) assert.ok(Array.isArray(r.unconfirmed), `${d.file} ${r.id} unconfirmed must be an array`);
  }
});

test("graph builds; every method known (no warnings)", () => {
  assert.ok(graph.hasRouting);
  assert.ok(graph.edges.length > 400);
  assert.deepEqual(graph.warnings, []);
});

test("unknown method is ignored with a warning, not a crash", () => {
  const g = buildGraph({ ...ds, edges_walk: { records: [...ds.edges_walk.records, { id: "x:1-2", from: 1, to: 2, method: "teleport_pad" }] } });
  assert.equal(g.warnings.length, 1);
  assert.match(g.warnings[0], /teleport_pad/);
});

test("West Ronfaure -> La Theine Plateau: primary route, no paid families", () => {
  const r = findRoutes(graph, mkState(), { from: 100, to: 102 });
  assert.ok(r.ok, r.reason);
  assert.ok(r.routes.length >= 1);
  for (const rt of r.routes) for (const s of rt.steps) assert.ok(!s.paidFamily, JSON.stringify(s));
  const sg = r.routes.flatMap((rt) => rt.steps).find((s) => s.method === "sg");
  if (sg) assert.ok(sg.pay.gil != null && !sg.pay.currency, "SG pays gil, never Tabs");
});

test("Warp-family edges unusable while homePointSet is not_received, with a reason", () => {
  const r = findRoutes(graph, mkState(), { from: 100, to: 102 });
  const warp = r.excluded.find((x) => x.edgeId === "cast:261");
  assert.ok(warp && /Home Point/.test(warp.why));
  const s = mkState();
  s.homePointSet = 230;
  const r2 = findRoutes(graph, s, { from: 100, to: 230, options: { allowUnverified: true } });
  assert.ok(!r2.excluded.some((x) => x.edgeId === "cast:261"));
});

test("Jugner Forest [S] maw and Mog Garden never appear, even with every toggle on", () => {
  const all = { allowUnverified: true, unityAccolades: true, waypointCurrency: true, gilFares: true, airshipFerry: true };
  const s = mkState();
  for (const [a, b] of [[104, 82], [82, 104]]) {
    const r = findRoutes(graph, s, { from: a, to: b, options: all });
    for (const rt of [...r.routes, ...r.alternatives]) assert.ok(!ids(rt).some((id) => /^maw:(82-104|104-82)$/.test(id)), ids(rt).join(" "));
  }
  assert.equal(findRoutes(graph, s, { from: 230, to: 280, options: all }).ok, false);
});

test("Tavnazian Safehold routes without allowUnverified; access proven by HP/SG", () => {
  const s = mkState();
  const r = findRoutes(graph, s, { from: 230, to: 26 }); // Southern San d'Oria -> Tavnazian Safehold
  assert.ok(r.ok, r.reason);
  assert.ok(r.routes.length > 0);
  assert.ok(r.routes.some((rt) => rt.steps.some((st) => st.to === 26 && st.accessProven)), JSON.stringify(r.routes[0].steps));
  assert.ok(r.routes.every((rt) => rt.unverified.length === 0 || rt.steps.filter((st) => st.to === 26).every((st) => !rt.unverified.includes(st.edgeId))));
  const step = r.routes.flatMap((rt) => rt.steps).find((st) => st.to === 26 && st.accessProven);
  assert.equal(ACCESS_PROVEN_LABEL, "access proven by HP/SG");
  assert.ok(step);
});

test("unknown mission ids are shown as 'can't be checked yet' and are not hidden or treated as met", () => {
  // Hall of Transference (14): mission_completed with id null, no HP/SG in the zone
  const s = mkState();
  const r = findRoutes(graph, s, { from: 230, to: 14 });
  assert.ok(r.ok && r.routes.length > 0, r.reason);
  const into = r.routes.flatMap((rt) => rt.steps).filter((st) => st.to === 14);
  assert.ok(into.length > 0, "route to the zone is shown, not hidden");
  assert.ok(into.every((st) => st.requirementUnchecked && st.requirementsMet === "unknown"), JSON.stringify(into));
  assert.ok(r.routes.every((rt) => rt.steps.some((st) => st.to === 14) ? rt.unverified.length > 0 : true));
  assert.ok(into.every((st) => !st.accessProven));
  assert.equal(UNCHECKED_REQUIREMENT_LABEL, "requirement can't be checked yet");
});

test("job_level any fallback is labelled level-based on spell steps", () => {
  const s = mkState();
  // Port Jeuno is now a short walk from San d'Oria, so use a distant zone reached by a learned teleport.
  const r = findRoutes(graph, s, { from: 230, to: 248, options: { useHomePoints: false, useSurvivalGuides: false } });
  const cast = r.routes.flatMap((rt) => rt.steps).find((st) => st.method === "cast");
  assert.ok(cast, "expected a spell step in a no-HP/SG route");
  assert.equal(cast.levelBased, true);
});

test("string sub-area ids route alongside integer zone ids", () => {
  const sub = [...graph.nodes.keys()].find((k) => typeof k === "string");
  assert.ok(sub, "dataset has a sub-area node");
  const zone = graph.nodes.get(sub).zoneId;
  const r = findRoutes(graph, mkState(), { from: zone, to: sub, options: { allowUnverified: true, airshipFerry: true, gilFares: true } });
  assert.equal(typeof r.ok, "boolean"); // must not throw; reachability depends on the data
});

test("airship is a Paid shortcut by default and primary when airshipFerry is on", () => {
  const s = mkState();
  // San d'Oria (Port, 232) -> Jeuno (Port, 246): an airship edge exists in the data
  const r = findRoutes(graph, s, { from: 232, to: 246, options: { useHomePoints: false, useSurvivalGuides: false } });
  assert.ok(!r.routes.some((rt) => rt.steps.some((x) => x.method === "airship")));
  const r2 = findRoutes(graph, s, { from: 232, to: 246, options: { useHomePoints: false, useSurvivalGuides: false, airshipFerry: true } });
  assert.ok(r2.routes.some((rt) => rt.steps.some((x) => x.method === "airship")) || r2.routes.length === 0);
});

test("data integrity report (non-fatal): dangling node references", (t) => {
  const missing = new Set();
  for (const e of graph.edges) for (const end of [e.from, e.to]) {
    if (end === "*" || (typeof end === "string" && end.startsWith("@"))) continue;
    if (!graph.nodes.has(end)) missing.add(`${e.id}:${end}`);
  }
  for (const m of [...ds.catalog_hp.records, ...ds.catalog_sg.records]) if (!graph.nodes.has(m.zoneId)) missing.add(`${m.id}:${m.zoneId}`);
  t.diagnostic(`dangling refs: ${missing.size}${missing.size ? " " + [...missing].slice(0, 10).join(", ") : ""}`);
  assert.ok(true);
});

test("edges_walk has 379 records in this rebuild", () => {
  assert.equal(ds.edges_walk.records.length, 379);
});

test("14 zones observed in game show as Mounts allowed", () => {
  const observed = ds.nodes.records.filter((n) => n.mountBasis === "ingame_observation");
  assert.equal(observed.length, 14);
  assert.ok(observed.every((n) => n.mount === "allowed" && n.mountObservedAt === "2026-11-28"));
  assert.ok(observed.every((n) => mountObserved(n)));
  const qufim = observed.find((n) => n.id === 126);
  assert.ok(qufim);
  assert.equal(MOUNT_ALLOWED_LABEL, "Mounts allowed");
  assert.equal(MOUNT_OBSERVED_LABEL, "observed in game");
  assert.equal(sourceKindLabel("ingame"), MOUNT_OBSERVED_LABEL);
  assert.equal(sourceKindLabel("square-enix-forums"), "Square Enix forums");
  const r = findRoutes(graph, mkState(), { from: 230, to: 126 });
  assert.ok(r.ok, r.reason);
  const hit = r.routes.flatMap((rt) => rt.steps).find((st) => st.to === 126 && st.mountNote);
  assert.ok(hit, "Qufim Island step should carry a mount note");
  assert.equal(hit.mountNote[0].zoneId, 126);
  assert.equal(hit.mountNote[0].mountBasis, "ingame_observation");
  assert.equal(hit.mountNote[0].mountObservedAt, "2026-11-28");
  const marjami = observed.find((n) => n.id === 266);
  assert.equal(marjami.mount, "allowed");
  assert.equal(mountObserved(marjami), true);
});

test("traversal.mount 'mixed' is accepted and does not crash routing (Marjami Ravine)", () => {
  const mixed = ds.edges_walk.records.filter((e) => e.traversal?.mount === "mixed");
  assert.ok(mixed.length >= 4, mixed.length);
  const mar = mixed.filter((e) => e.from === 266 || e.to === 266);
  assert.equal(mar.length, 4);
  assert.ok(mar.every((e) => traversalMount(e) === "mixed"));
  assert.equal(traversalMount({ traversal: { mount: "not-a-value" } }), "unknown");
  assert.deepEqual(graph.warnings, []);
  // the four Marjami edges are in the graph; findRoutes through a mixed hop must not throw
  assert.ok(mar.every((e) => graph.edges.some((x) => x.id === e.id)));
  assert.doesNotThrow(() => findRoutes(graph, mkState(), { from: 266, to: 272, options: { useHomePoints: false, useSurvivalGuides: false, allowUnverified: true } }));
});

test("Retrace resolves through enums.nationPastZones once a nation is known", () => {
  const s = mkState();
  assert.equal(s.nation.id, 1);  // the fixture character is Bastok
  assert.equal(resolveEndpoint(graph, s, "@nationPast").to, 87);
  assert.equal(resolveEndpoint(graph, s, "@nationPast").why, undefined);
  const none = { ...s, nation: null };
  assert.match(resolveEndpoint(graph, none, "@nationPast").why, /nation not known/);
  // Testchar has not learned Retrace (spell 241), so the edge is unusable even with a nation
  const r = findRoutes(graph, s, { from: 230, to: 87, options: { useHomePoints: false, useSurvivalGuides: false, allowUnverified: true } });
  assert.ok(!(r.routes || []).concat(r.alternatives || []).some((rt) => rt.steps.some((st) => st.edgeId === "cast:241")));
  // If the spell were learned, the destination would resolve, but expansion_installed:wotg is still unknown
  const learned = { ...s, learnedSpells: new Set([...(s.learnedSpells || []), 241]) };
  const r2 = findRoutes(graph, learned, { from: 230, to: 87, options: { useHomePoints: false, useSurvivalGuides: false, allowUnverified: true } });
  const hit = (r2.routes || []).concat(r2.alternatives || []).find((rt) => rt.steps.some((st) => st.edgeId === "cast:241"));
  assert.ok(hit, "Retrace appears once learned (still unverified: expansion_installed is unknown)");
  assert.ok(hit.unverified.length > 0);
  const r3 = findRoutes(graph, learned, { from: 230, to: 87, options: { useHomePoints: false, useSurvivalGuides: false } });
  assert.ok(!(r3.routes || []).some((rt) => rt.steps.some((st) => st.edgeId === "cast:241")), "not wrongly allowed as a verified route");
});

test("waypoint pairRules: Jeuno to Adoulin is 30 KU; a pair with no rule stays unknown", () => {
  const s = { ...mkState(), waypointsAttuned: null };
  const r = findRoutes(graph, s, { from: 245, to: 256, options: { waypointCurrency: true, allowUnverified: true, useHomePoints: false, useSurvivalGuides: false } });
  const wp = (r.routes || []).concat(r.alternatives || []).flatMap((rt) => rt.steps).find((st) => st.method === "waypoint");
  assert.ok(wp, "expected a waypoint step when that toggle is on and unverified is allowed");
  assert.equal(wp.pay?.currency?.kinetic_units, 30);
  // Lower Jeuno (jeuno) to a frontier field: no pairRule
  const r2 = findRoutes(graph, s, { from: 245, to: 267, options: { waypointCurrency: true, allowUnverified: true, useHomePoints: false, useSurvivalGuides: false } });
  const wp2 = (r2.routes || []).concat(r2.alternatives || []).flatMap((rt) => rt.steps).find((st) => st.method === "waypoint");
  if (wp2) assert.equal(wp2.pay.currency.kinetic_units, null);
});

test("Port Jeuno Abyssea NPC: requires maw:abyssea:<id>; Cruor is an unknown amount once opened", () => {
  const s0 = mkState();
  assert.equal(s0.abysseaMaws, null); // field not in the example file yet
  const hidden = findRoutes(graph, s0, { from: 246, to: 104, options: { useHomePoints: false, useSurvivalGuides: false } });
  assert.ok(!(hidden.alternatives || []).flatMap((rt) => rt.steps).some((st) => st.edgeId === "npc:246-104"), "hidden while abysseaOpenedIds is missing");
  const s = { ...s0, abysseaMaws: new Set([217]) };
  const r = findRoutes(graph, s, { from: 246, to: 104, options: { useHomePoints: false, useSurvivalGuides: false } });
  const npc = (r.alternatives || []).flatMap((rt) => rt.steps).find((st) => st.edgeId === "npc:246-104");
  assert.ok(npc, "Horst to Jugner Forest is a Paid shortcut once abyssea 217 is opened");
  assert.equal(npc.pay.currency.cruor, null);
});
