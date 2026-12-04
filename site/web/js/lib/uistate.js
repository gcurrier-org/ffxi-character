// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Keeps the small things a reload would lose: filter boxes and selects, ticked boxes, opened <details>, scroll positions.
// (The active tab and sub-tab are already kept by tabs.js in the URL hash and localStorage; the Lineups choices by trust-lineups.js.)
// Works on any document-like object, so the logic can be tested without a browser.

const SKIP_TYPES = new Set(["file", "password", "hidden", "button", "submit", "reset", "image"]);

const fieldKey = (n) => {
  const id = n.getAttribute && n.getAttribute("id");
  if (id) return "#" + id;
  const label = n.getAttribute && n.getAttribute("aria-label");
  return label ? "aria:" + label : null;
};

/** Snapshot: { y, fields:[{k,c?|v?}], details:[{k,open}], panels:[scrollTop] }. */
export function captureUi(doc, win) {
  const fields = [];
  const seen = new Set();
  for (const n of doc.querySelectorAll("input, select, textarea")) {
    const type = (n.type || "").toLowerCase();
    if (SKIP_TYPES.has(type)) continue;
    const k = fieldKey(n);
    if (!k || seen.has(k)) continue;
    seen.add(k);
    fields.push(type === "checkbox" || type === "radio" ? { k, c: !!n.checked } : { k, v: String(n.value ?? "") });
  }
  const details = [];
  for (const d of doc.querySelectorAll("details")) {
    const s = d.querySelector && d.querySelector("summary");
    const k = s ? String(s.textContent || "").trim() : "";
    if (k) details.push({ k, open: !!d.open });
  }
  const panels = [];
  for (const p of doc.querySelectorAll(".tabpanel")) panels.push(Math.round(p.scrollTop || 0));
  return { y: Math.round((win && win.scrollY) || 0), fields, details, panels };
}

const fire = (n, name) => { if (typeof n.dispatchEvent === "function" && typeof Event === "function") n.dispatchEvent(new Event(name, { bubbles: true })); };

/**
 * Put a snapshot back. Pages draw in stages, so call this again until it returns true (everything found and in place).
 * A control whose value already matches is left alone; one that changes gets input and change events so the page redraws from it.
 */
export function restoreUi(snap, doc, win) {
  if (!snap) return true;
  let done = true;
  const byKey = new Map();
  for (const n of doc.querySelectorAll("input, select, textarea")) { const k = fieldKey(n); if (k && !byKey.has(k)) byKey.set(k, n); }
  for (const f of snap.fields || []) {
    const n = byKey.get(f.k);
    if (!n) { done = false; continue; }
    if ("c" in f) { if (!!n.checked !== f.c) { n.checked = f.c; fire(n, "input"); fire(n, "change"); } }
    else if (String(n.value ?? "") !== f.v) { n.value = f.v; fire(n, "input"); fire(n, "change"); }
  }
  const dets = new Map();
  for (const d of doc.querySelectorAll("details")) { const s = d.querySelector && d.querySelector("summary"); const k = s ? String(s.textContent || "").trim() : ""; if (k && !dets.has(k)) dets.set(k, d); }
  for (const x of snap.details || []) {
    const d = dets.get(x.k);
    if (!d) { done = false; continue; }
    if (!!d.open !== x.open) d.open = x.open;
  }
  const panels = [...doc.querySelectorAll(".tabpanel")];
  (snap.panels || []).forEach((top, i) => {
    if (!top) return;
    const p = panels[i];
    if (!p) { done = false; return; }
    p.scrollTop = top;
    if (Math.abs((p.scrollTop || 0) - top) > 2) done = false;
  });
  if (snap.y && win && typeof win.scrollTo === "function") {
    win.scrollTo(0, snap.y);
    if (Math.abs((win.scrollY || 0) - snap.y) > 2) done = false;
  }
  return done;
}
