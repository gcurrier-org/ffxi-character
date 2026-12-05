// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import test from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import { missionsModel, questsModel, missionLabel, questLabel, storylineBase, MISSION_NOTE_IMPLIED } from "../web/js/lib/missions.js";
import { normalizeState, completedFromSections } from "../web/js/lib/state.js";
import { evalPredicate } from "../web/js/routing/engine.js";
import { pickTab, nextTabIndex, withSegment, hashSegments, storageKey } from "../web/js/lib/tabstate.js";
import { registeredMaws } from "../web/js/lib/joins.js";
import { buildGraph, findRoutes } from "../web/js/routing/engine.js";
import { data, ref, json, TRAVEL, SITE } from "./helpers.mjs";

const fx = (f) => json(path.join(SITE, "tests", "fixtures", f));
import { EX } from "./helpers.mjs";
const ex = (f) => json(path.join(EX, f));

// ---------------------------------------------------------------- missions model
test("missions: example file -> one tab per storyline with completed missions, rest under Current only", () => {
  const m = missionsModel(data("missions.json"));
  assert.deepEqual(m.lines.map((l) => l.base), ["san_d_oria", "bastok", "windurst", "rise_of_the_zilart", "treasures_of_aht_urhgan", "wings_of_the_goddess"]);
  assert.deepEqual(m.lines.map((l) => l.rows.length), [0, 12, 0, 7, 13, 11]);
  assert.equal(m.lines.find((l) => l.base === "rise_of_the_zilart").current.text, "Test Zilart Mission 9"); // RoZ current joined to the storyline whose key ends _status_ids (fallback when chapterKey is absent)
  assert.equal(m.lines[0].current.kind, "none");
  assert.deepEqual(m.currentOnly.map((c) => c.key).sort(), ["a_crystalline_prophecy", "a_moogle_kupo_d_etat", "a_shantotto_ascension", "chains_of_promathia", "rhapsodies_of_vana_diel", "seekers_of_adoulin"]);
  // empty completed[] nations still appear as lines; current-none chapters (Assault, Campaign, TVR, …) stay in nothing
  assert.ok(m.lines.some((l) => l.base === "san_d_oria" && l.rows.length === 0) && m.lines.some((l) => l.base === "windurst" && l.rows.length === 0));
  assert.ok(m.nothing.includes("Assault") && m.nothing.includes("The Voracious Resurgence"));
  assert.ok(!m.nothing.includes("San d'Oria") && !m.nothing.includes("Windurst"));
  assert.deepEqual(m.warnings, []);
  assert.equal(m.nation.name, "Bastok");
  assert.match(MISSION_NOTE_IMPLIED, /implied but not listed/);
});

test("missions: null names -> 'Mission #id'; unmapped -> 'unknown mission #id' and never hidden", () => {
  const m = missionsModel(data("missions.json"));
  const bas = m.lines[1].rows;
  assert.equal(bas.find((r) => r.id === 6).label, "Mission #6");        // null name in the fixture
  assert.equal(bas.find((r) => r.id === 7).label, "Test Bastok Mission 7");
  const wotg = m.lines.find((l) => l.base === "wings_of_the_goddess");
  assert.equal(wotg.rows.filter((r) => r.unnamed).length, 11); // WotG ids have no names in the fixture
  assert.equal(wotg.current.text, "unknown mission #17");
  const moogle = m.currentOnly.find((c) => c.key === "a_moogle_kupo_d_etat");
  assert.equal(moogle.text, "unknown mission #6");
  assert.equal(moogle.flagged, true);
  assert.equal(missionLabel(7, null), "Mission #7");
  assert.equal(missionLabel(7, "  "), "Mission #7");
  assert.equal(questLabel(175, null), "Quest #175");
});

test("missions: never derives 'completed up to X' — line without a completed list has only Current", () => {
  const m = missionsModel(data("missions.json"));
  const cop = m.currentOnly.find((c) => c.key === "chains_of_promathia");
  assert.equal(cop.text, "Test CoP Mission 120");
  assert.equal(cop.state, "active");
  assert.ok(!("completed" in cop) && !("rows" in cop));
  assert.ok(m.lines.every((l) => l.base !== "chains_of_promathia"));
});

