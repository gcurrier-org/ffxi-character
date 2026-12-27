// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Battle Stats: pure helpers (no DOM). Every section leads with a plain-English conclusion built here from the server's numbers.

export const TIER_LABEL = { field: "Field / CP", nm: "NM (named enemy)", bf: "Battlefield / BCNM" };
export const TIMESTAMP_TIP = "These logs have no [HH:MM:SS] stamps, so the chart steps through battle events. For a real clock, type //ci log on in game: CharacterInfo then saves a stamped log for you. (A standalone Windower Logger file needs <AddTimestamp>true</AddTimestamp> and <TimestampFormat>[%H:%M:%S] </TimestampFormat> in the Logger settings.)";

export function fmtInt(n) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return Math.round(n).toLocaleString("en-US");
}

export function fmtPct(n, digits = 0) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toFixed(digits) + "%";
}

export function fmtClock(sec) {
  if (sec === null || sec === undefined) return "";
  const s = ((Math.floor(sec) % 86400) + 86400) % 86400;
  const p = (x) => String(x).padStart(2, "0");
  return p(Math.floor(s / 3600)) + ":" + p(Math.floor((s % 3600) / 60)) + ":" + p(s % 60);
}

export function fmtDur(sec) {
  if (sec === null || sec === undefined) return "";
  const s = Math.round(sec);
  if (s < 60) return s + "s";
  const m = Math.floor(s / 60);
  return m + "m " + String(s % 60).padStart(2, "0") + "s";
}

export function plural(n, one, many) {
  return n + " " + (n === 1 ? one : many || one + "s");
}

export function joinNames(list) {
  const a = (list || []).filter(Boolean);
  if (a.length === 0) return "no trusts";
  if (a.length === 1) return a[0];
  if (a.length === 2) return a[0] + " and " + a[1];
  return a.slice(0, -1).join(", ") + " and " + a[a.length - 1];
}

// ---------- Q1 ----------
export function isTimeMode(curve) {
  return !!curve && curve.mode === "time";
}

/** x-axis label for bucket i: the real clock when the log has timestamps, else the battle-event numbers. */
export function xLabel(curve, i) {
  const b = curve.buckets[i];
  if (!b) return "";
  if (isTimeMode(curve)) {
    let k = i;
    while (k >= 0 && curve.buckets[k].clock === null) k--;
    return k >= 0 ? fmtClock(curve.buckets[k].clock) : "";
  }
  return String(i * curve.step + 1);
}

/** Where bucket i is, in words. */
export function whereText(curve, i) {
  if (isTimeMode(curve)) return "the " + curve.step + "-second window starting " + xLabel(curve, i);
  const a = i * curve.step + 1;
  return "battle events " + fmtInt(a) + "–" + fmtInt(a + curve.step - 1);
}

export function inWindow(curve, i) {
  return (curve.sync || []).find((w) => i >= w.from && i <= w.to) || null;
}

export function syncText(w) {
  const bits = [];
  if (w.sc) bits.push((w.sc_names && w.sc_names.length ? w.sc_names.join(" / ") + " " : "") + (w.sc === 1 ? "skillchain" : w.sc + " skillchains"));
  if (w.mb) bits.push(w.mb === 1 ? "a magic burst" : w.mb + " magic bursts");
  if (w.ws) bits.push(w.ws === 1 ? "1 weapon skill" : w.ws + " weapon skills");
  return joinNames(bits);
}

