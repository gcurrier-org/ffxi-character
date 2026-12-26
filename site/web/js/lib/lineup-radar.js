// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Pure helpers for Trust Lineup 6-axis radar scoring, Synergy summaries,
// Trust Ascension / Celestite relative progress indices, and Windower script parsing.
// Zero DOM; testable in Node.
import { summarizeAep, summarizeCelestite, AEP_DEFAULT_MAX_LEVEL } from "./ascension.js";

/** Six normalized 0..100 lineup axes (clock order from top). */
export const RADAR_AXES = Object.freeze([
  { key: "survivability", label: "Survivability", shortLabel: "Survival" },
  { key: "healing", label: "Healing & Recovery", shortLabel: "Healing" },
  { key: "buffs", label: "Buffs & Support", shortLabel: "Buffs" },
  { key: "physical", label: "Physical Offense", shortLabel: "Physical" },
  { key: "magic", label: "Magic Offense & MB", shortLabel: "Magic / MB" },
  { key: "utility", label: "Utility & Control", shortLabel: "Utility" },
]);

/**
 * BG-Wiki Celestite values (https://www.bg-wiki.com/ffxi/Celestite).
 * Non-combat "Special" trusts do not receive Celestite bonuses.
 * Fervor and Conceal have no confirmed numeric wiki values -> qualitative badge only.
 */
export const CELESTITE_ROLES = new Set([
  "Tank", "Melee Fighter", "Ranged Fighter", "Offensive Caster", "Healer", "Support",
]);

export const CELESTITE_EFFECTS = Object.freeze({
  "Celestite (Defense)": { stat: "Defense", unit: "Def", levels: [50, 100, 150], maxVal: 150, qualitative: false },
  "Celestite (Acc.)": { stat: "Acc.", unit: "Acc / M.Acc", levels: [50, 100, 150], maxVal: 150, qualitative: false },
  "Celestite (Evasion)": { stat: "Evasion", unit: "Eva / M.Eva", levels: [50, 100, 150], maxVal: 150, qualitative: false },
  "Celestite (Attack)": { stat: "Attack", unit: "Atk", levels: [50, 100, 150], maxVal: 150, qualitative: false },
  "Celestite (M. Atk.)": { stat: "M. Atk.", unit: "MAB", levels: [30, 40, 50], maxVal: 50, qualitative: false },
  "Celestite (M. Def.)": { stat: "M. Def.", unit: "MDB", levels: [10, 15, 20], maxVal: 20, qualitative: false },
  "Celestite (Fervor)": { stat: "Fervor", unit: "Enmity+", levels: null, maxVal: 0, qualitative: true },
  "Celestite (Conceal)": { stat: "Conceal", unit: "Enmity-", levels: null, maxVal: 0, qualitative: true },
});

/** Map Celestite type + combat role set to the honest radar axis it improves. */
function celestiteAxisFor(name, roleName) {
  switch (name) {
    case "Celestite (Defense)":
    case "Celestite (Evasion)":
    case "Celestite (M. Def.)":
      return "survivability";
    case "Celestite (Attack)":
      return "physical";
    case "Celestite (M. Atk.)":
      return "magic";
    case "Celestite (Acc.)":
      if (roleName === "Offensive Caster") return "magic";
      if (roleName === "Support" || roleName === "Healer") return "utility";
      return "physical";
    default:
      return null;
  }
}

/** Return parsed BG-Wiki Celestite bonus details for a slotted Celestite name and level (1..3). */
export function celestiteBonus(name, level, roleName = "") {
  const eff = CELESTITE_EFFECTS[name];
  const lv = Math.max(0, Math.min(3, Number(level) || 0));
  if (!eff || lv <= 0) return null;
  const axis = celestiteAxisFor(name, roleName);
  if (eff.qualitative) {
    return {
      name, stat: eff.stat, unit: eff.unit, level: lv, value: null,
      pctOfMax: 0, qualitative: true, axis,
      text: `${eff.stat} (${eff.unit}, Lv ${lv})`,
    };
  }
  const value = eff.levels[lv - 1];
  const pctOfMax = eff.maxVal > 0 ? value / eff.maxVal : 0;
  return {
    name, stat: eff.stat, unit: eff.unit, level: lv, value,
    pctOfMax, qualitative: false, axis,
    text: `+${value} ${eff.unit}`,
  };
}

