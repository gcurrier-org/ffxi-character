#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
import json,re,datetime,sys
sys.path.insert(0,'/workspace/ffxi-site/tools/lineups')
OUT='/workspace/ffxi/lineup-work/out'; REF='/workspace/ffxi-site/site/web/ref'
NOW=datetime.datetime.now().astimezone().isoformat(timespec='seconds')
spells=json.load(open(REF+'/spells.json')); jobs=json.load(open(REF+'/enums.json'))['records']['jobs']
jja=json.load(open('/workspace/ffxi/lineup-work/job_ja.json'))
NEEDS={
 'healing':{'full':['cure_tier_5','cure_tier_6','curaga'],'partial':['cure_tier_3','cure_tier_4','waltz_heal'],'def':'HP recovery for the party'},
 'tank':{'full':['enmity_tools+tank_defensive','enmity_tools+shadows','tank_defensive+shadows'],'partial':[],'def':'Holding enmity and mitigating damage (for trusts: role Tank plus enmity tools)'},
 'haste_supply':{'full':['haste_ii','song_march','haste'],'partial':['aoe_haste_buff'],'def':'Party haste'},
 'refresh_supply':{'full':['refresh_ii','refresh','song_ballad','roll_evoker'],'partial':['mp_give'],'def':'MP recovery for MP users'},
 'status_removal':{'full':['na_spells','erase'],'partial':['cursna'],'def':'Removing status ailments'},
 'dispel':{'full':['dispel'],'partial':['dispel_ws'],'def':'Removing enemy buffs'},
 'enfeebles':{'full':['slow','paralyze','distract','frazzle','addle','dia','song_elegy'],'partial':['step_debuff','silence','gravity','blind'],'def':'Enemy debuffs'},
 'acc_att_buffs':{'full':['song_madrigal','song_minuet','roll_chaos','roll_hunter','roll_fighter','indi_precision'],'partial':['song_prelude'],'def':'Accuracy/attack party buffs'},
 'sc_support':{'full':['sc_partner'],'partial':['sc_ws'],'def':'Weapon-skill partners for skillchains'},
 'mb_damage':{'full':['magic_burst'],'partial':['nuke'],'def':'Magic damage that can burst skillchains'},
 'raise':{'full':['raise'],'partial':[],'def':'Raising KO\'d members'},
}
SPELLTAG=[(r'^Haste$','haste'),(r'^Haste II$','haste_ii'),(r'^Flurry( II)?$','flurry'),(r'^Refresh$','refresh'),(r'^Refresh (II|III)$','refresh_ii'),
 (r'^Phalanx$','phalanx'),(r'^Phalanx II$','phalanx_ii'),(r'^Protect(ra)?( |$)','protect'),(r'^Shell(ra)?( |$)','shell'),(r'^Bar(fir|blizz|aer|ston|thund|wat)(a|ra)$','barspell'),
 (r'^Regen( |$)','regen'),(r'^Erase$','erase'),(r'^(Poisona|Paralyna|Blindna|Silena|Stona|Viruna)$','na_spells'),(r'^Cursna$','cursna'),(r'^Raise( II| III)?$','raise'),
 (r'^Curaga','curaga'),(r'^Dispel$','dispel'),(r'^Distract','distract'),(r'^Frazzle','frazzle'),(r'^Slow( II)?$','slow'),(r'^Paralyze( II)?$','paralyze'),(r'^Addle','addle'),
 (r'^Dia( II| III)?$','dia'),(r'^Silence$','silence'),(r'^Gravity','gravity'),(r'^Blind( II)?$','blind'),(r'^(Sleep|Sleepga|Repose)','sleep'),(r'^Bind$','bind'),(r'^Stun$','stun'),
 (r'^(Flash|Foil)$','enmity_tools'),(r'^Utsusemi','shadows'),(r'^(Fire|Blizzard|Aero|Stone|Thunder|Water)( II| III| IV| V| VI)?$','nuke'),(r'^(Fir|Blizz|Aer|Ston|Thund|Wat)a(ga|ja)','nuke_aoe'),
 (r'^Banish','banish'),(r'Madrigal$','song_madrigal'),(r'^(Advancing|Victory|Honor) March$','song_march'),(r'^Valor Minuet','song_minuet'),(r"^Mage's Ballad",'song_ballad'),
 (r"^Army's Paeon",'song_paeon'),(r"^Knight's Minne",'song_minne'),(r'Prelude$','song_prelude'),(r'Scherzo$','song_scherzo'),(r'Elegy$','song_elegy'),
 (r'^Indi-Regen$','indi_regen'),(r'^Indi-Precision$','indi_precision'),(r'^Indi-Acumen$','indi_acumen')]
JATAG={'Provoke':'enmity_tools','Animated Flourish':'enmity_tools','Foil':'enmity_tools','Sentinel':'tank_defensive','Rampart':'tank_defensive','Palisade':'tank_defensive','Vallation':'tank_defensive','Valiance':'tank_defensive','Yonin':'tank_defensive',
 'Curing Waltz':'waltz_heal','Divine Waltz':'waltz_heal','Box Step':'step_debuff','Quickstep':'step_debuff','Chaos Roll':'roll_chaos',"Fighter's Roll":'roll_fighter',"Hunter's Roll":'roll_hunter',"Evoker's Roll":'roll_evoker',"Corsair's Roll":'roll_corsair',
 'Treasure Hunter':'treasure_hunter','Devotion':'mp_give','Haste Samba':'aoe_haste_buff'}