export function q1Conclusion(curve) {
  if (!curve || curve.empty || !curve.buckets.length) {
    return { headline: "No fights to chart in this selection yet.", lines: [], note: null };
  }
  const B = curve.buckets;
  const lines = [];
  const p = curve.peak_party;
  let headline = "Your party peaked at " + fmtInt(B[p].party) + " damage in " + whereText(curve, p);
  const w = inWindow(curve, p);
  if (w) headline += ", during a " + syncText(w) + " cluster";
  else if (B[p].top_party) headline += ", led by " + B[p].top_party[1] + "'s " + B[p].top_party[2] + " (" + fmtInt(B[p].top_party[0]) + ")";
  headline += ".";
  const e = curve.peak_enemy;
  if (e !== null && e !== undefined && B[e].enemy > 0) {
    let s = "The biggest enemy burst hit " + fmtInt(B[e].enemy) + " damage in " + whereText(curve, e);
    const t = B[e].top_enemy;
    if (t) s += " (heaviest hit: " + t[1] + "'s " + t[2] + " for " + fmtInt(t[0]) + " on " + t[3] + ")";
    headline += " " + s + ".";
  } else {
    headline += " Nothing hit back hard enough to show a danger spike.";
  }
  if (curve.enemy_total > 0) {
    lines.push("Overall your party dealt " + fmtInt(curve.party_total) + " damage and took " + fmtInt(curve.enemy_total) + ", about " + (curve.party_total / curve.enemy_total).toFixed(1) + " to 1.");
  }
  if (curve.sync && curve.sync.length) {
    const top = curve.sync[0];
    const total = curve.sync_total || curve.sync.length;
    lines.push(plural(total, "in-sync window") + (total > curve.sync.length ? " (the " + curve.sync.length + " biggest are marked)" : "") + ": the best was " + whereText(curve, top.from) + " — " + syncText(top) + " together for " + fmtInt(top.party) + " damage.");
  } else {
    lines.push("No in-sync window stood out: weapon skills, skillchains and magic bursts rarely landed together.");
  }
  if (curve.spikes && curve.spikes.length > 1) lines.push(plural(curve.spikes.length, "enemy danger spike") + " stood out above the usual pace.");
  const note = isTimeMode(curve) ? null : TIMESTAMP_TIP;
  return { headline, lines, note };
}

/** Plot geometry for the dual-series chart. Returns the points of both series and the scale. */
export function curveGeometry(curve, width, height, pad) {
  const B = curve.buckets;
  const n = B.length;
  const iw = width - pad.left - pad.right;
  const ih = height - pad.top - pad.bottom;
  const max = Math.max(1, ...B.map((b) => Math.max(b.party, b.enemy)));
  const step = n > 1 ? iw / (n - 1) : 0;
  const x = (i) => pad.left + (n > 1 ? i * step : iw / 2);
  const y = (v) => pad.top + ih - (v / max) * ih;
  return {
    max, x, y, iw, ih, slot: n > 0 ? iw / n : iw,
    party: B.map((b, i) => [x(i), y(b.party)]),
    enemy: B.map((b, i) => [x(i), y(b.enemy)]),
  };
}

export function pathOf(points) {
  return points.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
}

export function areaOf(points, baseY) {
  if (!points.length) return "";
  const first = points[0], last = points[points.length - 1];
  return pathOf(points) + " L" + last[0].toFixed(1) + " " + baseY.toFixed(1) + " L" + first[0].toFixed(1) + " " + baseY.toFixed(1) + " Z";
}

export function niceMax(v) {
  if (v <= 0) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  const f = v / p;
  const m = f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10;
  return m * p;
}

export function tickIndexes(n, want = 6) {
  if (n <= 0) return [];
  if (n <= want) return Array.from({ length: n }, (_, i) => i);
  const out = [];
  for (let k = 0; k < want; k++) out.push(Math.round((k * (n - 1)) / (want - 1)));
  return [...new Set(out)];
}

/**
 * Evenly spaced x-axis bucket indexes for the Q1 synced timeline chart (v1.4.0).
 * Uses a uniform integer stride so evenly-spaced time labels (like 0:20 on 5s bins) are never skipped.
 */
export function timelineTickIndexes(n, maxTicks = 12) {
  if (n <= 0) return [];
  const cap = Math.max(2, Number(maxTicks) || 12);
  if (n <= cap) return Array.from({ length: n }, (_, i) => i);
  const stride = Math.max(1, Math.ceil((n - 1) / (cap - 1)));
  const out = [];
  for (let i = 0; i < n; i += stride) out.push(i);
  return out;
}

// ---------- Q2 ----------
export function lineupName(trusts) {
  return joinNames(trusts);
}

export function metricUnit(q2) {
  return q2.metric === "seconds per kill" ? "seconds" : "battle events";
}

function paceOf(l, q2) {
  return q2.metric === "seconds per kill" ? l.secs_per_kill : l.pace;
}

