# Trust lineup generator: scoring spec

This document lives at `docs/scoring_spec.md`. The JSON the site reads stays in `web/ref/lineups/` and is shipped in the release zip. The Python builders and validation helpers listed below stay in the source repository and are not in the zip.

Retail FFXI only. This file and `scoring_weights.json` describe how the Lineups tab ranks trust parties. The weights are design choices, not game data. Game facts (trust abilities, content rules, synergies) come from the JSON files, and each fact there cites FFXIclopedia, BG-Wiki or the Square Enix forums.

## Files in `web/ref/lineups/`

| File | Contents |
|---|---|
| `situations.json` | Content where trusts are allowed: party template, threat profile, `traits_that_matter` and `need_weights`. Also an `excluded` list (no trusts, conflicting sources, or not solo-enterable) and `other_allowed_not_modeled`. |
| `trust_features.json` | One record per trust in `ref/trusts.json` (every Trust spell; the site narrows it to the character's learned trusts): role, job/subjob, `character_id`, `unity_concord`, tags (each lists source `ffx` and/or `bg`), `self_only_buffs`, weapon skills with skillchain properties, and source URLs. It also holds the hard rules with quotes. |
| `tags.json` | The controlled tag vocabulary with definitions, plus `needs`, which groups tags into party functions. |
| `job_profiles.json` | All 22 jobs at Lv99: `covers` (full/partial), `gaps`, `mp_user`, ability tags and sources. |
| `synergy_pairs.json` | Documented trust-trust pairs, trust + tag pairs, and trust + player-job reactions. Each has a basis (`sourced` or `community_practice`) and a URL. |
| `scoring_weights.json` | The weights below, the exclusive-buff list, the search settings, the positional categories used by Swap and the farming modes. |
| `scoring_factors.json` | Per-trust factor data for the weights added in v2: Refresh reach per target (always / conditional / emergency), AoE fragility, innate damage taken while tanking, AoE pull risk and the per-situation pull-risk levels, and the level at which each job learns Refresh, Refresh II and Refresh III (BG-Wiki, one source URL per value). Its `coverage` block records that every trust was checked and why some documented effects were left out. |
| `reference_scorer.py` | Source repository only (not in the release zip). Reference implementation (Python 3, standard library only). Run `python3 reference_scorer.py RDM ambuscade_normal [--exclude "Name,Name"] [--mode standard|mass|linking] [--status status.json] [--trusts trusts.json] [--json]`. It overlays `weights.json` (or the file named by `$LINEUP_WEIGHTS`) on the defaults, like the site. `--batch FILE` scores a list of cases with the defaults plus each case's weights (the parity test uses it). |
| `validate.py`, `validation_results.json`, `validation.md` | Source repository only (not in the release zip). Validation cases and their results. |
| `tools/` | Source repository only (not in the release zip). The builders that regenerate the JSON from cached wiki API responses. |

## Hard constraints (filter, never traded off)

1. **Learned trusts only**: `trust_features.json` matches `ref/trusts.json` one for one (every Trust spell); the pool is the records the character has learned (all records when no learned set is given). A trust whose role no source states has `role: null` and fills no role slot.
2. **5 trusts plus the player** (FFXIclopedia Alter Egos: five after "Rhapsody in Crimson").
3. **One trust per `character_id`.** Alter versions of the same person share an id: Zeid/Zeid II, Lion/Lion II, Prishe/Prishe II, Shantotto/Shantotto II, Excenmille/Excenmille [S], Nashmeira/Nashmeira II, Tenzen/Tenzen II, Lilisette/Lilisette II. D. Shantotto is its own character. Sources: BG-Wiki Category:Trust and FFXIclopedia Alter Egos, quoted in `trust_features.json > rules.same_character`.
4. **At most one Unity Concord trust** (`unity_concord: true`; BG-Wiki Category:Trust).
5. **Situation constraints**: `constraints.ban_unity_concord` (Odyssey Sheol Gaol) removes UC trusts. `trust_lockout_battles` means the UI should pass trusts already used in the current Gaol run as `exclude`.
6. **User exclusions**: `exclude` removes trusts that are not available right now. UC trusts can disappear when accolades lapse (BG-Wiki), so the UI should offer this toggle.

## Party template and the healer slot

Each situation has 6 slots. Slot 0 is the player; slots 1-5 each have `role`, `required`, `accept_roles` (trust roles) and `require_any_tags`.
- Solo templates have a **dedicated healer slot**: `required: true`, role Healer, tags `cure_tier_5`, `cure_tier_6` or `curaga`. Domain Invasion has no tank slot because it is a large multi-party target.
- If the player job fully covers **tank** (PLD, NIN, RUN per `job_profiles.json`), the tank slot becomes an optional flex slot, and any trust tank counts as an extra tank (penalized).
- If the player job fully covers **healing** (WHM), the healer slot becomes an optional flex slot.
- Trusts are assigned to slots by the best permutation (maximum role fit).

## Score

`score = role_fit + trait_match + gap_coverage + redundancy + synergy + derived_synergy + survivability + aoe_pull`

| Component | Weight key | Value | Rule |
|---|---|---|---|
| Role fit | `role_fit` | 10 | Trust role is in the slot's `accept_roles`. |
| Slot tag match | `slot_tag_match` | 4 | Role fits and the trust has one of the slot's `require_any_tags`. |
| Missing required slot | `required_slot_missing` | -40 | A required slot (healer; tank unless the player tanks) has no qualifying trust. |
| Situation trait, first provider | `trait_first_provider` | 1.0 x trait weight | First provider of each tag in `traits_that_matter`. If the player job has the tag, the player is the first provider. |
| Situation trait, extra provider | `trait_extra_provider` | 0.25 x trait weight | Each further provider. |
| Job gap covered | `gap_full` | 4 x need weight x level | A need in the job's `gaps`, filled at 1.0 (full) or 0.5 (partial). |
| Job partial need topped up | `gap_partial_job` | 1.5 x need weight x level | The job covers this need only partially. |
| Partial provider factor | `partial_provider_factor` | 0.5 | Credit for a trust that meets a need only through `partial` tags. |
| Redundant exclusive buff | `redundant_exclusive_buff` | -3 per extra | Same exclusive buff (Haste II, Refresh II, March, Madrigal, the same roll, Indi, etc.) from 2+ sources, counting the player job. |
| Extra tank | `extra_tank` | -8 per extra | More than one tank, counting a tanking player job. |
| Extra healer | `extra_healer_beyond_2` | -8 per extra | More than two Healer-role trusts. |
| **Synergy base** | `synergy_base` | 3 | Points per documented pair: base x strength x basis multiplier. |
| **Synergy multiplier: sourced** | `synergy_sourced_multiplier` | 1.0 | The source states the interaction as game behavior. |
| **Synergy multiplier: community practice** | `synergy_community_multiplier` | 0.4 | The source states a recommendation or opinion; always lower than sourced. |
| Job synergy base | `job_synergy_base` | 2 | The trust documents a reaction to the player's main job (e.g. Koru-Moru's Haste II/Refresh II job lists). Uses the same basis multipliers. |
| Refresh supply vs MP users | `refresh_per_mp_user` | 1.5 per MP user reached, cap 4 | Per target: each MP user counts once, at the best reach any supplier in the party has for it (see Refresh reach below). MP users are Healer/Offensive Caster trusts, caster-job trusts outside melee roles, and the player if `mp_user`. |
| Conditional refresh share | `refresh_conditional_factor` | 0.5 | Reach that depends on a condition (e.g. Ulmia's Ballad needs the player's MP to drop). |
| Emergency refresh share | `refresh_emergency_factor` | 0.25 | Reach only in an emergency (e.g. Devotion at low MP). |
| Own Refresh from the support job | `refresh_subjob_factor` | 0.5 | Share of the player's own Refresh when it comes from the support job (see Player's own Refresh below). |
| AoE-fragile trust | `fragile_aoe` | -2 x threat level | Documented as fragile to enemy AoE (`scoring_factors.json > aoe_fragility`), scaled by the situation's AoE threat. |
| Tank innate damage taken | `tank_innate_dt_per_10pct` | 1.0 per 10% | A trust in the tank slot with a documented innate damage-taken reduction. |
| AoE pull risk | `aoe_pull_risk` | -3 x strength x pull-risk level | A trust whose documented AoE attacks can pull nearby monsters, in open-field situations only. The level comes from `scoring_factors.json > aoe_pull.pull_risk.levels` (community practice) or the farming mode. |
| Skillchain pair | `sc_pair_bonus` | 3 x `need_weights.sc_support` | 2+ trusts tagged `sc_partner`. |
| Burst on chains | `mb_with_chain_bonus` | 2 x max(`mb_damage` need, 0.5) | A `magic_burst` trust plus 2+ `sc_partner` trusts. |

