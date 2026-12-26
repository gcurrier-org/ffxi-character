// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { el, initPage, badge, callout, ageBadge, srcLine } from "../ui.js";
import { loadRef } from "../lib/data.js";
import { fmtNum, fmtTime } from "../lib/format.js";
import { bagRows, stackTotals, enchantmentBadge } from "../lib/joins.js";
import { dataTable } from "../table.js";
import { makeTabs, mountTabs } from "../tabs.js";

function buildSlipRows(slipsDoc) {
  if (!slipsDoc || !Array.isArray(slipsDoc.slips)) return [];
  const rows = [];
  for (const s of slipsDoc.slips) {
    const slipName = s.slip_name || `Storage Slip ${String(s.slip_number || 0).padStart(2, "0")}`;
    const heldIn = s.bag_name || s.bag || "—";
    for (const it of s.items || []) {
      rows.push({
        id: it.id,
        name: it.name || `Item #${it.id}`,
        bagKey: "porter_slips",
        bagName: `Porter · ${slipName}`,
        slipName,
        slipNumber: s.slip_number || 0,
        heldIn,
        slot: "—",
        count: 1,
        enchantment: null,
      });
    }
  }
  return rows;
}

initPage("inventories", async ({ main, data, char, onUpdate }) => {
  const entries = data.entries("bag.");
  const [secs, slipsInit] = await Promise.all([
    Promise.all(entries.map((e) => data.section(e.key))),
    data.section("storage_slips"),
  ]);
  let slipsSec = slipsInit;
  let enums = null;
  try { enums = await loadRef("enums"); } catch (e) { /* labels fall back to the files */ }
  let bags = secs.map((s, i) => ({ entry: entries[i], doc: s.data, error: s.error })).filter((b) => b.doc);
  bags.sort((a, b) => (a.doc.bag?.id ?? 99) - (b.doc.bag?.id ?? 99));
  const failed = secs.filter((s) => !s.data);
  if (!entries.length) { main.append(callout("info", "No bags captured yet.", "Run //ci update in game.")); return; }
  if (failed.length) main.append(callout("warn", `${failed.length} bag file(s) could not be read.`, "The addon may be writing them; reload in a moment."));

  let allBagRows = bagRows(bags.map((b) => b.doc));
  let slipItemRows = buildSlipRows(slipsSec?.data);
  let allRows = [...allBagRows, ...slipItemRows];
  let totals = stackTotals(allRows);

  const metrics = () => {
    const usedAll = bags.reduce((n, b) => n + (b.doc.enabled === false ? 0 : b.doc.used || 0), 0);
    const maxAll = bags.reduce((n, b) => n + (b.doc.enabled === false ? 0 : b.doc.max || 0), 0);
    const slipCount = Array.isArray(slipsSec?.data?.slips) ? slipsSec.data.slips.length : 0;
    const slipDetail = slipsSec?.data
      ? `${slipCount} slip${slipCount === 1 ? "" : "s"} owned`
      : "reload CharacterInfo 0.6.0+";
    return el("div", { class: "metrics compact" },
      m(fmtNum(allBagRows.length), "Item stacks", `${fmtNum(totals.size)} distinct items`),
      m(`${fmtNum(usedAll)} / ${fmtNum(maxAll)}`, "Slots used", "enabled bags only"),
      m(String(bags.length), "Bags captured", `${bags.filter((b) => b.doc.enabled === false).length} not enabled`),
      m(slipsSec?.data ? fmtNum(slipItemRows.length) : "—", "Porter Slip items", slipDetail),
      m(String(allBagRows.filter((r) => r.enchantment).length), "Enchanted items", "with charge data"));
  };
  let metricsEl = metrics();
  main.append(metricsEl);

  // global search (bags + Porter Moogle Storage Slips)
  const gsearch = el("input", {
    type: "search",
    id: "global-search",
    placeholder: "Where is… (search every bag & Porter Slips)",
    "aria-label": "Search every bag and Porter Slips",
  });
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
    gtable.setRows(q ? allRows.filter((r) => r.name.toLowerCase().includes(q) || (r.bagName || "").toLowerCase().includes(q) || String(r.id) === q) : []);
  });

  // one tab per bag
  const bagTab = (b) => {
    const d = b.doc;
    return () => {
      const rows = allBagRows.filter((r) => r.bagKey === d.bag?.key);
      const filter = el("input", { type: "search", placeholder: `Filter ${d.bag?.name || "bag"}…`, "aria-label": "Filter this bag" });
      const t = dataTable([
        { key: "slot", label: "Slot", num: true },
        { key: "name", label: "Item", render: nameCell },
        { key: "count", label: "Count", num: true },
        { key: "id", label: "Item id", num: true },
        { key: "total", label: "Total (all bags)", num: true, sort: (r) => totals.get(r.id)?.count, render: (r) => fmtNum(totals.get(r.id)?.count) },
      ], rows, { empty: d.enabled === false ? "This bag is not enabled on this character." : "Bag is empty." });
      filter.addEventListener("input", () => t.setFilter(filter.value));
      const acc = d.bag?.access || enums?.records?.find((e) => e.name === "bag_access")?.values?.[d.bag?.id];
      const meta = el("div", { class: "bag-meta" },
        badge(`${d.used ?? "?"} / ${d.max ?? "?"}`, d.enabled === false ? "mute" : "gold"),
        acc ? badge(acc, "mute") : null,
        d.enabled === false ? badge("not enabled", "warn") : null,
        d.updatedAt ? ageBadge(d.updatedAt) : null,
        el("span", { class: "src" }, srcLine(d.source, d.updatedAt)));
      return el("div", { class: "bag-panel" }, meta, el("div", { class: "toolbar" }, filter), t);
    };
  };

  // Porter Moogle Storage Slips tab
  const porterTab = () => {
    const doc = slipsSec?.data;
    if (!doc || !Array.isArray(doc.slips)) {
      return el("div", { class: "bag-panel", id: "porter-slips-panel" },
        callout("info", "Storage Slips not captured yet.", "Reload CharacterInfo 0.6.0+ in game (//lua reload characterinfo) and run //ci update to decode Porter Moogle Storage Slips 01-33 locally from bag item extdata (no extra packets).")
      );
    }
    const rows = slipItemRows;
    const emptySlips = doc.slips.filter((s) => !Array.isArray(s.items) || s.items.length === 0);
    const filter = el("input", { type: "search", id: "porter-slips-filter", placeholder: "Filter Porter Slip items or slip number…", "aria-label": "Filter Porter Slip items" });
    const t = dataTable([
      { key: "slipName", label: "Slip", sort: (r) => r.slipNumber },
      { key: "name", label: "Item" },
      { key: "heldIn", label: "Held in" },
      { key: "id", label: "Item id", num: true },
    ], rows, { empty: doc.slips.length ? "Owned Storage Slips are currently empty." : "No Porter Moogle Storage Slips found in bags." });
    filter.addEventListener("input", () => t.setFilter(filter.value));
    const meta = el("div", { class: "bag-meta" },
      badge(`${fmtNum(rows.length)} item${rows.length === 1 ? "" : "s"}`, rows.length ? "gold" : "mute"),
      badge(`${doc.slips.length} slip${doc.slips.length === 1 ? "" : "s"} owned`, "mute"),
      doc.updatedAt ? ageBadge(doc.updatedAt) : null,
      el("span", { class: "src" }, srcLine(doc.source || "windower-slips", doc.updatedAt)));
    const emptyNote = emptySlips.length
      ? el("p", { class: "small slips-empty-note", text: "Owned empty slips: " + emptySlips.map((s) => `${s.slip_name}${s.bag_name || s.bag ? " (" + (s.bag_name || s.bag) + ")" : ""}`).join(", ") })
      : null;
    return el("div", { class: "bag-panel", id: "porter-slips-panel" }, meta, emptyNote, el("div", { class: "toolbar" }, filter), t);
  };

  const porterCountLabel = () => (slipsSec?.data ? String(slipItemRows.length) : "—");
  const strip = makeTabs({
    page: "inventories", charKey: char.key, label: "Bags",
    tabs: [
      ...bags.map((b) => ({
        key: b.doc.bag?.key || b.entry.key,
        label: b.doc.bag?.name || b.entry.key,
        count: `${b.doc.used ?? "?"}/${b.doc.max ?? "?"}`,
        cls: b.doc.enabled === false ? "disabled" : "",
        dataAttr: b.doc.bag?.key,
        build: bagTab(b),
      })),
      {
        key: "porter_slips",
        label: "Porter Slips",
        count: porterCountLabel(),
        cls: "",
        dataAttr: "porter_slips",
        build: porterTab,
      },
    ],
  });
  mountTabs(main, strip);

  const keyOf = (b) => b.doc.bag?.key || b.entry.key;
  onUpdate(async ({ changed }) => {
    const bagKeys = [...changed].filter((k) => k.startsWith("bag."));
    const slipsChanged = changed.has("storage_slips");
    if (!bagKeys.length && !slipsChanged) return [];
    const oldTotals = totals;
    if (bagKeys.length) {
      const ents = data.entries("bag.");
      if (ents.map((e) => e.key).join("|") !== entries.map((e) => e.key).join("|")) return false;
      const fresh = (await Promise.all(ents.map((e) => data.section(e.key)))).map((s, i) => ({ entry: ents[i], doc: s.data, error: s.error }));
      if (fresh.some((b) => !b.doc)) return false;
      fresh.sort((a, b) => (a.doc.bag?.id ?? 99) - (b.doc.bag?.id ?? 99));
      if (fresh.map(keyOf).join("|") !== bags.map(keyOf).join("|")) return false;
      bags = fresh;
      allBagRows = bagRows(bags.map((b) => b.doc));
    }
    if (slipsChanged) {
      slipsSec = await data.section("storage_slips");
      slipItemRows = buildSlipRows(slipsSec?.data);
    }
    allRows = [...allBagRows, ...slipItemRows];
    totals = stackTotals(allRows);
    const nm = metrics();
    metricsEl.replaceWith(nm);
    metricsEl = nm;
    if (gsearch.value.trim()) gsearch.dispatchEvent(new Event("input"));
    const done = [];
    if (bagKeys.length) {
      const moved = new Set(bags.filter((b) => bagKeys.includes(b.entry.key)).map(keyOf));
      const totalMoved = (k) => allBagRows.some((r) => r.bagKey === k && (oldTotals.get(r.id)?.count !== totals.get(r.id)?.count));
      for (const b of bags) {
        const k = keyOf(b);
        if (!moved.has(k) && !totalMoved(k)) continue;
        const how = strip.update(k, { build: bagTab(b), count: `${b.doc.used ?? "?"}/${b.doc.max ?? "?"}` });
        if (moved.has(k)) done.push(how === "redrawn" ? (b.doc.bag?.name || k) : `${b.doc.bag?.name || k} (when opened)`);
      }
    }
    if (slipsChanged) {
      const how = strip.update("porter_slips", { build: porterTab, count: porterCountLabel() });
      done.push(how === "redrawn" ? "Porter Slips" : "Porter Slips (when opened)");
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
