#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Reference lineup scorer for the Trusts > Lineups tab.
Reads situations.json, trust_features.json, job_profiles.json, synergy_pairs.json, scoring_weights.json and scoring_factors.json
(all in this folder) and prints the top 3 lineups for a job + situation.
Effective weights = scoring_weights.json defaults overlaid with weights.json (what the Scoring page saved), or with the file
named in $LINEUP_WEIGHTS; either file uses the {"weights": {...}} layout. Keys missing from it keep their defaults.
Usage: [LINEUP_WEIGHTS=file] python3 reference_scorer.py JOB SITUATION_ID [--exclude "Name,Name"] [--mode standard|mass|linking]
       [--status path/to/status.json] [--trusts path/to/trusts.json] [--json]
       python3 reference_scorer.py --batch cases.json   (parity tests: JSON list of cases in, JSON list of results out)
--status reads the character's main/support job levels (CharacterInfo status.json); --trusts limits the pool to the learned trusts.
This is the reference for the site's JS implementation (web/js/lib/lineups.js); it is not game data."""
import json,os,sys,itertools,argparse
D=os.path.dirname(os.path.abspath(__file__))
L=lambda f: json.load(open(os.path.join(D,f),encoding='utf-8'))
SIT=L('situations.json'); TF=L('trust_features.json'); JP=L('job_profiles.json'); SY=L('synergy_pairs.json'); WD=L('scoring_weights.json'); F=L('scoring_factors.json')
NEEDS=JP['needs']

def load_weights(path=None):
    """Defaults overlaid with weights.json (or $LINEUP_WEIGHTS / `path`), like the site does."""
    w=dict(WD['weights'])
    wf=path or os.environ.get('LINEUP_WEIGHTS') or (os.path.join(D,'weights.json') if os.path.exists(os.path.join(D,'weights.json')) else None)
    if wf:
        with open(wf,encoding='utf-8') as f: w.update(json.load(f)['weights'])
    return w
W=load_weights()

def fmt(x):
    """Number as text, the same in JS (String(round2(x)))."""
    return '%g'%round(x,2)
