// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  RADAR_AXES,
  CELESTITE_EFFECTS,
  celestiteBonus,
  scoreBaseAxes,
  scoreAscensionLayer,
  summarizeSynergy,
  scoreLineupRadar,
  SCRIPT_NAME_RE,
  isStandardScriptName,
  parseScriptFilename,
  parseTrustScript,
  FFXI_JOB_CODES,
  scriptCharacterKey,
  isScriptForCharacter,
  hasTrustSummonLine,
  PLAYER_ROLES,
  playerRoleProfile,
  findDuplicateTrusts,
  formatWindowerScript,
  slugifyLineupName,
  normalizeLineupSlug,
} from "../web/js/lib/lineup-radar.js";
import { scriptFilename, execScript } from "../web/js/lib/lineups.js";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const LDIR = path.join(HERE, "..", "web", "ref", "lineups");
const rd = (f) => JSON.parse(fs.readFileSync(path.join(LDIR, f), "utf8"));

const TRUSTS = rd("trust_features.json");
const JOBS = rd("job_profiles.json");
const SYNERGY = rd("synergy_pairs.json");
const FACTORS = rd("scoring_factors.json");
const BY_NAME = new Map(TRUSTS.records.map((r) => [r.name, r]));
const RDM = JOBS.jobs.find((j) => j.job === "RDM");
const WAR = JOBS.jobs.find((j) => j.job === "WAR");

const SCRATCHT_AEP = {
  unlocked: true,
  unspent: 0,
  cap: 1000,
  totalSpent: 420,
  upgrades: [
    { id: 8, name: "Max HP", level: 50, maxLevel: 60, gainPerLevel: 5, totalBonus: 250 },
    { id: 9, name: "Max MP", level: 12, maxLevel: 60, gainPerLevel: 2, totalBonus: 24 },
    { id: 10, name: "STR", level: 10, maxLevel: 60, gainPerLevel: 1, totalBonus: 10 },
    { id: 11, name: "DEX", level: 10, maxLevel: 60, gainPerLevel: 1, totalBonus: 10 },
    { id: 12, name: "VIT", level: 30, maxLevel: 60, gainPerLevel: 1, totalBonus: 30 },
    { id: 13, name: "AGI", level: 10, maxLevel: 60, gainPerLevel: 1, totalBonus: 10 },
    { id: 14, name: "INT", level: 30, maxLevel: 60, gainPerLevel: 1, totalBonus: 30 },
    { id: 15, name: "MND", level: 30, maxLevel: 60, gainPerLevel: 1, totalBonus: 30 },
    { id: 16, name: "CHR", level: 1, maxLevel: 60, gainPerLevel: 1, totalBonus: 1 },
    { id: 17, name: "Combat Skills", level: 0, maxLevel: 60, gainPerLevel: 1, totalBonus: 0 },
    { id: 18, name: "Magic Skills", level: 25, maxLevel: 60, gainPerLevel: 1, totalBonus: 25 },
  ],
};

const SCRATCHT_CELESTITE = {
  unlocked: true,
  owned: [
    { index: 1, itemId: 29425, name: "Celestite (Acc.)" },
    { index: 2, itemId: 29426, name: "Celestite (Evasion)" },
    { index: 3, itemId: 29427, name: "Celestite (Attack)" },
    { index: 4, itemId: 29428, name: "Celestite (Defense)" },
    { index: 5, itemId: 29429, name: "Celestite (M. Atk.)" },
    { index: 6, itemId: 29430, name: "Celestite (M. Def.)" },
  ],
  sets: [
    { id: 1, name: "Tank", slots: [{ slot: 1, level: 1, locked: false, celestiteName: "Celestite (Defense)" }] },
    { id: 2, name: "Melee Fighter", slots: [{ slot: 1, level: 1, locked: false, celestiteName: "Celestite (Acc.)" }] },
    { id: 3, name: "Ranged Fighter", slots: [{ slot: 1, level: 1, locked: false, celestiteName: "Celestite (Acc.)" }] },
    { id: 4, name: "Offensive Caster", slots: [{ slot: 1, level: 1, locked: false, celestiteName: "Celestite (M. Atk.)" }] },
    { id: 5, name: "Healer", slots: [{ slot: 1, level: 1, locked: false, celestiteName: "Celestite (M. Def.)" }] },
    { id: 6, name: "Support", slots: [{ slot: 1, level: 1, locked: false, celestiteName: "Celestite (Evasion)" }] },
  ],
};

