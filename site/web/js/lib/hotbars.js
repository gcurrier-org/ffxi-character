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
  ja: "Ability (ja)",
  ws: "Weapon Skill (ws)",
  input: "Chat / Input (input)",
  macro: "Macro (macro)",
  ct: "Slash cmd (ct)",
  pet: "Pet cmd (pet)",
  gs: "GearSwap (gs)",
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

/**
 * Spell level check mirroring XIVHotbar2 lib/action_manager.lua check_spell_level:
 * if the main job has a level for the spell, only the main job level counts (the subjob is not consulted);
 * otherwise the spell is usable only when the subjob has it and the capped subjob level
 * min(subLv, floor(mainLv/2)) meets the subjob requirement.
 */
export function spellAccess(spell, mainJobId, mainLv, subJobId, subLv) {
  if (!spell) return { canJob: false, atLevel: false, minLv: null, mainLvReq: null, subLvReq: null };
  const levels = spell.levels || {};
  const mReq = mainJobId && levels[String(mainJobId)] != null ? Number(levels[String(mainJobId)]) : null;
  const sReq = subJobId && levels[String(subJobId)] != null ? Number(levels[String(subJobId)]) : null;
  const effSub = effectiveSubLevel(mainLv, subLv);
  const atMain = mReq != null && mainLv >= mReq;
  const atSub = mReq == null && sReq != null && Boolean(subLv) && effSub >= sReq;
  const canJob = mReq != null || sReq != null;
  const minLv = mReq != null ? mReq : sReq;
  return { canJob, atLevel: atMain || atSub, atMain, atSub, minLv, mainLvReq: mReq, subLvReq: sReq, viaSub: mReq == null && sReq != null, effSub };
}

/**
 * Parse status.json jobLevels. CharacterInfo writes an array of {abbr, id, level}; a plain
 * {ABBR: level} dict is accepted as a fallback. The captured subJob.level is the capped subjob
 * level, so it only fills a job that jobLevels does not list at all.
 */
