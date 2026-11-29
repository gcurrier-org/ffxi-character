// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
import test from "node:test";
import assert from "node:assert/strict";
import { attributeRows, notAvailableRows, currencyGroups, resolveCurrency, currencyDisplayName, skillsByCategory, enchantmentBadge } from "../web/js/lib/joins.js";
import { data, ref } from "./helpers.mjs";

test("attributes: base, added and display sum from the example", () => {
  const rows = attributeRows(data("profile_stats.json"));
  const str = rows.find((r) => r.key === "str");
  assert.deepEqual([str.base, str.added, str.total], [41, 12, 53]);
  assert.equal(rows.find((r) => r.key === "int").total, 96 + 71);
  assert.equal(rows.length, 7);
});

test("attributes: missing half -> total null (never guessed)", () => {
  const rows = attributeRows({ attributes: { str: { base: 10, added: null } } });
  assert.equal(rows[0].total, null);
  assert.equal(rows[1].base, null);
});

test("acc/eva/macc/meva listed as not available, not computed", () => {
  const p = data("profile_stats.json");
  const keys = notAvailableRows(p).map((r) => r.key);
  for (const k of ["accuracy", "evasion", "magicAccuracy", "magicEvasion"]) assert.ok(keys.includes(k), k);
  assert.ok(!("accuracy" in p) && !("evasion" in p));
});

test("currencies grouped by packet, valor_points shown as Tabs, alias resolves", () => {
  const c = data("currencies.json");
  const g = currencyGroups(c);
  assert.deepEqual(g.map((x) => x.id), ["gil", "0x113", "0x118"]);
  assert.equal(g[0].list[0].key, "gil");
  const vp = g.find((x) => x.id === "0x113").list.find((x) => x.key === "valor_points");
  assert.equal(vp.display, "Tabs");
  assert.equal(resolveCurrency(c, "tabs").key, "valor_points");
  assert.equal(currencyDisplayName({ key: "gil", label: "Gil" }), "Gil");
  assert.equal(g[1].list.length + g[2].list.length + g[0].list.length, 192);
});

test("not_received currency shows 'not received', never 0", () => {
  const g = currencyGroups({ currencies: [{ key: "bayld", label: "Bayld", value: null, status: "not_received", packet: "0x118" }] });
  assert.equal(g[0].list[0].shown, "not received");
});

test("skills grouped by res category via id", () => {
  const groups = skillsByCategory(data("skills.json"), ref("enums.json"));
  const names = groups.map((g) => g.category);
  assert.deepEqual(names.slice(0, 2), ["Combat", "Magic"]);
  assert.ok(names.includes("Crafting (Synthesis)"));
  const magic = groups.find((g) => g.category === "Magic").list.map((s) => s.name);
  assert.ok(magic.includes("Enfeebling Magic"));
  assert.equal(groups.reduce((n, g) => n + g.list.length, 0), data("skills.json").skills.length);
});

test("enchantment badge", () => {
  assert.equal(enchantmentBadge(undefined), null);
  assert.equal(enchantmentBadge({ chargesRemaining: 3, usable: true, nextUseAt: null }).text, "3 charges · ready");
  assert.equal(enchantmentBadge({ chargesRemaining: 1, usable: false, nextUseAt: "2000-01-01T03:00:00+00:00" }).text, "1 charge · ready at 2000-01-01T03:00:00+00:00");
  assert.equal(enchantmentBadge({ chargesRemaining: 0, usable: false, nextUseAt: null }).ready, "not ready");
});
