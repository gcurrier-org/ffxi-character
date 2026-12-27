// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Pure joins between CharacterInfo files and ref datasets. Joins use Windower resource ids only.

export const ATTRS = [["str", "STR"], ["dex", "DEX"], ["vit", "VIT"], ["agi", "AGI"], ["int", "INT"], ["mnd", "MND"], ["chr", "CHR"]];
/** /checkparam snapshot rows (profile_stats.combat). Values come from the game; null = line not received. */
export const CHECKPARAM_ROWS = [
  ["itemLevel", null, "Item level"],
  ["accuracy", "attack", "Accuracy / Attack (main)"],
  ["accuracySecondary", "attackSecondary", "Accuracy / Attack (sub)"],
  ["rangedAccuracy", "rangedAttack", "Ranged accuracy / attack"],
  ["evasion", "defense", "Evasion / Defense"],
];
/** Fields the game never sends (neither the profile packet nor /checkparam). Never estimated. */
export const NOT_SENT = {
  magicAccuracy: { label: "Magic accuracy", text: "Varies by magic category" },
  magicEvasion: { label: "Magic evasion", text: "Varies by element" },
  magicDefenseBonus: { label: "Magic defense bonus", text: "Not sent by the game; not estimated" },
  haste: { label: "Haste", text: "Not sent by the game; not estimated" },
  storeTp: { label: "Store TP", text: "Not sent by the game; not estimated" },
};
export const RESISTS = ["fire", "ice", "wind", "earth", "lightning", "water", "light", "dark"];

/** Attribute rows: display total is a simple base+added display sum, never a game-stat computation. */
export function attributeRows(profile) {
  const a = profile?.attributes || {};
  return ATTRS.map(([k, label]) => {
    const v = a[k] || {};
    const base = typeof v.base === "number" ? v.base : null;
    const added = typeof v.added === "number" ? v.added : null;
    return { key: k, label, base, added, total: base !== null && added !== null ? base + added : null };
  });
}

/** Snapshot rows from profile_stats.combat, or null when no /checkparam snapshot exists yet. */
export function combatRows(profile) {
  const c = profile?.combat;
  if (!c || typeof c !== "object") return null;
  const v = (k) => (typeof c[k] === "number" ? c[k] : null);
  return CHECKPARAM_ROWS.map(([a, b, label]) => ({ key: a, label, a: v(a), b: b ? v(b) : undefined }));
}

/** true when equipment.json (written at or after the snapshot) shows different gear; null when it cannot be told. */
export function gearChangedSince(profile, equipment, equipmentUpdatedAt) {
  const c = profile?.combat;
  const ids = c?.gearItemIds;
  if (!Array.isArray(ids) || ids.length !== 16 || !Array.isArray(equipment?.slots)) return null;
  const tc = Date.parse(c.capturedAt), te = Date.parse(equipmentUpdatedAt || equipment.updatedAt);
  if (isNaN(tc) || isNaN(te) || te < tc) return null;
  const now = new Array(16).fill(0);
  for (const sl of equipment.slots) if (sl.slotId >= 0 && sl.slotId < 16) now[sl.slotId] = sl.item?.id || 0;
  return now.some((id, i) => id !== ids[i]);
}

/** Rows for fields the game never sends. Old files may still list checkparam fields in notProvided; those are skipped. */
export function notSentRows(profile) {
  const list = Array.isArray(profile?.notProvided) ? profile.notProvided.filter((k) => k in NOT_SENT) : Object.keys(NOT_SENT);
  return list.map((k) => ({ key: k, ...NOT_SENT[k] }));
}

/** Magic skills with a level above 0 (skills.json, category Magic in enums). */
export function magicSkills(skills, enums) {
  const cat = enums?.records?.skills || {};
  return (skills?.skills || []).filter((s) => cat[String(s.id)]?.category === "Magic" && s.level > 0)
    .map((s) => ({ id: s.id, name: s.name || cat[String(s.id)]?.en, level: s.level })).sort((a, b) => a.id - b.id);
}

