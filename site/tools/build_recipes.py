#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Build the Recipes page dataset (web/ref/recipes.json) from local files only.

Dev-time tool. It makes NO network calls (tests/test_build_recipes.py checks this): every input is a local file.
  * --recipes    the Windower Craft addon's recipes.lua (the recipe list, names and crystal names as Craft uses them)
  * --res        a Windower res folder (items.lua for item ids; key_items.lua for key item names)
  * --lsb        a LandSandBoat sql/synth_recipes.sql snapshot (craft and skill level)
  * --overrides  tools/recipe_overrides.json: curated aliases and the results of the online check done while
                 developing (FFXIclopedia, BG-Wiki, FFXIAH), each value with its source credit
  * --out        web/ref (writes recipes.json and updates the recipes entry of index.json)

Rules:
  * a recipe keeps the Craft addon's name (used for //craft make), crystal name and ingredients
  * craft and level come from LandSandBoat when one uncommented row has the same result, crystal element and
    ingredients and no level 255; otherwise from the curated overrides; anything still unknown is listed in the
    record's "unconfirmed" array with a reason. Nothing is guessed.
  * names join to item ids through res (en, then the long name), then the alias table; a name that maps to more
    than one id keeps every candidate id.
"""
import argparse, collections, datetime, hashlib, json, os, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from build_ref import parse_lua_table_file, sha256, mdate, now_iso  # noqa: E402

GEN = {"tool": "tools/build_recipes.py", "version": "0.1"}
CRAFTS = ["Woodworking", "Smithing", "Goldsmithing", "Clothcraft", "Leathercraft", "Bonecraft", "Alchemy", "Cooking"]
TABS = [(c.lower(), c) for c in CRAFTS] + [("multi", "Multi-Discipline"), ("special", "Special")]
# Craft addon crystal name -> element; the "superior" crystals (Pyre, Frost, ...) count as their element for matching
ELEMENT = {"Fire": 0, "Ice": 1, "Wind": 2, "Earth": 3, "Lightning": 4, "Lightng.": 4, "Water": 5, "Light": 6, "Dark": 7,
           "Pyre": 0, "Frost": 1, "Vortex": 2, "Geo": 3, "Bolt": 4, "Fluid": 5, "Glimmer": 6, "Shadow": 7}
LSB_CRYSTAL = {4096 + i: i for i in range(8)}          # LandSandBoat's Crystal column uses the plain crystals
CLUSTER = {i: 4104 + i for i in range(8)}              # res: Fire Cluster 4104 .. Dark Cluster 4111
SPHERE = re.compile(r"^(Compression|Detonation|Impaction|Induration|Liquefaction|Reverberation|Scission|Transfixion) Sphere( \d+)?$")
CONTAINER = re.compile(r"^(a|an|the|some|pinch of|square of|bag of|pot of|piece of|pieces of|set of|suit of|pair of|chunk of|lump of|"
                       r"bottle of|flask of|jar of|vial of|phial of|sprig of|loaf of|slice of|clump of|bunch of|handful of|plate of|"
                       r"bowl of|cup of|tin of|serving of|ball of|spool of|coil of|sack of|stick of|sheet of|strip of|roll of|bolt of|"
                       r"bundle of|block of|clod of|scoop of|chip of|head of|wedge of|stalk of|lock of|skein of|quiver of|stack of|"
                       r"box of|crate of|can of|pouch of|tube of|drop of|dose of|bar of|portion of|jug of|ponze of|remnant of a|"
                       r"remnant of|ingot of)\s+", re.I)
SUFFIX = re.compile(r"^(.*?) (\d+)$")
SRC_NAME = {"bg-wiki": "BG-Wiki", "ffxiclopedia": "FFXIclopedia", "ffxiah": "FFXIAH", "landsandboat": "LandSandBoat"}


# ---------------------------------------------------------------- local inputs
def lua_unescape(s):
    return re.sub(r"\\(.)", lambda m: m.group(1), s)


def load_craft_recipes(path):
    """Parse Craft's recipes.lua: return {["Name"] = {["crystal"] = "...", ["ingredients"] = {"...", ...},}, ...}"""
    src = pathlib.Path(path).read_text(encoding="utf-8")
    s = r'"((?:\\.|[^"\\])*)"'
    rx = re.compile(r'\[' + s + r'\]\s*=\s*\{\s*\["crystal"\]\s*=\s*' + s + r'\s*,\s*\["ingredients"\]\s*=\s*\{(.*?)\}\s*,?\s*\}', re.S)
    out = [(lua_unescape(m.group(1)), lua_unescape(m.group(2)), [lua_unescape(x) for x in re.findall(s, m.group(3))])
           for m in rx.finditer(src)]
    declared = len([n for n in re.findall(r'^\s*\[' + s + r'\]\s*=\s*\{', src, re.M) if n != "ingredients"])
    if not out:
        raise SystemExit(f"no recipes parsed from {path}")
    return out, declared


