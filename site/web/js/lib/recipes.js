// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Recipes page logic (no DOM): skills, owned counts, level status, search, sorting, the "Have materials" check, and the
// tolerance tiers, success and HQ estimates, rank caps and skill-up list (0.8.2). The crafting numbers are those of
// tools/craft_rules.json (credits there and in ref.db); tests/recipes.test.mjs checks that both carry the same numbers.
// Recipes come from the site's own server (/api/recipes, read from web/ref/ref.db built by tools/build_refdb.py); nothing here goes online.

export const CRAFTS = ["Woodworking", "Smithing", "Goldsmithing", "Clothcraft", "Leathercraft", "Bonecraft", "Alchemy", "Cooking"];
export const CLUSTER_SIZE = 12;   // a cluster breaks into 12 crystals of its element (res: Fire Cluster ... Dark Cluster)

/** skills.json -> Map craft name -> level (crafting skills only; null when the file is missing). */
export function craftSkills(skillsDoc) {
  if (!skillsDoc || !Array.isArray(skillsDoc.skills)) return null;
  const m = new Map();
  for (const s of skillsDoc.skills) if (CRAFTS.includes(s.name)) m.set(s.name, Number.isFinite(s.level) ? s.level : null);
  return m;
}

/** bag documents -> Map item id -> count over every bag captured. */
export function ownedCounts(bagDocs) {
  const m = new Map();
  for (const b of bagDocs || []) for (const it of b?.items || []) m.set(it.id, (m.get(it.id) || 0) + (it.count ?? 1));
  return m;
}

/** How many of an ingredient (any of its candidate ids) the character holds. */
export function haveOf(ids, owned) {
  if (!owned) return null;
  return (ids || []).reduce((n, id) => n + (owned.get(id) || 0), 0);
}

/** Crystals held for a recipe: crystals of the exact kind, plus clusters of the element counted as 12 each. */
export function crystalHave(r, owned) {
  if (!owned) return null;
  const crystals = haveOf(r.crystalIds, owned);
  const clusters = r.clusterId != null && isPlainCrystal(r.crystal) ? owned.get(r.clusterId) || 0 : 0;
  return { crystals, clusters, total: crystals + clusters * CLUSTER_SIZE };
}

// clusters break into the plain crystals only (Fire Cluster -> Fire Crystal), not into Pyre, Geo and the like
const PLAIN = new Set(["Fire Crystal", "Ice Crystal", "Wind Crystal", "Earth Crystal", "Lightng. Crystal", "Lightning Crystal", "Water Crystal", "Light Crystal", "Dark Crystal"]);
export function isPlainCrystal(name) { return PLAIN.has(name); }

/**
 * One line per craft: { craft, level, skill, state } where state is
 *  "ok" (skill >= level), "short" (skill < level), "unknown-level" (no confirmed level), "unknown-skill" (no skills file).
 */
export function levelLines(r, skills) {
  return (r.crafts || []).map((c) => {
    const skill = skills ? (skills.get(c.craft) ?? 0) : null;
    const level = Number.isInteger(c.level) ? c.level : null;
    const state = level == null ? "unknown-level" : skill == null ? "unknown-skill" : skill >= level ? "ok" : "short";
    const range = (r.unconfirmed || []).find((u) => u.field === `level:${c.craft}` && Array.isArray(u.range))?.range || null;
    return { craft: c.craft, level, skill, state, range };
  });
}

/** "Alchemy 9 / needs 12", "Alchemy 9 / level unconfirmed (115–120 in sources)", "needs 12" without a skills file. */
export function levelText(line) {
  const have = line.skill == null ? "" : `${line.craft} ${line.skill} / `;
  const head = line.skill == null ? `${line.craft} ` : have;
  if (line.level == null) return `${head}level unconfirmed${line.range ? ` (${line.range[0]}–${line.range[1]} in sources)` : ""}`;
  return line.skill == null ? `${line.craft} ${line.level}` : `${have}needs ${line.level}`;
}

