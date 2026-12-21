// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Battle Stats page: five combat questions answered from the battle logs in <Name>-data/logs/ (written by CharacterInfo "//ci log on", or Windower Logger files).
// Every section leads with a plain-English conclusion (lib/battle_stats.js); charts are SVG built from attributes and CSS classes only.
import { el, initPage, card, callout, badge } from "../ui.js";
import { dataTable } from "../table.js";
import {
  TIER_LABEL, fmtInt, fmtPct, fmtClock, fmtDur, plural, joinNames, isTimeMode, xLabel, whereText, q1Conclusion, curveGeometry, pathOf, areaOf, niceMax,
  tickIndexes, lineupName, metricUnit, q2Conclusion, q2Intro, q3Leader, q3Overview, q4Conclusion, reliability, q5Conclusion, encounterGroups, encounterText,
  fightText, logPrecheck, buildQuery, TIMESTAMP_TIP, MAX_LOG_BYTES_DEFAULT,
} from "../lib/battle_stats.js";

const SVGNS = "http://www.w3.org/2000/svg";
function svg(tag, attrs = {}, ...kids) {
  const n = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v !== null && v !== undefined) n.setAttribute(k, String(v));
  for (const c of kids.flat()) if (c) n.append(c);
  return n;
}
const titled = (text) => { const t = document.createElementNS(SVGNS, "title"); t.textContent = text; return t; };
const api = (key, what, q = "") => "/api/battle-stats/" + encodeURIComponent(key) + "/" + what + q;

async function getJSON(url) {
  const r = await fetch(url, { headers: { Accept: "application/json" } });
  if (!r.ok) throw new Error("The site could not read the logs (" + r.status + ").");
  return r.json();
}

function bar(value, max, cls = "") {
  return el("progress", { class: "bs-bar " + cls, max: Math.max(max, 1), value: Math.max(0, value), "aria-label": fmtInt(value) });
}

function conclusion(c, cls = "") {
  return el("div", { class: ("bs-conclusion " + cls).trim() }, el("p", { class: "bs-headline", text: c.headline }),
    (c.lines || []).length ? el("ul", { class: "bs-lines" }, c.lines.map((l) => el("li", { text: l }))) : null);
}

function section(id, num, title, ...kids) {
  return el("section", { class: "card bs-section", id }, el("div", { class: "card-head" }, el("h3", {}, el("span", { class: "bs-qnum", text: num }), " " + title)), ...kids);
}

