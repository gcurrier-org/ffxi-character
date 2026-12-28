// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Shared DOM helpers and page shell. Data is always inserted as text, never as HTML.
import { fetchJSON, selectCharacter, CharacterData, loadRef } from "./lib/data.js";
import { age, fmtTime, statusClass } from "./lib/format.js";
import { Watcher, fetchVersion, baselineOf, PAUSED_TEXT, STATE_KEY } from "./lib/autorefresh.js";
import { captureUi, restoreUi } from "./lib/uistate.js";
import { InteractionGuard, whenIdle, updatedText } from "./lib/partial.js";
import { mountChangesBadge } from "./lib/changes-ui.js";
import { mountTicker, fetchCampaigns } from "./lib/ticker-ui.js";
import { TICKER_PAGES } from "./lib/ticker.js";

export const SITE_VERSION = "1.6.2";

export function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on") && typeof v === "function") n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v === true ? "" : String(v));
  }
  for (const c of kids.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    n.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return n;
}

export function badge(text, cls = "") {
  return el("span", { class: `badge ${cls}`.trim(), text });
}

export function ageBadge(iso, label = "updated") {
  const a = age(iso);
  if (!a) return badge(`${label}: unknown`, "mute");
  const hours = (Date.now() - Date.parse(iso)) / 3600000;
  return el("span", { class: `badge ${hours > 24 * 7 ? "warn" : "ok"}`, title: fmtTime(iso), text: `${label} ${a}` });
}

export function statusBadge(status) {
  return badge(status || "unknown", statusClass(status));
}

export function srcLine(source, iso, extra) {
  const a = age(iso);
  return el("span", { class: "src" }, `source: ${source || "unknown"}`, a ? ` · ${a}` : "", iso ? ` (${fmtTime(iso)})` : "", extra ? ` · ${extra}` : "");
}

export function callout(kind, title, ...body) {
  return el("div", { class: `callout ${kind}` }, el("strong", { text: title }), ...body.map((b) => (typeof b === "string" ? el("p", { text: b }) : b)));
}

export function card(title, right, ...body) {
  return el("section", { class: "card" }, el("div", { class: "card-head" }, el("h3", { text: title }), right || null), ...body);
}

export function na(text = "not available") {
  return el("span", { class: "na", text });
}

const NAV = [
  ["index", "Characters", "index.html"],
  ["stats", "Stats", "stats.html"],
  ["battle_stats", "Battle Stats", "battle_stats.html"],
  ["inventories", "Inventories", "inventories.html"],
  ["recipes", "Recipes", "recipes.html"],
  ["trusts", "Trusts", "trusts.html"],
  ["scoring", "Scoring", "scoring.html"],
  ["missions", "Missions", "missions.html"],
  ["travel", "Travel", "travel.html"],
  ["hotbars", "Hotbars", "hotbars.html"],
  ["notes", "Notes", "notes.html"],
  ["changes", "Changes", "changes.html"],
];


export function showSiteBanner(text) {
  let b = document.getElementById("site-error-banner");
  if (!b) {
    b = el("div", { id: "site-error-banner", class: "site-error-banner", role: "alert" });
    const close = el("button", { type: "button", class: "site-error-banner-close", "aria-label": "Dismiss", text: "×" });
    close.addEventListener("click", () => { b.hidden = true; });
    b.append(el("span", { class: "site-error-banner-text" }), close);
    document.body.append(b);
  }
  const span = b.querySelector(".site-error-banner-text");
  if (span) span.textContent = String(text || "Something went wrong.");
  else b.textContent = String(text || "Something went wrong.");
  b.hidden = false;
}

function installErrorBanner() {
  if (typeof window === "undefined" || window.__ffxiBanner) return;
  window.__ffxiBanner = true;
  window.addEventListener("error", (e) => {
    const msg = (e && e.error && e.error.message) || (e && e.message) || "Something went wrong on this page.";
    showSiteBanner(msg);
  });
  window.addEventListener("unhandledrejection", (e) => {
    const r = e && e.reason;
    const msg = (r && r.message) || String(r || "Something went wrong on this page.");
    showSiteBanner(msg);
  });
}
installErrorBanner();

