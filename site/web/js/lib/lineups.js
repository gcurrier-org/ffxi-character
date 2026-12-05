// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Lineup engine: a line-by-line port of web/ref/lineups/reference_scorer.py (the Expert's reference implementation).
// Rules and weights come from the spec files (docs/scoring_spec.md): nothing about situations, roles or weights is invented here.
// scoring_factors.json holds the sourced per-trust inputs (Refresh reach, AoE fragility, innate damage reduction, AoE pull risk) and the
// BG-Wiki Refresh learn levels behind the player's own Refresh (main job: full credit; support job: refresh_subjob_factor).
// The farming mode (scoring_weights.json > farming_modes) changes only the pull-risk level in open-field situations.
// tests/parity.test.mjs runs this file and reference_scorer.py on the same cases and requires identical output.
//
// Hard rules (filters, never traded off) - see docs/scoring_spec.md and trust_features.json > rules:
//   * learned trusts only: the caller passes only the character's learned records;
//   * 5 trusts per lineup (FFXIclopedia Alter Egos: five after "Rhapsody in Crimson", BG-Wiki Category:Trust);
//   * one trust per character_id: the wiki's "same NPC" rule. Alter versions share an id (Zeid/Zeid II, Excenmille/Excenmille [S] ...);
//     sources: https://www.bg-wiki.com/ffxi/Category:Trust and https://ffxiclopedia.fandom.com/wiki/Alter_Egos
//   * at most one Unity Concord trust (unity_concord: true; BG-Wiki Category:Trust);
//   * Odyssey Sheol Gaol bans Unity Concord trusts (situation constraints.ban_unity_concord).
// Pure functions only: no DOM, no fetch.

export const PARTY = 5;
export const WAIT_SECONDS = 6;

const FLEX_ROLES = ["Healer", "Support", "Special", "Melee Fighter", "Ranged Fighter", "Offensive Caster"];

/** All permutations of 0..n-1 in the order Python's itertools.permutations yields them (lexicographic). */
function permutations(n) {
  const out = [];
  const rec = (cur, used) => {
    if (cur.length === n) { out.push(cur.slice()); return; }
    for (let i = 0; i < n; i++) {
      if (used[i]) continue;
      used[i] = true; cur.push(i); rec(cur, used); cur.pop(); used[i] = false;
    }
  };
  rec([], []);
  return out;
}
const PERMS = permutations(PARTY);

const cmpStr = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
/** Python list comparison of two arrays of strings. */
function cmpList(a, b) {
  const n = Math.min(a.length, b.length);
  for (let i = 0; i < n; i++) { const c = cmpStr(a[i], b[i]); if (c) return c; }
  return a.length - b.length;
}
/** Python's round(x, 2): correctly rounded from the exact binary value; an exact tie (only x = odd/8, e.g. 0.125) goes to the even hundredth. */
export function round2(x) {
  const e = x * 8;
  if (Number.isInteger(e) && Math.abs(e) % 2 === 1) { // exactly halfway between two hundredths
    const s = x * 100; // exact here: odd/8 * 100 = odd * 12.5
    const f = Math.floor(s);
    return (f % 2 === 0 ? f : f + 1) / 100;
  }
  return Number(x.toFixed(2)); // toFixed rounds the exact binary value, as Python does
}

/**
 * Prepare the spec files. `records` may be filtered to the learned trusts first.
 * data: { situations, features, jobs, synergy, defaults (scoring_weights.json) }; weights: optional overrides of defaults.weights.
 */
export function prepare(data, { weights = null, learned = null } = {}) {
  const WD = data.defaults;
  const W = { ...WD.weights, ...(weights || {}) };
  const records = data.features.records
    .filter((r) => !learned || learned.has(r.id) || learned.has(r.name))
    .map((r) => ({ ...r, tagSet: new Set(Object.keys(r.tags)) }));
  return { SIT: data.situations, TF: records, JP: data.jobs, SY: data.synergy, WD, W, NEEDS: data.jobs.needs, F: data.factors };
}

