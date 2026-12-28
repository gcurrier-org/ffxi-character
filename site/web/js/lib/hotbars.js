// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Pure XIVHotbar2 grid resolution, icon mapping, picker filtering, and warning analysis.
// Zero DOM dependencies so it can be unit-tested directly in Node.

export const FFXI_JOBS = [
  "WAR", "MNK", "WHM", "BLM", "RDM", "THF", "PLD", "DRK", "BST", "BRD", "RNG",
  "SAM", "NIN", "DRG", "SMN", "BLU", "COR", "PUP", "DNC", "SCH", "GEO", "RUN",
];

export const JOB_ID_BY_CODE = Object.fromEntries(FFXI_JOBS.map((code, i) => [code, i + 1]));
export const JOB_CODE_BY_ID = Object.fromEntries(FFXI_JOBS.map((code, i) => [i + 1, code]));

export const WEAPON_SECTIONS = [
  "Hand-to-hand", "Dagger", "Sword", "Great Sword", "Axe", "Great Axe",
  "Scythe", "Polearm", "Katana", "Great Katana", "Club", "Staff",
  "Bow", "Marksmanship",
];

export const STANCE_SECTIONS = ["Light Arts", "Dark Arts"];
export const AVATAR_SECTIONS = [
  "Carbuncle", "Ifrit", "Shiva", "Leviathan", "Ramuh", "Fenrir",
  "Diabolos", "Alexander", "Cait Sith", "Garuda", "Odin", "Titan", "Atomos",
];


export const ACTION_TYPE_LABELS = {
  ma: "Spell (ma)",
  ja: "Job Ability (ja)",
  ws: "Weapon Skill (ws)",
  input: "Chat / Input Command (input)",
  macro: "Windower Command (macro)",
  ct: "Slash Command (ct)",
  pet: "Pet Command (pet)",
  gs: "GearSwap Command (gs)",
};

export const TARGET_LABELS = {
  "": "(None)",
  me: "Self (me)",
  t: "Current target (t)",
  st: "Sub-target (st)",
  stpc: "Sub-target player (stpc)",
  stnpc: "Sub-target NPC / enemy (stnpc)",
  stpt: "Sub-target party member (stpt)",
  stal: "Sub-target alliance member (stal)",
  lastst: "Last sub-target (lastst)",
  bt: "Battle target (bt)",
  pet: "Pet (pet)",
  ht: "Help target (ht)",
  ft: "Fellow target (ft)",
  p0: "Party slot 0 (p0)",
  p1: "Party slot 1 (p1)",
  p2: "Party slot 2 (p2)",
  p3: "Party slot 3 (p3)",
  p4: "Party slot 4 (p4)",
  p5: "Party slot 5 (p5)",
};

export function isRealJobFile(filename) {
  if (!filename || typeof filename !== "string") return false;
  if (!filename.toLowerCase().endsWith(".lua")) return false;
  const stem = filename.slice(0, -4).toUpperCase();
  return FFXI_JOBS.includes(stem);
}

export const ACTION_TYPES = ["ma", "ja", "ws", "input", "macro", "ct", "pet", "gs"];
export const WEAPON_SKILL_ID_BY_SECTION = {
  "Hand-to-hand": 1,
  "Dagger": 2,
  "Sword": 3,
  "Great Sword": 4,
  "Axe": 5,
  "Great Axe": 6,
  "Scythe": 7,
  "Polearm": 8,
  "Katana": 9,
  "Great Katana": 10,
  "Club": 11,
  "Staff": 12,
  "Bow": 25,
  "Marksmanship": 26,
};

// Valid FFXI target placeholders verified against BG-Wiki (https://www.bg-wiki.com/ffxi/Macro).
// XIVHotbar2 lib/player.lua execute_action wraps whatever target string is in the file as <target>.
export const TARGET_OPTIONS = [
  "", "me", "t", "st", "stpc", "stnpc", "stpt", "stal", "lastst",
  "bt", "pet", "ht", "ft", "p0", "p1", "p2", "p3", "p4", "p5",
];

export const VALID_TARGETS = new Set([
  "me", "t", "st", "stpc", "stnpc", "stpt", "stal", "lastst",
  "bt", "pet", "ht", "ft", "r", "scan", "focust",
  "p0", "p1", "p2", "p3", "p4", "p5",
  "a10", "a11", "a12", "a13", "a14", "a15",
  "a20", "a21", "a22", "a23", "a24", "a25",
]);