test("missions: short excerpt in the addon's format (fixture)", () => {
  const m = missionsModel(fx("missions.note-excerpt.json"));
  assert.deepEqual(m.lines.map((l) => [l.base, l.rows.length]), [["san_d_oria", 3], ["wings_of_the_goddess", 2]]);
  assert.equal(m.lines[1].rows.find((r) => r.id === 21).label, "Mission #21");
  assert.deepEqual(m.currentOnly.map((c) => c.key).sort(), ["a_moogle_kupo_d_etat", "rise_of_the_zilart", "seekers_of_adoulin"]); // no completed list for these in the excerpt; unmapped one kept
  const rows = Object.fromEntries(m.currentOnly.map((c) => [c.key, c]));
  assert.equal(rows.a_moogle_kupo_d_etat.text, "unknown mission #8");
  assert.equal(rows.seekers_of_adoulin.text, "Test SoA Mission 12");
});

test("missions: thin partial file (TVR only, completed []) builds without error", () => {
  const m = missionsModel(fx("missions.partial.json"));
  assert.deepEqual(m.lines, []);
  assert.deepEqual(m.currentOnly, []);
  assert.deepEqual(m.nothing, ["The Voracious Resurgence"]);
  assert.equal(m.nation, null);
});

test("missions/quests: tolerant of missing blocks, junk entries and unknown fields", () => {
  assert.equal(missionsModel(null), null);
  assert.equal(missionsModel("x"), null);
  assert.equal(missionsModel([]), null);
  const m = missionsModel({ current: "nope", completed: [null, 5, { storylineKey: "x", count: 0 }, { storylineKey: "y", completed: [{ id: 1 }, { id: "z", name: 4 }, null], extra: 1 }], future: { a: 1 } });
  assert.equal(m.lines.length, 2);
  assert.equal(m.lines[0].base, "x");
  assert.equal(m.lines[0].rows.length, 0);
  assert.equal(m.lines[1].base, "y");
  assert.equal(m.lines[1].rows[0].label, "Mission #1");
  assert.equal(missionsModel({ current: [{ chapterKey: "k", chapter: "K", missionId: 3, name: "N", state: "weird" }] }).currentOnly[0].text, "N");
  assert.equal(missionsModel({ current: [{ chapterKey: "k", state: "active", name: null }] }).currentOnly[0].text, "unknown mission #?");
  assert.equal(questsModel(null), null);
  const q = questsModel({ logs: [null, { key: "k", name: "K", quests: [{ id: 1, name: null, status: "completed" }, { id: 2, name: "B", status: "current" }, { id: 3, status: "odd", extra: 1 }] }, { key: "e", name: "E" }] });
  assert.deepEqual(q.logs[0].rows.map((r) => r.id), [2, 1, 3]);
  assert.deepEqual(q.empty, ["E"]);
  assert.equal(questsModel({}).logs.length, 0);
});

// ---------------------------------------------------------------- quests model
test("quests: example logs -> tabs for non-empty logs; unnamed Jeuno quests are 'Quest #id'; current first", () => {
  const q = questsModel(data("quests.json"));
  assert.deepEqual(q.empty, ["Aht Urhgan", "Abyssea"]);
  assert.equal(q.logs.length, 9);
  const jeuno = q.logs.find((l) => l.key === "jeuno");
  assert.equal(jeuno.rows.find((r) => r.id === 101).label, "Quest #101");
  assert.equal(jeuno.rows.find((r) => r.id === 144).label, "Quest #144");
  assert.equal(jeuno.unnamed, 2);
  assert.equal(jeuno.rows[0].status, "current");
  assert.equal(jeuno.rows.filter((r) => r.status === "current").length, jeuno.currentCount);
  assert.deepEqual(q.warnings, []);
  assert.equal(q.logs.find((l) => l.key === "san_d_oria").rows[0].label, "Test San d'Oria Quest 3");
});

// ---------------------------------------------------------------- routing state: completed quests / missions
test("state: questsCompleted keys come from quests.json (log key + id) and missions.json (storylineKey + id)", () => {
  const s = normalizeState({ missions: data("missions.json"), quests: data("quests.json") });
  assert.ok(s.questsCompleted instanceof Set);
  assert.ok(s.questsCompleted.has("quest_completed:bastok:5"));
  assert.ok(!s.questsCompleted.has("quest_completed:bastok:4")); // quest 4 is current, not completed
  assert.ok(s.questsCompleted.has("mission_completed:bastok:1"));
  assert.ok(s.questsCompleted.has("mission_completed:rise_of_the_zilart_status_ids:0"));
  assert.ok(s.questsCompleted.has("mission_completed:rise_of_the_zilart:0")); // alias without the _status_ids suffix
  assert.equal(storylineBase("rise_of_the_zilart_status_ids"), "rise_of_the_zilart");
});

