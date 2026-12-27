// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { el, initPage, card, srcLine, callout, badge, na, statusBadge } from "../ui.js";
import { loadRef } from "../lib/data.js";
import { normalizeState } from "../lib/state.js";
import { fmtNum, fmtTime, age } from "../lib/format.js";
import { skillsByCategory, currencyGroups, enchantmentBadge, joinSpells, compareUsableBy, spellElements, opensByDefault } from "../lib/joins.js";
import { dataTable } from "../table.js";
import { attributeLayers, layerBreakdown, layerTooltip } from "../lib/attrs.js";
import { summarizeAep, summarizeCelestite } from "../lib/ascension.js";
import { makeTabs, mountTabs } from "../tabs.js";

const pretty = (k) => k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

const KEYS = [
  "status", "profile_stats", "skills", "equipment",
  "merits", "job_points", "currencies", "spells",
  "alter_ego_points", "celestite", "storage_slips",
];

// Which sections each tab is drawn from (partial refresh redraws only affected tabs)
const TAB_DEPS = {
  overview: ["status", "profile_stats", "skills", "merits"],
  "trust-ascension": ["alter_ego_points", "celestite"],
  spells: ["spells", "status"],
  equipment: ["equipment"],
  merits: ["merits", "job_points", "status"],
  currencies: ["currencies", "storage_slips"],
};

const TAB_LABELS = {
  overview: "Character Stats",
  "trust-ascension": "Trust Ascension",
  spells: "Spells",
  equipment: "Equipment",
  merits: "Merits & JP",
  currencies: "Currencies",
};

const SVG_NS = "http://www.w3.org/2000/svg";
function svgEl(tag, attrs, ...kids) {
  const n = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) n.setAttribute(k, String(v));
  for (const k of kids) if (k != null) n.append(k);
  return n;
}

initPage("stats", async ({ main, data, char, onUpdate }) => {
  // Deep-link compatibility: legacy #skills routes cleanly to Character Stats (overview)
  if (location.hash === "#skills") {
    history.replaceState(null, "", location.pathname + location.search + "#overview");
  }

  let [status, profile, skills, equipment, merits, jp, currencies, spells, aep, cel, storageSlips] =
    await Promise.all(KEYS.map((k) => data.section(k)));

  let enums = null;
  let meritRef = null;
  try {
    enums = await loadRef("enums");
  } catch (e) {
    main.append(callout("warn", "This install is incomplete.", "Re-extract the release zip into the site folder so the reference files are present. Names fall back to the addon's own."));
  }
  try {
    meritRef = await loadRef("merit_points");
  } catch (e) {
    meritRef = null;
  }
  let npcStorageRef = null;
  try {
    npcStorageRef = await loadRef("npc_storage");
  } catch (e) {
    npcStorageRef = null;
  }

  const missing = (sec, what) => el("p", {
    class: "empty",
    text: sec.error === "missing" ? `${what} has not been captured yet.` : `${what} could not be read (${sec.error}). Reload in a moment.`,
  });
  const secStatus = (sec) => (sec?.entry?.status && sec.entry.status !== "ok" ? statusBadge(sec.entry.status) : null);

  let showAllMerits = false;

  const bodies = () => {
    const T = {};

    // ---- 1. Character Stats (Status strip + 2x2 vertical SVG column chart grid; NO Combat card, NO compact AEP card)
    const overview = (T.overview = el("div"));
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
    } else {
      overview.append(card("Status", null, missing(status, "Status")));
    }

    // 2x2 grid: Row 1 (Attributes | Combat Skills), Row 2 (Magic Skills | Crafting Skills)
    const chartGrid = el("div", { class: "stats-charts-2x2" });
    if (profile.data) {
      chartGrid.append(attributesChartCard(profile.data, profile.entry, merits.data));
    } else {
      chartGrid.append(card("Attributes", null, missing(profile, "Attributes")));
    }

    if (skills.data) {
      const groups = skillsByCategory(skills.data, enums);
      const findGroup = (rx) => groups.find((g) => rx.test(g.category));
      const ordered = [
        findGroup(/combat/i),
        findGroup(/magic/i),
        findGroup(/craft|synth/i),
      ].filter(Boolean);
      const extras = groups.filter((g) => !ordered.includes(g) && (g.list || []).some((sk) => (Number(sk.level) || 0) > 0));
      for (const grp of [...ordered, ...extras]) {
        chartGrid.append(skillChartCard(grp, skills.data.source, skills.entry?.updatedAt));
      }
    } else {
      chartGrid.append(card("Skills", null, missing(skills, "Skills")));
    }
    overview.append(chartGrid);

    // ---- 2. Trust Ascension (moved off Trusts page: 11-bar AEP column chart + detail table + Registered Celestite)
    const taBody = (T["trust-ascension"] = el("div", { id: "trust-ascension", class: "ascension-section" },
      el("div", { class: "ascension-head" },
        el("h2", { text: "Trust Ascension" }),
        el("span", { class: "small", text: "Alter Ego Points (0x08E) and Celestite equipment (0x08F), read-only from zoning packets" })),
      renderAepPanel(aep, secStatus(aep)),
      renderCelestitePanel(cel, secStatus(cel))));

    // ---- 3. Spells (unchanged)
    const sp = { spells, status };
    T.spells = (ctx) => spellsTab({ ...sp, enums, char, ctx });

    // ---- 4. Equipment (unchanged)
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

    // ---- 5. Merits & JP (category-grouped color-coded Merits column chart + main job 10-bar JP column chart)
    const mj = (T.merits = el("div", { class: "merits-jp-stack" }));
    const mainAbbr = status.data?.mainJob?.abbr || null;
    const mainId = status.data?.mainJob?.id ?? null;

    if (merits.data) {
      mj.append(renderMeritsCard(merits.data, merits.entry, meritRef, mainAbbr, showAllMerits, (nextShowAll) => {
        showAllMerits = nextShowAll;
        const fresh = renderMeritsCard(merits.data, merits.entry, meritRef, mainAbbr, showAllMerits, () => {});
        const curCard = mj.querySelector(".merits-chart-card");
        if (curCard) {
          T.merits = bodies().merits;
          strip.update("merits", { build: tabFn("merits") });
        }
      }));
    } else {
      mj.append(card("Merit Points", null, missing(merits, "Merits")));
    }

    if (jp.data) {
      mj.append(renderJobPointsCard(jp.data, jp.entry, mainId, mainAbbr));
    } else {
      mj.append(card("Job Points", null, missing(jp, "Job points")));
    }

    // ---- 6. Currencies + NPC Storage Reference (v1.5.0 viewport-fitted layout)
    const curBody = (T.currencies = el("div", { class: "currencies-layout" }));
    if (currencies.data) {
      if (currencies.entry?.status === "stale") curBody.append(callout("warn", "Currency figures are stale.", `Last received ${fmtTime(currencies.entry.updatedAt)} (${age(currencies.entry.updatedAt)}). Open the Currencies menu in game to refresh them.`));
      const groups = currencyGroups(currencies.data);
      const search = el("input", { type: "search", placeholder: "Filter currencies…", "aria-label": "Filter currencies" });
      const zero = el("input", { type: "checkbox", id: "show-zero" });
      curBody.append(el("div", { class: "toolbar currencies-toolbar" }, search, el("label", { for: "show-zero" }, zero, "Show zero balances")));
      const g = el("div", { class: "grid cols-3 currencies-cols" });
      const tables = [];
      const visible = (list) => (zero.checked ? list : list.filter((r) => r.value !== 0));
      for (const grp of groups) {
        const t = dataTable([{ key: "display", label: "Currency" }, { key: "value", label: "Amount", num: true, sort: (r) => r.value, render: (r) => (typeof r.shown === "number" ? fmtNum(r.shown) : na(r.shown)) }], visible(grp.list), { empty: "All zero (tick Show zero balances)." });
        t._all = grp.list;
        tables.push(t);
        const c = card(grp.label, grp.capturedAt ? el("span", { class: "src", text: `received ${age(grp.capturedAt)}` }) : el("span", { class: "src", text: "windower-api" }), el("div", { class: "cur-col-scroll" }, t));
        c.classList.add("cur-col-card");
        g.append(c);
      }
      search.addEventListener("input", () => tables.forEach((t) => t.setFilter(search.value)));
      zero.addEventListener("change", () => tables.forEach((t) => t.setRows(visible(t._all))));
      curBody.append(g);
    } else curBody.append(missing(currencies, "Currencies"));
    curBody.append(renderNpcStorageCard(npcStorageRef, currencies.data, storageSlips?.data || null));

    return T;
  };

  let T = bodies();
  const tabFn = (k) => (k === "spells" ? (ctx) => T.spells(ctx) : () => T[k]);
  const syncCurrenciesFit = (key) => {
    document.documentElement.classList.toggle("stats-currencies-fit", key === "currencies");
  };
  const strip = makeTabs({
    page: "stats",
    charKey: char.key,
    label: "Stats sections",
    onChange: (key) => syncCurrenciesFit(key),
    tabs: [
      { key: "overview", label: "Character Stats", build: tabFn("overview") },
      { key: "trust-ascension", label: "Trust Ascension", build: tabFn("trust-ascension") },
      { key: "spells", label: "Spells", build: tabFn("spells") },
      { key: "equipment", label: "Equipment", build: tabFn("equipment") },
      { key: "merits", label: "Merits & JP", build: tabFn("merits") },
      { key: "currencies", label: "Currencies", build: tabFn("currencies") },
    ],
  });
  mountTabs(main, strip);
  syncCurrenciesFit(strip.active());

  window.addEventListener("hashchange", () => {
    if (location.hash === "#skills") strip.select("overview", true);
  });

  onUpdate(async ({ changed }) => {
    const tabs = Object.keys(TAB_DEPS).filter((k) => TAB_DEPS[k].some((d) => changed.has(d)));
    if (!tabs.length) return [];
    [status, profile, skills, equipment, merits, jp, currencies, spells, aep, cel, storageSlips] =
      await Promise.all(KEYS.map((k) => data.section(k)));
    const next = bodies();
    const done = [];
    for (const k of tabs) {
      T[k] = next[k];
      const how = strip.update(k, { build: tabFn(k) });
      done.push(how === "redrawn" ? TAB_LABELS[k] : `${TAB_LABELS[k]} (when opened)`);
    }
    return done;
  });
});

