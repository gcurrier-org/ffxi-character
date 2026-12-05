// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Campaign ticker, the pure part: which campaigns to show right now, and how their times read in the viewer's time zone.
// The server hands over UTC instants it parsed from the official post (see server/campaigns.py). Nothing here invents a date:
// a period with no readable end is shown as "end time not stated", and expired periods simply drop out as the clock moves on.

export const NO_PERIOD_DAYS = 21; // an item without any period is hidden this long after it was posted

const DAY = 86400000;
const ms = (iso) => { const t = Date.parse(iso); return Number.isFinite(t) ? t : null; };

/**
 * The entries to show at `nowMs`, active ones first (soonest end first), then upcoming ones (soonest start first).
 * doc = the /api/campaigns document. entry = { title, url, label, start, end, state: "active" | "upcoming" | "open" }
 * ("open": the post is current but its end time could not be read).
 */
export function activeEntries(doc, nowMs) {
  const out = [];
  for (const it of (doc && Array.isArray(doc.items) ? doc.items : [])) {
    if (!it || typeof it.title !== "string" || typeof it.url !== "string") continue;
    const periods = Array.isArray(it.periods) ? it.periods : [];
    let usable = 0;
    for (const p of periods) {
      const start = ms(p && p.start), end = ms(p && p.end);
      if (end !== null) {
        usable++;
        if (end <= nowMs) continue; // over
        out.push({ title: it.title, url: it.url, label: (p.label || ""), start, end, state: start !== null && start > nowMs ? "upcoming" : "active" });
      }
    }
    if (usable === 0) {
      const posted = ms(it.published);
      if (posted === null || nowMs - posted <= NO_PERIOD_DAYS * DAY) {
        const p = periods[0] || {};
        const start = ms(p.start);
        out.push({ title: it.title, url: it.url, label: p.label || "", start, end: null, state: "open" });
      }
    }
  }
  const rank = { active: 0, open: 1, upcoming: 2 };
  out.sort((a, b) => rank[a.state] - rank[b.state] || (a.state === "upcoming" ? a.start - b.start : (a.end ?? Infinity) - (b.end ?? Infinity)) || a.title.localeCompare(b.title));
  return out;
}

/** "Wed 9 Dec, 15:59 CET": an instant in the given time zone (default: the viewer's). */
export function formatWhen(isoOrMs, { timeZone, locale } = {}) {
  const t = typeof isoOrMs === "number" ? isoOrMs : ms(isoOrMs);
  if (t === null) return "";
  const f = new Intl.DateTimeFormat(locale, { timeZone, weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZoneName: "short" });
  const parts = Object.fromEntries(f.formatToParts(new Date(t)).map((p) => [p.type, p.value]));
  const date = [parts.weekday, parts.day && parts.month ? `${parts.day} ${parts.month}` : ""].filter(Boolean).join(" ");
  return `${date}, ${parts.hour}:${parts.minute} ${parts.timeZoneName || ""}`.trim();
}

/** The words after the title: { label, when } for one entry. */
export function entryParts(e, fmt = {}) {
  if (e.state === "open") return { label: e.label, when: "end time not stated" };
  if (e.state === "upcoming") return { label: e.label, when: `starts ${formatWhen(e.start, fmt)} · ends ${formatWhen(e.end, fmt)}` };
  return { label: e.label, when: `ends ${formatWhen(e.end, fmt)}` };
}

/** "Campaigns as of 5 Dec, 18:30 CET" (the date of the cached copy, in the viewer's time zone), or "" when there is none. */
export function asOfText(iso, fmt = {}) {
  const t = ms(iso);
  if (t === null) return "";
  const f = new Intl.DateTimeFormat(fmt.locale, { timeZone: fmt.timeZone, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZoneName: "short" });
  const parts = Object.fromEntries(f.formatToParts(new Date(t)).map((p) => [p.type, p.value]));
  return `Campaigns as of ${parts.day} ${parts.month}, ${parts.hour}:${parts.minute} ${parts.timeZoneName || ""}`.trim();
}

/** What the bar says when there is nothing to scroll: null when there are entries. */
export function emptyNote(doc, entries) {
  if (entries.length) return null;
  if (!doc || !doc.asOf) return "No campaign info yet";
  return "No active or upcoming campaigns listed";
}

/** Only https links to the official hosts become <a href>. */
export function safeUrl(u) {
  try {
    const x = new URL(u);
    return x.protocol === "https:" && ["www.playonline.com", "playonline.com", "sqex.to"].includes(x.hostname) ? x.href : null;
  } catch (e) { return null; }
}

export const TICKER_PAGES = ["index", "stats", "inventories", "trusts", "missions", "travel"];
export const REFETCH_MS = 12 * 60 * 1000; // re-read /api/campaigns this often (a plain read of the server's copy, no reload)
export const TICK_MS = 60 * 1000;         // drop expired entries this often (no network)
