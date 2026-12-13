#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Build the site's reference database (web/ref/ref.db, SQLite) from local files only.

Makes NO network calls (tests/test_build_refdb.py checks the imports and runs it with sockets disabled). Inputs:
  * tools/refdb-sources/            verbatim copies of the inputs, listed with sha256, date and licence in sources.json:
      craft/recipes.lua             the Windower Craft addon's recipe list (names, crystals, ingredients)
      res/items.lua, item_descriptions.lua, key_items.lua, jobs.lua, races.lua, slots.lua, skills.lua, synth_ranks.lua   Windower res
      landsandboat/synth_recipes.sql  LandSandBoat snapshot (craft and skill level)
  * tools/recipe_overrides.json     curated aliases and the one-time online check done during development, with sources
  * tools/craft_rules.json          curated crafting rules (tolerance tiers, success and HQ estimates, rank caps) with sources

The recipe rules are those of tools/build_recipes.py (the module that assembles the recipe records). ref.db is a build
output: git keeps the sources and this script, not the database. The release (packaging/make_release.py) builds it into
the zip; a developer run of server.py builds it when it is missing or older than its inputs (see is_stale()).

    python tools/build_refdb.py                       # writes web/ref/ref.db
    python tools/build_refdb.py --if-stale            # only when missing or out of date
