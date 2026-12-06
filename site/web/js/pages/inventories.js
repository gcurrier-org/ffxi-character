// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { el, initPage, badge, callout, ageBadge, srcLine } from "../ui.js";
import { loadRef } from "../lib/data.js";
import { fmtNum, fmtTime } from "../lib/format.js";
import { bagRows, stackTotals, enchantmentBadge } from "../lib/joins.js";
import { dataTable } from "../table.js";
import { makeTabs, mountTabs } from "../tabs.js";

initPage("inventories", async ({ main, data, char, onUpdate }) => {
  const entries = data.entries("bag.");
  const secs = await Promise.all(entries.map((e) => data.section(e.key)));
  let enums = null;
  try { enums = await loadRef("enums"); } catch (e) { /* labels fall back to the files */ }
  let bags = secs.map((s, i) => ({ entry: entries[i], doc: s.data, error: s.error })).filter((b) => b.doc);
  bags.sort((a, b) => (a.doc.bag?.id ?? 99) - (b.doc.bag?.id ?? 99));
  const failed = secs.filter((s) => !s.data);
  if (!entries.length) { main.append(callout("info", "No bags captured yet.", "Run //ci update in game.")); return; }
  if (failed.length) main.append(callout("warn", `${failed.length} bag file(s) could not be read.`, "The addon may be writing them; reload in a moment."));

  let allRows = bagRows(bags.map((b) => b.doc));
  let totals = stackTotals(allRows);
  const metrics = () => {
    const usedAll = bags.reduce((n, b) => n + (b.doc.enabled === false ? 0 : b.doc.used || 0), 0);
    const maxAll = bags.reduce((n, b) => n + (b.doc.enabled === false ? 0 : b.doc.max || 0), 0);
    return el("div", { class: "metrics compact" },
      m(fmtNum(allRows.length), "Item stacks", `${fmtNum(totals.size)} distinct items`),
      m(`${fmtNum(usedAll)} / ${fmtNum(maxAll)}`, "Slots used", "enabled bags only"),
      m(String(bags.length), "Bags captured", `${bags.filter((b) => b.doc.enabled === false).length} not enabled`),
      m(String(allRows.filter((r) => r.enchantment).length), "Enchanted items", "with charge data"));
  };
  let metricsEl = metrics();
  main.append(metricsEl);

  // global search
  const gsearch = el("input", { type: "search", id: "global-search", placeholder: "Where is… (search every bag)", "aria-label": "Search every bag" });
  const gout = el("div", { class: "card results-box hidden", id: "global-results" });
  main.append(el("div", { class: "toolbar" }, gsearch), gout);
  const nameCell = (r) => el("span", {}, r.name, enchCell(r.enchantment));
  const gtable = dataTable([
    { key: "name", label: "Item", render: nameCell },
    { key: "bagName", label: "Bag" },
    { key: "slot", label: "Slot", num: true },
    { key: "count", label: "Count", num: true },
    { key: "total", label: "Total (all bags)", num: true, sort: (r) => totals.get(r.id)?.count, render: (r) => fmtNum(totals.get(r.id)?.count) },
  ], [], { empty: "Nothing matches." });
  gout.append(el("h3", { text: "Search results" }), gtable);
  gsearch.addEventListener("input", () => {
    const q = gsearch.value.trim().toLowerCase();
    gout.classList.toggle("hidden", !q);
    gtable.setRows(q ? allRows.filter((r) => r.name.toLowerCase().includes(q) || String(r.id) === q) : []);
  });

  // one tab per bag (cross-bag search results show in the box above the tabs; there is no "All" tab)
  const bagTab = (b) => {
    const d = b.doc;
    return () => {
      const rows = allRows.filter((r) => r.bagKey === d.bag?.key);
      const filter = el("input", { type: "search", placeholder: `Filter ${d.bag?.name || "bag"}…`, "aria-label": "Filter this bag" });
      const t = dataTable([
        { key: "slot", label: "Slot", num: true },
        { key: "name", label: "Item", render: nameCell },
        { key: "count", label: "Count", num: true },
        { key: "id", label: "Item id", num: true },
        { key: "total", label: "Total (all bags)", num: true, sort: (r) => totals.get(r.id)?.count, render: (r) => { const t = totals.get(r.id); return t && t.bags.size > 1 ? `${fmtNum(t.count)} (${t.bags.size} bags)` : fmtNum(t?.count); } },
      ], rows, { initialSort: { key: "slot", dir: 1 }, empty: d.enabled === false ? "This bag is not enabled." : "Empty." });
      filter.addEventListener("input", () => t.setFilter(filter.value));
      const prog = el("progress", { class: "fill", max: String(d.max || 1), value: String(d.used || 0) });
      const meta = el("div", { class: "toolbar" }, prog, el("span", { text: `${d.used ?? "?"} of ${d.max ?? "?"} slots` }),
        badge(`access: ${d.bag?.access || "?"}`, "mute"),
        d.enabled === false ? badge("not enabled", "warn") : d.enabled === null ? badge("enabled: unknown", "mute") : null,
        d.bag?.access === "Mog House" ? el("span", { class: "badge gold", title: fmtTime(b.entry.updatedAt) }, `last seen ${fmtTime(d.updatedAt || b.entry.updatedAt)}`) : null,
        d.mogHouse === true ? badge("captured in Mog House", "mute") : null,
        filter, srcLine(d.source, b.entry.updatedAt));
      return el("div", {}, meta, t);
    };
  };
  const strip = makeTabs({ page: "inventories", charKey: char.key, label: "Bags", tabs: bags.map((b) => ({
    key: b.doc.bag?.key || b.entry.key, dataAttr: b.doc.bag?.key,
    label: b.doc.bag?.name || enums?.records?.bags?.[String(b.doc.bag?.id)]?.en || b.entry.key,
    cls: b.doc.enabled === false ? "disabled" : "", count: `${b.doc.used ?? "?"}/${b.doc.max ?? "?"}`, build: bagTab(b) })) });
  mountTabs(main, strip);
  gsearch.addEventListener("input", () => requestAnimationFrame(() => strip.refit()));

  // Partial refresh: only the bags whose file changed are redrawn (the open one at once, with its filter, sort, scroll and focus
  // kept; hidden ones when next opened). The totals column of other bags is brought up to date the same lazy way. The search box
  // above the tabs keeps its text and shows the new results. A bag that appears or goes away draws the page again.
  const keyOf = (b) => b.doc.bag?.key || b.entry.key;
  onUpdate(async ({ changed }) => {
    const bagKeys = [...changed].filter((k) => k.startsWith("bag."));
    if (!bagKeys.length) return [];
    const ents = data.entries("bag.");
    if (ents.map((e) => e.key).join("|") !== entries.map((e) => e.key).join("|")) return false;
    const fresh = (await Promise.all(ents.map((e) => data.section(e.key)))).map((s, i) => ({ entry: ents[i], doc: s.data, error: s.error }));
    if (fresh.some((b) => !b.doc)) return false;
    fresh.sort((a, b) => (a.doc.bag?.id ?? 99) - (b.doc.bag?.id ?? 99));
    if (fresh.map(keyOf).join("|") !== bags.map(keyOf).join("|")) return false;
    const oldTotals = totals;
    bags = fresh;
    allRows = bagRows(bags.map((b) => b.doc));
    totals = stackTotals(allRows);
    const nm = metrics();
    metricsEl.replaceWith(nm);
    metricsEl = nm;
    if (gsearch.value.trim()) gsearch.dispatchEvent(new Event("input"));
    const done = [];
    const moved = new Set(bags.filter((b) => bagKeys.includes(b.entry.key)).map(keyOf));
    const totalMoved = (k) => allRows.some((r) => r.bagKey === k && (oldTotals.get(r.id)?.count !== totals.get(r.id)?.count));
    for (const b of bags) {
      const k = keyOf(b);
      if (!moved.has(k) && !totalMoved(k)) continue;
      const how = strip.update(k, { build: bagTab(b), count: `${b.doc.used ?? "?"}/${b.doc.max ?? "?"}` });
      if (moved.has(k)) done.push(how === "redrawn" ? (b.doc.bag?.name || k) : `${b.doc.bag?.name || k} (when opened)`);
    }
    return done;
  });
});

function enchCell(e) {
  const b = enchantmentBadge(e);
  return b ? [" ", badge(b.charges, "gold"), " ", badge(b.ready, b.usable ? "ok" : "warn")] : null;
}

function m(val, label, detail) {
  return el("div", { class: "metric" }, el("div", { class: "metric-val", text: String(val) }), el("div", { class: "metric-label", text: label }), el("div", { class: "metric-detail", text: detail || "" }));
}