export function q2Conclusion(tier, q2, main) {
  const unit = metricUnit(q2);
  const L = tier.lineups;
  const job = main ? main + " " : "";
  if (!L.length) return { headline: "No kills logged in " + tier.label + " yet.", lines: [] };
  const solid = L.filter((l) => l.fights >= 2);
  const lines = [];
  let headline;
  if (solid.length >= 2) {
    const best = solid[0], next = solid[1];
    const a = paceOf(best, q2), b = paceOf(next, q2);
    headline = "For " + job + "in " + tier.label + " content, " + lineupName(best.trusts) + " cleared fastest: " + fmtInt(a) + " " + unit + " per kill over " + plural(best.fights, "fight") +
      ", versus " + fmtInt(b) + " for " + lineupName(next.trusts) + " (" + plural(next.fights, "fight") + ").";
    if (best.taken_per_kill <= next.taken_per_kill) lines.push("It also took less damage per kill (" + fmtInt(best.taken_per_kill) + " vs " + fmtInt(next.taken_per_kill) + ").");
    else lines.push("It took more damage per kill than the runner-up (" + fmtInt(best.taken_per_kill) + " vs " + fmtInt(next.taken_per_kill) + "), so speed was not free.");
    if (best.enemies.join("|") !== next.enemies.join("|")) lines.push("The two lineups faced different enemies (" + joinNames(best.enemies.slice(0, 2)) + " vs " + joinNames(next.enemies.slice(0, 2)) + "), so treat the comparison as rough.");
    if (best.fights < 3) lines.push("Small sample: " + plural(best.fights, "fight") + " for the top lineup, so treat this as a hint.");
  } else if (solid.length === 1) {
    const only = solid[0];
    headline = "In " + tier.label + " content " + lineupName(only.trusts) + " is the only lineup with two or more fights (" + plural(only.fights, "fight") + ", " + fmtInt(paceOf(only, q2)) + " " + unit + " per kill), so there is nothing solid to compare it with yet.";
    if (L.length > 1) lines.push(plural(L.length - 1, "other lineup") + " " + (L.length === 2 ? "has" : "have") + " a single fight so far. More logs will settle it for " + job.trim() + ".");
  } else {
    headline = "In " + tier.label + " content each lineup has only one fight so far, so there is nothing solid to compare yet.";
    lines.push("Add more logs from the same content and the best lineup for " + (job ? job : "your job ") + "will show up here.");
  }
  for (const e of tier.by_enemy || []) {
    const q = e.lineups.filter((l) => l.fights >= 2);
    if (q.length < 2) continue;
    const x = q[0], y = q[1];
    lines.push("Against " + e.enemy + ": " + lineupName(x.trusts) + " (" + plural(x.fights, "fight") + ", " + fmtInt(paceOf(x, q2)) + " " + unit + " per kill) beat " + lineupName(y.trusts) + " (" + plural(y.fights, "fight") + ", " + fmtInt(paceOf(y, q2)) + ").");
  }
  return { headline, lines };
}
export function q2Intro(q2) {
  return q2.metric === "seconds per kill"
    ? "Lineups are ranked by seconds per kill (real log time)."
    : "This log has no timestamps, so lineups are ranked by battle events per kill, a rough speed measure.";
}


/**
 * Descriptive, strictly historical summary for Battle Stats Q2 ("Lineup results vs. <mob>").
 * Never claims a lineup "works best" or "would have been better/quicker".
 */