"""
import argparse, collections, hashlib, json, os, pathlib, sqlite3, sys, tempfile, time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_recipes as BR  # noqa: E402
import build_extras as BX  # noqa: E402
from build_ref import parse_lua_table_file  # noqa: E402

SCHEMA_VERSION = 3
GEN = "tools/build_refdb.py"
DEFAULT_SOURCES = HERE / "refdb-sources"
DEFAULT_OVERRIDES = HERE / "recipe_overrides.json"
DEFAULT_RULES = HERE / "craft_rules.json"
DEFAULT_FACTS = HERE / "bgwiki_facts.json"
DEFAULT_OUT = HERE.parent / "web" / "ref" / "ref.db"
# files whose change makes ref.db stale besides the inputs: the build code itself
BUILD_CODE = [HERE / "build_refdb.py", HERE / "build_recipes.py", HERE / "build_extras.py", HERE / "build_ref.py"]
EQUIPMENT = ("Weapon", "Armor")

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- every input and every page the curated check used: what it is, where it came from, its licence or credit
CREATE TABLE sources (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, ref TEXT, url TEXT, revision TEXT, permalink TEXT, retrieved TEXT,
  license TEXT, sha256 TEXT, via TEXT, extra TEXT);
CREATE TABLE tabs (id TEXT PRIMARY KEY, name TEXT NOT NULL, pos INTEGER NOT NULL);
CREATE TABLE jobs (id INTEGER PRIMARY KEY, name TEXT NOT NULL, abbr TEXT);
CREATE TABLE races (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE slots (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE skills (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
-- res items (all of them, so any ingredient or result can be looked up) with the English description text
CREATE TABLE items (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_long TEXT, category TEXT, type INTEGER, flags INTEGER, stack INTEGER,
  level INTEGER, item_level INTEGER, superior_level INTEGER, jobs INTEGER, races INTEGER, slots INTEGER, skill INTEGER,
  damage INTEGER, delay INTEGER, shield_size INTEGER, description TEXT, source_id TEXT NOT NULL);
CREATE INDEX items_name ON items (name COLLATE NOCASE);
-- one row per recipe. kind is 'synth' (a later 'desynth' fits here). group_level: the level the list groups by
-- (the tab craft's level; the highest craft level for Multi-Discipline), NULL when unconfirmed or for Special.
CREATE TABLE recipes (
  id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, name TEXT NOT NULL, variant INTEGER, kind TEXT NOT NULL DEFAULT 'synth',
  tab TEXT NOT NULL REFERENCES tabs(id), tab_from TEXT, crystal TEXT NOT NULL, cluster_item_id INTEGER, yield INTEGER,
  key_item_id INTEGER, key_item_name TEXT, note TEXT, lsb_id INTEGER, group_level INTEGER, confirmed INTEGER NOT NULL,
  key_item_confirmed INTEGER, key_item_note TEXT, hq_note TEXT, hq_source_id TEXT);
CREATE INDEX recipes_tab ON recipes (tab, group_level);
-- results by quality: 'nq', then the HQ results 'hq1'..'hq3' ('hq' when the source gives no tier). Several 'nq' rows are
-- candidate ids for a name res does not settle. confirmed 0: LandSandBoat alone gives it (origin: both, bg-wiki, landsandboat).
CREATE TABLE recipe_results (recipe_id INTEGER NOT NULL REFERENCES recipes(id), quality TEXT NOT NULL DEFAULT 'nq',
  item_id INTEGER NOT NULL, qty INTEGER NOT NULL DEFAULT 1, confirmed INTEGER NOT NULL DEFAULT 1, origin TEXT,
  PRIMARY KEY (recipe_id, quality, item_id));
CREATE INDEX recipe_results_item ON recipe_results (item_id);
CREATE TABLE recipe_crystal_items (recipe_id INTEGER NOT NULL REFERENCES recipes(id), item_id INTEGER NOT NULL,
  PRIMARY KEY (recipe_id, item_id));
CREATE TABLE recipe_ingredients (recipe_id INTEGER NOT NULL REFERENCES recipes(id), pos INTEGER NOT NULL, name TEXT NOT NULL,
  qty INTEGER NOT NULL, PRIMARY KEY (recipe_id, pos));
CREATE TABLE recipe_ingredient_items (recipe_id INTEGER NOT NULL, pos INTEGER NOT NULL, item_id INTEGER NOT NULL,
  PRIMARY KEY (recipe_id, pos, item_id), FOREIGN KEY (recipe_id, pos) REFERENCES recipe_ingredients(recipe_id, pos));
CREATE INDEX ingredient_items_item ON recipe_ingredient_items (item_id);
CREATE TABLE recipe_crafts (recipe_id INTEGER NOT NULL REFERENCES recipes(id), pos INTEGER NOT NULL, craft TEXT NOT NULL,
  level INTEGER, PRIMARY KEY (recipe_id, pos));
CREATE TABLE recipe_sources (recipe_id INTEGER NOT NULL REFERENCES recipes(id), source_id TEXT NOT NULL REFERENCES sources(id),
  PRIMARY KEY (recipe_id, source_id));
CREATE TABLE unconfirmed (recipe_id INTEGER NOT NULL REFERENCES recipes(id), field TEXT NOT NULL, reason TEXT NOT NULL,
  range_lo INTEGER, range_hi INTEGER);
CREATE TABLE recipe_differs (recipe_id INTEGER NOT NULL REFERENCES recipes(id), field TEXT, text TEXT NOT NULL,
  source_id TEXT REFERENCES sources(id));
CREATE TABLE craft_ranks (id INTEGER PRIMARY KEY, name TEXT NOT NULL, cap INTEGER, test_from INTEGER, source_id TEXT REFERENCES sources(id));
CREATE TABLE craft_rules (key TEXT PRIMARY KEY, value TEXT NOT NULL, text TEXT, sources TEXT NOT NULL);
-- res zones (names for item_sources)
CREATE TABLE zones (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
-- where a recipe material (ingredient or crystal) comes from: NPC vendor, guild shop, gathering (HELM), fishing, monster
-- drop. origin 'bg-wiki' (retail, confirmed) or 'landsandboat' (private-server emulator; confirmed 0). zone_text: the
-- zone as BG-Wiki writes it when res has no such zone (ferries, "Various"). price in gil, detail JSON (rarity, level,
-- hours, notes, ...).
CREATE TABLE item_sources (item_id INTEGER NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('vendor', 'guild', 'gather', 'fish', 'drop')),
  zone_id INTEGER, zone_text TEXT, name TEXT, position TEXT, price INTEGER, detail TEXT, origin TEXT NOT NULL,
  confirmed INTEGER NOT NULL, source_id TEXT REFERENCES sources(id));
CREATE INDEX item_sources_item ON item_sources (item_id);
-- desynthesis: the item taken apart, craft and level, crystal and what it may give (results rows like recipe_results)
CREATE TABLE desynth (id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL, crystal TEXT, lsb_id INTEGER, confirmed INTEGER NOT NULL,
  note TEXT, source_id TEXT REFERENCES sources(id));
CREATE INDEX desynth_item ON desynth (item_id);
CREATE TABLE desynth_crafts (desynth_id INTEGER NOT NULL REFERENCES desynth(id), pos INTEGER NOT NULL, craft TEXT NOT NULL, level INTEGER,
  PRIMARY KEY (desynth_id, pos));
CREATE TABLE desynth_results (desynth_id INTEGER NOT NULL REFERENCES desynth(id), quality TEXT NOT NULL, item_id INTEGER NOT NULL,
  qty INTEGER NOT NULL, confirmed INTEGER NOT NULL, origin TEXT, PRIMARY KEY (desynth_id, quality, item_id));
CREATE INDEX desynth_results_item ON desynth_results (item_id);
"""


