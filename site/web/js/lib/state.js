// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { waypointOffsetSet, waypointAttunedIds } from "./joins.js";
// Normalise CharacterInfo files into the routing State (website.md v0.3 §3.5). Pure.
/**
 * Completed quests/missions for the routing predicates. Keys are `${predicateType}:${log}:${id}` with predicateType
 * quest_completed | mission_completed. `captured` lists `${predicateType}:${log}` prefixes whose full list was seen,
 * so an id missing from a captured list is "no", and anything else stays unknown.
 * quests.json: logs[].key + quests[].id (status completed). missions.json: prefer completed[].chapterKey
 * (same values as current[].chapterKey) and also emit storylineKey plus a suffix-stripped form, so keys stay
 * stable if Route Navigator's predicates use either. A file whose manifest status is partial / not_received
 * is never treated as a complete list.
 */
/**
 * Is a storyline's completed[] the whole list, so that a mission missing from it means "not completed"?
 * CharacterInfo 0.2.2 derives completed missions for storylines without a completed bitfield (source
 * "derived-from-current", bitfieldHex null). A derived list is whole when it carries no caveat, or when the value
 * was 999 (storyline done). One with a caveat (e.g. the current mission sits inside a branch whose parallel
 * sub-missions are not listed) and "not_captured" entries are not whole: absent missions stay unknown.
 */
function listIsWhole(st) {
  if (st.source === "not_captured") return false;
  if (st.source === "derived-from-current") return !(typeof st.note === "string" && st.note) || st.derivedFrom?.missionId === 999;
  return true;
}

export function completedFromSections({ missions, quests, missionsStatus, questsStatus } = {}) {
  const done = new Set(), captured = new Set();
  let any = false;
  const complete = (st) => !st || st === "ok" || st === "stale";
  if (quests && Array.isArray(quests.logs)) {
    any = true;
    for (const l of quests.logs) {
      if (!l || typeof l.key !== "string") continue;
      let listed = false;
      for (const q of Array.isArray(l.quests) ? l.quests : []) {
        listed = true;
        if (q && q.status === "completed" && Number.isInteger(q.id)) done.add(`quest_completed:${l.key}:${q.id}`);
      }
      if (complete(questsStatus) && (listed || Number.isInteger(l.completedCount))) captured.add(`quest_completed:${l.key}`);
    }
  }
  if (missions && Array.isArray(missions.completed)) {
    any = true;
    for (const st of missions.completed) {
      if (!st || typeof st !== "object") continue;
      const keys = [];
      if (typeof st.chapterKey === "string" && st.chapterKey) keys.push(st.chapterKey);
      if (typeof st.storylineKey === "string" && st.storylineKey) {
        keys.push(st.storylineKey);
        const base = st.storylineKey.replace(/_status_ids$/, "");
        if (base && !keys.includes(base)) keys.push(base);
      }
      if (!keys.length) continue;
      for (const m of Array.isArray(st.completed) ? st.completed : []) if (m && Number.isInteger(m.id)) for (const k of keys) done.add(`mission_completed:${k}:${m.id}`);
      if (complete(missionsStatus) && listIsWhole(st)) for (const k of keys) captured.add(`mission_completed:${k}`);
    }
  }
  return any ? { done, captured } : null;
}

export function normalizeState({ status, travel, spells, keyItems, currencies, bags = [], equipment, missions, quests, missionsStatus, questsStatus, catalogWp } = {}) {
  const tset = (block, field, prefix) =>
    block && block.status === "ok" && Array.isArray(block[field]) ? new Set(block[field].map((n) => `${prefix}:${n}`)) : null;
  const items = new Map();
  let anyBag = false;
  for (const b of bags) {
    if (!b || !Array.isArray(b.items)) continue;
    anyBag = true;
    for (const it of b.items) if (typeof it.id === "number") items.set(it.id, (items.get(it.id) || 0) + (it.count || 1));
  }
  const itemCharges = new Map();
  const noteCharge = (it) => {
    if (it && it.enchantment) itemCharges.set(it.id, { charges: it.enchantment.chargesRemaining, usable: it.enchantment.usable, readyAt: it.enchantment.nextUseAt });
  };
  for (const b of bags) for (const it of b?.items || []) noteCharge(it);
  for (const sl of equipment?.slots || []) noteCharge(sl.item);
  const zoneSet = (list, add, remove) => {
    const out = new Set((Array.isArray(list) ? list : []).filter(Number.isInteger));
    for (const z of add || []) if (Number.isInteger(z)) out.add(z);
    for (const z of remove || []) out.delete(z);
    return out;
  };
  let maws = null, abysseaMaws = null; // null = never set (unknown), not "none opened"
  const m = travel?.maws;
  if (m && m.status === "ok") {
    if (Array.isArray(m.openedZoneIds)) maws = zoneSet(m.openedZoneIds, m.manual?.add, m.manual?.remove);
    // missing/null abysseaOpenedIds: leave abysseaMaws null so feature_registered stays unknown
    if (Array.isArray(m.abysseaOpenedIds)) abysseaMaws = zoneSet(m.abysseaOpenedIds, m.manual?.abysseaAdd, m.manual?.abysseaRemove);
  }
  const cur = {}, aliases = {};
  for (const c of currencies?.currencies || []) {
    cur[c.key] = c.status === "ok" ? c.value : null;
    for (const a of c.aliases || []) aliases[a] = c.key;
  }
  const levels = Array.isArray(status?.jobLevels) ? new Map(status.jobLevels.map((j) => [j.id, j.level])) : undefined;
  return {
    zoneId: status?.zone?.id ?? null,
    homePointSet: travel?.homePointSet?.status === "ok" ? travel.homePointSet.zoneId ?? null : null,
    jobs: {
      main: status?.mainJob ? { id: status.mainJob.id, level: status.mainJob.level } : null,
      sub: status?.subJob ? { id: status.subJob.id, level: status.subJob.level } : null,
      ...(levels ? { levels } : {}),
    },
    learnedSpells: Array.isArray(spells?.spellIds) ? new Set(spells.spellIds) : null,
    keyItems: Array.isArray(keyItems?.keyItemIds) ? new Set(keyItems.keyItemIds) : null,
    homePoints: tset(travel?.homePoints, "registeredIndexes", "hp"),
    survivalGuides: tset(travel?.survivalGuides, "registeredOffsets", "sg"),
    waypointsAttuned: waypointAttunedIds(waypointOffsetSet(travel?.waypoints), catalogWp),
    maws,
    abysseaMaws,
    items: anyBag ? items : null,
    itemCharges: itemCharges.size ? itemCharges : null,
    currencies: currencies ? cur : null,
    currencyAliases: aliases,
    unity: travel?.unity?.status === "ok" ? { id: travel.unity.id, rank: travel.unity.rank, points: travel.unity.points } : null,
    nation: status?.nation ? { id: status.nation.id, rank: status.nationRank ?? null } : null,
    ...(() => { const c = completedFromSections({ missions, quests, missionsStatus, questsStatus }); return { questsCompleted: c ? c.done : null, questsCaptured: c ? c.captured : null }; })(),
    visitedZones: travel?.visitedZones?.status === "ok" && Array.isArray(travel.visitedZones.zoneIds) ? new Set(travel.visitedZones.zoneIds) : null,
    extra: {},
  };
}
