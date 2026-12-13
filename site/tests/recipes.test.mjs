// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Recipes page logic (web/js/lib/recipes.js) and the shipped ref/recipes.json; the page works offline.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { craftSkills, ownedCounts, haveOf, crystalHave, levelLines, levelText, mainLevel, displayName, matches, matchWhere,
  highlightParts, SORTS, craftableNow, craftCommand, byTab } from "../web/js/lib/recipes.js";

const ref = JSON.parse(readFileSync(new URL("../web/ref/recipes.json", import.meta.url), "utf8"));
const byKey = new Map(ref.records.map((r) => [r.key, r]));
// the live character's crafting skills on 12 Dec 2026 (skills.json, CharacterInfo 0.2.3)
const skillsDoc = { skills: [{ id: 2, name: "Dagger", level: 398 }, { id: 48, name: "Fishing", level: 0 }, { id: 49, name: "Woodworking", level: 1 },
  { id: 50, name: "Smithing", level: 0 }, { id: 51, name: "Goldsmithing", level: 0 }, { id: 52, name: "Clothcraft", level: 0 }, { id: 53, name: "Leathercraft", level: 1 },
  { id: 54, name: "Bonecraft", level: 0 }, { id: 55, name: "Alchemy", level: 9 }, { id: 56, name: "Cooking", level: 10 }, { id: 57, name: "Synergy", level: 0 }] };

test("craftSkills: the eight crafts only", () => {
  const s = craftSkills(skillsDoc);
  assert.deepEqual([...s], [["Woodworking", 1], ["Smithing", 0], ["Goldsmithing", 0], ["Clothcraft", 0], ["Leathercraft", 1], ["Bonecraft", 0], ["Alchemy", 9], ["Cooking", 10]]);
  assert.equal(craftSkills(null), null);
});

test("levelText: skill against level, unconfirmed and no skills file", () => {
  const r = { crafts: [{ craft: "Alchemy", level: 12 }], unconfirmed: [] };
  const s = craftSkills(skillsDoc);
  assert.equal(levelText(levelLines(r, s)[0]), "Alchemy 9 / needs 12");
  assert.equal(levelLines(r, s)[0].state, "short");
  assert.equal(levelLines({ crafts: [{ craft: "Cooking", level: 10 }] }, s)[0].state, "ok");
  assert.equal(levelText(levelLines(r, null)[0]), "Alchemy 12");
  const u = { crafts: [{ craft: "Smithing", level: null }], unconfirmed: [{ field: "level:Smithing", reason: "x", range: [115, 120] }] };
  assert.equal(levelText(levelLines(u, s)[0]), "Smithing 0 / level unconfirmed (115–120 in sources)");
  assert.equal(levelLines(u, s)[0].state, "unknown-level");
});

test("real data: Alchemy 9 against recipes the live character can and cannot make", () => {
  const s = craftSkills(skillsDoc);
  const alch = ref.records.filter((r) => r.tab === "alchemy" && !r.unconfirmed.length);
  const ok = alch.filter((r) => levelLines(r, s).every((l) => l.state === "ok"));
  const short = alch.filter((r) => levelLines(r, s).some((l) => l.state === "short"));
  assert.ok(ok.length > 0 && short.length > 0);
  assert.ok(ok.every((r) => mainLevel(r) <= 9));
  const ink = byKey.get("Black Ink");
  assert.ok(ink && ink.tab === "alchemy");
  assert.match(levelText(levelLines(ink, s)[0]), /^Alchemy 9 \/ needs \d+$/);
});

test("owned counts, candidate ids and clusters", () => {
  const owned = ownedCounts([{ items: [{ id: 4096, count: 5 }, { id: 4104, count: 2 }, { id: 650, count: 3 }] }, { items: [{ id: 650, count: 1 }, { id: 5800 }] }]);
  assert.equal(owned.get(650), 4);
  assert.equal(haveOf([4472, 5800], owned), 1);
  assert.equal(haveOf([1], null), null);
  assert.deepEqual(crystalHave({ crystal: "Fire Crystal", crystalIds: [4096], clusterId: 4104 }, owned), { crystals: 5, clusters: 2, total: 29 });
  // clusters do not count for the superior crystals (Pyre is not what a Fire Cluster breaks into)
  assert.deepEqual(crystalHave({ crystal: "Pyre Crystal", crystalIds: [6506], clusterId: 4104 }, owned), { crystals: 0, clusters: 0, total: 0 });
});

