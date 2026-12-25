// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Battle Stats page: five combat questions answered from the battle logs in <Name>-data/logs/ (written by CharacterInfo "//ci log on", or Windower Logger files).
// Every section leads with a plain-English conclusion (lib/battle_stats.js); charts are SVG built from attributes and CSS classes only.
import { el, initPage, card, callout, badge } from "../ui.js";
import { dataTable } from "../table.js";
import {
  TIER_LABEL, fmtInt, fmtPct, plural, pathOf, timelineTickIndexes,
  lineupName, q2EnemySummary, encounterGroups, encounterText,
  logPrecheck, buildQuery, TIMESTAMP_TIP, MAX_LOG_BYTES_DEFAULT,
  fmtElapsed, timelineEnemyOptionText, dotHeatClass, dotLabel, timelineGeometry,
  q1TimelineConclusion, formatBinReadout,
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

// ---------------------------------------------------------------- Q1 chart (v1.2.0: per-mob synced timeline + DoT uptime strip)
const Q1_W = 960;
const Q1_PAD = { left: 108, right: 48, top: 22, bottom: 40 };

function drawTimeline(tl, headline, onHover) {
  const H = 330;
  const B = tl.buckets || [];
  const g = timelineGeometry(tl, Q1_W, H, Q1_PAD);
  const s = svg("svg", {
    class: "bs-chart bs-q1-chart",
    id: "bs-q1-chart",
    viewBox: "0 0 " + Q1_W + " " + H,
    role: "img",
    "aria-label": headline,
    preserveAspectRatio: "xMidYMid meet",
  });

  // Upper party Y grid (0 .. partyTop)
  for (let k = 0; k <= 4; k++) {
    const v = (g.partyTop * k) / 4;
    const yy = g.yParty(v);
    s.append(svg("line", { class: k === 0 ? "bs-axisline" : "bs-grid", x1: Q1_PAD.left, x2: Q1_W - Q1_PAD.right, y1: yy, y2: yy }));
    s.append(svg("text", { class: "bs-axis", x: Q1_PAD.left - 8, y: yy + 4, "text-anchor": "end" }, document.createTextNode(fmtInt(Math.round(v)))));
  }

  // Lower enemy Y grid (enemyTop/2 and enemyTop)
  for (let k = 1; k <= 2; k++) {
    const v = (g.enemyTop * k) / 2;
    const yy = g.yEnemy(v);
    s.append(svg("line", { class: "bs-grid", x1: Q1_PAD.left, x2: Q1_W - Q1_PAD.right, y1: yy, y2: yy }));
    s.append(svg("text", { class: "bs-axis bs-axis-enemy", x: Q1_PAD.left - 8, y: yy + 4, "text-anchor": "end" }, document.createTextNode("-" + fmtInt(Math.round(v)))));
  }

  // Y-axis section captions
  s.append(svg("text", { class: "bs-axis bs-axis-title", x: Q1_PAD.left, y: Q1_PAD.top - 8, "text-anchor": "start" },
    document.createTextNode("Party dmg / active fight (stacked)")));
  s.append(svg("text", { class: "bs-axis bs-axis-enemy", x: Q1_PAD.left, y: H - 4, "text-anchor": "start" },
    document.createTextNode("Enemy dmg / active fight (below 0)")));

  // Right Y-axis for active_fights(t)
  s.append(svg("text", { class: "bs-axis bs-axis-active", x: Q1_W - Q1_PAD.right + 6, y: Q1_PAD.top + 4, "text-anchor": "start" },
    document.createTextNode("n=" + g.maxActive)));
  s.append(svg("text", { class: "bs-axis bs-axis-active", x: Q1_W - Q1_PAD.right + 6, y: g.zeroY + 4, "text-anchor": "start" },
    document.createTextNode("0")));

  // Stacked bars per bin
  B.forEach((b, i) => {
    const bx = g.binX(i);
    let cum = 0;
    const layers = [
      { key: "physical", cls: "bs-layer-physical", v: b.physical },
      { key: "magical", cls: "bs-layer-magical", v: b.magical },
      { key: "addl", cls: "bs-layer-addl", v: b.addl },
      { key: "sc", cls: "bs-layer-sc", v: b.sc },
    ];
    let magTopY = g.zeroY;
    let scTopY = g.zeroY;
    for (const ly of layers) {
      if (ly.v > 0) {
        const yBot = g.yParty(cum);
        cum += ly.v;
        const yTop = g.yParty(cum);
        const h = Math.max(1, yBot - yTop);
        s.append(svg("rect", { class: ly.cls, x: bx, y: yTop, width: g.barW, height: h }));
        if (ly.key === "magical") magTopY = yTop;
        if (ly.key === "sc") scTopY = yTop;
      }
    }

    // Enemy damage bar below zeroY
    if (b.enemy > 0) {
      const eh = Math.max(1, g.yEnemy(b.enemy) - g.zeroY);
      s.append(svg("rect", { class: "bs-layer-enemy", x: bx, y: g.zeroY, width: g.barW, height: eh }));
    }

    // Point markers: Skillchain (circle on SC/top) & Magic Burst (diamond on Magical/top)
    const cx = g.centerX(i);
    if (b.sc_count > 0) {
      const sy = Math.max(Q1_PAD.top + 8, Math.min(g.zeroY - 6, scTopY < g.zeroY ? scTopY : g.yParty(b.party_total)));
      const scTip = "Skillchain (" + b.sc_count + (b.sc_avg ? ", avg " + fmtInt(Math.round(b.sc_avg)) : "") + "): "
        + b.sc_events.map((ev) => ev.actor + " " + ev.ability + " " + fmtInt(ev.value) + " @" + fmtElapsed(ev.t)).join("; ");
      const mk = svg("circle", { class: "bs-sc-marker", cx, cy: sy, r: 4.8 }, titled(scTip));
      s.append(mk);
    }
    if (b.mb_count > 0) {
      const my = Math.max(Q1_PAD.top + 8, Math.min(g.zeroY - 6, (magTopY < g.zeroY ? magTopY : g.yParty(b.party_total)) - (b.sc_count > 0 ? 11 : 0)));
      const r = 5.5;
      const pts = [cx + "," + (my - r), (cx + r) + "," + my, cx + "," + (my + r), (cx - r) + "," + my].join(" ");
      const mbTip = "Magic Burst (" + b.mb_count + (b.mb_avg ? ", avg " + fmtInt(Math.round(b.mb_avg)) : "") + "): "
        + b.mb.map((ev) => ev.actor + " " + ev.ability + (ev.value > 0 ? " " + fmtInt(ev.value) : " (enfeeble)") + " @" + fmtElapsed(ev.t)).join("; ");
      const mk = svg("polygon", { class: "bs-mb-marker", points: pts }, titled(mbTip));
      s.append(mk);
    }
  });

  // Active fights dashed line (secondary right axis)
  if (B.length > 1) {
    const pts = B.map((b, i) => [g.centerX(i), g.yActive(b.active_fights)]);
    s.append(svg("path", { class: "bs-active-line", d: pathOf(pts), fill: "none" }));
  }

  // X-axis ticks (elapsed time m:ss)
  const xAxisY = H - Q1_PAD.bottom;
  s.append(svg("line", { class: "bs-axisline", x1: Q1_PAD.left, x2: Q1_W - Q1_PAD.right, y1: xAxisY, y2: xAxisY }));
  const ticks = timelineTickIndexes(B.length, 12);
  for (const i of ticks) {
    const cx = g.centerX(i);
    s.append(svg("line", { class: "bs-tick", x1: cx, x2: cx, y1: xAxisY, y2: xAxisY + 4 }));
    s.append(svg("text", { class: "bs-axis", x: cx, y: xAxisY + 18, "text-anchor": "middle" },
      document.createTextNode(fmtElapsed(B[i].t_start))));
  }

  // Interactive hover columns (CSP-clean: updates readout bar + native SVG <title>)
  B.forEach((b, i) => {
    const tip = formatBinReadout(b);
    const col = svg("rect", {
      class: "bs-hover",
      x: Q1_PAD.left + i * g.slot,
      y: Q1_PAD.top,
      width: g.slot,
      height: g.ih,
      tabindex: "0",
      "aria-label": tip,
    }, titled(tip));
    if (onHover) {
      col.addEventListener("mouseenter", () => onHover(tip));
      col.addEventListener("focus", () => onHover(tip));
    }
    s.append(col);
  });

  return s;
}

function drawDotStrip(tl, onHover) {
  const dots = tl.dots || [];
  const B = tl.buckets || [];
  if (!dots.length || !B.length) return null;
  const rowH = 24;
  const gapY = 4;
  const topPad = 20;
  const botPad = 6;
  const H = topPad + dots.length * (rowH + gapY) + botPad;
  const iw = Q1_W - Q1_PAD.left - Q1_PAD.right;
  const slot = iw / B.length;
  const cellGap = Math.min(3, Math.max(1, slot * 0.1));
  const cellW = Math.max(3, slot - cellGap);

  const s = svg("svg", {
    class: "bs-chart bs-dot-strip",
    id: "bs-q1-dots",
    viewBox: "0 0 " + Q1_W + " " + H,
    role: "img",
    "aria-label": "DoT uptime strip aligned to elapsed fight time",
    preserveAspectRatio: "xMidYMid meet",
  });
  s.append(svg("text", { class: "bs-axis bs-axis-title", x: Q1_PAD.left, y: 13, "text-anchor": "start" },
    document.createTextNode("DoT uptime (% of active fights, aligned to t = 0:00)")));

  dots.forEach((d, ri) => {
    const ry = topPad + ri * (rowH + gapY);
    s.append(svg("text", { class: "bs-axis bs-dot-row-lbl", x: Q1_PAD.left - 8, y: ry + rowH / 2 + 4, "text-anchor": "end" },
      document.createTextNode(dotLabel(d))));
    d.bins.forEach((pct, bi) => {
      const b = B[bi];
      const cx = Q1_PAD.left + bi * slot + cellGap / 2;
      const tip = dotLabel(d) + " @ " + fmtElapsed(b.t_start) + "–" + fmtElapsed(b.t_end)
        + ": " + fmtPct(pct) + " (" + d.active_counts[bi] + "/" + b.active_fights + " active fights)";
      const rect = svg("rect", {
        class: "bs-dot-cell " + dotHeatClass(pct),
        x: cx,
        y: ry,
        width: cellW,
        height: rowH,
        rx: 2,
      }, titled(tip));
      if (onHover) rect.addEventListener("mouseenter", () => onHover(tip));
      s.append(rect);
      if (pct >= 10 && cellW >= 28) {
        s.append(svg("text", { class: "bs-dot-pct", x: cx + cellW / 2, y: ry + rowH / 2 + 3.5, "text-anchor": "middle" },
          document.createTextNode(Math.round(pct) + "%")));
      }
    });
    s.append(svg("text", { class: "bs-axis", x: Q1_W - Q1_PAD.right + 6, y: ry + rowH / 2 + 4, "text-anchor": "start" },
      document.createTextNode(Math.round(d.avg_uptime_pct) + "%")));
  });

  return s;
}

// ---------------------------------------------------------------- page
initPage("battle_stats", async ({ main, char }) => {
  const key = char.key;
  const state = { logs: [], from: "", to: "", enc: "all", q1Enemy: "", q1ShortOn: false, q1ShortSec: 15, token: 0 };
  let logInfo = { logs: [], folder: char.name + "-data/logs", maxBytes: MAX_LOG_BYTES_DEFAULT };

  main.append(el("div", { class: "page-intro" },
    el("h2", { class: "page-title", text: "Battle Stats" }),
    el("p", { class: "small", text: "Combat analysis for " + char.name + " — fight intensity over time (Q1) and trust lineup synergy (Q2), stored in the local character database from CharacterInfo (//ci log on) or uploaded Windower Logger .log files." })));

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
  const fmtBytes = (b) => {
    const n = Number(b) || 0;
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
    return (n / (1024 * 1024)).toFixed(2) + " MB";
  };
  const archInfo = el("span", { class: "small bs-archive-info", id: "bs-archive-info", text: "Archived logs: checking…" });
  const importBtn = el("button", { type: "button", class: "btn", id: "bs-import-logs", text: "Import pending logs" });
  const clearArchBtn = el("button", { type: "button", class: "btn danger", id: "bs-clear-archive", text: "Clear archived logs", disabled: true });
  const confirmText = el("span", { class: "small", id: "bs-archive-confirm-text" });
  const confirmYes = el("button", { type: "button", class: "btn danger", id: "bs-confirm-clear", text: "Delete archived files" });
  const confirmNo = el("button", { type: "button", class: "btn", id: "bs-cancel-clear", text: "Cancel" });
  const confirmBar = el("div", { class: "bs-archive-confirm hidden", id: "bs-archive-confirm", role: "alertdialog", "aria-label": "Confirm clearing archived logs" },
    confirmText, el("div", { class: "bs-archive-confirm-actions" }, confirmYes, confirmNo));
  const archiveStrip = el("div", { class: "bs-archive-strip", id: "bs-archive-strip" },
    archInfo, el("div", { class: "bs-archive-actions" }, importBtn, clearArchBtn));

  const controls = el("section", { class: "card bs-controls", id: "bs-controls" },
    el("div", { class: "bs-control-row" },
      el("label", { class: "bs-field" }, el("span", { text: "Log" }), selLog),
      el("label", { class: "bs-field" }, el("span", { text: "From" }), inFrom),
      el("label", { class: "bs-field" }, el("span", { text: "To" }), inTo),
      el("label", { class: "bs-field bs-field-wide" }, el("span", { text: "Encounter" }), selEnc),
      el("div", { class: "bs-field" }, el("span", { text: "Add logs" }), upBtn, fileIn)),
    archiveStrip,
    confirmBar,
    status);
  main.append(controls, msg, results);

  function renderArchiveStrip(arch) {
    const cnt = arch?.count || 0;
    const bytes = arch?.totalBytes || 0;
    archInfo.textContent = cnt
      ? "Archived logs on disk (" + char.name + "-data/logs/archive): " + plural(cnt, "file") + " (" + fmtBytes(bytes) + ")"
      : "Archived logs on disk: none (ingested logs are already stored in the database)";
    clearArchBtn.disabled = cnt === 0;
    if (cnt === 0) confirmBar.classList.add("hidden");
  }

  importBtn.addEventListener("click", async () => {
    clearMsg();
    importBtn.disabled = true;
    try {
      const r = await fetch("/api/ingest/import-logs", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-FFXI-Site": "1" },
        body: JSON.stringify({ character: key }),
      });
      if (!r.ok) { showMsg("warn", "Import failed.", "Server returned " + r.status + "."); return; }
      const d = await r.json();
      await refreshLogs();
      showMsg("info", "Import complete.", plural(d.logs_imported || 0, "log") + " imported and " + plural(d.logs_archived || 0, "file") + " archived.");
    } catch (e) { showMsg("warn", "Import failed.", "Could not reach the site."); }
    finally { importBtn.disabled = false; }
  });

  clearArchBtn.addEventListener("click", () => {
    const arch = logInfo.archive || { count: 0, totalBytes: 0 };
    if (!arch.count) return;
    confirmText.textContent = "Delete " + plural(arch.count, "archived .log file") + " (" + fmtBytes(arch.totalBytes) + ") from " + char.name + "-data/logs/archive? Battle stats in the database are kept.";
    confirmBar.classList.remove("hidden");
  });
  confirmNo.addEventListener("click", () => confirmBar.classList.add("hidden"));
  confirmYes.addEventListener("click", async () => {
    clearMsg();
    confirmYes.disabled = true;
    try {
      const r = await fetch("/api/logs/archive/clear?c=" + encodeURIComponent(key), {
        method: "POST",
        headers: { "X-FFXI-Site": "1" },
      });
      if (!r.ok) { showMsg("warn", "Could not clear archived logs.", "Server returned " + r.status + "."); return; }
      const d = await r.json();
      confirmBar.classList.add("hidden");
      await refreshLogs();
      showMsg("info", "Archived logs cleared.", "Removed " + plural(d.deleted || 0, "file") + " (" + fmtBytes(d.freedBytes || 0) + ") from disk. Database records were kept.");
    } catch (e) { showMsg("warn", "Could not clear archived logs.", "Could not reach the site."); }
    finally { confirmYes.disabled = false; }
  });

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
    renderArchiveStrip(logInfo.archive);
    fillLogSelect();
    await refresh();
  }

  selLog.addEventListener("change", () => { state.logs = selLog.value === "all" ? [] : [selLog.value]; state.enc = "all"; state.q1Enemy = ""; refresh(); });
  inFrom.addEventListener("change", () => { state.from = inFrom.value; state.enc = "all"; state.q1Enemy = ""; refresh(); });
  inTo.addEventListener("change", () => { state.to = inTo.value; state.enc = "all"; state.q1Enemy = ""; refresh(); });
  selEnc.addEventListener("change", () => { state.enc = selEnc.value; state.q1Enemy = ""; refresh(false); });

  function emptyState() {
    results.replaceChildren(
      callout("info", "No battle logs yet for " + char.name + ".",
        "Type //ci log on in game and CharacterInfo saves every chat and battle line to " + logInfo.folder + " as you play, with timestamps and no other addon. Log files from Windower's Logger plugin work too: upload them with the button above or copy them into that folder."),
      el("section", { class: "card bs-empty", id: "bs-empty" },
        el("h3", { text: "How to get your first answers" }),
        el("ol", { class: "bs-steps" },
          el("li", { text: "In game, type //ci log on once (it stays on until you type //ci log off), then play a few fights. Update CharacterInfo and reload it with //lua reload characterinfo first if the command is unknown." }),
          el("li", { text: "The log " + char.name + "_YYYY.MM.DD.log appears in " + logInfo.folder + "; reload this page to see it. Already have Windower Logger .log files? Upload them here or drop them into the same folder." }),
          el("li", { text: "This page then shows when your fights heated up (Q1) and which trust lineups work best (Q2)." })),
        el("p", { class: "small", text: TIMESTAMP_TIP })));
    status.textContent = "No logs found.";
    selEnc.replaceChildren(el("option", { value: "all", text: "All fights" }));
  }

  async function refresh(refit = true) {
    const token = ++state.token;
    if (!logInfo.logs.length) { emptyState(); return; }
    const qStats = buildQuery({ logs: state.logs, from: state.from, to: state.to, enc: state.enc });
    const qTl = buildQuery({ logs: state.logs, from: state.from, to: state.to, enc: state.enc, enemy: state.q1Enemy, min_dur: state.q1ShortOn ? state.q1ShortSec : 0 });
    let stats, timeline;
    try {
      [stats, timeline] = await Promise.all([getJSON(api(key, "stats", qStats)), getJSON(api(key, "timeline", qTl))]);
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
    draw(stats, timeline);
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
    const q2Host = el("div", { id: "bs-q2-host" }, q2Section(curve0 && curve0.q2 ? curve0.q2 : stats.q2));
    const onTimelineUpdate = (tl) => {
      q2Host.replaceChildren(q2Section(tl && tl.q2 ? tl.q2 : stats.q2));
    };
    results.replaceChildren(metrics, q1Section(stats, curve0, onTimelineUpdate), q2Host);
  }
  const m = (val, label, detail) => el("div", { class: "metric" }, el("div", { class: "metric-val", text: val }), el("div", { class: "metric-label", text: label }), el("div", { class: "metric-detail", text: detail }));

  // ---- Q1 (v1.2.0: Per-mob synced fight timeline)
  function q1Section(stats, tl0, onTimelineUpdate) {
    const host = el("div", { class: "bs-q1-body" });
    const enemySel = el("select", { id: "bs-q1-enemy", "aria-label": "Enemy" });
    const fillEnemies = (tl) => {
      const list = (tl && tl.enemies) || [];
      enemySel.replaceChildren(...list.map((e) => el("option", { value: e.name, text: timelineEnemyOptionText(e) })));
      if (tl && tl.enemy) {
        enemySel.value = tl.enemy;
        state.q1Enemy = tl.enemy;
      }
    };

    const shortChk = el("input", { type: "checkbox", id: "bs-q1-short-toggle" });
    shortChk.checked = state.q1ShortOn;
    const shortSec = el("select", { id: "bs-q1-short-sec", "aria-label": "Short-kill threshold" },
      ...[10, 15, 20, 30, 60].map((v) => el("option", { value: String(v), text: "< " + v + "s" })));
    shortSec.value = String(state.q1ShortSec);
    shortSec.disabled = !state.q1ShortOn;

    const paint = (tl) => {
      fillEnemies(tl);
      const c = q1TimelineConclusion(tl);
      const kids = [conclusion(c, "bs-q1-conclusion")];
      const s = tl.summary || {};

      // Duration & fight summary chips
      if (s && s.total_fights) {
        const chips = [
          el("span", { class: "bs-chip", id: "bs-q1-chip-fights" }, el("strong", { text: plural(s.included_fights, "fight") }), " included"),
        ];
        if (s.skipped_null_ts > 0) {
          chips.push(el("span", { class: "bs-chip bs-chip-warn", id: "bs-q1-chip-skipped" }, el("strong", { text: String(s.skipped_null_ts) }), " skipped (no timestamps)"));
        }
        if (s.excluded_short > 0) {
          chips.push(el("span", { class: "bs-chip", id: "bs-q1-chip-short" }, el("strong", { text: String(s.excluded_short) }), " short (<" + tl.min_dur_filter + "s) excluded"));
        }
        if (!tl.empty) {
          chips.push(
            el("span", { class: "bs-chip" }, "Median ", el("strong", { text: fmtElapsed(s.median_dur) }), " · Avg ", el("strong", { text: fmtElapsed(s.avg_dur) })),
            el("span", { class: "bs-chip" }, "Range ", el("strong", { text: fmtElapsed(s.min_dur) + "–" + fmtElapsed(s.max_dur) })),
            el("span", { class: "bs-chip" }, "Bins ", el("strong", { text: tl.step + "s" })),
          );
          const mk = tl.markers || {};
          if (mk.mb_count > 0) {
            chips.push(el("span", { class: "bs-chip bs-chip-mb" }, "MB ", el("strong", { text: String(mk.mb_count) }), mk.mb_avg ? " (avg " + fmtInt(Math.round(mk.mb_avg)) + ")" : ""));
          }
          if (mk.sc_count > 0) {
            chips.push(el("span", { class: "bs-chip bs-chip-sc" }, "SC ", el("strong", { text: String(mk.sc_count) }), mk.sc_avg ? " (avg " + fmtInt(Math.round(mk.sc_avg)) + ")" : ""));
          }
        }
        kids.push(el("div", { class: "bs-chips bs-q1-summary", id: "bs-q1-summary" }, chips));
      }

      if (tl.empty) {
        if (tl.reason === "no_timestamps") {
          kids.push(el("p", { class: "small bs-note", id: "bs-ts-note", text: TIMESTAMP_TIP }));
        }
        host.replaceChildren(...kids);
        return;
      }

      const readout = el("div", { class: "bs-hover-readout", id: "bs-q1-readout", text: "Hover or focus any time bin to inspect per-active-fight damage, Magic Bursts, Skillchains, and DoT uptime." });
      const setReadout = (txt) => { readout.textContent = txt; };

      const chartWrap = el("div", { class: "bs-chart-wrap" }, drawTimeline(tl, c.headline, setReadout));
      const dotSvg = drawDotStrip(tl, setReadout);
      if (dotSvg) {
        chartWrap.append(dotSvg);
      } else {
        chartWrap.append(el("p", { class: "small bs-dot-empty", id: "bs-q1-dot-empty", text: "No tracked DoTs (Dia, Bio, Poison, Elemental DoTs, Helix) were cast on " + tl.enemy + " in these fights." }));
      }
      kids.push(chartWrap, readout);

      kids.push(el("div", { class: "bs-legend" },
        el("span", { class: "bs-key physical", text: "Physical (melee / ranged / WS)" }),
        el("span", { class: "bs-key magical", text: "Magical (spells)" }),
        el("span", { class: "bs-key addl", text: "Additional effect" }),
        el("span", { class: "bs-key sc-layer", text: "Skillchain" }),
        el("span", { class: "bs-key enemy", text: "Enemy damage dealt" }),
        el("span", { class: "bs-key active-line", text: "Active fights n(t)" }),
        el("span", { class: "bs-key mb-mk", text: "Magic Burst" }),
        el("span", { class: "bs-key sc-mk", text: "Skillchain marker" })));

      kids.push(el("p", { class: "small bs-note", id: "bs-dot-note", text: "Bins are averaged by active_fights(t) — fights still running at elapsed time t. DoT uptime is derived from cast / infliction to wear-off / defeat log lines; FFXI battle logs do not emit periodic DoT tick damage lines." }));

      host.replaceChildren(...kids);
    };

    const reloadTimeline = async () => {
      state.q1Enemy = enemySel.value;
      state.q1ShortOn = shortChk.checked;
      state.q1ShortSec = Number(shortSec.value) || 15;
      shortSec.disabled = !state.q1ShortOn;
      const q = buildQuery({
        logs: state.logs,
        from: state.from,
        to: state.to,
        enc: state.enc,
        enemy: state.q1Enemy,
        min_dur: state.q1ShortOn ? state.q1ShortSec : 0,
      });
      try {
        const tl = await getJSON(api(key, "timeline", q));
        paint(tl);
        if (onTimelineUpdate) onTimelineUpdate(tl);
      } catch (e) {
        showMsg("warn", "Could not read the logs.", String(e.message || e));
      }
    };

    enemySel.addEventListener("change", reloadTimeline);
    shortChk.addEventListener("change", reloadTimeline);
    shortSec.addEventListener("change", reloadTimeline);

    paint(tl0);
    return section("bs-q1", "1", "Per-mob synced fight timeline",
      el("p", { class: "small bs-ask", text: "Every timestamped fight against the selected enemy aligned to t = 0:00, averaged by active fights at each elapsed bin, with Magic Burst / Skillchain markers and DoT uptime." }),
      el("div", { class: "bs-q1-controls" },
        el("label", { class: "bs-field bs-field-wide" }, el("span", { text: "Enemy" }), enemySel),
        el("div", { class: "bs-short-filter" },
          el("label", { class: "bs-check-lbl" }, shortChk, el("span", { text: "Exclude short kills" })),
          shortSec)),
      host);
  }

  // ---- Q2 (v1.4.0: descriptive per-enemy lineup results, timestamped-only when available)
  function q2Section(q2) {
    const info = q2EnemySummary(q2);
    const trustsHref = "trusts.html?c=" + encodeURIComponent(key) + "#lineups";
    const kids = [
      el("p", { class: "small bs-ask" },
        "Recorded trust lineup results from your logs for ",
        el("strong", { text: info.enemy || "this selection" }),
        info.isTime ? " (timestamped fights only). " : " (events per kill fallback). ",
        el("a", { href: trustsHref, class: "bs-trusts-link", text: "Plan and compare theoretical lineups on the Trusts page →" })
      ),
    ];

    if (info.skipped > 0) {
      kids.push(el("div", { class: "bs-chips bs-q2-chips" },
        el("span", { class: "bs-chip", id: "bs-q2-chip-fights" }, el("strong", { text: plural(q2.fights || 0, "fight") }), " included"),
        el("span", { class: "bs-chip bs-chip-warn", id: "bs-q2-chip-skipped" }, el("strong", { text: String(info.skipped) }), " without timestamps skipped")
      ));
    }

    if (!info.lineups.length) {
      kids.push(el("p", { class: "empty", text: info.headline }));
      return section("bs-q2", "2", info.heading, ...kids);
    }

    const concl = { headline: info.headline, lines: info.lines.filter((l) => !l.includes("without timestamps skipped")) };
    const block = el("div", { class: "bs-tier", "data-enemy": info.enemy || "" }, conclusion(concl, "bs-q2-conclusion"));

    const cols = info.isTime
      ? [
          { key: "rank", label: "#", num: true },
          { key: "lineup", label: "Trust lineup" },
          { key: "fights", label: "Fights", num: true },
          { key: "kills", label: "Kills", num: true },
          { key: "median_secs", label: "Median s / kill", num: true, render: (r) => r.median_secs !== null && r.median_secs !== undefined ? r.median_secs + "s" : "—" },
          { key: "avg_secs", label: "Avg s / kill", num: true, render: (r) => r.avg_secs !== null && r.avg_secs !== undefined ? r.avg_secs + "s" : "—" },
          { key: "taken", label: "Damage taken / kill", num: true, render: (r) => fmtInt(r.taken) },
          { key: "deaths", label: "Deaths", num: true, render: (r) => fmtInt(r.deaths) },
        ]
      : [
          { key: "rank", label: "#", num: true },
          { key: "lineup", label: "Trust lineup" },
          { key: "fights", label: "Fights", num: true },
          { key: "kills", label: "Kills", num: true },
          { key: "pace", label: "Battle events / kill", num: true, render: (r) => fmtInt(r.pace) },
          { key: "taken", label: "Damage taken / kill", num: true, render: (r) => fmtInt(r.taken) },
          { key: "deaths", label: "Deaths", num: true, render: (r) => fmtInt(r.deaths) },
        ];

    const rows = info.lineups.map((l, i) => ({
      rank: i + 1,
      lineup: lineupName(l.trusts),
      fights: l.fights,
      kills: l.kills,
      median_secs: l.median_secs_per_kill,
      avg_secs: l.secs_per_kill,
      pace: l.pace,
      taken: l.taken_per_kill,
      deaths: l.deaths || 0,
    }));
    block.append(dataTable(cols, rows));

    info.lineups.slice(0, 4).forEach((l, i) => {
      const mem = (l.members || []).map((x) => ({ ...x }));
      block.append(el("details", { class: "bs-details bs-lineup", open: i === 0 },
        el("summary", { text: "Who did what: " + lineupName(l.trusts) }),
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
    return section("bs-q2", "2", info.heading, ...kids);
  }

  // ---- start
  try {
    logInfo = await getJSON(api(key, "logs"));
  } catch (e) { showMsg("warn", "Could not read the logs folder.", String(e.message || e)); return; }
  renderArchiveStrip(logInfo.archive);
  fillLogSelect();
  await refresh();
}, { autoRefresh: false });
