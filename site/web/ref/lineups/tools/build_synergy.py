#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import json,os,datetime
OUT=os.environ.get('LINEUP_OUT','/workspace/ffxi/lineup-work/out')
NOW=datetime.datetime.now().astimezone().isoformat(timespec='seconds')
BGT='https://www.bg-wiki.com/ffxi/Trusts#'; FX='https://ffxiclopedia.fandom.com/wiki/Trust:_'
def bg(sec,q): return {'wiki':'bg-wiki','url':BGT+sec.replace(' ','_'),'via':'BGWiki:Trusts section '+sec,'quote':q}
def fx(page,q): return {'wiki':'ffxiclopedia','url':FX+page.replace(' ','_'),'quote':q}
def se(url,q): return {'wiki':'sqex-forum','url':url,'quote':q}
SE5='http://forum.square-enix.com/ffxi/threads/40822-Freshly-Picked-Vana%E2%80%99diel-5-Digest?p=499745&viewfull=1#post499745'
SEDD='https://forum.square-enix.com/ffxi/threads/41421-DD-Trusts-are-terrible?p=508133&viewfull=1#post508133'
pairs=[
 {'id':'rainemard_curilla','members':['Rainemard','Curilla'],'type':'ability_link','basis':'sourced','strength':1.0,
  'effect':'Rainemard, who otherwise buffs only himself, also casts Haste/Phalanx/Refresh (and Phalanx II) on Curilla.',
  'sources':[bg('Curilla','Curilla: Rainemard casts [[Phalanx II]] (unlocked at level 75) only on Curilla and himself.'),fx('Rainemard','Casts spells on himself only. If Curilla is present, will cast Haste/Phalanx/Refresh on her.'),fx('Curilla','Synergy: Trust: Rainemard (her father) will cast Haste/Phalanx/Refresh on her.')]},
 {'id':'nashmeira_mnejing','members':['Nashmeira','Mnejing'],'type':'stat_bonus','basis':'sourced','strength':1.0,
  'effect':'Mnejing gets +10% defense and +10% enmity with Nashmeira (not Nashmeira II).',
  'sources':[bg('Mnejing','Nashmeira: Mnejing receives increased defense (+10%) and increased enmity (+10%) (not compatible with Nashmeira II).'),fx('Mnejing','Receives increased defense and increased enmity while Trust: Nashmeira is in the party.'),se(SE5,'Official synergy note cited by BG-Wiki and FFXIclopedia.')]},
 {'id':'nashmeira_ovjang','members':['Nashmeira','Ovjang'],'type':'stat_bonus','basis':'sourced','strength':1.0,
  'effect':'Ovjang gets -10% enmity and +10% magic damage with Nashmeira.',
  'sources':[bg('Ovjang','Nashmeira: Ovjang receives reduced enmity(-10%) and increased magic damage(+10%).'),fx('Ovjang','Receives reduced enmity and increased magic damage while Trust: Nashmeira is in the party.'),se(SE5,'Official synergy note cited by BG-Wiki and FFXIclopedia.')]},
 {'id':'apururu_ajido','members':['Apururu (UC)','Ajido-Marujido'],'type':'stat_bonus','basis':'sourced','strength':1.0,
  'effect':'Apururu (UC) gains +25% Cure Potency and prioritizes Ajido-Marujido for status removal, Haste and Devotion.',
  'sources':[bg('Apururu (UC)','Apururu will prioritize supporting her brother Ajido-Marujido. ... Apururu gains +25% Cure Potency Bonus.')]},
 {'id':'karaha_starsibyl','members':['Karaha-Baruha','Star Sibyl'],'type':'stat_bonus','basis':'sourced','strength':1.0,
  'effect':'Karaha-Baruha gains +2 MP/tick auto-refresh in combat and stronger weapon skills with Star Sibyl.',
  'sources':[bg('Karaha-Baruha','Star Sibyl: Karaha-Baruha gains an additional 2 MP/tick auto-refresh (3 MP/tick total) while engaged with a foe.'),fx('Karaha-Baruha','Gains an additional 2MP per tick Auto Refresh in combat when Trust: Star Sibyl is present, and his weapon skills (except Spirit Taker) get a boost from her Indi-Acumen.')]},
 {'id':'kingofhearts_shantotto','members':['King of Hearts','Shantotto'],'type':'ability_link','basis':'sourced','strength':0.75,
  'effect':'King of Hearts casts his full enhancing set on Shantotto and prioritizes her (not Shantotto II or D. Shantotto).',
  'sources':[bg('King of Hearts','Shantotto: King of Hearts uses the full range of his enhancing spells on Shantotto in the same way as on himself and his player and even prioritizes her over the player and himself. (Does not apply to Shantotto II or Domina Shantotto)')]},
 {'id':'ulmia_prishe','members':['Ulmia','Prishe'],'type':'ability_link','basis':'sourced','strength':1.0,
  'effect':'Prishe cures Ulmia at yellow HP; Ulmia gives Prishe Scherzo after heavy hits.',
  'sources':[bg('Prishe','Ulmia: Prishe and Ulmia will prioritize supporting each other ... Prishe will cast Cure spells on Ulmia at yellow (75%) HP.')]},
 {'id':'ulmia_prishe2','members':['Ulmia','Prishe II'],'type':'ability_link','basis':'sourced','strength':0.75,
  'effect':'Prishe II casts Cure I-IV only on Ulmia; with Ulmia present she uses Curaga at yellow HP.',
  'sources':[bg('Prishe II','Ulmia: Prishe II can cast Cure I - IV only on Ulmia.'),fx('Prishe II','Casts Cure Spells on Trust: Ulmia when she is below 75% HP (yellow). ... If you want her to cast it when they are in the yellow (<75%), put Trust: Ulmia in the party.')]},
 {'id':'lion_zeid','members':['Lion','Zeid'],'type':'stat_bonus','basis':'sourced','strength':1.0,
  'effect':'Lion and Zeid (and Aldo) gain a power boost from each other.',
  'sources':[bg('Zeid','Aldo/Lion/Zeid: When two or three of them are in a party together, they gain a power boost from each of the others in the party.'),se(SEDD,'Official synergy hint cited by BG-Wiki.')]},
 {'id':'tarutaru_meteor','members':['Kukki-Chebukki','Makki-Chebukki','Cherukiki'],'type':'group_ability','basis':'sourced','strength':1.0,'requires_all_members':True,
  'effect':'With all three present, Makki-Chebukki triggers Kukki-Chebukki\'s Meteor, boosted by Cherukiki; they share a small refresh from emotes.',
  'sources':[bg('Kukki-Chebukki','When all three are present, Makki-Chebukki can cause Kukki-Chebukki to cast [[Meteor]] by shouting "MEEE". Kukki-Chebukki and Cherukiki may join with "TEEE" and "ORRR!" which increases the damage of the spell.'),fx('Kukki-Chebukki','His Meteor damage is boosted when he shouts "Tee!" after Trust: Makki-Chebukki starts with "Meeeeee!" and Trust: Cherukiki ends with "Ooor!".')]},
 {'id':'mildaurion_tenzen','members':['Mildaurion','Tenzen'],'type':'skillchain_sequence','basis':'sourced','strength':1.0,
  'effect':'Tenzen closes Fragmentation with Amatsu: Tsukikage after Mildaurion\'s Light Blade; Mildaurion then tries to magic burst.',
  'sources':[fx('Tenzen',"Will use Amatsu: Tsukikage to create the Fragmentation skill chain if preceded by Trust: Mildaurion's weapon skill: Light Blade, after which Mildaurion will attempt to magic burst.")]},
 {'id':'joachim_ulmia','members':['Joachim','Ulmia'],'type':'ability_link','basis':'sourced','strength':0.5,
  'effect':'Joachim avoids duplicating Ulmia\'s songs and switches to Valor Minuet V / Knight\'s Minne V.',
  'sources':[bg('Joachim','Minuet: sometimes Ulmia plays both Marches, and Joachim does Valor Minuet V for his second song. Minne: when both Marches and Madrigals are performed by other Bards, Knight\'s Minne V.')]},
 # ---- interactions that involve trusts outside the original learned set (full-coverage pass, every Trust spell in res) ----
 {'id':'aldo_lion','members':['Aldo','Lion'],'type':'stat_bonus','basis':'sourced','strength':1.0,
  'effect':'Aldo gains an enhanced Dual Wield effect (level 20+) and Lion gains attack speed when both are present (Lion II does not count).',
  'sources':[bg('Aldo','Aldo/Lion/Zeid: When two or three of them are in a party together, they gain a power boost from each of the others in the party. Aldo gains an "enhances Dual Wield effect" bonus (Requires level 20 or greater). Lion gains an attack speed increase ~6%/~12%.'),
             fx('Aldo','Synergy: When teamed up with Lion (at level 20 minimum), he gains enhanced Dual Wield. With Zeid, he gains enhanced attack. Lion II and Zeid II do not work.'),se(SEDD,'Official synergy hint cited by BG-Wiki.')]},
 {'id':'aldo_zeid','members':['Aldo','Zeid'],'type':'stat_bonus','basis':'sourced','strength':1.0,
  'effect':'Aldo and Zeid gain a power boost from each other; Zeid gains an attack bonus (Zeid II does not count).',
  'sources':[bg('Aldo','Aldo/Lion/Zeid: When two or three of them are in a party together, they gain a power boost from each of the others in the party. ... Zeid gains an attack bonus ~10%/~20%.'),
             fx('Aldo','With Zeid, he gains enhanced attack. Lion II and Zeid II do not work.'),se(SEDD,'Official synergy hint cited by BG-Wiki.')]},
 {'id':'mumor_uka','members':['Mumor','Uka Totlihn'],'type':'stat_bonus','basis':'sourced','strength':1.0,
  'effect':'Mumor gains ~10% samba duration and Uka Totlihn ~10% waltz potency when both are present.',
  'sources':[bg('Mumor','Uka Totlihn: By summoning them both at the same time, the stats of the abilities they use will increase. Mumor gains ~10% enhanced samba duration. Uka gains ~10% enhanced waltz potency.'),
             fx('Mumor','Gains increased Samba effect duration with Trust: Uka Totlihn present'),fx('Uka Totlihn','Synergy: Gains enhanced waltz potency with Trust: Mumor.'),
             se('https://forum.square-enix.com/ffxi/threads/43262-%E2%80%9CFreshly-Picked-Vana%E2%80%99diel-9%E2%80%9D-Digest?p=515770&viewfull=1#post515770','Official synergy hint cited by BG-Wiki.')]},
 {'id':'trion_pieuje','members':['Trion','Pieuje (UC)'],'type':'ability_link','basis':'sourced','strength':0.5,
  'effect':'Pieuje (UC) casts Regen only on Trion and prioritizes Trion for Haste and -na spells.',
  'sources':[bg('Pieuje (UC)','Trion: Pieuje only uses Regen on Trion. Pieuje prioritizes Trion > Player > Others when casting Haste and -na Spells'),
             fx('Pieuje (UC)','Synergy: Casts Regen on his PLD brother Trion.')]},
 *[{'id':'rughadjeen_'+k,'members':['Rughadjeen',m],'type':'stat_bonus','basis':'sourced','strength':1.0,
    'effect':gain+' Rughadjeen has Damage Taken -29% in combat while another serpent general is present.',
    'sources':[bg('Rughadjeen','Mihli Aliapoh/Gadalar/Zazarg/Najelith: Rughadjeen empowers the other serpent generals. '+q+' When any other serpent generals are in the party, Rughadjeen has Damage Taken -29% while in combat with a foe.'),
               se('https://forum.square-enix.com/ffxi/threads/45544-Freshly-Picked-Vana-diel-14-Digest?p=535931&viewfull=1#post535931','Official synergy hint cited by BG-Wiki.')]}
   for k,m,gain,q in [('mihli','Mihli Aliapoh','Mihli Aliapoh gains +25% Cure Potency.','Mihli Aliapoh gains +25% Cure Potency increase.'),
                      ('gadalar','Gadalar','Gadalar gains +25 Magic Attack Bonus.','Gadalar gains +25 Magic Attack Bonus.'),
                      ('najelith','Najelith','Najelith gains +40 ranged accuracy and better Barrage accuracy.','Najelith gains +40 ranged accuracy and enhanced Barrage accuracy.'),
                      ('zazarg','Zazarg','Zazarg gains about 5-15% damage (the figure is marked uncertain on BG-Wiki).','Zazarg gains ~5-15% (?) damage.')]],
 {'id':'serpent_generals_all','members':['Rughadjeen','Mihli Aliapoh','Gadalar','Zazarg','Najelith'],'type':'group_ability','basis':'sourced','strength':0.5,'requires_all_members':True,
  'effect':'With all five serpent generals present, Rughadjeen\'s Enfire becomes Enlight.',
  'sources':[fx('Rughadjeen','Synergy: Enfire effect changes to Enlight when all 4 other serpent generals are present. Sentinel also only available with the other generals.')]},
 *[{'id':'chacharoon_'+k,'members':['Chacharoon',z],'type':'ability_link','basis':'sourced','strength':0.5,
    'effect':z+' can steal the attack bonus from Chacharoon\'s Tripe Gripe with Absorb-Attri.',
    'sources':[bg('Chacharoon','Zeid / Zeid II: Zeid can Absorb-Attri to steal the attack bonus granted by Chacharoon\'s Tripe Gripe.'),bg('Zeid II','Chacharoon: Zeid can Absorb-Attri to steal the attack bonus granted by Chacharoon\'s Tripe Gripe.')]}
   for k,z in [('zeid','Zeid'),('zeid2','Zeid II')]],
 {'id':'robel_kayeel','members':['Robel-Akbel','Kayeel-Payeel'],'type':'stat_bonus','basis':'sourced','strength':0.75,
  'effect':'Robel-Akbel and Kayeel-Payeel cast spells much more often together (BG-Wiki marks the Fast Cast explanation as uncertain).',
  'sources':[bg('Robel-Akbel','Kayeel-Payeel: Robel-Akbel and Kayeel-Payeel will cast spells much more frequently: improved Fast Cast effect (?)'),bg('Kayeel-Payeel','Robel-Akbel: Robel-Akbel and Kayeel-Payeel will cast spells much more frequently: improved Fast Cast effect (?)')]},
 {'id':'robel_karaha','members':['Robel-Akbel','Karaha-Baruha'],'type':'skillchain_sequence','basis':'sourced','strength':0.75,
  'effect':'Robel-Akbel opens skillchains when Karaha-Baruha is at 1000 TP.',
  'sources':[bg('Robel-Akbel','Karaha-Baruha: Robel-Akbel opens skillchains when Karaha-Baruha is at 1000 TP.')]},
 *[{'id':k,'members':[a,'Ygnas'],'type':'stat_bonus','basis':'sourced','strength':1.0,
    'effect':'Ygnas gains a full-time Indi-Refresh aura (2 MP/tick) with '+a+' present.',
    'sources':[bg('Ygnas','Arciela or Arciela II: Ygnas will gain a 2/tick Indi-Refresh.'),fx('Ygnas','Gains a full-time Indi-Refresh aura (2 MP/tick) if either Trust: Arciela or Trust: Arciela II are present.')]}
   for k,a in [('arciela_ygnas','Arciela'),('arciela2_ygnas','Arciela II')]],
 {'id':'darrcuiln_morimar','members':['Darrcuiln','Morimar'],'type':'ability_link','basis':'sourced','strength':0.5,
  'effect':'Darrcuiln and Morimar use TP moves more often together; Darrcuiln uses TP moves at 1000 TP whether or not Morimar can close a skillchain.',
  'sources':[bg('Darrcuiln','Morimar: Darrcuiln and Morimar will uses TP moves more often when summoned together. Darrcuiln will use TP moves with 1000 TP, regardless of whether Morimar is ready to complete a skillchain or not.')]},
 {'id':'ark_angels_all','members':['AAHM','AAEV','AAMR','AATT','AAGK'],'type':'group_ability','basis':'sourced','strength':1.0,'requires_all_members':True,
  'effect':'With all five Ark Angels present they gain a magic evasion bonus (BG-Wiki; its estimate of about 240 is marked unverified). FFXIclopedia describes it as a magic defense bonus.',
  'sources':[bg('Ark Angel HM','ArkEV / ArkHM / ArkMR / ArkGK / ArkTT: When all 5 Ark Angels are summoned, they possess a Magic Evasion bonus (see: Resist). Estimated 240 Magic Evasion (unverified), a 50% increase.'),
             fx('AAHM','Synergy: When all five Ark Angels trusts are present, they gain a bonus to magic defense (this is related to an update to Divine Might).'),
             se('https://forum.square-enix.com/ffxi/threads/53227','Official synergy hint cited by BG-Wiki.')]},
]
tag_pairs=[ # trust + any trust carrying a tag
 {'id':'mildaurion_vs_refreshers','trust':'Mildaurion','partner_tag_any':['refresh','refresh_ii'],'type':'anti_synergy','basis':'sourced','strength':-0.5,
  'effect':'Refresh casters waste time and MP refreshing Mildaurion, who casts no spells.',
  'sources':[fx('Mildaurion','Does not cast any spells at all, despite her high MP. ... Trusts with Refresh like Trust: Koru-Moru will waste time and MP casting it on her.')]},
 {'id':'naja_magic','trust':'Naja Salaheem','partner_tag_any':['nuke','magic_burst'],'type':'debuff_link','basis':'community_practice','strength':0.5,
  'effect':'Peacebreaker raises magic damage taken; the source calls her a good fit with offensive magic.',
  'sources':[fx('Naja Salaheem','Peacebreaker increases Magic Damage Taken on the target (~2x Magic Damage), making Naja a good fit with offensive magic jobs such as Rune Fencer.')]},
 {'id':'luzaf_dark_chains','trust':'Luzaf','partner_tag_any':['sc_partner'],'type':'skillchain_role','basis':'community_practice','strength':0.5,
  'effect':'Recommended for closing Distortion/Darkness chains with other trusts.',
  'sources':[bg('Luzaf','Great choice for closing [[Distortion]] and [[Darkness]] skillchains with other trusts due to not having access to [[Light]], [[Fusion]] or [[Fragmentation]] properties.')]},
 {'id':'ferreous_light_opener','trust':'Ferreous Coffin','partner_tag_any':['sc_partner'],'type':'skillchain_role','basis':'community_practice','strength':0.5,
  'effect':'Uses TP immediately; the source calls him good at starting Light skillchains.',
  'sources':[bg('Ferreous Coffin','Will use TP as soon as he gets it, so he is good at maintaining enemy [[Evasion Down]] and initiating Light skillchains.')]},
 {'id':'shantotto2_burst','trust':'Shantotto II','partner_tag_any':['sc_partner'],'type':'magic_burst_role','basis':'community_practice','strength':0.5,
  'effect':'Rated by the source as the strongest trust for magic bursting; needs skillchain partners to burst on.',
  'sources':[bg('Shantotto II','Due to all of these factors Shantotto is widely regarded as the absolute best trust available for magic damage and magic bursting.')]},
]
job_synergies=[
 {'id':'koru_haste2_jobs','trust':'Koru-Moru','jobs':['WAR','MNK','THF','PLD','DRK','BST','SAM','NIN','DRG','BLU','PUP','DNC','RUN'],'effect':'Casts Haste II on these main jobs.','basis':'sourced','strength':1.0,
  'sources':[bg('Koru-Moru',"Haste II: WAR, MNK, THF, PLD, DRK, BST, SAM, NIN, DRG, BLU, PUP, DNC, RUN")]},
 {'id':'koru_refresh2_jobs','trust':'Koru-Moru','jobs':['WHM','BLM','RDM','PLD','SMN','GEO','RUN','SCH'],'effect':'Casts Refresh II on these main jobs (or any WHM subjob).','basis':'sourced','strength':1.0,
  'sources':[bg('Koru-Moru','Refresh II: WHM, BLM, RDM, PLD, SMN, GEO, RUN, SCH*, or any character with WHM subjob.')]},
 {'id':'koru_flurry2_jobs','trust':'Koru-Moru','jobs':['RNG','COR'],'effect':'Casts Flurry II on these main jobs.','basis':'sourced','strength':1.0,
  'sources':[bg('Koru-Moru','Flurry II: RNG, COR')]},
 {'id':'ulmia_ballad_jobs','trust':'Ulmia','jobs':['WHM','BLM','RDM','SMN','GEO','SCH'],'effect':'Pianissimo Ballad on the player for these main jobs. The wikis say under 75% MP; observed in play she sings it later, at about 50% MP (player observation, not a documented value).','observed':{'player_mp_pct':50,'approx':True,'basis':'player_observation','note':'Observed in play: Ballad comes later than at 75% MP, at about 50%. Not documented on BG-Wiki or FFXIclopedia.'},'basis':'sourced','strength':0.75,
  'sources':[bg('Ulmia',"Ballad if the player's MP is under 75% and main job is WHM, BLM, RDM, SMN, GEO, or SCH.")]},
 {'id':'ulmia_prelude_jobs','trust':'Ulmia','jobs':['RNG','COR'],'effect':'Pianissimo Prelude and Minuet on the player for these main jobs.','basis':'sourced','strength':0.75,
  'sources':[bg('Ulmia','Prelude and Minuet if main job is RNG or COR.')]},
 {'id':'mayakov_cure_jobs','trust':'Mayakov','jobs':['WHM','RDM','SCH','PLD'],'effect':'Uses Haste Samba instead of Drain Samba when a party member is on one of these main jobs.','basis':'sourced','strength':0.5,
  'sources':[bg('Mayakov','Uses [[Haste Samba]] when another party member is on a main job with access to [[Cure]] (WHM,RDM,SCH,PLD) or when the enemy is undead, otherwise uses [[Drain Samba]].')]},
 {'id':'naja_magic_jobs','trust':'Naja Salaheem','jobs':['RUN'],'effect':'Peacebreaker raises magic damage taken; the source names Rune Fencer as an example of a good fit (other magic jobs are not listed, so they are not encoded).','basis':'community_practice','strength':0.5,
  'sources':[fx('Naja Salaheem','Peacebreaker increases Magic Damage Taken on the target (~2x Magic Damage), making Naja a good fit with offensive magic jobs such as Rune Fencer.')]},
]
REF=os.environ.get('LINEUP_REF','/workspace/ffxi-site/site/web/ref')
known={r['en'] for r in json.load(open(REF+'/trusts.json'))['records']}  # every Trust spell in res
for p in pairs: assert all(m in known for m in p['members']),p
for p in tag_pairs+job_synergies: assert p['trust'] in known,p
assert len({p['id'] for p in pairs+tag_pairs+job_synergies})==len(pairs+tag_pairs+job_synergies)
def cnt(lst,b): return sum(1 for p in lst if p['basis']==b)
doc={'schema':'ffxi-ref/1','dataset':'lineup-synergy-pairs','generatedAt':NOW,'generator':{'tool':'tools/lineups/build_synergy.py','version':'1.0'},
 'note':'Documented trust interactions among all trusts in ref/trusts.json (every Trust spell in res); a lineup only uses the ones the character has learned. basis=sourced: the wiki/forum states the interaction as behavior. basis=community_practice: the wiki states a recommendation/opinion; weighted lower. Scoring multipliers are in scoring_weights.json.',
 'pairs':pairs,'tag_pairs':tag_pairs,'job_synergies':job_synergies,
 'counts':{'pairs_sourced':cnt(pairs,'sourced'),'pairs_community':cnt(pairs,'community_practice'),'tag_pairs_sourced':cnt(tag_pairs,'sourced'),'tag_pairs_community':cnt(tag_pairs,'community_practice'),
   'job_synergies_sourced':cnt(job_synergies,'sourced'),'job_synergies_community':cnt(job_synergies,'community_practice')}}
json.dump(doc,open(OUT+'/synergy_pairs.json','w'),indent=1,ensure_ascii=False)
print(doc['counts'])
