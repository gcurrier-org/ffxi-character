// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Pure "changes since last visit" helpers. A snapshot lives in browser storage per character; the
// baseline is written on the first visit and only updated when the user marks the list as seen.
// Auto-refresh must not call writeSnapshot. No game mechanics: this is a field-by-field data diff.
import { currencyDisplayName, bagRows, stackTotals } from "./joins.js";

export const SNAP_PREFIX = "ffxi.changes.snapshot.";
export const SNAP_VERSION = 1;

export const snapKey = (charKey) => SNAP_PREFIX + charKey;

export function memoryStore(init = {}) {
  const m = new Map(Object.entries(init));
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => { m.set(k, String(v)); },
    removeItem: (k) => { m.delete(k); },
  };
}

export function readSnapshot(charKey, store) {
  if (!charKey || !store) return null;
  try {
    const raw = store.getItem(snapKey(charKey));
    if (!raw) return null;
    const j = JSON.parse(raw);
    return j && j.v === SNAP_VERSION && typeof j === "object" ? j : null;
  } catch (e) {
    return null;
  }
}

export function writeSnapshot(charKey, snap, store) {
  if (!charKey || !store || !snap) return false;
  try {
    store.setItem(snapKey(charKey), JSON.stringify(snap));
    return true;
  } catch (e) {
    return false;
  }
}

const ids = (arr) => [...new Set((arr || []).filter((n) => typeof n === "number"))].sort((a, b) => a - b);

function jobPick(j) {
  if (!j || (j.id == null && !j.abbr)) return null;
  return { id: j.id ?? null, abbr: j.abbr || null, level: typeof j.level === "number" ? j.level : null };
}

function jobLevelsMap(list) {
  if (!Array.isArray(list)) return null;
  const out = {};
  for (const j of list) {
    if (j == null || j.id == null || typeof j.level !== "number") continue;
    out[String(j.id)] = { level: j.level, abbr: j.abbr || null };
  }
  return Object.keys(out).length ? out : null;
}

function currencyMap(doc) {
  if (!doc || !Array.isArray(doc.currencies)) return null;
  const out = {};
  for (const c of doc.currencies) {
    if (!c || !c.key || typeof c.value !== "number") continue;
    out[c.key] = { value: c.value, label: currencyDisplayName(c) };
  }
  return out;
}

function itemMap(bags) {
  if (!Array.isArray(bags)) return null;
  const totals = stackTotals(bagRows(bags));
  const out = {};
  for (const [id, t] of totals) out[String(id)] = { count: t.count, name: t.name };
  return out;
}

function skillMap(doc) {
  if (!doc || !Array.isArray(doc.skills)) return null;
  const out = {};
  for (const s of doc.skills) {
    if (s == null || s.id == null || typeof s.level !== "number") continue;
    out[String(s.id)] = { level: s.level, name: s.name || null };
  }
  return out;
}

function wsIds(doc) {
  if (!doc || !Array.isArray(doc.weaponTypes)) return null;
  const all = [];
  for (const w of doc.weaponTypes) all.push(...(w.weaponSkillIds || []));
  return ids(all);
}

function aepSnap(doc) {
  if (!doc || doc.unspent == null || !Array.isArray(doc.upgrades) || !doc.upgrades.length) return null;
  const upgrades = {};
  for (const u of doc.upgrades) if (u && u.id != null) upgrades[String(u.id)] = { name: u.name || ("#" + u.id), level: Number(u.level) || 0 };
  return { unspent: Number(doc.unspent) || 0, upgrades };
}

function celestiteSnap(doc) {
  if (!doc || !Array.isArray(doc.sets) || !doc.sets.length) return null;
  const owned = (doc.owned || []).map((o) => ({ id: Number(o.itemId), name: o.name || ("Item #" + o.itemId) })).sort((a, b) => a.id - b.id);
  const equipped = {};
  for (const s of doc.sets) {
    for (const sl of s.slots || []) {
      if (!sl.locked) equipped[s.name + " #" + sl.slot] = sl.celestiteName || "(empty)";
    }
  }
  return { owned, equipped };
}

