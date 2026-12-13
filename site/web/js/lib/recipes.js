// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Recipes page logic (no DOM): skills, owned counts, level status, search, sorting and the "craftable now" check.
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
 * Craftable now: every level confirmed and met, every ingredient held in the needed number, and the crystal held
 * (clusters count as 12 of their plain crystal). Needs both the skills file and the bags; otherwise false.
 */
export function craftableNow(r, skills, owned) {
  if (!skills || !owned) return false;
  const lines = levelLines(r, skills);
  if (!lines.length || lines.some((l) => l.state !== "ok")) return false;
  if ((r.ingredients || []).some((i) => !i.ids?.length || haveOf(i.ids, owned) < i.qty)) return false;
  const c = crystalHave(r, owned);
  return !!c && c.total >= 1;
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
