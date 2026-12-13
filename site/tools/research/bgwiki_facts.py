#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Research tool (developer only; not used by the build or the site): turn BG-Wiki pages fetched through the MediaWiki
API into tools/bgwiki_facts.json, the retail cross-check for material sources, HQ results, key items and desynthesis.

BG-Wiki (https://www.bg-wiki.com) documents the retail game. Only facts are kept (who sells an item and where, which
monster drops it, where it is gathered or fished; the HQ results, key item and desynthesis results of a recipe), each
with the page revision it came from; no page text is copied.

Inputs (all local):
  --items DIR...   folders of API responses (action=query&prop=revisions&rvprop=content|ids|timestamp), item pages
                   fetched by their res name with redirects=1, at most 50 titles per request, with the User-Agent
                   "ffxi-character-info-recipes-research/0.8 (offline reference build)"
  --crafts DIR     the craft pages (action=parse, wikitext) the 0.8.0 online check cached: Alchemy.json, ...
  --res DIR        tools/refdb-sources/res (items.lua, key_items.lua, zones.lua) to turn names into ids
The pages were fetched on 2026-12-13 with the requests tools/research/bgwiki_fetch.py makes (items, then desynth); see
docs/site/SITE_DEV.md ("Recipe research").
"""
import argparse, collections, json, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import build_recipes as BR  # noqa: E402
from build_ref import parse_lua_table_file  # noqa: E402

CRAFTS = ["Alchemy", "Bonecraft", "Clothcraft", "Cooking", "Goldsmithing", "Leathercraft", "Smithing", "Woodworking"]
RARITY = {"gdrop": "Guaranteed", "vcdrop": "Very common", "cdrop": "Common", "udrop": "Uncommon", "rdrop": "Rare", "vdrop": "Rare",
          "vrdrop": "Very rare", "xdrop": "Very rare"}
# Template:HELM Reward Table (revision 663311): {{lc: Type}} switch
HELM = {"c": "Clamming", "clamming": "Clamming", "h": "Harvesting", "harvest": "Harvesting", "e": "Excavation", "excavation": "Excavation",
        "l": "Logging", "logging": "Logging", "m": "Mining", "mining": "Mining", "chocobo": "Chocobo digging", "chocobo digging": "Chocobo digging",
        "digging": "Chocobo digging", "dig": "Chocobo digging", "cd": "Chocobo digging", "fish": "Fishing", "fishing": "Fishing",
        "costal net": "Fishing", "net": "Fishing", "f": "Fishing", "mg": "Mog Garden", "mog garden": "Mog Garden"}
TEMPLATE_REVS = {"Template:HELM Reward Table": 663311, "Template:Item NPC": 674011, "Template:Item Desynth": 688583,
                 "Template:Item Monster 2": 566853, "Template:Cdrop": 633321, "Template:Gdrop": 432479, "Template:Rdrop": 633292,
                 "Template:Udrop": 633291, "Template:Vcdrop": 717887, "Template:Vdrop": 633768, "Template:Vrdrop": 633319,
                 "Template:Xdrop": 633323}
LINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]*))?\]\]")


def blocks(text, name):
    """Every {{name ...}} call in text (balanced braces) -> its parameter dict."""
    out = []
    for m in re.finditer(r"\{\{\s*" + re.escape(name) + r"\s*(?=[|\n}])", text):
        depth, i = 0, m.start()
        for j in range(i, len(text) - 1):
            if text[j:j + 2] == "{{":
                depth += 1
            elif text[j:j + 2] == "}}":
                depth -= 1
                if depth == 0:
                    out.append(params(text[m.end():j]))
                    break
    return out


def params(body):
    parts, depth, cur, i = [], 0, "", 0
    while i < len(body):
        two = body[i:i + 2]
        if two in ("{{", "[["):
            depth += 1; cur += two; i += 2; continue
        if two in ("}}", "]]"):
            depth -= 1; cur += two; i += 2; continue
        if body[i] == "|" and depth == 0:
            parts.append(cur); cur = ""
        else:
            cur += body[i]
        i += 1
    parts.append(cur)
    d = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            d[k.strip()] = v.strip()
    return d


def clean(v):
    v = re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: RARITY.get(m.group(1).lower(), ""), v or "")
    v = re.sub(r"\{\{[^{}]*\}\}", "", v)
    v = LINK.sub(lambda m: m.group(2) or m.group(1), v)
    v = re.sub(r"<br\s*/?>", "; ", v)
    v = re.sub(r"<[^>]+>", "", v).replace("'''", "").replace("''", "")
    v = re.sub(r"\s*\n\s*", "; ", v)
    return re.sub(r"(;\s*)+", "; ", re.sub(r"\s+", " ", v)).strip(" ;")


def qty_list(v, names):
    """'*HQ1:[[Name]] x6' lines (or a single '[[Name]] x2') -> [[tier, id or None, name, qty]]; tier 'nq', 'hq1'..'hq3',
    or 'hq' when the page writes "HQ:" without a number"""
    out = []
    for line in (v or "").splitlines() or [""]:
        lk = LINK.findall(line)
        if not lk:
            continue
        tier = re.search(r"HQ\s*(\d)?", line)
        q = re.search(r"\]\]\s*x\s*(\d+)", line)
        n = lk[0][0].strip()
        ids, _ = names.ids(n)
        out.append([("hq" + (tier.group(1) or "")) if tier else "nq", ids[0] if len(ids) == 1 else None, n, int(q.group(1)) if q else 1])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", nargs="+", required=True)
    ap.add_argument("--crafts", required=True)
    ap.add_argument("--res", default=str(HERE / "refdb-sources" / "res"))
    ap.add_argument("--retrieved", default="2026-12-13")
    ap.add_argument("--out", default=str(HERE / "bgwiki_facts.json"))
    a = ap.parse_args()
    res = pathlib.Path(a.res)
    items = parse_lua_table_file((res / "items.lua").read_text(encoding="utf-8"))
    kis = parse_lua_table_file((res / "key_items.lua").read_text(encoding="utf-8"))
    zones = parse_lua_table_file((res / "zones.lua").read_text(encoding="utf-8"))
    ov = json.loads((HERE / "recipe_overrides.json").read_text(encoding="utf-8"))
    names = BR.Names(items, ov.get("aliases", {}))
    znorm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    zone_id = {znorm(v["en"]): k for k, v in zones.items() if isinstance(v, dict)}
    ki_id = {v["en"].lower(): k for k, v in kis.items() if isinstance(v, dict)}

    def zid(z):
        return zone_id.get(znorm(clean(z)))

    def zones_of(v, commas=False):
        """A Zone parameter -> [(zone id, zone as written, position)]; '{{mi}}' (and, for monsters, ',') separate zones,
        'Target{{!}}Label' links to Target and shows Label, a trailing '(J-10)' in the label is a map position."""
        out = []
        for piece in re.split(r"\{\{\s*mi\s*\}\}" + (r"|," if commas else ""), v or ""):
            if not piece.strip():
                continue
            target, _, label = piece.partition("{{!}}")
            label = clean(label or target)
            pos = re.search(r"\(([A-Z]-\d+)\)\s*$", label)
            if pos:
                label = label[:pos.start()].strip()
            out.append((zid(target), label, pos.group(1) if pos else None))
        return out or [(None, "", None)]

    by_name = collections.defaultdict(list)
    for i, v in items.items():
        if isinstance(v, dict) and "en" in v:
            by_name[v["en"]].append(i)
    pages, alias = {}, {}
    for d in a.items:
        for f in sorted(pathlib.Path(d).glob("*.json")):
            q = json.loads(f.read_text(encoding="utf-8"))["query"]
            for r in q.get("normalized", []) + q.get("redirects", []):
                alias[r["from"]] = r["to"]
            for p in q["pages"].values():
                if "revisions" in p:
                    pages[p["title"]] = p
    page_items = collections.defaultdict(set)
    for n, ids in by_name.items():
        t = n
        while t in alias:
            t = alias[t]
        if t in pages:
            for i in ids:
                page_items[t].add(i)

    sources, item_src, desynth, gaps = {}, collections.defaultdict(list), [], collections.Counter()
    for title, p in sorted(pages.items()):
        rev = p["revisions"][0]
        text = rev["slots"]["main"]["*"]
        if re.search(r"\{\{\s*[Dd]isambiguation", text):
            gaps["disambiguation page"] += 1
            continue
        db = re.search(r"\|\s*ffxidb\s*=\s*(\d+)", text)
        ids = sorted(page_items.get(title, ()))
        if db:
            ids = [i for i in ids if i == int(db.group(1))] or ids
            if int(db.group(1)) not in page_items.get(title, ()):
                gaps["page id differs from res id"] += 1
                continue
        if not ids:
            continue
        sid = "bg-wiki:" + title
        sources[sid] = {"id": sid, "kind": "bg-wiki", "url": "https://www.bg-wiki.com/ffxi/" + title.replace(" ", "_"),
                        "revision": rev["revid"], "permalink": f"https://www.bg-wiki.com/index.php?oldid={rev['revid']}",
                        "timestamp": rev.get("timestamp"), "retrievedAt": a.retrieved, "via": "MediaWiki API action=query prop=revisions"}
        rows = []
        for b in blocks(text, "Item NPC"):
            notes = clean(b.get("Notes", ""))
            # a single price leading the note is kept as a number and dropped from the note; a range ("60 - 396 Gil",
            # guild prices that move with stock) stays in the note as text and gives no number
            lead = re.match(r"\s*([\d,]+)\s*(?:[-~]\s*([\d,]+)\s*)?Gil\.?\s*(?:[;,]\s*|$)", notes, re.I)
            pr = lead if lead and not lead.group(2) else None
            kind = "guild" if re.search(r"Guild Merchant", notes) else "vendor"
            notes = notes[lead.end():] if pr else notes
            det = {"note": notes} if notes else {}
            if pr:
                det["price"] = int(pr.group(1).replace(",", ""))
            for z, zl, zp in zones_of(b.get("Zone", "")):
                rows.append([kind, z, zl, clean(b.get("NPC Name", "")), clean(b.get("position", "")) or zp, det])
        for tb in re.finditer(r"\{\{\s*HELM Reward Table", text):
            seg = blocks(text[tb.start():], "HELM Reward Table")[0]
            typ = seg.get("Type", "").strip().lower()
            mog = seg.get("InMogGarden", "").strip().lower() in ("y", "yes")
            label = "Mog Garden" if mog else HELM.get(typ, "HELM")
            for b in blocks(seg.get("Insert HELM List Template", ""), "HELM Reward"):
                r = clean(b.get("Rarity", ""))
                for z, zl, zp in zones_of(b.get("Zone", "")):
                    rows.append(["gather", z, zl, label, zp, {"rarity": r} if r else {}])
        for tpl in ("Item Monster 2", "Item Monster"):
            for b in blocks(text, tpl):
                det = {k.lower(): clean(b.get(k, "")) for k in ("Level", "Rate", "Notes") if clean(b.get(k, ""))}
                if b.get("NM", "").strip():
                    det["nm"] = True
                for z, zl, zp in zones_of(b.get("Zone", ""), commas=True):
                    rows.append(["drop", z, zl, clean(b.get("Monster Name", "")), clean(b.get("position", "")) or zp, det])
        for b in blocks(text, "Fishing Row 2"):
            for line in b.get("Zone", "").splitlines():
                lk = LINK.findall(line)
                if lk:
                    rows.append(["fish", zid(lk[0][0]), clean(lk[0][0]), "Fishing", None, {}])
        for i in ids:
            for r in rows:
                item_src[str(i)].append(r + [sid])
        for b in blocks(text, "Item Desynth"):
            res_ = qty_list(b.get("NQ", ""), names) + qty_list(b.get("HQ", ""), names) + qty_list(b.get("Results", ""), names)
            desynth.append({"items": ids, "craft": clean(b.get("Craft Name", "")), "level": clean(b.get("Craft Level", "")),
                            "crystal": clean(b.get("Crystal", "")), "results": res_, "src": sid})

    # craft pages: HQ results and key items per recipe
    hq = []
    for c in CRAFTS:
        d = json.loads((pathlib.Path(a.crafts) / f"{c}.json").read_text(encoding="utf-8"))["parse"]
        sid = "bg-wiki:" + c
        for b in blocks(d["wikitext"]["*"], "Item Synth"):
            ings = []
            for line in b.get("Recipe", "").splitlines():
                lk = LINK.findall(line)
                if line.strip().startswith("*") and lk:
                    q = re.search(r"\]\]\s*x\s*(\d+)", line)
                    ids_, _ = names.ids(lk[0][0].strip())
                    ings += [ids_[0] if len(ids_) == 1 else None] * (int(q.group(1)) if q else 1)
            nq = qty_list(b.get("NQ", ""), names)
            if not nq or None in ings or nq[0][1] is None:
                gaps["craft page entry with an unknown name"] += 1
                continue
            el = BR.ELEMENT.get(clean(b.get("Crystal", "")).replace(" Crystal", ""))
            ki = LINK.findall(b.get("Key Item", ""))
            hqs = qty_list(b.get("HQ", ""), names)
            hq.append({"element": el, "ings": sorted(ings), "nq": [nq[0][1], nq[0][3]], "hq": [[t, i, n, q] for t, i, n, q in hqs],
                       "keyItem": ({"name": ki[0][0].strip(), "id": ki_id.get(ki[0][0].strip().lower())} if ki else None), "src": sid})

    used = {r[-1] for v in item_src.values() for r in v} | {x["src"] for x in desynth}
    sources = {k: v for k, v in sources.items() if k in used}
    out = {"schema": "bgwiki-facts/1",
           "note": "Facts from BG-Wiki (retail) for material sources, HQ results, key items and desynthesis, written by "
                   "tools/research/bgwiki_facts.py from pages fetched through the MediaWiki API on " + a.retrieved + ". Each fact "
                   "names the page revision it came from. Item source row: [kind, zone id (res zones), zone as written, "
                   "npc/monster/gathering type, position, detail, source].",
           "templates": TEMPLATE_REVS, "sources": sorted(sources.values(), key=lambda s: s["id"]),
           "itemSources": dict(sorted(item_src.items(), key=lambda kv: int(kv[0]))), "desynth": desynth, "recipes": hq,
           "gaps": dict(gaps)}
    lines = ["{"]
    keys = list(out)
    for k in keys:
        v = out[k]
        end = "," if k != keys[-1] else ""
        if isinstance(v, list) and v:
            lines.append(f" {json.dumps(k)}: [\n" + ",\n".join("  " + json.dumps(x, ensure_ascii=False) for x in v) + "\n ]" + end)
        elif isinstance(v, dict) and k == "itemSources":
            lines.append(f" {json.dumps(k)}: {{\n" + ",\n".join(f"  {json.dumps(i)}: " + json.dumps(r, ensure_ascii=False) for i, r in v.items()) + "\n }" + end)
        else:
            lines.append(f" {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}{end}")
    text = "\n".join(lines) + "\n}\n"
    pathlib.Path(a.out).write_text(text, encoding="utf-8", newline="\n")
    print(f"{a.out}: {len(sources)} pages, {sum(len(v) for v in item_src.values())} source rows for {len(item_src)} items, "
          f"{len(desynth)} desynth entries, {len(hq)} craft entries, gaps {dict(gaps)}, {len(text)} bytes")


if __name__ == "__main__":
    main()