const clamp100 = (n) => Math.max(0, Math.min(100, Math.round(n)));

function hasTag(rec, tag) {
  if (!rec) return false;
  if (rec.tagSet instanceof Set) return rec.tagSet.has(tag);
  if (rec.tags && typeof rec.tags === "object") return Object.prototype.hasOwnProperty.call(rec.tags, tag);
  return false;
}

function hasDisplayTag(rec, dtag) {
  const arr = rec?.display_tags_from_trusts_json;
  return Array.isArray(arr) && arr.includes(dtag);
}

function jobCovers(jobProfile, need) {
  return jobProfile?.covers?.[need]?.level || null;
}

function jobHasTag(jobProfile, tag) {
  const cov = jobProfile?.covers;
  if (!cov || typeof cov !== "object") return false;
  for (const v of Object.values(cov)) {
    if (Array.isArray(v?.by) && v.by.includes(tag)) return true;
  }
  return false;
}

function factorLookup(factors, tableName, trustName) {
  const tbl = factors?.[tableName]?.entries;
  if (!tbl) return null;
  if (Array.isArray(tbl)) return tbl.find((e) => e.trust === trustName) || null;
  return tbl[trustName] || null;
}

/**
 * Compute base 6-axis scores (0..100) from trust records + optional player job profile/status + factors.
 * Deduplicates overlapping buffs (e.g. redundant Haste II does not double-count).
 */
