// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Parity: web/js/lib/lineups.js and web/ref/lineups/reference_scorer.py must give identical results on the same inputs:
// searches, scores of given lineups (incl. swapped ones), swap options, the player's own Refresh and the farming-mode pull risk.
// Covers main/support job levels (Refresh learn levels), every farming mode, learned-only pools, exclusions and saved weights.
// Python is run once in --batch mode ($PYTHON, else python on Windows / python3 elsewhere).
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { loadAll, LDIR } from "./_lineup_data.mjs";
import { data as fixture } from "./helpers.mjs";
import { prepare, makeCtx, search, explainLineup, swapOptions, playerFromStatus } from "../web/js/lib/lineups.js";

const D = loadAll();
const PY = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
const strip = (l) => ({ ...l, picks: l.picks.map(({ drivers, ...p }) => p) });
const fixtureLearned = fixture("trusts.json").trustIds;
const fixtureStatus = fixture("status.json");

// deterministic pseudo-random lineups from a pool (legal or not: the scorer must agree either way)
function lcg(seed) { let s = seed >>> 0; return () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 2 ** 32); }
function sampleLineups(names, n, seed) {
  const r = lcg(seed);
  const out = [];
  for (let k = 0; k < n; k++) {
    const pick = new Set();
    while (pick.size < 5) pick.add(names[Math.floor(r() * names.length)]);
    out.push([...pick]);
  }
  return out;
}

// fictional status.json shapes (CharacterInfo: jobLevels is an array of {abbr, id, level} for all 22 jobs, or null when not captured)
const LV = { WAR: 1, MNK: 1, WHM: 50, BLM: 55, RDM: 99, THF: 1, NIN: 52, RUN: 70 };
const ABBR = ["WAR", "MNK", "WHM", "BLM", "RDM", "THF", "PLD", "DRK", "BST", "BRD", "RNG", "SAM", "NIN", "DRG", "SMN", "BLU", "COR", "PUP", "DNC", "SCH", "GEO", "RUN"];
const ST_ARRAY = { mainJob: { id: 5, abbr: "RDM", level: 99 }, subJob: { id: 3, abbr: "WHM", level: 49 }, jobLevels: ABBR.map((a, i) => ({ abbr: a, id: i + 1, level: LV[a] || 0 })) };
const ST_IDS = { ...ST_ARRAY, mainJob: { id: 5, level: 99 }, subJob: { id: 3, level: 49 }, jobLevels: ABBR.map((a, i) => ({ id: i + 1, level: LV[a] || 0 })) };
const custom = { ...D.defaults.weights, role_fit: 12, refresh_subjob_factor: 0.75, refresh_conditional_factor: 0.3, aoe_pull_risk: -5, fragile_aoe: -4, tank_innate_dt_per_10pct: 2 };
const CASES = [
  { job: "RDM", situation: "ambuscade_normal", player: { main_level: 99, sub: { job: "WHM", level: 49 }, basis: "main" }, search: true },
  { job: "BLM", situation: "exp_camp", player: { main_level: 99, sub: { job: "RDM", level: 49 }, basis: "jobLevels" }, mode: "mass", search: true },
  { job: "BLM", situation: "exp_camp", player: playerFromStatus(fixtureStatus, "BLM", D.factors), mode: "linking", learned: fixtureLearned, search: true },
  { job: "WAR", situation: "dungeon_link_camp", mode: "linking", search: true },
  { job: "RUN", situation: "nm_camp", player: { main_level: 50, sub: { job: "RDM", level: 25 }, basis: "main" }, search: true },
  { job: "SCH", situation: "skcnm", mode: "mass", weights: custom, exclude: ["Koru-Moru", "Apururu (UC)"], search: true },
  // scoring only (many lineups, every mode, levels around the learn levels)
  { job: "RDM", situation: "nm_camp", player: { main_level: 30, sub: null, basis: "main" } },
  { job: "RDM", situation: "exp_camp", player: { main_level: 41, sub: null, basis: "main" }, mode: "mass" },
  { job: "PLD", situation: "unity_wanted", player: { main_level: 99, sub: { job: "RDM", level: 41 }, basis: "main" }, weights: custom },
  { job: "PLD", situation: "odyssey_sheol", player: { main_level: 99, sub: { job: "RDM", level: 40 }, basis: "main" }, mode: "linking" },
  { job: "WHM", situation: "odyssey_gaol", player: { main_level: 99, sub: { job: "SCH", level: 49 }, basis: "main" } },
  { job: "GEO", situation: "abyssea", mode: "mass", learned: fixtureLearned },
  { job: "DRK", situation: "dynamis", mode: "linking", weights: custom },
  { job: "RUN", situation: "legion", player: { main_level: 99, sub: { job: "BLU", level: 49 }, basis: "main" } },
  // job levels read from status.json (fictional statuses): jobLevels array by abbr, by id only, null, missing, level 0, unknown job
  { job: "BLM", situation: "exp_camp", status: ST_ARRAY, search: true },
  { job: "RDM", situation: "ambuscade_normal", status: ST_ARRAY },
  { job: "NIN", situation: "nm_camp", status: ST_IDS, mode: "linking" },
  { job: "BLM", situation: "exp_camp", status: { ...ST_ARRAY, jobLevels: null }, mode: "mass" },
  { job: "RDM", situation: "exp_camp", status: (({ jobLevels, ...r }) => r)(ST_ARRAY) },
  { job: "PLD", situation: "unity_wanted", status: ST_ARRAY },
  { job: "BLM", situation: "exp_camp", status: { ...ST_ARRAY, mainJob: { id: 4, abbr: "BLM", level: 60 }, subJob: { id: 5, abbr: "RDM", level: 30 } } },
  { job: "SCH", situation: "exp_camp", status: { ...ST_ARRAY, mainJob: { id: 20, abbr: "SCH", level: 80 }, subJob: { id: 5, abbr: "RDM", level: 40 }, jobLevels: null } },
];
CASES.forEach((k, i) => {
  const names = D.features.records.filter((r) => !k.learned || k.learned.includes(r.id)).map((r) => r.name).sort();
  k.lineups = sampleLineups(names, 25, 1000 + i);
  k.swaps = k.lineups.slice(0, 4).map((l) => [l, l[i % 5]]);
  if (k.search === undefined) k.search = false;
});