// ---- Attributes stacked vertical column bar chart (Job base + Merits + Gear / effects, site v1.1.1)
function attributesChartCard(profileData, entry, meritsData = null) {
  const rows = attributeLayers(profileData, meritsData);
  const maxVal = Math.max(50, ...rows.map((r) => Number(r.total) || 0));
  const yMax = Math.max(100, Math.ceil(maxVal / 50) * 50);
  const step = yMax <= 200 ? 50 : 100;
  const ticks = [];
  for (let v = 0; v <= yMax; v += step) ticks.push(v);
  if (ticks[ticks.length - 1] !== yMax) ticks.push(yMax);

  const W = 580, H = 265;
  const pad = { top: 24, right: 16, bottom: 42, left: 42 };
  const iw = W - pad.left - pad.right;
  const ih = H - pad.top - pad.bottom;
  const baseY = pad.top + ih;
  const yOf = (v) => baseY - (Math.max(0, Math.min(yMax, v)) / yMax) * ih;

  const s = svgEl("svg", {
    class: "skills-chart-svg attr-chart-svg",
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": `Attributes stacked column chart: job base, merits, and gear / effects (0 to ${yMax})`,
  });

  for (const t of ticks) {
    const y = yOf(t);
    s.append(svgEl("line", { class: t === yMax ? "sk-grid sk-grid-max" : "sk-grid", x1: pad.left, x2: W - pad.right, y1: y, y2: y }));
    s.append(svgEl("text", { class: "sk-axis sk-axis-y", x: pad.left - 6, y: y + 4, "text-anchor": "end" }, document.createTextNode(String(t))));
  }
  s.append(svgEl("line", { class: "sk-axisline", x1: pad.left, x2: W - pad.right, y1: baseY, y2: baseY }));

  const slot = iw / Math.max(rows.length, 1);
  const bw = Math.max(24, Math.min(46, slot * 0.56));
  rows.forEach((r, i) => {
    const bVal = Math.max(0, Number(r.pureBase) || 0);
    const mVal = Math.max(0, Number(r.meritShown) || 0);
    const aVal = Number(r.added) || 0;
    const tVal = Math.max(0, Number(r.total) || 0);
    const cx = pad.left + (i + 0.5) * slot;
    const x = cx - bw / 2;

    const hgt = (v) => (Math.min(yMax, Math.max(0, v)) / yMax) * ih;
    const hBase = hgt(bVal);
    const yBase = baseY - hBase;
    const hMeritsTop = hgt(bVal + mVal);
    const yMerits = baseY - hMeritsTop;
    const hMerits = Math.max(0, hMeritsTop - hBase);
    const hTotal = hgt(tVal);
    const yTotal = baseY - hTotal;
    const hAdded = Math.max(0, hTotal - hMeritsTop);

    const tip = svgEl("title", {}, document.createTextNode(layerTooltip(r)));
    const g = svgEl("g", {
      class: "sk-col attr-col",
      "data-stat": r.key,
      "data-pure-base": bVal,
      "data-merit": mVal,
      "data-added": aVal,
      "data-total": tVal,
    }, tip);

    if (hBase > 0) {
      g.append(svgEl("rect", { class: "sk-bar attr-bar-base", x, y: yBase, width: bw, height: hBase, rx: 2 }));
    }
    if (hMerits > 0) {
      g.append(svgEl("rect", { class: "sk-bar attr-bar-merits", x, y: yMerits, width: bw, height: hMerits, rx: hMerits < 3 ? 0 : 2 }));
    }
    if (hAdded > 0) {
      g.append(svgEl("rect", { class: "sk-bar attr-bar-added", x, y: yTotal, width: bw, height: hAdded, rx: 2 }));
    }
    g.append(svgEl("text", {
      class: "sk-bar-val",
      x: cx,
      y: Math.max(pad.top - 6, yTotal - 6),
      "text-anchor": "middle",
    }, document.createTextNode(String(tVal))));
    g.append(svgEl("text", {
      class: "sk-axis sk-axis-x",
      x: cx,
      y: baseY + 18,
      "text-anchor": "middle",
    }, document.createTextNode(r.label)));
    g.append(svgEl("text", {
      class: "sk-axis attr-sub-lbl",
      x: cx,
      y: baseY + 32,
      "text-anchor": "middle",
    }, document.createTextNode(layerBreakdown(r))));
    s.append(g);
  });

  const legend = el("div", { class: "chart-legend" },
    el("span", { class: "chart-leg-item" }, el("span", { class: "chart-swatch attr-swatch-base" }), "Job base"),
    el("span", { class: "chart-leg-item" }, el("span", { class: "chart-swatch attr-swatch-merits" }), "Merits"),
    el("span", { class: "chart-leg-item" }, el("span", { class: "chart-swatch attr-swatch-added" }), "Gear / effects"));

  const c = card("Attributes", srcLine(profileData.source || "packet 0x061", profileData.capturedAt || entry?.updatedAt),
    el("div", { class: "skills-chart-wrap" }, s), legend);
  c.classList.add("skills-chart-card", "attr-chart-card");
  return c;
}

