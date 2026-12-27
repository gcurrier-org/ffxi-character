// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  fmtInt, fmtPct, fmtClock, fmtDur, plural, joinNames, xLabel, whereText, syncText, q1Conclusion, curveGeometry, pathOf, areaOf, niceMax, tickIndexes, timelineTickIndexes, q2EnemySummary,
  q2Conclusion, q2Intro, q3Leader, q3Overview, q4Conclusion, reliability, q5Conclusion, encounterGroups, encounterText, fightText, logPrecheck, buildQuery, fmtElapsed, timelineEnemyOptionText, dotHeatClass, dotLabel, timelineGeometry, q1TimelineConclusion, formatBinReadout, TIMESTAMP_TIP,
} from '../web/js/lib/battle_stats.js';

const bucket = (o = {}) => ({ party: 0, enemy: 0, ws: 0, sc: 0, mb: 0, n: 1, clock: null, sc_names: [], top_party: null, top_enemy: null, ...o });

test('number and time formatting', () => {
  assert.equal(fmtInt(1234567), '1,234,567');
  assert.equal(fmtInt(null), '—');
  assert.equal(fmtPct(83.33), '83%');
  assert.equal(fmtPct(83.33, 1), '83.3%');
  assert.equal(fmtClock(19 * 3600 + 4 * 60 + 9), '19:04:09');
  assert.equal(fmtClock(86400 + 5), '00:00:05');
  assert.equal(fmtDur(42), '42s');
  assert.equal(fmtDur(18 * 60 + 29), '18m 29s');
  assert.equal(plural(1, 'fight'), '1 fight');
  assert.equal(plural(3, 'fight'), '3 fights');
  assert.equal(joinNames(['A']), 'A');
  assert.equal(joinNames(['A', 'B', 'C']), 'A, B and C');
  assert.equal(joinNames([]), 'no trusts');
});

const events = () => ({
  mode: 'events', step: 50, unit: 'events', empty: false, label: 'x', fight: 'all',
  buckets: [bucket({ party: 1000, enemy: 50 }), bucket({ party: 14200, enemy: 100, ws: 4, sc: 1, sc_names: ['Darkness'], top_party: [3000, 'Scratcht', 'Savage Blade', 'Omega'] }),
    bucket({ party: 800, enemy: 3180, top_enemy: [1500, 'Ultima', 'Equalizer', 'Kupipi'] })],
  breaks: [], spikes: [2], sync: [{ from: 1, to: 1, ws: 4, sc: 1, mb: 0, sc_names: ['Darkness'], party: 14200 }], sync_total: 1,
  peak_party: 1, peak_enemy: 2, party_total: 16000, enemy_total: 3330,
});