test("predicates: quest_completed / mission_completed are yes / no / unknown, and null ids stay unknown", () => {
  const s = normalizeState({ missions: data("missions.json"), quests: data("quests.json") });
  const q = (log, id) => evalPredicate({ type: "quest_completed", log, id }, s);
  const m = (log, id) => evalPredicate({ type: "mission_completed", log, id }, s);
  assert.equal(q("bastok", 5), "yes");
  assert.equal(q("bastok", 4), "no"); // log captured, quest not completed
  assert.equal(q("not_a_log", 1), "unknown"); // never captured: unknown, not false
  assert.equal(m("bastok", 1), "yes");
  assert.equal(m("bastok", 5), "no"); // storyline captured, id absent
  assert.equal(m("chains_of_promathia", 120), "unknown"); // no completed list for CoP in the file
  assert.equal(m("treasures_of_aht_urhgan", 0), "yes");
  assert.equal(m("san_d_oria", null), "unknown");
  assert.equal(q("jeuno", null), "unknown");
  // without any captured data everything is unknown
  const none = normalizeState({});
  assert.equal(none.questsCompleted, null);
  assert.equal(evalPredicate({ type: "quest_completed", log: "jeuno", id: 4 }, none), "unknown");
});

test("predicates: a partial manifest status never turns absence into 'no'", () => {
  const s = normalizeState({ missions: data("missions.json"), quests: data("quests.json"), missionsStatus: "partial", questsStatus: "partial" });
  assert.equal(evalPredicate({ type: "quest_completed", log: "bastok", id: 5 }, s), "yes"); // present ids still count
  assert.equal(evalPredicate({ type: "quest_completed", log: "bastok", id: 4 }, s), "unknown");
  assert.equal(evalPredicate({ type: "mission_completed", log: "bastok", id: 5 }, s), "unknown");
  const thin = normalizeState({ missions: fx("missions.partial.json"), missionsStatus: "partial" });
  assert.equal(evalPredicate({ type: "mission_completed", log: "san_d_oria", id: 1 }, thin), "unknown");
  assert.equal(completedFromSections({ missions: fx("missions.partial.json") }).done.size, 0);
});

test("predicates: HP/SG any() wrapper still proves access when the mission id is unknown", () => {
  const s = normalizeState({ missions: data("missions.json"), quests: data("quests.json") });
  s.homePoints = new Set(["hp:64"]);
  const wrapper = { type: "any", of: [{ type: "home_point_registered", id: "hp:64" }, { type: "mission_completed", log: "chains_of_promathia", id: null }] };
  assert.equal(evalPredicate(wrapper, s), "yes");
  s.homePoints = new Set();
  assert.equal(evalPredicate(wrapper, s), "unknown"); // not wrongly allowed, not hidden as 'no'
});

// ---------------------------------------------------------------- tab state helpers
test("tabs: initial tab = hash, then remembered, then first; arrows wrap; hash segments per level", () => {
  const keys = ["a", "b", "c"];
  assert.equal(pickTab(keys, { hashKey: "b", storedKey: "c" }), "b");
  assert.equal(pickTab(keys, { hashKey: "zzz", storedKey: "c" }), "c");
  assert.equal(pickTab(keys, { storedKey: "nope" }), "a");
  assert.equal(pickTab([], {}), null);
  assert.equal(nextTabIndex("ArrowRight", 2, 3), 0);
  assert.equal(nextTabIndex("ArrowLeft", 0, 3), 2);
  assert.equal(nextTabIndex("Home", 2, 3), 0);
  assert.equal(nextTabIndex("End", 0, 3), 2);
  assert.equal(nextTabIndex("x", 0, 3), null);
  assert.deepEqual(hashSegments("#quests/jeuno"), ["quests", "jeuno"]);
  assert.equal(withSegment("#quests/jeuno", 0, "missions"), "#missions");
  assert.equal(withSegment("#missions", 1, "san_d_oria"), "#missions/san_d_oria");
  assert.equal(storageKey("stats", "testchar"), "ffxi.tab.stats.testchar");
  assert.equal(storageKey("missions", "testchar", ["quests"]), "ffxi.tab.missions.testchar.quests");
});

