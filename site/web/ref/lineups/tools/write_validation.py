# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import json
R=json.load(open('validation_results.json'))
WHY={
('RDM','ambuscade_normal'):"RDM covers Haste II, Refresh II, Dispel, enfeebles and Raise itself, so trusts that only add those lose value (redundancy and no gap credit). Its own Refresh (BG-Wiki: Red Mage learns Refresh at 41) covers its MP, so Refresh aimed at the player earns nothing; Refresh credit comes only from the MP-using trusts a refresher reaches. The open gaps are tank, status removal, acc/att buffs and skillchain partners. Amchuchu fills the tank slot (enmity tools, defensive JAs, sc_partner). Karaha-Baruha is the dedicated healer (Cure VI, -na, Erase) and has a sourced synergy with Star Sibyl (+2 MP/tick refresh and stronger WS, BG/FFXIclopedia); her documented low HP costs 0.5 at medium AoE. Ulmia covers March/Madrigal (acc/att gap) and has a sourced job reaction: Ballad for an RDM main (the wikis say under 75% MP; observed in play at about 50%). Prishe II brings Curaga (Karaha has no Curaga) and has a sourced link with Ulmia (cures Ulmia).",
('WAR','geas_fete'):"WAR has Provoke but no defensive tank kit, healing, haste or refresh, so almost every need is a gap (gap_coverage 51.12). WAR uses no MP, so Refresh only counts for the MP-using trusts each refresher reaches. Mnejing tanks: her documented -37.5% damage taken is worth +3.75 at high physical damage. Karaha-Baruha heals (Cure VI, sc_partner) at a 1.0 penalty for her documented low HP under high AoE. Arciela II brings Haste II, Refresh II and Dispel; Joachim covers March and -na. Lineup #2 (Amchuchu + Apururu (UC)) is 1.37 behind.",
('BLM','capacity_camp'):"BLM covers nukes/MB but not tank, healing, haste or refresh, and it learns no Refresh (BG-Wiki), so Refresh for the player is a full gap. Arciela II gives Refresh II to a BLM main (BG-Wiki job list) and to the MP-using trusts. Mnejing tanks (innate -37.5% damage taken, +1.88 at medium physical damage) and has a sourced pair with Nashmeira, who also pairs with Ovjang (sourced). Karaha-Baruha heals and is a skillchain partner. Lineup #2 swaps Arciela II and Ovjang for Koru-Moru and Shantotto II (0.65 behind).",
('PLD','unity_wanted'):"PLD tanks, so the tank slot becomes flex and a trust tank would cost 8 (extra tank). PLD learns no Refresh (BG-Wiki), so Koru-Moru's Refresh II for a PLD main (sourced job reaction) still counts. Karaha-Baruha heals and pairs with Star Sibyl (sourced). Joachim covers March, -na and enfeebles. Shantotto II adds magic damage at a 1.0 penalty for her documented AoE fragility.",
}
L=['# Lineup generator validation','','Run: `python3 validate.py` (in `ref/lineups/`). It runs the reference scorer for each case, checks the hard constraints on all 3 lineups, and compares the top lineup to the expected set. Full output, including the one-line reason per pick, is in `validation_results.json`.','',
'The expected top lineups come from applying `docs/scoring_spec.md` to the data (component totals shown). They are what the weights imply, not a claim about what is best in practice.','',
'Checks per lineup: 5 trusts, unique `character_id`, at most 1 UC, learned only, required slots filled, at least 2 trusts different from earlier picks, exclusions honoured, and no UC in Sheol Gaol.','','Pool: the 77 trusts of the Trust Guide, the learned set these expectations were written for (their ids are stored as `learned` in `validation_results.json`). `trust_features.json` itself covers every Trust spell.','']
for o in R:
    L.append('## %s + `%s`%s'%(o['job'],o['situation'],(' (exclude: %s)'%', '.join(o['exclude'])) if o['exclude'] else ''))
    if o['expected_top']: L.append('Expected top: %s. **Scorer matches: %s.** Constraint checks: %s.'%(', '.join(o['expected_top']),'yes' if o['top_matches_expected'] else 'NO','pass' if o['checks_passed'] else 'FAIL: '+', '.join(o['failed_checks'])))
    else: L.append('Extra check (no fixed expectation). Constraint checks: %s.'%('pass' if o['checks_passed'] else 'FAIL'))
    w=WHY.get((o['job'],o['situation']))
    if w and not o['exclude']: L.append(''); L.append('Why: '+w)
    if o['situation']=='odyssey_gaol': L.append(''); L.append('Sheol Gaol bans Unity Concord trusts (BG-Wiki), so Apururu (UC) is absent from all three lineups.')
    if o['exclude']: L.append(''); L.append('Exclusion test: Apururu (UC) is removed (UC trusts can lapse) and Nashmeira II takes the Curaga healer role in #3.')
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