// ---- Skills vertical column bar graphs (BG-Wiki verified caps)
function skillCapMeta(category, list) {
  const maxVal = list.reduce((m, s) => Math.max(m, Number(s.level) || 0), 0);
  const isCraft = /craft|synth/i.test(category);
  if (isCraft) {
    const yMax = Math.max(110, maxVal);
    return {
      yMax,
      ticks: [0, 30, 70, 110],
      refLine: { val: 70, label: "70" },
      capText: "Scale 0–110 · dashed 70 sub-craft cap",
      barClass: "sk-bar sk-bar-craft",
    };
  }
  const isMagic = /magic/i.test(category);
  if (isMagic) {
    const yMax = Math.max(450, maxVal > 450 ? Math.ceil(maxVal / 50) * 50 : 450);
    return {
      yMax,
      ticks: [0, 150, 300, 450],
      refLine: { val: 424, label: "424" },
      capText: `Scale 0–${yMax} · dashed 424 Lv99 A+ base cap`,
      barClass: "sk-bar sk-bar-magic",
    };
  }
  const yMax = Math.max(600, maxVal > 600 ? Math.ceil(maxVal / 50) * 50 : 600);
  return {
    yMax,
    ticks: [0, 150, 300, 450, 600],
    refLine: { val: 424, label: "424" },
    capText: `Scale 0–${yMax} · dashed 424 Lv99 A+ base cap`,
    barClass: "sk-bar sk-bar-combat",
  };
}

function shortSkillLabel(name) {
  return String(name || "")
    .replace(/ Magic$/i, "")
    .replace(/ Instrument$/i, " Inst.")
    .replace(/^Hand-to-Hand$/i, "H2H")
    .replace(/^Great Sword$/i, "Gr. Sword")
    .replace(/^Great Axe$/i, "Gr. Axe")
    .replace(/^Great Katana$/i, "Gr. Katana")
    .replace(/^Automaton /i, "Auto ")
    .replace(/^Bonecraft$/i, "Bone")
    .replace(/^Clothcraft$/i, "Cloth")
    .replace(/^Goldsmithing$/i, "Goldsmith")
    .replace(/^Leathercraft$/i, "Leather")
    .replace(/^Woodworking$/i, "Woodwork");
}

function skillChartCard(grp, source, updatedAt) {
  const list = grp.list || [];
  const meta = skillCapMeta(grp.category, list);
  const W = 580, H = 265;
  const pad = { top: 24, right: 16, bottom: 72, left: 40 };
  const iw = W - pad.left - pad.right;
  const ih = H - pad.top - pad.bottom;
  const base = pad.top + ih;
  const yOf = (v) => base - (Math.max(0, Math.min(meta.yMax, v)) / meta.yMax) * ih;

  const s = svgEl("svg", {
    class: "skills-chart-svg",
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": `${grp.category} skills column chart (0 to ${meta.yMax})`,
  });

  for (const t of meta.ticks) {
    const y = yOf(t);
    s.append(svgEl("line", { class: t === meta.yMax ? "sk-grid sk-grid-max" : "sk-grid", x1: pad.left, x2: W - pad.right, y1: y, y2: y }));
    s.append(svgEl("text", { class: "sk-axis sk-axis-y", x: pad.left - 6, y: y + 4, "text-anchor": "end" }, document.createTextNode(String(t))));
  }
  if (meta.refLine) {
    const ry = yOf(meta.refLine.val);
    // The dashed cap line carries no floating value label: the chart subtitle already names the cap, and a
    // right-edge label either repeats a Y-axis tick (70) or collides with the last bar value (424 behind Parrying).
    const refEl = svgEl("line", { class: "sk-cap-line", x1: pad.left, x2: W - pad.right, y1: ry, y2: ry });
    refEl.append(svgEl("title", {}, document.createTextNode(meta.capText.split("·").pop().trim())));
    s.append(refEl);
  }
  s.append(svgEl("line", { class: "sk-axisline", x1: pad.left, x2: W - pad.right, y1: base, y2: base }));

  const n = Math.max(list.length, 1);
  const slot = iw / n;
  const bw = Math.max(8, Math.min(34, slot * 0.64));
  list.forEach((sk, i) => {
    const val = Number(sk.level) || 0;
    const cx = pad.left + (i + 0.5) * slot;
    const x = cx - bw / 2;
    const h = val > 0 ? Math.max(2, (Math.min(meta.yMax, val) / meta.yMax) * ih) : 0;
    const y = base - h;
    const tipParts = [`${sk.name}: ${val} / ${meta.yMax}`];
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
      y: base + 12,
      "text-anchor": "end",
      transform: `rotate(-40 ${cx.toFixed(1)} ${base + 12})`,
    }, document.createTextNode(lbl)));

    s.append(gBar);
  });

  const c = card(grp.category + " Skills", el("span", { class: "src sk-cap-note", text: meta.capText }),
    el("div", { class: "skills-chart-wrap" }, s));
  c.classList.add("skills-chart-card");
  c.dataset.skillCategory = grp.category;
  return c;
}

