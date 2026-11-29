// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// js/routing/engine.js — pure functions, no DOM, no fetch.
// Interface per website.md v0.3 §3.5 / travel.md §7.4. Ranking rules are engine defaults
// (travel.md §8 "Engine guidance"), not sourced game facts.

export const INTERFACE_VERSION = 2;
export const HARD_EXCLUDE = ["never:jugner_s_maw", "mog_garden"];
export const DEFAULT_PRIMARY_AVOID = ["special_currency", "gil_fare", "airship_ferry", ...HARD_EXCLUDE];
// Per-method fallback seconds when cost.seconds is null: navrouter's abstract weights (travel.md §8), tunable.
export const METHOD_WEIGHT = { walk: 10, sg: 2, hp_teleport: 2, wp: 2, proto_wp: 2, maw: 3, unity: 4, airship: 6, ferry: 6, cast: 3, item: 3, outpost: 3 };
const UNKNOWN_PENALTY = 1000;
const MOG_GARDEN_ZONE = 280; // res.zones 280 "Mog Garden" (travel.md §6.5 hard exclude)

const Y = "yes", N = "no", U = "unknown";

// ------------------------------------------------------------------ predicates (three-valued)
export function evalPredicate(p, s, member, opts) {
  if (!p || typeof p !== "object") return U;
  const has = (set, v) => (set == null ? U : set.has(v) ? Y : N);
  const sub = (v) => (v === "{member}" ? member : v);
  switch (p.type) {
    case "all": {
      const r = (p.of || []).map((q) => evalPredicate(q, s, member, opts));
      return r.includes(N) ? N : r.includes(U) ? U : Y;
    }
    case "any": {
      const r = (p.of || []).map((q) => evalPredicate(q, s, member, opts));
      return r.includes(Y) ? Y : r.length && r.every((x) => x === N) ? N : U;
    }
    case "not": {
      const r = evalPredicate(p.of, s, member, opts);
      return r === Y ? N : r === N ? Y : U;
    }
    case "spell_learned": return has(s.learnedSpells, p.id);
    case "key_item": return has(s.keyItems, p.id);
    case "item_owned": {
      if (s.items == null) return U;
      const n = s.items.get(p.id) || 0;
      return n >= (p.min || 1) ? Y : N;
    }
    case "home_point_registered": return has(s.homePoints, typedId("hp", sub(p.id)));
    case "survival_guide_registered": return has(s.survivalGuides, typedId("sg", sub(p.id)));
    case "feature_registered": {
      if (p.kind === "maw") {
        const raw = p.id;
        const abyss = typeof raw === "string" && /^maw:abyssea:/.test(raw);
        if (abyss) {
          if (s.abysseaMaws == null) return U; // field missing/null: never set, not closed
          const z = Number(raw.slice("maw:abyssea:".length));
          if (!Number.isInteger(z)) return U;
          return s.abysseaMaws.has(z) ? Y : U; // not listed = unknown, not closed
        }
        if (s.maws == null) return U;
        const z = typeof raw === "number" ? raw : /^maw:\d+$/.test(String(raw)) ? Number(String(raw).slice(4)) : undefined;
        if (z === undefined) return U;
        return s.maws.has(z) ? Y : U; // not listed = unknown, not closed (website.md §3.5)
      }
      if (p.kind === "waypoint") {
        const id = sub(p.id);
        // rule:wp_join_lsbOffset / enum waypointJoin: Lower Jeuno has no lsbOffset and is always active.
        if (id === "wp:lower-jeuno") return Y;
        return has(s.waypointsAttuned, id);
      }
      return U;
    }
    case "home_point_set": return s.homePointSet == null ? U : s.homePointSet === p.zone ? Y : N;
    case "job_level": {
      const j = s.jobs || {};
      const ok = (x) => x && x.id === p.job && typeof x.level === "number" && x.level >= p.min;
      if (p.side === "main") return j.main == null ? U : ok(j.main) ? Y : N;
      if (p.side === "sub") return j.sub === undefined ? U : ok(j.sub) ? Y : N;
      // "any": jobLevels[job] when captured; otherwise the current main job's level (Coordinator, 2026-11-28)
      if (j.levels) return j.levels.has(p.job) && j.levels.get(p.job) >= p.min ? Y : N;
      return j.main?.level == null ? U : j.main.level >= p.min ? Y : N;
    }
    case "main_level": return s.jobs?.main?.level == null ? U : s.jobs.main.level >= p.min ? Y : N;
    case "nation": return s.nation == null ? U : s.nation.id === p.id ? Y : N;
    case "nation_rank": return s.nation?.rank == null ? U : s.nation.rank >= p.min ? Y : N;
    case "currency_min": {
      const v = s.currencies ? s.currencies[s.currencyAliases?.[p.key] || p.key] : undefined;
      return v == null ? U : v >= p.min ? Y : N;
    }
    case "zone_visited": return has(s.visitedZones, p.id);
    case "quest_completed":
    case "mission_completed":
      if (p.id == null) { opts?.reasons?.push("quest_mission"); return U; }
      if (s.questsCompleted == null) { opts?.reasons?.push("other"); return U; }
      if (s.questsCompleted.has(`${p.type}:${p.log}:${p.id}`)) return Y;
      // absent from a log whose whole list was captured = not completed; any other log/storyline stays unknown
      if (s.questsCaptured && s.questsCaptured.has(`${p.type}:${p.log}`)) return N;
      opts?.reasons?.push("other");
      return U;
    case "world_state": {
      const v = s.extra?.[p.key];
      return v === true ? Y : v === false ? N : U;
    }
    case "manual":
      return opts?.manualAs === Y ? Y : U;
    case "expansion_installed":
    case "unknown":
    default:
      return U;
  }
}

