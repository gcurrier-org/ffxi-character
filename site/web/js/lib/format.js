// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
// Formatting helpers (pure).
export function fmtNum(n) {
  return typeof n === "number" && isFinite(n) ? n.toLocaleString("en-US") : "—";
}

/** "3 h ago" style age; null when no timestamp. */
export function age(iso, now = Date.now()) {
  if (!iso) return null;
  const t = Date.parse(iso);
  if (isNaN(t)) return null;
  let s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 60) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 48) return `${h} h ago`;
  return `${Math.round(h / 24)} days ago`;
}

export function fmtTime(iso) {
  if (!iso) return "—";
  const t = new Date(iso);
  if (isNaN(t)) return String(iso);
  return t.toLocaleString("en-GB", { year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

export function statusClass(status) {
  return { ok: "ok", partial: "warn", stale: "warn", not_received: "mute", error: "bad", unavailable: "mute" }[status] || "mute";
}

export function fmtBytes(n) {
  if (typeof n !== "number") return "";
  if (n < 1024) return n + " B";
  if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
  return (n / 1048576).toFixed(1) + " MB";
}
