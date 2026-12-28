# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""v1.4.0 tests: custom_lineups CRUD API, POST /api/scripts/save validation & atomic overwrite, and Battle Stats Q2 per-enemy timestamped-only logic."""
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
import battle_stats  # noqa: E402
import server  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
TRUSTS5 = ["Mnejing", "Valaineral", "Apururu (UC)", "Cherukiki", "Zeid II"]


def symlink_or_skip(test, src, dst, target_is_directory=False):
    """Create a symlink, or skip the test when the OS does not allow it (e.g. Windows without SeCreateSymbolicLinkPrivilege, WinError 1314)."""
    try:
        os.symlink(src, dst, target_is_directory=target_is_directory)
    except (OSError, NotImplementedError) as exc:
        test.skipTest("symlinks not available: %s" % (exc,))


class TestCustomLineupsAndScriptSave(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="ffxi-v140-")
        self.data_dir = os.path.join(self.root, "data")
        os.makedirs(self.data_dir, exist_ok=True)
        shutil.copytree(os.path.join(FIX, "data", "Testchar-data"), os.path.join(self.data_dir, "Testchar-data"))
        shutil.copy2(os.path.join(FIX, "data", "characters.json"), os.path.join(self.data_dir, "characters.json"))
        self.scripts_dir = os.path.join(self.root, "scripts")
        os.makedirs(self.scripts_dir, exist_ok=True)
        self.cfg_path = os.path.join(self.root, "config.json")
        with open(self.cfg_path, "w", encoding="utf-8") as f:
            json.dump({
                "host": "127.0.0.1",
                "port": 0,
                "dataRoot": self.data_dir,
                "webRoot": os.path.join(HERE, "..", "web"),
                "logDir": os.path.join(self.root, "logs"),
                "campaignTicker": False,
                "scriptsDir": self.scripts_dir,
            }, f)
        self.cfg = server.load_config(self.cfg_path)
        self.srv = server.make_server(self.cfg)
        self.port = self.srv.port
        self.t = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.t.start()
        if not self.srv.wait_ready(timeout=8):
            raise RuntimeError("test server did not start")

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.root, ignore_errors=True)

    def req(self, method, path, body=None, csrf=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.port}"}
        if csrf and method in ("POST", "PUT", "DELETE"):
            h["Origin"] = f"http://127.0.0.1:{self.port}"
            h["X-FFXI-Site"] = "1"
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            h["Content-Type"] = "application/json"
            h["Content-Length"] = str(len(data))
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        try:
            doc = json.loads(raw.decode("utf-8"))
        except Exception:
            doc = raw.decode("utf-8", errors="replace")
        return r.status, doc

    def test_custom_lineups_crud_and_all_roles(self):
        st, doc = self.req("GET", "/api/custom-lineups/testchar")
        self.assertEqual(st, 200)
        self.assertEqual(doc["lineups"], [])

        # CSRF guard required for POST
        st, _ = self.req("POST", "/api/custom-lineups/testchar", {
            "name": "No CSRF", "job": "rdm", "slug": "no-csrf", "your_role": "Support", "trusts": TRUSTS5,
        }, csrf=False)
        self.assertEqual(st, 403)

        # Every one of the 6 roles (including Support) is accepted
        created_ids = []
        for idx, role in enumerate(server.CUSTOM_LINEUP_ROLES):
            st, doc = self.req("POST", "/api/custom-lineups/testchar", {
                "name": f"Role {role}", "job": "rdm", "slug": f"role-{idx}", "your_role": role, "trusts": TRUSTS5, "notes": "n",
            })
            self.assertEqual(st, 201, doc)
            created_ids.append(doc["lineup"]["id"])

        # Duplicate (job, slug) returns 409
        st, _ = self.req("POST", "/api/custom-lineups/testchar", {
            "name": "Dup", "job": "rdm", "slug": "role-0", "your_role": "Support", "trusts": TRUSTS5,
        })
        self.assertEqual(st, 409)

        # Validation errors return 400
        for bad in (
            {"name": "Bad Job", "job": "xxx", "slug": "ok", "your_role": "Support", "trusts": TRUSTS5},
            {"name": "Bad Slug", "job": "rdm", "slug": "../escape", "your_role": "Support", "trusts": TRUSTS5},
            {"name": "Bad Role", "job": "rdm", "slug": "ok", "your_role": "Wizard", "trusts": TRUSTS5},
            {"name": "4 Trusts", "job": "rdm", "slug": "ok", "your_role": "Support", "trusts": TRUSTS5[:4]},
            {"name": "Dup Trust", "job": "rdm", "slug": "ok", "your_role": "Support", "trusts": ["Mnejing", "Mnejing", "Apururu (UC)", "Cherukiki", "Zeid II"]},
        ):
            st, _ = self.req("POST", "/api/custom-lineups/testchar", bad)
            self.assertEqual(st, 400, bad)

        # Update via PUT
        first_id = created_ids[0]
        st, doc = self.req("PUT", f"/api/custom-lineups/testchar/{first_id}", {
            "name": "Edited Tank", "job": "pld", "slug": "edited-tank", "your_role": "Tank", "trusts": list(reversed(TRUSTS5)), "notes": "updated",
        })
        self.assertEqual(st, 200, doc)
        self.assertEqual(doc["lineup"]["name"], "Edited Tank")
        self.assertEqual(doc["lineup"]["job"], "pld")

        # Delete via DELETE
        st, _ = self.req("DELETE", f"/api/custom-lineups/testchar/{first_id}")
        self.assertEqual(st, 200)
        st, _ = self.req("DELETE", f"/api/custom-lineups/testchar/{first_id}")
        self.assertEqual(st, 404)

    def test_scripts_save_format_validation_and_overwrite(self):
        payload = {"character": "testchar", "job": "rdm", "slug": "escha-zitah", "trusts": TRUSTS5}
        st, doc = self.req("POST", "/api/scripts/save", payload)
        self.assertEqual(st, 200, doc)
        self.assertEqual(doc["name"], "testchar-rdm-escha-zitah.txt")

        saved_path = os.path.join(self.scripts_dir, "testchar-rdm-escha-zitah.txt")
        with open(saved_path, "rb") as f:
            raw = f.read()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        expected = (
            'input /ma "Mnejing" <me>\n'
            "wait 6\n"
            'input /ma "Valaineral" <me>\n'
            "wait 6\n"
            'input /ma "Apururu (UC)" <me>\n'
            "wait 6\n"
            'input /ma "Cherukiki" <me>\n'
            "wait 6\n"
            'input /ma "Zeid II" <me>\n'
        ).encode("utf-8")
        self.assertEqual(raw, expected)

        # Immediately visible in /api/scripts/list?character=testchar
        st_l, doc_l = self.req("GET", "/api/scripts/list?character=testchar")
        self.assertEqual(st_l, 200)
        self.assertIn("testchar-rdm-escha-zitah.txt", [x["name"] for x in doc_l["files"]])

        # Duplicate without overwrite: true -> 409 Conflict with exists: true
        st_d, doc_d = self.req("POST", "/api/scripts/save", payload)
        self.assertEqual(st_d, 409)
        self.assertTrue(doc_d.get("exists"))

        # With overwrite: true -> 200 and content updated atomically
        payload_ov = dict(payload, trusts=list(reversed(TRUSTS5)), overwrite=True)
        st_ov, doc_ov = self.req("POST", "/api/scripts/save", payload_ov)
        self.assertEqual(st_ov, 200, doc_ov)
        with open(saved_path, "r", encoding="utf-8") as f:
            self.assertTrue(f.readline().startswith('input /ma "Zeid II"'))

        # Reject bad job, path traversal, wrong trust count
        for bad in (
            {"character": "testchar", "job": "equipset", "slug": "bad", "trusts": TRUSTS5},
            {"character": "testchar", "job": "rdm", "slug": "../escape", "trusts": TRUSTS5},
            {"character": "../bad", "job": "rdm", "slug": "ok", "trusts": TRUSTS5},
            {"character": "testchar", "job": "rdm", "slug": "ok", "trusts": TRUSTS5[:3]},
        ):
            st_b, _ = self.req("POST", "/api/scripts/save", bad)
            self.assertEqual(st_b, 400)

        # Symlink target refused
        outside = os.path.join(self.root, "outside.txt")
        with open(outside, "w", encoding="utf-8") as f:
            f.write("keep")
        sym = os.path.join(self.scripts_dir, "testchar-rdm-symlink-test.txt")
        symlink_or_skip(self, outside, sym)
        st_s, _ = self.req("POST", "/api/scripts/save", {
            "character": "testchar", "job": "rdm", "slug": "symlink-test", "trusts": TRUSTS5, "overwrite": True,
        })
        self.assertEqual(st_s, 400)
        with open(outside, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "keep")


