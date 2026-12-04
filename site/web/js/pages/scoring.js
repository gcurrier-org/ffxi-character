// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Scoring page: the weights the Lineups tab uses to rank trust lineups. Values are editable, each with a plain explanation;
// "Reset to defaults" restores scoring_weights.json (the Expert's defaults, never written by this page).
// Saved through the local server to web/ref/lineups/weights.json, the only file this page writes.
import { el, initPage, callout, badge, SITE_VERSION } from "../ui.js";
import { makeTabs, mountTabs } from "../tabs.js";
import { loadSpec, loadSavedWeights, saveWeights } from "../lib/lineup-data.js";
import { siteAddress, siteRefuseAdvice } from "../lib/site-errors.js";

const STATUS = { 0: "the site server is not reachable", 404: "the lineup data folder is missing", 413: "too large", 415: "wrong file type", 422: "the server rejected those values", 500: "the server could not write the file" };

function refuseSave(status, error, headers) {
  const advice = siteRefuseAdvice({ status, error, pageOrigin: window.location.origin, siteOrigin: siteAddress(), headers, pageVersion: SITE_VERSION, knownRoute: true });
  // Cross-origin address advice, or a proven out-of-date server, is shown as written.
  if (advice.startsWith("the site server is out of date") || advice.startsWith("the server refused it because")) {
    return advice;
  }
  return advice;
}
const words = (id) => String(id).replace(/_/g, " ");

/** Check the edited numbers against the allowed ranges (lineup-weight-info.json); returns an error string or "". */
export function checkWeights(values, info) {
  for (const [k, i] of Object.entries(info.weights)) {
    const v = values[k];
    if (typeof v !== "number" || !Number.isFinite(v)) return `${i.label} needs a number.`;
    if (v < i.min) return `${i.label} can't go below ${i.min}.`;
    if (v > i.max) return `${i.label} can't go above ${i.max}.`;
  }
  if (!Number.isInteger(values.refresh_mp_user_cap)) return `${info.weights.refresh_mp_user_cap.label} must be a whole number.`;
  if (values.synergy_community_multiplier > values.synergy_sourced_multiplier) return "Community-practice synergy can't count for more than sourced synergy.";
  return "";
}

initPage("scoring", async ({ main, char }) => {
  let spec, saved;
  try {
    spec = await loadSpec();
    saved = await loadSavedWeights();
  } catch (e) {
    main.append(callout("info", "Lineup data is not installed yet.", `Missing: ${(e.missing || [String(e.message || e)]).join(", ")}. The weights and situations come from web/ref/lineups/.`));
    return;
  }
  const defs = spec.defaults.weights;
  const info = spec.info;
  const current = { ...defs, ...(saved || {}) };
  const inputs = new Map();
  const status = el("span", { class: "small score-status", role: "status", "aria-live": "polite" });
  const say = (t) => { status.textContent = t; };

  const body = [];
  for (const [g, gname] of Object.entries(info.groups)) {
    body.push(el("tr", { class: "score-group" }, el("th", { colspan: "4", scope: "colgroup", text: gname })));
    for (const [k, i] of Object.entries(info.weights)) {
      if (i.group !== g) continue;
      const inp = el("input", { type: "number", class: "score-input", id: `w-${k}`, "aria-label": `${i.label} weight`, value: String(current[k]), min: String(i.min), max: String(i.max), step: String(i.step), "data-weight": k });
      inp.addEventListener("input", () => { say("Unsaved changes."); inp.classList.toggle("changed", Number(inp.value) !== defs[k]); });
      inp.classList.toggle("changed", current[k] !== defs[k]);
      inputs.set(k, inp);
      body.push(el("tr", { "data-weight": k },
        el("th", { scope: "row", text: i.label }), el("td", {}, inp), el("td", { class: "num", text: String(defs[k]) }), el("td", { class: "score-explain", text: i.explain })));
    }
  }

  const collect = () => Object.fromEntries([...inputs].map(([k, inp]) => [k, inp.value.trim() === "" ? NaN : Number(inp.value)]));
  const save = el("button", { type: "button", class: "btn primary", id: "score-save", text: "Save weights" });
  const reset = el("button", { type: "button", class: "btn", id: "score-reset", text: "Reset to defaults" });
  save.addEventListener("click", async () => {
    const values = collect();
    const err = checkWeights(values, info);
    if (err) return say(err);
    const r = await saveWeights(values);
    say(r.ok ? "Saved. The Lineups tab uses these values the next time it builds lineups." : `Not saved: ${refuseSave(r.status, r.error, r.headers)}.`);
  });
  reset.addEventListener("click", async () => {
    const r = await saveWeights({ ...defs });
    if (!r.ok) return say(`Not reset: ${refuseSave(r.status, r.error, r.headers)}.`);
    for (const [k, inp] of inputs) { inp.value = String(defs[k]); inp.classList.remove("changed"); }
    say("Reset to the default weights and saved.");
  });

  const weightsView = el("div", { class: "score-wrap" },
    saved ? null : el("p", { class: "small" }, badge("defaults", "mute"), " No saved weights yet; these are the defaults. Save creates web/ref/lineups/weights.json."),
    el("p", { class: "small", text: "A lineup's score adds up these factors. A bigger number makes that factor count for more; a negative number takes points off. These are design choices, not game facts. Hard rules (five trusts, learned trusts only, one trust per character, at most one Unity Concord trust) are filters, not weights, and can't be changed here." }),
    el("div", { class: "score-scroll" }, el("table", { class: "data score-table" },
      el("thead", {}, el("tr", {}, el("th", { text: "Factor" }), el("th", { text: "Weight" }), el("th", { class: "num", text: "Default" }), el("th", { text: "What it does" }))),
      el("tbody", {}, body))),
    el("div", { class: "btn-row" }, save, reset, status));

  const fmt = (o) => Object.entries(o || {}).filter(([, v]) => v).map(([k, v]) => `${words(k)} ${v}`).join(", ") || "—";
  const sits = spec.situations.situations;
  const pull = spec.factors.aoe_pull.pull_risk.levels;
  const sitView = el("div", { class: "score-wrap" },
    el("p", { class: "small", text: "What each situation asks for. The trait and need numbers feed the factors above; they come from the lineup data files and are read-only here. Pull risk is the open-field AoE pull risk (community practice); the farming mode on the Lineups tab changes it only where it is set." }),
    el("div", { class: "score-scroll" }, el("table", { class: "data" },
      el("thead", {}, el("tr", {}, ["Situation", "Traits it wants", "Needs", "Pull risk", "Status"].map((t) => el("th", { text: t })))),
      el("tbody", {}, sits.map((s) => el("tr", { "data-situation": s.id },
        el("th", { scope: "row", text: s.name }), el("td", { text: fmt(s.traits_that_matter) }), el("td", { text: fmt(s.need_weights) }),
        el("td", { class: "num", text: Object.prototype.hasOwnProperty.call(pull, s.id) ? String(pull[s.id]) : "—" }),
        el("td", {}, s.confirmed === false ? badge("unconfirmed", "warn") : badge("confirmed", "ok"))))))));

  const tabs = makeTabs({ page: "scoring", charKey: char.key, label: "Scoring", tabs: [
    { key: "weights", label: "Weights", build: () => weightsView },
    { key: "situations", label: "Situations", count: sits.length, build: () => sitView },
  ] });
  mountTabs(main, tabs);
}, { autoRefresh: false });   // edits to the weights are unsaved until Save: never reload the page under them