// ---- Trust Ascension: 11-bar AEP vertical column chart + summary + detail table + Registered Celestite
function buildAepChartSvg(upgrades) {
  const yMax = Math.max(60, ...upgrades.map((u) => Number(u.maxLevel) || 60));
  const ticks = [0, 15, 30, 45, yMax];
  const W = 820, H = 260;
  const pad = { top: 24, right: 18, bottom: 64, left: 42 };
  const iw = W - pad.left - pad.right;
  const ih = H - pad.top - pad.bottom;
  const base = pad.top + ih;
  const yOf = (v) => base - (Math.max(0, Math.min(yMax, v)) / yMax) * ih;

  const s = svgEl("svg", {
    class: "skills-chart-svg aep-chart-svg",
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": `Alter Ego Points column chart (0 to ${yMax})`,
  });

  for (const t of ticks) {
    const y = yOf(t);
    s.append(svgEl("line", { class: t === yMax ? "sk-grid sk-grid-max" : "sk-grid", x1: pad.left, x2: W - pad.right, y1: y, y2: y }));
    s.append(svgEl("text", { class: "sk-axis sk-axis-y", x: pad.left - 6, y: y + 4, "text-anchor": "end" }, document.createTextNode(String(t))));
  }
  s.append(svgEl("line", { class: "sk-axisline", x1: pad.left, x2: W - pad.right, y1: base, y2: base }));

  const n = Math.max(upgrades.length, 1);
  const slot = iw / n;
  const bw = Math.max(22, Math.min(46, slot * 0.62));
  upgrades.forEach((u, i) => {
    const lv = Number(u.level) || 0;
    const cx = pad.left + (i + 0.5) * slot;
    const x = cx - bw / 2;
    const h = lv > 0 ? Math.max(2, (Math.min(yMax, lv) / yMax) * ih) : 0;
    const y = base - h;
    const tipText = `${u.name}: Lv ${lv} / ${u.maxLevel} · Bonus ${u.bonusText} · Spent ${fmtNum(u.spentTotal)} · Next ${u.isMaxed ? "MAX" : u.nextCostText}`;
    const g = svgEl("g", { class: "sk-col" }, svgEl("title", {}, document.createTextNode(tipText)));
    if (h > 0) {
      g.append(svgEl("rect", { class: u.isMaxed ? "sk-bar aep-bar aep-bar-max" : "sk-bar aep-bar", x, y, width: bw, height: h, rx: 3 }));
    } else {
      g.append(svgEl("rect", { class: "sk-bar-zero", x, y: base - 1.5, width: bw, height: 1.5 }));
    }
    g.append(svgEl("text", {
      class: lv > 0 ? "sk-bar-val" : "sk-bar-val sk-bar-val-zero",
      x: cx,
      y: Math.max(pad.top - 6, y - 6),
      "text-anchor": "middle",
    }, document.createTextNode(String(lv))));
    const shortName = String(u.name || "").replace(" Skills", "");
    g.append(svgEl("text", {
      class: "sk-axis sk-axis-x",
      x: cx,
      y: base + 14,
      "text-anchor": "end",
      transform: `rotate(-28 ${cx.toFixed(1)} ${base + 14})`,
    }, document.createTextNode(shortName)));
    s.append(g);
  });
  return s;
}

function renderAepPanel(sec, statusEl) {
  const sum = summarizeAep(sec?.data);
  if (sum.state === "missing") {
    return card("Alter Ego Points", null,
      el("p", { class: "empty", text: "Not captured yet. Update to CharacterInfo 0.3.0+ (//lua reload characterinfo) and zone once to capture incoming 0x08E." }));
  }
  const headMeta = el("span", {}, statusEl, " ", srcLine("packet " + (sum.source || "0x08E"), sum.capturedAt || sec?.entry?.updatedAt));
  if (sum.state === "locked" || sum.state === "not_captured") {
    return card("Alter Ego Points", headMeta, el("p", { class: "empty", text: sum.note }));
  }
  const chartSvg = buildAepChartSvg(sum.upgrades);
  const summaryRow = el("div", { class: "metrics compact" },
    metric(fmtNum(sum.unspent) + " / " + fmtNum(sum.cap), "Unspent points", "held cap 1,000"),
    metric(fmtNum(sum.totalSpent) + " / " + fmtNum(sum.maxPossible), "Total spent", "210 pts maxes one stat"),
    metric(sum.maxedCount + " / " + sum.totalUpgrades, "Maxed upgrades", "Lv. 60 cap per upgrade"));
  const table = el("table", { class: "data" },
    el("thead", {}, el("tr", {},
      el("th", { text: "Upgrade" }),
      el("th", { class: "num", text: "Level" }),
      el("th", { text: "Bonus" }),
      el("th", { class: "num", text: "Next" }),
      el("th", { class: "num", text: "Spent" }),
      el("th", { text: "Progress" }))),
    el("tbody", {}, sum.upgrades.map((u) => el("tr", {},
      el("td", { text: u.name }),
      el("td", { class: "num", text: u.level + " / " + u.maxLevel }),
      el("td", { text: u.bonusText }),
      el("td", { class: "num" }, u.isMaxed ? badge("MAX", "ok") : u.nextCostText),
      el("td", { class: "num", text: fmtNum(u.spentTotal) }),
      el("td", {}, el("div", { class: "aep-bar-wrap", title: u.pct + "%" },
        el("progress", { class: "aep-progress" + (u.isMaxed ? " maxed" : ""), max: String(u.maxLevel), value: String(u.level), "aria-label": u.name + " progress" }),
        el("span", { class: "small", text: u.pct + "%" })))))));
  return card("Alter Ego Points", headMeta,
    el("div", { class: "skills-chart-wrap" }, chartSvg),
    summaryRow,
    table,
    el("p", { class: "small", text: "Assigned in Mog House or Mog Garden (Main Menu → Profile → Alter Ego Points). Points cannot be reassigned." }));
}

function renderCelestitePanel(sec, statusEl) {
  const sum = summarizeCelestite(sec?.data);
  if (sum.state === "missing") {
    return card("Registered Celestite", null,
      el("p", { class: "empty", text: "Not captured yet. Update to CharacterInfo 0.3.0+ (//lua reload characterinfo) and zone once to capture incoming 0x08F." }));
  }
  const headMeta = el("span", {}, statusEl, " ", srcLine("packet " + (sum.source || "0x08F"), sum.capturedAt || sec?.entry?.updatedAt));
  if (sum.state === "locked" || sum.state === "not_captured") {
    return card("Registered Celestite", headMeta, el("p", { class: "empty", text: sum.note }));
  }
  const ownedBlock = sum.owned.length
    ? el("div", { class: "cel-owned-list" }, sum.owned.map((o) => el("span", { class: "cel-chip", title: "Item ID " + o.itemId, text: o.name })))
    : el("p", { class: "empty", text: "No Celestite registered with Syndella yet." });
  const slotHeaders = [];
  for (let i = 1; i <= sum.maxSlots; i++) slotHeaders.push(el("th", { text: "Slot #" + i }));
  const table = el("table", { class: "data" },
    el("thead", {}, el("tr", {}, el("th", { text: "Combat type" }), ...slotHeaders)),
    el("tbody", {}, sum.sets.map((s) => el("tr", {},
      el("td", { text: s.name }),
      ...s.slots.map((sl) => {
        if (sl.locked) return el("td", { class: "cel-slot-locked", text: "Locked" });
        return el("td", {},
          el("span", { class: "cel-slot-lv", text: "Lv" + sl.level }),
          sl.celestiteName ? el("span", { text: sl.celestiteName }) : el("span", { class: "cel-slot-empty", text: "Empty" }));
      })))));
  return card("Registered Celestite", headMeta,
    el("h3", { text: "Owned Celestite (" + sum.ownedCount + ")" }),
    ownedBlock,
    el("h3", { text: "Equipped per combat type" }),
    table,
    el("p", { class: "small", text: "Equipped in Mog House or Mog Garden (Main Menu → Status → Trust Ascension). Support alter egos that do not participate in battle receive no Celestite effects." }));
}

// ---- Merits category-grouped color-coded vertical column chart (Y-axis 0-15)
const MERIT_CAT_ORDER = [
  { id: "hp_mp", label: "HP/MP" },
  { id: "attributes", label: "Attributes" },
  { id: "combat_skills", label: "Combat" },
  { id: "magic_skills", label: "Magic" },
  { id: "others", label: "Others" },
  { id: "weapon_skills", label: "Weapon Skills" },
  { id: "job_group_1", label: "Job Group 1" },
  { id: "job_group_2", label: "Job Group 2" },
];

