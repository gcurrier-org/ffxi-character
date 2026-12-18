#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Generate the SYNTHETIC test fixtures: a fictional character ("Testchar") and a few hand-made edge cases.

Everything here is invented. Nothing is copied from a real player's data. Game *reference* ids (job ids, zone ids,
spell ids, key item ids, home point indexes, ...) are used only as identifiers; which of them the fictional
character "has" is chosen by a seeded random generator or written out by hand below.

    python site/tests/fixtures/make_fixtures.py            # (re)write the fixtures
    python site/tests/fixtures/make_fixtures.py --check    # fail if the files on disk differ from what this script writes

The public repo's CI runs --check, so the fixtures cannot drift into hand-edited (or real) data unnoticed.
Output is deterministic (fixed seed, fixed timestamps, sorted keys, LF line ends).
"""
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.abspath(os.path.join(HERE, "..", ".."))
REPO = os.path.abspath(os.path.join(SITE, ".."))
REF = os.path.join(SITE, "web", "ref")
CURRENCY_LUA = os.path.join(REPO, "characterinfo", "ci_currency_fields.lua")

NAME, KEY, DIR = "Testchar", "testchar", "Testchar-data"
T0 = "2000-01-01T12:00:00+00:00"         # neutral timestamp used everywhere
T1 = "2000-01-01T12:00:05+00:00"
GEN = {"addon": "CharacterInfo", "version": "0.2.0-spec"}
CH = {"key": KEY, "name": NAME}


def rnd(tag):
    return random.Random("ffxi-site-fixtures/" + tag)


def ref(name):
    with open(os.path.join(REF, name), encoding="utf-8") as f:
        return json.load(f)


def travel_ref(name):
    return ref("travel/" + name)


def head(section, **extra):
    d = {"character": CH, "generator": GEN, "schemaVersion": "0.2", "section": section, "trigger": "manual", "updatedAt": T0}
    d.update(extra)
    return d


def bits_hex(ids, nbytes):
    b = bytearray(nbytes)
    for i in ids:
        b[i // 8] |= 1 << (i % 8)
    return b.hex()


# ------------------------------------------------------------------ character sheet
MAIN = {"abbr": "BLM", "id": 4, "level": 75, "name": "Black Mage"}
SUB = {"abbr": "RDM", "id": 5, "level": 37, "name": "Red Mage"}
NATION = {"id": 1, "name": "Bastok"}          # Bastok


def f_status():
    return head("status", source="windower-api", itemLevel=0, jobLevels=None, masterLevel=None, mainJob=MAIN, subJob=SUB,
                nation=NATION, nationRank=6, superiorLevel=0, zone=None,
                vitals={"capturedAt": T0, "hp": 1012, "maxHp": 1012, "mp": 1104, "maxMp": 1104, "source": "windower-api", "tp": 0})


def f_profile_stats():
    a = {"str": (41, 12), "dex": (52, 19), "vit": (44, 16), "agi": (47, 20), "int": (96, 71), "mnd": (63, 33), "chr": (39, 5)}
    return head("profile_stats", source="profile-packet", packet="0x061", capturedAt=None, attack=402, defense=318,
                attributes={k: {"base": b, "added": ad} for k, (b, ad) in a.items()},
                combat={"source": "checkparam", "packet": "0x029", "capturedAt": T0, "trigger": "login", "itemLevel": None,
                        "accuracy": 268, "attack": 251, "accuracySecondary": None, "attackSecondary": None,
                        "rangedAccuracy": 0, "rangedAttack": 0, "evasion": 233, "defense": 318,
                        "mainJob": {"abbr": MAIN["abbr"], "level": MAIN["level"]}, "subJob": {"abbr": SUB["abbr"], "level": SUB["level"]},
                        "gearItemIds": None},
                combatCheck=None,
                notProvided=["magicAccuracy", "magicEvasion", "magicDefenseBonus", "haste", "storeTp"],
                resistances={k: None for k in ("dark", "earth", "fire", "ice", "light", "lightning", "water", "wind")})


def f_skills():
    cats = ref("enums.json")["records"]["skills"]
    r = rnd("skills")
    levels = {36: 214, 35: 187, 37: 120, 34: 160, 33: 95, 12: 150, 28: 90, 29: 130}
    out = []
    for sid in sorted(int(k) for k in cats):
        if sid == 0 or cats[str(sid)]["category"] in ("None",):
            continue
        if sid in (13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 46, 47):   # unused ids in the reference table
            pass
        lv = levels.get(sid, r.randint(0, 60) if sid < 48 else r.randint(0, 12))
        out.append({"id": sid, "level": lv, "name": cats[str(sid)]["en"]})
    # crafts carry the rank from incoming 0x062 (addon 0.2.4): Cooking sits at the Amateur cap, two crafts passed Recruit
    ranks = {"Amateur": 0, "Recruit": 1}
    for s in out:
        if 48 <= s["id"] <= 57:
            rank = 1 if s["id"] in (51, 54) else 0
            s.update(rank=rank, rankName=[k for k, v in ranks.items() if v == rank][0], capped=s["level"] >= (rank + 1) * 10)
    return head("skills", source="windower-api", skills=out, craftRanks={"source": "packet 0x062", "at": "2000-01-01T11:59:00+00:00"})


def f_merits():
    keys = ["critical_hit_rate", "dark", "dex", "divine", "elemental", "enfeebling", "enfeebling_magic_duration", "enhancing", "healing",
            "ice_magic_accuracy", "int", "magic_accuracy", "max_hp", "max_mp", "maximum_merit_points", "mnd", "spell_interruption_rate",
            "str", "sword", "wind_magic_accuracy"]
    r = rnd("merits")
    inv = {k: r.randint(0, 3) for k in keys}
    inv["maximum_merit_points"] = 1
    return head("merits", source="windower-api", invested=inv, limitPoints=412, max=10, unspent=2)


def f_job_points():
    jobs = ref("enums.json")["records"]["jobs"]
    cats = {
        "BLM": ["aspir_effect", "burst_effect", "elemental_seal_effect", "magic_accuracy_bonus", "manafont_effect", "mana_wall_effect", "meteor_effect", "stun_effect", "subtle_sorcery_effect", "tier_five_effect"],
    }
    out = []
    for i in range(1, 23):
        ab = jobs[str(i)]["abbr"]
        out.append({"id": i, "abbr": ab, "capacityPoints": 0, "spent": 0, "unspent": 0, "categories": {c: 0 for c in cats.get(ab, [])}})
    return head("job_points", source="windower-api", jobs=out)


def currency_rows():
    rows = []
    with open(CURRENCY_LUA, encoding="utf-8") as f:
        for line in f:
            m = re.match(r'\s*\{(0x[0-9A-Fa-f]+),\s*"([^"]+)"', line)
            if m:
                rows.append((m.group(1).lower().replace("0x0", "0x"), m.group(2)))
    return rows


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def f_currencies():
    r = rnd("currencies")
    special = {"valor_points": 312, "kinetic_units": 1450, "unity_accolades": 880, "bayld": 2300, "cruor": 640}
    out = []
    for pk, label in currency_rows():
        k = slug(label)
        v = special.get(k, r.choice([0, 0, 0, 0, r.randint(1, 60), r.randint(1, 900)]))
        row = {"key": k, "label": label, "packet": "0x%03x" % int(pk, 16), "status": "ok", "value": v}
        if k == "valor_points":
            row["aliases"] = ["tabs"]
        out.append(row)
    out.append({"key": "gil", "label": "Gil", "packet": None, "status": "ok", "value": 48250})
    return head("currencies", trigger="manual", packets={"0x113": T0, "0x118": T0}, currencies=out)


# ------------------------------------------------------------------ items and bags
# Consumables use real item ids and names (small, well-known set). Gear uses invented ids >= 60001 and names "Test ...":
# a fictional wardrobe that cannot be mistaken for a real item list.
STOCK = [(4112, "Potion"), (4116, "Hi-Potion"), (4128, "Ether"), (4148, "Antidote"), (4150, "Eye Drops"), (4151, "Echo Drops"),
         (4154, "Holy Water"), (4155, "Remedy")]
GEAR = [(60001, "Test Staff"), (60002, "Test Grip"), (60003, "Test Hat"), (60004, "Test Robe"), (60005, "Test Gloves"),
        (60006, "Test Slacks"), (60007, "Test Boots"), (60008, "Test Gorget"), (60009, "Test Belt"), (60010, "Test Earring A"),
        (60011, "Test Earring B"), (60012, "Test Ring A"), (60013, "Test Ring B"), (60014, "Test Cape"), (60015, "Test Sling"),
        (60016, "Test Stone"), (60017, "Test Dagger"), (60018, "Test Hood"), (60019, "Test Tunic"), (60020, "Test Mitts")]
MISC = [(65001, "Test Material A"), (65002, "Test Material B"), (65003, "Test Material C"), (65004, "Test Crest"), (65005, "Test Seal")]
BAGS = [("inventory", 0, 80, True), ("safe", 1, 80, True), ("storage", 2, 80, True), ("temporary", 3, 0, False), ("locker", 4, 80, False),
        ("satchel", 5, 80, True), ("sack", 6, 80, True), ("case", 7, 80, True), ("wardrobe", 8, 80, True), ("safe2", 9, 80, True),
        ("wardrobe2", 10, 80, True), ("wardrobe3", 11, 80, False), ("wardrobe4", 12, 80, False), ("wardrobe5", 13, 80, False),
        ("wardrobe6", 14, 80, False), ("wardrobe7", 15, 80, False), ("wardrobe8", 16, 80, False), ("recycle", 17, 11, False)]


def bag_contents():
    """key -> list of (id, name, count). Echo Drops (4151) is deliberately spread over several bags."""
    r = rnd("bags")
    bags = {k: [] for k, *_ in BAGS}
    bags["inventory"] = [(4151, "Echo Drops", 12), (4112, "Potion", 5), (4128, "Ether", 3), (65001, "Test Material A", 7)]
    bags["satchel"] = [(4151, "Echo Drops", 40), (4155, "Remedy", 6), (4154, "Holy Water", 9), (4148, "Antidote", 20)]
    bags["sack"] = [(4151, "Echo Drops", 18), (65002, "Test Material B", 33), (65003, "Test Material C", 41)]
    bags["case"] = [(65004, "Test Crest", 55), (65005, "Test Seal", 99)]
    bags["safe"] = [(4116, "Hi-Potion", 14), (4150, "Eye Drops", 11)]
    bags["storage"] = [(65001, "Test Material A", 99), (65002, "Test Material B", 12)]
    bags["wardrobe"] = [(g, n, 1) for g, n in GEAR[:12]]
    bags["wardrobe2"] = [(g, n, 1) for g, n in GEAR[12:]]
    bags["safe2"] = [(4151, "Echo Drops", 99), (4128, "Ether", 20)]
    return bags


def f_bag(key, bid, mx, enabled, contents, wardrobe_slots):
    names = ref("enums.json")["records"]["bags"][str(bid)]
    items = [{"count": c, "id": i, "name": n, "slot": s} for s, (i, n, c) in enumerate(contents, 1)]
    return head("bag", source="windower-api",
                bag={"access": names["access"], "id": bid, "key": key, "name": names["en"]},
                enabled=enabled, max=mx, mogHouse=True, used=len(items), items=items)


def f_equipment(bags):
    slots = ["main", "sub", "range", "ammo", "head", "body", "hands", "legs", "feet", "neck", "waist", "left_ear", "right_ear", "left_ring",
             "right_ring", "back"]
    worn = {"main": 60001, "sub": 60002, "head": 60003, "body": 60004, "hands": 60005, "legs": 60006, "feet": 60007, "neck": 60008,
            "waist": 60009, "left_ear": 60010, "right_ear": 60011, "left_ring": 60012, "right_ring": 60013, "back": 60014}
    wardrobe = {i: (s, n) for s, (i, n, _) in enumerate(bags["wardrobe"], 1)}
    wardrobe2 = {i: (s, n) for s, (i, n, _) in enumerate(bags["wardrobe2"], 1)}
    out = []
    for sid, sl in enumerate(slots):
        iid = worn.get(sl)
        if iid is None:
            out.append({"item": None, "slot": sl, "slotId": sid})
            continue
        if iid in wardrobe:
            bag, (bs, nm) = {"id": 8, "name": "Wardrobe"}, wardrobe[iid]
        else:
            bag, (bs, nm) = {"id": 10, "name": "Wardrobe 2"}, wardrobe2[iid]
        out.append({"item": {"bag": bag, "bagSlot": bs, "id": iid, "name": nm}, "slot": sl, "slotId": sid})
    return head("equipment", source="windower-api", slots=out)


# ------------------------------------------------------------------ spells, trusts, key items, weapon skills
def learned_spells():
    r = rnd("spells")
    sp = ref("spells.json")["records"]
    pool = []
    for s in sp:
        lv = s.get("levels") or {}
        if s["type"] == "Trust":
            continue
        ok = ("4" in lv and lv["4"] <= 75) or ("5" in lv and lv["5"] <= 37)
        if ok and r.random() < 0.8:
            pool.append(s["id"])
    must = {261, 262, 263, 81, 122, 123}   # Warp, Warp II, Escape and three Teleport spells (their key items are in KEY_ITEMS_MUST)
    cant = {241}                      # Retrace is NOT learned (a routing test relies on that)
    ids = sorted((set(pool) | must) - cant)
    return ids


def learned_trusts():
    r = rnd("trusts")
    sp = [s["id"] for s in ref("spells.json")["records"] if s["type"] == "Trust"]
    ids = sorted(r.sample(sp, 36))
    if 896 not in ids:                # a well known trust (Shantotto): keep one fixed id the join test can name
        ids = sorted(ids[:-1] + [896])
    return ids


def f_spells(trusts):
    ids = sorted(set(learned_spells()) | set(trusts))
    return head("spells", source="windower-api", spellIds=ids)


def f_alter_ego_points():
    # Verified 2026-12-18 in-game 0x08E shape & values (11 upgrades, cap 1000, NO +1 offset)
    rows = [
        (8, "Max HP", 50, 60, 5, 6, 150),
        (9, "Max MP", 12, 60, 2, 2, 14),
        (10, "STR", 10, 60, 1, 2, 10),
        (11, "DEX", 10, 60, 1, 2, 10),
        (12, "VIT", 30, 60, 1, 4, 60),
        (13, "AGI", 10, 60, 1, 2, 10),
        (14, "INT", 30, 60, 1, 4, 60),
        (15, "MND", 30, 60, 1, 4, 60),
        (16, "CHR", 1, 60, 1, 1, 1),
        (17, "Combat Skills", 0, 60, 1, 1, 0),
        (18, "Magic Skills", 25, 60, 1, 3, 45),
    ]
    upgrades = [
        {
            "id": i, "name": n, "level": lv, "maxLevel": mx,
            "gainPerLevel": g, "totalBonus": lv * g, "nextCost": nc, "spentTotal": sp,
        }
        for i, n, lv, mx, g, nc, sp in rows
    ]
    return head(
        "alter_ego_points",
        source="0x08E",
        unlocked=True,
        unspent=60,
        cap=1000,
        totalSpent=sum(u["spentTotal"] for u in upgrades),
        upgrades=upgrades,
        capturedAt=T0,
    )


def f_celestite():
    # Verified 2026-12-18 in-game 0x08F shape & values
    owned = [
        {"index": 1, "itemId": 29425, "name": "Celestite (Acc.)"},
        {"index": 2, "itemId": 29426, "name": "Celestite (Evasion)"},
        {"index": 3, "itemId": 29427, "name": "Celestite (Attack)"},
        {"index": 4, "itemId": 29428, "name": "Celestite (Defense)"},
        {"index": 5, "itemId": 29429, "name": "Celestite (M. Atk.)"},
        {"index": 6, "itemId": 29430, "name": "Celestite (M. Def.)"},
    ]
    by_idx = {o["index"]: o for o in owned}
    set_defs = [
        (1, "Tank", 4),
        (2, "Melee Fighter", 1),
        (3, "Ranged Fighter", 1),
        (4, "Offensive Caster", 5),
        (5, "Healer", 6),
        (6, "Support", 2),
    ]
    sets = []
    for sid, sname, eq_idx in set_defs:
        eq = by_idx[eq_idx]
        slots = [
            {"slot": 1, "level": 1, "locked": False, "celestiteIndex": eq_idx, "celestiteItemId": eq["itemId"], "celestiteName": eq["name"]},
            {"slot": 2, "level": 0, "locked": True, "celestiteIndex": 0, "celestiteItemId": None, "celestiteName": None},
            {"slot": 3, "level": 0, "locked": True, "celestiteIndex": 0, "celestiteItemId": None, "celestiteName": None},
            {"slot": 4, "level": 0, "locked": True, "celestiteIndex": 0, "celestiteItemId": None, "celestiteName": None},
        ]
        sets.append({"id": sid, "name": sname, "slots": slots})
    return head("celestite", source="0x08F", unlocked=True, owned=owned, sets=sets, capturedAt=T0)


def f_trusts(trusts):
    return head("trusts", source="windower-api", trustIds=trusts)


KEY_ITEMS_MUST = [8, 352, 353, 910, 963, 2156]   # ids some routing/waypoint tests ask about (airship pass, two teleport items, a maw pass, a permit, ...)


def f_key_items():
    r = rnd("keyitems")
    perm = [k["id"] for k in ref("key_items.json")["records"] if k.get("category") == "Permanent Key Items"]
    ids = sorted(set(r.sample(perm, 40)) | set(KEY_ITEMS_MUST))
    return head("key_items", source="windower-api", keyItemIds=ids)


def f_weaponskills():
    sets = {2: [1, 2, 3], 12: [4, 5, 6, 7]}
    wt = [{"sampledAt": None, "skill": n, "skillId": i, "weaponSkillIds": sets.get(i, [1, 2, 3, 4])}
          for i, n in ((2, "Dagger"), (12, "Staff"))]
    return head("weaponskills", source="windower-api", weaponTypes=wt)


# ------------------------------------------------------------------ missions and quests (names are placeholders on purpose)
CHAPTERS = [  # (chapterKey, chapter label, storylineKey for completed[], storyline label)
    ("san_d_oria", "San d'Oria", "san_d_oria", "San d'Oria"), ("bastok", "Bastok", "bastok", "Bastok"), ("windurst", "Windurst", "windurst", "Windurst"),
    ("rise_of_the_zilart", "Rise of the Zilart", "rise_of_the_zilart_status_ids", "Rise of the Zilart (status ids)"),
    ("treasures_of_aht_urhgan", "Treasures of Aht Urhgan", "treasures_of_aht_urhgan", "Treasures of Aht Urhgan"),
    ("wings_of_the_goddess", "Wings of the Goddess", "wings_of_the_goddess", "Wings of the Goddess"),
]
MISSION_DONE = {   # invented completed id sets (all below 64)
    "san_d_oria": [], "bastok": [0, 1, 2, 3, 4, 6, 7, 8, 10, 11, 12, 14], "windurst": [],
    "rise_of_the_zilart_status_ids": [0, 1, 2, 3, 5, 6, 8], "treasures_of_aht_urhgan": list(range(0, 11)) + [13, 14],
    "wings_of_the_goddess": [0, 1, 2, 4, 5, 7, 8, 9, 12, 13, 16],
}
MISSION_NAMED = {  # a handful of invented names; everything else stays null (the addon leaves names null when its tables are absent)
    ("bastok", 0): "Test Bastok Mission 0", ("bastok", 1): "Test Bastok Mission 1", ("bastok", 2): "Test Bastok Mission 2",
    ("bastok", 3): "Test Bastok Mission 3", ("bastok", 4): "Test Bastok Mission 4", ("bastok", 7): "Test Bastok Mission 7",
    ("bastok", 8): "Test Bastok Mission 8", ("bastok", 10): "Test Bastok Mission 10", ("bastok", 11): "Test Bastok Mission 11",
    ("bastok", 12): "Test Bastok Mission 12", ("bastok", 14): "Test Bastok Mission 14",
    ("rise_of_the_zilart_status_ids", 0): "Test Zilart Mission 0", ("rise_of_the_zilart_status_ids", 1): "Test Zilart Mission 1",
    ("treasures_of_aht_urhgan", 0): "Test Aht Urhgan Mission 0", ("treasures_of_aht_urhgan", 1): "Test Aht Urhgan Mission 1",
    ("treasures_of_aht_urhgan", 2): "Test Aht Urhgan Mission 2",
}
CURRENT = [  # chapterKey, chapter, missionId, name, note, state
    ("san_d_oria", "San d'Oria", 65535, None, "", "none"),
    ("bastok", "Bastok", 15, "Test Bastok Mission 15", "", "active"),
    ("windurst", "Windurst", 65535, None, "", "none"),
    ("rise_of_the_zilart", "Rise of the Zilart", 9, "Test Zilart Mission 9", "ROZ status id 9", "active"),
    ("chains_of_promathia", "Chains of Promathia", 120, "Test CoP Mission 120", "", "active"),
    ("a_crystalline_prophecy", "A Crystalline Prophecy", 3, "Test ACP Mission 3", "", "active"),
    ("a_moogle_kupo_d_etat", "A Moogle Kupo d'Etat", 6, None, "packet id; name not in table", "unmapped"),
    ("a_shantotto_ascension", "A Shantotto Ascension", 1, "Test ASA Mission 1", "", "active"),
    ("seekers_of_adoulin", "Seekers of Adoulin", 40, "Test SoA Mission 40", "", "active"),
    ("rhapsodies_of_vana_diel", "Rhapsodies of Vana'diel", 21, "Test RoV Mission 21", "", "active"),
    ("treasures_of_aht_urhgan", "Treasures of Aht Urhgan", 15, "Test Aht Urhgan Mission 15", "", "active"),
    ("wings_of_the_goddess", "Wings of the Goddess", 17, None, "packet id; name not in table", "unmapped"),
    ("assault", "Assault", 0, None, "", "none"), ("campaign", "Campaign", 0, None, "", "none"),
    ("the_voracious_resurgence", "The Voracious Resurgence", 0, None, "", "none"),
]


def f_missions():
    comp = []
    for ck, ch, sk, sl in CHAPTERS:
        ids = MISSION_DONE[sk]
        comp.append({"storylineKey": sk, "storyline": sl, "chapterKey": ck, "count": len(ids), "bitfieldHex": bits_hex(ids, 8),
                     "completed": [{"id": i, "name": MISSION_NAMED.get((sk, i))} for i in ids]})
    cur = [{"chapterKey": a, "chapter": b, "missionId": c, "name": d, "note": e, "state": f} for a, b, c, d, e, f in CURRENT]
    parts = {str(k): T0 for k in list(range(48, 56 + 1, 8)) + list(range(80, 265, 8)) + [65534, 65535]}
    return head("missions", source="packet-0x056", allegiance={"nation": NATION, "rank": 6}, completed=comp, current=cur, partsCapturedAt=parts)


QUEST_LOGS = [  # key, logId, name, bytes, completed ids, current ids, (ids whose name is unknown)
    ("san_d_oria", 0, "San d'Oria", 32, [3, 9, 12], [], []),
    ("bastok", 1, "Bastok", 32, [1, 2, 5, 6, 8, 11, 14, 15, 18], [4, 20], []),
    ("windurst", 2, "Windurst", 32, [0, 4, 7, 9, 13], [10], []),
    ("jeuno", 3, "Jeuno", 32, [2, 3, 5, 8, 9, 14, 21, 22, 30, 33, 41], [6, 44, 52], [101, 144]),
    ("other_areas", 4, "Other Areas", 32, [1, 6, 7, 12], [2, 9], []),
    ("outlands", 5, "Outlands", 32, [3, 4], [1], []),
    ("aht_urhgan", 6, "Aht Urhgan", 16, [], [], []),
    ("crystal_war", 7, "Crystal War", 16, [0, 1, 4, 9, 15, 16], [20], []),
    ("abyssea", 8, "Abyssea", 32, [], [], []),
    ("adoulin", 9, "Adoulin", 32, [2, 3, 8], [5], []),
    ("coalition", 10, "Coalition", 32, [4], [], []),
]


def f_quests():
    logs = []
    for key, lid, nm, nbytes, done, cur, unnamed in QUEST_LOGS:
        # a couple of Jeuno quests are deliberately outside the name table (id 101 and 144 are put into the log as completed/current)
        done = sorted(set(done) | {i for i in unnamed if i in (101,)})
        cur = sorted(set(cur) | {i for i in unnamed if i in (144,)})
        ids = sorted(set(done) | set(cur))
        quests = [{"id": i, "name": None if i in unnamed else "Test %s Quest %d" % (nm, i), "status": "current" if i in cur else "completed"} for i in ids]
        logs.append({"key": key, "logId": lid, "name": nm, "completedCount": len(done), "currentCount": len(cur),
                     "completedHex": bits_hex(done, nbytes), "offerHex": bits_hex(ids, nbytes), "quests": quests})
    return head("quests", source="packet-0x05a", logs=logs)


# ------------------------------------------------------------------ travel
def hp_indexes():
    r = rnd("homepoints")
    cat = travel_ref("catalog_hp.json")["records"]
    must = {c["index"] for c in cat if c["zoneId"] in (26, 230, 235, 238)}
    idx = {c["index"] for c in cat if r.random() < 0.55} | must
    return sorted(idx)


def sg_offsets():
    r = rnd("guides")
    cat = travel_ref("catalog_sg.json")["records"]
    return sorted({c["offset"] for c in cat if r.random() < 0.45} | {0})


OPENED_PAST_MAWS = [101, 104, 110, 119]         # presentZoneIds of past-side maws (104 = the excluded one, kept to exercise the rule)


def f_travel(example):
    maws = {"capturedAt": T0, "source": "navrouter_import", "status": "ok", "openedZoneIds": OPENED_PAST_MAWS, "manual": {"add": [], "remove": []}}
    if example:
        maws["abysseaOpenedIds"] = None
        maws["manual"] = {"add": [], "remove": [], "abysseaAdd": [], "abysseaRemove": []}
    return head("travel",
                homePointSet={"capturedAt": None, "status": "not_received", "zoneId": None},
                homePoints={"capturedAt": T0, "raw": None, "registeredIndexes": hp_indexes(), "rhapsodyInWhite": None, "status": "ok"},
                maws=maws,
                survivalGuides={"capturedAt": T0, "raw": None, "registeredOffsets": sg_offsets(), "rhapsodyInWhite": False, "status": "ok"},
                unity={"capturedAt": None, "id": None, "points": None, "rank": None, "status": "not_received"},
                visitedZones={"capturedAt": None, "raw": None, "status": "not_received", "zoneIds": None},
                waypoints=dict({"capturedAt": None, "menuId": None, "raw": None, "status": "not_received"},
                               **({"registeredOffsets": None} if example else {})))


def wp_ok_block():
    """Waypoint block with 'ok' status: offsets chosen from the catalog, plus the always-ignored 4, 20 (auction) and 128 (enigmatic)."""
    r = rnd("waypoints")
    cat = travel_ref("catalog_wp.json")["records"]
    offs = {c["lsbOffset"] for c in cat if isinstance(c.get("lsbOffset"), int)}
    wp0 = next(c["lsbOffset"] for c in cat if c["id"] == "wp:0")
    wp9 = next(c["lsbOffset"] for c in cat if c["id"] == "wp:9")
    wp19 = next(c["lsbOffset"] for c in cat if c["id"] == "wp:19")
    pick = {o for o in sorted(offs) if r.random() < 0.5} | {wp0, wp9}
    pick.discard(wp19)
    reg = sorted(pick | {4, 20, 128})
    raw = ["0x%08x" % sum(1 << (o % 32) for o in reg if o // 32 == w) for w in range(8)]
    return {"status": "ok", "capturedAt": T0, "menuId": 5005, "raw": raw, "registeredOffsets": reg}


def f_missions_022():
    """Shape written by CharacterInfo 0.2.2 for storylines without a completed bitfield (invented ids and names)."""
    def derived(key, name, cur, cur_name, rows, note=""):
        return {"storylineKey": key, "chapterKey": key, "storyline": name, "count": len(rows), "bitfieldHex": None, "source": "derived-from-current",
                "derivedFrom": {"missionId": cur, "name": cur_name}, "note": note, "completed": [{"id": i, "name": "Test %s Mission %d" % (name, i)} for i in rows]}
    return {"schemaVersion": "0.2", "section": "missions", "source": "packet-0x056",
            "completed": [
                {"storylineKey": "san_d_oria", "storyline": "San d'Oria", "chapterKey": "san_d_oria", "count": 2, "bitfieldHex": bits_hex([1, 2], 8),
                 "completed": [{"id": 1, "name": "Test SD Mission 1"}, {"id": 2, "name": "Test SD Mission 2"}]},
                derived("a_crystalline_prophecy", "A Crystalline Prophecy", 3, "Test ACP Mission 3", [0, 1, 2]),
                derived("chains_of_promathia", "Chains of Promathia", 330, "Test CoP Mission 330", [100, 200, 300],
                        "inside The Road Forks: its parallel sub-missions are reported in a field whose layout is not verified, so only missions before The Road Forks are listed"),
                derived("seekers_of_adoulin", "Seekers of Adoulin", 999, None, [10, 20, 30], "value 999: storyline completed"),
                {"storylineKey": "the_voracious_resurgence", "chapterKey": "the_voracious_resurgence", "storyline": "The Voracious Resurgence", "count": 0, "bitfieldHex": None,
                 "source": "not_captured", "derivedFrom": {"missionId": 7, "name": None}, "note": "current value is not a verified DAT id for this storyline; completed missions not derived", "completed": []}],
            "current": [
                {"chapterKey": "a_crystalline_prophecy", "chapter": "A Crystalline Prophecy", "missionId": 3, "name": "Test ACP Mission 3", "note": "", "state": "active"},
                {"chapterKey": "chains_of_promathia", "chapter": "Chains of Promathia", "missionId": 330, "name": "Test CoP Mission 330", "note": "", "state": "active"},
                {"chapterKey": "the_voracious_resurgence", "chapter": "The Voracious Resurgence", "missionId": 7, "name": None, "note": "", "state": "unmapped"}]}


def f_job_points_022():
    cats = {"enhances_magic_accuracy": 3, "enhances_cure_potency": 2}
    zero = {"enhances_magic_accuracy": 0, "enhances_cure_potency": 0}
    return head("job_points", source="windower-api", jobs=[
        {"id": 5, "abbr": "RDM", "spent": 27, "unspent": 1, "capacityPoints": 120, "categories": cats, "categoriesStatus": "ok"},
        {"id": 3, "abbr": "WHM", "spent": 12, "unspent": 0, "capacityPoints": 40, "categories": cats, "categoriesStatus": "kept_previous"},
        {"id": 4, "abbr": "BLM", "spent": 9, "unspent": 2, "capacityPoints": 10, "categories": zero, "categoriesStatus": "not_received"}])


def f_visited_zones_022():
    return {"capturedAt": T0, "raw": "0f" + "00" * 47, "status": "ok", "zoneIds": [0, 1, 2, 3]}


# ------------------------------------------------------------------ small hand-made edge-case docs
def f_missions_partial():
    return {"schemaVersion": "0.2", "section": "missions", "current": [{"chapterKey": "the_voracious_resurgence", "chapter": "The Voracious Resurgence",
            "missionId": 0, "name": None, "note": "", "state": "none"}], "completed": []}


def f_missions_excerpt():
    return {"schemaVersion": "0.2", "section": "missions", "allegiance": {"nation": {"id": 0, "name": "San d'Oria"}, "rank": 3},
            "completed": [
                {"storylineKey": "san_d_oria", "storyline": "San d'Oria", "chapterKey": "san_d_oria", "count": 3, "bitfieldHex": bits_hex([0, 1, 2], 8),
                 "completed": [{"id": 0, "name": None}, {"id": 1, "name": "Test SD Mission 1"}, {"id": 2, "name": None}]},
                {"storylineKey": "wings_of_the_goddess", "storyline": "Wings of the Goddess", "chapterKey": "wings_of_the_goddess", "count": 2,
                 "bitfieldHex": bits_hex([3, 21], 8), "completed": [{"id": 3, "name": None}, {"id": 21, "name": None}]}],
            "current": [
                {"chapterKey": "rise_of_the_zilart", "chapter": "Rise of the Zilart", "missionId": 5, "name": "Test Zilart Mission 5", "note": "", "state": "active"},
                {"chapterKey": "a_moogle_kupo_d_etat", "chapter": "A Moogle Kupo d'Etat", "missionId": 8, "name": None, "note": "packet id; name not in table", "state": "unmapped"},
                {"chapterKey": "seekers_of_adoulin", "chapter": "Seekers of Adoulin", "missionId": 12, "name": "Test SoA Mission 12", "note": "", "state": "active"}]}


# ------------------------------------------------------------------ assemble
def build():
    """Return {relative path under fixtures/: json-able document}."""
    files = {}
    trusts = learned_trusts()
    bagc = bag_contents()
    sections = {
        "status": f_status(), "profile_stats": f_profile_stats(), "skills": f_skills(), "equipment": f_equipment(bagc), "merits": f_merits(),
        "job_points": f_job_points(), "currencies": f_currencies(), "weaponskills": f_weaponskills(), "key_items": f_key_items(),
        "spells": f_spells(trusts), "trusts": f_trusts(trusts), "alter_ego_points": f_alter_ego_points(), "celestite": f_celestite(), "missions": f_missions(), "quests": f_quests(), "travel": f_travel(False),
    }
    status = {"profile_stats": "partial", "currencies": "stale", "travel": "partial"}

    def tree(prefix, travel_doc):
        for k, v in sections.items():
            files["%s/%s.json" % (prefix, k)] = travel_doc if k == "travel" else v
        entries = [{"key": k, "path": "%s.json" % k, "schemaVersion": "0.2", "status": status.get(k, "ok"), "updatedAt": T0} for k in sections]
        for key, bid, mx, en in BAGS:
            doc = f_bag(key, bid, mx, en, bagc[key], None)
            files["%s/bags/%s.json" % (prefix, key)] = doc
            entries.append({"key": "bag." + key, "path": "bags/%s.json" % key, "schemaVersion": "0.2", "status": "ok", "updatedAt": T0})
        files["%s/manifest.json" % prefix] = head("manifest", files=entries)

    tree("data/" + DIR, f_travel(False))
    tree("examples", f_travel(True))
    chars = {"schemaVersion": "0.2", "section": "characters", "generator": {"addon": "CharacterInfo", "version": "0.2.0-spec"}, "updatedAt": T0,
             "characters": [{"dataDir": DIR, "itemLevel": 0, "key": KEY, "mainJob": MAIN, "subJob": SUB, "manifest": DIR + "/manifest.json",
                             "name": NAME, "updatedAt": T0}]}
    files["data/characters.json"] = chars
    files["examples/characters.json"] = chars
    files["missions.partial.json"] = f_missions_partial()
    files["missions.note-excerpt.json"] = f_missions_excerpt()
    files["travel.waypoints-ok.json"] = wp_ok_block()
    files["missions.derived-0.2.2.json"] = f_missions_022()
    files["job_points.categories-status-0.2.2.json"] = f_job_points_022()
    files["travel.visited-zones-0.2.2.json"] = f_visited_zones_022()
    return files


def render(doc):
    return json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


EXAMPLE_NOTE = """# Example note

