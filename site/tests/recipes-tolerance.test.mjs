// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Site 0.8.2 tolerance: tiers (boundaries), success and HQ estimates, multi-craft rules, the Image Support toggle, rank
// caps from skills.json (addon 0.2.4) with the 0.2.3 fallback, and the skill-up list. Also checks that the page code
// carries the same numbers as tools/craft_rules.json (the curated, credited rules that go into ref.db).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { craftSkills, craftInfo, assess, tierOf, successOf, hqOf, tierLabel, successText, skillupBand, skillupList, cappedText,
  haveMaterials, TIERS, HQ_TIERS, SUPPORT, DEFAULT_SUPPORT, supportBonus, RANKS, RANK_TEST_BEFORE_CAP, SKILLUP_LIMIT_ABOVE,
  BREAK_SKILLUP_WITHIN, MAX_GAP, SUCCESS_BASE, CRAFT_DELAY_NOTE, UNCONFIRMED_NOTE } from "../web/js/lib/recipes.js";

const RULES = JSON.parse(readFileSync(new URL("../tools/craft_rules.json", import.meta.url), "utf8"));
const rule = (k) => RULES.rules.find((r) => r.key === k).value;

const sk = (levels, extra = {}) => ({ skills: Object.entries(levels).map(([name, level], i) => ({ id: 49 + i, name, level, ...(extra[name] || {}) })) });
const one = (craft, level, more = {}) => ({ key: `${craft} ${level}`, name: `${craft} ${level}`, tab: craft.toLowerCase(), crafts: [{ craft, level }], ingredients: [], unconfirmed: [], ...more });

test("tier boundaries: d = recipe level - unenhanced skill", () => {
  const want = [[-50, "easy"], [-11, "easy"], [-10, "capped"], [0, "capped"], [1, "skillup"], [5, "skillup"], [6, "risky"], [9, "risky"],
    [10, "toofar"], [27, "toofar"], [28, "cant"], [60, "cant"]];
  for (const [d, id] of want) assert.equal(tierOf(d).id, id, `d=${d}`);
  assert.equal(tierOf(NaN), null);
  assert.equal(tierOf(null), null);
});

test("success estimate: 95% at or above, 95-10d from 1 to 9, 0 from 10", () => {
  assert.deepEqual([-20, 0, 1, 2, 3, 5, 9, 10, 27].map(successOf), [95, 95, 85, 75, 65, 45, 5, 0, 0]);
});

test("HQ tier from total skill minus level", () => {
  assert.equal(hqOf(-1).tier, null);
  assert.equal(hqOf(-1).label, "no HQ");
  assert.deepEqual([0, 10, 11, 30, 31, 50, 51, 99].map((x) => hqOf(x).tier), [0, 0, 1, 1, 2, 2, 3, 3]);
  assert.match(hqOf(10).label, /1–3%.*HQ1/);
  assert.match(hqOf(30).label, /5–7%.*up to HQ2/);
  assert.match(hqOf(50).label, /25%/);
  assert.match(hqOf(51).label, /50%.*up to HQ3/);
});

test("assess one craft: tier, success, HQ, unconfirmed 1-3 note, skill-ups", () => {
  const s = craftSkills(sk({ Alchemy: 9, Cooking: 10 }));
  const a = assess(one("Alchemy", 12), s, null);
  assert.equal(a.lines[0].d, 3);
  assert.equal(a.lines[0].tier.id, "skillup");
  assert.equal(a.success, 65);
  assert.equal(a.hq.tier, null);
  assert.equal(a.unconfirmedRange, true);
  assert.deepEqual(a.skillupCrafts, ["Alchemy"]);
  assert.equal(successText(a), "~65%");
  const easy = assess(one("Cooking", -1 + 0), s, null);
  assert.equal(easy.lines[0].tier.id, "easy");
  assert.equal(easy.hq.tier, 1, "11 over: up to HQ2");
  assert.equal(easy.lines[0].skillup, false);
  const capped = assess(one("Cooking", 10), s, null);
  assert.equal(capped.lines[0].tier.id, "capped");
  assert.equal(capped.success, 95);
  assert.equal(capped.hq.tier, 0);
  assert.equal(capped.unconfirmedRange, false);
  assert.equal(capped.lines[0].skillup, true);
  const far = assess(one("Cooking", 37), s, null);
  assert.equal(far.lines[0].tier.id, "toofar");
  assert.equal(far.success, 0);
  assert.equal(far.cantAttempt, false);
  const cant = assess(one("Cooking", 38), s, null);
  assert.equal(cant.lines[0].tier.id, "cant");
  assert.equal(cant.cantAttempt, true);
  assert.equal(cant.success, null);
  assert.equal(successText(cant), "Can't attempt");
  assert.equal(assess(one("Cooking", 38), null, null), null, "no skills file");
  const unconf = assess(one("Cooking", null), s, null);
  assert.equal(unconf.complete, false);
  assert.equal(successText(unconf), null);
  assert.equal(tierLabel(unconf.lines[0]), null);
  const missing = assess(one("Smithing", 3), s, null);
  assert.equal(missing.lines[0].skill, 0, "a craft missing from skills.json counts as 0");
});

