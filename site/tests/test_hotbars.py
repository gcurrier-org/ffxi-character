# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Tests for XIVHotbar2 parser, surgical writer, settings reader, icon validation, and /api/hotbars/* security."""
import base64
import http.client
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SITE_DIR = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SITE_DIR, "server"))
import hotbars  # noqa: E402
import server  # noqa: E402

LUA_BIN = shutil.which("lua5.1") or shutil.which("lua")


def symlink_or_skip(test, src, dst, target_is_directory=False):
    """Create a symlink, or skip the test when the OS does not allow it (e.g. Windows without SeCreateSymbolicLinkPrivilege, WinError 1314)."""
    try:
        os.symlink(src, dst, target_is_directory=target_is_directory)
    except (OSError, NotImplementedError) as exc:
        test.skipTest("symlinks not available: %s" % (exc,))


def close_server_handles(srv, thread=None):
    """Stop a test server and release file handles it keeps open (SQLite character DBs, request log file).

    On Windows an open handle blocks TemporaryDirectory cleanup.
    """
    try:
        srv.shutdown()
    except Exception:
        pass
    if thread is not None:
        thread.join(timeout=5)
    db = (getattr(srv, "cfg", None) or {}).get("_char_db")
    if db is not None:
        try:
            db.close()
        except Exception:
            pass
    logger = getattr(server, "_request_logger", None)
    if logger is not None:
        for h in list(logger.handlers):
            try:
                h.close()
            except Exception:
                pass
            logger.removeHandler(h)
        server._request_logger = None
        if hasattr(server, "_request_log_path"):
            server._request_log_path = None
    try:
        srv.server_close()
    except Exception:
        pass


def make_minimal_png(width=40, height=40):
    """Build a valid minimal RGBA PNG in pure stdlib Python."""
    raw = b"".join(b"\x00" + b"\x00\x00\x00\x00" * width for _ in range(height))

    def chunk(ctype, data):
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def verify_lua_returns_table(path, is_general=False):
    if not LUA_BIN:
        return
    tbl = "xivhotbar_keybinds_general" if is_general else "xivhotbar_keybinds_job"
    script = (
        f"{tbl} = {{}}\n"
        f"local fn, err = loadfile({json.dumps(path)})\n"
        "assert(fn, err)\n"
        "local ret = fn()\n"
        "assert(type(ret) == 'table', 'must return table')\n"
    )
    proc = subprocess.run([LUA_BIN, "-e", script], capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"Lua validation failed for {path}: {proc.stderr}")


