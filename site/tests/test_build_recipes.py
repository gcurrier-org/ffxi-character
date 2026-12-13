# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""tools/build_recipes.py: offline only (no network imports, runs with networking cut off), the matching rules on a small
fixture, and the committed web/ref/recipes.json + tools/recipe_overrides.json."""
import ast, hashlib, json, os, pathlib, subprocess, sys, tempfile, unittest

SITE = pathlib.Path(__file__).resolve().parent.parent
TOOLS = SITE / "tools"
FIX = SITE / "tests" / "fixtures" / "recipes"
sys.path.insert(0, str(TOOLS))
import build_recipes as BR  # noqa: E402

NETWORK_MODULES = {"socket", "ssl", "http", "urllib", "urllib2", "urllib3", "requests", "httpx", "aiohttp", "ftplib", "smtplib",
                   "imaplib", "poplib", "telnetlib", "xmlrpc", "websocket", "websockets", "asyncio", "selectors", "webbrowser",
                   "socketserver", "nntplib", "mediawiki", "mwclient", "pywikibot"}


def imports_of(path):
    tree = ast.parse(pathlib.Path(path).read_text(encoding="utf-8"))
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module:
            out.add(n.module.split(".")[0])
        elif isinstance(n, ast.Call) and getattr(n.func, "id", "") == "__import__":
            out.add("__import__")
    return out


def run_fixture(out_dir):
    (pathlib.Path(out_dir) / "index.json").write_text('{"schema": "ffxi-ref-index/1", "datasets": [{"file": "zones.json"}]}', encoding="utf-8")
    BR.main(["--recipes", str(FIX / "recipes.lua"), "--res", str(FIX), "--lsb", str(FIX / "synth_recipes.sql"),
             "--overrides", str(FIX / "overrides.json"), "--out", str(out_dir)])
    return json.loads((pathlib.Path(out_dir) / "recipes.json").read_text(encoding="utf-8"))


class Offline(unittest.TestCase):
    def test_no_network_imports(self):
        # build_recipes.py and the local module it imports (build_ref.py) read files only
        for f in ("build_recipes.py", "build_ref.py"):
            mods = imports_of(TOOLS / f)
            self.assertFalse(mods & NETWORK_MODULES, f"{f} imports {sorted(mods & NETWORK_MODULES)}")
            self.assertNotIn("__import__", mods, f"{f} uses __import__")
        local = {m for m in imports_of(TOOLS / "build_recipes.py") if (TOOLS / f"{m}.py").exists()}
        self.assertEqual(local, {"build_ref"}, "a new local import must be added to the scan above")

    def test_runs_with_networking_cut_off(self):
        # a child Python where every socket call raises; the build must still finish and write its files
        with tempfile.TemporaryDirectory() as td:
            (pathlib.Path(td) / "index.json").write_text('{"datasets": []}', encoding="utf-8")
            code = (
                "import socket, sys, runpy\n"
                "def _no(*a, **k): raise OSError('network is off in this test')\n"
                "socket.socket = _no; socket.create_connection = _no; socket.getaddrinfo = _no; socket.socketpair = _no\n"
                f"sys.argv = ['build_recipes.py', '--recipes', {str(FIX / 'recipes.lua')!r}, '--res', {str(FIX)!r}, '--lsb', {str(FIX / 'synth_recipes.sql')!r},"
                f" '--overrides', {str(FIX / 'overrides.json')!r}, '--out', {td!r}]\n"
                f"runpy.run_path({str(TOOLS / 'build_recipes.py')!r}, run_name='__main__')\n")
            r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((pathlib.Path(td) / "recipes.json").exists())
            # and with the real inputs' overrides file too (it only reads local files)
            self.assertIn("recipes: 8", r.stdout)


class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory()
        cls.doc = run_fixture(cls.td.name)
        cls.R = {r["key"]: r for r in cls.doc["records"]}

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def test_confirmed_from_landsandboat(self):
        r = self.R["Sheep Leather"]
        self.assertEqual(r["crafts"], [{"craft": "Leathercraft", "level": 2}])
        self.assertEqual((r["tab"], r["id"], r["lsb"], r["unconfirmed"], r["src"]), ("leathercraft", 850, 40004, [], ["landsandboat"]))
        self.assertEqual([(i["name"], i["qty"], i["ids"]) for i in r["ingredients"]], [("Sheepskin", 1, [505]), ("Willow Log", 1, [695]), ("Distilled Water", 1, [4509])])
        self.assertEqual((r["clusterId"], r["crystalIds"]), (4111, [4103]))

    def test_commented_row_stays_unconfirmed(self):
        r = self.R["Sheep Leather 2"]
        self.assertEqual((r["name"], r["variant"], r["id"]), ("Sheep Leather", 2, 850))
        self.assertEqual(r["crafts"], [])
        self.assertEqual(r["ingredients"][0], {"name": "Sheepskin", "qty": 2, "ids": [505]})   # repeated ingredients grouped
        self.assertEqual(r["unconfirmed"][0]["field"], "crafts")
        self.assertIn("commented-out", r["unconfirmed"][0]["reason"])

    def test_research_override_with_crystal_note(self):
        r = self.R["Brass Cap"]
        self.assertEqual(r["crafts"], [{"craft": "Goldsmithing", "level": 10}])
        self.assertEqual(r["src"], ["bg-wiki:Goldsmithing"])
        self.assertEqual(r["differs"][0]["field"], "crystal")
        self.assertEqual(r["crystal"], "Fire Crystal")          # the Craft addon's crystal name is kept

    def test_alias_and_level_255(self):
        self.assertEqual((self.R["Greatsword"]["id"], self.R["Greatsword"]["crafts"]), (16590, [{"craft": "Smithing", "level": 30}]))
        r = self.R["Iron Sword"]
        self.assertEqual(r["crafts"], [{"craft": "Smithing", "level": 12}, {"craft": "Alchemy", "level": None}])
        self.assertEqual(r["tab"], "multi")
        self.assertEqual(r["unconfirmed"], [{"field": "level:Alchemy", "reason": "LandSandBoat gives level 255 (unknown)"}])

    def test_ambiguous_name_keeps_every_id(self):
        r = self.R["Fish Stew"]
        self.assertEqual(r["ingredients"][0]["ids"], [4472, 5800])
        self.assertIn("no LandSandBoat recipe", r["unconfirmed"][0]["reason"])

    def test_sphere_goes_to_special(self):
        r = self.R["Liquefaction Sphere"]
        self.assertEqual((r["tab"], r["id"], r["clusterId"]), ("special", 9524, 4108))

    def test_stale_override_is_not_applied(self):
        r = self.R["Odd Widget"]
        self.assertEqual(r["crafts"], [])
        self.assertEqual(self.doc["counts"].get("research:stale"), 1)

    def test_index_entry_upserted(self):
        idx = json.loads((pathlib.Path(self.td.name) / "index.json").read_text(encoding="utf-8"))
        self.assertEqual([d["file"] for d in idx["datasets"]], ["zones.json", "recipes.json"])
        data = (pathlib.Path(self.td.name) / "recipes.json").read_bytes()
        self.assertEqual(idx["datasets"][1]["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual([t["id"] for t in self.doc["tabs"]], ["woodworking", "smithing", "goldsmithing", "clothcraft", "leathercraft",
                                                                "bonecraft", "alchemy", "cooking", "multi", "special"])


class Committed(unittest.TestCase):
    """The committed dataset and overrides file agree with each other and with the rules."""

    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads((SITE / "web" / "ref" / "recipes.json").read_text(encoding="utf-8"))
        cls.ov = json.loads((TOOLS / "recipe_overrides.json").read_text(encoding="utf-8"))
        cls.idx = json.loads((SITE / "web" / "ref" / "index.json").read_text(encoding="utf-8"))

    def test_shape(self):
        recs = self.doc["records"]
        self.assertGreater(len(recs), 4000)
        self.assertEqual(len({r["key"] for r in recs}), len(recs))
        tabs = {t["id"] for t in self.doc["tabs"]}
        self.assertNotIn("all", tabs)
        for r in recs:
            self.assertIn(r["tab"], tabs, r["key"])
            for u in r["unconfirmed"]:
                self.assertTrue(u["reason"].strip(), r["key"])
            if r.get("lsb") and not r["unconfirmed"]:
                self.assertTrue(all(isinstance(c["level"], int) for c in r["crafts"]), r["key"])
            if not r["unconfirmed"]:
                self.assertTrue(r["crafts"] and all(isinstance(c["level"], int) and 0 < c["level"] < 255 for c in r["crafts"]), r["key"])
            self.assertTrue(r["src"] or r["unconfirmed"], r["key"])
        self.assertEqual({r["tab"] for r in recs if BR.SPHERE.match(r["key"])}, {"special"})

    def test_index_matches_file(self):
        e = next(d for d in self.idx["datasets"] if d["file"] == "recipes.json")
        data = (SITE / "web" / "ref" / "recipes.json").read_bytes()
        self.assertEqual(e["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(e["records"], len(self.doc["records"]))

    def test_overrides_credit_every_value(self):
        ids = {s["id"] for s in self.ov["sources"]}
        self.assertIn("landsandboat", self.ov["precedence"])
        for k, v in self.ov["recipes"].items():
            self.assertTrue(v.get("sig"), k)
            for s in v.get("sources", []):
                self.assertIn(s, ids, k)
            for c in v.get("crafts", []):
                if c.get("level") is not None:
                    self.assertTrue(c.get("src"), f"{k}: {c['craft']} has a level without a source")
            for d in v.get("differs", []):
                self.assertIn(d["src"], ids, k)
        used = {s for r in self.doc["records"] for s in r["src"]}
        self.assertTrue(used <= ids | {"landsandboat"}, used - ids)

    def test_dataset_is_current_with_the_overrides(self):
        self.assertEqual(self.doc["counts"].get("research:stale", 0), 0)


if __name__ == "__main__":
    unittest.main()
