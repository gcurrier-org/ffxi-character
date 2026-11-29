// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
// Trusts > "Lineups" tab: pick a main job and a situation, get three five-trust lineups built only from trusts this character
// has learned, each pick with a one-line reason, and a Windower exec script to copy or save.
// Everything about situations, roles, tags and synergies comes from web/ref/lineups/* (the Expert's spec, read by ../lib/lineup-data.js);
// the scorer is a port of reference_scorer.py (../lib/lineups.js, pure); this file is the view. Hooked into trusts.js through lineupTabs().
import { el, callout } from "../ui.js";
import { buildLineups, scriptFilename, execScript } from "../lib/lineups.js";
import { loadSpec, loadEffectiveWeights } from "../lib/lineup-data.js";

const lsKey = (charKey, what) => `ffxi.lineups.${charKey || "-"}.${what}`;
const readLS = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } };
const writeLS = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* storage off */ } };

/** Extra tab definitions for trusts.js: [{ key, label, build }]. `rows` are the joined trust rows (learned + notes overlay). */
export function lineupTabs({ rows, char, data }) {
  return [{ key: "lineups", label: "Lineups", build: () => buildView({ rows, char, data }) }];
}

function buildView({ rows, char, data }) {
  const host = el("div", { class: "lineups" });
  host.append(el("p", { class: "empty", text: "Loading…" }));
  init(host, { rows, char, data }).catch((e) => {
    console.error(e);
    host.replaceChildren(callout("warn", "Could not draw the lineups.", String((e && e.message) || e)));
  });
  return host;
}

async function currentMainJob(data, char) {
  try {
    const st = await data.section("status");
    const a = st?.data?.mainJob?.abbr;
    if (a) return a;
  } catch (e) { /* fall back to the character index */ }
  return char?.mainJob?.abbr || null;
}

const words = (id) => String(id).replace(/_/g, " ");

/** Turn a scorer driver ("synergy: karaha_starsibyl", "covers tank", a tag id) into plain words; community-practice synergies are marked as such. */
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
  const tag = spec.tags.tags[d];
  return { text: words(d), title: tag ? tag.definition : "" };
}

