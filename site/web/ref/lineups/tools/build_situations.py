#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import json,datetime,os
OUT=os.environ.get('LINEUP_OUT','/workspace/ffxi/lineup-work/out')
NOW=datetime.datetime.now().astimezone().isoformat(timespec='seconds')
BG='https://www.bg-wiki.com/ffxi/'; FX='https://ffxiclopedia.fandom.com/wiki/'
S={'bg_cat_trust':{'wiki':'bg-wiki','url':BG+'Category:Trust','section':'Battle Content Availability','revid':782382},
   'ffx_ae':{'wiki':'ffxiclopedia','url':FX+'Alter_Egos','section':'Battlefield Participation / Alter Ego Restrictions','revid':1793143}}
def src(key,quote): d=dict(S[key]); d['quote']=quote; return d
def ref(wiki,page,quote,revid=None,section=None):
    url=page if page.startswith('http') else (BG if wiki=='bg-wiki' else FX)+page
    d={'wiki':wiki,'url':url,'quote':quote}
    if revid: d['revid']=revid
    if section: d['section']=section
    return d
def th(level,basis='community_practice',note=None,source=None):
    d={'level':level,'basis':basis}
    if note: d['note']=note
    if source: d['source']=source
    return d
def tpl(*slots): return [{'slot':0,'role':'player'}]+[dict(slot=i+1,**s) for i,s in enumerate(slots)]
HEAL={'role':'healer','required':True,'accept_roles':['Healer'],'require_any_tags':['cure_tier_5','cure_tier_6','curaga'],'note':'Dedicated healer slot (strongly expected in solo templates).'}
HEAL2={'role':'healer_or_support','required':False,'accept_roles':['Healer','Support'],'require_any_tags':['cure_tier_4','cure_tier_5','cure_tier_6','curaga','waltz_heal']}
TANK={'role':'tank','required':True,'accept_roles':['Tank'],'require_any_tags':['enmity_tools']}
SUP={'role':'support','required':False,'accept_roles':['Support','Special'],'require_any_tags':[]}
DMG={'role':'damage','required':False,'accept_roles':['Melee Fighter','Ranged Fighter','Offensive Caster'],'require_any_tags':[]}
RNGD={'role':'ranged_or_caster_damage','required':False,'accept_roles':['Ranged Fighter','Offensive Caster'],'require_any_tags':[]}
STD=tpl(TANK,HEAL,SUP,SUP,DMG)
def T(**kw):
    base={k:th('varies') for k in ['physical_damage','magic_damage','aoe','enfeebles_status','adds','needs_skillchain','needs_magic_burst','needs_dispel','needs_erase_na','refresh_need']}
    base.update(kw); return base
sits=[]
def add(id,name,category,sources,template,threat,traits,needs,**extra):
    d={'id':id,'name':name,'category':category,'trusts_allowed':True,'confirmed':extra.pop('confirmed',True),'sources':sources,
       'party_template':template,'threat_profile':threat,'traits_that_matter':traits,'need_weights':needs}
    d.update(extra); sits.append(d)
AMB_SRC=[ref('bg-wiki','Category:Ambuscade','[[Trust]]s may be called after entering [[Maquette Abdhaljs-Legion]]. The number of alter egos that may be called forth will depend on the number of players initially registered.',782332,'Entry and Progression'),
         src('bg_cat_trust','Trusts may be summoned in: ... Ambuscade'),
         ref('ffxiclopedia','Category:Ambuscade','Gallantry earned further varies with the total number of party members, excluding Trusts.',1806917)]
CL={'very_easy':(119,109),'easy':(124,114),'normal':(129,119),'difficult':(134,124),'very_difficult':(139,129)}
for diff,(v1,v2) in CL.items():
    hard = diff in ('difficult','very_difficult'); D=diff.replace('_',' ').title()
    add('ambuscade_'+diff,'Ambuscade ('+D+')','ambuscade',AMB_SRC+[ref('bg-wiki','Category:Ambuscade','Content level table: Intense Ambuscade (Primer Volume One) %s = CL%d; Regular Ambuscade (Primer Volume Two) %s = CL%d.'%(D,v1,D,v2),782332,'Rewards tables')],
        tpl(TANK,HEAL,HEAL2 if hard else SUP,SUP,DMG),
        T(physical_damage=th('varies',note='Boss changes by Ambuscade period; check the current boss page.'),aoe=th('high' if hard else 'medium'),
          needs_skillchain=th('medium'),needs_magic_burst=th('low'),needs_dispel=th('medium'),needs_erase_na=th('high' if hard else 'medium'),refresh_need=th('high')),
        {'enmity_tools':2,'tank_defensive':1.5,'curaga':2,'cure_tier_6':1.5,'na_spells':1,'erase':1,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'song_madrigal':1,'roll_chaos':1,'dispel':1,'distract':0.5,'frazzle':0.5,'sc_partner':1,'phalanx_ii':0.5},
        {'healing':3,'tank':3 if hard else 2.5,'haste_supply':2,'refresh_supply':1.5,'status_removal':1.5 if hard else 1,'dispel':1,'enfeebles':1,'acc_att_buffs':1,'sc_support':1},
        content_level={'volume_one_intense':v1,'volume_two_regular':v2},
        notes=['Trusts are summoned after entering; trust count depends on registered players (BG-Wiki).','Threat values are generic: the boss rotates per Ambuscade period.'])
