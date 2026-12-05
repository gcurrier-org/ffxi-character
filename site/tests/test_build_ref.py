# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Tests for tools/build_ref.py (Lua res parser, id-only joins, provenance)."""
import json, os, sys, tempfile, unittest, pathlib
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
import build_ref  # noqa: E402

# Windower's res\ folder is not part of this repository: these tests run when FFXI_RES_DIR points at one.
RES = os.environ.get("FFXI_RES_DIR", "")
HAVE_RES = bool(RES) and os.path.isdir(RES)
needs_res = unittest.skipUnless(HAVE_RES, "set FFXI_RES_DIR to a Windower res folder")


class TestLua(unittest.TestCase):
    def test_parse_nested(self):
        t = build_ref.parse_lua_table_file('-- c\nreturn {\n [1] = {id=1,en="A \\"q\\"",levels={[3]=1,[5]=3},flag=true},\n [2] = {id=2,en=\'B\',x=-1.5},\n}, {"en"}')
        self.assertEqual(t[1]["en"], 'A "q"')
        self.assertEqual(t[1]["levels"], {3: 1, 5: 3})
        self.assertIs(t[1]["flag"], True)
        self.assertEqual(t[2]["x"], -1.5)

    @needs_res
    def test_real_res_counts(self):
        sp = build_ref.load_res(RES, "spells")
        self.assertEqual(sum(1 for v in sp.values() if v.get("type") == "Trust"), 122)
        self.assertEqual(build_ref.load_res(RES, "jobs")[5]["ens"], "RDM")


class TestTrusts(unittest.TestCase):
    @needs_res
    def test_unmapped_name_gets_null_id(self):
        tmp = tempfile.mkdtemp()
        for i, rows in enumerate([[["Shantotto", "Offensive Caster", "BLM", None, "d", "", "mb", "t", ""]],
                                  [["Not A Real Trust", "Tank", "WAR", None, "d", "", "", "", ""]], []], 1):
            pathlib.Path(tmp, f"_part_trusts{i}.py").write_text("TRUST_ROWS = " + repr(rows))
        pathlib.Path(tmp, "_part_meta.py").write_text("CATS=['Tank']\nTAG_LABELS={}\n")
        report = []
        env = build_ref.build_trusts(RES, tmp, report)
        recs = {r["en"]: r for r in env["records"]}
        self.assertEqual(recs["Shantotto"]["id"], 896)
        self.assertIsNone(recs["Not A Real Trust"]["id"])
        self.assertTrue(report)
        # no verified overlay given: guide draft text is never published on its own
        self.assertEqual(recs["Shantotto"]["summary"], "")
        self.assertIsNone(recs["Shantotto"]["role"])
        self.assertEqual(recs["Shantotto"]["src"], [])

    @needs_res
    def test_overlay_is_joined_by_spell_id(self):
        tmp = tempfile.mkdtemp()
        for i, rows in enumerate([[["Shantotto", "Offensive Caster", "BLM", None, "draft", "", "mb", "t", "n"]], [], []], 1):
            pathlib.Path(tmp, f"_part_trusts{i}.py").write_text("TRUST_ROWS = " + repr(rows))
        pathlib.Path(tmp, "_part_meta.py").write_text("CATS=['Offensive Caster']\nTAG_LABELS={}\n")
        ov = pathlib.Path(tmp, "ov.json")
        ov.write_text(json.dumps({"sources": [{"id": "ffx:Shantotto", "kind": "ffxiclopedia", "url": "u", "retrievedAt": "t", "hash": "h"}],
                                  "records": [{"id": 896, "en": "Shantotto", "role": "Offensive Caster", "mainJob": "BLM", "subJob": "BLM",
                                               "summary": "verified", "traits": [], "tags": ["mb"], "tip": "", "note": "", "src": ["ffx:Shantotto"], "unconfirmed": []}]}))
        env = build_ref.build_trusts(RES, tmp, [], str(ov))
        rec = env["records"][0]
        self.assertEqual(rec["summary"], "verified")
        self.assertIn("ffx:Shantotto", [x["id"] for x in env["sources"]])

    @needs_res
    def test_every_trust_spell_has_a_record(self):
        # trusts outside the guide (e.g. the Ark Angels) get a record too, with the overlay's notes when it has them
        tmp = tempfile.mkdtemp()
        for i, rows in enumerate([[["Shantotto", "Offensive Caster", "BLM", None, "d", "", "", "", ""]], [], []], 1):
            pathlib.Path(tmp, f"_part_trusts{i}.py").write_text("TRUST_ROWS = " + repr(rows))
        pathlib.Path(tmp, "_part_meta.py").write_text("CATS=['Tank']\nTAG_LABELS={}\n")
        ov = pathlib.Path(tmp, "ov.json")
        ov.write_text(json.dumps({"sources": [], "records": [{"id": 992, "en": "AAHM", "role": "Tank", "mainJob": "NIN", "subJob": "WAR",
                                                              "summary": "from source", "traits": [], "tags": [], "tip": "", "note": "", "src": [],
                                                              "unconfirmed": [{"field": "traits[0]", "reason": "r"}]}]}))
        env = build_ref.build_trusts(RES, tmp, [], str(ov))
        sp = build_ref.load_res(RES, "spells")
        trust_ids = sorted(k for k, v in sp.items() if v.get("type") == "Trust")
        ids = [r["id"] for r in env["records"]]
        self.assertEqual(sorted(ids), trust_ids)
        self.assertEqual(ids[0], 896, "guide rows come first")
        aa = next(r for r in env["records"] if r["id"] == 992)
        self.assertEqual(aa["summary"], "from source")
        self.assertEqual(aa["unconfirmed"], [{"field": "traits[0]", "reason": "r"}])
        other = next(r for r in env["records"] if r["id"] == 993)
        self.assertEqual((other["summary"], other["role"], other["src"]), ("", None, []))

    def test_refuses_priv_res(self):
        with self.assertRaises(SystemExit):
            build_ref.main(["--res", "/x/priv_res", "--out", tempfile.mkdtemp()])


