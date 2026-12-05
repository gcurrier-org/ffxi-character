// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Lineups engine tests: the JS port must reproduce the Expert's reference scorer exactly (validation_results.json), the hard rules must hold
// for every job and situation sampled, and the weights must drive the result.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { loadAll, validation, LDIR } from "./_lineup_data.mjs";
import { buildLineups, execScript, scriptFilename, round2, isLegal, makeCtx, prepare, score } from "../web/js/lib/lineups.js";

const D = loadAll();
const noDrivers = (ls) => ls.map((l) => ({ ...l, picks: l.picks.map(({ drivers, ...p }) => p) }));
const WEB = path.join(path.dirname(LDIR), "..");
const SITE = path.join(WEB, "..");

// ---- the 6 validation cases from validation_results.json (reference_scorer.py output) ----
for (const [i, v] of validation().entries()) {
  test(`validation case ${i + 1}: ${v.job} + ${v.situation}${v.exclude.length ? " excluding " + v.exclude : ""} matches the reference scorer exactly`, () => {
    // the cases keep the pool they were written for (the Trust Guide's 77 trusts), stored with each case
    assert.ok(Array.isArray(v.learned) && v.learned.length === 77, "validation pool stored with the case");
    const { lineups } = buildLineups(D, v.job, v.situation, { exclude: v.exclude, learned: new Set(v.learned) });
    // same lineups, same order, same scores, same slots, same reasons, same score parts
    assert.deepEqual(noDrivers(lineups), v.lineups);
    assert.deepEqual(lineups.map((l) => l.score), v.lineups.map((l) => l.score));
    if (v.expected_top) assert.deepEqual(lineups[0].picks.map((p) => p.trust).sort(), v.expected_top);
    assert.equal(v.checks_passed, true);
  });
}

// ---- hard rules, sampled over every job and every situation ----
function checkLineups(job, sid, extra = {}) {
  const { c, lineups } = buildLineups(D, job, sid, extra);
  const label = `${job}+${sid}`;
  assert.ok(lineups.length >= 1 && lineups.length <= 3, label + " has 1-3 lineups");
  const recs = lineups.map((l) => l.picks.map((p) => c.byname.get(p.trust)));
  recs.forEach((rs, i) => {
    assert.equal(rs.length, 5, label + " five trusts");
    assert.equal(new Set(rs.map((r) => r.character_id)).size, 5, label + " one trust per character");
    assert.ok(rs.filter((r) => r.unity_concord).length <= 1, label + " at most one Unity Concord trust");
    assert.ok(isLegal(rs));
    for (const sl of c.slots.filter((s) => s.required)) {
      assert.ok(lineups[i].picks.some((p) => p.slot === sl.role && sl.accept_roles.includes(c.byname.get(p.trust).role) && (!sl.require_any_tags.length || sl.require_any_tags.some((t) => c.byname.get(p.trust).tagSet.has(t)))), label + " required slot " + sl.role);
    }
    if (c.sit.constraints?.ban_unity_concord) assert.ok(!rs.some((r) => r.unity_concord), label + " no Unity Concord trust here");
    for (let j = 0; j < i; j++) assert.ok(new Set(lineups[i].picks.map((p) => p.trust).filter((n) => !lineups[j].picks.some((q) => q.trust === n))).size >= 2, label + " differs by 2+");
  });
  return { c, lineups };
}

test("hard rules hold for all 22 jobs in Geas Fete", () => {
  assert.equal(D.jobs.jobs.length, 22);
  for (const j of D.jobs.jobs) checkLineups(j.job, "geas_fete");
});
test("hard rules hold for every situation (WHM: the player heals, so the healer slot is optional)", () => {
  assert.ok(D.situations.situations.length >= 20);
  for (const s of D.situations.situations) checkLineups("WHM", s.id);
});
test("no Unity Concord trust in Odyssey Sheol Gaol for any job", () => {
  for (const j of D.jobs.jobs) checkLineups(j.job, "odyssey_gaol");
});