const CAT_ORDER = ["Combat", "Magic", "Puppet", "Synthesis"];
export function skillsByCategory(skills, enums) {
  const cat = enums?.records?.skills || {};
  const groups = new Map();
  for (const s of skills?.skills || []) {
    const c = cat[String(s.id)]?.category || "Unknown";
    if (!groups.has(c)) groups.set(c, []);
    groups.get(c).push({ ...s, name: s.name || cat[String(s.id)]?.en || `Unknown (id ${s.id})` });
  }
  return [...groups.entries()].sort((a, b) => (CAT_ORDER.indexOf(a[0]) + 99) % 99 - (CAT_ORDER.indexOf(b[0]) + 99) % 99 || a[0].localeCompare(b[0]))
    .map(([category, list]) => ({ category: category === "Synthesis" ? "Crafting (Synthesis)" : category, list: list.sort((x, y) => x.id - y.id) }));
}

export function currencyDisplayName(c) {
  return c.key === "valor_points" ? "Tabs" : c.label || c.key;
}

/** Resolve a key or alias to the canonical currencies.json entry. */
export function resolveCurrency(currencies, keyOrAlias) {
  const list = currencies?.currencies || [];
  return list.find((c) => c.key === keyOrAlias) || list.find((c) => (c.aliases || []).includes(keyOrAlias)) || null;
}

export function currencyGroups(currencies) {
  const groups = { gil: [], "0x113": [], "0x118": [], other: [] };
  for (const c of currencies?.currencies || []) {
    const g = c.packet === null || c.packet === undefined ? "gil" : groups[c.packet] ? c.packet : "other";
    groups[g].push({ ...c, display: currencyDisplayName(c), shown: c.status === "not_received" || c.value === null ? "not received" : c.value });
  }
  const label = { gil: "Gil", "0x113": "Currencies I (0x113)", "0x118": "Currencies II (0x118)", other: "Other" };
  return Object.entries(groups).filter(([, v]) => v.length).map(([k, list]) => ({ id: k, label: label[k], capturedAt: currencies?.packets?.[k] || null, list }));
}

/** Enchantment badge text per website.md §3.3; null when absent. */
export function enchantmentBadge(ench) {
  if (!ench || typeof ench !== "object") return null;
  const n = ench.chargesRemaining;
  const charges = typeof n === "number" ? `${n} charge${n === 1 ? "" : "s"}` : "charges unknown";
  const ready = ench.usable === true ? "ready" : ench.nextUseAt ? `ready at ${ench.nextUseAt}` : "not ready";
  return { charges, ready, text: `${charges} · ${ready}`, usable: ench.usable === true };
}

/** Learned trusts: trustIds joined to ref spells (type Trust) and ref trusts enrichment, by spell id. */
export function joinTrusts(trustIds, spellsRef, trustsRef) {
  const learned = new Set(trustIds || []);
  const enrich = new Map();
  for (const r of trustsRef?.records || []) if (typeof r.id === "number") enrich.set(r.id, r);
  const all = (spellsRef?.records || []).filter((s) => s.type === "Trust");
  const known = new Set(all.map((s) => s.id));
  const rows = all.map((s) => ({ id: s.id, name: s.en, learned: learned.has(s.id), info: learned.has(s.id) ? enrich.get(s.id) || null : null }));
  for (const id of learned) if (!known.has(id)) rows.push({ id, name: `Unknown (id ${id})`, learned: true, info: null });
  return { rows, learnedCount: [...learned].length, total: all.length };
}

/** Bag summary + global search rows. */
export function bagRows(bagDocs) {
  const rows = [];
  for (const b of bagDocs) {
    for (const it of b?.items || []) rows.push({ bagKey: b.bag?.key, bagName: b.bag?.name || b.bag?.key, slot: it.slot, id: it.id,
      name: it.name || `Unknown item id ${it.id}`, count: it.count ?? 1, enchantment: it.enchantment || null });
  }
  return rows;
}

export function stackTotals(rows) {
  const m = new Map();
  for (const r of rows) {
    const t = m.get(r.id) || { id: r.id, name: r.name, count: 0, bags: new Set() };
    t.count += r.count;
    t.bags.add(r.bagName);
    m.set(r.id, t);
  }
  return m;
}