function shortMeritLabel(name) {
  return String(name || "")
    .replace(/ Magic Skill$/i, "")
    .replace(/ Skill$/i, "")
    .replace(/^Maximum Merit Points$/i, "Max Merits")
    .replace(/^Critical Hit Rate$/i, "Crit Rate")
    .replace(/^Enemy Critical Hit Rate$/i, "Enemy Crit")
    .replace(/^Spell Interruption Rate$/i, "Spell Int.")
    .replace(/^Enfeebling Magic Duration$/i, "Enfeeb. Dur.")
    .replace(/^Enhancing Magic Duration$/i, "Enhanc. Dur.")
    .replace(/^Magic Accuracy$/i, "Magic Acc.")
    .replace(/ Magic Accuracy$/i, " M.Acc")
    .replace(/ Magic Potency$/i, " M.Pot")
    .replace(/ Recast$/i, " Rec.")
    .replace(/^Hand-to-Hand$/i, "H2H");
}

function renderMeritsCard(meritsData, entry, meritRef, mainAbbr, showAll, onToggle) {
  const invested = meritsData.invested || {};
  const records = (meritRef?.records || []).filter((r) => !r.job || (mainAbbr && r.job === mainAbbr));

  // Build full ordered list by category
  const byCat = new Map(MERIT_CAT_ORDER.map((c) => [c.id, []]));
  const matchedKeys = new Set();
  for (const r of records) {
    if (!byCat.has(r.category)) continue;
    const rank = Number(invested[r.key]) || 0;
    if (rank > 0) matchedKeys.add(r.key);
    byCat.get(r.category).push({ ...r, rank });
  }
  // Include any invested key not in meritRef (fallback)
  for (const [k, v] of Object.entries(invested)) {
    const rank = Number(v) || 0;
    if (rank > 0 && !matchedKeys.has(k)) {
      byCat.get("others").push({ key: k, name: pretty(k), category: "others", categoryLabel: "Others", cap: 15, rank });
    }
  }

  const totalInvestedBars = [...byCat.values()].flat().filter((r) => r.rank > 0).length;
  const totalAllBars = [...byCat.values()].flat().length;
  const effectiveShowAll = showAll || totalInvestedBars === 0;

  const groups = [];
  for (const cat of MERIT_CAT_ORDER) {
    const list = (byCat.get(cat.id) || []).filter((r) => effectiveShowAll || r.rank > 0);
    if (list.length) {
      const label = (cat.id === "job_group_1" || cat.id === "job_group_2") && mainAbbr
        ? `${mainAbbr} ${cat.id === "job_group_1" ? "Grp 1" : "Grp 2"}`
        : cat.label;
      groups.push({ id: cat.id, label, items: list });
    }
  }

  const flat = [];
  groups.forEach((g, gi) => {
    g.startIdx = flat.length;
    g.items.forEach((item) => flat.push({ ...item, groupIdx: gi }));
    g.endIdx = flat.length - 1;
  });

  const yMax = 15;
  const ticks = [0, 5, 10, 15];
  const n = Math.max(flat.length, 1);
  const slotW = effectiveShowAll ? 24 : Math.max(30, Math.min(44, Math.floor(1040 / n)));
  const pad = { top: 34, right: 20, bottom: 92, left: 40 };
  const iw = Math.max(640, n * slotW);
  const W = pad.left + iw + pad.right;
  const H = 310;
  const ih = H - pad.top - pad.bottom;
  const base = pad.top + ih;
  const yOf = (v) => base - (Math.max(0, Math.min(yMax, v)) / yMax) * ih;

  const s = svgEl("svg", {
    class: "skills-chart-svg merits-chart-svg",
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": `Merit points column chart (0 to ${yMax}, ${mainAbbr || "general"} categories)`,
  });

  for (const t of ticks) {
    const y = yOf(t);
    s.append(svgEl("line", { class: t === yMax ? "sk-grid sk-grid-max" : "sk-grid", x1: pad.left, x2: W - pad.right, y1: y, y2: y }));
    s.append(svgEl("text", { class: "sk-axis sk-axis-y", x: pad.left - 6, y: y + 4, "text-anchor": "end" }, document.createTextNode(String(t))));
  }
  s.append(svgEl("line", { class: "sk-axisline", x1: pad.left, x2: W - pad.right, y1: base, y2: base }));

  const actualSlot = iw / n;
  const bw = Math.max(12, Math.min(28, actualSlot * 0.66));

  // Category dividers and headers
  groups.forEach((g, gi) => {
    const xStart = pad.left + g.startIdx * actualSlot;
    const xEnd = pad.left + (g.endIdx + 1) * actualSlot;
    if (gi > 0) {
      s.append(svgEl("line", { class: "m-divider", x1: xStart, x2: xStart, y1: pad.top - 14, y2: base + 6 }));
    }
    if (xEnd - xStart >= 28) {
      s.append(svgEl("text", {
        class: "m-cat-header",
        x: ((xStart + xEnd) / 2).toFixed(1),
        y: pad.top - 18,
        "text-anchor": "middle",
      }, document.createTextNode(g.label)));
    }
  });

  // Bars
  flat.forEach((m, i) => {
    const val = Number(m.rank) || 0;
    const cx = pad.left + (i + 0.5) * actualSlot;
    const x = cx - bw / 2;
    const visVal = Math.min(yMax, val);
    const h = visVal > 0 ? Math.max(3, (visVal / yMax) * ih) : 0;
    const y = base - h;
    const tipText = `${m.name}: ${val} / ${m.cap} · ${m.categoryLabel || m.category}`;
    const g = svgEl("g", { class: "sk-col" }, svgEl("title", {}, document.createTextNode(tipText)));
    if (h > 0) {
      g.append(svgEl("rect", { class: `sk-bar m-cat-${m.category}`, x, y, width: bw, height: h, rx: 2 }));
    } else {
      g.append(svgEl("rect", { class: "sk-bar-zero", x, y: base - 1.5, width: bw, height: 1.5 }));
    }
    g.append(svgEl("text", {
      class: val > 0 ? "sk-bar-val" : "sk-bar-val sk-bar-val-zero",
      x: cx,
      y: Math.max(pad.top - 4, y - 5),
      "text-anchor": "middle",
    }, document.createTextNode(String(val))));
    g.append(svgEl("text", {
      class: "sk-axis sk-axis-x",
      x: cx,
      y: base + 12,
      "text-anchor": "end",
      transform: `rotate(-42 ${cx.toFixed(1)} ${base + 12})`,
    }, document.createTextNode(shortMeritLabel(m.name))));
    s.append(g);
  });

  const summary = el("div", { class: "metrics compact" },
    metric(`${fmtNum(meritsData.unspent)} / ${fmtNum(meritsData.max)}`, "Unspent / Max", "Merit points held"),
    metric(fmtNum(meritsData.limitPoints), "Limit points", "10,000 LP = 1 merit"),
    metric(String(totalInvestedBars), "Invested merits", mainAbbr ? `Filtered to ${mainAbbr} Job Group 1 & 2` : "General categories"));

  const legend = el("div", { class: "chart-legend" },
    MERIT_CAT_ORDER.map((c) => el("span", { class: "chart-leg-item" },
      el("span", { class: `chart-swatch m-cat-${c.id}` }),
      (c.id === "job_group_1" || c.id === "job_group_2") && mainAbbr ? `${mainAbbr} ${c.label}` : c.label)));

  const toggleBtn = totalInvestedBars > 0 && totalAllBars > totalInvestedBars
    ? el("button", {
        type: "button",
        class: "btn merits-toggle-btn",
        text: effectiveShowAll ? `Invested only (${totalInvestedBars})` : `Show all merits (${totalAllBars})`,
      })
    : null;
  if (toggleBtn) toggleBtn.addEventListener("click", () => onToggle(!effectiveShowAll));

  const toolbar = el("div", { class: "merits-toolbar" }, legend, toggleBtn);
  const c = card("Merit Points", srcLine(meritsData.source || "windower-api", entry?.updatedAt),
    summary,
    el("div", { class: "skills-chart-wrap merits-chart-wrap" }, s),
    toolbar);
  c.classList.add("merits-chart-card");
  return c;
}

