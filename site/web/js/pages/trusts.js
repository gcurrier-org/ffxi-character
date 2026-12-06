// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { el, initPage, badge, callout, srcLine } from "../ui.js";
import { loadRef } from "../lib/data.js";
import { joinTrusts } from "../lib/joins.js";
import { makeTabs, mountTabs } from "../tabs.js";
import { dataTable } from "../table.js";
import { lineupTabs } from "./trust-lineups.js";

const ROLE_CLASS = { Tank: "Tank", Healer: "Healer", Support: "Support", "Melee Fighter": "Melee", "Ranged Fighter": "Ranged", "Offensive Caster": "Caster", Special: "Special" };

initPage("trusts", async ({ main, data, char, onUpdate }) => {
  const sec = await data.section("trusts");
  if (!sec.data) { main.append(callout("info", "Trusts not captured yet.", "Run //ci update in game.")); return; }
  let spells, trusts, notes = null;
  try { [spells, trusts] = await Promise.all([loadRef("spells"), loadRef("trusts")]); }
  catch (e) { main.append(callout("warn", "This install is incomplete.", "Re-extract the release zip into the site folder so the reference files are present.")); return; }
  // verified notes overlay (FFXIclopedia, then BG-Wiki), joined by res spell id; it wins over the merged trusts.json copy
  try { notes = await loadRef("trust_notes"); } catch (e) { notes = null; }
  const noteById = new Map((notes?.records || []).filter((n) => Number.isInteger(n.id)).map((n) => [n.id, n]));
  const joined = (doc) => {
    const j = joinTrusts(doc.trustIds, spells, trusts);
    if (notes) for (const r of j.rows) if (r.learned) r.info = noteById.get(r.id) || null;
    return j;
  };
  let { rows, learnedCount, total } = joined(sec.data);
  // a note without a role (no source states one) is still shown, under "Role unconfirmed"
  const roles = trusts.vocab?.roles || [];
  const tagLabels = trusts.vocab?.tagLabels || {};

  const metrics = () => el("div", { class: "metrics compact" },
    m(`${learnedCount} of ${total}`, "Trusts learned", "joined by spell id"),
    m(String(rows.filter((r) => r.learned && r.info).length), "With notes", "FFXIclopedia, then BG-Wiki"),
    m(String(new Set(rows.filter((r) => r.info).map((r) => r.info.role)).size), "Roles", "role tabs"),
    m((spells.sources?.[0]?.retrievedAt) || "—", "Spell list date", "game resource file"));
  let metricsEl = metrics();
  main.append(metricsEl);

  const q = el("input", { type: "search", placeholder: "Search name, job, trait…", "aria-label": "Search trusts" });
  const tag = el("select", { "aria-label": "Situation" }, el("option", { value: "", text: "Any situation" }), Object.entries(tagLabels).map(([k, v]) => el("option", { value: k, text: v })));
  main.append(el("div", { class: "toolbar" }, q, tag, el("span", { class: "small", text: "Tabs are trust roles (learned trusts only); unlearned trusts are listed under Not learned." })));

  // tabs: one per role, plus learned trusts whose role no source states, plus learned trusts without notes (each only
  // if any), plus the not-learned list. No "All" tab.
  const inRole = (r) => r.info && roles.includes(r.info.role);
  const tabKeys = (list) => [...roles, ...(list.some((r) => r.learned && r.info && !inRole(r)) ? ["role-unconfirmed"] : []),
    ...(list.some((r) => r.learned && !r.info) ? ["no-guide-notes"] : []), "not-learned"];
  const LABEL = { "role-unconfirmed": "Role unconfirmed", "no-guide-notes": "No notes", "not-learned": "Not learned" };
  const tabDefs = tabKeys(rows).map((k) => ({ key: k, label: LABEL[k] || k }));
  const lists = Object.fromEntries(tabDefs.map((t) => [t.key, el("div", { class: "trust-list" })]));
  const unlearnedTable = dataTable([{ key: "name", label: "Trust" }, { key: "id", label: "Spell id", num: true }], [], { empty: "No unlearned trusts match." });
  lists["not-learned"] = el("div", {}, el("p", { class: "small", text: "Details are shown only for trusts the character has learned." }), unlearnedTable);
  const lineups = {};   // lineups.refresh(...) is set by the Lineups tab once it has been drawn
  const strip = makeTabs({ page: "trusts", charKey: char.key, label: "Trust roles", tabs: [...tabDefs.map((t) => ({ ...t, count: 0, build: () => lists[t.key] })), ...lineupTabs({ rows: () => rows, char, data, api: lineups })] });
  mountTabs(main, strip);
  let srcEl = el("p", {}, srcLine(sec.data.source || "windower-api", sec.entry?.updatedAt));
  main.append(srcEl);

  const tabOf = (r) => (!r.learned ? "not-learned" : inRole(r) ? r.info.role : r.info ? "role-unconfirmed" : "no-guide-notes");
  function draw() {
    const term = q.value.trim().toLowerCase();
    const vis = rows.filter((r) => {
      if (tag.value && !r.info) return false;
      if (tag.value && !(r.info.tags || []).includes(tag.value)) return false;
      if (term) {
        const hay = [r.name, r.info?.mainJob, r.info?.subJob, r.info?.summary, ...(r.info?.traits || []), r.info?.tip].join(" ").toLowerCase();
        if (!hay.includes(term)) return false;
      }
      return true;
    }).sort((a, b) => a.name.localeCompare(b.name));
    for (const t of tabDefs) {
      const mine = vis.filter((r) => tabOf(r) === t.key);
      strip.setCount(t.key, mine.length);
      if (t.key === "not-learned") { unlearnedTable.setRows(mine); continue; }
      lists[t.key].replaceChildren(...(mine.length ? mine.map(cardFor) : [el("p", { class: "empty", text: "No trusts match." })]));
    }
  }
  function cardFor(r) {
    if (!r.learned) {
      // details only for learned trusts
      return el("article", { class: "trust-card" }, el("div", { class: "trust-top" }, el("h4", { class: "trust-name", text: r.name }), badge("not learned", "mute"), el("span", { class: "trust-jobs", text: `spell id ${r.id}` })));
    }
    const i = r.info;
    if (!i) return el("article", { class: "trust-card" }, el("div", { class: "trust-top" }, el("h4", { class: "trust-name", text: r.name }), learnedBadge()), el("p", { class: "empty", text: "No notes for this trust." }));
    return el("article", { class: `trust-card ${ROLE_CLASS[i.role] || ""}` },
      el("div", { class: "trust-top" }, el("h4", { class: "trust-name", text: r.name }),
        el("span", { class: "trust-jobs", text: `${i.role || "Role unconfirmed"} · ${i.mainJob || "?"}${i.subJob ? " / " + i.subJob : ""}` }),
        learnedBadge()),
      el("div", { class: "tags" }, (i.tags || []).map((t) => el("span", { class: "tag", text: tagLabels[t] || t }))),
      i.summary ? el("p", { class: "trust-desc", text: i.summary }) : null,
      (i.traits || []).length ? el("ul", { class: "traits" }, i.traits.map((t) => el("li", { text: t }))) : null,
      i.tip ? el("p", { class: "note", text: `Tip: ${i.tip}` }) : null,
      i.note ? el("p", { class: "note", text: i.note }) : null,
      unconfirmedList(i),
      sourceLinks(i));
  }
  [q, tag].forEach((x) => x.addEventListener("input", draw));
  draw();

  // Partial refresh: a new trusts.json redraws the trust lists and counts (search box, situation, open tab, scroll and focus stay);
  // a new status.json only matters to the Lineups tab, and only when the job levels in it moved. Nothing else on this page changes.
  onUpdate(async ({ changed }) => {
    const done = [];
    let trustsMoved = false;
    if (changed.has("trusts")) {
      const s2 = await data.section("trusts");
      if (!s2.data) return false;                                  // trusts.json went away: draw the page as at load
      const j = joined(s2.data);
      if (tabKeys(j.rows).join("|") !== tabDefs.map((t) => t.key).join("|")) return false;   // a role tab appears or goes away
      const learnedBefore = rows.filter((r) => r.learned).map((r) => r.id).join(",");
      ({ rows, learnedCount, total } = j);
      trustsMoved = rows.filter((r) => r.learned).map((r) => r.id).join(",") !== learnedBefore;
      const fresh = metrics();
      metricsEl.replaceWith(fresh);
      metricsEl = fresh;
      const src = el("p", {}, srcLine(s2.data.source || "windower-api", s2.entry?.updatedAt));
      srcEl.replaceWith(src);
      srcEl = src;
      const top = strip.panel.scrollTop;
      draw();                                                      // the lists and tab counts; the inputs above them are untouched
      strip.panel.scrollTop = top;
      done.push("trust lists");
    }
    if (lineups.refresh && (trustsMoved || changed.has("status"))) {
      if (await lineups.refresh({ trustsMoved, statusChanged: changed.has("status") })) done.push("lineups");
    }
    return done;
  });
});