export function typedId(prefix, v) {
  if (typeof v === "string" && v.startsWith(prefix + ":")) return v;
  return `${prefix}:${v}`;
}

function evalAll(reqs, s, member, opts) {
  return evalPredicate({ type: "all", of: reqs || [] }, s, member, opts);
}

/** True if a predicate tree contains a type:"manual" clause. */
export function containsManual(p) {
  if (!p || typeof p !== "object") return false;
  if (p.type === "manual") return true;
  if (Array.isArray(p.of)) return p.of.some(containsManual);
  return containsManual(p.of);
}

/** Zone ids in which the character has a registered Home Point or Survival Guide. */
export function provenAccessZones(graph, s) {
  const z = new Set();
  if (s?.homePoints) for (const r of graph.catalogs?.catalog_hp || []) if (s.homePoints.has(r.id) && r.zoneId != null) z.add(r.zoneId);
  if (s?.survivalGuides) for (const r of graph.catalogs?.catalog_sg || []) if (s.survivalGuides.has(r.id) && r.zoneId != null) z.add(r.zoneId);
  return z;
}

export const ACCESS_PROVEN_LABEL = "access proven by HP/SG";
export const LEVEL_BASED_NOTE = "level-based requirement — judge whether you qualify";
export const MOUNT_ALLOWED_LABEL = "Mounts allowed";
export const MOUNT_OBSERVED_LABEL = "observed in game";
export const UNCHECKED_REQUIREMENT_LABEL = "requirement can't be checked yet";
/** traversal.mount values the engine accepts on walk/maw edges. "mixed" means only part of the hop allows a mount; it is not an error. */
export const TRAVERSAL_MOUNT = new Set(["allowed", "forbidden", "mixed", "unknown"]);

/** Envelope source-kind list (website.md §4.6 / travel.md). Unknown kinds are ignored, never labelled "unknown". */
export const SOURCE_PRECEDENCE = ["ffxiclopedia", "ffxiclopedia-via-search", "square-enix-forums", "bg-wiki"];
export const SOURCE_KINDS = {
  "windower-res": "game resource files",
  "ffxiclopedia": "FFXIclopedia",
  "ffxiclopedia-via-search": "FFXIclopedia (via search)",
  "square-enix-forums": "Square Enix forums",
  "bg-wiki": "BG-Wiki",
  "gamer-escape": "Gamer Escape",
  "navrouter": "NavRouter",
  "lsb-emulator": "LandSandBoat (emulator)",
  "ingame": "observed in game",
};
export function sourceKindLabel(kind) {
  return SOURCE_KINDS[kind] || null;
}

/** True when mountability is an in-game observation (mountBasis ingame_observation). */
export function mountObserved(n) {
  if (!n || typeof n !== "object") return false;
  const basis = n.mountBasis || n.kept;
  const allowed = n.mount === "allowed" || n.resolved === "allowed";
  return allowed && basis === "ingame_observation";
}

