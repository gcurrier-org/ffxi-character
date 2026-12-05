# Lineup generator validation

Run: `python3 validate.py` (in `ref/lineups/`). It runs the reference scorer for each case, checks the hard constraints on all 3 lineups, and compares the top lineup to the expected set. Full output, including the one-line reason per pick, is in `validation_results.json`.

The expected top lineups come from applying `docs/scoring_spec.md` to the data (component totals shown). They are what the weights imply, not a claim about what is best in practice.

Checks per lineup: 5 trusts, unique `character_id`, at most 1 UC, learned only, required slots filled, at least 2 trusts different from earlier picks, exclusions honoured, and no UC in Sheol Gaol.

Pool: the 77 trusts of the Trust Guide, the learned set these expectations were written for (their ids are stored as `learned` in `validation_results.json`). `trust_features.json` itself covers every Trust spell.

## RDM + `ambuscade_normal`
Expected top: Amchuchu, Karaha-Baruha, Prishe II, Star Sibyl, Ulmia. **Scorer matches: yes.** Constraint checks: pass.

Why: RDM covers Haste II, Refresh II, Dispel, enfeebles and Raise itself, so trusts that only add those lose value (redundancy and no gap credit). Its own Refresh (BG-Wiki: Red Mage learns Refresh at 41) covers its MP, so Refresh aimed at the player earns nothing; Refresh credit comes only from the MP-using trusts a refresher reaches. The open gaps are tank, status removal, acc/att buffs and skillchain partners. Amchuchu fills the tank slot (enmity tools, defensive JAs, sc_partner). Karaha-Baruha is the dedicated healer (Cure VI, -na, Erase) and has a sourced synergy with Star Sibyl (+2 MP/tick refresh and stronger WS, BG/FFXIclopedia); her documented low HP costs 0.5 at medium AoE. Ulmia covers March/Madrigal (acc/att gap) and has a sourced job reaction: Ballad for an RDM main (the wikis say under 75% MP; observed in play at about 50%). Prishe II brings Curaga (Karaha has no Curaga) and has a sourced link with Ulmia (cures Ulmia).

**#1 score 109.75** {"role_fit": 58, "traits": 12.75, "gap_coverage": 26.5, "synergy": 6.75, "synergy_derived": 6.25, "survivability": -0.5}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, covers tank, covers sc_support |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, na_spells, erase, covers status_removal, synergy: karaha_starsibyl, AoE-fragile (documented) |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_madrigal, covers acc_att_buffs, synergy: ulmia_prishe2, job synergy: ulmia_ballad_jobs, refresh coverage 1.5 |
| Prishe II | damage | Melee Fighter MNK/WHM in damage slot: curaga, synergy: ulmia_prishe2 |

**#2 score 106.75** {"role_fit": 58, "traits": 10.75, "gap_coverage": 26.5, "synergy": 7.5, "synergy_derived": 4.5, "survivability": -0.5}

| Trust | Slot | Reason |
|---|---|---|
| Gessho | tank | Tank NIN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, covers tank, covers sc_support |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, na_spells, erase, covers status_removal, synergy: karaha_starsibyl, AoE-fragile (documented) |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_madrigal, covers acc_att_buffs, synergy: ulmia_prishe, job synergy: ulmia_ballad_jobs, refresh coverage 1 |
| Prishe | damage | Melee Fighter MNK/WHM in damage slot: synergy: ulmia_prishe |

**#3 score 106.50** {"role_fit": 58, "traits": 14.25, "gap_coverage": 26.5, "synergy": 1.5, "synergy_derived": 6.25}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, covers tank, covers sc_support |
| Apururu (UC) | healer | Healer WHM/RDM in healer slot: curaga, cure_tier_6, na_spells, erase, covers status_removal, refresh coverage 1.5 |
| Qultada | support | Support COR/RNG in support slot: roll_chaos, covers acc_att_buffs |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_madrigal, job synergy: ulmia_ballad_jobs |
| Ovjang | damage | Offensive Caster BLM/RDM in damage slot |

## WAR + `geas_fete`
Expected top: Arciela II, Joachim, Karaha-Baruha, Mnejing, Ovjang. **Scorer matches: yes.** Constraint checks: pass.

Why: WAR has Provoke but no defensive tank kit, healing, haste or refresh, so almost every need is a gap (gap_coverage 51.12). WAR uses no MP, so Refresh only counts for the MP-using trusts each refresher reaches. Mnejing tanks: her documented -37.5% damage taken is worth +3.75 at high physical damage. Karaha-Baruha heals (Cure VI, sc_partner) at a 1.0 penalty for her documented low HP under high AoE. Arciela II brings Haste II, Refresh II and Dispel; Joachim covers March and -na. Lineup #2 (Amchuchu + Apururu (UC)) is 1.37 behind.

