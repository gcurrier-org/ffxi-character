#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Build trust_features.json + tags.json from BG-Wiki BGWiki:Trusts compendium and FFXIclopedia Trust pages.
Inputs cached under /workspace/ffxi/lineup-src (bg_parsed.json, bgtrusts.json, ffx/<id>.json)."""
import json,re,os,datetime
SRC=os.environ.get('LINEUP_SRC','/workspace/ffxi/lineup-src'); REF=os.environ.get('LINEUP_REF','/workspace/ffxi-site/site/web/ref'); OUT=REF+'/lineups'
trusts=json.load(open(REF+'/trusts.json')); notes=json.load(open(REF+'/trust_notes.json'))
bg=json.load(open(SRC+'/bg_parsed.json'))
bgrev=json.load(open(SRC+'/bgtrusts.json'))['parse'].get('revid')
ALIAS={'Excenmille [S]':'Excenmille (S)','D. Shantotto':'Domina Shantotto','AAHM':'Ark Angel HM','AAEV':'Ark Angel EV','AAMR':'Ark Angel MR',
       'AATT':'Ark Angel TT','AAGK':'Ark Angel GK','Babban':'Babban Mheillea','I. Shield (UC)':'Invincible Shield (UC)',
       'Jakoh (UC)':'Jakoh Wahcondalo (UC)','Naja (UC)':'Naja Salaheem (UC)'}
NOW=datetime.datetime.now().astimezone().isoformat(timespec='seconds')

TAGS={ # tag: (group, definition)
 'cure_tier_1':('healing','Highest single-target Cure is Cure I'),'cure_tier_2':('healing','Highest single-target Cure is Cure II'),
 'cure_tier_3':('healing','Highest single-target Cure is Cure III'),'cure_tier_4':('healing','Highest single-target Cure is Cure IV'),
 'cure_tier_5':('healing','Highest single-target Cure is Cure V'),'cure_tier_6':('healing','Highest single-target Cure is Cure VI'),
 'curaga':('healing','Casts Curaga-series (party AoE heal) spells'),'regen':('healing','Casts Regen on others'),
 'waltz_heal':('healing','Uses Curing/Divine/Vivifying Waltz (JA-based HP recovery)'),'raise':('healing','Can cast Raise'),
 'erase':('status_removal','Casts Erase'),'na_spells':('status_removal','Casts -na status removal spells'),'cursna':('status_removal','Casts Cursna (Doom/Curse)'),
 'haste':('enhancing','Casts Haste on party members'),'haste_ii':('enhancing','Casts Haste II on party members'),
 'flurry':('enhancing','Casts Flurry/Flurry II on party members'),'refresh':('enhancing','Casts Refresh on party members'),
 'refresh_ii':('enhancing','Casts Refresh II on party members'),'phalanx':('enhancing','Casts Phalanx on others'),
 'phalanx_ii':('enhancing','Casts Phalanx II on others'),'protect':('enhancing','Casts Protect/Protectra on others'),
 'shell':('enhancing','Casts Shell/Shellra on others'),'barspell':('enhancing','Casts elemental Bar-spells (party resistance)'),
 'mp_give':('enhancing','Gives MP to party members (e.g. Devotion)'),'aoe_haste_buff':('enhancing','Party-wide JA haste/attack buff (e.g. Stag\'s Call)'),
 'song_march':('songs','Sings March (haste)'),'song_madrigal':('songs','Sings Madrigal (accuracy)'),'song_minuet':('songs','Sings Minuet (attack)'),
 'song_ballad':('songs','Sings Mage\'s Ballad (MP refresh)'),'song_paeon':('songs','Sings Paeon (HP regen)'),'song_minne':('songs','Sings Minne (defense)'),
 'song_prelude':('songs','Sings Prelude (ranged accuracy)'),'song_scherzo':('songs','Sings Sentinel\'s Scherzo (mitigates severe damage)'),
 'song_elegy':('debuff','Sings Elegy (enemy slow)'),
 'roll_chaos':('rolls','Chaos Roll (attack)'),'roll_fighter':('rolls','Fighter\'s Roll (double attack)'),'roll_hunter':('rolls','Hunter\'s Roll (accuracy)'),
 'roll_evoker':('rolls','Evoker\'s Roll (refresh)'),'roll_corsair':('rolls','Corsair\'s Roll (EXP/CP bonus)'),'rolls':('rolls','Uses Phantom Rolls'),
 'indi_regen':('geo','Passive Indi-Regen aura'),'indi_precision':('geo','Passive Indi-Precision aura (accuracy)'),'indi_acumen':('geo','Passive Indi-Acumen aura (magic attack, magic accuracy)'),
 'dispel':('debuff','Removes enemy buffs (Dispel spell or an explicit dispel ability such as Dark Shot)'),'dispel_ws':('debuff','A weapon skill/TP move with an additional dispel effect'),
 'distract':('debuff','Casts Distract (evasion down)'),'frazzle':('debuff','Casts Frazzle (magic evasion down)'),'slow':('debuff','Inflicts Slow (spell or a documented TP-move effect)'),
 'paralyze':('debuff','Casts Paralyze'),'addle':('debuff','Casts Addle'),'dia':('debuff','Casts Dia (defense down + DoT)'),'silence':('debuff','Casts Silence'),
 'gravity':('debuff','Casts Gravity'),'blind':('debuff','Casts Blind'),'sleep':('debuff','Casts Sleep/Repose'),'bind':('debuff','Casts Bind'),
 'step_debuff':('debuff','Uses Dancer Steps (enemy debuff)'),'stun':('debuff','Casts Stun or has a documented stun ability'),
 'nuke':('offense','Casts single-target elemental nukes'),'nuke_aoe':('offense','Casts AoE (-ga) elemental nukes'),'magic_burst':('offense','Documented to Magic Burst'),
 'banish':('offense','Casts Banish (strong vs undead)'),'sc_ws':('offense','Has weapon skills with skillchain properties'),
 'sc_partner':('offense','Source states it holds/uses TP to open or close skillchains'),'sc_level3':('offense','Has a WS with Light or Darkness property (level-3 chain participant)'),
 'enmity_tools':('tank','Enmity tools: Provoke, Flash, Foil, etc.'),'tank_defensive':('tank','Defensive tank abilities: Sentinel, Rampart, Palisade, Vallation, etc.'),
 'shadows':('tank','Casts Utsusemi (shadows)'),'treasure_hunter':('utility','Has Treasure Hunter'),'non_engaging':('utility','Does not engage/melee (stays back)'),
 'magic_tank':('tank','Source describes the trust as a magic-damage (magic-oriented) tank'),
 'ranged_attacker':('offense','Primarily ranged attacks'),
}
TMAP=[ # (regex on a link target or label, tag)
 (r'^Haste$','haste'),(r'^Haste II$','haste_ii'),(r'^Flurry( II)?$','flurry'),(r'^Refresh$','refresh'),(r'^Refresh II$','refresh_ii'),
 (r'^Phalanx$','phalanx'),(r'^Phalanx II$','phalanx_ii'),(r'^(Category:)?Protect( Spell| ?[IV]+|ra.*)?$','protect'),(r'^Protect/ra','protect'),
 (r'^(Category:)?Shell( Spell| ?[IV]+|ra.*)?$','shell'),(r'^Shell/ra','shell'),(r'^(Category:)?Barspell$|Barelement','barspell'),
 (r'^(Category:)?Regen( Spell| ?[IV]+)?$','regen'),(r'^Erase$','erase'),(r'^(Category:)?-na Spell|^(Poisona|Paralyna|Blindna|Silena|Stona|Viruna)$','na_spells'),
 (r'^Cursna$','cursna'),(r'^Raise( II| III)?$|^Category:Raise[ _]Spell$','raise'),(r'^Curaga','curaga'),(r'^Devotion$','mp_give'),
 (r'^Dispel$','dispel'),(r'^Distract( II| III)?$','distract'),(r'^Frazzle( II| III)?$','frazzle'),(r'^Slow( II)?$','slow'),(r'^Paralyze( II)?$','paralyze'),
 (r'^Addle( II)?$','addle'),(r'^Dia( II| III)?$','dia'),(r'^Silence$','silence'),(r'^Gravity( II)?$','gravity'),(r'^Blind( II)?$','blind'),
 (r'^(Sleep( II)?|Sleepga( II)?|Repose)$','sleep'),(r'^Bind$','bind'),(r'^Stun$','stun'),
 (r'^(Provoke|Flash|Foil|Animated Flourish)$','enmity_tools'),
 (r'^(Sentinel|Rampart|Palisade|Fealty|Defender|Vallation|Valiance|One for All|Holy Circle|Invincible|Yonin)$','tank_defensive'),
 (r'^Utsusemi','shadows'),(r'^(Category:)?Elemental[ _]Magic$','nuke'),(r'^(Category:)?Banish','banish'),
 (r'^(Category:)?Madrigal$|Madrigal$','song_madrigal'),(r'^(Category:)?March$|^(Advancing|Victory) March$','song_march'),
 (r'^(Category:)?Minuet$|^Valor Minuet','song_minuet'),(r'^(Category:)?Ballad$|^Mage\'s Ballad','song_ballad'),(r'^(Category:)?Paeon$|^Army\'s Paeon','song_paeon'),
 (r'^(Category:)?Minne$|^Knight\'s Minne','song_minne'),(r'^(Category:)?Prelude$|Prelude$','song_prelude'),(r'Scherzo$','song_scherzo'),
 (r'^(Category:)?Elegy$|Elegy$','song_elegy'),(r'^(Category:)?Waltz$|^(Curing|Divine|Vivifying) Waltz','waltz_heal'),
 (r'^Chaos Roll$','roll_chaos'),(r'^Fighter\'s Roll$','roll_fighter'),(r'^Hunter\'s Roll$','roll_hunter'),(r'^Evoker\'s Roll$','roll_evoker'),(r'^Corsair\'s Roll$','roll_corsair'),
 (r'^(Feather|Box|Quick|Stutter) ?[Ss]tep$|^Quickstep$','step_debuff'),(r'^Indi-Regen$','indi_regen'),(r'^Indi-Precision$','indi_precision'),
 (r'^(Indi|Geo)-Acumen$','indi_acumen'),(r'^Treasure Hunter$','treasure_hunter'),
]
ROLLTAGS={'roll_chaos','roll_fighter','roll_hunter','roll_evoker','roll_corsair'}
PARTYBUFF={'haste','haste_ii','flurry','refresh','refresh_ii','phalanx','phalanx_ii','protect','shell','barspell','regen'}
ROMAN={'I':1,'II':2,'III':3,'IV':4,'V':5,'VI':6}
NEG=re.compile(r"\b(not|never|doesn't|does not|won't|cannot|can't|unlike|no)\b",re.I)

def links(text):
    out=[]
    for m in re.finditer(r'\[\[:?([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]',text):
        out.append(m.group(1).replace('_',' ').strip())
        if m.group(2): out.append(m.group(2).strip())
    return out
def tags_from(text):
    found={}
    for l in links(text):
        for pat,tag in TMAP:
            if re.search(pat,l): found.setdefault(tag,l)
    # cure tier
    tiers=[ROMAN[x] for x in re.findall(r'Cure (?:I\s*-\s*)?(VI|IV|V|III|II|I)\b',text)]
    if re.search(r'\[\[Cure\]\]',text): tiers.append(1)
    if tiers: found['cure_tier_%d'%max(tiers)]='Cure tier %d'%max(tiers)
    if re.search(r'Curaga',text): found.setdefault('curaga','Curaga')
    if re.search(r'(Single[- ]?[Tt]arget [Ee]lemental [Nn]ukes|elemental nukes)',text): found.setdefault('nuke','elemental nukes')
    if re.search(r'\b(Fir|Blizz|Aer|Ston|Thund|Wat)a(ga|ja)\b',text): found.setdefault('nuke_aoe','-ga/-ja spell')
    return found

def bg_text(f,fields): return '\n'.join(f.get(k,'') for k in fields)
def sc_props(ws):
    props=re.findall(r'link=:?(?:Category:)?([A-Za-z]+)(?: \(Skillchain\))?\]\]',ws)
    return sorted(set(p for p in props if p in {'Light','Darkness','Fusion','Fragmentation','Gravitation','Distortion','Liquefaction','Induration','Detonation','Scission','Impaction','Reverberation','Transfixion','Compression'}))
def ws_list(ws):
    out=[]
    for part in re.split(r',\s*(?=(?:<small>.*?</small>)?\[\[|[A-Z][a-z])',ws):
        nm=re.search(r'\[\[:?([^\]|]+)(?:\|([^\]]*))?\]\]',part)
        if not nm: continue
        props=sc_props(part)
        out.append({'name':(nm.group(2) or nm.group(1)).replace('Category:','').strip(),'sc':props,'aoe':'(AoE)' in part})
    return out

def char_id(name):
    if name=='D. Shantotto': return 'domina_shantotto'
    base=re.sub(r'\s*(\(UC\)|\[S\]|\(S\)| II)$','',name)
    if base=='Naja': base='Naja Salaheem'
    return re.sub(r'[^a-z0-9]+','_',base.lower()).strip('_')

OVERRIDES=[ # (trust, action, tag, new_tag, reason quoting the source)
 ('Apururu (UC)','drop','refresh',None,"FFXIclopedia line is about Refresh/Indi-Refresh cast ON her ('if she has Refresh or Indi-Refresh on'); she has no Refresh spell (BG spell list)."),
 ('Lion','rename','dispel','dispel_ws',"Dispel is an additional effect of the WS Walk the Plank (BG/FFXIclopedia), not a spell."),
 ('Lion II','rename','dispel','dispel_ws',"Dispel is an additional effect of the WS Walk the Plank (BG/FFXIclopedia), not a spell."),
 ("Selh'teus",'drop','step_debuff',None,"FFXIclopedia mentions Box Step only in a damage-type observation, not as his ability."),
 ('Amchuchu','add','magic_tank',['bg'],"BG-Wiki: 'Berserk could be a risk when using Amchuchu outside of her role as a magic tank.'"),
 ('Kupipi','drop','enmity_tools',None,"FFXIclopedia lists Flash among her enfeebles; she is a healer, not an enmity tool user."),
]
recs=[];tagcount={}
notes_by={r['id']:r for r in notes['records']}
for r in trusts['records']:
    name=r['en']; bgn=ALIAS.get(name,name); f=bg[bgn]
    ffw=json.load(open(f'{SRC}/ffx/{r["id"]}.json'))['parse']
    ffxurl=r['page']['url']; bgurl='https://www.bg-wiki.com/ffxi/Trusts#'+bgn.replace(' ','_')
    srcs={'ffx':{'url':ffxurl,'revid':ffw.get('revid'),'via':'FFXIclopedia MediaWiki API action=parse'},
          'bg':{'url':bgurl,'revid':bgrev,'via':'BG-Wiki MediaWiki API action=parse page=BGWiki:Trusts, section '+bgn}}
    special=f.get('Special','')
    # BG tags from spell/ability lists
    bgt=tags_from(bg_text(f,['Spells','Abilities']))
    # Special-derived extras (non-negated lines only)
    spl=[l for l in special.split('\n') if not NEG.search(l)]
    sptxt='\n'.join(spl)
    for t,v in tags_from(sptxt).items():
        if t.startswith('indi_') and r['mainJob']!='GEO': continue
        if t in ('treasure_hunter','indi_regen','indi_precision','indi_acumen','dispel','stun','erase','na_spells','cursna','curaga') : bgt.setdefault(t,v)
    if re.search(r'[Mm]agic[ -]?[Bb]urst',sptxt): bgt['magic_burst']='Special: magic burst'
    if re.search(r'Dark Shot',special) and re.search(r'dispels',special): bgt['dispel']='Quick Draw: Dark Shot (dispels)'
    if re.search(r'\(Dispel\)',f.get('Weapon Skills','')) : bgt['dispel']='TP move with (Dispel) listed'
    if re.search(r'dispel',f.get('Weapon Skills','')+special,re.I) and 'dispel' not in bgt and re.search(r'(Walk the Plank|Expunge Magic).{0,80}dispel',special+f.get('Weapon Skills',''),re.I|re.S): bgt['dispel_ws']='WS with dispel effect'
    if re.search(r'Stag\'s Call is an AoE Haste',special): bgt['aoe_haste_buff']="Stag's Call"
    if re.search(r'(Does not engage|Doesn\'t melee|does not melee|Does not melee)',special): bgt['non_engaging']='Special: does not engage/melee'
    if re.search(r'throwing ranged attack',special): bgt['non_engaging']='Special: does not melee (ranged throw)'
    if re.search(r'[Ss]tun',f.get('Weapon Skills','')+sptxt) and re.search(r'(stun effect|\(Stun\)|Stun\]\])',f.get('Weapon Skills','')+sptxt): bgt.setdefault('stun','stun effect documented')
    ws=ws_list(f.get('Weapon Skills',''))
    props=sorted({p for w in ws for p in w['sc']})
    if props: bgt['sc_ws']='WS with SC properties: '+'/'.join(props)
    if any(p in ('Light','Darkness') for p in props): bgt['sc_level3']='Light/Darkness property WS'
    if re.search(r'(close|open)\w*\s+(a\s+)?skillchain|to close skillchains|try to skillchain|close [Ll]evel|skillchain partner|attempt to close',sptxt,re.I) and props: bgt['sc_partner']='Special: holds/uses TP for skillchains'
    # FFX tags from non-negated Notes lines
    ffxt={}
    m=re.search(r'\|\s*Notes\s*=(.*?)(\'\'\'Dialogue|\n\}\}|$)',ffw['wikitext'],re.S)
    ntext=m.group(1) if m else ''
    keep=[l for l in ntext.split('\n') if not NEG.search(l) and 'Synergy' not in l and 'Trust:' not in l]
    for t,v in tags_from('\n'.join(keep)).items(): ffxt[t]=v
    if re.search(r'[Mm]agic[ -]?[Bb]urst','\n'.join(keep)): ffxt['magic_burst']='Notes: magic burst'
    if re.search(r'[Tt]reasure [Hh]unter','\n'.join(keep)): ffxt['treasure_hunter']='Treasure Hunter'
    # self-only detection
    selfonly = bool(re.search(r'(Only casts enhancing spells on herself|enhancing magic spells on himself|Casts spells on himself only|casts? (enhancing )?spells on (him|her)self only|enhancing spells on (him|her)self)',special+'\n'+ntext,re.I))
    tags={}
    for t in set(bgt)|set(ffxt):
        s=[]
        if t in ffxt: s.append('ffx')
        if t in bgt: s.append('bg')
        tags[t]=s
    # keep only the max cure tier across sources
    ct=[int(t[-1]) for t in tags if t.startswith('cure_tier_')]
    if ct:
        mx=max(ct); 
        for t in [t for t in tags if t.startswith('cure_tier_') and t!='cure_tier_%d'%mx]: del tags[t]
    if any(t in ROLLTAGS for t in tags): tags['rolls']=sorted({s for t in tags if t in ROLLTAGS for s in tags[t]})
    self_buffs={}
    if selfonly:
        for t in list(tags):
            if t in PARTYBUFF: self_buffs[t]=tags.pop(t)
    ov=[]
    for (on,act,tg,newtg,why) in OVERRIDES:
        if on!=name: continue
        if act=='add':
            tags[tg]=newtg; ov.append({'action':'add','tag':tg,'sources':newtg,'reason':why}); continue
        if tg in tags:
            v=tags.pop(tg)
            if act=='rename': tags[newtg]=v
            ov.append({'action':act,'tag':tg,'to':newtg,'reason':why})
    for t in tags: assert t in TAGS,(name,t)
    for t in tags: tagcount[t]=tagcount.get(t,0)+1
    nr=notes_by.get(r['id'],{})
    recs.append({'id':r['id'],'name':name,'bg_name':bgn,'character_id':char_id(name),
        'unity_concord':name.endswith('(UC)'),'role':r['role'],'mainJob':r['mainJob'],'subJob':r['subJob'],
        'tags':dict(sorted(tags.items())),'self_only_buffs':dict(sorted(self_buffs.items())),
        'weapon_skills':ws,'sc_properties':props,
        'display_tags_from_trusts_json':r.get('tags',[]),'summary':r.get('summary',''),
        'sources':srcs,'overrides':ov,'confirmed':not r.get('unconfirmed'),'unconfirmed_notes':list(r.get('unconfirmed',[]))})
# see OVERRIDES applied below (each with a quote from the source)
json.dump({'records':recs,'tagcount':tagcount},open(SRC+'/features_raw.json','w'),indent=1)
print(len(recs)); print(sorted(tagcount.items(),key=lambda x:-x[1]))

# ---- final outputs ----
OUTD=os.environ.get('LINEUP_OUT','/workspace/ffxi/lineup-work/out')
groups={}
for r in recs: groups.setdefault(r['character_id'],[]).append(r['name'])
dup_groups={k:v for k,v in groups.items() if len(v)>1}
RULES={
 'same_character':{'rule':'At most one trust per character_id (alter versions of the same person share an id). D. Shantotto is a separate character from Shantotto/Shantotto II.',
   'sources':[{'wiki':'ffxiclopedia','url':'https://ffxiclopedia.fandom.com/wiki/Alter_Egos','revid':1793143,'quote':'Only one alter ego version of any NPC with more than one Trust spell may be summoned at a time (such as summoning Zeid II disallows summoning Zeid). Trust: Shantotto and Trust: D. Shantotto are 2 completely different Alter Egos (just like their counterpart NPCs), and can BOTH be in the same party.'},
              {'wiki':'bg-wiki','url':'https://www.bg-wiki.com/ffxi/Category:Trust','revid':782382,'quote':'Parties may not contain multiple Trusts of the same NPC. This includes different versions of the same NPC, variants such as Excenmille and Excenmille (S), Maat and Maat (UC), or Zeid and Zeid II, and so on. The sole exception to this is D. Shantotto which for story reasons, are not the same NPC.'}]},
 'unity_concord':{'rule':'At most one Unity Concord (UC) trust per lineup.',
   'sources':[{'wiki':'bg-wiki','url':'https://www.bg-wiki.com/ffxi/Category:Trust','revid':782382,'quote':'It is only possible to be a member of one Unity at a time, and therefore only possible to have one Unity Concord (UC) Trust.'},
              {'wiki':'bg-wiki','url':'https://www.bg-wiki.com/ffxi/Trusts#Unity_Concord','revid':bgrev,'quote':'Unity Concord section lists the 11 UC trusts, including Apururu (UC).'}],
   'availability_note':{'quote':'UC Trusts will disappear if you cease obtaining accolades over an extended period of time (Conquest Tally), and must earn 5,000 again for them to reappear in the Trust menu.','url':'https://www.bg-wiki.com/ffxi/Category:Trust','wiki':'bg-wiki'}},
 'max_trusts':{'rule':'Up to 5 trusts plus the player (after Rhapsodies of Vana\'diel 2-13).','sources':[{'wiki':'ffxiclopedia','url':'https://ffxiclopedia.fandom.com/wiki/Alter_Egos','quote':'Up to three alter egos can be summoned once you unlock alter egos. This is bumped up to four after obtaining "Rhapsody in White", and five after obtaining "Rhapsody in Crimson".'}]},
}
doc={'schema':'ffxi-ref/1','dataset':'lineup-trust-features','generatedAt':NOW,'generator':{'tool':'tools/lineups/build_trust_features.py','version':'1.0'},
 'note':'Feature model for every trust in ref/trusts.json, i.e. every Trust spell in res (no more, no fewer); a lineup only ever uses the ones the character has learned. Tags come only from the cited FFXIclopedia trust page and BG-Wiki BGWiki:Trusts section; each tag lists which of the two sources (ffx, bg) states it. self_only_buffs are enhancing spells the trust only casts on itself (per source) and are not party buffs. display_tags_from_trusts_json are the site UI tags, kept for reference.',
 'tag_source_keys':{'ffx':'FFXIclopedia trust page (sources.ffx.url)','bg':'BG-Wiki BGWiki:Trusts section (sources.bg.url)'},
 'rules':RULES,'duplicate_character_groups':dup_groups,
 'count':len(recs),'records':recs}
json.dump(doc,open(OUTD+'/trust_features.json','w'),indent=1,ensure_ascii=False)
tagdoc={'schema':'ffxi-ref/1','dataset':'lineup-tags','generatedAt':NOW,
 'note':'Controlled vocabulary for trust_features.json, job_profiles.json and situations.json. Needs group tags into party functions.',
 'tags':{t:{'group':g,'definition':d,'trusts_with_tag':tagcount.get(t,0)} for t,(g,d) in TAGS.items()}}
json.dump(tagdoc,open(OUTD+'/tags.json','w'),indent=1,ensure_ascii=False)
print('dup groups',dup_groups,'tags',len(TAGS))