const hasOwn = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
const isNum = (x) => typeof x === "number" && Number.isFinite(x);
/** Number as text, the same in Python ('%g' % round(x, 2)). */
export const fmt = (x) => String(round2(x));

/**
 * Main/support job levels for `job` from a CharacterInfo status.json (status.data); F is scoring_factors.json (job ids, support cap).
 * Main level: jobLevels[job] by abbr (or by id); else mainJob.level when `job` is the current main job; else unknown (null, basis
 * "unknown": the Lv99 job profile is assumed and the page says so). Level 0 = not unlocked (unlocked: false).
 * Support job: the current subJob (none when it is `job`). For the current main job its captured level is used as is ("captured").
 * For another job it is capped at floor(level / 2) (BG-Wiki Support_Job), from the support job's own jobLevels entry, else the captured
 * level ("capped"); with the main level unknown the captured level is used as is ("captured_uncapped"); a job at level 0 has no support
 * job. Same as player_from_status.
 * Returns { main_level, basis, unlocked, sub: { job, level, basis, own_level } | null }.
 */
export function playerFromStatus(st, job, F = null) {
  st = st && typeof st === "object" ? st : {};
  const main = st.mainJob && typeof st.mainJob === "object" ? st.mainJob : {};
  const sub = st.subJob && typeof st.subJob === "object" ? st.subJob : null;
  const ids = (F && F.job_levels && F.job_levels.job_ids && F.job_levels.job_ids.ids) || {};
  const abbrOf = (e) => (typeof e.abbr === "string" && e.abbr) || ids[String(e.id)] || null;
  const levels = new Map();
  for (const e of Array.isArray(st.jobLevels) ? st.jobLevels : []) {
    if (!e || typeof e !== "object" || !isNum(e.level)) continue;
    const ab = abbrOf(e);
    if (ab && !levels.has(ab)) levels.set(ab, e.level);
  }
  const isMain = abbrOf(main) === job;
  let ml = null, basis = "unknown";
  if (levels.has(job)) { ml = levels.get(job); basis = "jobLevels"; }
  else if (isMain && isNum(main.level)) { ml = main.level; basis = "main"; }
  const subAbbr = sub ? abbrOf(sub) : null;
  let sb = null;
  if (subAbbr && subAbbr !== job) {
    const cap = (s) => Math.min(s, Math.floor(ml / 2));
    if (isMain && isNum(sub.level)) sb = { job: subAbbr, level: sub.level, basis: "captured", own_level: levels.has(subAbbr) ? levels.get(subAbbr) : null };
    else if (!isMain) {
      const own = levels.has(subAbbr) ? levels.get(subAbbr) : isNum(sub.level) ? sub.level : null;
      if (own !== null) {
        if (ml !== null && ml > 0) sb = { job: subAbbr, level: cap(own), basis: "capped", own_level: own };
        else if (ml === null && isNum(sub.level)) sb = { job: subAbbr, level: sub.level, basis: "captured_uncapped", own_level: own };
      }
    }
  }
  return { main_level: ml, basis, unlocked: ml === null ? null : ml > 0, sub: sb };
}

/** Lowest confirmed level at which `job` learns Refresh / Refresh II / Refresh III (BG-Wiki, scoring_factors.json), or null. */
export function refreshLearnLevel(P, job) {
  const lv = [];
  for (const sp of Object.values(P.F.refresh_learn_levels.spells)) {
    for (const [j, e] of Object.entries(sp.jobs)) if (j === job && e.confirmed && isNum(e.level)) lv.push(e.level);
  }
  return lv.length ? Math.min(...lv) : null;
}

/** Positional category (tank / healer / support / damage) of a trust role: scoring_weights.json > positional_categories. */
export function categoryOf(P, role) {
  for (const [k, v] of Object.entries(P.WD.positional_categories)) if (Array.isArray(v) && v.includes(role)) return k;
  return null;
}

