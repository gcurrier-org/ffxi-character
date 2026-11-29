# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import json
R=json.load(open('validation_results.json'))
WHY={
('RDM','ambuscade_normal'):"RDM covers Haste II, Refresh II, Dispel, enfeebles and Raise itself, so trusts that only add those lose value (redundancy and no gap credit). The open gaps are tank, status removal, acc/att buffs and skillchain partners. Amchuchu fills the tank slot (enmity tools, defensive JAs, sc_partner). Karaha-Baruha is the dedicated healer (Cure VI, -na, Erase) and has a sourced synergy with Star Sibyl (+2 MP/tick refresh and stronger WS, BG/FFXIclopedia). Ulmia covers March/Madrigal (acc/att gap) and has a sourced job reaction: Ballad for an RDM main under 75% MP. Prishe II brings Curaga (Karaha has no Curaga) and has a sourced link with Ulmia (cures Ulmia). The Apururu (UC) lineup (#2) has more trait points but fewer synergy points (2.1 vs 6.75), so it ends 3.4 lower.",
('WAR','geas_fete'):"WAR has Provoke but no defensive tank kit, healing, haste or refresh, so almost every need is a gap (gap_coverage 51). Apururu (UC) is the best single healer (Curaga + Cure VI + -na + Haste). Koru-Moru adds Haste II/Refresh II/Dispel and Haste II is documented for a WAR main (job synergy). Joachim covers March, enfeebles (Elegy) and acc/att. Shantotto II adds burst damage on chains (community-practice tag synergy). Amchuchu is the tank: the magic_tank rule costs 1.5 here, but her sc_partner/magic_burst tags still put her ahead. Lineup #2 (Curilla + Karaha-Baruha) is only 0.13 behind.",
('BLM','capacity_camp'):"BLM covers nukes/MB but not tank, healing, haste or refresh. Camps weight skillchains (sc_support 2) and burst damage. Gessho (tank, sc_partner, Darkness-property WS) beats Amchuchu because the magic_tank rule is -1.5 in physical-leaning camps. Apururu (UC) + Ajido-Marujido is a sourced pair (+25% cure potency for Apururu). Ulmia gives Ballad to a BLM main (sourced job reaction), March and Minuet. Shantotto II plus the two sc_partner trusts triggers the burst-on-chain bonus.",
('PLD','unity_wanted'):"PLD tanks, so the tank slot becomes flex and a trust tank would cost 8 (extra tank). Koru-Moru has two sourced job reactions for a PLD main (Haste II and Refresh II). Karaha-Baruha heals and pairs with Star Sibyl (sourced). Joachim covers March, -na and enfeebles. Shantotto II adds magic damage. #1 and #2 tie at 120.10; the tie is broken by sorted names.",
}
L=['# Lineup generator validation','','Run: `python3 validate.py` (in `ref/lineups/`). It runs the reference scorer for each case, checks the hard constraints on all 3 lineups, and compares the top lineup to the expected set. Full output, including the one-line reason per pick, is in `validation_results.json`.','',
'The expected top lineups come from applying `docs/scoring_spec.md` to the data (component totals shown). They are what the weights imply, not a claim about what is best in practice.','',
'Checks per lineup: 5 trusts, unique `character_id`, at most 1 UC, learned only, required slots filled, at least 2 trusts different from earlier picks, exclusions honoured, and no UC in Sheol Gaol.','']
for o in R:
    L.append('## %s + `%s`%s'%(o['job'],o['situation'],(' (exclude: %s)'%', '.join(o['exclude'])) if o['exclude'] else ''))
    if o['expected_top']: L.append('Expected top: %s. **Scorer matches: %s.** Constraint checks: %s.'%(', '.join(o['expected_top']),'yes' if o['top_matches_expected'] else 'NO','pass' if o['checks_passed'] else 'FAIL: '+', '.join(o['failed_checks'])))
    else: L.append('Extra check (no fixed expectation). Constraint checks: %s.'%('pass' if o['checks_passed'] else 'FAIL'))
    w=WHY.get((o['job'],o['situation']))
    if w and not o['exclude']: L.append(''); L.append('Why: '+w)
    if o['situation']=='odyssey_gaol': L.append(''); L.append('Sheol Gaol bans Unity Concord trusts (BG-Wiki), so Apururu (UC) is absent from all three lineups.')
    if o['exclude']: L.append(''); L.append('Exclusion test: Apururu (UC) is removed (UC trusts can lapse) and Nashmeira II takes the Curaga healer role in #2/#3.')
    L.append('')
    for i,l in enumerate(o['lineups'],1):
        L.append('**#%d score %.2f** %s'%(i,l['score'],json.dumps(l['parts'])))
        L.append(''); L.append('| Trust | Slot | Reason |'); L.append('|---|---|---|')
        for p in l['picks']: L.append('| %s | %s | %s |'%(p['trust'],p['slot'],p['reason']))
        L.append('')
L.append('## Notes')
L.append('- The search is heuristic. A lineup with a higher score could exist outside the candidate set. Deterministic output was checked with two PYTHONHASHSEED values.')
L.append('- Reasons use raw tag ids; the UI should map them with `tags.json`.')
open('validation.md','w').write('\n'.join(L)+'\n')