add('domain_invasion','Domain Invasion','escha',[ref('ffxiclopedia','Domain_Invasion','[[Alter Egos]] may be called forth at any time in battle.',1795201),
    ref('bg-wiki','Category:Escha','Alter egos may be called forth in battle without regard to enmity.',774972,'Domain Invasion'),
    ref('bg-wiki','Category:Escha',"It has been reported that if [[Trust]]s trigger a Spike Flail, that will cause the wyrm to Terror and Warp the player that summoned the Trust.",774972,'Domain Invasion')],
    tpl(HEAL,SUP,SUP,RNGD,RNGD),
    T(physical_damage=th('high'),magic_damage=th('high'),aoe=th('high'),adds=th('none'),needs_skillchain=th('low'),needs_magic_burst=th('low'),needs_dispel=th('low'),needs_erase_na=th('medium'),refresh_need=th('medium'),
      positioning=th('high','source',"Trusts triggering Spike Flail can warp their summoner (reported; BG-Wiki).",'bg-wiki Category:Escha')),
    {'curaga':2,'cure_tier_6':1,'haste_ii':1.5,'refresh_ii':1,'song_march':1,'nuke':1,'non_engaging':1,'raise':1},
    {'healing':3,'haste_supply':1.5,'refresh_supply':1,'tank':0,'status_removal':1,'sc_support':0.5},
    notes=['Large multi-party target: no trust tank slot. Melee trusts behind the wyrm may trigger Spike Flail (reported, BG-Wiki).'])
add('geas_fete','Geas Fete (Escha/Reisenjima NMs)','escha',[ref('ffxiclopedia','Geas_Fete',"Alter egos can be called forth for Geas Fete, but they do not count towards the required number of party members.",1788525),
    ref('bg-wiki','Category:Escha','[[Trust]]s may be used in Geas Fete. Geas Fete NM HP does not scale for less than 3 people.',774972,'Geas Fete')],
    STD,T(physical_damage=th('high'),magic_damage=th('medium'),aoe=th('high'),enfeebles_status=th('medium'),needs_skillchain=th('medium'),needs_magic_burst=th('medium'),needs_dispel=th('medium'),needs_erase_na=th('medium'),refresh_need=th('high')),
    {'enmity_tools':2,'tank_defensive':1.5,'curaga':1.5,'cure_tier_6':1.5,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'roll_chaos':1,'dispel':1,'sc_partner':1,'magic_burst':0.5,'na_spells':1},
    {'healing':3,'tank':2.5,'haste_supply':2,'refresh_supply':1.5,'status_removal':1,'dispel':1,'enfeebles':1,'acc_att_buffs':1,'sc_support':1})
REIVE=[src('ffx_ae','All [[Reive]]s, including [[Wildskeeper Reive]]s (can re-summon during battle, even with enmity)'),src('bg_cat_trust','Colonization, Lair, and Wildskeeper reives')]
add('wildskeeper_reive','Wildskeeper Reive','reive',REIVE+[ref('bg-wiki','Category:Reive','All player actions factor into the evaluation (dealing damage, taking damage, healing, support buffs and debuffs, etc.).',760078)],
    STD,T(physical_damage=th('high'),aoe=th('high'),adds=th('high','community_practice','Naakual fights include extra targets; verify per Naakual.'),needs_skillchain=th('medium'),needs_dispel=th('low'),needs_erase_na=th('medium'),refresh_need=th('medium')),
    {'enmity_tools':2,'tank_defensive':1,'curaga':2,'cure_tier_6':1,'haste_ii':1.5,'refresh_ii':1,'song_march':1,'sc_partner':1,'nuke_aoe':0.5},
    {'healing':3,'tank':2,'haste_supply':1.5,'refresh_supply':1,'status_removal':1,'sc_support':1})
add('reive_colonization_lair','Colonization / Lair Reive','reive',REIVE,STD,
    T(physical_damage=th('medium'),aoe=th('medium'),adds=th('high','community_practice','Reive monsters spawn in waves.'),refresh_need=th('medium')),
    {'enmity_tools':1.5,'curaga':2,'haste_ii':1,'refresh_ii':1,'song_march':1,'nuke_aoe':0.5,'sc_partner':0.5},
    {'healing':3,'tank':2,'haste_supply':1,'refresh_supply':1,'status_removal':0.5,'sc_support':0.5})
