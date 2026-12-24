# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Tests for tools/build_merit_points_ref.py and site/web/ref/merit_points.json."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SITE, "tools"))
import build_merit_points_ref as bmp  # noqa: E402

SAMPLE_LUA = """return {
    [64] = {id=64,en="Max HP",ja="HP上限",endesc="Increase maximum HP by 10.",jadesc="x"},
    [66] = {id=66,en="Max MP",ja="MP上限",endesc="Increase maximum MP by 10.",jadesc="x"},
    [68] = {id=68,en="Maximum Merit Points",ja="メリットポイント上限",endesc="Increase max merit points by 1.",jadesc="x"},
    [128] = {id=128,en="STR",ja="STR",endesc="Increase STR by 1.",jadesc="x"},
    [196] = {id=196,en="Sword Skill",ja="片手剣スキル",endesc="Increase Sword skill by 2.",jadesc="x"},
    [260] = {id=260,en="Enhancing Magic Skill",ja="強化魔法スキル",endesc="Increase Enhancing Magic skill by 2.",jadesc="x"},
    [324] = {id=324,en="Critical Hit Rate",ja="クリティカルヒット率",endesc="Increase crit rate by 1%.",jadesc="x"},
    [644] = {id=644,en="Ice Magic Accuracy",ja="氷属性魔法命中率",endesc="Increase Ice acc.",jadesc="x"},
    [1668] = {id=1668,en="Requiescat",ja="レクイエスカット",endesc="Learn Requiescat.",jadesc="x"},
    [2316] = {id=2316,en="Enfeebling Magic Duration",ja="弱体魔法効果時間",endesc="Increase duration.",jadesc="x"},
}"""


class TestMeritPointsRef(unittest.TestCase):
    def test_parser_maps_categories_keys_and_caps(self):
        doc = bmp.parse_merit_points_lua(SAMPLE_LUA)
        by_key = {r["key"]: r for r in doc["records"]}
        self.assertEqual(by_key["max_hp"]["category"], "hp_mp")
        self.assertEqual(by_key["max_hp"]["cap"], 15)
        self.assertEqual(by_key["maximum_merit_points"]["cap"], 45)
        self.assertEqual(by_key["str"]["category"], "attributes")
        self.assertEqual(by_key["str"]["cap"], 15)
        self.assertEqual(by_key["sword"]["category"], "combat_skills")
        self.assertEqual(by_key["sword"]["cap"], 8)
        self.assertEqual(by_key["enhancing"]["category"], "magic_skills")
        self.assertEqual(by_key["enhancing"]["cap"], 8)
        self.assertEqual(by_key["critical_hit_rate"]["category"], "others")
        self.assertEqual(by_key["critical_hit_rate"]["cap"], 5)
        self.assertEqual(by_key["requiescat"]["category"], "weapon_skills")
        self.assertEqual(by_key["requiescat"]["cap"], 5)
        self.assertEqual(by_key["ice_magic_accuracy"]["category"], "job_group_1")
        self.assertEqual(by_key["ice_magic_accuracy"]["job"], "RDM")
        self.assertEqual(by_key["enfeebling_magic_duration"]["category"], "job_group_2")
        self.assertEqual(by_key["enfeebling_magic_duration"]["job"], "RDM")

    def test_committed_merit_points_json_is_complete_and_valid(self):
        path = os.path.join(SITE, "web", "ref", "merit_points.json")
        self.assertTrue(os.path.isfile(path))
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        self.assertGreaterEqual(len(doc["records"]), 290)
        cats = {c["id"] for c in doc["categories"]}
        self.assertEqual(cats, {
            "hp_mp", "attributes", "combat_skills", "magic_skills",
            "others", "weapon_skills", "job_group_1", "job_group_2",
        })
        g1_jobs = {r["job"] for r in doc["records"] if r["category"] == "job_group_1"}
        g2_jobs = {r["job"] for r in doc["records"] if r["category"] == "job_group_2"}
        self.assertEqual(len(g1_jobs), 22)
        self.assertEqual(len(g2_jobs), 22)


if __name__ == "__main__":
    unittest.main()