function meritsSnap(doc) {
  if (!doc) return null;
  const invested = {};
  if (doc.invested && typeof doc.invested === "object" && !Array.isArray(doc.invested)) {
    for (const [k, v] of Object.entries(doc.invested)) if (typeof v === "number") invested[k] = v;
  }
  return {
    unspent: typeof doc.unspent === "number" ? doc.unspent : null,
    limitPoints: typeof doc.limitPoints === "number" ? doc.limitPoints : null,
    invested,
  };
}

function jpSnap(doc) {
  if (!doc || !Array.isArray(doc.jobs)) return null;
  const out = {};
  for (const j of doc.jobs) {
    if (j == null || j.id == null) continue;
    out[String(j.id)] = {
      abbr: j.abbr || null,
      spent: typeof j.spent === "number" ? j.spent : null,
      unspent: typeof j.unspent === "number" ? j.unspent : null,
      capacityPoints: typeof j.capacityPoints === "number" ? j.capacityPoints : null,
    };
  }
  return Object.keys(out).length ? out : null;
}

/**
 * Compact snapshot of the sections that can be compared field-by-field.
 * Missing files are omitted (not stored as empty), so a file appearing later is not treated as "everything is new".
 */
export function takeSnapshot(docs, now = Date.now()) {
  const d = docs || {};
  const snap = { v: SNAP_VERSION, at: now };
  if (d.status) {
    snap.jobs = {
      main: jobPick(d.status.mainJob),
      sub: jobPick(d.status.subJob),
      levels: jobLevelsMap(d.status.jobLevels),
    };
    if (typeof d.status.itemLevel === "number") snap.itemLevel = d.status.itemLevel;
    if (typeof d.status.nationRank === "number") snap.nationRank = d.status.nationRank;
  }
  if (d.spells) snap.spells = ids(d.spells.spellIds);
  if (d.trusts) snap.trusts = ids(d.trusts.trustIds);
  const cur = currencyMap(d.currencies);
  if (cur) snap.currencies = cur;
  if (d.bags) snap.items = itemMap(d.bags);
  if (d.keyItems) snap.keyItems = ids(d.keyItems.keyItemIds);
  const sk = skillMap(d.skills);
  if (sk) snap.skills = sk;
  const ws = wsIds(d.weaponskills);
  if (ws) snap.weaponskills = ws;
  const mer = meritsSnap(d.merits);
  if (mer) snap.merits = mer;
  const aep = aepSnap(d.alterEgoPoints);
  if (aep) snap.alterEgoPoints = aep;
  const cel = celestiteSnap(d.celestite);
  if (cel) snap.celestite = cel;
  const jp = jpSnap(d.jobPoints);
  if (jp) snap.jobPoints = jp;
  return snap;
}

export function namesFromRefs(refs = {}) {
  const map = (doc, field = "en") => {
    const m = new Map();
    for (const r of doc?.records || []) if (r && r.id != null) m.set(r.id, r[field] || r.en || null);
    return m;
  };
  const spells = map(refs.spells);
  const trusts = map(refs.trusts);
  const keyItems = map(refs.keyItems);
  const weaponSkills = map(refs.weaponSkills);
  const jobs = refs.enums?.records?.jobs || {};
  const of = (m, id, fallback) => m.get(id) || fallback;
  return {
    spell: (id) => of(spells, id, `spell #${id}`),
    trust: (id) => of(trusts, id, spells.get(id) || `trust #${id}`),
    keyItem: (id) => of(keyItems, id, `key item #${id}`),
    weaponSkill: (id) => of(weaponSkills, id, `weapon skill #${id}`),
    job: (id, abbr) => {
      const rec = jobs[String(id)];
      return abbr || rec?.abbr || (rec?.en) || (id != null ? `job #${id}` : "job");
    },
  };
}

const fmt = (n) => (typeof n === "number" && isFinite(n) ? n.toLocaleString("en-US") : "—");
const delta = (n) => (n > 0 ? "+" : "") + fmt(n);

function group(key, title, items) {
  return items.length ? { key, title, items } : null;
}

function namedIdDiff(prev, curr, nameOf, gainedTitle, lostTitle) {
  if (!prev || !curr) return [];
  const a = new Set(prev), b = new Set(curr);
  const gained = curr.filter((id) => !a.has(id)).map((id) => ({ text: nameOf(id) }));
  const lost = prev.filter((id) => !b.has(id)).map((id) => ({ text: nameOf(id) }));
  return [group(gainedTitle.key, gainedTitle.title, gained), group(lostTitle.key, lostTitle.title, lost)].filter(Boolean);
}

