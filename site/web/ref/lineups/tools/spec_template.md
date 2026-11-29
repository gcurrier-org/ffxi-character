# Trust lineup generator: scoring spec

Retail FFXI only. This file and `scoring_weights.json` describe how the Lineups tab ranks trust parties. The weights are design choices, not game data. Game facts (trust abilities, content rules, synergies) come from the JSON files, and each fact there cites FFXIclopedia, BG-Wiki or the Square Enix forums.

## Files (all in `ref/lineups/`)

| File | Contents |
|---|---|
| `situations.json` | Content where trusts are allowed: party template, threat profile, `traits_that_matter` and `need_weights`. Also an `excluded` list (no trusts, conflicting sources, or not solo-enterable) and `other_allowed_not_modeled`. |
| `trust_features.json` | One record per learned trust (from `ref/trusts.json`): role, job/subjob, `character_id`, `unity_concord`, tags (each lists source `ffx` and/or `bg`), `self_only_buffs`, weapon skills with skillchain properties, and source URLs. It also holds the hard rules with quotes. |
| `tags.json` | The controlled tag vocabulary with definitions, plus `needs`, which groups tags into party functions. |
| `job_profiles.json` | All 22 jobs at Lv99: `covers` (full/partial), `gaps`, `mp_user`, ability tags and sources. |
| `synergy_pairs.json` | Documented trust-trust pairs, trust + tag pairs, and trust + player-job reactions. Each has a basis (`sourced` or `community_practice`) and a URL. |
| `scoring_weights.json` | The weights below, the exclusive-buff list and the search settings. |
| `reference_scorer.py` | Reference implementation (Python 3, standard library only). Run `python3 reference_scorer.py RDM ambuscade_normal [--exclude "Name,Name"] [--json]`. |
| `validate.py`, `validation_results.json`, `validation.md` | Validation cases and their results. |
| `tools/` | The builders that regenerate the JSON from cached wiki API responses. |

## Hard constraints (filter, never traded off)

1. **Learned trusts only**: the pool is the `trust_features.json` records, which match `ref/trusts.json` one for one.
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

`score = role_fit + trait_match + gap_coverage + redundancy + synergy + derived_synergy`

| Component | Weight key | Value | Rule |
|---|---|---|---|
| Role fit | `role_fit` | {W[role_fit]} | Trust role is in the slot's `accept_roles`. |
| Slot tag match | `slot_tag_match` | {W[slot_tag_match]} | Role fits and the trust has one of the slot's `require_any_tags`. |
| Missing required slot | `required_slot_missing` | {W[required_slot_missing]} | A required slot (healer; tank unless the player tanks) has no qualifying trust. |
| Situation trait, first provider | `trait_first_provider` | {W[trait_first_provider]} x trait weight | First provider of each tag in `traits_that_matter`. If the player job has the tag, the player is the first provider. |
| Situation trait, extra provider | `trait_extra_provider` | {W[trait_extra_provider]} x trait weight | Each further provider. |
| Job gap covered | `gap_full` | {W[gap_full]} x need weight x level | A need in the job's `gaps`, filled at 1.0 (full) or 0.5 (partial). |
| Job partial need topped up | `gap_partial_job` | {W[gap_partial_job]} x need weight x level | The job covers this need only partially. |
| Partial provider factor | `partial_provider_factor` | {W[partial_provider_factor]} | Credit for a trust that meets a need only through `partial` tags. |
| Redundant exclusive buff | `redundant_exclusive_buff` | {W[redundant_exclusive_buff]} per extra | Same exclusive buff (Haste II, Refresh II, March, Madrigal, the same roll, Indi, etc.) from 2+ sources, counting the player job. |
| Extra tank | `extra_tank` | {W[extra_tank]} per extra | More than one tank, counting a tanking player job. |
| Extra healer | `extra_healer_beyond_2` | {W[extra_healer_beyond_2]} per extra | More than two Healer-role trusts. |
| **Synergy base** | `synergy_base` | {W[synergy_base]} | Points per documented pair: base x strength x basis multiplier. |
| **Synergy multiplier: sourced** | `synergy_sourced_multiplier` | {W[synergy_sourced_multiplier]} | The source states the interaction as game behavior. |
| **Synergy multiplier: community practice** | `synergy_community_multiplier` | {W[synergy_community_multiplier]} | The source states a recommendation or opinion; always lower than sourced. |
| Job synergy base | `job_synergy_base` | {W[job_synergy_base]} | The trust documents a reaction to the player's main job (e.g. Koru-Moru's Haste II/Refresh II job lists). Uses the same basis multipliers. |
| Refresh supply vs MP users | `refresh_per_mp_user` | {W[refresh_per_mp_user]} per MP user, cap {W[refresh_mp_user_cap]} | The party has a refresh supplier (`refresh`, `refresh_ii`, `song_ballad`, `roll_evoker`). MP users are Healer/Offensive Caster trusts, caster-job trusts outside melee roles, and the player if `mp_user`. |
| Skillchain pair | `sc_pair_bonus` | {W[sc_pair_bonus]} x `need_weights.sc_support` | 2+ trusts tagged `sc_partner`. |
| Burst on chains | `mb_with_chain_bonus` | {W[mb_with_chain_bonus]} x max(`mb_damage` need, 0.5) | A `magic_burst` trust plus 2+ `sc_partner` trusts. |

Anti-synergies use a negative strength, e.g. Mildaurion with Refresh casters (FFXIclopedia: they waste MP on her).

The `magic_tank` trait rule (`situations.json > magic_tank_rule`): +1.5 when the content's magic damage is high or extreme, -1.5 when physical damage is medium or higher and magic is at most medium. Only Amchuchu is tagged, from BG-Wiki ("her role as a magic tank").

## Output: 3 lineups per job + situation

1. **Candidates**: for each slot, the top `per_slot_candidates` trusts by solo value (role fit + trait weights + gap coverage), plus documented synergy partners of any candidate whose role fits that slot.
2. **Scoring**: score every valid product combination. Then run local search on the top 20: swap one member for any pool trust, with best slot re-assignment, repeated `local_search_passes` times.
3. **Picking**: pick greedily by score, keeping only lineups that differ from every earlier pick by at least `min_difference` (2) trusts. Ties are broken by sorted names, so the output is deterministic.
4. **Reasons**: each pick gets a one-line reason: role, job/subjob and slot, then up to six drivers (situation tags it is first to provide, `covers <need>`, synergy ids, `refresh for N MP users`). Map tag ids to labels with `tags.json`.

The search is a heuristic and does not guarantee the global optimum. It is deterministic and takes about 4-5 s per case in Python. A JS port can use the same steps.

## Synergy pairs table

Counts: 12 trust pairs sourced / 0 community practice; 1 trust+tag pair sourced / 4 community practice; 6 trust+job reactions sourced / 1 community practice. Total: **19 sourced, 5 community practice**.

{SYN}

## Basis labels

- `sourced`: a wiki or forum states it as game behavior.
- `community_practice`: a common habit or a wiki recommendation. It is shown as such and never as fact, and synergies with this basis are weighted lower.
- `confirmed: false`: not verified. Examples: the exemplar camp situation, RUN Refresh target scope, and the Limbus/Meeble Burrows source conflicts in `excluded`.
