#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Research tool (developer only; not used by the build or the site): extract where recipe materials come from in a
LandSandBoat checkout and write tools/refdb-sources/landsandboat/item_sources.json.

LandSandBoat (https://github.com/LandSandBoat/server, GPL-3.0) is a private-server emulator: its data is the
emulator's model of the game, not retail data. tools/build_refdb.py stores these rows as unconfirmed unless a retail
source (BG-Wiki, tools/bgwiki_facts.json) lists the same source.

Reads (paths relative to --lsb, a checkout at the commit given with --commit):
  data/zones/*/mobs.yaml, npcs.yaml   mob drops (templates, loot.drops) and spawn levels; NPC positions
  scripts/zones/*/npcs/*.lua          NPC shops (xi.shop.general / nation / generalGuild / handleRegionalShop)
  scripts/globals/shop.lua            guild counter stock (generalGuildStock) and regional vendor stock
  scripts/data/guild_shops.lua        guild shops (stock, buy price when the shelf is empty, opening hours)
  scripts/globals/hobbies/helm/data.lua  harvesting, excavation, logging and mining points (weights per zone)
  sql/fishing_*.sql, sql/zone_settings.sql   fishing; zone names
  scripts/enum/item.lua, data/enums/drop_rate.yaml   item ids, drop rate names
Needs PyYAML. Only items listed by --items (a ref.db: every recipe ingredient and crystal) are kept.

    python tools/research/lsb_item_sources.py --lsb ../LandSandBoat --commit <sha> --items web/ref/ref.db
"""
import argparse, collections, hashlib, json, pathlib, re, sqlite3, subprocess

import yaml

KIND_ORDER = ["vendor", "guild", "gather", "fish", "drop"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lsb", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--items", required=True, help="ref.db whose recipe ingredients and crystals are kept")
    ap.add_argument("--out", default=str(pathlib.Path(__file__).resolve().parents[1] / "refdb-sources" / "landsandboat" / "item_sources.json"))
    a = ap.parse_args()
    L = pathlib.Path(a.lsb)
    con = sqlite3.connect(a.items)
    keep = {r[0] for r in con.execute("SELECT item_id FROM recipe_ingredient_items UNION SELECT item_id FROM recipe_crystal_items")}

    enum = {m.group(1): int(m.group(2)) for m in re.finditer(r"^\s+([A-Z0-9_]+)\s*=\s*(\d+),", (L / "scripts/enum/item.lua").read_text(encoding="utf-8"), re.M)}
    rates = {k: v for k, v in yaml.safe_load((L / "data/enums/drop_rate.yaml").read_text(encoding="utf-8"))["values"].items()}
    basic = {}
    for m in re.finditer(r"INSERT INTO `item_basic` VALUES \((\d+),\d+,'((?:[^'\\]|\\.)*)'", (L / "sql/item_basic.sql").read_text(encoding="utf-8")):
        basic[m.group(2)] = int(m.group(1))
    zones = {}
    for m in re.finditer(r"INSERT INTO `zone_settings` VALUES \((\d+),'[^']*',\d+,'([^']*)'\)", (L / "sql/zone_settings.sql").read_text(encoding="utf-8")):
        zones[int(m.group(1))] = m.group(2)
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    zone_id = {norm(v): k for k, v in zones.items()}
    zone_by_enum = {v.upper(): k for k, v in zones.items()}
    used, rows = set(), []

    def add(item, kind, zone, name, pos, detail, path):
        if item in keep:
            zid = zone if isinstance(zone, int) or zone is None else zone_id.get(norm(zone))
            if zid is None and zone is not None:
                raise SystemExit(f"{path}: zone {zone!r} not in zone_settings")
            rows.append([item, kind, zid, name, pos, detail])
            used.add(path)

    # NPC positions (for guild shops, which are keyed by NPC name)
    npc_at = collections.defaultdict(list)
    for p in sorted(L.glob("data/zones/*/npcs.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        for _, n in (d.get("npcs") or {}).items():
            if not isinstance(n, dict):
                continue
            nm = n.get("script") or n.get("display_name")
            at = n.get("at")
            if nm:
                npc_at[nm].append((p.parent.name, at))
    folder_of = {}
    for p in L.glob("data/zones/*"):
        folder_of[p.name.lower()] = p.name

    def fmt_at(at):
        return f"({at[0]:.0f}, {at[1]:.0f}, {at[2]:.0f})" if at else None

    # ---- shop.lua tables
    shop = (L / "scripts/globals/shop.lua").read_text(encoding="utf-8")

    def block(text, start):
        i = text.index("{", start)
        depth = 0
        for j in range(i, len(text)):
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            if depth == 0:
                return text[i:j + 1]
    STOCK = re.compile(r"\{\s*xi\.item\.([A-Z0-9_]+)\s*,\s*(\d+)\s*(?:,\s*([^}\s,]+))?\s*,?\s*\}")
    guild_stock = {}
    gs = block(shop, shop.index("xi.shop.generalGuildStock ="))
    for m in re.finditer(r"\[xi\.skill\.([A-Z]+)\]\s*=", gs):
        guild_stock[m.group(1)] = [(x.group(1), int(x.group(2)), x.group(3)) for x in STOCK.finditer(block(gs, m.end()))]
    regional = {}
    rs = block(shop, shop.index("local regionalStockTable ="))
    for m in re.finditer(r"\[xi\.region\.([A-Z_]+)\]\s*=", rs):
        regional[m.group(1)] = [(x.group(1), int(x.group(2))) for x in STOCK.finditer(block(rs, m.end()))]
    rv = block(shop, shop.index("local regionalVendorTable ="))
    regional_npc = {m.group(1): m.group(2) for m in re.finditer(r"\['([^']+)'\s*\]\s*=\s*\{\s*xi\.region\.([A-Z_]+)", rv)}

    # ---- NPC shop scripts
    for p in sorted(L.glob("scripts/zones/*/npcs/*.lua")):
        t = p.read_text(encoding="utf-8", errors="replace")
        if "xi.shop." not in t:
            continue
        zone, name = p.parent.parent.name, p.stem.replace("_", " ")
        m = re.search(r"!pos\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)", t)
        pos = f"({float(m.group(1)):.0f}, {float(m.group(2)):.0f}, {float(m.group(3)):.0f})" if m else None
        rel = str(p.relative_to(L))
        if "xi.shop.generalGuild(" in t:
            sk = re.search(r"xi\.skill\.([A-Z]+)", t)
            for nm, price, rank in guild_stock.get(sk.group(1) if sk else "", []):
                if nm in enum:
                    add(enum[nm], "guild", zone, name, pos, {"price": price, "counter": sk.group(1).title(),
                                                             "rank": (rank or "").split(".")[-1].title() or None}, rel)
                    used.add("scripts/globals/shop.lua")
        if "handleRegionalShop" in t and p.stem in regional_npc:
            reg = regional_npc[p.stem]
            for nm, price in regional.get(reg, []):
                if nm in enum:
                    add(enum[nm], "vendor", zone, name, pos, {"price": price, "regional": reg.replace("_", " ").title()}, rel)
                    used.add("scripts/globals/shop.lua")
        if "xi.shop.general(" in t or "xi.shop.nation(" in t:
            for x in STOCK.finditer(t):
                if x.group(1) in enum:
                    d = {"price": int(x.group(2))}
                    if "xi.shop.nation(" in t and x.group(3) and x.group(3).isdigit():
                        d["nationRank"] = int(x.group(3))
                    add(enum[x.group(1)], "vendor", zone, name, pos, d, rel)

    # ---- guild shops
    gtext = (L / "scripts/data/guild_shops.lua").read_text(encoding="utf-8")
    body = block(gtext, gtext.index("xi.data.guildShops ="))
    for m in re.finditer(r"\n    \['([^']+)'\]\s*=", body):
        b = block(body, m.end())
        npc = m.group(1)
        shared = re.search(r"sharedStock\s*=\s*'([^']+)'", b)
        src_b = b
        if shared:
            sm = re.search(r"\n    \['" + re.escape(shared.group(1)) + r"'\]\s*=", body)
            src_b = block(body, sm.end())
        hours = re.search(r"hours\s*=\s*\{\s*(\d+),\s*(\d+)\s*\}", src_b)
        places = npc_at.get(npc) or [(None, None)]
        for x in re.finditer(r"\{\s*id\s*=\s*xi\.item\.([A-Z0-9_]+),[^}]*?buyMax\s*=\s*(\d+)", src_b):
            if x.group(1) not in enum:
                continue
            for zf, at in places:
                d = {"buyMax": int(x.group(2))}
                if hours:
                    d["hours"] = [int(hours.group(1)), int(hours.group(2))]
                add(enum[x.group(1)], "guild", zf, npc.replace("_", " "), fmt_at(at), d, "scripts/data/guild_shops.lua")

    # ---- HELM
    htext = (L / "scripts/globals/hobbies/helm/data.lua").read_text(encoding="utf-8")
    for m in re.finditer(r"\[xi\.helmType\.([A-Z]+)\]\s*=", htext):
        tb = block(htext, m.end())
        kind = m.group(1).title()
        zm = re.search(r"\bzone\s*=", tb)
        if not zm:
            continue
        zb = block(tb, zm.end())
        for z in re.finditer(r"\[xi\.zone\.([A-Z0-9_]+)\]\s*=", zb):
            b = block(zb, z.end())
            dm = re.search(r"\bdrops\s*=", b)
            if not dm:
                continue
            drops = [(int(x.group(1)), x.group(2)) for x in re.finditer(r"\{\s*(\d+)\s*,\s*xi\.item\.([A-Z0-9_]+)\s*\}", block(b, dm.end()))]
            total = sum(w for w, _ in drops)
            zf = zone_id[norm(z.group(1))]
            for w, nm in drops:
                if nm in enum:
                    add(enum[nm], "gather", zf, kind, None, {"weight": w, "of": total}, "scripts/globals/hobbies/helm/data.lua")

    # ---- fishing
    def sql_rows(name, n):
        out = []
        for m in re.finditer(r"INSERT INTO `" + name + r"` VALUES \((.*?)\);", (L / f"sql/{name}.sql").read_text(encoding="utf-8")):
            out.append(re.findall(r"'(?:[^'\\]|\\.)*'|NULL|-?[\d.]+", m.group(1))[:n])
        return out
    area = {(int(r[0]), int(r[1])): r[2].strip("'") for r in sql_rows("fishing_area", 3)}
    groups = collections.defaultdict(list)
    for g, f, rar in sql_rows("fishing_group", 3):
        groups[int(g)].append((int(f), int(rar)))
    for zid, aid, gid in sql_rows("fishing_catch", 3):
        zid, aid, gid = int(zid), int(aid), int(gid)
        for fish, rar in groups.get(gid, []):
            add(fish, "fish", zid, "Fishing", area.get((zid, aid)), {"rarity": rar}, "sql/fishing_catch.sql")
            used.update({"sql/fishing_area.sql", "sql/fishing_group.sql"})

    # ---- mob drops
    for p in sorted(L.glob("data/zones/*/mobs.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        levels = collections.defaultdict(list)
        for _, s in (d.get("spawns") or {}).items():
            if isinstance(s, dict) and s.get("template") and isinstance(s.get("level"), list):
                levels[s["template"]].extend(s["level"])
        rel = str(p.relative_to(L))
        for tname, t in (d.get("templates") or {}).items():
            loot = (t or {}).get("loot") or {}
            mob = ((t or {}).get("display_name") or re.sub(r"_\[[^\]]*\]$", "", tname)).replace("_", " ")
            lv = levels.get(tname)
            for e in loot.get("drops") or []:
                ch = e.get("chance")
                rate = {"rate": ch} if isinstance(ch, str) else {"rateValue": ch}
                if isinstance(ch, str) and ch in rates:
                    rate["permille"] = rates[ch]
                oo = e.get("one_of") or {}
                entries = [(e["item"], None)] if "item" in e else (list(oo.items()) if isinstance(oo, dict) else [(x, "equal") for x in oo])
                for nm, w in entries:
                    iid = basic.get(nm)
                    if iid is None:
                        continue
                    dd = dict(rate)
                    if w is not None:
                        dd["oneOf"] = w
                    if lv:
                        dd["level"] = [min(lv), max(lv)]
                    if t.get("content"):
                        dd["content"] = t["content"]
                    add(iid, "drop", p.parent.name, mob, None, dd, rel)

    rows.sort(key=lambda r: (r[0], KIND_ORDER.index(r[1]), r[2] or "", r[3] or ""))
    dedup = []
    for r in rows:
        if not dedup or dedup[-1] != r:
            dedup.append(r)
    blob = lambda rel: subprocess.run(["git", "hash-object", str(L / rel)], capture_output=True, text=True).stdout.strip() if (L / rel).exists() else None
    files = sorted(used | {"scripts/enum/item.lua", "sql/item_basic.sql", "sql/zone_settings.sql", "data/enums/drop_rate.yaml"})
    out = {"schema": "lsb-item-sources/1",
           "note": "Extract from LandSandBoat, a private-server emulator (its data is not retail data). Written by "
                   "tools/research/lsb_item_sources.py; only recipe ingredients and crystals are kept. Each row: "
                   "[item id, kind, zone id (zone_settings), npc/mob/gathering type, position, detail]. Positions are LandSandBoat coordinates (x, y, z).",
           "upstream": "https://github.com/LandSandBoat/server", "commit": a.commit, "license": "GPL-3.0",
           "files": [{"path": f, "blob": blob(f)} for f in files],
           "rows": dedup}
    text = "{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in out.items() if k != "rows")
    text += ',\n "rows": [\n' + ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in dedup) + "\n ]\n}\n"
    pathlib.Path(a.out).write_text(text, encoding="utf-8", newline="\n")
    c = collections.Counter(r[1] for r in dedup)
    print(f"{a.out}: {len(dedup)} rows {dict(c)}, {len({r[0] for r in dedup})} items, {len(files)} files, {len(text)} bytes")


if __name__ == "__main__":
    main()
