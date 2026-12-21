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
        self.assertEqual(lu[0]["fights"], 1)
        self.assertIn("Valaineral", lu[0]["trusts"] + lu[1]["trusts"])
        self.assertEqual(d["q2"]["metric"], "battle events per kill")

    def test_q3_damage_by_job(self):
        d, _ = build()
        jobs = {j["job"]: j for j in d["q3"]["jobs"]}
        self.assertIn("RDM", jobs)      # the character, job from the caller
        self.assertIn("BLM", jobs)      # Shantotto, from the reference data
        lead = {c["key"]: c for c in d["q3"]["leaders"]}
        self.assertEqual(lead["nuke"]["rank"][0]["job"], "BLM")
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
        self.assertEqual(s["fights"], 40)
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
        self.assertEqual(by["Testchar_2026.12.20.log"]["job"], "RDM")   # same day as the status capture
        self.assertIsNone(by["Testchar_2026.12.19.log"]["job"])         # other day: never guessed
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

    def test_job_sidecar_overrides(self):
        p = os.path.join(self.ddir, "logs", "jobs.json")
        with open(p, "w") as f:
            json.dump({"Testchar_2026.12.19.log": "BLM"}, f)
        try:
            st, d = self.get("/api/battle-stats/testchar/logs")
            by = {x["name"]: x for x in d["logs"]}
            self.assertEqual(by["Testchar_2026.12.19.log"]["job"], "BLM")
        finally:
            os.remove(p)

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
            os.remove(os.path.join(self.ddir, "logs", n))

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
        self.assertTrue(os.path.isfile(os.path.join(self.ddir, "logs", "Testchar_2026.12.19.log")))

    def test_symlinked_logs_dir_is_refused(self):
        tmp = tempfile.mkdtemp(prefix="ffxisite-bs-link-")
        try:
            root = os.path.join(tmp, "FFXI-Character")
            d = bh.make_root(root, name="Linky", status_day="2026-12-20")
            outside = os.path.join(tmp, "outside")
            os.makedirs(outside)
            bh.put_log(os.path.join(tmp, "outside_holder"), "Linky_2026.12.20.log", synthetic())
            os.symlink(os.path.join(tmp, "outside_holder", "logs"), os.path.join(d, "logs"))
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


if __name__ == "__main__":
    unittest.main()
