// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Trusts > "Lineups" tab: pick a main job and a situation, get three five-trust lineups built only from trusts this character
// has learned, each pick with a one-line reason, a 6-axis radar chart (Base + optional Ascension/Celestite + optional script overlay),
// Synergy badge, Windower script comparison picker, and a Windower exec script to copy or save.
import { el, callout } from "../ui.js";
import { captureFocus, restoreFocus } from "../lib/uistate.js";
import { buildLineups, scriptFilename, execScript, playerFromStatus, refreshLearnLevel, explainLineup, swapOptions, scoreDelta, isLegal, fmt } from "../lib/lineups.js";
import { loadSpec, loadEffectiveWeights } from "../lib/lineup-data.js";
import { scoreLineupRadar, parseTrustScript, scriptCharacterKey } from "../lib/lineup-radar.js";
import { renderLineupRadar } from "../lib/radar-svg.js";
import { createCustomLineupBuilder } from "./trust-builder.js";

const lsKey = (charKey, what) => `ffxi.lineups.${charKey || "-"}.${what}`;
const readLS = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } };
const writeLS = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* storage off */ } };

export function lineupTabs({ rows, char, data, api = {} }) {
  const get = typeof rows === "function" ? rows : () => rows;
  return [{ key: "lineups", label: "Lineups", build: () => buildView({ rows: get, char, data, api }) }];
}

function buildView({ rows, char, data, api }) {
  const host = el("div", { class: "lineups" });
  host.append(el("p", { class: "empty", text: "Loading…" }));
  init(host, { rows, char, data, api }).catch((e) => {
    console.error(e);
    host.replaceChildren(callout("warn", "Could not draw the lineups.", String((e && e.message) || e)));
  });
  return host;
}

async function characterStatus(data, char) {
  try {
    const st = await data.section("status");
    if (st?.data?.mainJob?.abbr) return st.data;
  } catch (e) { /* fall back to the character index */ }
  return char?.mainJob?.abbr ? { mainJob: char.mainJob, subJob: char.subJob || null } : null;
}

async function loadAscensionSections(data) {
  const [aepSec, celSec] = await Promise.all([
    data.section("alter_ego_points").catch(() => ({ data: null })),
    data.section("celestite").catch(() => ({ data: null })),
  ]);
  return { aepDoc: aepSec?.data || null, celestiteDoc: celSec?.data || null };
}

const words = (id) => String(id).replace(/_/g, " ");

export function prettyDriver(d, spec) {
  const SY = spec.synergy;
  const find = (id) => [...SY.pairs, ...SY.tag_pairs, ...SY.job_synergies].find((p) => p.id === id);
  const m = /^(anti-synergy|job synergy|synergy): (.+)$/.exec(d);
  if (m) {
    const p = find(m[2]);
    const kind = m[1] === "job synergy" ? "reacts to your job" : m[1];
    const label = p ? `${kind}: ${words(p.id)}` : d;
    return { text: label + (p && p.basis === "community_practice" ? " (community practice)" : ""), title: p ? p.effect : "" };
  }
  if (d.startsWith("covers ")) return { text: words(d), title: "Fills a need your own job does not cover" };
  if (d.startsWith("refresh coverage ")) return { text: d, title: "MP users this trust's Refresh, Ballad, Evoker's Roll or Devotion reaches (documented per job; conditional and emergency support count at a share)" };
  if (d === "AoE pull risk") return { text: d, title: "Documented AoE attacks can pull nearby monsters in this open-field situation" };
  if (d === "AoE helps mass farming") return { text: d, title: "Mass farming: documented AoE attacks count as a plus" };
  if (d === "AoE-fragile (documented)") return { text: "AoE-fragile", title: "Documented as fragile to enemy AoE (BG-Wiki)" };
  if (d.startsWith("innate DT-")) return { text: d.replace("innate DT", "innate damage taken "), title: "Documented innate damage-taken reduction while tanking" };
  const tag = spec.tags.tags[d];
  return { text: words(d), title: tag ? tag.definition : "" };
}

const playerSig = (st) => JSON.stringify(st ? [st.mainJob?.abbr, st.mainJob?.level, st.subJob?.abbr, st.subJob?.level, st.jobLevels ?? null] : null);

function synergyBadgeEl(synergy, qualitativeBadges = []) {
  const cls = synergy.antiPairs.length ? "lr-synergy-badge is-warn" : (synergy.totalPositive > 0 ? "lr-synergy-badge is-good" : "lr-synergy-badge");
  const row = el("div", { class: "lr-badge-row" },
    el("span", { class: cls, title: synergy.title, text: synergy.label }),
    ...qualitativeBadges.map((q) => el("span", { class: "lr-qual-badge", title: "Qualitative Celestite effect (no confirmed numeric BG-Wiki value)", text: q }))
  );
  return row;
}

