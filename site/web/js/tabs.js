// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Accessible tab strip (role=tablist/tab/tabpanel, arrow keys, Home/End), remembered per page + character,
// deep-linkable via the URL hash. One panel element; each tab's content is built once, on first use.
import { el } from "./ui.js";
import { storageKey, hashSegments, withSegment, pickTab, nextTabIndex } from "./lib/tabstate.js";
import { captureUi, restoreUi } from "./lib/uistate.js";

let uid = 0;
const FOOT_RESERVE = 84; // footer + bottom padding below the panel

/**
 * makeTabs({ page, charKey, label, tabs:[{key,label,count?,build:()=>Node,note?}], level?, parent?, parentKey?, fit? })
 * -> { root, select(key), active(), refit(), tabEl(key), setCount(key, n), update(key, {build?, count?}), panel }
 * `fit` (default true): the panel is sized to the rest of the window and scrolls inside.
 * Nested strips pass parent + parentKey (the outer tab they live in) and level 1.
 */
export function makeTabs({ page, charKey, label, tabs, level = 0, parent = null, parentKey = null, fit = true, onChange = null }) {
  const id = `tabs${++uid}`;
  const parentPath = parent ? [...(parent.path || []), parentKey] : [];
  const path = parentPath;
  const lskey = storageKey(page, charKey, parentPath);
  const list = el("div", { class: `tablist${level ? " sub" : ""}`, role: "tablist", "aria-label": label || "Sections", "aria-orientation": "horizontal" });
  const panel = el("div", { class: `tabpanel${fit ? " fit" : ""}`, role: "tabpanel", id: `${id}-panel`, tabindex: "0" });
  const root = el("div", { class: "tabs-wrap" }, list, panel);
  const items = tabs.map((t, i) => {
    const btn = el("button", { type: "button", class: `tab-btn${t.cls ? " " + t.cls : ""}`, role: "tab", id: `${id}-tab-${i}`, "aria-selected": "false", "aria-controls": `${id}-panel`, tabindex: "-1", "data-tab": t.key, "data-bag": t.dataAttr || null },
      el("span", { class: "tab-label", text: t.label }), t.count != null ? el("span", { class: "count", text: String(t.count) }) : null);
    btn.addEventListener("click", () => select(t.key, true));
    btn.addEventListener("keydown", (e) => {
      const n = nextTabIndex(e.key, i, items.length);
      if (n === null) return;
      e.preventDefault();
      select(items[n].t.key, true);
      items[n].btn.focus();
    });
    list.append(btn);
    return { t, btn, node: null, children: new Map() };
  });
  let activeKey = null;
  const self = { root, panel, path, level, children: new Map(), active: () => activeKey };

  function writeHash() {
    if (parent) parent.syncHash();
    if (activeKey == null) return;
    try { history.replaceState(null, "", location.pathname + location.search + withSegment(location.hash, level, activeKey)); } catch (e) { /* ignore */ }
  }
  function select(key, user = false) {
    const it = items.find((x) => x.t.key === key);
    if (!it) return;
    activeKey = key;
    items.forEach((x) => { const on = x === it; x.btn.setAttribute("aria-selected", String(on)); x.btn.tabIndex = on ? 0 : -1; });
    if (!it.node) it.node = it.t.build({ parent: self, parentKey: key });
    panel.setAttribute("aria-labelledby", it.btn.id);
    panel.dataset.tab = key;
    panel.replaceChildren(it.node);
    try { localStorage.setItem(lskey, key); } catch (e) { /* storage off */ }
    if (user) writeHash();
    // an inner strip re-states its choice in the URL when its outer tab is shown again
    const child = self.children.get(key);
    if (child && user) child.syncHash();
    if (onChange) onChange(key, user);
    refit();
  }
  function refit() {
    if (!fit) return;
    const top = panel.getBoundingClientRect().top + window.scrollY;
    const h = Math.max(240, Math.floor(window.innerHeight - top - FOOT_RESERVE));
    panel.style.maxHeight = h + "px";
  }
  self.syncHash = writeHash;
  self.select = select;
  self.refit = refit;
  self.tabEl = (key) => items.find((x) => x.t.key === key)?.btn || null;
  /**
   * Partial refresh of one tab after new data: give it a new `build` (and count). The shown tab is rebuilt at once with its
   * filters, ticks, open sections, scroll position and focus kept; a hidden tab is only marked and rebuilt when it is next shown.
   * -> "redrawn" | "later" | null (no such tab).
   */
  self.update = (key, { build, count } = {}) => {
    const it = items.find((x) => x.t.key === key);
    if (!it) return null;
    if (build) it.t.build = build;
    if (count !== undefined) self.setCount(key, count);
    if (activeKey !== key) { it.node = null; self.children.delete(key); return "later"; }
    const top = panel.scrollTop;
    const snap = captureUi(panel, null);
    it.node = it.t.build({ parent: self, parentKey: key });
    panel.replaceChildren(it.node);
    // nested strips and async parts draw a moment later: retry briefly until everything is back in place
    const put = (n) => {
      if (it.node && !panel.contains(it.node)) return;      // the user moved on to another tab
      const ok = restoreUi(snap, panel, null);
      if (Math.abs(panel.scrollTop - top) > 2) panel.scrollTop = top;
      if ((!ok || Math.abs(panel.scrollTop - top) > 2) && n > 0) setTimeout(() => put(n - 1), n > 15 ? 0 : 100);
    };
    put(20);
    return "redrawn";
  };
  self.setCount = (key, n) => {
    const b = self.tabEl(key);
    if (!b) return;
    let c = b.querySelector(".count");
    if (!c) { c = el("span", { class: "count" }); b.append(c); }
    c.textContent = String(n);
    b.classList.toggle("empty", n === 0);
  };
  if (parent) parent.children.set(parentKey, self);
  // a strip that is not in the page (a hidden outer tab, or one left behind by a partial refresh) ignores these
  window.addEventListener("resize", () => { if (root.isConnected) refit(); });
  // deep link while the page is open (typing or following a #tab link): follow the hash
  window.addEventListener("hashchange", () => {
    if (!root.isConnected) return;
    const k = hashSegments(location.hash)[level];
    if (k && k !== activeKey && items.some((x) => x.t.key === k) && (!parent || parent.active() === parentKey)) select(k, false);
  });

  let stored = null;
  try { stored = localStorage.getItem(lskey); } catch (e) { /* ignore */ }
  const hashKey = hashSegments(location.hash)[level];
  const first = pickTab(items.map((x) => x.t.key), { hashKey, storedKey: stored });
  // defer the first draw until the strip is in the page so the panel can measure itself
  self.start = () => { if (first != null) select(first, false); requestAnimationFrame(refit); };
  return self;
}

/** Append a tab strip and draw its first tab. */
export function mountTabs(host, t) {
  host.append(t.root);
  t.start();
  return t;
}
