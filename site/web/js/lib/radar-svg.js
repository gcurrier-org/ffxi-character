// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Shared 6-axis SVG radar chart component for Trust Lineup cards and Compare Script card.
// Strict CSP: zero inline styles; all styling via site.css classes and SVG geometry attributes.
import { el } from "../ui.js";
import { RADAR_AXES } from "./lineup-radar.js";

const SVG_NS = "http://www.w3.org/2000/svg";

function svgEl(tag, attrs = {}, ...kids) {
  const n = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v !== null && v !== undefined) n.setAttribute(k, String(v));
  }
  for (const k of kids) {
    if (k !== null && k !== undefined) n.append(k);
  }
  return n;
}

/**
 * Render a compact 6-axis 0..100 SVG radar chart + interactive CSP-clean hover readout.
 * @param {object} radarResult - Output of scoreLineupRadar()
 * @param {object} opts
 * @param {boolean} opts.showAscension - Draw teal Ascension & Celestite layer when available
 * @param {object|null} opts.overlayScores - Optional { survivability, healing, ... } base scores from selected script
 * @param {string} opts.overlayLabel - Label for the dashed overlay (e.g. script filename)
 * @param {string} opts.title - Accessible chart label
 */
export function renderLineupRadar(radarResult, {
  showAscension = true,
  overlayScores = null,
  overlayLabel = "Selected script",
  title = "6-axis trust lineup radar chart",
} = {}) {
  const W = 286, H = 228;
  const cx = 143, cy = 114, R = 74;
  const axes = radarResult?.axes || RADAR_AXES;
  const base = radarResult?.base || {};
  const asc = radarResult?.ascension || { available: false, scores: base, boosts: {}, axisNotes: {} };
  const ascOn = Boolean(showAscension && asc.available);
  const hasOverlay = Boolean(overlayScores && typeof overlayScores === "object");

  const pt = (i, val) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / axes.length;
    const r = (Math.max(0, Math.min(100, Number(val) || 0)) / 100) * R;
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  };

  const polyPts = (scoreMap) => axes
    .map((ax, i) => pt(i, scoreMap[ax.key]).map((v) => v.toFixed(1)).join(","))
    .join(" ");

  const svg = svgEl("svg", {
    class: "lr-svg",
    viewBox: `0 0 ${W} ${H}`,
    role: "img",
    "aria-label": title,
  });

  // 4 concentric rings at 25, 50, 75, 100
  for (const rv of [25, 50, 75, 100]) {
    const pts = axes.map((_, i) => pt(i, rv).map((v) => v.toFixed(1)).join(",")).join(" ");
    svg.append(svgEl("polygon", {
      class: rv === 100 ? "lr-ring lr-ring-outer" : "lr-ring",
      points: pts,
    }));
    if (rv === 50 || rv === 100) {
      const [, ry] = pt(0, rv);
      svg.append(svgEl("text", {
        class: "lr-ring-lbl",
        x: (cx + 4).toFixed(1),
        y: (ry + 3).toFixed(1),
      }, document.createTextNode(String(rv))));
    }
  }

  // Axis spokes
  axes.forEach((_, i) => {
    const [x2, y2] = pt(i, 100);
    svg.append(svgEl("line", {
      class: "lr-spoke",
      x1: cx, y1: cy,
      x2: x2.toFixed(1), y2: y2.toFixed(1),
    }));
  });

  // Layer 1 (outer): Ascension & Celestite relative index (teal)
  if (ascOn) {
    svg.append(svgEl("polygon", {
      class: "lr-poly-asc",
      points: polyPts(asc.scores),
      "data-layer": "ascension",
    }));
  }

  // Layer 2: Base lineup (amber)
  svg.append(svgEl("polygon", {
    class: "lr-poly-base",
    points: polyPts(base),
    "data-layer": "base",
  }));

  // Layer 3 (optional): Selected Windower script dashed comparison overlay
  if (hasOverlay) {
    svg.append(svgEl("polygon", {
      class: "lr-poly-overlay",
      points: polyPts(overlayScores),
      "data-layer": "script-overlay",
    }));
  }

  const readout = el("div", { class: "lr-readout small", role: "status", "aria-live": "polite" });
  const defaultReadoutText = () => {
    if (ascOn && asc.summaryChips?.length) {
      const note = asc.specialExcluded?.length ? ` (${asc.specialExcluded.join(", ")}: no Celestite)` : "";
      return `Ascension: ${asc.summaryChips.join(" · ")}${note}`;
    }
    return "Hover or focus an axis point for exact scores.";
  };
  readout.textContent = defaultReadoutText();

  const axisDetailText = (ax) => {
    const bv = Number(base[ax.key]) || 0;
    const parts = [`${ax.label}: Base ${bv}/100`];
    if (ascOn) {
      const boost = Number(asc.boosts?.[ax.key]) || 0;
      const av = Number(asc.scores?.[ax.key]) || bv;
      parts.push(`Ascension +${boost} (${av}/100)`);
      const notes = asc.axisNotes?.[ax.key] || [];
      if (notes.length) parts.push(notes.join(", "));
    }
    if (hasOverlay) {
      const ov = Number(overlayScores[ax.key]) || 0;
      parts.push(`${overlayLabel}: ${ov}/100`);
    }
    return parts.join(" · ");
  };

  // Vertex dots + labels
  axes.forEach((ax, i) => {
    const bv = Number(base[ax.key]) || 0;
    const av = ascOn ? (Number(asc.scores?.[ax.key]) || bv) : bv;
    const boost = ascOn ? (Number(asc.boosts?.[ax.key]) || 0) : 0;
    const detail = axisDetailText(ax);

    const onEnter = () => { readout.textContent = detail; };
    const onLeave = () => { readout.textContent = defaultReadoutText(); };

    if (ascOn && boost > 0) {
      const [axX, axY] = pt(i, av);
      const cAsc = svgEl("circle", {
        class: "lr-dot-asc",
        cx: axX.toFixed(1), cy: axY.toFixed(1), r: "3.2",
        "data-axis": ax.key,
      }, svgEl("title", {}, document.createTextNode(detail)));
      cAsc.addEventListener("mouseenter", onEnter);
      cAsc.addEventListener("mouseleave", onLeave);
      svg.append(cAsc);
    }

    const [bx, by] = pt(i, bv);
    const cBase = svgEl("circle", {
      class: "lr-dot-base",
      cx: bx.toFixed(1), cy: by.toFixed(1), r: "3.2",
      tabindex: "0",
      "data-axis": ax.key,
      "data-base": String(bv),
      "data-asc": String(av),
    }, svgEl("title", {}, document.createTextNode(detail)));
    cBase.addEventListener("mouseenter", onEnter);
    cBase.addEventListener("mouseleave", onLeave);
    cBase.addEventListener("focus", onEnter);
    cBase.addEventListener("blur", onLeave);
    svg.append(cBase);

    // Axis label + value outside the 100 ring
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / axes.length;
    const labelR = R + 20;
    const lx = cx + labelR * Math.cos(a);
    const ly = cy + labelR * Math.sin(a);
    const cos = Math.cos(a);
    const anchor = Math.abs(cos) < 0.25 ? "middle" : (cos > 0 ? "start" : "end");
    const yName = i === 0 ? ly - 4 : (i === 3 ? ly + 4 : ly - 1);
    const valStr = ascOn && boost > 0 ? `${bv} (+${boost})` : String(bv);

    svg.append(svgEl("text", {
      class: "lr-axis-name",
      x: lx.toFixed(1),
      y: yName.toFixed(1),
      "text-anchor": anchor,
    }, document.createTextNode(ax.shortLabel)));

    svg.append(svgEl("text", {
      class: "lr-axis-val",
      x: lx.toFixed(1),
      y: (yName + 11).toFixed(1),
      "text-anchor": anchor,
      "data-axis-val": ax.key,
    }, document.createTextNode(valStr)));
  });

  return el("div", { class: "lr-wrap" }, svg, readout);
}