/** A small display note for a step or node: allowed + optional observed-in-game tag. */
export function mountNote(n) {
  if (!mountObserved(n)) return null;
  return { zoneId: n.zoneId ?? n.id, label: n.label, mount: "allowed", mountBasis: "ingame_observation", mountObservedAt: n.mountObservedAt || n.observedAt || null };
}

/** Read traversal.mount; unknown or missing values become "unknown" and never throw. */
export function traversalMount(edge) {
  const v = edge?.traversal?.mount;
  return TRAVERSAL_MOUNT.has(v) ? v : "unknown";
}

function walkPreds(reqs, fn) {
  const walk = (p) => {
    if (!p || typeof p !== "object") return;
    fn(p);
    if (Array.isArray(p.of)) p.of.forEach(walk);
    else if (p.of) walk(p.of);
  };
  (reqs || []).forEach(walk);
}

/** job_level "any" fell back to the current main job level because jobLevels is not captured. */
function usedMainLevelFallback(reqs, s) {
  if (s?.jobs?.levels) return false;
  let found = false;
  walkPreds(reqs, (p) => { if (p.type === "job_level" && p.side !== "main" && p.side !== "sub") found = true; });
  return found;
}

// ------------------------------------------------------------------ graph
const EDGE_FILES = ["edges_walk", "edges_transport", "edges_cast", "edges_item"];
const NATION_IDS = { "San d'Oria": 0, Bastok: 1, Windurst: 2 };

/** Merge ref/travel datasets (envelopes or arrays) into an engine graph. Unknown methods are skipped with a warning. */
export function buildGraph(ds = {}) {
  const recs = (x) => (Array.isArray(x) ? x : x?.records || []);
  const warnings = [];
  const enumMethods = recs(ds.enums).find((r) => r.id === "methods")?.values;
  const methods = new Set(enumMethods || ["walk", "maw", "hp_teleport", "sg", "waypoint", "proto_waypoint", "unity", "outpost", "airship", "ferry", "manaclipper", "barge", "npc", "cast", "item"]);
  const edges = [];
  for (const k of EDGE_FILES) for (const e of recs(ds[k])) {
    if (!methods.has(e.method)) { warnings.push(`${k}: edge ${e.id} has unknown method ${JSON.stringify(e.method)}; ignored`); continue; }
    if (e.from == null || e.to == null) { warnings.push(`${k}: edge ${e.id} has no from/to; ignored`); continue; }
    // traversal.mount "mixed" / "unknown" / "allowed" / "forbidden" are all accepted; anything else is ignored, never a crash
    const tm = e.traversal?.mount;
    if (tm != null && !TRAVERSAL_MOUNT.has(tm)) { /* unknown token: ignore, keep the edge */ }
    edges.push(e);
  }
  const datasets = { catalog_hp: recs(ds.catalog_hp), catalog_sg: recs(ds.catalog_sg), catalog_wp: recs(ds.catalog_wp), catalog_maw: recs(ds.catalog_maw),
    edges_unity: recs(ds.edges_unity), edges_outpost: recs(ds.edges_outpost) };
  const networks = [];
  for (const n of recs(ds.networks)) {
    if (!methods.has(n.method)) { warnings.push(`networks: ${n.id} has unknown method ${JSON.stringify(n.method)}; ignored`); continue; }
    networks.push(n);
  }
  const nodes = new Map(recs(ds.nodes).map((n) => [n.id, n]));
  const np = recs(ds.enums).find((r) => r.id === "nationPastZones")?.values || {};
  const nationPastZones = new Map(Object.entries(np).map(([k, v]) => [Number(k), v]));
  const byFrom = new Map(), byTo = new Map(), star = [];
  for (const e of edges) {
    if (e.from === "*") { star.push(e); continue; }
    if (!byFrom.has(e.from)) byFrom.set(e.from, []);
    byFrom.get(e.from).push(e);
    if (e.twoWay) { if (!byTo.has(e.to)) byTo.set(e.to, []); byTo.get(e.to).push(e); }
  }
  // outpost region name -> outpost zone (for @outpostCurrentRegion)
  const outpostByRegion = new Map(datasets.edges_outpost.map((o) => [o.region, o.zoneId]));
  return { nodes, edges, networks, catalogs: datasets, byFrom, byTo, star, outpostByRegion, nationPastZones, warnings,
    hasRouting: edges.length > 0 || networks.length > 0 };
}