/**
 * Default target placeholder from Windower Resources `targets` bitmask:
 *   1 = Self, 2 = Player, 4 = Party, 8 = Ally, 16 = NPC, 32 = Enemy, 64 = Object, 128 = Corpse.
 * Friendly spells/abilities that can also hit enemies (e.g. Cure = 63, Curing Waltz = 63)
 * default to "me", never enemy "t".
 */
export function defaultTargetFor(rec) {
  if (!rec) return "me";
  if (rec.type === "Trust") return "me";
  const tgt = Number(rec.targets || 0);
  if (!tgt) return "me";
  const friendlyMask = 1 | 2 | 4 | 8 | 16;
  if ((tgt & 32) && !(tgt & friendlyMask)) return "t";
  if (tgt & 128) return "t";
  if (tgt & 1) return "me";
  if (tgt & 4) return "stpt";
  if (tgt & (2 | 8 | 16)) return "stpc";
  return "me";
}

export const KNOWN_JOB_SECTIONS = new Set([
  "Base",
  ...FFXI_JOBS,
  ...WEAPON_SECTIONS,
  ...STANCE_SECTIONS,
  ...AVATAR_SECTIONS,
]);

export const KNOWN_JOB_SECTIONS_LOWER = new Map(
  [...KNOWN_JOB_SECTIONS].map((s) => [s.toLowerCase(), s])
);

export function stanceOptionsFor(mainJob, subJob, jobFile = null) {
  const m = String(mainJob || "").toUpperCase();
  const s = String(subJob || "").toUpperCase();
  const hasSch = m === "SCH" || s === "SCH";
  const hasSmn = m === "SMN" || s === "SMN";
  const opts = [];
  if (hasSch) opts.push(...STANCE_SECTIONS);
  if (hasSmn) opts.push(...AVATAR_SECTIONS);
  if (jobFile && Array.isArray(jobFile.sections)) {
    for (const sec of jobFile.sections) {
      const name = sec && sec.name;
      if ((STANCE_SECTIONS.includes(name) || AVATAR_SECTIONS.includes(name)) && !opts.includes(name)) {
        opts.push(name);
      }
    }
  }
  const hasStanceOpt = opts.some((o) => STANCE_SECTIONS.includes(o));
  const hasAvatarOpt = opts.some((o) => AVATAR_SECTIONS.includes(o));
  const kind = hasStanceOpt && hasAvatarOpt ? "Stance / Avatar" : (hasAvatarOpt ? "Avatar" : (hasStanceOpt ? "Stance" : ""));
  return { kind, options: opts };
}

export function defaultCharOptions() {
  return {
    includeUnlearned: false,
    warnDuplicates: true,
    barReserve: {},
  };
}

export function normalizeCharOptions(raw) {
  const def = defaultCharOptions();
  if (!raw || typeof raw !== "object") return def;
  const barReserve = {};
  if (raw.barReserve && typeof raw.barReserve === "object") {
    for (const [k, v] of Object.entries(raw.barReserve)) {
      if (v === "general" || v === "job" || v === "any") barReserve[String(k)] = v;
    }
  }
  return {
    includeUnlearned: Boolean(raw.includeUnlearned),
    warnDuplicates: raw.warnDuplicates === undefined ? true : Boolean(raw.warnDuplicates),
    barReserve,
  };
}

/** Exact XIVHotbar2 weapon skill icon id mapping (00..13). */
export function wsIconId(wsId) {
  const id = Number(wsId) || 0;
  if (id >= 1 && id <= 15) return 0;
  if (id >= 16 && id <= 31) return 1;
  if (id >= 32 && id <= 47) return 2;
  if (id >= 48 && id <= 61) return 3;
  if (id >= 64 && id <= 77) return 4;
  if (id >= 80 && id <= 93) return 5;
  if (id >= 96 && id <= 109) return 6;
  if (id >= 112 && id <= 125) return 7;
  if (id >= 128 && id <= 141) return 8;
  if (id >= 144 && id <= 158) return 9;
  if (id >= 160 && id <= 175) return 10;
  if (id >= 176 && id <= 191) return 11;
  if (id >= 192 && id <= 203) return 12;
  if (id >= 208 && id <= 221) return 13;
  if (id === 224) return 1;
  if (id > 224 && id <= 255) return 2;
  return 0;
}

