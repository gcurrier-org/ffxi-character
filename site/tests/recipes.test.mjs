// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Recipes page logic (web/js/lib/recipes.js) and the built web/ref/ref.db (read with node:sqlite, read-only; the tests
// that need it skip when it has not been built: python tools/build_refdb.py); the page works offline.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { craftSkills, ownedCounts, haveOf, crystalHave, levelLines, levelText, mainLevel, displayName, matches, matchWhere,
  highlightParts, SORTS, DEFAULT_SORT, haveMaterials, craftCommand, byTab, groupLevel, groupByLevel, UNCONFIRMED_GROUP } from "../web/js/lib/recipes.js";

const DB = fileURLToPath(new URL("../web/ref/ref.db", import.meta.url));
let sqlite = null;
try { sqlite = await import("node:sqlite"); } catch { sqlite = null; }
const NO_DB = !sqlite ? "node:sqlite is not available" : !existsSync(DB) ? "web/ref/ref.db is not built (python tools/build_refdb.py)" : false;

/** The fields of /api/recipes these tests use, read straight from ref.db (see server/refdb.py list_recipes). */
function loadRef() {
  const db = new sqlite.DatabaseSync(DB, { readOnly: true });
  try {
    const tabs = db.prepare("SELECT id, name FROM tabs ORDER BY pos").all().map((t) => ({ id: t.id, en: t.name }));
    const recs = new Map(db.prepare("SELECT id, key, name, variant, tab, tab_from, crystal, group_level FROM recipes ORDER BY id").all()
      .map((r) => [r.id, { key: r.key, name: r.name, variant: r.variant, tab: r.tab, tabFrom: r.tab_from, crystal: r.crystal, groupLevel: r.group_level,
        crafts: [], ingredients: [], unconfirmed: [] }]));
    for (const c of db.prepare("SELECT recipe_id, craft, level FROM recipe_crafts ORDER BY recipe_id, pos").all()) recs.get(c.recipe_id).crafts.push({ craft: c.craft, level: c.level });
    for (const i of db.prepare("SELECT recipe_id, name, qty FROM recipe_ingredients ORDER BY recipe_id, pos").all()) recs.get(i.recipe_id).ingredients.push({ name: i.name, qty: i.qty });
    for (const u of db.prepare("SELECT recipe_id, field, reason, range_lo, range_hi FROM unconfirmed ORDER BY rowid").all())
      recs.get(u.recipe_id).unconfirmed.push({ field: u.field, reason: u.reason, ...(u.range_lo != null ? { range: [u.range_lo, u.range_hi] } : {}) });
    return { tabs, records: [...recs.values()] };
  } finally { db.close(); }
}
const ref = NO_DB ? { tabs: [], records: [] } : loadRef();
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