add('unity_wanted','Unity Wanted NM','unity',[src('bg_cat_trust','Trusts may be summoned in: ... Unity Wanted Battles'),
    ref('bg-wiki','Category:Unity_Concord','Be in a party or alliance of between one and eighteen players.',778205,'Wanted Battles aka Unity Notorious Monsters')],
    STD,T(aoe=th('medium'),adds=th('varies','community_practice','Some Wanted NMs bring adds; check the NM page.'),needs_skillchain=th('medium'),needs_dispel=th('medium'),needs_erase_na=th('medium'),refresh_need=th('medium')),
    {'enmity_tools':2,'tank_defensive':1.5,'cure_tier_6':1.5,'curaga':1,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'roll_chaos':1,'dispel':1,'sc_partner':1,'na_spells':1},
    {'healing':3,'tank':2.5,'haste_supply':2,'refresh_supply':1.5,'status_removal':1,'dispel':1,'enfeebles':1,'acc_att_buffs':1,'sc_support':1})
add('mission_battlefield','Mission battlefield (BCNM-style)','battlefield',[src('bg_cat_trust','Any [[:Category:Missions|mission]] battlefields'),
    src('ffx_ae','Alter egos can participate in the following battlefields, but must be summoned after entering the battlefield as of August 2014.')],
    STD,T(needs_erase_na=th('medium'),refresh_need=th('medium')),
    {'enmity_tools':2,'tank_defensive':1,'cure_tier_6':1.5,'curaga':1,'haste_ii':1.5,'refresh_ii':1,'song_march':1,'na_spells':1,'erase':0.5,'sc_partner':1,'raise':0.5},
    {'healing':3,'tank':2.5,'haste_supply':1.5,'refresh_supply':1,'status_removal':1,'dispel':0.5,'enfeebles':0.5,'acc_att_buffs':0.5,'sc_support':1},
    notes=['Individual mission fights can have their own rules; FFXIclopedia Alter Egos lists battlefields where trusts participate.'])
add('quest_battlefield','Quest battlefield (Limit Break, listed Artifact and epilogue quests)','battlefield',[src('bg_cat_trust','All [[Limit Break]] quests (When in possession of "Rhapsody in Umber") ... The following [[Artifact]] quests: A Thief in Norg!? / The Puppet Master / Carbuncle Debacle / Class Reunion / Omens / Against All Odds / Puppetmaster Blues / Seeing Blood-red ... Mission epilogue quests including: Apocalypse Nigh, Divine Might, Storms of Fate, The Silent Forest, and The Ygnas Directive 6.')],
    STD,T(),{'enmity_tools':2,'cure_tier_6':1.5,'haste_ii':1.5,'refresh_ii':1,'song_march':1,'na_spells':1,'sc_partner':1},
    {'healing':3,'tank':2.5,'haste_supply':1.5,'refresh_supply':1,'status_removal':1,'sc_support':1},
    notes=['Only the listed quest battlefields are documented as trust-allowed.'])
add('htbf','High-Tier Mission Battlefield','battlefield',[ref('ffxiclopedia','Category:High-Tier_Mission_Battlefields','[[Alter Egos]] may be summoned in these battlefields.',1793502),src('bg_cat_trust','High-Tier Mission Battlefields')],
    STD,T(physical_damage=th('high'),magic_damage=th('high'),aoe=th('high'),needs_skillchain=th('medium'),needs_dispel=th('medium'),needs_erase_na=th('high'),refresh_need=th('high')),
    {'enmity_tools':2,'tank_defensive':2,'curaga':2,'cure_tier_6':1.5,'na_spells':1.5,'erase':1,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'dispel':1,'sc_partner':1},
    {'healing':3,'tank':3,'haste_supply':2,'refresh_supply':1.5,'status_removal':1.5,'dispel':1,'enfeebles':1,'acc_att_buffs':1,'sc_support':1})
FIELD=src('ffx_ae','Trust spells cannot be cast in cities, [[Limbus]], [[Assault]], [[Salvage]], [[Meeble Burrows]], and other areas where special battle content occurs (other than [[Reive]]s, [[Campaign Battle]]s, [[Abyssea]] and certain battlefields ...).')
CAMP_T=T(physical_damage=th('medium'),magic_damage=th('low'),aoe=th('low'),adds=th('none'),needs_skillchain=th('high','community_practice','Chain kills reward fast kills; skillchains speed kills.'),needs_magic_burst=th('medium'),needs_dispel=th('low'),needs_erase_na=th('low'),refresh_need=th('high'))
CAMP_TR={'enmity_tools':1.5,'cure_tier_6':1,'curaga':0.5,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'song_minuet':1,'roll_chaos':1.5,'roll_fighter':1,'sc_partner':2,'sc_level3':1,'magic_burst':1.5,'indi_acumen':0.5,'indi_precision':0.5}
CAMP_N={'healing':2.5,'tank':2,'haste_supply':2,'refresh_supply':1.5,'status_removal':0.5,'acc_att_buffs':1.5,'sc_support':2,'mb_damage':1}
add('exp_camp','EXP camp (open field)','camp',[FIELD,ref('bg-wiki','Experience_Points',"Currently, there are seven forms of Experience point bonuses: ... [[Kupofried]] [[Trust Magic]] ... [[Corsair's Roll]]")],
    tpl(TANK,HEAL,SUP,DMG,DMG),CAMP_T,CAMP_TR,CAMP_N)
