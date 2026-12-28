// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Site 1.5.2: Spells tab - Usable By on unlearned spells, main-job-only auto-open, sorting, element lists.
import test from "node:test";
import assert from "node:assert/strict";
import { joinSpells, compareUsableBy, spellElements, opensByDefault } from "../web/js/lib/joins.js";
import { ref } from "./helpers.mjs";

const enums = {
  records: {
    jobs: { 3: { en: "White Mage", abbr: "WHM" }, 4: { en: "Black Mage", abbr: "BLM" }, 5: { en: "Red Mage", abbr: "RDM" }, 7: { en: "Paladin", abbr: "PLD" } },
    elements: { 0: { en: "Fire" }, 1: { en: "Ice" }, 6: { en: "Light" }, 7: { en: "Dark" }, 15: { en: "None" } },
  },
};
const sp = (id, en, type, levels, element = 6) => ({ id, en, type, skill: 1, element, mp_cost: 8, cast_time: 2, levels });
const refDoc = {
  records: [
    sp(1, "Cure", "WhiteMagic", { 3: 1, 5: 3, 7: 5 }),
    sp(2, "Dia", "WhiteMagic", { 3: 3, 5: 6 }, 6),
    sp(3, "Stone", "BlackMagic", { 4: 1, 5: 4 }, 3),
    sp(4, "Poison", "BlackMagic", { 4: 5, 5: 5 }, 7),
    sp(5, "Bio", "BlackMagic", { 4: 10, 5: 10 }, 7),
    sp(6, " learned", "WhiteMagic", { 3: 40 }),
  ],
};
// element 3 is not in the small enums: name falls back to null, which is fine for these checks.

test("v1.5.2: unlearned spells carry Usable By in the learned-tab format", () => {
  const j = joinSpells(refDoc, new Set([6]), enums, new Map([[5, 20]]));
  const rdm = j.jobs.find((g) => g.id === 5);
  const cure = rdm.spells.find((s) => s.name === "Cure");
  assert.equal(cure.jobsText, "WHM 1 · RDM 3 · PLD 5");
  assert.deepEqual(cure.jobs.map((x) => x.abbr), ["WHM", "RDM", "PLD"]);
  // same text as the learned row would show
  const learned = joinSpells(refDoc, new Set([1]), enums, null).categories.find((c) => c.type === "WhiteMagic").rows.find((r) => r.name === "Cure");
  assert.equal(cure.jobsText, learned.jobsText);
});

test("v1.5.2: compareUsableBy orders by the shown job list, level by level, then job id", () => {
  const row = (jobs) => ({ jobs: jobs.map(([id, level]) => ({ id, level })) });
  assert.ok(compareUsableBy(row([[3, 1]]), row([[5, 3]])) < 0);
  assert.ok(compareUsableBy(row([[3, 5]]), row([[5, 5]])) < 0);            // same level: lower job id first
  assert.ok(compareUsableBy(row([[3, 1], [5, 9]]), row([[3, 1], [5, 12]])) < 0);
  assert.ok(compareUsableBy(row([[3, 1]]), row([[3, 1], [5, 4]])) < 0);    // shorter list first when it is a prefix
  assert.equal(compareUsableBy(row([[3, 1]]), row([[3, 1]])), 0);
  assert.ok(compareUsableBy({ jobs: [] }, row([[3, 1]])) > 0);
});

test("v1.5.2: only the current main job opens, and only if it has unlearned spells", () => {
  const j = joinSpells(refDoc, new Set([6]), enums, new Map([[3, 62], [4, 66], [5, 99]]));
  const open = (main) => j.jobs.filter((g) => opensByDefault(g, main)).map((g) => g.abbr);
  assert.deepEqual(open(5), ["RDM"]);
  assert.deepEqual(open(4), ["BLM"]);
  assert.deepEqual(open(7), ["PLD"]);        // PLD has unlearned Cure, so it opens when PLD is main
  assert.deepEqual(open(99), []);         // a main job with no unlearned group: none open
  assert.deepEqual(open(null), []);
  assert.deepEqual(open(undefined), []);
  // main job with every spell learned: no group for it, nothing opens
  const all = joinSpells(refDoc, new Set([1, 2, 3, 4, 5, 6]), enums, new Map([[5, 99]]));
  assert.deepEqual(all.jobs.filter((g) => opensByDefault(g, 5)), []);
  // a job with unlearned spells above its level still opens when it is the main job
  const low = joinSpells(refDoc, new Set([6]), enums, new Map([[4, 1]]));
  assert.equal(low.jobs.filter((g) => opensByDefault(g, 4)).length, 1);
});

