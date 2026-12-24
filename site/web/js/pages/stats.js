// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { el, initPage, card, srcLine, callout, badge, na, statusBadge } from "../ui.js";
import { loadRef } from "../lib/data.js";
import { normalizeState } from "../lib/state.js";
import { fmtNum, fmtTime, age } from "../lib/format.js";
import { attributeRows, combatRows, gearChangedSince, notSentRows, magicSkills, RESISTS, skillsByCategory, currencyGroups, enchantmentBadge, joinSpells } from "../lib/joins.js";
import { dataTable } from "../table.js";
import { summarizeAep } from "../lib/ascension.js";
import { makeTabs, mountTabs } from "../tabs.js";

const pretty = (k) => k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

const KEYS = ["status", "profile_stats", "skills", "equipment", "merits", "job_points", "currencies", "spells", "alter_ego_points"];
// which files each tab is drawn from (a partial refresh redraws only the tabs whose files changed)
const TAB_DEPS = {
  overview: ["status", "profile_stats", "skills", "equipment", "alter_ego_points"], spells: ["spells", "status"], skills: ["skills"],
  equipment: ["equipment"], merits: ["merits", "job_points", "status"], currencies: ["currencies"],
};

initPage("stats", async ({ main, data, char, onUpdate }) => {
  let [status, profile, skills, equipment, merits, jp, currencies, spells, aep] = await Promise.all(KEYS.map((k) => data.section(k)));
  let enums = null;
  try { enums = await loadRef("enums"); } catch (e) { main.append(callout("warn", "This install is incomplete.", "Re-extract the release zip into the site folder so the reference files are present. Names fall back to the addon's own.")); }
  const missing = (sec, what) => el("p", { class: "empty", text: sec.error === "missing" ? `${what} has not been captured yet.` : `${what} could not be read (${sec.error}). Reload in a moment.` });
  const fileStatus = (sec) => (sec.entry?.status && sec.entry.status !== "ok" ? statusBadge(sec.entry.status) : null);

  const bodies = () => {
  const T = {}; // tab bodies
  const overview = (T.overview = el("div"));
  // ---- header card
  const s = status.data;
  if (s) {
    const job = (j) => (j ? `${j.abbr} ${j.level ?? "?"}` : "—");
    overview.append(el("div", { class: "metrics compact" },
      metric(`${job(s.mainJob)} / ${job(s.subJob)}`, "Jobs", s.mainJob?.name ? `${s.mainJob.name} / ${s.subJob?.name || "no support job"}` : ""),
      metric(`${fmtNum(s.vitals?.hp)} / ${fmtNum(s.vitals?.maxHp)}`, "HP", `MP ${fmtNum(s.vitals?.mp)} / ${fmtNum(s.vitals?.maxMp)} · TP ${fmtNum(s.vitals?.tp)}`),
      metric(s.itemLevel ?? "—", "Item level", `Superior ${s.superiorLevel ?? "—"} · Master ${s.masterLevel ?? "not available"}`),
      metric(s.nation ? s.nation.name : "—", "Nation", s.nationRank != null ? `Rank ${s.nationRank}` : "rank unknown")));
    const kv = el("dl", { class: "kv" },
      el("dt", { text: "Current zone" }), el("dd", {}, s.zone ? `${s.zone.name}` : na("zone unknown")),
      el("dt", { text: "Vitals captured" }), el("dd", { text: s.vitals?.capturedAt ? `${fmtTime(s.vitals.capturedAt)} (${age(s.vitals.capturedAt)})` : "—" }));
    const body = [kv];
    if (Array.isArray(s.jobLevels)) {
      const det = el("details", {}, el("summary", { text: "All job levels" }),
        dataTable([{ key: "abbr", label: "Job" }, { key: "level", label: "Level", num: true }], s.jobLevels));
      body.push(det);
    } else body.push(el("p", { class: "small", text: "All-job level table not captured yet (only main and support job are known)." }));
    overview.append(card("Status", srcLine(s.vitals?.source || "windower-api", status.entry?.updatedAt), ...body));
  } else overview.append(card("Status", null, missing(status, "Status")));

  // ---- attributes + combat
  const p = profile.data;
  const grid = el("div", { class: "grid cols-2" });
  if (p) {
    const rows = attributeRows(p);
    const t = el("table", { class: "data" },
      el("thead", {}, el("tr", {}, ["Attribute", "Base", "Added", "Shown total"].map((h, i) => el("th", { class: i ? "num" : null, text: h })))),
      el("tbody", {}, rows.map((r) => el("tr", {}, el("td", { text: r.label }), el("td", { class: "num", text: fmtNum(r.base) }),
        el("td", { class: "num", text: r.added === null ? "—" : "+" + fmtNum(r.added) }), el("td", { class: "num" }, el("span", { class: "attr-total", text: fmtNum(r.total) }))))));
    grid.append(card("Attributes", el("span", {}, fileStatus(profile), " ", srcLine(`${p.source} ${p.packet || ""}`.trim(), p.capturedAt || profile.entry?.updatedAt, p.capturedAt ? null : "packet capture time not recorded")),
      t, el("p", { class: "small", text: "Added = bonus from gear and effects as reported by the game. Shown total = base + added, a display sum only." })));
    const combat = el("dl", { class: "kv kv4" },
      el("dt", { text: "Attack" }), el("dd", {}, p.attack != null ? el("span", { class: "big", text: fmtNum(p.attack) }) : na("not yet captured")),
      el("dt", { text: "Defense" }), el("dd", {}, p.defense != null ? el("span", { class: "big", text: fmtNum(p.defense) }) : na("not yet captured")));
    const res = el("dl", { class: "kv kv4" }, RESISTS.flatMap((k) => [el("dt", { text: pretty(k) }), el("dd", {}, p.resistances?.[k] != null ? fmtNum(p.resistances[k]) : na("not yet captured"))]));
    grid.append(card("Combat", srcLine(`${p.source} ${p.packet || ""}`.trim(), p.capturedAt || profile.entry?.updatedAt), combat,
      ...snapshotBlock(p, status.data, equipment), el("h3", { text: "Resistances" }), res,
      el("h3", { text: "Not sent by the game" }), notSentList(p, magicSkills(skills.data, enums))));
  } else grid.append(card("Attributes", null, missing(profile, "Profile stats")));
  overview.append(grid);
  // ---- compact Alter Ego Points summary card (site 0.9.0)
  {
    const aepSum = summarizeAep(aep.data);
    const link = el("a", { class: "aep-link", href: "trusts.html?c=" + encodeURIComponent(char.key) + "#trust-ascension", text: "Open Trust Ascension on Trusts page →" });
    const aepCard = aepSum.state === "ready"
      ? card("Alter Ego Points", el("span", {}, fileStatus(aep), " ", srcLine("packet " + aepSum.source, aepSum.capturedAt || aep.entry?.updatedAt)),
          el("dl", { class: "kv kv4" },
            el("dt", { text: "Unspent" }), el("dd", { text: fmtNum(aepSum.unspent) + " / " + fmtNum(aepSum.cap) }),
            el("dt", { text: "Total spent" }), el("dd", { text: fmtNum(aepSum.totalSpent) + " / " + fmtNum(aepSum.maxPossible) }),
            el("dt", { text: "Maxed upgrades" }), el("dd", { text: aepSum.maxedCount + " / " + aepSum.totalUpgrades }),
            el("dt", { text: "Details" }), el("dd", {}, link)))
      : card("Alter Ego Points", fileStatus(aep),
          el("p", { class: "small", text: aepSum.state === "missing" ? "Not captured yet (requires CharacterInfo 0.3.0+ and zoning once)." : aepSum.note }),
          link);
    aepCard.classList.add("aep-summary-card");
    overview.append(aepCard);
  }

  // ---- skills (stacked full-width vertical column bar graphs, BG-Wiki verified caps)
  const skillsBody = (T.skills = el("div"));
  if (skills.data) {
    const stack = el("div", { class: "skills-charts" });
    for (const grp of skillsByCategory(skills.data, enums)) {
      stack.append(skillChartCard(grp));
    }
    skillsBody.append(el("p", {}, srcLine(skills.data.source, skills.entry?.updatedAt)), stack);
  } else skillsBody.append(missing(skills, "Skills"));

  // ---- equipment
  const equipBody = (T.equipment = el("div"));
  if (equipment.data) {
    const slots = (equipment.data.slots || []).slice().sort((a, b) => a.slotId - b.slotId);
    const slotName = (sl) => enums?.records?.slots?.[String(sl.slotId)]?.en || sl.slot;
    equipBody.append(el("p", {}, srcLine(equipment.data.source, equipment.entry?.updatedAt)),
      el("div", { class: "equip-grid" }, slots.map((sl) => {
        const it = sl.item;
        const b = it ? enchantmentBadge(it.enchantment) : null;
        return el("div", { class: "equip" }, el("div", { class: "slot", text: slotName(sl) }),
          it ? [el("div", { class: "item", text: it.name || `Unknown item id ${it.id}` }), el("div", { class: "where", text: `${it.bag?.name || "?"} · slot ${it.bagSlot ?? "?"}` }),
            b ? badge(b.text, b.usable ? "ok" : "warn") : null] : el("div", { class: "where", text: "empty" }));
      })));
  } else equipBody.append(missing(equipment, "Equipment"));

  // ---- merits + job points
  const mj = (T.merits = el("div", { class: "grid cols-2" }));

  if (merits.data) {
    const m = merits.data;
    const inv = Object.entries(m.invested || {}).map(([k, v]) => ({ key: k, name: pretty(k), rank: v }));
    mj.append(card("Merit points", srcLine(m.source, merits.entry?.updatedAt),
      el("dl", { class: "kv" }, el("dt", { text: "Unspent" }), el("dd", { text: `${fmtNum(m.unspent)} of ${fmtNum(m.max)} max` }),
        el("dt", { text: "Limit points" }), el("dd", { text: fmtNum(m.limitPoints) })),
      el("h3", { text: "Invested" }), dataTable([{ key: "name", label: "Merit" }, { key: "rank", label: "Rank", num: true }], inv, { initialSort: { key: "name", dir: 1 } })));
  } else mj.append(card("Merit points", null, missing(merits, "Merits")));
  if (jp.data) {
    const rows = (jp.data.jobs || []).map((j) => ({ ...j }));
    const main_ = status.data?.mainJob?.id;
    const cur = rows.find((j) => j.id === main_);
    mj.append(card("Job points", srcLine(jp.data.source, jp.entry?.updatedAt),
      dataTable([{ key: "abbr", label: "Job" }, { key: "spent", label: "Spent", num: true }, { key: "unspent", label: "Unspent", num: true }, { key: "capacityPoints", label: "Capacity pts", num: true, render: (r) => fmtNum(r.capacityPoints) }],
        rows, { rowClass: (r) => (r.spent || r.unspent ? null : "dim") }),
      cur ? el("details", {}, el("summary", { text: `${cur.abbr} job point categories` }),
        dataTable([{ key: "name", label: "Category" }, { key: "v", label: "Points", num: true }], Object.entries(cur.categories || {}).map(([k, v]) => ({ name: pretty(k), v })))) : null));
  } else mj.append(card("Job points", null, missing(jp, "Job points")));

  // ---- currencies
  const curBody = (T.currencies = el("div"));
  if (currencies.data) {
    if (currencies.entry?.status === "stale") curBody.append(callout("warn", "Currency figures are stale.", `Last received ${fmtTime(currencies.entry.updatedAt)} (${age(currencies.entry.updatedAt)}). Open the Currencies menu in game to refresh them.`));
    const groups = currencyGroups(currencies.data);
    const search = el("input", { type: "search", placeholder: "Filter currencies…", "aria-label": "Filter currencies" });
    const zero = el("input", { type: "checkbox", id: "show-zero" });
    curBody.append(el("div", { class: "toolbar" }, search, el("label", { for: "show-zero" }, zero, "Show zero balances")));
    const g = el("div", { class: "grid cols-3" });
    const tables = [];
    const visible = (list) => (zero.checked ? list : list.filter((r) => r.value !== 0));
    for (const grp of groups) {
      const t = dataTable([{ key: "display", label: "Currency" }, { key: "value", label: "Amount", num: true, sort: (r) => r.value, render: (r) => (typeof r.shown === "number" ? fmtNum(r.shown) : na(r.shown)) }], visible(grp.list), { empty: "All zero (tick Show zero balances)." });
      t._all = grp.list;
      tables.push(t);
      g.append(card(grp.label, grp.capturedAt ? el("span", { class: "src", text: `received ${age(grp.capturedAt)}` }) : el("span", { class: "src", text: "windower-api" }), t));
    }
    search.addEventListener("input", () => tables.forEach((t) => t.setFilter(search.value)));
    zero.addEventListener("change", () => tables.forEach((t) => t.setRows(visible(t._all))));
    curBody.append(g);
  } else curBody.append(missing(currencies, "Currencies"));
  const sp = { spells, status };
  T.spells = (ctx) => spellsTab({ ...sp, enums, char, ctx });
  return T;
  };
  let T = bodies();
  const tabFn = (k) => (k === "spells" ? (ctx) => T.spells(ctx) : () => T[k]);
  const strip = makeTabs({ page: "stats", charKey: char.key, label: "Stats sections", tabs: [
    { key: "overview", label: "Attributes & combat", build: tabFn("overview") },
    { key: "spells", label: "Spells", build: tabFn("spells") },
    { key: "skills", label: "Skills", build: tabFn("skills") },
    { key: "equipment", label: "Equipment", build: tabFn("equipment") },
    { key: "merits", label: "Merits & JP", build: tabFn("merits") },
    { key: "currencies", label: "Currencies", build: tabFn("currencies") },
  ] });
  mountTabs(main, strip);

  // Partial refresh: only the tabs drawn from a changed file are redrawn (the open one at once, with its filter, ticks, open
  // sections, sub-tab, scroll and focus kept; a hidden one when you next open it). A new currencies.json does not touch Spells.
  onUpdate(async ({ changed }) => {
    const tabs = Object.keys(TAB_DEPS).filter((k) => TAB_DEPS[k].some((d) => changed.has(d)));
    if (!tabs.length) return [];
    [status, profile, skills, equipment, merits, jp, currencies, spells, aep] = await Promise.all(KEYS.map((k) => data.section(k)));
    const next = bodies();
    const LABEL = { overview: "Attributes & combat", spells: "Spells", skills: "Skills", equipment: "Equipment", merits: "Merits & JP", currencies: "Currencies" };
    const done = [];
    for (const k of tabs) {
      T[k] = next[k];
      const how = strip.update(k, { build: tabFn(k) });
      done.push(how === "redrawn" ? LABEL[k] : `${LABEL[k]} (when opened)`);
    }
    return done;
  });
});