class TestBattleStatsQ2Reframe(unittest.TestCase):
    def _parse(self, lines, name, date="2026-12-24"):
        return battle_stats.parse_log("\n".join(lines), "Testchar", file_name=name, file_date=date)

    def test_mixed_timed_and_untimed_uses_timestamped_only(self):
        untimed = self._parse([
            "Testchar hits the Eschan Il'aern for 500 points of damage.",
            "Valaineral hits the Eschan Il'aern for 300 points of damage.",
            "Testchar defeats the Eschan Il'aern.",
        ], "Testchar_2026.12.20.log", "2026-12-20")
        timed = self._parse([
            "[10:00:00] Testchar hits the Eschan Il'aern for 600 points of damage.",
            "[10:00:05] Valaineral hits the Eschan Il'aern for 400 points of damage.",
            "[10:00:20] Testchar defeats the Eschan Il'aern.",
        ], "Testchar_2026.12.24.log", "2026-12-24")
        st = battle_stats.build_stats([untimed, timed], "Testchar", enemy="Eschan Il'aern")
        q2 = st["q2"]
        self.assertEqual(q2["metric"], "seconds per kill")
        self.assertEqual(q2["skipped_no_ts"], 1)
        self.assertEqual(q2["timed_fights"], 1)
        self.assertEqual(len(q2["lineups"]), 1)
        self.assertEqual(q2["lineups"][0]["median_secs_per_kill"], 20.0)
        self.assertEqual(q2["lineups"][0]["deaths"], 0)

    def test_all_untimed_falls_back_to_events_per_kill(self):
        untimed = self._parse([
            "Testchar hits the Eschan Il'aern for 500 points of damage.",
            "Valaineral hits the Eschan Il'aern for 300 points of damage.",
            "Testchar defeats the Eschan Il'aern.",
        ], "Testchar_2026.12.20.log", "2026-12-20")
        st = battle_stats.build_stats([untimed], "Testchar", enemy="Eschan Il'aern")
        q2 = st["q2"]
        self.assertEqual(q2["metric"], "battle events per kill")
        self.assertEqual(q2["skipped_no_ts"], 0)
        self.assertEqual(len(q2["lineups"]), 1)