/** Main craft level for sorting (null when unconfirmed). */
export function mainLevel(r) {
  const c = (r.crafts || [])[0];
  return c && Number.isInteger(c.level) ? c.level : null;
}

export function displayName(r) {
  return r.variant ? `${r.name} (recipe ${r.variant})` : r.name;
}

/** Search text: recipe name and key, ingredients, crystal. */
export function matches(r, q) {
  if (!q) return true;
  const t = q.toLowerCase();
  if (r.key.toLowerCase().includes(t) || r.name.toLowerCase().includes(t) || r.crystal.toLowerCase().includes(t)) return true;
  return (r.ingredients || []).some((i) => i.name.toLowerCase().includes(t));
}

/** Where the search hit, for the results list: "recipe", "crystal", or the first matching ingredient name. */
export function matchWhere(r, q) {
  const t = q.toLowerCase();
  if (r.key.toLowerCase().includes(t) || r.name.toLowerCase().includes(t)) return "recipe";
  const ing = (r.ingredients || []).find((i) => i.name.toLowerCase().includes(t));
  if (ing) return `ingredient: ${ing.name}`;
  if (r.crystal.toLowerCase().includes(t)) return `crystal: ${r.crystal}`;
  return "";
}

/** Split text around every case-insensitive hit: [{text, hit}] (for <mark>). */
export function highlightParts(text, q) {
  const s = String(text ?? "");
  if (!q) return [{ text: s, hit: false }];
  const lo = s.toLowerCase(), t = q.toLowerCase();
  const out = [];
  let i = 0;
  for (;;) {
    const j = lo.indexOf(t, i);
    if (j < 0) break;
    if (j > i) out.push({ text: s.slice(i, j), hit: false });
    out.push({ text: s.slice(j, j + t.length), hit: true });
    i = j + t.length;
  }
  if (i < s.length || !out.length) out.push({ text: s.slice(i), hit: false });
  return out;
}

/** The level a recipe is grouped under: its tab craft's level, the highest craft level for Multi-Discipline; null when any
 *  level is unconfirmed and for Special (those go in the "Unconfirmed level" group at the end). */
export function groupLevel(r) {
  if (r.groupLevel !== undefined) return r.groupLevel;
  const cs = r.crafts || [];
  if (r.tab === "special" || !cs.length || cs.some((c) => !Number.isInteger(c.level))) return null;
  return r.tab === "multi" ? Math.max(...cs.map((c) => c.level)) : cs[0].level;
}

export const UNCONFIRMED_GROUP = "Unconfirmed level";
/** Groups for the grouped view: [{ level, label, records }] by level, ascending, names A–Z inside; unconfirmed last. */
export function groupByLevel(records) {
  const m = new Map();
  for (const r of records) {
    const g = groupLevel(r);
    if (!m.has(g)) m.set(g, []);
    m.get(g).push(r);
  }
  const byName = (a, b) => displayName(a).localeCompare(displayName(b));
  return [...m.entries()]
    .sort(([a], [b]) => (a == null) - (b == null) || (a ?? 0) - (b ?? 0))
    .map(([level, recs]) => ({ level, label: level == null ? UNCONFIRMED_GROUP : `Level ${level}`, records: recs.sort(byName) }));
}

export const DEFAULT_SORT = "group";
export const SORTS = {
  "group": { label: "Grouped by level", grouped: true, cmp: (a, b) => grpCmp(a, b) },
  "name": { label: "Name A–Z", cmp: (a, b) => displayName(a).localeCompare(displayName(b)) },
  "level-asc": { label: "Level, low first", cmp: (a, b) => lvlCmp(a, b, 1) },
  "level-desc": { label: "Level, high first", cmp: (a, b) => lvlCmp(a, b, -1) },
};
function grpCmp(a, b) {
  const x = groupLevel(a), y = groupLevel(b);
  if (x == null || y == null) return (x == null) - (y == null) || displayName(a).localeCompare(displayName(b));
  return x - y || displayName(a).localeCompare(displayName(b));
}
function lvlCmp(a, b, dir) {
  const x = mainLevel(a), y = mainLevel(b);
  if (x == null && y == null) return displayName(a).localeCompare(displayName(b));
  if (x == null) return 1;            // unconfirmed levels go last either way
  if (y == null) return -1;
  return (x - y) * dir || displayName(a).localeCompare(displayName(b));
}

