// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Auto-refresh logic (no DOM; timers and fetch are injected so it can be tested).
// The server reports one version per character (GET /api/version/<key>, or /api/version for the character list). The version
// is a content hash that only moves once the addon has finished writing. The page asks for it every POLL_MS and, when it differs
// from the version the page was drawn from, refreshes in place (ui.js applyUpdate, lib/partial.js): only the files that changed
// are redrawn and the page is never reloaded (since site 0.7.9). A plain timer that redraws blindly is never used.

export const POLL_MS = 3000;
export const FAIL_LIMIT = 3;            // failed polls in a row before the page says the server is not reachable
export const STATE_KEY = "ffxi.refresh.state";   // one-shot UI snapshot taken just before a reload
export const NOTE_KEY = "ffxi.refresh.note";     // "page refreshed at ..." note, kept for this page and character
const STATE_MAX_AGE_MS = 60 * 1000;
const NOTE_MAX_AGE_MS = 30 * 60 * 1000;

export const versionUrl = (key) => (key ? `/api/version/${encodeURIComponent(key)}` : "/api/version");

/**
 * One version request. `known` (the version the page was drawn from) goes out as If-None-Match, so an unchanged answer is a 304.
 * -> { state: "version", version } | { state: "same" } | { state: "none" } (no such character) | { state: "error" }
 */
export async function fetchVersion(key, known, { fetchImpl = globalThis.fetch } = {}) {
  try {
    const headers = known ? { "If-None-Match": `"${known}"` } : {};
    const res = await fetchImpl(versionUrl(key), { cache: "no-store", headers });
    if (res.status === 304) return { state: "same" };
    if (res.status === 404) return { state: "none" };
    if (!res.ok) return { state: "error" };
    const j = JSON.parse(await res.text());
    return typeof j?.version === "string" && j.version ? { state: "version", version: j.version } : { state: "error" };
  } catch (e) {
    return { state: "error" };
  }
}

/** Version the page starts from: a string, null (no such character / no data yet), or undefined (could not ask: adopt the first answer). */
export const baselineOf = (r) => (r?.state === "version" ? r.version : r?.state === "none" ? null : undefined);

/**
 * Polls fetchVersion and calls onChange(newVersion, oldVersion) when the version differs from the baseline, once.
 * Failed polls change nothing; after FAIL_LIMIT in a row onHealth(false) fires, and onHealth(true) when one succeeds again.
 * Nothing is requested while the page is hidden; showing it again polls at once.
 */
export class Watcher {
  constructor({ key = null, baseline, fetchVersion: fv, onChange, onHealth = () => {}, intervalMs = POLL_MS, failLimit = FAIL_LIMIT,
    setTimer = (fn, ms) => setTimeout(fn, ms), clearTimer = (t) => clearTimeout(t), isVisible = () => true }) {
    Object.assign(this, { key, baseline, fv, onChange, onHealth, intervalMs, failLimit, setTimer, clearTimer, isVisible });
    this.fails = 0;
    this.healthy = true;
    this.stopped = false;
    this.timer = null;
    this.busy = false;
  }
  start() { this.schedule(); return this; }
  /** Watch again after a change was handled in place (the partial refresh); the baseline is already the new version. */
  resume() { this.stopped = false; this.schedule(); return this; }
  stop() { this.stopped = true; if (this.timer !== null) this.clearTimer(this.timer); this.timer = null; }
  schedule() {
    if (this.stopped) return;
    if (this.timer !== null) this.clearTimer(this.timer);
    this.timer = this.setTimer(() => { this.timer = null; this.tick(); }, this.intervalMs);
  }
  setVisible(v) {
    if (this.stopped) return;
    if (v) { if (this.timer !== null) { this.clearTimer(this.timer); this.timer = null; } this.tick(); }
  }
  async tick() {
    if (this.stopped || this.busy) return;
    if (!this.isVisible()) { this.schedule(); return; }
    this.busy = true;
    let r;
    try { r = await this.fv(this.key, this.baseline || null); } finally { this.busy = false; }
    if (this.stopped) return;
    if (r.state === "error") {
      this.fails++;
      if (this.healthy && this.fails >= this.failLimit) { this.healthy = false; this.onHealth(false); }
    } else {
      this.fails = 0;
      if (!this.healthy) { this.healthy = true; this.onHealth(true); }
      const v = r.state === "version" ? r.version : r.state === "none" ? null : this.baseline;   // "same": nothing moved
      if (this.baseline === undefined) this.baseline = v;                                         // first answer becomes the baseline
      else if (v !== this.baseline) {
        const old = this.baseline;
        this.baseline = v;
        this.stop();
        this.onChange(v, old);
        return;
      }
    }
    this.schedule();
  }
}

const two = (n) => String(n).padStart(2, "0");
export const clock = (ms) => { const d = new Date(ms); return `${two(d.getHours())}:${two(d.getMinutes())}`; };
export const refreshedText = (ms) => `Page refreshed ${clock(ms)}: new data from the addon`;
export const PAUSED_TEXT = "Auto-refresh paused: the site server is not reachable";

const same = (rec, page, char) => rec && rec.page === page && (rec.char ?? null) === (char ?? null);

/** What to store just before reloading: the UI snapshot (one-shot) and the note shown afterwards. */
export function packRefresh({ page, char, at, ui }) {
  return { state: JSON.stringify({ page, char: char ?? null, at, ui }), note: JSON.stringify({ page, char: char ?? null, at }) };
}

/** The UI snapshot for this page and character, only if it was taken a moment ago (a reload we asked for); else null. */
export function takeState(raw, page, char, now = Date.now()) {
  let rec; try { rec = raw ? JSON.parse(raw) : null; } catch (e) { rec = null; }
  return same(rec, page, char) && now - rec.at >= 0 && now - rec.at <= STATE_MAX_AGE_MS && rec.ui ? rec.ui : null;
}

/** The "Page refreshed 23:44" text for this page and character while the note is fresh; "" otherwise. */
export function noteText(raw, page, char, now = Date.now()) {
  let rec; try { rec = raw ? JSON.parse(raw) : null; } catch (e) { rec = null; }
  return same(rec, page, char) && now - rec.at >= 0 && now - rec.at <= NOTE_MAX_AGE_MS ? refreshedText(rec.at) : "";
}