LSB_COLS = ["id", "desynth", "keyItem"] + CRAFTS + ["crystal", "hqCrystal"] + [f"i{n}" for n in range(1, 9)] + \
           [f"r{n}" for n in range(1, 5)] + [f"q{n}" for n in range(1, 5)] + ["name", "tag"]


def load_lsb(path):
    rows = []
    vrx = re.compile(r"^(--\s?)?INSERT INTO `synth_recipes` VALUES \((.*?)\);\s*(?:--\s*(.*))?$")
    tok = re.compile(r"'(?:[^'\\]|\\.|'')*'|NULL|-?\d+")
    for ln, line in enumerate(pathlib.Path(path).read_text(encoding="utf-8").splitlines(), 1):
        m = vrx.match(line)
        if not m:
            continue
        v = tok.findall(m.group(2))
        if len(v) != len(LSB_COLS):
            continue                                   # the column template line at the end of the file
        d = dict(zip(LSB_COLS, v))
        num = {k: int(x) for k, x in d.items() if k not in ("name", "tag")}
        if num["desynth"]:
            continue
        rows.append({"id": num["id"], "line": ln, "commented": bool(m.group(1)), "note": (m.group(3) or "").strip() or None,
                     "keyItem": num["keyItem"], "skills": {c: num[c] for c in CRAFTS if num[c]},
                     "element": LSB_CRYSTAL.get(num["crystal"]), "ings": [num[f"i{n}"] for n in range(1, 9) if num[f"i{n}"]],
                     "result": num["r1"], "yield": num["q1"],
                     "name": d["name"].strip("'").replace("\\'", "'").replace("''", "'")})
    return rows


class Names:
    """res item names -> ids (en first, then the long name with or without its container word), plus aliases."""

    def __init__(self, items, aliases):
        self.items = items
        self.en, self.enl = collections.defaultdict(list), collections.defaultdict(list)
        for i, v in sorted(items.items()):
            if not isinstance(v, dict) or "en" not in v:
                continue
            self.en[v["en"].lower()].append(i)
            l = (v.get("enl") or "").lower()
            if l:
                self.enl[l].append(i)
                l2 = CONTAINER.sub("", l)
                if l2 != l:
                    self.enl[l2].append(i)
        self.alias = {k.lower(): v for k, v in aliases.items()}

    def ids(self, name):
        l = name.lower().replace("_", " ")
        if l in self.alias:
            return [self.alias[l]["id"]], "alias"
        if l in self.en:
            return self.en[l], "res-en"
        if l in self.enl:
            return self.enl[l], "res-enl"
        return [], None

    def en_name(self, i):
        v = self.items.get(i)
        return v["en"] if isinstance(v, dict) else f"#{i}"


# ---------------------------------------------------------------- build
def crafts_sorted(levels, main=None):
    """[{craft, level}] main craft first (given, else the highest level), then by level, then craft order."""
    items = list(levels.items())
    items.sort(key=lambda kv: (kv[0] != main, -(kv[1] if isinstance(kv[1], int) else -1), CRAFTS.index(kv[0])))
    return [{"craft": c, "level": l} for c, l in items]


