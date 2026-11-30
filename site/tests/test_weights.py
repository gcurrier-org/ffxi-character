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
NEW_KEYS = ("refresh_conditional_factor", "refresh_emergency_factor", "refresh_subjob_factor", "fragile_aoe", "tank_innate_dt_per_10pct", "aoe_pull_risk")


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

    def test_new_weights_are_saved_and_checked_against_their_ranges(self):
        r, d = self.wput(self.doc(refresh_subjob_factor=0.75, refresh_conditional_factor=0.4, refresh_emergency_factor=0.1,
                                  fragile_aoe=-5, tank_innate_dt_per_10pct=2, aoe_pull_risk=-6))
        self.assertEqual(r.status, 200, d)
        self.assertEqual(self.stored()["weights"]["refresh_subjob_factor"], 0.75)
        keep = self.stored()
        for vals in ({"refresh_subjob_factor": 1.5}, {"refresh_conditional_factor": -0.1}, {"fragile_aoe": 1},
                     {"tank_innate_dt_per_10pct": 6}, {"aoe_pull_risk": -25}):
            self.assertEqual(self.wput(self.doc(**vals))[0].status, 422, vals)
        self.assertEqual(self.stored(), keep)

    def test_old_saved_weights_still_load(self):
        # a weights.json saved before the six new keys existed is still served, and both scorers overlay it on the defaults
        old = {k: v for k, v in self.defaults.items() if k not in NEW_KEYS}
        old["role_fit"] = 12
        with open(os.path.join(self.dir, "weights.json"), "w") as f:
            json.dump({"schema": "ffxi-lineups-weights/1", "weights": old}, f)
        r, d = self.req("GET", PATH)
        self.assertEqual(r.status, 200)
        self.assertEqual(json.loads(d)["weights"], old)
        import importlib.util
        spec = importlib.util.spec_from_file_location("reference_scorer_t", os.path.join(self.dir, "reference_scorer.py"))
        mod = importlib.util.module_from_spec(spec)
        dwb, sys.dont_write_bytecode = sys.dont_write_bytecode, True  # no __pycache__ in the spec folder
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.dont_write_bytecode = dwb
        w = mod.load_weights(os.path.join(self.dir, "weights.json"))
        self.assertEqual(w["role_fit"], 12)
        for k in NEW_KEYS:
            self.assertEqual(w[k], self.defaults[k], k)
        # re-saving from the page sends the full set (defaults + saved), which the server accepts
        self.assertEqual(self.wput({"schema": "ffxi-lineups-weights/1", "weights": {**self.defaults, **old}})[0].status, 200)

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


def _scorer():
    import importlib.util
    spec = importlib.util.spec_from_file_location("reference_scorer_levels", os.path.join(REAL, "reference_scorer.py"))
    mod = importlib.util.module_from_spec(spec)
    dwb, sys.dont_write_bytecode = sys.dont_write_bytecode, True  # no __pycache__ in the spec folder
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = dwb
    return mod


class TestJobLevels(unittest.TestCase):
    """reference_scorer.player_from_status: the same rules as playerFromStatus in lineups.js (the parity test compares both)."""
    ABBR = ["WAR", "MNK", "WHM", "BLM", "RDM", "THF", "PLD", "DRK", "BST", "BRD", "RNG", "SAM", "NIN", "DRG", "SMN", "BLU", "COR", "PUP", "DNC", "SCH", "GEO", "RUN"]
    LV = {"WAR": 1, "MNK": 1, "WHM": 50, "BLM": 55, "RDM": 99, "THF": 1, "NIN": 52}

    @classmethod
    def setUpClass(cls):
        cls.rs = _scorer()
        cls.st = {"mainJob": {"id": 5, "abbr": "RDM", "level": 99}, "subJob": {"id": 3, "abbr": "WHM", "level": 49},
                  "jobLevels": [{"abbr": a, "id": i + 1, "level": cls.LV.get(a, 0)} for i, a in enumerate(cls.ABBR)]}

    def pfs(self, st, job):
        return self.rs.player_from_status(st, job)

    def test_array_by_abbr_and_support_cap(self):
        self.assertEqual(self.pfs(self.st, "BLM"), {"main_level": 55, "basis": "jobLevels", "unlocked": True,
                                                    "sub": {"job": "WHM", "level": 27, "basis": "capped", "own_level": 50}})
        self.assertEqual(self.pfs(self.st, "RDM")["sub"], {"job": "WHM", "level": 49, "basis": "captured", "own_level": 50})
        self.assertIsNone(self.pfs(self.st, "WHM")["sub"])

    def test_array_by_id_only(self):
        st = {"mainJob": {"id": 5, "level": 99}, "subJob": {"id": 3, "level": 49},
              "jobLevels": [{"id": i + 1, "level": self.LV.get(a, 0)} for i, a in enumerate(self.ABBR)]}
        self.assertEqual(self.pfs(st, "BLM"), self.pfs(self.st, "BLM"))

    def test_level_zero_is_not_unlocked(self):
        self.assertEqual(self.pfs(self.st, "PLD"), {"main_level": 0, "basis": "jobLevels", "unlocked": False, "sub": None})

    def test_null_and_missing_job_levels(self):
        missing = {k: v for k, v in self.st.items() if k != "jobLevels"}
        for st in ({**self.st, "jobLevels": None}, missing):
            self.assertEqual(self.pfs(st, "RDM"), {"main_level": 99, "basis": "main", "unlocked": True,
                                                   "sub": {"job": "WHM", "level": 49, "basis": "captured", "own_level": None}})
            self.assertEqual(self.pfs(st, "BLM"), {"main_level": None, "basis": "unknown", "unlocked": None,
                                                   "sub": {"job": "WHM", "level": 49, "basis": "captured_uncapped", "own_level": 49}})
        self.assertEqual(self.pfs(None, "WAR"), {"main_level": None, "basis": "unknown", "unlocked": None, "sub": None})