// ---------------------------------------------------------------- maws
const travelDs = () => { const man = json(path.join(TRAVEL, "_manifest.json")); const ds = {}; for (const d of man.datasets) ds[d.file.replace(/\.json$/, "")] = json(path.join(TRAVEL, d.file)); return ds; };


test("maws: past-side openedZoneIds do not open Abyssea maws (Jugner 104 / abyssea 217 stay split)", () => {
  const ds = travelDs();
  const t = data("travel.json");
  assert.ok(t.maws.openedZoneIds.includes(104));
  assert.ok(t.maws.abysseaOpenedIds == null); // addon field not landed yet
  const r = registeredMaws(t.maws, ds.catalog_maw, ref("zones.json"));
  assert.equal(r.rows.length, 19);
  assert.equal(r.abysseaCaptured, false);
  const st = Object.fromEntries(r.rows.map((x) => [x.id, x.state]));
  for (const id of ["maw:101", "maw:110", "maw:119"]) assert.equal(st[id], "yes", id);
  assert.equal(st["maw:104"], "excluded"); // Jugner Forest [S] maw: opened but never routed
  assert.equal(st["maw:106"], "unknown");
  assert.equal(st["maw:abyssea:217"], "unknown", "must not inherit openedZoneIds 104");
  assert.ok(r.rows.filter((x) => x.kind === "abyssea").every((x) => x.state === "unknown"));
  assert.equal(r.opened, 4);
  assert.equal(r.abysseaOpened, 0);
  assert.equal(r.source, "navrouter_import");
  assert.deepEqual(r.orphans, []);
  assert.equal(r.rows.find((x) => x.id === "maw:101").zoneName, "East Ronfaure");
});

test("maws: manual add/remove, abysseaAdd/abysseaRemove, not_received and odd shapes", () => {
  const ds = travelDs();
  const base = { status: "ok", capturedAt: "2000-01-01T00:00:00+00:00", source: "manual",
    openedZoneIds: [101], abysseaOpenedIds: [45],
    manual: { add: [106, 9999], remove: [101], abysseaAdd: [217], abysseaRemove: [45] } };
  const r = registeredMaws(base, ds.catalog_maw, null);
  const st = Object.fromEntries(r.rows.map((x) => [x.id, x.state]));
  assert.equal(st["maw:101"], "unknown");
  assert.equal(st["maw:106"], "yes");
  assert.equal(st["maw:abyssea:45"], "unknown");
  assert.equal(st["maw:abyssea:217"], "yes");
  assert.equal(st["maw:104"], "unknown"); // 217 must not open the past-side Jugner maw
  assert.deepEqual(r.orphans, [9999]);
  assert.deepEqual(r.abysseaOrphans, []);
  const nr = registeredMaws({ status: "not_received", capturedAt: null, source: null, openedZoneIds: null, manual: { add: [], remove: [] } }, ds.catalog_maw, null);
  assert.equal(nr.rows, null);
  assert.equal(nr.status, "not_received");
  assert.equal(registeredMaws(undefined, ds.catalog_maw, null).rows, null);
  // status ok but no openedZoneIds / no abysseaOpenedIds: still a table, everything unknown
  const bare = registeredMaws({ status: "ok", openedZoneIds: null }, ds.catalog_maw, null);
  assert.equal(bare.rows.length, 19);
  assert.ok(bare.rows.every((x) => x.state === "unknown"));
  assert.equal(bare.abysseaCaptured, false);
});