/**
 * Have materials: every ingredient held in the needed number and the crystal held (clusters count as 12 of their plain
 * crystal). Skill does not factor in (see assess() for that). Needs the bags; otherwise false.
 */
export function haveMaterials(r, owned) {
  if (!owned) return false;
  if ((r.ingredients || []).some((i) => !i.ids?.length || haveOf(i.ids, owned) < i.qty)) return false;
  const c = crystalHave(r, owned);
  return !!c && c.total >= 1;
}

// ---- tolerance (0.8.2) -------------------------------------------------------------------------------------------
// d = recipe level - unenhanced skill (skills.json). Sources: BG-Wiki Category:Craft; Square Enix forum, May 14 2015
// version update (skill-ups while the skill is at most 10 above the recipe level).
export const TIERS = [
  { id: "easy", from: -Infinity, to: -11, label: "Easy", skillups: "No skill-ups." },
  { id: "capped", from: -10, to: 0, label: "Capped skill-up", skillups: "Skill-ups at a lower rate." },
  { id: "skillup", from: 1, to: 5, label: "Skill-up range", skillups: "Skill-ups possible, also on a break." },
  { id: "risky", from: 6, to: 9, label: "Risky", skillups: "Skill-ups on success only." },
  { id: "toofar", from: 10, to: 27, label: "Too far", skillups: "Skill-ups unlikely." },
  { id: "cant", from: 28, to: Infinity, label: "Can't attempt", skillups: "" },
];
export const SUCCESS_BASE = 95;           // % at or above the recipe level (estimate)
export const SUCCESS_PER_LEVEL = 10;      // % less per level below (BG-Wiki)
export const SKILLUP_LIMIT_ABOVE = 10;    // skill at most 10 above the recipe level (official, May 2015; BG-Wiki says 11)
export const BREAK_SKILLUP_WITHIN = 5;
export const MAX_GAP = 27;                // every craft within 27 levels of the recipe
export const SKILLUP_RANGE = [-SKILLUP_LIMIT_ABOVE, BREAK_SKILLUP_WITHIN];   // the "In skill-up range" view
export const HQ_TIERS = [
  { from: -Infinity, to: -1, tier: null, label: "no HQ" },
  { from: 0, to: 10, tier: 0, label: "HQ ~1–3% (HQ1)" },
  { from: 11, to: 30, tier: 1, label: "HQ ~5–7% (up to HQ2)" },
  { from: 31, to: 50, tier: 2, label: "HQ ~25% (up to HQ3)" },
  { from: 51, to: Infinity, tier: 3, label: "HQ ~50% (up to HQ3)" },
];
// Synthesis image support shifts only the success and HQ estimates (BlueGartr 57123: regular +1; BG-Wiki: advanced +3).
export const SUPPORT = {
  none: { label: "None", bonus: 0 },
  regular: { label: "Regular +1", bonus: 1 },
  advanced: { label: "Advanced +3", bonus: 3 },
};
export const DEFAULT_SUPPORT = "none";
export function supportBonus(id) { return (SUPPORT[id] || SUPPORT[DEFAULT_SUPPORT]).bonus; }
// res/synth_ranks.lua names; caps from BG-Wiki (rank test available 2 below the cap)
export const RANKS = ["Amateur", "Recruit", "Initiate", "Novice", "Apprentice", "Journeyman", "Craftsman", "Artisan", "Adept", "Veteran", "Expert"]
  .map((name, id) => ({ id, name, cap: (id + 1) * 10 }));