def player_from_status(st,job):
    """Main/support job levels for `job` from a CharacterInfo status.json (same rules as playerFromStatus in lineups.js).
    Main level: jobLevels[job] by abbr (or id); else mainJob.level when `job` is the current main job; else unknown (None, basis
    'unknown': the Lv99 job profile is assumed and labelled). Level 0 = not unlocked. Support job: the current subJob (none when it is
    `job`); captured level as is for the current main job, else capped at floor(level/2) (BG-Wiki Support_Job) from the support job's
    own jobLevels entry or the captured level; with the main level unknown, the captured level as is ('captured_uncapped'); a job at
    level 0 has no support job."""
    st=st if isinstance(st,dict) else {}
    main=st.get('mainJob') if isinstance(st.get('mainJob'),dict) else {}
    sub=st.get('subJob') if isinstance(st.get('subJob'),dict) else None
    ids=((F.get('job_levels') or {}).get('job_ids') or {}).get('ids') or {}
    num=lambda x: isinstance(x,(int,float)) and not isinstance(x,bool)
    def abbr_of(e): return (e.get('abbr') if isinstance(e.get('abbr'),str) and e.get('abbr') else None) or ids.get(str(e.get('id')))
    levels={}
    for e in (st.get('jobLevels') if isinstance(st.get('jobLevels'),list) else []):
        if not isinstance(e,dict) or not num(e.get('level')): continue
        ab=abbr_of(e)
        if ab and ab not in levels: levels[ab]=e['level']
    is_main=abbr_of(main)==job
    ml,basis=None,'unknown'
    if job in levels: ml,basis=levels[job],'jobLevels'
    elif is_main and num(main.get('level')): ml,basis=main['level'],'main'
    sa=abbr_of(sub) if sub else None
    sb=None
    if sa and sa!=job:
        if is_main and num(sub.get('level')): sb={'job':sa,'level':sub['level'],'basis':'captured','own_level':levels.get(sa)}
        elif not is_main:
            own=levels[sa] if sa in levels else (sub['level'] if num(sub.get('level')) else None)
            if own is not None:
                if ml is not None and ml>0: sb={'job':sa,'level':min(own,ml//2),'basis':'capped','own_level':own}
                elif ml is None and num(sub.get('level')): sb={'job':sa,'level':sub['level'],'basis':'captured_uncapped','own_level':own}
    return {'main_level':ml,'basis':basis,'unlocked':None if ml is None else ml>0,'sub':sb}
def refresh_learn_level(job):
    """Lowest confirmed level at which `job` learns Refresh / Refresh II / Refresh III (BG-Wiki), or None."""
    lv=[e['level'] for sp in F['refresh_learn_levels']['spells'].values() for j,e in sp['jobs'].items()
        if j==job and e.get('confirmed') and isinstance(e.get('level'),(int,float))]
    return min(lv) if lv else None

def has(tags,expr): return all(p in tags for p in expr.split('+'))
def trust_need_level(t,need,W=W):
    tags=t['tags']
    if need=='tank':
        if t['role']!='Tank' or 'enmity_tools' not in tags: return 0
        return 1.0
    d=NEEDS[need]
    if any(has(tags,e) for e in d['full']): return 1.0
    if any(has(tags,e) for e in d['partial']): return W['partial_provider_factor']
    return 0
def slot_ok(t,slot):
    role_ok = t['role'] in slot['accept_roles']
    tag_ok = (not slot['require_any_tags']) or any(x in t['tags'] for x in slot['require_any_tags'])
    return role_ok,tag_ok

def category_of(role):
    """Positional category (tank / healer / support / damage) of a trust role, from scoring_weights.json > positional_categories."""
    for k,v in WD['positional_categories'].items():
        if isinstance(v,list) and role in v: return k
    return None

class Ctx:
    def __init__(s,job,sid,exclude=(),player=None,mode=None,learned=None,weights=None):
        """player: {'main_level': n|None, 'sub': {'job','level'}|None} (player_from_status); None = no character data.
        mode: a key of scoring_weights.json > farming_modes.modes (default: farming_modes.default).
        learned: trust ids or names the character knows (None = all). weights: overrides on top of the effective weights."""
        s.W={**W,**(weights or {})}
        s.job=next(j for j in JP['jobs'] if j['job']==job)
        s.sit=next(x for x in SIT['situations'] if x['id']==sid)
        s.slots=[dict(x) for x in s.sit['party_template'] if x['role']!='player']
        # player tanks/heals for themselves -> that slot becomes optional (documented in spec)
        cov=s.job['covers']
        FLEX_ROLES=['Healer','Support','Special','Melee Fighter','Ranged Fighter','Offensive Caster']
        for sl in s.slots:
            if sl['role']=='tank' and cov.get('tank',{}).get('level')=='full':
                sl.update(role='flex (player tanks)',required=False,accept_roles=FLEX_ROLES,require_any_tags=[])
            elif sl['role']=='healer' and cov.get('healing',{}).get('level')=='full':
                sl.update(role='flex (player heals)',required=False,accept_roles=FLEX_ROLES,require_any_tags=[])
        ban_uc=s.sit.get('constraints',{}).get('ban_unity_concord',False)
        recs=[t for t in TF['records'] if learned is None or t['id'] in learned or t['name'] in learned]
        s.pool=[t for t in sorted(recs,key=lambda r:r['name']) if t['name'] not in exclude and not (ban_uc and t['unity_concord'])]
        s.byname={t['name']:t for t in recs}
        s.jobtags=set(s.job['ability_tags'])
        s.player=player
        # farming mode: changes the AoE pull-risk level, open-field situations only
        FM=WD['farming_modes']; lv=F['aoe_pull']['pull_risk']['levels']
        s.mode=mode if mode in FM['modes'] else FM['default']
        s.open_field=s.sit['id'] in lv
        base=lv.get(s.sit['id'],0); m=FM['modes'][s.mode].get('pull_risk_level')
        s.pull_risk=base if (m is None or not s.open_field) else m
        # the player's own Refresh: main job (full credit) before support job (refresh_subjob_factor), by BG-Wiki learn levels
        s.mp_user=s.job['mp_user']['value']
        rc=cov.get('refresh_supply')
        s.refresh_spell_covered=bool(rc) and all(x in F['refresh_learn_levels']['job_tags'] for x in rc.get('by',[]))
        s.own_refresh,s.own_refresh_from=s._own_refresh()
        s.refresh_open=1-s.own_refresh   # share of the player's MP need left for trusts

    def _own_refresh(s):
        lv=refresh_learn_level(s.job['job'])
        pl=s.player
        if lv is not None:
            if pl is None or pl.get('main_level') is None:
                if s.refresh_spell_covered: return 1.0,'profile'
            elif pl['main_level']>=lv: return 1.0,'main'
        sub=(pl or {}).get('sub')
        if sub:
            sl=refresh_learn_level(sub['job'])
            if sl is not None and sub['level']>=sl: return s.W['refresh_subjob_factor'],'sub'
        return 0.0,None

    def _lvl(s,key,mapname):
        return F['level_maps'][mapname].get(s.sit['threat_profile'].get(key,{}).get('level','low'),0)
    def _rel(s,r): return {'always':1.0,'conditional':s.W['refresh_conditional_factor'],'emergency':s.W['refresh_emergency_factor']}.get(r,0)
    def reach_player(s,t):
        """How reliably trust t restores the player's MP (0 when the player's main job uses no MP)."""
        e=F['refresh_reach']['trusts'].get(t['name'])
        if not e or not s.mp_user: return 0
        js=e['player']['jobs']; sub=(s.player or {}).get('sub')
        if js=='any' or js=='mp_users' or s.job['job'] in js or (sub and sub['job'] in e['player'].get('subjobs',[])): return s._rel(e['player']['reliability'])
        return 0
    def reach_trust(s,t,u):
        e=F['refresh_reach']['trusts'].get(t['name'])
        if not e or t is u: return 0
        js=e['trusts']['jobs']
        if js=='mp_users' or u['mainJob'] in js: return s._rel(e['trusts']['reliability'])
        return 0
    def need_level(s,t,need):
        """A trust's level for a need; Refresh for the player uses the documented per-job reach."""
        if need=='refresh_supply' and s.mp_user: return s.reach_player(t)
        return trust_need_level(t,need,s.W)
    def gap_factor(s,need):
        """Share of the solo gap credit for `need`: refresh_supply is a gap for an MP job unless its own Refresh covers it."""
        if need=='refresh_supply' and s.mp_user and (need in s.job['gaps'] or s.refresh_spell_covered): return s.refresh_open
        return 1.0 if need in s.job['gaps'] else 0.0

    def score(s,lineup,assign=None,explain=False):
        """lineup: list of 5 trust dicts; assign: list mapping lineup idx -> slot idx (None = best perm)."""
        W=s.W; n=len(lineup)
        def cell(i,j):
            t=lineup[i]; sl=s.slots[j]; ro,to=slot_ok(t,sl); v=0
            if ro: v+=W['role_fit']
            if ro and to and sl['require_any_tags']: v+=W['slot_tag_match']
            if sl.get('required') and not (ro and to): v+=W['required_slot_missing']
            return v
        M=[[cell(i,j) for j in range(n)] for i in range(n)]
        if assign is None:
            assign=max(itertools.permutations(range(n)),key=lambda p:sum(M[i][p[i]] for i in range(n)))
        sc=0.0; why={t['name']:[] for t in lineup}; parts={}
        def addp(k,v): parts[k]=parts.get(k,0)+v
        # 1 role fit (best slot assignment)
        for i,t in enumerate(lineup):
            sl=s.slots[assign[i]]; ro,to=slot_ok(t,sl); v=M[i][assign[i]]
            sc+=v; addp('role_fit' if v>=0 else 'constraints',v)
            if ro: why[t['name']].append(sl['role']+' slot')
        # 2 situation traits (player job counts as a provider first)
        tw=s.sit['traits_that_matter']
        for tag,w in tw.items():
            provs=[t for t in lineup if tag in t['tags']]
            first = 0 if tag in s.jobtags else 1
            for k,t in enumerate(provs):
                v=w*(W['trait_first_provider'] if k<first else W['trait_extra_provider'])
                sc+=v; addp('traits',v)
                if k<first: why[t['name']].append(tag)
        # 3 job gap coverage (Refresh for the player: documented reach, minus what the player's own Refresh covers)
        nw=s.sit['need_weights']
        for need,w in nw.items():
            if w<=0: continue
            jl=s.job['covers'].get(need,{}).get('level')
            if need=='refresh_supply' and not s.mp_user and need not in s.job['covers']: jl='n/a'
            own=need=='refresh_supply' and s.mp_user
            if own and s.refresh_spell_covered: jl=None   # Refresh spells: covered by the level check below, not the Lv99 profile
            best=max([s.need_level(t,need) for t in lineup]+[0])
            if best<=0: continue
            prov=max(lineup,key=lambda t:s.need_level(t,need))
            k=s.refresh_open if own else 1.0
            if k<=0: v=0
            elif jl is None: v=W['gap_full']*w*best*k; why[prov['name']].append('covers '+need)
            elif jl=='partial': v=W['gap_partial_job']*w*best*k
            elif jl=='n/a': v=W['gap_partial_job']*w*best*0.5
            else: v=0
            sc+=v; addp('gap_coverage',v)
        # 4 redundancy
        for tag in WD['exclusive_buff_tags']:
            n=sum(1 for t in lineup if tag in t['tags'])+(1 if tag in s.jobtags else 0)
            if n>1: v=W['redundant_exclusive_buff']*(n-1); sc+=v; addp('redundancy',v)
        tanks=sum(1 for t in lineup if t['role']=='Tank')+(1 if s.job['covers'].get('tank',{}).get('level')=='full' else 0)
        if tanks>1: v=W['extra_tank']*(tanks-1); sc+=v; addp('redundancy',v)
        heal=sum(1 for t in lineup if t['role']=='Healer')
        if heal>2: v=W['extra_healer_beyond_2']*(heal-2); sc+=v; addp('redundancy',v)
        # 5 synergy (documented)
        names={t['name'] for t in lineup}
        mult={'sourced':W['synergy_sourced_multiplier'],'community_practice':W['synergy_community_multiplier']}
        for p in SY['pairs']:
            m=p['members']
            hit = all(x in names for x in m) if p.get('requires_all_members') or len(m)==2 else False
            if hit:
                v=W['synergy_base']*p['strength']*mult[p['basis']]; sc+=v; addp('synergy',v)
                for x in m: why[x].append('synergy: '+p['id'])
        for p in SY['tag_pairs']:
            if p['trust'] in names and any(any(tg in t['tags'] for tg in p['partner_tag_any']) for t in lineup if t['name']!=p['trust']):
                v=W['synergy_base']*p['strength']*mult[p['basis']]; sc+=v; addp('synergy',v)
                why[p['trust']].append(('anti-synergy: ' if v<0 else 'synergy: ')+p['id'])
        for p in SY['job_synergies']:
            if p['trust'] in names and s.job['job'] in p['jobs']:
                v=W['job_synergy_base']*p['strength']*mult[p['basis']]; sc+=v; addp('synergy',v); why[p['trust']].append('job synergy: '+p['id'])
        # 6 derived synergies: refresh reach to MP users, skillchain partners, burst on chains
        users=[t for t in lineup if t['role'] in WD['mp_user_trust_roles'] or (t['mainJob'] in WD['mp_user_trust_jobs'] and t['role']!='Melee Fighter')]
        cov=sum(max([s.reach_trust(r,u) for r in lineup]+[0]) for u in users)
        if s.mp_user: cov+=max([s.reach_player(r) for r in lineup]+[0])*s.refresh_open
        if cov>0:
            v=W['refresh_per_mp_user']*min(cov,W['refresh_mp_user_cap']); sc+=v; addp('synergy_derived',v)
            refreshers=[t for t in lineup if t['name'] in F['refresh_reach']['trusts']]
            if refreshers: why[refreshers[0]['name']].append('refresh coverage '+fmt(cov))
        scp=[t for t in lineup if 'sc_partner' in t['tags']]
        if len(scp)>=2:
            v=W['sc_pair_bonus']*nw.get('sc_support',0); sc+=v; addp('synergy_derived',v)
        if len(scp)>=2 and any('magic_burst' in t['tags'] for t in lineup):
            v=W['mb_with_chain_bonus']*max(nw.get('mb_damage',0),0.5); sc+=v; addp('synergy_derived',v)
        # 7 survivability and pull risk (scoring_factors.json)
        al=s._lvl('aoe','AOE_LEVEL')
        for t in lineup:
            e=F['aoe_fragility']['trusts'].get(t['name'])
            if e and al: v=W['fragile_aoe']*e['strength']*al; sc+=v; addp('survivability',v); why[t['name']].append('AoE-fragile (documented)')
        pl=s._lvl('physical_damage','PHYS_LEVEL')
        for i,t in enumerate(lineup):
            e=F['innate_dt']['trusts'].get(t['name'])
            if e and pl and s.slots[assign[i]]['role']=='tank': v=W['tank_innate_dt_per_10pct']*e['dt_pct']/10*pl; sc+=v; addp('survivability',v); why[t['name']].append('innate DT-%g%%'%e['dt_pct'])
        rk=s.pull_risk
        for t in lineup:
            e=F['aoe_pull']['trusts'].get(t['name'])
            if e and rk:
                v=W['aoe_pull_risk']*e['strength']*rk; sc+=v; addp('aoe_pull',v)
                if v<0: why[t['name']].append('AoE pull risk')
                elif v>0: why[t['name']].append('AoE helps mass farming')
        if explain: return sc,why,parts,assign
        return sc

    def valid(s,lineup):
        if len({t['character_id'] for t in lineup})<len(lineup): return False
        if sum(1 for t in lineup if t['unity_concord'])>1: return False
        return True

    def solo_value(s,t,sl):
        W=s.W
        ro,to=slot_ok(t,sl); v=(W['role_fit'] if ro else 0)+(W['slot_tag_match'] if ro and to and sl['require_any_tags'] else 0)
        if sl.get('required') and not (ro and to): v-=40
        v+=sum(w for tg,w in s.sit['traits_that_matter'].items() if tg in t['tags'] and tg not in s.jobtags)
        v+=sum(W['gap_full']*w*s.need_level(t,n)*s.gap_factor(n) for n,w in s.sit['need_weights'].items() if s.gap_factor(n)>0)
        e=F['aoe_fragility']['trusts'].get(t['name'])
        if e: v+=W['fragile_aoe']*e['strength']*s._lvl('aoe','AOE_LEVEL')
        e=F['aoe_pull']['trusts'].get(t['name'])
        if e: v+=W['aoe_pull_risk']*e['strength']*s.pull_risk
        e=F['innate_dt']['trusts'].get(t['name'])
        if e and sl['role']=='tank': v+=W['tank_innate_dt_per_10pct']*e['dt_pct']/10*s._lvl('physical_damage','PHYS_LEVEL')
        return v

    def swap_options(s,names,out):
        """Known trusts that can replace `out` in the lineup `names`: same positional category, not already in it, and the lineup
        stays legal (one per character, at most one Unity Concord, Sheol Gaol ban). Sorted by name."""
        cat=category_of(s.byname[out]['role']); keep=[s.byname[n] for n in names if n!=out]
        ban_uc=s.sit.get('constraints',{}).get('ban_unity_concord',False)
        res=[]
        for t in sorted(s.byname.values(),key=lambda r:r['name']):
            if t['name'] in names or category_of(t['role'])!=cat or (ban_uc and t['unity_concord']): continue
            if s.valid(keep+[t]): res.append(t['name'])
        return res

    def explain(s,names):
        """Score one given lineup (best slot assignment): the same output shape as one search() result."""
        lu=[s.byname[n] for n in sorted(names)]
        sc,why,parts,assign=s.score(lu,None,True)
        order=sorted(range(len(lu)),key=lambda i:assign[i])
        return {'score':round(sc,2),'parts':{k:round(x,2) for k,x in parts.items()},
          'picks':[{'trust':lu[i]['name'],'slot':s.slots[assign[i]]['role'],'reason':reason(lu[i],why[lu[i]['name']])} for i in order]}

    def search(s):
        K=WD['search']['per_slot_candidates']
        cands=[sorted(s.pool,key=lambda t:(-s.solo_value(t,sl),t['name']))[:K] for sl in s.slots]
        # add documented synergy partners of candidates so coupled picks can be found
        poolnames={t['name'] for t in s.pool}
        partners={}
        for p in SY['pairs']:
            for m in p['members']: partners.setdefault(m,set()).update(x for x in p['members'] if x!=m)
        for i,sl in enumerate(s.slots):
            extra=sorted({x for t in cands[j] for x in partners.get(t['name'],()) for j in [0]} if False else {x for lst in cands for t in lst for x in partners.get(t['name'],())})
            for x in extra:
                if x in poolnames and s.byname[x]['role'] in sl['accept_roles'] and s.byname[x] not in cands[i]: cands[i].append(s.byname[x])
        seen={}
        for combo in itertools.product(*cands):
            if len({t['name'] for t in combo})<5 or not s.valid(combo): continue
            key=frozenset(t['name'] for t in combo)
            if key in seen: continue
            seen[key]=s.score(list(combo))
        top=sorted(seen.items(),key=lambda kv:(-kv[1],sorted(kv[0])))[:20]
        # local search: swap one member with any pool trust, re-assign slots optimally
        final={}
        for key,_ in top:
            cur=[s.byname[n] for n in sorted(key)]; cs=s.score(cur)
            for _ in range(WD['search']['local_search_passes']):
                improved=False
                for i in range(5):
                    for t in s.pool:
                        if t['name'] in {x['name'] for x in cur}: continue
                        cand=cur[:i]+[t]+cur[i+1:]
                        if not s.valid(cand): continue
                        v=s.score(cand)
                        if v>cs+1e-9: cur,cs,improved=cand,v,True
                if not improved: break
            final[frozenset(t['name'] for t in cur)]=cs
            final.setdefault(key,s.score([s.byname[n] for n in sorted(key)]))
        ranked=sorted(final.items(),key=lambda kv:(-kv[1],sorted(kv[0])))
        picks=[]
        for key,v in ranked:
            if all(len(key-p[0])>=WD['search']['min_difference'] for p in picks): picks.append((key,v))
            if len(picks)==WD['search']['lineups']: break
        return [s.explain(key) for key,v in picks]

def reason(t,w):
    seen=[];[seen.append(x) for x in w if x not in seen]
    slot=[x for x in seen if x.endswith(' slot')]; rest=[x for x in seen if not x.endswith(' slot')]
    head='%s %s/%s'%(t['role'] or 'role unconfirmed',t['mainJob'] or '?',t['subJob'] or '?')  # a role or job no source states
    return head+(' in '+slot[0] if slot else '')+(': '+', '.join(rest[:6]) if rest else '')

def run_batch(cases):
    """Parity tests: each case {job, situation, exclude?, player? | status?, mode?, learned?, weights?, lineups?: [[names]], swaps?: [[names, out]]}
    (status: a status.json object; the player is then player_from_status(status, job), returned as 'player')
    -> {search: [...], explained: [...], swap_options: [...], own_refresh, pull_risk}.
    Weights are the defaults plus the case's weights only (a saved weights.json is ignored, so the tests do not depend on it)."""
    out=[]
    for k in cases:
        if 'status' in k: k={**k,'player':player_from_status(k['status'],k['job'])}
        c=Ctx(k['job'],k['situation'],k.get('exclude',[]),k.get('player'),k.get('mode'),set(k['learned']) if k.get('learned') is not None else None,{**WD['weights'],**(k.get('weights') or {})})
        r={'own_refresh':[c.own_refresh,c.own_refresh_from],'pull_risk':c.pull_risk,'open_field':c.open_field,'player':k.get('player')}
        if k.get('search',True): r['search']=c.search()
        r['explained']=[c.explain(n) for n in k.get('lineups',[])]
        r['swap_options']=[c.swap_options(n,o) for n,o in k.get('swaps',[])]
        out.append(r)
    return out

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--batch':
        with open(sys.argv[2],encoding='utf-8') as f: print(json.dumps(run_batch(json.load(f))))
        sys.exit()
    ap=argparse.ArgumentParser(); ap.add_argument('job'); ap.add_argument('situation'); ap.add_argument('--exclude',default=''); ap.add_argument('--json',action='store_true')
    ap.add_argument('--mode',default=None,help='farming mode: '+', '.join(WD['farming_modes']['modes']))
    ap.add_argument('--status',default=None,help="CharacterInfo status.json: the character's main/support job levels")
    ap.add_argument('--trusts',default=None,help='CharacterInfo trusts.json: only the learned trusts')
    a=ap.parse_args()
    player=None; learned=None
    if a.status:
        with open(a.status,encoding='utf-8') as f: player=player_from_status(json.load(f),a.job)
    if a.trusts:
        with open(a.trusts,encoding='utf-8') as f: learned=set(json.load(f).get('trustIds') or [])
    c=Ctx(a.job,a.situation,[x.strip() for x in a.exclude.split(',') if x.strip()],player,a.mode,learned)
    res=c.search()
    if a.json: print(json.dumps(res,indent=1)); sys.exit()
    print('%s + %s (mode %s, pull risk %s; own Refresh %s from %s)'%(a.job,c.sit['name'],c.mode,fmt(c.pull_risk),fmt(c.own_refresh),c.own_refresh_from or 'none'))
    for i,r in enumerate(res,1):
        print('#%d score %.2f %s'%(i,r['score'],r['parts']))
        for p in r['picks']: print('   %-16s %-18s %s'%(p['trust'],p['slot'],p['reason']))
