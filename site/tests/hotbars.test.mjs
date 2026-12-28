// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  WEAPON_SECTIONS,
  WEAPON_SKILL_ID_BY_SECTION,
  TARGET_OPTIONS,
  VALID_TARGETS,
  defaultTargetFor,
  ACTION_TYPE_LABELS,
  TARGET_LABELS,
  isRealJobFile,
  normalizeJobLevels,
  changedDirtyFiles,
  iconCategoryOf,
  iconCategories,
  filterIcons,
  filesUsingBar,
  barFilesLabel,
  generalTabEnv,
  stanceOptionsFor,
  normalizeCharOptions,
  spellAccess,
  jaAccess,
  buildRefMaps,
  resolveIconRelPath,
  formatItemCommand,
  extractScriptRef,
  resolveHotbarGrid,
  analyzeWarnings,
} from "../web/js/lib/hotbars.js";

const refMaps = buildRefMaps({
  spells: [
    { id: 1, en: "Cure", type: "WhiteMagic", levels: { "3": 1, "5": 3 } },
    { id: 2, en: "Cure II", type: "WhiteMagic", levels: { "3": 11, "5": 14 } },
    { id: 3, en: "Cure III", type: "WhiteMagic", levels: { "3": 21, "5": 26 } },
    { id: 4, en: "Cure IV", type: "WhiteMagic", levels: { "3": 41, "5": 48 } },
    { id: 23, en: "Dia", type: "WhiteMagic", levels: { "3": 3, "5": 1 } },
  ],
  jobAbilities: [
    { id: 20, en: "Chainspell", recast_id: 0, job_id: 5, level: 1, main_only: true },
    { id: 35, en: "Provoke", recast_id: 5, job_id: 1, level: 5, main_only: false },
  ],
  weaponSkills: [
    { id: 42, en: "Savage Blade", skill: 3, element: 6 },
  ],
});