export const RANK_TEST_BEFORE_CAP = 2;
export const UNCONFIRMED_NOTE = "Estimate from BG-Wiki. Retail values at 1–3 levels below are unconfirmed; LandSandBoat is gentler (90/85/80%).";
export const CRAFT_DELAY_NOTE = "Craft addon waits 24 s between synths by default (minimum 11): //craft delay N. It resets to 24 when the addon reloads.";

export function tierOf(d) {
  if (!Number.isFinite(d)) return null;
  return TIERS.find((t) => d >= t.from && d <= t.to) || null;
}

/** Success estimate for one craft from the enhanced gap (level - skill - support): 95% at or above, -10% per level, 0 from 10. */
export function successOf(dEff) {
  if (!Number.isFinite(dEff)) return null;
  return dEff <= 0 ? SUCCESS_BASE : Math.max(0, SUCCESS_BASE - SUCCESS_PER_LEVEL * dEff);
}

/** HQ tier from total skill minus level (support included), lowest craft. */
export function hqOf(over) {
  if (!Number.isFinite(over)) return null;
  return HQ_TIERS.find((t) => over >= t.from && over <= t.to) || null;
}

/** skills.json -> Map craft name -> { level, rank, rankName, cap, testFrom, capped }. Rank fields are null when the
 *  file has none (addon 0.2.3 and older, or 0x062 not yet seen). capped: the packet's Capped flag, or skill at the cap. */
export function craftInfo(skillsDoc) {
  if (!skillsDoc || !Array.isArray(skillsDoc.skills)) return null;
  const m = new Map();
  for (const s of skillsDoc.skills) {
    if (!CRAFTS.includes(s.name)) continue;
    const level = Number.isFinite(s.level) ? s.level : null;
    const rk = Number.isInteger(s.rank) ? RANKS[s.rank] || null : null;
    const rankName = rk ? (typeof s.rankName === "string" && s.rankName ? s.rankName : rk.name) : null;
    const cap = rk ? rk.cap : null;
    const capped = rk ? s.capped === true || (level != null && level >= cap) : false;
    m.set(s.name, { level, rank: rk ? rk.id : null, rankName, cap, testFrom: cap != null ? cap - RANK_TEST_BEFORE_CAP : null, capped });
  }
  return m;
}

/** "Skill-ups stop at 20 until the rank test (available from 18)" */
export function cappedText(info) {
  return `Skill-ups stop at ${info.cap} until the rank test (available from ${info.testFrom})`;
}

/**
 * Tolerance for one recipe. skills: Map craft -> level (craftSkills); info: craftInfo() or null; support: SUPPORT id.
 * -> null without a skills file; else { lines:[{craft, level, skill, d, tier, capped, info, success}], complete,
 *    cantAttempt, success, hq, unconfirmedRange, skillupCrafts }
 * Tier and skill-ups use the unenhanced skill; support shifts only success and HQ. Break rates add up over the crafts,
 * HQ follows the lowest craft, every craft must be within 27 levels. A capped craft has no skill-up tier.
 */
export function assess(r, skills, info, support = DEFAULT_SUPPORT) {
  if (!skills) return null;
  const bonus = supportBonus(support);
  const lines = (r.crafts || []).map((c) => {
    const level = Number.isInteger(c.level) ? c.level : null;
    const skill = skills.get(c.craft) ?? 0;
    const ci = info?.get(c.craft) || null;
    const d = level == null ? null : level - skill;
    const capped = !!ci?.capped;
    const tier = d == null ? null : tierOf(d);
    const success = d == null || d > MAX_GAP ? null : successOf(d - bonus);
    return { craft: c.craft, level, skill, d, tier, capped, info: ci, success, skillup: !capped && d != null && d >= SKILLUP_RANGE[0] && d <= SKILLUP_RANGE[1] };
  });
  const complete = lines.length > 0 && lines.every((l) => l.d != null);
  const cantAttempt = lines.some((l) => l.d != null && l.d > MAX_GAP);
  let success = null, hq = null;
  if (complete && !cantAttempt) {
    success = Math.max(0, 100 - lines.reduce((n, l) => n + (100 - l.success), 0));
    hq = hqOf(Math.min(...lines.map((l) => l.skill + bonus - l.level)));
  }
  const unconfirmedRange = complete && !cantAttempt && lines.some((l) => { const e = l.d - bonus; return e >= 1 && e <= 3; });
  return { lines, complete, cantAttempt, success, hq, unconfirmedRange, skillupCrafts: lines.filter((l) => l.skillup).map((l) => l.craft) };
}