export function scoreBaseAxes(trustRecords, { jobProfile = null, player = null, factors = null } = {}) {
  const list = Array.isArray(trustRecords) ? trustRecords.filter(Boolean) : [];
  const anyTag = (tg) => list.some((r) => hasTag(r, tg));
  const countTag = (tg) => list.filter((r) => hasTag(r, tg)).length;
  const archetype = jobProfile?.archetype?.value || "";

  // 1. Survivability
  let surv = 0;
  const tanks = list.filter((r) => r.role === "Tank");
  if (tanks.length >= 1) surv += 30;
  if (tanks.length >= 2) surv += 12;
  if (anyTag("enmity_tools")) surv += 10;
  if (anyTag("tank_defensive")) surv += 12;
  if (anyTag("magic_tank")) surv += 8;
  if (anyTag("shadows")) surv += 6;
  if (jobCovers(jobProfile, "tank") === "full") surv += 20;
  // Documented innate DT on tanks (scoring_factors.json)
  for (const t of tanks) {
    const dt = factorLookup(factors, "innate_dt", t.name);
    if (dt && Number(dt.dt_pct) > 0) surv += Math.min(12, Math.round(Number(dt.dt_pct) / 4));
  }
  // Party mitigation (deduped)
  if (anyTag("protect")) surv += 7;
  if (anyTag("shell")) surv += 7;
  if (anyTag("phalanx") || anyTag("phalanx_ii")) surv += 9;
  if (anyTag("barspell")) surv += 5;
  if (anyTag("song_minne") || anyTag("song_scherzo")) surv += 7;
  if (anyTag("indi_regen")) surv += 4;
  // Healer safety
  if (list.some((r) => r.role === "Healer")) surv += 6;
  if (list.some((r) => (r.role === "Healer" || r.role === "Support") && hasTag(r, "non_engaging"))) surv += 6;
  // AoE-fragility penalty (documented factors or display tag)
  let fragPen = 0;
  for (const r of list) {
    const af = factorLookup(factors, "aoe_fragility", r.name);
    if (af) fragPen += Math.round(6 * (Number(af.strength) || 1));
    else if (hasDisplayTag(r, "fragile")) fragPen += 5;
  }
  surv -= Math.min(18, fragPen);

  // 2. Healing & Recovery
  let heal = 0;
  const c6 = countTag("cure_tier_6");
  const c5 = countTag("cure_tier_5");
  const c4 = countTag("cure_tier_4");
  const c3w = list.filter((r) => hasTag(r, "cure_tier_3") || hasTag(r, "waltz_heal")).length;
  if (c6 >= 1) {
    heal += 36;
    if (c6 >= 2) heal += 10;
    else if (c5 >= 1 || c4 >= 1) heal += 8;
  } else if (c5 >= 1) {
    heal += 30;
    if (c5 >= 2 || c4 >= 1) heal += 8;
  } else if (c4 >= 1) {
    heal += 20;
    if (c4 >= 2) heal += 8;
  } else if (c3w >= 1) {
    heal += 12;
  }
  if (anyTag("curaga")) heal += 16;
  if (anyTag("regen") || anyTag("indi_regen") || anyTag("song_paeon")) heal += 6;
  if (anyTag("na_spells")) heal += 12;
  if (anyTag("erase")) heal += 10;
  if (anyTag("cursna")) heal += 7;
  if (anyTag("raise")) heal += 7;
  const jobHeal = jobCovers(jobProfile, "healing");
  if (jobHeal === "full") heal += 22;
  else if (jobHeal === "partial") heal += 9;

  // 3. Buffs & Support (strictly deduped overlapping magic Haste / Refresh)
  let buffs = 0;
  const playerHasHaste2 = jobHasTag(jobProfile, "haste_ii");
  const playerHasHaste1 = jobHasTag(jobProfile, "haste");
  if (anyTag("haste_ii") || playerHasHaste2) buffs += 24;
  else if (anyTag("haste") || playerHasHaste1) buffs += 16;
  // Stackable song/JA haste
  if (anyTag("song_march")) buffs += 14;
  if (anyTag("aoe_haste_buff")) buffs += 10;
  // Refresh (deduped)
  const playerHasRefresh2 = jobHasTag(jobProfile, "refresh_ii") && (player ? player.main_level === null || player.main_level >= 82 : true);
  const playerHasRefresh1 = jobHasTag(jobProfile, "refresh") && (player ? player.main_level === null || player.main_level >= 41 : true);
  if (anyTag("refresh_ii") || playerHasRefresh2) buffs += 18;
  else if (anyTag("refresh") || playerHasRefresh1) buffs += 12;
  if (anyTag("song_ballad")) buffs += 10;
  if (anyTag("roll_evoker")) buffs += 10;
  if (anyTag("mp_give")) buffs += 7;
  // Offensive / utility buffs (deduped)
  if (anyTag("song_minuet")) buffs += 9;
  if (anyTag("song_madrigal")) buffs += 8;
  if (anyTag("song_prelude")) buffs += 5;
  if (anyTag("roll_chaos")) buffs += 10;
  if (anyTag("roll_fighter")) buffs += 9;
  if (anyTag("roll_hunter")) buffs += 8;
  if (anyTag("roll_corsair")) buffs += 6;
  if (!anyTag("roll_chaos") && !anyTag("roll_fighter") && !anyTag("roll_hunter") && !anyTag("roll_evoker") && anyTag("rolls")) buffs += 6;
  if (anyTag("flurry")) buffs += 7;
  if (anyTag("indi_precision")) buffs += 9;
  if (anyTag("indi_acumen")) buffs += 9;
  if (list.some((r) => r.role === "Support" || r.role === "Special")) buffs += 6;
  if (archetype === "support") buffs += 12;

  // 4. Physical Offense
  let phys = 0;
  const physDD = list.filter((r) => r.role === "Melee Fighter" || r.role === "Ranged Fighter").length;
  if (physDD >= 1) phys += 24;
  if (physDD >= 2) phys += 18;
  if (physDD >= 3) phys += 12;
  const scP = countTag("sc_partner");
  const sc3 = countTag("sc_level3");
  const scW = countTag("sc_ws");
  if (scP >= 1) phys += 14 + Math.min(8, (scP - 1) * 6);
  if (sc3 >= 1) phys += 10 + Math.min(6, (sc3 - 1) * 4);
  if (scW >= 1) phys += Math.min(10, 5 + (scW - 1) * 2);
  if (anyTag("song_minuet") || anyTag("roll_chaos")) phys += 7;
  if (anyTag("song_madrigal") || anyTag("roll_hunter") || anyTag("indi_precision")) phys += 7;
  if (anyTag("flurry") || anyTag("roll_fighter")) phys += 5;
  if (anyTag("dia")) phys += 5;
  if (["melee_dd", "ranged_dd", "hybrid_dd", "pet_dd"].includes(archetype)) phys += 16;
  else if (archetype === "hybrid_support" || archetype === "tank") phys += 8;

  // 5. Magic Offense & MB
  let magic = 0;
  const casters = list.filter((r) => r.role === "Offensive Caster").length;
  if (casters >= 1) magic += 28;
  if (casters >= 2) magic += 18;
  if (casters >= 3) magic += 10;
  const mbs = countTag("magic_burst");
  if (mbs >= 1) magic += 20 + Math.min(10, (mbs - 1) * 8);
  const nukes = countTag("nuke");
  if (nukes >= 1) magic += 14 + Math.min(8, (nukes - 1) * 6);
  if (anyTag("nuke_aoe")) magic += 8;
  if (anyTag("banish")) magic += 4;
  if (anyTag("indi_acumen")) magic += 12;
  if (anyTag("frazzle")) magic += 8;
  if (mbs >= 1 && (scP >= 1 || sc3 >= 1)) magic += 10;
  if (archetype === "caster_dd" || archetype === "pet_caster") magic += 14;
  else if (archetype === "hybrid_support") magic += 8;

  // 6. Utility & Control
  let util = 0;
  if (anyTag("dispel") || anyTag("dispel_ws")) util += 16;
  if (anyTag("slow") || anyTag("song_elegy")) util += 12;
  if (anyTag("paralyze")) util += 10;
  if (anyTag("dia")) util += 10;
  if (anyTag("distract")) util += 8;
  if (anyTag("frazzle")) util += 8;
  if (anyTag("addle")) util += 6;
  if (anyTag("silence")) util += 6;
  const cc = (anyTag("blind") ? 5 : 0) + (anyTag("sleep") ? 5 : 0) + (anyTag("bind") ? 5 : 0);
  util += Math.min(10, cc);
  if (anyTag("step_debuff")) util += 8;
  const stuns = countTag("stun");
  if (stuns >= 1) util += 16 + (stuns >= 2 ? 6 : 0);
  if (anyTag("treasure_hunter")) util += 14;
  if (anyTag("cursna") || anyTag("banish") || list.some((r) => hasDisplayTag(r, "undead"))) util += 10;
  if (anyTag("raise")) util += 6;
  if (jobCovers(jobProfile, "dispel") === "full") util += 6;
  if (jobCovers(jobProfile, "enfeebles") === "full") util += 6;
  if (jobCovers(jobProfile, "stun") === "full") util += 6;

  return {
    survivability: clamp100(surv),
    healing: clamp100(heal),
    buffs: clamp100(buffs),
    physical: clamp100(phys),
    magic: clamp100(magic),
    utility: clamp100(util),
  };
}

