// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import test from "node:test";
import assert from "node:assert/strict";
import { joinSpells, SPELL_CATEGORIES } from "../web/js/lib/joins.js";
import { normalizeState } from "../web/js/lib/state.js";
import { data, ref } from "./helpers.mjs";

const enums = {
  records: {
    jobs: { 3: { en: "White Mage", abbr: "WHM" }, 4: { en: "Black Mage", abbr: "BLM" }, 5: { en: "Red Mage", abbr: "RDM" } },
    elements: { 0: { en: "Fire" }, 6: { en: "Light" }, 15: { en: "None" } },
  },
};
const sp = (id, en, type, levels, extra = {}) => ({ id, en, type, skill: 1, element: 6, mp_cost: 8, cast_time: 2, levels, ...extra });
const refDoc = {
  records: [
    sp(1, "Cure", "WhiteMagic", { 5: 3, 3: 1 }),
    sp(2, "Cure II", "WhiteMagic", { 3: 11, 5: 14 }),
    sp(3, "Cure III", "WhiteMagic", { 3: 21, 5: 26 }),
    sp(4, "Dia", "WhiteMagic", { 3: 3, 5: 3 }),
    sp(10, "Fire", "BlackMagic", { 4: 13, 5: 19 }, { element: 0, mp_cost: 7, cast_time: 0.5 }),
    sp(11, "Stone", "BlackMagic", { 4: 1, 5: 4 }),
    sp(20, "Utsusemi: Ichi", "Ninjutsu", { 13: 12 }),
    sp(30, "Odd", "BlackMagic", {}),
    sp(900, "Some Trust", "Trust", { 3: 1, 4: 1 }),
  ],
};

test("categories: the seven spell types in order, Trust left out", () => {
  assert.deepEqual(SPELL_CATEGORIES.map(([t]) => t), ["WhiteMagic", "BlackMagic", "BardSong", "Ninjutsu", "SummonerPact", "BlueMagic", "Geomancy"]);
  const j = joinSpells(refDoc, new Set([900]), enums, new Map());
  assert.deepEqual(j.categories.map((c) => c.type), SPELL_CATEGORIES.map(([t]) => t));
  assert.ok(j.categories.every((c) => c.rows.every((r) => r.type !== "Trust")));
  assert.ok(j.jobs.every((g) => g.spells.every((s) => s.type !== "Trust")));
});

test("learned rows: per-category counts, lowest level first, jobs and fields from the record", () => {
  const j = joinSpells(refDoc, new Set([1, 2, 10, 20, 30]), enums, new Map());
  const by = Object.fromEntries(j.categories.map((c) => [c.type, c]));
  assert.deepEqual([by.WhiteMagic.rows.length, by.WhiteMagic.total, by.BlackMagic.rows.length, by.BlackMagic.total, by.Ninjutsu.rows.length, by.BardSong.rows.length], [2, 4, 2, 3, 1, 0]);
  assert.deepEqual(by.WhiteMagic.rows.map((r) => r.name), ["Cure", "Cure II"]);
  assert.equal(by.WhiteMagic.rows[0].jobsText, "WHM 1 · RDM 3");   // sorted by level, then job id
  assert.deepEqual(by.WhiteMagic.rows[0].jobs.map((x) => [x.id, x.level]), [[3, 1], [5, 3]]);
  const fire = by.BlackMagic.rows.find((r) => r.name === "Fire");
  assert.deepEqual([fire.element, fire.mp, fire.cast], ["Fire", 7, 0.5]);
  assert.equal(by.Ninjutsu.rows[0].jobsText, "Job 13 12");          // job missing from enums: shown by id, never invented
  const odd = by.BlackMagic.rows.find((r) => r.name === "Odd");
  assert.deepEqual([odd.jobsText, odd.minLevel], ["", null]);
  assert.equal(by.BlackMagic.rows.at(-1).name, "Odd");               // no level sorts last
});

test("learned ids outside the seven categories (Trust, unknown ids) are not counted in them", () => {
  const j = joinSpells(refDoc, new Set([900, 99999]), enums, new Map());
  assert.equal(j.categories.reduce((n, c) => n + c.rows.length, 0), 0);
});

test("unlearned by job: grouped by job, learn level ascending, learned spells left out", () => {
  const j = joinSpells(refDoc, new Set([1, 11]), enums, new Map());
  assert.deepEqual(j.jobs.map((g) => g.id), [3, 4, 5, 13]);
  const whm = j.jobs.find((g) => g.id === 3);
  assert.deepEqual(whm.spells.map((s) => [s.level, s.name]), [[3, "Dia"], [11, "Cure II"], [21, "Cure III"]]);
  assert.deepEqual([whm.abbr, whm.name], ["WHM", "White Mage"]);
  const rdm = j.jobs.find((g) => g.id === 5);
  assert.deepEqual(rdm.spells.map((s) => [s.level, s.name]), [[3, "Dia"], [14, "Cure II"], [19, "Fire"], [26, "Cure III"]]);
  assert.equal(j.noJob, 1);                                          // "Odd" has no job: counted, not listed
  assert.ok(!j.jobs.some((g) => g.spells.some((s) => s.name === "Odd")));
});

