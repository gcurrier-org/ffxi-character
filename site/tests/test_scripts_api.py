# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Tests for Windower trust scripts config, listing, filtering, and path traversal safety (v1.3.0)."""
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server"))
import server  # noqa: E402


def symlink_or_skip(test, src, dst, target_is_directory=False):
    """Create a symlink, or skip the test when the OS does not allow it (e.g. Windows without SeCreateSymbolicLinkPrivilege, WinError 1314)."""
    try:
        os.symlink(src, dst, target_is_directory=target_is_directory)
    except (OSError, NotImplementedError) as exc:
        test.skipTest("symlinks not available: %s" % (exc,))


class ScriptsApiTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="ffxisite-scripts-")
        self.web_root = os.path.join(HERE, "..", "web")
        self.scripts_dir = os.path.join(self.root, "scripts")
        os.makedirs(self.scripts_dir)
        self.outside_dir = os.path.join(self.root, "outside")
        os.makedirs(self.outside_dir)
        self.cfg_path = os.path.join(self.root, "config.json")
        with open(self.cfg_path, "w", encoding="utf-8") as f:
            json.dump({
                "host": "127.0.0.1",
                "port": 0,
                "dataRoot": self.root,
                "webRoot": self.web_root,
                "logDir": os.path.join(self.root, "logs"),
                "campaignTicker": False,
                "scriptsDir": "",
            }, f)
        self.cfg = server.load_config(self.cfg_path)
        self.srv = server.make_server(self.cfg)
        self.port = self.srv.port
        self.t = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.t.start()
        if not self.srv.wait_ready(timeout=8):
            raise RuntimeError("test server did not start")

        with open(os.path.join(self.scripts_dir, "scratcht-rdm-escha-zitah.txt"), "w", encoding="utf-8") as f:
            f.write('input /ma "Valaineral" <me>\nwait 6\ninput /ma "Apururu (UC)" <me>\n')
        with open(os.path.join(self.scripts_dir, "scratcht-rdm-ambuscade-2.txt"), "w", encoding="utf-8") as f:
            f.write('input /ma "Amchuchu" <me>\n')
        with open(os.path.join(self.scripts_dir, "scratcht-whm-exp.txt"), "w", encoding="utf-8") as f:
            f.write('input /ma "Valaineral" <me>\n')
        with open(os.path.join(self.scripts_dir, "trust-default.txt"), "w", encoding="utf-8") as f:
            f.write('input /ma "Valaineral" <me>\n')
        with open(os.path.join(self.scripts_dir, "whm_trusts.txt"), "w", encoding="utf-8") as f:
            f.write('input /ma "Valaineral" <me>\n')
        os.makedirs(os.path.join(self.scripts_dir, "nested-dir-name"))

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.root, ignore_errors=True)

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        if body is not None and isinstance(body, str):
            body = body.encode("utf-8")
        if body is not None and "Content-Length" not in h:
            h["Content-Length"] = str(len(body))
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def write_hdrs(self):
        return {
            "Host": f"127.0.0.1:{self.port}",
            "Origin": f"http://127.0.0.1:{self.port}",
            "X-FFXI-Site": "1",
            "Content-Type": "application/json",
        }

    def test_initial_empty_config(self):
        st, raw = self.req("GET", "/api/scripts/config")
        self.assertEqual(st, 200)
        d = json.loads(raw)
        self.assertEqual(d["scripts_dir"], "")
        self.assertFalse(d["exists"])
        self.assertEqual(d["files"], [])
        self.assertEqual(d["ignored_count"], 0)

    def test_put_config_security_checks(self):
        body = json.dumps({"scripts_dir": self.scripts_dir})
        # Missing X-FFXI-Site
        st, _ = self.req("PUT", "/api/scripts/config", body, {
            "Host": f"127.0.0.1:{self.port}",
            "Origin": f"http://127.0.0.1:{self.port}",
        })
        self.assertEqual(st, 403)
        # Foreign Origin
        st, _ = self.req("PUT", "/api/scripts/config", body, {
            "Host": f"127.0.0.1:{self.port}",
            "Origin": "http://evil.example",
            "X-FFXI-Site": "1",
        })
        self.assertEqual(st, 403)
        # Bad Host
        st, _ = self.req("PUT", "/api/scripts/config", body, {
            "Host": f"evil.example:{self.port}",
            "Origin": f"http://127.0.0.1:{self.port}",
            "X-FFXI-Site": "1",
        })
        self.assertEqual(st, 403)

    def test_put_invalid_dir_rejected(self):
        st, _ = self.req("PUT", "/api/scripts/config", json.dumps({"scripts_dir": os.path.join(self.root, "does-not-exist")}), self.write_hdrs())
        self.assertEqual(st, 400)
        fpath = os.path.join(self.scripts_dir, "scratcht-whm-exp.txt")
        st, _ = self.req("PUT", "/api/scripts/config", json.dumps({"scripts_dir": fpath}), self.write_hdrs())
        self.assertEqual(st, 400)

    def test_put_valid_dir_persists_and_filters(self):
        st, raw = self.req("PUT", "/api/scripts/config", json.dumps({"scripts_dir": self.scripts_dir}), self.write_hdrs())
        self.assertEqual(st, 200)
        d = json.loads(raw)
        self.assertTrue(d["exists"])
        self.assertEqual(d["ignored_count"], 2)
        names = [f["name"] for f in d["files"]]
        self.assertEqual(names, [
            "scratcht-rdm-ambuscade-2.txt",
            "scratcht-rdm-escha-zitah.txt",
            "scratcht-whm-exp.txt",
        ])
        amb = d["files"][0]
        self.assertEqual((amb["character"], amb["job"], amb["situation"], amb["index"]), ("scratcht", "RDM", "ambuscade", 2))

        # Reload config from disk -> scriptsDir persisted!
        cfg2 = server.load_config(self.cfg_path)
        self.assertEqual(cfg2["scriptsDir"], os.path.realpath(self.scripts_dir))
        srv2 = server.make_server(cfg2)
        t2 = threading.Thread(target=srv2.serve_forever, daemon=True)
        t2.start()
        try:
            self.assertTrue(srv2.wait_ready(timeout=8))
            c2 = http.client.HTTPConnection("127.0.0.1", srv2.port, timeout=10)
            c2.request("GET", "/api/scripts/list")
            r2 = c2.getresponse()
            d2 = json.loads(r2.read())
            c2.close()
            self.assertEqual(r2.status, 200)
            self.assertEqual(len(d2["files"]), 3)
            self.assertEqual(d2["ignored_count"], 2)
        finally:
            srv2.shutdown()
            srv2.server_close()

    def test_get_file_and_traversal_safety(self):
        st, _ = self.req("PUT", "/api/scripts/config", json.dumps({"scripts_dir": self.scripts_dir}), self.write_hdrs())
        self.assertEqual(st, 200)

        st, raw = self.req("GET", "/api/scripts/file?name=scratcht-rdm-escha-zitah.txt")
        self.assertEqual(st, 200)
        self.assertIn("Valaineral", json.loads(raw)["text"])

        # Non-compliant existing file rejected (400)
        st, _ = self.req("GET", "/api/scripts/file?name=trust-default.txt")
        self.assertEqual(st, 400)

        # Traversal & missing rejected
        for bad in ("../config.json", "a/b.txt", "..\\secret.txt", "scratcht-rdm-missing.txt"):
            q = urllib.parse.urlencode({"name": bad})
            st, _ = self.req("GET", f"/api/scripts/file?{q}")
            self.assertIn(st, (400, 404), f"Unexpected {st} for {bad}")

        # Symlink escaping scripts_dir rejected (403)
        secret = os.path.join(self.outside_dir, "secret.txt")
        with open(secret, "w", encoding="utf-8") as f:
            f.write("secret")
        symlink_or_skip(self, secret, os.path.join(self.scripts_dir, "scratcht-rdm-escape.txt"))
        st, _ = self.req("GET", "/api/scripts/file?name=scratcht-rdm-escape.txt")
        self.assertEqual(st, 403)

        # Oversized file rejected (413)
        with open(os.path.join(self.scripts_dir, "scratcht-rdm-huge.txt"), "w", encoding="utf-8") as f:
            f.write("x" * (server.MAX_SCRIPT_BYTES + 100))
        st, _ = self.req("GET", "/api/scripts/file?name=scratcht-rdm-huge.txt")
        self.assertEqual(st, 413)


