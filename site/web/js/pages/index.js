// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { el, initPage, ageBadge, badge, callout, card, srcLine, SITE_VERSION } from "../ui.js";
import { fetchJSON } from "../lib/data.js";
import { attributeLayers, layerBreakdown, layerTooltip } from "../lib/attrs.js";
import { fmtTime, fmtNum } from "../lib/format.js";

const SVG_NS = "http://www.w3.org/2000/svg";
function svgEl(tag, attrs = {}, ...kids) {
  const n = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) n.setAttribute(k, String(v));
  for (const k of kids) if (k !== null && k !== undefined) n.append(k);
  return n;
}

/**
 * 7-axis inline SVG Attribute radar chart (STR, DEX, VIT, AGI, INT, MND, CHR).
 * Three overlaid layers (inner -> outer): job base, job base + merits, and total with gear / effects.
 * Auto-scaled in 50-point rings. Merits are included in attributes.<stat>.base by the game (see lib/attrs.js).
 */
export function buildAttributeRadarSvg(profileData, meritsData = null) {
  const rows = attributeLayers(profileData, meritsData);
  const maxVal = Math.max(50, ...rows.map((r) => Number(r.total) || 0));
  const maxRing = Math.max(100, Math.ceil(maxVal / 50) * 50);
  const ringCount = Math.round(maxRing / 50);

  const W = 460, H = 380;
  const cx = 230, cy = 190, R = 128;
  const n = rows.length; // 7
  const angleOf = (i) => (-Math.PI / 2) + (i * 2 * Math.PI) / n;
  const pt = (i, val) => {
    const r = (Math.max(0, Math.min(maxRing, val)) / maxRing) * R;
    const a = angleOf(i);
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  };
  const poly = (field) => rows.map((r, i) => pt(i, Number(r[field]) || 0).map((v) => v.toFixed(1)).join(",")).join(" ");

  const svg = svgEl("svg", {
    class: "radar-svg",
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": "7-axis attribute radar chart with three layers: job base, merits, and gear / effects",
  });

  // Concentric 50-point heptagon rings
  for (let k = 1; k <= ringCount; k++) {
    const rv = k * 50;
    const pts = rows.map((_, i) => pt(i, rv).map((v) => v.toFixed(1)).join(",")).join(" ");
    svg.append(svgEl("polygon", {
      class: k === ringCount ? "radar-ring radar-ring-outer" : "radar-ring",
      points: pts,
    }));
    // Ring value label slightly right of top axis
    const [, ry] = pt(0, rv);
    svg.append(svgEl("text", {
      class: "radar-ring-lbl",
      x: (cx + 5).toFixed(1),
      y: (ry + 3).toFixed(1),
    }, document.createTextNode(String(rv))));
  }

  // Axis spokes
  rows.forEach((_, i) => {
    const [x2, y2] = pt(i, maxRing);
    svg.append(svgEl("line", { class: "radar-spoke", x1: cx, y1: cy, x2: x2.toFixed(1), y2: y2.toFixed(1) }));
  });

  // Layers outer -> inner: total with gear / effects, job base + merits, job base
  svg.append(svgEl("polygon", { class: "radar-poly-total", points: poly("total"), "data-layer": "gear" }));
  svg.append(svgEl("polygon", { class: "radar-poly-merits", points: poly("withMerits"), "data-layer": "merits" }));
  svg.append(svgEl("polygon", { class: "radar-poly-base", points: poly("pureBase"), "data-layer": "base" }));

  // Vertex dots, tooltips, and labels
  rows.forEach((r, i) => {
    const tipText = layerTooltip(r);
    const dot = (field, cls, rad) => {
      const [x, y] = pt(i, Number(r[field]) || 0);
      return svgEl("circle", { class: cls, cx: x.toFixed(1), cy: y.toFixed(1), r: rad },
        svgEl("title", {}, document.createTextNode(tipText)));
    };
    svg.append(dot("total", "radar-dot-total", 4.5));
    if (r.meritShown > 0) svg.append(dot("withMerits", "radar-dot-merits", 3.5));
    svg.append(dot("pureBase", "radar-dot-base", 3.5));

    // Outer vertex label
    const a = angleOf(i);
    const lx = cx + (R + 28) * Math.cos(a);
    const ly = cy + (R + 24) * Math.sin(a);
    const anchor = Math.abs(Math.cos(a)) < 0.2 ? "middle" : (Math.cos(a) > 0 ? "start" : "end");
    const gLbl = svgEl("g", {
      class: "radar-lbl-group",
      "data-stat": r.key,
      "data-pure-base": r.pureBase,
      "data-merit": r.meritShown,
      "data-added": r.added,
      "data-total": r.total,
    }, svgEl("title", {}, document.createTextNode(tipText)));
    gLbl.append(svgEl("text", {
      class: "radar-axis-name",
      x: lx.toFixed(1),
      y: (ly - 2).toFixed(1),
      "text-anchor": anchor,
    }, document.createTextNode(r.label)));
    gLbl.append(svgEl("text", {
      class: "radar-axis-val",
      x: lx.toFixed(1),
      y: (ly + 12).toFixed(1),
      "text-anchor": anchor,
    }, document.createTextNode(`${r.total} (${layerBreakdown(r)})`)));
    svg.append(gLbl);
  });

  return { svg, maxRing, rows };
}