// ---- Job Points vertical column chart (current main job's 10 JP categories, Y-axis 0-20)
function renderJobPointsCard(jpData, entry, mainId, mainAbbr) {
  const jobs = Array.isArray(jpData.jobs) ? jpData.jobs : [];
  const cur = jobs.find((j) => (mainId != null && j.id === mainId) || (mainAbbr && j.abbr === mainAbbr)) || jobs[0];
  const cats = Object.entries(cur?.categories || {}).map(([k, v]) => ({ key: k, name: pretty(k), val: Number(v) || 0 }));

  const yMax = 20;
  const ticks = [0, 5, 10, 15, 20];
  const W = 820, H = 265;
  const pad = { top: 24, right: 18, bottom: 78, left: 40 };
  const iw = W - pad.left - pad.right;
  const ih = H - pad.top - pad.bottom;
  const base = pad.top + ih;
  const yOf = (v) => base - (Math.max(0, Math.min(yMax, v)) / yMax) * ih;

  const s = svgEl("svg", {
    class: "skills-chart-svg jp-chart-svg",
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": `${cur?.abbr || "Main job"} Job Points categories column chart (0 to ${yMax})`,
  });

  for (const t of ticks) {
    const y = yOf(t);
    s.append(svgEl("line", { class: t === yMax ? "sk-grid sk-grid-max" : "sk-grid", x1: pad.left, x2: W - pad.right, y1: y, y2: y }));
    s.append(svgEl("text", { class: "sk-axis sk-axis-y", x: pad.left - 6, y: y + 4, "text-anchor": "end" }, document.createTextNode(String(t))));
  }
  s.append(svgEl("line", { class: "sk-axisline", x1: pad.left, x2: W - pad.right, y1: base, y2: base }));

  const n = Math.max(cats.length, 1);
  const slot = iw / n;
  const bw = Math.max(24, Math.min(48, slot * 0.6));
  cats.forEach((cat, i) => {
    const cx = pad.left + (i + 0.5) * slot;
    const x = cx - bw / 2;
    const h = cat.val > 0 ? Math.max(3, (Math.min(yMax, cat.val) / yMax) * ih) : 0;
    const y = base - h;
    const g = svgEl("g", { class: "sk-col" },
      svgEl("title", {}, document.createTextNode(`${cat.name}: ${cat.val} / ${yMax}`)));
    if (h > 0) {
      g.append(svgEl("rect", { class: `sk-bar jp-bar-${i % 10}`, x, y, width: bw, height: h, rx: 3 }));
    } else {
      g.append(svgEl("rect", { class: "sk-bar-zero", x, y: base - 1.5, width: bw, height: 1.5 }));
    }
    g.append(svgEl("text", {
      class: cat.val > 0 ? "sk-bar-val" : "sk-bar-val sk-bar-val-zero",
      x: cx,
      y: Math.max(pad.top - 6, y - 6),
      "text-anchor": "middle",
    }, document.createTextNode(String(cat.val))));
    const shortCat = cat.name
      .replace(/ Duration$/i, " Dur.")
      .replace(/ Effect$/i, " Eff.")
      .replace(/ Bonus$/i, "")
      .replace(/^Enfeebling Magic /i, "Enfeeb. ")
      .replace(/^Enhancing Magic /i, "Enhanc. ")
      .replace(/^Magic Accuracy/i, "Magic Acc.")
      .replace(/^Magic Attack/i, "Magic Atk.");
    g.append(svgEl("text", {
      class: "sk-axis sk-axis-x",
      x: cx,
      y: base + 14,
      "text-anchor": "end",
      transform: `rotate(-32 ${cx.toFixed(1)} ${base + 14})`,
    }, document.createTextNode(shortCat)));
    s.append(g);
  });

  const summary = cur ? el("div", { class: "metrics compact" },
    metric(fmtNum(cur.spent) + " / 2,100", `${cur.abbr} JP spent`, "Job Master at 2,100 JP"),
    metric(fmtNum(cur.unspent), `${cur.abbr} JP unspent`, "Held cap 500 JP"),
    metric(fmtNum(cur.capacityPoints), "Capacity points", "30,000 CP = 1 JP")) : null;

  const otherJobs = jobs.filter((j) => j !== cur && ((j.spent || 0) > 0 || (j.unspent || 0) > 0 || (j.capacityPoints || 0) > 0));
  const otherBlock = otherJobs.length
    ? el("details", {},
        el("summary", { text: `Other jobs with JP or CP (${otherJobs.length})` }),
        dataTable([
          { key: "abbr", label: "Job" },
          { key: "spent", label: "Spent", num: true },
          { key: "unspent", label: "Unspent", num: true },
          { key: "capacityPoints", label: "Capacity pts", num: true, render: (r) => fmtNum(r.capacityPoints) },
        ], otherJobs))
    : el("p", { class: "small", text: "No other jobs currently have Job Points or Capacity Points." });

  const c = card(`Job Points · ${cur?.abbr || "Main Job"}`, srcLine(jpData.source || "windower-api", entry?.updatedAt),
    summary,
    cats.length ? el("div", { class: "skills-chart-wrap" }, s) : el("p", { class: "empty", text: "Job point categories not captured yet." }),
    otherBlock);
  c.classList.add("jp-chart-card");
  return c;
}

