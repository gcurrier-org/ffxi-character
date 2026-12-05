// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { el, initPage, badge, callout, ageBadge, srcLine, statusBadge, na } from "../ui.js";
import { fmtTime, age } from "../lib/format.js";
import { missionsModel, questsModel, MISSION_NOTE_IMPLIED } from "../lib/missions.js";
import { makeTabs, mountTabs } from "../tabs.js";
import { dataTable } from "../table.js";

const keysOf = (data) => (data.manifest?.files || []).map((f) => f.key).join(", ") || "none";

export const NOT_CAPTURED = "not captured yet - zone once in game";

function problem(sec, what, data) {
  if (sec.error === "missing") return callout("info", `${what}: ${NOT_CAPTURED}.`, `The manifest has no "${what.toLowerCase()}" entry (keys present: ${keysOf(data)}).`);
  return callout("warn", `${what} could not be read (${sec.error}).`, `The addon may be writing it right now. Reload in a moment. If it keeps failing: ${NOT_CAPTURED}.`);
}

/** Banner for a file the manifest marks partial / not_received: whatever is present is still shown. */
function partialBanner(sec, what) {
  const st = sec.entry?.status;
  if (st !== "partial" && st !== "not_received") return null;
  const c = callout("warn", `${what}: ${NOT_CAPTURED}.`, `The manifest status is ${st}, so this list may be incomplete. Anything below is only what the file contains so far.`);
  c.classList.add("compact");
  c.dataset.banner = what.toLowerCase();
  return c;
}

initPage("missions", async ({ main, data, char }) => {
  const [msec, qsec] = await Promise.all([data.section("missions"), data.section("quests")]);
  const mm = msec.data ? missionsModel(msec.data) : null;
  const qm = qsec.data ? questsModel(qsec.data) : null;
  if (msec.data && msec.data.section && msec.data.section !== "missions") main.append(callout("warn", "missions.json looks like a different section.", `section is "${msec.data.section}".`));
  if (!mm) main.append(problem(msec, "Missions", data));
  if (!qm) main.append(problem(qsec, "Quests", data));
  if (!mm && !qm) return;

  for (const [sec, what, model] of [[msec, "Missions", mm], [qsec, "Quests", qm]]) { const b = model ? partialBanner(sec, what) : null; if (b) main.append(b); }

  // ---- status strip: source, age, nation, counts
  const sec = mm ? msec : qsec;
  const strip = el("div", { class: "toolbar" },
    ageBadge(sec.data.updatedAt || sec.entry?.updatedAt, "data updated"),
    mm?.nation ? badge(`${mm.nation.name}${mm.rank != null ? ` · rank ${mm.rank}` : ""}`, "gold") : null,
    mm && mm.parts.count ? el("span", { class: "badge mute", title: `${mm.parts.count} packet parts; newest ${fmtTime(mm.parts.newest)}` }, `packet parts: oldest ${age(mm.parts.oldest)}`) : null,
    mm?.flagged ? badge(`${mm.flagged} line(s) unmapped`, "warn") : null,
    msec.entry?.status && msec.entry.status !== "ok" ? statusBadge(msec.entry.status) : null,
    el("span", { class: "src" }, "source: ", (mm?.source || qm?.source || "packet-0x056"), " · names come with the data (Windower res has no mission or quest tables)"));
  main.append(strip);
  for (const w of [...(mm?.warnings || []), ...(qm?.warnings || [])]) main.append(el("p", { class: "small", text: `Data check: ${w}` }));

  const none = { parent: null, parentKey: null };
  if (!mm || !qm) {
    // a single dataset: no outer strip, just the inner one
    main.append(mm ? missionsPanel(mm, char, none) : questsPanel(qm, char, none));
    return;
  }
  mountTabs(main, makeTabs({ page: "missions", charKey: char.key, label: "Missions and quests", fit: false, tabs: [
    { key: "missions", label: "Missions", build: (ctx) => missionsPanel(mm, char, ctx) },
    { key: "quests", label: "Quests", build: (ctx) => questsPanel(qm, char, ctx) },
  ] }));
});