export function q2EnemySummary(q2) {
  const enemy = q2?.enemy || null;
  const heading = enemy ? "Lineup results vs. " + enemy : "Lineup results";
  const lineups = Array.isArray(q2?.lineups) ? q2.lineups : [];
  const isTime = q2?.metric === "seconds per kill";
  const skipped = Number(q2?.skipped_no_ts) || 0;
  const lines = [];

  if (skipped > 0) {
    lines.push(plural(skipped, "fight") + " without timestamps skipped.");
  }
  if (!isTime && lineups.length > 0) {
    lines.push("None of the recorded fights against " + (enemy || "this enemy") + " have timestamps, so results are shown in battle events per kill.");
  }

  let headline;
  if (!lineups.length) {
    headline = enemy
      ? "No kills recorded against " + enemy + " in this selection yet."
      : "No kills recorded in this selection yet.";
  } else if (lineups.length === 1) {
    headline = "Only 1 lineup recorded against this enemy — nothing to compare yet.";
  } else {
    const first = lineups[0];
    const second = lineups[1];
    if (isTime && first.median_secs_per_kill !== null && second.median_secs_per_kill !== null) {
      const diff = Math.round((second.median_secs_per_kill - first.median_secs_per_kill) * 10) / 10;
      const totalFights = first.fights + second.fights;
      if (diff > 0) {
        headline = "In your logs, " + lineupName(first.trusts) + " had a median kill time " + diff + "s faster than " +
          lineupName(second.trusts) + " across " + plural(totalFights, "fight") + " (" +
          first.median_secs_per_kill + "s vs " + second.median_secs_per_kill + "s).";
      } else {
        headline = "In your logs, " + lineupName(first.trusts) + " and " + lineupName(second.trusts) +
          " recorded the same median kill time (" + first.median_secs_per_kill + "s) across " + plural(totalFights, "fight") + ".";
      }
    } else if (first.pace !== null && second.pace !== null) {
      const diff = Math.round((second.pace - first.pace) * 10) / 10;
      const totalFights = first.fights + second.fights;
      headline = "In your logs, " + lineupName(first.trusts) + " averaged " + fmtInt(first.pace) +
        " battle events per kill vs " + fmtInt(second.pace) + " for " + lineupName(second.trusts) +
        " across " + plural(totalFights, "fight") + (diff > 0 ? " (" + diff + " fewer events/kill)." : ".");
    } else {
      headline = plural(lineups.length, "lineup") + " recorded against " + (enemy || "this enemy") + " in your logs.";
    }
  }

  return { heading, headline, lines, isTime, skipped, enemy, lineups };
}
// ---------- Q3 ----------
export function q3Leader(cat) {
  if (!cat.rank.length) return { headline: "No " + cat.label.toLowerCase() + " damage in this selection.", lines: [] };
  const t = cat.rank[0];
  const who = t.members && t.members.length ? " (" + joinNames(t.members) + ")" : "";
  let headline = t.job + who + " is best at " + cat.label.toLowerCase() + ": " + fmtInt(t.per_fight) + " per fight, " + fmtPct(t.share) + " of the party's " + cat.label.toLowerCase() + " damage.";
  const lines = [];
  if (cat.rank.length > 1) lines.push("Next: " + cat.rank[1].job + " with " + fmtInt(cat.rank[1].per_fight) + " per fight.");
  if (t.fights < 3) lines.push("Seen in only " + plural(t.fights, "fight") + ".");
  return { headline, lines };
}

export function q3Overview(q3) {
  const wins = {};
  for (const c of q3.leaders) if (c.rank.length && c.key !== "other") (wins[c.rank[0].job] = wins[c.rank[0].job] || []).push(c.label.toLowerCase());
  const parts = Object.entries(wins).map(([j, cats]) => j + " leads " + joinNames(cats));
  let headline = parts.length ? parts.join("; ") + "." : "No damage dealt in this selection.";
  const lines = [];
  if (q3.job_count <= 1) lines.push("Only one job appears in this selection; more jobs show up here automatically as more logs are added.");
  const cj = q3.char_jobs || [];
  if (cj.length > 1) lines.push("Your job changed during these logs (" + cj.join(", then ") + "); each fight is credited to the job you were on at that time, from job_history.json.");
  if (q3.main_job === null) lines.push("Your character's job is not on file yet (status.json has no main job), so your damage is listed under Unknown. Reload the CharacterInfo addon in game (//lua reload characterinfo) to record it.");
  return { headline, lines };
}

