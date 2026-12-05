// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import test from "node:test";
import assert from "node:assert/strict";
import { joinTrusts, bagRows, stackTotals, registeredTravel } from "../web/js/lib/joins.js";
import { data, ref, DATA, travel } from "./helpers.mjs";
import { readdirSync } from "node:fs";
import path from "node:path";

test("trusts: learned trusts joined by spell id; enrichment only for learned", () => {
  const t = data("trusts.json");
  const { rows, learnedCount, total } = joinTrusts(t.trustIds, ref("spells.json"), ref("trusts.json"));
  assert.equal(learnedCount, t.trustIds.length);
  assert.equal(total, 122);
  const learned = rows.filter((r) => r.learned);
  assert.equal(learned.length, t.trustIds.length);
  const enriched = new Set(ref("trusts.json").records.map((r) => r.id));
  assert.ok(learned.every((r) => (enriched.has(r.id) ? r.info && r.info.id === r.id : r.info === null)), "a learned trust joins its enrichment by id when the reference has one");
  assert.ok(rows.filter((r) => !r.learned).every((r) => r.info === null), "no details for unlearned");
  const shantotto = rows.find((r) => r.id === 896);
  assert.equal(shantotto.name, "Shantotto");
});

test("trusts: join is by id, never by name", () => {
  const spells = { records: [{ id: 1, en: "Alpha", type: "Trust" }, { id: 2, en: "Beta", type: "Trust" }] };
  const tr = { records: [{ id: 2, en: "Alpha", role: "Tank" }, { id: null, en: "Beta", role: "Healer" }] };
  const { rows } = joinTrusts([1, 2], spells, tr);
  assert.equal(rows.find((r) => r.id === 1).info, null); // same name, different id: not joined
  assert.equal(rows.find((r) => r.id === 2).info.role, "Tank");
});

test("trusts: learned id missing from res -> Unknown (id N) row", () => {
  const { rows } = joinTrusts([9999], { records: [] }, { records: [] });
  assert.equal(rows[0].name, "Unknown (id 9999)");
});