def signature(crystal, ingredients):
    return crystal + "|" + "|".join(sorted(ingredients, key=str.lower))


def build(recipes_path, res_dir, lsb_path, overrides_path):
    ov = json.loads(pathlib.Path(overrides_path).read_text(encoding="utf-8"))
    items = parse_lua_table_file((pathlib.Path(res_dir) / "items.lua").read_text(encoding="utf-8"))
    kip = pathlib.Path(res_dir) / "key_items.lua"
    key_items = parse_lua_table_file(kip.read_text(encoding="utf-8")) if kip.exists() else {}
    names = Names(items, ov.get("aliases", {}))
    craft, declared = load_craft_recipes(recipes_path)
    lsb = load_lsb(lsb_path)
    research = ov.get("recipes", {})
    stats = collections.Counter()

    def nkey(ids_list):
        return tuple(sorted(names.en_name(i).lower() for i in ids_list))
    by_ing, by_res = collections.defaultdict(list), collections.defaultdict(list)
    for r in lsb:
        r["key"] = nkey(r["ings"])
        by_ing[(r["element"], r["key"])].append(r)
        by_res[r["result"]].append(r)

    records, used_research = [], set()
    for key, crystal, ings in craft:
        rec = {"key": key}
        m = SUFFIX.match(key)
        rids, how = names.ids(key)
        base = key
        if not rids and m:
            rids, how = names.ids(m.group(1))
            base = m.group(1) if rids else key
        elif m and names.ids(m.group(1))[0] and not names.ids(key)[1] == "alias":
            base = m.group(1)
        rec["name"] = base
        if base != key:
            rec["variant"] = int(m.group(2))
        unconfirmed, differs, src = [], [], set()
        element = ELEMENT.get(crystal.replace(" Crystal", ""))
        cids, _ = names.ids(crystal)
        rec["crystal"] = crystal
        rec["crystalIds"] = cids
        if element is not None:
            rec["clusterId"] = CLUSTER[element]

        # ingredients: grouped, first-appearance order, with every candidate id
        groups = collections.OrderedDict()
        for n in ings:
            groups.setdefault(n, 0)
            groups[n] += 1
        ing_out = []
        for n, q in groups.items():
            ids, _ = names.ids(n)
            ing_out.append({"name": n, "qty": q, "ids": ids})
            if not ids:
                unconfirmed.append({"field": f"ingredient:{n}", "reason": "this name does not match any item in res items.lua"})
        ckey = tuple(sorted(names.en_name(i["ids"][0]).lower() if len(i["ids"]) == 1 else i["name"].lower()
                            for i in ing_out for _ in range(i["qty"])))

        # LandSandBoat match: same element + ingredients, and the same result
        cands = by_ing.get((element, ckey), [])
        both = [r for r in cands if r["result"] in rids]
        if both:
            kind, rows = "result+ingredients", both
        elif cands:
            kind, rows = "ingredients-only", cands
        else:
            rows = [r for i in rids for r in by_res.get(i, [])]
            kind = "result-only" if rows else "none"
        stats["lsb:" + kind] += 1
        good = [r for r in rows if not r["commented"]] if kind == "result+ingredients" else []
        lsb_row = None
        levels, main = {}, None
        if good:
            variants = {json.dumps(r["skills"], sort_keys=True) for r in good}
            if len(variants) == 1:
                lsb_row = good[0]
            else:
                unconfirmed.append({"field": "crafts", "reason": f"LandSandBoat has {len(good)} matching rows with different levels"})
        if lsb_row:
            rec["lsb"] = lsb_row["id"]
            src.add("landsandboat")
            for c, l in lsb_row["skills"].items():
                levels[c] = l if l != 255 else None
            if len(rids) > 1 and lsb_row["result"] in rids:
                rids = [lsb_row["result"]]
            for i in ing_out:                      # narrow ambiguous names to the id LandSandBoat uses
                if len(i["ids"]) > 1:
                    hit = [x for x in i["ids"] if x in lsb_row["ings"]]
                    if len(hit) == 1:
                        i["ids"] = hit
            if lsb_row["yield"] and lsb_row["yield"] > 1:
                rec["yield"] = lsb_row["yield"]
            if lsb_row["keyItem"]:
                ki = key_items.get(lsb_row["keyItem"])
                rec["keyItem"] = {"id": lsb_row["keyItem"], "name": ki["en"] if ki else None}
        lsb_reason = {
            "ingredients-only": lambda: "LandSandBoat has this crystal and these ingredients only for another result (%s)" % rows[0]["name"],
            "result-only": lambda: "LandSandBoat lists this result only with a different crystal or ingredients",
            "none": lambda: "no LandSandBoat recipe has this result, crystal and ingredients",
            "result+ingredients": lambda: "LandSandBoat lists this recipe only as a commented-out row (not verified there)",
        }

        # curated research (online check done while developing; see tools/recipe_overrides.json)
        rs = research.get(key)
        if rs and rs.get("sig") and rs["sig"] != signature(crystal, ings):
            stats["research:stale"] += 1
            rs = None                              # the Craft recipe changed since the check: do not apply
        if rs:
            used_research.add(key)
            src.update(rs.get("sources", []))
            if not lsb_row or any(v is None for v in levels.values()):
                for c in rs.get("crafts", []):
                    if c["craft"] not in levels or levels[c["craft"]] is None:
                        levels[c["craft"]] = c.get("level")
                main = rs.get("main", main)
            for d in rs.get("differs", []):
                differs.append(d)
            if rs.get("yield") and "yield" not in rec:
                rec["yield"] = rs["yield"]
            if rs.get("keyItem") and "keyItem" not in rec:
                rec["keyItem"] = rs["keyItem"]
            for u in rs.get("unconfirmed", []):
                unconfirmed.append(u)
            if rs.get("note"):
                rec["note"] = rs["note"]

        # anything still without a level
        if not levels and not (rs and rs.get("unconfirmed")):
            why = lsb_reason[kind]() if kind in lsb_reason else "no source gives the craft"
            unconfirmed.append({"field": "crafts", "reason": why})
        for c, l in levels.items():
            if l is None and not any(u["field"] in (f"level:{c}", "crafts") for u in unconfirmed):
                why = "LandSandBoat gives level 255 (unknown)" if lsb_row else (lsb_reason[kind]() if kind in lsb_reason else "no level found")
                if lsb_row and rs and not any(x["craft"] == c for x in rs.get("crafts", [])):
                    srcs = sorted({SRC_NAME.get(x.split(":")[0], x) for x in rs.get("sources", [])})
                    named = " and ".join(srcs) or "the online check"
                    why = f"LandSandBoat lists {c} at level 255 (unknown); {named} list{'s' if len(srcs) == 1 else ''} no {c} for this recipe"
                unconfirmed.append({"field": f"level:{c}", "reason": why})

        rec["id"] = rids[0] if len(rids) == 1 else None
        if len(rids) > 1:
            rec["ids"] = rids
        if not rids:
            unconfirmed.append({"field": "result", "reason": "the recipe name does not match any item in res items.lua"})
        rec["ingredients"] = ing_out
        rec["crafts"] = crafts_sorted(levels, main)
        if SPHERE.match(key):
            rec["tab"] = "special"
        elif len(rec["crafts"]) > 1:
            rec["tab"] = "multi"
        elif rec["crafts"]:
            rec["tab"] = rec["crafts"][0]["craft"].lower()
        elif rs and rs.get("tab"):
            rec["tab"] = rs["tab"]                 # no craft known for this recipe: the tab the curated check gives, with why
            rec["tabFrom"] = rs.get("tabFrom")
        else:
            rec["tab"] = "special"
        rec["src"] = sorted(src)
        rec["unconfirmed"] = unconfirmed
        if differs:
            rec["differs"] = differs
        stats["unconfirmed" if unconfirmed else "confirmed"] += 1
        records.append(rec)

    stale = sorted(set(research) - used_research)
    return records, ov, stats, stale, declared, len(craft), len(lsb)