class TestHotbarsParserAndWriter(unittest.TestCase):
    def test_parse_and_preserve_comments_quotes_crlf_and_minimal_diff(self):
        orig = (
            "-- Header comment\r\n"
            "\r\n"
            "xivhotbar_keybinds_job['Base'] = {\r\n"
            "\t-- Bar 1 spells\r\n"
            "\t{'battle 1 1', 'ma', 'Cure IV', 'stpc', 'Cure4'}, -- keep me\r\n"
            "\t{\"b 1 2\", \"ma\", \"Haste\", \"stpc\", \"Haste\", \"haste_icon\"},\r\n"
            "}\r\n"
            "\r\n"
            "return xivhotbar_keybinds_job\r\n"
        )
        parsed = hotbars.parse_hotbar_lua(orig, is_general=False)
        self.assertFalse(parsed["readOnly"])
        self.assertEqual(parsed["eol"], "\r\n")
        self.assertEqual(len(parsed["sections"]), 1)
        entries = parsed["sections"][0]["entries"]
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[1]["env"], "battle")
        self.assertEqual(entries[1]["envRaw"], "b")
        self.assertEqual(entries[1]["quote"], '"')

        new_sections = [{
            "name": "Base",
            "entries": [
                {**entries[0], "origLine": entries[0]["line"]},
                {**entries[1], "origLine": entries[1]["line"], "title": "Haste II"},
            ],
        }]
        edited = hotbars.build_edited_text(orig, new_sections, is_general=False)
        self.assertIn("\r\n", edited)
        self.assertIn("\t-- Bar 1 spells\r\n", edited)
        self.assertIn("\t{'battle 1 1', 'ma', 'Cure IV', 'stpc', 'Cure4'}, -- keep me\r\n", edited)
        self.assertIn('\t{"b 1 2", "ma", "Haste", "stpc", "Haste II", "haste_icon"},\r\n', edited)
        diff = hotbars.compute_diff_preview(orig, edited, "RDM.lua")
        self.assertEqual(diff["addedLines"], 1)
        self.assertEqual(diff["removedLines"], 1)

        with tempfile.NamedTemporaryFile("wb", suffix=".lua", delete=False) as tf:
            tf.write(edited.encode("utf-8"))
            tpath = tf.name
        try:
            verify_lua_returns_table(tpath, is_general=False)
        finally:
            os.unlink(tpath)

    def test_malformed_shifted_entry_detected(self):
        src = (
            "xivhotbar_keybinds_job['Base'] = {\n"
            "    {'battle 6 6', 'macro', 'input', '/target <bt>', '', 'BT'},\n"
            "}\n"
            "return xivhotbar_keybinds_job\n"
        )
        parsed = hotbars.parse_hotbar_lua(src, is_general=False)
        self.assertFalse(parsed["readOnly"])
        issues = parsed["sections"][0]["entries"][0]["issues"]
        self.assertTrue(any(i["code"] == "malformed_shifted" for i in issues))

    def test_unrecognized_lua_marks_read_only(self):
        src = (
            "local x = 1\n"
            "xivhotbar_keybinds_job['Base'] = {\n"
            "    {'battle 1 1', 'ma', 'Cure', 'me', 'Cure'},\n"
            "}\n"
            "return xivhotbar_keybinds_job\n"
        )
        parsed = hotbars.parse_hotbar_lua(src, is_general=False)
        self.assertTrue(parsed["readOnly"])
        with self.assertRaises(ValueError):
            hotbars.build_edited_text(src, parsed["sections"], is_general=False)

    def test_settings_xml_with_defaults_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "defaults.lua"), "w", encoding="utf-8") as f:
                f.write("defaults.Hotbar.Style.HotbarCount = 8\ndefaults.Hotbar.Style.HotbarLength = 10\ndefaults.General.EnableWeaponSwitching = false\n")
            s1 = hotbars.read_settings(td)
            self.assertEqual(s1["source"], "defaults.lua")
            self.assertEqual(s1["hotbarCount"], 8)
            self.assertEqual(s1["hotbarLength"], 10)
            self.assertFalse(s1["enableWeaponSwitching"])

            os.makedirs(os.path.join(td, "data"), exist_ok=True)
            with open(os.path.join(td, "data", "settings.xml"), "w", encoding="utf-8") as f:
                f.write(
                    '<?xml version="1.1" ?>\n'
                    "<settings><global>"
                    "<General><EnableWeaponSwitching>true</EnableWeaponSwitching></General>"
                    "<Hotbar><Style><HotbarCount>7</HotbarCount><HotbarLength>12</HotbarLength></Style></Hotbar>"
                    "</global></settings>\n"
                )
            s2 = hotbars.read_settings(td)
            self.assertEqual(s2["source"], "settings.xml")
            self.assertEqual(s2["hotbarCount"], 7)
            self.assertEqual(s2["hotbarLength"], 12)
            self.assertTrue(s2["enableWeaponSwitching"])