test("buyable: learn level at or under the character's level in that job", () => {
  const levels = new Map([[3, 11], [4, 12], [5, 99]]);
  const j = joinSpells(refDoc, new Set([1, 11]), enums, levels);
  const whm = j.jobs.find((g) => g.id === 3);
  assert.deepEqual(whm.spells.map((s) => [s.name, s.buyable]), [["Dia", true], ["Cure II", true], ["Cure III", false]]);   // 11 <= 11 counts
  assert.equal(whm.buyable, 2);
  assert.equal(whm.level, 11);
  const blm = j.jobs.find((g) => g.id === 4);
  assert.deepEqual(blm.spells.map((s) => [s.name, s.buyable]), [["Fire", false]]);                                          // 13 > 12
  assert.equal(j.jobs.find((g) => g.id === 5).buyable, 4);
  const nin = j.jobs.find((g) => g.id === 13);
  assert.deepEqual([nin.level, nin.buyable, nin.spells[0].buyable], [null, 0, false]);                                     // job level unknown: nothing marked
});

test("buyable: a job at level 0 marks nothing, an unknown level map marks nothing", () => {
  const zero = joinSpells(refDoc, new Set(), enums, new Map([[3, 0]]));
  assert.equal(zero.jobs.find((g) => g.id === 3).buyable, 0);
  const none = joinSpells(refDoc, new Set(), enums, null);
  assert.ok(none.jobs.every((g) => g.buyable === 0 && g.level === null));
});

test("levels come from status.json jobLevels through state.js, never hardcoded", () => {
  const status = { jobLevels: [{ abbr: "WHM", id: 3, level: 3 }, { abbr: "BLM", id: 4, level: 1 }, { abbr: "RDM", id: 5, level: 0 }], mainJob: { id: 5, level: 0 }, subJob: { id: 3, level: 0 } };
  const st = normalizeState({ status, spells: { spellIds: [1] } });
  assert.ok(st.learnedSpells instanceof Set && st.learnedSpells.has(1));
  const j = joinSpells(refDoc, st.learnedSpells, enums, st.jobs.levels);
  assert.deepEqual(j.jobs.find((g) => g.id === 3).spells.filter((s) => s.buyable).map((s) => s.name), ["Dia"]);
  assert.deepEqual(j.jobs.find((g) => g.id === 4).spells.filter((s) => s.buyable).map((s) => s.name), ["Stone"]);
  assert.equal(j.jobs.find((g) => g.id === 5).buyable, 0);
  assert.equal(normalizeState({ status, spells: null }).learnedSpells, null);                                               // spells.json missing
});

test("real reference data: category totals and the fixture character", () => {
  const spells = ref("spells.json"), en = ref("enums.json");
  const fx = data("spells.json");
  const j = joinSpells(spells, new Set(fx.spellIds), en, new Map([[4, 75], [5, 37]]));
  assert.deepEqual(Object.fromEntries(j.categories.map((c) => [c.type, c.total])),
    { WhiteMagic: 200, BlackMagic: 201, BardSong: 113, Ninjutsu: 43, SummonerPact: 22, BlueMagic: 196, Geomancy: 60 });
  // every learned id that is a non-Trust record lands in exactly one category
  const byId = new Map(spells.records.map((r) => [r.id, r]));
  const expect = fx.spellIds.filter((id) => byId.has(id) && byId.get(id).type !== "Trust").length;
  assert.equal(j.categories.reduce((n, c) => n + c.rows.length, 0), expect);
  // a learned spell never appears as unlearned, an unlearned one appears once per job that learns it
  const learned = new Set(fx.spellIds);
  const listed = new Map();
  for (const g of j.jobs) for (const s of g.spells) { assert.ok(!learned.has(s.id)); listed.set(s.id, (listed.get(s.id) || 0) + 1); }
  for (const [id, n] of listed) assert.equal(n, Object.keys(byId.get(id).levels).length);
  // sorted by level inside each job; buyable agrees with the level map
  for (const g of j.jobs) {
    for (let i = 1; i < g.spells.length; i++) assert.ok(g.spells[i - 1].level <= g.spells[i].level);
    for (const s of g.spells) assert.equal(s.buyable, g.level !== null && s.level <= g.level);
  }
  assert.ok(j.jobs.find((g) => g.id === 4).buyable > 0);
  // names come from enums.json
  assert.equal(j.jobs.find((g) => g.id === 4).name, "Black Mage");
});
