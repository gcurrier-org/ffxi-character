// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// DOM for the "changes since last visit" panel. The baseline is only written on first visit and on Mark as seen.
import { CharacterData, loadRef } from "./data.js";
import { takeSnapshot, diffSnapshots, namesFromRefs, readSnapshot, writeSnapshot, loadChangeDocs } from "./changes.js";

const LIST_CAP = 25;

function seenLabel(ms) {
  if (typeof ms !== "number") return null;
  const t = new Date(ms);
  if (isNaN(t)) return null;
  return t.toLocaleString("en-GB", { year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

async function loadNames() {
  const grab = async (name) => { try { return await loadRef(name); } catch (e) { return null; } };
  const [spells, trusts, keyItems, weaponSkills, enums] = await Promise.all([
    grab("spells"), grab("trusts"), grab("key_items"), grab("weapon_skills"), grab("enums"),
  ]);
  return namesFromRefs({ spells, trusts, keyItems, weaponSkills, enums });
}

function groupList(el, g) {
  const extra = g.items.length - LIST_CAP;
  const shown = extra > 0 ? g.items.slice(0, LIST_CAP) : g.items;
  const ul = el("ul", {}, shown.map((i) => el("li", { text: i.text })));
  if (extra > 0) ul.append(el("li", { class: "mute", text: `and ${extra} more` }));
  return el("div", { class: "changes-group", "data-group": g.key }, el("h3", { text: g.title }), ul);
}

function setBadge(count) {
  const b = document.getElementById("changes-badge");
  if (!b) return;
  if (count > 0) {
    b.hidden = false;
    b.textContent = count === 1 ? "1 change since last visit" : `${count} changes since last visit`;
  } else {
    b.textContent = "";
    b.hidden = true;
  }
}

function renderPanel(el, { title, lead, groups, blocks, onSeen, onHide }) {
  const body = blocks || el("div", { class: "changes-groups" }, (groups || []).map((g) => groupList(el, g)));
  const panel = el("section", { class: "card changes-panel", id: "changes-panel", "aria-label": "Changes since your last visit" },
    el("div", { class: "card-head" }, el("h2", { text: title })),
    el("p", { class: "changes-lead", text: lead }),
    body,
    el("div", { class: "btn-row" },
      el("button", { type: "button", class: "btn primary", id: "changes-mark-seen", text: "Mark as seen", onclick: onSeen }),
      el("button", { type: "button", class: "btn", id: "changes-dismiss", text: "Hide for now", onclick: onHide })));
  return panel;
}

function hidePanel(panel) {
  panel?.remove();
  setBadge(0);
}

async function reviewOne(char, data, names, store) {
  const docs = await loadChangeDocs(data);
  const curr = takeSnapshot(docs);
  const prev = readSnapshot(char.key, store);
  if (!prev) {
    writeSnapshot(char.key, curr, store);
    return { char, firstVisit: true, diff: { count: 0, groups: [], comparedAt: null }, curr };
  }
  return { char, firstVisit: false, diff: diffSnapshots(prev, curr, names), curr };
}

/**
 * Draw the panel (and a header badge) for the selected character, or a combined list on the Characters page.
 * First visit with no snapshot writes a baseline and shows nothing. Later loads only read that baseline.
 */
export async function mountChanges({ main, char, data, characters, store, el, badge }) {
  if (!main || !store || !el) return;
  let names;
  try { names = await loadNames(); } catch (e) { names = namesFromRefs({}); }

  if (char && data) {
    let result;
    try { result = await reviewOne(char, data, names, store); } catch (e) { return; }
    if (result.firstVisit || result.diff.count === 0) { setBadge(0); return; }
    const when = seenLabel(result.diff.comparedAt);
    const lead = when
      ? `Compared with the snapshot this browser kept for ${char.name || char.key} at ${when}. A page refresh does not change that snapshot until you mark these as seen.`
      : `Compared with the snapshot this browser kept for ${char.name || char.key}. A page refresh does not change that snapshot until you mark these as seen.`;
    const panel = renderPanel(el, {
      title: "Changes since your last visit",
      lead,
      groups: result.diff.groups,
      onSeen: () => { writeSnapshot(char.key, result.curr, store); hidePanel(panel); },
      onHide: () => hidePanel(panel),
    });
    main.prepend(panel);
    setBadge(result.diff.count);
    return;
  }

  if (!characters || !characters.length) return;
  const results = [];
  for (const c of characters) {
    const d = new CharacterData(c);
    try { await d.loadManifest(); } catch (e) { continue; }
    try { results.push(await reviewOne(c, d, names, store)); } catch (e) { /* skip this character */ }
  }
  const changed = results.filter((r) => !r.firstVisit && r.diff.count > 0);
  for (const r of changed) {
    const card = main.querySelector(`a.char-card[href*="c=${CSS.escape(r.char.key)}"]`);
    const chips = card && card.querySelector(".chips");
    if (chips) chips.prepend(badge(r.diff.count === 1 ? "1 change" : `${r.diff.count} changes`, "gold"));
  }
  if (!changed.length) { setBadge(0); return; }
  const total = changed.reduce((n, r) => n + r.diff.count, 0);
  const blocks = el("div", { class: "changes-groups" }, changed.map((r) =>
    el("div", { class: "changes-char" },
      el("p", { class: "changes-who", text: r.char.name || r.char.key }),
      r.diff.groups.map((g) => groupList(el, g)))));
  const panel = renderPanel(el, {
    title: "Changes since your last visit",
    lead: "Compared with the snapshot this browser kept for each character. A page refresh does not change those snapshots until you mark these as seen.",
    blocks,
    onSeen: () => {
      for (const r of changed) writeSnapshot(r.char.key, r.curr, store);
      hidePanel(panel);
      for (const gold of main.querySelectorAll(".char-card .badge.gold")) {
        if (/change/.test(gold.textContent)) gold.remove();
      }
    },
    onHide: () => hidePanel(panel),
  });
  main.prepend(panel);
  setBadge(total);
}