test("v1.5.2: spellElements lists only elements present, in enums order", () => {
  const rows = [{ element: "Dark" }, { element: "Fire" }, { element: null }, { element: "Dark" }, { element: "Light" }];
  assert.deepEqual(spellElements(rows, enums), ["Fire", "Light", "Dark"]);
  assert.deepEqual(spellElements([], enums), []);
  assert.deepEqual(spellElements([{ element: "Zzz" }, { element: "Fire" }], enums), ["Fire", "Zzz"]);
});

test("v1.5.2: repo reference data with a synthetic learned set and job levels", () => {
  const spells = ref("spells.json"), en = ref("enums.json");
  // Synthetic character: every spell whose id is not divisible by 3 is learned; main job BLM.
  const learned = new Set(spells.records.filter((r) => r.type !== "Trust" && r.id % 3 !== 0).map((r) => r.id));
  const levels = new Map([[3, 40], [4, 50], [5, 60], [13, 30]]);
  const j = joinSpells(spells, learned, en, levels);
  const jobAbbr = new Set(Object.values(en.records.jobs).map((x) => x.abbr));
  const elemNames = new Set(Object.values(en.records.elements).map((x) => x.en));

  // Usable By: every unlearned spell lists every job that learns it, with that job's level, lowest level first
  const byId = new Map(spells.records.map((r) => [r.id, r]));
  let checked = 0;
  for (const g of j.jobs) for (const s of g.spells) {
    assert.ok(!learned.has(s.id));
    const parts = s.jobsText.split(" · ").map((p) => p.split(" "));
    assert.equal(parts.length, Object.keys(byId.get(s.id).levels).length, s.name);
    for (const [abbr, lvl] of parts) {
      assert.ok(jobAbbr.has(abbr), abbr);
      const id = Object.keys(en.records.jobs).find((k) => en.records.jobs[k].abbr === abbr);
      assert.equal(Number(lvl), byId.get(s.id).levels[id], s.name + " " + abbr);
    }
    const lv = parts.map((p) => Number(p[1]));
    assert.deepEqual(lv, lv.slice().sort((a, b) => a - b), s.name);
    assert.equal(s.jobsText, s.jobs.map((x) => x.abbr + " " + x.level).join(" · "));
    assert.ok(parts.some(([abbr]) => abbr === g.abbr), s.name + " listed under " + g.abbr);
    checked++;
  }
  assert.ok(checked > 0);
  // the same text the learned tabs show for a learned spell
  for (const c of j.categories) for (const r of c.rows) assert.equal(r.jobsText, r.jobs.map((x) => x.abbr + " " + x.level).join(" · "));

  // element list: only elements present, each a known element name, in enums element order
  const order = new Map(Object.entries(en.records.elements).map(([id, e]) => [e.en, Number(id)]));
  const unlearned = j.jobs.flatMap((g) => g.spells);
  const lists = [spellElements(unlearned, en), ...j.categories.map((c) => spellElements(c.rows, en))];
  for (const [k, list] of lists.entries()) {
    const rows = k === 0 ? unlearned : j.categories[k - 1].rows;
    assert.deepEqual(new Set(list), new Set(rows.map((r) => r.element).filter(Boolean)));
    assert.ok(list.every((e) => elemNames.has(e)));
    const ids = list.map((e) => order.get(e));
    assert.deepEqual(ids, ids.slice().sort((a, b) => a - b));
  }
  assert.deepEqual(spellElements([], en), []);

  // main-job-only opening
  const open = (jj, main) => jj.jobs.filter((g) => opensByDefault(g, main)).map((g) => g.abbr);
  assert.ok(j.jobs.filter((g) => g.buyable > 0).length > 1, "several jobs have spells at or under level");
  assert.deepEqual(open(j, 4), ["BLM"]);
  assert.deepEqual(open(j, 3), ["WHM"]);
  assert.deepEqual(open(j, null), []);
  // main job PLD with every PLD spell learned: PLD has no unlearned group, so none opens
  const pldIds = spells.records.filter((r) => r.type !== "Trust" && r.levels && r.levels["7"] !== undefined).map((r) => r.id);
  assert.ok(pldIds.length > 0);
  const pldDone = joinSpells(spells, new Set([...learned, ...pldIds]), en, new Map([[7, 50]]));
  assert.ok(!pldDone.jobs.some((g) => g.abbr === "PLD"));
  assert.ok(pldDone.jobs.length > 0, "other jobs still have unlearned spells");
  assert.deepEqual(open(pldDone, 7), []);
});