const has = (tags, expr) => expr.split("+").every((p) => tags.has(p));

function trustNeedLevel(P, t, need) {
  const tags = t.tagSet;
  if (need === "tank") {
    if (t.role !== "Tank" || !tags.has("enmity_tools")) return 0;
    return 1.0;
  }
  const d = P.NEEDS[need];
  if (d.full.some((e) => has(tags, e))) return 1.0;
  if (d.partial.some((e) => has(tags, e))) return P.W.partial_provider_factor;
  return 0;
}

function slotOk(t, slot) {
  const roleOk = slot.accept_roles.includes(t.role);
  const tagOk = !slot.require_any_tags.length || slot.require_any_tags.some((x) => t.tagSet.has(x));
  return [roleOk, tagOk];
}

/**
 * Situation + job context (Ctx in the reference scorer). player: playerFromStatus(...) or null (no character data: the job profile is used);
 * mode: a key of scoring_weights.json > farming_modes.modes (default farming_modes.default).
 */
export function makeCtx(P, jobCode, sid, exclude = [], { player = null, mode = null } = {}) {
  const job = P.JP.jobs.find((j) => j.job === jobCode);
  if (!job) throw new Error("unknown job " + jobCode);
  const sit = P.SIT.situations.find((x) => x.id === sid);
  if (!sit) throw new Error("unknown situation " + sid);
  const slots = sit.party_template.filter((x) => x.role !== "player").map((x) => ({ ...x }));
  // the player tanks / heals for themselves: that slot becomes an optional flex slot (documented in the spec)
  const cov = job.covers;
  for (const sl of slots) {
    if (sl.role === "tank" && (cov.tank || {}).level === "full") {
      Object.assign(sl, { role: "flex (player tanks)", required: false, accept_roles: FLEX_ROLES, require_any_tags: [] });
    } else if (sl.role === "healer" && (cov.healing || {}).level === "full") {
      Object.assign(sl, { role: "flex (player heals)", required: false, accept_roles: FLEX_ROLES, require_any_tags: [] });
    }
  }
  const banUc = !!((sit.constraints || {}).ban_unity_concord);
  const ex = new Set(exclude);
  const pool = P.TF.slice().sort((a, b) => cmpStr(a.name, b.name)).filter((t) => !ex.has(t.name) && !(banUc && t.unity_concord));
  const byname = new Map(P.TF.map((t) => [t.name, t]));
  const jobtags = new Set(Object.keys(job.ability_tags));
  // farming mode: changes the AoE pull-risk level, open-field situations only
  const FM = P.WD.farming_modes;
  const lv = P.F.aoe_pull.pull_risk.levels;
  const md = mode !== null && hasOwn(FM.modes, mode) ? mode : FM.default;
  const openField = hasOwn(lv, sit.id);
  const base = openField ? lv[sit.id] : 0;
  const m = FM.modes[md].pull_risk_level;
  const pullRisk = (m === null || m === undefined || !openField) ? base : m;
  // the player's own Refresh: main job (full credit) before support job (refresh_subjob_factor), by BG-Wiki learn levels
  const mpUser = !!job.mp_user.value;
  const rc = job.covers.refresh_supply;
  const refreshSpellCovered = !!rc && (rc.by || []).every((x) => P.F.refresh_learn_levels.job_tags.includes(x));
  const c = { P, job, sit, slots, pool, byname, jobtags, banUc, player, mode: md, openField, pullRisk, mpUser, refreshSpellCovered };
  const [own, from] = ownRefresh(c);
  c.ownRefresh = own; c.ownRefreshFrom = from; c.refreshOpen = 1 - own;
  return c;
}

function ownRefresh(c) {
  const { P, job, player } = c;
  const lv = refreshLearnLevel(P, job.job);
  if (lv !== null) {
    if (player == null || player.main_level == null) { if (c.refreshSpellCovered) return [1.0, "profile"]; }
    else if (player.main_level >= lv) return [1.0, "main"];
  }
  const sub = player ? player.sub : null;
  if (sub) {
    const sl = refreshLearnLevel(P, sub.job);
    if (sl !== null && sub.level >= sl) return [P.W.refresh_subjob_factor, "sub"];
  }
  return [0.0, null];
}