async function init(host, { rows, char, data }) {
  let spec;
  try { spec = await loadSpec(); } catch (e) {
    host.replaceChildren(callout("info", "Lineup data is not installed yet.", `Missing: ${(e.missing || [String(e.message || e)]).join(", ")} (web/ref/lineups/ holds the job, situation and trust data this tab reads).`));
    return;
  }
  const learnedRows = rows.filter((r) => r.learned);
  const learned = new Set(learnedRows.flatMap((r) => [r.id, r.name]));
  const pool = spec.features.records.filter((r) => learned.has(r.id) || learned.has(r.name));
  const jobs = spec.jobs.jobs;
  const sits = spec.situations.situations;
  const main = await currentMainJob(data, char);
  const state = { job: jobs.some((j) => j.job === main) ? main : jobs[0].job, sit: sits[0].id, unity: true };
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
  const exBoxes = new Map();
  const exList = el("div", { class: "lineup-exlist" }, pool.slice().sort((a, b) => a.name.localeCompare(b.name)).map((r) => {
    const cb = el("input", { type: "checkbox", "data-trust": r.name });
    cb.checked = excluded.has(r.name);
    exBoxes.set(r.name, cb);
    return el("label", { class: "lineup-ex" }, cb, r.name);
  }));
  const exCount = el("span", { class: "small" });
  const exDetails = el("details", { class: "lineup-exclude" }, el("summary", {}, "Trusts not available right now ", exCount), el("p", { class: "small", text: "Tick any trust you can't call at the moment; lineups skip them. In Odyssey Sheol Gaol, tick the trusts already used in your current run." }), exList);
  const caveats = el("div", { class: "lineup-caveats" });
  const note = el("p", { class: "small lineup-reason", role: "status" });
  const out = el("div", { class: "lineup-grid" });

  host.replaceChildren(
    el("div", { class: "toolbar" }, el("label", {}, "Main job", jobSel), el("label", {}, "Situation", sitSel), unityLabel, exDetails),
    caveats, note, out,
    el("p", { class: "small lineup-foot", text: `Dismiss your current trusts first (/refa all), then run the script; it doesn't dismiss. ${learnedRows.length} learned trusts; scored with the weights on the Scoring page. Sources: BG-Wiki and FFXIclopedia, Category:Trust.` }));

  let seq = 0;
  async function draw() {
    state.job = jobSel.value; state.sit = sitSel.value; state.unity = unityBox.checked;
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
    out.replaceChildren(el("p", { class: "empty", text: "Building lineups…" }));
    let eff;
    try { eff = await loadEffectiveWeights(spec.defaults); } catch (e) { note.textContent = "Could not read the scoring weights."; return; }
    if (mine !== seq) return; // a newer pick is already drawing
    await new Promise((r) => setTimeout(r, 0)); // let the "Building…" text paint before the search runs
    const skip = new Set(excluded);
    if (!state.unity) for (const r of pool) if (r.unity_concord) skip.add(r.name);
    const res = buildLineups(spec, state.job, state.sit, { exclude: [...skip], weights: eff.weights, learned });
    if (mine !== seq) return;
    note.textContent = eff.saved ? "Using your saved weights." : "";
    note.hidden = !note.textContent;
    drawCaveats(sit, job);
    const lineups = res.lineups;
    out.replaceChildren(...(lineups.length ? lineups.map((l, i) => card(l, i + 1, res.c)) : [el("p", { class: "empty", text: "Not enough learned trusts left to fill five legal slots for this job and situation." })]));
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

  function card(l, n, c) {
    const names = l.picks.map((p) => p.trust);
    const script = execScript(names);
    const fname = scriptFilename(char?.name || char?.key, state.job, sits.find((s) => s.id === state.sit).name, n);
    const status = el("span", { class: "small lineup-status", role: "status", "aria-live": "polite" });
    const copyBtn = el("button", { type: "button", class: "btn", "data-act": "copy", text: "Copy" });
    const saveBtn = el("button", { type: "button", class: "btn primary", "data-act": "save", text: "Save…" });
    copyBtn.addEventListener("click", async () => { status.textContent = (await copyText(script)) ? "Copied." : "Copy failed; select the script and copy it."; });
    saveBtn.addEventListener("click", async () => { status.textContent = await saveText(fname, script); });
    const uc = names.filter((x) => c.byname.get(x).unity_concord);
    const lineupNotes = [];
    if (uc.length) lineupNotes.push(`${uc[0]} is a Unity Concord trust and can lapse; untick Allow Unity Concord trusts if yours has.`);
    const community = l.picks.flatMap((p) => p.drivers).filter((d) => /^(synergy|job synergy|anti-synergy): /.test(d) && prettyDriver(d, spec).text.endsWith("(community practice)"));
    if (community.length) lineupNotes.push("Part of this score rests on community practice, not documented game behavior.");
    return el("article", { class: "lineup-card", "data-lineup": String(n) },
      el("div", { class: "lineup-head" }, el("h4", {}, `Lineup ${n} `, el("span", { class: "small lineup-score", title: Object.entries(l.parts).map(([k, v]) => `${words(k)} ${v}`).join(", "), text: `score ${l.score}` })), el("div", { class: "btn-row" }, copyBtn, saveBtn)),
      el("ol", { class: "lineup-members" }, l.picks.map((p) => {
        const rec = c.byname.get(p.trust);
        return el("li", { class: `role-${String(rec.role).toLowerCase().replace(/[^a-z]+/g, "-")}`, "data-trust": p.trust },
          el("span", { class: "lm-name", text: p.trust }),
          el("span", { class: "lm-role", text: ` ${rec.role} ${rec.mainJob}/${rec.subJob} · ${p.slot}` }),
          el("span", { class: "lm-why small" }, p.drivers.length ? p.drivers.map((d, i) => { const pd = prettyDriver(d, spec); return el("span", { title: pd.title, text: (i ? ", " : "") + pd.text }); }) : "no extra drivers"));
      })),
      lineupNotes.length ? el("p", { class: "small lineup-warn", text: lineupNotes.join(" ") }) : null,
      el("pre", { class: "lineup-script", "data-script": "1", text: script }),
      el("p", { class: "small lineup-fname", text: fname }),
      status);
  }
  [jobSel, sitSel, unityBox, exList].forEach((x) => x.addEventListener("change", draw));
  draw();
}

/** Copy to the clipboard; falls back to a hidden textarea where the Clipboard API is not allowed. */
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

/**
 * Save through the File System Access API (the user picks the folder and name); where that is missing or refused,
 * the browser downloads the file instead. Returns a short status message. No server write is involved.
 */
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
      // any other failure (blocked picker, no permission): use the download fallback below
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
