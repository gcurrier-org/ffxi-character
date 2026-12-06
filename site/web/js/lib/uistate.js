// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Keeps the small things a reload would lose: filter boxes and selects, ticked boxes, opened <details>, scroll positions.
// (The active tab and sub-tab are already kept by tabs.js in the URL hash and localStorage; the Lineups choices by trust-lineups.js.)
// Works on any document-like object, so the logic can be tested without a browser. Since 0.7.9 it is used for the partial
// refresh (no reload): `root` may be one element (a tab panel), and the focused control and its caret are kept as well.

const SKIP_TYPES = new Set(["file", "password", "hidden", "button", "submit", "reset", "image"]);

const fieldKey = (n) => {
  const id = n.getAttribute && n.getAttribute("id");
  if (id) return "#" + id;
  const label = n.getAttribute && n.getAttribute("aria-label");
  return label ? "aria:" + label : null;
};

const focusKey = (n) => {
  if (!n || !n.getAttribute) return null;
  const tab = n.getAttribute("role") === "tab" ? n.getAttribute("data-tab") : null;
  return tab ? "tab:" + tab : fieldKey(n);
};

function activeIn(root) {
  const doc = root.ownerDocument || root;
  const a = doc.activeElement;
  if (!a || a === doc.body) return null;
  if (root !== doc && typeof root.contains === "function" && !root.contains(a)) return null;
  return a;
}

/** The focused control inside `root` and its caret: { k, s?, e? } or null. */
export function captureFocus(root) {
  const a = activeIn(root);
  const k = focusKey(a);
  if (!k) return null;
  const f = { k };
  try { if (typeof a.selectionStart === "number") { f.s = a.selectionStart; f.e = a.selectionEnd; } } catch (e) { /* no caret on this type */ }
  return f;
}

/** Focus the control again (without scrolling) and put the caret back. True when it is focused. */
export function restoreFocus(f, root) {
  if (!f) return true;
  let n = null;
  for (const x of root.querySelectorAll(f.k.startsWith("tab:") ? "[role=tab]" : "input, select, textarea")) if (focusKey(x) === f.k) { n = x; break; }
  if (!n) return false;
  const doc = root.ownerDocument || root;
  if (doc.activeElement !== n && typeof n.focus === "function") { try { n.focus({ preventScroll: true }); } catch (e) { n.focus(); } }
  if (typeof f.s === "number") { try { n.setSelectionRange(f.s, f.e ?? f.s); } catch (e) { /* not a text control */ } }
  return doc.activeElement === n;
}

/** Snapshot: { y, fields:[{k,c?|v?}], details:[{k,open}], panels:[scrollTop], focus }. `doc` may be a document or one element. */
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
  return { y: Math.round((win && win.scrollY) || 0), fields, details, panels, focus: captureFocus(doc) };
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
    else if (String(n.value ?? "") !== f.v) {
      // a pick that the new data no longer offers is left at the page's own default (the selection is kept only while valid)
      if (String(n.tagName || "").toUpperCase() === "SELECT" && n.options && ![...n.options].some((o) => o.value === f.v)) continue;
      n.value = f.v; fire(n, "input"); fire(n, "change");
    }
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
  if (snap.focus && !restoreFocus(snap.focus, doc)) done = false;
  return done;
}