test("RADAR_AXES has 6 axes and scores are deterministic & clamped 0..100", () => {
  assert.equal(RADAR_AXES.length, 6);
  const picks = ["Valaineral", "Apururu (UC)", "Koru-Moru", "Shantotto II", "Zeid II"].map((n) => BY_NAME.get(n));
  const a = scoreBaseAxes(picks, { jobProfile: RDM, factors: FACTORS });
  const b = scoreBaseAxes(picks, { jobProfile: RDM, factors: FACTORS });
  assert.deepEqual(a, b);
  for (const ax of RADAR_AXES) {
    assert.ok(Number.isInteger(a[ax.key]), `${ax.key} should be integer`);
    assert.ok(a[ax.key] >= 0 && a[ax.key] <= 100, `${ax.key}=${a[ax.key]} out of 0..100`);
  }
});

test("Buffs & Support deduplicates redundant Haste II (two Haste II casters do not double-count)", () => {
  const km = BY_NAME.get("Koru-Moru"); // haste_ii, refresh_ii
  const king = BY_NAME.get("King of Hearts"); // haste_ii, refresh_ii
  const oneHaste = scoreBaseAxes([km], { jobProfile: WAR });
  const twoHaste = scoreBaseAxes([km, king], { jobProfile: WAR });
  // Neither adds a second haste_ii or second refresh_ii
  assert.equal(oneHaste.buffs, twoHaste.buffs, "Redundant Haste II / Refresh II must not double-count");
});

test("Ascension & Celestite honest mapping: Healer M. Def. boosts Survivability (not Healing); Special excluded; Combat Skills Lv 0 adds 0", () => {
  // Healer-only with Celestite (M. Def.) and no AEP -> Survivability boosted, Healing boost = 0
  const apu = [BY_NAME.get("Apururu (UC)")];
  const baseHealer = scoreBaseAxes(apu, { jobProfile: WAR });
  const ascCelOnly = scoreAscensionLayer(apu, baseHealer, { aepDoc: null, celestiteDoc: SCRATCHT_CELESTITE });
  assert.equal(ascCelOnly.available, true);
  assert.ok(ascCelOnly.boosts.survivability > 0, "Healer Celestite (M. Def.) must boost Survivability");
  assert.equal(ascCelOnly.boosts.healing, 0, "Healer Celestite (M. Def.) must NOT boost Healing & Recovery");

  // Special trust (Star Sibyl) receives NO Celestite bonuses
  const sibyl = [BY_NAME.get("Star Sibyl")];
  const baseSibyl = scoreBaseAxes(sibyl, { jobProfile: WAR });
  const ascSibyl = scoreAscensionLayer(sibyl, baseSibyl, { aepDoc: null, celestiteDoc: SCRATCHT_CELESTITE });
  assert.deepEqual(ascSibyl.specialExcluded, ["Star Sibyl"]);
  for (const ax of RADAR_AXES) assert.equal(ascSibyl.boosts[ax.key], 0, `Special trust must get 0 Celestite boost on ${ax.key}`);

  // Full Scratcht AEP + Celestite on balanced lineup: Combat Skills +0 shown honestly
  const picks = ["Valaineral", "Apururu (UC)", "Koru-Moru", "Shantotto II", "Star Sibyl"].map((n) => BY_NAME.get(n));
  const res = scoreLineupRadar(picks, {
    jobProfile: RDM,
    jobCode: "RDM",
    synergySpec: SYNERGY,
    factors: FACTORS,
    aepDoc: SCRATCHT_AEP,
    celestiteDoc: SCRATCHT_CELESTITE,
  });
  assert.equal(res.ascension.available, true);
  assert.ok(res.ascension.axisNotes.physical.some((s) => s.includes("Combat Skills +0")), "Combat Skills +0 must be shown honestly");
  assert.ok(res.ascension.axisNotes.survivability.some((s) => s.includes("+50 Def")), "Tank Defense +50 Def shown");
  assert.ok(res.ascension.axisNotes.survivability.some((s) => s.includes("+10 MDB")), "Healer M. Def. +10 MDB shown on Survivability");
  assert.ok(res.ascension.axisNotes.magic.some((s) => s.includes("+30 MAB")), "Offensive Caster M. Atk. +30 MAB shown on Magic");
  assert.deepEqual(res.ascension.specialExcluded, ["Star Sibyl"]);
});