**#1 score 132.62** {"role_fit": 58, "traits": 11.5, "gap_coverage": 51.12, "synergy_derived": 9.25, "survivability": 2.75}

| Trust | Slot | Reason |
|---|---|---|
| Mnejing | tank | Tank PLD/PLD in tank slot: covers tank, innate DT-37.5% |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, sc_partner, covers healing, covers sc_support, AoE-fragile (documented) |
| Arciela II | support | Support RDM/BLM in support slot: haste_ii, refresh_ii, dispel, magic_burst, covers haste_supply, covers dispel |
| Joachim | support | Support BRD/WHM in support slot: song_march, na_spells, covers status_removal, covers acc_att_buffs |
| Ovjang | damage | Offensive Caster BLM/RDM in damage slot |

**#2 score 131.25** {"role_fit": 58, "traits": 12.88, "gap_coverage": 51.12, "synergy_derived": 9.25}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: tank_defensive, sc_partner, magic_burst, magic_tank, covers tank, covers sc_support |
| Apururu (UC) | healer | Healer WHM/RDM in healer slot: curaga, cure_tier_6, na_spells, covers healing, covers haste_supply, covers status_removal |
| Arciela II | support | Support RDM/BLM in support slot: haste_ii, refresh_ii, dispel, covers dispel, covers enfeebles |
| Joachim | support | Support BRD/WHM in support slot: song_march, covers acc_att_buffs |
| Ovjang | damage | Offensive Caster BLM/RDM in damage slot |

**#3 score 131.00** {"role_fit": 58, "traits": 11.88, "gap_coverage": 49.12, "synergy": 3.0, "synergy_derived": 5.25, "survivability": 3.75}

| Trust | Slot | Reason |
|---|---|---|
| Mnejing | tank | Tank PLD/PLD in tank slot: covers tank, innate DT-37.5% |
| Apururu (UC) | healer | Healer WHM/RDM in healer slot: curaga, cure_tier_6, na_spells, covers healing, covers haste_supply, covers status_removal |
| Arciela II | support | Support RDM/BLM in support slot: haste_ii, refresh_ii, covers sc_support |
| Joachim | support | Support BRD/WHM in support slot: song_march, covers acc_att_buffs |
| Ajido-Marujido | damage | Offensive Caster BLM/RDM in damage slot: dispel, magic_burst, covers dispel, covers enfeebles, synergy: apururu_ajido |

## BLM + `capacity_camp`
Expected top: Arciela II, Karaha-Baruha, Mnejing, Nashmeira, Ovjang. **Scorer matches: yes.** Constraint checks: pass.

Why: BLM covers nukes/MB but not tank, healing, haste or refresh, and it learns no Refresh (BG-Wiki), so Refresh for the player is a full gap. Arciela II gives Refresh II to a BLM main (BG-Wiki job list) and to the MP-using trusts. Mnejing tanks (innate -37.5% damage taken, +1.88 at medium physical damage) and has a sourced pair with Nashmeira, who also pairs with Ovjang (sourced). Karaha-Baruha heals and is a skillchain partner. Lineup #2 swaps Arciela II and Ovjang for Koru-Moru and Shantotto II (0.65 behind).

**#1 score 133.62** {"role_fit": 58, "traits": 11.75, "gap_coverage": 42.0, "synergy": 6.0, "synergy_derived": 14.0, "survivability": 1.88}

| Trust | Slot | Reason |
|---|---|---|
| Mnejing | tank | Tank PLD/PLD in tank slot: enmity_tools, covers tank, synergy: nashmeira_mnejing, innate DT-37.5% |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, sc_partner, covers healing, covers status_removal, covers sc_support |
| Arciela II | support | Support RDM/BLM in support slot: haste_ii, refresh_ii, sc_level3, magic_burst, covers haste_supply, covers refresh_supply |
| Nashmeira | damage | Melee Fighter PUP/WHM in damage slot: synergy: nashmeira_mnejing, synergy: nashmeira_ovjang |
| Ovjang | damage | Offensive Caster BLM/RDM in damage slot: synergy: nashmeira_ovjang |

**#2 score 132.97** {"role_fit": 58, "traits": 11.5, "gap_coverage": 42.0, "synergy": 5.6, "synergy_derived": 14.0, "survivability": 1.88}

