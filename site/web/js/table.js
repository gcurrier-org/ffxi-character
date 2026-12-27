// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Small sortable / filterable table. Cells are text unless a column supplies render() returning a Node.
import { el } from "./ui.js";

/**
 * columns: [{key, label, num?, sort?:(row)=>value, compare?:(a, b)=>number, render?:(row)=>Node|string}]   compare (1.5.2): own ascending order for the column.
 * opts: {filterText?:string, rowClass?:(row)=>string, empty?:string, initialSort?:{key,dir},
 *        tieBreak?:(a, b, sortKey, dir)=>number}   tieBreak (1.5.2): orders rows the sorted column leaves equal; not reversed with dir.
 */
export function dataTable(columns, rows, opts = {}) {
  let sortKey = opts.initialSort?.key || null, dir = opts.initialSort?.dir || 1, filter = "";
  const tbody = el("tbody");
  const ths = columns.map((c) => {
    const th = el("th", { class: `sortable${c.num ? " num" : ""}`, scope: "col", tabindex: "0", text: c.label });
    const go = () => { if (sortKey === c.key) dir = -dir; else { sortKey = c.key; dir = 1; } draw(); };
    th.addEventListener("click", go);
    th.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    return th;
  });
  const table = el("table", { class: "data" }, el("thead", {}, el("tr", {}, ths)), tbody);
  const val = (c, r) => (c.sort ? c.sort(r) : r[c.key]);
  function draw() {
    ths.forEach((th, i) => th.setAttribute("aria-sort", columns[i].key === sortKey ? (dir > 0 ? "ascending" : "descending") : "none"));
    let list = rows;
    if (filter) {
      const f = filter.toLowerCase();
      list = list.filter((r) => columns.some((c) => String(val(c, r) ?? "").toLowerCase().includes(f)));
    }
    if (sortKey) {
      const c = columns.find((x) => x.key === sortKey);
      list = list.slice().sort((a, b) => {
        const x = val(c, a), y = val(c, b);
        if (!c.compare && x == null && y == null) return 0;
        if (c.compare) return (c.compare(a, b) * dir) || (opts.tieBreak ? opts.tieBreak(a, b, sortKey, dir) || 0 : 0);
        if (x == null) return 1;
        if (y == null) return -1;
        const d = (c.compare ? c.compare(a, b) : (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y)))) * dir;
        return d || (opts.tieBreak ? opts.tieBreak(a, b, sortKey, dir) || 0 : 0);
      });
    }
    tbody.replaceChildren(...(list.length ? list.map((r) => el("tr", { class: opts.rowClass ? opts.rowClass(r) : null },
      columns.map((c) => el("td", { class: c.num ? "num" : null }, c.render ? c.render(r) : (r[c.key] ?? "—"))))) :
      [el("tr", {}, el("td", { colspan: columns.length, class: "empty", text: opts.empty || "Nothing to show." }))]));
    table.dataset.rows = String(list.length);
  }
  draw();
  table.setFilter = (t) => { filter = t || ""; draw(); };
  table.setRows = (r) => { rows = r; draw(); };
  return table;
}