/** Build lookup maps from ref JSON records (lowercase name -> record). */
export function buildRefMaps({ spells = [], jobAbilities = [], weaponSkills = [], trusts = [] } = {}) {
  const spellByName = new Map();
  const spellById = new Map();
  for (const r of spells) {
    if (!r || !r.en) continue;
    spellByName.set(r.en.toLowerCase(), r);
    spellById.set(Number(r.id), r);
  }
  const jaByName = new Map();
  const jaById = new Map();
  for (const r of jobAbilities) {
    if (!r || !r.en) continue;
    jaByName.set(r.en.toLowerCase(), r);
    jaById.set(Number(r.id), r);
  }
  const wsByName = new Map();
  const wsById = new Map();
  for (const r of weaponSkills) {
    if (!r || !r.en) continue;
    wsByName.set(r.en.toLowerCase(), r);
    wsById.set(Number(r.id), r);
  }
  const trustByName = new Map();
  for (const r of trusts) {
    if (!r || !r.en) continue;
    trustByName.set(r.en.toLowerCase(), r);
  }
  return { spellByName, spellById, jaByName, jaById, wsByName, wsById, trustByName };
}

/** Resolve relative path under images/icons/ for an entry. */
export function resolveIconRelPath(entry, refMaps) {
  if (!entry) return "custom/gear3.png";
  const custom = String(entry.icon || "").trim();
  if (custom) {
    const clean = custom.replace(/\\/g, "/").replace(/^\/+/, "").replace(/\.png$/i, "");
    return "custom/" + clean + ".png";
  }
  const t = String(entry.type || "").toLowerCase();
  const actionLow = String(entry.action || "").trim().toLowerCase();
  if (t === "ma" && refMaps && refMaps.spellByName) {
    const sp = refMaps.spellByName.get(actionLow);
    if (sp && sp.id != null) return "spells/" + String(sp.id).padStart(5, "0") + ".png";
  }
  if (t === "ja" && refMaps && refMaps.jaByName) {
    const ja = refMaps.jaByName.get(actionLow);
    if (ja && ja.recast_id != null) return "abilities/" + String(ja.recast_id).padStart(5, "0") + ".png";
  }
  if (t === "ws" && refMaps && refMaps.wsByName) {
    const ws = refMaps.wsByName.get(actionLow);
    if (ws && ws.id != null) return "weapons/" + String(wsIconId(ws.id)).padStart(2, "0") + ".png";
  }
  if (t === "item") return "custom/item.png";
  if (t === "macro") return "custom/macro.png";
  if (t === "gs") return "custom/gearswap.png";
  return "custom/gear3.png";
}

export function effectiveSubLevel(mainLv, subLv) {
  const m = Math.max(0, Number(mainLv) || 0);
  const s = Math.max(0, Number(subLv) || 0);
  if (!s) return 0;
  return Math.min(s, Math.floor(m / 2));
}

export function spellAccess(spell, mainJobId, mainLv, subJobId, subLv) {
  if (!spell) return { canJob: false, atLevel: false, minLv: null, mainLvReq: null, subLvReq: null };
  const levels = spell.levels || {};
  const mReq = mainJobId && levels[String(mainJobId)] != null ? Number(levels[String(mainJobId)]) : null;
  const sReq = subJobId && levels[String(subJobId)] != null ? Number(levels[String(subJobId)]) : null;
  const effSub = effectiveSubLevel(mainLv, subLv);
  const atMain = mReq != null && mainLv >= mReq;
  const atSub = sReq != null && effSub >= sReq;
  const canJob = mReq != null || sReq != null;
  const minLv = mReq != null && sReq != null ? Math.min(mReq, sReq) : (mReq != null ? mReq : sReq);
  return { canJob, atLevel: atMain || atSub, atMain, atSub, minLv, mainLvReq: mReq, subLvReq: sReq };
}

export function jaAccess(ja, mainJobId, mainLv, subJobId, subLv) {
  const isUnconf = Boolean(ja && Array.isArray(ja.unconfirmed) && ja.unconfirmed.length > 0);
  if (!ja || ja.job_id == null || ja.level == null) {
    return { canJob: false, atLevel: false, unconfirmed: true, level: null, mainOnly: false };
  }
  const jid = Number(ja.job_id);
  const req = Number(ja.level);
  const mainOnly = Boolean(ja.main_only);
  const effSub = effectiveSubLevel(mainLv, subLv);
  const atMain = mainJobId === jid && mainLv >= req;
  const atSub = !mainOnly && subJobId === jid && effSub >= req;
  const canJob = mainJobId === jid || (!mainOnly && subJobId === jid);
  return { canJob, atLevel: atMain || atSub, atMain, atSub, unconfirmed: isUnconf, level: req, mainOnly };
}

