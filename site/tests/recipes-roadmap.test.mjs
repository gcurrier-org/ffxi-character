// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Site 0.8.3 Recipes logic (web/js/lib/recipes.js): the ingredient tree (recursion, depth and cycle guard, several
// recipes for one item), the shopping list maths (yields, clusters of 12, bag items used once), the key item check, the
// material source lines, HQ lines and the Craft addon note. Plus the built ref.db when present (skips otherwise).
import test from "node:test";
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { producers, recipeFor, ingredientTree, shoppingList, keyItemStatus, keyItemSet, sourceText, groupSources, hqLines, qualityLabel,
  CRAFT_ADDON_NOTE, CRAFT_DELAY_NOTE, TREE_MAX_DEPTH, EMULATOR_LABEL, CLUSTER_SIZE } from "../web/js/lib/recipes.js";

const ing = (name, qty, id) => ({ name, qty, ids: id == null ? [] : [id] });
const rec = (key, id, crystal, ings, extra = {}) => ({ key, name: key, id, crystal, crystalIds: [{ "Fire Crystal": 4096, "Water Crystal": 4101, "Pyre Crystal": 4238 }[crystal]],
  clusterId: { "Fire Crystal": 4104, "Water Crystal": 4109, "Pyre Crystal": 4104 }[crystal], ingredients: ings, crafts: [{ craft: "Smithing", level: 10 }], unconfirmed: [], ...extra });

// Iron Sword <- Iron Ingot x1 + Bronze Sword; Iron Ingot <- Iron Ore x4 (two recipes: a cheaper one at level 15 and one at 40);
// Distilled Water makes 6; Bronze Sword <- Bronze Ingot x2; Bronze Ingot <- Copper Ore x3 + Tin Ore (makes 1)
const R = [
  rec("Iron Sword", 16536, "Fire Crystal", [ing("Iron Ingot", 1, 651), ing("Bronze Sword", 1, 16535)]),
  rec("Iron Ingot", 651, "Fire Crystal", [ing("Iron Ore", 4, 643)], { crafts: [{ craft: "Smithing", level: 15 }] }),
  rec("Iron Ingot 2", 651, "Fire Crystal", [ing("Iron Ore", 3, 643), ing("Flux", 1, 9000)], { crafts: [{ craft: "Smithing", level: 40 }] }),
  rec("Bronze Sword", 16535, "Fire Crystal", [ing("Bronze Ingot", 2, 649)]),
  rec("Bronze Ingot", 649, "Fire Crystal", [ing("Copper Ore", 3, 640), ing("Tin Ore", 1, 641)]),
  rec("Fish Broth", 5000, "Water Crystal", [ing("Distilled Water", 4, 4509), ing("Mystery", 1, null)]),
  rec("Distilled Water", 4509, "Fire Crystal", [ing("Tahrongi Cactus", 1, 950)], { yield: 6 }),
  // a cycle: A <- B, B <- A
  rec("Loop A", 7001, "Fire Crystal", [ing("Loop B", 1, 7002)]),
  rec("Loop B", 7002, "Fire Crystal", [ing("Loop A", 1, 7001)]),
];
const byItem = producers(R);
const byKey = (k) => R.find((r) => r.key === k);

test("producers: recipes by result id, best (lowest level) first", () => {
  assert.deepEqual(byItem.get(651).map((r) => r.key), ["Iron Ingot", "Iron Ingot 2"]);
  assert.equal(recipeFor(651, byItem, null).key, "Iron Ingot");
  assert.equal(recipeFor(651, byItem, new Map([[651, "Iron Ingot 2"]])).key, "Iron Ingot 2");
  assert.equal(recipeFor(643, byItem, null), null);
});

