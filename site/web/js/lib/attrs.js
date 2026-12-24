// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Pure 3-layer attribute breakdown (site v1.1.1). In retail FFXI profile packets (0x061) the points
// gained from attribute merits are included in attributes.<stat>.base, not in attributes.<stat>.added.
// So: job base = base - merit, merits = merit, gear / effects = added.
import { ATTRS } from "./joins.js";

const num = (v) => {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
};

/**
 * Split one attribute into job base, merits and gear / effects.
 * Guarantees pureBase >= 0 and pureBase + meritShown + added === rawBase + added === total.
 * When the merits section is missing, meritShown = 0 and pureBase = rawBase.
 */
export function attributeLayer(key, label, attr, meritsData) {
  const invested = meritsData && typeof meritsData === "object" ? meritsData.invested : null;
  const hasMerits = !!invested && typeof invested === "object";
  const merit = hasMerits ? Math.max(0, num(invested[key])) : 0;
  const rawBase = num(attr?.base);
  const added = num(attr?.added);
  const pureBase = Math.max(0, rawBase - merit);
  const meritShown = Math.min(merit, Math.max(0, rawBase));
  return {
    key, label, rawBase, added, merit,
    pureBase, meritShown,
    withMerits: pureBase + meritShown,
    total: rawBase + added,
    hasMerits,
  };
}

/** 3-layer rows for STR, DEX, VIT, AGI, INT, MND, CHR. */
export function attributeLayers(profileData, meritsData) {
  const a = profileData?.attributes || {};
  return ATTRS.map(([k, label]) => attributeLayer(k, label, a[k], meritsData));
}

/** "81+9+158" (job base + merits + gear / effects), or "89+139" when the merit layer is 0. */
export function layerBreakdown(r) {
  const add = (v) => (v >= 0 ? "+" : "") + v;
  return r.meritShown > 0 ? `${r.pureBase}+${r.meritShown}${add(r.added)}` : `${r.pureBase}${add(r.added)}`;
}

/** Tooltip text: "STR: Total 248 = Job base 81 + Merits 9 + Gear / effects 158". */
export function layerTooltip(r) {
  const parts = [`Job base ${r.pureBase}`];
  if (r.meritShown > 0) parts.push(`Merits ${r.meritShown}`);
  parts.push(`Gear / effects ${r.added}`);
  return `${r.label}: Total ${r.total} = ${parts.join(" + ")}`;
}
