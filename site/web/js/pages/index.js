// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { el, initPage, ageBadge, badge, callout, SITE_VERSION } from "../ui.js";
import { loadRef } from "../lib/data.js";
import { fmtTime } from "../lib/format.js";

initPage("index", async ({ main, characters, index }) => {
  if (!characters.length) {
    main.append(callout("info", "No characters yet.", "Run //ci update in game, or turn auto-update on with //ci auto zone on."));
  } else {
    main.append(el("div", { class: "char-cards" }, characters.map((c) => {
      const jobs = [c.mainJob && `${c.mainJob.abbr}${c.mainJob.level ?? ""}`, c.subJob && `${c.subJob.abbr}${c.subJob.level ?? ""}`].filter(Boolean).join(" / ");
      return el("a", { class: "char-card", href: `stats.html?c=${encodeURIComponent(c.key)}` },
        el("p", { class: "name", text: c.name || c.key }),
        el("div", { class: "jobs", text: jobs || "jobs unknown" }),
        el("div", { class: "jobs", text: c.itemLevel != null ? `Item level ${c.itemLevel}` : "" }),
        el("div", { class: "chips" }, ageBadge(c.updatedAt, "updated")));
    })));
  }
  let ref = null;
  try { ref = await loadRef("index"); } catch (e) { /* shown below */ }
  main.append(el("div", { class: "metrics" },
    el("div", { class: "metric" }, el("div", { class: "metric-val", text: String(characters.length) }), el("div", { class: "metric-label", text: "Characters" }),
      el("div", { class: "metric-detail", text: index?.updatedAt ? `index ${fmtTime(index.updatedAt)}` : "characters.json" })),
    el("div", { class: "metric" }, el("div", { class: "metric-val", text: ref ? ref.generatedAt.slice(0, 10) : "—" }), el("div", { class: "metric-label", text: "Reference data built" }),
      el("div", { class: "metric-detail", text: ref ? `game resource files dated ${ref.resCopy?.spellsDate || "?"}` : "ref/index.json missing" })),
    el("div", { class: "metric" }, el("div", { class: "metric-val", text: "v" + SITE_VERSION }), el("div", { class: "metric-label", text: "Site version" }),
      el("div", { class: "metric-detail", text: "spec website.md v0.4" })),
    el("div", { class: "metric" }, el("div", { class: "metric-val", text: index?.generator?.version || "—" }), el("div", { class: "metric-label", text: "Addon version" }),
      el("div", { class: "metric-detail", text: index?.generator?.addon || "CharacterInfo" }))));
}, { needCharacter: false });
