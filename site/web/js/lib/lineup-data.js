// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Loads the lineup spec (web/ref/lineups/*) and the saved weights. weights.json is read fresh for every generation.
import { fetchJSON } from "./data.js";

export const LINEUPS_BASE = "/ref/lineups/";
export const WEIGHTS_URL = LINEUPS_BASE + "weights.json";
export const WEIGHTS_SCHEMA = "ffxi-lineups-weights/1";
// the Expert's files; scoring_weights.json holds the defaults and is never written by the site
export const SPEC_FILES = { situations: "situations.json", features: "trust_features.json", jobs: "job_profiles.json", synergy: "synergy_pairs.json", defaults: "scoring_weights.json", tags: "tags.json", factors: "scoring_factors.json" };

/** The seven spec files as { situations, features, jobs, synergy, defaults, tags, factors, info }. Throws Error with .missing = [file names] when one is not installed. */
export async function loadSpec() {
  const missing = [];
  const out = {};
  await Promise.all(Object.entries(SPEC_FILES).map(async ([k, f]) => {
    try { out[k] = await fetchJSON(LINEUPS_BASE + f); } catch (e) { missing.push(f); }
  }));
  try { out.info = await fetchJSON("/ref/lineup-weight-info.json"); } catch (e) { missing.push("lineup-weight-info.json"); }
  if (missing.length) throw Object.assign(new Error("lineup data missing"), { missing: missing.sort() });
  return out;
}

/** Saved weights (weights.json), or null when the page has never saved any. Read fresh every call. */
export async function loadSavedWeights() {
  try {
    const doc = await fetchJSON(WEIGHTS_URL);
    return doc && doc.weights && typeof doc.weights === "object" ? doc.weights : null;
  } catch (e) { return null; }
}

/** Effective weights: the defaults overlaid with the saved ones. */
export async function loadEffectiveWeights(defaults) {
  const saved = await loadSavedWeights();
  return { weights: { ...defaults.weights, ...(saved || {}) }, saved: !!saved };
}

/** PUT the weights to the one file the server accepts. Returns { ok, status, error }. */
export async function saveWeights(weights) {
  try {
    const r = await fetch(WEIGHTS_URL, { method: "PUT", body: JSON.stringify({ schema: WEIGHTS_SCHEMA, weights }), headers: { "X-FFXI-Site": "1", "Content-Type": "application/json" } });
    let error = "";
    const headers = r.headers;
    if (r.status !== 200) { try { error = (await r.json()).error || ""; } catch (e) { /* no body */ } }
    return { ok: r.status === 200, status: r.status, error, headers };
  } catch (e) { return { ok: false, status: 0, error: "" }; }
}