// ---------------------------------------------------------------- Q1 chart
function drawCurve(curve, headline) {
  const W = 960, H = 300, pad = { left: 62, right: 16, top: 14, bottom: 34 };
  const B = curve.buckets;
  const g = curveGeometry(curve, W, H, pad);
  const top = niceMax(g.max);
  const y = (v) => pad.top + g.ih - (v / top) * g.ih;
  const x = g.x;
  const s = svg("svg", { class: "bs-chart", viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": headline, preserveAspectRatio: "xMidYMid meet" });
  // grid
  for (let k = 0; k <= 4; k++) {
    const v = (top * k) / 4;
    s.append(svg("line", { class: "bs-grid", x1: pad.left, x2: W - pad.right, y1: y(v), y2: y(v) }));
    s.append(svg("text", { class: "bs-axis", x: pad.left - 8, y: y(v) + 4, "text-anchor": "end" }, document.createTextNode(fmtInt(v))));
  }
  // in-sync windows
  const half = g.slot / 2;
  for (const w of curve.sync || []) {
    s.append(svg("rect", { class: "bs-sync", x: x(w.from) - half, y: pad.top, width: (w.to - w.from + 1) * g.slot, height: g.ih }, titled("In sync: " + joinNames([w.ws ? plural(w.ws, "weapon skill") : null, w.sc ? plural(w.sc, "skillchain") : null, w.mb ? plural(w.mb, "magic burst") : null].filter(Boolean)))));
  }
  for (const i of curve.breaks || []) s.append(svg("line", { class: "bs-break", x1: x(i) - half, x2: x(i) - half, y1: pad.top, y2: pad.top + g.ih }));
  const base = pad.top + g.ih;
  const pp = B.map((b, i) => [x(i), y(b.party)]);
  const ep = B.map((b, i) => [x(i), y(b.enemy)]);
  s.append(svg("path", { class: "bs-party-fill", d: areaOf(pp, base) }));
  s.append(svg("path", { class: "bs-enemy-fill", d: areaOf(ep, base) }));
  s.append(svg("path", { class: "bs-party-line", d: pathOf(pp), fill: "none" }));
  s.append(svg("path", { class: "bs-enemy-line", d: pathOf(ep), fill: "none" }));
  for (const i of curve.spikes || []) {
    const t = B[i].top_enemy;
    s.append(svg("circle", { class: "bs-spike", cx: x(i), cy: y(B[i].enemy), r: 5 }, titled("Enemy danger spike: " + fmtInt(B[i].enemy) + (t ? " (" + t[1] + "'s " + t[2] + " for " + fmtInt(t[0]) + " on " + t[3] + ")" : ""))));
  }
  // x axis
  s.append(svg("line", { class: "bs-axisline", x1: pad.left, x2: W - pad.right, y1: base, y2: base }));
  const ticks = tickIndexes(B.length, 7);
  for (const i of ticks) {
    s.append(svg("line", { class: "bs-tick", x1: x(i), x2: x(i), y1: base, y2: base + 4 }));
    s.append(svg("text", { class: "bs-axis", x: x(i), y: base + 18, "text-anchor": i === ticks[ticks.length - 1] && ticks.length > 1 ? "end" : "middle" }, document.createTextNode(xLabel(curve, i))));
  }
  s.append(svg("text", { class: "bs-axis bs-axis-title", x: pad.left + g.iw / 2, y: H - 3, "text-anchor": "middle" },
    document.createTextNode(isTimeMode(curve) ? "Clock time (each point = " + curve.step + " s)" : "Battle events (each point = " + curve.step + " events)")));
  // hover cells
  B.forEach((b, i) => {
    const bits = [xLabel(curve, i), "party " + fmtInt(b.party), "enemy " + fmtInt(b.enemy)];
    if (b.sc) bits.push((b.sc_names || []).join("/") + " skillchain");
    if (b.mb) bits.push(plural(b.mb, "magic burst"));
    s.append(svg("rect", { class: "bs-hover", x: x(i) - half, y: pad.top, width: g.slot, height: g.ih }, titled(bits.join(" · "))));
  });
  return s;
}

// ---------------------------------------------------------------- page
initPage("battle_stats", async ({ main, char }) => {
  const key = char.key;
  const state = { logs: [], from: "", to: "", enc: "all", fight: "all", token: 0 };
  let logInfo = { logs: [], folder: char.name + "-data/logs", maxBytes: MAX_LOG_BYTES_DEFAULT };

  main.append(el("div", { class: "page-intro" },
    el("h2", { class: "page-title", text: "Battle Stats" }),
    el("p", { class: "small", text: "Five questions about how your fights went, answered from the battle logs for " + char.name + " (saved by CharacterInfo with //ci log on, or by Windower's Logger plugin). Everything is worked out on this computer from the battle lines in those files." })));

  const status = el("p", { class: "small bs-status", id: "bs-status", "aria-live": "polite" });
  const results = el("div", { id: "bs-results" });
  const msg = el("div", { id: "bs-msg" });

  // ---- controls
  const selLog = el("select", { id: "bs-log", "aria-label": "Log file" });
  const inFrom = el("input", { type: "date", id: "bs-from", "aria-label": "From date" });
  const inTo = el("input", { type: "date", id: "bs-to", "aria-label": "To date" });
  const selEnc = el("select", { id: "bs-enc", "aria-label": "Encounter" });
  const fileIn = el("input", { type: "file", id: "bs-file", class: "hidden", multiple: true, accept: ".log" });
  const upBtn = el("button", { type: "button", class: "btn primary", id: "bs-upload", text: "Upload .log file" });
  upBtn.addEventListener("click", () => fileIn.click());
  fileIn.addEventListener("change", () => { const files = [...fileIn.files]; fileIn.value = ""; upload(files); });
  const controls = el("section", { class: "card bs-controls", id: "bs-controls" },
    el("div", { class: "bs-control-row" },
      el("label", { class: "bs-field" }, el("span", { text: "Log" }), selLog),
      el("label", { class: "bs-field" }, el("span", { text: "From" }), inFrom),
      el("label", { class: "bs-field" }, el("span", { text: "To" }), inTo),
      el("label", { class: "bs-field bs-field-wide" }, el("span", { text: "Encounter" }), selEnc),
      el("div", { class: "bs-field" }, el("span", { text: "Add logs" }), upBtn, fileIn)),
    status);
  main.append(controls, msg, results);

  const showMsg = (kind, title, text) => msg.replaceChildren(callout(kind, title, text));
  const clearMsg = () => msg.replaceChildren();

  async function upload(files) {
    clearMsg();
    let ok = 0;
    for (const f of files) {
      const bad = logPrecheck(f, logInfo.maxBytes || MAX_LOG_BYTES_DEFAULT);
      if (bad) { showMsg("warn", "That file was not added.", bad); continue; }
      try {
        const r = await fetch(api(key, "logs/" + encodeURIComponent(f.name)), { method: "PUT", body: f, headers: { "X-FFXI-Site": "1" } });
        if (!r.ok) {
          const txt = r.status === 413 ? "it is larger than the limit" : r.status === 415 ? "it does not look like a text log" : "the site refused it (" + r.status + ")";
          showMsg("warn", "That file was not added.", f.name + ": " + txt + ".");
        } else ok++;
      } catch (e) { showMsg("warn", "That file was not added.", f.name + ": could not reach the site."); }
    }
    if (ok) { await refreshLogs(); showMsg("info", plural(ok, "log") + " added.", "The charts below now include " + (ok === 1 ? "it" : "them") + "."); }
  }

  function fillLogSelect() {
    const L = logInfo.logs;
    selLog.replaceChildren(el("option", { value: "all", text: "All logs (" + L.length + ")" }),
      ...L.map((l) => el("option", { value: l.name, text: l.name + (l.date ? " · " + l.date : "") + (l.timestamps ? " · timestamps" : "") })));
    selLog.value = state.logs.length === 1 ? state.logs[0] : "all";
    const dates = L.map((l) => l.date).filter(Boolean).sort();
    if (dates.length) { inFrom.min = inTo.min = dates[0]; inFrom.max = inTo.max = dates[dates.length - 1]; }
  }

  function fillEncSelect(encs) {
    const cur = state.enc;
    selEnc.replaceChildren(el("option", { value: "all", text: "All fights" }),
      ...encounterGroups(encs).map(([label, list]) => el("optgroup", { label }, list.map((e) => el("option", { value: e.key, text: encounterText(e) })))));
    selEnc.value = [...selEnc.options].some((o) => o.value === cur) ? cur : "all";
    state.enc = selEnc.value;
  }

  async function refreshLogs() {
    logInfo = await getJSON(api(key, "logs"));
    fillLogSelect();
    await refresh();
  }

  selLog.addEventListener("change", () => { state.logs = selLog.value === "all" ? [] : [selLog.value]; state.enc = "all"; state.fight = "all"; refresh(); });
  inFrom.addEventListener("change", () => { state.from = inFrom.value; state.enc = "all"; state.fight = "all"; refresh(); });
  inTo.addEventListener("change", () => { state.to = inTo.value; state.enc = "all"; state.fight = "all"; refresh(); });
  selEnc.addEventListener("change", () => { state.enc = selEnc.value; state.fight = "all"; refresh(false); });

  function emptyState() {
    results.replaceChildren(
      callout("info", "No battle logs yet for " + char.name + ".",
        "Type //ci log on in game and CharacterInfo saves every chat and battle line to " + logInfo.folder + " as you play, with timestamps and no other addon. Log files from Windower's Logger plugin work too: upload them with the button above or copy them into that folder."),
      el("section", { class: "card bs-empty", id: "bs-empty" },
        el("h3", { text: "How to get your first answers" }),
        el("ol", { class: "bs-steps" },
          el("li", { text: "In game, type //ci log on once (it stays on until you type //ci log off), then play a few fights. Update CharacterInfo and reload it with //lua reload characterinfo first if the command is unknown." }),
          el("li", { text: "The log " + char.name + "_YYYY.MM.DD.log appears in " + logInfo.folder + "; reload this page to see it. Already have Windower Logger .log files? Upload them here or drop them into the same folder." }),
          el("li", { text: "This page then shows when your fights heated up, which trusts work best, which jobs hit hardest, who took the damage and which debuffs land.", })),
        el("p", { class: "small", text: TIMESTAMP_TIP })));
    status.textContent = "No logs found.";
    selEnc.replaceChildren(el("option", { value: "all", text: "All fights" }));
  }

  async function refresh(refit = true) {
    const token = ++state.token;
    if (!logInfo.logs.length) { emptyState(); return; }
    const q = buildQuery({ logs: state.logs, from: state.from, to: state.to, enc: state.enc, fight: "all" });
    let stats, curve;
    try {
      [stats, curve] = await Promise.all([getJSON(api(key, "stats", q)), getJSON(api(key, "curve", q))]);
    } catch (e) { showMsg("warn", "Could not read the logs.", String(e.message || e)); return; }
    if (token !== state.token) return;
    clearMsg();
    if (refit) {
      // the encounter list always reflects the chosen logs / period, not the chosen encounter
      const base = buildQuery({ logs: state.logs, from: state.from, to: state.to });
      const all = state.enc === "all" ? stats : await getJSON(api(key, "stats", base));
      if (token !== state.token) return;
      fillEncSelect(all.encounters);
    }
    draw(stats, curve);
  }

  function draw(stats, curve0) {
    const S = stats.summary;
    status.textContent = plural(S.fights, "fight") + " · " + plural(S.kills, "kill") + " · " + fmtInt(S.party_damage) + " damage dealt · " + fmtInt(S.enemy_damage) + " damage taken · " +
      (S.timestamps ? "real clock time on the charts" : "battle-event steps on the charts");
    if (!S.fights) {
      results.replaceChildren(callout("info", "No fights in this selection.", "Pick another log, period or encounter above."));
      return;
    }
    const metrics = el("div", { class: "metrics compact bs-metrics", id: "bs-metrics" },
      m(fmtInt(S.fights), "Fights", plural(S.kills, "kill")),
      m(fmtInt(S.party_damage), "Damage dealt", "by your whole party"),
      m(fmtInt(S.enemy_damage), "Damage taken", "by your whole party"),
      m(S.enemies.length ? S.enemies[0].name : "—", "Most fought enemy", S.enemies.length ? plural(S.enemies[0].fights, "fight") : ""));
    results.replaceChildren(metrics, q1Section(stats, curve0), q2Section(stats), q3Section(stats), q4Section(stats), q5Section(stats));
  }
  const m = (val, label, detail) => el("div", { class: "metric" }, el("div", { class: "metric-val", text: val }), el("div", { class: "metric-label", text: label }), el("div", { class: "metric-detail", text: detail }));

  // ---- Q1
  function q1Section(stats, curve0) {
    const host = el("div", { class: "bs-q1-body" });
    const picker = el("select", { id: "bs-fight", "aria-label": "Fight" },
      el("option", { value: "all", text: "All fights in this selection (" + stats.fights.length + ")" }),
      ...stats.fights.slice(0, 200).map((f) => el("option", { value: f.id, text: fightText(f) })));
    const paint = (curve) => {
      const c = q1Conclusion(curve);
      host.replaceChildren(conclusion(c, "bs-q1-conclusion"));
      if (curve.empty) return;
      host.append(el("div", { class: "bs-chart-wrap" }, drawCurve(curve, c.headline)),
        el("div", { class: "bs-legend" },
          el("span", { class: "bs-key party", text: "Party damage dealt" }), el("span", { class: "bs-key enemy", text: "Enemy damage dealt" }),
          el("span", { class: "bs-key sync", text: "In sync (weapon skills, skillchains, magic bursts together)" }), el("span", { class: "bs-key spike", text: "Enemy danger spike" })));
      if (c.note) host.append(el("p", { class: "small bs-note", id: "bs-ts-note", text: c.note }));
      const rows = [];
      for (const i of curve.spikes || []) {
        const b = curve.buckets[i], t = b.top_enemy;
        rows.push({ kind: "Danger spike", where: whereText(curve, i), what: fmtInt(b.enemy) + " damage taken" + (t ? " · " + t[1] + "'s " + t[2] + " hit " + t[3] + " for " + fmtInt(t[0]) : "") });
      }
      for (const w of (curve.sync || []).slice(0, 4)) rows.push({ kind: "In sync", where: whereText(curve, w.from), what: fmtInt(w.party) + " damage dealt · " + joinNames([w.ws ? plural(w.ws, "weapon skill") : null, w.sc ? plural(w.sc, "skillchain") + (w.sc_names.length ? " (" + w.sc_names.join(", ") + ")" : "") : null, w.mb ? plural(w.mb, "magic burst") : null].filter(Boolean)) });
      if (rows.length) host.append(el("details", { class: "bs-details", open: rows.length <= 8 }, el("summary", { text: "Spikes and in-sync windows" }),
        dataTable([{ key: "kind", label: "What" }, { key: "where", label: "When" }, { key: "what", label: "Detail" }], rows)));
    };
    picker.addEventListener("change", async () => {
      const q = buildQuery({ logs: state.logs, from: state.from, to: state.to, enc: state.enc, fight: picker.value });
      try { paint(await getJSON(api(key, "curve", q))); } catch (e) { showMsg("warn", "Could not read the logs.", String(e.message || e)); }
    });
    paint(curve0);
    return section("bs-q1", "1", "When did the fight heat up?",
      el("p", { class: "small bs-ask", text: "Party damage against enemy damage over time. Look for enemy danger spikes and for the moments your party was in sync." }),
      el("label", { class: "bs-field bs-field-wide" }, el("span", { text: "Fight" }), picker), host);
  }

  // ---- Q2
  function q2Section(stats) {
    const q2 = stats.q2;
    const kids = [el("p", { class: "small bs-ask", text: "Which trusts pair best with your job, split by the kind of content. " + q2Intro(q2) })];
    if (!q2.tiers.length) kids.push(el("p", { class: "empty", text: "No kills in this selection yet, so there is no lineup to compare." }));
    for (const tier of q2.tiers) {
      const c = q2Conclusion(tier, q2, q2.main_job);
      const unit = metricUnit(q2);
      const rows = tier.lineups.map((l, i) => ({ rank: i + 1, lineup: lineupName(l.trusts), fights: l.fights, kills: l.kills,
        pace: q2.metric === "seconds per kill" ? l.secs_per_kill : l.pace, taken: l.taken_per_kill, enemies: l.enemies.slice(0, 2).join(", ") }));
      const block = el("div", { class: "bs-tier", "data-tier": tier.tier },
        el("h4", { class: "bs-tier-title" }, TIER_LABEL[tier.tier], " ", badge(plural(tier.fights, "fight") + " · " + plural(tier.kills, "kill"), "mute")),
        conclusion(c),
        dataTable([{ key: "rank", label: "#", num: true }, { key: "lineup", label: "Trust lineup" }, { key: "fights", label: "Fights", num: true }, { key: "kills", label: "Kills", num: true },
          { key: "pace", label: unit.charAt(0).toUpperCase() + unit.slice(1) + " per kill", num: true, render: (r) => fmtInt(r.pace) }, { key: "taken", label: "Damage taken per kill", num: true, render: (r) => fmtInt(r.taken) },
          { key: "enemies", label: "Against" }], rows));
      tier.lineups.slice(0, 4).forEach((l, i) => {
        const mem = l.members.map((x) => ({ ...x }));
        block.append(el("details", { class: "bs-details bs-lineup", open: i === 0 }, el("summary", { text: "Who did what: " + lineupName(l.trusts) }),
          dataTable([
            { key: "name", label: "Member", render: (r) => r.name + (r.is_char ? " (you)" : "") },
            { key: "job", label: "Job", render: (r) => r.job || "—" },
            { key: "ref_role", label: "Trust type", render: (r) => r.ref_role || "—" },
            { key: "leads", label: "Leads the lineup in", render: (r) => (r.leads || []).join(", ") || "—" },
            { key: "dmg", label: "Damage", num: true, render: (r) => fmtInt(r.dmg) + " (" + fmtPct(r.dmg_pct) + ")" },
            { key: "taken", label: "Damage taken", num: true, render: (r) => fmtInt(r.taken) },
            { key: "avoided", label: "Attacks avoided", num: true, render: (r) => fmtInt(r.avoided) },
            { key: "healed", label: "HP healed", num: true, render: (r) => fmtInt(r.healed) },
            { key: "support", label: "Buffs / debuffs cast", num: true, render: (r) => fmtInt(r.support) },
            { key: "ws", label: "Weapon skills", num: true, render: (r) => fmtInt(r.ws) },
            { key: "sc", label: "Skillchains", num: true, render: (r) => fmtInt(r.sc) },
          ], mem)));
      });
      kids.push(block);
    }
    return section("bs-q2", "2", "Which trust lineup works best" + (q2.main_job ? " for " + q2.main_job : "") + "?", ...kids);
  }

  // ---- Q3
  function q3Section(stats) {
    const q3 = stats.q3;
    const ov = q3Overview(q3);
    const grid = el("div", { class: "grid cols-2 bs-q3-grid" });
    for (const cat of q3.leaders) {
      if (!cat.rank.length || cat.key === "other") continue;
      const c = q3Leader(cat);
      const top = cat.rank[0].per_fight;
      grid.append(el("div", { class: "bs-cat", "data-cat": cat.key },
        el("h4", {}, cat.label, el("span", { class: "bs-unit", text: " per fight" })), conclusion(c),
        el("table", { class: "data bs-rank" }, el("tbody", {}, cat.rank.slice(0, 5).map((r) => el("tr", {},
          el("td", { text: r.job }), el("td", { class: "bs-bar-cell" }, bar(r.per_fight, top, "gold")),
          el("td", { class: "num nowrap", text: fmtInt(r.per_fight) }), el("td", { class: "num small nowrap", text: fmtPct(r.share) + " · " + fmtInt(r.total) + " total" })))))));
    }
    const jobs = q3.jobs.map((j) => ({ ...j }));
    return section("bs-q3", "3", "Which job does each kind of damage best?",
      el("p", { class: "small bs-ask", text: "Damage by type, grouped by job, ranked by damage per fight the job took part in." }),
      conclusion(ov), grid,
      el("details", { class: "bs-details" }, el("summary", { text: "All jobs in this selection" }),
        dataTable([{ key: "job", label: "Job" }, { key: "members", label: "Who", render: (r) => r.members.join(", ") }, { key: "fights", label: "Fights", num: true },
          { key: "total", label: "Total damage", num: true, render: (r) => fmtInt(r.total) }, { key: "per_fight", label: "Per fight", num: true, render: (r) => fmtInt(r.per_fight) }], jobs)),
      q3.unattributed ? el("p", { class: "small", text: fmtInt(q3.unattributed) + " damage in this selection could not be tied to one party member (damage-over-time ticks and some added effects), so it is not in the job totals." }) : null);
  }

  // ---- Q4
  function q4Section(stats) {
    const q4 = stats.q4;
    const c = q4Conclusion(q4);
    const maxT = Math.max(1, ...q4.members.map((x) => x.taken));
    const taken = dataTable([
      { key: "name", label: "Member", render: (r) => r.name + (r.is_char ? " (you)" : "") },
      { key: "share", label: "Share of damage taken", render: (r) => el("span", { class: "bs-bar-line" }, bar(r.taken, maxT, "red"), " ", fmtPct(r.share)), sort: (r) => r.taken },
      { key: "taken", label: "Damage taken", num: true, render: (r) => fmtInt(r.taken) },
      { key: "hits", label: "Hits taken", num: true },
      { key: "faced", label: "Attacks faced", num: true },
      { key: "avoid_pct", label: "Avoided", num: true, render: (r) => fmtPct(r.avoid_pct) },
      { key: "max_hit", label: "Biggest hit", num: true, render: (r) => fmtInt(r.max_hit) },
    ], q4.members, { initialSort: { key: "share", dir: -1 } });
    const healers = dataTable([
      { key: "name", label: "Healer" }, { key: "hp", label: "HP healed", num: true, render: (r) => fmtInt(r.hp) }, { key: "casts", label: "Casts", num: true },
      { key: "avg", label: "Average heal", num: true, render: (r) => fmtInt(r.avg) },
      { key: "targets", label: "Healed most", render: (r) => r.targets.slice(0, 3).map((t) => t.name + " " + fmtInt(t.hp)).join(", ") },
    ], q4.healers, { empty: "No healing in this selection." });
    const removals = dataTable([
      { key: "name", label: "Who" }, { key: "n", label: "Removed", num: true },
      { key: "spells", label: "With", render: (r) => r.spells.map((s) => s.name + " x" + s.n).join(", ") },
      { key: "what", label: "What came off", render: (r) => r.what.map((s) => s.name + " x" + s.n).join(", ") },
    ], q4.removers, { empty: "No status effects were removed in this selection." });
    const danger = el("ul", { class: "bs-danger" },
      ...q4.top_hits.map((h) => el("li", { text: fmtInt(h.amt) + " on " + h.victim + " — " + h.src + "'s " + h.move + " (" + h.fight + ")" })),
      ...q4.bursts.map((b) => el("li", { text: fmtInt(b.amt) + " to " + b.victim + " across " + plural(b.hits, "hit") + " in a row (" + (b.src || "enemy") + ")" })),
      ...q4.kos.map((k) => el("li", { class: "bs-ko", text: "Knocked out: " + k.victim + " by " + (k.by || "an enemy") + " (" + k.fight + ")" })));
    return section("bs-q4", "4", "Who is taking the hits, and can healing keep up?",
      el("p", { class: "small bs-ask", text: "Who drew the attacks, how much leaked to you, how hard the healers worked and where the danger was." }),
      conclusion(c),
      el("h4", { text: "Who took the damage" }), taken,
      el("div", { class: "grid cols-2" }, el("div", {}, el("h4", { text: "Healing workload" }), healers), el("div", {}, el("h4", { text: "Status removal" }), removals)),
      el("h4", { text: "Danger: heaviest hits, bursts and knock-outs" }), danger.children.length ? danger : el("p", { class: "empty", text: "No heavy hits recorded." }));
  }

  // ---- Q5
  function q5Section(stats) {
    const q5 = stats.q5;
    const c = q5Conclusion(q5);
    const rows = q5.spells.map((s) => ({ ...s, verdict: reliability(s.rate, s.n) }));
    const tierChips = el("div", { class: "bs-chips" }, Object.entries(q5.tiers).map(([t, v]) => el("span", { class: "bs-chip" }, el("strong", { text: v.label }), " " + fmtPct(v.rate) + " landed (" + v.n + " casts)")));
    const tbl = dataTable([
      { key: "spell", label: "Spell" }, { key: "kind", label: "Type" }, { key: "n", label: "Casts", num: true },
      { key: "rate", label: "Landed", render: (r) => el("span", { class: "bs-bar-line" }, bar(r.land, Math.max(r.n, 1), "green"), " ", fmtPct(r.rate)), sort: (r) => r.rate },
      { key: "resist", label: "Resisted", num: true }, { key: "noeffect", label: "No effect", num: true },
      { key: "verdict", label: "Verdict", render: (r) => badge(r.verdict.text, r.verdict.cls), sort: (r) => r.rate },
      { key: "tiers", label: "By content", render: (r) => Object.entries(r.tiers).map(([t, v]) => TIER_LABEL[t] + " " + fmtPct(v.rate) + " (" + v.n + ")").join(" · ") },
      { key: "worst", label: "Resisted most by", render: (r) => r.worst.map((w) => w.enemy + " (" + (w.resist + w.noeffect) + "/" + w.n + ")").join(", ") || "—" },
    ], rows, { initialSort: { key: "n", dir: -1 }, empty: "No enfeebles or DoTs in this selection." });
    return section("bs-q5", "5", "Which debuffs actually stick?",
      el("p", { class: "small bs-ask", text: "How often each enfeeble and damage-over-time spell landed against enemies, split by the kind of content." }),
      conclusion(c), tierChips.children.length ? tierChips : null, tbl,
      el("p", { class: "small", text: "Verdict bands: reliable = landed 85% or more, mostly lands = 60–84%, often resisted = under 60%; fewer than 5 casts is too few to call." }));
  }

  // ---- start
  try {
    logInfo = await getJSON(api(key, "logs"));
  } catch (e) { showMsg("warn", "Could not read the logs folder.", String(e.message || e)); return; }
  fillLogSelect();
  await refresh();
}, { autoRefresh: false });