add('capacity_camp','Capacity point camp (open field)','camp',[FIELD,ref('bg-wiki','Category:Records_of_Eminence','Filled to Capacity: Vanquish monsters together with an alter ego in non-Abyssea areas and earn the requisite number of capacity points. (500000)')],
    tpl(TANK,HEAL,SUP,DMG,DMG),CAMP_T,CAMP_TR,CAMP_N,notes=['RoE objectives Filled to Capacity / Over Capacity / Way Over Capacity need CP earned with an alter ego outside Abyssea (BG-Wiki).'])
add('exemplar_camp','Exemplar point camp (open field)','camp',[FIELD,ref('bg-wiki','Master_Levels',"Currently, there is one form of exemplar point bonus: [[Corsair's Roll]]")],
    tpl(TANK,HEAL,SUP,DMG,DMG),CAMP_T,CAMP_TR,CAMP_N,confirmed=False,
    unconfirmed_note='Trusts are allowed in open-field areas by the general rule (FFXIclopedia Alter Egos); no exemplar-specific statement was found.')
add('omen','Omen','reisenjima',[ref('bg-wiki','Category:Omen',"as of the May 2017 update, Trusts' weapon skills will now contribute to any of the weapon skill related objectives (including skillchains). ... Trusts do not contribute to the value of N.",749348),
    ref('sqex-forum','http://forum.square-enix.com/ffxi/threads/52592-May-10-2017-%28JST%29-Version-Update?p=596211&viewfull=1#post596211','May 10, 2017 version update (cited by BG-Wiki for the Omen trust change).')],
    STD,T(physical_damage=th('high'),magic_damage=th('high'),aoe=th('high'),needs_skillchain=th('high','source','Objectives include "Execute N skillchains" (BG-Wiki).'),needs_magic_burst=th('high','source','Objectives include "Perform 3xN magic bursts" (BG-Wiki).'),needs_dispel=th('medium'),needs_erase_na=th('medium'),refresh_need=th('high')),
    {'enmity_tools':2,'tank_defensive':1.5,'curaga':1.5,'cure_tier_6':1.5,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'sc_partner':2,'sc_level3':1,'magic_burst':2,'dispel':1},
    {'healing':3,'tank':2.5,'haste_supply':2,'refresh_supply':1.5,'status_removal':1,'dispel':1,'acc_att_buffs':1,'sc_support':2,'mb_damage':1.5})
add('sortie','Sortie','sortie',[ref('bg-wiki','Category:Sortie','Parties must consist of between 1 and 6 players. [[Trust]]s may be called within Sortie. The number of Trusts you may summon is based on the number of open party slots at the time of entry.',782511),
    ref('ffxiclopedia','Category:Sortie','You may call Trusts inside the battlefield.',1787588)],
    STD,T(physical_damage=th('high'),magic_damage=th('high'),aoe=th('high'),needs_dispel=th('medium'),needs_erase_na=th('high'),refresh_need=th('high')),
    {'enmity_tools':2,'tank_defensive':2,'curaga':2,'cure_tier_6':1.5,'na_spells':1.5,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'dispel':1,'sc_partner':1},
    {'healing':3,'tank':3,'haste_supply':2,'refresh_supply':1.5,'status_removal':1.5,'dispel':1,'enfeebles':1,'acc_att_buffs':1,'sc_support':1})
ODY=ref('bg-wiki','Category:Odyssey','Parties must consist of between 1 and 6 people. [[Trust]]s may be called within any Sheol instance. The number of Trusts you can summon is limited based on the number of people who entered.',781507)
add('odyssey_sheol','Odyssey Sheol A/B/C','odyssey',[ODY,src('bg_cat_trust','Odyssey')],tpl(TANK,HEAL,SUP,DMG,DMG),
    T(physical_damage=th('medium'),aoe=th('medium'),adds=th('high','community_practice','Many Nostos foes per floor.'),needs_skillchain=th('medium'),refresh_need=th('high')),
    {'enmity_tools':2,'curaga':2,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'sc_partner':1.5,'nuke_aoe':0.5,'magic_burst':1},
    {'healing':3,'tank':2,'haste_supply':2,'refresh_supply':1.5,'status_removal':0.5,'acc_att_buffs':1,'sc_support':1.5,'mb_damage':1})
add('odyssey_gaol','Odyssey Sheol Gaol (segment bosses)','odyssey',[ODY,ref('bg-wiki','Category:Odyssey','Unique Sheol Gaol Limitations: ... [[Trust]] magic can be used regardless of enmity. Unity Concord alter egos may not be summoned. ... Once a trust is called, they are locked out from reuse for the present or remaining two battles.',781507,'Sheol Gaol')],
    STD,T(physical_damage=th('extreme'),magic_damage=th('extreme'),aoe=th('extreme'),needs_dispel=th('high'),needs_erase_na=th('high'),refresh_need=th('high')),
    {'enmity_tools':2,'tank_defensive':2,'curaga':2,'cure_tier_6':1.5,'na_spells':1.5,'erase':1,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'dispel':1.5,'sc_partner':1},
    {'healing':3,'tank':3,'haste_supply':2,'refresh_supply':1.5,'status_removal':1.5,'dispel':1.5,'enfeebles':1,'acc_att_buffs':1,'sc_support':1},
    constraints={'ban_unity_concord':True,'trust_lockout_battles':3},
    notes=['Each trust can be used once per three Gaol battles: exclude trusts already used in the current Gaol run.'])