/** AEP upgrade id -> relevant axes for normalized progress index. */
const AEP_AXIS_MAP = Object.freeze({
  survivability: [8, 12, 13],  // Max HP, VIT, AGI
  healing: [9, 15, 18],        // Max MP, MND, Magic Skills
  buffs: [9, 16, 18],          // Max MP, CHR, Magic Skills
  physical: [10, 11, 17],      // STR, DEX, Combat Skills
  magic: [14, 18],             // INT, Magic Skills
  utility: [14, 15, 18],       // INT, MND, Magic Skills
});

/**
 * Compute Ascension & Celestite relative progress layer (0..20 bonus index per axis, clamped <= 100).
 * Never fabricates DPS/cure numbers; returns exact raw AEP and Celestite bonus strings for tooltips.
 */
export function scoreAscensionLayer(trustRecords, baseScores, { aepDoc = null, celestiteDoc = null } = {}) {
  const aep = summarizeAep(aepDoc);
  const cel = summarizeCelestite(celestiteDoc);
  const aepReady = aep.state === "ready";
  const celReady = cel.state === "ready";
  const available = aepReady || celReady;

  const emptyBoosts = Object.fromEntries(RADAR_AXES.map((a) => [a.key, 0]));
  const axisNotes = Object.fromEntries(RADAR_AXES.map((a) => [a.key, []]));
  if (!available) {
    return {
      available: false,
      aepState: aep.state,
      celestiteState: cel.state,
      scores: { ...baseScores },
      boosts: emptyBoosts,
      axisNotes,
      qualitativeBadges: [],
      specialExcluded: [],
      summaryChips: [],
    };
  }

  const list = Array.isArray(trustRecords) ? trustRecords.filter(Boolean) : [];
  const aepById = new Map(aepReady ? aep.upgrades.map((u) => [u.id, u]) : []);
  const celByRole = new Map(celReady ? cel.sets.map((s) => [s.name, s]) : []);
  const maxSlots = celReady ? (cel.maxSlots || 4) : 4;

  // Track which combat roles are present in this lineup (Special trusts do NOT receive Celestite!)
  const specialExcluded = list.filter((r) => r.role === "Special").map((r) => r.name);
  const combatTrusts = list.filter((r) => CELESTITE_ROLES.has(r.role));
  const activeRoles = [...new Set(combatTrusts.map((r) => r.role))];

  const celRatioByAxis = Object.fromEntries(RADAR_AXES.map((a) => [a.key, 0]));
  const celCountByAxis = Object.fromEntries(RADAR_AXES.map((a) => [a.key, 0]));
  const qualitativeBadges = [];
  const summaryChips = [];

  if (celReady) {
    for (const roleName of activeRoles) {
      const set = celByRole.get(roleName);
      if (!set) continue;
      for (const sl of set.slots || []) {
        if (sl.locked || !sl.celestiteName || sl.level <= 0) continue;
        const b = celestiteBonus(sl.celestiteName, sl.level, roleName);
        if (!b) continue;
        if (b.qualitative) {
          qualitativeBadges.push(`${roleName}: ${b.text}`);
          summaryChips.push(`${roleName}: ${b.text}`);
          continue;
        }
        if (b.axis) {
          // Normalize against max possible 4 slots x Lv3 for that role set
          celRatioByAxis[b.axis] += (b.level / 3) / maxSlots;
          celCountByAxis[b.axis] += 1;
          axisNotes[b.axis].push(`${roleName} ${b.stat} ${b.text} (Lv ${b.level})`);
          summaryChips.push(`${roleName}: ${b.text}`);
        }
      }
    }
  }

  const boosts = {};
  const scores = {};

  for (const ax of RADAR_AXES) {
    const k = ax.key;
    const base = Number(baseScores?.[k]) || 0;
    let aepRatio = 0;
    if (aepReady && base > 0) {
      const ids = AEP_AXIS_MAP[k] || [];
      let sum = 0;
      for (const id of ids) {
        const u = aepById.get(id);
        const lv = u ? u.level : 0;
        const mx = u ? (u.maxLevel || AEP_DEFAULT_MAX_LEVEL) : AEP_DEFAULT_MAX_LEVEL;
        sum += mx > 0 ? Math.min(1, lv / mx) : 0;
        if (u) axisNotes[k].push(`AEP ${u.name} ${u.bonusText}`);
      }
      aepRatio = ids.length ? sum / ids.length : 0;
    }
    const celRatio = Math.min(1, celRatioByAxis[k]);
    // Relative progress index: up to +12 from AEP progress + up to +8 from Celestite progress
    const rawBoost = (base > 0 ? aepRatio * 12 : 0) + celRatio * 8;
    const boost = rawBoost > 0 ? Math.max(1, Math.round(rawBoost)) : 0;
    boosts[k] = boost;
    scores[k] = clamp100(base + boost);
  }

  if (aepReady) {
    const hp = aepById.get(8);
    const cmb = aepById.get(17);
    const mag = aepById.get(18);
    if (hp) summaryChips.unshift(`AEP ${hp.bonusText}`);
    if (cmb) summaryChips.push(`Combat Skills ${cmb.bonusText.replace(/ Combat Skills$/, "")}`);
    if (mag) summaryChips.push(`Magic Skills ${mag.bonusText.replace(/ Magic Skills$/, "")}`);
  }

  return {
    available: true,
    aepState: aep.state,
    celestiteState: cel.state,
    aepSpent: aepReady ? aep.totalSpent : 0,
    aepCap: aepReady ? aep.cap : 0,
    scores,
    boosts,
    axisNotes,
    qualitativeBadges,
    specialExcluded,
    summaryChips,
  };
}

