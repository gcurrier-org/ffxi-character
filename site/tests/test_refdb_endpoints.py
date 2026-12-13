# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""The read-only recipe and item endpoints of server.py (backed by server/refdb.py and a ref.db built from the
small fixture in tests/fixtures/recipes): list, search, detail, items, error codes, parameterised queries, the file
opened read-only, and the 503 when the database is missing."""
import hashlib, http.client, json, os, shutil, sqlite3, sys, tempfile, threading, unittest, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SITE, "server"))
sys.path.insert(0, os.path.join(SITE, "tools"))
import server  # noqa: E402
import refdb  # noqa: E402
import build_refdb  # noqa: E402

FIX = os.path.join(SITE, "tests", "fixtures", "recipes")


def start(root, extra=None):
    cfg_path = os.path.join(root, "site", "server-config.json")
    conf = {"host": "127.0.0.1", "port": 0, "dataRoot": "..", "webRoot": "web"}
    conf.update(extra or {})
    with open(cfg_path, "w") as f:
        json.dump(conf, f)
    cfg = server.load_config(cfg_path)
    srv = server.make_server(cfg)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if not srv.wait_ready(timeout=8):
        raise RuntimeError("test server did not start")
    return cfg, srv


def make_root(tmp, with_db=True):
    root = os.path.join(tmp, "FFXI-Character")
    web = os.path.join(root, "site", "web")
    shutil.copytree(os.path.join(SITE, "web"), web, ignore=shutil.ignore_patterns("ref.db", ".ref-*.db.part"))
    shutil.copy(os.path.join(SITE, "tests", "fixtures", "data", "characters.json"), root)
    db = os.path.join(web, "ref", "ref.db")
    if with_db:
        build_refdb.build(db, FIX, os.path.join(FIX, "overrides.json"), quiet=True)
    return root, db


class Endpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ffxisite-refdb-")
        root, cls.db = make_root(cls.tmp)
        cls.sha = hashlib.sha256(open(cls.db, "rb").read()).hexdigest()
        cls.cfg, cls.srv = start(root)
        cls.port = cls.srv.port

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def req(self, path, method="GET", headers=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        h.update(headers or {})
        c.request(method, path, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def get(self, path, status=200):
        r, data = self.req(path)
        self.assertEqual(r.status, status, data[:300])
        return json.loads(data) if data else None

    def test_list(self):
        r, data = self.req("/api/recipes")
        self.assertEqual(r.status, 200)
        d = json.loads(data)
        self.assertEqual(d["schema"], "ffxi-recipes-list/1")
        self.assertEqual(len(d["records"]), 8)
        self.assertEqual(len(d["tabs"]), 10)
        self.assertEqual(d["clusterSize"], 12)
        by = {x["key"]: x for x in d["records"]}
        self.assertEqual(by["Sheep Leather"]["groupLevel"], 2)
        self.assertIsNone(by["Iron Sword"]["groupLevel"])
        self.assertEqual(by["Fish Stew"]["ingredients"][0]["ids"], [4472, 5800])
        self.assertTrue(by["Sheep Leather 2"]["unconfirmed"])
        # 0.8.2: rank caps and the tolerance rules with their credits
        self.assertEqual([(x["name"], x["cap"], x["testFrom"]) for x in d["ranks"]][:2], [("Amateur", 10, 8), ("Recruit", 20, 18)])
        self.assertEqual(len(d["ranks"]), 11)
        self.assertEqual(d["rules"]["skillup_limit_above"]["value"], 10)
        self.assertIn("se-forum:46976", d["rules"]["skillup_limit_above"]["src"])
        ids = {x["id"] for x in d["ruleSources"]}
        self.assertTrue({"bg-wiki:Category:Craft", "se-forum:46976", "landsandboat:synthutils.cpp", "windower:craft.lua"} <= ids)
        self.assertTrue(all(x["url"].startswith("https://") and x.get("title") for x in d["ruleSources"]))
        etag = r.getheader("ETag")
        self.assertTrue(etag)
        r2, body2 = self.req("/api/recipes", headers={"If-None-Match": etag})
        self.assertEqual((r2.status, body2), (304, b""))

    def test_search(self):
        d = self.get("/api/recipes/search?q=crayfish")
        self.assertEqual([x["key"] for x in d["results"]], ["Fish Stew"])
        self.assertIn("Crayfish", json.dumps(d["results"][0]["where"]))
        self.assertEqual(self.get("/api/recipes/search?q=SHEEP")["total"], 2)          # case-insensitive
        self.assertEqual(self.get("/api/recipes/search?q=" + urllib.parse.quote("fire crystal"))["total"] >= 1, True)
        self.get("/api/recipes/search?q=" + "a" * 101, 400)

    def test_parameterised(self):
        for q in ("' OR 1=1 --", "%", "_", "\") UNION SELECT name FROM sqlite_master --", "x'; DROP TABLE recipes; --"):
            d = self.get("/api/recipes/search?q=" + urllib.parse.quote(q))
            self.assertEqual(d["total"], 0, q)
            self.get("/api/recipes/detail?key=" + urllib.parse.quote(q), 404)
            self.get("/api/items?name=" + urllib.parse.quote(q), 404)
        self.assertEqual(len(self.get("/api/recipes")["records"]), 8)

    def test_detail_equipment(self):
        d = self.get("/api/recipes/detail?key=" + urllib.parse.quote("Iron Sword"))
        self.assertEqual(d["key"], "Iron Sword")
        self.assertEqual([(u["field"], u["reason"]) for u in d["unconfirmed"]], [("level:Alchemy", "LandSandBoat gives level 255 (unknown)")])
        it = d["results"][0]
        self.assertTrue(it["equipment"])
        self.assertEqual((it["level"], it["damage"], it["delay"], it["skill"], it["description"]), (18, 14, 231, "Sword", "DMG:14 Delay:231"))
        self.assertEqual(it["slots"], ["Main", "Sub"])
        self.assertTrue(it["allRaces"])
        self.assertIn("WAR", it["jobs"])
        self.assertNotIn("WHM", it["jobs"])
        cap = self.get("/api/recipes/detail?key=" + urllib.parse.quote("Brass Cap"))
        self.assertEqual(cap["results"][0]["slots"], ["Head"])
        self.assertEqual(cap["results"][0]["description"], "DEF:5")
        self.assertEqual([x["field"] for x in cap["differs"]], ["crystal", "keyItem"])
        self.assertTrue(cap["sources"])
        food = self.get("/api/recipes/detail?key=" + urllib.parse.quote("Fish Stew"))
        self.assertFalse(food["results"][0].get("equipment"))

    def test_hq_key_item_desynth(self):
        """0.8.3: HQ results with item data and confirmation, the key item check, desynthesis and the list's flags."""
        d = self.get("/api/recipes/detail?key=" + urllib.parse.quote("Sheep Leather"))
        self.assertEqual([(h["quality"], h["item"]["id"], h["qty"], h["confirmed"]) for h in d["hq"]],
                         [("hq1", 850, 2, True), ("hq2", 850, 3, False), ("hq3", 850, 4, False)])
        self.assertIn("BG-Wiki lists only HQ1", d["hqNote"])
        self.assertEqual(d["hqSrc"], "bg-wiki:Goldsmithing")
        cap = self.get("/api/recipes/detail?key=" + urllib.parse.quote("Brass Cap"))
        self.assertEqual(cap["keyItem"], {"id": 2401, "name": "Leather Purification", "confirmed": True})
        self.assertEqual(cap["hq"][0]["item"]["slots"], ["Head"])          # an HQ item's equipment stats, as for NQ
        sw = self.get("/api/recipes/detail?key=" + urllib.parse.quote("Iron Sword"))
        self.assertEqual(len(sw["desynth"]), 1)
        ds = sw["desynth"][0]
        self.assertEqual((ds["item"], ds["crystal"], ds["confirmed"], ds["crafts"]), (16536, "Lightng. Crystal", True, [{"craft": "Smithing", "level": 12}]))
        self.assertEqual([(x["quality"], x["name"], x["confirmed"]) for x in ds["results"]],
                         [("nq", "Iron Ingot", True), ("hq1", "Iron Ingot", True), ("hq2", "Iron Ingot", False), ("hq3", "Iron Ingot", False)])
        self.assertIn("bg-wiki:Iron Sword", [x["id"] for x in sw["sources"]])
        by = {x["key"]: x for x in self.get("/api/recipes")["records"]}
        self.assertTrue(by["Iron Sword"].get("desynth"))
        self.assertFalse(by["Sheep Leather"].get("desynth"))
        self.assertEqual(by["Brass Cap"]["keyItem"]["confirmed"], True)

    def test_material_sources(self):
        d = self.get("/api/recipes/sources?ids=651,505,16536")
        iron = d["items"]["651"]
        self.assertEqual(iron["name"], "Iron Ingot")
        kinds = [(x["kind"], x["origin"], x["confirmed"]) for x in iron["sources"]]
        # by kind, confirmed first: desynthesis of the Iron Sword gives NQ and HQ1 (confirmed), HQ2 and HQ3 (LandSandBoat only)
        self.assertEqual(kinds, [("vendor", "bg-wiki", True), ("fish", "bg-wiki", True), ("drop", "landsandboat", False), ("desynth", "bg-wiki", True),
                                 ("desynth", "bg-wiki", True), ("desynth", "landsandboat", False), ("desynth", "landsandboat", False)])
        v = iron["sources"][0]
        self.assertEqual((v["zone"], v["name"], v["position"], v["price"], v["alsoLsb"]), ("Bastok Markets", "Teerth", "H-8", 12, True))
        self.assertEqual(iron["sources"][1]["zone"], "Ferry - Mhaura/Selbina")        # not a res zone: BG-Wiki's text
        drop = [x for x in iron["sources"] if x["kind"] == "drop"][0]
        self.assertEqual((drop["zone"], drop["level"], drop["permille"]), ("West Ronfaure", [3, 5], 50))
        self.assertTrue(all(x["name"] == "Iron Sword" for x in iron["sources"] if x["kind"] == "desynth"))
        self.assertEqual(d["items"]["505"]["sources"][0]["buyMax"], 160)
        self.assertEqual(d["items"]["16536"]["sources"], [])
        self.assertIn("bg-wiki:Iron Ingot", {x["id"] for x in d["sources"]})
        for bad in ("", "abc", "1,,x", ",".join(["1"] * 201), "12345678"):
            self.get("/api/recipes/sources?ids=" + bad, 400)

    def test_detail_errors(self):
        self.get("/api/recipes/detail", 400)
        self.get("/api/recipes/detail?key=Nope", 404)
        self.get("/api/recipes/detail?key=" + "a" * 121, 400)

    def test_items(self):
        self.assertEqual(self.get("/api/items/16536")["name"], "Iron Sword")
        self.assertEqual(self.get("/api/items?name=iron%20sword")["id"], 16536)
        self.get("/api/items/99999", 404)
        self.get("/api/items/abc", 404)
        self.get("/api/items/123456789", 404)
        self.get("/api/items", 400)

    def test_info_and_db_not_served(self):
        d = self.get("/api/refdb")
        self.assertEqual(d["counts"]["recipes"], 8)
        r, _ = self.req("/ref/ref.db")
        self.assertEqual(r.status, 404)

    def test_read_only(self):
        r, _ = self.req("/api/recipes", method="POST", headers={"X-FFXI-Site": "1", "Content-Length": "0"})
        self.assertIn(r.status, (403, 404, 405))
        r, _ = self.req("/api/recipes", host="evil.example")
        self.assertEqual(r.status, 403)
        con = refdb.connect(self.db)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                con.execute("CREATE TABLE x (a)")
        finally:
            con.close()
        self.get("/api/recipes/detail?key=Greatsword")
        self.assertEqual(hashlib.sha256(open(self.db, "rb").read()).hexdigest(), self.sha)
        self.assertFalse(os.path.exists(self.db + "-journal") or os.path.exists(self.db + "-wal"))


class Missing(unittest.TestCase):
    def test_503_and_frozen_never_builds(self):
        tmp = tempfile.mkdtemp(prefix="ffxisite-refdb-")
        try:
            root, db = make_root(tmp, with_db=False)
            cfg, srv = start(root)
            try:
                for p in ("/api/recipes", "/api/recipes/search?q=a", "/api/recipes/detail?key=a", "/api/items/1"):
                    c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
                    c.request("GET", p, headers={"Host": f"127.0.0.1:{srv.port}"})
                    r = c.getresponse()
                    body = r.read()
                    c.close()
                    self.assertEqual(r.status, 503, p)
                    self.assertIn(b"recipe database missing", body)
            finally:
                srv.shutdown()
                srv.server_close()
            msgs = []
            old = server.FROZEN
            server.FROZEN = True
            try:
                self.assertFalse(server.ensure_refdb(cfg, log=msgs.append))
            finally:
                server.FROZEN = old
            self.assertFalse(os.path.exists(db))
            self.assertIn("missing", " ".join(msgs))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
