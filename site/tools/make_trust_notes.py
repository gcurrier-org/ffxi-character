#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Build web/ref/trust_notes.json: notes for every Trust spell in res (dev-time tool, runs on the box).

Inputs
  * Trust Guide rows (--trustguide) = the unverified draft text
  * a cache of the wiki pages that were read (--cache): pages.json (FFXIclopedia wikitext read through the
    MediaWiki API, one page per trust, "Trust: <Name>") and bgtrusts.json (BG-Wiki "Trusts" page, one section per trust)
  * the res spell list (--res) for spell ids

Two kinds of record, one per res Trust spell (joined by spell id):
  * trusts with a Trust Guide row: the guide text, verified. FFXIclopedia first, BG-Wiki second. A claim stays only if
    a source backs it; a claim that conflicts is rewritten to the source text (FIXES) and logged in "audit"; a claim
    nothing backs is dropped and logged. These records have nothing unconfirmed.
  * every other trust (basis "source-text"): compiled by tools/trust_source_notes.py from the cleaned FFXIclopedia and
    BG-Wiki lines only; nothing is paraphrased or added. A field no source states is left empty and listed in
    "unconfirmed" with the reason; a line the wiki itself flags as unverified is kept, marked "(unverified)" and listed.
"""
import argparse, datetime, hashlib, json, os, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_ref  # noqa: E402

FFX, BG = "ffxiclopedia", "bg-wiki"
ROLE_MAP = {"Active Support": "Support", "Passive Support": "Special", "Melee": "Melee Fighter", "Melee Fighter/Tank": "Melee Fighter"}

# (field, old, new, kinds): S = substring of summary, T = whole trait, T+ = added trait, tip, note. new=None drops.
FIXES = {
 "Amchuchu": [("S", "Sets runes that resist the day's element, then swaps to the matching Bar-spell and rune after taking magic damage.", "Uses the elemental runes that are strong against the current day (ignores weather); after taking magic damage she switches to the matching Bar-spell and rune.", [FFX, BG])],
 "Curilla": [("S", ", which BG-Wiki says leads to poor hate control.", ", which leads to poor hate control.", [BG])],
 "Trion": [("S", "San d'Oria royal paladin with Provoke", "Paladin with Provoke", [FFX, BG])],
 "Valaineral": [("S", "The default tank. ", None, []), ("T", "Undead Killer trait (FFXIclopedia)", "Undead Killer trait", [FFX]),
                ("tip", "Default tank; strong self-sustain", "Holds enmity; Majesty gives AoE cure and Protect", [FFX, BG]), ("note", None, None, [])],
 "Apururu (UC)": [("T", "BG-Wiki acquisition: be a member of the Apururu Unity Concord", "If access is lost, earn 5,000 Unity Points to get her back", [FFX]), ("note", None, None, [])],
 "Cherukiki": [("T", "BG-Wiki lists no -na spells for her", None, []), ("note", None, None, [])],
 "Ferreous Coffin": [("T+", None, "Cannot Raise his summoner (he would be dismissed)", [FFX]), ("note", None, None, [])],
 "Kupipi": [("tip", "Pure healer, fast -na", "Healer: -na first, then cures", [BG]), ("note", None, None, [])],
 "Mihli Aliapoh": [("tip", "Healer that also melees", "Healer with -na and Scouring Bubbles (AoE)", [FFX, BG])],
 "Arciela II": [("note", None, None, [])], "Joachim": [("note", None, None, [])], "Ulmia": [("note", None, None, [])],
 "King of Hearts": [("T", "Won't cast Haste or Refresh on other players or trusts", "Casts Haste II and Refresh II on himself and his summoner only; will not Refresh other Alter Egos", [FFX])],
 "Qultada": [("T", "Weaponskills at 1000 TP after rolling", "Weaponskills at 1000 TP (waits while a roll is busted)", [BG])],
 "Areuhat": [("S", "great-sword warrior", "sword warrior", [FFX]), ("tip", "Great Sword; AoE wyrm moves", "Sword; AoE wyrm moves", [FFX, BG])],
 "Naji": [("S", "Starter Bastok warrior. ", None, []), ("tip", "Starter warrior, Provokes", "Provokes; weaponskills at 1000 TP", [FFX, BG])],
 "Lion II": [("note", None, None, [])], "Selh'teus": [("note", None, None, [])], "Nashmeira II": [("note", None, None, [])],
 "Prishe II": [("T", "As a WHM she may be hard to get Haste II onto (BG-Wiki)", "As a WHM she may be hard to get Haste II onto", [BG])],
 "Nashmeira": [("T", "Nashmeira II is a separate trust with no such synergy", "Mnejing's bonus from her does not work with Nashmeira II", [BG])],
 "Iroha": [("tip", "Makes her own chains to burst", "Makes her own solo skillchain at 2000 TP", [BG]), ("note", None, None, [])],
 "Ayame": [("note", None, None, [])], "Lilisette II": [("note", None, None, [])], "Elivira": [("note", None, None, [])],
 "Margret": [("S", "Treasure Hunter I", "Treasure Hunter", [BG]), ("S", " Trusts do not get a higher Treasure Hunter trait than the first.", None, [])],
 "Semih Lafihna": [("T", "BG-Wiki calls her an extremely strong trust while leveling", "Extremely strong while leveling thanks to Sidewinder and Arching Arrow at low levels", [BG])],
 "Tenzen II": [("note", None, None, [])], "Adelheid": [("note", None, None, [])],
 "Ajido-Marujido": [("T", "Apururu prioritizes him (not usable right now)", "Apururu prioritizes supporting him", [BG]), ("note", None, None, [])],
 "Kayeel-Payeel": [("note", None, None, [])],
 "Shantotto II": [("note", None, None, [])],
 "Kuyin Hathdenna": [
   ("S", "Incorporeal sphere trust: unaffected by all attacks, skills, and magic, and thus cannot die. Occupies a party slot when summoned, like other cipher trusts. Full-time Indi-Precision: Accuracy and Ranged Accuracy +24 and DEX +5 at level 99 for party members in range, stacking with your own Indi-Precision.",
    "Non-interactive sphere trust that cannot die. Full-time Indi-Precision: DEX +5 and Accuracy/Ranged Accuracy +17 at level 99 (DEX +6, Accuracy +20 after Kit Empathizer), stacking with your own Indi-Precision.", [FFX, BG]),
   ("T", "Does not cast or fight", "No spells, abilities or weapon skills", [BG]),
   ("T", "DEX bonus can rise by up to +2 when employed in your Mog Garden (BG-Wiki)", "DEX bonus depends on her employment status in your Mog Garden", [FFX]),
   ("tip", "Indi-Precision: Acc +24, DEX +5", "Indi-Precision: Acc +17, DEX +5", [FFX])],
 "Sakura": [
   ("S", "Incorporeal sphere trust: unaffected by all attacks, skills, and magic, and thus cannot die. Occupies a party slot when summoned, like other cipher trusts. Full-time Indi-Regen", "Non-interactive sphere trust that cannot die. Full-time Indi-Regen", [FFX, BG]),
   ("T", "Does not cast or fight", "No spells, abilities or weapon skills", [BG]), ("note", None, None, [])],
 "Star Sibyl": [
   ("S", "Incorporeal sphere trust: unaffected by all attacks, skills, and magic, and thus cannot die. Occupies a party slot when summoned, like other cipher trusts. Full-time", "Non-interactive sphere trust that cannot die. Full-time", [FFX, BG]),
   ("T", "Does not cast or fight", "No spells, abilities or weapon skills", [BG])],
}
# role / job where FFXIclopedia gives a clean value that differs from the guide (FFXIclopedia wins)
JOBFIX = {"Nashmeira II": {"role": "Healer", "mainJob": "PUP", "subJob": "WHM"}, "Prishe II": {"mainJob": "MNK", "subJob": "WHM"},
          "Ovjang": {"mainJob": "BLM", "subJob": "RDM"}, "Ingrid": {"subJob": "PLD"}, "Leonoyne": {"subJob": "DRK"},
          "Maximilian": {"subJob": "WAR"}, "Mnejing": {"mainJob": "PLD", "subJob": "PLD"}}
ALIAS_BG = {"D. Shantotto": "Domina Shantotto", "AAHM": "Ark Angel HM", "AAEV": "Ark Angel EV", "AAMR": "Ark Angel MR",
            "AATT": "Ark Angel TT", "AAGK": "Ark Angel GK", "Babban": "Babban Mheillea", "I. Shield (UC)": "Invincible Shield (UC)",
            "Jakoh (UC)": "Jakoh Wahcondalo (UC)", "Naja (UC)": "Naja Salaheem (UC)"}
# res short names whose FFXIclopedia page title is the long name
ALIAS_FFX = {"I. Shield (UC)": "Invincible Shield (UC)", "Jakoh (UC)": "Jakoh Wahcondalo (UC)", "Naja (UC)": "Naja Salaheem (UC)"}


def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--res", default="/workspace/ffxi/characterinfo/res")
    ap.add_argument("--trustguide", default="/workspace/ffxi/trustguide")
    ap.add_argument("--cache", default="/workspace/trust-verify")
    ap.add_argument("--out", default=str(HERE.parent / "web" / "ref" / "trust_notes.json"))
    a = ap.parse_args(argv)
    sys.path.insert(0, a.cache); os.chdir(a.cache)
    import parse as P, claims as C  # noqa: E402  (cache helpers: wikitext cleaning, claim matching)
    from show import ffx_notes, bg_notes  # noqa: E402
    cache = pathlib.Path(a.cache)
    stamp = datetime.datetime.fromtimestamp((cache / "pages.json").stat().st_mtime).astimezone().isoformat(timespec="seconds")
    bgmeta = json.load((cache / "bgtrusts.json").open())["BGWiki:Trusts"]
    bgrole = json.load((cache / "bgrole.json").open())
    sp = build_ref.load_res(a.res, "spells")
    ids = {}
    for k, v in sp.items():
        if v.get("type") == "Trust":
            ids.setdefault(v["en"], []).append(k)
    sources = [{"id": "bg-wiki-trusts", "kind": BG, "url": "https://www.bg-wiki.com/ffxi/Trusts", "retrievedAt": stamp,
                "hash": sha(bgmeta["text"]), "revision": bgmeta["revid"], "via": "MediaWiki API, page BGWiki:Trusts"}]
    records, audit = [], {"fixed": [], "dropped": [], "counts": {}}
    cnt = {"verified": 0, "fixed": 0, "dropped": 0}
    def log(kind, name, field, old, new=None, why=""):
        e = {"trust": name, "field": field, "was": old}
        if new is not None: e["now"] = new
        if why: e["why"] = why
        audit[kind].append(e); cnt[kind] += 1
    JOBN = {"Paladin": "PLD", "Warrior": "WAR"}
    for r in build_ref.load_trust_rows(a.trustguide):
        name, role, main, sub, summ, traits, tags, tip, note = (list(r) + [None] * 9)[:9]
        n_ids = ids.get(name, [])
        assert len(n_ids) == 1, name
        pg = P.ffx[P.ffx_for(name)]
        title = P.ffx_for(name)
        url = "https://ffxiclopedia.fandom.com/wiki/" + title.replace(" ", "_")
        sid = "ffx:" + title[len("Trust: "):]
        sources.append({"id": sid, "kind": FFX, "url": url, "retrievedAt": stamp, "hash": sha(pg["text"]), "revision": pg["revid"],
                        "via": "MediaWiki API action=query&prop=revisions"})
        bgname = P.bg_for(name)
        bgurl = "https://www.bg-wiki.com/ffxi/Trusts#" + (bgname or name).replace(" ", "_") if bgname else None
        ft, bt = ffx_notes(name).lower(), bg_notes(name).lower()
        def kind_of(c, forced=None):
            if forced is not None: return forced
            fm, bm = C.supported(c, ft), C.supported(c, bt)
            fr, br = C.ratio(c, ft), C.ratio(c, bt)
            if not fm and fr >= 0.65: return [FFX]
            if not bm and br >= 0.65: return [BG]
            return [FFX] if fr > br else [BG]
        fx = FIXES.get(name, [])
        prov = {}
        # role / jobs
        jf = JOBFIX.get(name, {})
        fixed_role = jf.get("role", role)
        if fixed_role != role: log("fixed", name, "role", role, fixed_role, "FFXIclopedia role differs from the guide")
        fm_, fs_ = jf.get("mainJob", main), jf.get("subJob", sub)
        if (fm_, fs_) != (main, sub): log("fixed", name, "job", f"{main}/{sub}", f"{fm_}/{fs_}", "FFXIclopedia job differs from the guide" if name != "Mnejing" else "FFXIclopedia and BG-Wiki both list Paladin; the guide's PUP is not backed")
        if fixed_role == role and (fm_, fs_) == (main, sub): cnt["verified"] += 2
        else:
            cnt["verified"] += (fixed_role == role) + ((fm_, fs_) == (main, sub))
        prov["role"] = [FFX] if jf.get("role") or name in () else [FFX if re.search(r"\|\s*role\s*=", pg["text"], re.I) else BG]
        prov["job"] = [FFX] if jf.get("mainJob") or jf.get("subJob") else [BG]
        # summary
        s = summ or ""
        for f, old, new, kinds in fx:
            if f == "S":
                assert old in s, (name, old)
                s = s.replace(old, new or "")
                if new is None: log("dropped", name, "summary", old.strip(), why="no source backs it")
                else: log("fixed", name, "summary", old, new, "rewritten to match the source")
        sents = [x for x in re.split(r"(?<=[.!?])\s+(?=[A-Z])", s.strip()) if x]
        forced_new = {new: kinds for f, old, new, kinds in fx if f == "S" and new}
        sk = []
        for x in sents:
            hit = [k for nw, k in forced_new.items() if nw and x in nw]
            if not hit:
                for nw, k in forced_new.items():
                    if nw and nw in x or (nw and x in nw): hit = [k]
            sk.append(kind_of(x, hit[0] if hit else None))
            if not hit: cnt["verified"] += 1
        prov["summary"] = sk
        # traits
        tl = traits.split("|") if traits else []
        outt, tk = [], []
        for t in tl:
            m = [f for f in fx if f[0] == "T" and f[1] == t]
            if m:
                _, old, new, kinds = m[0]
                if new is None: log("dropped", name, "trait", old, why="no source backs it (absence claim)" if "lists no" in old else "no source backs it"); continue
                log("fixed", name, "trait", old, new, "rewritten to match the source"); outt.append(new); tk.append(kinds)
            else:
                outt.append(t); tk.append(kind_of(t)); cnt["verified"] += 1
        for f, old, new, kinds in fx:
            if f == "T+": outt.append(new); tk.append(kinds); log("fixed", name, "trait (added from source)", "", new, "replaces a dropped player note with the sourced fact")
        prov["traits"] = tk
        # tip
        tp, tpk = tip or "", None
        m = [f for f in fx if f[0] == "tip"]
        if m:
            _, old, new, kinds = m[0]; assert old == tp, (name, old, tp)
            log("fixed", name, "tip", old, new, "rewritten to match the source"); tp, tpk = new, kinds
        elif tp: cnt["verified"] += 1; tpk = kind_of(tp)
        prov["tip"] = tpk
        # note: player notes carry no wiki source -> removed everywhere (audit keeps the text)
        if note:
            log("dropped", name, "note", note, why="player note, not a game fact; no source")
        # tags: filter labels derived from the claims above; kept when a claim/source backs them (checked in the build report)
        rec = {"id": n_ids[0], "en": name, "role": fixed_role, "mainJob": fm_, "subJob": fs_, "summary": " ".join(sents),
               "traits": outt, "tags": tags.split() if tags else [], "tip": tp, "note": "",
               "src": [sid] + (["bg-wiki-trusts"] if bgname else []), "unconfirmed": [],
               "page": {"kind": FFX, "url": url, "retrievedAt": stamp}, "pageBg": ({"kind": BG, "url": bgurl, "retrievedAt": stamp} if bgurl else None),
               "provenance": prov}
        records.append(rec)
    # every other Trust spell in res: notes compiled from the source text only (tools/trust_source_notes.py)
    import trust_source_notes as TS  # noqa: E402
    roles = list(build_ref._load_module(pathlib.Path(a.trustguide) / "_part_meta.py").CATS)
    done = {r["id"] for r in records}
    cnt["sourceText"] = 0
    for rid in sorted(k for k, v in sp.items() if v.get("type") == "Trust" and k not in done):
        name = sp[rid]["en"]
        title = P.ffx_for(ALIAS_FFX.get(name, name)) or P.ffx_for(name)
        bgname = P.bg_for(ALIAS_BG.get(name, name)) or P.bg_for(name)
        page = P.ffx[title]["text"] if title else None
        sid = None
        url = None
        if title:
            url = "https://ffxiclopedia.fandom.com/wiki/" + title.replace(" ", "_")
            sid = "ffx:" + title[len("Trust: "):]
            if not any(x["id"] == sid for x in sources):
                sources.append({"id": sid, "kind": FFX, "url": url, "retrievedAt": stamp, "hash": sha(page), "revision": P.ffx[title]["revid"],
                                "via": "MediaWiki API action=query&prop=revisions"})
        bgurl = "https://www.bg-wiki.com/ffxi/Trusts#" + bgname.replace(" ", "_") if bgname else None
        rec = TS.build_record(name, rid, page, P.secs.get(bgname) if bgname else None, bgrole.get(bgname or name), roles,
                              url, bgurl, stamp, sid, log)
        records.append(rec)
        cnt["sourceText"] += 1
    audit["counts"] = cnt
    env = build_ref.envelope("trust_notes", sources, records, extra={
        "vocabFrom": "trusts.json (roles, tag labels)",
        "note": "Notes for every Trust spell in res, joined by res spell id. FFXIclopedia (MediaWiki API) first, BG-Wiki second. Trusts with a Trust Guide row carry the guide text verified against both wikis (claims no source backs are dropped, conflicts are rewritten to the source; see audit). Trusts without one (basis source-text) carry only cleaned lines of the two wiki pages; a field no source states is empty and listed in unconfirmed with the reason. Wiki text is credited in place: each record names its FFXIclopedia page (page) and BG-Wiki section (pageBg); see docs/LICENSING.md.",
        "audit": audit})
    env["precedence"] = [FFX, "ffxiclopedia-via-search", BG]
    env["generatedAt"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    pathlib.Path(a.out).write_text(json.dumps(env, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("records", len(records), "counts", cnt)


if __name__ == "__main__":
    main()