/**
 * Summarize documented trust pair synergies, SC->MB chains, and job reactions for the Synergy badge.
 */
export function summarizeSynergy(trustRecords, { jobCode = "", synergySpec = null } = {}) {
  const list = Array.isArray(trustRecords) ? trustRecords.filter(Boolean) : [];
  const names = new Set(list.map((r) => r.name));
  const pairs = [];
  const antiPairs = [];
  const jobReactions = [];
  const scMbChains = [];

  if (synergySpec) {
    for (const p of synergySpec.pairs || []) {
      if (Array.isArray(p.members) && p.members.length >= 2 && p.members.every((m) => names.has(m))) {
        const entry = { id: p.id, members: p.members, type: p.type, basis: p.basis, effect: p.effect || "" };
        if (p.type === "anti_synergy") antiPairs.push(entry);
        else pairs.push(entry);
      }
    }
    const jc = String(jobCode || "").toUpperCase();
    for (const j of synergySpec.job_synergies || []) {
      const trustMatch = (j.trust && names.has(j.trust)) || (Array.isArray(j.members) && j.members.some((m) => names.has(m)));
      const jobs = Array.isArray(j.jobs) ? j.jobs : (j.job ? [j.job] : []);
      if (trustMatch && jc && jobs.includes(jc)) {
        jobReactions.push({ id: j.id, trust: j.trust || "", basis: j.basis, effect: j.effect || "" });
      }
    }
  }

  const scProviders = list.filter((r) => hasTag(r, "sc_partner") || hasTag(r, "sc_level3"));
  const mbCasters = list.filter((r) => hasTag(r, "magic_burst"));
  const hasScMb = scProviders.length > 0 && mbCasters.length > 0 &&
    (scProviders.length > 1 || mbCasters.length > 1 || scProviders[0].name !== mbCasters[0].name);
  if (hasScMb) {
    scMbChains.push({
      starters: scProviders.map((r) => r.name),
      bursters: mbCasters.map((r) => r.name),
    });
  }

  const parts = [];
  if (pairs.length) parts.push(`${pairs.length} ${pairs.length === 1 ? "pair" : "pairs"}`);
  if (hasScMb) parts.push("SC→MB");
  if (jobReactions.length) parts.push(`${jobReactions.length} job`);
  if (antiPairs.length) parts.push(`${antiPairs.length} clash`);

  const titleLines = [];
  for (const p of pairs) titleLines.push(`Pair (${p.members.join(" + ")}): ${p.effect}`);
  if (hasScMb) titleLines.push(`SC→MB chain: ${scProviders.map((r) => r.name).join(", ")} → ${mbCasters.map((r) => r.name).join(", ")}`);
  for (const j of jobReactions) titleLines.push(`Job synergy (${j.trust || jobCode}): ${j.effect}`);
  for (const a of antiPairs) titleLines.push(`Anti-synergy (${a.members.join(" + ")}): ${a.effect}`);

  return {
    pairs,
    antiPairs,
    hasScMb,
    scMbChains,
    jobReactions,
    totalPositive: pairs.length + (hasScMb ? 1 : 0) + jobReactions.length,
    label: parts.length ? `Synergy: ${parts.join(" · ")}` : "Synergy: none",
    title: titleLines.length ? titleLines.join("\n") : "No documented pair, SC→MB, or job synergy in this lineup.",
  };
}