function edgeTags(e) {
  return new Set([...(e.tags || []), e.method].filter(Boolean));
}

/** Which paid family an edge belongs to (first match wins), or null. */
function paidFamily(tags, method) {
  if (tags.has("unity_accolades") || (tags.has("special_currency") && method === "unity")) return "unityAccolades";
  if (tags.has("waypoint_currency") || (tags.has("special_currency") && (method === "waypoint" || method === "proto_waypoint"))) return "waypointCurrency";
  if (tags.has("special_currency")) return "special_currency";
  if (tags.has("airship_ferry")) return "airshipFerry";
  if (tags.has("gil_fare")) return "gilFares";
  return null;
}

function choosePay(cost, s, allowCurrency, ctx = {}) {
  let opts = cost?.payOptions || null;
  let factor = 1;
  for (const d of cost?.discounts || []) {
    if (evalAll(d.when, s, ctx.member) === Y) {
      if (d.payOptions) opts = d.payOptions;
      if (typeof d.factor === "number") factor = d.factor;
    }
  }
  if (cost?.byGroup && ctx.fareGroup) {
    const g = cost.byGroup[ctx.fareGroup];
    if (g && typeof g.gil === "number") return { gil: Math.round(g.gil * factor) };
    return {}; // fare group unknown: no cost figure
  }
  if (cost?.pairRules && ctx.from && ctx.to) {
    const cur = cost.pairRules.currency || "kinetic_units";
    for (const rule of cost.pairRules.rules || []) {
      if (rule.fromGroup && ctx.from.group !== rule.fromGroup) continue;
      if (rule.toGroup && ctx.to.group !== rule.toGroup) continue;
      if (rule.sameZone === true && ctx.from.zoneId !== ctx.to.zoneId) continue;
      if (rule.sameZone === false && ctx.from.zoneId === ctx.to.zoneId) continue;
      return { currency: { [cur]: rule.units } };
    }
    return { currency: { [cur]: null } }; // no matching rule: fare unknown, never default
  }
  if (cost?.currencyByPair && !cost?.pairRules) {
    return { currency: Object.fromEntries(Object.keys(cost.currencyByPair).map((k) => [k, null])) };
  }
  if (!opts) {
    const p = {};
    if (typeof cost?.gil === "number") p.gil = Math.round(cost.gil * factor);
    else if (cost && "gil" in cost && cost.gil == null) p.gil = null;
    if (cost?.currency) p.currency = cost.currency;
    return p;
  }
  const allowed = opts.filter((o) => allowCurrency || !o.currency);
  if (!allowed.length) return null;
  // gil options first (cheapest), currency-only options only when no gil option is allowed
  allowed.sort((a, b) => (a.gil == null) - (b.gil == null) || (a.gil || 0) - (b.gil || 0));
  const o = allowed[0];
  return o.gil != null ? { gil: Math.round(o.gil * factor) } : { currency: o.currency };
}

/** Resolve a dynamic endpoint from state; returns {to} or {why}. */
export function resolveEndpoint(graph, s, to) {
  if (typeof to !== "string" || !to.startsWith("@")) return { to };
  if (to === "@homePointSet") return s.homePointSet != null ? { to: s.homePointSet } : { why: "set Home Point not captured yet" };
  if (to === "@outpostCurrentRegion") {
    if (s.zoneId == null) return { why: "current zone not known, so the current region's outpost is unknown" };
    const region = graph.nodes.get(s.zoneId)?.region;
    const z = region ? graph.outpostByRegion.get(region) : undefined;
    return z != null ? { to: z } : { why: "no outpost known for the current region" };
  }
  if (to === "@nationPast") {
    if (s.nation?.id == null) return { why: "nation not known, so the past-nation destination is unknown" };
    const z = graph.nationPastZones?.get(s.nation.id);
    return z != null ? { to: z } : { why: "no past-nation destination for this nation" };
  }
  return { why: `unknown dynamic endpoint ${to}` };
}

function memberZone(m) { return typeof m === "object" ? m.zoneId : m; }
function memberId(m) { return typeof m === "object" ? m.id : m; }