test("learned-only: a smaller learned set is honoured and gives only those trusts", () => {
  const names = D.features.records.slice(0, 14).map((r) => r.name);
  const { lineups } = checkLineups("RDM", "ambuscade_normal", { learned: new Set(names) });
  for (const l of lineups) for (const p of l.picks) assert.ok(names.includes(p.trust));
});
test("learned-only: fewer than five trusts gives no lineups, not a crash", () => {
  const names = D.features.records.slice(0, 4).map((r) => r.name);
  assert.deepEqual(buildLineups(D, "RDM", "ambuscade_normal", { learned: new Set(names) }).lineups, []);
});
test("excluding trusts removes them from every lineup", () => {
  const top = buildLineups(D, "RDM", "ambuscade_normal").lineups[0].picks.map((p) => p.trust);
  const { lineups } = checkLineups("RDM", "ambuscade_normal", { exclude: top.slice(0, 3) });
  for (const l of lineups) for (const p of l.picks) assert.ok(!top.slice(0, 3).includes(p.trust));
});
test("at most one Unity Concord trust and one per character, checked directly", () => {
  const rec = (n) => D.features.records.find((r) => r.name === n);
  assert.equal(isLegal([rec("Apururu (UC)"), rec("Amchuchu"), rec("Ulmia"), rec("Prishe"), rec("Joachim")]), true);
  // only Apururu (UC) is a learned Unity Concord trust today, so a second one is simulated to exercise the rule
  const fakeUc = { ...rec("Joachim"), name: "Fake UC", character_id: "fake-uc", unity_concord: true };
  assert.equal(isLegal([rec("Apururu (UC)"), fakeUc, rec("Amchuchu"), rec("Ulmia"), rec("Prishe")]), false);
  assert.equal(isLegal([fakeUc, rec("Amchuchu"), rec("Ulmia"), rec("Prishe"), rec("Zeid")]), true);
  assert.equal(isLegal([rec("Zeid"), rec("Zeid II"), rec("Amchuchu"), rec("Ulmia"), rec("Joachim")]), false);
  assert.equal(rec("Zeid").character_id, rec("Zeid II").character_id);
});

// ---- weights ----
test("the saved weights drive the result: zero synergy removes the synergy score, a bigger role_fit raises the total", () => {
  const base = buildLineups(D, "RDM", "ambuscade_normal").lineups[0];
  assert.ok(base.parts.synergy > 0);
  const noSyn = buildLineups(D, "RDM", "ambuscade_normal", { weights: { synergy_base: 0, job_synergy_base: 0 } }).lineups;
  assert.ok(noSyn.every((l) => !l.parts.synergy));
  const big = buildLineups(D, "RDM", "ambuscade_normal", { weights: { role_fit: 20 } }).lineups[0];
  assert.ok(big.score > base.score);
});
test("weights not supplied fall back to scoring_weights.json", () => {
  const P = prepare(D, { weights: { role_fit: 3 } });
  assert.equal(P.W.role_fit, 3);
  assert.equal(P.W.gap_full, D.defaults.weights.gap_full);
});
test("sourced synergy counts x1.0 and community practice x0.4 by default; community can be raised or cut", () => {
  assert.equal(D.defaults.weights.synergy_sourced_multiplier, 1.0);
  assert.equal(D.defaults.weights.synergy_community_multiplier, 0.4);
  // Naja Salaheem + a nuker is a community-practice tag pair (strength 0.5): 3 x 0.5 x mult
  const naja = D.synergy.tag_pairs.find((p) => p.trust === "Naja Salaheem");
  assert.equal(naja.basis, "community_practice");
  const P = prepare(D);
  const c = makeCtx(P, "WAR", "geas_fete");
  const rec = (n) => P.TF.find((r) => r.name === n);
  const nuker = P.TF.find((r) => r.tagSet.has("nuke") && r.name !== "Naja Salaheem");
  const lu = [rec("Naja Salaheem"), nuker, rec("Amchuchu"), rec("Ulmia"), rec("Joachim")];
  const s1 = score(c, lu, null, true).parts.synergy;
  const c2 = makeCtx(prepare(D, { weights: { synergy_community_multiplier: 0 } }), "WAR", "geas_fete");
  const s2 = (score(c2, lu, null, true).parts.synergy) || 0;
  assert.ok(Math.abs((s1 - s2) - 3 * 0.5 * 0.4) < 1e-9, `community synergy x0.4 (${s1} vs ${s2})`);
});
test("unknown job or situation throws", () => {
  assert.throws(() => buildLineups(D, "XXX", "geas_fete"));
  assert.throws(() => buildLineups(D, "RDM", "nope"));
});