/** Plain status text for a craft line's tier: "Skill-up range", "Rank cap", "Can't attempt", ... (null when unknown). */
export function tierLabel(line) {
  if (line.d == null) return null;
  if (line.tier?.id === "cant") return line.tier.label;
  if (line.capped) return "Rank cap";
  return line.tier?.label ?? null;
}

/** Badge text for the list: "~75%", "Can't attempt" or null. */
export function successText(a) {
  if (!a || !a.complete) return null;
  if (a.cantAttempt) return "Can't attempt";
  return `~${a.success}%`;
}

/**
 * Skill-up band for the "In skill-up range" view on a tab: 1 when the tab's craft (any craft on Multi-Discipline) is
 * +1..+5 above the skill, 2 when -10..0, 0 otherwise. Capped crafts (rank cap) never count.
 */
export function skillupBand(r, a, tab) {
  if (!a || !a.complete || a.cantAttempt) return 0;
  const lines = a.lines.filter((l) => l.skillup && (tab === "multi" || l.craft.toLowerCase() === tab));
  if (!lines.length) return 0;
  return lines.some((l) => l.d >= 1) ? 1 : 2;
}

/** The skill-up list for a tab: band 1 first, recipes with materials first inside a band, then level and name. */
export function skillupList(records, tab, assessOf, hasMats) {
  const rows = [];
  for (const r of records) {
    const band = skillupBand(r, assessOf(r), tab);
    if (band) rows.push({ r, band, mats: hasMats(r) ? 0 : 1 });
  }
  rows.sort((x, y) => x.band - y.band || x.mats - y.mats || (groupLevel(x.r) ?? 0) - (groupLevel(y.r) ?? 0)
    || displayName(x.r).localeCompare(displayName(y.r)));
  return rows;
}

/** //craft make "<name>" for the Craft addon (its recipe name, with any " 2" variant suffix). */
export function craftCommand(r) {
  return `//craft make "${r.key}"`;
}

/** Records grouped by tab id, in the dataset's tab order. */
export function byTab(records, tabs) {
  const m = new Map(tabs.map((t) => [t.id, []]));
  for (const r of records) (m.get(r.tab) || m.set(r.tab, []).get(r.tab)).push(r);
  return m;
}

// ---- site 0.8.3: Craft addon note, key items, ingredient tree, shopping list, material sources, HQ and desynthesis --

/** Shown next to //craft make: the command is the Windower Craft addon's. */
export const CRAFT_ADDON_NOTE = "Requires the Windower Craft addon.";
export const TREE_MAX_DEPTH = 6;          // sub-recipe levels the tree and the shopping list follow
export const EMULATOR_LABEL = "LandSandBoat (private-server emulator data)";

/** Key item a recipe needs against the character's key items (keyItemIds from key_items.json; null = not captured).
 *  -> null (none needed) or { id, name, state: "have" | "missing" | "unknown", confirmed, why } */
export function keyItemStatus(r, keyItems) {
  const k = r?.keyItem;
  if (!k) return null;
  const state = !keyItems ? "unknown" : keyItems.has(k.id) ? "have" : "missing";
  return { id: k.id, name: k.name || `key item ${k.id}`, state, confirmed: k.confirmed !== false, why: k.why || null };
}

/** key_items.json -> Set of key item ids, or null when it is missing or has no list. */
export function keyItemSet(doc) {
  return Array.isArray(doc?.keyItemIds) ? new Set(doc.keyItemIds) : null;
}