// Learned status always comes from the character's spell list; it is separate from the note sources below.
function learnedBadge() {
  return el("span", { class: "learned-wrap", title: "Learned status is read from the character's spell list" },
    badge("Learned", "ok"), el("span", { class: "learned-src", text: "spell list" }));
}

// What no source states (or what the wiki itself flags), with the reason. Empty for verified Trust Guide notes.
const FIELD_LABEL = { role: "Role", job: "Job", summary: "What it does", all: "Everything" };
function unconfirmedList(i) {
  const u = (i.unconfirmed || []).filter((x) => x && typeof x === "object");
  if (!u.length) return null;
  const label = (f) => FIELD_LABEL[f] || (/^traits\[(\d+)\]$/.test(f) ? `Line ${Number(f.match(/\d+/)[0]) + 1}` : f);
  return el("div", { class: "trust-unconfirmed" }, el("p", { class: "small", text: "Unconfirmed:" }),
    el("ul", { class: "small" }, u.map((x) => el("li", { text: `${label(x.field)}: ${x.reason}` }))));
}

// Where the notes on a card were read: the wiki pages (FFXIclopedia first, BG-Wiki second).
function sourceLinks(i) {
  const links = [];
  const add = (page, label) => { if (page?.url) links.push(el("a", { href: page.url, target: "_blank", rel: "noopener noreferrer", text: label })); };
  add(i.page, "FFXIclopedia");
  add(i.pageBg, "BG-Wiki");
  if (!links.length) return null;
  const date = (i.page || i.pageBg)?.retrievedAt;
  return el("p", { class: "trust-src" }, "Source: ", links.flatMap((a, k) => (k ? [" · ", a] : [a])), date ? ` · read ${date.slice(0, 10)}` : "");
}

function m(val, label, detail) {
  return el("div", { class: "metric" }, el("div", { class: "metric-val", text: String(val) }), el("div", { class: "metric-label", text: label }), el("div", { class: "metric-detail", text: detail || "" }));
}