// ---- spells: one sub-tab per category (learned spells), then the unlearned spells grouped by job
function spellsTab({ spells, status, enums, char, ctx }) {
  const wrap = el("div");
  if (!spells.data) {
    wrap.append(el("p", { class: "empty", text: spells.error === "missing" ? "Spells have not been captured yet." : `Spells could not be read (${spells.error}). Reload in a moment.` }));
    return wrap;
  }
  const st = normalizeState({ status: status.data, spells: spells.data });
  const levels = st.jobs.levels || new Map([st.jobs.main, st.jobs.sub].filter((j) => j && typeof j.level === "number").map((j) => [j.id, j.level]));
  const host = el("div", {}, el("p", { class: "small" }, srcLine(spells.data.source, spells.entry?.updatedAt)));
  wrap.append(host);
  loadRef("spells").then((ref) => {
    const j = joinSpells(ref, st.learnedSpells, enums, levels);
    const tabs = j.categories.map((c) => ({ key: c.type.toLowerCase(), label: `${c.label} (${c.rows.length})`, build: () => categoryBody(c) }));
    tabs.push({ key: "unlearned", label: "Unlearned by job", build: () => unlearnedBody(j) });
    const t = makeTabs({ page: "stats", charKey: char.key, label: "Spell categories", tabs, level: ctx.parent ? ctx.parent.level + 1 : 0, parent: ctx.parent, parentKey: ctx.parentKey, fit: true });
    host.append(t.root);
    t.start();
  }).catch(() => host.append(callout("warn", "This install is incomplete.", "Re-extract the release zip into the site folder so the reference files are present.")));
  return wrap;
}