/** Registered HP/SG joined to catalogs by typed id. SG joins on OFFSET (sg:<offset>), never table index. */
export function registeredTravel(travel, catHp, catSg, zonesRef) {
  const zn = new Map((zonesRef?.records || []).map((z) => [z.id, z.en]));
  const build = (block, field, prefix, cat) => {
    if (!block || block.status !== "ok" || !Array.isArray(block[field])) return { status: block?.status || "missing", rows: null, total: (cat?.records || []).length };
    const reg = new Set(block[field].map((n) => `${prefix}:${n}`));
    const rows = (cat?.records || []).map((r) => ({ ...r, zoneName: zn.get(r.zoneId) || `Unknown (id ${r.zoneId})`, registered: reg.has(r.id) }));
    const known = new Set(rows.map((r) => r.id));
    const orphans = [...reg].filter((id) => !known.has(id));
    return { status: "ok", capturedAt: block.capturedAt, rows, registered: rows.filter((r) => r.registered).length, total: rows.length, orphans };
  };
  return { hp: build(travel?.homePoints, "registeredIndexes", "hp", catHp), sg: build(travel?.survivalGuides, "registeredOffsets", "sg", catSg) };
}

/**
 * Cavernous Maws, split by rule:maw_id_split.
 * Past / [S] maws (catalog id maw:<presentZoneId>, kind "past"): registered when presentZoneId is in
 *   (openedZoneIds ∪ manual.add) − manual.remove.
 * Abyssea maws (catalog id maw:abyssea:<abysseaZoneId>, kind "abyssea"): registered when abysseaZoneId is in
 *   (abysseaOpenedIds ∪ manual.abysseaAdd) − manual.abysseaRemove.
 * Never resolve an Abyssea maw through presentZoneId / openedZoneIds (Jugner Forest 104 is both a past-side
 * maw and the field zone for Abyssea - Vunkerl 217). Missing or null abysseaOpenedIds means never set: every
 * Abyssea row is "unknown", not "closed". Unlisted ids are "unknown". The Jugner Forest [S] maw is flagged
 * "excluded" (listed, never used in routes) when opened.
 */
export function registeredMaws(block, catalog, zonesRef) {
  const zn = new Map((zonesRef?.records || []).map((z) => [z.id, z.en]));
  const cat = Array.isArray(catalog) ? catalog : catalog?.records || [];
  if (!block || block.status !== "ok") return { status: block?.status || "missing", rows: null, catalog: cat.length > 0, abysseaCaptured: false, abysseaListed: false };
  const zoneSet = (list, add, remove) => {
    const out = new Set((Array.isArray(list) ? list : []).filter(Number.isInteger));
    for (const z of add || []) if (Number.isInteger(z)) out.add(z);
    for (const z of remove || []) out.delete(z);
    return out;
  };
  const pastCaptured = Array.isArray(block.openedZoneIds);
  const abyssCaptured = Array.isArray(block.abysseaOpenedIds);
  const past = pastCaptured ? zoneSet(block.openedZoneIds, block.manual?.add, block.manual?.remove) : null;
  const abyss = abyssCaptured ? zoneSet(block.abysseaOpenedIds, block.manual?.abysseaAdd, block.manual?.abysseaRemove) : null;
  const add = Array.isArray(block.manual?.add) ? block.manual.add.filter(Number.isInteger) : [];
  const remove = Array.isArray(block.manual?.remove) ? block.manual.remove.filter(Number.isInteger) : [];
  const abysseaAdd = Array.isArray(block.manual?.abysseaAdd) ? block.manual.abysseaAdd.filter(Number.isInteger) : [];
  const abysseaRemove = Array.isArray(block.manual?.abysseaRemove) ? block.manual.abysseaRemove.filter(Number.isInteger) : [];
  const rows = cat.map((r) => {
    const abyssKind = r.kind === "abyssea";
    const destId = abyssKind ? r.abysseaZoneId : r.presentZoneId;
    const set = abyssKind ? abyss : past;
    const yes = set != null && Number.isInteger(destId) && set.has(destId);
    const never = (r.tags || []).includes("never:jugner_s_maw");
    const zoneId = abyssKind ? r.abysseaZoneId : r.presentZoneId;
    const fieldId = r.presentZoneId;
    return {
      id: r.id, kind: r.kind || (abyssKind ? "abyssea" : "past"),
      zoneId, fieldId,
      zoneName: abyssKind
        ? (zn.get(r.abysseaZoneId) || `Unknown (id ${r.abysseaZoneId})`)
        : (zn.get(r.presentZoneId) || `Unknown (id ${r.presentZoneId})`),
      fieldName: zn.get(r.presentZoneId) || (r.presentZoneId != null ? `Unknown (id ${r.presentZoneId})` : null),
      pastName: r.pastZoneId != null ? zn.get(r.pastZoneId) || `Unknown (id ${r.pastZoneId})` : null,
      state: yes ? (never ? "excluded" : "yes") : "unknown",
      rank: yes ? 0 : 1, unconfirmed: r.unconfirmed || [],
    };
  });
  const knownPast = new Set(cat.filter((r) => r.kind !== "abyssea").map((r) => r.presentZoneId));
  const knownAbyss = new Set(cat.filter((r) => r.kind === "abyssea").map((r) => r.abysseaZoneId));
  const pastRows = rows.filter((r) => r.kind !== "abyssea");
  const abyssRows = rows.filter((r) => r.kind === "abyssea");
  return {
    status: "ok", capturedAt: block.capturedAt || null, source: block.source || null, rows,
    pastRows, abyssRows,
    opened: pastRows.filter((r) => r.state !== "unknown").length,
    abysseaOpened: abyssRows.filter((r) => r.state !== "unknown").length,
    abysseaCaptured: abyssCaptured, abysseaListed: Object.prototype.hasOwnProperty.call(block, "abysseaOpenedIds"), pastCaptured,
    orphans: past ? [...past].filter((z) => !knownPast.has(z)) : [],
    abysseaOrphans: abyss ? [...abyss].filter((z) => !knownAbyss.has(z)) : [],
    manual: { add, remove, abysseaAdd, abysseaRemove },
    effective: past, abysseaEffective: abyss,
    catalog: cat.length > 0,
  };
}