export function formatItemCommand(itemName, target = "me") {
  const name = String(itemName || "").trim();
  const tgt = String(target || "me").trim().replace(/^<|>$/g, "") || "me";
  return '/item "' + name + '" <' + tgt + ">";
}

/** Extract referenced .txt script name from a macro or input entry, or null. */
export function extractScriptRef(entry) {
  if (!entry) return null;
  const t = String(entry.type || "").toLowerCase();
  if (t !== "macro" && t !== "input") return null;
  const act = String(entry.action || "").trim();
  const m = act.match(/(?:^|[\s;])(?:\/\/)?exec\s+(?:"([^"]+)"|'([^']+)'|([^\s;]+))/i);
  if (!m) return null;
  let name = (m[1] || m[2] || m[3] || "").trim();
  if (!name) return null;
  if (!name.toLowerCase().endsWith(".txt")) name += ".txt";
  return name;
}

/**
 * Resolve the effective grid for (env, mainJob, subJob, stance, weapon).
 * Precedence: Base -> subjob -> stance/avatar -> weapon (if enableWeaponSwitching) -> General.
 * Fallback stacks: consecutive ma entries on the same slot inside a section.
 */
export function resolveHotbarGrid({
  generalFile = null,
  jobFile = null,
  env = "battle",
  mainJob = "",
  subJob = "",
  stance = "",
  weapon = "",
  enableWeaponSwitching = false,
  hotbarCount = 6,
  hotbarLength = 12,
  jobLevels = {},
  learnedSpells = new Set(),
  learnedAbilities = new Set(),
  learnedWs = new Set(),
  refMaps = null,
} = {}) {
  const envNorm = env === "field" || env === "f" ? "field" : "battle";
  const mainCode = String(mainJob || "").toUpperCase();
  const subCode = String(subJob || "").toUpperCase();
  const mainId = JOB_ID_BY_CODE[mainCode] || 0;
  const subId = JOB_ID_BY_CODE[subCode] || 0;
  const mainLv = Number(jobLevels[mainCode] != null ? jobLevels[mainCode] : (jobLevels[mainCode.toLowerCase()] != null ? jobLevels[mainCode.toLowerCase()] : 99)) || 0;
  const subLv = subCode ? (Number(jobLevels[subCode] != null ? jobLevels[subCode] : (jobLevels[subCode.toLowerCase()] != null ? jobLevels[subCode.toLowerCase()] : 0)) || 0) : 0;

  const layers = [];
  if (jobFile && Array.isArray(jobFile.sections)) {
    const byName = new Map(jobFile.sections.map((s) => [s.name, s]));
    const jobFname = jobFile.filename || (mainCode + ".lua");
    if (byName.has("Base")) layers.push({ file: jobFname, section: "Base", label: "Base", entries: byName.get("Base").entries || [] });
    if (subCode && byName.has(subCode)) layers.push({ file: jobFname, section: subCode, label: subCode, entries: byName.get(subCode).entries || [] });
    if (stance && byName.has(stance)) layers.push({ file: jobFname, section: stance, label: stance, entries: byName.get(stance).entries || [] });
    if (enableWeaponSwitching && weapon && byName.has(weapon)) layers.push({ file: jobFname, section: weapon, label: weapon, entries: byName.get(weapon).entries || [] });
  }
  if (generalFile && Array.isArray(generalFile.sections)) {
    const rootSec = generalFile.sections.find((s) => s.name === "Root");
    if (rootSec) layers.push({ file: generalFile.filename || "General.lua", section: "Root", label: "General", entries: rootSec.entries || [] });
  }

  const cells = new Map();

  for (const layer of layers) {
    const slotStacks = new Map();
    let prevKey = null;
    let prevWasMa = false;

    for (let idx = 0; idx < layer.entries.length; idx++) {
      const ent = layer.entries[idx];
      if (!ent || ent.env !== envNorm) {
        prevKey = null;
        prevWasMa = false;
        continue;
      }
      if (ent.bar == null || ent.slot == null) {
        prevKey = null;
        prevWasMa = false;
        continue;
      }
      if (ent.bar < 1 || ent.bar > hotbarCount || ent.slot < 1 || ent.slot > hotbarLength) {
        prevKey = null;
        prevWasMa = false;
        continue;
      }
      const key = ent.bar + ":" + ent.slot;
      const isMa = ent.type === "ma";
      if (isMa && prevWasMa && prevKey === key && slotStacks.has(key)) {
        slotStacks.get(key).push({ entry: ent, sectionIndex: idx });
      } else {
        slotStacks.set(key, [{ entry: ent, sectionIndex: idx }]);
      }
      prevKey = key;
      prevWasMa = isMa;
    }

    for (const [key, stackItems] of slotStacks.entries()) {
      const evaluated = evaluateStack(stackItems, {
        mainId, mainLv, subId, subLv,
        learnedSpells, learnedAbilities, learnedWs, refMaps,
      });
      const layerItem = {
        file: layer.file,
        section: layer.section,
        label: layer.label,
        stack: stackItems,
        ...evaluated,
      };
      const prev = cells.get(key);
      if (prev) {
        prev.hiddenLayers.push(prev.active);
        prev.active = layerItem;
      } else {
        cells.set(key, { active: layerItem, hiddenLayers: [] });
      }
    }
  }

  return { env: envNorm, hotbarCount, hotbarLength, layers, cells };
}