function categoryBody(c) {
  if (!c.rows.length) return el("p", { class: "empty", text: `No ${c.label} learned.` });
  return el("div", {}, el("p", { class: "small", text: `${c.rows.length} of ${c.total} ${c.label} spells learned. Level and job are the level each job learns the spell at.` }),
    dataTable([
      { key: "name", label: "Spell" },
      { key: "minLevel", label: "Level · job", sort: (r) => r.minLevel, render: (r) => r.jobsText || na("no job listed") },
      { key: "element", label: "Element" },
      { key: "mp", label: "MP", num: true, render: (r) => (r.mp === null ? "—" : fmtNum(r.mp)) },
      { key: "cast", label: "Cast time", num: true, render: (r) => (r.cast === null ? "—" : `${r.cast}s`) },
    ], c.rows, { initialSort: { key: "minLevel", dir: 1 } }));
}

function unlearnedBody(j) {
  if (!j.jobs.length) return el("p", { class: "empty", text: "No unlearned spells." });
  const body = el("div", {}, el("p", { class: "small", text: "Spells not yet learned, by job and learn level. A spell shows once under every job that learns it. Marked rows are at or under the current level in that job." }));
  for (const g of j.jobs) {
    const lvl = g.level === null ? "level unknown" : `level ${g.level}`;
    const sum = `${g.name} (${g.abbr}) · ${lvl} · ${g.spells.length} unlearned${g.buyable ? ` · ${g.buyable} at or under level` : ""}`;
    const d = el("details", { class: "spell-job", open: g.buyable > 0 }, el("summary", { text: sum }),
      dataTable([
        { key: "level", label: "Learn level", num: true },
        { key: "name", label: "Spell" },
        { key: "category", label: "Category" },
        { key: "element", label: "Element" },
        { key: "mp", label: "MP", num: true, render: (r) => (r.mp === null ? "—" : fmtNum(r.mp)) },
        { key: "buyable", label: "", sort: (r) => (r.buyable ? 0 : 1), render: (r) => (r.buyable ? badge("level reached", "ok") : "") },
      ], g.spells, { rowClass: (r) => (r.buyable ? "buy" : null), initialSort: { key: "level", dir: 1 } }));
    body.append(d);
  }
  if (j.noJob) body.append(el("p", { class: "small", text: `${j.noJob} unlearned spell${j.noJob === 1 ? " has" : "s have"} no job level in the reference data and ${j.noJob === 1 ? "is" : "are"} not listed.` }));
  return body;
}