/** Auction House bits in the Waypoint menu (enum waypointJoin.ignoredAuctionHouseOffsets). Never routable. */
export const WP_AUCTION_OFFSETS = new Set([4, 20]);
/** @deprecated use WP_AUCTION_OFFSETS; kept as the Western Adoulin AH offset. */
export const WP_AUCTION_OFFSET = 4;
/** Enigmatic devices (enum waypointJoin.nonRoutableEnigmaticDeviceOffsets): captured in the same bitfield, not used as routes. */
export const WP_ENIGMATIC_OFFSETS = new Set([128, 129, 130, 131]);
/** Always-active Waypoint with no lsbOffset. Never joined through registeredOffsets; always usable for routing. */
export const WP_LOWER_JEUNO_ID = "wp:lower-jeuno";

function catalogRecords(catalog) {
  return Array.isArray(catalog) ? catalog : catalog?.records || [];
}

function ignoredWpOffset(off) {
  return WP_AUCTION_OFFSETS.has(off) || WP_ENIGMATIC_OFFSETS.has(off);
}

/** Effective learned offsets: (registeredOffsets ∪ manual.add) − manual.remove, with Auction House and enigmatic offsets dropped.
 *  null when the block is missing, status is not ok, or registeredOffsets is not an array (unknown, not "none"). */
export function waypointOffsetSet(block) {
  if (!block || block.status !== "ok" || !Array.isArray(block.registeredOffsets)) return null;
  const out = new Set(block.registeredOffsets.filter(Number.isInteger));
  for (const z of block.manual?.add || []) if (Number.isInteger(z)) out.add(z);
  for (const z of block.manual?.remove || []) out.delete(z);
  for (const o of [...out]) if (ignoredWpOffset(o)) out.delete(o);
  return out;
}

/** Catalog ids the engine can use as attuned waypoints. Join is by lsbOffset only (rule:wp_join_lsbOffset).
 *  Rows with no lsbOffset, including Lower Jeuno, are never joined and never given a guessed offset. */
export function waypointAttunedIds(offsets, catalog) {
  if (offsets == null) return null;
  const ids = new Set();
  for (const r of catalogRecords(catalog)) {
    const off = r.lsbOffset;
    if (!Number.isInteger(off)) continue; // never join, never guess (wp:lower-jeuno is always-active in the engine)
    if (ignoredWpOffset(off)) continue;
    if (offsets.has(off)) ids.add(r.id);
  }
  return ids;
}

