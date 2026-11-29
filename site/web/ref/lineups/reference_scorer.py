#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
"""Reference lineup scorer for the Trusts > Lineups tab.
Reads situations.json, trust_features.json, job_profiles.json, synergy_pairs.json, scoring_weights.json
(all in this folder) and prints the top 3 lineups for a job + situation.
Usage: python3 reference_scorer.py JOB SITUATION_ID [--exclude "Name,Name"] [--json]
This is a reference for the site's JS implementation; it is not game data."""
import json,os,sys,itertools,argparse
D=os.path.dirname(os.path.abspath(__file__))
L=lambda f: json.load(open(os.path.join(D,f)))
SIT=L('situations.json'); TF=L('trust_features.json'); JP=L('job_profiles.json'); SY=L('synergy_pairs.json'); WD=L('scoring_weights.json')
W=WD['weights']; NEEDS=JP['needs']

def has(tags,expr): return all(p in tags for p in expr.split('+'))
def trust_need_level(t,need):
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

class Ctx:
    def __init__(s,job,sid,exclude=()):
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
        s.pool=[t for t in sorted(TF['records'],key=lambda r:r['name']) if t['name'] not in exclude and not (ban_uc and t['unity_concord'])]
        s.byname={t['name']:t for t in TF['records']}
        s.jobtags=set(s.job['ability_tags'])

    def score(s,lineup,assign=None,explain=False):
        """lineup: list of 5 trust dicts; assign: list mapping lineup idx -> slot idx (None = best perm)."""
        n=len(lineup)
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
        # 3 job gap coverage
        nw=s.sit['need_weights']
        for need,w in nw.items():
            if w<=0: continue
            jl=s.job['covers'].get(need,{}).get('level')
            if need=='refresh_supply' and not s.job['mp_user']['value'] and need not in s.job['covers']: jl='n/a'
            best=max([trust_need_level(t,need) for t in lineup]+[0])
            if best<=0: continue
            prov=max(lineup,key=lambda t:trust_need_level(t,need))
            if jl is None: v=W['gap_full']*w*best; why[prov['name']].append('covers '+need)
            elif jl=='partial': v=W['gap_partial_job']*w*best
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
        # 6 derived synergies: refresh supply vs MP users, skillchain partners, burst on chains
        refreshers=[t for t in lineup if any(x in t['tags'] for x in WD['refresh_supply_tags'])]
        if refreshers:
            mp=sum(1 for t in lineup if t['role'] in WD['mp_user_trust_roles'] or (t['mainJob'] in WD['mp_user_trust_jobs'] and t['role']!='Melee Fighter'))
            mp+=1 if s.job['mp_user']['value'] else 0
            v=W['refresh_per_mp_user']*min(mp,W['refresh_mp_user_cap']); sc+=v; addp('synergy_derived',v)
            why[refreshers[0]['name']].append('refresh for %d MP users'%mp)
        scp=[t for t in lineup if 'sc_partner' in t['tags']]
        if len(scp)>=2:
            v=W['sc_pair_bonus']*nw.get('sc_support',0); sc+=v; addp('synergy_derived',v)
        if len(scp)>=2 and any('magic_burst' in t['tags'] for t in lineup):
            v=W['mb_with_chain_bonus']*max(nw.get('mb_damage',0),0.5); sc+=v; addp('synergy_derived',v)
        if explain: return sc,why,parts,assign
        return sc

    def valid(s,lineup):
        if len({t['character_id'] for t in lineup})<len(lineup): return False
        if sum(1 for t in lineup if t['unity_concord'])>1: return False
        return True

    def solo_value(s,t,sl):
        ro,to=slot_ok(t,sl); v=(W['role_fit'] if ro else 0)+(W['slot_tag_match'] if ro and to and sl['require_any_tags'] else 0)
        if sl.get('required') and not (ro and to): v-=40
        v+=sum(w for tg,w in s.sit['traits_that_matter'].items() if tg in t['tags'] and tg not in s.jobtags)
        v+=sum(W['gap_full']*w*trust_need_level(t,n) for n,w in s.sit['need_weights'].items() if n in s.job['gaps'])
        return v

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
        out=[]
        for key,v in picks:
            lu=[s.byname[n] for n in sorted(key)]
            sc,why,parts,assign=s.score(lu,None,True)
            order=sorted(range(5),key=lambda i:assign[i])
            out.append({'score':round(sc,2),'parts':{k:round(x,2) for k,x in parts.items()},
              'picks':[{'trust':lu[i]['name'],'slot':s.slots[assign[i]]['role'],'reason':reason(lu[i],why[lu[i]['name']])} for i in order]})
        return out

def reason(t,w):
    seen=[];[seen.append(x) for x in w if x not in seen]
    slot=[x for x in seen if x.endswith(' slot')]; rest=[x for x in seen if not x.endswith(' slot')]
    head='%s %s/%s'%(t['role'],t['mainJob'],t['subJob'])
    return head+(' in '+slot[0] if slot else '')+(': '+', '.join(rest[:6]) if rest else '')

if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('job'); ap.add_argument('situation'); ap.add_argument('--exclude',default=''); ap.add_argument('--json',action='store_true')
    a=ap.parse_args()
    c=Ctx(a.job,a.situation,[x.strip() for x in a.exclude.split(',') if x.strip()])
    res=c.search()
    if a.json: print(json.dumps(res,indent=1)); sys.exit()
    print('%s + %s'%(a.job,c.sit['name']))
    for i,r in enumerate(res,1):
        print('#%d score %.2f %s'%(i,r['score'],r['parts']))
        for p in r['picks']: print('   %-16s %-18s %s'%(p['trust'],p['slot'],p['reason']))