add('vagary','Vagary (Reisenjima)','reisenjima',[src('bg_cat_trust','Vagary'),ref('sqex-forum','https://forum.square-enix.com/ffxi/threads/47739','[dev1276] Alter egos will be able to be called forth in Vagary.')],
    STD,T(physical_damage=th('high'),magic_damage=th('high'),aoe=th('high'),needs_dispel=th('medium'),needs_erase_na=th('medium'),refresh_need=th('high'),scaling=th('fixed','source','Vagary does not scale with participants (BG-Wiki).','bg-wiki Category:Vagary')),
    {'enmity_tools':2,'tank_defensive':1.5,'curaga':1.5,'cure_tier_6':1.5,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'dispel':1,'sc_partner':1,'magic_burst':1},
    {'healing':3,'tank':2.5,'haste_supply':2,'refresh_supply':1.5,'status_removal':1,'dispel':1,'acc_att_buffs':1,'sc_support':1,'mb_damage':0.5})
add('abyssea','Abyssea (NMs and field)','abyssea',[src('ffx_ae','(other than [[Reive]]s, [[Campaign Battle]]s, [[Abyssea]] and certain battlefields'),src('bg_cat_trust','Abyssea'),
    ref('bg-wiki','Category:Abyssea','Staggering a monster more than once with the same type of weakness is not recommended ...',767563,'Weaknesses')],
    STD,T(physical_damage=th('medium'),needs_skillchain=th('low'),refresh_need=th('medium'),weakness_triggers=th('high','source','NM weaknesses (staggers) are triggered by specific action types (BG-Wiki).','bg-wiki Category:Abyssea')),
    {'enmity_tools':2,'cure_tier_6':1.5,'curaga':1,'haste_ii':1.5,'refresh_ii':1,'song_march':1,'sc_ws':0.5,'nuke':0.5},
    {'healing':3,'tank':2,'haste_supply':1.5,'refresh_supply':1,'status_removal':0.5,'sc_support':0.5},
    notes=['RoE CP objectives that need alter egos do not count Abyssea (BG-Wiki RoE).'])
add('voidwatch','Voidwatch','voidwatch',[src('ffx_ae','[[Voidwatch]]'),src('bg_cat_trust','Voidwatch'),ref('ffxiclopedia','Category:Trust','Alter egos no longer despawn when spawning Voidwatch NM, making them usable during these battles.')],
    STD,T(physical_damage=th('high'),magic_damage=th('high'),aoe=th('high'),refresh_need=th('high'),weakness_triggers=th('high','source','Voidwatch NMs have job ability / weapon skill / magic weaknesses (BG-Wiki).','bg-wiki Category:Voidwatch')),
    {'enmity_tools':2,'tank_defensive':1.5,'curaga':1.5,'cure_tier_6':1.5,'haste_ii':1.5,'refresh_ii':1.5,'song_march':1,'dispel':1,'na_spells':1},
    {'healing':3,'tank':2.5,'haste_supply':1.5,'refresh_supply':1.5,'status_removal':1,'dispel':1,'sc_support':0.5})
add('skirmish','Skirmish / Alluvion Skirmish','skirmish',[src('ffx_ae','All [[Skirmish]]es and [[Alluvion Skirmish]]es'),src('bg_cat_trust','[[Skirmish]], including [[Alluvion Skirmish]]')],
    STD,T(physical_damage=th('high'),aoe=th('medium'),refresh_need=th('medium')),
    {'enmity_tools':2,'cure_tier_6':1.5,'curaga':1,'haste_ii':1.5,'refresh_ii':1,'song_march':1,'sc_partner':1,'dispel':0.5},
    {'healing':3,'tank':2.5,'haste_supply':1.5,'refresh_supply':1,'status_removal':1,'sc_support':1})
add('dynamis','Dynamis (current, non-Divergence)','dynamis',[src('ffx_ae','All [[Dynamis]]'),src('bg_cat_trust','[[Dynamis]]')],
    tpl(TANK,HEAL,SUP,DMG,DMG),T(adds=th('high','community_practice','Mob groups; links are common.'),refresh_need=th('medium')),
    {'enmity_tools':2,'curaga':2,'haste_ii':1.5,'refresh_ii':1,'song_march':1,'sc_partner':1,'nuke_aoe':0.5},
    {'healing':3,'tank':2,'haste_supply':1.5,'refresh_supply':1,'status_removal':0.5,'sc_support':1})
