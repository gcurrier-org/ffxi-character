// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Shared DOM helpers and page shell. Data is always inserted as text, never as HTML.
import { fetchJSON, selectCharacter, CharacterData, loadRef } from "./lib/data.js";
import { age, fmtTime, statusClass } from "./lib/format.js";

export const SITE_VERSION = "0.7.0";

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
  ["inventories", "Inventories", "inventories.html"],
  ["trusts", "Trusts", "trusts.html"],
  ["scoring", "Scoring", "scoring.html"],
  ["missions", "Missions", "missions.html"],
  ["travel", "Travel", "travel.html"],
  ["notes", "Notes", "notes.html"],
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

function header(page, char, manifest) {
  const q = char ? `?c=${encodeURIComponent(char.key)}` : "";
  const nav = el("nav", { class: "site-nav", "aria-label": "Pages" },
    NAV.map(([id, label, href]) => el("a", { class: "nav-btn", href: id === "index" ? href : href + q, "aria-current": id === page ? "page" : null, text: label })));
  const jobs = char ? [char.mainJob && `${char.mainJob.abbr}${char.mainJob.level ?? ""}`, char.subJob && `${char.subJob.abbr}${char.subJob.level ?? ""}`].filter(Boolean).join(" / ") : "";
  const kicker = char ? `${char.name}${jobs ? " · " + jobs : ""}${char.itemLevel ? " · item level " + char.itemLevel : ""}` : "FFXI Character Info · local";
  const meta = el("div", { class: "head-meta" });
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
  return el("footer", { class: "foot" }, `FFXI Character Info v${SITE_VERSION} · local only (127.0.0.1) · read-only view of CharacterInfo files · `,
    "fan-made; not affiliated with the game's publisher.");
}

/**
 * Standard page bootstrap: characters.json -> character -> manifest, then render(ctx).
 * ctx = { main, char, data (CharacterData), manifest, characters }
 */
export async function initPage(page, render, { needCharacter = true } = {}) {
  const root = document.getElementById("app");
  const wrap = el("main", { class: "wrap", id: "main" });
  let characters = [], char = null, data = null, manifest = null, index = null;
  try {
    const idx = await fetchJSON("/data/characters.json");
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
    if (char) {
      try { localStorage.setItem("ffxi.char", char.key); } catch (e) { /* ignore */ }
      if (!url) history.replaceState(null, "", `?c=${encodeURIComponent(char.key)}`);
      else if (url && url !== char.key) history.replaceState(null, "", `?c=${encodeURIComponent(char.key)}`);
      data = new CharacterData(char);
      try { manifest = await data.loadManifest(); } catch (e) { manifest = null; }
    }
  }
  root.replaceChildren(header(page, char, manifest), wrap);
  if (needCharacter && !char) {
    wrap.append(callout("warn", characters.length ? "Character not found." : "No characters yet.",
      characters.length ? "Pick a character on the Characters page." : "Run //ci update in game, or turn auto-update on with //ci auto zone on."));
    wrap.append(footer());
    return;
  }
  if (needCharacter && !manifest) {
    wrap.append(callout("warn", "Could not read this character's manifest.", "The addon may be writing it right now. Reload the page in a moment."));
    wrap.append(footer());
    return;
  }
  try {
    await render({ main: wrap, char, data, manifest, characters, index });
  } catch (e) {
    console.error(e);
    wrap.append(callout("warn", "Something went wrong drawing this page.", String(e && e.message || e)));
  }
  wrap.append(footer());
}

export { loadRef };