/** Outgoing moves from node u (indexed edges + reverse twoWay + "*" edges + lazy hub expansion). */
function* moves(graph, u, s, excluded) {
  const emit = function* (e, rawTo, rev) {
    const r = resolveEndpoint(graph, s, rawTo);
    if (r.why) { excluded.set(e.id, r.why); return; }
    if (r.to != null && r.to !== u) yield { e, to: r.to, rev };
  };
  for (const e of graph.byFrom.get(u) || []) yield* emit(e, e.to, false);
  for (const e of graph.byTo.get(u) || []) yield { e, to: e.from, rev: true };
  for (const e of graph.star) yield* emit(e, e.to, false);
  for (const net of graph.networks) {
    if (Array.isArray(net.members)) {
      if (!net.members.includes(u)) continue;
      for (const z of net.members) if (z !== u) yield { e: net, to: z, hub: { fromMember: u, toMember: z } };
      continue;
    }
    const members = graph.catalogs[net.members] || [];
    if (Array.isArray(net.origins)) {
      // one-way from origin NPC towns to each destination record (Unity, outposts)
      for (const o of net.origins.filter((x) => x.zoneId === u)) for (const m of members) {
        if (m.zoneId == null || m.zoneId === u) continue;
        yield { e: net, to: m.zoneId, hub: { origin: o, toMember: m.id, record: m } };
      }
      continue;
    }
    const here = members.filter((m) => memberZone(m) === u);
    if (!here.length) continue;
    for (const a of here) for (const b of members) {
      if (memberZone(b) === u) continue;
      if (a.destinationOnly) continue;
      yield { e: net, to: memberZone(b), hub: { fromMember: memberId(a), toMember: memberId(b), from: a, record: b } };
    }
  }
}

function hubRequirement(e, s, hub, reasons) {
  const parts = [];
  const o = reasons ? { reasons } : undefined;
  if (hub.origin) {
    const nat = NATION_IDS[hub.origin.nation];
    const reqs = (e.memberRequires || []).map((q) => (q.id === "{originNation}" ? { ...q, id: nat ?? -1 } : q));
    parts.push(evalAll(reqs, s, hub.toMember, o));
    parts.push(evalAll(hub.record?.requires, s, hub.toMember, o));
  } else {
    parts.push(evalAll(e.memberRequires, s, hub.fromMember, o));
    parts.push(evalAll(e.memberRequires, s, hub.toMember, o));
  }
  return parts.includes(N) ? N : parts.includes(U) ? U : Y;
}

function search(graph, s, from, to, cfg) {
  const dist = new Map([[from, 0]]);
  const prev = new Map();
  const steps = new Map([[from, 0]]);
  const open = [[0, from]];
  const done = new Set();
  const maxSteps = cfg.maxSteps || 40;
  while (open.length) {
    let bi = 0;
    for (let i = 1; i < open.length; i++) if (open[i][0] < open[bi][0]) bi = i;
    const [d, u] = open.splice(bi, 1)[0];
    if (done.has(u)) continue;
    done.add(u);
    if (u === to) break;
    if (steps.get(u) >= maxSteps) continue;
    for (const mv of moves(graph, u, s, cfg.excluded)) {
      const e = mv.e;
      const tags = edgeTags(e);
      if (mv.hub?.record?.tags) for (const t of mv.hub.record.tags) tags.add(t);
      if (HARD_EXCLUDE.some((t) => tags.has(t)) || mv.to === MOG_GARDEN_ZONE) continue;
      if (cfg.avoid.some((t) => tags.has(t))) continue;
      if (cfg.avoidMethods.has(e.method)) continue;
      const fam = paidFamily(tags, e.method);
      if (fam && !cfg.paidAllowed[fam]) continue;
      const reasons = [];
      let req = evalAll(e.requires, s, undefined, { reasons });
      if (mv.hub) {
        const h = hubRequirement(e, s, mv.hub, reasons);
        req = [req, h].includes(N) ? N : [req, h].includes(U) ? U : Y;
      }
      const node = graph.nodes.get(mv.to);
      let accessProven = false;
      if (node?.entryRequires) {
        const z = node.zoneId ?? (typeof mv.to === "number" ? mv.to : null);
        const proven = z != null && cfg.provenZones?.has(z);
        const nr = evalAll(node.entryRequires, s, undefined, { reasons });
        req = [req, nr].includes(N) ? N : [req, nr].includes(U) ? U : Y;
        if (proven && nr === Y) accessProven = true;
      }
      if (req === U && reasons.length === 0) reasons.push("other");
      const onlyUnchecked = req === U && reasons.length > 0 && reasons.every((r) => r === "quest_mission");
      if (req === N) continue;
      if (req === U && !cfg.allowUnknown && !onlyUnchecked) continue;
      const cost = mv.hub?.record?.cost && !e.cost?.payOptions && !e.cost?.byGroup && !e.cost?.pairRules ? mv.hub.record.cost : e.cost;
      const fareGroup = mv.hub?.record?.fareGroup ? (mv.hub.from?.cityKey != null && mv.hub.from.cityKey === mv.hub.record.cityKey ? "sameCity" : mv.hub.record.fareGroup) : null;
      const pay = choosePay(cost, s, cfg.paidAllowed.special_currency || !!fam, { member: mv.hub?.fromMember, fareGroup, from: mv.hub?.from, to: mv.hub?.record });
      if (pay === null) continue;
      const secs = typeof e.cost?.seconds === "number" ? e.cost.seconds : (METHOD_WEIGHT[e.method] ?? 5);
      const w = secs + (req === U ? (cfg.unknownPenalty ?? UNKNOWN_PENALTY) : 0) + (cfg.preferLowGil ? (pay.gil || 0) / 100 : 0) + 0.001;
      const nd = d + w;
      if (!dist.has(mv.to) || nd < dist.get(mv.to)) {
        dist.set(mv.to, nd);
        steps.set(mv.to, steps.get(u) + 1);
        prev.set(mv.to, { u, mv, req, pay, fam, secs, accessProven, requirementUnchecked: onlyUnchecked });
        open.push([nd, mv.to]);
      }
    }
  }
  if (!dist.has(to)) return null;
  const out = [];
  for (let v = to; v !== from; v = prev.get(v).u) out.unshift({ v, ...prev.get(v) });
  return toRoute(out, s, graph);
}

