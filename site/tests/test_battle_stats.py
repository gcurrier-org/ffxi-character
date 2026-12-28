# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Battle Stats (site 0.10.0): parser accuracy, Q1-Q5 aggregation, timestamps, multi-log filtering and the log API's security rules.

Run with the interpreter that has Starlette:  python -m unittest tests/test_battle_stats.py
The real-log tests use a Windower Logger file kept outside the repo (FFXI_REAL_LOG, default /workspace/ffxi-battle-stats/Scratcht_2026.12.20.log)
and are skipped when it is absent; everything else runs on a small made-up log built in this file."""
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SITE, "server"))
sys.path.insert(0, HERE)
import battle_stats as bs  # noqa: E402
import battle_helpers as bh  # noqa: E402
import server  # noqa: E402

REAL = os.environ.get("FFXI_REAL_LOG") or "/workspace/ffxi-battle-stats/Scratcht_2026.12.20.log"
REF = bs.load_ref(os.path.join(SITE, "web"))
BEL = "\x07"


def symlink_or_skip(test, src, dst, target_is_directory=False):
    """Create a symlink, or skip the test when the OS does not allow it (e.g. Windows without SeCreateSymbolicLinkPrivilege, WinError 1314)."""
    try:
        os.symlink(src, dst, target_is_directory=target_is_directory)
    except (OSError, NotImplementedError) as exc:
        test.skipTest("symlinks not available: %s" % (exc,))


def synthetic():
    """A made-up Logger file for 'Testchar': two field fights, a named enemy and a battlefield. All numbers are chosen so the tests can check them by hand.
    Field fight 1: party deals 100+250+20+1000+500+2000+7 = 3877; enemy deals 300+120+400+150 = 970.
    Field fight 2: party deals 90; NM fight: party deals 5000."""
    L = []
    a = L.append
    a("=== Area: Escha - Ru'Aun ===")
    a("=== Weather Report ===")
    a("Testchar starts casting Valaineral on Testchar.")
    a("(Valaineral) Let the blade of the conqueror once again bring glory to the kingdom!")
    a("Testchar starts casting Apururu on Testchar.")
    a("(Apururu) Hello there!")
    a("Testchar starts casting Shantotto on Testchar.")
    a("(Shantotto) Ohohohohoho!")
    a("Testchar hits the Hadal Gigas for 100 points of damage.")
    a("Testchar scores a critical hit!" + BEL + "The Hadal Gigas takes 250 points of damage.")
    a("Additional effect: The Hadal Gigas takes 20 additional points of damage.")
    a("Testchar uses Savage Blade." + BEL + "The Hadal Gigas takes 1000 points of damage.")
    a("Skillchain: Light." + BEL + "The Hadal Gigas takes 500 points of damage.")
    a("Shantotto casts Blizzard IV." + BEL + "Magic Burst! The Hadal Gigas takes 2000 points of damage.")
    a("Testchar casts Dia III." + BEL + "The Hadal Gigas takes 7 points of damage.")
    a("Testchar casts Slow II." + BEL + "The Hadal Gigas is slowed.")
    a("Testchar casts Distract II." + BEL + "The Hadal Gigas resists the spell.")
    a("Testchar casts Slow II." + BEL + "The Hadal Gigas is slowed.")
    a("Valaineral casts Flash.")
    a("Valaineral's Flash has no effect on the Hadal Gigas.")
    a("The Hadal Gigas hits Valaineral for 300 points of damage.")
    a("The Hadal Gigas hits Testchar for 120 points of damage.")
    a("The Hadal Gigas misses Valaineral.")
    a("Valaineral parries the Hadal Gigas's attack with his weapon.")
    a("The Hadal Gigas uses Hurl Rock." + BEL + "Valaineral takes 400 points of damage.")
    a("Testchar takes 150 points of damage.")
    a("Apururu casts Cure IV." + BEL + "Valaineral recovers 600 HP.")
    a("Apururu casts Erase." + BEL + "Testchar's Defense Down effect disappears!")
    a("Apururu casts Paralyna." + BEL + "Apururu successfully removes Valaineral's paralysis.")
    a("Valaineral defeats the Hadal Gigas.")
    a("Trisvain : Life is finite and fleeting.")           # NPC chat: never a battle line
    a("You find a Silver Beastcoin on the Hadal Gigas.")  # loot: never a battle line
    a("Testchar hits the Hadal Gigas for 90 points of damage.")
    a("Testchar defeats the Hadal Gigas.")
    a("=== Area: Western Altepa Desert ===")
    a("Testchar hits Cactuar Prime for 5000 points of damage.")
    a("Cactuar Prime hits Testchar for 80 points of damage.")
    a("Shantotto defeats Cactuar Prime.")
    a("=== Area: Sealion's Den ===")
    a("Entering the battlefield for \u2605Test Trial!")
    a("Testchar hits Omega for 700 points of damage.")
    a("Omega hits Testchar for 60 points of damage.")
    a("Valaineral defeats Omega.")
    a("Battlefield clear time: 1 minutes, 5 seconds!")
    return "\r\n".join(L) + "\r\n"


class TestParser(unittest.TestCase):
    def parse(self, text=None, **kw):
        return bs.parse_log(text if text is not None else synthetic(), "Testchar", REF, "Testchar_2026.12.20.log", "2026-12-20", **kw)

    def test_party_and_foes_are_learned_from_the_log(self):
        p = self.parse()
        self.assertIn("testchar", p["party"])
        for t in ("valaineral", "apururu", "shantotto"):
            self.assertIn(t, p["party"])
        self.assertEqual(sorted(p["foes"]), ["Cactuar Prime", "Hadal Gigas", "Omega"])

    def test_damage_dealt_and_taken_totals(self):
        p = self.parse()
        f = {x["bf"] or x["area"]: x for x in p["fights"]}
        f1 = [x for x in p["fights"] if x["area"] == "Escha - Ru'Aun"]
        self.assertEqual(len(f1), 2)
        self.assertEqual(f1[0]["party_dmg"], 3877)
        self.assertEqual(f1[0]["enemy_dmg"], 970)
        self.assertEqual(f1[1]["party_dmg"], 90)
        self.assertEqual(f1[0]["kills"], 1)
        self.assertEqual(f1[0]["tier"], "field")
        nm = [x for x in p["fights"] if x["area"] == "Western Altepa Desert"][0]
        self.assertEqual(nm["tier"], "nm")
        self.assertEqual(nm["party_dmg"], 5000)
        bf = [x for x in p["fights"] if x["bf"]][0]
        self.assertEqual(bf["bf"], "\u2605Test Trial")
        self.assertEqual(bf["tier"], "bf")
        self.assertEqual(bf["party_dmg"], 700)

    def test_damage_types(self):
        p = self.parse()
        sub = {}
        for e in p["events"]:
            if e["k"] == "dmg":
                sub[e["sub"]] = sub.get(e["sub"], 0) + e["amt"]
        self.assertEqual(sub["melee"], 100 + 90 + 5000 + 700)
        self.assertEqual(sub["crit"], 250)
        self.assertEqual(sub["ws"], 1000)
        self.assertEqual(sub["sc"], 500)
        self.assertEqual(sub["nuke"], 2000)
        self.assertEqual(sub["addl"], 20)
        self.assertEqual(sub["dot"], 7)
        mb = [e for e in p["events"] if e.get("mb")]
        self.assertEqual(len(mb), 1)
        self.assertEqual(mb[0]["e"], "Hadal Gigas")  # the "Magic Burst!" prefix is not part of the enemy's name

    def test_multi_target_move_continues_on_next_line(self):
        p = self.parse()
        hits = [e for e in p["events"] if e["k"] == "hit" and e.get("nm") == "Hurl Rock"]
        self.assertEqual(sorted((e["v"], e["amt"]) for e in hits), [("Testchar", 150), ("Valaineral", 400)])

    def test_enfeebles(self):
        p = self.parse()
        enf = [(e["nm"], e["out"]) for e in p["events"] if e["k"] == "enf"]
        self.assertEqual(enf.count(("Slow II", "land")), 2)
        self.assertIn(("Distract II", "resist"), enf)
        self.assertIn(("Flash", "noeffect"), enf)

    def test_non_battle_lines_leave_no_trace(self):
        p = self.parse()
        text = json.dumps(p["events"])
        for junk in ("Trisvain", "Silver Beastcoin", "Weather"):
            self.assertNotIn(junk, text)

    def test_cp932_battlefield_name(self):
        raw = b"=== Area: Sealion's Den ===\r\nEntering the battlefield for \x87\xb2\x81\x9aOne to Be Feared\x87\xb3!\r\nTestchar hits Omega for 5 points of damage.\r\nOmega hits Testchar for 2 points of damage.\r\n"
        p = bs.parse_log(bs.decode_log(raw), "Testchar", REF, "x.log", "2026-12-20")
        self.assertEqual(p["fights"][0]["bf"], "\u2605One to Be Feared")

    def test_timestamps_and_gap_split(self):
        text = synthetic()
        stamped = bh.add_timestamps(text, "19:00:00", 2)
        p = self.parse(stamped)
        self.assertTrue(p["has_ts"])
        ev = [e for e in p["events"] if e["ts"] is not None]
        self.assertEqual(len(ev), len(p["events"]))
        first = [e for e in p["events"] if e["k"] == "dmg"][0]
        self.assertEqual(first["ts"] % 86400, 19 * 3600 + 2 * 8)  # the first hit is line 9: 8 lines x 2 s after the start
        # a long quiet gap inside one area starts a new fight
        lines = text.replace("\r", "").split("\n")
        out = []
        for i, line in enumerate(lines):
            if not line:
                continue
            t = 19 * 3600 + i * 2 + (600 if i > 30 else 0)
            out.append("[%02d:%02d:%02d] %s" % (t // 3600, (t // 60) % 60, t % 60, line))
        p2 = self.parse("\n".join(out))
        self.assertGreaterEqual(len(p2["fights"]), len(p["fights"]))

    def test_no_timestamps_detected(self):
        self.assertFalse(self.parse()["has_ts"])

    def test_midnight_rollover_keeps_the_clock_moving(self):
        text = "[23:59:58] Testchar hits Omega for 5 points of damage.\n[00:00:02] Testchar hits Omega for 6 points of damage.\n[00:00:04] Omega hits Testchar for 2 points of damage.\n"
        p = bs.parse_log(text, "Testchar", REF, "x.log", "2026-12-20")
        t = [e["ts"] for e in p["events"]]
        self.assertEqual(t[1] - t[0], 4)

    def test_other_characters_name_is_not_hardcoded(self):
        text = synthetic().replace("Testchar", "Zedrin")
        p = bs.parse_log(text, "Zedrin", REF, "Zedrin_2026.12.20.log", "2026-12-20")
        self.assertEqual(sum(f["party_dmg"] for f in p["fights"]), 3877 + 90 + 5000 + 700)


def build(logs=None, enc="all", job="RDM"):
    p = bs.parse_log(synthetic(), "Testchar", REF, "Testchar_2026.12.20.log", "2026-12-20")
    p["job"] = job
    return bs.build_stats(logs or [p], "Testchar", REF, enc), p


class TestAggregation(unittest.TestCase):
    def test_summary_and_encounters(self):
        d, _ = build()
        s = d["summary"]
        self.assertEqual((s["fights"], s["kills"], s["party_damage"]), (4, 4, 3877 + 90 + 5000 + 700))
        keys = [e["key"] for e in d["encounters"]]
        self.assertIn("area:Escha - Ru'Aun", keys)
        self.assertIn("bf:\u2605Test Trial", keys)
        self.assertIn("enemy:Hadal Gigas", keys)
        d2, _ = build(enc="enemy:Hadal Gigas")
        self.assertEqual(d2["summary"]["fights"], 2)
        d3, _ = build(enc="bf:\u2605Test Trial")
        self.assertEqual(d3["summary"]["party_damage"], 700)

    def test_q1_curve_events_mode(self):
        _, p = build()
        c = bs.build_curve([p], "Testchar", REF, "all", None)
        self.assertEqual(c["mode"], "events")
        self.assertEqual(sum(b["party"] for b in c["buckets"]), 3877 + 90 + 5000 + 700)
        self.assertEqual(sum(b["enemy"] for b in c["buckets"]), 970 + 80 + 60)
        one = bs.build_curve([p], "Testchar", REF, "all", "0.1")
        self.assertEqual(one["party_total"], 3877)
        self.assertEqual(sum(b["mb"] for b in one["buckets"]), 1)
        self.assertEqual(sum(b["sc"] for b in one["buckets"]), 1)

    def test_q1_curve_time_mode(self):
        p = bs.parse_log(bh.add_timestamps(synthetic(), "19:00:00", 2), "Testchar", REF, "Testchar_2026.12.20.log", "2026-12-20")
        c = bs.build_curve([p], "Testchar", REF, "all", None)
        self.assertEqual(c["mode"], "time")
        self.assertEqual(c["unit"], "s")
        self.assertTrue(all(b["clock"] is None or 19 * 3600 <= b["clock"] < 20 * 3600 for b in c["buckets"]))
        self.assertTrue(any(b["clock"] is not None for b in c["buckets"]))

    def test_q1_danger_spike_and_sync(self):
        lines = ["Testchar hits Omega for 10 points of damage.", "Omega hits Testchar for 10 points of damage."] * 20
        lines += ["Omega hits Testchar for 9000 points of damage."]
        lines += ["Omega hits Testchar for 10 points of damage."] * 10
        lines += ["Testchar uses Savage Blade." + BEL + "Omega takes 500 points of damage.", "Skillchain: Light." + BEL + "Omega takes 800 points of damage."]
        lines += ["Shantotto casts Fire." + BEL + "Magic Burst! Omega takes 900 points of damage."]
        lines += ["Testchar hits Omega for 10 points of damage."] * 4
        text = "Testchar starts casting Shantotto on Testchar.\n(Shantotto) Hi\n" + "\n".join(lines) + "\n"
        p = bs.parse_log(text, "Testchar", REF, "x.log", "2026-12-20")
        c = bs.build_curve([p], "Testchar", REF, "all", None)
        self.assertTrue(c["spikes"])
        self.assertTrue(any(b["enemy"] >= 9000 for b in c["buckets"]))
        self.assertTrue(c["sync"])
        self.assertGreaterEqual(c["sync"][0]["sc"], 1)

    def test_q2_lineups_by_tier(self):
        d, _ = build()
        tiers = {t["tier"]: t for t in d["q2"]["tiers"]}
        self.assertEqual(set(tiers), {"field", "nm", "bf"})
        lu = tiers["field"]["lineups"]
        self.assertEqual(lu[0]["fights"], 2)
        self.assertIn("Valaineral", [t for row in lu for t in row["trusts"]])
        self.assertEqual(d["q2"]["metric"], "battle events per kill")

    def test_q3_damage_by_job(self):
        d, _ = build()
        jobs = {j["job"]: j for j in d["q3"]["jobs"]}
        self.assertIn("RDM", jobs)      # the character, job from the caller
        self.assertIn("BLM (Trust)", jobs)      # Shantotto, separated from player jobs
        lead = {c["key"]: c for c in d["q3"]["leaders"]}
        self.assertEqual(lead["nuke"]["rank"][0]["job"], "BLM (Trust)")
        self.assertEqual(lead["nuke"]["rank"][0]["total"], 2000)
        self.assertEqual(lead["ws"]["rank"][0]["job"], "RDM")
        self.assertEqual(lead["sc"]["rank"][0]["total"], 500)
        self.assertEqual(lead["dot"]["rank"][0]["total"], 7)
        self.assertEqual(lead["addl"]["rank"][0]["total"], 20)
        self.assertEqual(lead["crit"]["rank"][0]["total"], 250)
        d2, _ = build(job=None)
        self.assertIn("Unknown", {j["job"] for j in d2["q3"]["jobs"]})

    def test_q4_survivability(self):
        d, _ = build()
        q4 = d["q4"]
        mem = {m["name"]: m for m in q4["members"]}
        self.assertEqual(mem["Valaineral"]["taken"], 300 + 400)
        self.assertEqual(mem["Testchar"]["taken"], 120 + 150 + 80 + 60)
        self.assertEqual(mem["Valaineral"]["avoided"], 2)   # one miss, one parry
        self.assertEqual(q4["healers"][0]["name"], "Apururu")
        self.assertEqual(q4["healers"][0]["hp"], 600)
        rem = {r["name"]: r for r in q4["removers"]}
        self.assertEqual(rem["Apururu"]["n"], 2)
        self.assertEqual(q4["top_hits"][0]["amt"], 400)

    def test_q5_enfeebles(self):
        d, _ = build()
        sp = {s["spell"]: s for s in d["q5"]["spells"]}
        self.assertEqual((sp["Slow II"]["n"], sp["Slow II"]["land"]), (2, 2))
        self.assertEqual(sp["Distract II"]["resist"], 1)
        self.assertEqual(sp["Flash"]["noeffect"], 1)
        self.assertEqual(sp["Dia III"]["kind"], "DoT")
        self.assertEqual(sp["Dia III"]["land"], 1)
        self.assertEqual(sp["Slow II"]["tiers"]["field"]["rate"], 100.0)

    def test_payload_carries_no_leftover_line_counts(self):
        d, _ = build()
        text = json.dumps(d).lower()
        for bad in ("excluded", "ignored", "unclassified", "non_battle", "non-battle", "junk", "chat", "weather"):
            self.assertNotIn(bad, text)

    def test_multi_log_merge_and_date_order(self):
        a = bs.parse_log(synthetic(), "Testchar", REF, "Testchar_2026.12.19.log", "2026-12-19")
        b = bs.parse_log(synthetic(), "Testchar", REF, "Testchar_2026.12.20.log", "2026-12-20")
        d = bs.build_stats([a, b], "Testchar", REF, "all")
        self.assertEqual(d["summary"]["fights"], 8)
        self.assertEqual(d["summary"]["dates"], ["2026-12-19", "2026-12-20"])
        self.assertEqual(d["q5"]["total"], 2 * 5)  # per log: 2 Slow II, Distract II, Flash, Dia III


class TestJobResolver(unittest.TestCase):
    def status_dir(self, status):
        tmp = tempfile.mkdtemp(prefix="ffxisite-bs-job-")
        self.addCleanup(shutil.rmtree, tmp, True)
        if status is not None:
            with open(os.path.join(tmp, "status.json"), "w", encoding="utf-8") as f:
                f.write(status if isinstance(status, str) else json.dumps(status))
        return tmp

    def test_reads_mainjob_abbr_from_status_json(self):
        self.assertEqual(bs.JobResolver(self.status_dir({"mainJob": {"abbr": "RDM", "id": 5, "level": 99, "name": "Red Mage"}})).char_job, "RDM")

    def test_no_date_gate_on_status_json(self):
        st = {"mainJob": {"abbr": "WAR"}, "updatedAt": "2020-01-01T00:00:00+01:00", "vitals": {"capturedAt": "2020-01-01T00:00:00+01:00"}}
        self.assertEqual(bs.JobResolver(self.status_dir(st)).char_job, "WAR")

    def test_missing_or_odd_status_is_unknown(self):
        for st in (None, "not json", {}, {"mainJob": None}, {"mainJob": {}}, {"mainJob": {"abbr": 5}}, {"mainJob": {"abbr": "red mage"}}, [1, 2]):
            self.assertIsNone(bs.JobResolver(self.status_dir(st)).char_job, st)

    def test_resolver_only_takes_the_data_folder(self):
        # one argument: the character's data folder. Nothing in the logs folder can change the job.
        d = self.status_dir({"mainJob": {"abbr": "RDM"}})
        os.makedirs(os.path.join(d, "logs"))
        with open(os.path.join(d, "logs", "jobs.json"), "w") as f:
            json.dump({"x.log": "BLM"}, f)
        self.assertEqual(bs.JobResolver(d).char_job, "RDM")
        with self.assertRaises(TypeError):
            bs.JobResolver(d, os.path.join(d, "logs"))

    # ---- job_history.json, per fight
    def stamped(self, start="19:00:00"):
        return bs.parse_log(bh.add_timestamps(synthetic(), start, 2), "Testchar", REF, "Testchar_2026.12.20.log", "2026-12-20")

    def hist_dir(self, rows, status="WAR", **kw):
        d = self.status_dir({"mainJob": {"abbr": status}} if status else None)
        if rows is not None:
            bh.put_history(d, rows, **kw)
        return d

    def jobs_of(self, p, d):
        r = bs.JobResolver(d)
        r.assign(p)
        return [f["job"] for f in p["fights"]]

    def test_mid_session_swap_splits_the_fights(self):
        p = self.stamped()   # fights start 19:00:16, 19:01:04, 19:01:10, 19:01:20
        d = self.hist_dir([("2026-12-20T18:30:00+01:00", "RDM", "login"), ("2026-12-20T19:01:07+01:00", "WHM", "job_change")])
        self.assertEqual(self.jobs_of(p, d), ["RDM", "RDM", "WHM", "WHM"])
        self.assertEqual(p["job"], "WAR")   # the status.json job is only the fallback

    def test_entry_exactly_at_the_fight_time_counts(self):
        p = self.stamped()
        d = self.hist_dir([("2026-12-20T18:30:00+01:00", "RDM", "login"), ("2026-12-20T19:01:10+01:00", "WHM", "job_change")])
        self.assertEqual(self.jobs_of(p, d), ["RDM", "RDM", "WHM", "WHM"])

    def test_history_offsets_are_wall_clock(self):
        p = self.stamped()
        for off in ("+01:00", "+02:00", "-05:00"):
            d = self.hist_dir([("2026-12-20T18:30:00" + off, "RDM", "login"), ("2026-12-20T19:01:07" + off, "WHM", "job_change")])
            self.assertEqual(self.jobs_of(p, d), ["RDM", "RDM", "WHM", "WHM"], off)

    def test_history_is_sorted_and_bad_entries_skipped(self):
        p = self.stamped()
        d = self.hist_dir([("2026-12-20T19:01:07+01:00", "WHM", "job_change"), ("2026-12-20T18:30:00+01:00", "RDM", "login")])
        self.assertEqual(self.jobs_of(p, d), ["RDM", "RDM", "WHM", "WHM"])
        raw = json.dumps({"entries": [{"timestamp": "yesterday", "mainJob": {"abbr": "BLM"}}, {"timestamp": "2026-12-20T18:30:00+01:00", "mainJob": {"abbr": "red"}},
                                      {"timestamp": "2026-12-20T18:30:00+01:00"}, 5, {"timestamp": "2026-12-20T18:00:00+01:00", "mainJob": {"abbr": "RDM"}}]})
        d2 = self.hist_dir([], as_text=raw)
        self.assertEqual(self.jobs_of(p, d2), ["RDM"] * 4)
        self.assertEqual(len(bs.JobResolver(d2).history), 1)

    def test_midnight_rollover_in_the_log(self):
        p = bs.parse_log(bh.add_timestamps(synthetic(), "23:59:30", 2), "Testchar", REF, "Testchar_2026.12.20.log", "2026-12-20")
        starts = [f["start_ts"] for f in p["fights"]]
        self.assertTrue(starts[0] < 86400 <= starts[-1], starts)   # the log runs past midnight
        d = self.hist_dir([("2026-12-20T18:00:00+01:00", "RDM", "login"), ("2026-12-21T00:00:10+01:00", "WHM", "job_change")])
        jobs = self.jobs_of(p, d)
        self.assertEqual(jobs, ["WHM" if (s - 86400) >= 10 else "RDM" for s in starts])
        self.assertEqual(jobs[0], "RDM")
        self.assertEqual(jobs[-1], "WHM")
        # entries on both sides of midnight: before the first one the status.json job is used
        d2 = self.hist_dir([("2026-12-20T23:59:50+01:00", "WHM", "job_change"), ("2026-12-21T00:00:30+01:00", "RDM", "job_change")])
        self.assertEqual(self.jobs_of(p, d2), [("WHM" if s < 86430 else "RDM") if s >= 86390 else "WAR" for s in starts])

    def test_fallback_to_status_json(self):
        p = self.stamped()
        self.assertEqual(self.jobs_of(p, self.hist_dir(None)), ["WAR"] * 4)          # no history file
        self.assertEqual(self.jobs_of(p, self.hist_dir([])), ["WAR"] * 4)            # empty history
        self.assertEqual(self.jobs_of(p, self.hist_dir([], as_text="not json at all")), ["WAR"] * 4)
        late = self.hist_dir([("2026-12-20T20:00:00+01:00", "RDM", "login")])         # nothing at or before the fights
        self.assertEqual(self.jobs_of(p, late), ["WAR"] * 4)
        self.assertEqual(self.jobs_of(self.stamped("21:00:00"), late), ["RDM"] * 4)  # ...but fine for later fights
        self.assertEqual(self.jobs_of(p, self.hist_dir(None, status=None)), [None] * 4)   # nothing anywhere: unknown

    def test_fallback_for_untimestamped_logs_even_with_a_history(self):
        p = bs.parse_log(synthetic(), "Testchar", REF, "Testchar_2026.12.20.log", "2026-12-20")
        d = self.hist_dir([("2026-12-20T00:00:00+01:00", "RDM", "login"), ("2026-12-20T12:00:00+01:00", "WHM", "job_change")])
        self.assertEqual(self.jobs_of(p, d), ["WAR"] * 4)   # no clock in the log: the status.json job, never a guess from the history

    def test_each_log_is_placed_by_its_own_date(self):
        d = self.hist_dir([("2026-12-19T18:00:00+01:00", "BLM", "login"), ("2026-12-20T18:00:00+01:00", "RDM", "job_change")])
        a = bs.parse_log(bh.add_timestamps(synthetic(), "19:00:00", 2), "Testchar", REF, "Testchar_2026.12.19.log", "2026-12-19")
        b = self.stamped()
        r = bs.JobResolver(d)
        r.assign(a)
        r.assign(b)
        self.assertEqual({f["job"] for f in a["fights"]}, {"BLM"})
        self.assertEqual({f["job"] for f in b["fights"]}, {"RDM"})

    def test_signature_changes_with_the_history(self):
        a = bs.JobResolver(self.hist_dir([("2026-12-20T18:30:00+01:00", "RDM", "login")])).sig
        b = bs.JobResolver(self.hist_dir([("2026-12-20T18:30:00+01:00", "RDM", "login"), ("2026-12-20T19:01:07+01:00", "WHM", "job_change")])).sig
        self.assertNotEqual(a, b)

    def test_q3_credits_each_fight_to_the_job_played_then(self):
        p = self.stamped()
        d = self.hist_dir([("2026-12-20T18:30:00+01:00", "RDM", "login"), ("2026-12-20T19:01:07+01:00", "WHM", "job_change")])
        bs.JobResolver(d).assign(p)
        out = bs.build_stats([p], "Testchar", REF, "all")
        q3 = out["q3"]
        jobs = {j["job"]: j for j in q3["jobs"]}
        self.assertIn("Testchar", jobs["RDM"]["members"])
        self.assertIn("Testchar", jobs["WHM"]["members"])
        self.assertEqual(q3["char_jobs"], ["RDM", "WHM"])
        self.assertEqual(q3["main_job"], "RDM")
        # the character's damage is split between the two jobs, and nothing is lost: the whole equals the all-RDM and all-WHM runs
        def char_total(rows, job):
            q = bs.build_stats([rows], "Testchar", REF, "all")["q3"]
            return {j["job"]: j for j in q["jobs"]}[job]["total"]
        whole = char_total(self.stamped_with(self.hist_dir([("2026-12-20T18:30:00+01:00", "RDM", "login")])), "RDM")
        part_rdm, part_whm = jobs["RDM"]["total"], jobs["WHM"]["total"]
        self.assertEqual(part_rdm + part_whm, whole)
        self.assertTrue(0 < part_rdm < whole and 0 < part_whm < whole)

    def stamped_with(self, d):
        p = self.stamped()
        bs.JobResolver(d).assign(p)
        return p

    def test_q2_member_job_is_the_one_used_in_most_of_the_lineup_fights(self):
        rr = [{"f": {"job": "RDM"}, "lg": {}}, {"f": {"job": "WHM"}, "lg": {}}, {"f": {"job": "WHM"}, "lg": {}}]
        self.assertEqual(bs._lineup_char_job(rr), "WHM")
        self.assertEqual(bs._lineup_char_job(rr[:2]), "RDM")   # tie: the earlier fight
        self.assertIsNone(bs._lineup_char_job([{"f": {"job": None}, "lg": {}}]))

    def test_combatant_jobs(self):
        lg = {"job": "RDM"}
        f = {"job": "WHM"}
        self.assertEqual(bs._job_of("Testchar", lg, f, "Testchar", REF), "WHM")                   # the character: the job on that fight
        self.assertEqual(bs._job_of("Shantotto", lg, f, "Testchar", REF), REF["trusts"][bs.pkey("Shantotto")]["job"])   # a trust: ref/trusts.json
        self.assertIsNone(bs._job_of("Some Stranger", lg, f, "Testchar", REF))                    # anyone else: unknown, never guessed
        self.assertIsNone(bs._job_of("Testchar", lg, {"job": None}, "Testchar", REF))

    def test_no_sidecar_in_shipped_sources(self):
        banned = "jobs" + ".json"
        for rel in ("server/battle_stats.py", "server/server.py", "web/battle_stats.html", "web/js/pages/battle_stats.js", "web/js/lib/battle_stats.js"):
            with open(os.path.join(SITE, rel), encoding="utf-8") as f:
                self.assertNotIn(banned, f.read(), rel)


class TestTrustLogNames(unittest.TestCase):
    """Site 0.10.1: trust combat-log names, ranged / ability-only trusts in the pre-scan, area damage on every target, no arrow in enemy names.
    All logs here are made up."""

    def parse(self, lines, char="Testchar"):
        return bs.parse_log("\r\n".join(lines) + "\r\n", char, REF, char + "_2026.12.23.log", "2026-12-23")

    def fight(self, p, i=0):
        return p["fights"][i]

    def test_ark_angel_log_names_are_trusts(self):
        for spell, log_name, job in (("AAEV", "ArkEV", "PLD"), ("AAHM", "ArkHM", "NIN"), ("AATT", "ArkTT", "BLM"),
                                     ("AAMR", "ArkMR", "BST"), ("AAGK", "ArkGK", "SAM")):
            t = bs._trust_of(log_name, REF)
            self.assertIsNotNone(t, log_name)
            self.assertEqual(t["job"], job, log_name)
            self.assertEqual(bs.dname(log_name, REF), log_name)          # the log name stays the display name
            self.assertEqual(bs._job_of(log_name, {"summoned": []}, {}, "Testchar", REF), job)
        self.assertEqual(bs._trust_of("ArkEV", REF)["role"], "Tank")
        # schema of ref/trusts.json is untouched: the spell names are still the keys
        self.assertIn("aaev", REF["trusts"])
        self.assertNotIn("arkev", REF["trusts"])
        self.assertEqual(REF["sig"].split("-")[0], str(len(REF["trusts"])))

    def test_other_log_name_aliases(self):
        self.assertEqual(bs._trust_of("InvincibleShld", REF)["name"], "I. Shield")
        self.assertEqual(bs._trust_of("JakohWahcondalo", REF)["name"], "Jakoh")
        self.assertEqual(bs._trust_of("SemihLafihna", REF)["name"], "Semih Lafihna")   # spaces are folded by pkey
        self.assertEqual(bs._trust_of("Apururu", REF)["name"], "Apururu")

    def test_shared_log_names_follow_the_summon_line(self):
        # Shantotto II is printed "Shantotto"; so are the other "II" trusts under their base name
        self.assertEqual(bs._trust_of("Shantotto", REF, ["shantottoii"])["name"], "Shantotto II")
        self.assertEqual(bs._trust_of("Shantotto", REF, ["shantotto"])["name"], "Shantotto")
        self.assertEqual(bs._trust_of("Shantotto", REF, [])["name"], "Shantotto")      # no summon line: the trust of that name
        self.assertEqual(bs._trust_of("Excenmille", REF, ["excenmilles"])["job"], "WAR")
        self.assertEqual(bs._trust_of("Excenmille", REF, [])["job"], "PLD")
        self.assertEqual(bs._trust_of("Mumor", REF, ["mumorii"])["job"], "BLM")
        self.assertEqual(bs._trust_of("NajaSalaheem", REF, ["naja"])["name"], "Naja")
        self.assertEqual(bs._trust_of("NajaSalaheem", REF, [])["name"], "Naja Salaheem")
        p = self.parse(["Testchar starts casting Shantotto II on Testchar.", "(Shantotto) Ohohohohoho!",
                        "Shantotto hits the Big Bat for 100 points of damage.", "The Big Bat hits Shantotto for 10 points of damage.",
                        "Shantotto defeats the Big Bat."])
        self.assertIn("shantottoii", p["summoned"])
        self.assertEqual(bs._job_of("Shantotto", p, {}, "Testchar", REF), "BLM")
        self.assertEqual(bs._trust_of("Shantotto", REF, p["summoned"])["name"], "Shantotto II")

    def lumber(self):
        """Made-up fight like the Lumber Jill log: ArkEV tanks, SemihLafihna only shoots and uses abilities, an area spell hits ArkEV first."""
        return [
            "Lumber Jill hits Testchar for 300 points of damage.",
            "ArkEV hits Lumber Jill for 15 points of damage.",
            "Lumber Jill hits ArkEV for 150 points of damage.",
            "Additional effect: ArkEV takes 45 additional points of damage.",
            "SemihLafihna's ranged attack scores a critical hit!" + BEL + "Lumber Jill takes 110 points of damage.",
            "SemihLafihna's ranged attack strikes true, pummeling Lumber Jill for 90 points of damage!",
            "SemihLafihna uses Stealth Shot.",
            "Lumber Jill casts Stonega V." + BEL + "ArkEV takes 1000 points of damage.",
            "Koru-Moru takes 1100 points of damage.",
            "Testchar takes 800 points of damage.",
            "Koru-Moru casts Refresh II." + BEL + "Koru-Moru gains the effect of Refresh.",
            "Testchar casts Slow II." + BEL + "\u2192Lumber Jill resists the spell." + BEL + "\u2192Immunobreak!",
            "Lumber Jill uses Whirling." + BEL + "Testchar takes 50 points of damage.",
            "ArkEV takes 60 points of damage.",
            "SemihLafihna takes 70 points of damage.",
            "Testchar defeats Lumber Jill.",
        ]

    def test_arkev_and_ranged_trust_are_party_not_enemies(self):
        p = self.parse(self.lumber())
        for t in ("arkev", "semihlafihna", "korumoru"):
            self.assertIn(t, p["party"])
        self.assertEqual(p["foes"], ["Lumber Jill"])
        f = self.fight(p)
        self.assertEqual(f["enemies"], ["Lumber Jill"])
        # enemy damage: melee 300+150, addl 45, Stonega V 1000+1100+800, Whirling 50+60+70
        self.assertEqual(f["enemy_dmg"], 300 + 150 + 45 + 1000 + 1100 + 800 + 50 + 60 + 70)
        # party damage: ArkEV 15, Semih ranged crit 110 + ranged 90
        self.assertEqual(f["party_dmg"], 15 + 110 + 90)
        d = bs.build_stats([p], "Testchar", REF, "all")
        self.assertEqual([e["name"] for e in d["summary"]["enemies"]], ["Lumber Jill"])

    def test_ranged_only_trust_is_found_by_prescan(self):
        # only ranged lines name this trust: no hits, uses or casts
        p = self.parse(["Testchar hits the Big Bat for 10 points of damage.",
                        "SemihLafihna's ranged attack strikes true, pummeling the Big Bat for 90 points of damage!",
                        "The Big Bat hits SemihLafihna for 40 points of damage.",
                        "SemihLafihna's ranged attack misses.",
                        "Testchar defeats the Big Bat."])
        self.assertIn("semihlafihna", p["party"])
        self.assertEqual(self.fight(p)["enemies"], ["Big Bat"])
        self.assertEqual(self.fight(p)["party_dmg"], 100)
        self.assertEqual(self.fight(p)["enemy_dmg"], 40)

    def test_uses_miss_names_the_actor_and_duplicate_guard_is_gone(self):
        import inspect
        src = inspect.getsource(bs._prescan)
        self.assertEqual(src.count("if P_USES_MISS.match(a):"), 0)
        p = self.parse(["Testchar hits the Big Bat for 10 points of damage.",
                        "Qultada uses Light Shot, but misses the Big Bat.",
                        "The Big Bat hits Qultada for 40 points of damage.",
                        "Testchar defeats the Big Bat."])
        self.assertIn("qultada", p["party"])
        self.assertEqual(self.fight(p)["enemies"], ["Big Bat"])
        self.assertEqual(self.fight(p)["enemy_dmg"], 40)

    def test_area_follow_up_damage_counts_for_every_party_member_and_trust(self):
        p = self.parse(self.lumber())
        hits = [e for e in p["events"] if e["k"] == "hit"]
        stonega = sorted((e["v"], e["amt"]) for e in hits if e.get("nm") == "Stonega V")
        self.assertEqual(stonega, [("ArkEV", 1000), ("Koru-Moru", 1100), ("Testchar", 800)])
        whirling = sorted((e["v"], e["amt"]) for e in hits if e.get("nm") == "Whirling")
        self.assertEqual(whirling, [("ArkEV", 60), ("SemihLafihna", 70), ("Testchar", 50)])
        self.assertTrue(all(e["src"] == "Lumber Jill" for e in hits if e.get("nm") in ("Stonega V", "Whirling")))
        d = bs.build_stats([p], "Testchar", REF, "all")
        taken = {m["name"]: m["taken"] for m in d["q4"]["members"]}
        self.assertEqual(taken["ArkEV"], 150 + 45 + 1000 + 60)
        self.assertEqual(taken["Semih Lafihna"], 70)

    def test_no_arrow_in_enemy_names(self):
        p = self.parse(self.lumber())
        res = [e for e in p["events"] if e["k"] == "enf" and e.get("out") == "resist"]
        self.assertEqual([(e["e"], e["nm"]) for e in res], [("Lumber Jill", "Slow II")])
        names = [n for f in p["fights"] for n in f["enemies"]] + p["foes"]
        self.assertFalse(any("\u2192" in n for n in names), names)
        self.assertEqual(bs._nm("\u2192Lumber Jill")[0], "Lumber Jill")
        self.assertEqual(bs._nm("\u2192the Big Bat")[0], "Big Bat")


@unittest.skipUnless(os.path.isfile(REAL), "real Logger file not present")
class TestRealLog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(REAL, "rb") as f:
            cls.p = bs.parse_log(bs.decode_log(f.read()), "Scratcht", REF, "Scratcht_2026.12.20.log", "2026-12-20")
        cls.p["job"] = "RDM"
        cls.d = bs.build_stats([cls.p], "Scratcht", REF, "all")

    def test_totals_match_the_hand_checked_prototype(self):
        s = self.d["summary"]
        self.assertEqual(s["party_damage"], 730660)
        self.assertEqual(s["enemy_damage"], 72889)
        self.assertEqual(s["kills"], 44)
        self.assertEqual(s["fights"], 44)
        self.assertEqual(self.d["q4"]["total_healed"], 73803)

    def test_enemies_and_party(self):
        self.assertEqual(sorted(self.p["foes"]), ["Adamastor", "Bathyal Gigas", "Eschan Il'aern", "Eschan Il'aern's Spirit", "Hadal Gigas", "Omega", "Pantagruel", "Ultima"])
        self.assertEqual(len(self.p["party"]), 10)

    def test_battlefield_and_tiers(self):
        bf = [f for f in self.p["fights"] if f["bf"]]
        self.assertEqual([f["bf"] for f in bf], ["\u2605One to Be Feared"])
        self.assertEqual(bf[0]["tier"], "bf")
        tiers = {f["tier"] for f in self.p["fights"]}
        self.assertEqual(tiers, {"field", "nm", "bf"})

    def test_all_five_questions_have_data(self):
        d = self.d
        self.assertTrue(d["q2"]["tiers"])
        self.assertGreaterEqual(d["q3"]["job_count"], 5)
        self.assertGreater(d["q4"]["total_taken"], 0)
        self.assertGreater(d["q5"]["total"], 100)
        c = bs.build_curve([self.p], "Scratcht", REF, "all", None)
        self.assertEqual(c["mode"], "events")
        self.assertTrue(c["spikes"] and c["sync"])

    def test_no_junk_reaches_the_payload(self):
        blob = json.dumps(self.d) + json.dumps(bs.build_curve([self.p], "Scratcht", REF, "all", None))
        for bad in ("Trisvain", "Kupower", "Weather", "excluded", "ignored", "unclassified", "Records of Eminence", "sparks", "cruor", "Magic Burst!"):
            self.assertNotIn(bad, blob)

    def test_timestamped_copy_parses_the_same(self):
        with open(REAL, "rb") as f:
            text = bs.decode_log(f.read())
        p = bs.parse_log(bh.add_timestamps(text, "18:00:00", 1), "Scratcht", REF, "Scratcht_2026.12.21.log", "2026-12-21")
        self.assertTrue(p["has_ts"])
        self.assertEqual(sum(e["amt"] for e in p["events"] if e["k"] == "dmg"), 730660)
        c = bs.build_curve([p], "Scratcht", REF, "all", None)
        self.assertEqual(c["mode"], "time")


class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ffxisite-bs-")
        cls.root = os.path.join(cls.tmp, "FFXI-Character")
        cls.ddir = bh.make_root(cls.root, name="Testchar", job="RDM", status_day="2026-12-20")
        bh.put_log(cls.ddir, "Testchar_2026.12.19.log", synthetic())
        bh.put_log(cls.ddir, "Testchar_2026.12.20.log", bh.add_timestamps(synthetic(), "19:00:00", 2))
        cfg_path = os.path.join(cls.tmp, "server-config.json")
        with open(cfg_path, "w") as f:
            json.dump({"host": "127.0.0.1", "port": 0, "dataRoot": cls.root, "webRoot": os.path.join(SITE, "web"), "maxUploadBytes": 65536, "maxLogBytes": 200000}, f)
        cls.cfg = server.load_config(cfg_path)
        cls.srv = server.make_server(cls.cfg)
        cls.port = cls.srv.port
        cls.t = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.t.start()
        if not cls.srv.wait_ready(timeout=10):
            raise RuntimeError("test server did not start")

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def req(self, method, path, body=None, headers=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        h = {"Host": host or "127.0.0.1:%d" % self.port}
        h.update(headers or {})
        c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in h.items():
            if v is not None:
                c.putheader(k, v)
        if body is not None and "Content-Length" not in h:
            c.putheader("Content-Length", str(len(body)))
        c.endheaders()
        if body:
            c.send(body)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def get(self, path):
        r, d = self.req("GET", path)
        return r.status, (json.loads(d) if d[:1] in (b"{", b"[") else d)

    def put(self, name, body, key="testchar", extra=None):
        h = {"X-FFXI-Site": "1", "Origin": "http://127.0.0.1:%d" % self.port}
        h.update(extra or {})
        return self.req("PUT", "/api/battle-stats/%s/logs/%s" % (key, name), body, h)

    # ---- reading
    def test_list_logs(self):
        st, d = self.get("/api/battle-stats/testchar/logs")
        self.assertEqual(st, 200)
        names = [x["name"] for x in d["logs"]]
        self.assertIn("Testchar_2026.12.19.log", names)
        by = {x["name"]: x for x in d["logs"]}
        self.assertFalse(by["Testchar_2026.12.19.log"]["timestamps"])
        self.assertTrue(by["Testchar_2026.12.20.log"]["timestamps"])
        self.assertEqual(d["charJob"], "RDM")                           # status.json mainJob.abbr
        self.assertNotIn("job", by["Testchar_2026.12.19.log"])          # one job for the character, not one per log
        self.assertEqual(d["folder"], "Testchar-data/logs")

    def test_stats_all_and_filters(self):
        st, d = self.get("/api/battle-stats/testchar/stats")
        self.assertEqual(st, 200)
        self.assertEqual(d["summary"]["fights"], 8)
        st, d = self.get("/api/battle-stats/testchar/stats?from=2026-12-20")
        self.assertEqual(d["summary"]["fights"], 4)
        self.assertEqual([x["name"] for x in d["logs"]], ["Testchar_2026.12.20.log"])
        st, d = self.get("/api/battle-stats/testchar/stats?to=2026-12-19")
        self.assertEqual([x["name"] for x in d["logs"]], ["Testchar_2026.12.19.log"])
        st, d = self.get("/api/battle-stats/testchar/stats?logs=Testchar_2026.12.19.log")
        self.assertEqual(d["summary"]["fights"], 4)
        st, d = self.get("/api/battle-stats/testchar/stats?from=2030-01-01")
        self.assertEqual(d["summary"]["fights"], 0)
        st, d = self.get("/api/battle-stats/testchar/stats?enc=bf:%E2%98%85Test%20Trial")
        self.assertEqual(d["summary"]["fights"], 2)

    def test_curve_endpoint_time_and_events(self):
        st, c = self.get("/api/battle-stats/testchar/curve?logs=Testchar_2026.12.20.log")
        self.assertEqual(c["mode"], "time")
        st, c = self.get("/api/battle-stats/testchar/curve?logs=Testchar_2026.12.19.log")
        self.assertEqual(c["mode"], "events")
        st, c = self.get("/api/battle-stats/testchar/curve")   # one log with and one without stamps: no real clock
        self.assertEqual(c["mode"], "events")

    # ---- job resolution: status.json for the character, ref/trusts.json for trusts, nothing else
    def status_path(self):
        return os.path.join(self.ddir, "status.json")

    def with_status(self, edit):
        """Edit status.json for one test and restore it afterwards."""
        with open(self.status_path(), "rb") as f:
            raw = f.read()
        st = json.loads(raw.decode("utf-8"))
        edit(st)
        with open(self.status_path(), "w", encoding="utf-8") as f:
            json.dump(st, f)
        self.addCleanup(lambda: open(self.status_path(), "wb").write(raw))

    def test_status_job_is_used_for_logs_of_any_date(self):
        # the status capture is dated 2026-12-20; the 2026-12-19 log (and an old one) still get the character's job
        for q in ("logs=Testchar_2026.12.19.log", "logs=Testchar_2026.12.20.log", "to=2026-12-19"):
            st, d = self.get("/api/battle-stats/testchar/stats?" + q)
            self.assertEqual(st, 200, q)
            self.assertEqual(d["q3"]["main_job"], "RDM", q)
            jobs = {j["job"]: j for j in d["q3"]["jobs"]}
            self.assertIn("RDM", jobs, q)
            self.assertIn("Testchar", jobs["RDM"]["members"], q)
        self.with_status(lambda s: (s.update(updatedAt="2026-01-01T00:00:00+01:00"), s["vitals"].update(capturedAt="2026-01-01T00:00:00+01:00")))
        st, d = self.get("/api/battle-stats/testchar/stats?logs=Testchar_2026.12.19.log")
        self.assertEqual(d["q3"]["main_job"], "RDM")   # the capture date does not gate it

    def test_per_fight_job_from_job_history(self):
        p = bh.put_history(self.ddir, [("2026-12-20T18:30:00+01:00", "RDM", "login"), ("2026-12-20T19:01:07+01:00", "WHM", "job_change")])
        self.addCleanup(os.remove, p)
        st, d = self.get("/api/battle-stats/testchar/stats?logs=Testchar_2026.12.20.log")
        self.assertEqual(st, 200)
        self.assertEqual(d["q3"]["char_jobs"], ["RDM", "WHM"])
        jobs = {j["job"]: j for j in d["q3"]["jobs"]}
        self.assertIn("Testchar", jobs["RDM"]["members"])
        self.assertIn("Testchar", jobs["WHM"]["members"])
        for tier in d["q2"]["tiers"]:
            for lu in tier["lineups"]:
                for m in lu["members"]:
                    if m["is_char"]:
                        self.assertIn(m["job"], ("RDM", "WHM"))
        st, d = self.get("/api/battle-stats/testchar/stats?logs=Testchar_2026.12.19.log")   # no clock in this log: status.json
        self.assertEqual(d["q3"]["char_jobs"], ["RDM"])
        st, d = self.get("/api/battle-stats/testchar/logs")
        self.assertEqual((d["charJob"], d["jobHistoryEntries"]), ("RDM", 2))
        os.remove(p)
        st, d = self.get("/api/battle-stats/testchar/stats?logs=Testchar_2026.12.20.log")   # the file went away: back to status.json for every fight
        self.assertEqual(d["q3"]["char_jobs"], ["RDM"])
        bh.put_history(self.ddir, [])   # recreated empty so the cleanup above still finds a file

    def test_job_follows_status_json(self):
        self.with_status(lambda s: s["mainJob"].update(abbr="WHM"))
        st, d = self.get("/api/battle-stats/testchar/stats")
        self.assertEqual(d["q3"]["main_job"], "WHM")
        self.assertIn("WHM", {j["job"] for j in d["q3"]["jobs"]})
        self.assertEqual(self.get("/api/battle-stats/testchar/logs")[1]["charJob"], "WHM")

    def test_no_status_job_stays_unknown(self):
        def drop(s):
            s["mainJob"] = {}
        self.with_status(drop)
        st, d = self.get("/api/battle-stats/testchar/stats")
        self.assertIsNone(d["q3"]["main_job"])
        jobs = {j["job"] for j in d["q3"]["jobs"]}
        self.assertIn("Unknown", jobs)
        self.assertIn("BLM (Trust)", jobs)   # the trust still gets its reference job
        self.assertIsNone(self.get("/api/battle-stats/testchar/logs")[1]["charJob"])

    def test_old_jobs_sidecar_file_is_ignored(self):
        p = os.path.join(self.ddir, "logs", "jobs.json")
        with open(p, "w") as f:
            json.dump({"Testchar_2026.12.19.log": "BLM", "Testchar_2026.12.20.log": "WAR"}, f)
        self.addCleanup(os.remove, p)
        st, d = self.get("/api/battle-stats/testchar/stats?logs=Testchar_2026.12.19.log")
        self.assertEqual(d["q3"]["main_job"], "RDM")
        self.assertNotIn("WAR", {j["job"] for j in d["q3"]["jobs"]})
        st, d = self.get("/api/battle-stats/testchar/logs")
        self.assertEqual(d["charJob"], "RDM")
        self.assertEqual(sorted(x["name"] for x in d["logs"]), ["Testchar_2026.12.19.log", "Testchar_2026.12.20.log"])   # and it is not listed as a log

    def test_trust_jobs_come_from_ref_trusts_json(self):
        st, d = self.get("/api/battle-stats/testchar/stats")
        seen = 0
        for tier in d["q2"]["tiers"]:
            for lu in tier["lineups"]:
                for m in lu["members"]:
                    if m["is_char"]:
                        self.assertEqual(m["job"], "RDM")
                        continue
                    ref = REF["trusts"].get(bs.pkey(m["name"]))
                    self.assertIsNotNone(ref, m["name"])
                    self.assertEqual(m["job"], ref["job"], m["name"])
                    seen += 1
        self.assertGreaterEqual(seen, 2)
        self.assertEqual(REF["trusts"][bs.pkey("Shantotto")]["job"], "BLM")

    # ---- safety
    def test_unknown_character_and_bad_routes(self):
        for path in ("/api/battle-stats/nobody/logs", "/api/battle-stats/testchar/nothing", "/api/battle-stats/testchar", "/api/battle-stats/testchar/logs/extra"):
            st, _ = self.get(path)
            self.assertEqual(st, 404, path)

    def test_bad_queries(self):
        for q in ("logs=../../x.log", "logs=a/b.log", "logs=x.txt", "from=yesterday", "to=2026-13", "enc=zzz:1", "fight=" + "9" * 60):
            st, _ = self.get("/api/battle-stats/testchar/stats?" + q)
            self.assertEqual(st, 400, q)

    def test_traversal_in_path(self):
        for path in ("/api/battle-stats/..%2f..%2fetc/logs", "/api/battle-stats/testchar/..%2flogs", "/api/battle-stats/testchar%00/logs", "/api/battle-stats/../logs"):
            st, _ = self.get(path)
            self.assertIn(st, (400, 404), path)

    def test_logs_are_not_served_raw(self):
        for path in ("/data/Testchar-data/logs/Testchar_2026.12.19.log", "/Testchar-data/logs/Testchar_2026.12.19.log", "/logs/Testchar_2026.12.19.log"):
            st, _ = self.get(path)
            self.assertEqual(st, 404, path)

    def test_bad_host_refused(self):
        r, _ = self.req("GET", "/api/battle-stats/testchar/logs", host="evil.example")
        self.assertEqual(r.status, 403)

    # ---- upload
    def test_upload_ok_and_never_overwrites(self):
        body = ("Testchar hits Omega for 11 points of damage.\r\nOmega hits Testchar for 7 points of damage.\r\n").encode()
        r, d = self.put("Upload_Test_2026.12.22.log", body)
        self.assertEqual(r.status, 201, d)
        self.assertEqual(json.loads(d)["name"], "Upload_Test_2026.12.22.log")
        r, d = self.put("Upload_Test_2026.12.22.log", body)
        self.assertEqual(r.status, 201)
        self.assertEqual(json.loads(d)["name"], "Upload_Test_2026.12.22 (2).log")
        st, d = self.get("/api/battle-stats/testchar/logs")
        names = [x["name"] for x in d["logs"]]
        self.assertIn("Upload_Test_2026.12.22 (2).log", names)
        self.assertEqual({x["date"] for x in d["logs"] if x["name"].startswith("Upload_Test")}, {"2026-12-22"})
        for n in ("Upload_Test_2026.12.22.log", "Upload_Test_2026.12.22 (2).log"):
            for sub in ("logs", os.path.join("logs", "archive")):
                p = os.path.join(self.ddir, sub, n)
                if os.path.exists(p):
                    os.remove(p)

    def test_upload_refusals(self):
        ok = b"Testchar hits Omega for 1 points of damage.\n"
        cases = [("a.txt", ok, 400), ("..%2Fescape.log", ok, 400), ("a%2Fb.log", ok, 400), (".hidden.log", ok, 400), ("CON.log", ok, 400),
                 ("x" * 120 + ".log", ok, 400), ("empty.log", b"", 400), ("bin.log", b"abc\x00def" * 10, 415)]
        for name, body, want in cases:
            r, d = self.put(name, body)
            self.assertEqual(r.status, want, name)
        r, d = self.put("big.log", b"x" * 200001)
        self.assertEqual(r.status, 413)
        r, d = self.put("nokey.log", ok, extra={"X-FFXI-Site": None})
        self.assertEqual(r.status, 403)
        r, d = self.put("badorigin.log", ok, extra={"Origin": "http://evil.example"})
        self.assertEqual(r.status, 403)
        r, d = self.put("nobody.log", ok, key="nobody")
        self.assertEqual(r.status, 404)
        r, d = self.req("PUT", "/api/battle-stats/testchar/other/x.log", ok, {"X-FFXI-Site": "1", "Origin": "http://127.0.0.1:%d" % self.port})
        self.assertEqual(r.status, 400)
        leftovers = [n for n in os.listdir(os.path.join(self.ddir, "logs")) if n.endswith(".part")]
        self.assertEqual(leftovers, [])

    def test_post_and_delete_not_allowed(self):
        for m in ("POST", "DELETE"):
            r, _ = self.req(m, "/api/battle-stats/testchar/logs/Testchar_2026.12.19.log", b"", {"X-FFXI-Site": "1", "Origin": "http://127.0.0.1:%d" % self.port})
            self.assertIn(r.status, (405, 403))
        self.assertTrue(os.path.isfile(os.path.join(self.ddir, "logs", "Testchar_2026.12.19.log")) or os.path.isfile(os.path.join(self.ddir, "logs", "archive", "Testchar_2026.12.19.log")))

    def test_symlinked_logs_dir_is_refused(self):
        tmp = tempfile.mkdtemp(prefix="ffxisite-bs-link-")
        try:
            root = os.path.join(tmp, "FFXI-Character")
            d = bh.make_root(root, name="Linky", status_day="2026-12-20")
            outside = os.path.join(tmp, "outside")
            os.makedirs(outside)
            bh.put_log(os.path.join(tmp, "outside_holder"), "Linky_2026.12.20.log", synthetic())
            symlink_or_skip(self, os.path.join(tmp, "outside_holder", "logs"), os.path.join(d, "logs"), target_is_directory=True)
            cfg_path = os.path.join(tmp, "c.json")
            with open(cfg_path, "w") as f:
                json.dump({"host": "127.0.0.1", "port": 0, "dataRoot": root, "webRoot": os.path.join(SITE, "web")}, f)
            srv = server.make_server(server.load_config(cfg_path))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            srv.wait_ready(timeout=10)
            try:
                c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
                c.request("GET", "/api/battle-stats/linky/logs", headers={"Host": "127.0.0.1:%d" % srv.port})
                r = c.getresponse()
                r.read()
                self.assertEqual(r.status, 404)
            finally:
                srv.shutdown()
                srv.server_close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_empty_state_without_logs_folder(self):
        tmp = tempfile.mkdtemp(prefix="ffxisite-bs-empty-")
        try:
            root = os.path.join(tmp, "FFXI-Character")
            bh.make_root(root, name="Fresh")
            cfg_path = os.path.join(tmp, "c.json")
            with open(cfg_path, "w") as f:
                json.dump({"host": "127.0.0.1", "port": 0, "dataRoot": root, "webRoot": os.path.join(SITE, "web")}, f)
            srv = server.make_server(server.load_config(cfg_path))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            srv.wait_ready(timeout=10)
            try:
                for what, key in (("logs", "logs"), ("stats", "summary")):
                    c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
                    c.request("GET", "/api/battle-stats/fresh/" + what, headers={"Host": "127.0.0.1:%d" % srv.port})
                    r = c.getresponse()
                    d = json.loads(r.read())
                    self.assertEqual(r.status, 200)
                    self.assertIn(key, d)
                self.assertFalse(os.path.exists(os.path.join(root, "Fresh-data", "logs")))   # reading never creates the folder
            finally:
                srv.shutdown()
                srv.server_close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)




class TestBattleStatsQ1Timeline(unittest.TestCase):
    """v1.2.0: Per-mob synced fight timeline, active_fights(t) averaging, DoT uptime, and Magic Burst target fix."""

    def test_magic_burst_target_prefix_stripped_in_parser(self):
        import char_db
        cases = [
            ("Valaineral casts Flash.\x07Magic Burst! Omega is afflicted with Flash.", "Valaineral", "Omega", "Flash"),
            ("[23:20:29] Valaineral casts Flash.\x07Magic Burst! Briareus is afflicted with Flash.", "Valaineral", "Briareus", "Flash"),
            ("[22:42:11] Scratcht casts Poison II.\x07Magic Burst! The Eschan Il'aern is poisoned.", "Scratcht", "Eschan Il'aern", "Poison II"),
        ]
        for line, exp_actor, exp_target, exp_spell in cases:
            info = char_db.classify_log_line(line, "Scratcht", REF)
            self.assertEqual(info["actor"], exp_actor)
            self.assertEqual(info["target"], exp_target)
            self.assertEqual(info["ability_or_spell"], exp_spell)
            self.assertTrue(info["meta"].get("mb"))

    def test_legacy_db_rows_normalized_on_read_without_mutation(self):
        import char_db, tempfile, sqlite3
        tmp = tempfile.mkdtemp(prefix="ffxi-q1-mb-")
        try:
            db_path = os.path.join(tmp, "Scratcht.db")
            db = char_db.CharacterDB(db_path)
            db.upsert_character("scratcht", name="Scratcht")
            # Insert a legacy pre-fix row directly into SQLite
            db._conn.execute(
                "INSERT INTO log_events (character_key, event_ts, event_date, source_file, line_no, dedup_hash, "
                "event_type, actor, target, ability_or_spell, value, meta_json, raw_text) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("scratcht", "2026-12-23T22:42:11", "2026-12-23", "Scratcht_2026.12.23.log", 1, "h1",
                 "enfeeble", "Valaineral", "Magic Burst! Omega", "Flash", None, "{}",
                 "[22:42:11] Valaineral casts Flash.\x07Magic Burst! Omega is afflicted with Flash."),
            )
            db._conn.commit()
            rows = db.get_timeline_log_events("scratcht")["Scratcht_2026.12.23.log"]
            self.assertEqual(rows[0]["target"], "Omega")
            # Verify raw SQLite row was NOT mutated
            raw_t = db._conn.execute("SELECT target FROM log_events WHERE dedup_hash='h1'").fetchone()[0]
            self.assertEqual(raw_t, "Magic Burst! Omega")
            db.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_adaptive_step_sizing(self):
        self.assertEqual(bs._adaptive_timeline_step(45), 5)
        self.assertEqual(bs._adaptive_timeline_step(120), 5)
        self.assertEqual(bs._adaptive_timeline_step(180), 15)
        self.assertEqual(bs._adaptive_timeline_step(300), 15)
        self.assertEqual(bs._adaptive_timeline_step(450), 20)
        self.assertEqual(bs._adaptive_timeline_step(622), 30)

    def test_timeline_bucketing_active_fights_layers_markers_and_dots(self):
        # Two timed fights of Eschan Il'aern: Fight 1 lasts 12s (0..12), Fight 2 lasts 4s (0..4, short kill)
        # Plus one untimestamped log with Eschan Il'aern (must be skipped)
        log_ts = "\n".join([
            "[21:00:00] Entering Escha - Ru'Aun.",
            "[21:00:01] Scratcht hits the Eschan Il'aern for 100 points of damage.",
            "[21:00:01] Additional effect: The Eschan Il'aern takes 40 additional points of damage.",
            "[21:00:02] Scratcht casts Dia III.\x07The Eschan Il'aern takes 10 points of damage.",
            "[21:00:03] The Eschan Il'aern hits Scratcht for 50 points of damage.",
            "[21:00:06] Skillchain: Light.\x07The Eschan Il'aern takes 600 points of damage.",
            "[21:00:07] Scratcht casts Blizzard IV.\x07Magic Burst! The Eschan Il'aern takes 2000 points of damage.",
            "[21:00:10] The Eschan Il'aern's Dia effect wears off.",
            "[21:00:13] Scratcht defeats the Eschan Il'aern.",
            # Second fight (short 4s kill)
            "[21:01:00] Scratcht hits the Eschan Il'aern for 150 points of damage.",
            "[21:01:02] Scratcht hits the Eschan Il'aern for 150 points of damage.",
            "[21:01:04] Scratcht defeats the Eschan Il'aern.",
        ])
        log_no_ts = "\n".join([
            "Entering Escha - Ru'Aun.",
            "Scratcht hits the Eschan Il'aern for 500 points of damage.",
            "Scratcht hits the Eschan Il'aern for 450 points of damage.",
            "The Eschan Il'aern hits Scratcht for 60 points of damage.",
            "Scratcht defeats the Eschan Il'aern.",
        ])
        p1 = bs.parse_log(log_ts, "Scratcht", REF, "Scratcht_2026.12.23.log", "2026-12-23")
        p2 = bs.parse_log(log_no_ts, "Scratcht", REF, "Scratcht_2026.12.20.log", "2026-12-20")
        # Build log_events_by_file matching char_db.get_timeline_log_events
        import char_db
        le_rows = []
        for idx, raw in enumerate(log_ts.split("\n"), start=1):
            inf = char_db.classify_log_line(raw, "Scratcht", REF)
            le_rows.append({
                "line_no": idx,
                "event_ts": ("2026-12-23T" + inf["ts_hms"]) if inf["ts_hms"] else None,
                "event_type": inf["event_type"],
                "actor": inf["actor"],
                "target": inf["target"],
                "ability_or_spell": inf["ability_or_spell"],
                "value": inf["value"],
                "meta": inf["meta"],
                "raw_text": raw,
            })
        tl = bs.build_timeline([p1, p2], "Scratcht", REF, log_events_by_file={"Scratcht_2026.12.23.log": le_rows})
        self.assertFalse(tl["empty"])
        self.assertEqual(tl["enemy"], "Eschan Il'aern")
        self.assertEqual(tl["summary"]["total_fights"], 3)
        self.assertEqual(tl["summary"]["timed_fights"], 2)
        self.assertEqual(tl["summary"]["skipped_null_ts"], 1)
        self.assertEqual(tl["summary"]["included_fights"], 2)
        self.assertEqual(tl["step"], 5)
        # Bin 0 (0..5s): both fights active (active_fights == 2)
        b0 = tl["buckets"][0]
        self.assertEqual(b0["active_fights"], 2)
        # Raw physical = 100 + 300 = 400 -> avg 200.0; addl = 40 -> 20.0; magical = 10 -> 5.0; enemy = 50 -> 25.0
        self.assertEqual(b0["physical"], 200.0)
        self.assertEqual(b0["addl"], 20.0)
        self.assertEqual(b0["magical"], 5.0)
        self.assertEqual(b0["enemy"], 25.0)
        # Conservation across all bins
        for b in tl["buckets"]:
            r = b["raw"]
            self.assertEqual(r["physical"] + r["magical"] + r["addl"] + r["sc"], r["party_total"])
        # Bin 1 (5..10s): only Fight 1 active (active_fights == 1), has SC 600 & MB 2000
        b1 = tl["buckets"][1]
        self.assertEqual(b1["active_fights"], 1)
        self.assertEqual(b1["sc"], 600.0)
        self.assertEqual(b1["magical"], 2000.0)
        self.assertEqual(b1["sc_count"], 1)
        self.assertEqual(b1["mb_count"], 1)
        self.assertEqual(tl["markers"]["mb_count"], 1)
        self.assertEqual(tl["markers"]["mb_avg"], 2000.0)
        self.assertEqual(tl["markers"]["sc_count"], 1)
        self.assertEqual(tl["markers"]["sc_avg"], 600.0)
        # DoT uptime: Dia active in Fight 1 from t=1..9s (bins 0 & 1), wore off at t=9s so NOT in bin 2 (10..15s)
        dia = next(d for d in tl["dots"] if d["family"] == "Dia")
        self.assertEqual(dia["tiers"], ["Dia III"])
        self.assertEqual(dia["bins"][0], 50.0)   # 1 of 2 active fights
        self.assertEqual(dia["bins"][1], 100.0)  # 1 of 1 active fight
        self.assertEqual(dia["bins"][2], 0.0)    # wore off at t=9s

        # Short-kill filter (min_dur=10 excludes the 4s fight)
        tl_f = bs.build_timeline([p1, p2], "Scratcht", REF, enemy="Eschan Il'aern", min_dur=10, log_events_by_file={"Scratcht_2026.12.23.log": le_rows})
        self.assertEqual(tl_f["summary"]["included_fights"], 1)
        self.assertEqual(tl_f["summary"]["excluded_short"], 1)
        self.assertEqual(tl_f["buckets"][0]["active_fights"], 1)
        self.assertEqual(tl_f["buckets"][0]["physical"], 100.0)

        # Filter excluding all fights returns empty with reason="filtered_out"
        tl_none = bs.build_timeline([p1, p2], "Scratcht", REF, enemy="Eschan Il'aern", min_dur=60)
        self.assertTrue(tl_none["empty"])
        self.assertEqual(tl_none["reason"], "filtered_out")

        # All-NULL-timestamp mob returns empty with reason="no_timestamps"
        tl_null = bs.build_timeline([p2], "Scratcht", REF)
        self.assertTrue(tl_null["empty"])
        self.assertEqual(tl_null["reason"], "no_timestamps")
        self.assertEqual(tl_null["summary"]["skipped_null_ts"], 1)


def selh_lineup_log():
    """Made-up Logger file: Scratcht with Valaineral, Apururu (UC), Koru-Moru, Selh'teus and Ullegore fights
    three Harpimaira in a row. Selh'teus and Ullegore take damage, and each fight has a full resist line
    ("The Harpimaira completely resists the spell.")."""
    A = BEL
    L = [
        "[21:00:00] === Area: Walk of Echoes ===",
        "[21:00:01] Scratcht casts Valaineral.",
        "[21:00:07] Scratcht casts Apururu (UC).",
        "[21:00:13] Scratcht casts Koru-Moru.",
        "[21:00:19] Scratcht casts Selh'teus.",
        "[21:00:25] Scratcht casts Ullegore.",
    ]

    def fight(t, killer):
        return [
            "[%s] The Harpimaira hits Valaineral for 30 points of damage." % t,
            "[%s] Scratcht casts Paralyze II.%s\u2192The Harpimaira completely resists the spell." % (t, A),
            "[%s] Selh'teus hits the Harpimaira for 352 points of damage." % t,
            "[%s] The Harpimaira uses Thunderstrike.%sValaineral takes 24 points of damage." % (t, A),
            "[%s] Ullegore takes 22 points of damage." % t,
            "[%s] Selh'teus takes 22 points of damage." % t,
            "[%s] Ullegore scores a critical hit!%sThe Harpimaira takes 408 points of damage." % (t, A),
            "[%s] %s defeats the Harpimaira." % (t, killer),
        ]

    L += fight("21:00:52", "Valaineral")
    L += ["[21:01:10] Scratcht casts Cure IV.%sApururu (UC) recovers 300 HP." % A]
    L += fight("21:02:09", "Selh'teus")
    L += fight("21:06:52", "Scratcht")
    return "\n".join(L) + "\n"


def _fight_rows(db, key="testchar"):
    rows = db._conn.execute(
        "SELECT enemies_json FROM fights WHERE character_key = ? ORDER BY fight_no", (key,)
    ).fetchall()
    out = []
    for r in rows:
        en = json.loads(r[0])
        out.append([e.get("name") if isinstance(e, dict) else e for e in en] if isinstance(en, list) else en)
    return out


class TestResistCompletelyAndReflessRebuild(unittest.TestCase):
    """v1.5.1: 'completely resists' names the real enemy, and imports without ref cannot merge fights."""

    def setUp(self):
        import char_db
        self.char_db = char_db
        self.tmp = tempfile.mkdtemp(prefix="ffxi-v151-bs-")
        self.root = os.path.join(self.tmp, "data")
        self.ddir = bh.make_root(self.root, name="Testchar", job="RDM", status_day="2026-12-27")
        self.logs = os.path.join(self.ddir, "logs")
        os.makedirs(self.logs, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_log(self, text, name="Testchar_2026.12.27.log"):
        with open(os.path.join(self.logs, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def test_completely_resists_is_a_resist_on_the_enemy(self):
        p = bs.parse_log(selh_lineup_log(), "Scratcht", REF, file_name="Testchar_2026.12.27.log", file_date="2026-12-27")
        self.assertEqual(len(p["fights"]), 3)
        for f in p["fights"]:
            self.assertEqual(f["enemies"], ["Harpimaira"], f["enemies"])
        resists = [e for e in p["events"] if e.get("out") == "resist"]
        self.assertEqual(len(resists), 3)
        self.assertTrue(all(e.get("e") == "Harpimaira" for e in resists), resists)
        self.assertIsNotNone(bs.P_RESISTS.match("Harpimaira resists the spell."))
        self.assertEqual(bs.P_RESISTS.match("The Harpimaira completely resists the spell.").group(1), "The Harpimaira")

    def _server(self):
        cfg_path = os.path.join(self.tmp, "server-config.json")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump({"host": "127.0.0.1", "port": 0, "dataRoot": self.root,
                       "webRoot": os.path.join(SITE, "web"), "archiveImportedLogs": False}, f)
        cfg = server.load_config(cfg_path)
        srv = server.make_server(cfg)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        self.assertTrue(srv.wait_ready(timeout=10))
        return cfg, srv

    def get(self, port, path):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        c.request("GET", path, headers={"Host": "127.0.0.1:%d" % port})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, json.loads(data)

    def test_version_sync_import_keeps_ref_and_five_fights_stay_separate(self):
        self.write_log(selh_lineup_log())
        cfg, srv = self._server()
        try:
            db = srv.cfg["_char_db"]
            before = _fight_rows(db.get_db("testchar"))
            self.assertEqual(before, [["Harpimaira"]] * 3, before)
            # New lines arrive in the pending log, then the page polls /api/version (the auto-refresh sync).
            with open(os.path.join(self.logs, "Testchar_2026.12.27.log"), "a", encoding="utf-8", newline="\n") as f:
                f.write("[21:07:30] Scratcht casts Cure IV.%sApururu (UC) recovers 200 HP.\n" % BEL)
            for path in ("/api/version/testchar", "/api/version"):
                st, _ = self.get(srv.port, path)
                self.assertEqual(st, 200)
                after = _fight_rows(db.get_db("testchar"))
                self.assertEqual(after, [["Harpimaira"]] * 3, (path, after))
            st, doc = self.get(srv.port, "/api/battle-stats/testchar/stats")
            self.assertEqual(st, 200)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_refless_rebuild_does_not_overwrite_good_fights_and_first_read_repairs_bad_ones(self):
        cdb = self.char_db
        path = os.path.join(self.tmp, "Testchar.db")
        db = cdb.CharacterDB(path)
        try:
            db.upsert_character("testchar", name="Testchar")
            lines = selh_lineup_log().splitlines()
            db.ingest_log_lines("testchar", "Testchar_2026.12.27.log", lines, ref=REF, log_date="2026-12-27", char_name="Testchar")
            good = _fight_rows(db)
            self.assertEqual(good, [["Harpimaira"]] * 3, good)
            # A ref-less rebuild (no default ref) keeps the stored fights.
            db.rebuild_fights("testchar", "Testchar_2026.12.27.log", ref=None)
            self.assertEqual(_fight_rows(db), good)
            db.ingest_log_lines("testchar", "Testchar_2026.12.27.log", lines + ["[21:07:30] Scratcht says hello."],
                                ref=None, log_date="2026-12-27", char_name="Testchar")
            self.assertEqual(_fight_rows(db), good)
            # With the default ref set, a caller that passes no ref still rebuilds with trust names.
            db.set_default_ref(REF)
            db.rebuild_fights("testchar", "Testchar_2026.12.27.log", ref=None)
            self.assertEqual(_fight_rows(db), good)
        finally:
            db.close()

        # Already-stored bad derived fights (built without ref by an earlier version) are rebuilt on the first read.
        path2 = os.path.join(self.tmp, "Testchar2.db")
        db = cdb.CharacterDB(path2)
        try:
            db.upsert_character("testchar", name="Testchar")
            db.ingest_log_lines("testchar", "Testchar_2026.12.27.log", selh_lineup_log().splitlines(), ref=None,
                                log_date="2026-12-27", char_name="Testchar")
            bad = _fight_rows(db)
            self.assertLess(len(bad), 3, bad)
            self.assertTrue(any("Selh'teus" in en or "Ullegore" in en for en in bad), bad)
            db.get_parsed_logs("testchar", ref=REF)
            self.assertEqual(_fight_rows(db), [["Harpimaira"]] * 3)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