const lvlOf = (c, key, mapname) => {
  const l = ((c.sit.threat_profile[key] || {}).level) || "low";
  const v = c.P.F.level_maps[mapname][l];
  return v === undefined ? 0 : v;
};
function rel(c, r) {
  const W = c.P.W;
  return r === "always" ? 1.0 : r === "conditional" ? W.refresh_conditional_factor : r === "emergency" ? W.refresh_emergency_factor : 0;
}
/** How reliably trust t restores the player's MP (0 when the player's main job uses no MP). */
function reachPlayer(c, t) {
  const e = c.P.F.refresh_reach.trusts[t.name];
  if (!e || !hasOwn(c.P.F.refresh_reach.trusts, t.name) || !c.mpUser) return 0;
  const js = e.player.jobs;
  const sub = c.player ? c.player.sub : null;
  if (js === "any" || js === "mp_users" || js.includes(c.job.job) || (sub && (e.player.subjobs || []).includes(sub.job))) return rel(c, e.player.reliability);
  return 0;
}
function reachTrust(c, t, u) {
  const e = c.P.F.refresh_reach.trusts[t.name];
  if (!e || !hasOwn(c.P.F.refresh_reach.trusts, t.name) || t === u) return 0;
  const js = e.trusts.jobs;
  if (js === "mp_users" || js.includes(u.mainJob)) return rel(c, e.trusts.reliability);
  return 0;
}
/** A trust's level for a need; Refresh for the player uses the documented per-job reach. */
function needLevel(c, t, need) {
  if (need === "refresh_supply" && c.mpUser) return reachPlayer(c, t);
  return trustNeedLevel(c.P, t, need);
}
/** Share of the solo gap credit for `need`: refresh_supply is a gap for an MP job unless its own Refresh covers it. */
function gapFactor(c, need) {
  if (need === "refresh_supply" && c.mpUser && (c.job.gaps.includes(need) || c.refreshSpellCovered)) return c.refreshOpen;
  return c.job.gaps.includes(need) ? 1.0 : 0.0;
}
const factorEntry = (c, sect, name) => (hasOwn(c.P.F[sect].trusts, name) ? c.P.F[sect].trusts[name] : null);