describe("hotbars lib", () => {
  it("shows stance/avatar pickers only for SCH and SMN", () => {
    assert.deepEqual(stanceOptionsFor("RDM", "WHM").options, []);
    assert.deepEqual(stanceOptionsFor("SCH", "RDM").options, ["Light Arts", "Dark Arts"]);
    assert.deepEqual(stanceOptionsFor("RDM", "SCH").options, ["Light Arts", "Dark Arts"]);
    assert.ok(stanceOptionsFor("SMN", "WHM").options.includes("Carbuncle"));
    assert.ok(stanceOptionsFor("SMN", "WHM").options.includes("Atomos"));
  });

  it("applies Base -> subjob -> stance -> weapon -> General precedence and tracks hidden overrides", () => {
    const jobFile = {
      filename: "RDM.lua",
      sections: [
        { name: "Base", entries: [{ line: 1, env: "battle", bar: 1, slot: 1, type: "ma", action: "Cure", target: "stpc", title: "BaseCure" }] },
        { name: "WHM", entries: [{ line: 2, env: "battle", bar: 1, slot: 1, type: "ma", action: "Cure II", target: "stpc", title: "SubCure" }] },
        { name: "Sword", entries: [{ line: 3, env: "battle", bar: 1, slot: 1, type: "ws", action: "Savage Blade", target: "t", title: "Savage" }] },
      ],
    };
    const generalFile = {
      filename: "General.lua",
      sections: [
        { name: "Root", entries: [{ line: 4, env: "battle", bar: 1, slot: 1, type: "input", action: "/heal", target: "", title: "Heal" }] },
      ],
    };
    const g1 = resolveHotbarGrid({
      generalFile, jobFile, env: "battle", mainJob: "RDM", subJob: "WHM", weapon: "Sword",
      enableWeaponSwitching: false, hotbarCount: 6, hotbarLength: 12,
      jobLevels: { RDM: 99, WHM: 49 }, learnedSpells: new Set([1, 2]), learnedWs: new Set([42]), refMaps,
    });
    const cell = g1.cells.get("1:1");
    assert.equal(cell.active.label, "General");
    assert.deepEqual(cell.hiddenLayers.map((h) => h.label), ["Base", "WHM"]);

    // With EnableWeaponSwitching ON and no General override, Sword wins over Base and WHM
    const g2 = resolveHotbarGrid({
      generalFile: null, jobFile, env: "battle", mainJob: "RDM", subJob: "WHM", weapon: "Sword",
      enableWeaponSwitching: true, hotbarCount: 6, hotbarLength: 12,
      jobLevels: { RDM: 99, WHM: 49 }, learnedSpells: new Set([1, 2]), learnedWs: new Set([42]), refMaps,
    });
    assert.equal(g2.cells.get("1:1").active.label, "Sword");
    assert.deepEqual(g2.cells.get("1:1").hiddenLayers.map((h) => h.label), ["Base", "WHM"]);
  });

  it("evaluates consecutive ma fallback stacks in file order", () => {
    const jobFile = {
      filename: "RDM.lua",
      sections: [{
        name: "Base",
        entries: [
          { line: 1, env: "battle", bar: 1, slot: 1, type: "ma", action: "Cure IV", target: "stpc", title: "C4" },
          { line: 2, env: "battle", bar: 1, slot: 1, type: "ma", action: "Cure III", target: "stpc", title: "C3" },
          { line: 3, env: "battle", bar: 1, slot: 1, type: "ma", action: "Cure II", target: "stpc", title: "C2" },
        ],
      }],
    };
    // At RDM 30 with Cure II and Cure III learned (Cure IV requires 48) -> picks Cure III
    const g = resolveHotbarGrid({
      jobFile, env: "battle", mainJob: "RDM", hotbarCount: 6, hotbarLength: 12,
      jobLevels: { RDM: 30 }, learnedSpells: new Set([2, 3]), refMaps,
    });
    assert.equal(g.cells.get("1:1").active.entry.action, "Cure III");
    assert.equal(g.cells.get("1:1").active.dimmed, false);
    assert.equal(g.cells.get("1:1").active.stack.length, 3);
  });

  it("resolves default icons, full item commands, and script refs", () => {
    assert.equal(resolveIconRelPath({ type: "ma", action: "Cure IV", icon: "" }, refMaps), "spells/00004.png");
    assert.equal(resolveIconRelPath({ type: "ja", action: "Provoke", icon: "" }, refMaps), "abilities/00005.png");
    assert.equal(resolveIconRelPath({ type: "ws", action: "Savage Blade", icon: "" }, refMaps), "weapons/02.png");
    assert.equal(resolveIconRelPath({ type: "ma", action: "Cure IV", icon: "ffxiv/whm/cure" }, refMaps), "custom/ffxiv/whm/cure.png");
    assert.equal(formatItemCommand("Echo Drops", "me"), '/item "Echo Drops" <me>');
    assert.equal(extractScriptRef({ type: "macro", action: "exec my_trusts.txt" }), "my_trusts.txt");
    assert.equal(extractScriptRef({ type: "input", action: "//exec buff_party" }), "buff_party.txt");
  });

  it("detects warnings: malformed, out-of-range, missing icon/script, wrong-case section, duplicate spells, bar reservation", () => {
    const jobFile = {
      filename: "RDM.lua",
      sections: [
        {
          name: "Base",
          openLine: 1,
          entries: [
            { line: 2, env: "battle", bar: 9, slot: 1, type: "ma", action: "Dia", target: "t", title: "Dia", icon: "no_such_icon", issues: [] },
            { line: 3, env: "battle", bar: 1, slot: 2, type: "macro", action: "exec missing.txt", target: "", title: "Run", icon: "", issues: [] },
            { line: 4, env: "battle", bar: 1, slot: 3, type: "macro", action: "input", target: "/target <bt>", title: "", icon: "BT", issues: [{ code: "malformed_shifted", message: "shifted" }] },
          ],
        },
        {
          name: "WHM",
          openLine: 10,
          entries: [
            { line: 11, env: "battle", bar: 2, slot: 1, type: "ma", action: "Dia", target: "t", title: "Dia", icon: "", issues: [] },
          ],
        },
        { name: "sword", openLine: 15, entries: [] },
      ],
    };
    const warns = analyzeWarnings({
      jobFile,
      settings: { hotbarCount: 6, hotbarLength: 12 },
      customIcons: ["existing"],
      scripts: ["other.txt"],
      scriptsExists: true,
      options: { includeUnlearned: false, warnDuplicates: true, barReserve: { "2": "general" } },
      subJob: "WHM",
    });
    const codes = new Set(warns.map((w) => w.code));
    assert.ok(codes.has("out_of_range_bar"));
    assert.ok(codes.has("missing_icon"));
    assert.ok(codes.has("missing_script"));
    assert.ok(codes.has("malformed_shifted"));
    assert.ok(codes.has("wrong_case_section"));
    assert.ok(codes.has("duplicate_main_sub"));
    assert.ok(codes.has("bar_reserved"));
  });
});