ROMAN={'I':1,'II':2,'III':3,'IV':4,'V':5,'VI':6}
ARCH={ # community-practice role archetype (labelled as such)
 'WAR':'melee','MNK':'melee','WHM':'healer','BLM':'nuker','RDM':'hybrid_support','THF':'melee','PLD':'tank','DRK':'melee','BST':'pet_melee','BRD':'support','RNG':'ranged','SAM':'melee',
 'NIN':'tank_or_melee','DRG':'melee','SMN':'pet_caster','BLU':'melee_caster','COR':'support_ranged','PUP':'pet_melee','DNC':'melee_support','SCH':'caster_support','GEO':'support_caster','RUN':'tank'}
profiles=[]
for jid,j in jobs.items():
    if jid in ('0',) or j['abbr'] not in ARCH: continue
    ab=j['abbr']; tags={}; mpcount=0; curemax=0
    for s in spells['records']:
        lv=s.get('levels',{}).get(jid)
        if lv is None: continue
        gift = lv>99
        nm=s['en']
        if not gift and (s.get('mp_cost') or 0)>0: mpcount+=1
        m=re.match(r'^Cure( (II|III|IV|V|VI))?$',nm)
        if m: curemax=max(curemax,ROMAN[m.group(2)] if m.group(2) else 1)
        for pat,tg in SPELLTAG:
            if re.search(pat,nm):
                e=tags.setdefault(tg,{'via':[],'basis':'res-spells'}); 
                if len(e['via'])<4: e['via'].append(f'{nm} (Lv{lv})' if not gift else f'{nm} (job-point gift {lv})')
    if curemax: tags['cure_tier_%d'%curemax]={'via':['Cure %s'%[k for k,v in ROMAN.items() if v==curemax][0] if curemax>1 else 'Cure'],'basis':'res-spells'}
    for ja in jja.get(ab,{}).get('has',[]):
        if ja in JATAG: tags.setdefault(JATAG[ja],{'via':[],'basis':'bg-wiki job page'})['via'].append(ja)
    if ab=='COR' and 'Quick Draw' in jja['COR']['has']:
        tags.setdefault('rolls',{'via':['Phantom Roll'],'basis':'bg-wiki job page'})
    have=set(tags)
    JOBNEEDS={k:dict(v) for k,v in NEEDS.items()}
    JOBNEEDS['mb_damage']={'full':['nuke','magic_burst'],'partial':[]}  # a player nuker can burst any skillchain
    cov={};gaps=[]
    for need,d in JOBNEEDS.items():
        def ok(lst): return [x for x in lst if all(p in have for p in x.split('+'))]
        f=ok(d['full']); p=ok(d['partial'])
        if f: cov[need]={'level':'full','by':f}
        elif p: cov[need]={'level':'partial','by':p}
        else: gaps.append(need)
    mp_user = mpcount>=10
    if not mp_user: 
        cov.pop('refresh_supply',None); gaps=[g for g in gaps if g!='refresh_supply']
    page=jja.get(ab,{}).get('title',j['en'])
    flags=[]
    if ab=='RUN' and 'refresh_supply' in cov:
        cov['refresh_supply']['confirmed']=False; cov['refresh_supply']['note']='RUN learns Refresh (res spells); whether it can target others was not confirmed. Treat as self-only until verified.'
        flags.append('RUN Refresh target scope unconfirmed')
    if ab in ('BLU','SMN','PUP','BST'):
        flags.append({'BLU':'Blue Magic coverage depends on set spells; not modeled.','SMN':'Blood Pact (avatar) support not modeled.','PUP':'Automaton abilities not modeled.','BST':'Pet abilities not modeled.'}[ab])
    profiles.append({'job':ab,'name':j['en'],'archetype':{'value':ARCH[ab],'basis':'community_practice'},
        'mp_user':{'value':mp_user,'basis':'derived: %d MP-cost spells learnable by Lv99 (res spells)'%mpcount},
        'covers':cov,'gaps':gaps,'partial':[k for k,v in cov.items() if v['level']=='partial'],
        'ability_tags':dict(sorted(tags.items())),'unconfirmed_or_unmodeled':flags,
        'sources':[{'wiki':'windower-res','ref':'Windower4/res/spells.lua via site/web/ref/spells.json (job learn levels)'},
                   {'wiki':'bg-wiki','url':'https://www.bg-wiki.com/ffxi/'+page.replace(' ','_'),'revid':jja.get(ab,{}).get('revid'),'used_for':'job abilities/traits presence'}]})
doc={'schema':'ffxi-ref/1','dataset':'lineup-job-profiles','generatedAt':NOW,'generator':{'tool':'tools/lineups/build_jobs.py','version':'1.0'},
 'note':'What each main job (Lv99) brings itself and the gaps trusts should fill. Spell tags come from job learn levels (levels >99 are job-point gifts, marked). Job-ability tags are checked against the BG-Wiki job page. Archetype is common practice, not game data. Support jobs are not modeled.',
 'needs':NEEDS,'jobs':profiles}
json.dump(doc,open(OUT+'/job_profiles.json','w'),indent=1,ensure_ascii=False)
for p in profiles: print(p['job'],p['mp_user']['value'],'COV',{k:v['level'][0] for k,v in p['covers'].items()},'GAPS',p['gaps'])