# All 122 distinct English trust names (type="Trust") in Windower's res/spells.lua, read 2026-12-27.
SPELLS_LUA_TRUST_NAMES = [
    "AAEV", "AAGK", "AAHM", "AAMR", "AATT", "Abenzio", "Abquhbah", "Adelheid", "Ajido-Marujido", "Aldo",
    "Aldo (UC)", "Amchuchu", "Apururu (UC)", "Arciela", "Arciela II", "Areuhat", "August", "Ayame",
    "Ayame (UC)", "Babban", "Balamor", "Brygid", "Chacharoon", "Cherukiki", "Cid", "Cornelia", "Curilla",
    "D. Shantotto", "Darrcuiln", "Elivira", "Excenmille", "Excenmille [S]", "Fablinix", "Ferreous Coffin",
    "Flaviria (UC)", "Gadalar", "Gessho", "Gilgamesh", "Halver", "I. Shield (UC)", "Ingrid", "Ingrid II",
    "Iroha", "Iroha II", "Iron Eater", "Jakoh (UC)", "Joachim", "Karaha-Baruha", "Kayeel-Payeel",
    "King of Hearts", "Klara", "Koru-Moru", "Kukki-Chebukki", "Kupipi", "Kupofried", "Kuyin Hathdenna",
    "Lehko Habhoka", "Leonoyne", "Lhe Lhangavo", "Lhu Mhakaracca", "Lilisette", "Lilisette II", "Lion",
    "Lion II", "Luzaf", "Maat", "Maat (UC)", "Makki-Chebukki", "Margret", "Matsui-P", "Maximilian",
    "Mayakov", "Mihli Aliapoh", "Mildaurion", "Mnejing", "Monberaux", "Moogle", "Morimar", "Mumor",
    "Mumor II", "Naja (UC)", "Naja Salaheem", "Najelith", "Naji", "Nanaa Mihgo", "Nashmeira",
    "Nashmeira II", "Noillurie", "Ovjang", "Pieuje (UC)", "Prishe", "Prishe II", "Qultada", "Rahal",
    "Rainemard", "Robel-Akbel", "Romaa Mihgo", "Rongelouts", "Rosulatia", "Rughadjeen", "Sakura",
    "Selh'teus", "Semih Lafihna", "Shantotto", "Shantotto II", "Shikaree Z", "Star Sibyl", "Sylvie (UC)",
    "Tenzen", "Tenzen II", "Teodor", "Trion", "Uka Totlihn", "Ullegore", "Ulmia", "Valaineral", "Volker",
    "Ygnas", "Yoran-Oran (UC)", "Zazarg", "Zeid", "Zeid II",
]
SELH_LINEUP = ["Valaineral", "Apururu (UC)", "Koru-Moru", "Selh'teus", "Ullegore"]