def write_outputs(out_dir, records, ov, stats, inputs):
    out = pathlib.Path(out_dir)
    env = {"schema": "ffxi-ref/1", "dataset": "recipes", "generatedAt": now_iso(), "generator": GEN,
           "precedence": ov.get("precedence", []), "sources": inputs + ov.get("sources", []),
           "keyField": "key", "tabs": [{"id": t, "en": n} for t, n in TABS],
           "note": ov.get("note", ""), "counts": dict(sorted(stats.items())), "records": []}
    head = json.dumps({k: v for k, v in env.items() if k != "records"}, ensure_ascii=False, indent=1)
    body = ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in records)
    data = head[:-2] + ',\n "records": [\n' + body + "\n ]\n}\n"
    json.loads(data)                                          # self-check
    (out / "recipes.json").write_text(data, encoding="utf-8")
    ip = out / "index.json"
    idx = json.loads(ip.read_text(encoding="utf-8")) if ip.exists() else {"schema": "ffxi-ref-index/1", "datasets": []}
    entry = {"file": "recipes.json", "dataset": "recipes", "records": len(records),
             "sha256": hashlib.sha256(data.encode("utf-8")).hexdigest()}
    ds = [d for d in idx.get("datasets", []) if d.get("file") != "recipes.json"] + [entry]
    idx["datasets"] = ds
    ip.write_text(json.dumps(idx, indent=1) + "\n", encoding="utf-8")


