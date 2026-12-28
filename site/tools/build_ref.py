#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Build the site's static reference datasets (web/ref/*.json).

Dev-time tool. Runs on the box, not on a Windows game PC. Inputs:
  * Windower resources copy (read-only): --res  (default /workspace/ffxi/characterinfo/res)
  * (travel datasets, including catalog_hp/catalog_sg, are Route Navigator's: this tool never touches web/ref/travel/)
  * Trust Guide curated rows: --trustguide (default /workspace/ffxi/trustguide)
  * verified Trust notes overlay: --trustnotes (web/ref/trust_notes.json, made by tools/make_trust_notes.py)

Rules (website.md v0.3 section 4):
  * joins are by Windower resource id only; names are display strings
  * game facts beyond res need a cited source (FFXIclopedia first, BG-Wiki second),
    otherwise the field is listed in the record's "unconfirmed" array
  * never guess: a name that does not map to exactly one res id gets id=null, unconfirmed=["*"]
"""
import argparse, datetime, hashlib, importlib.util, json, os, pathlib, sys

PRECEDENCE = ["ffxiclopedia", "ffxiclopedia-via-search", "square-enix-forums", "bg-wiki"]
GEN = {"tool": "tools/build_ref.py", "version": "0.3"}


# ---------------------------------------------------------------- Lua literal parser
class LuaParseError(Exception):
    pass


def parse_lua_table_file(text):
    """Parse a Windower res file: '-- comment ... return { [id] = {k=v,...}, ... }'."""
    i = text.find("return")
    if i < 0:
        raise LuaParseError("no return")
    p = _P(text, i + len("return"))
    v = p.value()
    return v


class _P:
    def __init__(self, s, i):
        self.s, self.i = s, i

    def ws(self):
        s = self.s
        while self.i < len(s):
            c = s[self.i]
            if c in " \t\r\n":
                self.i += 1
            elif s.startswith("--", self.i):
                j = s.find("\n", self.i)
                self.i = len(s) if j < 0 else j + 1
            else:
                break

    def peek(self):
        self.ws()
        return self.s[self.i] if self.i < len(self.s) else ""

    def value(self):
        c = self.peek()
        if c == "{":
            return self.table()
        if c in "\"'":
            return self.string()
        if c == "-" or c.isdigit():
            return self.number()
        for kw, val in (("true", True), ("false", False), ("nil", None)):
            if self.s.startswith(kw, self.i):
                self.i += len(kw)
                return val
        raise LuaParseError(f"unexpected {c!r} at {self.i}")

    def number(self):
        j = self.i
        if self.s[j] == "-":
            j += 1
        while j < len(self.s) and (self.s[j].isalnum() or self.s[j] in ".xX+-") :
            if self.s[j] in "+-" and self.s[j - 1] not in "eE":
                break
            j += 1
        tok = self.s[self.i:j]
        self.i = j
        try:
            return int(tok, 0)
        except ValueError:
            return float(tok)

    def string(self):
        q = self.s[self.i]
        self.i += 1
        out = []
        while True:
            c = self.s[self.i]
            if c == q:
                self.i += 1
                return "".join(out)
            if c == "\\":
                n = self.s[self.i + 1]
                m = {"n": "\n", "t": "\t", "\\": "\\", '"': '"', "'": "'"}
                if n in m:
                    out.append(m[n]); self.i += 2
                elif n.isdigit():
                    j = self.i + 1
                    while j < self.i + 4 and self.s[j].isdigit():
                        j += 1
                    out.append(chr(int(self.s[self.i + 1:j]))); self.i = j
                else:
                    out.append(n); self.i += 2
            else:
                out.append(c); self.i += 1

    def table(self):
        self.i += 1
        d, arr = {}, []
        while True:
            c = self.peek()
            if c == "}":
                self.i += 1
                break
            if c == "[":
                self.i += 1
                k = self.value()
                self.ws()
                assert self.s[self.i] == "]"; self.i += 1
                self.ws(); assert self.s[self.i] == "="; self.i += 1
                d[k] = self.value()
            else:
                j = self.i
                while j < len(self.s) and (self.s[j].isalnum() or self.s[j] == "_"):
                    j += 1
                name = self.s[self.i:j]
                k = j
                while k < len(self.s) and self.s[k] in " \t":
                    k += 1
                if name and k < len(self.s) and self.s[k] == "=" and not name[0].isdigit():
                    self.i = k + 1
                    d[name] = self.value()
                else:
                    arr.append(self.value())
            self.ws()
            if self.peek() in ",;":
                self.i += 1
        if arr and not d:
            return arr
        for n, v in enumerate(arr, 1):
            d[n] = v
        return d


# ---------------------------------------------------------------- helpers
def sha256(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def mdate(path):
    return datetime.datetime.fromtimestamp(os.path.getmtime(path)).date().isoformat()


def now_iso():
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


def res_source(res_dir, name):
    p = pathlib.Path(res_dir) / f"{name}.lua"
    return {"id": f"res-{name}", "kind": "windower-res", "ref": f"Windower4/res/{name}.lua",
            "fileSha256": sha256(p), "retrievedAt": mdate(p)}


def envelope(dataset, sources, records, key_field="id", extra=None):
    env = {"schema": "ffxi-ref/1", "dataset": dataset, "generatedAt": now_iso(), "generator": GEN,
           "precedence": PRECEDENCE, "sources": sources, "keyField": key_field, "records": records}
    if extra:
        env.update(extra)
    return env


def load_res(res_dir, name):
    return parse_lua_table_file((pathlib.Path(res_dir) / f"{name}.lua").read_text(encoding="utf-8"))


def write(out_dir, fname, obj, index):
    p = pathlib.Path(out_dir) / fname
    inner = p.parts[len(pathlib.Path(out_dir).parts):-1]
    if "travel" in inner or fname.startswith("travel/"):
        raise SystemExit("refusing to write into web/ref/travel (Route Navigator owns it)")
    if "lineups" in inner or fname.startswith("lineups/"):
        raise SystemExit("refusing to write into web/ref/lineups (the lineup spec files are hand-maintained; never regenerated here)")
    p.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=False) + "\n"
    p.write_text(data, encoding="utf-8")
    recs = obj.get("records")
    count = len(recs) if isinstance(recs, (list, dict)) else 0
    index.append({"file": fname, "dataset": obj["dataset"], "records": count,
                  "sha256": hashlib.sha256(data.encode("utf-8")).hexdigest()})


def pick(d, keys):
    return {k: d[k] for k in keys if k in d}


def levels_json(lv):
    if not isinstance(lv, dict):
        return {}
    return {str(k): v for k, v in sorted(lv.items())}


# ---------------------------------------------------------------- datasets
def build_enums(res_dir):
    jobs = load_res(res_dir, "jobs")
    skills = load_res(res_dir, "skills")
    bags = load_res(res_dir, "bags")
    slots = load_res(res_dir, "slots")
    elements = load_res(res_dir, "elements")
    rec = {
        "jobs": {str(k): {"en": v["en"], "abbr": v.get("ens")} for k, v in sorted(jobs.items())},
        "skills": {str(k): {"en": v["en"], "category": v.get("category")} for k, v in sorted(skills.items())},
        "bags": {str(k): {"en": v["en"], "api": v.get("api"), "access": v.get("access")} for k, v in sorted(bags.items())},
        "slots": {str(k): {"en": v["en"]} for k, v in sorted(slots.items())},
        "elements": {str(k): {"en": v["en"]} for k, v in sorted(elements.items())},
    }
    srcs = [res_source(res_dir, n) for n in ("jobs", "skills", "bags", "slots", "elements")]
    return envelope("enums", srcs, rec, key_field=None)


def build_spells(res_dir):
    sp = load_res(res_dir, "spells")
    keys = ["id", "en", "type", "skill", "element", "mp_cost", "cast_time", "recast_id", "targets"]
    recs = []
    for k in sorted(sp):
        v = sp[k]
        r = pick(v, keys)
        r["levels"] = levels_json(v.get("levels"))
        recs.append(r)
    return envelope("spells", [res_source(res_dir, "spells")], recs)


def build_simple(res_dir, name, keys, dataset=None):
    t = load_res(res_dir, name)
    recs = [pick(t[k], keys) for k in sorted(t)]
    return envelope(dataset or name, [res_source(res_dir, name)], recs)


def load_trust_rows(tg_dir):
    rows = []
    for n in ("_part_trusts1.py", "_part_trusts2.py", "_part_trusts3.py"):
        p = pathlib.Path(tg_dir) / n
        spec = importlib.util.spec_from_file_location(n[:-3], p)
        m = importlib.util.module_from_spec(spec)
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            spec.loader.exec_module(m)
        rows += m.TRUST_ROWS
    return rows


ENRICH_FIELDS = ["role", "mainJob", "subJob", "summary", "traits", "tags", "tip", "note"]


def build_trusts(res_dir, tg_dir, report, notes_path=None):
    """Trust reference records: one per Trust spell in res (guide rows first, in guide order, then every other Trust
    spell by id). Names/ids come from res; the guide rows only supply the display vocabulary and the draft text. Draft
    text is never published on its own: a record carries role/jobs/summary/traits/tip only when the notes overlay
    (web/ref/trust_notes.json, made by tools/make_trust_notes.py) has it, joined by res spell id."""
    sp = load_res(res_dir, "spells")
    by_name = {}
    for k, v in sp.items():
        if v.get("type") == "Trust":
            by_name.setdefault(v["en"], []).append(k)
    rows = load_trust_rows(tg_dir)
    overlay = {}
    osrc = []
    ov_prec = None
    if notes_path and pathlib.Path(notes_path).exists():
        ov = json.loads(pathlib.Path(notes_path).read_text(encoding="utf-8"))
        osrc = ov.get("sources", [])
        overlay = {r["id"]: r for r in ov.get("records", []) if isinstance(r.get("id"), int)}
        ov_prec = ov.get("precedence")
    recs = []
    for r in rows:
        name = r[0]
        ids = by_name.get(name, [])
        rid = ids[0] if len(ids) == 1 else None
        o = overlay.get(rid)
        if o:
            rec = {k: o[k] for k in ("id", "en", "role", "mainJob", "subJob", "summary", "traits", "tags", "tip", "note",
                                      "src", "unconfirmed", "page", "pageBg") if k in o}
        else:
            rec = {"id": rid, "en": name, "role": None, "mainJob": None, "subJob": None, "summary": "", "traits": [],
                   "tags": [], "tip": "", "note": "", "src": [], "unconfirmed": []}
            if rid is None:
                rec["note"] = f"name does not map to exactly one res.spells Trust ({len(ids)} matches); not joined"
                report.append(f"trusts: unmapped name {name!r} ({len(ids)} matches)")
            elif notes_path:
                report.append(f"trusts: no verified notes for {name!r} (id {rid}); published without guide text")
        recs.append(rec)
    keep = ("id", "en", "role", "mainJob", "subJob", "summary", "traits", "tags", "tip", "note", "src", "unconfirmed", "page", "pageBg")
    seen = {r["id"] for r in recs}
    for rid in sorted(k for k, v in sp.items() if v.get("type") == "Trust" and k not in seen):
        o = overlay.get(rid)
        if o:
            rec = {k: o[k] for k in keep if k in o}
        else:
            rec = {"id": rid, "en": sp[rid]["en"], "role": None, "mainJob": None, "subJob": None, "summary": "", "traits": [],
                   "tags": [], "tip": "", "note": "", "src": [], "unconfirmed": []}
            if notes_path:
                report.append(f"trusts: no notes for {sp[rid]['en']!r} (id {rid})")
        recs.append(rec)
    meta = _load_module(pathlib.Path(tg_dir) / "_part_meta.py")
    vocab = {"roles": list(meta.CATS), "tagLabels": dict(meta.TAG_LABELS),
             "note": "UI filter labels (display vocabulary, not game data)"}
    env = envelope("trusts", [res_source(res_dir, "spells")] + osrc, recs, extra={"vocab": vocab})
    if ov_prec:  # the trust text comes from the notes overlay, so its source order is the overlay's
        env["precedence"] = ov_prec
    return env


def _load_module(p):
    import contextlib, io
    spec = importlib.util.spec_from_file_location(p.stem, p)
    m = importlib.util.module_from_spec(spec)
    with contextlib.redirect_stdout(io.StringIO()):
        spec.loader.exec_module(m)
    return m



def _parse_lsb_abilities_sql(sql_path):
    import re
    """Parse LandSandBoat sql/abilities.sql for fallback job/level/addType.
    addType bitmask from LandSandBoat src/map/ability.h @ e98ccd3874d76687db7708279a88e06ceaabcf17:
      ADDTYPE_MERIT = 1, ADDTYPE_MAIN_ONLY = 4.
    """
    out = {}
    txt = pathlib.Path(sql_path).read_text(encoding="utf-8", errors="replace")
    pat = re.compile(
        r"INSERT INTO `abilities` VALUES \(\s*(\d+)\s*,\s*'[^']*'\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*(\d+)\s*,"
    )
    for m in pat.finditer(txt):
        lsb_id = int(m.group(1))
        job_id = int(m.group(2))
        level = int(m.group(3))
        add_type = int(m.group(4))
        out[lsb_id] = {"job_id": job_id, "level": level, "add_type": add_type}
    return out


def enrich_job_abilities(env, ja_sources_dir):
    """Enrich a job_abilities envelope with job_id, level, main_only, merit, and provenance.
    Prefers retail BG-Wiki snapshot (bgwiki_job_abilities.json); falls back to LandSandBoat
    abilities.sql with explicit unconfirmed markers when not confirmed by BG-Wiki.
    """
    src_dir = pathlib.Path(ja_sources_dir)
    bg_path = src_dir / "bgwiki_job_abilities.json"
    lsb_path = src_dir / "abilities.sql"
    if not bg_path.exists() and not lsb_path.exists():
        return env

    bg_by_id = {}
    bg_sources = []
    if bg_path.exists():
        bg_doc = json.loads(bg_path.read_text(encoding="utf-8"))
        for r in bg_doc.get("records", []):
            if isinstance(r.get("id"), int):
                bg_by_id[r["id"]] = r
        bg_sources = list(bg_doc.get("sources", []))
        if bg_doc.get("spLevel1Source"):
            bg_sources.append(bg_doc["spLevel1Source"])

    lsb_by_id = {}
    lsb_src_entry = None
    if lsb_path.exists():
        lsb_by_id = _parse_lsb_abilities_sql(lsb_path)
        lsb_sha = hashlib.sha256(lsb_path.read_bytes()).hexdigest()
        lsb_src_entry = {
            "id": "landsandboat-abilities",
            "kind": "sql-snapshot",
            "ref": "LandSandBoat/server sql/abilities.sql @ e98ccd3874d76687db7708279a88e06ceaabcf17",
            "fileSha256": lsb_sha,
            "retrievedAt": "2026-12-28",
        }

    # Keep only the Windower res source, then append verified BG-Wiki and LSB sources
    tgt_path = src_dir / "windower_ja_targets.json"
    tgt_by_id = {}
    if tgt_path.exists():
        tgt_by_id = json.loads(tgt_path.read_text(encoding="utf-8")).get("targetsById", {})
    base_sources = [s for s in env.get("sources", []) if s.get("kind") == "windower-res"]
    used_source_ids = set()

    for rec in env.get("records", []):
        rid = rec.get("id")
        if "targets" not in rec and str(rid) in tgt_by_id:
            rec["targets"] = int(tgt_by_id[str(rid)])
        # Clear any old enrichment fields before re-applying
        for k in ("job_id", "level", "main_only", "merit", "source", "unconfirmed"):
            rec.pop(k, None)
        bg = bg_by_id.get(rid)
        if bg is not None:
            rec["job_id"] = int(bg["job_id"])
            rec["level"] = int(bg["level"])
            rec["main_only"] = bool(bg.get("main_only", False))
            rec["merit"] = bool(bg.get("merit", False))
            rec["source"] = [bg["source"]]
            used_source_ids.add(bg["source"])
            continue

        # Fallback: LandSandBoat abilities.sql (lsb_id = windower_id - 16)
        lsb = lsb_by_id.get(rid - 16) if isinstance(rid, int) else None
        if lsb is not None and lsb["job_id"] > 0:
            lvl = lsb["level"]
            # SP abilities (recast_id == 0) have level 0 in LSB; BG-Wiki SP_Ability confirms level 1
            if lvl == 0 and rec.get("recast_id") == 0:
                lvl = 1
            elif lvl == 0:
                lvl = 1
            rec["job_id"] = lsb["job_id"]
            rec["level"] = lvl
            rec["main_only"] = bool(lsb["add_type"] & 4)
            rec["merit"] = bool(lsb["add_type"] & 1)
            rec["source"] = ["landsandboat-abilities"]
            rec["unconfirmed"] = ["job_id", "level"]
            used_source_ids.add("landsandboat-abilities")
        else:
            rec["job_id"] = None
            rec["level"] = None
            rec["main_only"] = False
            rec["merit"] = False
            rec["unconfirmed"] = ["job_id", "level"]

    extra_sources = [s for s in bg_sources if s.get("id") in used_source_ids or s.get("id") == "bg-wiki:SP_Ability"]
    if lsb_src_entry and "landsandboat-abilities" in used_source_ids:
        extra_sources.append(lsb_src_entry)
    env["sources"] = base_sources + extra_sources
    return env


def build_job_abilities(res_dir, ja_sources_dir):
    env = build_simple(res_dir, "job_abilities", ["id", "en", "type", "recast_id", "targets"])
    return enrich_job_abilities(env, ja_sources_dir)


def build_zones(res_dir):
    z = load_res(res_dir, "zones")
    recs = []
    for k in sorted(z):
        v = z[k]
        r = pick(v, ["id", "en", "search"])
        r["can_mount"] = bool(v.get("can_mount", False))
        recs.append(r)
    return envelope("zones", [res_source(res_dir, "zones")], recs)


def main(argv=None):
    ap = argparse.ArgumentParser()
    here = pathlib.Path(__file__).resolve().parent.parent
    ap.add_argument("--res", default="/workspace/ffxi/characterinfo/res")
    ap.add_argument("--trustguide", default="/workspace/ffxi/trustguide")
    ap.add_argument("--trustnotes", default=str(here / "web" / "ref" / "trust_notes.json"))
    ap.add_argument("--ja-sources", default=str(here / "tools" / "job-ability-sources"))
    ap.add_argument("--enrich-job-abilities", action="store_true", help="Re-enrich existing web/ref/job_abilities.json in place and update index.json")
    ap.add_argument("--out", default=str(here / "web" / "ref"))
    a = ap.parse_args(argv)
    if a.enrich_job_abilities:
        out_dir = pathlib.Path(a.out)
        ja_p = out_dir / "job_abilities.json"
        ja_env = json.loads(ja_p.read_text(encoding="utf-8"))
        enrich_job_abilities(ja_env, a.ja_sources)
        raw = json.dumps(ja_env, indent=1, ensure_ascii=False) + "\n"
        ja_p.write_text(raw, encoding="utf-8")
        idx_p = out_dir / "index.json"
        if idx_p.exists():
            idx = json.loads(idx_p.read_text(encoding="utf-8"))
            for d in idx.get("datasets", []):
                if d.get("file") == "job_abilities.json":
                    d["records"] = len(ja_env["records"])
                    d["sha256"] = hashlib.sha256(raw.encode("utf-8")).hexdigest()
            idx_p.write_text(json.dumps(idx, indent=1) + "\n", encoding="utf-8")
        print(f"enriched {len(ja_env['records'])} job abilities in {ja_p}")
        return
    if "priv_res" in a.res:
        sys.exit("refusing to build from a priv_res copy (stale); use the current res copy")
    index, report = [], []
    write(a.out, "enums.json", build_enums(a.res), index)
    write(a.out, "spells.json", build_spells(a.res), index)
    write(a.out, "trusts.json", build_trusts(a.res, a.trustguide, report, a.trustnotes), index)
    # trust_notes.json is the verified overlay (tools/make_trust_notes.py); build_ref only reads it and indexes it
    tn = pathlib.Path(a.trustnotes)
    if tn.exists():
        d = tn.read_text(encoding="utf-8")
        index.append({"file": "trust_notes.json", "dataset": "trust_notes", "records": len(json.loads(d)["records"]), "sha256": hashlib.sha256(d.encode("utf-8")).hexdigest()})
    write(a.out, "key_items.json", build_simple(a.res, "key_items", ["id", "en", "category"]), index)
    write(a.out, "job_abilities.json", build_job_abilities(a.res, a.ja_sources), index)
    write(a.out, "job_traits.json", build_simple(a.res, "job_traits", ["id", "en"]), index)
    write(a.out, "weapon_skills.json", build_simple(a.res, "weapon_skills", ["id", "en", "skill", "element"]), index)
    write(a.out, "zones.json", build_zones(a.res), index)
    # web/ref/travel/ belongs to Route Navigator (tools/build_catalogs.py) and web/ref/lineups/ to the lineup spec
    # (tools/lineups/): this tool never writes, cleans or deletes either folder.
    spells_src = res_source(a.res, "spells")
    idx = {"schema": "ffxi-ref-index/1", "generatedAt": now_iso(), "generator": GEN,
           "resCopy": {"dir": a.res, "spellsSha256": spells_src["fileSha256"], "spellsDate": spells_src["retrievedAt"]},
           "datasets": index, "report": report}
    (pathlib.Path(a.out) / "index.json").write_text(json.dumps(idx, indent=1) + "\n", encoding="utf-8")
    for line in report:
        print("REPORT", line)
    print(f"built {len(index)} datasets into {a.out}")


if __name__ == "__main__":
    main()