function header(page, char, manifest, note = "") {
  const q = char ? `?c=${encodeURIComponent(char.key)}` : "";
  const nav = el("nav", { class: "site-nav", "aria-label": "Pages" },
    NAV.map(([id, label, href]) => el("a", { class: "nav-btn", href: id === "index" ? href : href + q, "aria-current": id === page ? "page" : null },
      label, id === "changes" ? el("span", { class: "nav-count", id: "changes-nav-count", hidden: true }) : null)));
  const jobs = char ? [char.mainJob && `${char.mainJob.abbr}${char.mainJob.level ?? ""}`, char.subJob && `${char.subJob.abbr}${char.subJob.level ?? ""}`].filter(Boolean).join(" / ") : "";
  const kicker = char ? `${char.name}${jobs ? " · " + jobs : ""}${char.itemLevel ? " · item level " + char.itemLevel : ""}` : "FFXI Character Info · local";
  const meta = el("div", { class: "head-meta" });
  meta.append(el("span", { class: "badge mute refresh-status", id: "refresh-status", "aria-live": "polite", text: note }));
  if (manifest) {
    meta.append(ageBadge(manifest.updatedAt, "data updated"));
    const notOk = (manifest.files || []).filter((f) => f.status && f.status !== "ok");
    if (notOk.length) meta.append(badge(`${notOk.length} file${notOk.length > 1 ? "s" : ""} not ok: ${notOk.map((f) => `${f.key} (${f.status})`).join(", ")}`, "warn"));
  }
  const title = NAV.find((n) => n[0] === page)?.[1] || "";
  return el("header", { class: "site-head" }, el("div", { class: "site-head-inner" },
    el("p", { class: "kicker", text: kicker }),
    el("div", { class: "head-row" }, el("h1", { class: "site-title", text: page === "index" ? "Character Records" : title }), meta),
    nav));
}

export function footer() {
  return el("footer", { class: "foot" }, `FFXI Character Info v${SITE_VERSION} · local only (127.0.0.1) · local SQLite database view of CharacterInfo data · `,
    "fan-made; not affiliated with the game's publisher.");
}

/**
 * Standard page bootstrap: characters.json -> character -> manifest, then render(ctx).
 * ctx = { main, char, data (CharacterData), manifest, characters }
 */
export async function initPage(page, render, { needCharacter = true, autoRefresh = true } = {}) {
  const root = document.getElementById("app");
  const wrap = el("main", { class: "wrap", id: "main" });
  let characters = [], char = null, data = null, manifest = null, index = null;
  let baselineP = null;   // the data version this page is drawn from, asked for before the data is read
  if (autoRefresh && !needCharacter) baselineP = fetchVersion(null, null);
  try {
    const idx = await fetchJSON("/api/characters");
    characters = Array.isArray(idx?.characters) ? idx.characters : [];
    index = idx;
  } catch (e) {
    characters = [];
  }
  if (needCharacter) {
    const url = new URLSearchParams(location.search).get("c");
    let stored = null;
    try { stored = localStorage.getItem("ffxi.char"); } catch (e) { /* storage off */ }
    char = selectCharacter(characters, url, stored);
    if (autoRefresh) baselineP = fetchVersion(char ? char.key : null, null);
    if (char) {
      try { localStorage.setItem("ffxi.char", char.key); } catch (e) { /* ignore */ }
      if (!url) history.replaceState(null, "", `?c=${encodeURIComponent(char.key)}`);
      else if (url && url !== char.key) history.replaceState(null, "", `?c=${encodeURIComponent(char.key)}`);
      data = new CharacterData(char);
      try { manifest = await data.loadManifest(); } catch (e) { manifest = null; }
    }
  }
  const charKey = char ? char.key : null;
  let note = "";
  try { sessionStorage.removeItem(STATE_KEY); } catch (e) { /* storage off; left over from a reload by a site before 0.7.9 */ }
  const headEl = header(page, char, manifest, note);
  root.replaceChildren(headEl, wrap);
  // The campaign ticker: its own slim line under the header, its own slow timers and request; it never touches the data auto-refresh.
  if (TICKER_PAGES.includes(page)) { try { mountTicker(headEl, { fetchDoc: fetchCampaigns }); } catch (e) { console.warn("campaign ticker not started", e); } }
  const view = { page, render, needCharacter, char, data, manifest, characters, index, wrap, headEl, note, handlers: [], kind: null };
  await drawMain(view, wrap);
  if (baselineP) armRefresh(view, baselineP);
}