/** Combined entry point for a lineup card or Compare script card. */
export function scoreLineupRadar(trustRecords, opts = {}) {
  const base = scoreBaseAxes(trustRecords, opts);
  const ascension = scoreAscensionLayer(trustRecords, base, opts);
  const synergy = summarizeSynergy(trustRecords, { jobCode: opts.jobCode || opts.jobProfile?.job || "", synergySpec: opts.synergySpec || null });
  return {
    axes: RADAR_AXES,
    base,
    ascension,
    synergy,
  };
}

/**
 * The 22 FFXI job abbreviations (lowercase), matching site/web/ref/lineups/job_profiles.json > jobs
 * and FFXI_JOB_CODES in site/server/server.py (checked by unit tests).
 */
export const FFXI_JOB_CODES = Object.freeze([
  "war", "mnk", "whm", "blm", "rdm", "thf", "pld", "drk", "bst", "brd", "rng",
  "sam", "nin", "drg", "smn", "blu", "cor", "pup", "dnc", "sch", "geo", "run",
]);

/**
 * Strict Windower trust script filename regex matching scriptFilename(character, jobCode, situation, index).
 * Format: <character>-<mainjob>-<situation>[-<index>].txt (all lowercase alphanumeric + hyphens);
 * <mainjob> must be one of the 22 FFXI job abbreviations (v1.3.1).
 */