// ---------- Q4 ----------
export function q4Conclusion(q4) {
  if (!q4.members.length && !q4.healers.length) return { headline: "Nothing hit the party in this selection.", lines: [] };
  const lines = [];
  const char = q4.members.find((m) => m.is_char);
  const tank = q4.members.slice().sort((a, b) => b.faced - a.faced)[0];
  let headline = "";
  if (char) {
    headline = char.name + " took " + fmtPct(char.share) + " of the enemy damage (" + fmtInt(char.taken) + " of " + fmtInt(q4.total_taken) + ")";
    if (tank && !tank.is_char) headline += "; " + tank.name + " drew the most attacks (" + fmtInt(tank.faced) + ") and avoided " + fmtPct(tank.avoid_pct) + " of them.";
    else headline += ".";
  } else if (tank) {
    headline = tank.name + " drew the most attacks (" + fmtInt(tank.faced) + ") and avoided " + fmtPct(tank.avoid_pct) + " of them.";
  }
  const h = q4.healers[0];
  if (h) {
    const ratio = q4.total_taken ? Math.round((100 * q4.total_healed) / q4.total_taken) : null;
    lines.push(h.name + " carried the healing: " + fmtInt(h.hp) + " HP in " + plural(h.casts, "cast") + " (about " + fmtInt(h.avg) + " each). The party healed " + fmtInt(q4.total_healed) + " HP against " + fmtInt(q4.total_taken) + " damage taken" + (ratio !== null ? " — " + ratio + "% of it." : "."));
  }
  const r = q4.removers[0];
  if (r) lines.push(r.name + " removed " + plural(r.n, "status effect") + " (" + r.spells.slice(0, 3).map((s) => s.name + " x" + s.n).join(", ") + ").");
  const t = q4.top_hits[0];
  if (t) lines.push("Heaviest single hit: " + fmtInt(t.amt) + " on " + t.victim + " from " + t.src + "'s " + t.move + ".");
  if (q4.kos.length) lines.push(plural(q4.kos.length, "party member") + " knocked out: " + q4.kos.map((k) => k.victim + " (by " + (k.by || "an enemy") + ")").join(", ") + ".");
  else lines.push("Nobody in the party was knocked out.");
  return { headline, lines };
}

// ---------- Q5 ----------
export function reliability(rate, n) {
  if (n < 5 || rate === null || rate === undefined) return { cls: "mute", text: "too few casts" };
  if (rate >= 85) return { cls: "ok", text: "reliable" };
  if (rate >= 60) return { cls: "warn", text: "mostly lands" };
  return { cls: "bad", text: "often resisted" };
}

export function q5Conclusion(q5) {
  if (!q5.total) return { headline: "No enfeebles or DoTs were cast at enemies in this selection.", lines: [] };
  const lines = [];
  const rated = q5.spells.filter((s) => s.n >= 5);
  let headline = "Your debuffs landed " + fmtPct(q5.rate) + " of the time (" + fmtInt(q5.land) + " of " + fmtInt(q5.total) + " casts).";
  if (rated.length) {
    const sorted = rated.slice().sort((a, b) => b.rate - a.rate || b.n - a.n);
    const best = sorted[0], worst = sorted[sorted.length - 1];
    headline += " " + best.spell + " was the most reliable (" + fmtPct(best.rate) + " over " + best.n + " casts)";
    if (worst.spell !== best.spell) headline += " and " + worst.spell + " the most resisted (" + fmtPct(worst.rate) + " over " + worst.n + ")";
    headline += ".";
  }
  const tiers = Object.values(q5.tiers || {});
  if (tiers.length > 1) lines.push("By content: " + tiers.map((t) => t.label + " " + fmtPct(t.rate) + " (" + t.n + " casts)").join(", ") + ".");
  else if (tiers.length === 1) lines.push("Only " + tiers[0].label + " enemies were debuffed in this selection, so there is no tier comparison yet.");
  const bad = q5.spells.filter((s) => s.n >= 5 && s.rate < 60).map((s) => s.spell);
  if (bad.length) lines.push("Resisted often: " + joinNames(bad) + ".");
  return { headline, lines };
}

// ---------- controls ----------
export function encounterGroups(encs) {
  const g = { bf: [], area: [], enemy: [] };
  for (const e of encs || []) (g[e.kind] || (g[e.kind] = [])).push(e);
  return [
    ["Battlefields", g.bf],
    ["Areas", g.area],
    ["Enemies", g.enemy],
  ].filter(([, list]) => list.length);
}

export function encounterText(e) {
  const kills = e.kills ? plural(e.kills, "kill") : "no kills";
  return e.label + " — " + plural(e.fights, "fight") + ", " + kills;
}

export function fightText(f) {
  const bits = [f.n + ". " + (f.enemies.length ? f.enemies.slice(0, 2).join(" & ") : f.label)];
  if (f.clock !== null && f.clock !== undefined) bits.push(fmtClock(f.clock));
  if (f.seconds !== null && f.seconds !== undefined) bits.push(fmtDur(f.seconds));
  bits.push(fmtInt(f.party_dmg) + " dmg dealt");
  return bits.join(" · ");
}

