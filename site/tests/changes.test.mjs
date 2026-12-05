// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync } from "node:fs";
import path from "node:path";
import { data, ref, DATA } from "./helpers.mjs";
import {
  takeSnapshot, diffSnapshots, namesFromRefs, readSnapshot, writeSnapshot,
  memoryStore, snapKey, SNAP_VERSION, loadChangeDocs, changesNotice, navCount,
} from "../web/js/lib/changes.js";

const bags = () => readdirSync(path.join(DATA, "bags")).filter((f) => f.endsWith(".json")).map((f) => data("bags/" + f));

const fixtureDocs = () => ({
  status: data("status.json"),
  spells: data("spells.json"),
  trusts: data("trusts.json"),
  currencies: data("currencies.json"),
  bags: bags(),
  keyItems: data("key_items.json"),
  skills: data("skills.json"),
  weaponskills: data("weaponskills.json"),
  merits: data("merits.json"),
  jobPoints: data("job_points.json"),
});

const names = namesFromRefs({
  spells: ref("spells.json"),
  trusts: ref("trusts.json"),
  keyItems: ref("key_items.json"),
  weaponSkills: ref("weapon_skills.json"),
  enums: ref("enums.json"),
});

const texts = (diff, key) => (diff.groups.find((g) => g.key === key)?.items || []).map((i) => i.text);

test("a snapshot of the fixture is compact, versioned, and repeats", () => {
  const a = takeSnapshot(fixtureDocs(), 1000);
  const b = takeSnapshot(fixtureDocs(), 2000);
  assert.equal(a.v, SNAP_VERSION);
  assert.equal(a.at, 1000);
  assert.ok(a.spells.includes(2) && !a.spells.includes(144));
  assert.ok(a.trusts.includes(896) && !a.trusts.includes(897));
  assert.equal(a.jobs.main.abbr, "BLM");
  assert.equal(a.jobs.main.level, 75);
  assert.equal(a.jobs.levels, null);          // fixture has not captured the all-job table
  assert.equal(a.currencies.gil.value, 48250);
  assert.equal(a.currencies.valor_points.label, "Tabs");
  assert.ok(a.items["4151"].count > 0);
  assert.equal(a.items["4151"].name, "Echo Drops");
  const { at: _a, ...aa } = a;
  const { at: _b, ...bb } = b;
  assert.deepEqual(aa, bb);
});

test("missing sections are omitted, not stored as empty", () => {
  const s = takeSnapshot({ status: data("status.json") }, 1);
  assert.ok(s.jobs);
  assert.equal(s.spells, undefined);
  assert.equal(s.items, undefined);
});

test("no previous snapshot is a first visit with no rows", () => {
  const curr = takeSnapshot(fixtureDocs(), 1);
  const d = diffSnapshots(null, curr, names);
  assert.equal(d.firstVisit, true);
  assert.equal(d.count, 0);
  assert.deepEqual(d.groups, []);
});

test("identical snapshots produce no changes", () => {
  const s = takeSnapshot(fixtureDocs(), 1);
  const d = diffSnapshots(s, { ...s, at: 2 }, names);
  assert.equal(d.firstVisit, false);
  assert.equal(d.count, 0);
  assert.equal(d.comparedAt, 1);
});

test("newly learned spells and trusts are named from the reference files", () => {
  const prev = takeSnapshot(fixtureDocs(), 1);
  const docs = fixtureDocs();
  docs.spells = { ...docs.spells, spellIds: [...docs.spells.spellIds, 144, 145] };
  docs.trusts = { ...docs.trusts, trustIds: [...docs.trusts.trustIds, 897] };
  const d = diffSnapshots(prev, takeSnapshot(docs, 2), names);
  assert.deepEqual(texts(d, "spells").sort(), ["Fire", "Fire II"]);
  assert.deepEqual(texts(d, "trusts"), ["Naji"]);
  assert.ok(d.count >= 3);
});