function toRoute(path, s, graph) {
  const total = { steps: path.length, gil: 0, seconds: 0, currency: {}, recastWarnings: [] };
  const unverified = [];
  const unconfirmedData = [];
  const seenRecast = new Set();
  const steps = path.map((p) => {
    const e = p.mv.e;
    if (p.pay.gil) total.gil += p.pay.gil;
    for (const [k, v] of Object.entries(p.pay.currency || {})) {
      if (v == null || total.currency[k] === null) total.currency[k] = null;
      else total.currency[k] = (total.currency[k] || 0) + v;
    }
    if (p.pay.gil === null && total.gil === 0) total.unknownGil = true;
    total.seconds += p.secs;
    const rk = e.cost?.recast?.key;
    if (rk) { if (seenRecast.has(rk)) total.recastWarnings.push(rk); seenRecast.add(rk); }
    const eid = p.mv.hub ? `${e.id}:${p.mv.hub.fromMember ?? p.mv.hub.origin?.zoneId}-${p.mv.hub.toMember}` : e.id;
    if (p.req === U) unverified.push(eid);
    if ((e.unconfirmed || []).length || (p.mv.hub?.record?.unconfirmed || []).length) unconfirmedData.push(eid);
    const step = { from: p.u, to: p.v, method: e.method, edgeId: eid, requirementsMet: p.req, pay: p.pay };
    if (e.via) step.via = e.via;
    const lbl = e.label || p.mv.hub?.record?.label;
    if (lbl) step.label = lbl;
    if (e.twoWay === false && (e.method === "walk" || e.method === "maw")) step.oneWay = true;
    if (p.fam) step.paidFamily = p.fam;
    if (e.kind) step.kind = e.kind;
    if (p.rev && e.kind && e.kind !== "line") step.kind = e.kind;
    if (e.note) step.detail = e.note;
    if (p.accessProven) step.accessProven = true;
    if (p.requirementUnchecked) step.requirementUnchecked = true;
    const reqs = [...(e.requires || []), ...(e.memberRequires || []), ...(p.mv.hub?.record?.requires || [])];
    if (usedMainLevelFallback(reqs, s)) step.levelBased = true;
    const notes = [p.u, p.v].map((id) => mountNote(graph?.nodes.get(id))).filter(Boolean);
    if (notes.length) step.mountNote = notes;
    return step;
  });
  if (!Object.keys(total.currency).length) delete total.currency;
  return { totalCost: total, steps, unverified, unconfirmedData };
}

function routeKey(r) { return r.steps.map((x) => x.edgeId).join("|"); }