async function init(host, { rows, char, data, api = {} }) {
  let spec;
  try { spec = await loadSpec(); } catch (e) {
    host.replaceChildren(callout("info", "Lineup data is not installed yet.", `Missing: ${(e.missing || [String(e.message || e)]).join(", ")} (web/ref/lineups/ holds the job, situation and trust data this tab reads).`));
    return;
  }
  let learnedRows, learned, pool;
  const computePool = () => {
    learnedRows = rows().filter((r) => r.learned);
    learned = new Set(learnedRows.flatMap((r) => [r.id, r.name]));
    pool = spec.features.records.filter((r) => learned.has(r.id) || learned.has(r.name));
  };
  computePool();
  const featuresByLower = new Map(spec.features.records.map((r) => [String(r.name).toLowerCase(), r]));
  const jobs = spec.jobs.jobs;
  const sits = spec.situations.situations;
  let [status, ascDocs] = await Promise.all([characterStatus(data, char), loadAscensionSections(data)]);
  let { aepDoc, celestiteDoc } = ascDocs;

  const main = status?.mainJob?.abbr || null;
  const FM = spec.defaults.farming_modes;
  const state = {
    job: jobs.some((j) => j.job === main) ? main : jobs[0].job,
    sit: sits[0].id,
    unity: true,
    mode: FM.default,
    showAsc: true,
    overlayScript: false,
  };
  const storedMode = readLS(lsKey(char?.key, "mode"), "");
  if (Object.prototype.hasOwnProperty.call(FM.modes, storedMode)) state.mode = storedMode;
  const storedSit = readLS(lsKey(char?.key, "situation"), "");
  if (sits.some((s) => s.id === storedSit)) state.sit = storedSit;
  state.unity = readLS(lsKey(char?.key, "unity"), "1") !== "0";
  let excluded = new Set();
  try { excluded = new Set(JSON.parse(readLS(lsKey(char?.key, "exclude"), "[]")).filter((n) => pool.some((r) => r.name === n))); } catch (e) { /* ignore */ }

  const jobSel = el("select", { id: "lineup-job", "aria-label": "Your main job" }, jobs.map((j) => el("option", { value: j.job, text: `${j.job} — ${j.name}` })));
  const cats = [...new Set(sits.map((s) => s.category))];
  const sitSel = el("select", { id: "lineup-situation", "aria-label": "Situation" },
    cats.map((c) => el("optgroup", { label: words(c) }, sits.filter((s) => s.category === c).map((s) => el("option", { value: s.id, text: s.name })))));
  const unityBox = el("input", { type: "checkbox", id: "lineup-unity" });
  unityBox.checked = state.unity;
  jobSel.value = state.job;
  sitSel.value = state.sit;
  const unityLabel = el("label", { title: "Unity Concord trusts can disappear when your accolades lapse. A lineup holds at most one of them either way." }, unityBox, "Allow Unity Concord trusts");
  const modeSel = el("select", { id: "lineup-mode", "aria-label": "Farming mode" }, Object.entries(FM.modes).map(([k, m]) => el("option", { value: k, text: m.label, title: m.explain })));
  modeSel.value = state.mode;
  const modeLabel = el("label", {}, "Farming mode", modeSel);

  // v1.3.0: Radar layer toggles + shared legend
  const ascProbe = scoreLineupRadar([], { aepDoc, celestiteDoc }).ascension;
  const ascBox = el("input", { type: "checkbox", id: "lineup-show-asc" });
  ascBox.checked = ascProbe.available;
  ascBox.disabled = !ascProbe.available;
  state.showAsc = ascProbe.available;
  const ascLabel = el("label", {
    class: "lr-toggle-lbl",
    title: ascProbe.available
      ? "Overlay relative Trust Ascension (Alter Ego Points) and Celestite progress on the 6-axis radar charts"
      : "Alter Ego Points and Celestite are not captured or unlocked for this character",
  }, ascBox, "Show Ascension / Celestite layer");

  const overlayBox = el("input", { type: "checkbox", id: "lineup-overlay-script", disabled: true });
  const overlayLabel = el("label", {
    class: "lr-toggle-lbl",
    title: "Draw the selected Windower script's base radar polygon as a dashed outline on top of every lineup card",
  }, overlayBox, "Overlay script on lineups");

  const radarLegend = el("div", { class: "lr-legend small" },
    el("span", { class: "lr-leg-item" }, el("span", { class: "lr-swatch lr-swatch-base" }), "Base lineup"),
    el("span", { class: "lr-leg-item" }, el("span", { class: "lr-swatch lr-swatch-asc" }), "Ascension / Celestite"),
    el("span", { class: "lr-leg-item" }, el("span", { class: "lr-swatch lr-swatch-overlay" }), "Script overlay")
  );
  const radarBar = el("div", { class: "lr-controls-bar" }, ascLabel, overlayLabel, radarLegend);

  // v1.3.0: Windower script folder picker + Compare script controls
  const dirInput = el("input", {
    type: "text",
    id: "scripts-dir-input",
    class: "scripts-dir-input",
    placeholder: "e.g. Windower4\\scripts",
    "aria-label": "Windower scripts folder",
  });
  const dirSaveBtn = el("button", { type: "button", id: "scripts-dir-save", class: "btn", text: "Save folder" });
  const dirStatus = el("span", { id: "scripts-dir-status", class: "small scripts-status", role: "status", "aria-live": "polite" });
  const scriptSel = el("select", { id: "scripts-file-select", class: "scripts-file-select", "aria-label": "Compare Windower trust script", disabled: true },
    el("option", { value: "", text: "Select a script to compare…" }));
  const ignoredNote = el("span", { id: "scripts-ignored-note", class: "small scripts-ignored", hidden: true });
  const scriptsBar = el("div", { class: "scripts-bar" },
    el("div", { class: "scripts-bar-row" },
      el("label", { class: "scripts-dir-lbl", for: "scripts-dir-input", text: "Windower scripts folder" }),
      dirInput,
      dirSaveBtn,
      dirStatus
    ),
    el("div", { class: "scripts-bar-row" },
      el("label", { class: "scripts-sel-lbl", for: "scripts-file-select", text: "Compare script" }),
      scriptSel,
      ignoredNote
    )
  );
  const compareHost = el("div", { id: "compare-script-host", class: "compare-script-host", hidden: true });

  const levelNote = el("p", { class: "small lineup-levels", role: "status" });
  const exBoxes = new Map();
  const exList = el("div", { class: "lineup-exlist" });
  const fillExList = () => {
    exBoxes.clear();
    exList.replaceChildren(...pool.slice().sort((a, b) => a.name.localeCompare(b.name)).map((r) => {
      const cb = el("input", { type: "checkbox", "data-trust": r.name });
      cb.checked = excluded.has(r.name);
      exBoxes.set(r.name, cb);
      return el("label", { class: "lineup-ex" }, cb, r.name);
    }));
  };
  fillExList();
  const exCount = el("span", { class: "small" });
  const exDetails = el("details", { class: "lineup-exclude" }, el("summary", {}, "Trusts not available right now ", exCount), el("p", { class: "small", text: "Tick any trust you can't call at the moment; lineups skip them. In Odyssey Sheol Gaol, tick the trusts already used in your current run." }), exList);
  const caveats = el("div", { class: "lineup-caveats" });
  const note = el("p", { class: "small lineup-reason", role: "status" });
  const out = el("div", { class: "lineup-grid" });

  const foot = el("p", { class: "small lineup-foot" });
  const footText = () => { foot.textContent = `Dismiss your current trusts first (/refa all), then run the script; it doesn't dismiss. ${learnedRows.length} learned trusts; scored with the weights on the Scoring page. Swap any pick for another learned trust of the same kind (tank, healer, support, damage). Sources: BG-Wiki and FFXIclopedia, Category:Trust.`; };
  footText();
  let builder = null;
  const builderHost = el("div", { class: "cb-mount" });

  host.replaceChildren(
    el("div", { class: "toolbar" }, el("label", {}, "Main job", jobSel), el("label", {}, "Situation", sitSel), modeLabel, unityLabel, exDetails),
    radarBar,
    scriptsBar,
    compareHost,
    caveats, levelNote, note, out,
    builderHost,
    foot,
    el("details", { class: "lineup-howto small" }, el("summary", {}, "How Refresh and the farming mode count"),
      el("p", { text: "Refresh: each trust's Refresh, Ballad, Evoker's Roll or Devotion counts only for the jobs its wiki entry names. Your own Refresh comes first: from your main job it counts in full once your level reaches the level the job learns Refresh (BG-Wiki: Red Mage 41, Rune Fencer 62); from your support job it counts at the share set on the Scoring page once the support job level reaches it. The more your own Refresh covers, the less a trust's Refresh for you is worth. Levels come from your character data." }),
      el("p", { text: "Ulmia sings Ballad for you at about 50% MP: that is a player observation (she sings later than the 75% the wikis give), not a documented value." }),
      el("p", { text: "Farming mode works in open-field situations only. Mass farming turns the AoE pull-risk penalty into a bonus; linking camps and dungeons make it stronger. In battlefields and other closed content the situation's own setting is used." })));

  let seq = 0;
  let lastCtx = null;
  let lastPlayer = null;
  const swaps = new Map();
  let cardControllers = [];
  let selectedScript = null; // { name, text, trusts, radarResult }

  const activeOverlay = () => (state.overlayScript && selectedScript?.radarResult ? selectedScript.radarResult.base : null);
  const activeOverlayLabel = () => (selectedScript?.name || "Selected script");

  function redrawAllRadars() {
    for (const ctrl of cardControllers) ctrl.redrawRadar();
    if (selectedScript) renderCompareCard();
  }

  function renderCompareCard() {
    if (!selectedScript) {
      compareHost.hidden = true;
      compareHost.replaceChildren();
      overlayBox.disabled = true;
      overlayBox.checked = false;
      state.overlayScript = false;
      return;
    }
    const job = jobs.find((j) => j.job === state.job) || null;
    const parsed = parseTrustScript(selectedScript.text);
    const matched = [];
    const unrecognized = [];
    const unlearned = [];
    for (const rawName of parsed.trusts) {
      const rec = featuresByLower.get(rawName.toLowerCase()) || null;
      if (!rec) {
        unrecognized.push(rawName);
      } else {
        matched.push(rec);
        if (!learned.has(rec.id) && !learned.has(rec.name)) unlearned.push(rec.name);
      }
    }
    const radarRes = scoreLineupRadar(matched, {
      jobProfile: job,
      jobCode: state.job,
      player: lastPlayer,
      synergySpec: spec.synergy,
      factors: spec.factors,
      aepDoc,
      celestiteDoc,
    });
    selectedScript.radarResult = radarRes;
    overlayBox.disabled = matched.length === 0;

    let scoreText = "";
    let countNote = "";
    if (lastCtx && matched.length === 5 && isLegal(matched) && matched.every((r) => lastCtx.byname.has(r.name))) {
      const explained = explainLineup(lastCtx, matched.map((r) => r.name));
      scoreText = `score ${explained.score}`;
    } else if (matched.length === 5 && unlearned.length > 0) {
      countNote = "Contains unlearned trust(s); radar shown from reference traits (full lineup score requires learned trusts).";
    } else if (matched.length !== 5) {
      countNote = `${matched.length} recognized trust${matched.length === 1 ? "" : "s"} in script (5 needed for full lineup score).`;
    } else {
      countNote = "Contains duplicate character or multiple Unity Concord trusts (illegal lineup).";
    }

    const warnings = [
      ...unrecognized.map((u) => el("span", { class: "scripts-warn-chip is-err", text: `Unrecognized: ${u}` })),
      ...unlearned.map((u) => el("span", { class: "scripts-warn-chip is-warn", text: `Unlearned: ${u}` })),
    ];

    const clearBtn = el("button", { type: "button", class: "btn", text: "Clear" });
    const loadCmpBtn = el("button", { type: "button", class: "btn", "data-act": "load-builder", text: "Load in builder" });
    loadCmpBtn.addEventListener("click", () => {
      if (builder) builder.loadFromLineup({ name: selectedScript.name.replace(/\.txt$/i, ""), job: state.job, trusts: parsed.trusts });
    });
    clearBtn.addEventListener("click", () => {
      scriptSel.value = "";
      selectedScript = null;
      renderCompareCard();
      redrawAllRadars();
    });

    const cardEl = el("article", { class: "lineup-card lineup-compare-card", "data-compare-script": selectedScript.name },
      el("div", { class: "lineup-head" },
        el("h4", {}, `Compare script: ${selectedScript.name} `, scoreText ? el("span", { class: "small lineup-score", text: scoreText }) : null),
        el("div", { class: "btn-row" }, loadCmpBtn, clearBtn)
      ),
      warnings.length ? el("div", { class: "scripts-warn-row" }, ...warnings) : null,
      countNote ? el("p", { class: "small lineup-warn", text: countNote }) : null,
      el("div", { class: "compare-card-body" },
        el("div", { class: "compare-card-radar" },
          synergyBadgeEl(radarRes.synergy, radarRes.ascension.qualitativeBadges),
          renderLineupRadar(radarRes, {
            showAscension: state.showAsc,
            overlayScores: null,
            title: `6-axis radar chart for Windower script ${selectedScript.name}`,
          })
        ),
        el("div", { class: "compare-card-list" },
          el("ol", { class: "lineup-members" },
            parsed.trusts.length
              ? parsed.trusts.map((rawName) => {
                  const rec = featuresByLower.get(rawName.toLowerCase());
                  if (!rec) {
                    return el("li", { class: "role-unknown" },
                      el("span", { class: "lm-name", text: rawName }),
                      el("span", { class: "lm-role", text: " unrecognized" })
                    );
                  }
                  const isUnl = !learned.has(rec.id) && !learned.has(rec.name);
                  return el("li", { class: `role-${String(rec.role).toLowerCase().replace(/[^a-z]+/g, "-")}`, "data-trust": rec.name },
                    el("span", { class: "lm-name", text: rec.name }),
                    el("span", { class: "lm-role", text: ` ${rec.role} ${rec.mainJob}/${rec.subJob}${isUnl ? " · unlearned" : ""}` })
                  );
                })
              : [el("li", { class: "small", text: "No input /ma Trust lines found in this script." })]
          )
        )
      )
    );
    compareHost.hidden = false;
    compareHost.replaceChildren(cardEl);
  }

  // v1.3.1: only this character's trust scripts (<character>-<job>-<situation>[-n].txt, any of the 22 jobs).
  const scriptChar = scriptCharacterKey(char?.name || char?.key);
  const scriptsQuery = scriptChar ? `?character=${encodeURIComponent(scriptChar)}` : "";

  function applyScriptsList(doc) {
    dirInput.value = doc.scripts_dir || "";
    const files = Array.isArray(doc.files) ? doc.files : [];
    if (builder) builder.setScriptsList(files);
    const prev = scriptSel.value;
    scriptSel.replaceChildren(
      el("option", { value: "", text: files.length ? "Select a script to compare…" : "No matching scripts found" }),
      ...files.map((f) => el("option", {
        value: f.name,
        text: `${f.name} (${f.job} · ${f.situation}${f.index > 1 ? " #" + f.index : ""})`,
      }))
    );
    scriptSel.disabled = files.length === 0;
    const ign = Number(doc.ignored_count) || 0;
    if (ign > 0) {
      ignoredNote.textContent = `${ign} ${ign === 1 ? "file" : "files"} ignored (not a trust script for this character)`;
      ignoredNote.hidden = false;
    } else {
      ignoredNote.textContent = "";
      ignoredNote.hidden = true;
    }
    if (prev && files.some((f) => f.name === prev)) scriptSel.value = prev;
    // A previously compared script that is no longer listed (e.g. another character's) is dropped.
    if (selectedScript && !files.some((f) => f.name === selectedScript.name)) {
      selectedScript = null;
      renderCompareCard();
      redrawAllRadars();
    }
  }

  async function loadScriptsConfig() {
    try {
      const res = await fetch(`/api/scripts/list${scriptsQuery}`, { cache: "no-store", headers: { Accept: "application/json" } });
      if (!res.ok) return;
      const doc = await res.json();
      applyScriptsList(doc);
    } catch (e) { /* offline / unavailable */ }
  }

  builder = createCustomLineupBuilder({
    char,
    spec,
    getPool: () => pool,
    getFeaturesByLower: () => featuresByLower,
    getAscDocs: () => ({ aepDoc, celestiteDoc }),
    getPlayer: () => lastPlayer,
    getShowAsc: () => state.showAsc,
    onToggleAsc: (on) => {
      state.showAsc = Boolean(on);
      ascBox.checked = state.showAsc;
      redrawAllRadars();
    },
    onScriptSaved: async (savedName) => {
      await loadScriptsConfig();
      if (savedName && [...scriptSel.options].some((o) => o.value === savedName)) {
        scriptSel.value = savedName;
        scriptSel.dispatchEvent(new Event("change"));
      }
    },
  });
  builderHost.replaceChildren(builder.element);

  dirSaveBtn.addEventListener("click", async () => {
    dirStatus.textContent = "Saving…";
    try {
      const res = await fetch(`/api/scripts/config${scriptsQuery}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json", "X-FFXI-Site": "1" },
        body: JSON.stringify({ scripts_dir: dirInput.value.trim() }),
      });
      const doc = await res.json().catch(() => ({}));
      if (!res.ok) {
        dirStatus.textContent = doc.error ? `Error: ${doc.error}` : `Failed (HTTP ${res.status})`;
        return;
      }
      applyScriptsList(doc);
      dirStatus.textContent = doc.scripts_dir ? `Saved (${doc.files.length} scripts).` : "Cleared.";
      selectedScript = null;
      renderCompareCard();
      redrawAllRadars();
    } catch (e) {
      dirStatus.textContent = "Could not save folder.";
    }
  });

  scriptSel.addEventListener("change", async () => {
    const name = scriptSel.value;
    if (!name) {
      selectedScript = null;
      renderCompareCard();
      redrawAllRadars();
      return;
    }
    try {
      const res = await fetch(`/api/scripts/file?name=${encodeURIComponent(name)}${scriptChar ? `&character=${encodeURIComponent(scriptChar)}` : ""}`, { cache: "no-store", headers: { Accept: "application/json" } });
      const doc = await res.json().catch(() => ({}));
      if (!res.ok) {
        dirStatus.textContent = doc.error ? `Error: ${doc.error}` : `Could not read ${name}`;
        return;
      }
      selectedScript = { name: doc.name, text: doc.text, radarResult: null };
      renderCompareCard();
      redrawAllRadars();
    } catch (e) {
      dirStatus.textContent = `Could not read ${name}.`;
    }
  });

  ascBox.addEventListener("change", () => {
    state.showAsc = ascBox.checked;
    redrawAllRadars();
    if (builder) builder.setShowAsc(state.showAsc);
  });

  overlayBox.addEventListener("change", () => {
    state.overlayScript = overlayBox.checked;
    redrawAllRadars();
  });

  async function draw({ keep = false } = {}) {
    if (!keep) swaps.clear();
    state.job = jobSel.value; state.sit = sitSel.value; state.unity = unityBox.checked; state.mode = modeSel.value;
    writeLS(lsKey(char?.key, "mode"), state.mode);
    excluded = new Set([...exBoxes].filter(([, cb]) => cb.checked).map(([n]) => n));
    writeLS(lsKey(char?.key, "situation"), state.sit);
    writeLS(lsKey(char?.key, "unity"), state.unity ? "1" : "0");
    writeLS(lsKey(char?.key, "exclude"), JSON.stringify([...excluded]));
    exCount.textContent = excluded.size ? `(${excluded.size} left out)` : "";
    const sit = sits.find((s) => s.id === state.sit);
    const job = jobs.find((j) => j.job === state.job);
    const banned = !!sit.constraints?.ban_unity_concord;
    unityBox.disabled = banned;
    unityLabel.title = banned ? `${sit.name} does not allow Unity Concord trusts (BG-Wiki), so none are used here.` : unityLabel.title;
    const mine = ++seq;
    if (!keep) out.replaceChildren(el("p", { class: "empty", text: "Building lineups…" }));
    let eff;
    try { eff = await loadEffectiveWeights(spec.defaults); } catch (e) { note.textContent = "Could not read the scoring weights."; return; }
    if (mine !== seq) return;
    await new Promise((r) => setTimeout(r, 0));
    const skip = new Set(excluded);
    if (!state.unity) for (const r of pool) if (r.unity_concord) skip.add(r.name);
    const player = status ? playerFromStatus(status, state.job, spec.factors) : null;
    const res = buildLineups(spec, state.job, state.sit, { exclude: [...skip], weights: eff.weights, learned, player, mode: state.mode });
    if (mine !== seq) return;
    lastCtx = res.c;
    lastPlayer = player;
    drawLevels(res.c, player);
    modeSel.disabled = !res.c.openField;
    modeLabel.title = res.c.openField ? (FM.modes[state.mode].explain || "") : `${sit.name} is not an open-field situation, so the farming mode does not change its scores.`;
    note.textContent = eff.saved ? "Using your saved weights." : "";
    note.hidden = !note.textContent;
    drawCaveats(sit, job);
    const lineups = res.lineups;
    const panel = host.closest(".tabpanel");
    const top = panel ? panel.scrollTop : 0;
    const focus = keep ? captureFocus(host) : null;
    cardControllers = [];
    if (selectedScript) renderCompareCard();
    out.replaceChildren(...(lineups.length
      ? lineups.map((l, i) => card(l, i + 1, res.c, job, player, keep))
      : [el("p", { class: "empty", text: "Not enough learned trusts left to fill five legal slots for this job and situation." })]));
    if (builder) {
      builder.setGeneratedLineups(lineups.map((l, i) => ({
        label: `Lineup ${i + 1} (${state.job} · ${sit.name})`,
        job: state.job.toLowerCase(),
        trusts: l.picks.map((p) => p.trust),
      })));
    }
    if (keep) { if (panel) panel.scrollTop = top; restoreFocus(focus, host); }
  }

  api.refresh = async ({ trustsMoved = false, statusChanged = false } = {}) => {
    let moved = false;
    if (statusChanged) {
      const st = await characterStatus(data, char);
      if (playerSig(st) !== playerSig(status)) { status = st; moved = true; }
    }
    if (trustsMoved) {
      const before = pool.map((r) => r.name).join("|");
      computePool();
      if (pool.map((r) => r.name).join("|") !== before) {
        excluded = new Set([...excluded].filter((n) => pool.some((r) => r.name === n)));
        fillExList();
        footText();
        moved = true;
      }
    }
    if (!moved) return false;
    await draw({ keep: true });
    if (builder) builder.refreshPool();
    return true;
  };

  function drawLevels(c, player) {
    const jobName = c.job.job;
    const parts = [];
    if (!player) parts.push(`No job levels in the character data; ${jobName} is scored at its Lv99 job profile (assumed).`);
    else {
      const sb = player.sub;
      const subTxt = !sb ? "" : sb.basis === "capped"
        ? ` / ${sb.job}${sb.level} (your ${sb.job}${sb.own_level} capped at half of ${jobName}${player.main_level}, BG-Wiki Support Job)`
        : sb.basis === "captured_uncapped" ? ` / ${sb.job}${sb.level} (your captured support level, used as is)` : ` / ${sb.job}${sb.level}`;
      if (player.main_level === null) parts.push(`${jobName} level unknown: no ${jobName} level in your character data, so the Lv99 job profile is assumed${subTxt ? `; support job${subTxt.slice(2)}` : ""}.`);
      else if (player.main_level === 0) parts.push(`${jobName} is not unlocked (level 0 in your character data). Lineups are shown for reference only.`);
      else parts.push(`Scored for ${jobName}${player.main_level}${subTxt}.`);
    }
    const lv = refreshLearnLevel(c.P, jobName);
    if (c.ownRefreshFrom === "main") parts.push(`Your own Refresh counts in full (${jobName} learns it at ${lv}, BG-Wiki).`);
    else if (c.ownRefreshFrom === "profile") parts.push(`Your own Refresh counts in full (job profile, Lv99 assumed).`);
    else if (c.ownRefreshFrom === "sub") parts.push(`Your own Refresh comes from your support job (${player.sub.job} learns it at ${refreshLearnLevel(c.P, player.sub.job)}, BG-Wiki) and counts at ${fmt(c.ownRefresh)}.`);
    else if (c.mpUser) parts.push(lv !== null ? `Your own Refresh does not count yet (${jobName} learns it at ${lv}, BG-Wiki).` : `No Refresh of your own; trusts that refresh you count in full.`);
    levelNote.textContent = parts.join(" ");
  }

  function drawCaveats(sit, job) {
    const items = [];
    if (sit.confirmed === false) items.push(["Unconfirmed situation", sit.unconfirmed_note || `${sit.name} is not confirmed from the sources.`]);
    for (const n of sit.notes || []) items.push(["Note", n]);
    for (const n of job.unconfirmed_or_unmodeled || []) items.push([`${job.job}`, n]);
    const tp = Object.values(sit.threat_profile || {});
    const cp = tp.filter((x) => x.basis === "community_practice").length;
    if (cp) items.push(["Threat profile", `${cp} of ${tp.length} levels for this content are community practice, not quoted from a wiki.`]);
    caveats.replaceChildren(...(items.length ? [el("ul", { class: "lineup-cav" }, items.map(([k, v]) => el("li", {}, el("strong", { text: k + ": " }), v)))] : []));
    caveats.hidden = !items.length;
  }

  function card(l, n, c, jobProfile, player, keep = false) {
    const host = el("article", { class: "lineup-card", "data-lineup": String(n) });
    const sitName = sits.find((s) => s.id === state.sit).name;
    const fname = scriptFilename(char?.name || char?.key, state.job, sitName, n);
    const status = el("span", { class: "small lineup-status", role: "status", "aria-live": "polite" });
    let cur = l;
    let script = execScript(l.picks.map((p) => p.trust));
    const copyBtn = el("button", { type: "button", class: "btn", "data-act": "copy", text: "Copy" });
    const saveBtn = el("button", { type: "button", class: "btn primary", "data-act": "save", text: "Save…" });
    const loadBtn = el("button", { type: "button", class: "btn", "data-act": "load-builder", text: "Edit in builder" });
    loadBtn.addEventListener("click", () => {
      if (builder) builder.loadFromLineup({ name: `${sitName} ${n}`, job: state.job, trusts: cur.picks.map((p) => p.trust) });
    });
    copyBtn.addEventListener("click", async () => { status.textContent = (await copyText(script)) ? "Copied." : "Copy failed; select the script and copy it."; });
    saveBtn.addEventListener("click", async () => { status.textContent = await saveText(fname, script); });
    const outSel = el("select", { class: "lineup-swap-out", "aria-label": `Lineup ${n}: trust to swap out` });
    const inSel = el("select", { class: "lineup-swap-in", "aria-label": `Lineup ${n}: trust to swap in` });
    const undoBtn = el("button", { type: "button", class: "btn", "data-act": "undo", text: "Undo swaps", hidden: true });
    const change = el("p", { class: "small lineup-change", role: "status", "aria-live": "polite" });
    const radarBox = el("div", { class: "lineup-radar-box" });

    const drawCardRadar = () => {
      const recs = cur.picks.map((p) => c.byname.get(p.trust)).filter(Boolean);
      const radarRes = scoreLineupRadar(recs, {
        jobProfile,
        jobCode: state.job,
        player,
        synergySpec: spec.synergy,
        factors: spec.factors,
        aepDoc,
        celestiteDoc,
      });
      radarBox.replaceChildren(
        synergyBadgeEl(radarRes.synergy, radarRes.ascension.qualitativeBadges),
        renderLineupRadar(radarRes, {
          showAscension: state.showAsc,
          overlayScores: activeOverlay(),
          overlayLabel: activeOverlayLabel(),
          title: `Lineup ${n} 6-axis radar chart`,
        })
      );
    };
    cardControllers.push({ redrawRadar: drawCardRadar });

    const fillIn = () => {
      const names = cur.picks.map((p) => p.trust);
      const opts = swapOptions(c, names, outSel.value);
      const mark = (x) => (excluded.has(x) ? " (marked not available)" : c.byname.get(x).unity_concord && !state.unity ? " (Unity Concord)" : "");
      inSel.replaceChildren(el("option", { value: "", text: opts.length ? "swap in…" : "no other learned trust of this kind" }), ...opts.map((x) => el("option", { value: x, text: x + mark(x) })));
      inSel.disabled = !opts.length;
    };
    outSel.addEventListener("change", fillIn);
    inSel.addEventListener("change", () => {
      if (!inSel.value) return;
      const outName = outSel.value, inName = inSel.value;
      const names = cur.picks.map((p) => (p.trust === outName ? inName : p.trust));
      const before = cur;
      cur = explainLineup(c, names);
      const d = scoreDelta(l, cur);
      const step = scoreDelta(before, cur);
      const why = (pk) => (pk && pk.drivers.length ? pk.drivers.map((x) => prettyDriver(x, spec).text).join(", ") : "no extra drivers");
      const partTxt = (o) => Object.entries(o).map(([k, v]) => `${words(k)} ${v > 0 ? "+" : ""}${v}`).join(", ") || "no part changed";
      const sign = (v) => `${v > 0 ? "+" : ""}${v}`;
      const changed = names.filter((x) => !l.picks.some((p) => p.trust === x)).length;
      change.textContent = `${inName} in for ${outName}: ${sign(step.total)} (${partTxt(step.parts)}). ${inName}: ${why(cur.picks.find((p) => p.trust === inName))}. ${outName} had: ${why(before.picks.find((p) => p.trust === outName))}.`
        + (changed > 1 ? ` ${changed} swaps against the suggested lineup: ${sign(d.total)}.` : "");
      swaps.set(n, { base: l.picks.map((p) => p.trust).join("|"), names });
      render(inName);
    });
    undoBtn.addEventListener("click", () => { cur = l; swaps.delete(n); change.textContent = "Back to the suggested lineup."; render(null); });
    const base = l.picks.map((p) => p.trust).join("|");
    const kept = keep ? swaps.get(n) : null;
    if (kept && kept.base === base && kept.names.every((x) => c.byname.has(x) && !excluded.has(x))) {
      cur = explainLineup(c, kept.names);
      change.textContent = "Your swaps are kept; the lineup was rescored with the new character data.";
    } else swaps.delete(n);

    function render(keepOut) {
      const names = cur.picks.map((p) => p.trust);
      script = execScript(names);
      const swapped = names.join("\u0000") !== l.picks.map((p) => p.trust).join("\u0000");
      undoBtn.hidden = !swapped;
      outSel.replaceChildren(...cur.picks.map((p) => el("option", { value: p.trust, text: p.trust })));
      if (keepOut && names.includes(keepOut)) outSel.value = keepOut;
      fillIn();
      const uc = names.filter((x) => c.byname.get(x).unity_concord);
      const lineupNotes = [];
      if (uc.length) lineupNotes.push(`${uc[0]} is a Unity Concord trust and can lapse; untick Allow Unity Concord trusts if yours has.`);
      const community = cur.picks.flatMap((p) => p.drivers).filter((d) => /^(synergy|job synergy|anti-synergy): /.test(d) && prettyDriver(d, spec).text.endsWith("(community practice)"));
      if (community.length) lineupNotes.push("Part of this score rests on community practice, not documented game behavior.");
      drawCardRadar();

      host.replaceChildren(
        el("div", { class: "lineup-head" }, el("h4", {}, `Lineup ${n} `, el("span", { class: "small lineup-score", title: Object.entries(cur.parts).map(([k, v]) => `${words(k)} ${v}`).join(", "), text: `score ${cur.score}` }), swapped ? el("span", { class: "small lineup-was", text: `swapped; suggested ${l.score}` }) : null), el("div", { class: "btn-row" }, loadBtn, copyBtn, saveBtn)),
        radarBox,
        el("ol", { class: "lineup-members" }, cur.picks.map((p) => {
          const rec = c.byname.get(p.trust);
          return el("li", { class: `role-${String(rec.role).toLowerCase().replace(/[^a-z]+/g, "-")}`, "data-trust": p.trust },
            el("span", { class: "lm-name", text: p.trust }),
            el("span", { class: "lm-role", text: ` ${rec.role} ${rec.mainJob}/${rec.subJob} · ${p.slot}` }),
            el("span", { class: "lm-why small" }, p.drivers.length ? p.drivers.map((d, i) => { const pd = prettyDriver(d, spec); return el("span", { title: pd.title, text: (i ? ", " : "") + pd.text }); }) : "no extra drivers"));
        })),
        el("div", { class: "lineup-swap small" }, el("span", { text: "Swap" }), outSel, inSel, undoBtn),
        change,
        ...(lineupNotes.length ? [el("p", { class: "small lineup-warn", text: lineupNotes.join(" ") })] : []),
        el("pre", { class: "lineup-script", "data-script": "1", text: script }),
        el("p", { class: "small lineup-fname" }, "Suggested filename: ", el("code", { text: fname }), " ", status)
      );
    }
    render(null);
    return host;
  }

  for (const ctl of [jobSel, sitSel, unityBox, modeSel]) ctl.addEventListener("change", () => draw());
  exList.addEventListener("change", () => draw());
  await Promise.all([draw(), loadScriptsConfig()]);
}

export async function copyText(text) {
  try {
    if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(text); return true; }
  } catch (e) { /* try the fallback */ }
  const ta = el("textarea", { "aria-hidden": "true", class: "offscreen" });
  ta.value = text;
  document.body.append(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
  ta.remove();
  return ok;
}

export async function saveText(filename, text) {
  if (typeof window.showSaveFilePicker === "function") {
    try {
      const handle = await window.showSaveFilePicker({ suggestedName: filename, types: [{ description: "Windower script (text)", accept: { "text/plain": [".txt"] } }] });
      const w = await handle.createWritable();
      await w.write(text);
      await w.close();
      return `Saved as ${handle.name || filename}.`;
    } catch (e) {
      if (e && e.name === "AbortError") return "Save cancelled.";
    }
  }
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
  const a = el("a", { href: url, download: filename, hidden: true });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return `Downloaded ${filename} (your browser's download folder).`;
}