// /checkparam snapshot (profile_stats.combat): values exactly as the game reported them at capture time
function snapshotBlock(p, st, equipment) {
  const c = p.combat;
  const out = [el("h3", { text: "Snapshot (/checkparam)" })];
  if (p.combatCheck?.status === "no_reply") out.push(el("p", {}, badge(`last /checkparam got no reply (${fmtTime(p.combatCheck.at)})`, "warn")));
  const rows = combatRows(p);
  if (!rows) {
    out.push(el("p", { class: "empty", text: "No snapshot yet. Type //ci checkparam in game (it also runs after login and after a job change)." }));
    return out;
  }
  const job = (j) => (j && j !== null ? `${j.abbr} ${j.level ?? "?"}` : "—");
  out.push(el("p", {}, srcLine(`${c.source} ${c.packet || ""}`.trim(), c.capturedAt, `${job(c.mainJob)} / ${job(c.subJob)}`)));
  const val = (x) => (x === null ? na("not received") : fmtNum(x));
  out.push(el("dl", { class: "kv" }, rows.flatMap((r) => [el("dt", { text: r.label }),
    el("dd", {}, r.b === undefined ? val(r.a) : [val(r.a), " / ", val(r.b)])])));
  const notes = [];
  if (gearChangedSince(p, equipment.data, equipment.entry?.updatedAt) === true) notes.push(`Gear changed since this snapshot (equipment captured ${fmtTime(equipment.entry?.updatedAt || equipment.data.updatedAt)}).`);
  if (st?.mainJob && c.mainJob && (st.mainJob.abbr !== c.mainJob.abbr || st.subJob?.abbr !== c.subJob?.abbr)) notes.push("Job changed since this snapshot.");
  for (const n of notes) out.push(el("p", {}, badge(n, "warn")));
  return out;
}