export const SCRIPT_NAME_RE = new RegExp(
  String.raw`^[a-z0-9]+-(?:${FFXI_JOB_CODES.join("|")})-[a-z0-9-]+(?:-[2-9]\d*)?\.txt$`
);

/**
 * Filename character segment for the active character: the first slug token of the character name,
 * mirroring scriptFilename() (lowercase, non-alphanumerics become hyphens). "" when unknown.
 */
export function scriptCharacterKey(character) {
  const slug = String(character || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return slug.split("-")[0] || "";
}

/** True when `name` is a standard trust script filename and (if `character` given) belongs to that character. */
export function isScriptForCharacter(name, character) {
  if (!isStandardScriptName(name)) return false;
  const key = scriptCharacterKey(character);
  return !key || name.split("-", 1)[0] === key;
}

export function isStandardScriptName(name) {
  return typeof name === "string" && SCRIPT_NAME_RE.test(name);
}

/** Parse a validated Windower script filename into { character, job, situation, index }. */
export function parseScriptFilename(name) {
  if (!isStandardScriptName(name)) return null;
  const stem = name.slice(0, -4);
  const parts = stem.split("-");
  if (parts.length < 3) return null;
  const character = parts[0];
  const job = parts[1];
  let rest = parts.slice(2);
  let index = 1;
  if (rest.length >= 2 && /^[2-9]\d*$/.test(rest[rest.length - 1])) {
    index = Number(rest.pop());
  }
  const situation = rest.join("-");
  return { name, character, job: job.toUpperCase(), situation, index };
}

const MA_LINE_RE = /^\s*input\s+\/ma\s+(?:"([^"]+)"|'([^']+)'|([^\s;]+))\s+<me>\s*(?:;.*)?$/i;

/**
 * Parse Windower exec script text, extracting Trust spell names from `input /ma "<Trust Name>" <me>` lines.
 */
export function parseTrustScript(text) {
  const lines = String(text || "").split(/\r?\n/);
  const trusts = [];
  let ignoredLines = 0;
  for (const raw of lines) {
    const trimmed = raw.trim();
    if (!trimmed || trimmed.startsWith("//") || trimmed.startsWith("#") || trimmed.startsWith(";") || /^wait\s+\d+(?:\.\d+)?$/i.test(trimmed)) {
      continue;
    }
    const m = MA_LINE_RE.exec(raw);
    if (m) {
      const name = (m[1] || m[2] || m[3] || "").trim();
      if (name) trusts.push(name);
    } else {
      ignoredLines += 1;
    }
  }
  return { trusts, rawLines: lines.length, ignoredLines };
}

/** True when the script text has at least one trust-summon `input /ma "<Trust Name>" <me>` line. */
export function hasTrustSummonLine(text) {
  return parseTrustScript(text).trusts.length > 0;
}

/** All 6 combat roles available for the pinned "You" party slot in the Custom Lineup Builder. */
export const PLAYER_ROLES = Object.freeze([
  { id: "Tank", label: "Tank" },
  { id: "Melee Fighter", label: "Melee" },
  { id: "Ranged Fighter", label: "Ranged" },
  { id: "Offensive Caster", label: "Offensive Caster / Magic" },
  { id: "Healer", label: "Healer" },
  { id: "Support", label: "Support" },
]);

export const PLAYER_ROLE_IDS = new Set(PLAYER_ROLES.map((r) => r.id));

/**
 * Pick a sensible default "Your role" from a job profile's archetype while keeping all 6 roles selectable.
 */