test("trust notes: one record per Trust spell, each citing FFXIclopedia/BG-Wiki; unconfirmed only where no source states it", () => {
  const t = ref("trusts.json");
  const n = ref("trust_notes.json");
  const trustSpells = ref("spells.json").records.filter((r) => r.type === "Trust");
  assert.deepEqual(t.precedence, ["ffxiclopedia", "ffxiclopedia-via-search", "bg-wiki"]);
  assert.equal(n.records.length, trustSpells.length);
  assert.deepEqual(n.records.map((r) => r.id).sort((a, b) => a - b), trustSpells.map((r) => r.id).sort((a, b) => a - b), "every Trust spell has a notes record");
  assert.deepEqual(t.records.map((r) => r.id).sort((a, b) => a - b), trustSpells.map((r) => r.id).sort((a, b) => a - b), "every Trust spell has a trusts record");
  const srcs = new Map(n.sources.map((s) => [s.id, s]));
  let guide = 0;
  for (const r of n.records) {
    assert.ok(Number.isInteger(r.id), "joined by res spell id");
    assert.ok(r.src.length && r.src.every((s) => srcs.has(s)), r.en + " cites known sources");
    assert.equal(r.page.kind, "ffxiclopedia");
    assert.match(r.page.url, /^https:\/\/ffxiclopedia\.fandom\.com\/wiki\//);
    assert.ok(r.page.retrievedAt);
    const s0 = srcs.get(r.src[0]);
    assert.ok(s0.url && s0.retrievedAt && s0.hash && ["ffxiclopedia", "bg-wiki"].includes(s0.kind));
    if (r.basis !== "source-text") { guide++; assert.deepEqual(r.unconfirmed, [], r.en + ": verified guide notes have nothing unconfirmed"); continue; }
    // source-text notes: every unconfirmed entry names a field and gives the reason
    for (const u of r.unconfirmed) assert.ok(u && typeof u.field === "string" && typeof u.reason === "string" && u.reason.length > 10, r.en);
    const fields = new Set(r.unconfirmed.map((u) => u.field));
    if (!r.role) assert.ok(fields.has("role"), r.en + ": a missing role is marked unconfirmed");
    if (!r.mainJob) assert.ok(fields.has("job"), r.en + ": a missing job is marked unconfirmed");
    r.traits.forEach((x, i) => { if (/\((unverified|more information needed)\)/.test(x)) assert.ok(fields.has(`traits[${i}]`), `${r.en}: flagged line ${i} is listed`); });
  }
  assert.equal(guide, 77, "the Trust Guide's 77 verified records are kept");
  // merged trusts.json carries the same text, and every id joins
  const byId = new Map(t.records.map((r) => [r.id, r]));
  for (const r of n.records) { assert.equal(byId.get(r.id).summary, r.summary); assert.deepEqual(byId.get(r.id).unconfirmed, r.unconfirmed); }
  // the Ark Angels (owned on the live character, missing before) have notes
  for (const id of [992, 993, 994, 995, 996]) { const r = n.records.find((x) => x.id === id); assert.ok(r && r.role && r.summary && r.traits.length, "notes for " + id); }
  // no user name anywhere in the trust data, and no bare-string unconfirmed flags
  for (const f of ["trusts.json", "trust_notes.json"]) {
    const txt = JSON.stringify(ref(f)).toLowerCase();
    const who = "gl" + "en";
    assert.ok(!txt.includes(who), f + " must not name the user");
    assert.ok(!/"unconfirmed":\s*\[\s*"/.test(txt), f + " has no bare-string flags");
  }
});

test("bags: rows, stack totals across bags, unknown names", () => {
  const dir = path.join(DATA, "bags");
  const docs = readdirSync(dir).map((f) => data("bags/" + f));
  const rows = bagRows(docs);
  const inv = data("bags/inventory.json");
  assert.equal(rows.filter((r) => r.bagKey === "inventory").length, inv.items.length);
  const tot = stackTotals(rows);
  const echo = rows.filter((r) => r.id === 4151).reduce((n, r) => n + r.count, 0);
  assert.equal(tot.get(4151).count, echo);
  const u = bagRows([{ bag: { key: "x", name: "X" }, items: [{ slot: 1, id: 123, count: 2 }] }]);
  assert.equal(u[0].name, "Unknown item id 123");
});

test("registered HP/SG join catalogs by typed id; SG by offset not index", () => {
  const tr = data("travel.json");
  const r = registeredTravel(tr, travel("catalog_hp.json"), travel("catalog_sg.json"), ref("zones.json"));
  assert.equal(r.hp.total, 121);
  assert.equal(r.hp.registered, tr.homePoints.registeredIndexes.length);
  assert.equal(r.sg.total, 98);
  assert.equal(r.sg.registered, tr.survivalGuides.registeredOffsets.length);
  assert.deepEqual(r.hp.orphans, []);
  assert.deepEqual(r.sg.orphans, []);
  // sg:0 is West Ronfaure (offset 0, table index 6)
  const sg0 = r.sg.rows.find((x) => x.id === "sg:0");
  assert.equal(sg0.offset, 0);
  assert.equal(sg0.index, 6); // table index differs from offset; join used the offset
  assert.match(sg0.zoneName, /West Ronfaure/);
  // a block with not_received gives rows=null (unknown), not "none registered"
  const nr = registeredTravel({ homePoints: { status: "not_received", registeredIndexes: null } }, travel("catalog_hp.json"), travel("catalog_sg.json"), ref("zones.json"));
  assert.equal(nr.hp.rows, null);
  assert.equal(nr.hp.status, "not_received");
});

test("ref datasets: envelope, provenance, unknown-id handling", () => {
  for (const f of ["enums.json", "spells.json", "trusts.json", "key_items.json", "zones.json"]) {
    const d = ref(f);
    assert.equal(d.schema, "ffxi-ref/1", f);
    assert.ok(d.sources.length > 0, f);
    assert.ok(d.sources.every((s) => s.kind && (s.url || s.ref)), f);
  }
  const res = ref("spells.json").sources[0];
  assert.equal(res.kind, "windower-res");
  assert.match(res.fileSha256, /^[0-9a-f]{64}$/);
});