/** Waypoint catalog joined to travel.json waypoints.registeredOffsets by lsbOffset, never by the wp:<n> id number. */
export function registeredWaypoints(block, catalog, zonesRef) {
  const zn = new Map((zonesRef?.records || []).map((z) => [z.id, z.en]));
  const cat = catalogRecords(catalog);
  const missingOffset = cat.filter((r) => !Number.isInteger(r.lsbOffset)).map((r) => r.id);
  const routableCat = cat.filter((r) => Number.isInteger(r.lsbOffset) ? !ignoredWpOffset(r.lsbOffset) : (r.id === WP_LOWER_JEUNO_ID));
  const knownOff = new Set(cat.map((r) => r.lsbOffset).filter(Number.isInteger));
  if (!block || block.status !== "ok" || !Array.isArray(block.registeredOffsets)) {
    return {
      status: !block ? "missing" : (block.status && block.status !== "ok" ? block.status : "not_received"),
      rows: null, enigmatic: [], registered: null, total: routableCat.length,
      attuned: null, missingOffset, capturedAt: block?.capturedAt || null, menuId: block?.menuId ?? null,
      catalog: cat.length > 0, orphans: [],
    };
  }
  const captured = new Set(block.registeredOffsets.filter(Number.isInteger));
  for (const z of block.manual?.add || []) if (Number.isInteger(z)) captured.add(z);
  for (const z of block.manual?.remove || []) captured.delete(z);
  const offsets = waypointOffsetSet(block);
  const attuned = waypointAttunedIds(offsets, cat);
  const rows = routableCat.map((r) => {
    const always = r.id === WP_LOWER_JEUNO_ID || !Number.isInteger(r.lsbOffset);
    return {
      ...r,
      zoneName: zn.get(r.zoneId) || `Unknown (id ${r.zoneId})`,
      registered: always || (Number.isInteger(r.lsbOffset) && offsets.has(r.lsbOffset)),
      alwaysAvailable: always,
    };
  });
  // catalog_wp has no enigmatic rows; list captured 128-131 by offset only
  const enigmatic = [...captured].filter((o) => WP_ENIGMATIC_OFFSETS.has(o)).sort((a, b) => a - b).map((lsbOffset) => ({ lsbOffset, registered: true }));
  const orphans = [...captured].filter((o) => !knownOff.has(o) && !ignoredWpOffset(o));
  return {
    status: "ok", capturedAt: block.capturedAt || null, menuId: block.menuId ?? null, source: block.source || null,
    rows, enigmatic, registered: rows.filter((r) => r.registered).length, total: rows.length,
    attuned, missingOffset, orphans, catalog: cat.length > 0,
    manual: {
      add: Array.isArray(block.manual?.add) ? block.manual.add.filter(Number.isInteger) : [],
      remove: Array.isArray(block.manual?.remove) ? block.manual.remove.filter(Number.isInteger) : [],
    },
  };
}

/** Spell categories shown on the Stats page (ref/spells.json `type`). Trust is left out: trusts have their own page. */
export const SPELL_CATEGORIES = [
  ["WhiteMagic", "White Magic"], ["BlackMagic", "Black Magic"], ["BardSong", "Bard Songs"], ["Ninjutsu", "Ninjutsu"],
  ["SummonerPact", "Summoner Pacts"], ["BlueMagic", "Blue Magic"], ["Geomancy", "Geomancy"],
];

/**
 * Join ref/spells.json with the learned spell ids (a Set) and the per-job levels (Map jobId -> level, or null).
 * Everything comes from the reference records: `levels` keys are job ids, values the level the job learns the spell at.
 * -> { categories: [{type, label, total, rows}], jobs: [{id, abbr, name, level, spells, buyable}], noJob }
 *   rows: learned spells of that category, lowest learn level first.
 *   jobs: unlearned spells grouped by job id; each spell lists that job's learn level, lowest first.
 *     Since 1.5.2 each unlearned spell also carries jobs / jobsText (every job that learns it, same format as the learned rows).
 *   `buyable` marks a learn level at or under the character's current level in that job (needs levelByJob).
 *   noJob: unlearned spells whose record names no job (not listed).
 */
