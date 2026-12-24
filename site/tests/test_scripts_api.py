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
        os.symlink(secret, os.path.join(self.scripts_dir, "scratcht-rdm-escape.txt"))
        st, _ = self.req("GET", "/api/scripts/file?name=scratcht-rdm-escape.txt")
        self.assertEqual(st, 403)

        # Oversized file rejected (413)
        with open(os.path.join(self.scripts_dir, "scratcht-rdm-huge.txt"), "w", encoding="utf-8") as f:
            f.write("x" * (server.MAX_SCRIPT_BYTES + 100))
        st, _ = self.req("GET", "/api/scripts/file?name=scratcht-rdm-huge.txt")
        self.assertEqual(st, 413)


if __name__ == "__main__":
    unittest.main()