function evaluateStack(stackItems, ctx) {
  const { mainId, mainLv, subId, subLv, learnedSpells, learnedAbilities, learnedWs, refMaps } = ctx;
  const first = stackItems[0].entry;
  if (first.type === "ma") {
    const annotated = stackItems.map((it) => {
      const sp = refMaps && refMaps.spellByName ? (refMaps.spellByName.get(String(it.entry.action || "").toLowerCase()) || null) : null;
      const isTrust = sp && sp.type === "Trust";
      const learned = sp ? learnedSpells.has(Number(sp.id)) : true;
      const acc = isTrust
        ? { canJob: true, atLevel: true, minLv: 5 }
        : (sp ? spellAccess(sp, mainId, mainLv, subId, subLv) : { canJob: true, atLevel: true, minLv: null });
      return { ...it, spell: sp, learned, usableAtLevel: acc.atLevel, canJob: acc.canJob, minLv: acc.minLv };
    });
    const winner = annotated.find((a) => a.learned && a.usableAtLevel);
    if (winner) {
      return { entry: winner.entry, dimmed: false, unlearned: false, aboveLevel: false, annotatedStack: annotated };
    }
    const atLvUnlearned = annotated.find((a) => a.usableAtLevel && !a.learned);
    if (atLvUnlearned) {
      return { entry: atLvUnlearned.entry, dimmed: true, unlearned: true, aboveLevel: false, annotatedStack: annotated };
    }
    const fallback = annotated[0];
    return {
      entry: fallback.entry,
      dimmed: true,
      unlearned: !fallback.learned,
      aboveLevel: !fallback.usableAtLevel,
      annotatedStack: annotated,
    };
  }
  if (first.type === "ja") {
    const ja = refMaps && refMaps.jaByName ? (refMaps.jaByName.get(String(first.action || "").toLowerCase()) || null) : null;
    const learned = ja ? learnedAbilities.has(Number(ja.id)) : true;
    const acc = ja ? jaAccess(ja, mainId, mainLv, subId, subLv) : { atLevel: true, unconfirmed: true };
    const dimmed = !learned || (ja && !acc.unconfirmed && !acc.atLevel);
    return { entry: first, dimmed, unlearned: !learned, aboveLevel: Boolean(ja && !acc.unconfirmed && !acc.atLevel), annotatedStack: stackItems };
  }
  if (first.type === "ws") {
    const ws = refMaps && refMaps.wsByName ? (refMaps.wsByName.get(String(first.action || "").toLowerCase()) || null) : null;
    const learned = ws ? learnedWs.has(Number(ws.id)) : true;
    return { entry: first, dimmed: !learned, unlearned: !learned, aboveLevel: false, annotatedStack: stackItems };
  }
  return { entry: first, dimmed: false, unlearned: false, aboveLevel: false, annotatedStack: stackItems };
}

/**
 * Analyze warnings across General.lua and the active job file.
 */