export function score(c, lineup, assign = null, explain = false) {
  const { P, job, sit, slots, jobtags } = c;
  const { W, WD, SY } = P;
  const n = lineup.length;
  const cell = (i, j) => {
    const t = lineup[i], sl = slots[j];
    const [ro, to] = slotOk(t, sl);
    let v = 0;
    if (ro) v += W.role_fit;
    if (ro && to && sl.require_any_tags.length) v += W.slot_tag_match;
    if (sl.required && !(ro && to)) v += W.required_slot_missing;
    return v;
  };
  const M = [];
  for (let i = 0; i < n; i++) { const row = []; for (let j = 0; j < n; j++) row.push(cell(i, j)); M.push(row); }
  if (assign === null) {
    let best = -Infinity;
    for (const p of PERMS) {
      let s = 0;
      for (let i = 0; i < n; i++) s += M[i][p[i]];
      if (s > best) { best = s; assign = p; } // first maximum, like Python's max()
    }
  }
  let sc = 0.0;
  const why = {};
  for (const t of lineup) why[t.name] = [];
  const parts = {};
  const addp = (k, v) => { parts[k] = (parts[k] || 0) + v; };
  // 1 role fit (best slot assignment)
  for (let i = 0; i < n; i++) {
    const t = lineup[i], sl = slots[assign[i]];
    const [ro] = slotOk(t, sl);
    const v = M[i][assign[i]];
    sc += v; addp(v >= 0 ? "role_fit" : "constraints", v);
    if (ro) why[t.name].push(sl.role + " slot");
  }
  // 2 situation traits (player job counts as a provider first)
  const tw = sit.traits_that_matter;
  for (const tag of Object.keys(tw)) {
    const w = tw[tag];
    const provs = lineup.filter((t) => t.tagSet.has(tag));
    const first = jobtags.has(tag) ? 0 : 1;
    provs.forEach((t, k) => {
      const v = w * (k < first ? W.trait_first_provider : W.trait_extra_provider);
      sc += v; addp("traits", v);
      if (k < first) why[t.name].push(tag);
    });
  }
  // 3 job gap coverage (Refresh for the player: documented reach, minus what the player's own Refresh covers)
  const nw = sit.need_weights;
  for (const need of Object.keys(nw)) {
    const w = nw[need];
    if (w <= 0) continue;
    let jl = (job.covers[need] || {}).level;
    if (jl === undefined) jl = null;
    if (need === "refresh_supply" && !c.mpUser && !(need in job.covers)) jl = "n/a";
    const own = need === "refresh_supply" && c.mpUser;
    if (own && c.refreshSpellCovered) jl = null; // Refresh spells: covered by the level check, not the Lv99 profile
    let best = 0;
    let prov = null;
    for (const t of lineup) { const l = needLevel(c, t, need); if (prov === null || l > best) { best = l; prov = t; } }
    best = Math.max(best, 0);
    if (best <= 0) continue;
    const k = own ? c.refreshOpen : 1.0;
    let v;
    if (k <= 0) v = 0;
    else if (jl === null) { v = W.gap_full * w * best * k; why[prov.name].push("covers " + need); }
    else if (jl === "partial") v = W.gap_partial_job * w * best * k;
    else if (jl === "n/a") v = W.gap_partial_job * w * best * 0.5;
    else v = 0;
    sc += v; addp("gap_coverage", v);
  }
  // 4 redundancy
  for (const tag of WD.exclusive_buff_tags) {
    const k = lineup.filter((t) => t.tagSet.has(tag)).length + (jobtags.has(tag) ? 1 : 0);
    if (k > 1) { const v = W.redundant_exclusive_buff * (k - 1); sc += v; addp("redundancy", v); }
  }
  const tanks = lineup.filter((t) => t.role === "Tank").length + (((job.covers.tank || {}).level === "full") ? 1 : 0);
  if (tanks > 1) { const v = W.extra_tank * (tanks - 1); sc += v; addp("redundancy", v); }
  const heal = lineup.filter((t) => t.role === "Healer").length;
  if (heal > 2) { const v = W.extra_healer_beyond_2 * (heal - 2); sc += v; addp("redundancy", v); }
  // 5 synergy (documented)
  const names = new Set(lineup.map((t) => t.name));
  const mult = { sourced: W.synergy_sourced_multiplier, community_practice: W.synergy_community_multiplier };
  for (const p of SY.pairs) {
    const m = p.members;
    const hit = (p.requires_all_members || m.length === 2) ? m.every((x) => names.has(x)) : false;
    if (hit) {
      const v = W.synergy_base * p.strength * mult[p.basis];
      sc += v; addp("synergy", v);
      for (const x of m) why[x].push("synergy: " + p.id);
    }
  }
  for (const p of SY.tag_pairs) {
    if (names.has(p.trust) && lineup.some((t) => t.name !== p.trust && p.partner_tag_any.some((tg) => t.tagSet.has(tg)))) {
      const v = W.synergy_base * p.strength * mult[p.basis];
      sc += v; addp("synergy", v);
      why[p.trust].push((v < 0 ? "anti-synergy: " : "synergy: ") + p.id);
    }
  }
  for (const p of SY.job_synergies) {
    if (names.has(p.trust) && p.jobs.includes(job.job)) {
      const v = W.job_synergy_base * p.strength * mult[p.basis];
      sc += v; addp("synergy", v); why[p.trust].push("job synergy: " + p.id);
    }
  }
  // 6 derived synergies: refresh reach to MP users, skillchain partners, burst on chains
  const users = lineup.filter((t) => WD.mp_user_trust_roles.includes(t.role) || (WD.mp_user_trust_jobs.includes(t.mainJob) && t.role !== "Melee Fighter"));
  let cov = 0;
  for (const u of users) { let b = 0; for (const r of lineup) b = Math.max(b, reachTrust(c, r, u)); cov += b; }
  if (c.mpUser) { let b = 0; for (const r of lineup) b = Math.max(b, reachPlayer(c, r)); cov += b * c.refreshOpen; }
  if (cov > 0) {
    const v = W.refresh_per_mp_user * Math.min(cov, W.refresh_mp_user_cap);
    sc += v; addp("synergy_derived", v);
    const refreshers = lineup.filter((t) => hasOwn(P.F.refresh_reach.trusts, t.name));
    if (refreshers.length) why[refreshers[0].name].push("refresh coverage " + fmt(cov));
  }
  const scp = lineup.filter((t) => t.tagSet.has("sc_partner"));
  if (scp.length >= 2) { const v = W.sc_pair_bonus * (nw.sc_support || 0); sc += v; addp("synergy_derived", v); }
  if (scp.length >= 2 && lineup.some((t) => t.tagSet.has("magic_burst"))) {
    const v = W.mb_with_chain_bonus * Math.max(nw.mb_damage || 0, 0.5);
    sc += v; addp("synergy_derived", v);
  }
  // 7 survivability and pull risk (scoring_factors.json)
  const al = lvlOf(c, "aoe", "AOE_LEVEL");
  for (const t of lineup) {
    const e = factorEntry(c, "aoe_fragility", t.name);
    if (e && al) { const v = W.fragile_aoe * e.strength * al; sc += v; addp("survivability", v); why[t.name].push("AoE-fragile (documented)"); }
  }
  const pl = lvlOf(c, "physical_damage", "PHYS_LEVEL");
  lineup.forEach((t, i) => {
    const e = factorEntry(c, "innate_dt", t.name);
    if (e && pl && slots[assign[i]].role === "tank") { const v = W.tank_innate_dt_per_10pct * e.dt_pct / 10 * pl; sc += v; addp("survivability", v); why[t.name].push(`innate DT-${e.dt_pct}%`); }
  });
  const rk = c.pullRisk;
  for (const t of lineup) {
    const e = factorEntry(c, "aoe_pull", t.name);
    if (e && rk) {
      const v = W.aoe_pull_risk * e.strength * rk;
      sc += v; addp("aoe_pull", v);
      if (v < 0) why[t.name].push("AoE pull risk");
      else if (v > 0) why[t.name].push("AoE helps mass farming");
    }
  }
  if (explain) return { sc, why, parts, assign };
  return sc;
}

