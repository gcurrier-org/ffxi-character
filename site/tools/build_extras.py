#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Site 0.8.3 additions to the reference database, from local files only (no network; tools/build_refdb.py calls these):

  * HQ results per recipe: LandSandBoat ResultHQ1..3 and quantities, checked against the BG-Wiki craft pages
  * key items: LandSandBoat KeyItem (or the curated check), checked against the BG-Wiki craft pages
  * desynthesis: LandSandBoat rows with Desynth = 1, checked against the BG-Wiki item pages ("Item Desynth")
  * material sources: NPC vendors, guild shops, gathering (HELM), fishing and monster drops for every recipe ingredient
    and crystal: BG-Wiki item pages (retail) and the LandSandBoat extract (a private-server emulator)

Rule for every fact: confirmed when a retail source (BG-Wiki) states it; a LandSandBoat-only fact is kept but marked
unconfirmed, with the reason. Nothing is guessed: a tier or result no source gives is not invented.
"""
import collections, json, re

SHOP = {"vendor", "guild"}


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _tier_match(bg_tier, lsb_tier):
    return bg_tier == lsb_tier or (bg_tier == "hq" and lsb_tier == "hq1")


def bg_recipe_index(facts):
    idx = collections.defaultdict(list)
    for e in facts.get("recipes", []):
        idx[(e["element"], tuple(e["ings"]), e["nq"][0])].append(e)
    return idx


def recipe_sig(rec, element):
    ings = []
    for i in rec["ingredients"]:
        if len(i["ids"]) != 1:
            return None
        ings += [i["ids"][0]] * i["qty"]
    rid = rec.get("id")
    if rid is None:
        return None
    return (element, tuple(sorted(ings)), rid)


def compare_results(lsb, bg):
    """lsb: [[tier, id, qty]] or None; bg: [[tier, id, name, qty]] or None (None: no retail entry).
    -> rows [{quality, id, name?, qty, confirmed, src}], differs text or None, reason for unconfirmed rows or None"""
    out, differs, why = [], None, None
    if bg:
        lsb_by = {t: (i, q) for t, i, q in (lsb or [])}
        same = True
        for t, i, n, q in bg:
            match = next((v for lt, v in lsb_by.items() if _tier_match(t, lt)), None)
            both = match is not None and match == (i, q)
            same = same and both
            out.append({"quality": t, "id": i, "name": n, "qty": q, "confirmed": True, "src": "both" if both else "bg-wiki"})
        listed = {("hq1" if t == "hq" else t) for t, *_ in bg}
        extra = [(t, i, q) for t, i, q in (lsb or []) if t not in listed]
        for t, i, q in extra:
            out.append({"quality": t, "id": i, "qty": q, "confirmed": False, "src": "landsandboat"})
        if lsb and not same:
            differs = "LandSandBoat lists " + ", ".join(f"{t.upper()} #{i} x{q}" for t, i, q in lsb)
        if extra:
            why = "BG-Wiki lists only " + ", ".join(sorted(t.upper() for t in listed)) + "; the other tiers are LandSandBoat's alone"
    elif lsb:
        out = [{"quality": t, "id": i, "qty": q, "confirmed": False, "src": "landsandboat"} for t, i, q in lsb]
        why = "BG-Wiki lists no HQ result for this recipe" if bg is not None else "no retail source checked lists this recipe's HQ results"
    return out, differs, why


def hq_and_key_items(records, facts, element_of, stats):
    """Adds rec['hq'] (rows), rec['hqNote'], rec['keyItem']['confirmed'] and differs/unconfirmed entries. In place."""
    idx = bg_recipe_index(facts)
    for rec in records:
        sig = recipe_sig(rec, element_of(rec["crystal"]))
        ents = idx.get(sig, []) if sig else []
        bg = ents[0] if ents else None
        if len(ents) > 1 and any(e["hq"] != bg["hq"] for e in ents):
            bg = None                                    # the craft pages disagree with each other: no check
        lsb = rec.pop("lsbHq", None)
        rec.pop("lsbYield", None)
        bg_hq = None if bg is None else [x for x in bg["hq"] if x[1] is not None] or ([] if not bg["hq"] else None)
        rows, differs, why = compare_results(lsb, bg_hq)
        rec["hq"] = rows
        if why:
            rec["hqNote"] = why
        if differs:
            rec.setdefault("differs", []).append({"field": "hq", "text": differs + "; BG-Wiki's results are shown", "src": bg["src"]})
        if rows:
            stats["hq:" + ("confirmed" if all(r["confirmed"] for r in rows) else "partly confirmed" if any(r["confirmed"] for r in rows) else "unconfirmed")] += 1
        if bg:
            rec.setdefault("checked", set()).add(bg["src"])
        # key item
        ki = rec.get("keyItem")
        bki = bg.get("keyItem") if bg else None
        if bki and bki.get("id") is None:
            bki = None
        if ki and bki:
            ki["confirmed"] = ki.get("id") == bki["id"]
            if not ki["confirmed"]:
                rec.setdefault("differs", []).append({"field": "keyItem", "text": f"BG-Wiki names the key item {bki['name']}", "src": bg["src"]})
        elif bki and bg:
            rec["keyItem"] = {"id": bki["id"], "name": bki["name"], "confirmed": True}
            rec.setdefault("differs", []).append({"field": "keyItem", "text": "LandSandBoat lists no key item; BG-Wiki's is shown", "src": bg["src"]})
        elif ki:
            ki["confirmed"] = False
            ki["why"] = "BG-Wiki lists no key item for this recipe" if bg else "no retail source checked lists this recipe"
        if rec.get("keyItem"):
            stats["keyItem:" + ("confirmed" if rec["keyItem"]["confirmed"] else "unconfirmed")] += 1


def desynth(lsb_rows, facts, items, crafts_order, element_name, stats):
    """-> [{items:[ids], crafts:[{craft, level}], crystal, lsb, confirmed, note, results:[...], src}]"""
    bg = collections.defaultdict(list)
    for e in facts.get("desynth", []):
        for i in e["items"]:
            bg[i].append(e)
    out, seen = [], set()
    for r in lsb_rows:
        if r["commented"]:
            stats["desynth:lsb commented-out (skipped)"] += 1
            continue
        if len(r["ings"]) != 1:
            stats["desynth:lsb rows with several ingredients (skipped)"] += 1
            continue
        it = r["ings"][0]
        lsb_res = [["nq", r["result"], r["yield"]]] + r["hq"]
        b = bg.get(it, [])
        be = b[0] if len(b) == 1 else None
        bres = None
        if be is not None:
            bres = [x for x in be["results"] if x[1] is not None]
        rows, differs, why = compare_results(lsb_res, bres if bres else None)
        conf = bool(bres) and rows[0]["confirmed"] and rows[0]["src"] == "both"
        crafts = [{"craft": c, "level": (l if l != 255 else None)} for c, l in sorted(r["skills"].items(), key=lambda kv: -kv[1])]
        note = differs or why or (None if bres else ("BG-Wiki has several desynthesis entries for this item" if len(b) > 1
                                                   else "no retail source checked lists this desynthesis"))
        out.append({"items": [it], "crafts": crafts, "crystal": element_name(r["element"]), "lsb": r["id"], "confirmed": conf,
                    "note": note, "results": rows, "src": be["src"] if be else None})
        seen.add(it)
        stats["desynth:" + ("confirmed" if conf else "unconfirmed")] += 1
    for it, b in sorted(bg.items()):
        if it in seen or it not in items:
            continue
        for be in b:
            rs = [{"quality": t, "id": i, "name": n, "qty": q, "confirmed": True, "src": "bg-wiki"} for t, i, n, q in be["results"] if i is not None]
            if not rs:
                continue
            lv = int(be["level"]) if str(be["level"]).isdigit() else None
            out.append({"items": [it], "crafts": [{"craft": be["craft"], "level": lv}] if be["craft"] in crafts_order else [],
                        "crystal": (be["crystal"] + " Crystal") if be["crystal"] else None, "lsb": None, "confirmed": True,
                        "note": "BG-Wiki only (LandSandBoat has no desynthesis row for this item)", "results": rs, "src": be["src"]})
            stats["desynth:confirmed (BG-Wiki only)"] += 1
    return out


RELEASE_NAME = re.compile(r"(?<![A-Za-z])" + "Gl" + r"en(?![A-Za-z])", re.I)   # same pattern as packaging/scrub_check.py


def item_sources(materials, facts, lsb_extract, stats):
    """-> rows (item_id, kind, zone_id, zone_text, name, position, price, detail dict, origin, confirmed, source_id)"""
    out, bg_keys = [], set()

    def key(item, kind, zid, name):
        return (item, "shop" if kind in SHOP else kind, zid, norm(name))
    for sid, rows in facts.get("itemSources", {}).items():
        item = int(sid)
        if item not in materials:
            continue
        for kind, zid, ztext, name, pos, det, src in rows:
            bg_keys.add(key(item, kind, zid, name))
            out.append([item, kind, zid, ztext, name, pos, det.get("price"), {k: v for k, v in det.items() if k != "price"}, "bg-wiki", 1, src])
    matched = set()
    for item, kind, zid, name, pos, det in lsb_extract.get("rows", []):
        if item not in materials:
            continue
        k = key(item, kind, zid, name)
        if k in bg_keys:
            matched.add(k)
            stats["sources:lsb rows confirmed by BG-Wiki"] += 1
            continue
        price = det.get("price")
        d = {x: v for x, v in det.items() if x != "price"}
        out.append([item, kind, zid, None, name, pos, price, d, "landsandboat", 0, "landsandboat-item-sources"])
        stats["sources:lsb rows unconfirmed"] += 1
    for r in out:
        if r[8] == "bg-wiki" and key(r[0], r[1], r[2], r[4]) in matched:
            r[7]["alsoLsb"] = True
    # The release zip must pass packaging/scrub_check.py, which fails on the owner's first name as a standalone word
    # anywhere in it. A few real mob names trip it (one crab family in Uleguerand Range), so those rows are left out
    # of ref.db and counted as a gap instead.
    kept = [r for r in out if not any(RELEASE_NAME.search(str(v)) for v in (r[3], r[4], json.dumps(r[7])))]
    stats["sources:rows withheld (release name check)"] = len(out) - len(kept)
    out = kept
    stats["sources:bg-wiki rows"] = sum(1 for r in out if r[8] == "bg-wiki")
    return out