# --- added 2026-11-30: battlefield types and open-field types that were missing ---
# Trust permission comes from the same two lists as above (BG-Wiki Category:Trust, FFXIclopedia Alter Egos); threat levels are community practice.
add('skcnm','SKCNM (Macrocosmic / Microcosmic Orb battlefields)','battlefield',[ref('ffxiclopedia','Alter_Egos','All [[SCNM]] and [[SKCNM]] battles',1793143,'Battlefield Participation'),
    src('bg_cat_trust','Trusts may not be summoned in: ... Non-Macro/ Microcosmic Orb Battlefields'),
    ref('bg-wiki','Macrocosmic_Orb','Used to enter [[SKCNM|Sacred Kindred Crest]] fights ... All battlefields are uncapped, allow up to six members, last 30 minutes, and allow the person trading the orb to select a difficulty for the battle (Very Easy, Easy, Normal, Difficult, Very Difficult).',727214),
    ref('bg-wiki','Microcosmic_Orb','Used in [[SKCNM|Sacred Kindred Crest]] fights.',597479)],
    STD,T(physical_damage=th('varies','community_practice','The difficulty is chosen when the orb is traded (BG-Wiki Macrocosmic Orb).'),aoe=th('medium'),needs_skillchain=th('medium'),needs_dispel=th('medium'),needs_erase_na=th('medium'),refresh_need=th('medium')),
    {'enmity_tools':2,'tank_defensive':1.5,'cure_tier_6':1.5,'curaga':1,'haste_ii':1.5,'refresh_ii':1,'song_march':1,'na_spells':1,'dispel':1,'sc_partner':1},
    {'healing':3,'tank':2.5,'haste_supply':1.5,'refresh_supply':1,'status_removal':1,'dispel':1,'enfeebles':0.5,'acc_att_buffs':0.5,'sc_support':1},
    notes=['Only Macrocosmic and Microcosmic Orb fights allow trusts; BCNM, KSNM, KCNM and HKCNM orb fights do not (BG-Wiki Category:Trust).'])
add('delve','Delve (field NMs and fracture)','delve',[src('bg_cat_trust','[[Delve]]'),src('ffx_ae','[[Delve]]'),
    ref('bg-wiki','Category:Delve',"Field-based delve battles take place in outdoor areas which correspond with the locations of the seven Naakuals. ... Delve Fractures take place in [[Cirdas Caverns]]",778838,'Delve Areas')],
    STD,T(physical_damage=th('high'),aoe=th('high'),needs_skillchain=th('medium'),needs_dispel=th('medium'),needs_erase_na=th('medium'),refresh_need=th('high')),
    {'enmity_tools':2,'tank_defensive':1.5,'curaga':1.5,'cure_tier_6':1.5,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'roll_chaos':1,'dispel':1,'sc_partner':1,'na_spells':1},
    {'healing':3,'tank':2.5,'haste_supply':2,'refresh_supply':1.5,'status_removal':1,'dispel':1,'enfeebles':1,'acc_att_buffs':1,'sc_support':1})
add('incursion','Incursion','incursion',[src('bg_cat_trust','[[Incursion]]'),src('ffx_ae','[[Incursion]]')],
    STD,T(physical_damage=th('high'),magic_damage=th('high'),aoe=th('high'),needs_dispel=th('medium'),needs_erase_na=th('medium'),refresh_need=th('high')),
    {'enmity_tools':2,'tank_defensive':1.5,'curaga':1.5,'cure_tier_6':1.5,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'dispel':1,'na_spells':1,'sc_partner':1},
    {'healing':3,'tank':2.5,'haste_supply':2,'refresh_supply':1.5,'status_removal':1,'dispel':1,'enfeebles':1,'acc_att_buffs':1,'sc_support':1})
add('legion','Legion','legion',[ref('bg-wiki','Category:Legion','Trusts may be called at anytime inside Legion, regardless of enmity.',778255),
    src('ffx_ae','[[Legion]] (can re-summon during battle, even with enmity)')],
    STD,T(physical_damage=th('high'),aoe=th('high'),adds=th('varies','community_practice','Legion battles bring several monsters; check the tome page.'),refresh_need=th('high')),
    {'enmity_tools':2,'tank_defensive':1.5,'curaga':2,'cure_tier_6':1.5,'raise':1,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'sc_partner':1},
    {'healing':3,'tank':2.5,'haste_supply':2,'refresh_supply':1.5,'status_removal':1,'acc_att_buffs':1,'sc_support':1,'raise':0.5},
    notes=['Trusts can be called again during battle, even with enmity (BG-Wiki, FFXIclopedia).'])
add('walk_of_echoes','Walk of Echoes','walk_of_echoes',[src('bg_cat_trust','[[Walk of Echoes]]'),
    ref('bg-wiki','Walk_of_Echoes','Walk of Echoes Battlefields ... Requirement=Kupofried\'s medallion |Level Cap=None |Time Limit=45 |Party Members=36',780737)],
    STD,T(physical_damage=th('high'),magic_damage=th('high'),aoe=th('high'),needs_dispel=th('medium'),needs_erase_na=th('medium'),refresh_need=th('high')),
    {'enmity_tools':2,'tank_defensive':1.5,'curaga':1.5,'cure_tier_6':1.5,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'dispel':1,'na_spells':1,'sc_partner':1},
    {'healing':3,'tank':2.5,'haste_supply':2,'refresh_supply':1.5,'status_removal':1,'dispel':1,'enfeebles':1,'acc_att_buffs':1,'sc_support':1})