function notSentList(p, magic) {
  return el("ul", { class: "traits" }, notSentRows(p).map((r) => {
    if (r.key !== "magicAccuracy") return el("li", {}, `${r.label}: `, na(r.text));
    const skills = magic.length ? magic.map((m) => `${m.name} ${m.level}`).join(" · ") : "no magic skill above 0";
    return el("li", {}, `${r.label}: `, na(r.text), el("div", { class: "small", text: `Skill: ${skills}` }), el("div", { class: "small", text: "Food, gear and buffs add to it." }));
  }));
}

function metric(val, label, detail) {
  return el("div", { class: "metric" }, el("div", { class: "metric-val", text: String(val) }), el("div", { class: "metric-label", text: label }), el("div", { class: "metric-detail", text: detail || "" }));
}

// ---- Skills vertical column bar graphs (CSP-safe SVG, zero inline styles)
// Theoretical base caps verified from BG-Wiki (Combat_skills & Crafting):
//   Combat / Magic / Puppet: Lv 99 A+ base cap = 424 (natural base skill, excluding merits & gear; auto-extends if Master Levels > 424).
//   Crafting (Synthesis):    Expert rank cap  = 110 (sub-crafts cap at 70 beyond 40 shared points; Synergy caps at 80; Fishing caps at 110).
const SVG_NS = "http://www.w3.org/2000/svg";
function svgEl(tag, attrs, ...kids) {
  const n = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) n.setAttribute(k, String(v));
  for (const k of kids) if (k != null) n.append(k);
  return n;
}

