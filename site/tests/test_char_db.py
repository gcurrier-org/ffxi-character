# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Tests for v1.0.0 shared SQLite DB (char_db.py), HTTP ingest API, log archiving,
Clear archived logs security, and Dec 23 Battle Stats fixes."""
import base64
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

SITE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(SITE, "server"))

import battle_stats  # noqa: E402
import char_db  # noqa: E402
import server  # noqa: E402
import http.client  # noqa: E402
import socket  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import uvicorn  # noqa: E402

WEB = os.path.join(SITE, "web")
REF = battle_stats.load_ref(WEB)


def symlink_or_skip(test, src, dst, target_is_directory=False):
    """Create a symlink, or skip the test when the OS does not allow it (e.g. Windows without SeCreateSymbolicLinkPrivilege, WinError 1314)."""
    try:
        os.symlink(src, dst, target_is_directory=target_is_directory)
    except (OSError, NotImplementedError) as exc:
        test.skipTest("symlinks not available: %s" % (exc,))


class TestCharDBUnit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ffxi-chardb-")
        self.db_path = os.path.join(self.tmp, "character_data.db")
        self.db = char_db.CharacterDB(self.db_path)

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_schema_wal_and_migrations(self):
        self.assertEqual(self.db.schema_version(), 2)
        mode = self.db._conn.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(mode.lower(), "wal")
        fk = self.db._conn.execute("PRAGMA foreign_keys").fetchone()[0]
        self.assertEqual(fk, 1)
        tables = {r[0] for r in self.db._conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        for req in ("schema_version", "characters", "section_snapshots", "section_history",
                    "ingested_logs", "log_events", "fights", "fight_participants", "fight_enemies", "custom_lineups"):
            self.assertIn(req, tables)

    def test_snapshots_history_and_multi_character_isolation(self):
        r1 = self.db.upsert_snapshot("scratcht", "status", {"mainJob": {"abbr": "RDM", "level": 99}}, char_name="Scratcht")
        self.assertTrue(r1["changed"])
        r2 = self.db.upsert_snapshot("scratcht", "status", {"mainJob": {"abbr": "RDM", "level": 99}}, char_name="Scratcht")
        self.assertFalse(r2["changed"])
        r3 = self.db.upsert_snapshot("scratcht", "status", {"mainJob": {"abbr": "WHM", "level": 62}}, char_name="Scratcht")
        self.assertTrue(r3["changed"])
        hist_n = self.db._conn.execute("SELECT COUNT(*) FROM section_history WHERE character_key='scratcht' AND section='status'").fetchone()[0]
        self.assertEqual(hist_n, 2)

        # Bag section and second character isolation
        self.db.upsert_snapshot("scratcht", "bag:wardrobe", {"items": [{"id": 1}]}, char_name="Scratcht")
        self.db.upsert_snapshot("altchar", "status", {"mainJob": {"abbr": "WAR", "level": 50}}, char_name="Altchar")
        self.assertEqual(self.db.get_snapshot_payload("scratcht", "status")["mainJob"]["abbr"], "WHM")
        self.assertEqual(self.db.get_snapshot_payload("altchar", "status")["mainJob"]["abbr"], "WAR")
        self.assertIsNone(self.db.get_snapshot_payload("altchar", "bag:wardrobe"))

    def test_all_log_lines_stored_and_idempotent_dedup(self):
        lines = [
            "[22:28:51] [CharacterInfo] zone: Escha - Ru'Aun (289)",
            "[22:28:55] Scratcht hits the Eschan Il'aern for 1500 points of damage.",
            "[22:28:56] Scratcht hits the Eschan Il'aern for 1500 points of damage.",
            "[22:29:00] The Eschan Il'aern falls to the ground.",
            "[22:29:01] Scratcht gains 3,567 capacity points.",
            "[22:29:02] Records of Eminence: Gain Experience progress: 5000/5000.",
            "[22:29:03] Scratcht finds a Eschan Stone.",
            "[22:29:04] (Party) Hello there!",
        ]
        res1 = self.db.ingest_log_lines("scratcht", "Scratcht_2026.12.23.log", lines, ref=REF, char_name="Scratcht")
        self.assertEqual(res1["inserted"], 8)
        self.assertEqual(res1["skipped"], 0)
        self.assertEqual(res1["fights"], 1)

        # Re-ingesting identical lines is 100% idempotent (0 duplicates)
        res2 = self.db.ingest_log_lines("scratcht", "Scratcht_2026.12.23.log", lines, ref=REF, char_name="Scratcht")
        self.assertEqual(res2["inserted"], 0)
        self.assertEqual(res2["skipped"], 8)

        types = dict(self.db._conn.execute("SELECT event_type, COUNT(*) FROM log_events GROUP BY event_type").fetchall())
        self.assertEqual(types.get("zone"), 1)
        self.assertEqual(types.get("damage"), 2)
        self.assertEqual(types.get("defeat"), 1)
        self.assertEqual(types.get("cp"), 1)
        self.assertEqual(types.get("roe"), 1)
        self.assertEqual(types.get("drop"), 1)

        # Verify zone marker was parsed into fights
        parsed = self.db.get_parsed_logs("scratcht", ref=REF)
        self.assertEqual(parsed[0]["fights"][0]["area"], "Escha - Ru'Aun")
        self.assertEqual(parsed[0]["fights"][0]["kills"], 1)

    def test_four_dec23_quirks_fixed_in_parser_and_db(self):
        # 1) DoT defeat ('falls to the ground.'), 2) pet despawn ('s Spirit) does not merge consecutive chain kills,
        # 3) active trust lineup carried across short kills, 4) Koru-Moru separated from Scratcht's RDM job row.
        self.db.upsert_snapshot("scratcht", "status", {"mainJob": {"abbr": "RDM", "level": 99}}, char_name="Scratcht")
        lines = [
            "[22:28:50] [CharacterInfo] zone: Escha - Ru'Aun (289)",
            "[22:28:51] Scratcht hits the Eschan Il'aern for 5000 points of damage.",
            "[22:28:52] SemihLafihna's ranged attack strikes true, pummeling the Eschan Il'aern for 3000 points of damage!",
            "[22:28:53] Valaineral hits the Eschan Il'aern for 1200 points of damage.",
            "[22:28:54] Qultada hits the Eschan Il'aern for 1100 points of damage.",
            "[22:28:55] Koru-Moru casts Dia III.\x07The Eschan Il'aern takes 67 points of damage.",
            "[22:28:56] The Eschan Il'aern's Spirit hits Valaineral for 40 points of damage.",
            "[22:28:57] Apururu casts Cure IV.\x07Valaineral recovers 400 HP.",
            "[22:28:58] Scratcht defeats the Eschan Il'aern.",
            # Short 2nd kill (5s): Apururu doesn't need to cast Cure, mob dies to DoT ('falls to the ground.')
            "[22:29:05] Scratcht casts Bio III.\x07The Eschan Il'aern takes 100 points of damage.",
            "[22:29:07] Scratcht hits the Eschan Il'aern for 9000 points of damage.",
            "[22:29:10] The Eschan Il'aern falls to the ground.",
        ]
        self.db.ingest_log_lines("scratcht", "Scratcht_2026.12.23.log", lines, ref=REF, char_name="Scratcht")
        parsed = self.db.get_parsed_logs("scratcht", ref=REF)
        fights = parsed[0]["fights"]
        # Must be 2 separate fights (pet despawn did not merge them) and 2 kills (DoT defeat counted!)
        self.assertEqual(len(fights), 2)
        self.assertEqual(sum(f["kills"] for f in fights), 2)
        # Both fights carry the full 5-trust lineup including Apururu
        self.assertEqual(fights[0]["trusts"], ["Apururu", "Koru-Moru", "Qultada", "Semih Lafihna", "Valaineral"])
        self.assertEqual(fights[1]["trusts"], ["Apururu", "Koru-Moru", "Qultada", "Semih Lafihna", "Valaineral"])
        # Koru-Moru is separated as 'RDM (Trust)', NOT grouped with Scratcht under 'RDM'
        st = battle_stats.build_stats(parsed, "Scratcht", REF)
        jobs = {j["job"]: j for j in st["q3"]["jobs"]}
        self.assertIn("RDM", jobs)
        self.assertEqual(jobs["RDM"]["members"], ["Scratcht"])
        self.assertIn("RDM (Trust)", jobs)
        self.assertEqual(jobs["RDM (Trust)"]["members"], ["Koru-Moru"])


class TestIngestAndArchiveHTTP(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ffxi-ingest-api-")
        self.droot = os.path.join(self.tmp, "FFXI-Character")
        self.ddir = os.path.join(self.droot, "Scratcht-data")
        os.makedirs(os.path.join(self.ddir, "logs"), exist_ok=True)
        os.makedirs(os.path.join(self.ddir, "bags"), exist_ok=True)
        with open(os.path.join(self.droot, "characters.json"), "w", encoding="utf-8") as fh:
            json.dump({"characters": [{"key": "scratcht", "name": "Scratcht", "dataDir": "Scratcht-data"}]}, fh)
        with open(os.path.join(self.ddir, "status.json"), "w", encoding="utf-8") as fh:
            json.dump({"mainJob": {"abbr": "RDM", "level": 99}, "subJob": {"abbr": "WHM", "level": 49}}, fh)
        with open(os.path.join(self.ddir, "logs", "Scratcht_2026.12.23.log"), "w", encoding="utf-8") as fh:
            fh.write("[22:28:51] Scratcht hits the Eschan Il'aern for 5000 points of damage.\n[22:28:55] The Eschan Il'aern falls to the ground.\n")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.cfg = {
            "host": "127.0.0.1", "port": self.port, "dataRoot": self.droot, "webRoot": WEB,
            "maxUploadBytes": 1024 * 1024, "maxLogBytes": 1024 * 1024, "maxIngestBytes": 64 * 1024,
            "allowedNoteExtensions": [".md"], "checkMagicBytes": True, "campaignTicker": False,
        }
        self.app = server.make_app(self.cfg)
        self._uv = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="critical", access_log=False))
        self._th = threading.Thread(target=self._uv.run, daemon=True)
        self._th.start()
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.05)
        self.host_hdr = {"Host": "127.0.0.1:%d" % self.port}
        self.site_hdr = {"Host": "127.0.0.1:%d" % self.port, "Origin": "http://127.0.0.1:%d" % self.port, "X-FFXI-Site": "1"}

    def _req(self, method, path, headers=None, json_body=None, raw_body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = dict(headers or self.host_hdr)
        body = b""
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        elif raw_body is not None:
            body = raw_body
        hdrs.setdefault("Content-Length", str(len(body)))
        conn.request(method, path, body=body, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, (json.loads(data.decode("utf-8")) if data else {})

    def tearDown(self):
        self._uv.should_exit = True
        self._th.join(timeout=5)
        if "_char_db" in self.cfg:
            self.cfg["_char_db"].close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_startup_auto_import_and_archive(self):
        # Log was imported and moved to logs/archive/ on startup
        self.assertFalse(os.path.exists(os.path.join(self.ddir, "logs", "Scratcht_2026.12.23.log")))
        self.assertTrue(os.path.isfile(os.path.join(self.ddir, "logs", "archive", "Scratcht_2026.12.23.log")))
        st, d = self._req("GET", "/api/logs/archive?c=scratcht", self.host_hdr)
        self.assertEqual(st, 200)
        self.assertEqual(d["count"], 1)
        self.assertEqual(d["files"][0]["name"], "Scratcht_2026.12.23.log")

    def test_ingest_snapshot_and_log_batch_and_security(self):
        # Snapshot push without Origin (LuaSocket style) succeeds on loopback
        st, d = self._req("POST", "/api/ingest/snapshot", self.host_hdr, json_body={
            "character": "scratcht", "name": "Scratcht", "section": "skills",
            "payload": {"skills": [{"id": 1, "name": "Hand-to-Hand", "level": 100}]},
        })
        self.assertEqual(st, 200)
        self.assertTrue(d["ok"])

        st2, d2 = self._req("GET", "/api/character/scratcht/skills", self.host_hdr)
        self.assertEqual(st2, 200)
        self.assertEqual(d2["skills"][0]["level"], 100)

        sjis_line = "[22:30:00] Entering the battlefield for \u2605One to Be Feared!".encode("cp932")
        st3, d3 = self._req("POST", "/api/ingest/log-batch", self.host_hdr, json_body={
            "character": "scratcht", "name": "Scratcht", "file": "Scratcht_2026.12.24.log", "date": "2026-12-24",
            "lines": [
                {"text_b64": base64.b64encode(sjis_line).decode("ascii")},
                {"text": "[22:30:05] Scratcht hits Ultima for 2500 points of damage."},
            ],
        })
        self.assertEqual(st3, 200)
        self.assertEqual(d3["inserted"], 2)

        st_bad, _ = self._req("POST", "/api/ingest/snapshot", {"Host": "127.0.0.1:%d" % self.port, "Origin": "https://evil.example"}, json_body={
            "character": "scratcht", "section": "status", "payload": {},
        })
        self.assertEqual(st_bad, 403)

        st_big, _ = self._req("POST", "/api/ingest/snapshot", self.host_hdr, raw_body=b"x" * (100 * 1024))
        self.assertEqual(st_big, 413)

    def test_clear_archive_requires_site_header_and_blocks_symlinks(self):
        # Missing X-FFXI-Site -> 403
        st_no, _ = self._req("POST", "/api/logs/archive/clear?c=scratcht", {"Host": "127.0.0.1:%d" % self.port, "Origin": "http://127.0.0.1:%d" % self.port})
        self.assertEqual(st_no, 403)

        outside = os.path.join(self.tmp, "keep_me.log")
        with open(outside, "w", encoding="utf-8") as fh:
            fh.write("do not delete")
        sym = os.path.join(self.ddir, "logs", "archive", "Symlink_2026.12.23.log")
        symlink_or_skip(self, outside, sym)

        st_ok, d_ok = self._req("POST", "/api/logs/archive/clear?c=scratcht", self.site_hdr)
        self.assertEqual(st_ok, 200)
        self.assertEqual(d_ok["deleted"], 1)
        self.assertTrue(os.path.isfile(outside))
        self.assertFalse(os.path.exists(os.path.join(self.ddir, "logs", "archive", "Scratcht_2026.12.23.log")))

        st_bs, d_bs = self._req("GET", "/api/battle-stats/scratcht/stats", self.host_hdr)
        self.assertEqual(st_bs, 200)
        self.assertEqual(d_bs["summary"]["kills"], 1)




class TestPerCharacterDBAndMigrationV110(unittest.TestCase):
    """v1.1.0: one DB per character (<Name>-data/<Name>.db), auto-migration, DB-only APIs, notes on disk."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ffxi-v110-db-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_legacy_migration_preserves_counts_and_leaves_backup_untouched(self):
        import hashlib
        legacy_path = os.path.join(self.tmp, "character_data.db")
        legacy = char_db.CharacterDB(legacy_path)
        legacy.upsert_character("scratcht", name="Scratcht", folder_name="Scratcht-data")
        legacy.upsert_snapshot("scratcht", "status", {"mainJob": {"abbr": "RDM", "level": 99}, "updatedAt": "2026-12-24T13:26:10+01:00"})
        legacy.upsert_snapshot("scratcht", "bag:inventory", {"bag": {"name": "Inventory"}, "items": []})
        legacy.ingest_log_lines("scratcht", "Scratcht_2026.12.23.log", [
            "[12:00:00] Scratcht hits the Eschan Il'aern for 500 points of damage.",
            "[12:00:02] Scratcht defeats the Eschan Il'aern.",
        ], log_date="2026-12-23", char_name="Scratcht")
        legacy.close()

        before_sha = hashlib.sha256(open(legacy_path, "rb").read()).hexdigest()
        mgr = char_db.CharacterDBManager(self.tmp)
        res = mgr.migrate_from_legacy_db()
        after_sha = hashlib.sha256(open(legacy_path, "rb").read()).hexdigest()

        self.assertTrue(res["legacy_exists"])
        self.assertEqual(len(res["migrated"]), 1)
        self.assertEqual(before_sha, after_sha, "legacy character_data.db must remain byte-for-byte untouched")
        target_db = os.path.join(self.tmp, "Scratcht-data", "Scratcht.db")
        self.assertTrue(os.path.isfile(target_db))
        counts = res["migrated"][0]["counts"]
        self.assertEqual(counts["characters"], 1)
        self.assertEqual(counts["section_snapshots"], 2)
        self.assertEqual(counts["ingested_logs"], 1)
        self.assertEqual(counts["fights"], 1)
        # Re-running migration skips existing per-character DB
        res2 = mgr.migrate_from_legacy_db()
        self.assertEqual(len(res2["migrated"]), 0)
        self.assertEqual(len(res2["skipped"]), 1)
        mgr.close()

    def test_multi_char_isolation_api_ordering_and_notes_on_disk(self):
        cfg = server.load_config(None)
        cfg["dataRoot"] = self.tmp
        cfg["port"] = 0
        cfg["autoImportOnStartup"] = False
        srv = server.UvicornHandle(cfg)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        import socket, time
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", srv.port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.05)
        try:
            def req(method, path, body=None, headers=None):
                conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
                h = dict(headers or {})
                if body is not None and not isinstance(body, (bytes, bytearray)):
                    body = json.dumps(body).encode("utf-8")
                    h.setdefault("Content-Type", "application/json")
                conn.request(method, path, body=body, headers=h)
                r = conn.getresponse()
                data = r.read()
                conn.close()
                return r.status, data

            # Ingest two characters with different timestamps (Beta newer than Alpha)
            st1, _ = req("POST", "/api/ingest/snapshot", {
                "character": "alpha", "name": "Alpha", "section": "status",
                "payload": {"mainJob": {"abbr": "WAR", "level": 99}, "updatedAt": "2026-12-20T10:00:00+01:00"},
            })
            st2, _ = req("POST", "/api/ingest/snapshot", {
                "character": "beta", "name": "Beta", "section": "status",
                "payload": {"mainJob": {"abbr": "RDM", "level": 99}, "updatedAt": "2026-12-24T13:26:10+01:00"},
            })
            st3, _ = req("POST", "/api/ingest/snapshot", {
                "character": "beta", "name": "Beta", "section": "bag.inventory",
                "payload": {"bag": {"name": "Inventory"}, "items": [{"id": 1}]},
            })
            self.assertEqual((st1, st2, st3), (200, 200, 200))
            self.assertTrue(os.path.isfile(os.path.join(self.tmp, "Alpha-data", "Alpha.db")))
            self.assertTrue(os.path.isfile(os.path.join(self.tmp, "Beta-data", "Beta.db")))

            # GET /api/characters sorted newest-updated first (Beta before Alpha)
            st_c, raw_c = req("GET", "/api/characters")
            self.assertEqual(st_c, 200)
            chars = json.loads(raw_c)["characters"]
            self.assertEqual([c["key"] for c in chars], ["beta", "alpha"])

            # GET /api/character/beta/sections returns manifest-equivalent files[] with bag.inventory
            st_s, raw_s = req("GET", "/api/character/beta/sections")
            self.assertEqual(st_s, 200)
            fkeys = {f["key"] for f in json.loads(raw_s)["files"]}
            self.assertIn("status", fkeys)
            self.assertIn("bag.inventory", fkeys)

            # Both bag.inventory and bag:inventory resolve from Beta.db
            self.assertEqual(req("GET", "/api/character/beta/bag.inventory")[0], 200)
            self.assertEqual(req("GET", "/api/character/beta/bag:inventory")[0], 200)

            # DB-only /api/version/beta moves immediately on HTTP ingest (even without disk JSON files)
            st_v1, v1 = req("GET", "/api/version/beta")
            self.assertEqual(st_v1, 200)
            req("POST", "/api/ingest/snapshot", {
                "character": "beta", "name": "Beta", "section": "skills",
                "payload": {"skills": [{"id": 3, "level": 400}]},
            })
            st_v2, v2 = req("GET", "/api/version/beta")
            self.assertEqual(st_v2, 200)
            self.assertNotEqual(v1, v2)

            # Notes stay OUTSIDE SQLite (plain files under Beta-data/notes/)
            st_n, _ = req("PUT", "/api/notes/beta/plan.md", b"# Plan\nKeep outside SQLite",
                          headers={"X-FFXI-Site": "1", "Content-Type": "text/markdown"})
            self.assertEqual(st_n, 201)
            note_disk = os.path.join(self.tmp, "Beta-data", "notes", "plan.md")
            self.assertTrue(os.path.isfile(note_disk))
            st_nl, raw_nl = req("GET", "/api/notes/beta")
            self.assertEqual(st_nl, 200)
            self.assertTrue(any(n["path"] == "plan.md" for n in json.loads(raw_nl)))
            # Confirm Beta.db has no notes table/section
            import sqlite3
            bc = sqlite3.connect(os.path.join(self.tmp, "Beta-data", "Beta.db"))
            tables = {r[0] for r in bc.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            bc.close()
            self.assertNotIn("notes", tables)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()


class TestLogDedupAndFightSplit(unittest.TestCase):
    """v1.3.2: live log pushes and file imports of the same lines must count once, in log order."""

    DAY = [
        "[23:21:47] [CharacterInfo] zone: Escha - Ru'Aun (289)",
        "[23:21:55] Scratcht starts casting Dia III on the Eschan Il'aern.",
        "[23:22:00] The Eschan Il'aern hits Scratcht for 164 points of damage.",
        "[23:22:02] Scratcht hits the Eschan Il'aern for 1500 points of damage.",
        "[23:22:02] Scratcht hits the Eschan Il'aern for 1500 points of damage.",
        "[23:22:10] Scratcht defeats the Eschan Il'aern.",
        "[23:22:30] Scratcht starts casting Dia III on the Eschan Il'aern.",
        "[23:22:34] Scratcht hits the Eschan Il'aern for 900 points of damage.",
        "[23:22:50] Scratcht defeats the Eschan Il'aern.",
        "[23:23:05] Scratcht starts casting Dia III on the Eschan Il'aern.",
        "[23:23:09] Scratcht hits the Eschan Il'aern for 800 points of damage.",
        "[23:23:20] Scratcht defeats the Eschan Il'aern.",
    ]

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ffxi-dedup-")
        self.db = char_db.CharacterDB(os.path.join(self.tmp, "Scratcht.db"))
        self.db.upsert_character("scratcht", name="Scratcht")

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def live(self, lines, name="Scratcht_2026.12.24.log"):
        return self.db.ingest_log_lines("scratcht", name, [{"text": l} for l in lines], ref=REF, char_name="Scratcht")

    def filed(self, lines, name="Scratcht_2026.12.24.log", size=None):
        return self.db.ingest_log_lines("scratcht", name, list(lines), ref=REF, char_name="Scratcht",
                                        base_line_no=1, size_bytes=size)

    def canonical(self, name="Scratcht_2026.12.24.log"):
        return [r["raw_text"] for r in self.db._canonical_rows_locked("scratcht", name)]

    def fights(self, name="Scratcht_2026.12.24.log"):
        parsed = self.db.get_parsed_logs("scratcht", ref=REF, names=[name])
        return parsed[0]["fights"] if parsed else []

    def test_live_then_file_import_counts_each_line_once(self):
        self.live(self.DAY[:6])
        self.filed(self.DAY[:6], size=400)
        self.live(self.DAY[6:])
        self.filed(self.DAY, size=800)
        self.assertEqual(self.canonical(), self.DAY)
        # identical same-second hits are legitimate repeats and stay
        self.assertEqual(self.canonical().count(self.DAY[3]), 2)
        fights = self.fights()
        self.assertEqual([f["kills"] for f in fights], [1, 1, 1])
        self.assertTrue(all(f["end_ts"] > f["start_ts"] for f in fights))

    def test_file_import_then_live_push_of_same_lines(self):
        self.filed(self.DAY, size=800)
        self.live(self.DAY)
        self.assertEqual(self.canonical(), self.DAY)
        self.assertEqual(len(self.fights()), 3)

    def test_lines_only_one_path_saw_are_kept(self):
        # file import saw a line the live push missed (server offline), and vice versa
        self.live(self.DAY[:3] + self.DAY[4:8])
        self.filed(self.DAY[:9], size=600)
        self.assertEqual(self.canonical(), self.DAY[:9])

    def test_restarted_file_after_archive_keeps_order(self):
        self.live(self.DAY)
        self.filed(self.DAY, size=800)
        tail = ["[23:59:44] (Party) hello"]
        self.live(tail)
        self.filed(tail, size=30)  # new file of the same name, line numbers start again at 1
        self.assertEqual(self.canonical(), self.DAY + tail)

    def test_existing_duplicated_db_is_repaired_on_read(self):
        # simulate rows written by v1.3.1: both copies stored, fights built in line_no order
        self.live(self.DAY[:6])
        self.filed(self.DAY[:6], size=400)
        self.live(self.DAY[6:])
        self.filed(self.DAY, size=800)
        stored = self.db._conn.execute("SELECT COUNT(*) FROM log_events").fetchone()[0]
        self.assertGreater(stored, len(self.DAY))
        rows = self.db._conn.execute("SELECT raw_text FROM log_events ORDER BY line_no, id").fetchall()
        bad = battle_stats.parse_log("\n".join(r[0] for r in rows), "Scratcht", REF)
        self.db._conn.execute("DELETE FROM fights")
        self.db._conn.commit()
        self.db._dup_repaired = False
        fights = self.fights()
        self.assertEqual([f["kills"] for f in fights], [1, 1, 1])
        self.assertFalse(any(f["kills"] == 0 and f["combat_events"] <= 1 for f in fights))
        self.assertGreaterEqual(len(bad["fights"]), 1)
        lc = self.db._conn.execute("SELECT line_count FROM ingested_logs").fetchone()[0]
        self.assertEqual(lc, len(self.DAY))

    def test_size_and_archived_path_survive_small_later_chunk(self):
        self.filed(self.DAY, size=225589)
        self.db._conn.execute("UPDATE ingested_logs SET archived_path = 'Scratcht_2026.12.24.log'")
        self.db._conn.commit()
        self.live(["[23:59:44] (Party) hello"])
        self.filed(["[23:59:44] (Party) hello"], size=35)
        row = self.db._conn.execute("SELECT size_bytes, archived_path FROM ingested_logs").fetchone()
        self.assertEqual(row[0], 225589 + 35)
        # re-importing the same tiny chunk adds nothing new and does not grow the size
        self.filed(["[23:59:44] (Party) hello"], size=35)
        row = self.db._conn.execute("SELECT size_bytes FROM ingested_logs").fetchone()
        self.assertEqual(row[0], 225589 + 35)

    def test_timeline_includes_both_days_and_no_duplicate_markers(self):
        self.live(self.DAY)
        self.filed(self.DAY, size=800)
        d23 = [l.replace("[23:", "[22:") for l in self.DAY[1:]]
        self.filed(d23, name="Scratcht_2026.12.23.log", size=500)
        parsed = self.db.get_parsed_logs("scratcht", ref=REF)
        le = self.db.get_timeline_log_events("scratcht")
        tl = battle_stats.build_timeline(parsed, "Scratcht", REF, enemy="Eschan Il'aern", log_events_by_file=le)
        self.assertEqual(tl["summary"]["included_fights"], 6)
        area = battle_stats.build_timeline(parsed, "Scratcht", REF, enemy="Eschan Il'aern", log_events_by_file=le,
                                           enc="area:Escha - Ru'Aun")
        # the 12.23 log records no zone, so an Escha - Ru'Aun area filter only sees 12.24
        self.assertEqual(area["summary"]["included_fights"], 3)

    def test_v140_schema_v2_migration_and_custom_lineups_crud(self):
        """v1.4.0: opening a v1.3.2 DB (schema_version=1, no custom_lineups) upgrades cleanly and supports CRUD."""
        import sqlite3
        legacy_path = os.path.join(self.tmp, "legacy_v132.db")
        # Create a minimal v1.3.2 DB with schema_version=1 and no custom_lineups table
        conn = sqlite3.connect(legacy_path)
        conn.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
        conn.execute("INSERT INTO schema_version VALUES (1, '2026-12-24T00:00:00+00:00')")
        conn.execute("CREATE TABLE characters (character_key TEXT PRIMARY KEY, name TEXT NOT NULL, server TEXT, folder_name TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, meta_json TEXT NOT NULL DEFAULT '{}')")
        conn.commit()
        conn.close()

        db = char_db.CharacterDB(legacy_path)
        try:
            self.assertEqual(db.schema_version(), 2)
            tables = {r[0] for r in db._conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            self.assertIn("custom_lineups", tables)

            trusts = ["Mnejing", "Valaineral", "Apururu (UC)", "Cherukiki", "Zeid II"]
            created = db.create_custom_lineup("scratcht", "Escha Solo", "rdm", "escha-solo", "Support", trusts, notes="Test note")
            self.assertEqual(created["job"], "rdm")
            self.assertEqual(created["your_role"], "Support")
            self.assertEqual(created["trusts"], trusts)

            # Duplicate (character_key, job, slug) raises ValueError
            with self.assertRaises(ValueError):
                db.create_custom_lineup("scratcht", "Dup", "rdm", "escha-solo", "Melee Fighter", trusts)

            listed = db.list_custom_lineups("scratcht")
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]["id"], created["id"])

            updated = db.update_custom_lineup("scratcht", created["id"], "Escha Updated", "rdm", "escha-solo", "Healer", list(reversed(trusts)), notes="Updated")
            self.assertEqual(updated["name"], "Escha Updated")
            self.assertEqual(updated["your_role"], "Healer")
            self.assertEqual(updated["trusts"], list(reversed(trusts)))

            self.assertTrue(db.delete_custom_lineup("scratcht", created["id"]))
            self.assertEqual(db.list_custom_lineups("scratcht"), [])
        finally:
            db.close()


class TestManagerDiscoversExistingDbs(unittest.TestCase):
    """v1.5.1: a new CharacterDBManager registers existing <Name>-data/<Name>.db files in __init__."""

    def test_new_manager_has_discovered_existing_dbs(self):
        tmp = tempfile.mkdtemp(prefix="ffxi-mgr-discover-")
        try:
            for name in ("Scratcht", "Testchar"):
                d = os.path.join(tmp, name + "-data")
                os.makedirs(d)
                db = char_db.CharacterDB(os.path.join(d, name + ".db"))
                db.upsert_character(name.lower(), name=name)
                db.close()
            mgr = char_db.CharacterDBManager(tmp)
            try:
                self.assertEqual(sorted(mgr._paths), ["scratcht", "testchar"])
                self.assertEqual(mgr._paths["scratcht"], os.path.join(tmp, "Scratcht-data", "Scratcht.db"))
            finally:
                mgr.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
