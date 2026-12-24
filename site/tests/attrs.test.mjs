// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import test from "node:test";
import assert from "node:assert/strict";
import { attributeLayer, attributeLayers, layerBreakdown, layerTooltip } from "../web/js/lib/attrs.js";

// Scratcht live snapshot 2026-12-24 16:22 CET (profile_stats 0x061 + merits)
const PROFILE = { attributes: {
  str: { base: 90, added: 158 }, dex: { base: 94, added: 139 }, vit: { base: 81, added: 44 },
  agi: { base: 87, added: 59 }, int: { base: 98, added: 227 }, mnd: { base: 101, added: 145 }, chr: { base: 81, added: 124 },
} };
const MERITS = { invested: { str: 9, dex: 5, vit: 3, agi: 2, int: 12, mnd: 12, chr: 1, max_hp: 15 } };

test("attribute layers: normal merits are split out of the packet base", () => {
  const rows = attributeLayers(PROFILE, MERITS);
  assert.deepEqual(rows.map((r) => r.label), ["STR", "DEX", "VIT", "AGI", "INT", "MND", "CHR"]);
  const expect = { str: [81, 9, 158, 248], dex: [89, 5, 139, 233], vit: [78, 3, 44, 125], agi: [85, 2, 59, 146],
    int: [86, 12, 227, 325], mnd: [89, 12, 145, 246], chr: [80, 1, 124, 205] };
  for (const r of rows) {
    assert.deepEqual([r.pureBase, r.meritShown, r.added, r.total], expect[r.key], r.key);
    assert.equal(r.withMerits, r.pureBase + r.meritShown);
    assert.equal(r.pureBase + r.meritShown + r.added, r.total);
  }
  assert.equal(layerBreakdown(rows[0]), "81+9+158");
  assert.equal(layerTooltip(rows[0]), "STR: Total 248 = Job base 81 + Merits 9 + Gear / effects 158");
});

test("attribute layers: merit === 0 and absent merit keys give a 2-part breakdown", () => {
  const r = attributeLayer("vit", "VIT", { base: 81, added: 44 }, { invested: { vit: 0 } });
  assert.deepEqual([r.pureBase, r.meritShown, r.total], [81, 0, 125]);
  assert.equal(layerBreakdown(r), "81+44");
  const r2 = attributeLayer("agi", "AGI", { base: 85, added: 59 }, { invested: {} });
  assert.deepEqual([r2.pureBase, r2.meritShown], [85, 0]);
  assert.equal(layerBreakdown(r2), "85+59");
  assert.equal(layerTooltip(r2), "AGI: Total 144 = Job base 85 + Gear / effects 59");
});

test("attribute layers: missing merits section falls back to pureBase = rawBase", () => {
  for (const m of [null, undefined, {}, { invested: null }, "x"]) {
    const rows = attributeLayers(PROFILE, m);
    for (const r of rows) {
      assert.equal(r.meritShown, 0);
      assert.equal(r.pureBase, r.rawBase);
      assert.equal(r.hasMerits, false);
      assert.equal(r.pureBase + r.meritShown + r.added, r.total);
    }
  }
  assert.equal(attributeLayers(null, null).length, 7);
});

test("attribute layers: merit > rawBase is clamped so pureBase >= 0 and the sum stays total", () => {
  const r = attributeLayer("str", "STR", { base: 5, added: 10 }, { invested: { str: 9 } });
  assert.equal(r.pureBase, 0);
  assert.equal(r.meritShown, 5);
  assert.equal(r.pureBase + r.meritShown + r.added, r.total);
  const neg = attributeLayer("str", "STR", { base: 40, added: 3 }, { invested: { str: -4 } });
  assert.deepEqual([neg.pureBase, neg.meritShown, neg.total], [40, 0, 43]);
  const bad = attributeLayer("dex", "DEX", { base: "x", added: null }, { invested: { dex: "y" } });
  assert.deepEqual([bad.pureBase, bad.meritShown, bad.added, bad.total], [0, 0, 0, 0]);
  const negAdded = attributeLayer("chr", "CHR", { base: 50, added: -2 }, { invested: { chr: 1 } });
  assert.equal(layerBreakdown(negAdded), "49+1-2");
  assert.equal(negAdded.pureBase + negAdded.meritShown + negAdded.added, negAdded.total);
});