// ---- Spells tab
// Site 1.5.2: element filter (All + the elements present in that tab), Usable By column and sorting in Unlearned by job,
// and only the current main job's unlearned spells open automatically.
function spellsTab({ spells, status, enums, char, ctx }) {
  const wrap = el("div");
  if (!spells.data) {
    wrap.append(el("p", { class: "empty", text: spells.error === "missing" ? "Spells have not been captured yet." : "Spells could not be read (" + spells.error + "). Reload in a moment." }));
    return wrap;
  }
  const st = normalizeState({ status: status.data, spells: spells.data });
  const levels = st.jobs.levels || new Map([st.jobs.main, st.jobs.sub].filter((j) => j && typeof j.level === "number").map((j) => [j.id, j.level]));
  const mainJobId = Number.isInteger(status.data?.mainJob?.id) ? status.data.mainJob.id : (Number.isInteger(st.jobs.main?.id) ? st.jobs.main.id : null);
  const host = el("div", {}, el("p", { class: "small" }, srcLine(spells.data.source, spells.entry?.updatedAt)));
  wrap.append(host);
  loadRef("spells").then((ref) => {
    const j = joinSpells(ref, st.learnedSpells, enums, levels);
    const tabs = j.categories.map((c) => ({ key: c.type.toLowerCase(), label: c.label + " (" + c.rows.length + ")", build: () => categoryBody(c, enums) }));
    tabs.push({ key: "unlearned", label: "Unlearned by job", build: () => unlearnedBody(j, mainJobId, enums) });
    const t = makeTabs({ page: "stats", charKey: char.key, label: "Spell categories", tabs, level: ctx.parent ? ctx.parent.level + 1 : 0, parent: ctx.parent, parentKey: ctx.parentKey, fit: true });
    host.append(t.root);
    t.start();
  }).catch(() => host.append(callout("warn", "This install is incomplete.", "Re-extract the release zip into the site folder so the reference files are present.")));
  return wrap;
}

/** "Element" select: All plus the elements present in rows. onPick gets the chosen element name, or "" for All. */
function elementFilter(rows, enums, label, onPick) {
  const elements = spellElements(rows, enums);
  const sel = el("select", { "aria-label": label },
    el("option", { value: "", text: "All" }),
    elements.map((e) => el("option", { value: e, text: e })));
  sel.addEventListener("change", () => onPick(sel.value));
  const bar = el("div", { class: "toolbar spell-element-filter" }, el("label", {}, "Element", sel));
  return { bar, sel, elements };
}

function categoryBody(c, enums) {
  if (!c.rows.length) return el("p", { class: "empty", text: "No " + c.label + " learned." });
  const info = el("p", { class: "small", text: c.rows.length + " of " + c.total + " " + c.label + " spells learned. Level and job are the level each job learns the spell at." });
  const table = dataTable([
    { key: "name", label: "Spell" },
    { key: "minLevel", label: "Level · job", sort: (r) => r.minLevel, render: (r) => r.jobsText || na("no job listed") },
    { key: "element", label: "Element" },
    { key: "mp", label: "MP", num: true, render: (r) => (r.mp === null ? "—" : fmtNum(r.mp)) },
    { key: "cast", label: "Cast time", num: true, render: (r) => (r.cast === null ? "—" : r.cast + "s") },
  ], c.rows, { initialSort: { key: "minLevel", dir: 1 }, empty: "No spells of this element." });
  const f = elementFilter(c.rows, enums, "Filter " + c.label + " by element", (pick) => {
    const rows = pick ? c.rows.filter((r) => r.element === pick) : c.rows;
    table.setRows(rows);
    info.textContent = pick
      ? rows.length + " of " + c.rows.length + " learned " + c.label + " spells are " + pick + ". Level and job are the level each job learns the spell at."
      : c.rows.length + " of " + c.total + " " + c.label + " spells learned. Level and job are the level each job learns the spell at.";
  });
  return el("div", {}, info, f.bar, table);
}

function unlearnedBody(j, mainJobId, enums) {
  if (!j.jobs.length) return el("p", { class: "empty", text: "No unlearned spells." });
  const body = el("div", {}, el("p", { class: "small", text: "Spells not yet learned, by job and learn level. A spell shows once under every job that learns it. Usable By lists every job that learns the spell, with the level it learns it at. Marked rows are at or under the current level in that job." }));
  const all = j.jobs.flatMap((g) => g.spells);
  const groups = [];
  const f = elementFilter(all, enums, "Filter unlearned spells by element", (pick) => {
    for (const g of groups) g.apply(pick);
  });
  body.append(f.bar);
  const byName = (a, b) => String(a.name).localeCompare(String(b.name));
  for (const g of j.jobs) {
    const lvl = g.level === null ? "level unknown" : "level " + g.level;
    const sum = el("summary", { text: g.name + " (" + g.abbr + ") · " + lvl + " · " + g.spells.length + " unlearned" + (g.buyable ? " · " + g.buyable + " at or under level" : "") });
    const table = dataTable([
      { key: "level", label: "Learn level", num: true },
      { key: "name", label: "Spell" },
      { key: "category", label: "Category" },
      { key: "usableBy", label: "Usable By", compare: compareUsableBy, render: (r) => r.jobsText || na("no job listed") },
      { key: "element", label: "Element" },
      { key: "mp", label: "MP", num: true, render: (r) => (r.mp === null ? "—" : fmtNum(r.mp)) },
      { key: "buyable", label: "", sort: (r) => (r.buyable ? 0 : 1), render: (r) => (r.buyable ? badge("level reached", "ok") : "") },
    ], g.spells, {
      rowClass: (r) => (r.buyable ? "buy" : null),
      initialSort: { key: "level", dir: 1 },
      empty: "No unlearned spells of this element for this job.",
      // Learn level ties: Usable By, then spell name. Usable By ties: Learn level, then spell name. Other columns: spell name.
      tieBreak: (a, b, key) => (key === "level" ? compareUsableBy(a, b) || byName(a, b)
        : key === "usableBy" ? (a.level - b.level) || byName(a, b)
        : byName(a, b)),
    });
    const d = el("details", { class: "spell-job", open: opensByDefault(g, mainJobId) }, sum, table);
    groups.push({
      g, sum,
      apply: (pick) => {
        const rows = pick ? g.spells.filter((s) => s.element === pick) : g.spells;
        table.setRows(rows);
        const buy = rows.filter((s) => s.buyable).length;
        sum.textContent = pick
          ? g.name + " (" + g.abbr + ") · " + lvl + " · " + rows.length + " of " + g.spells.length + " unlearned (" + pick + ")" + (buy ? " · " + buy + " at or under level" : "")
          : g.name + " (" + g.abbr + ") · " + lvl + " · " + g.spells.length + " unlearned" + (g.buyable ? " · " + g.buyable + " at or under level" : "");
      },
    });
    body.append(d);
  }
  if (j.noJob) body.append(el("p", { class: "small", text: j.noJob + " unlearned spell" + (j.noJob === 1 ? " has" : "s have") + " no job level in the reference data and " + (j.noJob === 1 ? "is" : "are") + " not listed." }));
  return body;
}

function metric(val, label, detail) {
  return el("div", { class: "metric" }, el("div", { class: "metric-val", text: String(val) }), el("div", { class: "metric-label", text: label }), el("div", { class: "metric-detail", text: detail || "" }));
}

