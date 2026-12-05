// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Missions + quests view model. Pure (no DOM). Built from missions.json / quests.json (packet-0x056).
// Names and ids come with the data; Windower res has no missions/quests tables. Nothing here knows mission order,
// so it never says "completed up to X": lines with only a current mission show just that.
// Tolerant on purpose: missing blocks, state none/unmapped, null names and unknown fields never throw.

export const MISSION_NOTE_IMPLIED = "Only the current mission is captured for these lines. Earlier missions are implied but not listed, and this site does not infer an order.";

const isObj = (x) => x && typeof x === "object" && !Array.isArray(x);
const arr = (x) => (Array.isArray(x) ? x.filter(isObj) : []);
const int = (x) => (Number.isInteger(x) ? x : null);

/** chapterKey "rise_of_the_zilart" <-> storylineKey "rise_of_the_zilart_status_ids" (suffix is the only difference in the examples). */
export function storylineBase(key) {
  return String(key || "").replace(/_status_ids$/, "");
}

export function missionLabel(id, name) {
  return typeof name === "string" && name.trim() ? name : `Mission #${id ?? "?"}`;
}
export function questLabel(id, name) {
  return typeof name === "string" && name.trim() ? name : `Quest #${id ?? "?"}`;
}

/** One chapter row from missions.json current[] */
function chapterRow(c) {
  const id = int(c.missionId);
  const state = typeof c.state === "string" ? c.state : "unknown";
  const named = typeof c.name === "string" && c.name.trim() !== "";
  let text, kind;
  if (state === "none") { text = "no mission in progress"; kind = "none"; }
  else if (state === "active" && named) { text = c.name; kind = "active"; }
  else if (state === "unmapped" || (state === "active" && !named)) { text = `unknown mission #${id ?? "?"}`; kind = "unmapped"; }
  else { text = named ? c.name : `Mission #${id ?? "?"}`; kind = "other"; }
  return { key: String(c.chapterKey ?? ""), chapter: String(c.chapter ?? c.chapterKey ?? "?"), missionId: id, state, kind, text, flagged: kind === "unmapped" || kind === "other",
    note: typeof c.note === "string" ? c.note : "" };
}

export function missionsModel(doc) {
  if (!isObj(doc)) return null;
  const warnings = [];
  const chapters = arr(doc.current).map(chapterRow);
  const storylines = arr(doc.completed).map((s) => {
    const list = arr(s.completed).map((m) => ({ id: int(m.id), name: typeof m.name === "string" && m.name.trim() ? m.name : null }));
    const rows = list.map((m) => ({ ...m, label: missionLabel(m.id, m.name), unnamed: m.name == null }));
    const count = int(s.count);
    const join = (typeof s.chapterKey === "string" && s.chapterKey) ? s.chapterKey : storylineBase(s.storylineKey);
    if (count != null && count !== rows.length) warnings.push(`${s.storyline || s.chapterKey || s.storylineKey}: count ${count} but ${rows.length} listed`);
    return { key: join || String(s.storylineKey ?? ""), chapterKey: typeof s.chapterKey === "string" ? s.chapterKey : null, storylineKey: typeof s.storylineKey === "string" ? s.storylineKey : null, base: join || storylineBase(s.storylineKey), label: String(s.storyline ?? s.chapterKey ?? s.storylineKey ?? "?"), count: count ?? rows.length, rows, source: typeof s.source === "string" ? s.source : null, note: typeof s.note === 'string' ? s.note : "", unnamed: rows.filter((r) => r.unnamed).length };
  });
  const byBase = new Map(chapters.map((c) => [c.key, c]));
  const used = new Set();
  // completed[] rows appear even when empty (Bastok / Windurst arrive with count 0)
  const lines = storylines.map((s) => {
    const cur = byBase.get(s.base) || byBase.get(storylineBase(s.storylineKey)) || null;
    if (cur) used.add(cur.key);
    return { ...s, current: cur };
  });
  const currentOnly = chapters.filter((c) => !used.has(c.key) && c.kind !== "none");
  const nothing = chapters.filter((c) => !used.has(c.key) && c.kind === "none").map((c) => c.chapter);
  const parts = isObj(doc.partsCapturedAt) ? Object.values(doc.partsCapturedAt).filter((v) => typeof v === "string" && !Number.isNaN(Date.parse(v))).sort() : [];
  return {
    updatedAt: doc.updatedAt || null, source: doc.source || null,
    nation: isObj(doc.allegiance?.nation) ? doc.allegiance.nation : null, rank: int(doc.allegiance?.rank),
    chapters, lines, currentOnly, nothing, warnings,
    parts: { count: parts.length, oldest: parts[0] || null, newest: parts[parts.length - 1] || null },
    flagged: chapters.filter((c) => c.flagged).length,
    unnamedCompleted: lines.reduce((n, l) => n + l.unnamed, 0),
    totals: { completed: lines.reduce((n, l) => n + l.rows.length, 0) },
  };
}

export function questsModel(doc) {
  if (!isObj(doc)) return null;
  const logs = arr(doc.logs).map((l) => {
    const rows = arr(l.quests).map((q) => ({ id: int(q.id), name: typeof q.name === "string" && q.name.trim() ? q.name : null, status: q.status === "current" || q.status === "completed" ? q.status : String(q.status ?? "unknown") }));
    rows.forEach((r) => { r.label = questLabel(r.id, r.name); r.unnamed = r.name == null; });
    // current first, then completed; ids ascending inside each group (ids are packet bit positions, not a story order)
    const rank = (r) => (r.status === "current" ? 0 : r.status === "completed" ? 1 : 2);
    rows.sort((a, b) => rank(a) - rank(b) || (a.id ?? 1e9) - (b.id ?? 1e9));
    const cur = rows.filter((r) => r.status === "current").length, done = rows.filter((r) => r.status === "completed").length;
    const warn = [];
    if (int(l.currentCount) != null && l.currentCount !== cur) warn.push(`currentCount ${l.currentCount} but ${cur} listed`);
    if (int(l.completedCount) != null && l.completedCount !== done) warn.push(`completedCount ${l.completedCount} but ${done} listed`);
    return { key: String(l.key ?? `log${l.logId}`), logId: int(l.logId), name: String(l.name ?? l.key ?? "?"), currentCount: int(l.currentCount) ?? cur, completedCount: int(l.completedCount) ?? done, rows, unnamed: rows.filter((r) => r.unnamed).length, warn };
  });
  return {
    updatedAt: doc.updatedAt || null, source: doc.source || null,
    logs: logs.filter((l) => l.rows.length > 0), empty: logs.filter((l) => l.rows.length === 0).map((l) => l.name),
    warnings: logs.flatMap((l) => l.warn.map((w) => `${l.name}: ${w}`)),
    unnamed: logs.reduce((n, l) => n + l.unnamed, 0),
  };
}