test("real data: Alchemy 9 against recipes the live character can and cannot make", { skip: NO_DB }, () => {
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

test("haveMaterials: every ingredient and the crystal in the bags; skill does not factor in (0.8.2)", () => {
  const r = { crafts: [{ craft: "Cooking", level: 90 }], unconfirmed: [], crystal: "Fire Crystal", crystalIds: [4096], clusterId: 4104,
    ingredients: [{ name: "A", qty: 2, ids: [1] }] };
  assert.equal(haveMaterials(r, new Map([[1, 2], [4104, 1]])), true, "a cluster counts as 12 crystals; level 90 does not matter");
  assert.equal(haveMaterials(r, new Map([[1, 2], [4096, 1]])), true);
  assert.equal(haveMaterials(r, new Map([[1, 1], [4096, 1]])), false);
  assert.equal(haveMaterials(r, new Map([[1, 2]])), false, "no crystal");
  assert.equal(haveMaterials({ ...r, crafts: [{ craft: "Cooking", level: null }] }, new Map([[1, 2], [4096, 1]])), true);
  assert.equal(haveMaterials({ ...r, ingredients: [{ name: "B", qty: 1, ids: [] }] }, new Map([[4096, 1]])), false, "no item id");
  assert.equal(haveMaterials(r, null), false);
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

test("grouping by level: the default view, levels ascending, names A–Z, unconfirmed last", () => {
  assert.equal(DEFAULT_SORT, "group");
  assert.ok(SORTS.group.grouped && !SORTS.name.grouped);
  const rs = [
    { key: "Zinc", name: "Zinc", tab: "smithing", crafts: [{ craft: "Smithing", level: 5 }] },
    { key: "Axe", name: "Axe", tab: "smithing", crafts: [{ craft: "Smithing", level: 5 }] },
    { key: "Low", name: "Low", tab: "smithing", crafts: [{ craft: "Smithing", level: 1 }] },
    { key: "Odd", name: "Odd", tab: "smithing", crafts: [{ craft: "Smithing", level: null }] },
    { key: "Both", name: "Both", tab: "multi", crafts: [{ craft: "Smithing", level: 3 }, { craft: "Alchemy", level: 40 }] },
    { key: "Half", name: "Half", tab: "multi", crafts: [{ craft: "Smithing", level: 3 }, { craft: "Alchemy", level: null }] },
    { key: "Fire Sphere", name: "Fire Sphere", tab: "special", crafts: [{ craft: "Alchemy", level: 10 }] },
    { key: "Aqua", name: "Aqua", tab: "special", crafts: [] },
  ];
  assert.equal(groupLevel(rs[4]), 40);                      // Multi-Discipline: the highest craft level
  assert.equal(groupLevel(rs[5]), null);                    // any unconfirmed level
  assert.equal(groupLevel(rs[6]), null);                    // Special always
  assert.equal(groupLevel({ ...rs[0], groupLevel: 7 }), 7); // the database's value wins
  const g = groupByLevel(rs);
  assert.deepEqual(g.map((x) => x.label), ["Level 1", "Level 5", "Level 40", UNCONFIRMED_GROUP]);
  assert.deepEqual(g[1].records.map((r) => r.name), ["Axe", "Zinc"]);
  assert.deepEqual(g.at(-1).records.map((r) => r.name), ["Aqua", "Fire Sphere", "Half", "Odd"]);
  assert.deepEqual([...rs].sort(SORTS.group.cmp).map((r) => r.name), ["Low", "Axe", "Zinc", "Both", "Aqua", "Fire Sphere", "Half", "Odd"]);
  assert.deepEqual(groupByLevel([]), []);                   // no empty groups
});

test("real data: grouped tabs from ref.db", { skip: NO_DB }, () => {
  const g = byTab(ref.records, ref.tabs);
  for (const [tab, list] of g) {
    const groups = groupByLevel(list);
    assert.ok(groups.every((x) => x.records.length > 0), tab);
    const lv = groups.map((x) => x.level).filter((x) => x != null);
    assert.deepEqual(lv, [...lv].sort((a, b) => a - b), tab);
    const un = groups.findIndex((x) => x.level == null);
    assert.ok(un === -1 || un === groups.length - 1, tab);
    for (const x of groups) assert.deepEqual(x.records.map(displayName), x.records.map(displayName).sort((a, b) => a.localeCompare(b)), `${tab} ${x.label}`);
  }
  assert.deepEqual(groupByLevel(g.get("special")).map((x) => x.label), [UNCONFIRMED_GROUP]);
  for (const r of g.get("multi")) {
    if (r.crafts.length && r.crafts.every((c) => Number.isInteger(c.level))) assert.equal(groupLevel(r), Math.max(...r.crafts.map((c) => c.level)), r.key);
    else assert.equal(groupLevel(r), null, r.key);
  }
  const jolt = byKey.get("Jolt Counter");
  assert.ok(jolt && groupLevel(jolt) === null);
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

test("ref.db: tabs, no All tab, every record placed, reasons given, spheres under Special", { skip: NO_DB }, () => {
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
    assert.doesNotMatch(src, /\bfetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon|import\(/, f);
    // the only lookups are the site's own read-only endpoints on 127.0.0.1 (relative /api/ paths)
    for (const m of src.matchAll(/fetchJSON\(([^)]*)/g)) assert.match(m[1], /^"\/api\/(recipes|items)/, `${f}: ${m[1]}`);
  }
  assert.doesNotMatch(readFileSync(new URL("../web/js/pages/recipes.js", import.meta.url), "utf8"), /recipes\.json/);
  const html = readFileSync(new URL("../web/recipes.html", import.meta.url), "utf8");
  assert.match(html, /default-src 'self'/);
});
