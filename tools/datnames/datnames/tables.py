# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Registry: which d_msg file id holds which log, and the CharacterInfo log id it feeds.

File ids / paths: GordianXI docs/world/dat-files.md, "String tables (d_msg)" rows for Quests and
Missions (https://github.com/jimmy58663/GordianXI/blob/main/docs/world/dat-files.md); the paths for
the pre-Adoulin books agree with Bluegartr thread 98400 post #54 (2010). Every id below was resolved
through a retail client's own VTABLE/FTABLE on 2026-12-05 and landed on exactly the GordianXI path.

CharacterInfo log ids:
  quests   = ci_build.lua M.QUEST_LOGS (0x056 offer/complete block per log, bit = quest id)
  missions = ci_name_overrides.lua header / ci_build.lua MLOG: 0-2 nations, 3 ROZ status ids, 4 CoP,
             5 ToAU, 6 WotG, 7 ACP, 8 AMK, 9 ASA, 10 SoA, 11 RoV, 12 TVR, 13 Assault, 14 Campaign.
"""

QUEST_TABLES = [
    # (ci log id, key, English log area, file id, expected relpath)
    (0, "san_d_oria", "San d'Oria", 55706, "ROM/176/60.DAT"),
    (1, "bastok", "Bastok", 55707, "ROM/176/61.DAT"),
    (2, "windurst", "Windurst", 55708, "ROM/176/62.DAT"),
    (3, "jeuno", "Jeuno", 55709, "ROM/176/63.DAT"),
    (4, "other_areas", "Other Areas", 55710, "ROM/176/64.DAT"),
    (5, "outlands", "Outlands", 55711, "ROM/176/65.DAT"),
    (6, "aht_urhgan", "Aht Urhgan", 55712, "ROM/176/66.DAT"),
    (7, "crystal_war", "Crystal War", 55722, "ROM/196/6.DAT"),
    (8, "abyssea", "Abyssea", 55713, "ROM/242/64.DAT"),
    (9, "adoulin", "Adoulin", 55739, "ROM/293/70.DAT"),
    (10, "coalition", "Coalition", 55740, "ROM/293/71.DAT"),
]

MISSION_TABLES = [
    (0, "san_d_oria", "San d'Oria", 55715, "ROM/176/67.DAT"),
    (1, "bastok", "Bastok", 55716, "ROM/176/68.DAT"),
    (2, "windurst", "Windurst", 55717, "ROM/176/69.DAT"),
    (3, "rise_of_the_zilart", "Rise of the Zilart", 55718, "ROM/176/70.DAT"),
    (4, "chains_of_promathia", "Chains of Promathia", 55719, "ROM/176/71.DAT"),
    (5, "treasures_of_aht_urhgan", "Treasures of Aht Urhgan", 55721, "ROM/176/73.DAT"),
    (6, "wings_of_the_goddess", "Wings of the Goddess", 55723, "ROM/196/7.DAT"),
    (7, "a_crystalline_prophecy", "A Crystalline Prophecy", 55735, "ROM/222/18.DAT"),
    (8, "a_moogle_kupo_d_etat", "A Moogle Kupo d'Etat", 55736, "ROM/223/12.DAT"),
    (9, "a_shantotto_ascension", "A Shantotto Ascension", 55737, "ROM/223/13.DAT"),
    (10, "seekers_of_adoulin", "Seekers of Adoulin", 55738, "ROM/293/69.DAT"),
    (11, "rhapsodies_of_vana_diel", "Rhapsodies of Vana'diel", 55741, "ROM/333/4.DAT"),
    (12, "the_voracious_resurgence", "The Voracious Resurgence", 55742, "ROM/364/36.DAT"),
    (13, "assault", "Assault", 55720, "ROM/176/72.DAT"),
    (14, "campaign", "Campaign", 55724, "ROM/196/8.DAT"),
]

def all_tables():
    return [("quests",) + t for t in QUEST_TABLES] + [("missions",) + t for t in MISSION_TABLES]

def idmap():
    return {t[4]: t[5] for t in all_tables()}