test("Fervor and Conceal Celestite are qualitative badges only (0 numeric boost)", () => {
  const b1 = celestiteBonus("Celestite (Fervor)", 1, "Tank");
  const b2 = celestiteBonus("Celestite (Conceal)", 2, "Healer");
  assert.equal(b1.qualitative, true);
  assert.equal(b1.value, null);
  assert.equal(b2.qualitative, true);
  const celQual = {
    unlocked: true,
    owned: [],
    sets: [{ id: 1, name: "Tank", slots: [{ slot: 1, level: 1, locked: false, celestiteName: "Celestite (Fervor)" }] }],
  };
  const tank = [BY_NAME.get("Valaineral")];
  const base = scoreBaseAxes(tank, { jobProfile: WAR });
  const asc = scoreAscensionLayer(tank, base, { aepDoc: null, celestiteDoc: celQual });
  assert.equal(asc.boosts.survivability, 0);
  assert.ok(asc.qualitativeBadges.some((s) => s.includes("Fervor")));
});

test("Missing or locked AEP and Celestite fall back cleanly to Base layer only", () => {
  const picks = ["Valaineral", "Apururu (UC)", "Koru-Moru", "Shantotto II", "Zeid II"].map((n) => BY_NAME.get(n));
  const resMissing = scoreLineupRadar(picks, { jobProfile: RDM, aepDoc: null, celestiteDoc: null });
  assert.equal(resMissing.ascension.available, false);
  assert.deepEqual(resMissing.ascension.scores, resMissing.base);

  const resLocked = scoreLineupRadar(picks, {
    jobProfile: RDM,
    aepDoc: { unlocked: false, upgrades: [] },
    celestiteDoc: { unlocked: false, sets: [] },
  });
  assert.equal(resLocked.ascension.available, false);
  assert.deepEqual(resLocked.ascension.scores, resLocked.base);
});

test("Synergy badge summarizes pairs, SC->MB chains, and job reactions", () => {
  const picks = ["Curilla", "Rainemard", "Apururu (UC)", "Ayame", "Shantotto II"].map((n) => BY_NAME.get(n));
  const syn = summarizeSynergy(picks, { jobCode: "RDM", synergySpec: SYNERGY });
  assert.ok(syn.pairs.some((p) => p.id === "rainemard_curilla"), "Should detect Rainemard + Curilla pair");
  assert.equal(syn.hasScMb, true, "Should detect Ayame -> Shantotto II SC->MB chain");
  assert.ok(syn.label.includes("pair") && syn.label.includes("SC→MB"));
});

