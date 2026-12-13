#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Research tool (developer only; never run by the build, the server or the tests): fetch the BG-Wiki item pages that
tools/research/bgwiki_facts.py reads. This is the only script in the project that goes online, and only when a
developer runs it by hand to refresh the research; the site and tools/build_refdb.py stay offline.

    python tools/research/bgwiki_fetch.py items   --db web/ref/ref.db --out research/bgitems
    python tools/research/bgwiki_fetch.py desynth --db web/ref/ref.db --out research/bgdesynth --skip research/bgitems

items:   one page per recipe ingredient and crystal (res name, redirects followed)
desynth: one page per desynthesis input in tools/refdb-sources/landsandboat/synth_recipes.sql (Desynth = 1) that
         "items" did not already fetch
MediaWiki API (action=query, prop=revisions, rvprop=content|ids|timestamp), 50 titles per request, 1.5 s apart, with
the User-Agent below. Responses are saved as-is (batchNNN.json); existing batches are not fetched again.
"""
import argparse, glob, json, os, pathlib, re, sqlite3, sys, time, urllib.parse, urllib.request

UA = "ffxi-character-info-recipes-research/0.8 (offline reference build)"
API = "https://www.bg-wiki.com/api.php"
SQL = pathlib.Path(__file__).resolve().parents[1] / "refdb-sources" / "landsandboat" / "synth_recipes.sql"


def fetched_titles(folders):
    have = set()
    for d in folders:
        for f in glob.glob(os.path.join(d, "*.json")):
            q = json.load(open(f, encoding="utf-8"))["query"]
            have.update(p["title"] for p in q.get("pages", {}).values())
            have.update(r["from"] for r in q.get("redirects", []) + q.get("normalized", []))
    return have


def desynth_inputs():
    tok = re.compile(r"'(?:[^'\\]|\\.|'')*'|NULL|-?\d+")
    ids = set()
    for line in open(SQL, encoding="utf-8"):
        m = re.match(r"^(--\s?)?INSERT INTO `synth_recipes` VALUES \((.*?)\);", line)
        if m:
            v = tok.findall(m.group(2))
            if len(v) == 31 and v[1] == "1":
                ids.add(int(v[13]))
    return ids


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["items", "desynth"])
    ap.add_argument("--db", required=True, help="a built ref.db (item names and recipe ingredients)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--skip", nargs="*", default=[], help="folders whose pages are already fetched")
    a = ap.parse_args()
    con = sqlite3.connect(a.db)
    names = dict(con.execute("SELECT id, name FROM items"))
    if a.what == "items":
        ids = {r[0] for r in con.execute("SELECT item_id FROM recipe_ingredient_items UNION SELECT item_id FROM recipe_crystal_items")}
    else:
        ids = desynth_inputs()
    titles = sorted({names[i] for i in ids if i in names} - fetched_titles(a.skip))
    print(f"{len(ids)} items, {len(titles)} titles")
    os.makedirs(a.out, exist_ok=True)
    for b in range(0, len(titles), 50):
        f = os.path.join(a.out, f"batch{b // 50:03d}.json")
        if os.path.exists(f):
            continue
        q = urllib.parse.urlencode({"action": "query", "prop": "revisions", "rvprop": "content|ids|timestamp", "rvslots": "main",
                                    "titles": "|".join(titles[b:b + 50]), "redirects": 1, "format": "json"})
        req = urllib.request.Request(API + "?" + q, headers={"User-Agent": UA})
        for _ in range(4):
            try:
                data = urllib.request.urlopen(req, timeout=60).read()
                break
            except OSError as e:
                print("retry", b, e)
                time.sleep(10)
        else:
            sys.exit(f"failed at batch {b // 50}")
        open(f, "wb").write(data)
        print("ok", b, flush=True)
        time.sleep(1.5)


if __name__ == "__main__":
    main()
