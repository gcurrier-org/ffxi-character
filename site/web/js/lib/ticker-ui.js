// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Campaign ticker, the DOM part: one slim line under the page header. It has its own slow timers and its own request
// (GET /api/campaigns); it never reloads the page, and the data auto-refresh never touches it.
import { activeEntries, entryParts, asOfText, emptyNote, safeUrl, REFETCH_MS, TICK_MS } from "./ticker.js";

const ROTATE_MS = 7000;
const PX_PER_SECOND = 55;

function make(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

function entryNode(e, { clone = false } = {}) {
  const li = make("li", "ticker-item");
  if (clone) li.setAttribute("aria-hidden", "true");
  const href = safeUrl(e.url);
  const title = href ? make("a", "ticker-link", e.title) : make("span", "ticker-link", e.title);
  if (href) {
    title.href = href;
    title.target = "_blank";
    title.rel = "noopener noreferrer";
    if (clone) title.tabIndex = -1;
  }
  li.append(title);
  const parts = entryParts(e);
  if (parts.label) li.append(make("span", "ticker-label-2", parts.label));
  li.append(make("span", "ticker-when", parts.when));
  return li;
}

/** Add the ticker after `header` (the page header element). Returns { refresh, stop } for tests. */
export function mountTicker(header, { fetchDoc, now = () => Date.now(), win = window } = {}) {
  const bar = make("section", "ticker");
  bar.id = "campaign-ticker";
  bar.setAttribute("aria-label", "FFXI campaigns");
  bar.hidden = true;
  const tag = make("span", "ticker-tag", "Campaigns");
  const view = make("div", "ticker-view");
  const track = make("ul", "ticker-track");
  view.append(track);
  const pause = make("button", "ticker-pause", "Pause");
  pause.type = "button";
  pause.setAttribute("aria-pressed", "false");
  const meta = make("span", "ticker-meta");
  bar.append(tag, view, pause, meta);
  header.after(bar);

  const reduced = win.matchMedia ? win.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false, addEventListener() {} };
  let doc = null, paused = false, rot = 0, rotTimer = null, lastKey = "";
  const fmt = {};

  const hovering = () => view.matches(":hover") || view.matches(":focus-within");  // the list itself, not the Pause button
  pause.addEventListener("click", () => {
    paused = !paused;
    bar.classList.toggle("is-paused", paused);
    pause.textContent = paused ? "Play" : "Pause";
    pause.setAttribute("aria-pressed", String(paused));
  });

  function drawMeta() {
    meta.replaceChildren();
    const src = doc && doc.source && safeUrl(doc.source.url);
    const asOf = doc && doc.asOf ? asOfText(doc.asOf, fmt) : "";
    if (asOf) meta.append(make("span", "ticker-asof", asOf));
    if (src) {
      const a = make("a", "ticker-src", "PlayOnline");
      a.href = src; a.target = "_blank"; a.rel = "noopener noreferrer";
      meta.append(document.createTextNode(asOf ? " · Source: " : "Source: "), a);
    }
  }

  function showRotation(items) {
    items.forEach((li, i) => li.classList.toggle("is-current", i === rot % items.length));
  }

  function draw() {
    if (!doc || doc.enabled === false) { bar.hidden = true; return; }
    const entries = activeEntries(doc, now());
    const note = emptyNote(doc, entries);
    const key = JSON.stringify([entries.map((e) => [e.url, e.label, e.state, e.start, e.end]), note, doc.asOf]);
    bar.hidden = false;
    drawMeta();
    if (key === lastKey) return;
    lastKey = key;
    bar.classList.remove("is-scrolling", "is-rotating");
    track.style.removeProperty("--ticker-seconds");
    track.replaceChildren();
    if (rotTimer) { win.clearInterval(rotTimer); rotTimer = null; }
    if (note) { track.append(make("li", "ticker-item ticker-note", note)); return; }
    const lis = entries.map((e) => entryNode(e));
    track.append(...lis);
    layout(entries, lis);
  }

  function layout(entries, lis) {
    if (reduced.matches) {
      // No movement: show one entry at a time and rotate through them (pauses on hover, focus or the Pause button).
      if (lis.length > 1) {
        bar.classList.add("is-rotating");
        rot = 0; showRotation(lis);
        rotTimer = win.setInterval(() => { if (!paused && !hovering()) { rot++; showRotation(lis); } }, ROTATE_MS);
      }
      return;
    }
    const fits = track.scrollWidth <= view.clientWidth + 2;
    if (fits) return; // everything is visible, nothing to scroll
    const width = track.scrollWidth;
    for (const e of entries) track.append(entryNode(e, { clone: true })); // a second copy makes the loop seamless
    track.style.setProperty("--ticker-seconds", Math.max(20, Math.round(width / PX_PER_SECOND)) + "s");
    bar.classList.add("is-scrolling");
  }

  const redraw = () => { lastKey = ""; draw(); };
  reduced.addEventListener && reduced.addEventListener("change", redraw);
  let resizeT = null;
  win.addEventListener("resize", () => { win.clearTimeout(resizeT); resizeT = win.setTimeout(redraw, 200); });

  async function refresh() {
    if (win.document && win.document.hidden) return;
    try {
      const d = await fetchDoc();
      if (d && typeof d === "object") { doc = d; draw(); }
    } catch (e) { /* offline or an older server: keep what is shown */ }
  }

  refresh();
  const t1 = win.setInterval(refresh, REFETCH_MS);
  const t2 = win.setInterval(draw, TICK_MS);
  return { refresh, redraw, stop() { win.clearInterval(t1); win.clearInterval(t2); if (rotTimer) win.clearInterval(rotTimer); } };
}

/** The real thing: read the server's copy of the campaign document. */
export async function fetchCampaigns() {
  const r = await fetch("/api/campaigns", { cache: "no-store", headers: { Accept: "application/json" } });
  if (!r.ok) throw new Error("campaigns " + r.status);
  return r.json();
}