test("SCRIPT_NAME_RE matches scriptFilename() outputs and rejects non-standard/traversal names", () => {
  const good = [
    scriptFilename("Scratcht", "RDM", "Escha - Zi'Tah", 1),
    scriptFilename("Scratcht", "RDM", "Ambuscade", 2),
    scriptFilename("Scratcht", "WHM", "EXP", 1),
    "scratcht-rdm-escha-zitah.txt",
    "scratcht-rdm-ambuscade-3.txt",
  ];
  for (const name of good) {
    assert.ok(SCRIPT_NAME_RE.test(name), `Expected valid: ${name}`);
    assert.equal(isStandardScriptName(name), true);
    const parsed = parseScriptFilename(name);
    assert.ok(parsed && parsed.character === "scratcht");
  }
  assert.equal(parseScriptFilename("scratcht-rdm-ambuscade-2.txt").index, 2);
  assert.equal(parseScriptFilename("scratcht-rdm-ambuscade-2.txt").situation, "ambuscade");

  const bad = [
    "trust-default.txt",
    "whm_trusts.txt",
    "Scratcht-RDM-Exp.txt",
    "../scratcht-rdm-exp.txt",
    "sub/scratcht-rdm-exp.txt",
    "scratcht-rdm-exp.lua",
    "scratcht-rdm.txt",
    "scratcht-rdm-.txt",
    "scratcht rdm exp.txt",
    "",
  ];
  for (const name of bad) {
    assert.equal(isStandardScriptName(name), false, `Expected invalid: ${name}`);
  }
});

test("parseTrustScript round-trips execScript() and handles comments/whitespace", () => {
  const names = ["Valaineral", "Apururu (UC)", "Koru-Moru", "Shantotto II", "Zeid II"];
  const text = "// comment line\n" + execScript(names) + "\n\n# another comment\n";
  const parsed = parseTrustScript(text);
  assert.deepEqual(parsed.trusts, names);
  assert.equal(parsed.ignoredLines, 0);
});

const EXPECTED_JOB_CODES = [
  "war", "mnk", "whm", "blm", "rdm", "thf", "pld", "drk", "bst", "brd", "rng",
  "sam", "nin", "drg", "smn", "blu", "cor", "pup", "dnc", "sch", "geo", "run",
];

test("v1.3.1: FFXI_JOB_CODES has the 22 job abbreviations from ref/lineups/job_profiles.json", () => {
  const here = path.dirname(fileURLToPath(import.meta.url));
  const ref = JSON.parse(fs.readFileSync(path.join(here, "..", "web", "ref", "lineups", "job_profiles.json"), "utf8"));
  const refJobs = ref.jobs.map((j) => j.job.toLowerCase());
  assert.equal(EXPECTED_JOB_CODES.length, 22);
  assert.deepEqual([...FFXI_JOB_CODES], EXPECTED_JOB_CODES);
  assert.deepEqual([...refJobs].sort(), [...EXPECTED_JOB_CODES].sort());
  for (const job of EXPECTED_JOB_CODES) {
    assert.ok(isStandardScriptName(`scratcht-${job}-escha-zitah.txt`), job);
  }
});

test("v1.3.1: SCRIPT_NAME_RE rejects non-job second segments (equipset scripts)", () => {
  for (const bad of [
    "blm-equipset-5.txt", "blm-equipset-seer.txt", "rdm-equipset-jakhri.txt", "scratcht-equipset-test.txt",
    "scratcht-foo-escha.txt", "scratcht-rd-escha.txt", "scratcht-rdmx-escha.txt",
  ]) {
    assert.equal(isStandardScriptName(bad), false, `Expected invalid: ${bad}`);
    assert.equal(parseScriptFilename(bad), null);
  }
});

test("v1.3.1: character key + per-character script check keep all jobs of that character", () => {
  assert.equal(scriptCharacterKey("Scratcht"), "scratcht");
  assert.equal(scriptCharacterKey(""), "");
  assert.equal(isScriptForCharacter("scratcht-blm-wajaom.txt", "Scratcht"), true);
  assert.equal(isScriptForCharacter("scratcht-whm-trusts.txt", "scratcht"), true);
  assert.equal(isScriptForCharacter("otherchar-rdm-escha.txt", "Scratcht"), false);
  assert.equal(isScriptForCharacter("otherchar-rdm-escha.txt", ""), true);
  assert.equal(isScriptForCharacter("blm-equipset-5.txt", "blm"), false);
});