test("ingredient tree: nested recipes with bag counts, alternatives listed", () => {
  const owned = new Map([[651, 1], [649, 0], [640, 5]]);
  const t = ingredientTree(byKey("Iron Sword"), byItem, { owned });
  assert.equal(t.depth, 0);
  const [iron, bronze] = t.ingredients;
  assert.equal(iron.have, 1);
  assert.deepEqual(iron.alternatives, ["Iron Ingot", "Iron Ingot 2"]);
  assert.equal(iron.recipe.key, "Iron Ingot");
  assert.equal(iron.child.ingredients[0].name, "Iron Ore");
  assert.equal(iron.child.ingredients[0].recipe, null);              // not craftable: a leaf
  assert.equal(bronze.child.ingredients[0].name, "Bronze Ingot");
  assert.equal(bronze.child.ingredients[0].child.ingredients[0].have, 5);
  assert.equal(bronze.child.ingredients[0].child.depth, 2);
  // picking the other recipe changes the subtree
  const t2 = ingredientTree(byKey("Iron Sword"), byItem, { owned, choice: new Map([[651, "Iron Ingot 2"]]) });
  assert.deepEqual(t2.ingredients[0].child.ingredients.map((x) => x.name), ["Iron Ore", "Flux"]);
});

test("ingredient tree: cycle and depth guards", () => {
  const t = ingredientTree(byKey("Loop A"), byItem, {});
  const b = t.ingredients[0];
  assert.equal(b.recipe.key, "Loop B");
  assert.equal(b.child.ingredients[0].name, "Loop A");
  assert.equal(b.child.ingredients[0].cycle, true);                  // Loop A is being made at the top: not expanded again
  assert.equal(b.child.ingredients[0].child, null);
  const shallow = ingredientTree(byKey("Iron Sword"), byItem, { maxDepth: 2 });
  assert.equal(shallow.ingredients[1].child.ingredients[0].depthCut, true);
  assert.equal(shallow.ingredients[1].child.ingredients[0].child, null);
  assert.equal(TREE_MAX_DEPTH, 6);
});

test("shopping list: materials minus bags, crystals with clusters of 12", () => {
  const owned = new Map([[643, 0], [4096, 2], [4104, 1], [651, 1]]);
  const sl = shoppingList(byKey("Iron Ingot"), 20, byItem, { owned });
  assert.equal(sl.synths, 20);
  assert.deepEqual(sl.materials.map((m) => [m.name, m.need, m.fromBags, m.toGet]), [["Iron Ore", 80, 0, 80]]);
  const c = sl.crystals[0];
  // 20 crystals: 2 from bags, then 1 cluster (12), 6 still to get (or 1 cluster)
  assert.deepEqual([c.name, c.need, c.fromBags, c.clusters, c.toGet, c.clustersToGet], ["Fire Crystal", 20, 2, 1, 6, 1]);
  assert.equal(CLUSTER_SIZE, 12);
  // no bags captured: nothing is subtracted
  const none = shoppingList(byKey("Iron Ingot"), 2, byItem, {});
  assert.deepEqual([none.owned, none.materials[0].toGet, none.crystals[0].toGet], [false, 8, 2]);
  // a non-plain crystal never comes from clusters
  const pyre = shoppingList(rec("Hot", 1, "Pyre Crystal", [ing("Iron Ore", 1, 643)]), 3, byItem, { owned: new Map([[4104, 5]]) });
  assert.deepEqual([pyre.crystals[0].clusters, pyre.crystals[0].toGet, pyre.crystals[0].clustersToGet], [0, 3, null]);
});

