# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Markdown diff report."""
from .tables import QUEST_TABLES, MISSION_TABLES

def _pct(x):
    return "n/a" if x is None else "%.1f%%" % (100 * x)

def write(path, tabs, maps, rep, held, kept_ovr, rel, meta):
    names = {("quests", t[0]): t[2] for t in QUEST_TABLES}
    names.update({("missions", t[0]): t[2] for t in MISSION_TABLES})
    L = []
    w = L.append
    w("# datnames diff report")
    w("")
    for k, v in meta.items():
        w("- %s: %s" % (k, v))
    w("")
    w("## DAT files read (read-only)")
    w("")
    w("| kind | CI log | area | file id | path | rows | SHA256 |")
    w("|---|---|---|---|---|---|---|")
    for t in tabs:
        w("| %s | %d | %s | %d | `%s` | %d | `%s` |" % (t["kind"], t["log"], t["area"], t["fileId"], t["path"], t["header"]["count"], t["sha256"]))
    w("")
    w("## Agreement with the current ci_names.lua (generated table only, before overrides)")
    w("")
    w("Agree = same name, or differs only in case, apostrophes, punctuation or spacing (the current table was")
    w("generated with apostrophes stripped and words title-cased). Text differs = different words.")
    w("")
    tot_both = tot_agree = 0
    for kind in ("quests", "missions"):
        w("### %s" % kind.capitalize())
        w("")
        w("| log | area | DAT names | current names | both | agree | rate | exact | DAT-only | current-only | after overrides: agree/both |")
        w("|---|---|---|---|---|---|---|---|---|---|---|")
        for log, s in sorted(rep[kind].items()):
            tot_both += s["both"]; tot_agree += s["agree"]
            w("| %d | %s | %d | %d | %d | %d | %s | %d | %d | %d |" % (log, names.get((kind, log), "?"), s["datNames"], s["currentNames"], s["both"], s["agree"],
              _pct(s["agreeRate"]), s["classes"].get("exact", 0), len(s["datOnly"]), len(s["currentOnly"]))
              + " %d/%d |" % (s["effectiveAgree"], s["effectiveBoth"]))
        w("")
    w("Overall: %d of %d shared ids agree (%s)." % (tot_agree, tot_both, _pct(tot_agree / tot_both if tot_both else None)))
    eb = sum(s["effectiveBoth"] for k in ("quests", "missions") for s in rep[k].values())
    ea = sum(s["effectiveAgree"] for k in ("quests", "missions") for s in rep[k].values())
    w("After ci_name_overrides.lua is applied (what CharacterInfo actually shows): %d of %d (%s)." % (ea, eb, _pct(ea / eb if eb else None)))
    w("")
    w("## Mismatch classes (counts over shared ids)")
    w("")
    agg = {}
    for kind in ("quests", "missions"):
        for s in rep[kind].values():
            for c, n in s["classes"].items():
                agg[c] = agg.get(c, 0) + n
    for c, n in sorted(agg.items(), key=lambda x: -x[1]):
        w("- %s: %d" % (c, n))
    w("")
    w("## Mismatch summary (text differs)")
    w("")
    w("1. The client qualifies repeated quest titles with the nation (e.g. 'Escort for Hire (Bastok)', 'Lure of the Wildcat (Jeuno)'); the current table does not.")
    w("2. Spelling / wording variants in the current (LandSandBoat-enum-derived) quest names: 'Synergustic Pursuits', 'Message on the Winds', 'Twenty in Pirate Years', 'Vw Op 068 Subterrainean Skirmish', 'Curses Foiled Again 1/2', 'Divine Might Repeat', 'Voidwalker Op 126', 'The Moogle Picnic', 'Her Memories the Grave Resolve'. The DAT is the in-game text.")
    w("3. Wrong or shifted mission names in the current generated table: Bastok 1, 5, 11; WotG 15-28 and AMK 4-11 (already fixed by ci_name_overrides.lua); ASA 2 and 6-13 (NOT fixed by overrides: the old table skipped 'Sugar-coated Subterfuge'; the DAT ids match LandSandBoat's ASA enum 0-14 exactly).")
    w("4. Wording: ACP 4-6 'Those Who Lurk in Shadows' (client) vs 'in the Shadows' (current).")
    w("")
    w("## Every 'text differs' row")
    w("")
    w("| kind | log | id | DAT (client) | current ci_names | overridden? |")
    w("|---|---|---|---|---|---|")
    ovr_ids = {(o["kind"], o["log"], o["id"]) for o in rep["overrides"]}
    for kind in ("quests", "missions"):
        for log, s in sorted(rep[kind].items()):
            for it in s["items"]:
                if it["class"].startswith("text"):
                    w("| %s | %d | %d | %s | %s | %s |" % (kind, log, it["id"], it["dat"], it["current"], "yes" if (kind, log, it["id"]) in ovr_ids else ""))
    w("")
    w("## Punctuation / case-only rows")
    w("")
    w("<details><summary>expand</summary>")
    w("")
    for kind in ("quests", "missions"):
        for log, s in sorted(rep[kind].items()):
            for it in s["items"]:
                if not it["class"].startswith("text"):
                    w("- %s %d/%d: `%s` (DAT) vs `%s` (%s)" % (kind, log, it["id"], it["dat"], it["current"], it["class"]))
    w("")
    w("</details>")
    w("")
    w("## Names the DAT adds (ids the current table leaves unnamed)")
    w("")
    for kind in ("quests", "missions"):
        for log, s in sorted(rep[kind].items()):
            if s["datOnly"]:
                w("- %s %d %s: %s" % (kind, log, names.get((kind, log), "?"), "; ".join("%d %s" % (x["id"], x["dat"]) for x in s["datOnly"])))
    w("")
    w("## Current names the DAT does not have")
    w("")
    any_c = False
    for kind in ("quests", "missions"):
        for log, s in sorted(rep[kind].items()):
            if s["currentOnly"]:
                any_c = True
                w("- %s %d: %s" % (kind, log, "; ".join("%d %s" % (x["id"], x["current"]) for x in s["currentOnly"])))
    if not any_c:
        w("None.")
    w("")
    w("## Placeholder / unused DAT rows dropped")
    w("")
    for t in tabs:
        ph = [r for r in t["records"] if r["placeholder"]]
        if ph:
            ascii_ph = sorted({r["raw"] for r in ph if all(ord(c) < 128 for c in r["raw"])})
            w("- %s %d %s: %d rows%s" % (t["kind"], t["log"], t["area"], len(ph), (" (English stubs: %s)" % ", ".join("`%s`" % a for a in ascii_ph)) if ascii_ph else ""))
    w("")
    w("## Held back from the ci_names candidate")
    w("")
    hb = {}
    for h in held:
        hb.setdefault((h["log"], h["why"]), []).append(h)
    for (log, why), hs in sorted(hb.items()):
        sample = "; ".join("%d %s" % (h["id"], h["name"]) for h in hs[:8]) + (" ..." if len(hs) > 8 else "")
        w("- missions %d (%d rows): %s. %s" % (log, len(hs), why, sample))
    w("")
    w("## ci_name_overrides.lua: which entries become unnecessary")
    w("")
    w("| kind | log | id | override | DAT | status |")
    w("|---|---|---|---|---|---|")
    for o in rep["overrides"]:
        w("| %s | %d | %d | %s | %s | %s |" % (o["kind"], o["log"], o["id"], o["override"], o["dat"] or "", o["status"]))
    w("")
    for r in rep["relocate"]:
        w("- relocate from_log=%s id=%s -> to_log=%s: %s" % (r["override"].get("from_log"), r["override"].get("id"), r["override"].get("to_log"), r["status"]))
    w("")
    w("Proposed overrides candidate keeps %d mission overrides and %d relocations (DAT rows %s)." % (
        sum(len(v) for v in kept_ovr.values()), len(rel), ", ".join(str(r["datId"]) for r in rel)))
    w("")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")
