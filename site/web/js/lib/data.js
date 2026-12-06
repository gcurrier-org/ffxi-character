// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Data loading for CharacterInfo JSON (website.md v0.3 §1 "Data loading", §5).
// Pure module: no DOM. fetch/sleep can be injected for tests.
import { sectionSig, manifestChanges } from "./partial.js";

export const RETRY_DELAY_MS = 500;

/** Files the addon is mid-writing (atomic .tmp -> .old -> rename) are never read. */
export function isIgnoredPath(p) {
  return typeof p !== "string" || /\.(tmp|old)$/i.test(p);
}

const defaultSleep = (ms) => new Promise((r) => setTimeout(r, ms));

/**
 * GET + JSON.parse with exactly one retry after ~500 ms on any network, HTTP or parse failure.
 * Returns parsed JSON or throws an Error with .kind = "http" | "parse" | "network".
 */
export async function fetchJSON(url, { fetchImpl = globalThis.fetch, sleep = defaultSleep, retryDelay = RETRY_DELAY_MS } = {}) {
  if (isIgnoredPath(url)) throw Object.assign(new Error("ignored temp file"), { kind: "ignored" });
  let lastErr;
  for (let attempt = 0; attempt < 2; attempt++) {
    if (attempt) await sleep(retryDelay);
    try {
      const res = await fetchImpl(url, { cache: "no-store", headers: { Accept: "application/json" } });
      if (!res.ok) {
        lastErr = Object.assign(new Error(`HTTP ${res.status}`), { kind: "http", status: res.status });
        if (res.status === 404) break; // not there: retrying will not help
        continue;
      }
      const text = await res.text();
      try {
        return JSON.parse(text);
      } catch (e) {
        lastErr = Object.assign(new Error("JSON parse failed"), { kind: "parse" });
      }
    } catch (e) {
      lastErr = Object.assign(new Error("network error"), { kind: "network" });
    }
  }
  lastErr.url = url;
  throw lastErr;
}

/** Pick character from ?c=<key>, then remembered key, then the first one. */
export function selectCharacter(characters, urlKey, storedKey) {
  const list = Array.isArray(characters) ? characters : [];
  const find = (k) => {
    if (!k) return null;
    const low = String(k).toLowerCase();
    return list.find((c) => String(c.key || "").toLowerCase() === low) || null;
  };
  if (urlKey) return find(urlKey);
  return find(storedKey) || list[0] || null;
}

export class CharacterData {
  constructor(character, { base = "/data/", fetchImpl, sleep } = {}) {
    this.c = character;
    this.base = base;
    this.opts = { fetchImpl, sleep };
    this.manifest = null;
    this.cache = new Map();
    this.used = new Set();       // section keys this page has read (a later refresh re-reads only these)
    this.prefixes = new Set();   // entries(prefix) lookups, e.g. "bag." (a bag appearing or going away counts as a change)
  }
  url(rel) {
    return this.base + this.c.dataDir + "/" + rel;
  }
  async loadManifest() {
    const rel = typeof this.c.manifest === "string" && this.c.manifest.startsWith(this.c.dataDir + "/")
      ? this.c.manifest.slice(this.c.dataDir.length + 1) : "manifest.json";
    this.manifest = await fetchJSON(this.url(rel), this.opts);
    return this.manifest;
  }
  entry(key) {
    return (this.manifest?.files || []).find((f) => f.key === key) || null;
  }
  entries(prefix) {
    this.prefixes.add(prefix);
    return (this.manifest?.files || []).filter((f) => typeof f.key === "string" && f.key.startsWith(prefix) && !isIgnoredPath(f.path));
  }
  /** Returns {entry, data, error}. data null when the manifest has no such file or it failed twice. */
  async section(key) {
    this.used.add(key);
    if (this.cache.has(key)) return this.cache.get(key);
    const entry = this.entry(key);
    let out;
    if (!entry || isIgnoredPath(entry.path)) out = { entry, data: null, error: entry ? "ignored" : "missing" };
    else {
      try {
        out = { entry, data: await fetchJSON(this.url(entry.path), this.opts), error: null };
      } catch (e) {
        out = { entry, data: null, error: e.kind || "error" };
      }
    }
    this.cache.set(key, out);
    return out;
  }
  /**
   * After the data version moved: read the manifest again, then re-read only the sections this page has used and compare them
   * with what it drew from. -> { changed: Set of used keys whose content, status or presence changed, manifestKeys: Set of every
   * manifest key that moved }, or null when the manifest could not be read (keep the old data; the next version tries again).
   * Sections the page has not read yet are simply dropped from the cache, so a tab drawn later reads the new file.
   */
  async refresh() {
    const oldManifest = this.manifest, oldCache = this.cache;
    try { await this.loadManifest(); } catch (e) { this.manifest = oldManifest; return null; }
    const manifestKeys = manifestChanges(oldManifest, this.manifest);
    this.cache = new Map();
    const changed = new Set();
    // a file under a watched prefix that appeared or went away (e.g. a new bag), even if the page never read it
    const has = (m, k) => (m?.files || []).some((f) => f?.key === k);
    for (const f of [...(oldManifest?.files || []), ...(this.manifest?.files || [])]) {
      const k = f?.key;
      if (typeof k === "string" && [...this.prefixes].some((p) => k.startsWith(p)) && has(oldManifest, k) !== has(this.manifest, k)) changed.add(k);
    }
    await Promise.all([...this.used].map(async (k) => {
      const was = oldCache.get(k);
      const now = await this.section(k);
      if (sectionSig(was) !== sectionSig(now)) changed.add(k);
    }));
    return { changed, manifestKeys };
  }
}

const refCache = new Map();
export async function loadRef(name, opts = {}) {
  if (!refCache.has(name)) refCache.set(name, fetchJSON("/ref/" + name + ".json", opts).catch((e) => { refCache.delete(name); throw e; }));
  return refCache.get(name);
}

/** records[] -> Map(id -> record) */
export function indexById(ref, field = "id") {
  const m = new Map();
  for (const r of ref?.records || []) if (r && r[field] !== null && r[field] !== undefined) m.set(r[field], r);
  return m;
}