# ---------------------------------------------------------------- inputs
def manifest(src_dir):
    return json.loads((pathlib.Path(src_dir) / "sources.json").read_text(encoding="utf-8"))


def input_files(src_dir, overrides):
    src_dir = pathlib.Path(src_dir)
    return [src_dir / f["path"] for f in manifest(src_dir)["files"]] + [src_dir / "sources.json", pathlib.Path(overrides), DEFAULT_RULES,
                                                                         facts_path(src_dir)]


def facts_path(src_dir):
    """tools/bgwiki_facts.json; a test source folder may carry its own bgwiki_facts.json"""
    own = pathlib.Path(src_dir) / "bgwiki_facts.json"
    return own if own.is_file() else DEFAULT_FACTS


def inputs_digest(src_dir, overrides):
    h = hashlib.sha256()
    h.update(f"schema {SCHEMA_VERSION}\n".encode())
    for p in input_files(src_dir, overrides) + BUILD_CODE:
        h.update(p.name.encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def read_meta(db_path):
    try:
        con = sqlite3.connect(pathlib.Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
        try:
            return dict(con.execute("SELECT key, value FROM meta"))
        finally:
            con.close()
    except sqlite3.Error:
        return {}


def is_stale(db_path=DEFAULT_OUT, src_dir=DEFAULT_SOURCES, overrides=DEFAULT_OVERRIDES):
    """True when ref.db is missing, has another schema, or its inputs (or this build code) changed since it was built.
    Quick path: nothing newer than the database -> fresh. Otherwise the recorded input digest decides."""
    db = pathlib.Path(db_path)
    if not db.is_file():
        return True
    files = input_files(src_dir, overrides) + BUILD_CODE
    meta = read_meta(db)
    if meta.get("schema_version") != str(SCHEMA_VERSION):
        return True
    if all(p.stat().st_mtime <= db.stat().st_mtime for p in files):
        return False
    return meta.get("inputs_sha256") != inputs_digest(src_dir, overrides)


def lua(path):
    p = pathlib.Path(path)
    return parse_lua_table_file(p.read_text(encoding="utf-8")) if p.is_file() else {}


# ---------------------------------------------------------------- build
def group_level(rec):
    """The level the list groups a recipe under, or None (unconfirmed level, Special)."""
    if rec["tab"] == "special" or not rec["crafts"] or any(not isinstance(c["level"], int) for c in rec["crafts"]):
        return None
    if rec["tab"] == "multi":
        return max(c["level"] for c in rec["crafts"])
    return rec["crafts"][0]["level"]


def build(out=DEFAULT_OUT, src_dir=DEFAULT_SOURCES, overrides=DEFAULT_OVERRIDES, recipes=None, res=None, lsb=None, quiet=False):
    """Write ref.db (through a temporary file in the same folder, then an atomic replace). Returns a stats dict."""
    src_dir = pathlib.Path(src_dir)
    man = manifest(src_dir)
    paths = {f["id"]: src_dir / f["path"] for f in man["files"]}
    res = pathlib.Path(res) if res else paths["res-items"].parent
    recipes = recipes or paths["craft-recipes"]
    lsb = lsb or paths["landsandboat"]
    for f in man["files"]:
        got = hashlib.sha256(paths[f["id"]].read_bytes()).hexdigest()
        if got != f["sha256"]:
            raise SystemExit(f"{f['path']}: sha256 {got[:12]} does not match sources.json ({f['sha256'][:12]}); update sources.json")

    records, ov, stats, stale, declared, parsed, nlsb = BR.build(str(recipes), str(res), str(lsb), str(overrides))
    if declared and declared != parsed:
        raise SystemExit(f"recipes.lua: parsed {parsed} of {declared} entries")
    items = lua(res / "items.lua")
    descs = lua(res / "item_descriptions.lua")
    # 0.8.3: HQ results, key items, desynthesis and material sources (tools/build_extras.py)
    facts = json.loads(facts_path(src_dir).read_text(encoding="utf-8"))
    element_of = lambda crystal: BR.ELEMENT.get(crystal.replace(" Crystal", ""))
    crystal_name = lambda e: (items.get(4096 + e) or {}).get("en") if e is not None else None
    BX.hq_and_key_items(records, facts, element_of, stats)
    desyn = BX.desynth(BR.load_lsb(str(lsb), desynth=True), facts, items, BR.CRAFTS, crystal_name, stats)
    materials = {i for r in records for g in r["ingredients"] for i in g["ids"]} | {i for r in records for i in r.get("crystalIds") or []}
    lsb_src = paths.get("landsandboat-item-sources")
    lsb_extract = json.loads(lsb_src.read_text(encoding="utf-8")) if lsb_src else {"rows": []}
    srows = BX.item_sources(materials, facts, lsb_extract, stats)

    out = pathlib.Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".ref-", suffix=".db.part", dir=str(out.parent))
    os.close(fd)
    os.remove(tmp)
    con = sqlite3.connect(tmp)
    try:
        con.executescript(SCHEMA)
        cur = con.cursor()
        # sources: the inputs (from sources.json), then the curated check's pages (from the overrides file)
        for f in man["files"]:
            extra = {k: f[k] for k in ("commit", "commitDate", "blob") if k in f}
            cur.execute("INSERT INTO sources (id, kind, ref, url, retrieved, license, sha256, extra) VALUES (?,?,?,?,?,?,?,?)",
                        (f["id"], f["kind"], f["ref"], f.get("url"), f.get("retrievedAt"), f.get("license"), f["sha256"],
                         json.dumps(extra) if extra else None))
        for s in ov.get("sources", []):
            cur.execute("INSERT OR IGNORE INTO sources (id, kind, url, revision, permalink, retrieved, via) VALUES (?,?,?,?,?,?,?)",
                        (s["id"], s.get("kind") or s["id"].split(":")[0], s.get("url"), str(s["revision"]) if s.get("revision") is not None else None,
                         s.get("permalink"), s.get("retrievedAt"), s.get("via")))
        for s in facts.get("sources", []):
            cur.execute("INSERT OR IGNORE INTO sources (id, kind, url, revision, permalink, retrieved, via, extra) VALUES (?,?,?,?,?,?,?,?)",
                        (s["id"], s["kind"], s["url"], str(s["revision"]), s.get("permalink"), s.get("retrievedAt"), s.get("via"),
                         json.dumps({"timestamp": s["timestamp"]}) if s.get("timestamp") else None))
        for t, rev in sorted(facts.get("templates", {}).items()):
            cur.execute("INSERT OR IGNORE INTO sources (id, kind, url, revision, permalink, via) VALUES (?,?,?,?,?,?)",
                        ("bg-wiki:" + t, "bg-wiki", "https://www.bg-wiki.com/ffxi/" + t.replace(" ", "_"), str(rev),
                         f"https://www.bg-wiki.com/index.php?oldid={rev}", "how tools/research/bgwiki_facts.py reads the item pages"))
        rules = json.loads(DEFAULT_RULES.read_text(encoding="utf-8"))
        for s in rules["sources"]:
            extra = {k: s[k] for k in ("title", "credit", "commit", "commitDate") if k in s}
            cur.execute("INSERT OR IGNORE INTO sources (id, kind, url, retrieved, license, sha256, via, extra) VALUES (?,?,?,?,?,?,?,?)",
                        (s["id"], s["kind"], s["url"], s.get("retrievedAt"), s.get("license"), s.get("sha256"), "tools/craft_rules.json",
                         json.dumps(extra)))
        rule_src = {r[0] for r in cur.execute("SELECT id FROM sources")}
        for r in rules["rules"]:
            for x in r["src"]:
                if x not in rule_src:
                    raise SystemExit(f"craft_rules.json: {r['key']}: source {x} is not listed")
            cur.execute("INSERT INTO craft_rules VALUES (?,?,?,?)", (r["key"], json.dumps(r["value"]), r.get("text"), json.dumps(r["src"])))
        caps = next(r["value"] for r in rules["rules"] if r["key"] == "rank_caps")
        before = next(r["value"] for r in rules["rules"] if r["key"] == "rank_test_before_cap")
        if (res / "synth_ranks.lua").is_file():
            for i, v in sorted(lua(res / "synth_ranks.lua").items()):
                if isinstance(v, dict):
                    cap = caps.get(v["en"])
                    cur.execute("INSERT INTO craft_ranks VALUES (?,?,?,?,?)", (i, v["en"], cap, cap - before if cap else None,
                                                                       "res-synth_ranks" if "res-synth_ranks" in rule_src else None))
        cur.executemany("INSERT INTO tabs VALUES (?,?,?)", [(t, n, i) for i, (t, n) in enumerate(BR.TABS)])
        cur.executemany("INSERT INTO jobs VALUES (?,?,?)", [(i, v["en"], v.get("ens")) for i, v in sorted(lua(res / "jobs.lua").items()) if isinstance(v, dict)])
        cur.executemany("INSERT INTO races VALUES (?,?)", [(i, v["en"]) for i, v in sorted(lua(res / "races.lua").items()) if isinstance(v, dict)])
        cur.executemany("INSERT INTO slots VALUES (?,?)", [(i, v["en"]) for i, v in sorted(lua(res / "slots.lua").items()) if isinstance(v, dict)])
        cur.executemany("INSERT INTO skills VALUES (?,?)", [(i, v["en"]) for i, v in sorted(lua(res / "skills.lua").items()) if isinstance(v, dict)])
        rows = []
        for i, v in sorted(items.items()):
            if not isinstance(v, dict) or "en" not in v:
                continue
            d = descs.get(i)
            rows.append((i, v["en"], v.get("enl"), v.get("category"), v.get("type"), v.get("flags"), v.get("stack"), v.get("level"),
                         v.get("item_level"), v.get("superior_level"), v.get("jobs"), v.get("races"), v.get("slots"), v.get("skill"),
                         v.get("damage"), v.get("delay"), v.get("shield_size"), d.get("en") if isinstance(d, dict) else None, "res-items"))
        cur.executemany("INSERT INTO items VALUES (" + ",".join("?" * 19) + ")", rows)

        zones = lua(res / "zones.lua")
        cur.executemany("INSERT INTO zones VALUES (?,?)", [(i, v["en"]) for i, v in sorted(zones.items()) if isinstance(v, dict) and "en" in v])
        known = {r[0] for r in cur.execute("SELECT id FROM sources")}
        for rid, r in enumerate(records, 1):
            ki = r.get("keyItem") or {}
            gl = group_level(r)
            hq_src = sorted(r.get("checked") or [None])[0]
            cur.execute("INSERT INTO recipes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (rid, r["key"], r["name"], r.get("variant"), "synth", r["tab"], r.get("tabFrom"), r["crystal"], r.get("clusterId"),
                         r.get("yield"), ki.get("id"), ki.get("name"), r.get("note"), r.get("lsb"), gl, 0 if r["unconfirmed"] else 1,
                         (1 if ki.get("confirmed") else 0) if ki else None, ki.get("why"), r.get("hqNote"), hq_src))
            for iid in ([r["id"]] if r.get("id") is not None else r.get("ids") or []):
                cur.execute("INSERT INTO recipe_results VALUES (?,?,?,?,?,?)", (rid, "nq", iid, r.get("yield") or 1, 1, None))
            for h in r.get("hq") or []:
                cur.execute("INSERT OR IGNORE INTO recipe_results VALUES (?,?,?,?,?,?)",
                            (rid, h["quality"], h["id"], h["qty"], 1 if h["confirmed"] else 0, h["src"]))
            for iid in r.get("crystalIds") or []:
                cur.execute("INSERT INTO recipe_crystal_items VALUES (?,?)", (rid, iid))
            for pos, ing in enumerate(r["ingredients"]):
                cur.execute("INSERT INTO recipe_ingredients VALUES (?,?,?,?)", (rid, pos, ing["name"], ing["qty"]))
                cur.executemany("INSERT INTO recipe_ingredient_items VALUES (?,?,?)", [(rid, pos, x) for x in ing["ids"]])
            for pos, c in enumerate(r["crafts"]):
                cur.execute("INSERT INTO recipe_crafts VALUES (?,?,?,?)", (rid, pos, c["craft"], c["level"]))
            for s in r["src"]:
                if s not in known:
                    raise SystemExit(f"{r['key']}: source {s} is not listed")
                cur.execute("INSERT INTO recipe_sources VALUES (?,?)", (rid, s))
            for u in r["unconfirmed"]:
                rg = u.get("range") or [None, None]
                cur.execute("INSERT INTO unconfirmed VALUES (?,?,?,?,?)", (rid, u["field"], u["reason"], rg[0], rg[1]))
            for d in r.get("differs") or []:
                cur.execute("INSERT INTO recipe_differs VALUES (?,?,?,?)", (rid, d.get("field"), d["text"], d.get("src")))
        for x in srows:
            cur.execute("INSERT INTO item_sources VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (x[0], x[1], x[2], x[3] if x[2] is None else None, x[4], x[5], x[6], json.dumps(x[7], sort_keys=True) if x[7] else None,
                         x[8], x[9], x[10] if x[10] in known else None))
        for did, d in enumerate(desyn, 1):
            cur.execute("INSERT INTO desynth VALUES (?,?,?,?,?,?,?)", (did, d["items"][0], d["crystal"], d["lsb"], 1 if d["confirmed"] else 0,
                                                                     d["note"], d["src"] if d["src"] in known else None))
            for pos, c in enumerate(d["crafts"]):
                cur.execute("INSERT INTO desynth_crafts VALUES (?,?,?,?)", (did, pos, c["craft"], c["level"]))
            for x in d["results"]:
                cur.execute("INSERT OR IGNORE INTO desynth_results VALUES (?,?,?,?,?,?)", (did, x["quality"], x["id"], x["qty"], 1 if x["confirmed"] else 0, x["src"]))
        counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}
        meta = {"schema_version": str(SCHEMA_VERSION), "generator": GEN, "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "inputs_sha256": inputs_digest(src_dir, overrides), "note": ov.get("note", ""),
                "precedence": json.dumps(ov.get("precedence", [])), "clusters": json.dumps(ov.get("clusters", {})),
                "stats": json.dumps(dict(sorted(stats.items())))}
        counts["meta"] = len(meta) + 1
        meta["counts"] = json.dumps(counts)
        cur.executemany("INSERT INTO meta VALUES (?,?)", sorted(meta.items()))
        con.commit()
        con.execute("PRAGMA foreign_key_check")
        con.execute("VACUUM")
    finally:
        con.close()
    os.replace(tmp, out)
    if not quiet:
        for k, v in sorted(stats.items()):
            print(f"{k}: {v}")
        if stale:
            print("WARNING unused research entries:", ", ".join(stale[:20]), "..." if len(stale) > 20 else "")
        print(f"ref.db: {out.stat().st_size} bytes; " + ", ".join(f"{t} {n}" for t, n in counts.items()))
        print(f"recipes: {len(records)} (LandSandBoat synth rows read: {nlsb})")
    return {"counts": counts, "stats": dict(stats), "stale": stale}