def input_source(sid, kind, ref, file, **extra):
    return dict({"id": sid, "kind": kind, "ref": ref, "fileSha256": sha256(file), "retrievedAt": mdate(file)}, **extra)


def main(argv=None):
    here = pathlib.Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--recipes", required=True, help="Craft addon recipes.lua")
    ap.add_argument("--res", required=True, help="Windower res folder (items.lua, key_items.lua)")
    ap.add_argument("--lsb", required=True, help="LandSandBoat sql/synth_recipes.sql snapshot")
    ap.add_argument("--overrides", default=str(here / "recipe_overrides.json"))
    ap.add_argument("--out", default=str(here.parent / "web" / "ref"))
    a = ap.parse_args(argv)
    ov = json.loads(pathlib.Path(a.overrides).read_text(encoding="utf-8"))
    records, ov, stats, stale, declared, parsed, nlsb = build(a.recipes, a.res, a.lsb, a.overrides)
    if declared and declared != parsed:
        raise SystemExit(f"recipes.lua: parsed {parsed} of {declared} entries")
    lsb_meta = ov.get("inputs", {}).get("landsandboat", {})
    inputs = [input_source("craft-recipes", "windower-addon", "Windower4/addons/craft/recipes.lua", a.recipes,
                           license="BSD-3-Clause (Craft addon); recipe data scraped by the addon from BG-Wiki"),
              input_source("res-items", "windower-res", "Windower4/res/items.lua", pathlib.Path(a.res) / "items.lua"),
              input_source("landsandboat", "sql-snapshot", "LandSandBoat/server sql/synth_recipes.sql", a.lsb,
                           license="GPL-3.0", **lsb_meta)]
    kip = pathlib.Path(a.res) / "key_items.lua"
    if kip.exists():
        inputs.insert(2, input_source("res-key_items", "windower-res", "Windower4/res/key_items.lua", kip))
    write_outputs(a.out, records, ov, stats, inputs)
    for k, v in sorted(stats.items()):
        print(f"{k}: {v}")
    if stale:
        print("WARNING unused research entries:", ", ".join(stale[:20]), "..." if len(stale) > 20 else "")
    print(f"recipes: {len(records)} (LandSandBoat synth rows read: {nlsb})")


if __name__ == "__main__":
    main()