export function normalizeJobLevels(statusData) {
  const out = {};
  const st = statusData && typeof statusData === "object" ? statusData : {};
  const raw = st.jobLevels;
  if (Array.isArray(raw)) {
    for (const row of raw) {
      if (!row || typeof row !== "object" || !row.abbr) continue;
      out[String(row.abbr).toUpperCase()] = Number(row.level) || 0;
    }
  } else if (raw && typeof raw === "object") {
    for (const [k, v] of Object.entries(raw)) {
      if (v && typeof v === "object") {
        const abbr = String(v.abbr || k).toUpperCase();
        out[abbr] = Number(v.level) || 0;
      } else if (/^[A-Za-z]{3}$/.test(k)) {
        out[k.toUpperCase()] = Number(v) || 0;
      }
    }
  }
  if (st.mainJob && st.mainJob.abbr) {
    const k = String(st.mainJob.abbr).toUpperCase();
    if (out[k] == null) out[k] = Number(st.mainJob.level) || 0;
  }
  if (st.subJob && st.subJob.abbr) {
    const k = String(st.subJob.abbr).toUpperCase();
    if (out[k] == null) out[k] = Number(st.subJob.level) || 0;
  }
  return out;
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
 * A layer only takes a slot when XIVHotbar2 action_req_check would accept it; otherwise the
 * button underneath stays (fall-through). Fallback stacks: consecutive ma entries on the same
 * slot inside a section, resolved like action_req_check's tier list.
 *
 * Each cell: { active, hiddenLayers, layers, files }
 *  - active: the button XIVHotbar2 would show; if no layer passes, the highest-precedence
 *    defined button, flagged unusable (shown dimmed with a red tint, still editable).
 *  - layers: every layer defining the slot, lowest precedence first (for file sub-tabs).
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
  capturedMainJob = "",
  capturedSubJob = "",
  refMaps = null,
} = {}) {
  const envNorm = env === "field" || env === "f" ? "field" : "battle";
  const mainCode = String(mainJob || "").toUpperCase();
  const subCode = String(subJob || "").toUpperCase();
  const mainId = JOB_ID_BY_CODE[mainCode] || 0;
  const subId = JOB_ID_BY_CODE[subCode] || 0;
  const lvOf = (code) => {
    if (!code) return 0;
    const v = jobLevels[code] != null ? jobLevels[code] : jobLevels[code.toLowerCase()];
    return v != null ? (Number(v) || 0) : 0;
  };
  const mainLv = lvOf(mainCode);
  const subLv = subCode ? lvOf(subCode) : 0;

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
  const ctx = { mainId, mainLv, subId, subLv, mainCode, subCode, learnedSpells, learnedAbilities, learnedWs, capturedMainJob, capturedSubJob, refMaps };

  layers.forEach((layer, layerIndex) => {
    const slotStacks = new Map();
    let prevKey = null;
    let prevWasMa = false;

    for (let idx = 0; idx < layer.entries.length; idx++) {
      const ent = layer.entries[idx];
      if (!ent || ent.env !== envNorm || ent.bar == null || ent.slot == null ||
          ent.bar < 1 || ent.bar > hotbarCount || ent.slot < 1 || ent.slot > hotbarLength) {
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
      const evaluated = evaluateStack(stackItems, ctx);
      const layerItem = {
        file: layer.file,
        section: layer.section,
        label: layer.label,
        stack: stackItems,
        layerIndex,
        isGeneral: layer.label === "General",
        ...evaluated,
      };
      let cell = cells.get(key);
      if (!cell) {
        cell = { active: null, hiddenLayers: [], layers: [], files: [] };
        cells.set(key, cell);
      }
      cell.layers.push(layerItem);
      if (!cell.files.includes(layerItem.file)) cell.files.push(layerItem.file);
    }
  });

  for (const cell of cells.values()) {
    let active = null;
    for (const li of cell.layers) {
      if (li.passes) active = li; // later (higher precedence) passing layer wins
    }
    if (!active) {
      // Nothing usable: show the highest-precedence defined button, marked unusable.
      active = cell.layers[cell.layers.length - 1];
    }
    cell.active = active;
    cell.hiddenLayers = cell.layers.filter((li) => li !== active);
  }

  return { env: envNorm, hotbarCount, hotbarLength, layers, cells };
}

function evaluateStack(stackItems, ctx) {
  const { mainId, mainLv, subId, subLv, mainCode, subCode, learnedSpells, learnedAbilities, learnedWs, capturedMainJob, capturedSubJob, refMaps } = ctx;
  const first = stackItems[0].entry;
  if (first.type === "ma") {
    const noRef = !refMaps || !refMaps.spellByName || refMaps.spellByName.size === 0;
    const annotated = stackItems.map((it) => {
      const sp = refMaps && refMaps.spellByName ? (refMaps.spellByName.get(String(it.entry.action || "").toLowerCase()) || null) : null;
      const isTrust = sp && sp.type === "Trust";
      const learned = sp ? learnedSpells.has(Number(sp.id)) : false;
      const acc = isTrust
        ? { canJob: true, atLevel: true, minLv: 5 }
        : (sp ? spellAccess(sp, mainId, mainLv, subId, subLv) : { canJob: false, atLevel: false, minLv: null });
      // Unknown spell names: without any reference data, trust the file (cannot judge).
      const levelOk = noRef && !sp ? true : acc.atLevel;
      const learnedOk = noRef && !sp ? true : learned;
      return { ...it, spell: sp, known: Boolean(sp) || noRef, learned: learnedOk, usableAtLevel: levelOk, canJob: acc.canJob, minLv: acc.minLv, acc };
    });
    // Simulate action_req_check over consecutive tiers in file order.
    let shown = -1;
    let prevLearned = false;
    let anyEarlierGood = false;
    annotated.forEach((a, i) => {
      if (a.usableAtLevel && a.learned) {
        if (i === 0 || (!prevLearned && !anyEarlierGood)) shown = i;
        prevLearned = true;
        anyEarlierGood = true;
      } else if (a.usableAtLevel && !a.learned) {
        if (i === 0 && a.known) shown = i;
        prevLearned = false;
      } else {
        prevLearned = false;
      }
    });
    const passes = shown !== -1;
    const pick = passes ? annotated[shown] : annotated[0];
    const reasons = [];
    if (!pick.known) reasons.push("unknown spell");
    else {
      if (!pick.usableAtLevel) reasons.push(levelReason(pick, ctx));
      if (!pick.learned) reasons.push("not learned");
    }
    return {
      entry: pick.entry,
      passes,
      dimmed: !passes || !pick.learned,
      unlearned: !pick.learned,
      aboveLevel: !pick.usableAtLevel,
      reason: reasons.join(", "),
      annotatedStack: annotated,
    };
  }
  if (first.type === "ja") {
    const ja = refMaps && refMaps.jaByName ? (refMaps.jaByName.get(String(first.action || "").toLowerCase()) || null) : null;
    let passes = true;
    let reason = "";
    let unlearned = false;
    let aboveLevel = false;
    if (ja) {
      const jaJob = ja.job_id != null ? (JOB_CODE_BY_ID[Number(ja.job_id)] || "") : "";
      const hasMeta = ja.job_id != null && ja.level != null;
      const acc = jaAccess(ja, mainId, mainLv, subId, subLv);
      const unconfMeta = Array.isArray(ja.unconfirmed) && (ja.unconfirmed.includes("job_id") || ja.unconfirmed.includes("level"));
      const capMainForTrust = String(capturedMainJob || "").toUpperCase();
      if (unconfMeta && learnedAbilities.has(Number(ja.id)) && Boolean(capMainForTrust) && capMainForTrust === mainCode) {
        // Job/level metadata is unconfirmed, but the game reported this ability as learned
        // while this main job was last played: trust the capture instead of the metadata.
        passes = true;
      } else if (hasMeta && !acc.canJob) {
        passes = false;
        reason = "wrong job (" + jaJob + " ability)";
      } else if (hasMeta && !acc.atLevel) {
        passes = false;
        aboveLevel = true;
        reason = "level too low (" + jaJob + " Lv" + acc.level + " needed)";
      } else {
        // The captured ability list is only authoritative when the viewed main job is the
        // last-played main job, and only for that main job's abilities or the same subjob's
        // non-main-only abilities. Otherwise judge by level (already checked above).
        const capMain = String(capturedMainJob || "").toUpperCase();
        const capSub = String(capturedSubJob || "").toUpperCase();
        const authoritative = Boolean(capMain) && capMain === mainCode && Boolean(jaJob) && (
          jaJob === capMain ||
          (Boolean(capSub) && capSub === subCode && jaJob === capSub && !ja.main_only)
        );
        if (authoritative && !learnedAbilities.has(Number(ja.id))) {
          passes = false;
          unlearned = true;
          reason = "not learned";
        }
      }
    }
    return { entry: first, passes, dimmed: !passes, unlearned, aboveLevel, reason, annotatedStack: stackItems };
  }
  if (first.type === "ws") {
    const ws = refMaps && refMaps.wsByName ? (refMaps.wsByName.get(String(first.action || "").toLowerCase()) || null) : null;
    const learned = ws ? learnedWs.has(Number(ws.id)) : true;
    return { entry: first, passes: learned, dimmed: !learned, unlearned: !learned, aboveLevel: false, reason: learned ? "" : "not learned", annotatedStack: stackItems };
  }
  const t = String(first.type || "").toLowerCase();
  const ok = ["ct", "pet", "input", "macro", "gs"].includes(t);
  return { entry: first, passes: ok, dimmed: !ok, unlearned: false, aboveLevel: false, reason: ok ? "" : "unknown action type", annotatedStack: stackItems };
}

function levelReason(a, ctx) {
  const acc = a.acc || {};
  if (!acc.canJob) return "wrong job (" + ctx.mainCode + (ctx.subCode ? "/" + ctx.subCode : "") + " cannot use it)";
  if (acc.mainLvReq != null) return "level too low (" + ctx.mainCode + " Lv" + acc.mainLvReq + " needed)";
  if (acc.subLvReq != null) return "level too low (" + ctx.subCode + " sub Lv" + acc.subLvReq + " needed, sub level " + (acc.effSub || 0) + ")";
  return "level too low";
}

/**
 * Category key for a custom icon path (relative to images/icons/custom, no .png).
 * Loose top-level icons -> "" ; "blue/x" -> "blue" ; "ffxiv/rdm/x" -> "ffxiv/rdm".
 */
export function iconCategoryOf(name) {
  const parts = String(name || "").replace(/\\/g, "/").split("/").filter(Boolean);
  if (parts.length <= 1) return "";
  if (parts[0].toLowerCase() === "ffxiv" && parts.length >= 3) return parts[0] + "/" + parts[1];
  return parts.slice(0, -1).join("/");
}

export function iconCategoryLabel(cat) {
  if (!cat) return "Top-level";
  return String(cat).split("/").join(" / ");
}

/** Sorted categories from icon names plus optional folder list (so empty folders appear). */
export function iconCategories(names, folders = []) {
  const counts = new Map();
  for (const f of folders || []) {
    const key = String(f || "").replace(/\\/g, "/").replace(/^\/+|\/+$/g, "");
    if (!key) continue;
    const cat = iconCategoryOf(key + "/x");
    if (!counts.has(cat)) counts.set(cat, 0);
  }
  for (const n of names || []) {
    const cat = iconCategoryOf(n);
    counts.set(cat, (counts.get(cat) || 0) + 1);
  }
  const keys = [...counts.keys()].sort((a, b) => {
    if (a === "") return -1;
    if (b === "") return 1;
    return a.localeCompare(b, undefined, { sensitivity: "base" });
  });
  return keys.map((k) => ({ key: k, label: iconCategoryLabel(k), count: counts.get(k) }));
}

/** Filter icons by category ("*" = all categories) and search text. */
export function filterIcons(names, category = "*", query = "") {
  const q = String(query || "").trim().toLowerCase();
  return (names || []).filter((n) => {
    if (category !== "*" && iconCategoryOf(n) !== category) return false;
    if (!q) return true;
    return String(n).toLowerCase().includes(q);
  });
}

/** Files that define at least one button on (env, bar), across all sections. */
export function filesUsingBar(files, env, bar) {
  const envNorm = env === "field" ? "field" : "battle";
  const out = [];
  for (const f of files || []) {
    if (!f || !Array.isArray(f.sections)) continue;
    const uses = f.sections.some((sec) => (sec.entries || []).some((e) => e && e.env === envNorm && Number(e.bar) === Number(bar)));
    if (uses) out.push(f.filename);
  }
  return out;
}

/** Bar header text: "Defined in General.lua, WHM.lua" or "Nothing defined yet". */
export function barFilesLabel(files) {
  return files && files.length ? "Defined in " + files.join(", ") : "Nothing defined yet";
}

/**
 * Environment to show when the General sub-tab opens: Field when General.lua has
 * Field buttons and no Battle buttons; otherwise the current environment stays.
 */
export function generalTabEnv(generalFile, currentEnv) {
  let hasBattle = false;
  let hasField = false;
  const sections = generalFile && Array.isArray(generalFile.sections) ? generalFile.sections : [];
  for (const sec of sections) {
    for (const e of (sec && sec.entries) || []) {
      if (!e || e.bar == null || e.slot == null) continue;
      const env = String(e.env || "").toLowerCase();
      if (env === "battle" || env === "b") hasBattle = true;
      else if (env === "field" || env === "f") hasField = true;
    }
  }
  return hasField && !hasBattle ? "field" : currentEnv;
}

/** Dirty files whose on-disk hash differs from the snapshot the editor started from. */
export function changedDirtyFiles(dirtyFiles, baseFiles, diskHashes) {
  const out = [];
  for (const fn of dirtyFiles || []) {
    const baseSha = (baseFiles && baseFiles[fn] && baseFiles[fn].sha256) || "";
    const diskSha = diskHashes && Object.prototype.hasOwnProperty.call(diskHashes, fn) ? (diskHashes[fn] || "") : "__DELETED__";
    if (diskSha !== baseSha) out.push(fn);
  }
  return out;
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
