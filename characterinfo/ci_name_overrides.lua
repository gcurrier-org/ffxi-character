-- CharacterInfo bundled name overrides (DAT-derived: written by datnames 0.1.0 from the client's own d_msg tables; ships with the addon).
-- Generated 2026-12-05T17:14:36+01:00 from the FFXI client folder.
-- Sources: d_msg tables ROM/176/60.DAT, ROM/176/61.DAT, ROM/176/62.DAT, ROM/176/63.DAT, ROM/176/64.DAT, ROM/176/65.DAT, ROM/176/66.DAT, ROM/196/6.DAT, ROM/242/64.DAT, ROM/293/70.DAT, ROM/293/71.DAT, ROM/176/67.DAT, ROM/176/68.DAT, ROM/176/69.DAT, ROM/176/70.DAT, ROM/176/71.DAT, ROM/176/73.DAT, ROM/196/7.DAT, ROM/222/18.DAT, ROM/223/12.DAT, ROM/223/13.DAT, ROM/293/69.DAT, ROM/333/4.DAT, ROM/364/36.DAT, ROM/176/72.DAT, ROM/196/8.DAT (SHA256 in dat-manifest.json).
-- names come from the client DATs now (ci_names.lua). What is left here:
--   relocate: the client's Other Areas quest table lists Adoulin-block bits 39-45 and 47-49 as rows 1039-1049
--             (the Adoulin table has exactly those bits missing). Bit 39 'Full Fields' was already calibrated
--             against a retail quest log (2026-11-04); the others follow the same DAT rule.
--   missions: only overrides whose text differs from the DAT (local disambiguation of repeated names).
-- Format and precedence unchanged; see the original file's header.
return {
    names = {},
    relocate = {
        {from_log = 9, id = 39, to_log = 4, name = "Full Fields"},
        {from_log = 9, id = 40, to_log = 4, name = "Green Groves"},
        {from_log = 9, id = 41, to_log = 4, name = "Mining Missive"},
        {from_log = 9, id = 42, to_log = 4, name = "Pond Probing"},
        {from_log = 9, id = 43, to_log = 4, name = "Coastal Chaos"},
        {from_log = 9, id = 44, to_log = 4, name = "Seed Sowing"},
        {from_log = 9, id = 45, to_log = 4, name = "Flotsam Finding"},
        {from_log = 9, id = 47, to_log = 4, name = "Courtesy Crustacean"},
        {from_log = 9, id = 48, to_log = 4, name = "Trinket for the Tyrant"},
        {from_log = 9, id = 49, to_log = 4, name = "Hypnotic Hospitality"},
    },
    hide = {},
    missions = {
        [0] = {
            [8] = "Journey to Bastok (2)",
            [9] = "Journey to Windurst (2)",
        },
        [1] = {
            [8] = "The Emissary (San d'Oria 2)",
            [9] = "The Emissary (Windurst 2)",
        },
        [2] = {
            [8] = "The Three Kingdoms (San d'Oria 2)",
            [9] = "The Three Kingdoms (Bastok 2)",
        },
    },
}
