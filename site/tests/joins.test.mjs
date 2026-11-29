import test from "node:test";
import assert from "node:assert/strict";
import { joinTrusts, bagRows, stackTotals, registeredTravel } from "../web/js/lib/joins.js";
import { data, ref, DATA, travel } from "./helpers.mjs";
import { readdirSync } from "node:fs";
import path from "node:path";

test("trusts: 77 learned joined by spell id; enrichment only for learned", () => {
  const t = data("trusts.json");
  const { rows, learnedCount, total } = joinTrusts(t.trustIds, ref("spells.json"), ref("trusts.json"));
  assert.equal(learnedCount, 77);
  assert.equal(total, 122);
  const learned = rows.filter((r) => r.learned);
  assert.equal(learned.length, 77);
  assert.ok(learned.every((r) => r.info && r.info.id === r.id), "every learned trust joins its enrichment by id");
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

test("trust enrichment flags unconfirmed fields and cites its source", () => {
  const t = ref("trusts.json");
  assert.deepEqual(t.precedence, ["ffxiclopedia", "ffxiclopedia-via-search", "bg-wiki"]);
  assert.ok(t.records.every((r) => Array.isArray(r.unconfirmed) && r.unconfirmed.length > 0));
  assert.ok(t.records.every((r) => r.src.every((s) => t.sources.some((x) => x.id === s))));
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
