# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Turn d_msg rows into mission / quest records keyed the way CharacterInfo keys them."""
import hashlib
import re
from . import dmsg, tables

# Unused rows. Japanese ones ('SDクエスト32', 'BSミッション24') are caught by the CJK test; English stubs seen in
# the retail EN tables: 'FR Quest 0' (Outlands 0), 'Windurst Quest #22', 'JNQuest' (Jeuno 122..127),
# 'Gather:' (Coalition 47, a bare category prefix with no assignment name).
PLACEHOLDER_ASCII = re.compile(r"^(?:[A-Za-z]+ ?Quest ?#?\d*|[A-Za-z]+:)$")
REL_BASE = 1000      # Other Areas rows 1000+b = Adoulin-block bit b (see docs/FORMAT.md, "Relocated rows")
SPECIAL_MISSION_IDS = {999: "end marker", 1000: "start row (before the first mission)"}

def is_placeholder(name):
    return (not name) or any(ord(c) >= 0x3000 for c in name) or bool(PLACEHOLDER_ASCII.match(name))

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()

def read_table(files, kind, log, key, area, file_id, expected):
    rel = files.relpath(file_id)
    path = files.path(file_id)
    header, rows = dmsg.parse_file(path)
    recs = []
    uses_levels = kind == "missions" and any(isinstance(r[1], bytes) and r[1].startswith(b"__") for r in rows)
    for rowno, r in enumerate(rows):
        if len(r) < 2 or not isinstance(r[0], int) or not isinstance(r[1], bytes):
            continue
        raw = dmsg.decode_text(r[1])
        rec = {"row": rowno, "datId": r[0], "raw": raw}
        name = raw
        if kind == "quests":
            rec["repeatable"] = name.startswith("+")
            name = name.lstrip("+").strip()
        else:
            m = re.match(r"^((?:__)*)", name)
            rec["level"] = len(m.group(1)) // 2
            name = name[len(m.group(1)):].strip()
            rec["chapterHeading"] = bool(uses_levels and rec["level"] == 0 and r[0] not in SPECIAL_MISSION_IDS)
            if r[0] in SPECIAL_MISSION_IDS:
                rec["special"] = SPECIAL_MISSION_IDS[r[0]]
        rec["name"] = name
        rec["placeholder"] = is_placeholder(name)
        recs.append(rec)
    return {
        "kind": kind, "log": log, "key": key, "area": area, "fileId": file_id,
        "path": rel, "expectedPath": expected, "pathMatchesRegistry": rel == expected,
        "sha256": sha256(path), "header": header, "records": recs,
    }

def read_all(files):
    return [read_table(files, *t) for t in tables.all_tables()]

def name_maps(tabs):
    """{'quests': {log: {id: entry}}, 'missions': {...}}, entry = dict(name, ...). Ids are CharacterInfo's:
    quests -> 0x056 bit in that log's block; missions -> the 0x056 mission id / completed bit."""
    out = {"quests": {}, "missions": {}, "relocated": []}
    for t in tabs:
        m = out[t["kind"]].setdefault(t["log"], {})
        for r in t["records"]:
            if r["placeholder"]:
                continue
            i = r["datId"]
            if t["kind"] == "quests":
                if t["log"] == 4 and i >= REL_BASE:
                    out["relocated"].append({"from_log": 9, "id": i - REL_BASE, "to_log": 4, "name": r["name"],
                                             "repeatable": r["repeatable"], "datId": i})
                    continue
                m[i] = {"name": r["name"], "repeatable": r["repeatable"]}
            else:
                if r.get("special"):
                    continue
                prev = m.get(i)
                if prev and not prev.get("chapterHeading") and r["chapterHeading"]:
                    prev["chapter"] = prev.get("chapter") or r["name"]
                    continue
                e = {"name": r["name"], "level": r["level"], "chapterHeading": r["chapterHeading"]}
                if prev and prev.get("chapterHeading") and not r["chapterHeading"]:
                    e["chapter"] = prev["name"]          # SoA/RoV: heading row shares the first mission's id
                m[i] = e
    return out
