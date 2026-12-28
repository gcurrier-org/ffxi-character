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
  rebaseHotbarFile,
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

describe("3-way conflict rebase, real job files, and plain labels", () => {
  it("rebases non-overlapping edits onto a newer disk version with fresh origLine", () => {
    const base = {
      sections: [{
        name: "Base",
        entries: [
          { env: "battle", envRaw: "battle", bar: 1, slot: 1, type: "ma", action: "Cure", target: "me", title: "Cure", icon: "", line: 2, origLine: 2 },
        ],
      }],
    };
    const local = {
      sections: [{
        name: "Base",
        entries: [
          { env: "battle", envRaw: "battle", bar: 1, slot: 1, type: "ma", action: "Cure II", target: "me", title: "Cure II", icon: "", line: 2, origLine: 2 },
        ],
      }],
    };
    const disk = {
      sections: [{
        name: "Base",
        entries: [
          { env: "battle", envRaw: "battle", bar: 1, slot: 3, type: "ma", action: "Protect", target: "me", title: "Prot", icon: "", line: 2 },
          { env: "battle", envRaw: "battle", bar: 1, slot: 1, type: "ma", action: "Cure", target: "me", title: "Cure", icon: "", line: 3 },
        ],
      }],
    };
    const res = rebaseHotbarFile(base, local, disk);
    assert.equal(res.conflicts.length, 0);
    assert.equal(res.outsideChanges.length, 1);
    const ents = res.sections[0].entries;
    assert.equal(ents.length, 2);
    assert.equal(ents[0].action, "Protect");
    assert.equal(ents[0].origLine, 2);
    assert.equal(ents[1].action, "Cure II");
    assert.equal(ents[1].origLine, 3);
  });

  it("detects same-slot conflicts explicitly", () => {
    const base = { sections: [{ name: "Base", entries: [{ env: "battle", bar: 1, slot: 1, type: "ma", action: "Cure", target: "me", title: "Cure", icon: "", line: 2 }] }] };
    const local = { sections: [{ name: "Base", entries: [{ env: "battle", bar: 1, slot: 1, type: "ma", action: "Cure II", target: "me", title: "Cure II", icon: "", line: 2 }] }] };
    const disk = { sections: [{ name: "Base", entries: [{ env: "battle", bar: 1, slot: 1, type: "ma", action: "Cure III", target: "me", title: "Cure III", icon: "", line: 2 }] }] };
    const res = rebaseHotbarFile(base, local, disk);
    assert.equal(res.conflicts.length, 1);
    assert.ok(res.conflicts[0].disk.includes("Cure III"));
    assert.ok(res.conflicts[0].local.includes("Cure II"));
  });

  it("counts only real job files and provides plain Type/Target labels", () => {
    assert.equal(isRealJobFile("RDM.lua"), true);
    assert.equal(isRealJobFile("General.lua"), false);
    assert.equal(isRealJobFile("tester-RDM.lua"), false);
    assert.equal(ACTION_TYPE_LABELS.ma, "Spell (ma)");
    assert.equal(ACTION_TYPE_LABELS.macro, "Macro (macro)");
    assert.equal(TARGET_LABELS.t, "Current target (t)");
  });
});