// ---- helpers ----
test("round2 is Python's round(): half to even on exact ties", () => {
  assert.equal(round2(0.125), 0.12);
  assert.equal(round2(0.375), 0.38);
  assert.equal(round2(114.0), 114);
  assert.equal(round2(110.6), 110.6);
  assert.equal(round2(2.675), 2.67); // 2.675 is just below the tie in binary
});
test("exec script: input /ma lines, wait 6 between casts, none after the last, no // prefix", () => {
  const s = execScript(["Valaineral", "Apururu (UC)", "Shantotto II"]);
  assert.equal(s, 'input /ma "Valaineral" <me>\nwait 6\ninput /ma "Apururu (UC)" <me>\nwait 6\ninput /ma "Shantotto II" <me>');
  assert.ok(!s.includes("//") && !s.endsWith("wait 6"));
});
test("exec script names are the exact res spell names of a real lineup", () => {
  const spells = JSON.parse(fs.readFileSync(path.join(WEB, "ref", "spells.json"), "utf8")).records;
  const names = new Set(spells.map((r) => r.en));
  const { lineups } = buildLineups(D, "RDM", "ambuscade_normal");
  for (const p of lineups[0].picks) assert.ok(names.has(p.trust), p.trust);
  assert.equal(execScript(lineups[0].picks.map((p) => p.trust)).split("\n").filter((l) => l.startsWith("input")).length, 5);
});
test("filename: <character>-<mainjob>-<situation>.txt, lowercase, hyphens", () => {
  assert.equal(scriptFilename("Testchar", "RDM", "Ambuscade"), "testchar-rdm-ambuscade.txt");
  assert.equal(scriptFilename("Testchar", "WHM", "Domain Invasion"), "testchar-whm-domain-invasion.txt");
  assert.equal(scriptFilename("Testchar", "RDM", "Ambuscade (Very Easy)", 2), "testchar-rdm-ambuscade-very-easy-2.txt");
});

// ---- data ----
test("trust_features records are every trust in ref/trusts.json (every Trust spell), one for one", () => {
  const t = JSON.parse(fs.readFileSync(path.join(WEB, "ref", "trusts.json"), "utf8")).records;
  assert.deepEqual(D.features.records.map((r) => r.name).sort(), t.map((r) => r.en).sort());
});
test("lineup-weight-info.json covers exactly the weights in scoring_weights.json, defaults inside the ranges", () => {
  const info = JSON.parse(fs.readFileSync(path.join(WEB, "ref", "lineup-weight-info.json"), "utf8"));
  assert.deepEqual(Object.keys(info.weights).sort(), Object.keys(D.defaults.weights).sort());
  for (const [k, i] of Object.entries(info.weights)) {
    assert.ok(i.explain.length > 20 && i.label && info.groups[i.group], k);
    assert.ok(D.defaults.weights[k] >= i.min && D.defaults.weights[k] <= i.max, k);
  }
});
test("no player name anywhere in the site's text, labels or data", () => {
  const re = new RegExp("gl" + "en", "i");
  const hits = [];
  const walk = (d) => {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) { if (!["node_modules", ".git", "__pycache__"].includes(e.name)) walk(p); continue; }
      if (!/\.(js|mjs|css|html|json|md|py|txt|sh)$/.test(e.name)) continue;
      if (re.test(fs.readFileSync(p, "utf8"))) hits.push(path.relative(SITE, p));
    }
  };
  walk(WEB);
  walk(path.join(SITE, "tests"));
  assert.deepEqual(hits, []);
});