export const MAX_LOG_BYTES_DEFAULT = 32 * 1024 * 1024;

export function logPrecheck(file, maxBytes = MAX_LOG_BYTES_DEFAULT) {
  const name = (file && file.name) || "";
  if (!/\.log$/i.test(name)) return name + ": only .log files (saved by CharacterInfo or Windower's Logger) can be added here.";
  if (!/^[A-Za-z0-9][A-Za-z0-9 _.()+-]{0,95}\.log$/.test(name)) return name + ": rename the file (letters, numbers, spaces and _ . ( ) + - only, under 100 characters).";
  if (file.size === 0) return name + ": the file is empty.";
  if (file.size > maxBytes) return name + ": larger than " + Math.round(maxBytes / 1048576) + " MB.";
  return null;
}

export function buildQuery(sel) {
  const q = new URLSearchParams();
  if (sel.logs && sel.logs.length) q.set("logs", sel.logs.join(","));
  if (sel.from) q.set("from", sel.from);
  if (sel.to) q.set("to", sel.to);
  if (sel.enc && sel.enc !== "all") q.set("enc", sel.enc);
  if (sel.fight && sel.fight !== "all") q.set("fight", sel.fight);
  if (sel.enemy) q.set("enemy", sel.enemy);
  if (sel.min_dur && Number(sel.min_dur) > 0) q.set("min_dur", String(Math.round(Number(sel.min_dur))));
  const s = q.toString();
  return s ? "?" + s : "";
}

// ---------- Q1 (v1.2.0): Per-mob synced fight timeline ----------
export function fmtElapsed(sec) {
  if (sec === null || sec === undefined || Number.isNaN(sec)) return "—";
  const s = Math.max(0, Math.round(Number(sec)));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return m + ":" + String(r).padStart(2, "0");
}

export function timelineEnemyOptionText(e) {
  const bits = [plural(e.timed_fights, "timed fight")];
  if (e.skipped_null_ts > 0) bits.push(e.skipped_null_ts + " skipped");
  return e.name + " (" + bits.join(" · ") + ")";
}

export function dotHeatClass(pct) {
  const v = Number(pct) || 0;
  if (v <= 0) return "bs-dot-0";
  if (v <= 25) return "bs-dot-1";
  if (v <= 50) return "bs-dot-2";
  if (v <= 75) return "bs-dot-3";
  return "bs-dot-4";
}

export function dotLabel(d) {
  if (!d) return "";
  const tiers = (d.tiers || []).filter((t) => t.toLowerCase() !== (d.family || "").toLowerCase());
  return tiers.length ? d.family + " (" + tiers.slice(0, 2).join("/") + ")" : d.family;
}

export function timelineGeometry(tl, W, H, pad) {
  const B = (tl && tl.buckets) || [];
  const iw = W - pad.left - pad.right;
  const ih = H - pad.top - pad.bottom;
  const n = Math.max(1, B.length);
  const slot = iw / n;
  const gap = Math.min(4, Math.max(1, slot * 0.14));
  const barW = Math.max(4, slot - gap);
  const partyH = Math.round(ih * 0.68);
  const enemyH = ih - partyH;
  const zeroY = pad.top + partyH;
  const maxParty = Math.max(1, ...B.map((b) => Number(b.party_total) || 0));
  const maxEnemy = Math.max(1, ...B.map((b) => Number(b.enemy) || 0));
  const maxActive = Math.max(1, ...B.map((b) => Number(b.active_fights) || 0));
  const partyTop = niceMax(maxParty);
  const enemyTop = niceMax(maxEnemy);
  return {
    iw, ih, n, slot, gap, barW, partyH, enemyH, zeroY,
    partyTop, enemyTop, maxActive,
    binX: (i) => pad.left + i * slot + (slot - barW) / 2,
    centerX: (i) => pad.left + (i + 0.5) * slot,
    yParty: (v) => zeroY - (Math.max(0, v) / partyTop) * partyH,
    yEnemy: (v) => zeroY + (Math.max(0, v) / enemyTop) * enemyH,
    yActive: (a) => zeroY - (Math.max(0, a) / maxActive) * partyH,
  };
}

