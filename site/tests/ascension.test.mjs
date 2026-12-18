// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import test from 'node:test';
import assert from 'node:assert/strict';
import { aepSpentForLevel, aepBonusText, summarizeAep, summarizeCelestite } from '../web/js/lib/ascension.js';
import { takeSnapshot, diffSnapshots } from '../web/js/lib/changes.js';

const SAMPLE_AEP = {
  unlocked: true, unspent: 60, cap: 1000, totalSpent: 420, source: '0x08E', capturedAt: '2026-12-18T20:21:52+01:00',
  upgrades: [
    { id: 8, name: 'Max HP', level: 50, maxLevel: 60, gainPerLevel: 5, totalBonus: 250, nextCost: 6, spentTotal: 150 },
    { id: 9, name: 'Max MP', level: 12, maxLevel: 60, gainPerLevel: 2, totalBonus: 24, nextCost: 2, spentTotal: 14 },
    { id: 10, name: 'STR', level: 60, maxLevel: 60, gainPerLevel: 1, totalBonus: 60, nextCost: 0, spentTotal: 210 },
    { id: 17, name: 'Combat Skills', level: 0, maxLevel: 60, gainPerLevel: 1, totalBonus: 0, nextCost: 1, spentTotal: 0 },
  ],
};

const SAMPLE_CEL = {
  unlocked: true, source: '0x08F', capturedAt: '2026-12-18T20:21:52+01:00',
  owned: [
    { index: 1, itemId: 29425, name: 'Celestite (Acc.)' },
    { index: 4, itemId: 29428, name: 'Celestite (Defense)' },
  ],
  sets: [
    { id: 1, name: 'Tank', slots: [
      { slot: 1, level: 1, locked: false, celestiteIndex: 4, celestiteItemId: 29428, celestiteName: 'Celestite (Defense)' },
      { slot: 2, level: 0, locked: true, celestiteIndex: 0, celestiteItemId: null, celestiteName: null },
    ] },
  ],
};

test('aepSpentForLevel matches BG-Wiki tier costs', () => {
  assert.equal(aepSpentForLevel(0), 0);
  assert.equal(aepSpentForLevel(10), 10);
  assert.equal(aepSpentForLevel(12), 14);
  assert.equal(aepSpentForLevel(25), 45);
  assert.equal(aepSpentForLevel(30), 60);
  assert.equal(aepSpentForLevel(50), 150);
  assert.equal(aepSpentForLevel(60), 210);
});

test('summarizeAep handles ready, missing, locked, and not_captured states', () => {
  assert.equal(summarizeAep(null).state, 'missing');
  assert.equal(summarizeAep({ unlocked: false, unspent: null, upgrades: [] }).state, 'locked');
  assert.equal(summarizeAep({ unlocked: true, unspent: null, upgrades: [] }).state, 'not_captured');
  const s = summarizeAep(SAMPLE_AEP);
  assert.equal(s.state, 'ready');
  assert.equal(s.unspent, 60);
  assert.equal(s.cap, 1000);
  assert.equal(s.maxedCount, 1);
  assert.equal(s.upgrades[0].bonusText, '+250 HP');
  assert.equal(s.upgrades[0].nextCostText, '6P');
  assert.equal(s.upgrades[1].bonusText, '+24 MP');
  assert.equal(s.upgrades[2].isMaxed, true);
  assert.equal(s.upgrades[2].nextCostText, 'MAX');
  assert.equal(aepBonusText({ id: 18, level: 25 }), '+25 Magic Skills');
});

test('summarizeCelestite handles ready, missing, locked, and pads to 4 slots', () => {
  assert.equal(summarizeCelestite(null).state, 'missing');
  assert.equal(summarizeCelestite({ unlocked: false, owned: [], sets: [] }).state, 'locked');
  assert.equal(summarizeCelestite({ unlocked: true, owned: [], sets: [] }).state, 'not_captured');
  const s = summarizeCelestite(SAMPLE_CEL);
  assert.equal(s.state, 'ready');
  assert.equal(s.ownedCount, 2);
  assert.equal(s.maxSlots, 4);
  assert.equal(s.sets[0].slots.length, 4);
  assert.equal(s.sets[0].slots[0].celestiteName, 'Celestite (Defense)');
  assert.equal(s.sets[0].slots[3].locked, true);
});

test('changes.js diffs Alter Ego Points and Celestite', () => {
  const prev = takeSnapshot({ alterEgoPoints: SAMPLE_AEP, celestite: SAMPLE_CEL });
  const nextAep = structuredClone(SAMPLE_AEP);
  nextAep.unspent = 54;
  nextAep.upgrades[0].level = 51;
  const nextCel = structuredClone(SAMPLE_CEL);
  nextCel.owned.push({ index: 2, itemId: 29426, name: 'Celestite (Evasion)' });
  nextCel.sets[0].slots[0].celestiteName = 'Celestite (Acc.)';
  const curr = takeSnapshot({ alterEgoPoints: nextAep, celestite: nextCel });
  const d = diffSnapshots(prev, curr, {});
  const aepGrp = d.groups.find((g) => g.key === 'alter_ego_points');
  const celGrp = d.groups.find((g) => g.key === 'celestite');
  assert.ok(aepGrp && aepGrp.items.length === 2);
  assert.ok(celGrp && celGrp.items.length === 2);
});
