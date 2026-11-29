# Lineup generator validation

Run: `python3 validate.py` (in `ref/lineups/`). It runs the reference scorer for each case, checks the hard constraints on all 3 lineups, and compares the top lineup to the expected set. Full output, including the one-line reason per pick, is in `validation_results.json`.

The expected top lineups come from applying `docs/scoring_spec.md` to the data (component totals shown). They are what the weights imply, not a claim about what is best in practice.

Checks per lineup: 5 trusts, unique `character_id`, at most 1 UC, learned only, required slots filled, at least 2 trusts different from earlier picks, exclusions honoured, and no UC in Sheol Gaol.

## RDM + `ambuscade_normal`
Expected top: Amchuchu, Karaha-Baruha, Prishe II, Star Sibyl, Ulmia. **Scorer matches: yes.** Constraint checks: pass.

Why: RDM covers Haste II, Refresh II, Dispel, enfeebles and Raise itself, so trusts that only add those lose value (redundancy and no gap credit). The open gaps are tank, status removal, acc/att buffs and skillchain partners. Amchuchu fills the tank slot (enmity tools, defensive JAs, sc_partner). Karaha-Baruha is the dedicated healer (Cure VI, -na, Erase) and has a sourced synergy with Star Sibyl (+2 MP/tick refresh and stronger WS, BG/FFXIclopedia). Ulmia covers March/Madrigal (acc/att gap) and has a sourced job reaction: Ballad for an RDM main under 75% MP. Prishe II brings Curaga (Karaha has no Curaga) and has a sourced link with Ulmia (cures Ulmia). The Apururu (UC) lineup (#2) has more trait points but fewer synergy points (2.1 vs 6.75), so it ends 3.4 lower.

**#1 score 114.00** {"role_fit": 58, "traits": 12.75, "gap_coverage": 26.5, "synergy": 6.75, "synergy_derived": 10.0}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, covers tank, covers sc_support |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, na_spells, erase, covers status_removal, synergy: karaha_starsibyl |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_madrigal, covers acc_att_buffs, synergy: ulmia_prishe2, job synergy: ulmia_ballad_jobs, refresh for 4 MP users |
| Prishe II | damage | Melee Fighter MNK/WHM in damage slot: curaga, synergy: ulmia_prishe2 |

**#2 score 110.60** {"role_fit": 58, "traits": 14.0, "gap_coverage": 26.5, "synergy": 2.1, "synergy_derived": 10.0}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, covers tank, covers sc_support |
| Apururu (UC) | healer | Healer WHM/RDM in healer slot: curaga, cure_tier_6, na_spells, erase, covers status_removal |
| Qultada | support | Support COR/RNG in support slot: roll_chaos, covers acc_att_buffs, refresh for 4 MP users |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_madrigal, job synergy: ulmia_ballad_jobs |
| Shantotto II | damage | Offensive Caster BLM/WHM in damage slot: synergy: shantotto2_burst |

**#3 score 110.25** {"role_fit": 58, "traits": 14.25, "gap_coverage": 26.5, "synergy": 1.5, "synergy_derived": 10.0}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, covers tank, covers sc_support |
| Nashmeira II | healer | Healer PUP/WHM in healer slot: curaga, cure_tier_6, na_spells, erase, covers status_removal |
| Qultada | support | Support COR/RNG in support slot: roll_chaos, covers acc_att_buffs, refresh for 4 MP users |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_madrigal, job synergy: ulmia_ballad_jobs |
| Ovjang | damage | Offensive Caster BLM/RDM in damage slot |

## WAR + `geas_fete`
Expected top: Amchuchu, Apururu (UC), Joachim, Koru-Moru, Shantotto II. **Scorer matches: yes.** Constraint checks: pass.

Why: WAR has Provoke but no defensive tank kit, healing, haste or refresh, so almost every need is a gap (gap_coverage 51). Apururu (UC) is the best single healer (Curaga + Cure VI + -na + Haste). Koru-Moru adds Haste II/Refresh II/Dispel and Haste II is documented for a WAR main (job synergy). Joachim covers March, enfeebles (Elegy) and acc/att. Shantotto II adds burst damage on chains (community-practice tag synergy). Amchuchu is the tank: the magic_tank rule costs 1.5 here, but her sc_partner/magic_burst tags still put her ahead. Lineup #2 (Curilla + Karaha-Baruha) is only 0.13 behind.

**#1 score 134.35** {"role_fit": 58, "traits": 12.62, "gap_coverage": 51.12, "synergy": 2.6, "synergy_derived": 10.0}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: tank_defensive, sc_partner, magic_burst, magic_tank, covers tank, covers sc_support |
| Apururu (UC) | healer | Healer WHM/RDM in healer slot: curaga, cure_tier_6, na_spells, covers healing, covers haste_supply, covers status_removal |
| Joachim | support | Support BRD/WHM in support slot: song_march, covers enfeebles, covers acc_att_buffs, refresh for 4 MP users |
| Koru-Moru | support | Support RDM/WHM in support slot: haste_ii, refresh_ii, dispel, covers dispel, job synergy: koru_haste2_jobs |
| Shantotto II | damage | Offensive Caster BLM/WHM in damage slot: synergy: shantotto2_burst |

**#2 score 134.22** {"role_fit": 58, "traits": 12.5, "gap_coverage": 51.12, "synergy": 2.6, "synergy_derived": 10.0}

| Trust | Slot | Reason |
|---|---|---|
| Curilla | tank | Tank PLD/PLD in tank slot: tank_defensive, covers tank |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, sc_partner, covers healing, covers sc_support |
| Joachim | support | Support BRD/WHM in support slot: song_march, na_spells, covers haste_supply, covers status_removal, covers enfeebles, covers acc_att_buffs |
| Koru-Moru | support | Support RDM/WHM in support slot: haste_ii, refresh_ii, dispel, covers dispel, job synergy: koru_haste2_jobs |
| Shantotto II | damage | Offensive Caster BLM/WHM in damage slot: magic_burst, synergy: shantotto2_burst |

**#3 score 134.12** {"role_fit": 58, "traits": 12.25, "gap_coverage": 51.12, "synergy": 4.25, "synergy_derived": 8.5}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: tank_defensive, sc_partner, magic_burst, magic_tank, covers tank, covers sc_support |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, na_spells, covers healing, covers haste_supply, covers status_removal |
| Koru-Moru | support | Support RDM/WHM in support slot: haste_ii, refresh_ii, dispel, covers dispel, covers enfeebles, job synergy: koru_haste2_jobs |
| Ulmia | support | Support BRD/BRD in support slot: song_march, covers acc_att_buffs, synergy: ulmia_prishe2 |
| Prishe II | damage | Melee Fighter MNK/WHM in damage slot: curaga, synergy: ulmia_prishe2 |

## BLM + `capacity_camp`
Expected top: Ajido-Marujido, Apururu (UC), Gessho, Shantotto II, Ulmia. **Scorer matches: yes.** Constraint checks: pass.

Why: BLM covers nukes/MB but not tank, healing, haste or refresh. Camps weight skillchains (sc_support 2) and burst damage. Gessho (tank, sc_partner, Darkness-property WS) beats Amchuchu because the magic_tank rule is -1.5 in physical-leaning camps. Apururu (UC) + Ajido-Marujido is a sourced pair (+25% cure potency for Apururu). Ulmia gives Ballad to a BLM main (sourced job reaction), March and Minuet. Shantotto II plus the two sc_partner trusts triggers the burst-on-chain bonus.

**#1 score 136.22** {"role_fit": 58, "traits": 11.12, "gap_coverage": 48.0, "synergy": 5.1, "synergy_derived": 14.0}

| Trust | Slot | Reason |
|---|---|---|
| Gessho | tank | Tank NIN/WAR in tank slot: enmity_tools, sc_partner, sc_level3, covers tank, covers sc_support |
| Apururu (UC) | healer | Healer WHM/RDM in healer slot: cure_tier_6, curaga, covers healing, covers haste_supply, covers status_removal, synergy: apururu_ajido |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_minuet, covers refresh_supply, covers acc_att_buffs, job synergy: ulmia_ballad_jobs, refresh for 4 MP users |
| Ajido-Marujido | damage | Offensive Caster BLM/RDM in damage slot: magic_burst, synergy: apururu_ajido |
| Shantotto II | damage | Offensive Caster BLM/WHM in damage slot: synergy: shantotto2_burst |

**#2 score 135.85** {"role_fit": 58, "traits": 10.75, "gap_coverage": 48.0, "synergy": 5.1, "synergy_derived": 14.0}

| Trust | Slot | Reason |
|---|---|---|
| Mnejing | tank | Tank PLD/PLD in tank slot: enmity_tools, covers tank |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, sc_partner, sc_level3, covers healing, covers haste_supply, covers status_removal |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_minuet, covers refresh_supply, covers acc_att_buffs, synergy: ulmia_prishe, job synergy: ulmia_ballad_jobs |
| Prishe | damage | Melee Fighter MNK/WHM in damage slot: synergy: ulmia_prishe |
| Shantotto II | damage | Offensive Caster BLM/WHM in damage slot: magic_burst, synergy: shantotto2_burst |

**#3 score 135.32** {"role_fit": 58, "traits": 9.62, "gap_coverage": 48.0, "synergy": 5.7, "synergy_derived": 14.0}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, sc_partner, sc_level3, magic_burst, magic_tank, covers tank |
| Ferreous Coffin | healer | Healer WHM/WAR in healer slot: cure_tier_6, covers healing, covers haste_supply, covers status_removal, synergy: ferreous_light_opener |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_minuet, covers refresh_supply, covers acc_att_buffs, synergy: ulmia_prishe, job synergy: ulmia_ballad_jobs |
| Prishe | damage | Melee Fighter MNK/WHM in damage slot: synergy: ulmia_prishe |
| Shantotto II | damage | Offensive Caster BLM/WHM in damage slot: synergy: shantotto2_burst |

## PLD + `unity_wanted`
Expected top: Joachim, Karaha-Baruha, Koru-Moru, Shantotto II, Star Sibyl. **Scorer matches: yes.** Constraint checks: pass.

Why: PLD tanks, so the tank slot becomes flex and a trust tank would cost 8 (extra tank). Koru-Moru has two sourced job reactions for a PLD main (Haste II and Refresh II). Karaha-Baruha heals and pairs with Star Sibyl (sourced). Joachim covers March, -na and enfeebles. Shantotto II adds magic damage. #1 and #2 tie at 120.10; the tie is broken by sorted names.

**#1 score 120.10** {"role_fit": 54, "traits": 10.0, "gap_coverage": 38.5, "synergy": 7.6, "synergy_derived": 10.0}

| Trust | Slot | Reason |
|---|---|---|
| Joachim | flex (player tanks) | Support BRD/WHM in flex (player tanks) slot: song_march, na_spells, covers haste_supply, covers refresh_supply, covers status_removal, covers enfeebles |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, sc_partner, covers sc_support, synergy: karaha_starsibyl |
| Koru-Moru | support | Support RDM/WHM in support slot: haste_ii, refresh_ii, dispel, covers dispel, job synergy: koru_haste2_jobs, job synergy: koru_refresh2_jobs |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Shantotto II | damage | Offensive Caster BLM/WHM in damage slot: synergy: shantotto2_burst |

**#2 score 120.10** {"role_fit": 54, "traits": 10.75, "gap_coverage": 38.5, "synergy": 6.85, "synergy_derived": 10.0}

| Trust | Slot | Reason |
|---|---|---|
| Prishe II | flex (player tanks) | Melee Fighter MNK/WHM in flex (player tanks) slot: curaga, synergy: ulmia_prishe2 |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, sc_partner, na_spells, covers haste_supply, covers status_removal, covers sc_support |
| Koru-Moru | support | Support RDM/WHM in support slot: haste_ii, refresh_ii, dispel, covers refresh_supply, covers dispel, covers enfeebles |
| Ulmia | support | Support BRD/BRD in support slot: song_march, covers acc_att_buffs, synergy: ulmia_prishe2 |
| Shantotto II | damage | Offensive Caster BLM/WHM in damage slot: synergy: shantotto2_burst |

**#3 score 118.50** {"role_fit": 54, "traits": 10.0, "gap_coverage": 38.5, "synergy": 7.0, "synergy_derived": 9.0}

| Trust | Slot | Reason |
|---|---|---|
| Koru-Moru | flex (player tanks) | Support RDM/WHM in flex (player tanks) slot: haste_ii, refresh_ii, dispel, covers refresh_supply, covers dispel, covers enfeebles |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, sc_partner, na_spells, covers haste_supply, covers status_removal, covers sc_support |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Ulmia | support | Support BRD/BRD in support slot: song_march, covers acc_att_buffs |
| Shikaree Z | damage | Melee Fighter DRG/WHM in damage slot |

## RDM + `ambuscade_normal` (exclude: Apururu (UC))
Extra check (no fixed expectation). Constraint checks: pass.

Exclusion test: Apururu (UC) is removed (UC trusts can lapse) and Nashmeira II takes the Curaga healer role in #2/#3.

**#1 score 114.00** {"role_fit": 58, "traits": 12.75, "gap_coverage": 26.5, "synergy": 6.75, "synergy_derived": 10.0}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, covers tank, covers sc_support |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, na_spells, erase, covers status_removal, synergy: karaha_starsibyl |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_madrigal, covers acc_att_buffs, synergy: ulmia_prishe2, job synergy: ulmia_ballad_jobs, refresh for 4 MP users |
| Prishe II | damage | Melee Fighter MNK/WHM in damage slot: curaga, synergy: ulmia_prishe2 |

**#2 score 110.60** {"role_fit": 58, "traits": 14.0, "gap_coverage": 26.5, "synergy": 2.1, "synergy_derived": 10.0}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, covers tank, covers sc_support |
| Nashmeira II | healer | Healer PUP/WHM in healer slot: curaga, cure_tier_6, na_spells, erase, covers status_removal |
| Qultada | support | Support COR/RNG in support slot: roll_chaos, covers acc_att_buffs, refresh for 4 MP users |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_madrigal, job synergy: ulmia_ballad_jobs |
| Shantotto II | damage | Offensive Caster BLM/WHM in damage slot: synergy: shantotto2_burst |

**#3 score 110.25** {"role_fit": 58, "traits": 10.75, "gap_coverage": 26.5, "synergy": 7.5, "synergy_derived": 7.5}

| Trust | Slot | Reason |
|---|---|---|
| Gessho | tank | Tank NIN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, covers tank, covers sc_support |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, na_spells, erase, covers status_removal, synergy: karaha_starsibyl |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Ulmia | support | Support BRD/BRD in support slot: song_march, song_madrigal, covers acc_att_buffs, synergy: ulmia_prishe, job synergy: ulmia_ballad_jobs, refresh for 3 MP users |
| Prishe | damage | Melee Fighter MNK/WHM in damage slot: synergy: ulmia_prishe |

## RDM + `odyssey_gaol`
Extra check (no fixed expectation). Constraint checks: pass.

Sheol Gaol bans Unity Concord trusts (BG-Wiki), so Apururu (UC) is absent from all three lineups.

**#1 score 119.50** {"role_fit": 58, "traits": 14.25, "gap_coverage": 30.5, "synergy": 6.75, "synergy_derived": 10.0}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, magic_tank, covers tank, covers sc_support |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, na_spells, erase, covers status_removal, synergy: karaha_starsibyl |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Ulmia | support | Support BRD/BRD in support slot: song_march, covers acc_att_buffs, synergy: ulmia_prishe2, job synergy: ulmia_ballad_jobs, refresh for 4 MP users |
| Prishe II | damage | Melee Fighter MNK/WHM in damage slot: curaga, synergy: ulmia_prishe2 |

**#2 score 115.25** {"role_fit": 58, "traits": 13.75, "gap_coverage": 30.5, "synergy": 3.0, "synergy_derived": 10.0}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, magic_tank, covers tank, covers sc_support |
| Karaha-Baruha | healer | Healer WHM/SMN in healer slot: cure_tier_6, synergy: karaha_starsibyl |
| Joachim | support | Support BRD/WHM in support slot: na_spells, erase, song_march, covers status_removal, covers acc_att_buffs, refresh for 4 MP users |
| Star Sibyl | support | Special GEO/BRD in support slot: synergy: karaha_starsibyl |
| Shikaree Z | damage | Melee Fighter DRG/WHM in damage slot |

**#3 score 114.88** {"role_fit": 58, "traits": 14.88, "gap_coverage": 30.5, "synergy": 1.5, "synergy_derived": 10.0}

| Trust | Slot | Reason |
|---|---|---|
| Amchuchu | tank | Tank RUN/WAR in tank slot: enmity_tools, tank_defensive, sc_partner, magic_tank, covers tank, covers sc_support |
| Nashmeira II | healer | Healer PUP/WHM in healer slot: curaga, cure_tier_6, na_spells, erase, covers status_removal |
| Star Sibyl | support | Special GEO/BRD in support slot |
| Ulmia | support | Support BRD/BRD in support slot: song_march, covers acc_att_buffs, job synergy: ulmia_ballad_jobs, refresh for 4 MP users |
| Shikaree Z | damage | Melee Fighter DRG/WHM in damage slot |

## Notes
- The search is heuristic. A lineup with a higher score could exist outside the candidate set. Deterministic output was checked with two PYTHONHASHSEED values.
- Reasons use raw tag ids; the UI should map them with `tags.json`.