test('Q1 conclusion names the peak, the sync cluster and the enemy spike (event mode)', () => {
  const c = q1Conclusion(events());
  assert.match(c.headline, /peaked at 14,200 damage in battle events 51–100/);
  assert.match(c.headline, /during a Darkness skillchain and 4 weapon skills cluster/);
  assert.match(c.headline, /biggest enemy burst hit 3,180 damage in battle events 101–150/);
  assert.match(c.headline, /Ultima's Equalizer for 1,500 on Kupipi/);
  assert.match(c.lines[0], /4\.8 to 1/);
  assert.equal(c.note, TIMESTAMP_TIP);
  assert.match(TIMESTAMP_TIP, /<AddTimestamp>true<\/AddTimestamp>/);
  assert.match(TIMESTAMP_TIP, /<TimestampFormat>\[%H:%M:%S\] <\/TimestampFormat>/);
  assert.match(TIMESTAMP_TIP, /^These logs have no \[HH:MM:SS\] stamps/);
  assert.ok(TIMESTAMP_TIP.indexOf('//ci log on') < TIMESTAMP_TIP.indexOf('AddTimestamp'), 'the CharacterInfo command comes first');
});

test('Q1 conclusion uses real clock labels and no timestamp tip in time mode', () => {
  const c = events();
  c.mode = 'time'; c.unit = 's'; c.step = 10;
  c.buckets[0].clock = 19 * 3600; c.buckets[1].clock = 19 * 3600 + 10; c.buckets[2].clock = null;
  assert.equal(xLabel(c, 1), '19:00:10');
  assert.equal(xLabel(c, 2), '19:00:10'); // falls back to the last known clock
  assert.equal(whereText(c, 1), 'the 10-second window starting 19:00:10');
  const r = q1Conclusion(c);
  assert.match(r.headline, /window starting 19:00:10/);
  assert.equal(r.note, null);
  assert.equal(xLabel(events(), 2), '101');
});

test('Q1 empty selection', () => {
  const c = q1Conclusion({ empty: true, buckets: [] });
  assert.match(c.headline, /No fights to chart/);
});

test('Q1 geometry and paths stay inside the plot box', () => {
  const g = curveGeometry(events(), 960, 300, { left: 60, right: 10, top: 10, bottom: 30 });
  assert.equal(g.max, 14200);
  for (const [x, y] of [...g.party, ...g.enemy]) { assert.ok(x >= 60 && x <= 950); assert.ok(y >= 10 && y <= 270); }
  assert.equal(g.party[1][1], 10);          // the party peak touches the top
  assert.match(pathOf(g.party), /^M60\.0 /);
  assert.match(areaOf(g.party, 270), /Z$/);
  assert.equal(areaOf([], 0), '');
  assert.equal(niceMax(14200), 20000);
  assert.equal(niceMax(0), 1);
  assert.equal(niceMax(730), 1000);
  assert.deepEqual(tickIndexes(3), [0, 1, 2]);
  assert.equal(tickIndexes(80, 6).length, 6);
  assert.equal(tickIndexes(80, 6)[5], 79);
  assert.equal(syncText({ sc: 2, sc_names: ['A', 'B'], mb: 1, ws: 3 }), 'A / B 2 skillchains, a magic burst and 3 weapon skills');
});

const lineup = (trusts, fights, pace, taken, enemies = ['Hadal Gigas'], secs = null) => ({ trusts, fights, kills: fights, pace, secs_per_kill: secs, taken_per_kill: taken, dmg_per_kill: 0, enemies, members: [] });

test('Q2 conclusion picks the fastest lineup that has two or more fights', () => {
  const q2 = { metric: 'battle events per kill' };
  const tier = { tier: 'field', label: 'Field / CP', lineups: [lineup(['A'], 8, 13, 34), lineup(['B', 'A'], 3, 17.3, 73), lineup(['C'], 1, 5, 0)], by_enemy: [] };
  const c = q2Conclusion(tier, q2, 'RDM');
  assert.match(c.headline, /For RDM in Field \/ CP content, A cleared fastest: 13 battle events per kill over 8 fights, versus 17 for B and A \(3 fights\)/);
  assert.match(c.lines[0], /less damage per kill \(34 vs 73\)/);
});

test('Q2 conclusion in seconds, with a different-enemy caveat and a per-enemy line', () => {
  const q2 = { metric: 'seconds per kill' };
  const tier = { tier: 'nm', label: 'NM (named enemy)', lineups: [lineup(['A'], 2, 0, 90, ['X'], 41.5), lineup(['B'], 2, 0, 50, ['Y'], 60)],
    by_enemy: [{ enemy: 'X', lineups: [lineup(['A'], 2, 0, 90, ['X'], 41.5), lineup(['B'], 2, 0, 80, ['X'], 70)] }] };
  const c = q2Conclusion(tier, q2, null);
  assert.match(c.headline, /42 seconds per kill/);
  assert.ok(c.lines.some((l) => /more damage per kill/.test(l)));
  assert.ok(c.lines.some((l) => /different enemies/.test(l)));
  assert.ok(c.lines.some((l) => /^Against X: A \(2 fights, 42 seconds per kill\) beat B/.test(l)));
  assert.match(q2Intro(q2), /seconds per kill/);
  assert.match(q2Intro({ metric: 'battle events per kill' }), /no timestamps/);
});

test('Q2 conclusion when nothing can be compared yet', () => {
  const q2 = { metric: 'battle events per kill' };
  const one = q2Conclusion({ label: 'Battlefield / BCNM', lineups: [lineup(['A'], 1, 400, 100)], by_enemy: [] }, q2, 'RDM');
  assert.match(one.headline, /each lineup has only one fight so far/);
  const solo = q2Conclusion({ label: 'NM', lineups: [lineup(['A'], 2, 120, 10), lineup(['B'], 1, 90, 5)], by_enemy: [] }, q2, 'RDM');
  assert.match(solo.headline, /A is the only lineup with two or more fights/);
  assert.match(solo.lines[0], /1 other lineup has a single fight/);
  assert.match(q2Conclusion({ label: 'Field / CP', lineups: [], by_enemy: [] }, q2, null).headline, /No kills logged/);
});

const leaders = () => [
  { key: 'melee', label: 'Melee', rank: [{ job: 'BLM', members: ['Shantotto'], per_fight: 2764, share: 20.8, fights: 14 }, { job: 'RDM', members: ['Scratcht'], per_fight: 2405, share: 50.3, fights: 39 }] },
  { key: 'ws', label: 'Weapon skills', rank: [{ job: 'RDM', members: ['Scratcht', 'Koru-Moru'], per_fight: 3045, share: 47, fights: 2 }] },
  { key: 'dot', label: 'DoTs', rank: [] },
  { key: 'other', label: 'Other', rank: [{ job: 'RNG', members: [], per_fight: 9, share: 1, fights: 5 }] },
];

test('Q3 per-type conclusions and the one-line overview', () => {
  const [melee, ws, dot] = leaders();
  assert.equal(q3Leader(melee).headline, "BLM (Shantotto) is best at melee: 2,764 per fight, 21% of the party's melee damage.");
  assert.equal(q3Leader(melee).lines[0], 'Next: RDM with 2,405 per fight.');
  assert.match(q3Leader(ws).lines[0], /only 2 fights/);
  assert.match(q3Leader(dot).headline, /No dots damage/);
  const o = q3Overview({ leaders: leaders(), job_count: 1, main_job: null });
  assert.equal(o.headline, 'BLM leads melee; RDM leads weapon skills.');
  assert.match(o.lines[0], /Only one job appears/);
  assert.match(o.lines[1], /status\.json has no main job/);
  assert.match(o.lines[1], /Unknown/);
  assert.ok(!/jobs\.json/.test(o.lines.join(' ')));
  assert.match(o.lines[1], /\/\/lua reload characterinfo/);
  assert.ok(!/jobs\.json/.test(o.lines.join(' ')));
  assert.equal(q3Overview({ leaders: leaders(), job_count: 3, main_job: 'RDM', char_jobs: ['RDM'] }).lines.length, 0);
  assert.equal(q3Overview({ leaders: leaders(), job_count: 3, main_job: 'RDM' }).lines.length, 0);   // an older payload without char_jobs
});

test('Q3 overview says when the job changed mid-session', () => {
  const o = q3Overview({ leaders: leaders(), job_count: 2, main_job: 'RDM', char_jobs: ['RDM', 'WHM'] });
  assert.equal(o.lines.length, 1);
  assert.match(o.lines[0], /Your job changed during these logs \(RDM, then WHM\)/);
  assert.match(o.lines[0], /each fight is credited to the job you were on at that time, from job_history\.json/);
  const three = q3Overview({ leaders: leaders(), job_count: 3, main_job: 'RDM', char_jobs: ['RDM', 'WHM', 'BLM'] });
  assert.match(three.lines[0], /\(RDM, then WHM, then BLM\)|\(RDM, then WHM, BLM\)/);
  const unknownFirst = q3Overview({ leaders: leaders(), job_count: 1, main_job: null, char_jobs: [] });
  assert.equal(unknownFirst.lines.length, 2);
});

test('Q4 conclusion: leak, tank, healing, removals, danger and knock-outs', () => {
  const q4 = {
    total_taken: 72889, total_healed: 73803, char_taken: 13151, char_share: 18,
    members: [{ name: 'Valaineral', is_char: false, taken: 25166, share: 35, faced: 357, avoid_pct: 27 }, { name: 'Scratcht', is_char: true, taken: 13151, share: 18, faced: 81, avoid_pct: 46 }],
    healers: [{ name: 'Apururu', hp: 37126, casts: 71, avg: 523 }],
    removers: [{ name: 'Apururu', n: 53, spells: [{ name: 'Erase', n: 36 }, { name: 'Paralyna', n: 7 }] }],
    top_hits: [{ amt: 2057, victim: 'Valaineral', src: 'Omega', move: 'Pile Pitch', fight: 'x' }],
    kos: [{ victim: 'Valaineral', by: 'Ultima', fight: 'x' }], bursts: [],
  };
  const c = q4Conclusion(q4);
  assert.equal(c.headline, 'Scratcht took 18% of the enemy damage (13,151 of 72,889); Valaineral drew the most attacks (357) and avoided 27% of them.');
  assert.match(c.lines[0], /Apururu carried the healing: 37,126 HP in 71 casts \(about 523 each\)\. The party healed 73,803 HP against 72,889 damage taken — 101% of it\./);
  assert.match(c.lines[1], /Apururu removed 53 status effects \(Erase x36, Paralyna x7\)/);
  assert.match(c.lines[2], /Heaviest single hit: 2,057 on Valaineral from Omega's Pile Pitch/);
  assert.match(c.lines[3], /1 party member knocked out: Valaineral \(by Ultima\)/);
  q4.kos = [];
  assert.match(q4Conclusion(q4).lines.at(-1), /Nobody in the party was knocked out/);
  assert.match(q4Conclusion({ members: [], healers: [], removers: [], top_hits: [], kos: [] }).headline, /Nothing hit the party/);
});

test('Q5 reliability bands and conclusion', () => {
  assert.equal(reliability(95, 4).text, 'too few casts');
  assert.equal(reliability(90, 10).text, 'reliable');
  assert.equal(reliability(85, 10).text, 'reliable');
  assert.equal(reliability(70, 10).text, 'mostly lands');
  assert.equal(reliability(59.9, 10).text, 'often resisted');
  assert.equal(reliability(null, 10).text, 'too few casts');
  const q5 = {
    total: 213, land: 188, rate: 88.3,
    tiers: { field: { label: 'Field / CP', n: 160, land: 152, rate: 95 }, bf: { label: 'Battlefield / BCNM', n: 49, land: 33, rate: 67.3 } },
    spells: [{ spell: 'Dia III', n: 35, rate: 100 }, { spell: 'Flash', n: 53, rate: 83 }, { spell: 'Dispel', n: 8, rate: 40 }, { spell: 'Slow', n: 2, rate: 0 }],
  };
  const c = q5Conclusion(q5);
  assert.match(c.headline, /landed 88% of the time \(188 of 213 casts\)/);
  assert.match(c.headline, /Dia III was the most reliable \(100% over 35 casts\) and Dispel the most resisted \(40% over 8\)/);
  assert.match(c.lines[0], /Field \/ CP 95% \(160 casts\), Battlefield \/ BCNM 67% \(49 casts\)/);
  assert.match(c.lines[1], /Resisted often: Dispel/);
  assert.match(q5Conclusion({ total: 0, spells: [], tiers: {} }).headline, /No enfeebles or DoTs/);
});

test('encounter picker grouping and labels', () => {
  const encs = [{ key: 'enemy:Omega', kind: 'enemy', label: 'Omega', fights: 1, kills: 1 }, { key: 'bf:T', kind: 'bf', label: '★T', fights: 2, kills: 0 }, { key: 'area:', kind: 'area', label: 'Zone not recorded in the log', fights: 3, kills: 3 }];
  const g = encounterGroups(encs);
  assert.deepEqual(g.map(([l]) => l), ['Battlefields', 'Areas', 'Enemies']);
  assert.equal(encounterText(encs[1]), '★T — 2 fights, no kills');
  assert.equal(encounterText(encs[0]), 'Omega — 1 fight, 1 kill');
  assert.deepEqual(encounterGroups([]), []);
  assert.equal(fightText({ n: 3, enemies: ['Omega', 'Ultima', 'X'], label: 'bf', clock: 19 * 3600 + 5, seconds: 75, party_dmg: 1200 }), '3. Omega & Ultima · 19:00:05 · 1m 15s · 1,200 dmg dealt');
  assert.equal(fightText({ n: 1, enemies: [], label: 'Escha', clock: null, seconds: null, party_dmg: 5 }), '1. Escha · 5 dmg dealt');
});

test('upload precheck mirrors the server rules', () => {
  const f = (name, size = 10) => ({ name, size });
  assert.equal(logPrecheck(f('Scratcht_2026.12.20.log')), null);
  assert.match(logPrecheck(f('notes.txt')), /only \.log files \(saved by CharacterInfo or Windower's Logger\)/);
  assert.match(logPrecheck(f('bad:name.log')), /rename the file/);
  assert.match(logPrecheck(f('.hidden.log')), /rename the file/);
  assert.match(logPrecheck(f('empty.log', 0)), /empty/);
  assert.match(logPrecheck(f('big.log', 40 * 1024 * 1024)), /larger than 32 MB/);
  assert.match(logPrecheck(f('x'.repeat(120) + '.log')), /rename the file/);
});

test('query string for the API', () => {
  assert.equal(buildQuery({}), '');
  assert.equal(buildQuery({ enc: 'all', fight: 'all', logs: [] }), '');
  assert.equal(buildQuery({ logs: ['a.log', 'b c.log'], from: '2026-12-01', enc: 'bf:★T', fight: '0.3' }), '?logs=a.log%2Cb+c.log&from=2026-12-01&enc=bf%3A%E2%98%85T&fight=0.3');
});


test('v1.2.0 Q1 timeline helpers format elapsed times, heat classes, labels, and queries', () => {
  assert.equal(fmtElapsed(0), '0:00');
  assert.equal(fmtElapsed(75), '1:15');
  assert.equal(fmtElapsed(281), '4:41');
  assert.equal(timelineEnemyOptionText({ name: "Eschan Il'aern", timed_fights: 40, skipped_null_ts: 29 }), "Eschan Il'aern (40 timed fights · 29 skipped)");
  assert.equal(timelineEnemyOptionText({ name: 'Grandgousier', timed_fights: 3, skipped_null_ts: 0 }), 'Grandgousier (3 timed fights)');
  assert.equal(dotHeatClass(0), 'bs-dot-0');
  assert.equal(dotHeatClass(20), 'bs-dot-1');
  assert.equal(dotHeatClass(50), 'bs-dot-2');
  assert.equal(dotHeatClass(72.8), 'bs-dot-3');
  assert.equal(dotHeatClass(100), 'bs-dot-4');
  assert.equal(dotLabel({ family: 'Dia', tiers: ['Dia III'] }), 'Dia (Dia III)');
  assert.equal(dotLabel({ family: 'Burn', tiers: ['Burn'] }), 'Burn');
  assert.equal(buildQuery({ enemy: 'Omega', min_dur: 15 }), '?enemy=Omega&min_dur=15');
  const g = timelineGeometry({ buckets: [{ party_total: 1200, enemy: 300, active_fights: 4 }, { party_total: 600, enemy: 100, active_fights: 2 }] }, 960, 330, { left: 108, right: 48, top: 22, bottom: 30 });
  assert.equal(g.n, 2);
  assert.ok(g.partyTop >= 1200 && g.enemyTop >= 300);
  const cEmpty = q1TimelineConclusion({ empty: true, reason: 'no_timestamps', enemy: 'Bathyal Gigas', summary: { skipped_null_ts: 5 } });
  assert.match(cEmpty.headline, /Bathyal Gigas has no timestamped fights/);
  assert.match(cEmpty.lines[0], /5 fights skipped/);
  const r = formatBinReadout({ t_start: 15, t_end: 20, active_fights: 10, party_total: 1500, physical: 900, magical: 400, addl: 100, sc: 100, enemy: 200, mb_count: 1, mb_avg: 400, mb: [{ actor: 'Scratcht', ability: 'Blizzard IV', value: 400, t: 17 }], sc_count: 0, sc_events: [] });
  assert.match(r, /0:15–0:20 \(average across 10 of 10 fights\).*MB \(1, avg 400\): Scratcht Blizzard IV 400 @0:17/);
});

test("v1.4.0 timelineTickIndexes preserves 0:20 on 5s bins and keeps uniform strides", () => {
  // 0:00..0:45 (10 buckets of 5s) -> index 4 is 0:20, must NOT be skipped
  const t10 = timelineTickIndexes(10, 12);
  assert.deepEqual(t10, [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]);
  assert.ok(t10.includes(4), "0:20 bucket (index 4) must be included");
  // 15s, 20s, 30s bin counts > 12 -> strictly uniform stride
  for (const n of [16, 20, 25, 30]) {
    const idxs = timelineTickIndexes(n, 12);
    assert.ok(idxs.length <= 12 && idxs[0] === 0);
    const step = idxs[1] - idxs[0];
    for (let i = 1; i < idxs.length; i++) assert.equal(idxs[i] - idxs[i - 1], step);
  }
});

test("v1.4.0 q2EnemySummary is descriptive, never recommends, and reports skipped untimestamped fights", () => {
  const one = q2EnemySummary({
    enemy: "Eschan Il'aern",
    metric: "seconds per kill",
    skipped_no_ts: 29,
    lineups: [{ trusts: ["Valaineral", "Apururu (UC)"], fights: 32, kills: 32, median_secs_per_kill: 35, secs_per_kill: 32.7, taken_per_kill: 1200, deaths: 0 }],
  });
  assert.equal(one.heading, "Lineup results vs. Eschan Il'aern");
  assert.match(one.headline, /Only 1 lineup recorded against this enemy/);
  assert.ok(one.lines.some((l) => l.includes("29 fights without timestamps skipped")));
  assert.equal(/works best|would have been/i.test(one.headline), false);

  const two = q2EnemySummary({
    enemy: "Eschan Il'aern",
    metric: "seconds per kill",
    skipped_no_ts: 0,
    lineups: [
      { trusts: ["Valaineral", "Zeid II"], fights: 10, kills: 10, median_secs_per_kill: 28, secs_per_kill: 29, taken_per_kill: 900, deaths: 0 },
      { trusts: ["Mnejing", "Cherukiki"], fights: 8, kills: 8, median_secs_per_kill: 36, secs_per_kill: 37, taken_per_kill: 1100, deaths: 1 },
    ],
  });
  assert.match(two.headline, /In your logs, Valaineral and Zeid II had a median kill time 8s faster than Mnejing and Cherukiki across 18 fights/);
  assert.equal(/works best|would have been/i.test(two.headline), false);
});

test("v1.5.1: bin readout says 'average across n of N fights' with the included fight total", () => {
  const b = { t_start: 70, t_end: 75, active_fights: 3, party_total: 900, physical: 900, magical: 0, addl: 0, sc: 0, enemy: 100, mb_count: 0, mb: [], sc_count: 0, sc_events: [] };
  assert.ok(formatBinReadout(b, 5).startsWith("1:10–1:15 (average across 3 of 5 fights)"));
  assert.ok(formatBinReadout({ ...b, active_fights: 1 }, 1).startsWith("1:10–1:15 (average across 1 of 1 fight)"));
  const c = q1TimelineConclusion({ enemy: "Harpimaira", step: 5, summary: { included_fights: 5 }, buckets: [{ ...b, t_start: 0, t_end: 5 }] });
  assert.match(c.headline, /average party damage per fight/);
  assert.doesNotMatch(c.headline, /active fight/);
});
