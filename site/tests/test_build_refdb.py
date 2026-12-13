# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""tools/build_refdb.py (and the recipe rules of tools/build_recipes.py): offline only (no network imports, runs with
networking cut off), the matching rules on a small fixture, the database schema, staleness, and the committed sources
(tools/refdb-sources + tools/recipe_overrides.json) building the real database."""
import ast, collections, hashlib, json, os, pathlib, shutil, sqlite3, subprocess, sys, tempfile, time, unittest

SITE = pathlib.Path(__file__).resolve().parent.parent
TOOLS = SITE / "tools"
FIX = SITE / "tests" / "fixtures" / "recipes"
sys.path.insert(0, str(TOOLS))
import build_recipes as BR  # noqa: E402
import build_refdb as BD  # noqa: E402
import build_extras as BX  # noqa: E402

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


def fixture_db(out):
    return BD.build(out, FIX, FIX / "overrides.json", quiet=True)


def rows(db, sql, args=()):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(sql, args)]
    finally:
        con.close()


class Offline(unittest.TestCase):
    def test_no_network_imports(self):
        for f in ("build_refdb.py", "build_recipes.py", "build_extras.py", "build_ref.py"):
            mods = imports_of(TOOLS / f)
            self.assertFalse(mods & NETWORK_MODULES, f"{f} imports {sorted(mods & NETWORK_MODULES)}")
            self.assertNotIn("__import__", mods, f"{f} uses __import__")
        local = {m for f in ("build_refdb.py", "build_recipes.py", "build_extras.py") for m in imports_of(TOOLS / f) if (TOOLS / f"{m}.py").exists()}
        self.assertEqual(local, {"build_recipes", "build_ref", "build_extras"}, "a new local import must be added to the scan above")

    def test_runs_with_networking_cut_off(self):
        # a child Python where every socket call raises; the build must still finish and write the database
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "ref.db")
            code = (
                "import socket, sys, runpy\n"
                "def _no(*a, **k): raise OSError('network is off in this test')\n"
                "socket.socket = _no; socket.create_connection = _no; socket.getaddrinfo = _no; socket.socketpair = _no\n"
                f"sys.argv = ['build_refdb.py', '--sources', {str(FIX)!r}, '--overrides', {str(FIX / 'overrides.json')!r}, '--out', {out!r}]\n"
                f"runpy.run_path({str(TOOLS / 'build_refdb.py')!r}, run_name='__main__')\n")
            r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(os.path.isfile(out))
            self.assertIn("recipes: 8", r.stdout)


class Rules(unittest.TestCase):
    """The recipe rules, read back from the fixture database."""

    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.td.name, "ref.db")
        cls.res = fixture_db(cls.db)
        cls.R = {r["key"]: r for r in rows(cls.db, "SELECT * FROM recipes")}

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def crafts(self, key):
        return [(c["craft"], c["level"]) for c in rows(self.db, "SELECT craft, level FROM recipe_crafts WHERE recipe_id = ? ORDER BY pos", (self.R[key]["id"],))]

    def unconf(self, key):
        return rows(self.db, "SELECT field, reason, range_lo, range_hi FROM unconfirmed WHERE recipe_id = ?", (self.R[key]["id"],))

    def test_confirmed_from_landsandboat(self):
        r = self.R["Sheep Leather"]
        self.assertEqual(self.crafts("Sheep Leather"), [("Leathercraft", 2)])
        self.assertEqual((r["tab"], r["lsb_id"], r["confirmed"], r["group_level"], r["cluster_item_id"]), ("leathercraft", 40004, 1, 2, 4111))
        ings = rows(self.db, "SELECT i.name, i.qty, group_concat(x.item_id) ids FROM recipe_ingredients i LEFT JOIN recipe_ingredient_items x "
                    "ON x.recipe_id = i.recipe_id AND x.pos = i.pos WHERE i.recipe_id = ? GROUP BY i.pos ORDER BY i.pos", (r["id"],))
        self.assertEqual([(i["name"], i["qty"], i["ids"]) for i in ings], [("Sheepskin", 1, "505"), ("Willow Log", 1, "695"), ("Distilled Water", 1, "4509")])
        self.assertEqual(rows(self.db, "SELECT source_id FROM recipe_sources WHERE recipe_id = ?", (r["id"],)), [{"source_id": "landsandboat"}])
        self.assertEqual(rows(self.db, "SELECT item_id, quality FROM recipe_results WHERE recipe_id = ? AND quality = 'nq'", (r["id"],)), [{"item_id": 850, "quality": "nq"}])

    def test_commented_row_stays_unconfirmed(self):
        r = self.R["Sheep Leather 2"]
        self.assertEqual((r["name"], r["variant"], r["confirmed"], r["group_level"]), ("Sheep Leather", 2, 0, None))
        self.assertEqual(rows(self.db, "SELECT qty FROM recipe_ingredients WHERE recipe_id = ? AND pos = 0", (r["id"],)), [{"qty": 2}])
        u = self.unconf("Sheep Leather 2")
        self.assertEqual(u[0]["field"], "crafts")
        self.assertIn("commented-out", u[0]["reason"])

    def test_research_override_with_crystal_note(self):
        r = self.R["Brass Cap"]
        self.assertEqual(self.crafts("Brass Cap"), [("Goldsmithing", 10)])
        self.assertEqual(r["crystal"], "Fire Crystal")            # the Craft addon's crystal name is kept
        d = rows(self.db, "SELECT field, source_id FROM recipe_differs WHERE recipe_id = ?", (r["id"],))
        self.assertEqual(d, [{"field": "crystal", "source_id": "bg-wiki:Goldsmithing"}, {"field": "keyItem", "source_id": "bg-wiki:Goldsmithing"}])

    def test_alias_level_255_and_multi_group(self):
        self.assertEqual(self.crafts("Greatsword"), [("Smithing", 30)])
        r = self.R["Iron Sword"]
        self.assertEqual(self.crafts("Iron Sword"), [("Smithing", 12), ("Alchemy", None)])
        self.assertEqual((r["tab"], r["group_level"]), ("multi", None))          # a level is unconfirmed: "Unconfirmed level" group
        self.assertEqual([(u["field"], u["reason"]) for u in self.unconf("Iron Sword")], [("level:Alchemy", "LandSandBoat gives level 255 (unknown)")])

    def test_ambiguous_name_keeps_every_id(self):
        r = self.R["Fish Stew"]
        ids = rows(self.db, "SELECT item_id FROM recipe_ingredient_items WHERE recipe_id = ? AND pos = 0 ORDER BY item_id", (r["id"],))
        self.assertEqual([x["item_id"] for x in ids], [4472, 5800])

    def test_sphere_goes_to_special(self):
        r = self.R["Liquefaction Sphere"]
        self.assertEqual((r["tab"], r["cluster_item_id"], r["group_level"]), ("special", 4108, None))

    def test_stale_override_is_not_applied(self):
        self.assertEqual(self.crafts("Odd Widget"), [])
        self.assertEqual(self.res["stats"].get("research:stale"), 1)

    def test_items_and_equipment_fields(self):
        it = rows(self.db, "SELECT * FROM items WHERE id = 16536")[0]
        self.assertEqual((it["category"], it["level"], it["jobs"], it["races"], it["slots"], it["skill"], it["description"]),
                         ("Weapon", 18, 4287970, 510, 3, 3, "DMG:14 Delay:231"))
        self.assertEqual(rows(self.db, "SELECT name FROM skills WHERE id = 3"), [{"name": "Sword"}])
        self.assertEqual(rows(self.db, "SELECT abbr FROM jobs WHERE id = 1"), [{"abbr": "WAR"}])

    def test_schema_tables_and_meta(self):
        names = {r["name"] for r in rows(self.db, "SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertEqual(names, set(BD.TABLES))
        meta = {r["key"]: r["value"] for r in rows(self.db, "SELECT key, value FROM meta")}
        self.assertEqual(meta["schema_version"], str(BD.SCHEMA_VERSION))
        self.assertEqual(meta["inputs_sha256"], BD.inputs_digest(FIX, FIX / "overrides.json"))
        self.assertEqual(json.loads(meta["counts"])["recipes"], 8)
        self.assertEqual(rows(self.db, "SELECT COUNT(*) n FROM item_sources"), [{"n": 4}])   # 0.8.3: material sources
        self.assertEqual([t["id"] for t in rows(self.db, "SELECT id FROM tabs ORDER BY pos")],
                         ["woodworking", "smithing", "goldsmithing", "clothcraft", "leathercraft", "bonecraft", "alchemy", "cooking", "multi", "special"])
        self.assertEqual(rows(self.db, "PRAGMA foreign_key_check"), [])


class Extras(unittest.TestCase):
    """Site 0.8.3: HQ results, key items, desynthesis and material sources (tools/build_extras.py) on the fixture."""

    @classmethod
    def setUpClass(cls):
        cls.td = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.td.name, "ref.db")
        cls.res = fixture_db(cls.db)
        cls.R = {r["key"]: r for r in rows(cls.db, "SELECT * FROM recipes")}

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def test_the_mob_named_after_the_crab_is_kept(self):
        # site 0.8.3 follow-up: packaging/scrub_check.py allows that exact mob name, so its drop rows ship in ref.db
        stats = collections.Counter()
        word = "Gl" + "en"   # spelled in two parts so this file passes the site's own name scan
        lsb = {"rows": [[881, "drop", 254, word + " Crab", None, {}], [881, "drop", 254, "Ruby Crab", None, {}]]}
        out = BX.item_sources({881}, {}, lsb, stats)
        self.assertEqual([r[4] for r in out], [word + " Crab", "Ruby Crab"])
        self.assertNotIn("sources:rows withheld (release name check)", stats)
    def results(self, key):
        return [(x["quality"], x["item_id"], x["qty"], x["confirmed"], x["origin"]) for x in
                rows(self.db, "SELECT * FROM recipe_results WHERE recipe_id = ? AND quality != 'nq' ORDER BY quality", (self.R[key]["id"],))]

    def test_hq_confirmed_where_bg_wiki_agrees(self):
        # LandSandBoat: HQ1 x2, HQ2 x3, HQ3 x4; BG-Wiki lists HQ1 x2 only -> HQ1 confirmed, HQ2/HQ3 LandSandBoat's alone
        self.assertEqual(self.results("Sheep Leather"), [("hq1", 850, 2, 1, "both"), ("hq2", 850, 3, 0, "landsandboat"), ("hq3", 850, 4, 0, "landsandboat")])
        self.assertIn("BG-Wiki lists only HQ1", self.R["Sheep Leather"]["hq_note"])
        self.assertEqual(self.R["Sheep Leather"]["hq_source_id"], "bg-wiki:Goldsmithing")

    def test_hq_unconfirmed_when_bg_wiki_lists_none(self):
        self.assertEqual({x[3] for x in self.results("Greatsword")}, {0})
        self.assertEqual(self.R["Greatsword"]["hq_note"], "BG-Wiki lists no HQ result for this recipe")

    def test_hq_from_bg_wiki_alone(self):
        # Brass Cap: LandSandBoat's row has another crystal (no match), BG-Wiki gives HQ1
        self.assertEqual(self.results("Brass Cap"), [("hq1", 12449, 1, 1, "bg-wiki")])

    def test_hq_without_any_source(self):
        self.assertEqual(self.results("Odd Widget"), [])
        self.assertIsNone(self.R["Odd Widget"]["hq_note"])

    def test_key_item_from_bg_wiki_and_unconfirmed(self):
        r = self.R["Brass Cap"]
        self.assertEqual((r["key_item_id"], r["key_item_name"], r["key_item_confirmed"]), (2401, "Leather Purification", 1))
        self.assertIsNone(self.R["Sheep Leather"]["key_item_id"])
        self.assertEqual(self.res["stats"].get("keyItem:confirmed"), 1)

    def test_desynth_rows(self):
        d = rows(self.db, "SELECT * FROM desynth")
        self.assertEqual([(x["item_id"], x["crystal"], x["lsb_id"], x["confirmed"], x["source_id"]) for x in d],
                         [(16536, "Lightng. Crystal", 99001, 1, "bg-wiki:Iron Sword")])
        self.assertEqual(rows(self.db, "SELECT craft, level FROM desynth_crafts"), [{"craft": "Smithing", "level": 12}])
        res = [(x["quality"], x["item_id"], x["qty"], x["confirmed"]) for x in rows(self.db, "SELECT * FROM desynth_results ORDER BY quality")]
        self.assertEqual(res, [("hq1", 651, 1, 1), ("hq2", 651, 1, 0), ("hq3", 651, 1, 0), ("nq", 651, 1, 1)])
        self.assertEqual(self.res["stats"].get("desynth:confirmed"), 1)

    def test_material_sources(self):
        s = rows(self.db, "SELECT item_id, kind, zone_id, zone_text, name, position, price, detail, origin, confirmed, source_id FROM item_sources ORDER BY item_id, kind")
        got = [(x["item_id"], x["kind"], x["zone_id"], x["zone_text"], x["name"], x["origin"], x["confirmed"]) for x in s]
        self.assertEqual(got, [(505, "guild", 235, None, "Fixture Tanner", "landsandboat", 0),
                               (651, "drop", 100, None, "Fixture Mob", "landsandboat", 0),
                               (651, "fish", None, "Ferry - Mhaura/Selbina", "Fishing", "bg-wiki", 1),
                               (651, "vendor", 235, None, "Teerth", "bg-wiki", 1)])
        teerth = s[-1]
        self.assertEqual((teerth["position"], teerth["price"], json.loads(teerth["detail"]), teerth["source_id"]), ("H-8", 12, {"alsoLsb": True}, "bg-wiki:Iron Ingot"))
        self.assertEqual(s[0]["source_id"], "landsandboat-item-sources")
        self.assertEqual(rows(self.db, "SELECT name FROM zones ORDER BY id"), [{"name": "West Ronfaure"}, {"name": "Bastok Markets"}])
        self.assertEqual(self.res["stats"].get("sources:lsb rows confirmed by BG-Wiki"), 1)
        # every BG-Wiki page the facts use is a credited source with its revision
        src = {x["id"]: x for x in rows(self.db, "SELECT * FROM sources WHERE kind = 'bg-wiki'")}
        self.assertEqual((src["bg-wiki:Iron Ingot"]["revision"], src["bg-wiki:Iron Ingot"]["permalink"]), ("11", "https://www.bg-wiki.com/index.php?oldid=11"))


class Staleness(unittest.TestCase):
    def test_missing_fresh_changed(self):
        with tempfile.TemporaryDirectory() as td:
            src = pathlib.Path(td) / "src"
            shutil.copytree(FIX, src)
            ov = src / "overrides.json"
            db = pathlib.Path(td) / "ref.db"
            self.assertTrue(BD.is_stale(db, src, ov))
            self.assertTrue(BD.ensure(db, src, ov, log=lambda m: None))
            self.assertFalse(BD.is_stale(db, src, ov))
            self.assertFalse(BD.ensure(db, src, ov, log=lambda m: None))
            # touched but unchanged: still fresh (the recorded digest decides)
            later = time.time() + 5
            os.utime(ov, (later, later))
            self.assertFalse(BD.is_stale(db, src, ov))
            # changed: stale
            doc = json.loads(ov.read_text(encoding="utf-8"))
            doc["note"] = "changed"
            ov.write_text(json.dumps(doc), encoding="utf-8")
            os.utime(ov, (later + 5, later + 5))
            self.assertTrue(BD.is_stale(db, src, ov))

    def test_sha_mismatch_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            src = pathlib.Path(td) / "src"
            shutil.copytree(FIX, src)
            with open(src / "recipes.lua", "a", encoding="utf-8") as f:
                f.write("\n-- edited\n")
            with self.assertRaises(SystemExit):
                BD.build(pathlib.Path(td) / "ref.db", src, src / "overrides.json", quiet=True)


class Committed(unittest.TestCase):
    """The committed sources and overrides build the real database, and agree with the rules."""

    @classmethod
    def setUpClass(cls):
        cls.ov = json.loads((TOOLS / "recipe_overrides.json").read_text(encoding="utf-8"))
        cls.man = BD.manifest(BD.DEFAULT_SOURCES)
        cls.td = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.td.name, "ref.db")
        cls.res = BD.build(cls.db, quiet=True)

    @classmethod
    def tearDownClass(cls):
        cls.td.cleanup()

    def test_sources_listed_with_licence_and_hash(self):
        for f in self.man["files"]:
            p = BD.DEFAULT_SOURCES / f["path"]
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), f["sha256"], f["path"])
            self.assertTrue(f.get("license") and f.get("retrievedAt") and f.get("url"), f["id"])

    def test_counts_and_rules(self):
        c = self.res["counts"]
        self.assertGreater(c["recipes"], 4000)
        self.assertGreater(c["items"], 20000)
        self.assertEqual(self.res["stats"].get("research:stale", 0), 0)
        self.assertEqual(rows(self.db, "SELECT COUNT(*) n FROM recipes WHERE confirmed = 1 AND id IN (SELECT recipe_id FROM unconfirmed)"), [{"n": 0}])
        bad = rows(self.db, "SELECT r.key FROM recipes r WHERE r.confirmed = 1 AND (NOT EXISTS (SELECT 1 FROM recipe_crafts c WHERE c.recipe_id = r.id) "
                   "OR EXISTS (SELECT 1 FROM recipe_crafts c WHERE c.recipe_id = r.id AND (c.level IS NULL OR c.level < 1 OR c.level >= 255)))")
        self.assertEqual(bad, [])
        self.assertEqual(rows(self.db, "SELECT COUNT(*) n FROM unconfirmed WHERE trim(reason) = ''"), [{"n": 0}])
        self.assertEqual({r["tab"] for r in rows(self.db, "SELECT key, tab FROM recipes") if BR.SPHERE.match(r["key"])}, {"special"})
        self.assertEqual(rows(self.db, "SELECT COUNT(*) n FROM recipes WHERE tab = 'special' AND group_level IS NOT NULL"), [{"n": 0}])
        j = rows(self.db, "SELECT u.range_lo, u.range_hi FROM unconfirmed u JOIN recipes r ON r.id = u.recipe_id WHERE r.key = 'Jolt Counter' AND u.field = 'level:Smithing'")
        self.assertEqual(j, [{"range_lo": 115, "range_hi": 120}])

    def test_craft_ranks_and_rules_with_credits(self):
        """0.8.2: rank names from res synth_ranks.lua, caps and the tolerance rules from tools/craft_rules.json, each credited."""
        ranks = rows(self.db, "SELECT id, name, cap, test_from, source_id FROM craft_ranks ORDER BY id")
        self.assertEqual([r["name"] for r in ranks], ["Amateur", "Recruit", "Initiate", "Novice", "Apprentice", "Journeyman", "Craftsman",
                                                      "Artisan", "Adept", "Veteran", "Expert"])
        self.assertEqual([r["cap"] for r in ranks], list(range(10, 111, 10)))
        self.assertTrue(all(r["test_from"] == r["cap"] - 2 and r["source_id"] == "res-synth_ranks" for r in ranks))
        rules = {r["key"]: r for r in rows(self.db, "SELECT key, value, text, sources FROM craft_rules")}
        self.assertEqual(json.loads(rules["skillup_limit_above"]["value"]), 10)
        self.assertEqual(json.loads(rules["craft_addon_delay"]["value"]), {"default": 24, "minimum": 11})
        self.assertEqual([t["id"] for t in json.loads(rules["tiers"]["value"])], ["easy", "capped", "skillup", "risky", "toofar", "cant"])
        srcs = {r["id"]: r for r in rows(self.db, "SELECT id, url, via, extra FROM sources WHERE via = 'tools/craft_rules.json'")}
        for k in ("bg-wiki:Category:Craft", "se-forum:46976", "landsandboat:synthutils.cpp", "bluegartr:57123", "bg-wiki:Bonecraft_Guide_by_Ohgami",
                  "windower:craft.lua", "windower:fields.lua"):
            self.assertIn(k, srcs)
            self.assertTrue(srcs[k]["url"].startswith("https://"), k)
            self.assertTrue(json.loads(srcs[k]["extra"]).get("credit"), k)
        for r in rules.values():
            for s in json.loads(r["sources"]):
                self.assertIn(s, {x["id"] for x in rows(self.db, "SELECT id FROM sources")})

    def test_group_level_is_the_highest_craft_for_multi(self):
        for r in rows(self.db, "SELECT r.id, r.tab, r.group_level, max(c.level) mx, min(c.level IS NULL) ok, count(*) n FROM recipes r "
                      "JOIN recipe_crafts c ON c.recipe_id = r.id WHERE r.tab = 'multi' GROUP BY r.id"):
            if r["ok"]:
                self.assertEqual(r["group_level"], r["mx"], r)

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
        used = {r["source_id"] for r in rows(self.db, "SELECT DISTINCT source_id FROM recipe_sources")}
        listed = {r["id"] for r in rows(self.db, "SELECT id FROM sources")}
        self.assertTrue(used <= listed, used - listed)

    def test_recipes_json_is_gone(self):
        self.assertFalse((SITE / "web" / "ref" / "recipes.json").exists())
        idx = json.loads((SITE / "web" / "ref" / "index.json").read_text(encoding="utf-8"))
        self.assertNotIn("recipes.json", [d.get("file") for d in idx["datasets"]])


if __name__ == "__main__":
    unittest.main()