function missionsPanel(mm, char, ctx) {
  const wrap = el("div");
  const curLine = (c) => c ? el("p", { class: "cur-line" }, el("strong", { text: "Current: " }),
    c.kind === "none" ? na("no mission in progress") : el("span", { class: "big", text: c.text }),
    c.flagged ? [" ", badge("name not in the addon's table", "warn")] : null, c.note ? [" ", el("span", { class: "small", text: c.note })] : null)
    : el("p", { class: "cur-line small", text: "No current-mission row for this line in the file." });
  const tabs = mm.lines.map((l) => ({
    key: l.base || l.key, label: l.current?.chapter || l.label, count: l.rows.length,
    build: () => el("div", {}, curLine(l.current),
      l.source === "not_captured" ? null : el("p", { class: "small", text: `${l.rows.length} completed${l.unnamed ? ` · ${l.unnamed} without a name in the addon's table (shown as Mission #id)` : ""}.` }),
      l.note ? el("p", { class: "small", text: l.note }) : null,
      l.rows.length
        ? dataTable([{ key: "id", label: "Id", num: true, render: (r) => String(r.id ?? "?") }, { key: "label", label: "Completed mission", render: (r) => (r.unnamed ? el("span", { class: "na", text: r.label }) : r.label) }],
          l.rows, { initialSort: { key: "id", dir: 1 } })
        : el("p", { class: "empty", text: l.source === "not_captured" ? "Completed missions could not be worked out for this line." : "No missions completed in this line." }))
  }));
  if (mm.currentOnly.length || mm.nothing.length) tabs.push({
    key: "current-only", label: "Current only", count: mm.currentOnly.length,
    build: () => el("div", {}, el("p", { class: "small", text: MISSION_NOTE_IMPLIED }),
      mm.currentOnly.length ? dataTable([{ key: "chapter", label: "Line" }, { key: "text", label: "Current mission", render: (c) => (c.flagged ? el("span", {}, c.text, " ", badge("name not in the addon's table", "warn")) : c.text) },
        { key: "note", label: "Note", render: (c) => c.note || "—" }], mm.currentOnly, { initialSort: { key: "chapter", dir: 1 } }) : el("p", { class: "empty", text: "No current-only lines in progress." }),
      mm.nothing.length ? el("p", { class: "small", text: `Nothing recorded for: ${mm.nothing.join(", ")}.` }) : null),
  });
  if (!tabs.length) return el("p", { class: "empty", text: "The file has no mission rows." });
  return nested(wrap, { page: "missions", charKey: char.key, label: "Mission lines", tabs, ctx });
}

function questsPanel(qm, char, ctx) {
  const wrap = el("div");
  const tabs = qm.logs.map((l) => ({
    key: l.key, label: l.name, count: l.rows.length,
    build: () => el("div", {}, el("p", { class: "small", text: `${l.currentCount} current · ${l.completedCount} completed${l.unnamed ? ` · ${l.unnamed} without a name (shown as Quest #id)` : ""}. Current first, then by id (ids are packet positions, not a story order).` }),
      dataTable([{ key: "status", label: "Status", render: (r) => (r.status === "current" ? badge("current", "gold") : r.status === "completed" ? badge("completed", "ok") : badge(r.status, "mute")), sort: (r) => (r.status === "current" ? 0 : 1) },
        { key: "id", label: "Id", num: true, render: (r) => String(r.id ?? "?") }, { key: "label", label: "Quest", render: (r) => (r.unnamed ? el("span", { class: "na", text: r.label }) : r.label) }], l.rows)),
  }));
  if (!tabs.length) return el("p", { class: "empty", text: "No quests recorded." });
  wrap.append(qm.empty.length ? el("p", { class: "small", text: `No quests recorded in: ${qm.empty.join(", ")}.` }) : null);
  return nested(wrap, { page: "missions", charKey: char.key, label: "Quest logs", tabs, ctx });
}

function nested(wrap, { page, charKey, label, tabs, ctx }) {
  const t = makeTabs({ page, charKey, label, tabs, level: ctx.parent ? ctx.parent.level + 1 : 0, parent: ctx.parent, parentKey: ctx.parentKey, fit: true });
  wrap.append(t.root);
  queueMicrotask(() => t.start()); // draw once the outer panel has attached this node
  return wrap;
}