add('campaign_battle','Campaign battle','campaign',[src('bg_cat_trust','Any [[:Category:Campaign_Battle|Campaign battle]]'),src('ffx_ae','All [[Campaign Battle]]s and [[Campaign Ops]] battles')],
    tpl(TANK,HEAL,SUP,DMG,DMG),T(adds=th('high','community_practice','Many beastmen and allied NPCs fight at once.'),aoe=th('medium'),refresh_need=th('medium')),
    {'enmity_tools':1.5,'curaga':2,'haste_ii':1.5,'refresh_ii':1,'song_march':1,'sc_partner':1,'nuke_aoe':0.5},
    {'healing':3,'tank':2,'haste_supply':1.5,'refresh_supply':1,'status_removal':0.5,'sc_support':1})
FIELD_ONLY='Trusts are allowed in open-field areas by the general rule (FFXIclopedia Alter Egos); no statement specific to this kind of camp was found.'
LINK=ref('ffxiclopedia','Link',"A link is when a [[Bestiary|monster]] you are fighting causes nearby monsters to join in the battle.",1754127)
add('nm_camp','Open-field NM camping','camp',[FIELD],
    tpl(TANK,HEAL,SUP,DMG,DMG),T(physical_damage=th('high'),magic_damage=th('medium'),aoe=th('medium'),adds=th('low'),needs_skillchain=th('medium'),needs_magic_burst=th('medium'),needs_dispel=th('medium'),needs_erase_na=th('medium'),refresh_need=th('high')),
    {'enmity_tools':2,'tank_defensive':1.5,'cure_tier_6':1.5,'curaga':1,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'roll_chaos':1,'dispel':1,'sc_partner':1.5,'magic_burst':1,'na_spells':1},
    {'healing':3,'tank':2.5,'haste_supply':2,'refresh_supply':1.5,'status_removal':1,'dispel':1,'enfeebles':1,'acc_att_buffs':1,'sc_support':1.5,'mb_damage':1},
    confirmed=False,unconfirmed_note=FIELD_ONLY,notes=['Other monsters (placeholders, linking families) can stand near the NM; see the farming mode.'])
add('dungeon_link_camp','Dungeon / linking camp (open field)','camp',[FIELD,LINK],
    tpl(TANK,HEAL,SUP,DMG,DMG),T(physical_damage=th('medium'),magic_damage=th('low'),aoe=th('low'),adds=th('high','community_practice','Monsters near the target can link (FFXIclopedia Link).'),needs_skillchain=th('high','community_practice','Chain kills reward fast kills; skillchains speed kills.'),needs_magic_burst=th('medium'),needs_dispel=th('low'),needs_erase_na=th('low'),refresh_need=th('high')),
    {'enmity_tools':2,'cure_tier_6':1,'curaga':1,'haste_ii':2,'refresh_ii':1.5,'song_march':1.5,'song_minuet':1,'roll_chaos':1.5,'roll_fighter':1,'sc_partner':2,'sc_level3':1,'magic_burst':1.5},
    {'healing':2.5,'tank':2,'haste_supply':2,'refresh_supply':1.5,'status_removal':0.5,'acc_att_buffs':1.5,'sc_support':2,'mb_damage':1},
    confirmed=False,unconfirmed_note=FIELD_ONLY)