export function analyzeWarnings({
  generalFile = null,
  jobFile = null,
  settings = { hotbarCount: 6, hotbarLength: 12 },
  customIcons = [],
  scripts = [],
  scriptsExists = false,
  options = defaultCharOptions(),
  subJob = "",
} = {}) {
  const warnings = [];
  const iconSet = new Set(customIcons.map((i) => String(i).toLowerCase()));
  const scriptSet = new Set(scripts.map((s) => String(s).toLowerCase()));
  const maxBar = Number((settings && settings.hotbarCount) || 6);
  const maxSlot = Number((settings && settings.hotbarLength) || 12);
  const opts = normalizeCharOptions(options);

  const checkFile = (file, isGeneral) => {
    if (!file) return;
    const fname = file.filename || (isGeneral ? "General.lua" : "Job.lua");
    if (file.readOnly) {
      warnings.push({
        severity: "error",
        code: "read_only",
        file: fname,
        line: (file.unrecognized && file.unrecognized[0] && file.unrecognized[0].line) || 1,
        message: fname + " contains unrecognized Lua and is read-only.",
      });
    }
    for (const sec of file.sections || []) {
      if (isGeneral) {
        if (sec.name !== "Root") {
          warnings.push({
            severity: "warn",
            code: sec.name.toLowerCase() === "root" ? "wrong_case_section" : "unknown_section",
            file: fname,
            line: sec.openLine || 1,
            section: sec.name,
            message: fname + ": section '" + sec.name + "' should be 'Root'.",
          });
        }
      } else if (!KNOWN_JOB_SECTIONS.has(sec.name)) {
        const canonical = KNOWN_JOB_SECTIONS_LOWER.get(sec.name.toLowerCase());
        warnings.push({
          severity: "warn",
          code: canonical ? "wrong_case_section" : "unknown_section",
          file: fname,
          line: sec.openLine || 1,
          section: sec.name,
          message: canonical
            ? fname + ": section '" + sec.name + "' has wrong case (expected '" + canonical + "')."
            : fname + ": unknown section name '" + sec.name + "'.",
        });
      }

      for (const ent of sec.entries || []) {
        for (const iss of ent.issues || []) {
          warnings.push({
            severity: iss.code === "malformed_shifted" || iss.code === "invalid_slot_key" ? "error" : "warn",
            code: iss.code,
            file: fname,
            line: ent.line,
            section: sec.name,
            env: ent.env,
            bar: ent.bar,
            slot: ent.slot,
            message: fname + " line " + ent.line + ": " + iss.message,
          });
        }
        if (ent.bar != null && (ent.bar < 1 || ent.bar > maxBar)) {
          warnings.push({
            severity: "warn",
            code: "out_of_range_bar",
            file: fname,
            line: ent.line,
            section: sec.name,
            env: ent.env,
            bar: ent.bar,
            slot: ent.slot,
            message: fname + " line " + ent.line + ": bar " + ent.bar + " is outside HotbarCount (" + maxBar + ").",
          });
        }
        if (ent.slot != null && (ent.slot < 1 || ent.slot > maxSlot)) {
          warnings.push({
            severity: "warn",
            code: "out_of_range_slot",
            file: fname,
            line: ent.line,
            section: sec.name,
            env: ent.env,
            bar: ent.bar,
            slot: ent.slot,
            message: fname + " line " + ent.line + ": slot " + ent.slot + " is outside HotbarLength (" + maxSlot + ").",
          });
        }
        if (ent.icon) {
          const cleanIcon = ent.icon.replace(/\\/g, "/").replace(/^\/+/, "").replace(/\.png$/i, "").toLowerCase();
          if (iconSet.size > 0 && !iconSet.has(cleanIcon)) {
            warnings.push({
              severity: "warn",
              code: "missing_icon",
              file: fname,
              line: ent.line,
              section: sec.name,
              env: ent.env,
              bar: ent.bar,
              slot: ent.slot,
              message: fname + " line " + ent.line + ": custom icon '" + ent.icon + "' not found in images/icons/custom.",
            });
          }
        }
        if (scriptsExists) {
          const sref = extractScriptRef(ent);
          if (sref && !scriptSet.has(sref.toLowerCase())) {
            warnings.push({
              severity: "warn",
              code: "missing_script",
              file: fname,
              line: ent.line,
              section: sec.name,
              env: ent.env,
              bar: ent.bar,
              slot: ent.slot,
              message: fname + " line " + ent.line + ": script '" + sref + "' not found in scripts folder.",
            });
          }
        }
        if (ent.bar != null) {
          const res = opts.barReserve[String(ent.bar)];
          if (res === "general" && !isGeneral) {
            warnings.push({
              severity: "info",
              code: "bar_reserved",
              file: fname,
              line: ent.line,
              section: sec.name,
              env: ent.env,
              bar: ent.bar,
              slot: ent.slot,
              message: fname + " line " + ent.line + ": Bar " + ent.bar + " is reserved for General.lua.",
            });
          } else if (res === "job" && isGeneral) {
            warnings.push({
              severity: "info",
              code: "bar_reserved",
              file: fname,
              line: ent.line,
              section: sec.name,
              env: ent.env,
              bar: ent.bar,
              slot: ent.slot,
              message: fname + " line " + ent.line + ": Bar " + ent.bar + " is reserved for the job file.",
            });
          }
        }
      }
    }
  };

  checkFile(generalFile, true);
  checkFile(jobFile, false);

  if (opts.warnDuplicates && jobFile && Array.isArray(jobFile.sections)) {
    const baseSec = jobFile.sections.find((s) => s.name === "Base");
    const subCode = String(subJob || "").toUpperCase();
    const subSec = subCode ? jobFile.sections.find((s) => s.name === subCode) : null;
    if (baseSec && subSec) {
      const baseSpells = new Map();
      for (const e of baseSec.entries || []) {
        if (e.type === "ma" && e.action) {
          const k = e.env + ":" + e.action.toLowerCase();
          if (!baseSpells.has(k)) baseSpells.set(k, e);
        }
      }
      const reported = new Set();
      for (const e of subSec.entries || []) {
        if (e.type === "ma" && e.action) {
          const k = e.env + ":" + e.action.toLowerCase();
          if (baseSpells.has(k) && !reported.has(k)) {
            reported.add(k);
            const b = baseSpells.get(k);
            warnings.push({
              severity: "info",
              code: "duplicate_main_sub",
              file: jobFile.filename || "Job.lua",
              line: e.line,
              section: subSec.name,
              env: e.env,
              bar: e.bar,
              slot: e.slot,
              message: (jobFile.filename || "Job.lua") + ": '" + e.action + "' (" + e.env + ") is bound in both Base (bar " + b.bar + " slot " + b.slot + ") and " + subSec.name + " (bar " + e.bar + " slot " + e.slot + ").",
            });
          }
        }
      }
    }
  }

  return warnings;
}