/**
 * Draw the page body into `main` (the live one at load, a detached one for a full redraw). Pages get ctx.onUpdate(fn) to take
 * data updates themselves: fn({ changed, data, manifest, char, characters, index }) redraws only what depends on the changed
 * files and returns the names of what it redrew ([] for nothing), or false to ask for a full redraw instead.
 */
async function drawMain(v, main) {
  v.handlers = [];
  if (v.needCharacter && !v.char) {
    main.append(callout("warn", v.characters.length ? "Character not found." : "No characters yet.",
      v.characters.length ? "Pick a character on the Characters page." : "Run //ci update in game, or turn auto-update on with //ci auto zone on."));
    main.append(footer());
    v.kind = "empty";
    return;
  }
  if (v.needCharacter && !v.manifest) {
    main.append(callout("warn", "Could not read this character's manifest.", "The addon may be writing it right now. The page updates when the files settle."));
    main.append(footer());
    v.kind = "empty";
    return;
  }
  try {
    await v.render({ main, char: v.char, data: v.data, manifest: v.manifest, characters: v.characters, index: v.index, onUpdate: (fn) => v.handlers.push(fn) });
  } catch (e) {
    console.error(e);
    main.append(callout("warn", "Something went wrong drawing this page.", String(e && e.message || e)));
  }
  // The Changes tab has its own page; every other page only gets the small count on the Changes link (not awaited, never blocks the page).
  if (v.page !== "changes" && v.char && v.data) mountChangesBadge({ char: v.char, data: v.data, store: localStorage });
  main.append(footer());
  v.kind = "page";
}

/** Put the filters, ticks, open sections, scroll positions and focus back after a full redraw (the page draws in stages, so retry briefly). */
function restoreWhenReady(snap) {
  let tries = 0;
  const run = () => { if (!restoreUi(snap, document, window) && ++tries < 20) setTimeout(run, 150); };
  setTimeout(run, 0);
}

/** New kicker and badges in the header, in place (the refresh status line and the campaign ticker are left alone). */
function updateHeader(v) {
  const fresh = header(v.page, v.char, v.manifest, "");
  const k = v.headEl.querySelector(".kicker"), k2 = fresh.querySelector(".kicker");
  if (k && k2) k.textContent = k2.textContent;
  const meta = v.headEl.querySelector(".head-meta"), meta2 = fresh.querySelector(".head-meta");
  if (meta && meta2) {
    const status = meta.querySelector("#refresh-status");
    meta.replaceChildren(...[status, ...[...meta2.children].filter((n) => n.id !== "refresh-status")].filter(Boolean));
  }
}

/** Full redraw without a reload (a page with no update handler, or a change it cannot take in place): state is kept. */
async function redrawAll(v) {
  const snap = captureUi(document, window);
  const fresh = el("main", { class: "wrap", id: "main" });
  await drawMain(v, fresh);
  v.wrap.replaceWith(fresh);
  v.wrap = fresh;
  restoreWhenReady(snap);
}

const sameJSON = (a, b) => { try { return JSON.stringify(a) === JSON.stringify(b); } catch (e) { return false; } };

/**
 * A new data version arrived: read again only what this page uses, work out which files really changed, and redraw only what
 * depends on them. Never reloads the page. -> the names of what was redrawn ([] when nothing on this page changed).
 */