export function joinSpells(spellsRef, learned, enums, levelByJob) {
  const jobsEnum = enums?.records?.jobs || {};
  const elems = enums?.records?.elements || {};
  const jobAbbr = (id) => jobsEnum[String(id)]?.abbr || `Job ${id}`;
  const jobName = (id) => jobsEnum[String(id)]?.en || jobAbbr(id);
  const have = learned instanceof Set ? learned : new Set(learned || []);
  const cats = SPELL_CATEGORIES.map(([type, label]) => ({ type, label, total: 0, rows: [] }));
  const byType = new Map(cats.map((c) => [c.type, c]));
  const groups = new Map();
  let noJob = 0;
  for (const s of spellsRef?.records || []) {
    const cat = byType.get(s.type);
    if (!cat) continue;
    cat.total++;
    const jl = Object.entries(s.levels || {}).map(([j, l]) => ({ id: Number(j), abbr: jobAbbr(j), level: l })).sort((a, b) => a.level - b.level || a.id - b.id);
    if (have.has(s.id)) {
      cat.rows.push({ id: s.id, name: s.en, type: s.type, jobs: jl, jobsText: jl.map((j) => `${j.abbr} ${j.level}`).join(" · "), minLevel: jl.length ? jl[0].level : null,
        element: elems[String(s.element)]?.en ?? null, mp: s.mp_cost ?? null, cast: s.cast_time ?? null });
      continue;
    }
    if (!jl.length) { noJob++; continue; }
    for (const j of jl) {
      let g = groups.get(j.id);
      if (!g) {
        const lv = levelByJob instanceof Map && levelByJob.has(j.id) ? levelByJob.get(j.id) : null;
        g = { id: j.id, abbr: j.abbr, name: jobName(j.id), level: typeof lv === "number" ? lv : null, spells: [], buyable: 0 };
        groups.set(j.id, g);
      }
      const buy = g.level !== null && j.level <= g.level;
      if (buy) g.buyable++;
      g.spells.push({ id: s.id, name: s.en, type: s.type, category: cat.label, level: j.level, element: elems[String(s.element)]?.en ?? null, mp: s.mp_cost ?? null, buyable: buy,
        jobs: jl, jobsText: jl.map((x) => `${x.abbr} ${x.level}`).join(` · `) });
    }
  }
  const byLevel = (a, b) => a.level - b.level || a.name.localeCompare(b.name);
  for (const c of cats) c.rows.sort((a, b) => (a.minLevel ?? 1e9) - (b.minLevel ?? 1e9) || a.name.localeCompare(b.name));
  const jobs = [...groups.values()].sort((a, b) => a.id - b.id);
  for (const g of jobs) g.spells.sort(byLevel);
  return { categories: cats, jobs, noJob };
}

/**
 * Site 1.5.2: order for the "Usable By" column. Compares the jobs that learn the spell in the order they are shown
 * (lowest learn level first, then job id): level by level, then job id, then the shorter list first.
 * Rows without job data sort last. -> negative / 0 / positive.
 */
export function compareUsableBy(a, b) {
  const A = Array.isArray(a?.jobs) ? a.jobs : [], B = Array.isArray(b?.jobs) ? b.jobs : [];
  if (!A.length || !B.length) return (A.length ? 0 : 1) - (B.length ? 0 : 1);
  for (let i = 0; i < Math.min(A.length, B.length); i++) {
    const d = (A[i].level - B[i].level) || (A[i].id - B[i].id);
    if (d) return d;
  }
  return A.length - B.length;
}

/** Site 1.5.2: element names present in the rows (row.element), in the order of the enums element ids; unknown names last, A-Z. */
export function spellElements(rows, enums) {
  const order = new Map(Object.entries(enums?.records?.elements || {}).map(([id, e]) => [e?.en, Number(id)]));
  const present = [...new Set((rows || []).map((r) => r?.element).filter((e) => typeof e === "string" && e))];
  return present.sort((a, b) => {
    const x = order.has(a) ? order.get(a) : Infinity, y = order.has(b) ? order.get(b) : Infinity;
    return (x - y) || a.localeCompare(b);
  });
}

/** Site 1.5.2: true when the unlearned job group g is the character's current main job and has unlearned spells. */
export function opensByDefault(g, mainJobId) {
  return !!g && Number.isInteger(mainJobId) && g.id === mainJobId && Array.isArray(g.spells) && g.spells.length > 0;
}
