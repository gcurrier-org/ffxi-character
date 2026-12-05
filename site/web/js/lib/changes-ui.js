// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// DOM for the Changes tab, and the small count on its nav link. The baseline is only written on the first visit and on Mark as seen.
import { loadRef } from "./data.js";
import { takeSnapshot, diffSnapshots, namesFromRefs, readSnapshot, writeSnapshot, loadChangeDocs, changesNotice, navCount } from "./changes.js";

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

/** The count on the Changes nav link (hidden when zero). */
function setNavCount(count) {
  const b = document.getElementById("changes-nav-count");
  if (!b) return;
  const c = navCount(count);
  b.textContent = c.text;
  if (c.label) { b.setAttribute("aria-label", c.label); b.title = c.label; } else { b.removeAttribute("aria-label"); b.removeAttribute("title"); }
  b.hidden = !c.text;
}

/**
 * Compare the current data with this browser's snapshot. With no snapshot yet, the current data is saved as the
 * baseline and nothing is listed (firstVisit). Otherwise the snapshot is only read, never rewritten.
 */
async function review(char, data, names, store) {
  const docs = await loadChangeDocs(data);
  const curr = takeSnapshot(docs);
  const prev = readSnapshot(char.key, store);
  if (!prev) {
    writeSnapshot(char.key, curr, store);
    return { firstVisit: true, diff: { count: 0, groups: [], comparedAt: curr.at }, curr };
  }
  return { firstVisit: false, diff: diffSnapshots(prev, curr, names), curr };
}

/**
 * Other pages: set the small count on the Changes nav link. Counts only (no names needed). Like the tab itself, the very first
 * look at a character in this browser saves the baseline. Never throws, never draws anything but that count.
 */
export async function mountChangesBadge({ char, data, store }) {
  try {
    if (!char || !data || !store) return;
    const r = await review(char, data, namesFromRefs({}), store);
    setNavCount(r.firstVisit ? 0 : r.diff.count);
  } catch (e) { /* the count is optional */ }
}

function notice(el, kind, name, when) {
  const n = changesNotice(kind, name, when);
  return el("div", { class: `callout info changes-notice changes-${kind}` }, el("strong", { text: n.title }), el("p", { text: n.text }));
}

/**
 * The Changes tab, for the selected character. Always says something: the first visit explains that a snapshot was saved,
 * and with nothing to list it says that nothing differs yet. Changes are listed with Mark as seen and Hide for now.
 */
export async function mountChangesTab({ main, char, data, store, el }) {
  if (!main || !store || !el || !char || !data) return;
  const name = char.name || char.key;
  const slot = el("div", { id: "changes-slot" });
  main.append(slot);
  let names;
  try { names = await loadNames(); } catch (e) { names = namesFromRefs({}); }
  let r;
  try { r = await review(char, data, names, store); } catch (e) {
    slot.append(el("div", { class: "callout warn" }, el("strong", { text: "Could not compare." }), el("p", { text: "This page could not read the character's files just now. Reload it in a moment." })));
    return;
  }
  if (r.firstVisit) { setNavCount(0); slot.append(notice(el, "first", name, null)); return; }
  if (r.diff.count === 0) { setNavCount(0); slot.append(notice(el, "none", name, seenLabel(r.diff.comparedAt))); return; }

  const when = seenLabel(r.diff.comparedAt);
  const lead = `Compared with the snapshot this browser kept for ${name}${when ? ` at ${when}` : ""}. A page refresh does not change that snapshot until you mark these as seen.`;
  const finish = (kind, markedAt) => {
    setNavCount(0);
    panel.replaceWith(notice(el, kind, name, markedAt ? seenLabel(markedAt) : null));
  };
  const panel = el("section", { class: "card changes-panel", id: "changes-panel", "aria-label": "Changes since your last visit" },
    el("div", { class: "card-head" }, el("h2", { text: "Changes since your last visit" })),
    el("p", { class: "changes-lead", text: lead }),
    el("div", { class: "changes-groups" }, r.diff.groups.map((g) => groupList(el, g))),
    el("div", { class: "btn-row" },
      el("button", { type: "button", class: "btn primary", id: "changes-mark-seen", text: "Mark as seen",
        onclick: () => { writeSnapshot(char.key, r.curr, store); finish("marked", r.curr.at); } }),
      el("button", { type: "button", class: "btn", id: "changes-dismiss", text: "Hide for now", onclick: () => finish("hidden", null) })));
  slot.append(panel);
  setNavCount(r.diff.count);
}