/** Hard rules: one trust per character_id, at most one Unity Concord trust. */
export function valid(lineup) {
  if (new Set(lineup.map((t) => t.character_id)).size < lineup.length) return false;
  if (lineup.filter((t) => t.unity_concord).length > 1) return false;
  return true;
}

function soloValue(c, t, sl) {
  const { P, sit, job, jobtags } = c;
  const { W } = P;
  const [ro, to] = slotOk(t, sl);
  let v = (ro ? W.role_fit : 0) + (ro && to && sl.require_any_tags.length ? W.slot_tag_match : 0);
  if (sl.required && !(ro && to)) v -= 40;
  let a = 0;
  for (const [tg, w] of Object.entries(sit.traits_that_matter)) if (t.tagSet.has(tg) && !jobtags.has(tg)) a += w;
  v += a;
  let b = 0;
  for (const [nd, w] of Object.entries(sit.need_weights)) { const g = gapFactor(c, nd); if (g > 0) b += W.gap_full * w * needLevel(c, t, nd) * g; }
  v += b;
  let e = factorEntry(c, "aoe_fragility", t.name);
  if (e) v += W.fragile_aoe * e.strength * lvlOf(c, "aoe", "AOE_LEVEL");
  e = factorEntry(c, "aoe_pull", t.name);
  if (e) v += W.aoe_pull_risk * e.strength * c.pullRisk;
  e = factorEntry(c, "innate_dt", t.name);
  if (e && sl.role === "tank") v += W.tank_innate_dt_per_10pct * e.dt_pct / 10 * lvlOf(c, "physical_damage", "PHYS_LEVEL");
  return v;
}