export function defaultPlayerRoleForJob(jobProfile) {
  const arch = jobProfile?.archetype?.value || "";
  if (arch === "tank") return "Tank";
  if (arch === "healer") return "Healer";
  if (arch === "ranged_dd") return "Ranged Fighter";
  if (arch === "caster_dd" || arch === "pet_caster") return "Offensive Caster";
  if (arch === "hybrid_support" || arch === "support") return "Support";
  return "Melee Fighter";
}

/**
 * Build an effective job profile reflecting the player's chosen "Your role" in Party Slot 1.
 * Allows all 6 roles (including Support-only) to influence the 6-axis lineup radar honestly.
 */
export function playerRoleProfile(roleId, baseJobProfile = null) {
  const job = baseJobProfile?.job || "";
  const baseCovers = baseJobProfile?.covers && typeof baseJobProfile.covers === "object"
    ? { ...baseJobProfile.covers }
    : {};
  switch (roleId) {
    case "Tank":
      return {
        job,
        archetype: { value: "tank" },
        covers: { ...baseCovers, tank: { level: "full", by: ["player_role"] } },
      };
    case "Melee Fighter":
      return {
        job,
        archetype: { value: "melee_dd" },
        covers: baseCovers,
      };
    case "Ranged Fighter":
      return {
        job,
        archetype: { value: "ranged_dd" },
        covers: baseCovers,
      };
    case "Offensive Caster":
      return {
        job,
        archetype: { value: "caster_dd" },
        covers: baseCovers,
      };
    case "Healer":
      return {
        job,
        archetype: { value: "healer" },
        covers: { ...baseCovers, healing: { level: "full", by: ["player_role"] } },
      };
    case "Support":
      return {
        job,
        archetype: { value: "support" },
        covers: {
          ...baseCovers,
          haste_supply: baseCovers.haste_supply || { level: "full", by: ["haste_ii"] },
          refresh_supply: baseCovers.refresh_supply || { level: "full", by: ["refresh_ii"] },
          enfeebles: baseCovers.enfeebles || { level: "full", by: ["player_role"] },
          dispel: baseCovers.dispel || { level: "full", by: ["player_role"] },
        },
      };
    default:
      return baseJobProfile || null;
  }
}

/** Convert a lineup display name into a valid Windower filename slug (lowercase [a-z0-9-]). */
export function slugifyLineupName(raw) {
  return String(raw || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 64);
}

/** Return unique lowercased display names of any trust selected more than once in the 5 slots. */
export function findDuplicateTrusts(trustNames) {
  const seen = new Map();
  const dups = [];
  for (const raw of trustNames || []) {
    const clean = String(raw || "").trim();
    if (!clean) continue;
    const low = clean.toLowerCase();
    if (seen.has(low)) {
      if (!dups.some((d) => d.toLowerCase() === low)) dups.push(seen.get(low));
    } else {
      seen.set(low, clean);
    }
  }
  return dups;
}

/** Format 5 trusts in summon order into exact Windower exec script text (LF, wait 6 between, no trailing wait 6). */
export function formatWindowerScript(trusts) {
  const clean = (trusts || []).map((t) => String(t || "").trim()).filter(Boolean);
  if (!clean.length) return "";
  const lines = [];
  clean.forEach((t, idx) => {
    lines.push(`input /ma "${t}" <me>`);
    if (idx < clean.length - 1) lines.push("wait 6");
  });
  return lines.join("\n") + "\n";
}

/**
 * Normalize a user-entered lineup slug so entering <char>-<job>-<slug>[.txt] never double-prepends <char>-<job>-.
 * Bare suffixes like "htm2" stay "htm2".
 */
export function normalizeLineupSlug(rawSlug, character = "", job = "") {
  let s = String(rawSlug || "").trim().toLowerCase();
  if (s.endsWith(".txt")) s = s.slice(0, -4);
  const c = scriptCharacterKey(character);
  const j = String(job || "").trim().toLowerCase();
  if (c && j) {
    const prefix = c + "-" + j + "-";
    while (s.startsWith(prefix)) s = s.slice(prefix.length);
  }
  return s;
}
