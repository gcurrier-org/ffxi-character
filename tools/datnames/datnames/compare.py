# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Compare DAT names with the current ci_names.lua (+ ci_name_overrides.lua)."""
import re

ROMAN = re.compile(r"\b(i{1,3}|iv|v|vi{0,3}|ix|x)\b", re.I)

def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())

def classify(dat, cur):
    if dat == cur:
        return "exact"
    if dat.lower() == cur.lower():
        return "case only"
    if norm(dat) == norm(cur):
        stripped = re.sub(r"[^A-Za-z0-9 ]", "", dat)
        if re.sub(r"\s+", " ", stripped).strip().lower() == cur.lower() or stripped.replace(" ", "").lower() == cur.replace(" ", "").lower():
            if "'" in dat and "'" not in cur:
                return "apostrophe/punctuation dropped (+case)"
        return "punctuation/spacing/case"
    nd, nc = norm(dat), norm(cur)
    if nd.startswith(nc) or nc.startswith(nd) or nd in nc or nc in nd:
        return "text differs: one is a prefix/subset of the other"
    return "text differs"

def compare(maps, current, overrides):
    rep = {"quests": {}, "missions": {}, "overrides": [], "relocate": []}
    for kind, curkind, ovkey in (("quests", "quests", "names"), ("missions", "missions", "missions")):
        cur_all = current.get(curkind, {})
        ovr_all = overrides.get(ovkey, {}) or {}
        logs = sorted(set(maps[kind]) | set(cur_all))
        for log in logs:
            dat = maps[kind].get(log, {})
            cur = cur_all.get(log, {}) or {}
            ovr = ovr_all.get(log, {}) or {}
            s = {"datNames": len(dat), "currentNames": len(cur), "both": 0, "classes": {}, "items": [],
                 "datOnly": [], "currentOnly": []}
            for i in sorted(set(dat) | set(cur)):
                d, c = dat.get(i), cur.get(i)
                if d and c:
                    s["both"] += 1
                    cl = classify(d["name"], c)
                    s["classes"][cl] = s["classes"].get(cl, 0) + 1
                    if cl != "exact":
                        s["items"].append({"id": i, "dat": d["name"], "current": c, "class": cl})
                elif d:
                    s["datOnly"].append({"id": i, "dat": d["name"]})
                else:
                    s["currentOnly"].append({"id": i, "current": c})
            eff_both = eff_agree = 0
            for i in set(dat) & (set(cur) | set(ovr)):
                e = ovr.get(i) or cur.get(i)
                eff_both += 1
                if not classify(dat[i]["name"], e).startswith("text differs"):
                    eff_agree += 1
            s["effectiveBoth"], s["effectiveAgree"] = eff_both, eff_agree
            agree = sum(v for k, v in s["classes"].items() if not k.startswith("text differs"))
            s["agree"] = agree
            s["agreeRate"] = (agree / s["both"]) if s["both"] else None
            rep[kind][log] = s
            for i, o in sorted(ovr.items()):
                d = dat.get(i)
                if not d:
                    st = "DAT has no name for this id: keep"
                elif d["name"] == o:
                    st = "identical to DAT: unnecessary"
                elif norm(d["name"]) == norm(o):
                    st = "same as DAT apart from punctuation/case: unnecessary"
                else:
                    st = "differs from DAT: review"
                rep["overrides"].append({"kind": kind, "log": log, "id": i, "override": o,
                                         "dat": d["name"] if d else None, "status": st})
    for r in overrides.get("relocate", {}).values() if isinstance(overrides.get("relocate"), dict) else overrides.get("relocate", []):
        hit = [x for x in maps["relocated"] if x["from_log"] == r.get("from_log") and x["id"] == r.get("id") and x["to_log"] == r.get("to_log")]
        rep["relocate"].append({"override": r, "dat": hit[0] if hit else None,
                                "status": ("DAT lists the same relocation with name %r" % hit[0]["name"]) if hit else "not in DAT"})
    return rep