// ---- lineup scoring v2: job levels, own Refresh, farming modes, swaps ----
import { playerFromStatus, refreshLearnLevel, categoryOf, explainLineup, swapOptions, scoreDelta } from "../web/js/lib/lineups.js";
const P = prepare(D);

const ABBR = ["WAR", "MNK", "WHM", "BLM", "RDM", "THF", "PLD", "DRK", "BST", "BRD", "RNG", "SAM", "NIN", "DRG", "SMN", "BLU", "COR", "PUP", "DNC", "SCH", "GEO", "RUN"];
const LV = { WAR: 1, MNK: 1, WHM: 50, BLM: 55, RDM: 99, THF: 1, NIN: 52 };
const ST = { mainJob: { id: 5, abbr: "RDM", level: 99 }, subJob: { id: 3, abbr: "WHM", level: 49 }, jobLevels: ABBR.map((a, i) => ({ abbr: a, id: i + 1, level: LV[a] || 0 })) };
const pfs = (st, job) => playerFromStatus(st, job, D.factors);

test("job levels: the selected job's level comes from the jobLevels array, not the main job", () => {
  assert.deepEqual(pfs(ST, "BLM"), { main_level: 55, basis: "jobLevels", unlocked: true, sub: { job: "WHM", level: 27, basis: "capped", own_level: 50 } });
  assert.deepEqual(pfs(ST, "NIN"), { main_level: 52, basis: "jobLevels", unlocked: true, sub: { job: "WHM", level: 26, basis: "capped", own_level: 50 } });
  // the current main job keeps the captured support level as is
  assert.deepEqual(pfs(ST, "RDM"), { main_level: 99, basis: "jobLevels", unlocked: true, sub: { job: "WHM", level: 49, basis: "captured", own_level: 50 } });
  assert.equal(pfs(ST, "WHM").sub, null);  // the support job can't be the selected job
  // a low job caps the support job at half its level (BG-Wiki Support_Job)
  assert.equal(pfs(ST, "THF").sub.level, 0);
});

test("job levels: jobLevels entries with only an id are matched through the job-id table", () => {
  const st = { mainJob: { id: 5, level: 99 }, subJob: { id: 3, level: 49 }, jobLevels: ABBR.map((a, i) => ({ id: i + 1, level: LV[a] || 0 })) };
  assert.deepEqual(pfs(st, "BLM"), pfs(ST, "BLM"));
  assert.deepEqual(pfs(st, "RDM"), pfs(ST, "RDM"));
});

test("job levels: level 0 means not unlocked, with no support job", () => {
  assert.deepEqual(pfs(ST, "PLD"), { main_level: 0, basis: "jobLevels", unlocked: false, sub: null });
  const c = makeCtx(P, "RUN", "exp_camp", [], { player: pfs(ST, "RUN") });
  assert.deepEqual([c.ownRefresh, c.ownRefreshFrom], [0, null]);  // RUN learns Refresh at 62: not at level 0
});

test("job levels: jobLevels null or missing: main level only for the main job, otherwise unknown (never a silent 99)", () => {
  for (const st of [{ ...ST, jobLevels: null }, (({ jobLevels, ...r }) => r)(ST), { ...ST, jobLevels: "x" }]) {
    assert.deepEqual(pfs(st, "RDM"), { main_level: 99, basis: "main", unlocked: true, sub: { job: "WHM", level: 49, basis: "captured", own_level: null } });
    assert.deepEqual(pfs(st, "BLM"), { main_level: null, basis: "unknown", unlocked: null, sub: { job: "WHM", level: 49, basis: "captured_uncapped", own_level: 49 } });
  }
  assert.deepEqual(pfs(null, "WAR"), { main_level: null, basis: "unknown", unlocked: null, sub: null });
  // the main job's level is only used for the main job, even when jobLevels lacks it
  assert.deepEqual(pfs({ ...ST, jobLevels: [{ abbr: "BLM", level: 55 }] }, "RDM").main_level, 99);
  assert.deepEqual(pfs({ ...ST, jobLevels: [{ abbr: "RDM", level: 99 }] }, "BLM").main_level, null);
});