describe("XIVHotbar2 exact weapons, stances, targets, icons, and picker/options", () => {
  it("matches XIVHotbar2 weaponskill_types exactly", () => {
    assert.ok(WEAPON_SECTIONS.includes("Hand-to-hand"));
    assert.ok(!WEAPON_SECTIONS.includes("Hand-to-Hand"));
    assert.ok(WEAPON_SECTIONS.includes("Bow"));
    assert.ok(!WEAPON_SECTIONS.includes("Archery"));
    assert.ok(!WEAPON_SECTIONS.includes("Throwing"));
    assert.equal(WEAPON_SECTIONS.length, 14);
  });

  it("offers avatar sections for SMN subjob, combined SMN/SCH, and existing file sections", () => {
    assert.equal(stanceOptionsFor("WAR", "MNK").options.length, 0);
    const smnSub = stanceOptionsFor("WHM", "SMN");
    assert.equal(smnSub.kind, "Avatar");
    assert.ok(smnSub.options.includes("Carbuncle"));

    const smnSch = stanceOptionsFor("SMN", "SCH");
    assert.equal(smnSch.kind, "Stance / Avatar");
    assert.ok(smnSch.options.includes("Light Arts"));
    assert.ok(smnSch.options.includes("Ifrit"));

    const fromFile = stanceOptionsFor("RDM", "WHM", { sections: [{ name: "Base" }, { name: "Light Arts" }] });
    assert.equal(fromFile.kind, "Stance");
    assert.deepEqual(fromFile.options, ["Light Arts"]);
  });

  it("accepts verified FFXI target placeholders including stpt, stal, lastst, party/alliance", () => {
    for (const t of ["me", "t", "st", "stpc", "stnpc", "stpt", "stal", "lastst", "bt", "pet", "p0", "p5"]) {
      assert.ok(TARGET_OPTIONS.includes(t), "dropdown missing " + t);
      assert.ok(VALID_TARGETS.has(t), "VALID_TARGETS missing " + t);
    }
    for (const t of ["a10", "a15", "a20", "a25", "ht", "ft", "r", "scan", "focust"]) {
      assert.ok(VALID_TARGETS.has(t), "VALID_TARGETS missing " + t);
    }
    assert.ok(!VALID_TARGETS.has("notatarget"));
  });

  it("computes defaultTargetFor from Windower targets bitmask without sending Cure to enemy t", () => {
    assert.equal(defaultTargetFor({ en: "Cure", targets: 63 }), "me");
    assert.equal(defaultTargetFor({ en: "Curing Waltz", targets: 63 }), "me");
    assert.equal(defaultTargetFor({ en: "Curaga", targets: 5 }), "me");
    assert.equal(defaultTargetFor({ en: "Poisona", targets: 29 }), "me");
    assert.equal(defaultTargetFor({ en: "Holy", targets: 32 }), "t");
    assert.equal(defaultTargetFor({ en: "Provoke", targets: 32 }), "t");
    assert.equal(defaultTargetFor({ en: "Berserk", targets: 1 }), "me");
    assert.equal(defaultTargetFor({ en: "Devotion", targets: 4 }), "stpt");
    assert.equal(defaultTargetFor({ en: "Raise", targets: 157 }), "t");
    assert.equal(defaultTargetFor({ en: "Valaineral", type: "Trust", targets: 1 }), "me");
  });

  it("propagates unconfirmed flag in jaAccess and maps weapon sections to skill IDs", () => {
    const unc = jaAccess({ id: 672, en: "Foot Kick", job_id: 9, level: 25, main_only: false, unconfirmed: ["job_id", "level"] }, 9, 99, 0, 0);
    assert.equal(unc.canJob, true);
    assert.equal(unc.unconfirmed, true);
    assert.equal(WEAPON_SKILL_ID_BY_SECTION["Hand-to-hand"], 1);
    assert.equal(WEAPON_SKILL_ID_BY_SECTION["Sword"], 3);
    assert.equal(WEAPON_SKILL_ID_BY_SECTION["Bow"], 25);
  });

  it("mirrors lib/ui.lua icon resolution (type item vs input /item, recast_id for ja)", () => {
    const maps = buildRefMaps({
      spells: [{ id: 23, en: "Dia", levels: { "5": 3 } }],
      jobAbilities: [{ id: 83, en: "Convert", recast_id: 49, job_id: 5, level: 40, main_only: false }],
      weaponSkills: [{ id: 42, en: "Savage Blade" }],
    });
    assert.equal(resolveIconRelPath({ type: "ma", action: "Dia" }, maps), "spells/00023.png");
    assert.equal(resolveIconRelPath({ type: "ja", action: "Convert" }, maps), "abilities/00049.png");
    assert.equal(resolveIconRelPath({ type: "ws", action: "Savage Blade" }, maps), "weapons/02.png");
    assert.equal(resolveIconRelPath({ type: "item", action: "Remedy" }, maps), "custom/item.png");
    assert.equal(resolveIconRelPath({ type: "input", action: '/item "Remedy" <me>' }, maps), "custom/gear3.png");
    assert.equal(resolveIconRelPath({ type: "gs", action: "equip idle" }, maps), "custom/gearswap.png");
    assert.equal(resolveIconRelPath({ type: "macro", action: "exec trusts.txt" }, maps), "custom/macro.png");
    assert.equal(resolveIconRelPath({ type: "ma", action: "Dia", icon: "my_icon" }, maps), "custom/my_icon.png");
  });

  it("handles spell/JA access and per-character options", () => {
    const sp = { id: 4, en: "Cure IV", levels: { "3": 41, "5": 48 } };
    const rdm30 = spellAccess(sp, 5, 30, 3, 15);
    assert.equal(rdm30.canJob, true);
    assert.equal(rdm30.atLevel, false);

    const convert = { id: 83, en: "Convert", job_id: 5, level: 40, main_only: false };
    assert.equal(jaAccess(convert, 3, 99, 5, 49).atLevel, true);
    const spAbil = { id: 16, en: "Mighty Strikes", job_id: 1, level: 1, main_only: true };
    assert.equal(jaAccess(spAbil, 5, 99, 1, 49).canJob, false);

    const opts = normalizeCharOptions({ includeUnlearned: true, warnDuplicates: false, barReserve: { "1": "general", "2": "bogus" } });
    assert.equal(opts.includeUnlearned, true);
    assert.equal(opts.warnDuplicates, false);
    assert.deepEqual(opts.barReserve, { "1": "general" });
  });
});