TABLES = ["meta", "sources", "tabs", "jobs", "races", "slots", "skills", "items", "recipes", "recipe_results", "recipe_crystal_items",
          "recipe_ingredients", "recipe_ingredient_items", "recipe_crafts", "recipe_sources", "unconfirmed", "recipe_differs", "item_sources",
          "craft_ranks", "craft_rules", "zones", "desynth", "desynth_crafts", "desynth_results"]


def ensure(out=DEFAULT_OUT, src_dir=DEFAULT_SOURCES, overrides=DEFAULT_OVERRIDES, log=print):
    """Build ref.db when it is missing or stale. Returns True if it built."""
    if not is_stale(out, src_dir, overrides):
        return False
    log("Building the recipe database (ref.db) from tools/refdb-sources ...")
    build(out, src_dir, overrides, quiet=True)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sources", default=str(DEFAULT_SOURCES), help="folder with sources.json and the input files")
    ap.add_argument("--overrides", default=str(DEFAULT_OVERRIDES))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--recipes", help="override: Craft recipes.lua")
    ap.add_argument("--res", help="override: res folder")
    ap.add_argument("--lsb", help="override: LandSandBoat synth_recipes.sql")
    ap.add_argument("--if-stale", action="store_true", help="build only when ref.db is missing or older than its inputs")
    a = ap.parse_args(argv)
    if a.if_stale and not (a.recipes or a.res or a.lsb) and not is_stale(a.out, a.sources, a.overrides):
        print("ref.db is up to date")
        return
    build(a.out, a.sources, a.overrides, a.recipes, a.res, a.lsb)


if __name__ == "__main__":
    main()