function resultIds(r) {
  return r.id != null ? [r.id] : r.ids || [];
}

/** item id -> recipes that make it (by their NQ result), best first: every level confirmed, then the lowest level,
 *  then fewer ingredients, then name. A result name res does not settle (several ids) is left out. */
export function producers(records) {
  const m = new Map();
  for (const r of records || []) {
    if (r.id == null) continue;
    (m.get(r.id) || m.set(r.id, []).get(r.id)).push(r);
  }
  const lvl = (r) => (r.crafts || []).reduce((a, c) => Math.max(a, Number.isInteger(c.level) ? c.level : 999), (r.crafts || []).length ? 0 : 999);
  for (const list of m.values()) list.sort((a, b) => (a.unconfirmed?.length ? 1 : 0) - (b.unconfirmed?.length ? 1 : 0) || lvl(a) - lvl(b)
    || (a.ingredients?.length || 0) - (b.ingredients?.length || 0) || displayName(a).localeCompare(displayName(b)));
  return m;
}

/** The recipe used for an item: the one chosen (choice: Map item id -> recipe key) or the first of producers(). */
export function recipeFor(itemId, byItem, choice) {
  const list = byItem.get(itemId) || [];
  if (!list.length) return null;
  const want = choice?.get(itemId);
  return list.find((r) => r.key === want) || list[0];
}

/**
 * Ingredient tree: each ingredient with what the bags hold and, when it can be crafted, the recipe (and the other recipes
 * for it) nested below, recursively. Stops at maxDepth levels and where an ingredient is already being made further up
 * (a cycle). -> { recipe, depth, ingredients: [{ name, qty, ids, have, alternatives: [keys], recipe, child, cycle, depthCut }] }
 */
export function ingredientTree(r, byItem, { owned = null, choice = null, maxDepth = TREE_MAX_DEPTH } = {}, depth = 0, path = null) {
  const onPath = path || new Set(resultIds(r));
  const node = { recipe: r, depth, ingredients: [] };
  for (const ing of r.ingredients || []) {
    const ids = ing.ids || [];
    const x = { name: ing.name, qty: ing.qty, ids, have: haveOf(ids, owned), alternatives: [], recipe: null, child: null, cycle: false, depthCut: false };
    if (ids.length === 1 && byItem.has(ids[0])) {
      x.alternatives = byItem.get(ids[0]).map((y) => y.key);
      x.recipe = recipeFor(ids[0], byItem, choice);
      if (onPath.has(ids[0])) x.cycle = true;
      else if (depth + 1 >= maxDepth) x.depthCut = true;
      else {
        const next = new Set(onPath);
        for (const i of resultIds(x.recipe)) next.add(i);
        x.child = ingredientTree(x.recipe, byItem, { owned, choice, maxDepth }, depth + 1, next);
      }
    }
    node.ingredients.push(x);
  }
  return node;
}

/**
 * Shopping list for `synths` synths of recipe r: materials needed minus what the bags hold (each bag item used once over
 * the whole list), crystals included (a cluster gives 12 of its plain crystal). With whole = true, craftable ingredients
 * the bags do not cover are crafted from their own recipe (the chosen one), as many synths as their yield needs.
 * -> { synths, makes, materials: [{ ids, name, need, fromBags, toGet, unknown }], crafted: [{ key, name, need, fromBags,
 *      synths, makes }], crystals: [{ name, ids, need, fromBags, clusters, clusterId, toGet, plain }], notes: [] }
 */
