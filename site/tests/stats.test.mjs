// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
import test from "node:test";
import assert from "node:assert/strict";
import { attributeRows, combatRows, gearChangedSince, notSentRows, magicSkills, currencyGroups, resolveCurrency, currencyDisplayName, skillsByCategory, enchantmentBadge } from "../web/js/lib/joins.js";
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

test("checkparam snapshot rows: values as captured, missing lines stay null", () => {
  const p = data("profile_stats.json");
  const rows = combatRows(p);
  assert.deepEqual(rows.map((r) => r.key), ["itemLevel", "accuracy", "accuracySecondary", "rangedAccuracy", "evasion"]);
  const main = rows.find((r) => r.key === "accuracy");
  assert.deepEqual([main.a, main.b], [268, 251]);
  const sub = rows.find((r) => r.key === "accuracySecondary");
  assert.deepEqual([sub.a, sub.b], [null, null]);
  assert.equal(rows[0].b, undefined);
  assert.equal(combatRows({ combat: null }), null);
  assert.equal(combatRows({}), null);
});

test("magic stats and haste/STP are never computed; old notProvided lists are filtered", () => {
  const p = data("profile_stats.json");
  assert.deepEqual(notSentRows(p).map((r) => r.key), ["magicAccuracy", "magicEvasion", "magicDefenseBonus", "haste", "storeTp"]);
  assert.equal(notSentRows(p)[0].text, "Varies by magic category");
  assert.equal(notSentRows(p)[1].text, "Varies by element");
  const old = notSentRows({ notProvided: ["accuracy", "evasion", "magicAccuracy", "haste"] });
  assert.deepEqual(old.map((r) => r.key), ["magicAccuracy", "haste"]);
  assert.ok(!("magicAccuracy" in p) && !("haste" in p));
});

test("gear changed since snapshot: only when equipment.json is newer and differs", () => {
  const ids = new Array(16).fill(0); ids[0] = 500;
  const p = { combat: { capturedAt: "2000-01-01T12:00:00+00:00", gearItemIds: ids } };
  const eq = (id) => ({ slots: [{ slotId: 0, item: id ? { id } : null }, { slotId: 1, item: null }] });
  assert.equal(gearChangedSince(p, eq(500), "2000-01-01T12:05:00+00:00"), false);
  assert.equal(gearChangedSince(p, eq(501), "2000-01-01T12:05:00+00:00"), true);
  assert.equal(gearChangedSince(p, eq(501), "2000-01-01T11:00:00+00:00"), null);   // equipment older than snapshot
  assert.equal(gearChangedSince({ combat: { capturedAt: "2000-01-01T12:00:00+00:00", gearItemIds: null } }, eq(1), "2000-01-02T00:00:00+00:00"), null);
});

test("magic skills: Magic category only, level above 0", () => {
  const enums = { records: { skills: { 1: { en: "Hand-to-Hand", category: "Combat" }, 35: { en: "Enfeebling Magic", category: "Magic" }, 36: { en: "Elemental Magic", category: "Magic" }, 39: { en: "Ninjutsu", category: "Magic" } } } };
  const sk = { skills: [{ id: 36, name: "Elemental Magic", level: 214 }, { id: 1, name: "Hand-to-Hand", level: 50 }, { id: 35, name: "Enfeebling Magic", level: 187 }, { id: 39, name: "Ninjutsu", level: 0 }] };
  assert.deepEqual(magicSkills(sk, enums).map((m) => `${m.name} ${m.level}`), ["Enfeebling Magic 187", "Elemental Magic 214"]);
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
