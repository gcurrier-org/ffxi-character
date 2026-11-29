-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
-- CharacterInfo bundled name overrides.
--
-- 1. Quest relocations imported from FullStatDump quest_overrides.lua v5.4 (calibrated against Glen's
--    in-game quest log, 2026-11-04).
-- 2. Mission names filled 2026-11-28. Packet id = wiki mission number minus 1 = LandSandBoat enum id
--    (verified where the old table already matched: WotG 0-14, AMK 0-3). Sources, in order:
--      FFXIclopedia (primary titles):
--        https://ffxiclopedia.fandom.com/wiki/Category:Wings_of_the_Goddess_Missions
--        https://ffxiclopedia.fandom.com/wiki/Category:A_Moogle_Kupo_d%27Etat_Missions
--        https://ffxiclopedia.fandom.com/wiki/Journey_Abroad
--      BG-Wiki (cross-check, same titles and numbering):
--        https://www.bg-wiki.com/ffxi/Category:Wings_of_the_Goddess_Missions
--        https://www.bg-wiki.com/ffxi/Category:A_Moogle_Kupo_d%27Etat_Missions
--      LandSandBoat enums (id mapping):
--        https://github.com/LandSandBoat/server/blob/base/scripts/globals/missions.lua
--        https://github.com/LandSandBoat/server/blob/base/scripts/globals/quests.lua
--    Per-name page URLs follow the title (e.g. .../wiki/Lest_We_Forget, .../wiki/A_Moogle_Kupo_d%27Etat_(Fin.)).
--    WotG 0-14 were already correct in ci_names.lua. 15-28 in the old table were wrong (nation quests
--    and duplicates); 29-53 were missing. AMK 4-11 in the old table were shifted; 12-14 were missing.
--    San d'Oria / Bastok / Windurst 6-9 are the rank-2 branch steps (LSB); FFXIclopedia treats them as
--    legs of Journey Abroad / The Emissary / The Three Kingdoms (mission 2-3), and uses "Journey to
--    Bastok" as the Bastok-leg heading. Jeuno quests 175 and 186 are NOT in LSB's Jeuno enum (those
--    numbers are Abyssea-log quests) and stay unnamed.
--
-- They WIN over the generated tables in ci_names.lua.
-- Your own further corrections go in  <Windower>\addons\characterinfo\data\name_overrides.lua
-- (same format): they win over this file.
--
-- names:    [log][id] = 'Corrected name'              (quest logs; 0 San d'Oria .. 10 Coalition)
-- relocate: a packet bit that the client lists under a DIFFERENT log area.
-- hide:     [log][id] = true  -> never listed (flags the game does not show).
-- missions: [missionLog][id] = 'Corrected name'
--           mission log ids in this addon (NOT LSB's log_id numbers): 0-2 nations, 3 ROZ status ids,
--           4 CoP, 5 ToAU, 6 WotG, 7 ACP, 8 AMK, 9 ASA, 10 SoA, 11 RoV, 12 TVR, 13 Assault.
return {
    names = {},
    relocate = {
        -- Adoulin bit 39 has no LandSandBoat name (gap 39-45 in its Adoulin list). Glen's game shows
        -- 'Full Fields' (first Mog Garden quest, an SoA feature) as current under Other Areas and does
        -- NOT show a 4th Adoulin quest, and no Other Areas offer bit matches. So this is Full Fields.
        {from_log = 9, id = 39, to_log = 4, name = 'Full Fields'},
    },
    hide = {},
    missions = {
        -- San d'Oria / Bastok / Windurst 6-9 are the rank-2 branch steps (LSB sandoria/bastok/windurst
        -- tables). The old FullStatDump name table skipped them. 7 and 8 are the same gap as 6 and 9.
        [0] = {
            [6] = 'Journey to Bastok',
            [7] = 'Journey to Windurst',
            [8] = 'Journey to Bastok (2)',
            [9] = 'Journey to Windurst (2)',
        },
        [1] = {
            [6] = "The Emissary (San d'Oria)",
            [7] = 'The Emissary (Windurst)',
            [8] = "The Emissary (San d'Oria 2)",
            [9] = 'The Emissary (Windurst 2)',
        },
        [2] = {
            [6] = "The Three Kingdoms (San d'Oria)",
            [7] = 'The Three Kingdoms (Bastok)',
            [8] = "The Three Kingdoms (San d'Oria 2)",
            [9] = 'The Three Kingdoms (Bastok 2)',
        },
        -- WotG packet ids = LSB wotg ids = BG-Wiki number minus 1.
        [6] = {
            [15] = 'Sandswept Memories',
            [16] = 'Northland Exposure',
            [17] = 'Traitor in the Midst',
            [18] = 'Betrayal at Beaucedine',
            [19] = 'On Thin Ice',
            [20] = 'Proof of Valor',
            [21] = 'A Sanguinary Prelude',
            [22] = 'Dungeons and Dancers',
            [23] = 'Distorter of Time',
            [24] = 'The Will of the World',
            [25] = 'Fate in Haze',
            [26] = 'The Scent of Battle',
            [27] = 'Another World',
            [28] = 'A Hawk in Repose',
            [29] = 'The Battle of Xarcabard',
            [30] = 'Prelude to a Storm',
            [31] = "Storm's Crescendo",
            [32] = "Into the Beast's Maw",
            [33] = 'The Hunter Ensnared',
            [34] = 'Flight of the Lion',
            [35] = 'Fall of the Hawk',
            [36] = 'Darkness Descends',
            [37] = 'Adieu, Lilisette',
            [38] = 'By the Fading Light',
            [39] = 'Edge of Existence',
            [40] = 'Her Memories',
            [41] = 'Forget Me Not',
            [42] = 'Pillar of Hope',
            [43] = 'Glimmer of Life',
            [44] = 'Time Slips Away',
            [45] = 'When Wills Collide',
            [46] = 'Whispers of Dawn',
            [47] = 'A Dreamy Interlude',
            [48] = 'Cait in the Woods',
            [49] = 'Fork in the Road',
            [50] = 'Maiden of the Dusk',
            [51] = 'Where It All Began',
            [52] = 'A Token of Troth',
            [53] = 'Lest We Forget',
        },
        -- AMK packet ids = LSB amk ids = FFXIclopedia / BG-Wiki number minus 1.
        -- 0-3 already matched in ci_names.lua. 4-11 in the old table were shifted/wrong; 12-14 were missing.
        -- Id 14 = FFXIclopedia / BG-Wiki mission 15 "A Moogle Kupo d'Etat (Fin.)".
        [8] = {
            [4] = 'Curses! A Horrifically Harrowing Hex',
            [5] = "An Errand! The Professor's Price",
            [6] = 'Shock! Arrant Abuse of Authority',
            [7] = 'Lender Beware! Read the Fine Print',
            [8] = "Rescue! A Moogle's Labor of Love",
            [9] = 'Roar! A Cat Burglar Bares Her Fangs',
            [10] = 'Relief! A Triumphant Return',
            [11] = 'Joy! Summoned to a Fabulous Fete',
            [12] = 'A Challenge! You Could Be a Winner',
            [13] = 'Smash! A Malevolent Menace',
            [14] = "A Moogle Kupo d'Etat (Fin.)",
        },
    },
}