### Refresh reach (per target)

Each supplier in `scoring_factors.json > refresh_reach` lists whom it reaches: the player (by main job, and for Koru-Moru and Arciela II also "any character with WHM subjob", BG-Wiki Trusts), trusts by role or job, and how (`always` = 1, `conditional` = `refresh_conditional_factor`, `emergency` = `refresh_emergency_factor`). Each MP user counts once at the best reach. Ulmia's Ballad on the player is conditional: the wikis say under 75% MP; players observe it at about 50% MP. That 50% is stored as a player observation (`trigger.basis: player_observation`), not as a documented value.

### Player's own Refresh

The player's own Refresh comes first and lowers what a trust's Refresh on the player is worth (credit `c`, the player's refresh gap and the player's share of Refresh coverage are multiplied by `1 - c`):

1. **Main job**: full credit (`c = 1`) when the main job learns Refresh at or below the character's main job level.
2. **Support job**: `c = refresh_subjob_factor` when the support job learns it at or below the support job level.
3. Otherwise `c = 0`. A level that is not confirmed gives no credit (never guessed).

Learn levels (BG-Wiki Spell/Job Level tables): Refresh: Red Mage 41, Rune Fencer 62 ([Refresh](https://www.bg-wiki.com/ffxi/Refresh)); Refresh II: Red Mage 82 ([Refresh II](https://www.bg-wiki.com/ffxi/Refresh_II)); Refresh III: Red Mage, job point gift at 1200 job points ([Refresh III](https://www.bg-wiki.com/ffxi/Refresh_III)). No other job learns any tier.

Levels come from the character's `status.json` at run time (`scoring_factors.json > job_levels`):

- **Selected job:** `jobLevels[abbr]` (entries with only an `id` are matched through the Windower job-id table). `mainJob.level` is used only when the selected job is the current main job and `jobLevels` lacks it. Otherwise the level is **unknown**: the Lv99 job profile is assumed and the page says so. Level 0 means the job is not unlocked; the page says so and there is no support job.
- **Support job:** the character's current `subJob`. For the current main job its captured level is used as is (it already includes any Master Level raise). For any other job it is capped at half the selected job's level, rounded down ([BG-Wiki: Support Job](https://www.bg-wiki.com/ffxi/Support_Job), revid 713554: "their level is limited to half that of the main job (rounded down)"), starting from the support job's own `jobLevels` entry, else the captured level. With the selected job's level unknown, the captured level is used as is and labelled. Master Level raises are not applied to other jobs (the status file records them for the current main job only).
- Without character data the job profile (Lv99) is used.
- The levels decide the player's own Refresh credit. Job profiles and trust data are still Lv99 data.

### Farming modes

`scoring_weights.json > farming_modes` changes only the pull-risk level, and only in open-field situations (those with a level in `aoe_pull.pull_risk.levels`):

| Mode | Pull-risk level | Effect |
|---|---|---|
| `standard` (Situation default) | the situation's own level | default |
| `mass` (Mass farming) | -1.0 | AoE that would pull more monsters counts as a plus |
| `linking` (Linking camps / dungeons) | 1.5 | the AoE pull penalty is 1.5x as strong |

Battlefields and other closed content ignore the mode.

### Swap

Any pick can be swapped for another learned trust in the same positional category (`positional_categories`: tank = Tank; healer = Healer; support = Support, Special; damage = Melee Fighter, Ranged Fighter, Offensive Caster) as long as the lineup stays legal. The swapped lineup is scored with the same rules (best slot assignment), and the page shows the per-part change.

Anti-synergies use a negative strength, e.g. Mildaurion with Refresh casters (FFXIclopedia: they waste MP on her).

The `magic_tank` trait rule (`situations.json > magic_tank_rule`): +1.5 when the content's magic damage is high or extreme, -1.5 when physical damage is medium or higher and magic is at most medium. Only Amchuchu is tagged, from BG-Wiki ("her role as a magic tank").

## Output: 3 lineups per job + situation

1. **Candidates**: for each slot, the top `per_slot_candidates` trusts by solo value (role fit + trait weights + gap coverage), plus documented synergy partners of any candidate whose role fits that slot.
2. **Scoring**: score every valid product combination. Then run local search on the top 20: swap one member for any pool trust, with best slot re-assignment, repeated `local_search_passes` times.
3. **Picking**: pick greedily by score, keeping only lineups that differ from every earlier pick by at least `min_difference` (2) trusts. Ties are broken by sorted names, so the output is deterministic.
4. **Reasons**: each pick gets a one-line reason: role, job/subjob and slot, then up to six drivers (situation tags it is first to provide, `covers <need>`, synergy ids, `refresh for N MP users`). Map tag ids to labels with `tags.json`.

The search is a heuristic and does not guarantee the global optimum. It is deterministic and takes about 4-5 s per case in Python. A JS port can use the same steps.

## Synergy pairs table

Counts: 29 trust pairs sourced / 0 community practice; 1 trust+tag pair sourced / 4 community practice; 6 trust+job reactions sourced / 1 community practice. Total: **36 sourced, 5 community practice**.

| Kind | Members | Type | Basis | Strength | Effect | Source |
|---|---|---|---|---|---|---|
| pair | Rainemard + Curilla | ability_link | sourced | 1.0 | Rainemard, who otherwise buffs only himself, also casts Haste/Phalanx/Refresh (and Phalanx II) on Curilla. | [link](https://www.bg-wiki.com/ffxi/Trusts#Curilla) |
| pair | Nashmeira + Mnejing | stat_bonus | sourced | 1.0 | Mnejing gets +10% defense and +10% enmity with Nashmeira (not Nashmeira II). | [link](https://www.bg-wiki.com/ffxi/Trusts#Mnejing) |
| pair | Nashmeira + Ovjang | stat_bonus | sourced | 1.0 | Ovjang gets -10% enmity and +10% magic damage with Nashmeira. | [link](https://www.bg-wiki.com/ffxi/Trusts#Ovjang) |
| pair | Apururu (UC) + Ajido-Marujido | stat_bonus | sourced | 1.0 | Apururu (UC) gains +25% Cure Potency and prioritizes Ajido-Marujido for status removal, Haste and Devotion. | [link](https://www.bg-wiki.com/ffxi/Trusts#Apururu_(UC)) |
| pair | Karaha-Baruha + Star Sibyl | stat_bonus | sourced | 1.0 | Karaha-Baruha gains +2 MP/tick auto-refresh in combat and stronger weapon skills with Star Sibyl. | [link](https://www.bg-wiki.com/ffxi/Trusts#Karaha-Baruha) |
| pair | King of Hearts + Shantotto | ability_link | sourced | 0.75 | King of Hearts casts his full enhancing set on Shantotto and prioritizes her (not Shantotto II or D. Shantotto). | [link](https://www.bg-wiki.com/ffxi/Trusts#King_of_Hearts) |
| pair | Ulmia + Prishe | ability_link | sourced | 1.0 | Prishe cures Ulmia at yellow HP; Ulmia gives Prishe Scherzo after heavy hits. | [link](https://www.bg-wiki.com/ffxi/Trusts#Prishe) |
| pair | Ulmia + Prishe II | ability_link | sourced | 0.75 | Prishe II casts Cure I-IV only on Ulmia; with Ulmia present she uses Curaga at yellow HP. | [link](https://www.bg-wiki.com/ffxi/Trusts#Prishe_II) |
| pair | Lion + Zeid | stat_bonus | sourced | 1.0 | Lion and Zeid (and Aldo) gain a power boost from each other. | [link](https://www.bg-wiki.com/ffxi/Trusts#Zeid) |
| pair | Kukki-Chebukki + Makki-Chebukki + Cherukiki | group_ability | sourced | 1.0 | With all three present, Makki-Chebukki triggers Kukki-Chebukki's Meteor, boosted by Cherukiki; they share a small refresh from emotes. | [link](https://www.bg-wiki.com/ffxi/Trusts#Kukki-Chebukki) |
| pair | Mildaurion + Tenzen | skillchain_sequence | sourced | 1.0 | Tenzen closes Fragmentation with Amatsu: Tsukikage after Mildaurion's Light Blade; Mildaurion then tries to magic burst. | [link](https://ffxiclopedia.fandom.com/wiki/Trust:_Tenzen) |
| pair | Joachim + Ulmia | ability_link | sourced | 0.5 | Joachim avoids duplicating Ulmia's songs and switches to Valor Minuet V / Knight's Minne V. | [link](https://www.bg-wiki.com/ffxi/Trusts#Joachim) |
| pair | Aldo + Lion | stat_bonus | sourced | 1.0 | Aldo gains an enhanced Dual Wield effect (level 20+) and Lion gains attack speed when both are present (Lion II does not count). | [link](https://www.bg-wiki.com/ffxi/Trusts#Aldo) |
| pair | Aldo + Zeid | stat_bonus | sourced | 1.0 | Aldo and Zeid gain a power boost from each other; Zeid gains an attack bonus (Zeid II does not count). | [link](https://www.bg-wiki.com/ffxi/Trusts#Aldo) |
| pair | Mumor + Uka Totlihn | stat_bonus | sourced | 1.0 | Mumor gains ~10% samba duration and Uka Totlihn ~10% waltz potency when both are present. | [link](https://www.bg-wiki.com/ffxi/Trusts#Mumor) |
| pair | Trion + Pieuje (UC) | ability_link | sourced | 0.5 | Pieuje (UC) casts Regen only on Trion and prioritizes Trion for Haste and -na spells. | [link](https://www.bg-wiki.com/ffxi/Trusts#Pieuje_(UC)) |
| pair | Rughadjeen + Mihli Aliapoh | stat_bonus | sourced | 1.0 | Mihli Aliapoh gains +25% Cure Potency. Rughadjeen has Damage Taken -29% in combat while another serpent general is present. | [link](https://www.bg-wiki.com/ffxi/Trusts#Rughadjeen) |
| pair | Rughadjeen + Gadalar | stat_bonus | sourced | 1.0 | Gadalar gains +25 Magic Attack Bonus. Rughadjeen has Damage Taken -29% in combat while another serpent general is present. | [link](https://www.bg-wiki.com/ffxi/Trusts#Rughadjeen) |
| pair | Rughadjeen + Najelith | stat_bonus | sourced | 1.0 | Najelith gains +40 ranged accuracy and better Barrage accuracy. Rughadjeen has Damage Taken -29% in combat while another serpent general is present. | [link](https://www.bg-wiki.com/ffxi/Trusts#Rughadjeen) |
| pair | Rughadjeen + Zazarg | stat_bonus | sourced | 1.0 | Zazarg gains about 5-15% damage (the figure is marked uncertain on BG-Wiki). Rughadjeen has Damage Taken -29% in combat while another serpent general is present. | [link](https://www.bg-wiki.com/ffxi/Trusts#Rughadjeen) |
| pair | Rughadjeen + Mihli Aliapoh + Gadalar + Zazarg + Najelith | group_ability | sourced | 0.5 | With all five serpent generals present, Rughadjeen's Enfire becomes Enlight. | [link](https://ffxiclopedia.fandom.com/wiki/Trust:_Rughadjeen) |
| pair | Chacharoon + Zeid | ability_link | sourced | 0.5 | Zeid can steal the attack bonus from Chacharoon's Tripe Gripe with Absorb-Attri. | [link](https://www.bg-wiki.com/ffxi/Trusts#Chacharoon) |
| pair | Chacharoon + Zeid II | ability_link | sourced | 0.5 | Zeid II can steal the attack bonus from Chacharoon's Tripe Gripe with Absorb-Attri. | [link](https://www.bg-wiki.com/ffxi/Trusts#Chacharoon) |
| pair | Robel-Akbel + Kayeel-Payeel | stat_bonus | sourced | 0.75 | Robel-Akbel and Kayeel-Payeel cast spells much more often together (BG-Wiki marks the Fast Cast explanation as uncertain). | [link](https://www.bg-wiki.com/ffxi/Trusts#Robel-Akbel) |
| pair | Robel-Akbel + Karaha-Baruha | skillchain_sequence | sourced | 0.75 | Robel-Akbel opens skillchains when Karaha-Baruha is at 1000 TP. | [link](https://www.bg-wiki.com/ffxi/Trusts#Robel-Akbel) |
| pair | Arciela + Ygnas | stat_bonus | sourced | 1.0 | Ygnas gains a full-time Indi-Refresh aura (2 MP/tick) with Arciela present. | [link](https://www.bg-wiki.com/ffxi/Trusts#Ygnas) |
| pair | Arciela II + Ygnas | stat_bonus | sourced | 1.0 | Ygnas gains a full-time Indi-Refresh aura (2 MP/tick) with Arciela II present. | [link](https://www.bg-wiki.com/ffxi/Trusts#Ygnas) |
| pair | Darrcuiln + Morimar | ability_link | sourced | 0.5 | Darrcuiln and Morimar use TP moves more often together; Darrcuiln uses TP moves at 1000 TP whether or not Morimar can close a skillchain. | [link](https://www.bg-wiki.com/ffxi/Trusts#Darrcuiln) |
| pair | AAHM + AAEV + AAMR + AATT + AAGK | group_ability | sourced | 1.0 | With all five Ark Angels present they gain a magic evasion bonus (BG-Wiki; its estimate of about 240 is marked unverified). FFXIclopedia describes it as a magic defense bonus. | [link](https://www.bg-wiki.com/ffxi/Trusts#Ark_Angel_HM) |
| trust+tag | Mildaurion + any refresh/refresh_ii | anti_synergy | sourced | -0.5 | Refresh casters waste time and MP refreshing Mildaurion, who casts no spells. | [link](https://ffxiclopedia.fandom.com/wiki/Trust:_Mildaurion) |
| trust+tag | Naja Salaheem + any nuke/magic_burst | debuff_link | community_practice | 0.5 | Peacebreaker raises magic damage taken; the source calls her a good fit with offensive magic. | [link](https://ffxiclopedia.fandom.com/wiki/Trust:_Naja_Salaheem) |
| trust+tag | Luzaf + any sc_partner | skillchain_role | community_practice | 0.5 | Recommended for closing Distortion/Darkness chains with other trusts. | [link](https://www.bg-wiki.com/ffxi/Trusts#Luzaf) |
| trust+tag | Ferreous Coffin + any sc_partner | skillchain_role | community_practice | 0.5 | Uses TP immediately; the source calls him good at starting Light skillchains. | [link](https://www.bg-wiki.com/ffxi/Trusts#Ferreous_Coffin) |
| trust+tag | Shantotto II + any sc_partner | magic_burst_role | community_practice | 0.5 | Rated by the source as the strongest trust for magic bursting; needs skillchain partners to burst on. | [link](https://www.bg-wiki.com/ffxi/Trusts#Shantotto_II) |
| trust+job | Koru-Moru + WAR,MNK,THF,PLD,DRK,BST,SAM,NIN,DRG,BLU,PUP,DNC,RUN | job_reaction | sourced | 1.0 | Casts Haste II on these main jobs. | [link](https://www.bg-wiki.com/ffxi/Trusts#Koru-Moru) |
| trust+job | Koru-Moru + WHM,BLM,RDM,PLD,SMN,GEO,RUN,SCH | job_reaction | sourced | 1.0 | Casts Refresh II on these main jobs (or any WHM subjob). | [link](https://www.bg-wiki.com/ffxi/Trusts#Koru-Moru) |
| trust+job | Koru-Moru + RNG,COR | job_reaction | sourced | 1.0 | Casts Flurry II on these main jobs. | [link](https://www.bg-wiki.com/ffxi/Trusts#Koru-Moru) |
| trust+job | Ulmia + WHM,BLM,RDM,SMN,GEO,SCH | job_reaction | sourced | 0.75 | Pianissimo Ballad on the player for these main jobs. The wikis say under 75% MP; observed in play she sings it later, at about 50% MP (player observation, not a documented value). | [link](https://www.bg-wiki.com/ffxi/Trusts#Ulmia) |
| trust+job | Ulmia + RNG,COR | job_reaction | sourced | 0.75 | Pianissimo Prelude and Minuet on the player for these main jobs. | [link](https://www.bg-wiki.com/ffxi/Trusts#Ulmia) |
| trust+job | Mayakov + WHM,RDM,SCH,PLD | job_reaction | sourced | 0.5 | Uses Haste Samba instead of Drain Samba when a party member is on one of these main jobs. | [link](https://www.bg-wiki.com/ffxi/Trusts#Mayakov) |
| trust+job | Naja Salaheem + RUN | job_reaction | community_practice | 0.5 | Peacebreaker raises magic damage taken; the source names Rune Fencer as an example of a good fit (other magic jobs are not listed, so they are not encoded). | [link](https://ffxiclopedia.fandom.com/wiki/Trust:_Naja_Salaheem) |

## Basis labels

- `sourced`: a wiki or forum states it as game behavior.
- `community_practice`: a common habit or a wiki recommendation. It is shown as such and never as fact, and synergies with this basis are weighted lower.
- `player_observation`: seen in play, not documented (Ulmia's Ballad at about 50% MP). Shown as such.
- `confirmed: false`: not verified. Examples: the exemplar camp, NM camp and dungeon link camp situations, RUN Refresh target scope, and the Limbus/Meeble Burrows source conflicts in `excluded`.