test("an id that leaves the list is reported as no longer listed, not as unlearned by a rule", () => {
  const docs = fixtureDocs();
  const prev = takeSnapshot(docs, 1);
  docs.spells = { ...docs.spells, spellIds: docs.spells.spellIds.filter((id) => id !== 2) };
  const d = diffSnapshots(prev, takeSnapshot(docs, 2), names);
  assert.equal(texts(d, "spells-lost").length, 1);
  assert.match(texts(d, "spells-lost")[0], /Cure|spell #2/);
});

test("main and support job level changes, and a later all-job table", () => {
  const prev = takeSnapshot(fixtureDocs(), 1);
  const docs = fixtureDocs();
  docs.status = {
    ...docs.status,
    mainJob: { ...docs.status.mainJob, level: 76 },
    jobLevels: [
      { id: 4, abbr: "BLM", level: 76 },
      { id: 3, abbr: "WHM", level: 20 },
      { id: 5, abbr: "RDM", level: 37 },
    ],
  };
  const mid = diffSnapshots(prev, takeSnapshot(docs, 2), names);
  assert.ok(texts(mid, "jobs").some((t) => t === "Main job: BLM 75 → BLM 76"));
  // the all-job table was not in the previous snapshot, so WHM is not invented as a change
  assert.ok(!texts(mid, "jobs").some((t) => /WHM/.test(t)));

  const withTable = takeSnapshot(docs, 2);
  docs.status = {
    ...docs.status,
    jobLevels: [
      { id: 4, abbr: "BLM", level: 76 },
      { id: 3, abbr: "WHM", level: 30 },
      { id: 5, abbr: "RDM", level: 37 },
    ],
  };
  const later = diffSnapshots(withTable, takeSnapshot(docs, 3), names);
  assert.deepEqual(texts(later, "jobs"), ["WHM 20 → 30"]);
});

test("gil is listed first among currency changes, with a signed delta", () => {
  const prev = takeSnapshot(fixtureDocs(), 1);
  const docs = fixtureDocs();
  const cur = docs.currencies.currencies.map((c) => {
    if (c.key === "gil") return { ...c, value: 49250 };
    if (c.key === "valor_points") return { ...c, value: 300 };
    return c;
  });
  docs.currencies = { ...docs.currencies, currencies: cur };
  const rows = texts(diffSnapshots(prev, takeSnapshot(docs, 2), names), "currencies");
  assert.equal(rows[0], "Gil +1,000 (48,250 → 49,250)");
  assert.ok(rows.some((t) => t.startsWith("Tabs -12 ")));
});

test("item counts are totals across bags; a new stack and a lost stack are both reported", () => {
  const prev = takeSnapshot(fixtureDocs(), 1);
  const docs = fixtureDocs();
  const inv = docs.bags.find((b) => b.bag?.key === "inventory");
  const echo = inv.items.find((i) => i.id === 4151);
  const before = prev.items["4151"].count;
  echo.count += 5;
  // add a brand-new item id and remove Test Material A (65001)
  inv.items.push({ count: 2, id: 99991, name: "Test Widget", slot: 99 });
  for (const b of docs.bags) b.items = (b.items || []).filter((i) => i.id !== 65001);
  const d = diffSnapshots(prev, takeSnapshot(docs, 2), names);
  const rows = texts(d, "items");
  assert.ok(rows.some((t) => t.startsWith(`Echo Drops +5 (${before.toLocaleString("en-US")} →`) && t.includes("across bags")));
  assert.ok(rows.some((t) => t.startsWith("Test Widget: now in bags")));
  assert.ok(rows.some((t) => t.startsWith("Test Material A: no longer in any bag")));
});

test("a section that was not in the earlier snapshot is not reported as a mass gain", () => {
  const docs = fixtureDocs();
  const prev = takeSnapshot({ status: docs.status, currencies: docs.currencies }, 1);
  const d = diffSnapshots(prev, takeSnapshot(docs, 2), names);
  assert.equal(texts(d, "spells").length, 0);
  assert.equal(texts(d, "items").length, 0);
  assert.equal(d.count, 0);
});

test("key items, skills, weapon skills, merits and job points diff cleanly", () => {
  const prev = takeSnapshot(fixtureDocs(), 1);
  const docs = fixtureDocs();
  const extraKi = Math.max(...docs.keyItems.keyItemIds) + 1;
  docs.keyItems = { ...docs.keyItems, keyItemIds: [...docs.keyItems.keyItemIds, extraKi] };
  docs.skills = { ...docs.skills, skills: docs.skills.skills.map((s) => s.id === 1 ? { ...s, level: 40 } : s) };
  const wt = docs.weaponskills.weaponTypes.map((w, i) => i === 0 ? { ...w, weaponSkillIds: [...w.weaponSkillIds, 200] } : w);
  docs.weaponskills = { ...docs.weaponskills, weaponTypes: wt };
  docs.merits = { ...docs.merits, unspent: 5, invested: { ...docs.merits.invested, critical_hit_rate: 3 } };
  docs.jobPoints = { ...docs.jobPoints, jobs: docs.jobPoints.jobs.map((j) => j.abbr === "WAR" ? { ...j, unspent: 7 } : j) };
  const d = diffSnapshots(prev, takeSnapshot(docs, 2), names);
  assert.ok(texts(d, "key-items").length === 1);
  assert.deepEqual(texts(d, "skills"), ["Hand-to-Hand 35 → 40"]);
  assert.ok(texts(d, "weaponskills").length === 1);
  assert.ok(texts(d, "merits").some((t) => t === "Unspent merits 2 → 5"));
  assert.ok(texts(d, "merits").some((t) => t === "critical hit rate 0 → 3"));
  assert.ok(texts(d, "job-points").some((t) => t.includes("WAR unspent") && t.includes("7")));
});

test("write, read, and mark-as-seen use one key per character and leave other characters alone", () => {
  const store = memoryStore();
  const a = takeSnapshot(fixtureDocs(), 1);
  assert.equal(readSnapshot("testchar", store), null);
  assert.equal(writeSnapshot("testchar", a, store), true);
  assert.equal(store.getItem(snapKey("otherchar")), null);
  const got = readSnapshot("testchar", store);
  assert.equal(got.at, 1);
  assert.deepEqual(got.spells, a.spells);
  const docs = fixtureDocs();
  docs.status = { ...docs.status, mainJob: { ...docs.status.mainJob, level: 76 } };
  const later = takeSnapshot(docs, 9);
  writeSnapshot("testchar", later, store);
  assert.equal(readSnapshot("testchar", store).jobs.main.level, 76);
  assert.equal(diffSnapshots(readSnapshot("testchar", store), later, names).count, 0);
});

test("a page load that only reads the snapshot does not move the baseline (auto-refresh must not reset it)", () => {
  const store = memoryStore();
  const first = takeSnapshot(fixtureDocs(), 1);
  writeSnapshot("testchar", first, store);
  const docs = fixtureDocs();
  docs.spells = { ...docs.spells, spellIds: [...docs.spells.spellIds, 144] };
  const now = takeSnapshot(docs, 2);
  const before = store.getItem(snapKey("testchar"));
  const d1 = diffSnapshots(readSnapshot("testchar", store), now, names);
  const d2 = diffSnapshots(readSnapshot("testchar", store), now, names);
  assert.deepEqual(texts(d1, "spells"), ["Fire"]);
  assert.deepEqual(texts(d2, "spells"), ["Fire"]);
  assert.equal(store.getItem(snapKey("testchar")), before);
});

test("loadChangeDocs reads sections and bag.* entries from a CharacterData-like object", async () => {
  const docs = fixtureDocs();
  const cache = new Map([
    ["status", { data: docs.status }],
    ["spells", { data: docs.spells }],
    ["trusts", { data: docs.trusts }],
    ["currencies", { data: docs.currencies }],
    ["key_items", { data: docs.keyItems }],
    ["skills", { data: docs.skills }],
    ["weaponskills", { data: docs.weaponskills }],
    ["merits", { data: docs.merits }],
    ["job_points", { data: docs.jobPoints }],
    ["bag.inventory", { data: docs.bags[0] }],
  ]);
  const dataLike = {
    section: async (key) => cache.get(key) || { data: null },
    entries: (prefix) => [...cache.keys()].filter((k) => k.startsWith(prefix)).map((key) => ({ key })),
  };
  const loaded = await loadChangeDocs(dataLike);
  assert.equal(loaded.status.mainJob.abbr, "BLM");
  assert.equal(loaded.bags.length, 1);
  assert.ok(takeSnapshot(loaded, 1).items);
});

test("namesFromRefs falls back to a numbered label when the reference has no row", () => {
  const n = namesFromRefs({});
  assert.equal(n.spell(999001), "spell #999001");
  assert.equal(n.trust(999002), "trust #999002");
});

test("Changes tab notices say plainly what happened and when changes will show", () => {
  const first = changesNotice("first", "Testchar", null);
  assert.equal(first.title, "Snapshot saved");
  assert.match(first.text, /first time this browser has opened Testchar/);
  assert.match(first.text, /snapshot of the current data was saved just now/);
  assert.match(first.text, /nothing is compared yet/);
  assert.match(first.text, /after CharacterInfo writes new data that differs from the snapshot/);
  const none = changesNotice("none", "Testchar", "05 Dec 2026, 18:02");
  assert.equal(none.title, "No changes");
  assert.match(none.text, /Nothing differs from the snapshot this browser saved for Testchar at 05 Dec 2026, 18:02/);
  assert.match(none.text, /after CharacterInfo writes new data/);
  assert.match(changesNotice("none", "Testchar", null).text, /saved for Testchar\. Changes/);
  const marked = changesNotice("marked", "Testchar", "05 Dec 2026, 18:05");
  assert.equal(marked.title, "Marked as seen");
  assert.match(marked.text, /baseline for Testchar in this browser \(saved 05 Dec 2026, 18:05\)/);
  const hidden = changesNotice("hidden", "Testchar", null);
  assert.equal(hidden.title, "Hidden for now");
  assert.match(hidden.text, /this view only/);
  assert.match(hidden.text, /snapshot has not changed/);
  assert.match(changesNotice("first", "", null).text, /opened this character/);
});

test("nav count: hidden at zero, singular and plural labels, capped at 99+", () => {
  assert.deepEqual(navCount(0), { text: "", label: "" });
  assert.deepEqual(navCount(-3), { text: "", label: "" });
  assert.deepEqual(navCount(undefined), { text: "", label: "" });
  assert.deepEqual(navCount(1), { text: "1", label: "1 change since your last visit" });
  assert.deepEqual(navCount(5), { text: "5", label: "5 changes since your last visit" });
  assert.deepEqual(navCount(99), { text: "99", label: "99 changes since your last visit" });
  assert.equal(navCount(250).text, "99+");
});

// ---------------------------------------------------------------- CharacterInfo 0.2.2 job_points (categoriesStatus)
import { readFileSync as _rf } from "node:fs";
test("0.2.2 job points: categoriesStatus and categories are ignored, spent / unspent / CP are still compared", () => {
  const doc = JSON.parse(_rf(new URL("./fixtures/job_points.categories-status-0.2.2.json", import.meta.url), "utf8"));
  const a = takeSnapshot({ jobPoints: doc });
  assert.deepEqual(Object.keys(a.jobPoints).sort(), ["3", "4", "5"]);
  assert.ok(!JSON.stringify(a.jobPoints).includes("categor"));
  const later = JSON.parse(JSON.stringify(doc));
  later.jobs[0].spent = 28; later.jobs[2].categoriesStatus = "ok"; later.jobs[2].categories.enhances_cure_potency = 5;
  const b = takeSnapshot({ jobPoints: later });
  const g = JSON.stringify(diffSnapshots(a, b, {}));
  assert.match(g, /RDM spent 27 → 28/);
  assert.ok(!/BLM/.test(g), "a category-only change is not a change entry");
});