test("maws: engine uses the split sets; Jugner [S] maw is never routed; missing abysseaOpenedIds is unknown", () => {
  const ds = travelDs();
  const g = buildGraph(ds);
  const s = normalizeState({ status: ex("status.json"), travel: ex("travel.json"), keyItems: ex("key_items.json") });
  assert.ok(s.maws.has(101) && s.maws.has(104) && !s.maws.has(106));
  assert.equal(s.abysseaMaws, null);
  const opt = { useHomePoints: false, useSurvivalGuides: false };
  const r = findRoutes(g, s, { from: 101, to: 81, options: opt }); // present -> past needs the registered past-side maw
  assert.ok([...r.routes, ...r.alternatives].some((rt) => rt.steps.some((x) => x.edgeId === "maw:101-81")));
  for (const [a, b] of [[104, 82], [82, 104]]) {
    const rr = findRoutes(g, s, { from: a, to: b, options: { ...opt, allowUnverified: true, airshipFerry: true, gilFares: true } });
    for (const rt of [...rr.routes, ...rr.alternatives]) assert.ok(!rt.steps.some((x) => /^maw:(104-82|82-104)$/.test(x.edgeId)));
  }
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:106" }, s), "unknown");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:101" }, s), "yes");
  // Abyssea ids never resolve through presentZoneId; without abysseaOpenedIds they stay unknown
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:abyssea:217" }, s), "unknown");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:abyssea:45" }, s), "unknown");
  // walk-in Abyssea edges are gated only by main_level 30, not by feature_registered (the destination still has expansion_installed, so the route is unverified)
  const walkEdge = g.edges.find((e) => e.id === "maw:104-217");
  assert.deepEqual(walkEdge.requires, [{ type: "main_level", min: 30 }]);
  assert.ok(!(walkEdge.requires || []).some((q) => q.type === "feature_registered"));
  const walk = findRoutes(g, s, { from: 104, to: 217, options: { ...opt, allowUnverified: true } });
  const step = [...walk.routes, ...walk.alternatives].flatMap((rt) => rt.steps).find((x) => x.edgeId === "maw:104-217");
  assert.ok(step, "walk-in appears once unverified routes are allowed");
  assert.equal(step.requirementsMet, "unknown"); // expansion_installed on the destination, not a missing maw registration
  // Horst requires feature_registered maw:abyssea:<id>, so it is hidden until the list is captured
  const horst = findRoutes(g, s, { from: 246, to: 104, options: opt });
  assert.ok(![...horst.routes, ...horst.alternatives].some((rt) => rt.steps.some((x) => x.edgeId === "npc:246-104")));
});

test("maws: four opened zone ids (101, 104, 110, 119) open only the past-side maws; 217 is not among them", () => {
  const ds = travelDs();
  const block = { status: "ok", source: "navrouter_import", capturedAt: "2000-01-01T12:00:00+00:00", openedZoneIds: [101, 104, 110, 119], manual: { add: [], remove: [] } };
  const r = registeredMaws(block, ds.catalog_maw, ref("zones.json"));
  const opened = r.rows.filter((x) => x.state !== "unknown").map((x) => x.id).sort();
  assert.deepEqual(opened, ["maw:101", "maw:104", "maw:110", "maw:119"]);
  assert.equal(r.rows.find((x) => x.id === "maw:abyssea:217").state, "unknown");
  assert.ok(r.rows.every((x) => ["yes", "excluded", "unknown"].includes(x.state)), "never a 'closed' state");
  assert.equal(r.rows.find((x) => x.id === "maw:104").state, "excluded");
  assert.equal(r.opened, 4);
  const s = normalizeState({ travel: { maws: block } });
  assert.deepEqual([...s.maws].sort((a, b) => a - b), [101, 104, 110, 119]);
  assert.equal(s.abysseaMaws, null);
});

test("maws: once abysseaOpenedIds is present, Horst/Vincent edges and feature_registered use that list only", () => {
  const ds = travelDs();
  const g = buildGraph(ds);
  const travel = { ...data("travel.json"), maws: { ...data("travel.json").maws, abysseaOpenedIds: [217], manual: { add: [], remove: [], abysseaAdd: [], abysseaRemove: [] } } };
  const s = normalizeState({ status: ex("status.json"), travel, keyItems: ex("key_items.json") });
  assert.deepEqual([...s.abysseaMaws], [217]);
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:abyssea:217" }, s), "yes");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:abyssea:45" }, s), "unknown");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:104" }, s), "yes"); // past-side still from openedZoneIds
  const r = registeredMaws(travel.maws, ds.catalog_maw, ref("zones.json"));
  assert.equal(r.rows.find((x) => x.id === "maw:abyssea:217").state, "yes");
  assert.equal(r.rows.find((x) => x.id === "maw:104").state, "excluded");
  const opt = { useHomePoints: false, useSurvivalGuides: false };
  const horst = findRoutes(g, s, { from: 246, to: 104, options: opt });
  const step = [...horst.routes, ...horst.alternatives].flatMap((rt) => rt.steps).find((x) => x.edgeId === "npc:246-104");
  assert.ok(step, "Horst to Jugner Forest is a Paid shortcut once the Abyssea maw is opened");
  assert.equal(step.pay.currency.cruor, null);
});

