#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Runs the validation cases from validation.md and checks constraints + expected top lineups."""
import json,os,sys
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import reference_scorer as R
# Expected tops for WAR + geas_fete and BLM + capacity_camp were updated on 2026-11-30 for the approved scoring changes
# (per-target Refresh reach, AoE fragility, tank innate damage reduction, AoE pull risk); see docs/scoring_spec.md.
CASES=[
 ('RDM','ambuscade_normal',[],{'Amchuchu','Karaha-Baruha','Star Sibyl','Ulmia','Prishe II'}),
 ('WAR','geas_fete',[],{'Mnejing','Karaha-Baruha','Arciela II','Joachim','Ovjang'}),
 ('BLM','capacity_camp',[],{'Mnejing','Karaha-Baruha','Arciela II','Nashmeira','Ovjang'}),
 ('PLD','unity_wanted',[],{'Koru-Moru','Karaha-Baruha','Joachim','Star Sibyl','Shantotto II'}),
 ('RDM','ambuscade_normal',['Apururu (UC)'],None),
 ('RDM','odyssey_gaol',[],None),
]
# The expected tops were written for the 77 trusts of the Trust Guide (the learned set the spec was built on), so the
# cases keep that pool now that trust_features.json covers every Trust spell: the trust_notes.json records that are not
# basis "source-text". The ids are stored with each case in validation_results.json (the JS test uses the same pool).
HERE=os.path.dirname(os.path.abspath(__file__))
_notes=json.load(open(os.path.join(HERE,'..','trust_notes.json'),encoding='utf-8'))['records']
POOL=sorted(r['id'] for r in _notes if r.get('basis')!='source-text')
learned={r['name'] for r in R.TF['records'] if r['id'] in POOL}
out=[];ok=True
for job,sid,exc,exp in CASES:
    c=R.Ctx(job,sid,exc,learned=set(POOL)); res=c.search(); checks=[]
    for i,lu in enumerate(res):
        names=[p['trust'] for p in lu['picks']]; recs=[c.byname[n] for n in names]
        checks.append(('5 trusts',len(names)==5))
        checks.append(('unique characters',len({r['character_id'] for r in recs})==5))
        checks.append(('<=1 UC',sum(r['unity_concord'] for r in recs)<=1))
        if learned: checks.append(('learned only',all(n in learned for n in names)))
        req=[sl for sl in c.slots if sl.get('required')]
        checks.append(('required slots filled',all(any(p['slot']==sl['role'] and c.byname[p['trust']]['role'] in sl['accept_roles'] and (not sl['require_any_tags'] or any(t in c.byname[p['trust']]['tags'] for t in sl['require_any_tags'])) for p in lu['picks']) for sl in req)))
        if c.sit.get('constraints',{}).get('ban_unity_concord'): checks.append(('no UC (Gaol)',not any(r['unity_concord'] for r in recs)))
        for n in exc: checks.append(('excluded honoured',n not in names))
        for j in range(i): checks.append(('differs by >=2 from #%d'%(j+1),len(set(names)-{p['trust'] for p in res[j]['picks']})>=2))
    match=None if exp is None else ({p['trust'] for p in res[0]['picks']}==exp)
    allok=all(v for _,v in checks) and (match is not False)
    ok&=allok
    out.append({'job':job,'situation':sid,'exclude':exc,'learned':POOL,'expected_top':sorted(exp) if exp else None,'top_matches_expected':match,'checks_passed':all(v for _,v in checks),'failed_checks':[k for k,v in checks if not v],'lineups':res})
json.dump(out,open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'validation_results.json'),'w'),indent=1)
for o in out: print(o['job'],o['situation'],'exclude=%s'%o['exclude'],'match=%s'%o['top_matches_expected'],'checks=%s'%o['checks_passed'],o['failed_checks'])
print('ALL OK' if ok else 'FAILURES')