function _entrySig(e) {
  const env = e.envRaw || e.env || "battle";
  const slotKey = (e.bar == null || e.slot == null) ? String(e.slotKey || "") : (env + " " + e.bar + " " + e.slot);
  return JSON.stringify([
    slotKey,
    String(e.type || ""),
    String(e.action || ""),
    String(e.target || ""),
    String(e.title || ""),
    String(e.icon || ""),
  ]);
}

function _stackSig(entries) {
  return JSON.stringify((entries || []).map(_entrySig));
}

function _slotKeyOf(e) {
  if (e && e.env && e.bar != null && e.slot != null) {
    return e.env + "|" + e.bar + "|" + e.slot;
  }
  return null;
}

function _groupSectionBySlot(sec) {
  const bySlot = new Map();
  const nonSlot = [];
  for (const e of (sec && sec.entries) || []) {
    const k = _slotKeyOf(e);
    if (!k) {
      nonSlot.push(e);
      continue;
    }
    if (!bySlot.has(k)) bySlot.set(k, []);
    bySlot.get(k).push(e);
  }
  return { bySlot, nonSlot };
}

function _summarizeStack(entries) {
  if (!entries || !entries.length) return "(empty)";
  return entries.map((e) => (e.type ? e.type + ": " : "") + (e.action || e.title || "(blank)")).join(" -> ");
}

/**
 * 3-way rebase of local hotbar edits onto a newer disk version of the same file.
 * Preserves diskFile's fresh origLine numbers so the server's surgical writer never applies
 * stale line numbers to the changed disk file. Reports outsideChanges and same-slot conflicts.
 */