TRUST_BODY = ('input /ma "Valaineral" <me>\nwait 6\ninput /ma "Apururu (UC)" <me>\nwait 6\n'
              'input /ma "Joachim" <me>\nwait 6\ninput /ma "Shantotto II" <me>\nwait 6\ninput /ma "Zeid II" <me>\n')
EQUIPSET_BODY = "input /equipset 5\n"

# Real folder shape: 35 scratcht-{blm,rdm,whm}-*.txt trust scripts.
REAL_SHAPE_TRUST = [
    "scratcht-blm-exp-camp-open-field-3.txt", "scratcht-blm-exp-camp-open-field-with-unity.txt",
    "scratcht-blm-exp-camp-open-field.txt", "scratcht-blm-wajaom.txt",
    "scratcht-rdm-abyssea-briareus.txt", "scratcht-rdm-ambuscade.txt", "scratcht-rdm-aoe.txt",
    "scratcht-rdm-ark-angel-ev-htm.txt", "scratcht-rdm-ark-angel-gk.txt", "scratcht-rdm-ark-angel-hm-alt.txt",
    "scratcht-rdm-ark-angel-hm.txt", "scratcht-rdm-ark-angel-mr.txt", "scratcht-rdm-ark-angel-tt.txt",
    "scratcht-rdm-capacity-point-camp-open-field.txt", "scratcht-rdm-cp.txt", "scratcht-rdm-default.txt",
    "scratcht-rdm-escha-zitah.txt", "scratcht-rdm-healextra.txt", "scratcht-rdm-mb.txt",
    "scratcht-rdm-mission-battlefield-bcnm-style-3.txt", "scratcht-rdm-mission-battlefield-bcnm-style.txt",
    "scratcht-rdm-mission-battlefield-bcnm-woe1.txt", "scratcht-rdm-mission.txt", "scratcht-rdm-phys.txt",
    "scratcht-rdm-raise.txt", "scratcht-rdm-seed.txt", "scratcht-rdm-th.txt",
    "scratcht-whm-ark-angel-gk.txt", "scratcht-whm-ark-angel-mr.txt", "scratcht-whm-capacity-point-camp-open-field.txt",
    "scratcht-whm-escha-zitah.txt", "scratcht-whm-exp-camp-open-field.txt",
    "scratcht-whm-mission-battlefield-bcnm-style.txt", "scratcht-whm-mission-battlefield-bcnm-woe1.txt",
    "scratcht-whm-trusts.txt",
]
REAL_SHAPE_EQUIPSET = ["blm-equipset-5.txt", "blm-equipset-seer.txt", "rdm-equipset-jakhri.txt"]
REAL_SHAPE_OTHER = ["init.txt", "init.txt.bak", "ring-caliber.txt", "ring-capacity.txt", "ring-echad.txt",
                    "ring-facility.txt", "ring-trizek.txt", "ring-warp.txt", "ffxi-stuff-workspace"]