test("multi-craft: break rates add up, tier per craft, HQ follows the lowest craft, every craft within 27", () => {
  const s = craftSkills(sk({ Alchemy: 9, Cooking: 10, Woodworking: 1 }));
  const r = { key: "M", name: "M", tab: "multi", crafts: [{ craft: "Cooking", level: 12 }, { craft: "Alchemy", level: 5 }], ingredients: [], unconfirmed: [] };
  const a = assess(r, s, null);
  assert.deepEqual(a.lines.map((l) => l.tier.id), ["skillup", "capped"]);
  assert.equal(a.success, 100 - (100 - 75) - (100 - 95), "breaks 25% + 5% = 30%");
  assert.equal(a.hq.tier, null, "lowest craft is 2 under");
  const three = { ...r, crafts: [{ craft: "Cooking", level: 5 }, { craft: "Alchemy", level: 5 }, { craft: "Woodworking", level: 1 }] };
  assert.equal(assess(three, s, null).success, 85, "3 crafts at or above: 15% break");
  assert.equal(assess(three, s, null).hq.tier, 0, "HQ from the lowest margin (Woodworking 0 over)");
  const gap = { ...r, crafts: [{ craft: "Cooking", level: 5 }, { craft: "Woodworking", level: 29 }] };
  assert.equal(assess(gap, s, null).cantAttempt, true, "one craft 28 above: can't attempt");
  assert.equal(assess({ ...r, crafts: [{ craft: "Cooking", level: 5 }, { craft: "Woodworking", level: 28 }] }, s, null).cantAttempt, false);
  const lots = { ...r, crafts: [{ craft: "Cooking", level: 18 }, { craft: "Alchemy", level: 17 }] };
  assert.equal(assess(lots, s, null).success, 0, "added breaks never go below 0");
  assert.deepEqual(assess(r, s, null).skillupCrafts, ["Cooking", "Alchemy"]);
});

test("Image Support toggle shifts success and HQ only, never the tier or the skill-ups", () => {
  const s = craftSkills(sk({ Alchemy: 9 }));
  const r = one("Alchemy", 12);
  const base = assess(r, s, null, "none");
  const reg = assess(r, s, null, "regular");
  const adv = assess(r, s, null, "advanced");
  assert.deepEqual([base.success, reg.success, adv.success], [65, 75, 95]);
  for (const a of [base, reg, adv]) {
    assert.equal(a.lines[0].tier.id, "skillup");
    assert.equal(a.lines[0].d, 3);
    assert.deepEqual(a.skillupCrafts, ["Alchemy"]);
  }
  assert.equal(adv.hq.tier, 0, "9 + 3 = 12: 0 over");
  assert.equal(adv.unconfirmedRange, false, "enhanced gap 0");
  assert.equal(reg.unconfirmedRange, true, "enhanced gap 2");
  assert.equal(assess(one("Alchemy", 40), s, null, "advanced").cantAttempt, true, "support does not change can't attempt");
  assert.deepEqual(Object.keys(SUPPORT), ["none", "regular", "advanced"]);
  assert.equal(supportBonus("bogus"), 0);
  assert.equal(DEFAULT_SUPPORT, "none");
});

test("rank caps: craftInfo with ranks (addon 0.2.4) and without (0.2.3)", () => {
  const doc = sk({ Alchemy: 10, Cooking: 15, Woodworking: 1 }, {
    Alchemy: { rank: 0, rankName: "Amateur", capped: true }, Cooking: { rank: 1, rankName: "Recruit", capped: false }, Woodworking: { rank: 0, rankName: null, capped: false } });
  const info = craftInfo(doc);
  assert.deepEqual(info.get("Alchemy"), { level: 10, rank: 0, rankName: "Amateur", cap: 10, testFrom: 8, capped: true });
  assert.deepEqual(info.get("Cooking"), { level: 15, rank: 1, rankName: "Recruit", cap: 20, testFrom: 18, capped: false });
  assert.equal(info.get("Woodworking").rankName, "Amateur", "name from the rank table when skills.json has none");
  assert.equal(cappedText(info.get("Alchemy")), "Skill-ups stop at 10 until the rank test (available from 8)");
  const s = craftSkills(doc);
  const a = assess(one("Alchemy", 12), s, info);
  assert.equal(a.lines[0].capped, true);
  assert.equal(tierLabel(a.lines[0]), "Rank cap", "capped crafts show no skill-up tier");
  assert.equal(a.lines[0].skillup, false);
  assert.equal(a.success, 75, "success estimate still shown");
  assert.equal(tierLabel(assess(one("Alchemy", 40), s, info).lines[0]), "Can't attempt");
  // skill at the cap counts as capped even without the flag
  assert.equal(craftInfo(sk({ Cooking: 20 }, { Cooking: { rank: 1 } })).get("Cooking").capped, true);
  // 0.2.3 skills.json: no rank fields -> no rank, nothing capped, no crash
  const old = craftInfo(sk({ Alchemy: 9, Cooking: 10 }));
  assert.deepEqual(old.get("Alchemy"), { level: 9, rank: null, rankName: null, cap: null, testFrom: null, capped: false });
  assert.equal(tierLabel(assess(one("Alchemy", 12), craftSkills(sk({ Alchemy: 9 })), old).lines[0]), "Skill-up range");
  assert.equal(craftInfo(null), null);
  assert.equal(craftInfo(sk({ Alchemy: 9 }, { Alchemy: { rank: 99 } })).get("Alchemy").rank, null, "unknown rank id");
});