excluded=[
 {'id':'salvage','name':'Salvage','sources':[src('bg_cat_trust','Trusts may not be summoned in: ... Salvage'),src('ffx_ae','Trust spells cannot be cast in ... [[Salvage]]')]},
 {'id':'assault','name':'Assault','sources':[src('bg_cat_trust','Trusts may not be summoned in: ... Assault'),src('ffx_ae','Trust spells cannot be cast in ... [[Assault]]')]},
 {'id':'nyzul_isle','name':'Nyzul Isle','sources':[src('bg_cat_trust','Trusts may not be summoned in: ... Nyzul Isle')]},
 {'id':'einherjar','name':'Einherjar','sources':[src('bg_cat_trust','Trusts may not be summoned in: ... Einherjar')]},
 {'id':'monstrosity','name':'Monstrosity','sources':[src('bg_cat_trust','Trusts may not be summoned in: ... Monstrosity')]},
 {'id':'besieged','name':'Besieged','sources':[src('bg_cat_trust','Trusts may not be summoned in: ... Besieged')]},
 {'id':'ballista_brenner','name':'Ballista / Brenner','sources':[src('bg_cat_trust','Trusts may not be summoned in: ... Ballista/ Brenner')]},
 {'id':'level_restricted','name':'Content granting a level restriction','sources':[src('bg_cat_trust','Trusts may not be summoned in: Content granting a Level Restriction')]},
 {'id':'confrontations','name':'Confrontations','sources':[src('bg_cat_trust','Trusts may not be summoned in: ... Confrontations')]},
 {'id':'orb_battlefields','name':'Non-Macrocosmic / Microcosmic Orb battlefields (BCNM, KSNM, KCNM, HKCNM orb fights)','sources':[src('bg_cat_trust','Trusts may not be summoned in: ... Non-Macro/ Microcosmic Orb Battlefields'),
   ref('bg-wiki','Category:Battlefields',"This classification has grown to encompass [[:Category:BSNM|BSNMs]], [[:Category:KSNM|KSNMs]], [[:Category:KCNM|KCNMs]], [[:Category:HKCNM|HKCNMs]], [[:Category:SKCNM|SKCNMs]]. These fights can be entered using special orbs, which are obtained from [[Shami]] in exchange for [[Beastmen's Seal]]s, [[Kindred's Seal]]s, [[Kindred's Crest]]s, [[High Kindred's Crest]]s, and [[Sacred Kindred's Crest]]s respectively.",762621)],
  'note':'SKCNM fights (Sacred Kindred\'s Crest: Macrocosmic / Microcosmic Orb) are the exception and are modelled as the skcnm situation.'},
 {'id':'enm','name':'ENM (Empty Non-Mission battlefields)','sources':[ref('ffxiclopedia','Category:ENM','[[Alter Egos]] (and [[Adventuring Fellow]]s?) may not be summoned.',1779289)]},
 {'id':'cities','name':'Cities','sources':[src('ffx_ae','Trust spells cannot be cast in cities')]},
 {'id':'dynamis_divergence_solo','name':'Dynamis - Divergence (solo)','reason':'Trusts are allowed, but entry needs 3+ players, so it is not solo content.','sources':[ref('bg-wiki','Category:Dynamis_-_Divergence','Parties must be between 3 and 18 players. ... Trusts may be called in individual parties.')]},
 {'id':'limbus','name':'Limbus','confirmed':False,'reason':'Sources conflict.','note':'BG-Wiki lists Limbus as allowed (restricted to 3 trusts); FFXIclopedia Alter Egos lists Limbus as a place trusts cannot be cast. Kept out of the generator until confirmed.',
  'sources':[src('bg_cat_trust','[[Limbus]] (Restricted to 3 trusts)'),src('ffx_ae','Trust spells cannot be cast in cities, [[Limbus]] ...')]},
 {'id':'meeble_burrows','name':'Meeble Burrows','confirmed':False,'reason':'Sources conflict.','note':'BG-Wiki allows trusts in Meeble Burrows boss fights; FFXIclopedia Alter Egos lists Meeble Burrows as a place trusts cannot be cast.',
  'sources':[src('bg_cat_trust','[[Meeble Burrows]] boss fights'),src('ffx_ae','Trust spells cannot be cast in ... [[Meeble Burrows]]')]},
]
other_allowed=[{'name':n,'sources':[src('bg_cat_trust',q)]} for n,q in [('Campaign Ops (Splitting Heirs, Cracking Shells, Plucking Wings, Fiat Lux)','Certain [[Campaign Ops]]'),('Battlefields: The Buried God, The Blood-bathed Crown, A Malicious Manifest','Certain [[Battlefields]]')]]
doc={'schema':'ffxi-ref/1','dataset':'lineup-situations','generatedAt':NOW,'generator':{'tool':'tools/lineups/build_situations.py','version':'1.1'},
 'note':'Retail content where trusts are allowed. Each situation cites the trust permission. Threat levels marked basis=community_practice are common practice, not game data. traits_that_matter and need_weights are scoring inputs, not game data.',
 'source_precedence':['ffxiclopedia','bg-wiki','sqex-forum'],
 'global_rules':{'max_trusts':5,'source':src('bg_cat_trust',"Completing Rhapsodies of Vana'diel Mission 2-13 allows players to summon up to five."),
   'summon_inside':src('ffx_ae','must be summoned after entering the battlefield as of August 2014')},
 'threat_levels':['none','low','medium','high','extreme','varies','fixed'],
 'situations':sits,'excluded':excluded,'other_allowed_not_modeled':other_allowed}
LV={'none':0,'low':1,'medium':2,'high':3,'extreme':4}
for x in sits:
    if not any(sl.get('role')=='tank' for sl in x['party_template']): continue
    pm=LV.get(x['threat_profile']['physical_damage']['level']); mg=LV.get(x['threat_profile']['magic_damage']['level'])
    if mg is not None and mg>=3: x['traits_that_matter']['magic_tank']=1.5
    elif pm is not None and pm>=2 and (mg is None or mg<=2): x['traits_that_matter']['magic_tank']=-1.5
x_rule='magic_tank trait: +1.5 when magic_damage is high/extreme, -1.5 when physical damage is medium+ and magic is at most medium (scoring rule; Amchuchu is documented as a magic tank).'
doc['magic_tank_rule']=x_rule
json.dump(doc,open(OUT+'/situations.json','w'),indent=1,ensure_ascii=False)
print(len(sits),len(excluded))