class TestOutput(unittest.TestCase):
    def test_built_index(self):
        idx = json.load(open(os.path.join(os.path.dirname(HERE), "web", "ref", "index.json")))
        files = {d["file"] for d in idx["datasets"]}
        for f in ("enums.json", "spells.json", "trusts.json", "zones.json"):
            self.assertIn(f, files)
        self.assertFalse(any(f.startswith("travel/") for f in files))
        self.assertEqual(idx["report"], [])

    @needs_res
    def test_never_writes_travel(self):
        out = tempfile.mkdtemp()
        os.makedirs(os.path.join(out, "travel"))
        marker = os.path.join(out, "travel", "nodes.json")
        open(marker, "w").write("{}")
        build_ref.main(["--res", RES, "--out", out])
        self.assertEqual(open(marker).read(), "{}")
        self.assertEqual(sorted(os.listdir(os.path.join(out, "travel"))), ["nodes.json"])
        with self.assertRaises(SystemExit):
            build_ref.write(out, "travel/x.json", {"dataset": "x", "records": []}, [])

    @needs_res
    def test_never_touches_lineups_or_travel(self):
        """A rebuild must leave web/ref/lineups/ (the spec) and web/ref/travel/ byte-for-byte alone, nested files included."""
        import hashlib
        out = tempfile.mkdtemp()
        keep = {"lineups/situations.json": '{"a":1}', "lineups/tools/build_x.py": "x = 1\n", "lineups/weights.json": '{"w":2}',
                "travel/nodes.json": "{}", "travel/sub/deep.json": "[]"}
        for rel, body in keep.items():
            os.makedirs(os.path.dirname(os.path.join(out, rel)), exist_ok=True)
            open(os.path.join(out, rel), "w").write(body)
        def snap():
            res = {}
            for base in ("lineups", "travel"):
                for dp, _, fs in os.walk(os.path.join(out, base)):
                    for f in fs:
                        q = os.path.join(dp, f)
                        res[os.path.relpath(q, out)] = hashlib.sha256(open(q, "rb").read()).hexdigest()
            return res
        before = snap()
        self.assertEqual(len(before), 5)
        build_ref.main(["--res", RES, "--out", out])
        build_ref.main(["--res", RES, "--out", out])  # twice: nothing is cleaned up between runs either
        self.assertEqual(snap(), before)
        for rel in ("lineups/x.json", "lineups/tools/y.json", "travel/z.json"):
            with self.assertRaises(SystemExit):
                build_ref.write(out, rel, {"dataset": "x", "records": []}, [])
        self.assertEqual(snap(), before)
        idx = json.load(open(os.path.join(out, "index.json")))
        self.assertFalse(any(d["file"].startswith(("lineups/", "travel/")) for d in idx["datasets"]))

    def test_source_has_no_directory_cleanup(self):
        src = open(os.path.join(os.path.dirname(HERE), "tools", "build_ref.py"), encoding="utf-8").read()
        for word in ("rmtree", "os.remove", ".unlink(", "os.rmdir", "removedirs"):
            self.assertNotIn(word, src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