test("shopping list: whole tree crafts what the bags do not cover, yields round up once per item", () => {
  const owned = new Map([[651, 1], [640, 4]]);
  const sl = shoppingList(byKey("Iron Sword"), 3, byItem, { owned, whole: true });
  // Iron Ingot: need 3, 1 in bags -> 2 synths of Iron Ingot -> 8 Iron Ore
  // Bronze Sword: need 3 -> 3 synths -> 6 Bronze Ingot -> 6 synths -> 18 Copper Ore (4 in bags) + 6 Tin Ore
  const mats = Object.fromEntries(sl.materials.map((m) => [m.name, [m.need, m.fromBags, m.toGet]]));
  assert.deepEqual(mats, { "Iron Ore": [8, 0, 8], "Copper Ore": [18, 4, 14], "Tin Ore": [6, 0, 6] });
  const cr = Object.fromEntries(sl.crafted.map((c) => [c.name, [c.need, c.fromBags, c.synths]]));
  assert.deepEqual(cr, { "Iron Ingot": [3, 1, 2], "Bronze Sword": [3, 0, 3], "Bronze Ingot": [6, 0, 6] });
  // crystals: 3 (sword) + 2 (iron) + 3 (bronze sword) + 6 (bronze ingot) fire crystals
  assert.equal(sl.crystals[0].need, 14);
  // yield: 4 Distilled Water per Fish Broth; 3 broths need 12 water = 2 synths of Distilled Water (makes 6)
  const fb = shoppingList(byKey("Fish Broth"), 3, byItem, { owned: new Map(), whole: true });
  const dw = fb.crafted.find((c) => c.name === "Distilled Water");
  assert.deepEqual([dw.need, dw.synths, dw.makes], [12, 2, 12]);
  assert.deepEqual(fb.materials.map((m) => [m.name, m.need, m.unknown]), [["Tahrongi Cactus", 2, false], ["Mystery", 3, true]]);
  const water = fb.crystals.map((c) => [c.name, c.need]);
  assert.deepEqual(water, [["Water Crystal", 3], ["Fire Crystal", 2]]);
  // a recipe that makes 6: 1 synth of it makes 6
  const dws = shoppingList(byKey("Distilled Water"), 1, byItem, {});
  assert.deepEqual([dws.synths, dws.makes, dws.materials[0].need], [1, 6, 1]);
});

test("shopping list: bag items are used once over the whole list; cycles are bought", () => {
  // the same item used twice: one Iron Ingot in bags covers one use only, and the list has one row for it
  const owned = new Map([[651, 1]]);
  const two = shoppingList(rec("Twin", 1, "Fire Crystal", [ing("Iron Ingot", 1, 651), ing("Iron Ingot B", 1, 651)]), 1, byItem, { owned });
  assert.deepEqual(two.materials.map((m) => [m.need, m.fromBags, m.toGet]), [[2, 1, 1]]);
  const loop = shoppingList(byKey("Loop A"), 1, byItem, { owned: new Map(), whole: true });
  assert.deepEqual(loop.materials.map((m) => m.name), ["Loop A"]);
  assert.match(loop.notes[0], /cycle/);
});

test("key items: have, missing, not captured, unconfirmed", () => {
  const r = { keyItem: { id: 2401, name: "Leather Purification", confirmed: true } };
  assert.equal(keyItemStatus({}, new Set([1])), null);
  assert.equal(keyItemStatus(r, keyItemSet({ keyItemIds: [8, 2401] })).state, "have");
  assert.equal(keyItemStatus(r, keyItemSet({ keyItemIds: [8] })).state, "missing");
  assert.equal(keyItemStatus(r, keyItemSet(null)).state, "unknown");
  assert.equal(keyItemSet({}), null);
  const u = keyItemStatus({ keyItem: { id: 5, name: null, confirmed: false, why: "BG-Wiki lists no key item for this recipe" } }, new Set());
  assert.deepEqual([u.name, u.confirmed, u.why], ["key item 5", false, "BG-Wiki lists no key item for this recipe"]);
});

test("material source lines: shop prices as data, emulator rows grouped apart", () => {
  assert.equal(sourceText({ kind: "vendor", name: "Teerth", zone: "Bastok Markets", position: "H-8", price: 1200, note: "Must have Airship Pass" }),
    "Teerth (Bastok Markets H-8) · 1,200 gil · Must have Airship Pass");
  assert.equal(sourceText({ kind: "guild", name: "Ndego", zone: "Al Zahbi", position: "(-37, 0, -34)", buyMax: 60, hours: [8, 23] }),
    "Ndego (Al Zahbi (-37, 0, -34)) · up to 60 gil · open 8:00–23:00");
  assert.equal(sourceText({ kind: "gather", name: "Mining", zone: "Zeruhn Mines", rarity: "Uncommon" }), "Mining · Zeruhn Mines · Uncommon");
  assert.equal(sourceText({ kind: "drop", name: "Ore Eater", zone: "Gusgen Mines", level: [23, 26], rate: "uncommon", permille: 100 }),
    "Ore Eater (Gusgen Mines) · Lv 23–26 · uncommon · 10%");
  assert.equal(sourceText({ kind: "fish", name: "Fishing", zone: "Port Windurst" }), "Port Windurst");
  assert.equal(sourceText({ kind: "desynth", name: "Iron Sword", quality: "hq1", qty: 2 }), "Iron Sword (HQ1) ×2");
  const g = groupSources([{ kind: "drop", confirmed: false }, { kind: "vendor", confirmed: true }, { kind: "drop", confirmed: true }]);
  assert.deepEqual(g.confirmed.map((x) => [x.kind, x.items.length]), [["vendor", 1], ["drop", 1]]);
  assert.deepEqual(g.emulator.map((x) => x.label), ["Drop"]);
  assert.match(EMULATOR_LABEL, /private-server emulator/);
});