function jobLine(j, names) {
  if (!j) return "none";
  const label = names.job(j.id, j.abbr);
  return j.level != null ? `${label} ${j.level}` : label;
}

/**
 * Compare two snapshots. Sections present on only one side are skipped (not reported as a mass gain or loss).
 * `names` comes from namesFromRefs; each lookup has a plain fallback.
 */
export function diffSnapshots(prev, curr, names = {}) {
  const n = {
    spell: names.spell || ((id) => `spell #${id}`),
    trust: names.trust || ((id) => `trust #${id}`),
    keyItem: names.keyItem || ((id) => `key item #${id}`),
    weaponSkill: names.weaponSkill || ((id) => `weapon skill #${id}`),
    job: names.job || ((_id, abbr) => abbr || "job"),
  };
  if (!prev) return { firstVisit: true, comparedAt: null, groups: [], count: 0 };
  const groups = [];

  if (prev.jobs && curr.jobs) {
    const items = [];
    const sameJob = (a, b) => a && b && ((a.id != null && a.id === b.id) || (a.abbr && a.abbr === b.abbr));
    const slot = (label, a, b) => {
      if (!a && !b) return;
      if (!sameJob(a, b) || (a && b && a.level !== b.level)) items.push({ text: `${label}: ${jobLine(a, n)} → ${jobLine(b, n)}` });
    };
    slot("Main job", prev.jobs.main, curr.jobs.main);
    slot("Support job", prev.jobs.sub, curr.jobs.sub);
    const covered = new Set([prev.jobs.main?.id, curr.jobs.main?.id, prev.jobs.sub?.id, curr.jobs.sub?.id].filter((x) => x != null).map(String));
    if (prev.jobs.levels && curr.jobs.levels) {
      const keys = new Set([...Object.keys(prev.jobs.levels), ...Object.keys(curr.jobs.levels)]);
      const rows = [];
      for (const id of keys) {
        if (covered.has(id)) continue;
        const a = prev.jobs.levels[id], b = curr.jobs.levels[id];
        if (!a || !b || a.level === b.level) continue;
        rows.push({ text: `${n.job(Number(id), b.abbr || a.abbr)} ${a.level} → ${b.level}` });
      }
      items.push(...rows.sort((x, y) => x.text.localeCompare(y.text)));
    }
    if (typeof prev.itemLevel === "number" && typeof curr.itemLevel === "number" && prev.itemLevel !== curr.itemLevel) {
      items.push({ text: `Item level ${prev.itemLevel} → ${curr.itemLevel}` });
    }
    if (typeof prev.nationRank === "number" && typeof curr.nationRank === "number" && prev.nationRank !== curr.nationRank) {
      items.push({ text: `Nation rank ${prev.nationRank} → ${curr.nationRank}` });
    }
    const g = group("jobs", "Jobs", items);
    if (g) groups.push(g);
  }

  if (prev.spells && curr.spells) {
    groups.push(...namedIdDiff(prev.spells, curr.spells, n.spell, { key: "spells", title: "Spells learned" }, { key: "spells-lost", title: "Spells no longer listed" }));
  }
  if (prev.trusts && curr.trusts) {
    groups.push(...namedIdDiff(prev.trusts, curr.trusts, n.trust, { key: "trusts", title: "Trusts learned" }, { key: "trusts-lost", title: "Trusts no longer listed" }));
  }

  if (prev.currencies && curr.currencies) {
    const keys = new Set([...Object.keys(prev.currencies), ...Object.keys(curr.currencies)]);
    const items = [];
    for (const k of keys) {
      const a = prev.currencies[k], b = curr.currencies[k];
      if (!a || !b || a.value === b.value) continue;
      const label = (b.label || a.label || k);
      items.push({ text: `${label} ${delta(b.value - a.value)} (${fmt(a.value)} → ${fmt(b.value)})`, key: k, abs: Math.abs(b.value - a.value) });
    }
    items.sort((x, y) => (x.key === "gil" ? -1 : y.key === "gil" ? 1 : y.abs - x.abs) || x.text.localeCompare(y.text));
    const g = group("currencies", "Gil and currencies", items.map(({ text }) => ({ text })));
    if (g) groups.push(g);
  }

  if (prev.items && curr.items) {
    const keys = new Set([...Object.keys(prev.items), ...Object.keys(curr.items)]);
    const items = [];
    for (const k of keys) {
      const a = prev.items[k], b = curr.items[k];
      const name = (b && b.name) || (a && a.name) || `item #${k}`;
      if (a && !b) items.push({ text: `${name}: no longer in any bag (was ${fmt(a.count)})`, abs: a.count });
      else if (!a && b) items.push({ text: `${name}: now in bags (${fmt(b.count)})`, abs: b.count });
      else if (a && b && a.count !== b.count) items.push({ text: `${name} ${delta(b.count - a.count)} (${fmt(a.count)} → ${fmt(b.count)}, across bags)`, abs: Math.abs(b.count - a.count) });
    }
    items.sort((x, y) => y.abs - x.abs || x.text.localeCompare(y.text));
    const g = group("items", "Items", items.map(({ text }) => ({ text })));
    if (g) groups.push(g);
  }

  if (prev.keyItems && curr.keyItems) {
    groups.push(...namedIdDiff(prev.keyItems, curr.keyItems, n.keyItem, { key: "key-items", title: "Key items gained" }, { key: "key-items-lost", title: "Key items no longer listed" }));
  }

  if (prev.skills && curr.skills) {
    const keys = new Set([...Object.keys(prev.skills), ...Object.keys(curr.skills)]);
    const items = [];
    for (const k of keys) {
      const a = prev.skills[k], b = curr.skills[k];
      if (!a || !b || a.level === b.level) continue;
      items.push({ text: `${b.name || a.name || `skill #${k}`} ${a.level} → ${b.level}` });
    }
    items.sort((x, y) => x.text.localeCompare(y.text));
    const g = group("skills", "Skills", items);
    if (g) groups.push(g);
  }

  if (prev.weaponskills && curr.weaponskills) {
    groups.push(...namedIdDiff(prev.weaponskills, curr.weaponskills, n.weaponSkill,
      { key: "weaponskills", title: "Weapon skills listed" }, { key: "weaponskills-lost", title: "Weapon skills no longer listed" }));
  }

  if (prev.merits && curr.merits) {
    const items = [];
    const num = (label, a, b) => { if (typeof a === "number" && typeof b === "number" && a !== b) items.push({ text: `${label} ${fmt(a)} → ${fmt(b)}` }); };
    num("Unspent merits", prev.merits.unspent, curr.merits.unspent);
    num("Limit points", prev.merits.limitPoints, curr.merits.limitPoints);
    const invA = prev.merits.invested || {}, invB = curr.merits.invested || {};
    for (const k of new Set([...Object.keys(invA), ...Object.keys(invB)])) {
      if (typeof invA[k] === "number" && typeof invB[k] === "number" && invA[k] !== invB[k]) {
        items.push({ text: `${k.replace(/_/g, " ")} ${invA[k]} → ${invB[k]}` });
      }
    }
    const g = group("merits", "Merits", items);
    if (g) groups.push(g);
  }
  if (prev.alterEgoPoints && curr.alterEgoPoints) {
    const items = [];
    if (prev.alterEgoPoints.unspent !== curr.alterEgoPoints.unspent) {
      items.push({ kind: "num", label: "Unspent Alter Ego Points", from: prev.alterEgoPoints.unspent, to: curr.alterEgoPoints.unspent, delta: curr.alterEgoPoints.unspent - prev.alterEgoPoints.unspent });
    }
    const ua = prev.alterEgoPoints.upgrades || {}, ub = curr.alterEgoPoints.upgrades || {};
    for (const k of [...new Set([...Object.keys(ua), ...Object.keys(ub)])].sort((x, y) => Number(x) - Number(y))) {
      const a = ua[k]?.level || 0, b = ub[k]?.level || 0;
      if (a !== b) items.push({ kind: "num", label: ub[k]?.name || ua[k]?.name || ("Upgrade #" + k), from: a, to: b, delta: b - a });
    }
    const g = group("alter_ego_points", "Alter Ego Points", items);
    if (g) groups.push(g);
  }
  if (prev.celestite && curr.celestite) {
    const items = [];
    const oa = new Map((prev.celestite.owned || []).map((o) => [o.id, o.name]));
    const ob = new Map((curr.celestite.owned || []).map((o) => [o.id, o.name]));
    for (const [id, name] of ob) if (!oa.has(id)) items.push({ kind: "added", label: "Registered " + name });
    for (const [id, name] of oa) if (!ob.has(id)) items.push({ kind: "removed", label: "Removed " + name });
    const ea = prev.celestite.equipped || {}, eb = curr.celestite.equipped || {};
    for (const k of [...new Set([...Object.keys(ea), ...Object.keys(eb)])].sort()) {
      if ((ea[k] || "(empty)") !== (eb[k] || "(empty)")) items.push({ kind: "changed", label: k, from: ea[k] || "(empty)", to: eb[k] || "(empty)" });
    }
    const g = group("celestite", "Celestite", items);
    if (g) groups.push(g);
  }

  if (prev.jobPoints && curr.jobPoints) {
    const items = [];
    const keys = new Set([...Object.keys(prev.jobPoints), ...Object.keys(curr.jobPoints)]);
    for (const id of keys) {
      const a = prev.jobPoints[id], b = curr.jobPoints[id];
      if (!a || !b) continue;
      const label = b.abbr || a.abbr || n.job(Number(id));
      for (const field of ["spent", "unspent", "capacityPoints"]) {
        if (typeof a[field] === "number" && typeof b[field] === "number" && a[field] !== b[field]) {
          const pretty = field === "capacityPoints" ? "capacity points" : field;
          items.push({ text: `${label} ${pretty} ${fmt(a[field])} → ${fmt(b[field])}` });
        }
      }
    }
    const g = group("job-points", "Job points", items);
    if (g) groups.push(g);
  }

  const count = groups.reduce((n, g) => n + g.items.length, 0);
  return { firstVisit: false, comparedAt: prev.at ?? null, groups, count };
}

/**
 * Plain-language state for the Changes tab when there is nothing to list.
 * kind: "first" (this load saved the baseline), "none" (a baseline exists and nothing differs),
 * "marked" (the user just pressed Mark as seen), "hidden" (the user pressed Hide for now).
 * `when` is a ready-made date string or null; `name` is the character's name.
 */
export function changesNotice(kind, name, when) {
  const who = name || "this character";
  const later = "Changes will show here after CharacterInfo writes new data that differs from the snapshot.";
  switch (kind) {
    case "first":
      return { title: "Snapshot saved", text: `This is the first time this browser has opened ${who}. A snapshot of the current data was saved just now, and nothing is compared yet. ${later}` };
    case "marked":
      return { title: "Marked as seen", text: `The current data is now the baseline for ${who} in this browser${when ? ` (saved ${when})` : ""}. ${later}` };
    case "hidden":
      return { title: "Hidden for now", text: "The list is hidden for this view only. The snapshot has not changed, so the changes are still there: open this tab again or reload the page to see them." };
    default:
      return { title: "No changes", text: `Nothing differs from the snapshot this browser saved for ${who}${when ? ` at ${when}` : ""}. ${later}` };
  }
}

/** Short text for the small count on the Changes nav link. */
export function navCount(count) {
  if (!(count > 0)) return { text: "", label: "" };
  return { text: count > 99 ? "99+" : String(count), label: count === 1 ? "1 change since your last visit" : `${count} changes since your last visit` };
}

/** Load the section files a snapshot needs from a CharacterData-like object. */
export async function loadChangeDocs(data) {
  const pick = async (key, as) => {
    const s = await data.section(key);
    return [as, s && s.data ? s.data : null];
  };
  const pairs = await Promise.all([
    pick("status", "status"),
    pick("spells", "spells"),
    pick("trusts", "trusts"),
    pick("currencies", "currencies"),
    pick("key_items", "keyItems"),
    pick("skills", "skills"),
    pick("weaponskills", "weaponskills"),
    pick("merits", "merits"),
    pick("job_points", "jobPoints"),
    pick("alter_ego_points", "alterEgoPoints"),
    pick("celestite", "celestite"),
  ]);
  const docs = Object.fromEntries(pairs);
  const bagEntries = typeof data.entries === "function" ? data.entries("bag.") : [];
  const bagSecs = await Promise.all(bagEntries.map((e) => data.section(e.key)));
  docs.bags = bagSecs.map((s) => s && s.data).filter(Boolean);
  return docs;
}
