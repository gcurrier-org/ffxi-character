// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Partial refresh (no DOM): when the data version moves, the page re-reads only the files it uses, works out which of them really
// changed, and redraws only what depends on those. Nothing here reloads the page. Timers and clocks are injected for the tests.

/** What a section looks like to the page: read error, manifest status and path, and the parsed content. Same text -> not changed. */
export function sectionSig(sec) {
  if (!sec) return "";
  return JSON.stringify([sec.error ?? null, sec.entry?.status ?? null, sec.entry?.path ?? null, sec.data ?? null]);
}

/** Manifest entry keys that were added, removed, or whose status/path/updatedAt moved. */
export function manifestChanges(oldM, newM) {
  const sig = (f) => JSON.stringify([f.path ?? null, f.status ?? null, f.updatedAt ?? null]);
  const a = new Map((oldM?.files || []).filter((f) => typeof f?.key === "string").map((f) => [f.key, sig(f)]));
  const b = new Map((newM?.files || []).filter((f) => typeof f?.key === "string").map((f) => [f.key, sig(f)]));
  const out = new Set();
  for (const [k, v] of a) if (b.get(k) !== v) out.add(k);
  for (const k of b.keys()) if (!a.has(k)) out.add(k);
  return out;
}

/** True when any changed key is one the caller depends on: exact keys, or prefixes ending in "." (e.g. "bag."). */
export function touches(changed, deps) {
  if (!changed || !deps) return false;
  for (const k of changed) for (const d of deps) if (k === d || (d.endsWith(".") && String(k).startsWith(d))) return true;
  return false;
}

/** Only the keys from `changed` that the caller depends on. */
export function pick(changed, deps) {
  return new Set([...(changed || [])].filter((k) => touches([k], deps)));
}

const two = (n) => String(n).padStart(2, "0");
const clock = (ms) => { const d = new Date(ms); return `${two(d.getHours())}:${two(d.getMinutes())}`; };

/** The calm line in the header after an update. `redrawn` = what on this page was redrawn ([] = nothing on it changed). */
export function updatedText(ms, redrawn) {
  if (!redrawn || !redrawn.length) return `Data checked ${clock(ms)}: nothing on this page changed`;
  return `Updated ${clock(ms)}: ${redrawn.join(", ")}`;
}

export const IDLE_MS = 1500;          // a redraw waits this long after the last click, key or pick
export const OPEN_SELECT_MAX_MS = 20000; // a drop-down that seems open holds a redraw back at most this long

/**
 * Says whether the user is in the middle of something, so a redraw can wait a moment: a key, click or pick in the last
 * IDLE_MS, a mouse button held down, or a drop-down list that was just opened and not yet closed. Feed it DOM events with note().
 */
export class InteractionGuard {
  constructor({ now = () => Date.now(), idleMs = IDLE_MS, openSelectMaxMs = OPEN_SELECT_MAX_MS } = {}) {
    Object.assign(this, { now, idleMs, openSelectMaxMs });
    this.last = -Infinity;
    this.down = false;
    this.selectOpenAt = null;
  }
  note(type, target) {
    const tag = String(target?.tagName || "").toUpperCase();
    this.last = this.now();
    if (type === "pointerdown" || type === "mousedown") {
      this.down = true;
      this.selectOpenAt = tag === "SELECT" ? this.now() : null;   // a click on a <select> opens its list
    } else if (type === "pointerup" || type === "mouseup" || type === "pointercancel") {
      this.down = false;
    } else if (type === "change" || type === "blur" || type === "focusout") {
      this.selectOpenAt = null;
    } else if (type === "keydown") {
      if (tag !== "SELECT") this.selectOpenAt = null;
    }
  }
  busy() {
    const t = this.now();
    if (this.down) return true;
    if (this.selectOpenAt !== null && t - this.selectOpenAt < this.openSelectMaxMs) return true;
    return t - this.last < this.idleMs;
  }
}

/**
 * Runs `fn` once the guard says the user is not busy (checks every `stepMs`). Returns a cancel function; ui.js cancels a wait
 * that is still pending when a newer update arrives, so only the newest one runs.
 */
export function whenIdle(guard, fn, { stepMs = 300, setTimer = (f, ms) => setTimeout(f, ms), clearTimer = (t) => clearTimeout(t) } = {}) {
  let t = null, done = false;
  const go = () => {
    t = null;
    if (done) return;
    if (guard && guard.busy()) { t = setTimer(go, stepMs); return; }
    done = true;
    fn();
  };
  go();
  return () => { done = true; if (t !== null) clearTimer(t); };
}