test("HQ lines and the Craft addon note", () => {
  const l = hqLines([{ quality: "hq1", qty: 1, confirmed: true, item: { id: 4532, name: "Soft-boiled Egg" } }, { quality: "hq2", qty: 12, confirmed: false, item: { id: 1, name: "X" } }]);
  assert.deepEqual(l.map((x) => [x.label, x.text, x.confirmed]), [["HQ1", "Soft-boiled Egg ×1", true], ["HQ2", "X ×12", false]]);
  assert.equal(qualityLabel("hq"), "HQ");
  assert.equal(CRAFT_ADDON_NOTE, "Requires the Windower Craft addon.");
  assert.match(CRAFT_DELAY_NOTE, /24 s/);
});

// ---- the built database (python tools/build_refdb.py) ----------------------------------------------------------------
const DB = fileURLToPath(new URL("../web/ref/ref.db", import.meta.url));
let sqlite = null;
try { sqlite = await import("node:sqlite"); } catch { sqlite = null; }
const NO_DB = !sqlite ? "node:sqlite is not available" : !existsSync(DB) ? "web/ref/ref.db is not built" : false;

test("ref.db: schema 3 tables, HQ and desynth rows, sources labelled by origin", { skip: NO_DB }, () => {
  const db = new sqlite.DatabaseSync(DB, { readOnly: true });
  try {
    const meta = Object.fromEntries(db.prepare("SELECT key, value FROM meta").all().map((r) => [r.key, r.value]));
    assert.equal(meta.schema_version, "3");
    const q = (sql) => db.prepare(sql).get();
    assert.ok(q("SELECT COUNT(*) n FROM recipe_results WHERE quality LIKE 'hq%'").n > 1000);
    assert.ok(q("SELECT COUNT(*) n FROM desynth").n > 100);
    assert.equal(q("SELECT COUNT(*) n FROM item_sources WHERE origin = 'landsandboat' AND confirmed = 1").n, 0);
    assert.equal(q("SELECT COUNT(*) n FROM item_sources WHERE origin = 'bg-wiki' AND source_id NOT LIKE 'bg-wiki:%'").n, 0);
    // every ingredient tree built from the real list terminates (depth and cycle guards)
    const recs = db.prepare("SELECT r.key, r.yield, (SELECT item_id FROM recipe_results x WHERE x.recipe_id = r.id AND quality = 'nq' LIMIT 1) id FROM recipes r").all();
    const ings = db.prepare("SELECT r.key, i.qty, (SELECT group_concat(item_id) FROM recipe_ingredient_items x WHERE x.recipe_id = i.recipe_id AND x.pos = i.pos) ids, i.name "
      + "FROM recipe_ingredients i JOIN recipes r ON r.id = i.recipe_id ORDER BY i.recipe_id, i.pos").all();
    const m = new Map(recs.map((r) => [r.key, { key: r.key, name: r.key, id: r.id, yield: r.yield, crystal: "Fire Crystal", ingredients: [], crafts: [], unconfirmed: [] }]));
    for (const x of ings) m.get(x.key).ingredients.push({ name: x.name, qty: x.qty, ids: String(x.ids || "").split(",").filter(Boolean).map(Number) });
    const all = [...m.values()];
    const bi = producers(all);
    let deepest = 0;
    const walk = (n) => { deepest = Math.max(deepest, n.depth); for (const c of n.ingredients) if (c.child) walk(c.child); };
    for (const r of all) { walk(ingredientTree(r, bi, {})); shoppingList(r, 1, bi, { whole: true }); }
    assert.ok(deepest >= 2 && deepest < TREE_MAX_DEPTH, String(deepest));
  } finally { db.close(); }
});