const key = (names) => names.slice().sort(cmpStr).join("\u0000");
const keySet = (k) => new Set(k.split("\u0000"));

/** Top lineups for a job and a situation: the same search as the reference scorer. Returns [{score, parts, picks:[{trust, slot, reason}]}]. */
export function search(c) {
  const { P, slots, pool, byname } = c;
  const { WD, SY } = P;
  const K = WD.search.per_slot_candidates;
  const cands = slots.map((sl) => pool.map((t) => ({ t, v: soloValue(c, t, sl) })).sort((a, b) => (b.v - a.v) || cmpStr(a.t.name, b.t.name)).slice(0, K).map((x) => x.t));
  // add documented synergy partners of candidates so coupled picks can be found
  const poolnames = new Set(pool.map((t) => t.name));
  const partners = new Map();
  for (const p of SY.pairs) for (const m of p.members) {
    if (!partners.has(m)) partners.set(m, new Set());
    for (const x of p.members) if (x !== m) partners.get(m).add(x);
  }
  slots.forEach((sl, i) => {
    const ex = new Set();
    for (const lst of cands) for (const t of lst) for (const x of (partners.get(t.name) || [])) ex.add(x);
    for (const x of [...ex].sort(cmpStr)) {
      if (poolnames.has(x) && sl.accept_roles.includes(byname.get(x).role) && !cands[i].some((q) => q.name === x)) cands[i].push(byname.get(x));
    }
  });
  const seen = new Map();
  const combo = new Array(slots.length);
  const rec = (d) => {
    if (d === slots.length) {
      if (new Set(combo.map((t) => t.name)).size < 5 || !valid(combo)) return;
      const k = key(combo.map((t) => t.name));
      if (seen.has(k)) return;
      seen.set(k, score(c, combo.slice()));
      return;
    }
    for (const t of cands[d]) { combo[d] = t; rec(d + 1); }
  };
  rec(0);
  const rank = (entries) => entries.sort((a, b) => (b[1] - a[1]) || cmpList(a[0].split("\u0000"), b[0].split("\u0000")));
  const top = rank([...seen.entries()]).slice(0, 20);
  // local search: swap one member with any pool trust, re-assign slots optimally
  const final = new Map();
  for (const [k0] of top) {
    const names0 = k0.split("\u0000");
    let cur = names0.map((n) => byname.get(n));
    let cs = score(c, cur);
    for (let pass = 0; pass < WD.search.local_search_passes; pass++) {
      let improved = false;
      for (let i = 0; i < 5; i++) {
        for (const t of pool) {
          if (cur.some((x) => x.name === t.name)) continue;
          const cand = cur.slice(0, i).concat([t], cur.slice(i + 1));
          if (!valid(cand)) continue;
          const v = score(c, cand);
          if (v > cs + 1e-9) { cur = cand; cs = v; improved = true; }
        }
      }
      if (!improved) break;
    }
    final.set(key(cur.map((t) => t.name)), cs);
    if (!final.has(k0)) final.set(k0, score(c, names0.map((n) => byname.get(n))));
  }
  const ranked = rank([...final.entries()]);
  const picks = [];
  for (const [k, v] of ranked) {
    const ks = keySet(k);
    if (picks.every((p) => [...ks].filter((x) => !p[2].has(x)).length >= WD.search.min_difference)) picks.push([k, v, ks]);
    if (picks.length === WD.search.lineups) break;
  }
  return picks.map(([k]) => explainLineup(c, k.split("\u0000")));
}