test("skill-up list: -10..+5 on the tab's craft, +1..+5 first, materials first, rank cap respected", () => {
  const doc = sk({ Alchemy: 9, Cooking: 10 }, { Cooking: { rank: 1, capped: false }, Alchemy: { rank: 0, capped: true } });
  const s = craftSkills(doc), info = craftInfo(doc);
  const mk = (craft, level, have) => one(craft, level, { have });
  const recs = [mk("Cooking", 0, false), mk("Cooking", -1, true), mk("Cooking", 11, false), mk("Cooking", 15, true), mk("Cooking", 16, true),
    mk("Cooking", 5, true), mk("Cooking", 12, true), mk("Cooking", null, true)];
  const rows = skillupList(recs, "cooking", (r) => assess(r, s, info), (r) => r.have);
  assert.deepEqual(rows.map((x) => [x.r.crafts[0].level, x.band]), [[12, 1], [15, 1], [11, 1], [5, 2], [0, 2]]);
  assert.equal(skillupList([mk("Alchemy", 12, true)], "alchemy", (r) => assess(r, s, info), () => true).length, 0, "Alchemy capped");
  assert.equal(skillupList([mk("Alchemy", 12, true)], "alchemy", (r) => assess(r, s, null), () => true).length, 1, "no rank data: shown");
  const multi = { key: "M", name: "M", tab: "multi", crafts: [{ craft: "Alchemy", level: 12 }, { craft: "Cooking", level: 3 }], ingredients: [], unconfirmed: [] };
  assert.equal(skillupBand(multi, assess(multi, s, info), "multi"), 2, "only Cooking counts (Alchemy capped)");
  assert.equal(skillupBand(multi, assess(multi, s, null), "multi"), 1);
  assert.equal(skillupBand(multi, null, "multi"), 0);
});

test("the page numbers match tools/craft_rules.json (credited in ref.db)", () => {
  const t = rule("tiers");
  assert.deepEqual(TIERS.map((x) => [x.id, x.label, Number.isFinite(x.from) ? x.from : null, Number.isFinite(x.to) ? x.to : null]),
    t.map((x) => [x.id, x.label, x.from, x.to]));
  assert.deepEqual(HQ_TIERS.map((x) => [Number.isFinite(x.from) ? x.from : null, Number.isFinite(x.to) ? x.to : null]), rule("hq_tiers").map((x) => [x.from, x.to]));
  assert.equal(SKILLUP_LIMIT_ABOVE, rule("skillup_limit_above"));
  assert.equal(BREAK_SKILLUP_WITHIN, rule("break_skillup_within"));
  assert.equal(SUCCESS_BASE, rule("success_base"));
  assert.equal(MAX_GAP, rule("multi_craft_max_gap"));
  assert.equal(RANK_TEST_BEFORE_CAP, rule("rank_test_before_cap"));
  assert.deepEqual(Object.fromEntries(Object.entries(SUPPORT).map(([k, v]) => [k, v.bonus])), rule("image_support"));
  assert.deepEqual(Object.fromEntries(RANKS.map((r) => [r.name, r.cap])), rule("rank_caps"));
  assert.equal(rule("craft_addon_delay").default, 24);
  assert.equal(rule("craft_addon_delay").minimum, 11);
  assert.equal(CRAFT_DELAY_NOTE, "Craft addon waits 24 s between synths by default (minimum 11): //craft delay N. It resets to 24 when the addon reloads.");
  assert.match(UNCONFIRMED_NOTE, /unconfirmed/);
  const ids = new Set(RULES.sources.map((s) => s.id));
  for (const r of RULES.rules) for (const s of r.src) assert.ok(ids.has(s), `${r.key}: ${s}`);
  for (const s of RULES.sources) assert.match(s.url, /^https:\/\//);
});

test("haveMaterials ignores skill (Have materials replaces Craftable now)", () => {
  const r = one("Cooking", 99, { crystal: "Fire Crystal", crystalIds: [4096], ingredients: [{ name: "A", qty: 1, ids: [7] }] });
  assert.equal(haveMaterials(r, new Map([[7, 1], [4096, 1]])), true);
});
