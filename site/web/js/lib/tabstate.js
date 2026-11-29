// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
// Pure helpers for the tab strips (no DOM): which tab opens first, keyboard movement, URL hash segments.
// Hash format: #tab  or  #tab/subtab  (segment N belongs to nesting level N).

export const STORAGE_PREFIX = "ffxi.tab.";

export function storageKey(page, charKey, parentPath = []) {
  return `${STORAGE_PREFIX}${page}.${charKey || "-"}${parentPath.length ? "." + parentPath.join(".") : ""}`;
}

export function hashSegments(hash) {
  const h = String(hash || "").replace(/^#/, "");
  if (!h) return [];
  return h.split("/").map((s) => { try { return decodeURIComponent(s); } catch (e) { return s; } });
}

/** New hash after choosing `key` at `level`; deeper segments are dropped. */
export function withSegment(hash, level, key) {
  const segs = hashSegments(hash).slice(0, level);
  while (segs.length < level) segs.push("");
  segs[level] = key;
  return "#" + segs.map(encodeURIComponent).join("/");
}

/** Pick the initial tab: URL hash segment, then the remembered tab, then the first enabled one. */
export function pickTab(keys, { hashKey, storedKey } = {}) {
  if (hashKey && keys.includes(hashKey)) return hashKey;
  if (storedKey && keys.includes(storedKey)) return storedKey;
  return keys[0] ?? null;
}

/** Arrow-key movement in a horizontal tablist. Returns the new index or null. */
export function nextTabIndex(key, index, count) {
  if (!count) return null;
  if (key === "ArrowRight" || key === "ArrowDown") return (index + 1) % count;
  if (key === "ArrowLeft" || key === "ArrowUp") return (index - 1 + count) % count;
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return null;
}