function skillCapMeta(category, list) {
  const maxVal = list.reduce((m, s) => Math.max(m, Number(s.level) || 0), 0);
  const isCraft = /craft|synth/i.test(category);
  if (isCraft) {
    const yMax = Math.max(110, maxVal);
    return {
      yMax,
      ticks: [0, 30, 70, 110],
      refLine: { val: 70, label: "70 sub-craft cap" },
      capText: "Y-axis: 0–110 (BG-Wiki Expert cap; sub-crafts cap at 70 beyond 40 shared pts · Synergy 80)",
      barClass: "sk-bar sk-bar-craft",
    };
  }
  const yMax = maxVal > 424 ? Math.ceil(maxVal / 50) * 50 : 424;
  const ticks = yMax > 424
    ? (yMax - 424 >= 75 ? [0, 100, 200, 300, 424, yMax] : [0, 150, 300, yMax])
    : [0, 100, 200, 300, 424];
  const isMagic = /magic/i.test(category);
  return {
    yMax,
    ticks,
    refLine: yMax > 424 ? { val: 424, label: "424 Lv 99 A+ base cap" } : null,
    capText: "Y-axis: 0–" + yMax + " (BG-Wiki Lv 99 A+ base cap: 424; Windower values incl. gear/merits)",
    barClass: isMagic ? "sk-bar sk-bar-magic" : "sk-bar sk-bar-combat",
  };
}