export function rebaseHotbarFile(baseFile, localFile, diskFile) {
  const baseSecs = new Map(((baseFile && baseFile.sections) || []).map((s) => [s.name, s]));
  const localSecs = new Map(((localFile && localFile.sections) || []).map((s) => [s.name, s]));
  const diskSecs = new Map(((diskFile && diskFile.sections) || []).map((s) => [s.name, s]));

  // Preserve disk section order first, then any newly created local sections
  const secNames = [];
  for (const s of (diskFile && diskFile.sections) || []) {
    if (!secNames.includes(s.name)) secNames.push(s.name);
  }
  for (const s of (localFile && localFile.sections) || []) {
    if (!secNames.includes(s.name)) secNames.push(s.name);
  }

  const rebasedSections = [];
  const outsideChanges = [];
  const conflicts = [];

  for (const name of secNames) {
    const bSec = baseSecs.get(name);
    const lSec = localSecs.get(name);
    const dSec = diskSecs.get(name);

    const bGrp = _groupSectionBySlot(bSec);
    const lGrp = _groupSectionBySlot(lSec);
    const dGrp = _groupSectionBySlot(dSec);

    const allSlots = new Set([...bGrp.bySlot.keys(), ...lGrp.bySlot.keys(), ...dGrp.bySlot.keys()]);
    const slotResult = new Map();

    for (const sk of allSlots) {
      const bArr = bGrp.bySlot.get(sk) || [];
      const lArr = lGrp.bySlot.get(sk) || [];
      const dArr = dGrp.bySlot.get(sk) || [];

      const bSig = _stackSig(bArr);
      const lSig = _stackSig(lArr);
      const dSig = _stackSig(dArr);

      const localChanged = lSig !== bSig;
      const diskChanged = dSig !== bSig;
      const [env, barStr, slotStr] = sk.split("|");
      const bar = Number(barStr);
      const slot = Number(slotStr);

      if (!localChanged) {
        // Keep disk version (with disk's fresh origLine)
        slotResult.set(sk, dArr.map((e) => ({ ...e, origLine: e.line ?? e.origLine ?? null })));
        if (diskChanged) {
          outsideChanges.push({
            section: name,
            env,
            bar,
            slot,
            before: _summarizeStack(bArr),
            after: _summarizeStack(dArr),
          });
        }
      } else if (!diskChanged || lSig === dSig) {
        // Local edit on a slot untouched on disk (or identical change on both sides)
        if (lSig === dSig) {
          slotResult.set(sk, dArr.map((e) => ({ ...e, origLine: e.line ?? e.origLine ?? null })));
        } else {
          // Remap origLine to disk's lines for this slot when counts match, else null
          slotResult.set(sk, lArr.map((e, idx) => ({
            ...e,
            origLine: dArr[idx] ? (dArr[idx].line ?? dArr[idx].origLine ?? null) : null,
          })));
        }
      } else {
        // Both sides modified the same slot differently -> conflict!
        conflicts.push({
          section: name,
          env,
          bar,
          slot,
          base: _summarizeStack(bArr),
          disk: _summarizeStack(dArr),
          local: _summarizeStack(lArr),
        });
        outsideChanges.push({
          section: name,
          env,
          bar,
          slot,
          before: _summarizeStack(bArr),
          after: _summarizeStack(dArr),
          conflict: true,
        });
        // Proposed write uses local edit remapped onto disk lines (user must confirm overwrite)
        slotResult.set(sk, lArr.map((e, idx) => ({
          ...e,
          origLine: dArr[idx] ? (dArr[idx].line ?? dArr[idx].origLine ?? null) : null,
        })));
      }
    }

    // Reconstruct section entries in diskFile order first, preserving non-slot/malformed entries
    const emittedSlots = new Set();
    const entries = [];
    for (const e of (dSec && dSec.entries) || []) {
      const sk = _slotKeyOf(e);
      if (!sk) {
        entries.push({ ...e, origLine: e.line ?? e.origLine ?? null });
        continue;
      }
      if (emittedSlots.has(sk)) continue;
      emittedSlots.add(sk);
      const chosen = slotResult.get(sk) || [];
      entries.push(...chosen);
    }
    // Append any newly added local slots not present in diskFile
    for (const e of (lSec && lSec.entries) || []) {
      const sk = _slotKeyOf(e);
      if (!sk || emittedSlots.has(sk)) continue;
      emittedSlots.add(sk);
      const chosen = slotResult.get(sk) || [];
      entries.push(...chosen);
    }

    // Keep section if it existed on disk or has entries locally
    if (dSec || entries.length > 0) {
      rebasedSections.push({
        name,
        openLine: dSec ? dSec.openLine : null,
        closeLine: dSec ? dSec.closeLine : null,
        quote: (dSec && dSec.quote) || (lSec && lSec.quote) || "'",
        entries,
      });
    }
  }

  return {
    sections: rebasedSections,
    outsideChanges,
    conflicts,
  };
}