test("craftableNow: off unless every level is met and everything is in the bags", () => {
  const s = craftSkills(skillsDoc);
  const r = { crafts: [{ craft: "Cooking", level: 5 }], unconfirmed: [], crystal: "Fire Crystal", crystalIds: [4096], clusterId: 4104,
    ingredients: [{ name: "A", qty: 2, ids: [1] }] };
  assert.equal(craftableNow(r, s, new Map([[1, 2], [4104, 1]])), true);
  assert.equal(craftableNow(r, s, new Map([[1, 1], [4096, 1]])), false);
  assert.equal(craftableNow(r, s, new Map([[1, 2]])), false);
  assert.equal(craftableNow({ ...r, crafts: [{ craft: "Cooking", level: null }] }, s, new Map([[1, 2], [4096, 1]])), false);
  assert.equal(craftableNow(r, null, new Map()), false);
});

test("search, where it hit, and highlight parts", () => {
  const r = { key: "Sheep Leather 2", name: "Sheep Leather", variant: 2, crystal: "Dark Crystal", ingredients: [{ name: "Sheepskin", qty: 2 }, { name: "Distilled Water", qty: 1 }] };
  assert.equal(displayName(r), "Sheep Leather (recipe 2)");
  assert.ok(matches(r, "distilled") && matches(r, "dark cr") && matches(r, "LEATHER") && !matches(r, "iron"));
  assert.equal(matchWhere(r, "water"), "ingredient: Distilled Water");
  assert.equal(matchWhere(r, "dark"), "crystal: Dark Crystal");
  assert.deepEqual(highlightParts("Black Ink", "ink"), [{ text: "Black ", hit: false }, { text: "Ink", hit: true }]);
  assert.deepEqual(highlightParts("abab", "ab"), [{ text: "ab", hit: true }, { text: "ab", hit: true }]);
  assert.deepEqual(highlightParts("x", ""), [{ text: "x", hit: false }]);
});

test("sorting: by name, by level with unconfirmed last", () => {
  const a = { name: "B", crafts: [{ craft: "Cooking", level: 5 }] }, b = { name: "A", crafts: [{ craft: "Cooking", level: 50 }] }, c = { name: "C", crafts: [] };
  assert.deepEqual([a, b, c].sort(SORTS.name.cmp).map((x) => x.name), ["A", "B", "C"]);
  assert.deepEqual([c, b, a].sort(SORTS["level-asc"].cmp).map((x) => x.name), ["B", "A", "C"]);
  assert.deepEqual([c, a, b].sort(SORTS["level-desc"].cmp).map((x) => x.name), ["A", "B", "C"]);
});

test("craftCommand uses the Craft addon's recipe name", () => {
  assert.equal(craftCommand({ key: "Sheep Leather 2" }), '//craft make "Sheep Leather 2"');
});

test("ref/recipes.json: tabs, no All tab, every record placed, reasons given, spheres under Special", () => {
  assert.deepEqual(ref.tabs.map((t) => t.en), ["Woodworking", "Smithing", "Goldsmithing", "Clothcraft", "Leathercraft", "Bonecraft", "Alchemy", "Cooking", "Multi-Discipline", "Special"]);
  const g = byTab(ref.records, ref.tabs);
  assert.equal([...g.values()].reduce((n, l) => n + l.length, 0), ref.records.length);
  assert.ok(ref.records.every((r) => r.unconfirmed.every((u) => u.reason && u.reason.length > 10)));
  assert.ok(g.get("special").every((r) => / Sphere( \d+)?$/.test(r.key)));
  assert.ok(g.get("multi").every((r) => r.crafts.length > 1 || (r.crafts.length === 0 && r.tabFrom)));
  assert.ok(ref.records.filter((r) => r.crafts.length === 1).every((r) => r.tab === r.crafts[0].craft.toLowerCase()));
});

test("offline: the Recipes page and its library make no online lookups", () => {
  for (const f of ["../web/js/pages/recipes.js", "../web/js/lib/recipes.js"]) {
    const src = readFileSync(new URL(f, import.meta.url), "utf8").replace(/^\s*\/\/.*$/gm, "");
    assert.doesNotMatch(src, /https?:\/\//, f);
    assert.doesNotMatch(src, /\bfetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon/, f);
  }
  const html = readFileSync(new URL("../web/recipes.html", import.meta.url), "utf8");
  assert.match(html, /default-src 'self'/);
});