test("v1.3.1: hasTrustSummonLine detects trust-summon lines and ignores comments / equipset commands", () => {
  assert.equal(hasTrustSummonLine('input /ma "Valaineral" <me>\nwait 6\n'), true);
  assert.equal(hasTrustSummonLine("  INPUT /MA 'Koru-Moru' <me> ; note\r\n"), true);
  assert.equal(hasTrustSummonLine("input /ma Shantotto <me>"), true);
  assert.equal(hasTrustSummonLine("input /equipset 5\n"), false);
  assert.equal(hasTrustSummonLine('// input /ma "Valaineral" <me>\n'), false);
  assert.equal(hasTrustSummonLine('input /ma "Valaineral" <t>\n'), false);
});

test("v1.4.0 PLAYER_ROLES includes all 6 roles including Support and affects radar honestly", () => {
  const ids = PLAYER_ROLES.map((r) => r.id);
  assert.deepEqual(ids, ["Tank", "Melee Fighter", "Ranged Fighter", "Offensive Caster", "Healer", "Support"]);
  const sample = [
    { name: "Valaineral", role: "Tank", tags: { enmity_tools: true, tank_defensive: true } },
    { name: "Apururu (UC)", role: "Healer", tags: { cure_tier_6: true, curaga: true, na_spells: true } },
    { name: "Zeid II", role: "Melee Fighter", tags: { sc_ws: true, stun: true } },
  ];
  const sup = scoreLineupRadar(sample, { jobProfile: playerRoleProfile("Support", { job: "RDM" }), jobCode: "RDM" });
  const mel = scoreLineupRadar(sample, { jobProfile: playerRoleProfile("Melee Fighter", { job: "RDM" }), jobCode: "RDM" });
  assert.ok(sup.base.buffs > mel.base.buffs, "Support role lifts Buffs & Support");
  assert.ok(mel.base.physical > sup.base.physical, "Melee role lifts Physical Offense");
});

test("v1.4.0 findDuplicateTrusts, slugifyLineupName, and formatWindowerScript", () => {
  assert.deepEqual(findDuplicateTrusts(["Mnejing", "Valaineral", "mnejing", "Zeid II", "Cherukiki"]), ["Mnejing"]);
  assert.deepEqual(findDuplicateTrusts(["Mnejing", "Valaineral", "Apururu (UC)", "Cherukiki", "Zeid II"]), []);
  assert.equal(slugifyLineupName("Escha Zi'Tah Solo!"), "escha-zi-tah-solo");
  const txt = formatWindowerScript(["Mnejing", "Valaineral", "Apururu (UC)", "Cherukiki", "Zeid II"]);
  assert.equal(txt.endsWith('input /ma "Zeid II" <me>\n'), true);
  assert.equal(txt.includes("wait 6\n\n"), false);
  assert.equal(txt.split("wait 6").length - 1, 4);
});

test("normalizeLineupSlug strips duplicate <char>-<job>- prefix and .txt (v1.5.0)", () => {
  assert.equal(normalizeLineupSlug("htm2", "Scratcht", "rdm"), "htm2");
  assert.equal(normalizeLineupSlug("scratcht-rdm-htm2", "Scratcht", "rdm"), "htm2");
  assert.equal(normalizeLineupSlug("scratcht-rdm-htm2.txt", "Scratcht", "rdm"), "htm2");
  assert.equal(normalizeLineupSlug("SCRATCHT-RDM-htm2", "Scratcht", "rdm"), "htm2");
  assert.equal(normalizeLineupSlug("scratcht-rdm-scratcht-rdm-htm2.txt", "Scratcht", "rdm"), "htm2");
});

test("v1.5.1: Selh'teus survives formatWindowerScript -> parseTrustScript round trip", () => {
  const names = ["Valaineral", "Apururu (UC)", "Koru-Moru", "Selh'teus", "Ullegore"];
  const text = formatWindowerScript(names);
  const expected = [
    'input /ma "Valaineral" <me>', "wait 6",
    'input /ma "Apururu (UC)" <me>', "wait 6",
    'input /ma "Koru-Moru" <me>', "wait 6",
    'input /ma "Selh\'teus" <me>', "wait 6",
    'input /ma "Ullegore" <me>', "",
  ].join("\n");
  assert.equal(text, expected);
  assert.deepEqual(parseTrustScript(text).trusts, names);
  assert.equal(hasTrustSummonLine(text), true);
});