| Trust | Slot | Reason |
|---|---|---|
| Mnejing | tank | Tank PLD/PLD in tank slot: enmity_tools, covers tank, synergy: nashmeira_mnejing, innate DT-37.5% |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, sc_partner, sc_level3, covers healing, covers haste_supply, covers status_removal |
| Koru-Moru | support | Support RDM/WHM in support slot: haste_ii, refresh_ii, covers refresh_supply, job synergy: koru_refresh2_jobs, refresh coverage 4 |
| Nashmeira | damage | Melee Fighter PUP/WHM in damage slot: synergy: nashmeira_mnejing |
| Shantotto II | damage | Offensive Caster BLM/WHM in damage slot: magic_burst, synergy: shantotto2_burst |

**#3 score 131.72** {"role_fit": 58, "traits": 12.12, "gap_coverage": 42.0, "synergy": 5.6, "synergy_derived": 14.0}

| Trust | Slot | Reason |
|---|---|---|
| Gessho | tank | Tank NIN/WAR in tank slot: enmity_tools, sc_partner, sc_level3, covers tank, covers sc_support |
| Apururu (UC) | healer | Healer WHM/RDM in healer slot: cure_tier_6, curaga, covers healing, covers haste_supply, covers status_removal, synergy: apururu_ajido |
| Koru-Moru | support | Support RDM/WHM in support slot: haste_ii, refresh_ii, covers refresh_supply, job synergy: koru_refresh2_jobs |
| Ajido-Marujido | damage | Offensive Caster BLM/RDM in damage slot: magic_burst, synergy: apururu_ajido |
| Shantotto II | damage | Offensive Caster BLM/WHM in damage slot: synergy: shantotto2_burst |

## PLD + `unity_wanted`
Expected top: Joachim, Karaha-Baruha, Koru-Moru, Shantotto II, Star Sibyl. **Scorer matches: yes.** Constraint checks: pass.

Why: PLD tanks, so the tank slot becomes flex and a trust tank would cost 8 (extra tank). PLD learns no Refresh (BG-Wiki), so Koru-Moru's Refresh II for a PLD main (sourced job reaction) still counts. Karaha-Baruha heals and pairs with Star Sibyl (sourced). Joachim covers March, -na and enfeebles. Shantotto II adds magic damage at a 1.0 penalty for her documented AoE fragility.

**#1 score 117.60** {"role_fit": 54, "traits": 10.0, "gap_coverage": 38.5, "synergy": 7.6, "synergy_derived": 10.0, "survivability": -2.5}

| Trust | Slot | Reason |
|---|---|---|
| Joachim | flex (player tanks) | Support BRD/WHM in flex (player tanks) slot: song_march, na_spells, covers haste_supply, covers status_removal, covers enfeebles, covers acc_att_buffs |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, sc_partner, covers sc_support, synergy: karaha_starsibyl, AoE-fragile (documented) |
| Koru-Moru | support | Support RDM/WHM in support slot: haste_ii, refresh_ii, dispel, covers refresh_supply, covers dispel, job synergy: koru_haste2_jobs |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Shantotto II | damage | Offensive Caster BLM/WHM in damage slot: synergy: shantotto2_burst, AoE-fragile (documented) |

**#2 score 116.75** {"role_fit": 54, "traits": 9.75, "gap_coverage": 38.5, "synergy": 7.0, "synergy_derived": 9.0, "survivability": -1.5}

| Trust | Slot | Reason |
|---|---|---|
| Koru-Moru | flex (player tanks) | Support RDM/WHM in flex (player tanks) slot: haste_ii, refresh_ii, dispel, covers refresh_supply, covers dispel, covers enfeebles |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, na_spells, covers status_removal, synergy: karaha_starsibyl, AoE-fragile (documented) |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Ulmia | support | Support BRD/BRD in support slot: song_march, covers acc_att_buffs |
| Ingrid | damage | Offensive Caster WHM/PLD in damage slot: sc_partner, covers haste_supply, covers sc_support |

**#3 score 116.35** {"role_fit": 54, "traits": 11.25, "gap_coverage": 38.5, "synergy": 4.6, "synergy_derived": 10.0, "survivability": -2.0}

| Trust | Slot | Reason |
|---|---|---|
| Ovjang | flex (player tanks) | Offensive Caster BLM/RDM in flex (player tanks) slot: sc_partner, covers sc_support |
| Apururu (UC) | healer | Healer WHM/RDM in healer slot: cure_tier_6, curaga, na_spells, covers haste_supply, covers status_removal, refresh coverage 4.5 |
| Joachim | support | Support BRD/WHM in support slot: song_march, covers enfeebles, covers acc_att_buffs |
| Koru-Moru | support | Support RDM/WHM in support slot: haste_ii, refresh_ii, dispel, covers refresh_supply, covers dispel, job synergy: koru_haste2_jobs |
| Shantotto II | damage | Offensive Caster BLM/WHM in damage slot: synergy: shantotto2_burst, AoE-fragile (documented) |