test("missions: chapterKey on completed[] is preferred for join and routing keys; storylineKey still works", () => {
  const doc = {
    current: [{ chapterKey: "rise_of_the_zilart", chapter: "Rise of the Zilart", missionId: 31, name: "Test Zilart Mission 31", state: "active", note: "" }],
    completed: [{ chapterKey: "rise_of_the_zilart", storylineKey: "rise_of_the_zilart_status_ids", storyline: "Rise of the Zilart (status ids)", count: 1, completed: [{ id: 0, name: "Test Zilart Mission 0" }] }],
  };
  const m = missionsModel(doc);
  assert.equal(m.lines.length, 1);
  assert.equal(m.lines[0].base, "rise_of_the_zilart");
  assert.equal(m.lines[0].current.text, "Test Zilart Mission 31");
  const s = normalizeState({ missions: doc });
  assert.ok(s.questsCompleted.has("mission_completed:rise_of_the_zilart:0"));
  assert.ok(s.questsCompleted.has("mission_completed:rise_of_the_zilart_status_ids:0"));
  assert.equal(evalPredicate({ type: "mission_completed", log: "rise_of_the_zilart", id: 0 }, s), "yes");
});

test("missions: example uses chapterKey; San d'Oria and Windurst appear empty; suffix-strip is only a fallback", () => {
  const doc = ex("missions.json");
  const m = missionsModel(doc);
  assert.ok(doc.completed.every((s) => typeof s.chapterKey === "string" && s.chapterKey));
  assert.deepEqual(m.lines.filter((l) => l.rows.length === 0).map((l) => l.base), ["san_d_oria", "windurst"]);
  const roz = m.lines.find((l) => l.base === "rise_of_the_zilart");
  assert.equal(roz.chapterKey, "rise_of_the_zilart");
  assert.equal(roz.storylineKey, "rise_of_the_zilart_status_ids");
  assert.equal(roz.current.text, "Test Zilart Mission 9");
  const st = normalizeState({ missions: doc });
  assert.ok(st.questsCompleted.has("mission_completed:rise_of_the_zilart:0"));
  // older files without chapterKey still join via suffix-stripping
  assert.equal(storylineBase("rise_of_the_zilart_status_ids"), "rise_of_the_zilart");
  const old = missionsModel({
    current: [{ chapterKey: "rise_of_the_zilart", chapter: "Rise of the Zilart", missionId: 31, name: "Test Zilart Mission 31", state: "active" }],
    completed: [{ storylineKey: "rise_of_the_zilart_status_ids", storyline: "Rise of the Zilart (status ids)", count: 1, completed: [{ id: 0, name: "Test Zilart Mission 0" }] }],
  });
  assert.equal(old.lines[0].base, "rise_of_the_zilart");
  assert.equal(old.lines[0].chapterKey, null);
  assert.equal(old.lines[0].current.text, "Test Zilart Mission 31");
});

test("maws: abysseaOpenedIds null (example shape) leaves every Abyssea maw unknown", () => {
  const t = ex("travel.json");
  assert.equal(t.maws.abysseaOpenedIds, null);
  assert.deepEqual(t.maws.manual.abysseaAdd, []);
  assert.deepEqual(t.maws.manual.abysseaRemove, []);
  const s = normalizeState({ travel: t });
  assert.equal(s.abysseaMaws, null);
  assert.ok(s.maws && s.maws.has(104));
  const r = registeredMaws(t.maws, json(path.join(TRAVEL, "catalog_maw.json")), ref("zones.json"));
  assert.equal(r.abysseaCaptured, false);
  assert.equal(r.abysseaListed, true);
  assert.ok(r.abyssRows.every((row) => row.state === "unknown"));
  assert.equal(r.abyssRows.find((row) => row.id === "maw:abyssea:217").state, "unknown");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:abyssea:217" }, s), "unknown");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:104" }, s), "yes");
});

