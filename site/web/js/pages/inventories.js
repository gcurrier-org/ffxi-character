// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { el, initPage, badge, callout, ageBadge, srcLine } from "../ui.js";
import { loadRef } from "../lib/data.js";
import { fmtNum, fmtTime } from "../lib/format.js";
import { bagRows, stackTotals, enchantmentBadge } from "../lib/joins.js";
import { dataTable } from "../table.js";
import { makeTabs, mountTabs } from "../tabs.js";

initPage("inventories", async ({ main, data, char }) => {
  const entries = data.entries("bag.");
  const secs = await Promise.all(entries.map((e) => data.section(e.key)));
  let enums = null;
  try { enums = await loadRef("enums"); } catch (e) { /* labels fall back to the files */ }
  const bags = secs.map((s, i) => ({ entry: entries[i], doc: s.data, error: s.error })).filter((b) => b.doc);
  bags.sort((a, b) => (a.doc.bag?.id ?? 99) - (b.doc.bag?.id ?? 99));
  const failed = secs.filter((s) => !s.data);
  if (!entries.length) { main.append(callout("info", "No bags captured yet.", "Run //ci update in game.")); return; }
  if (failed.length) main.append(callout("warn", `${failed.length} bag file(s) could not be read.`, "The addon may be writing them; reload in a moment."));

  const allRows = bagRows(bags.map((b) => b.doc));
  const totals = stackTotals(allRows);
  const usedAll = bags.reduce((n, b) => n + (b.doc.enabled === false ? 0 : b.doc.used || 0), 0);
  const maxAll = bags.reduce((n, b) => n + (b.doc.enabled === false ? 0 : b.doc.max || 0), 0);
  main.append(el("div", { class: "metrics compact" },
    m(fmtNum(allRows.length), "Item stacks", `${fmtNum(totals.size)} distinct items`),
    m(`${fmtNum(usedAll)} / ${fmtNum(maxAll)}`, "Slots used", "enabled bags only"),
    m(String(bags.length), "Bags captured", `${bags.filter((b) => b.doc.enabled === false).length} not enabled`),
    m(String(allRows.filter((r) => r.enchantment).length), "Enchanted items", "with charge data")));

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
});

function enchCell(e) {
  const b = enchantmentBadge(e);
  return b ? [" ", badge(b.charges, "gold"), " ", badge(b.ready, b.usable ? "ok" : "warn")] : null;
}

function m(val, label, detail) {
  return el("div", { class: "metric" }, el("div", { class: "metric-val", text: String(val) }), el("div", { class: "metric-label", text: label }), el("div", { class: "metric-detail", text: detail || "" }));
}
