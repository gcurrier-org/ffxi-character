# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Read-only queries on the reference database (web/ref/ref.db) for the Recipes page and item lookups.

The database is opened read-only (SQLite URI mode=ro), a fresh connection per call, so a developer rebuild can replace
the file at any time. Every query is parameterised. Nothing here goes online. tools/build_refdb.py writes the database.
"""
import json
import os
import pathlib
import sqlite3

ALL_RACES = 0b111111110            # res races 1..8 (Hume m/f .. Galka); items list 510 for "all races"
EQUIPMENT = ("Weapon", "Armor")


class Missing(Exception):
    """ref.db is not there (or not readable as a database)."""


def connect(path):
    if not path or not os.path.isfile(path):
        raise Missing("missing")
    try:
        con = sqlite3.connect(pathlib.Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        con.execute("SELECT 1 FROM meta LIMIT 1")
        return con
    except sqlite3.Error as e:
        raise Missing("unreadable") from e


def signature(path):
    st = os.stat(path)
    return "%x-%x" % (int(st.st_mtime_ns), st.st_size)


def _meta(con):
    return {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM meta")}


def _crafts(con, rid=None):
    """recipe id -> [{craft, level}] in order."""
    out = {}
    q = "SELECT recipe_id, craft, level FROM recipe_crafts" + (" WHERE recipe_id = ?" if rid else "") + " ORDER BY recipe_id, pos"
    for r in con.execute(q, (rid,) if rid else ()):
        out.setdefault(r["recipe_id"], []).append({"craft": r["craft"], "level": r["level"]})
    return out


def _ingredients(con, rid=None):
    out, ids = {}, {}
    w = " WHERE recipe_id = ?" if rid else ""
    a = (rid,) if rid else ()
    for r in con.execute("SELECT recipe_id, pos, item_id FROM recipe_ingredient_items" + w + " ORDER BY recipe_id, pos, item_id", a):
        ids.setdefault((r["recipe_id"], r["pos"]), []).append(r["item_id"])
    for r in con.execute("SELECT recipe_id, pos, name, qty FROM recipe_ingredients" + w + " ORDER BY recipe_id, pos", a):
        out.setdefault(r["recipe_id"], []).append({"name": r["name"], "qty": r["qty"], "ids": ids.get((r["recipe_id"], r["pos"]), [])})
    return out


def _many(con, sql, rid=None, key="recipe_id"):
    out = {}
    for r in con.execute(sql + (" WHERE recipe_id = ?" if rid else ""), (rid,) if rid else ()):
        out.setdefault(r[key], []).append(r)
    return out


def _record(r, crafts, ings, results, crystals, unconf, full=False):
    ids = [x["item_id"] for x in results.get(r["id"], []) if x["quality"] == "nq"]
    rec = {"key": r["key"], "name": r["name"], "tab": r["tab"], "crystal": r["crystal"],
           "crystalIds": [x["item_id"] for x in crystals.get(r["id"], [])], "crafts": crafts.get(r["id"], []),
           "ingredients": ings.get(r["id"], []), "groupLevel": r["group_level"], "id": ids[0] if len(ids) == 1 else None}
    if len(ids) > 1:
        rec["ids"] = ids
    for k, col in (("variant", "variant"), ("clusterId", "cluster_item_id"), ("yield", "yield"), ("tabFrom", "tab_from"), ("note", "note"), ("lsb", "lsb_id")):
        if r[col] is not None:
            rec[k] = r[col]
    if r["key_item_id"] is not None:
        rec["keyItem"] = {"id": r["key_item_id"], "name": r["key_item_name"]}
    us = []
    for u in unconf.get(r["id"], []):
        x = {"field": u["field"]}
        if full:
            x["reason"] = u["reason"]
        if u["range_lo"] is not None:
            x["range"] = [u["range_lo"], u["range_hi"]]
        us.append(x)
    rec["unconfirmed"] = us
    return rec


def list_recipes(path):
    """Every recipe with what the list, the filters and "Have materials" need (no reasons or credits: see detail()), plus the
    crafting rules (tiers, estimates, rank caps) and their credits for the tolerance badges."""
    con = connect(path)
    try:
        meta = _meta(con)
        crafts, ings = _crafts(con), _ingredients(con)
        results = _many(con, "SELECT recipe_id, quality, item_id FROM recipe_results")
        crystals = _many(con, "SELECT recipe_id, item_id FROM recipe_crystal_items")
        unconf = _many(con, "SELECT recipe_id, field, reason, range_lo, range_hi FROM unconfirmed")
        recs = [_record(r, crafts, ings, results, crystals, unconf) for r in con.execute("SELECT * FROM recipes ORDER BY id")]
        tabs = [{"id": t["id"], "en": t["name"]} for t in con.execute("SELECT id, name FROM tabs ORDER BY pos")]
        return {"schema": "ffxi-recipes-list/1", "builtAt": meta.get("built_at"), "tabs": tabs, "records": recs,
                "clusterSize": json.loads(meta.get("clusters") or "{}").get("size", 12), **craft_rules(con)}
    finally:
        con.close()


def _where(r, ings, t):
    if t in r["key"].lower() or t in r["name"].lower():
        return "recipe"
    for i in ings:
        if t in i["name"].lower():
            return "ingredient: " + i["name"]
    if t in r["crystal"].lower():
        return "crystal: " + r["crystal"]
    return ""


def craft_rules(con):
    """{rules: {key: {value, text, src}}, ranks: [{id, name, cap, testFrom}], ruleSources: [{id, kind, url, title, credit, ...}]}"""
    rules, used = {}, set()
    have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if not {"craft_rules", "craft_ranks"} <= have:      # a ref.db from before site 0.8.2: the page shows no tiers' credits
        return {"rules": {}, "ranks": [], "ruleSources": []}
    for r in con.execute("SELECT key, value, text, sources FROM craft_rules ORDER BY key"):
        src = json.loads(r["sources"])
        rules[r["key"]] = {"value": json.loads(r["value"]), "text": r["text"], "src": src}
        used.update(src)
    ranks = [{"id": r["id"], "name": r["name"], "cap": r["cap"], "testFrom": r["test_from"]}
             for r in con.execute("SELECT id, name, cap, test_from FROM craft_ranks ORDER BY id")]
    srcs = []
    for s in con.execute("SELECT id, kind, url, retrieved, license, extra FROM sources ORDER BY id"):
        if s["id"] in used:
            x = {k: s[k] for k in ("id", "kind", "url", "retrieved", "license") if s[k] is not None}
            x.update({k: v for k, v in json.loads(s["extra"] or "{}").items() if k in ("title", "credit", "commit")})
            srcs.append(x)
    return {"rules": rules, "ranks": ranks, "ruleSources": srcs}


def search(path, q, limit=5000):
    """Recipes whose name, ingredients or crystal contain q (case-insensitive). -> {q, total, results:[{key, tab, where}]}"""
    t = (q or "").strip().lower()
    if not t:
        return {"q": q or "", "total": 0, "results": []}
    con = connect(path)
    try:
        rows = con.execute(
            "SELECT r.id, r.key, r.name, r.variant, r.tab, r.crystal FROM recipes r WHERE instr(lower(r.key), ?) > 0 OR instr(lower(r.name), ?) > 0 "
            "OR instr(lower(r.crystal), ?) > 0 OR EXISTS (SELECT 1 FROM recipe_ingredients i WHERE i.recipe_id = r.id AND instr(lower(i.name), ?) > 0) "
            "ORDER BY r.id", (t, t, t, t)).fetchall()
        out = []
        for r in rows[:max(1, int(limit))]:
            ings = [{"name": x["name"]} for x in con.execute("SELECT name FROM recipe_ingredients WHERE recipe_id = ? ORDER BY pos", (r["id"],))]
            out.append({"key": r["key"], "name": r["name"], "variant": r["variant"], "tab": r["tab"], "where": _where(r, ings, t)})
        return {"q": q, "total": len(rows), "results": out}
    finally:
        con.close()


def _decode(con, mask, table, skip=(0,)):
    if not mask:
        return []
    return [dict(r) for r in con.execute(f"SELECT * FROM {table} ORDER BY id") if r["id"] not in skip and mask & (1 << r["id"])]


def item(path, item_id=None, name=None, con=None):
    """One res item; equipment gets decoded jobs, races, slots and skill. None when there is no such item."""
    own = con is None
    con = con or connect(path)
    try:
        if item_id is not None:
            r = con.execute("SELECT * FROM items WHERE id = ?", (int(item_id),)).fetchone()
        else:
            r = con.execute("SELECT * FROM items WHERE name = ? COLLATE NOCASE ORDER BY id LIMIT 1", (name or "",)).fetchone()
        if r is None:
            return None
        out = {"id": r["id"], "name": r["name"], "nameLong": r["name_long"], "category": r["category"], "stack": r["stack"],
               "description": r["description"], "equipment": r["category"] in EQUIPMENT, "source": r["source_id"]}
        if out["equipment"]:
            jobs = _decode(con, r["jobs"], "jobs")
            all_jobs = [j for j in con.execute("SELECT id FROM jobs WHERE id BETWEEN 1 AND 22")]
            races = _decode(con, r["races"], "races")
            out.update({
                "level": r["level"], "itemLevel": r["item_level"], "superiorLevel": r["superior_level"],
                "jobs": [j["abbr"] for j in jobs], "allJobs": len(all_jobs) > 0 and all((r["jobs"] or 0) & (1 << j["id"]) for j in all_jobs),
                "races": [x["name"] for x in races], "allRaces": (r["races"] or 0) & ALL_RACES == ALL_RACES,
                "slots": [s["name"] for s in _decode(con, r["slots"], "slots", skip=())],
                "skill": (con.execute("SELECT name FROM skills WHERE id = ?", (r["skill"],)).fetchone() or [None])[0] if r["skill"] else None,
                "damage": r["damage"], "delay": r["delay"], "shieldSize": r["shield_size"]})
        return out
    finally:
        if own:
            con.close()


def detail(path, key):
    """One recipe with its reasons, differences, credits and the result item (equipment stats when it is equipment)."""
    con = connect(path)
    try:
        r = con.execute("SELECT * FROM recipes WHERE key = ?", (key,)).fetchone()
        if r is None:
            return None
        rid = r["id"]
        rec = _record(r, _crafts(con, rid), _ingredients(con, rid),
                      _many(con, "SELECT recipe_id, quality, item_id FROM recipe_results", rid),
                      _many(con, "SELECT recipe_id, item_id FROM recipe_crystal_items", rid),
                      _many(con, "SELECT recipe_id, field, reason, range_lo, range_hi FROM unconfirmed", rid), full=True)
        rec["differs"] = [{"field": d["field"], "text": d["text"], "src": d["source_id"]}
                          for d in con.execute("SELECT field, text, source_id FROM recipe_differs WHERE recipe_id = ?", (rid,))]
        src = [s["source_id"] for s in con.execute("SELECT source_id FROM recipe_sources WHERE recipe_id = ? ORDER BY source_id", (rid,))]
        rec["src"] = src
        want = set(src) | {d["src"] for d in rec["differs"] if d["src"]}
        rec["sources"] = [{k: s[k] for k in ("id", "kind", "url", "revision", "permalink", "retrieved", "license") if s[k] is not None}
                          for s in con.execute("SELECT * FROM sources ORDER BY id") if s["id"] in want]
        ids = [rec["id"]] if rec.get("id") is not None else rec.get("ids") or []
        rec["results"] = [x for x in (item(path, i, con=con) for i in ids) if x]
        return rec
    finally:
        con.close()


def info(path):
    """Database summary for the page footer and tests: built time, counts, the input credits."""
    con = connect(path)
    try:
        meta = _meta(con)
        inputs = [dict(s) for s in con.execute("SELECT id, kind, ref, url, retrieved, license FROM sources WHERE license IS NOT NULL ORDER BY id")]
        return {"schemaVersion": int(meta.get("schema_version", 0)), "builtAt": meta.get("built_at"),
                "counts": json.loads(meta.get("counts") or "{}"), "inputs": inputs}
    finally:
        con.close()