test("maws: opened is (abysseaOpenedIds ∪ abysseaAdd) − abysseaRemove; past side uses the same shape", () => {
  const maws = {
    status: "ok",
    openedZoneIds: [104, 105],
    abysseaOpenedIds: [217, 45],
    manual: { add: [110], remove: [105], abysseaAdd: [15], abysseaRemove: [217] },
  };
  const s = normalizeState({ travel: { maws } });
  assert.deepEqual([...s.maws].sort((a, b) => a - b), [104, 110]);
  assert.deepEqual([...s.abysseaMaws].sort((a, b) => a - b), [15, 45]);
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:abyssea:217" }, s), "unknown"); // removed: not listed, never closed
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:abyssea:15" }, s), "yes");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:abyssea:45" }, s), "yes");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:105" }, s), "unknown");
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:110" }, s), "yes");
  // null list: manual arrays are ignored and everything stays unknown
  const missing = normalizeState({ travel: { maws: { status: "ok", openedZoneIds: [104], abysseaOpenedIds: null, manual: { add: [], remove: [], abysseaAdd: [217], abysseaRemove: [] } } } });
  assert.equal(missing.abysseaMaws, null);
  assert.equal(evalPredicate({ type: "feature_registered", kind: "maw", id: "maw:abyssea:217" }, missing), "unknown");
});

// ---------------------------------------------------------------- CharacterInfo 0.2.2 data (derived missions, job point guard, visited zones)
test("0.2.2 missions: derived lines show their completed list and note; not_captured says so and is never 'whole'", () => {
  const doc = fx("missions.derived-0.2.2.json");
  const m = missionsModel(doc);
  const by = Object.fromEntries(m.lines.map((l) => [l.base, l]));
  assert.deepEqual(m.warnings, []);
  assert.equal(by.chains_of_promathia.rows.length, 3);
  assert.equal(by.chains_of_promathia.source, "derived-from-current");
  assert.match(by.chains_of_promathia.note, /Road Forks/);
  assert.equal(by.chains_of_promathia.current.text, "Test CoP Mission 330");
  assert.equal(by.a_crystalline_prophecy.note, "");
  assert.equal(by.the_voracious_resurgence.source, "not_captured");
  assert.equal(by.the_voracious_resurgence.rows.length, 0);
  assert.match(by.the_voracious_resurgence.note, /not derived/);
  assert.equal(m.currentOnly.length, 0, "derived lines are no longer current-only");
});

test("0.2.2 missions: routing treats absent missions as 'not completed' only for lists that are whole", () => {
  const doc = fx("missions.derived-0.2.2.json");
  const c = completedFromSections({ missions: doc, missionsStatus: "ok" });
  const has = (k) => c.captured.has("mission_completed:" + k);
  assert.ok(has("san_d_oria") && has("a_crystalline_prophecy") && has("seekers_of_adoulin"), "bitfield, plain derived and 999 lists are whole");
  assert.ok(!has("chains_of_promathia"), "derived list with a branch caveat is not whole");
  assert.ok(!has("the_voracious_resurgence"), "not_captured is not whole");
  assert.ok(c.done.has("mission_completed:chains_of_promathia:200"), "what is listed still counts as done");
  const s = normalizeState({ missions: doc, missionsStatus: "ok" });
  const pred = (k, id) => evalPredicate({ type: "mission_completed", log: k, id }, s);
  assert.equal(pred("a_crystalline_prophecy", 1), "yes");
  assert.equal(pred("a_crystalline_prophecy", 5), "no");
  assert.equal(pred("chains_of_promathia", 200), "yes");
  assert.equal(pred("chains_of_promathia", 340), "unknown");
  assert.equal(pred("the_voracious_resurgence", 3), "unknown");
});

test("0.2.2 travel: visitedZones with real zoneIds drive zone_visited; not_received stays unknown", () => {
  const ok = normalizeState({ travel: { visitedZones: fx("travel.visited-zones-0.2.2.json") } });
  assert.deepEqual([...ok.visitedZones].sort(), [0, 1, 2, 3]);
  assert.equal(evalPredicate({ type: "zone_visited", id: 2 }, ok), "yes");
  assert.equal(evalPredicate({ type: "zone_visited", id: 50 }, ok), "no");
  const nr = normalizeState({ travel: { visitedZones: { status: "not_received", zoneIds: null, raw: null } } });
  assert.equal(nr.visitedZones, null);
  assert.equal(evalPredicate({ type: "zone_visited", id: 2 }, nr), "unknown");
});