// ---- NPC Storage Reference card (site v1.5.0)
function formatStoredSummary(keys, curByKey) {
  if (!Array.isArray(keys) || !keys.length || !curByKey.size) return null;
  const matched = [];
  let sum = 0;
  for (const k of keys) {
    const entry = curByKey.get(k);
    if (!entry) continue;
    const val = typeof entry.value === "number" ? entry.value : null;
    if (val != null) sum += val;
    matched.push({ key: k, label: entry.label || k, value: val });
  }
  if (!matched.length) return null;
  const nonZero = matched.filter((m) => typeof m.value === "number" && m.value > 0);
  if (!nonZero.length) return { text: "Stored: 0", hasStock: false };
  if (matched.length === 1) return { text: `Stored: ${fmtNum(nonZero[0].value)}`, hasStock: true };
  const compactLabel = (lbl) => lbl
    .replace(/\s+Stored$/i, "")
    .replace(/\s+Crystals$/i, "")
    .replace(/^Rems Tale Chapter\s+/i, "Ch.")
    .replace(/\s+Stones$/i, "");
  const parts = nonZero.slice(0, 8).map((m) => `${compactLabel(m.label)} ${fmtNum(m.value)}`);
  if (nonZero.length > 8) parts.push(`+${nonZero.length - 8} more`);
  const prefix = matched.length > 1 ? `Stored (${fmtNum(sum)} total): ` : "Stored: ";
  return { text: prefix + parts.join(" · "), hasStock: true };
}

function renderPorterSlipsBlock(slipsData, needle) {
  if (!slipsData || !Array.isArray(slipsData.slips)) {
    return {
      node: el("div", { class: "npc-stored-line", text: "Reload CharacterInfo 0.6.0+ to decode Storage Slip contents." }),
      searchText: "",
    };
  }
  const slips = slipsData.slips;
  const totalItems = typeof slipsData.total_items === "number"
    ? slipsData.total_items
    : slips.reduce((n, s) => n + (Array.isArray(s.items) ? s.items.length : 0), 0);
  const nonEmpty = slips.filter((s) => Array.isArray(s.items) && s.items.length > 0);
  const emptySlips = slips.filter((s) => !Array.isArray(s.items) || s.items.length === 0);

  const searchParts = [];
  for (const s of slips) {
    searchParts.push(s.slip_name || "");
    for (const it of s.items || []) searchParts.push(it.name || "");
  }
  const searchText = searchParts.join(" ").toLowerCase();

  if (totalItems === 0) {
    const extra = emptySlips.length ? " · Owned empty slips: " + emptySlips.map((s) => s.slip_name).join(", ") : "";
    return {
      node: el("div", { class: "npc-stored-line", text: "Stored: 0 items" + extra }),
      searchText,
    };
  }

  const slipSummary = nonEmpty.map((s) => `${s.slip_name} (${s.items.length})`).join(" · ");
  const headerText = `Stored (${fmtNum(totalItems)} item${totalItems === 1 ? "" : "s"} across ${nonEmpty.length} slip${nonEmpty.length === 1 ? "" : "s"}): ${slipSummary}`;
  const details = el("details", { class: "npc-slips-details" });
  if (needle && searchText.includes(needle)) details.open = true;
  details.append(el("summary", { class: "npc-slips-summary", text: `Show stored items (${fmtNum(totalItems)})` }));
  const listWrap = el("div", { class: "npc-slips-list" });
  for (const s of nonEmpty) {
    const names = (s.items || []).map((it) => it.name).join(", ");
    const loc = s.bag_name || s.bag ? ` [${s.bag_name || s.bag}]` : "";
    listWrap.append(el("div", { class: "npc-slip-group" },
      el("strong", { text: `${s.slip_name}${loc} (${s.items.length}): ` }),
      el("span", { text: names })
    ));
  }
  if (emptySlips.length) {
    listWrap.append(el("div", { class: "npc-slip-empty", text: "Empty owned slips: " + emptySlips.map((s) => s.slip_name).join(", ") }));
  }
  details.append(listWrap);
  const wrap = el("div", { class: "npc-porter-wrap" },
    el("div", { class: "npc-stored-line has-stock", text: headerText }),
    details
  );
  return { node: wrap, searchText };
}

function renderNpcStorageCard(npcRef, curData, slipsData = null) {
  const sec = el("section", { class: "card npc-storage-card", id: "npc-storage-reference" });
  const records = Array.isArray(npcRef?.records) ? npcRef.records : [];
  const curByKey = new Map();
  for (const c of curData?.currencies || []) {
    if (c && c.key) curByKey.set(c.key, c);
  }

  const filterInput = el("input", {
    type: "search",
    class: "npc-storage-filter",
    placeholder: "Filter NPCs, zones, or items…",
    "aria-label": "Filter NPC storage",
  });
  const countBadge = el("span", { class: "badge mute npc-storage-count", text: `${records.length} NPCs` });
  const right = el("div", { class: "npc-storage-head-right" },
    filterInput,
    countBadge,
    el("span", { class: "src", text: "offline ref · BG-Wiki / Windower res" })
  );
  sec.append(el("div", { class: "card-head npc-storage-head" }, el("h3", { text: "NPC Storage Reference" }), right));

  if (!records.length) {
    sec.append(el("p", { class: "empty", text: "NPC storage reference data (ref/npc_storage.json) is not available." }));
    return sec;
  }

  const tbody = el("tbody");
  const table = el("table", { class: "npc-storage-table" },
    el("thead", null, el("tr", null,
      el("th", { scope: "col", class: "npc-col-who", text: "Who" }),
      el("th", { scope: "col", class: "npc-col-where", text: "Where" }),
      el("th", { scope: "col", class: "npc-col-stores", text: "What they store" }),
      el("th", { scope: "col", class: "npc-col-does", text: "What they do with it" })
    )),
    tbody
  );

  const porterSearchExtra = renderPorterSlipsBlock(slipsData, "").searchText;
  const renderRows = (q) => {
    const needle = String(q || "").trim().toLowerCase();
    const filtered = needle
      ? records.filter((r) => {
          const extra = r.id === "porter-moogle" ? " " + porterSearchExtra : "";
          return `${r.who} ${r.where} ${r.stores} ${r.does} ${r.category || ""}${extra}`.toLowerCase().includes(needle);
        })
      : records;
    countBadge.textContent = needle ? `${filtered.length} of ${records.length} NPCs` : `${records.length} NPCs`;
    tbody.replaceChildren();
    if (!filtered.length) {
      tbody.append(el("tr", null, el("td", { colspan: "4", class: "empty", text: "No matching storage NPCs." })));
      return;
    }
    for (const r of filtered) {
      const whoCell = el("td", { class: "npc-col-who" },
        el("div", { class: "npc-who-name", text: r.who }),
        r.category ? el("span", { class: "npc-cat-tag", text: r.category }) : null
      );
      const whereCell = el("td", { class: "npc-col-where", text: r.where });
      const summary = formatStoredSummary(r.currency_keys, curByKey);
      const porterBlock = r.id === "porter-moogle" ? renderPorterSlipsBlock(slipsData, needle) : null;
      const storesCell = el("td", { class: "npc-col-stores" },
        el("div", { text: r.stores }),
        summary ? el("div", { class: summary.hasStock ? "npc-stored-line has-stock" : "npc-stored-line", text: summary.text }) : null,
        porterBlock ? porterBlock.node : null
      );
      const doesCell = el("td", { class: "npc-col-does", text: r.does });
      tbody.append(el("tr", { "data-npc-id": r.id }, whoCell, whereCell, storesCell, doesCell));
    }
  };

  renderRows("");
  filterInput.addEventListener("input", () => renderRows(filterInput.value));
  sec.append(el("div", { class: "npc-storage-scroll", tabindex: "0", "aria-label": "NPC Storage Reference table" }, table));
  return sec;
}