class TestHotbarsAPI(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = self.td.name
        self.data_root = os.path.join(self.root, "data_root")
        self.windower = os.path.join(self.root, "Windower4")
        self.htb_dir = os.path.join(self.windower, "addons", "XIVHotbar2")
        self.scripts_dir = os.path.join(self.windower, "scripts")
        os.makedirs(os.path.join(self.data_root, "Testchar-data"), exist_ok=True)
        os.makedirs(os.path.join(self.htb_dir, "data"), exist_ok=True)
        os.makedirs(os.path.join(self.htb_dir, "images", "icons", "custom"), exist_ok=True)
        os.makedirs(self.scripts_dir, exist_ok=True)

        with open(os.path.join(self.data_root, "characters.json"), "w", encoding="utf-8") as f:
            json.dump({"characters": [{"key": "testchar", "name": "Testchar", "dataDir": "Testchar-data"}]}, f)
        with open(os.path.join(self.htb_dir, "xivhotbar2.lua"), "w", encoding="utf-8") as f:
            f.write("-- stub\n")
        with open(os.path.join(self.scripts_dir, "my_helper.txt"), "w", encoding="utf-8") as f:
            f.write("input /echo hello\n")
        with open(os.path.join(self.scripts_dir, "testchar-rdm-solo.txt"), "w", encoding="utf-8") as f:
            f.write('input /ma "Valaineral" <me>\n')
        with open(os.path.join(self.htb_dir, "images", "icons", "custom", "existing.png"), "wb") as f:
            f.write(make_minimal_png(40, 40))

        self.cfg_path = os.path.join(self.root, "config.json")
        with open(self.cfg_path, "w", encoding="utf-8") as f:
            json.dump({
                "host": "127.0.0.1",
                "port": 0,
                "dataRoot": self.data_root,
                "webRoot": os.path.join(SITE_DIR, "web"),
                "logDir": os.path.join(self.root, "logs"),
                "scriptsDir": self.scripts_dir,
                "hotbarsDir": "",
                "campaignTicker": False,
                "autoImportOnStartup": False,
            }, f)
        self.cfg = server.load_config(self.cfg_path)
        self.srv = server.make_server(self.cfg)
        self.port = self.srv.port
        self.t = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.t.start()
        if not self.srv.wait_ready(timeout=8):
            raise RuntimeError("test server did not start")

    def tearDown(self):
        close_server_handles(self.srv, self.t)
        self.td.cleanup()

    def _req(self, method, path, body=None, write_hdr=False, origin=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = {"Host": f"127.0.0.1:{self.port}"}
        if write_hdr:
            hdrs["X-FFXI-Site"] = "1"
        if origin is not None:
            hdrs["Origin"] = origin
        raw = None
        if body is not None:
            raw = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=raw, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read()
        ct = resp.getheader("Content-Type", "")
        conn.close()
        return resp.status, ct, data

    def test_autodetect_and_full_lifecycle(self):
        st, _, data = self._req("GET", "/api/hotbars/config")
        self.assertEqual(st, 200)
        doc = json.loads(data)
        self.assertTrue(doc["valid"])
        self.assertTrue(doc["detected"])

        # Missing write header blocked
        st_bad, _, _ = self._req("POST", "/api/hotbars/create-character", {"character": "testchar", "mainJob": "RDM"}, write_hdr=False)
        self.assertEqual(st_bad, 403)

        # Bad origin blocked
        st_orig, _, _ = self._req("POST", "/api/hotbars/create-character", {"character": "testchar", "mainJob": "RDM"}, write_hdr=True, origin="http://evil.example")
        self.assertEqual(st_orig, 403)

        # Create character folder -> General.lua + RDM.lua (LF, UTF-8 without BOM)
        st_cc, _, d_cc = self._req("POST", "/api/hotbars/create-character", {"character": "testchar", "mainJob": "RDM"}, write_hdr=True)
        self.assertEqual(st_cc, 200)
        self.assertEqual(set(json.loads(d_cc)["created"]), {"General.lua", "RDM.lua"})
        rdm_path = os.path.join(self.htb_dir, "data", "Testchar", "RDM.lua")
        raw = open(rdm_path, "rb").read()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r\n", raw)
        verify_lua_returns_table(rdm_path, is_general=False)

        # Create a new job file WHM.lua, and 409 on duplicate
        st_j1, _, _ = self._req("POST", "/api/hotbars/create-job", {"character": "testchar", "job": "WHM"}, write_hdr=True)
        self.assertEqual(st_j1, 200)
        st_j2, _, _ = self._req("POST", "/api/hotbars/create-job", {"character": "testchar", "job": "WHM"}, write_hdr=True)
        self.assertEqual(st_j2, 409)

        # Data endpoint lists all .txt scripts (including non-trust my_helper.txt)
        st_d, _, d_raw = self._req("GET", "/api/hotbars/data?character=testchar")
        self.assertEqual(st_d, 200)
        d = json.loads(d_raw)
        self.assertIn("my_helper.txt", d["scripts"])
        self.assertIn("testchar-rdm-solo.txt", d["scripts"])

        # Existing /api/scripts/list still returns ONLY trust scripts
        st_t, _, t_raw = self._req("GET", "/api/scripts/list?character=testchar")
        self.assertEqual(st_t, 200)
        trust_names = [x["name"] for x in json.loads(t_raw)["files"]]
        self.assertIn("testchar-rdm-solo.txt", trust_names)
        self.assertNotIn("my_helper.txt", trust_names)

        # Preview + Save with hash check + backup
        rdm_sha = d["files"]["RDM.lua"]["sha256"]
        sections = [{"name": "Base", "entries": [{"origLine": None, "env": "battle", "bar": 1, "slot": 1, "type": "ma", "action": "Cure IV", "target": "stpc", "title": "Cure4", "icon": ""}]}]
        st_p, _, p_raw = self._req("POST", "/api/hotbars/preview", {"character": "testchar", "filename": "RDM.lua", "sections": sections}, write_hdr=True)
        self.assertEqual(st_p, 200)
        self.assertTrue(json.loads(p_raw)["changed"])

        # Wrong hash -> 409
        st_c, _, _ = self._req("POST", "/api/hotbars/save", {"character": "testchar", "filename": "RDM.lua", "expectedSha256": "deadbeef", "sections": sections}, write_hdr=True)
        self.assertEqual(st_c, 409)

        # Correct hash -> 200 + backup + valid Lua
        st_s, _, s_raw = self._req("POST", "/api/hotbars/save", {"character": "testchar", "filename": "RDM.lua", "expectedSha256": rdm_sha, "sections": sections}, write_hdr=True)
        self.assertEqual(st_s, 200)
        self.assertTrue(json.loads(s_raw)["backup"].startswith("_backups/RDM.lua."))
        verify_lua_returns_table(rdm_path, is_general=False)

    def test_icon_serve_and_upload_validation(self):
        st_ok, ct_ok, _ = self._req("GET", "/api/hotbars/icon?path=custom/existing.png")
        self.assertEqual(st_ok, 200)
        self.assertEqual(ct_ok, "image/png")

        self.assertEqual(self._req("GET", "/api/hotbars/icon?path=../xivhotbar2.lua")[0], 404)
        self.assertEqual(self._req("GET", "/api/hotbars/icon?path=custom/existing.txt")[0], 404)

        png_b64 = base64.b64encode(make_minimal_png(40, 40)).decode("ascii")
        st_up, _, up_raw = self._req("POST", "/api/hotbars/icons/upload", {"name": "new_icon", "pngBase64": png_b64}, write_hdr=True)
        self.assertEqual(st_up, 200)
        self.assertEqual(json.loads(up_raw)["name"], "new_icon")

        # Refuses overwrite (409)
        self.assertEqual(self._req("POST", "/api/hotbars/icons/upload", {"name": "new_icon", "pngBase64": png_b64}, write_hdr=True)[0], 409)

        # Rejects fake PNG
        fake_b64 = base64.b64encode(b"not a png at all" * 5).decode("ascii")
        self.assertEqual(self._req("POST", "/api/hotbars/icons/upload", {"name": "fake_icon", "pngBase64": fake_b64}, write_hdr=True)[0], 400)

        # Rejects bad name
        self.assertEqual(self._req("POST", "/api/hotbars/icons/upload", {"name": "../evil", "pngBase64": png_b64}, write_hdr=True)[0], 400)



    def test_save_preserves_other_env_unknown_sections_oob_and_malformed(self):
        """Editing one battle slot must not lose field entries, unknown sections, out-of-range slots, or malformed entries."""
        raw = (
            "-- Keep this header comment\r\n"
            "xivhotbar_keybinds_job['Base'] = {\r\n"
            "\t{'battle 1 1', 'ma', 'Dia', 't', 'Dia'},\r\n"
            "\t{'field 1 1', 'input', '/mount \"Raptor\"', '', 'Mount'},\r\n"
            "\t{'battle 9 15', 'ma', 'Cure', 'me', 'OOB'},\r\n"
            "\t{'battle 6 6', 'macro', 'input', '/target <bt>', '', 'BT'},\r\n"
            "}\r\n"
            "xivhotbar_keybinds_job['Archery'] = {\r\n"
            "\t{'battle 2 1', 'ws', 'Sidewinder', 't', 'Side'},\r\n"
            "}\r\n"
            "return xivhotbar_keybinds_job\r\n"
        )
        parsed = hotbars.parse_hotbar_lua(raw, is_general=False)
        self.assertFalse(parsed["readOnly"])
        secs = json.loads(json.dumps(parsed["sections"]))
        secs[0]["entries"][0]["action"] = "Dia II"
        secs[0]["entries"][0]["title"] = "Dia II"
        edited = hotbars.build_edited_text(raw, secs, is_general=False)
        self.assertIn("\r\n", edited)
        self.assertIn("-- Keep this header comment", edited)
        self.assertIn("{'battle 1 1', 'ma', 'Dia II', 't', 'Dia II'},", edited)
        self.assertIn("{'field 1 1', 'input', '/mount \"Raptor\"', '', 'Mount'},", edited)
        self.assertIn("{'battle 9 15', 'ma', 'Cure', 'me', 'OOB'},", edited)
        self.assertIn("{'battle 6 6', 'macro', 'input', '/target <bt>', '', 'BT'},", edited)
        self.assertIn("xivhotbar_keybinds_job['Archery'] = {", edited)
        self.assertIn("{'battle 2 1', 'ws', 'Sidewinder', 't', 'Side'},", edited)

    def test_exact_weapon_sections_and_write_security(self):
        self.assertIn("Hand-to-hand", hotbars.WEAPON_SECTIONS)
        self.assertNotIn("Hand-to-Hand", hotbars.WEAPON_SECTIONS)
        self.assertIn("Bow", hotbars.WEAPON_SECTIONS)
        self.assertNotIn("Archery", hotbars.WEAPON_SECTIONS)
        self.assertNotIn("Throwing", hotbars.WEAPON_SECTIONS)
        for tgt in ("me", "t", "st", "stpc", "stnpc", "stpt", "stal", "lastst", "bt", "pet", "p0", "p5", "a10", "a25"):
            self.assertIn(tgt, hotbars.VALID_TARGETS)
        self.assertNotIn("bogus_target", hotbars.VALID_TARGETS)
        # stpt must NOT trigger a warning; bogus_target MUST warn; shifted command MUST error
        parsed = hotbars.parse_hotbar_lua(
            "xivhotbar_keybinds_job['Base'] = {\n"
            "    {'battle 1 1', 'ma', 'Cure IV', 'stpt', 'Cure'},\n"
            "    {'battle 1 2', 'ma', 'Dia', 'bogus_target', 'Dia'},\n"
            "    {'battle 6 6', 'macro', 'input', '/target <bt>', '', 'BT'},\n"
            "}\nreturn xivhotbar_keybinds_job\n",
            is_general=False,
        )
        kinds = [(w["code"], e["line"]) for s in parsed["sections"] for e in s["entries"] for w in e.get("issues", [])]
        self.assertNotIn(("invalid_target", 2), kinds)
        self.assertIn(("invalid_target", 3), kinds)
        self.assertIn(("malformed_shifted", 4), kinds)
        with tempfile.TemporaryDirectory() as td:
            char_dir = os.path.join(td, "data", "Testchar")
            os.makedirs(char_dir)
            outside = os.path.join(td, "outside.lua")
            with open(outside, "w", encoding="utf-8") as f:
                f.write("return {}\n")
            link = os.path.join(char_dir, "WAR.lua")
            symlink_or_skip(self, outside, link)
            with self.assertRaises(PermissionError):
                hotbars._validate_hotbar_filename(char_dir, "WAR.lua")


    def test_equipped_weapon_detection_from_character_db_and_refdb(self):
        """_detect_equipped_weapon reads status + equipment via CharacterDB.get_snapshot_payload and items.skill from ref.db."""
        import sqlite3
        import char_db
        with tempfile.TemporaryDirectory() as td:
            data_root = os.path.join(td, "data")
            os.makedirs(data_root)
            ref_path = os.path.join(td, "ref.db")
            con = sqlite3.connect(ref_path)
            con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
            con.execute("INSERT INTO meta VALUES ('version', 'test')")
            con.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL, skill INTEGER)")
            con.executemany("INSERT INTO items VALUES (?, ?, ?)", [
                (20685, "Naegling", 3),        # Sword
                (21260, "Fomalhaut", 26),      # Marksmanship
                (21200, "Fail-Not", 25),       # Bow
                (20555, "Tauret", 2),          # Dagger
            ])
            con.commit()
            con.close()

            htb_dir = os.path.join(td, "XIVHotbar2")
            os.makedirs(os.path.join(htb_dir, "data", "Testchar"), exist_ok=True)
            with open(os.path.join(htb_dir, "xivhotbar2.lua"), "w", encoding="utf-8") as f:
                f.write("-- stub\n")
            with open(os.path.join(htb_dir, "defaults.lua"), "w", encoding="utf-8") as f:
                f.write("defaults.Hotbar.Style.HotbarCount = 6\ndefaults.Hotbar.Style.HotbarLength = 12\n")

            db_dir = os.path.join(data_root, "Testchar-data")
            os.makedirs(db_dir, exist_ok=True)
            db = char_db.CharacterDB(os.path.join(db_dir, "Testchar.db"))
            db.upsert_snapshot("testchar", "status", {"mainJob": {"abbr": "RDM", "level": 99}}, char_name="Testchar")
            db.upsert_snapshot("testchar", "equipment", {
                "slots": [{"slot": "main", "item": {"id": 20685, "name": "Naegling"}}]
            }, char_name="Testchar")
            db.close()

            cfg_path = os.path.join(td, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({
                    "host": "127.0.0.1", "port": 0, "dataRoot": data_root,
                    "webRoot": os.path.join(SITE_DIR, "web"), "logDir": os.path.join(td, "logs"),
                    "campaignTicker": False, "hotbarsDir": htb_dir, "refDb": ref_path,
                }, f)
            cfg = server.load_config(cfg_path)
            srv = server.make_server(cfg)
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            srv.wait_ready(timeout=5)
            try:
                port = srv.port
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/api/hotbars/data?character=testchar")
                resp = conn.getresponse()
                doc = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(resp.status, 200)
                self.assertEqual(doc["equippedWeapon"], {
                    "job": "RDM", "weapon": "Sword", "itemId": 20685, "itemName": "Naegling", "skillId": 3,
                })

                # RNG uses range slot when present, falling back to main when range is empty
                db2 = char_db.CharacterDB(os.path.join(db_dir, "Testchar.db"))
                db2.upsert_snapshot("testchar", "status", {"mainJob": {"abbr": "RNG", "level": 99}}, char_name="Testchar")
                db2.upsert_snapshot("testchar", "equipment", {
                    "slots": [
                        {"slot": "main", "item": {"id": 20555, "name": "Tauret"}},
                        {"slot": "range", "item": {"id": 21200, "name": "Fail-Not"}},
                    ]
                }, char_name="Testchar")
                conn.request("GET", "/api/hotbars/data?character=testchar")
                doc2 = json.loads(conn.getresponse().read().decode("utf-8"))
                self.assertEqual(doc2["equippedWeapon"]["weapon"], "Bow")

                db2.upsert_snapshot("testchar", "equipment", {
                    "slots": [
                        {"slot": "main", "item": {"id": 20555, "name": "Tauret"}},
                        {"slot": "range", "item": None},
                    ]
                }, char_name="Testchar")
                db2.close()
                conn.request("GET", "/api/hotbars/data?character=testchar")
                doc3 = json.loads(conn.getresponse().read().decode("utf-8"))
                self.assertEqual(doc3["equippedWeapon"]["weapon"], "Dagger")
                conn.close()
            finally:
                close_server_handles(srv, t)

    def test_job_abilities_enrichment_reproducible(self):
        ja_path = os.path.join(SITE_DIR, "web", "ref", "job_abilities.json")
        with open(ja_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        by_name = {r["en"]: r for r in doc["records"]}
        self.assertFalse(by_name["Berserk"]["merit"])
        self.assertFalse(by_name["Convert"]["merit"])
        self.assertTrue(by_name["Warrior's Charge"]["merit"])
        self.assertEqual(by_name["Zantetsuken"]["job_id"], 15)
        self.assertEqual(by_name["Zantetsuken"]["level"], 75)
        self.assertEqual(by_name["Wind's Blessing"]["level"], 88)
        self.assertEqual(by_name["Provoke"]["targets"], 32)
        self.assertEqual(by_name["Berserk"]["targets"], 1)
        self.assertTrue(any(s.startswith("bg-wiki:") for s in by_name["Berserk"].get("source", [])))
        lsb_only = [r for r in doc["records"] if r.get("source") == ["landsandboat-abilities"]]
        self.assertTrue(all("unconfirmed" in r for r in lsb_only))


    def test_preview_expected_sha_and_sync_icons_sig(self):
        with tempfile.TemporaryDirectory() as td:
            char_dir = os.path.join(td, "data", "Testchar")
            os.makedirs(char_dir)
            os.makedirs(os.path.join(td, "images", "icons", "custom"))
            p = os.path.join(char_dir, "WAR.lua")
            with open(p, "w", encoding="utf-8") as f:
                f.write("xivhotbar_keybinds_job['Base'] = {\n    {'battle 1 1', 'ja', 'Provoke', 't', 'Provoke'},\n}\nreturn xivhotbar_keybinds_job\n")
            sync = hotbars.compute_sync_state(td, "Testchar")
            self.assertIn("iconsSig", sync)
            sha = sync["files"]["WAR.lua"]
            with open(p, encoding="utf-8") as fh:
                parsed = hotbars.parse_hotbar_lua(fh.read(), is_general=False)
            prev = hotbars.preview_hotbar_save(td, "Testchar", "WAR.lua", parsed["sections"], expected_sha256=sha)
            self.assertEqual(prev["sha256"], sha)
            with self.assertRaises(RuntimeError) as ctx:
                hotbars.preview_hotbar_save(td, "Testchar", "WAR.lua", parsed["sections"], expected_sha256="stale_hash")
            self.assertTrue(str(ctx.exception).startswith("conflict:"))

    def test_icon_category_upload_and_folder_listing(self):
        png_b64 = base64.b64encode(make_minimal_png(40, 40)).decode("ascii")
        custom = os.path.join(self.htb_dir, "images", "icons", "custom")
        os.makedirs(os.path.join(custom, "ffxiv", "rdm"), exist_ok=True)
        os.makedirs(os.path.join(custom, "empty_user_folder"), exist_ok=True)
        st, _, raw = self._req("POST", "/api/hotbars/icons/upload", {"name": "cat_icon", "category": "ffxiv/rdm", "pngBase64": png_b64}, write_hdr=True)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw)["name"], "ffxiv/rdm/cat_icon")
        self.assertTrue(os.path.isfile(os.path.join(custom, "ffxiv", "rdm", "cat_icon.png")))
        # No overwrite inside a category
        self.assertEqual(self._req("POST", "/api/hotbars/icons/upload", {"name": "cat_icon", "category": "ffxiv/rdm", "pngBase64": png_b64}, write_hdr=True)[0], 409)
        # Traversal and absolute categories rejected
        for bad in ("../outside", "..", "a/../../b", "C:/x", "a\\b", "/abs/..", "bad folder"):
            st_b, _, _ = self._req("POST", "/api/hotbars/icons/upload", {"name": "trav", "category": bad, "pngBase64": png_b64}, write_hdr=True)
            self.assertEqual(st_b, 400, bad)
        self.assertFalse(os.path.exists(os.path.join(self.htb_dir, "images", "icons", "outside")))
        st_d, _, raw_d = self._req("GET", "/api/hotbars/data?character=testchar")
        self.assertEqual(st_d, 200)
        doc = json.loads(raw_d)
        self.assertIn("empty_user_folder", doc["customIconFolders"])
        self.assertIn("ffxiv/rdm", doc["customIconFolders"])
        self.assertIn("ffxiv/rdm/cat_icon", doc["customIcons"])


    def test_overwrite_builds_editor_version_from_loaded_base(self):
        char_dir = os.path.join(self.htb_dir, "data", "Testchar")
        os.makedirs(char_dir, exist_ok=True)
        p = os.path.join(char_dir, "WAR.lua")
        base = (
            "-- WAR hotbar\n"
            "xivhotbar_keybinds_job['Base'] = {\n"
            "    {'battle 1 1', 'ja', 'Provoke', 't', 'Provoke'}, -- provoke comment\n"
            "    {'battle 1 2', 'ja', 'Berserk', 'me', 'Berserk'}, -- berserk comment\n"
            "}\n"
            "return xivhotbar_keybinds_job\n"
        )
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(base)
        # Editor loads the file (served through the data endpoint, which caches the text).
        st, _, raw = self._req("GET", "/api/hotbars/data?character=testchar")
        self.assertEqual(st, 200)
        served = json.loads(raw)["files"]["WAR.lua"]
        base_sha = served["sha256"]
        sections = served["sections"]
        for sec in sections:
            for ent in sec["entries"]:
                ent["origLine"] = ent["line"]
        # Editor edit: retitle the Berserk button.
        for sec in sections:
            for ent in sec["entries"]:
                if ent.get("action") == "Berserk":
                    ent["title"] = "Edited"
        # Disk changes outside the editor: a new line near the top and a changed comment.
        disk = base.replace("-- WAR hotbar\n", "-- WAR hotbar\n-- added outside the editor\n", 1).replace("-- provoke comment", "-- changed outside")
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(disk)
        disk_sha = hotbars._sha256_bytes(disk.encode("utf-8"))
        expected = hotbars.build_edited_text(base, sections, is_general=False)
        self.assertNotEqual(expected, hotbars.build_edited_text(disk, sections, is_general=False))

        body = {"character": "testchar", "filename": "WAR.lua", "expectedSha256": disk_sha, "sections": sections, "baseSha256": base_sha}
        st, _, raw = self._req("POST", "/api/hotbars/preview", body, write_hdr=True)
        self.assertEqual(st, 200, raw)
        prev = json.loads(raw)
        self.assertEqual(prev["newSha256"], hotbars._sha256_bytes(expected.encode("utf-8")))
        st, _, raw = self._req("POST", "/api/hotbars/save", body, write_hdr=True)
        self.assertEqual(st, 200, raw)
        saved = json.loads(raw)
        with open(p, "rb") as f:
            on_disk = f.read()
        self.assertEqual(on_disk, expected.encode("utf-8"))
        self.assertEqual(saved["sha256"], prev["newSha256"])
        self.assertIn("-- WAR hotbar\n", expected)
        self.assertNotIn("added outside", expected)
        self.assertIn("-- provoke comment", expected)
        bak = os.path.join(char_dir, saved["backup"])
        with open(bak, "rb") as f:
            self.assertEqual(f.read(), disk.encode("utf-8"))

        # Hash check still guards the disk version the user agreed to overwrite.
        st, _, raw = self._req("POST", "/api/hotbars/save", {**body, "expectedSha256": base_sha, "baseSha256": base_sha}, write_hdr=True)
        self.assertEqual(st, 409, raw)

        # Base no longer cached: fail clearly instead of matching stale line numbers against disk.
        with hotbars._SERVED_TEXT_LOCK:
            hotbars._SERVED_TEXT_CACHE.clear()
        st, _, raw = self._req("POST", "/api/hotbars/preview", {**body, "expectedSha256": saved["sha256"]}, write_hdr=True)
        self.assertEqual(st, 400, raw)
        self.assertIn("no longer available", json.loads(raw)["error"])


class TestQuietConsoleLogging(unittest.TestCase):
    def test_successful_reads_are_quiet_but_failures_and_writes_are_logged(self):
        q = server.is_routine_poll
        self.assertTrue(q("GET", "/api/hotbars/state", 200))
        self.assertTrue(q("GET", "/api/version/scratcht", 200))
        self.assertTrue(q("GET", "/api/version", 304))
        self.assertTrue(q("GET", "/api/hotbars/data", 200))
        self.assertTrue(q("GET", "/api/hotbars/icon", 200))
        self.assertTrue(q("HEAD", "/hotbars.html", 200))
        self.assertTrue(q("GET", "/", 200))
        self.assertFalse(q("GET", "/api/hotbars/state", 404))
        self.assertFalse(q("GET", "/api/hotbars/icon", 404))
        self.assertFalse(q("GET", "/api/version/scratcht", 500))
        self.assertFalse(q("POST", "/api/hotbars/save", 200))
        self.assertFalse(q("PUT", "/api/hotbars/config", 200))
        self.assertFalse(q("DELETE", "/api/notes/testchar/x.txt", 200))


if __name__ == "__main__":
    unittest.main(verbosity=2)