export function shoppingList(r, synths, byItem, { owned = null, whole = false, choice = null, maxDepth = TREE_MAX_DEPTH } = {}) {
  const n = Math.max(1, Math.floor(Number(synths) || 1));
  const avail = new Map(owned || []);
  const take = (ids, want) => {
    let got = 0;
    for (const id of ids || []) {
      const h = avail.get(id) || 0;
      const t = Math.min(h, want - got);
      if (t > 0) { avail.set(id, h - t); got += t; }
      if (got >= want) break;
    }
    return got;
  };
  const mats = new Map(), crafted = new Map(), crystals = new Map(), notes = [];
  const addMat = (ing, want, fromBags, unknown) => {
    const k = (ing.ids || []).join(",") || "name:" + ing.name;
    const m = mats.get(k) || mats.set(k, { ids: ing.ids || [], name: ing.name, need: 0, fromBags: 0, toGet: 0, unknown: !!unknown }).get(k);
    m.need += want; m.fromBags += fromBags; m.toGet += want - fromBags;
  };
  const make = (rec, count, depth, path) => {
    const per = rec.yield || 1;
    const s = Math.ceil(count / per);
    const c = crystals.get(rec.crystal) || crystals.set(rec.crystal, { name: rec.crystal, ids: rec.crystalIds || [], clusterId: rec.clusterId ?? null,
      plain: isPlainCrystal(rec.crystal), need: 0 }).get(rec.crystal);
    c.need += s;
    for (const ing of rec.ingredients || []) {
      const want = ing.qty * s;
      const ids = ing.ids || [];
      if (!ids.length) { addMat(ing, want, 0, true); continue; }
      const fromBags = owned ? take(ids, want) : 0;
      const rest = want - fromBags;
      const sub = whole && rest > 0 && ids.length === 1 ? recipeFor(ids[0], byItem, choice) : null;
      if (sub && path.has(ids[0])) { notes.push(`${ing.name}: made further up this list (a cycle), so it is bought, not crafted.`); addMat(ing, want, fromBags); continue; }
      if (sub && depth + 1 >= maxDepth) { notes.push(`${ing.name}: deeper than ${maxDepth} levels, so it is bought, not crafted.`); addMat(ing, want, fromBags); continue; }
      if (sub) {
        const k = sub.key;
        const cr = crafted.get(k) || crafted.set(k, { key: k, id: ids[0], name: ing.name, recipe: displayName(sub), need: 0, fromBags: 0, synths: 0, makes: 0, per: sub.yield || 1 }).get(k);
        cr.need += want; cr.fromBags += fromBags;
        const before = cr.synths;
        // synths for this item over the whole list: the yield rounds up once per item, not once per use
        const total = cr.need - cr.fromBags;
        cr.synths = Math.ceil(total / cr.per);
        cr.makes = cr.synths * cr.per;
        const extra = cr.synths - before;
        if (extra > 0) {
          const next = new Set(path);
          next.add(ids[0]);
          make(sub, extra * cr.per, depth + 1, next);
        }
        continue;
      }
      addMat(ing, want, fromBags);
    }
    return s;
  };
  make(r, n * (r.yield || 1), 0, new Set(resultIds(r)));
  const crystalRows = [...crystals.values()].map((c) => {
    const fromBags = owned ? take(c.ids, c.need) : 0;
    let rest = c.need - fromBags;
    let clusters = 0;
    if (owned && rest > 0 && c.plain && c.clusterId != null) {
      const h = avail.get(c.clusterId) || 0;
      clusters = Math.min(h, Math.ceil(rest / CLUSTER_SIZE));
      avail.set(c.clusterId, h - clusters);
      rest = Math.max(0, rest - clusters * CLUSTER_SIZE);
    }
    return { ...c, fromBags, clusters, toGet: rest, clustersToGet: c.plain && c.clusterId != null ? Math.ceil(rest / CLUSTER_SIZE) : null };
  });
  return { synths: n, makes: n * (r.yield || 1), materials: [...mats.values()], crafted: [...crafted.values()], crystals: crystalRows, notes, owned: !!owned };
}

const KIND_LABEL = { vendor: "Vendor", guild: "Guild shop", gather: "Gathering", fish: "Fishing", drop: "Drop", desynth: "Desynthesis" };
export function sourceKindLabel(kind) { return KIND_LABEL[kind] || kind; }