export function q1TimelineConclusion(tl) {
  if (!tl || tl.empty) {
    if (tl && tl.reason === "no_timestamps") {
      const s = tl.summary || {};
      return {
        headline: tl.enemy + " has no timestamped fights in this selection.",
        lines: [
          plural(s.skipped_null_ts || 0, "fight") + " skipped because timestamps are missing (NULL start/end timestamps). Synced elapsed timelines require [HH:MM:SS] log timestamps.",
        ],
      };
    }
    if (tl && tl.reason === "filtered_out") {
      const s = tl.summary || {};
      return {
        headline: "All " + plural(s.timed_fights || 0, "timed fight") + " against " + tl.enemy + " were shorter than " + tl.min_dur_filter + "s.",
        lines: ["Lower or disable the short-kill filter to inspect those fights."],
      };
    }
    return { headline: "No fights matched this selection.", lines: [] };
  }
  const s = tl.summary || {};
  const B = tl.buckets || [];
  let peakIdx = 0;
  for (let i = 1; i < B.length; i++) if (B[i].party_total > B[peakIdx].party_total) peakIdx = i;
  const peak = B[peakIdx];
  const headline = tl.enemy + " synced timeline across " + plural(s.included_fights, "fight") + " (" + tl.step + "s bins): party peaked at "
    + fmtElapsed(peak.t_start) + "–" + fmtElapsed(peak.t_end) + " (" + fmtInt(Math.round(peak.party_total)) + " average party damage per fight).";
  const lines = [
    "Duration: median " + fmtElapsed(s.median_dur) + ", avg " + fmtElapsed(s.avg_dur) + ", range " + fmtElapsed(s.min_dur) + "–" + fmtElapsed(s.max_dur) + ".",
  ];
  if (s.skipped_null_ts > 0) {
    lines.push(plural(s.skipped_null_ts, "fight") + " without timestamps skipped.");
  }
  if (s.excluded_short > 0) {
    lines.push(plural(s.excluded_short, "short fight") + " under " + tl.min_dur_filter + "s excluded by filter.");
  }
  const mk = tl.markers || {};
  const mkBits = [];
  if (mk.mb_count > 0) mkBits.push(plural(mk.mb_count, "Magic Burst") + (mk.mb_avg ? " (avg " + fmtInt(Math.round(mk.mb_avg)) + ")" : ""));
  if (mk.sc_count > 0) mkBits.push(plural(mk.sc_count, "Skillchain") + (mk.sc_avg ? " (avg " + fmtInt(Math.round(mk.sc_avg)) + ")" : ""));
  if (mkBits.length) lines.push("Highlights: " + mkBits.join(" · ") + ".");
  return { headline, lines };
}

export function formatBinReadout(b, includedFights) {
  const win = fmtElapsed(b.t_start) + "–" + fmtElapsed(b.t_end);
  const total = Number(includedFights) > 0 ? Number(includedFights) : Number(b.active_fights) || 0;
  const parts = [
    win + " (average across " + b.active_fights + " of " + total + (total === 1 ? " fight)" : " fights)"),
    "Party avg: " + fmtInt(Math.round(b.party_total))
      + " [Phys " + fmtInt(Math.round(b.physical))
      + " · Mag " + fmtInt(Math.round(b.magical))
      + " · Addl " + fmtInt(Math.round(b.addl))
      + " · SC " + fmtInt(Math.round(b.sc)) + "]",
    "Enemy avg: " + fmtInt(Math.round(b.enemy)),
  ];
  if (b.mb_count > 0) {
    const topMb = b.mb.slice(0, 3).map((m) => m.actor + " " + m.ability + (m.value > 0 ? " " + fmtInt(m.value) : " (enfeeble)") + " @" + fmtElapsed(m.t)).join(", ");
    parts.push("MB (" + b.mb_count + (b.mb_avg ? ", avg " + fmtInt(Math.round(b.mb_avg)) : "") + "): " + topMb);
  }
  if (b.sc_count > 0) {
    const topSc = b.sc_events.slice(0, 3).map((s) => s.actor + " " + s.ability + " " + fmtInt(s.value) + " @" + fmtElapsed(s.t)).join(", ");
    parts.push("SC (" + b.sc_count + (b.sc_avg ? ", avg " + fmtInt(Math.round(b.sc_avg)) : "") + "): " + topSc);
  }
  return parts.join("  |  ");
}