test("Refresh learn levels are the BG-Wiki ones, and every value carries a source", () => {
  assert.equal(refreshLearnLevel(P, "RDM"), 41);
  assert.equal(refreshLearnLevel(P, "RUN"), 62);
  for (const j of ["WHM", "BLM", "SCH", "BRD", "GEO", "SMN", "PLD"]) assert.equal(refreshLearnLevel(P, j), null, j);
  for (const sp of Object.values(P.F.refresh_learn_levels.spells)) {
    assert.match(sp.source, /^https:\/\/www\.bg-wiki\.com\/ffxi\/Refresh/);
    for (const e of Object.values(sp.jobs)) { assert.match(e.source, /^https:\/\/www\.bg-wiki\.com\//); assert.ok(e.quote); }
  }
});

test("own Refresh: main job in full from its learn level, support job at refresh_subjob_factor, never guessed", () => {
  const own = (job, player) => { const c = makeCtx(P, job, "exp_camp", [], { player }); return [c.ownRefresh, c.ownRefreshFrom]; };
  assert.deepEqual(own("RDM", { main_level: 41, sub: null }), [1, "main"]);
  assert.deepEqual(own("RDM", { main_level: 40, sub: null })[0], 0);
  assert.deepEqual(own("BLM", { main_level: 99, sub: { job: "RDM", level: 49 } }), [0.5, "sub"]);
  assert.deepEqual(own("BLM", { main_level: 99, sub: { job: "RDM", level: 40 } })[0], 0);
  assert.deepEqual(own("RUN", { main_level: 50, sub: { job: "RDM", level: 25 } })[0], 0);
  assert.deepEqual(own("BLM", { main_level: 99, sub: { job: "WHM", level: 49 } })[0], 0);
  const c = makeCtx(prepare(D, { weights: { refresh_subjob_factor: 0.25 } }), "BLM", "exp_camp", [], { player: { main_level: 99, sub: { job: "RDM", level: 99 } } });
  assert.equal(c.ownRefresh, 0.25);  // the support-job share is the refresh_subjob_factor weight
});

test("farming mode changes pull risk only in open-field situations", () => {
  const modes = D.defaults.farming_modes.modes;
  assert.deepEqual(Object.keys(modes).sort(), ["linking", "mass", "standard"]);
  const pr = (sid, mode) => makeCtx(P, "BLM", sid, [], { mode }).pullRisk;
  assert.equal(pr("exp_camp", "mass"), modes.mass.pull_risk_level);
  assert.equal(pr("exp_camp", "linking"), modes.linking.pull_risk_level);
  assert.equal(pr("exp_camp", "standard"), P.F.aoe_pull.pull_risk.levels.exp_camp);
  for (const m of Object.keys(modes)) assert.equal(pr("ambuscade_normal", m), 0, m);
  const mass = buildLineups(D, "BLM", "exp_camp", { mode: "mass" }).lineups[0];
  const link = buildLineups(D, "BLM", "exp_camp", { mode: "linking" }).lineups[0];
  assert.ok(mass.score > link.score);
});

test("swap: same positional category, known trusts only, lineup stays legal, and the score is the scorer's", () => {
  const { c, lineups } = buildLineups(D, "RDM", "ambuscade_normal", {});
  const names = lineups[0].picks.map((p) => p.trust);
  for (const out of names) {
    const cat = categoryOf(P, c.byname.get(out).role);
    for (const inn of swapOptions(c, names, out)) {
      assert.equal(categoryOf(P, c.byname.get(inn).role), cat);
      const swapped = names.map((n) => (n === out ? inn : n));
      assert.ok(isLegal(swapped.map((n) => c.byname.get(n))));
      const l = explainLineup(c, swapped);
      const d = scoreDelta(lineups[0], l);
      assert.equal(d.total, round2(l.score - lineups[0].score));
    }
  }
  assert.deepEqual(explainLineup(c, names).score, lineups[0].score);  // the suggested lineup scores the same when explained
});