def server_parse_trust_script(text):
    """Server-side mirror of parseTrustScript(): names from input /ma lines via server.TRUST_MA_LINE_RE."""
    out = []
    for raw in str(text or "").splitlines():
        trimmed = raw.strip()
        if not trimmed or trimmed.startswith("//") or trimmed.startswith("#") or trimmed.startswith(";") \
                or server._WAIT_LINE_RE.match(trimmed):
            continue
        m = server.TRUST_MA_LINE_RE.match(raw)
        if m:
            name = (m.group(1) or m.group(2) or m.group(3) or "").strip()
            if name:
                out.append(name)
    return out


class TestTrustNameApostrophe(unittest.TestCase):
    """v1.5.1: Selh'teus (spell id 979) must save as a script and as a draft."""

    setUp = TestCustomLineupsAndScriptSave.setUp
    tearDown = TestCustomLineupsAndScriptSave.tearDown
    req = TestCustomLineupsAndScriptSave.req

    def test_every_spells_lua_trust_name_passes_validation(self):
        self.assertEqual(len(SPELLS_LUA_TRUST_NAMES), 122)
        rejected = [n for n in SPELLS_LUA_TRUST_NAMES if server.validate_trust_name(n) != n]
        self.assertEqual(rejected, [])
        with_banned = [n for n in SPELLS_LUA_TRUST_NAMES if any(c in n for c in ('"', "'", ";", "/", "\\"))]
        self.assertEqual(with_banned, ["Selh'teus"])

    def test_injection_characters_still_rejected(self):
        for bad in ('Selh"teus', 'A;input /shutdown', 'A\\B', 'A/B', 'A\rB', 'A\nB', 'A\x00B', '', '   ', 'x' * 65, None, 5):
            self.assertIsNone(server.validate_trust_name(bad), repr(bad))
        self.assertEqual(server.validate_trust_name("  Selh'teus "), "Selh'teus")

    def test_save_script_with_selhteus(self):
        st, doc = self.req("POST", "/api/scripts/save", {
            "character": "testchar", "job": "rdm", "slug": "selh", "trusts": SELH_LINEUP,
        })
        self.assertEqual(st, 200, doc)
        self.assertEqual(doc["name"], "testchar-rdm-selh.txt")
        with open(os.path.join(self.scripts_dir, "testchar-rdm-selh.txt"), "rb") as f:
            raw = f.read()
        self.assertEqual(raw, (
            'input /ma "Valaineral" <me>\n'
            "wait 6\n"
            'input /ma "Apururu (UC)" <me>\n'
            "wait 6\n"
            'input /ma "Koru-Moru" <me>\n'
            "wait 6\n"
            'input /ma "Selh\'teus" <me>\n'
            "wait 6\n"
            'input /ma "Ullegore" <me>\n'
        ).encode("utf-8"))
        st_l, doc_l = self.req("GET", "/api/scripts/list?character=testchar")
        self.assertEqual(st_l, 200)
        self.assertIn("testchar-rdm-selh.txt", [x["name"] for x in doc_l["files"]])
        st_f, doc_f = self.req("GET", "/api/scripts/file?name=testchar-rdm-selh.txt&character=testchar")
        self.assertEqual(st_f, 200, doc_f)
        self.assertEqual(server_parse_trust_script(doc_f["text"]), SELH_LINEUP)

    def test_save_draft_with_selhteus(self):
        st, doc = self.req("POST", "/api/custom-lineups/testchar", {
            "name": "Selh lineup", "job": "rdm", "slug": "selh", "your_role": "Support",
            "trusts": SELH_LINEUP, "notes": "",
        })
        self.assertEqual(st, 201, doc)
        self.assertEqual(doc["lineup"]["trusts"], SELH_LINEUP)
        lid = doc["lineup"]["id"]
        st_u, doc_u = self.req("PUT", f"/api/custom-lineups/testchar/{lid}", {
            "name": "Selh lineup edited", "job": "rdm", "slug": "selh", "your_role": "Healer",
            "trusts": list(reversed(SELH_LINEUP)), "notes": "",
        })
        self.assertEqual(st_u, 200, doc_u)
        st_g, doc_g = self.req("GET", "/api/custom-lineups/testchar")
        self.assertEqual(st_g, 200)
        saved = [x for x in doc_g["lineups"] if x["id"] == lid]
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["trusts"], list(reversed(SELH_LINEUP)))

    def test_draft_still_rejects_quote_and_semicolon(self):
        for bad_name in ('Selh"teus', "A;B"):
            st, doc = self.req("POST", "/api/custom-lineups/testchar", {
                "name": "Bad", "job": "rdm", "slug": "bad", "your_role": "Support",
                "trusts": ["Valaineral", "Apururu (UC)", "Koru-Moru", bad_name, "Ullegore"],
            })
            self.assertEqual(st, 400, doc)
            self.assertEqual(doc.get("error"), "invalid trust name")


if __name__ == "__main__":
    unittest.main()