describe("plain either/or disk conflicts, real job files, and plain labels", () => {
  it("lists dirty files whose disk hash changed and ignores acknowledged state elsewhere", () => {
    const base = { "RDM.lua": { sha256: "aaa" }, "General.lua": { sha256: "bbb" } };
    assert.deepEqual(changedDirtyFiles(["RDM.lua", "General.lua"], base, { "RDM.lua": "aaa", "General.lua": "bbb" }), []);
    assert.deepEqual(changedDirtyFiles(["RDM.lua", "General.lua"], base, { "RDM.lua": "ccc", "General.lua": "bbb" }), ["RDM.lua"]);
    assert.deepEqual(changedDirtyFiles(["RDM.lua"], base, { "General.lua": "bbb" }), ["RDM.lua"]);
    assert.deepEqual(changedDirtyFiles([], base, { "RDM.lua": "zzz" }), []);
  });

  it("no longer exports the 3-way rebase", async () => {
    const lib = await import("../web/js/lib/hotbars.js");
    assert.equal(lib.rebaseHotbarFile, undefined);
  });

  it("counts only real job files and provides short Type/Target labels", () => {
    assert.equal(isRealJobFile("RDM.lua"), true);
    assert.equal(isRealJobFile("General.lua"), false);
    assert.equal(isRealJobFile("tester-RDM.lua"), false);
    assert.equal(ACTION_TYPE_LABELS.ma, "Spell (ma)");
    assert.equal(ACTION_TYPE_LABELS.macro, "Macro (macro)");
    assert.equal(ACTION_TYPE_LABELS.input, "Chat / Input (input)");
    for (const t of Object.keys(ACTION_TYPE_LABELS)) assert.ok(ACTION_TYPE_LABELS[t].length <= 22, t);
    assert.equal(TARGET_LABELS.t, "Current target (t)");
  });
});

