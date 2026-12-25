# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""v1.4.1 tests: mid-battlefield ★One to Be Feared grouping, and the 2026-12-25 log line copies."""
import os
import shutil
import sys
import tempfile
import unittest

SITE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(SITE, "server"))

import battle_stats  # noqa: E402
import char_db  # noqa: E402

REF = battle_stats.load_ref(os.path.join(SITE, "web"))
FEARED = "\u2605One to Be Feared"

CLEAR = [
    "Battlefield clear time: 8 minutes, 30 seconds!",
    "Battlefield clear time: 8 minutes, 30 seconds!",
    "Battlefield clear time: 8 minutes, 30 seconds!",
    "The current battlefield clear time record is 1 minute 42 seconds.",
    "The current battlefield clear time record is 1 minute 42 seconds.",
    "The current battlefield clear time record is 1 minute 42 seconds.",
]


def stamped(lines, start=13 * 3600):
    out = []
    for i, line in enumerate(lines):
        t = start + i * 5
        out.append("[%02d:%02d:%02d] %s" % (t // 3600, (t // 60) % 60, t % 60, line))
    return out


def run_lines(zone=True, banner=False, first="Omega", second="Ultima", clear=True):
    lines = []
    if zone:
        lines.append("[CharacterInfo] zone: Sealion's Den (32)")
    if banner:
        lines.append("Entering the battlefield for ｲ★One to Be Fearedｳ!")
    lines += [
        "Scratcht starts casting Dia III on %s." % first,
        "%s hits Valaineral for 120 points of damage." % first,
        "Valaineral hits %s for 300 points of damage." % first,
        "Zeid defeats %s." % first,
        "Scratcht starts casting Dia III on %s." % second,
        "%s hits Valaineral for 90 points of damage." % second,
        "Zeid hits %s for 400 points of damage." % second,
        "Zeid defeats %s." % second,
    ]
    if clear:
        lines += CLEAR
    lines.append("Scratcht's Level Restriction effect wears off.")
    return stamped(lines)


def parse(lines):
    return battle_stats.parse_log("\n".join(lines), "Scratcht", REF, file_name="Scratcht_2026.12.25.log")


class TestMidBattlefieldGrouping(unittest.TestCase):
    def test_missing_banner_with_zone_groups_omega_then_ultima(self):
        fights = parse(run_lines(zone=True, banner=False))["fights"]
        self.assertEqual(len(fights), 1)
        self.assertEqual(fights[0]["bf"], FEARED)
        self.assertEqual(fights[0]["tier"], "bf")
        self.assertEqual(fights[0]["label"], FEARED)
        self.assertEqual(fights[0]["kills"], 2)
        self.assertEqual(sorted(fights[0]["enemies"]), ["Omega", "Ultima"])

    def test_missing_banner_and_missing_zone_groups(self):
        fights = parse(run_lines(zone=False, banner=False))["fights"]
        self.assertEqual(len(fights), 1)
        self.assertIsNone(fights[0]["area"])
        self.assertEqual(fights[0]["bf"], FEARED)
        self.assertEqual(fights[0]["kills"], 2)

    def test_logged_banner_still_one_battlefield_fight(self):
        fights = parse(run_lines(zone=True, banner=True))["fights"]
        self.assertEqual(len(fights), 1)
        self.assertEqual(fights[0]["bf"], FEARED)
        self.assertEqual(fights[0]["kills"], 2)

    def test_no_clear_line_keeps_separate_fights(self):
        fights = parse(run_lines(clear=False))["fights"]
        self.assertEqual([f["enemies"] for f in fights], [["Omega"], ["Ultima"]])
        self.assertTrue(all(f["bf"] is None for f in fights))

    def test_reversed_order_is_not_grouped(self):
        fights = parse(run_lines(first="Ultima", second="Omega"))["fights"]
        self.assertEqual(len(fights), 2)
        self.assertTrue(all(f["bf"] is None for f in fights))

    def test_other_zone_is_not_grouped(self):
        lines = run_lines(zone=True)
        lines[0] = lines[0].replace("Sealion's Den (32)", "Ru'Lude Gardens (243)")
        fights = parse(lines)["fights"]
        self.assertEqual(len(fights), 2)
        self.assertTrue(all(f["bf"] is None for f in fights))

    def test_other_enemies_are_not_grouped(self):
        fights = parse(run_lines(first="Omega", second="Pantagruel"))["fights"]
        self.assertEqual(len(fights), 2)
        self.assertTrue(all(f["bf"] is None for f in fights))


EARLY = [
    "[00:00:00] You have undertaken the limited-time Records of Eminence challenge.",
    "[00:01:15] === Weather Report ===",
    "[00:01:15] The Weather has changed to Fog (Non Elemental).",
    "[00:01:15] The Clear (Non Elemental) weather lasted 05 minutes and 18 seconds.",
]
SESSION = stamped([
    "[CharacterInfo] zone: Sealion's Den (32)",
    "[CharacterInfo] chat log on: every chat and battle line is now saved.",
    "Scratcht starts casting Dia III on Omega.",
    "Omega hits Valaineral for 120 points of damage.",
    "Zeid defeats Omega.",
    "Scratcht starts casting Dia III on Ultima.",
    "Ultima hits Valaineral for 90 points of damage.",
    "Zeid defeats Ultima.",
] + CLEAR + [
    "You obtain a copy of Rem's Tale, chapter 10!",
    "Scratcht's Level Restriction effect wears off.",
])


class TestDec25LogCopies(unittest.TestCase):
    """The 2026-12-25 pattern: early lines logged around midnight, then the day's file started again
    at 13:04. Live pushes and file imports of the same lines are both stored, and the live copy's
    line numbers run ahead of the file line numbers."""

    NAME = "Scratcht_2026.12.25.log"

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ffxi-v141-")
        self.db = char_db.CharacterDB(os.path.join(self.tmp, "Scratcht.db"))
        self.db.upsert_character("scratcht", name="Scratcht")

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def live(self, lines):
        return self.db.ingest_log_lines("scratcht", self.NAME, [{"text": l} for l in lines], ref=REF,
                                        char_name="Scratcht", log_date="2026-12-25")

    def filed(self, lines, size):
        return self.db.ingest_log_lines("scratcht", self.NAME, list(lines), ref=REF, char_name="Scratcht",
                                        log_date="2026-12-25", base_line_no=1, size_bytes=size)

    def test_restarted_day_file_counts_each_line_once(self):
        self.filed(EARLY[:1], size=103)          # first file of the day: line 1
        self.live(EARLY[:2])
        self.filed(EARLY[1:], size=172)         # file started again: line numbers restart at 1
        self.live(EARLY[2:] + SESSION)          # live numbering continues past the earlier lines
        self.filed(SESSION, size=70107)         # session file imported later, line numbers restart at 1
        stored = self.db._conn.execute("SELECT COUNT(*) FROM log_events WHERE source_file = ?", (self.NAME,)).fetchone()[0]
        self.assertGreater(stored, len(EARLY) + len(SESSION))
        canon = [r["raw_text"] for r in self.db._canonical_rows_locked("scratcht", self.NAME)]
        self.assertEqual(canon, EARLY + SESSION)
        self.assertEqual(canon.count("[13:00:20] Zeid defeats Omega."), 1)
        self.assertEqual(canon.count("[13:00:35] Zeid defeats Ultima."), 1)
        self.assertEqual(sum(1 for l in canon if "Battlefield clear time:" in l), 3)
        self.db._dup_repaired = False
        parsed = self.db.get_parsed_logs("scratcht", ref=REF, names=[self.NAME])[0]
        self.assertEqual(parsed["lines"], len(EARLY) + len(SESSION))
        self.assertEqual(len(parsed["fights"]), 1)
        self.assertEqual(parsed["fights"][0]["bf"], FEARED)
        self.assertEqual(parsed["fights"][0]["kills"], 2)

    def test_stored_split_fights_are_regrouped_on_first_read(self):
        self.live(SESSION)
        # simulate fights stored by an earlier parser: split Omega / Ultima rows
        self.db._conn.execute("UPDATE fights SET bf = NULL, tier = 'nm'")
        self.db._conn.execute("DELETE FROM fights")
        self.db._conn.execute(
            "INSERT INTO fights (character_key, source_file, fight_no, log_date, area, bf, label, tier, kills, enemies_json) "
            "VALUES ('scratcht', ?, 1, '2026-12-25', 'Sealion''s Den', NULL, 'Sealion''s Den', 'nm', 1, '[\"Omega\"]')",
            (self.NAME,),
        )
        self.db._conn.commit()
        self.db._dup_repaired = False
        fights = self.db.get_parsed_logs("scratcht", ref=REF, names=[self.NAME])[0]["fights"]
        self.assertEqual(len(fights), 1)
        self.assertEqual(fights[0]["bf"], FEARED)
        self.assertEqual(fights[0]["tier"], "bf")


if __name__ == "__main__":
    unittest.main()
