# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""PUT /ref/lineups/weights.json: the one narrow write besides notes. Same Host/Origin/X-FFXI-Site checks, JSON validation, no backups.
Runs against a temp copy of web/ (the real web/ref/lineups spec files are copied, never written)."""
import hashlib
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_server  # noqa: E402

PATH = "/ref/lineups/weights.json"
REAL = os.path.join(os.path.dirname(HERE), "web", "ref", "lineups")


def tree_hash(d):
    out = {}
    for dp, _, fs in os.walk(d):
        for f in fs:
            p = os.path.join(dp, f)
            out[os.path.relpath(p, d)] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    return out


class TestWeightsPut(test_server.Base):
    @classmethod
    def setUpClass(cls):
        cls.real_before = tree_hash(REAL)
        super().setUpClass()
        cls.dir = os.path.join(cls.root, "site", "web", "ref", "lineups")
        with open(os.path.join(cls.dir, "scoring_weights.json")) as f:
            cls.defaults = json.load(f)["weights"]

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        # the real spec folder is exactly as it was before this test class ran
        assert tree_hash(REAL) == cls.real_before

    def setUp(self):
        p = os.path.join(self.dir, "weights.json")
        if os.path.exists(p):
            os.remove(p)

    def doc(self, **vals):
        return {"schema": "ffxi-lineups-weights/1", "weights": {**self.defaults, **vals}}

    def wput(self, body, extra=None, path=PATH):
        h = {"X-FFXI-Site": "1", "Origin": f"http://127.0.0.1:{self.port}", "Content-Type": "application/json"}
        h.update(extra or {})
        h = {k: v for k, v in h.items() if v is not None}
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        return self.req("PUT", path, body, h)

    def stored(self):
        with open(os.path.join(self.dir, "weights.json")) as f:
            return json.load(f)

    def test_first_save_creates_the_file_and_get_serves_it_no_store(self):
        self.assertEqual(self.req("GET", PATH)[0].status, 404)  # nothing saved yet: the page falls back to the defaults
        r, d = self.wput(self.doc(role_fit=12))
        self.assertEqual(r.status, 200, d)
        r, d = self.req("GET", PATH)
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        self.assertEqual(json.loads(d)["weights"]["role_fit"], 12)

    def test_valid_put_replaces_file_without_backup(self):
        self.wput(self.doc(role_fit=11))
        before = sorted(os.listdir(self.dir))
        r, d = self.wput(self.doc(role_fit=2.5, extra_tank=-9))
        self.assertEqual(r.status, 200, d)
        self.assertEqual(self.stored()["weights"]["role_fit"], 2.5)
        self.assertEqual(self.stored()["weights"]["extra_tank"], -9)
        self.assertEqual(sorted(os.listdir(self.dir)), before)  # no .bak, no .part left over

    def test_reset_to_defaults_is_a_put_of_the_defaults(self):
        self.wput(self.doc(synergy_base=9))
        r, _ = self.wput(self.doc())
        self.assertEqual(r.status, 200)
        self.assertEqual(self.stored()["weights"], self.defaults)

    def test_defaults_file_is_never_changed(self):
        before = tree_hash(self.dir)
        self.wput(self.doc(role_fit=3))
        after = tree_hash(self.dir)
        after.pop("weights.json")
        self.assertEqual(after, {k: v for k, v in before.items() if k != "weights.json"})

    def test_checks_host_origin_header(self):
        body = json.dumps(self.doc()).encode()
        r, d = self.req("PUT", PATH, body, {"X-FFXI-Site": "1"}, host="evil.example")
        self.assertEqual(r.status, 403)
        self.assertEqual(json.loads(d)["error"], "bad host")
        r, d = self.wput(self.doc(), {"Origin": "http://evil.example"})
        self.assertEqual(r.status, 403)
        self.assertEqual(json.loads(d)["error"], "bad origin")
        r, d = self.wput(self.doc(), {"Origin": "null"})
        self.assertEqual(r.status, 403)
        self.assertEqual(json.loads(d)["error"], "bad origin")
        r, d = self.wput(self.doc(), {"X-FFXI-Site": None})
        self.assertEqual(r.status, 403)
        self.assertEqual(json.loads(d)["error"], "missing site header")
        r, d = self.wput(self.doc(), {"X-FFXI-Site": "yes"})
        self.assertEqual(r.status, 403)
        self.assertEqual(json.loads(d)["error"], "missing site header")
        self.assertFalse(os.path.exists(os.path.join(self.dir, "weights.json")))
        r, d = self.req("PUT", PATH, body,
                        {"X-FFXI-Site": "1", "Origin": f"HTTP://LOCALHOST:{self.port}", "Content-Type": "application/json"},
                        host=f"Localhost:{self.port}")
        self.assertEqual(r.status, 200, d)

    def test_rejects_bad_documents_and_keeps_the_old_file(self):
        self.wput(self.doc(role_fit=7))
        keep = self.stored()
        bad = [b"not json", b"[]", b'{"schema":"x"}', {"schema": "other/1", "weights": self.defaults},
               {"schema": "ffxi-lineups-weights/1", "weights": {}}, {"schema": "ffxi-lineups-weights/1"},
               {"schema": "ffxi-lineups-weights/1", "weights": self.defaults, "extra": 1}]
        for b in bad:
            self.assertIn(self.wput(b)[0].status, (400, 422), b)
        for vals in ({"role_fit": 999}, {"role_fit": -1}, {"role_fit": "3"}, {"role_fit": True}, {"role_fit": None},
                     {"refresh_mp_user_cap": 2.5}, {"required_slot_missing": 5}, {"extra_tank": 1},
                     {"synergy_community_multiplier": 1.5}):  # community above sourced (1.0)
            self.assertEqual(self.wput(self.doc(**vals))[0].status, 422, vals)
        d = self.doc(); d["weights"]["extra_key"] = 1
        self.assertEqual(self.wput(d)[0].status, 422)  # keys must match the defaults exactly
        d = self.doc(); del d["weights"]["role_fit"]
        self.assertEqual(self.wput(d)[0].status, 422)
        self.assertEqual(self.stored(), keep)

    def test_size_and_content_type_limits(self):
        r, _ = self.wput(b" " * (65 * 1024))
        self.assertEqual(r.status, 413)
        r, _ = self.wput(self.doc(), {"Content-Type": "application/octet-stream"})
        self.assertEqual(r.status, 415)

    def test_only_that_one_file_is_writable(self):
        before = tree_hash(self.dir)
        for p in ["/ref/lineups/situations.json", "/ref/lineups/scoring_weights.json", "/ref/lineups/other.json", "/ref/lineups/",
                  "/ref/lineups/../trusts.json", "/ref/trust_notes.json", "/ref/lineups/weights.json/x", "/ref/lineup-weight-info.json", "/index.html"]:
            r, _ = self.wput(self.doc(), path=p)
            self.assertIn(r.status, (400, 403, 404, 405), p)
        self.assertEqual(tree_hash(self.dir), before)

    def test_missing_lineup_folder_is_a_404_not_a_create(self):
        tmp = self.dir + ".away"
        os.rename(self.dir, tmp)
        try:
            r, _ = self.wput(self.doc())
            self.assertEqual(r.status, 404)
            self.assertFalse(os.path.exists(self.dir))
        finally:
            os.rename(tmp, self.dir)

    def test_other_methods_still_refused(self):
        for m in ("POST", "DELETE", "PATCH"):
            r, _ = self.req(m, PATH, b"{}", {"X-FFXI-Site": "1"})
            self.assertEqual(r.status, 405)


if __name__ == "__main__":
    unittest.main()
