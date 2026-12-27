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

test("v1.5.2: real reference data, Scratcht copy - counts and elements", async () => {
  const fs = await import("node:fs");
  const dir = "/workspace/v152/data/";
  if (!fs.existsSync(dir + "spells.json")) return;
  const spells = ref("spells.json"), en = ref("enums.json");
  const spj = JSON.parse(fs.readFileSync(dir + "spells.json", "utf8"));
  const st = JSON.parse(fs.readFileSync(dir + "status.json", "utf8"));
  assert.equal(spj.spellIds.length, 188);
  const levels = new Map(st.jobLevels.map((x) => [x.id, x.level]));
  const j = joinSpells(spells, new Set(spj.spellIds), en, levels);
  const got = Object.fromEntries(j.jobs.map((g) => [g.abbr, g.buyable + " of " + g.spells.length]));
  assert.equal(got.RDM, "25 of 36");
  assert.equal(got.BLM, "21 of 59");
  assert.equal(got.WHM, "13 of 47");
  assert.equal(got.NIN, "14 of 31");
  assert.deepEqual(j.jobs.filter((g) => opensByDefault(g, st.mainJob.id)).map((g) => g.abbr), ["RDM"]);
  for (const g of j.jobs) for (const s of g.spells) assert.match(s.jobsText, /^[A-Z]{3} \d+( · [A-Z]{3} \d+)*$/);
  const unl = spellElements(j.jobs.flatMap((g) => g.spells), en);
  assert.ok(unl.length >= 2 && unl.every((e) => typeof e === "string"));
  console.log("Scratcht unlearned elements:", unl.join(", "));
});