/** One material source as a line of text (no prices as advice: the shop price is shown as it is). */
export function sourceText(s) {
  const where = [s.zone, s.position].filter(Boolean).join(" ");
  const parts = [];
  if (s.kind === "vendor" || s.kind === "guild") {
    parts.push([s.name, where && `(${where})`].filter(Boolean).join(" "));
    if (s.price != null) parts.push(`${s.price.toLocaleString("en-US")} gil`);
    if (s.buyMax != null) parts.push(`up to ${s.buyMax.toLocaleString("en-US")} gil`);
    if (s.hours) parts.push(`open ${s.hours[0]}:00–${s.hours[1]}:00`);
    if (s.counter) parts.push(`${s.counter} guild counter${s.rank ? `, ${s.rank} rank` : ""}`);
    if (s.regional) parts.push(`${s.regional} regional vendor`);
    if (s.nationRank) parts.push(`nation rank ${s.nationRank} stock`);
    if (s.note) parts.push(s.note);
  } else if (s.kind === "gather") {
    parts.push(`${s.name}${where ? ` · ${where}` : ""}`);
    if (s.rarity) parts.push(s.rarity);
    if (s.weight != null && s.of) parts.push(`weight ${s.weight} of ${s.of}`);
  } else if (s.kind === "fish") {
    parts.push(`${where || "zone not given"}${s.name && s.name !== "Fishing" ? ` · ${s.name}` : ""}`);
    if (s.rarity != null) parts.push(`rarity ${s.rarity}`);
  } else if (s.kind === "drop") {
    parts.push([s.name, where && `(${where})`].filter(Boolean).join(" "));
    const lv = Array.isArray(s.level) ? (s.level[0] === s.level[1] ? `Lv ${s.level[0]}` : `Lv ${s.level[0]}–${s.level[1]}`) : s.level;
    if (lv) parts.push(lv);
    if (s.rate) parts.push(String(s.rate).replace(/_/g, " "));
    if (s.permille != null) parts.push(`${s.permille / 10}%`);
    if (s.rateValue != null) parts.push(`rate value ${s.rateValue}`);
    if (s.oneOf != null) parts.push(s.oneOf === "equal" ? "one of a group" : `one of a group (weight ${s.oneOf})`);
    if (s.notes) parts.push(s.notes);
    if (s.nm) parts.push("NM");
  } else if (s.kind === "desynth") {
    parts.push(`${s.name}${s.quality && s.quality !== "nq" ? ` (${s.quality.toUpperCase()})` : ""}${s.qty > 1 ? ` ×${s.qty}` : ""}`);
  }
  return parts.filter(Boolean).join(" · ");
}

/** Sources grouped for display: confirmed (retail) first by kind, then the emulator-only ones. */
export function groupSources(rows) {
  const confirmed = (rows || []).filter((s) => s.confirmed);
  const emulator = (rows || []).filter((s) => !s.confirmed);
  const byKind = (list) => {
    const m = new Map();
    for (const s of list) (m.get(s.kind) || m.set(s.kind, []).get(s.kind)).push(s);
    return [...m.entries()].map(([kind, items]) => ({ kind, label: sourceKindLabel(kind), items }));
  };
  return { confirmed: byKind(confirmed), emulator: byKind(emulator), total: (rows || []).length };
}

/** "HQ1", "HQ2", "HQ3", or "HQ" (tier not given by the source). */
export function qualityLabel(q) { return q === "nq" ? "NQ" : String(q || "").toUpperCase(); }

/** HQ rows -> lines { label, text, confirmed } ("HQ1: Soft-boiled Egg ×1"). */
export function hqLines(hq) {
  return (hq || []).map((h) => ({ label: qualityLabel(h.quality), text: `${h.item?.name || h.name || `item ${h.item?.id ?? h.id}`}${(h.qty || 1) > 1 ? ` ×${h.qty}` : " ×1"}`,
    confirmed: !!h.confirmed, origin: h.origin, item: h.item || null }));
}
