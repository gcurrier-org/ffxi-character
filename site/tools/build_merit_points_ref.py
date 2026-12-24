#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Generate site/web/ref/merit_points.json offline from Windower4/res/merit_points.lua.

Category structure and retail caps verified against Windower4/res/merit_points.lua
(high-byte category blocks id >> 6) and BG-Wiki Merit Points:
  - HP/MP: Max HP (15), Max MP (15), Maximum Merit Points (45) [category max 75]
  - Attributes: 7 base stats (15 each) [category max 105]
  - Combat Skills: 19 skills (8 each) [category max 152]
  - Magic Skills: 14 skills (8 each) [category max 112]
  - Others: 5 general merits (5 each) [category max 10]
  - Weapon Skills: 14 meritable weapon skills (5 each) [category max 15/25]
  - Job Group 1: per-job group 1 merits (5 each) [category max 10]
  - Job Group 2: per-job group 2 merits (5 each) [category max 10]
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
DEFAULT_OUT = os.path.join(SITE, "web", "ref", "merit_points.json")

ENTRY_RE = re.compile(
    r'\[(\d+)\]\s*=\s*\{[^\n]*?id=(\d+),en="([^"]*)"[^\n]*?endesc="([^"]*)"'
)

# Exact Windower merit_points.lua block (id >> 6) -> (category_id, category_label, job_abbr_or_None, default_cap)
GROUP1_JOBS = {
    6: "WAR", 7: "MNK", 8: "WHM", 9: "BLM", 10: "RDM", 11: "THF",
    12: "PLD", 13: "DRK", 14: "BST", 15: "BRD", 16: "RNG", 17: "SAM",
    18: "NIN", 19: "DRG", 20: "SMN", 21: "BLU", 22: "COR", 23: "PUP",
    24: "DNC", 25: "SCH", 27: "GEO", 28: "RUN",
}
GROUP2_JOBS = {
    32: "WAR", 33: "MNK", 34: "WHM", 35: "BLM", 36: "RDM", 37: "THF",
    38: "PLD", 39: "DRK", 40: "BST", 41: "BRD", 42: "RNG", 43: "SAM",
    44: "NIN", 45: "DRG", 46: "SMN", 47: "BLU", 48: "COR", 49: "PUP",
    50: "DNC", 51: "SCH", 53: "GEO", 54: "RUN",
}

GENERAL_BLOCKS = {
    1: ("hp_mp", "HP/MP", 15),
    2: ("attributes", "Attributes", 15),
    3: ("combat_skills", "Combat Skills", 8),
    4: ("magic_skills", "Magic Skills", 8),
    5: ("others", "Others", 5),
    26: ("weapon_skills", "Weapon Skills", 5),
}

CATEGORIES = [
    {"id": "hp_mp", "label": "HP/MP", "defaultCap": 15, "categoryMax": 75, "order": 1},
    {"id": "attributes", "label": "Attributes", "defaultCap": 15, "categoryMax": 105, "order": 2},
    {"id": "combat_skills", "label": "Combat Skills", "defaultCap": 8, "categoryMax": 152, "order": 3},
    {"id": "magic_skills", "label": "Magic Skills", "defaultCap": 8, "categoryMax": 112, "order": 4},
    {"id": "others", "label": "Others", "defaultCap": 5, "categoryMax": 10, "order": 5},
    {"id": "weapon_skills", "label": "Weapon Skills", "defaultCap": 5, "categoryMax": 15, "order": 6},
    {"id": "job_group_1", "label": "Job Group 1", "defaultCap": 5, "categoryMax": 10, "order": 7},
    {"id": "job_group_2", "label": "Job Group 2", "defaultCap": 5, "categoryMax": 10, "order": 8},
]

# Windower get_player().merits key normalization overrides where Windower strips suffixes
_KEY_OVERRIDES = {
    68: "maximum_merit_points",
    256: "divine",
    258: "healing",
    260: "enhancing",
    262: "enfeebling",
    264: "elemental",
    266: "dark",
    268: "summoning",
    270: "ninjutsu",
    272: "singing",
    274: "string_instrument",
    276: "wind_instrument",
    278: "blue_magic",
    280: "geomancy",
    282: "handbell",
}

_CAP_OVERRIDES = {
    68: 45,  # Maximum Merit Points: up to 45 ranks (+1 merit cap per rank, 30 -> 75)
}


def merit_key(mid, en_name, block):
    if mid in _KEY_OVERRIDES:
        return _KEY_OVERRIDES[mid]
    s = en_name.strip().lower()
    if block == 3 and s.endswith(" skill"):
        s = s[:-6]
    elif block == 4:
        if s.endswith(" magic skill"):
            s = s[:-12]
        elif s.endswith(" skill"):
            s = s[:-6]
    s = s.replace("'", "").replace(".", "").replace("/", "_")
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s


def parse_merit_points_lua(text):
    records = []
    seen_ids = set()
    for m in ENTRY_RE.finditer(text):
        mid = int(m.group(2))
        if mid in seen_ids:
            continue
        seen_ids.add(mid)
        en = m.group(3).strip()
        endesc = m.group(4).strip()
        block = mid >> 6
        if block in GENERAL_BLOCKS:
            cat_id, cat_label, default_cap = GENERAL_BLOCKS[block]
            job = None
        elif block in GROUP1_JOBS:
            cat_id, cat_label, default_cap = "job_group_1", "Job Group 1", 5
            job = GROUP1_JOBS[block]
        elif block in GROUP2_JOBS:
            cat_id, cat_label, default_cap = "job_group_2", "Job Group 2", 5
            job = GROUP2_JOBS[block]
        else:
            continue
        cap = _CAP_OVERRIDES.get(mid, default_cap)
        key = merit_key(mid, en, block)
        rec = {
            "id": mid,
            "key": key,
            "name": en,
            "category": cat_id,
            "categoryLabel": cat_label,
            "cap": cap,
            "description": endesc,
        }
        if job:
            rec["job"] = job
        records.append(rec)
    records.sort(key=lambda r: r["id"])
    return {
        "schemaVersion": "1.0",
        "sources": [
            {"name": "Windower4/res/merit_points.lua", "kind": "windower-resource"},
            {"name": "BG-Wiki Merit Points", "url": "https://www.bg-wiki.com/ffxi/Merit_Points", "kind": "caps-verification"},
        ],
        "categories": CATEGORIES,
        "records": records,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build site/web/ref/merit_points.json from Windower merit_points.lua")
    ap.add_argument("--source", required=True, help="Path to Windower4/res/merit_points.lua")
    ap.add_argument("--out", default=DEFAULT_OUT, help="Output JSON path (default: site/web/ref/merit_points.json)")
    args = ap.parse_args(argv)
    with open(args.source, "r", encoding="utf-8") as f:
        text = f.read()
    doc = parse_merit_points_lua(text)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"Wrote {len(doc['records'])} merit records to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
