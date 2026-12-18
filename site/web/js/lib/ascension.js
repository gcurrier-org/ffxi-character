// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Pure helpers for Trust Ascension: Alter Ego Points (0x08E) and Celestite (0x08F).
// No DOM; testable in Node.

export const AEP_DEFAULT_CAP = 1000;
export const AEP_DEFAULT_MAX_LEVEL = 60;
export const AEP_MAX_POINTS_PER_STAT = 210; // 10*1 + 10*2 + 10*3 + 10*4 + 10*5 + 10*6 (BG-Wiki Category:Trust)

const BONUS_UNIT = {
  8: 'HP', 9: 'MP', 10: 'STR', 11: 'DEX', 12: 'VIT', 13: 'AGI',
  14: 'INT', 15: 'MND', 16: 'CHR', 17: 'Combat Skills', 18: 'Magic Skills',
};
const DEFAULT_GAIN = { 8: 5, 9: 2 };

export function aepSpentForLevel(level) {
  const lv = Number(level) || 0;
  if (lv <= 0) return 0;
  let total = 0;
  for (let i = 1; i <= lv; i++) total += Math.floor((i - 1) / 10) + 1;
  return total;
}

export function aepBonusText(u) {
  const gain = Number(u.gainPerLevel) || DEFAULT_GAIN[u.id] || 1;
  const total = u.totalBonus != null ? Number(u.totalBonus) : (Number(u.level) || 0) * gain;
  const unit = BONUS_UNIT[u.id] || u.name || '';
  return ('+' + total + ' ' + unit).trim();
}

export function summarizeAep(doc) {
  if (!doc || typeof doc !== 'object') return { state: 'missing' };
  const upgradesRaw = Array.isArray(doc.upgrades) ? doc.upgrades : [];
  if (doc.unspent === null || doc.unspent === undefined || upgradesRaw.length === 0) {
    if (doc.unlocked === false) return { state: 'locked', note: doc.note || 'Alter Ego Points not unlocked (requires Cipher Bracelet key item).' };
    return { state: 'not_captured', unlocked: doc.unlocked, note: doc.note || 'Not yet captured — zone once in game to capture Alter Ego Points.' };
  }
  const cap = Number(doc.cap) || AEP_DEFAULT_CAP;
  const unspent = Number(doc.unspent) || 0;
  let totalSpent = 0, maxPossible = 0, maxedCount = 0;
  const upgrades = upgradesRaw.map((u) => {
    const level = Number(u.level) || 0;
    const maxLevel = Number(u.maxLevel) || AEP_DEFAULT_MAX_LEVEL;
    const gainPerLevel = Number(u.gainPerLevel) || DEFAULT_GAIN[u.id] || 1;
    const totalBonus = u.totalBonus != null ? Number(u.totalBonus) : level * gainPerLevel;
    const spentTotal = u.spentTotal != null ? Number(u.spentTotal) : aepSpentForLevel(level);
    const isMaxed = level >= maxLevel;
    const nextCost = u.nextCost != null ? Number(u.nextCost) : 0;
    const pct = maxLevel > 0 ? Math.min(100, Math.round((level / maxLevel) * 100)) : 0;
    totalSpent += spentTotal;
    maxPossible += aepSpentForLevel(maxLevel);
    if (isMaxed) maxedCount += 1;
    return {
      id: u.id, name: u.name || ('Upgrade #' + u.id), level, maxLevel, gainPerLevel, totalBonus,
      bonusText: aepBonusText({ id: u.id, name: u.name, level, gainPerLevel, totalBonus }),
      nextCost, nextCostText: isMaxed || nextCost === 0 ? 'MAX' : (nextCost + 'P'),
      spentTotal, isMaxed, pct,
    };
  });
  return {
    state: 'ready', unlocked: doc.unlocked !== false, unspent, cap,
    totalSpent: doc.totalSpent != null ? Number(doc.totalSpent) : totalSpent,
    maxPossible, maxedCount, totalUpgrades: upgrades.length, upgrades,
    source: doc.source || '0x08E', capturedAt: doc.capturedAt || doc.updatedAt || null,
  };
}

export function summarizeCelestite(doc) {
  if (!doc || typeof doc !== 'object') return { state: 'missing' };
  const setsRaw = Array.isArray(doc.sets) ? doc.sets : [];
  if (setsRaw.length === 0) {
    if (doc.unlocked === false) return { state: 'locked', note: doc.note || 'Trust Ascension / Celestite not unlocked (requires Celestite Case key item).' };
    return { state: 'not_captured', unlocked: doc.unlocked, note: doc.note || 'Not yet captured — zone once in game to capture Celestite.' };
  }
  const owned = (Array.isArray(doc.owned) ? doc.owned : []).map((o) => ({
    index: Number(o.index) || 0, itemId: Number(o.itemId) || 0, name: o.name || ('Item #' + o.itemId),
  }));
  let maxSlots = 4;
  for (const s of setsRaw) for (const sl of s.slots || []) if (Number(sl.slot) > maxSlots) maxSlots = Number(sl.slot);
  const sets = setsRaw.map((s) => {
    const bySlot = new Map((s.slots || []).map((sl) => [Number(sl.slot), sl]));
    const slots = [];
    for (let i = 1; i <= maxSlots; i++) {
      const sl = bySlot.get(i);
      const level = sl ? Number(sl.level) || 0 : 0;
      const locked = sl ? Boolean(sl.locked ?? level === 0) : true;
      slots.push({
        slot: i, level, locked,
        celestiteIndex: sl ? Number(sl.celestiteIndex) || 0 : 0,
        celestiteItemId: sl?.celestiteItemId ?? null,
        celestiteName: sl?.celestiteName ?? null,
      });
    }
    return { id: s.id, name: s.name || ('Set ' + s.id), slots };
  });
  return {
    state: 'ready', unlocked: doc.unlocked !== false, owned, ownedCount: owned.length, maxSlots, sets,
    source: doc.source || '0x08F', capturedAt: doc.capturedAt || doc.updatedAt || null,
  };
}