This note belongs to **Testchar**, a fictional character used as sample data.
Nothing here is from a real player. You can delete this file, or replace the
`examples` folder with the files the CharacterInfo addon writes.
"""

TEXTS = {
    "data/Testchar-data/notes/welcome.md": EXAMPLE_NOTE,
}


def main(argv):
    files = build()
    bad = []
    if "--check" in argv:
        for rel, doc in files.items():
            p = os.path.join(HERE, rel)
            want = render(doc)
            have = open(p, encoding="utf-8", newline="").read() if os.path.isfile(p) else None
            if have != want:
                bad.append(rel)
        for rel, want in TEXTS.items():
            p = os.path.join(HERE, rel)
            have = open(p, encoding="utf-8", newline="").read() if os.path.isfile(p) else None
            if have != want:
                bad.append(rel)
        known = set(files) | set(TEXTS)
        extra = []
        for dp, _, fns in os.walk(HERE):
            for fn in fns:
                rel = os.path.relpath(os.path.join(dp, fn), HERE).replace(os.sep, "/")
                if fn in ("make_fixtures.py", "README.md"):
                    continue
                if rel.startswith("recipes/"):
                    continue  # hand-written inputs for tests/test_build_refdb.py, not made by this script
                if rel not in known and (fn.endswith(".json") or fn.endswith(".md")):
                    extra.append(rel)
        if bad or extra:
            print("fixtures differ from make_fixtures.py: changed/missing=%s unexpected=%s" % (bad[:10], extra[:10]))
            return 1
        print("fixtures match make_fixtures.py (%d files)" % (len(files) + len(TEXTS)))
        return 0
    for rel, doc in files.items():
        p = os.path.join(HERE, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(render(doc))
    for rel, text in TEXTS.items():
        p = os.path.join(HERE, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    print("wrote %d fixture files" % (len(files) + len(TEXTS)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