## RDM + `ambuscade_normal` (exclude: Apururu (UC))
Extra check (no fixed expectation). Constraint checks: pass.

Exclusion test: Apururu (UC) is removed (UC trusts can lapse) and Nashmeira II takes the Curaga healer role in #3.

**#1 score 109.75** {"role_fit": 58, "traits": 12.75, "gap_coverage": 26.5, "synergy": 6.75, "synergy_derived": 6.25, "survivability": -0.5}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, covers tank, covers sc_support |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, na_spells, erase, covers status_removal, synergy: karaha_starsibyl, AoE-fragile (documented) |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_madrigal, covers acc_att_buffs, synergy: ulmia_prishe2, job synergy: ulmia_ballad_jobs, refresh coverage 1.5 |
| Prishe II | damage | Melee Fighter MNK/WHM in damage slot: curaga, synergy: ulmia_prishe2 |

**#2 score 106.75** {"role_fit": 58, "traits": 10.75, "gap_coverage": 26.5, "synergy": 7.5, "synergy_derived": 4.5, "survivability": -0.5}

| Trust | Slot | Reason |
|---|---|---|
| Gessho | tank | Tank NIN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, covers tank, covers sc_support |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, na_spells, erase, covers status_removal, synergy: karaha_starsibyl, AoE-fragile (documented) |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_madrigal, covers acc_att_buffs, synergy: ulmia_prishe, job synergy: ulmia_ballad_jobs, refresh coverage 1 |
| Prishe | damage | Melee Fighter MNK/WHM in damage slot: synergy: ulmia_prishe |

**#3 score 106.50** {"role_fit": 58, "traits": 14.25, "gap_coverage": 26.5, "synergy": 1.5, "synergy_derived": 6.25}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, covers tank, covers sc_support |
| Nashmeira II | healer | Healer PUP/WHM in healer slot: curaga, cure_tier_6, na_spells, erase, covers status_removal |
| Qultada | support | Support COR/RNG in support slot: roll_chaos, covers acc_att_buffs, refresh coverage 1.5 |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_madrigal, job synergy: ulmia_ballad_jobs |
| Ovjang | damage | Offensive Caster BLM/RDM in damage slot |

## RDM + `odyssey_gaol`
Extra check (no fixed expectation). Constraint checks: pass.

Sheol Gaol bans Unity Concord trusts (BG-Wiki), so Apururu (UC) is absent from all three lineups.

**#1 score 114.25** {"role_fit": 58, "traits": 14.25, "gap_coverage": 30.5, "synergy": 6.75, "synergy_derived": 6.25, "survivability": -1.5}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, magic_tank, covers tank, covers sc_support |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, na_spells, erase, covers status_removal, synergy: karaha_starsibyl, AoE-fragile (documented) |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Ulmia | support | Support BRD/BRD in support slot: song_march, covers acc_att_buffs, synergy: ulmia_prishe2, job synergy: ulmia_ballad_jobs, refresh coverage 1.5 |
| Prishe II | damage | Melee Fighter MNK/WHM in damage slot: curaga, synergy: ulmia_prishe2 |

**#2 score 112.62** {"role_fit": 58, "traits": 9.5, "gap_coverage": 30.5, "synergy": 4.5, "synergy_derived": 6.0, "survivability": 4.12}

| Trust | Slot | Reason |
|---|---|---|
| Mnejing | tank | Tank PLD/PLD in tank slot: enmity_tools, covers tank, innate DT-37.5% |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, na_spells, erase, sc_partner, covers status_removal, covers sc_support |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Ulmia | support | Support BRD/BRD in support slot: song_march, covers acc_att_buffs, job synergy: ulmia_ballad_jobs, refresh coverage 2 |
| Ovjang | damage | Offensive Caster BLM/RDM in damage slot |

**#3 score 111.62** {"role_fit": 58, "traits": 14.62, "gap_coverage": 30.5, "synergy": 1.5, "synergy_derived": 7.0}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, magic_tank, covers tank, covers sc_support |
| Nashmeira II | healer | Healer PUP/WHM in healer slot: curaga, cure_tier_6, na_spells, erase, covers status_removal |
| Star Sibyl | support | Special GEO/BRD in support slot |
| Ulmia | support | Support BRD/BRD in support slot: song_march, covers acc_att_buffs, job synergy: ulmia_ballad_jobs, refresh coverage 2 |
| Ovjang | damage | Offensive Caster BLM/RDM in damage slot |

## Notes
- The search is heuristic. A lineup with a higher score could exist outside the candidate set. Deterministic output was checked with two PYTHONHASHSEED values.
- Reasons use raw tag ids; the UI should map them with `tags.json`.