EXPECTED_JOBS = ["war", "mnk", "whm", "blm", "rdm", "thf", "pld", "drk", "bst", "brd", "rng",
                 "sam", "nin", "drg", "smn", "blu", "cor", "pup", "dnc", "sch", "geo", "run"]


class ScriptsFilterV131Tests(unittest.TestCase):
    """v1.3.1: 22 job codes, active-character filter, trust-summon content check."""

    tearDown = ScriptsApiTests.tearDown
    req = ScriptsApiTests.req
    write_hdrs = ScriptsApiTests.write_hdrs

    def setUp(self):
        ScriptsApiTests.setUp(self)
        st, _ = self.req("PUT", "/api/scripts/config", json.dumps({"scripts_dir": self.scripts_dir}), self.write_hdrs())
        self.assertEqual(st, 200)

    def write(self, name, body):
        with open(os.path.join(self.scripts_dir, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(body)

    def listing(self, query=""):
        st, raw = self.req("GET", "/api/scripts/list" + query)
        return st, json.loads(raw) if raw else {}

    def test_job_codes_match_ref_and_js(self):
        with open(os.path.join(HERE, "..", "web", "ref", "lineups", "job_profiles.json"), encoding="utf-8") as f:
            ref_jobs = [j["job"].lower() for j in json.load(f)["jobs"]]
        self.assertEqual(len(EXPECTED_JOBS), 22)
        self.assertEqual(sorted(ref_jobs), sorted(EXPECTED_JOBS))
        self.assertEqual(list(server.FFXI_JOB_CODES), EXPECTED_JOBS)
        with open(os.path.join(HERE, "..", "web", "js", "lib", "lineup-radar.js"), encoding="utf-8") as f:
            js = f.read()
        import re as _re
        m = _re.search(r"export const FFXI_JOB_CODES = Object\.freeze\(\[(.*?)\]\)", js, _re.S)
        self.assertIsNotNone(m)
        js_jobs = _re.findall(r'"([a-z]+)"', m.group(1))
        self.assertEqual(js_jobs, EXPECTED_JOBS)
        for job in EXPECTED_JOBS:
            self.assertTrue(server.SCRIPT_NAME_RE.match(f"scratcht-{job}-escha.txt"), job)
        for bad in ("equipset", "foo", "rd", "rdmx", "none", "mon"):
            self.assertIsNone(server.SCRIPT_NAME_RE.match(f"scratcht-{bad}-escha.txt"), bad)
            self.assertIsNone(server.SCRIPT_NAME_RE.match(f"blm-{bad}-5.txt"), bad)

    def test_real_folder_shape_35_listed_12_ignored(self):
        for n in os.listdir(self.scripts_dir):
            fp = os.path.join(self.scripts_dir, n)
            if os.path.isdir(fp):
                shutil.rmtree(fp)
            else:
                os.remove(fp)
        self.assertEqual(len(REAL_SHAPE_TRUST), 35)
        for n in REAL_SHAPE_TRUST:
            self.write(n, TRUST_BODY)
        for n in REAL_SHAPE_EQUIPSET:
            self.write(n, EQUIPSET_BODY)
        for n in REAL_SHAPE_OTHER:
            self.write(n, "x\n" if n != "ffxi-stuff-workspace" else "w" * 4096)
        st, d = self.listing("?character=scratcht")
        self.assertEqual(st, 200)
        names = [f["name"] for f in d["files"]]
        self.assertEqual(names, sorted(REAL_SHAPE_TRUST))
        self.assertEqual(len(names), 35)
        self.assertEqual(d["ignored_count"], 12)
        self.assertFalse(any("equipset" in n for n in names))
        jobs = {f["job"] for f in d["files"]}
        self.assertEqual(jobs, {"BLM", "RDM", "WHM"})
        # Without ?character= the same 35 (no other character present), equipsets still excluded by job code.
        st, d = self.listing()
        self.assertEqual(len(d["files"]), 35)
        self.assertEqual(d["ignored_count"], 12)

    def test_wrong_character_excluded_and_counted(self):
        self.write("otherchar-rdm-escha.txt", TRUST_BODY)
        st, d = self.listing("?character=scratcht")
        names = [f["name"] for f in d["files"]]
        self.assertNotIn("otherchar-rdm-escha.txt", names)
        self.assertEqual(len(names), 3)
        self.assertEqual(d["ignored_count"], 3)  # 2 non-standard + 1 other character
        st, d = self.listing("?character=otherchar")
        self.assertEqual([f["name"] for f in d["files"]], ["otherchar-rdm-escha.txt"])
        self.assertEqual(d["ignored_count"], 5)
        st, d = self.listing()
        self.assertIn("otherchar-rdm-escha.txt", [f["name"] for f in d["files"]])
        self.assertEqual(len(d["files"]), 4)
        # Uppercase is normalized to lowercase.
        st, d = self.listing("?character=SCRATCHT")
        self.assertEqual(len(d["files"]), 3)

    def test_all_jobs_of_active_character_listed(self):
        self.write("scratcht-blm-wajaom.txt", TRUST_BODY)
        self.write("scratcht-whm-escha-zitah.txt", TRUST_BODY)
        st, d = self.listing("?character=scratcht")
        names = [f["name"] for f in d["files"]]
        self.assertIn("scratcht-blm-wajaom.txt", names)
        self.assertIn("scratcht-whm-escha-zitah.txt", names)
        self.assertIn("scratcht-whm-exp.txt", names)

    def test_misnamed_non_trust_file_excluded_by_content(self):
        self.write("scratcht-rdm-equipset.txt", EQUIPSET_BODY)
        self.write("scratcht-blm-commented.txt", '// input /ma "Valaineral" <me>\nwait 6\n')
        st, d = self.listing("?character=scratcht")
        names = [f["name"] for f in d["files"]]
        self.assertNotIn("scratcht-rdm-equipset.txt", names)
        self.assertNotIn("scratcht-blm-commented.txt", names)
        self.assertEqual(len(names), 3)
        self.assertEqual(d["ignored_count"], 4)
        st, _ = self.req("GET", "/api/scripts/file?name=scratcht-rdm-equipset.txt")
        self.assertEqual(st, 400)

    def test_content_check_matches_parser_variants(self):
        self.assertTrue(server.script_has_trust_summon("  INPUT /MA 'Koru-Moru' <me> ; note\r\n"))
        self.assertTrue(server.script_has_trust_summon("input /ma Shantotto <me>"))
        self.assertFalse(server.script_has_trust_summon('input /ma "Valaineral" <t>\n'))
        self.assertFalse(server.script_has_trust_summon('# input /ma "Valaineral" <me>\n'))
        self.assertFalse(server.script_has_trust_summon(""))

    def test_file_endpoint_rejects_non_job_and_other_character(self):
        for n in REAL_SHAPE_EQUIPSET:
            self.write(n, EQUIPSET_BODY)
        self.write("scratcht-equipset-test.txt", EQUIPSET_BODY)
        self.write("otherchar-rdm-escha.txt", TRUST_BODY)
        for n in REAL_SHAPE_EQUIPSET + ["scratcht-equipset-test.txt"]:
            st, _ = self.req("GET", "/api/scripts/file?" + urllib.parse.urlencode({"name": n}))
            self.assertEqual(st, 400, n)
        st, _ = self.req("GET", "/api/scripts/file?name=otherchar-rdm-escha.txt&character=scratcht")
        self.assertEqual(st, 400)
        st, _ = self.req("GET", "/api/scripts/file?name=otherchar-rdm-escha.txt&character=otherchar")
        self.assertEqual(st, 200)
        st, _ = self.req("GET", "/api/scripts/file?name=scratcht-blm-wajaom.txt")
        self.assertEqual(st, 404)
        self.write("scratcht-blm-wajaom.txt", TRUST_BODY)
        st, _ = self.req("GET", "/api/scripts/file?name=scratcht-blm-wajaom.txt&character=scratcht")
        self.assertEqual(st, 200)

    def test_character_param_sanitized(self):
        for bad in ("../scratcht", "scratcht/..", "scr atcht", "scratcht.*", "a%00", "scratcht-rdm", "<me>"):
            q = urllib.parse.urlencode({"character": bad})
            for ep in ("/api/scripts/list?", "/api/scripts/config?", "/api/scripts/file?name=scratcht-whm-exp.txt&"):
                st, raw = self.req("GET", ep + q)
                self.assertEqual(st, 400, (ep, bad, st))
        st, d = self.listing("?character=")
        self.assertEqual(st, 200)
        self.assertEqual(len(d["files"]), 3)
        st, raw = self.req("PUT", "/api/scripts/config?character=..%2F..", json.dumps({"scripts_dir": self.scripts_dir}), self.write_hdrs())
        self.assertEqual(st, 400)

    def test_config_endpoints_honor_character(self):
        self.write("otherchar-rdm-escha.txt", TRUST_BODY)
        st, raw = self.req("GET", "/api/scripts/config?character=scratcht")
        d = json.loads(raw)
        self.assertEqual(st, 200)
        self.assertEqual(len(d["files"]), 3)
        st, raw = self.req("PUT", "/api/scripts/config?character=scratcht", json.dumps({"scripts_dir": self.scripts_dir}), self.write_hdrs())
        d = json.loads(raw)
        self.assertEqual(st, 200)
        self.assertEqual(len(d["files"]), 3)
        self.assertEqual(d["ignored_count"], 3)


    def test_save_script_strips_duplicate_char_job_prefix(self):
        """v1.5.0: Entering scratcht-rdm-htm2(.txt) or SCRATCHT-RDM-htm2 must not double-prepend scratcht-rdm-."""
        self.assertEqual(server.normalize_lineup_slug("htm2", "scratcht", "rdm"), "htm2")
        self.assertEqual(server.normalize_lineup_slug("scratcht-rdm-htm2", "scratcht", "rdm"), "htm2")
        self.assertEqual(server.normalize_lineup_slug("scratcht-rdm-htm2.txt", "scratcht", "rdm"), "htm2")
        self.assertEqual(server.normalize_lineup_slug("SCRATCHT-RDM-htm2", "scratcht", "rdm"), "htm2")
        self.assertEqual(server.normalize_lineup_slug("scratcht-rdm-scratcht-rdm-htm2.txt", "scratcht", "rdm"), "htm2")
        for idx, raw_slug in enumerate(["htm2", "scratcht-rdm-htm2", "scratcht-rdm-htm2.txt", "SCRATCHT-RDM-htm2"]):
            payload = json.dumps({
                "character": "scratcht",
                "job": "rdm",
                "slug": raw_slug,
                "trusts": ["Amchuchu", "Valaineral", "Apururu (UC)", "Joachim", "Shantotto II"],
                "overwrite": idx > 0,
            })
            code, raw = self.req("POST", "/api/scripts/save", payload, self.write_hdrs())
            body = json.loads(raw) if raw else {}
            self.assertEqual(code, 200, f"raw_slug={raw_slug}: {body}")
            self.assertEqual(body["name"], "scratcht-rdm-htm2.txt")
        self.assertTrue(os.path.isfile(os.path.join(self.scripts_dir, "scratcht-rdm-htm2.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.scripts_dir, "scratcht-rdm-scratcht-rdm-htm2.txt")))

if __name__ == "__main__":
    unittest.main()