initPage("index", async ({ main, characters, index, char }) => {
  if (!characters.length) {
    main.append(callout("info", "No characters yet.", "Run //ci update in game, or turn auto-update on with //ci auto zone on."));
  } else {
    // Active / most-recently-updated character (characters[] is already sorted newest-first by GET /api/characters)
    const active = char || characters[0];
    let profileData = null;
    try {
      profileData = await fetchJSON(`/api/character/${encodeURIComponent(active.key)}/profile_stats`);
    } catch (e) {
      profileData = null;
    }
    // Merits section (DB API): attribute merits are baked into attributes.<stat>.base, so they form their own layer.
    let meritsData = null;
    try {
      // Ask the sections list first so a character without a merits snapshot does not trigger a 404.
      const secs = await fetchJSON(`/api/character/${encodeURIComponent(active.key)}/sections`);
      const hasMerits = (secs?.files || []).some((f) => f && f.key === "merits" && (!f.status || f.status === "ok"));
      if (hasMerits) meritsData = await fetchJSON(`/api/character/${encodeURIComponent(active.key)}/merits`);
    } catch (e) {
      meritsData = null;
    }

    const jobs = [
      active.mainJob && `${active.mainJob.abbr} ${active.mainJob.level ?? ""}`.trim(),
      active.subJob && `${active.subJob.abbr} ${active.subJob.level ?? ""}`.trim(),
    ].filter(Boolean).join(" / ");

    const heroInfo = el("div", { class: "char-hero-info" },
      el("div", { class: "char-hero-top" },
        el("h2", { class: "char-hero-name", text: active.name || active.key }),
        ageBadge(active.updatedAt, "updated")),
      el("p", { class: "char-hero-jobs", text: jobs || "Jobs unknown" }),
      el("dl", { class: "kv char-hero-kv" },
        el("dt", { text: "Item level" }),
        el("dd", { text: active.itemLevel != null ? `iLvl ${active.itemLevel}${active.superiorLevel != null ? ` · Superior ${active.superiorLevel}` : ""}${active.masterLevel != null ? ` · Master ${active.masterLevel}` : ""}` : "—" }),
        el("dt", { text: "Nation" }),
        el("dd", { text: active.nation ? `${active.nation.name}${active.nationRank != null ? ` · Rank ${active.nationRank}` : ""}` : "—" }),
        el("dt", { text: "Zone" }),
        el("dd", { text: active.zone?.name || "—" })),
      el("div", { class: "char-hero-links" },
        el("a", { class: "btn", href: `stats.html?c=${encodeURIComponent(active.key)}`, text: "Character Stats →" }),
        el("a", { class: "btn", href: `inventories.html?c=${encodeURIComponent(active.key)}`, text: "Inventories" }),
        el("a", { class: "btn", href: `trusts.html?c=${encodeURIComponent(active.key)}`, text: "Trusts" }),
        el("a", { class: "btn", href: `battle_stats.html?c=${encodeURIComponent(active.key)}`, text: "Battle Stats" })));

    let radarPanel;
    if (profileData && profileData.attributes) {
      const { svg, maxRing, rows } = buildAttributeRadarSvg(profileData, meritsData);
      const anyMerit = rows.some((r) => r.meritShown > 0);
      const legend = el("div", { class: "radar-legend" },
        el("span", { class: "radar-leg-item" }, el("span", { class: "radar-swatch radar-swatch-base" }), "Job base"),
        el("span", { class: "radar-leg-item" }, el("span", { class: "radar-swatch radar-swatch-merits" }), "Merits"),
        el("span", { class: "radar-leg-item" }, el("span", { class: "radar-swatch radar-swatch-total" }), "Gear / effects"),
        el("span", { class: "small radar-leg-note", text: meritsData ? (anyMerit ? "Labels: total (job base+merits+gear / effects)" : "Labels: total (job base+gear / effects)") : "Merits not captured: job base includes any merit points" }),
        el("span", { class: "small radar-leg-scale", text: `Scale 0–${fmtNum(maxRing)} (50-pt rings)` }));
      radarPanel = card("Attribute Radar", srcLine(profileData.source || "packet 0x061", profileData.capturedAt || active.updatedAt),
        el("div", { class: "radar-wrap" }, svg), legend);
      radarPanel.classList.add("char-radar-card");
    } else {
      radarPanel = card("Attribute Radar", null,
        el("p", { class: "empty", text: "Attributes have not been captured yet. Zone once in game to capture packet 0x061." }));
      radarPanel.classList.add("char-radar-card");
    }

    const heroCard = card("Active Character", active.updatedAt ? el("span", { class: "src", text: fmtTime(active.updatedAt) }) : null, heroInfo);
    heroCard.classList.add("char-hero-card");
    main.append(el("div", { class: "char-hero-grid" }, heroCard, radarPanel));

    // Compact character switcher ONLY if >1 character DB exists
    if (characters.length > 1) {
      main.append(card("Switch Character", el("span", { class: "src", text: `${characters.length} characters` }),
        el("div", { class: "char-switcher-list" }, characters.map((c) => {
          const cj = [c.mainJob && `${c.mainJob.abbr}${c.mainJob.level ?? ""}`, c.subJob && `${c.subJob.abbr}${c.subJob.level ?? ""}`].filter(Boolean).join(" / ");
          const isCur = c.key === active.key;
          return el("a", {
            class: isCur ? "char-switch-pill active" : "char-switch-pill",
            href: `index.html?c=${encodeURIComponent(c.key)}`,
          },
            el("strong", { text: c.name || c.key }),
            el("span", { class: "small", text: cj || "—" }),
            isCur ? badge("active", "ok") : null);
        }))));
    }
  }

  main.append(el("div", { class: "metrics" },
    el("div", { class: "metric" }, el("div", { class: "metric-val", text: String(characters.length) }), el("div", { class: "metric-label", text: "Characters" }),
      el("div", { class: "metric-detail", text: index?.updatedAt ? `SQLite · ${fmtTime(index.updatedAt)}` : "per-character SQLite DB" })),
    el("div", { class: "metric" }, el("div", { class: "metric-val", text: "v" + SITE_VERSION }), el("div", { class: "metric-label", text: "Site version" }),
      el("div", { class: "metric-detail", text: "DB-only reads" })),
    el("div", { class: "metric" }, el("div", { class: "metric-val", text: index?.generator?.version || "0.5.0" }), el("div", { class: "metric-label", text: "Addon version" }),
      el("div", { class: "metric-detail", text: index?.generator?.addon || "CharacterInfo" }))));
}, { needCharacter: false });
