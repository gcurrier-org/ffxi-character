#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""datnames: extract FFXI mission and quest log titles from YOUR OWN client DATs (read-only).

Usage (Windows, PowerShell):
  py extract.py --ffxi "C:\\Program Files (x86)\\PlayOnline\\SquareEnix\\FINAL FANTASY XI" --out out ^
     [--compare-names <path>\\ci_names.lua --compare-overrides <path>\\ci_name_overrides.lua]

Writes into --out (never into the game or Windower folders):
  res/quests.lua, res/missions.lua      Windower res-style tables (id = log*10000 + index)
  json/quests.json, json/missions.json  JSON mirrors of the res tables (for the site)
  json/names.json                       {quests:{log:{bit:name}}, missions:{log:{id:name}}} (ci_names shape)
  ci_names.lua                          drop-in candidate for addons/characterinfo/ci_names.lua
  ci_name_overrides.candidate.lua       proposed slimmed overrides (only with --compare-overrides)
  REPORT.md, report.json                diff vs the current tables (only with --compare-*)
  dat-manifest.json                     which DAT files were read, with SHA256
"""
import argparse, datetime, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from datnames import __version__, ffxipath, tables, extract, emit, compare, lualit, report

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--ffxi", help="FINAL FANTASY XI folder (has VTABLE.DAT, FTABLE.DAT, ROM..ROM9)")
    src.add_argument("--dat-copy", help="folder holding copies laid out as ROM/<dir>/<file>.DAT (tests)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--compare-names")
    ap.add_argument("--compare-overrides")
    a = ap.parse_args(argv)

    if a.ffxi:
        files = ffxipath.FfxiFiles(a.ffxi)
        bad = [(t[4], files.relpath(t[4]), t[5]) for t in tables.all_tables() if files.relpath(t[4]) != t[5]]
        for fid, got, exp in bad:
            print("NOTE: file id %d resolves to %s (registry says %s); reading the resolved file." % (fid, got, exp))
    else:
        files = ffxipath.DirectFiles(a.dat_copy, tables.idmap())

    out = os.path.abspath(a.out)
    for d in ("", "res", "json"):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    tabs = extract.read_all(files)
    maps = extract.name_maps(tabs)
    now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    prov = ["Generated %s from %s." % (now, "the FFXI client folder" if a.ffxi else "DAT copies"),
            "Sources: d_msg tables " + ", ".join("%s" % t["path"] for t in tabs) + " (SHA256 in dat-manifest.json)."]

    manifest = {"generator": "datnames " + __version__, "generated": now,
                "files": [{k: t[k] for k in ("kind", "log", "area", "fileId", "path", "sha256")} | {"rows": t["header"]["count"]} for t in tabs]}
    emit.write_json(os.path.join(out, "dat-manifest.json"), manifest)

    qs, ms = emit.res_entries(tabs, "quests"), emit.res_entries(tabs, "missions")
    emit.write_res_lua(os.path.join(out, "res", "quests.lua"), "Quests", qs, prov)
    emit.write_res_lua(os.path.join(out, "res", "missions.lua"), "Missions", ms, prov)
    emit.write_json(os.path.join(out, "json", "quests.json"), {"generated": now, "idScheme": "log*10000+index", "quests": qs})
    emit.write_json(os.path.join(out, "json", "missions.json"), {"generated": now, "idScheme": "log*10000+index", "missions": ms})

    current = lualit.load_file(a.compare_names)[0] if a.compare_names else {"quests": {}, "missions": {}}
    names, held = emit.candidate_names(maps, current)
    emit.write_ci_names(os.path.join(out, "ci_names.lua"), names, prov)
    emit.write_mission_order(os.path.join(out, "ci_mission_order.lua"), emit.mission_order(tabs), prov)
    emit.write_json(os.path.join(out, "json", "names.json"),
                    {"generated": now, "quests": {str(l): {str(i): n for i, n in sorted(m.items())} for l, m in sorted(names["quests"].items())},
                     "missions": {str(l): {str(i): n for i, n in sorted(m.items())} for l, m in sorted(names["missions"].items())},
                     "relocated": maps["relocated"]})

    print("quests: %d res entries; missions: %d res entries" % (len(qs), len(ms)))
    if a.compare_names:
        ovr = lualit.load_file(a.compare_overrides)[0] if a.compare_overrides else {}
        rep = compare.compare(maps, current, ovr)
        kept, rel = ({}, [])
        if a.compare_overrides:
            kept, rel = emit.write_overrides_candidate(os.path.join(out, "ci_name_overrides.candidate.lua"), ovr, maps, prov)
        meta = {"generated": now, "generator": "datnames " + __version__,
                "compared with": "%s; %s" % (a.compare_names, a.compare_overrides or "(no overrides)")}
        report.write(os.path.join(out, "REPORT.md"), tabs, maps, rep, held, kept, rel, meta)
        emit.write_json(os.path.join(out, "report.json"), {"comparison": rep, "heldBack": held})
        b = sum(s["both"] for k in ("quests", "missions") for s in rep[k].values())
        g = sum(s["agree"] for k in ("quests", "missions") for s in rep[k].values())
        print("agreement with current ci_names: %d/%d shared ids" % (g, b))
    print("wrote", out)

if __name__ == "__main__":
    main()