function shortSkillLabel(name) {
  return String(name || "")
    .replace(" Magic", "")
    .replace(" Instrument", " Inst.")
    .replace("Hand-to-Hand", "H2H")
    .replace("Great Sword", "G. Sword")
    .replace("Great Axe", "G. Axe")
    .replace("Great Katana", "G. Katana")
    .replace("Marksmanship", "Marksman");
}

function skillChartCard(grp) {
  const list = grp.list || [];
  const meta = skillCapMeta(grp.category, list);
  const W = 960;
  const H = 290;
  const pad = { top: 26, right: 20, bottom: 102, left: 48 };
  const iw = W - pad.left - pad.right;
  const ih = H - pad.top - pad.bottom;
  const base = pad.top + ih;
  const yOf = (v) => base - (Math.max(0, Math.min(meta.yMax, v)) / meta.yMax) * ih;

  const s = svgEl("svg", {
    class: "skills-chart-svg",
    viewBox: "0 0 " + W + " " + H,
    role: "img",
    "aria-label": grp.category + " skills column bar chart (0 to " + meta.yMax + ")",
  });

  for (const tv of meta.ticks) {
    const yy = yOf(tv);
    s.append(
      svgEl("line", { class: tv === meta.yMax ? "sk-grid sk-grid-max" : "sk-grid", x1: pad.left, x2: W - pad.right, y1: yy, y2: yy }),
      svgEl("text", { class: "sk-axis sk-axis-y", x: pad.left - 8, y: yy + 3.5, "text-anchor": "end" }, document.createTextNode(String(tv)))
    );
  }
  if (meta.refLine) {
    const ry = yOf(meta.refLine.val);
    s.append(svgEl("line", { class: "sk-cap-line", x1: pad.left, x2: W - pad.right, y1: ry, y2: ry }));
  }
  s.append(svgEl("line", { class: "sk-axisline", x1: pad.left, x2: W - pad.right, y1: base, y2: base }));

  const n = Math.max(list.length, 1);
  const slot = iw / n;
  const bw = Math.max(10, Math.min(44, slot * 0.64));
  list.forEach((sk, i) => {
    const val = Number(sk.level) || 0;
    const cx = pad.left + (i + 0.5) * slot;
    const x = cx - bw / 2;
    const h = val > 0 ? Math.max(2, (Math.min(meta.yMax, val) / meta.yMax) * ih) : 0;
    const y = base - h;
    const tipParts = [sk.name + ": " + val + " / " + meta.yMax];
    if (sk.rankName) tipParts.push("Rank: " + sk.rankName);
    if (sk.capped) tipParts.push("Capped");
    const tip = svgEl("title", {}, document.createTextNode(tipParts.join(" · ")));

    const gBar = svgEl("g", { class: "sk-col" }, tip);
    if (h > 0) {
      gBar.append(svgEl("rect", { class: meta.barClass, x, y, width: bw, height: h, rx: 2 }));
    } else {
      gBar.append(svgEl("rect", { class: "sk-bar-zero", x, y: base - 1.5, width: bw, height: 1.5 }));
    }
    gBar.append(svgEl("text", {
      class: val > 0 ? "sk-bar-val" : "sk-bar-val sk-bar-val-zero",
      x: cx,
      y: Math.max(pad.top - 6, y - 5),
      "text-anchor": "middle",
    }, document.createTextNode(String(val))));

    const lbl = shortSkillLabel(sk.name);
    gBar.append(svgEl("text", {
      class: "sk-axis sk-axis-x",
      x: cx,
      y: base + 14,
      "text-anchor": "end",
      transform: "rotate(-36 " + cx.toFixed(1) + " " + (base + 14) + ")",
    }, document.createTextNode(lbl)));

    s.append(gBar);
  });

  const c = card(grp.category + " Skills", el("span", { class: "src sk-cap-note", text: meta.capText }),
    el("div", { class: "skills-chart-wrap" }, s));
  c.classList.add("skills-chart-card");
  c.dataset.skillCategory = grp.category;
  return c;
}