describe("v1.6.1 job levels, spell stacks, fall-through, JA fallback, icon categories", () => {
  it("parses status.json jobLevels arrays and keeps a dict fallback", () => {
    const arr = normalizeJobLevels({
      jobLevels: [
        { abbr: "RDM", id: 5, level: 99 }, { abbr: "WHM", id: 3, level: 62 }, { abbr: "BLM", id: 4, level: 66 },
        { abbr: "NIN", id: 13, level: 52 }, { abbr: "PLD", id: 7, level: 0 },
      ],
      mainJob: { abbr: "RDM", level: 99 },
      subJob: { abbr: "WHM", level: 49 },
    });
    assert.equal(arr.WHM, 62); // not the capped subjob level 49
    assert.equal(arr.BLM, 66);
    assert.equal(arr.NIN, 52);
    assert.equal(arr.PLD, 0);
    const dict = normalizeJobLevels({ jobLevels: { rdm: 99, whm: 62 }, subJob: { abbr: "WHM", level: 49 } });
    assert.equal(dict.WHM, 62);
    assert.equal(dict.RDM, 99);
    const onlySub = normalizeJobLevels({ subJob: { abbr: "WHM", level: 49 } });
    assert.equal(onlySub.WHM, 49);
  });

  it("uses the full job level when a job is opened as Main", () => {
    const levels = normalizeJobLevels({
      jobLevels: [{ abbr: "RDM", id: 5, level: 99 }, { abbr: "WHM", id: 3, level: 62 }],
      mainJob: { abbr: "RDM", level: 99 }, subJob: { abbr: "WHM", level: 49 },
    });
    const jobFile = { filename: "WHM.lua", sections: [{ name: "Base", entries: [
      { env: "battle", bar: 1, slot: 1, type: "ma", action: "Cure IV", target: "stpc", title: "C4" },
    ] }] };
    // Cure IV is WHM 41: usable at WHM 62 as main, not at the capped 49? 49 >= 41 too. Use a spell needing > 49.
    const maps = buildRefMaps({ spells: [{ id: 6, en: "Cure V", levels: { "3": 61 } }] });
    const jf = { filename: "WHM.lua", sections: [{ name: "Base", entries: [
      { env: "battle", bar: 1, slot: 1, type: "ma", action: "Cure V", target: "stpc", title: "C5" },
    ] }] };
    void jobFile;
    const g = resolveHotbarGrid({ jobFile: jf, env: "battle", mainJob: "WHM", subJob: "RDM", jobLevels: levels,
      learnedSpells: new Set([6]), refMaps: maps });
    assert.equal(g.cells.get("1:1").active.passes, true);
  });

  it("matches check_spell_level: main job level when main has the spell, else capped sub level", () => {
    const cure = { id: 1, en: "Cure", levels: { "3": 5, "5": 3 } };
    // RDM main 30 / WHM sub 15: overlapping spell, main has it -> available
    assert.equal(spellAccess(cure, 5, 30, 3, 15).atLevel, true);
    // BLM main has no Cure; WHM sub level capped: BLM 20 -> sub cap 10 >= 5
    assert.equal(spellAccess(cure, 4, 20, 3, 62).atLevel, true);
    // BLM 8 -> sub cap 4 < 5
    assert.equal(spellAccess(cure, 4, 8, 3, 62).atLevel, false);
    // Main job has the spell but is below its requirement: subjob is not consulted
    const odd = { id: 999, en: "Odd", levels: { "5": 40, "3": 5 } };
    assert.equal(spellAccess(odd, 5, 30, 3, 15).atLevel, false);
    // No subjob
    assert.equal(spellAccess(cure, 4, 99, 0, 0).atLevel, false);
  });

  it("picks the first usable tier in file order and falls through unusable layers", () => {
    const jobFile = { filename: "RDM.lua", sections: [
      { name: "Base", entries: [
        { env: "battle", bar: 1, slot: 1, type: "ma", action: "Cure", target: "stpc", title: "Cure" },
        { env: "battle", bar: 1, slot: 2, type: "ja", action: "Provoke", target: "t", title: "Prov" },
      ] },
      { name: "WHM", entries: [
        { env: "battle", bar: 1, slot: 2, type: "ja", action: "Chainspell", target: "me", title: "CS" },
      ] },
    ] };
    // WHM section Chainspell is RDM? Chainspell job 5 RDM main_only. Use Provoke unlearned in WHM over Cure in Base.
    const jf = { filename: "RDM.lua", sections: [
      { name: "Base", entries: [
        { env: "battle", bar: 1, slot: 2, type: "ma", action: "Cure", target: "stpc", title: "Cure" },
      ] },
      { name: "WHM", entries: [
        { env: "battle", bar: 1, slot: 2, type: "ws", action: "Savage Blade", target: "t", title: "SB" },
        { env: "battle", bar: 1, slot: 3, type: "ja", action: "Provoke", target: "t", title: "Prov" },
      ] },
    ] };
    void jobFile;
    const g = resolveHotbarGrid({ jobFile: jf, env: "battle", mainJob: "RDM", subJob: "WHM",
      jobLevels: { RDM: 99, WHM: 49 }, learnedSpells: new Set([1]), learnedWs: new Set(), learnedAbilities: new Set(),
      capturedMainJob: "RDM", capturedSubJob: "WHM", refMaps });
    const c2 = g.cells.get("1:2");
    assert.equal(c2.active.entry.action, "Cure"); // unlearned WS in higher section falls through
    assert.equal(c2.active.section, "Base");
    assert.ok(c2.layers.some((li) => li.section === "WHM" && li.passes === false));
    const c3 = g.cells.get("1:3");
    assert.equal(c3.active.passes, false); // nothing usable underneath: shown unusable
    assert.equal(c3.active.dimmed, true);
    assert.match(c3.active.reason, /wrong job/);
  });

  it("shows an unlearned but level-appropriate spell dimmed instead of falling through", () => {
    const jf = { filename: "RDM.lua", sections: [
      { name: "Base", entries: [{ env: "battle", bar: 1, slot: 1, type: "input", action: "/heal", target: "", title: "Heal" }] },
      { name: "WHM", entries: [{ env: "battle", bar: 1, slot: 1, type: "ma", action: "Cure II", target: "stpc", title: "C2" }] },
    ] };
    const g = resolveHotbarGrid({ jobFile: jf, env: "battle", mainJob: "RDM", subJob: "WHM",
      jobLevels: { RDM: 99, WHM: 49 }, learnedSpells: new Set(), refMaps });
    const c = g.cells.get("1:1");
    assert.equal(c.active.entry.action, "Cure II");
    assert.equal(c.active.passes, true);
    assert.equal(c.active.dimmed, true);
    assert.equal(c.active.unlearned, true);
  });

  it("judges job abilities of jobs other than the captured ones by that job's level", () => {
    const maps = buildRefMaps({ jobAbilities: [
      { id: 35, en: "Provoke", recast_id: 5, job_id: 1, level: 5, main_only: false },
      { id: 50, en: "Berserk", recast_id: 6, job_id: 1, level: 15, main_only: false },
    ] });
    const jf = { filename: "WAR.lua", sections: [{ name: "Base", entries: [
      { env: "battle", bar: 1, slot: 1, type: "ja", action: "Provoke", target: "t", title: "Prov" },
      { env: "battle", bar: 1, slot: 2, type: "ja", action: "Berserk", target: "me", title: "Berserk" },
    ] }] };
    const g = resolveHotbarGrid({ jobFile: jf, env: "battle", mainJob: "WAR", subJob: "",
      jobLevels: { WAR: 10 }, learnedAbilities: new Set(), capturedMainJob: "RDM", capturedSubJob: "WHM", refMaps: maps });
    assert.equal(g.cells.get("1:1").active.passes, true); // WAR 10 >= 5
    assert.equal(g.cells.get("1:2").active.passes, false); // WAR 10 < 15
    assert.match(g.cells.get("1:2").active.reason, /level too low/);
    const captured = resolveHotbarGrid({ jobFile: jf, env: "battle", mainJob: "WAR", subJob: "",
      jobLevels: { WAR: 10 }, learnedAbilities: new Set(), capturedMainJob: "WAR", capturedSubJob: "", refMaps: maps });
    assert.equal(captured.cells.get("1:1").active.passes, false); // captured job: learned list decides
  });

  it("judges WHM main-only abilities by level when WHM was only the last-played subjob", () => {
    const maps = buildRefMaps({ jobAbilities: [
      { id: 18, en: "Benediction", recast_id: 0, job_id: 3, level: 1, main_only: true },
      { id: 245, en: "Afflatus Solace", recast_id: 29, job_id: 3, level: 40, main_only: true },
      { id: 154, en: "Devotion", recast_id: 28, job_id: 3, level: 75, main_only: true },
      { id: 74, en: "Divine Seal", recast_id: 26, job_id: 3, level: 15, main_only: false },
    ] });
    const jf = { filename: "WHM.lua", sections: [{ name: "Base", entries: [
      { env: "battle", bar: 1, slot: 1, type: "ja", action: "Benediction", target: "me", title: "Bened" },
      { env: "battle", bar: 1, slot: 2, type: "ja", action: "Afflatus Solace", target: "me", title: "Solace" },
      { env: "battle", bar: 1, slot: 3, type: "ja", action: "Devotion", target: "stpt", title: "Devotion" },
      { env: "battle", bar: 1, slot: 4, type: "ja", action: "Divine Seal", target: "me", title: "DSeal" },
    ] }] };
    // Last played RDM 99 / WHM 49: captured list has WHM subjob abilities only (Divine Seal), not main-only ones.
    const g = resolveHotbarGrid({ jobFile: jf, env: "battle", mainJob: "WHM", subJob: "RDM",
      jobLevels: { WHM: 62, RDM: 99 }, learnedAbilities: new Set([74]), capturedMainJob: "RDM", capturedSubJob: "WHM", refMaps: maps });
    assert.equal(g.cells.get("1:1").active.passes, true);
    assert.equal(g.cells.get("1:2").active.passes, true);
    assert.equal(g.cells.get("1:3").active.passes, false);
    assert.match(g.cells.get("1:3").active.reason, /level too low/);
    assert.equal(g.cells.get("1:4").active.passes, true);
    // Same capture, but WHM really was last played as main: the learned list is authoritative for main-only abilities.
    const auth = resolveHotbarGrid({ jobFile: jf, env: "battle", mainJob: "WHM", subJob: "RDM",
      jobLevels: { WHM: 62, RDM: 99 }, learnedAbilities: new Set([74]), capturedMainJob: "WHM", capturedSubJob: "RDM", refMaps: maps });
    assert.equal(auth.cells.get("1:1").active.passes, false);
    assert.match(auth.cells.get("1:1").active.reason, /not learned/);
  });

  it("fails a learned ability as wrong job when viewing a job that cannot use it", () => {
    const maps = buildRefMaps({ jobAbilities: [
      { id: 83, en: "Convert", recast_id: 49, job_id: 5, level: 40, main_only: false },
    ] });
    const jf = { filename: "BLM.lua", sections: [{ name: "Base", entries: [
      { env: "battle", bar: 1, slot: 1, type: "ja", action: "Convert", target: "me", title: "Convert" },
    ] }] };
    const g = resolveHotbarGrid({ jobFile: jf, env: "battle", mainJob: "BLM", subJob: "NIN",
      jobLevels: { BLM: 66, NIN: 52, RDM: 99 }, learnedAbilities: new Set([83]), capturedMainJob: "RDM", capturedSubJob: "WHM", refMaps: maps });
    assert.equal(g.cells.get("1:1").active.passes, false);
    assert.match(g.cells.get("1:1").active.reason, /wrong job/);
  });

  it("trusts the captured learned list for abilities with unconfirmed job or level metadata", () => {
    const maps = buildRefMaps({ jobAbilities: [
      { id: 900, en: "Odd Ability", recast_id: 1, job_id: 1, level: 5, main_only: false, unconfirmed: ["job_id", "level"] },
      { id: 901, en: "High Ability", recast_id: 2, job_id: 3, level: 99, main_only: false, unconfirmed: ["level"] },
    ] });
    const jf = { filename: "WHM.lua", sections: [{ name: "Base", entries: [
      { env: "battle", bar: 1, slot: 1, type: "ja", action: "Odd Ability", target: "me", title: "Odd" },
      { env: "battle", bar: 1, slot: 2, type: "ja", action: "High Ability", target: "me", title: "High" },
    ] }] };
    // Viewed main WHM equals the captured main job, and both are learned: pass despite unconfirmed metadata.
    const g = resolveHotbarGrid({ jobFile: jf, env: "battle", mainJob: "WHM", subJob: "RDM",
      jobLevels: { WHM: 62, RDM: 99 }, learnedAbilities: new Set([900, 901]), capturedMainJob: "WHM", capturedSubJob: "RDM", refMaps: maps });
    assert.equal(g.cells.get("1:1").active.passes, true);
    assert.equal(g.cells.get("1:2").active.passes, true);
    // Not learned: still judged on the metadata.
    const nl = resolveHotbarGrid({ jobFile: jf, env: "battle", mainJob: "WHM", subJob: "RDM",
      jobLevels: { WHM: 62, RDM: 99 }, learnedAbilities: new Set(), capturedMainJob: "WHM", capturedSubJob: "RDM", refMaps: maps });
    assert.equal(nl.cells.get("1:1").active.passes, false);
    // Viewed main differs from the captured main job: the capture is not trusted.
    const other = resolveHotbarGrid({ jobFile: jf, env: "battle", mainJob: "WHM", subJob: "RDM",
      jobLevels: { WHM: 62, RDM: 99 }, learnedAbilities: new Set([900]), capturedMainJob: "RDM", capturedSubJob: "WHM", refMaps: maps });
    assert.equal(other.cells.get("1:1").active.passes, false);
  });

  it("categorizes custom icons from the folder tree and filters by category and search", () => {
    const names = ["heal", "blue/azure", "mounts/raptor", "ffxiv/rdm/cure", "ffxiv/whm/cure", "trusts/kupipi", "misc/deep/x"];
    assert.equal(iconCategoryOf("heal"), "");
    assert.equal(iconCategoryOf("blue/azure"), "blue");
    assert.equal(iconCategoryOf("ffxiv/rdm/cure"), "ffxiv/rdm");
    assert.equal(iconCategoryOf("misc/deep/x"), "misc/deep");
    const cats = iconCategories(names, ["empty_folder", "ffxiv/smn"]);
    assert.equal(cats[0].label, "Top-level");
    const labels = cats.map((c) => c.label);
    for (const l of ["blue", "mounts", "trusts", "ffxiv / rdm", "ffxiv / whm", "ffxiv / smn", "empty_folder"]) assert.ok(labels.includes(l), l);
    assert.deepEqual(filterIcons(names, "ffxiv/rdm", ""), ["ffxiv/rdm/cure"]);
    assert.deepEqual(filterIcons(names, "*", "cure").sort(), ["ffxiv/rdm/cure", "ffxiv/whm/cure"]);
    assert.equal(filterIcons(names, "*", "").length, names.length);
  });

  it("lists which files use each bar", () => {
    const gen = { filename: "General.lua", sections: [{ name: "Root", entries: [{ env: "field", bar: 4, slot: 1, type: "input", action: "/heal" }] }] };
    const job = { filename: "BLM.lua", sections: [{ name: "Staff", entries: [{ env: "field", bar: 4, slot: 2, type: "ma", action: "Cure" }] }] };
    assert.deepEqual(filesUsingBar([gen, job], "field", 4), ["General.lua", "BLM.lua"]);
    assert.deepEqual(filesUsingBar([gen, job], "battle", 4), []);
  });

  it("labels bar headers with Defined in and Nothing defined yet", () => {
    const gen = { filename: "General.lua", sections: [{ name: "Root", entries: [{ env: "field", bar: 1, slot: 1, type: "input", action: "/heal" }] }] };
    const job = { filename: "WHM.lua", sections: [{ name: "Base", entries: [{ env: "field", bar: 1, slot: 2, type: "ma", action: "Cure" }] }] };
    assert.equal(barFilesLabel(filesUsingBar([gen], "field", 1)), "Defined in General.lua");
    assert.equal(barFilesLabel(filesUsingBar([gen, job], "field", 1)), "Defined in General.lua, WHM.lua");
    assert.equal(barFilesLabel(filesUsingBar([gen, job], "battle", 1)), "Nothing defined yet");
    assert.equal(barFilesLabel([]), "Nothing defined yet");
  });

  it("switches to Field when opening a Field-only General sub-tab", () => {
    const mk = (...envs) => ({ filename: "General.lua", sections: [{ name: "Root", entries: envs.map((env, i) => ({ env, bar: 1, slot: i + 1, type: "input", action: "/heal" })) }] });
    assert.equal(generalTabEnv(mk("field", "field"), "battle"), "field");
    assert.equal(generalTabEnv(mk("f"), "battle"), "field");
    assert.equal(generalTabEnv(mk("field"), "field"), "field");
  });

  it("keeps the current environment on General when General.lua has Battle buttons or none", () => {
    const mk = (...envs) => ({ filename: "General.lua", sections: [{ name: "Root", entries: envs.map((env, i) => ({ env, bar: 1, slot: i + 1, type: "input", action: "/heal" })) }] });
    assert.equal(generalTabEnv(mk("field", "battle"), "battle"), "battle");
    assert.equal(generalTabEnv(mk("f", "b"), "field"), "field");
    assert.equal(generalTabEnv(mk("battle"), "field"), "field");
    assert.equal(generalTabEnv(mk("battle"), "battle"), "battle");
    assert.equal(generalTabEnv(mk(), "battle"), "battle");
    assert.equal(generalTabEnv(mk(), "field"), "field");
    assert.equal(generalTabEnv(null, "battle"), "battle");
    const bad = { filename: "General.lua", sections: [{ name: "Root", entries: [{ env: "battle", bar: null, slot: null }, { env: "field", bar: 2, slot: 1 }] }] };
    assert.equal(generalTabEnv(bad, "battle"), "field");
  });
});