function variants(graph, s, from, to, cfg, limit = 3) {
  const best = search(graph, s, from, to, cfg);
  if (!best) return [];
  const out = [best];
  const seen = new Set([routeKey(best)]);
  // "best, then best without method X" (travel.md §10 idea reuse)
  for (const m of [...new Set(best.steps.map((x) => x.method))].filter((m) => m !== "walk")) {
    if (out.length >= limit) break;
    const alt = search(graph, s, from, to, { ...cfg, avoidMethods: new Set([...cfg.avoidMethods, m]) });
    if (alt && !seen.has(routeKey(alt))) { seen.add(routeKey(alt)); out.push(alt); }
  }
  if (cfg.allowUnknown) {
    // also surface the best route that relies on unknown requirements (ranked after verified ones)
    const u = search(graph, s, from, to, { ...cfg, unknownPenalty: 0 });
    if (u && !seen.has(routeKey(u))) { seen.add(routeKey(u)); out.push(u); }
  }
  return out;
}

export function rankRoutes(list) {
  return list.slice().sort((a, b) =>
    (a.unverified.length > 0) - (b.unverified.length > 0) ||
    a.totalCost.seconds - b.totalCost.seconds || (a.totalCost.gil || 0) - (b.totalCost.gil || 0) || a.totalCost.steps - b.totalCost.steps);
}

/**
 * findRoutes(graph, state, {from, to, options}) -> {ok, routes, alternatives, reason?}
 * options: avoid, unityAccolades, waypointCurrency, gilFares, airshipFerry, preferMount, now,
 *          allowUnverified, preferLowGil, maxSteps, useHomePoints, useSurvivalGuides (UI toggles)
 */
export function findRoutes(graph, state, request = {}) {
  const { from, to } = request;
  const o = { preferMount: true, allowUnverified: false, unityAccolades: false, waypointCurrency: false, gilFares: false,
    airshipFerry: false, useHomePoints: true, useSurvivalGuides: true, ...(request.options || {}) };
  if (!graph || !graph.hasRouting) return { ok: false, routes: [], alternatives: [], reason: "no travel dataset loaded" };
  if (from == null || to == null) return { ok: false, routes: [], alternatives: [], reason: "choose a start and a destination" };
  if (from === to) return { ok: true, routes: [], alternatives: [], reason: "start and destination are the same" };
  if (to === MOG_GARDEN_ZONE || from === MOG_GARDEN_ZONE) return { ok: false, routes: [], alternatives: [], reason: "Mog Garden is excluded from routing" };
  const avoidMethods = new Set();
  if (!o.useHomePoints) avoidMethods.add("hp_teleport");
  if (!o.useSurvivalGuides) avoidMethods.add("sg");
  const userAvoid = (o.avoid || DEFAULT_PRIMARY_AVOID).filter((t) => !["special_currency", "gil_fare", "airship_ferry"].includes(t));
  const paidPrimary = { special_currency: false, unityAccolades: o.unityAccolades, waypointCurrency: o.waypointCurrency, gilFares: o.gilFares, airshipFerry: o.airshipFerry };
  const excluded = new Map();
  const provenZones = provenAccessZones(graph, state);
  const base = { excluded, provenZones, avoid: [...new Set([...userAvoid, ...HARD_EXCLUDE])], avoidMethods, allowUnknown: o.allowUnverified, preferLowGil: !!o.preferLowGil, maxSteps: o.maxSteps };
  const routes = rankRoutes(variants(graph, state, from, to, { ...base, paidAllowed: paidPrimary }));
  const allPaid = { special_currency: true, unityAccolades: true, waypointCurrency: true, gilFares: true, airshipFerry: true };
  const primaryKeys = new Set(routes.map(routeKey));
  const alternatives = rankRoutes(variants(graph, state, from, to, { ...base, paidAllowed: allPaid }))
    .filter((r) => !primaryKeys.has(routeKey(r)) && r.steps.some((st) => st.paidFamily && !paidPrimary[st.paidFamily]));
  const ok = routes.length > 0 || alternatives.length > 0;
  const extra = { excluded: [...excluded].map(([edgeId, why]) => ({ edgeId, why })), warnings: graph.warnings || [] };
  return ok ? { ok, routes, alternatives, ...extra } : { ok: false, routes, alternatives, reason: o.allowUnverified ? "no route found" : "no verified route found (try allowing unverified routes)", ...extra };
}