let py = null;
function runPython() {
  if (py) return py;
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "lineup-parity-"));
  const f = path.join(tmp, "cases.json");
  fs.writeFileSync(f, JSON.stringify(CASES));
  const r = spawnSync(PY, [path.join(LDIR, "reference_scorer.py"), "--batch", f], { encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
  fs.rmSync(tmp, { recursive: true, force: true });
  assert.equal(r.status, 0, r.stderr);
  py = JSON.parse(r.stdout);
  return py;
}

CASES.forEach((k, i) => {
  test(`parity ${i + 1}: ${k.job} + ${k.situation} (${k.mode || "default mode"}${k.status ? ", levels from status.json" : k.player ? `, Lv${k.player.main_level}${k.player.sub ? ` ${k.player.sub.job}${k.player.sub.level}` : ""}` : ", no character"})`, () => {
    const out = runPython()[i];
    const P = prepare(D, { weights: k.weights || null, learned: k.learned ? new Set(k.learned) : null });
    if (k.status) assert.deepEqual(playerFromStatus(k.status, k.job, D.factors), out.player, "job levels from status.json");
    const player = k.status ? playerFromStatus(k.status, k.job, D.factors) : k.player || null;
    const c = makeCtx(P, k.job, k.situation, k.exclude || [], { player, mode: k.mode || null });
    assert.deepEqual([c.ownRefresh, c.ownRefreshFrom], out.own_refresh, "own Refresh");
    assert.equal(c.pullRisk, out.pull_risk, "pull risk");
    assert.equal(c.openField, out.open_field, "open field");
    assert.equal(out.explained.length, k.lineups.length);
    k.lineups.forEach((l, j) => assert.deepEqual(strip(explainLineup(c, l)), out.explained[j], `lineup ${l.join(", ")}`));
    k.swaps.forEach(([l, o], j) => assert.deepEqual(swapOptions(c, l, o), out.swap_options[j], `swap ${o}`));
    if (k.search) assert.deepEqual(search(c).map(strip), out.search);
  });
});