/** Score one given lineup (best slot assignment): the same shape as one search() result. Names need not be sorted. */
export function explainLineup(c, names) {
  const { slots, byname } = c;
  const lu = names.slice().sort(cmpStr).map((n) => byname.get(n));
  const { sc, why, parts, assign } = score(c, lu, null, true);
  const order = lu.map((_, i) => i).sort((a, b) => assign[a] - assign[b]);
  const rp = {};
  for (const kk of Object.keys(parts)) rp[kk] = round2(parts[kk]);
  return {
    score: round2(sc), parts: rp,
    picks: order.map((i) => ({ trust: lu[i].name, slot: slots[assign[i]].role, reason: reason(lu[i], why[lu[i].name]), drivers: dedupe(why[lu[i].name]).filter((x) => !x.endsWith(" slot")) })),
  };
}

/**
 * Known trusts that can replace `out` in the lineup `names`: same positional category, not already in it, and the lineup stays legal
 * (one trust per character, at most one Unity Concord trust, the Sheol Gaol ban). Sorted by name. Same as Ctx.swap_options in Python.
 */
export function swapOptions(c, names, out) {
  const { P, byname } = c;
  const cat = categoryOf(P, byname.get(out).role);
  const keep = names.filter((n) => n !== out).map((n) => byname.get(n));
  const res = [];
  for (const t of [...byname.values()].sort((a, b) => cmpStr(a.name, b.name))) {
    if (names.includes(t.name) || categoryOf(P, t.role) !== cat || (c.banUc && t.unity_concord)) continue;
    if (valid(keep.concat([t]))) res.push(t.name);
  }
  return res;
}

/** What changed between two scored lineups: per-part deltas (non-zero, rounded) and the total delta. */
export function scoreDelta(before, after) {
  const keys = [...new Set([...Object.keys(before.parts), ...Object.keys(after.parts)])];
  const parts = {};
  for (const k of keys) { const d = round2((after.parts[k] || 0) - (before.parts[k] || 0)); if (d) parts[k] = d; }
  return { total: round2(after.score - before.score), parts };
}

const dedupe = (a) => a.filter((x, i) => a.indexOf(x) === i);

/** One-line reason: role, job/subjob and slot, then up to six drivers. */
export function reason(t, w) {
  const seen = dedupe(w);
  const slot = seen.filter((x) => x.endsWith(" slot"));
  const rest = seen.filter((x) => !x.endsWith(" slot"));
  const head = `${t.role || "role unconfirmed"} ${t.mainJob || "?"}/${t.subJob || "?"}`; // a role or job no source states
  return head + (slot.length ? " in " + slot[0] : "") + (rest.length ? ": " + rest.slice(0, 6).join(", ") : "");
}

/** Convenience: prepare + context + search. */
export function buildLineups(data, jobCode, sid, { exclude = [], weights = null, learned = null, player = null, mode = null } = {}) {
  const P = prepare(data, { weights, learned });
  const c = makeCtx(P, jobCode, sid, exclude, { player, mode });
  return { c, lineups: search(c) };
}

/** Same lineup tests as the hard rules, for any list of trust records (used by the tests). */
export const isLegal = valid;

/** Windower exec script: the old guide's and the live script's format. `input /ma "<spell>" <me>`, `wait 6` between casts, none after the last. */
export function execScript(names) {
  return names.map((n) => `input /ma "${n}" <me>`).join(`\nwait ${WAIT_SECONDS}\n`);
}

const slug = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");

/** <character>-<mainjob>-<situation>.txt in lowercase with hyphens, e.g. name-rdm-ambuscade.txt; `index` > 1 adds -2, -3. */
export function scriptFilename(character, jobCode, situation, index = 1) {
  const base = [slug(character), slug(jobCode), slug(situation)].filter(Boolean).join("-");
  return `${base}${index > 1 ? "-" + index : ""}.txt`;
}