async function applyUpdate(v) {
  let idx = null;
  try { idx = await fetchJSON("/api/characters"); } catch (e) { idx = null; }
  const listChanged = !!idx && !sameJSON(idx, v.index);
  if (idx) { v.index = idx; v.characters = Array.isArray(idx.characters) ? idx.characters : []; }
  if (!v.needCharacter) {
    if (!listChanged) return [];
    const changed = new Set(["characters"]);
    const r = await runHandlers(v, changed);
    if (r) return r;
    await redrawAll(v);
    return ["character list"];
  }
  const key = v.char ? v.char.key : new URLSearchParams(location.search).get("c");
  let stored = null;
  try { stored = localStorage.getItem("ffxi.char"); } catch (e) { /* storage off */ }
  const char = selectCharacter(v.characters, key, stored);
  const sameChar = !!char && !!v.char && char.key === v.char.key && char.dataDir === v.char.dataDir;
  if (!sameChar || v.kind !== "page") {
    // the character (or its data) appeared, went away or moved: draw the whole page again from scratch, still without a reload
    v.char = char;
    v.data = char ? new CharacterData(char) : null;
    v.manifest = null;
    if (char) {
      try { localStorage.setItem("ffxi.char", char.key); } catch (e) { /* ignore */ }
      if (new URLSearchParams(location.search).get("c") !== char.key) history.replaceState(null, "", `?c=${encodeURIComponent(char.key)}${location.hash}`);
      try { v.manifest = await v.data.loadManifest(); } catch (e) { v.manifest = null; }
    }
    updateHeader(v);
    await redrawAll(v);
    return ["whole page"];
  }
  v.char = char;
  v.data.c = char;
  const res = await v.data.refresh();
  if (!res) return [];   // manifest mid-write: keep what is shown; the next version tries again
  v.manifest = v.data.manifest;
  updateHeader(v);
  if (v.page !== "changes") mountChangesBadge({ char: v.char, data: v.data, store: localStorage });
  if (!res.changed.size) return [];
  const r = await runHandlers(v, res.changed);
  if (r) return r;
  await redrawAll(v);
  return ["page (" + [...res.changed].sort().join(", ") + ")"];
}

/** The page's own update handlers; null when there are none or one asks for a full redraw. */
async function runHandlers(v, changed) {
  if (!v.handlers.length) return null;
  const out = [];
  for (const h of v.handlers) {
    const r = await h({ changed, data: v.data, manifest: v.manifest, char: v.char, characters: v.characters, index: v.index });
    if (r === false) return null;
    if (Array.isArray(r)) out.push(...r);
  }
  return out;
}

/**
 * Watch the data version (GET /api/version/<character>, a cheap poll; the server answers with a content hash that moves once
 * the addon's writes have settled). When it moves, the page waits until you are not in the middle of a click, a pick or typing,
 * then refreshes in place (applyUpdate): only what changed is redrawn, selections, open sections, scroll and focus stay.
 * Status goes in #refresh-status.
 */
async function armRefresh(v, baselineP) {
  const statusEl = () => document.getElementById("refresh-status");
  const say = (t) => { v.note = t; const e = statusEl(); if (e) e.textContent = t; };
  const guard = new InteractionGuard();
  for (const ev of ["pointerdown", "pointerup", "pointercancel", "keydown", "input", "change", "focusout"]) {
    document.addEventListener(ev, (e) => guard.note(e.type, e.target), true);
  }
  let cancel = null;
  const w = new Watcher({
    key: v.char ? v.char.key : null, baseline: baselineOf(await baselineP), fetchVersion,
    isVisible: () => document.visibilityState !== "hidden",
    onHealth: (ok) => { const e = statusEl(); if (e) e.textContent = ok ? v.note : PAUSED_TEXT; },
    onChange: () => {
      if (cancel) cancel();
      cancel = whenIdle(guard, async () => {
        cancel = null;
        const at = Date.now();
        try {
          say(updatedText(at, await applyUpdate(v)));
        } catch (e) {
          console.error(e);
          say("New data from the addon could not be shown; it is tried again with the next update");
        }
        if (v.char && w.key !== v.char.key) { w.key = v.char.key; w.baseline = undefined; }   // now watching the character itself
        w.resume();
      });
    },
  });
  window.__ffxiRefresh = { guard, watcher: w, view: v };   // for the browser tests
  document.addEventListener("visibilitychange", () => w.setVisible(document.visibilityState !== "hidden"));
  w.start();
}

export { loadRef };
