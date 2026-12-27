#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Site 1.5.2 browser checks: Stats > Spells tab (Usable By column, main-job-only auto-open, sorting, element filter).
Self-contained: starts its own server on a free port with a synthetic character fixture built from
tests/fixtures/data plus the repo's spell reference data. Run: python e2e_spells_v152.py"""
import copy
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from playwright.sync_api import sync_playwright

SITE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
WEB = os.path.join(SITE, "web")
FIX = os.path.join(SITE, "tests", "fixtures", "data")

passed = 0
failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("PASS", name)
    else:
        failed += 1
        print("FAIL:", name, detail)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def save(p, obj):
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=2)


PANEL = ".tabpanel .tabpanel"


def groups(pg):
    return pg.evaluate("""() => [...document.querySelectorAll('details.spell-job')].map(d => ({
        open: d.open, sum: d.querySelector('summary').textContent.trim(),
        rows: [...d.querySelectorAll('tbody tr')].map(tr => [...tr.children].map(td => td.textContent.trim()))}))""")


def abbr_of(sum_text):
    return sum_text.split(" (")[1].split(")")[0]


def build_fixture(tmp):
    """Two synthetic characters copied from the Testchar fixture:
    testchar: main BLM 50; learned = every non-Trust spell whose id is not divisible by 3.
    plddone:  main PLD 50; learned = the same plus every spell PLD learns, so PLD has no unlearned spells."""
    droot = os.path.join(tmp, "data")
    shutil.copytree(FIX, droot)
    spells = load(os.path.join(WEB, "ref", "spells.json"))
    enums = load(os.path.join(WEB, "ref", "enums.json"))
    jobs = enums["records"]["jobs"]
    recs = [r for r in spells["records"] if r.get("type") != "Trust"]
    learned = sorted(r["id"] for r in recs if r["id"] % 3 != 0)
    pld_ids = sorted(r["id"] for r in recs if "7" in (r.get("levels") or {}))
    levels = {"WHM": 40, "BLM": 50, "RDM": 60, "NIN": 30}

    base_status = load(os.path.join(droot, "Testchar-data", "status.json"))
    base_spells = load(os.path.join(droot, "Testchar-data", "spells.json"))

    def job_levels():
        out = []
        for jid, j in sorted(jobs.items(), key=lambda kv: int(kv[0])):
            out.append({"abbr": j["abbr"], "id": int(jid), "level": levels.get(j["abbr"], 0)})
        return out

    def write_char(folder, key, name, main, learned_ids):
        d = os.path.join(droot, folder)
        if not os.path.isdir(d):
            shutil.copytree(os.path.join(droot, "Testchar-data"), d)
        st = copy.deepcopy(base_status)
        st["character"] = {"key": key, "name": name}
        mj = jobs[str(main)]
        st["mainJob"] = {"abbr": mj["abbr"], "id": main, "level": levels.get(mj["abbr"], 50), "name": mj["en"]}
        st["jobLevels"] = job_levels()
        if main == 7:
            st["mainJob"]["level"] = 50
            for jl in st["jobLevels"]:
                if jl["id"] == 7:
                    jl["level"] = 50
        save(os.path.join(d, "status.json"), st)
        sp = copy.deepcopy(base_spells)
        sp["character"] = {"key": key, "name": name}
        sp["spellIds"] = learned_ids
        save(os.path.join(d, "spells.json"), sp)
        man = load(os.path.join(d, "manifest.json"))
        man["character"] = {"key": key, "name": name}
        save(os.path.join(d, "manifest.json"), man)
        return st["mainJob"]

    chars = load(os.path.join(droot, "characters.json"))
    template = chars["characters"][0]
    m1 = write_char("Testchar-data", "testchar", "Testchar", 4, learned)
    m2 = write_char("Plddone-data", "plddone", "Plddone", 7, sorted(set(learned) | set(pld_ids)))
    c1 = copy.deepcopy(template)
    c1.update({"dataDir": "Testchar-data", "key": "testchar", "name": "Testchar", "manifest": "Testchar-data/manifest.json", "mainJob": m1})
    c2 = copy.deepcopy(template)
    c2.update({"dataDir": "Plddone-data", "key": "plddone", "name": "Plddone", "manifest": "Plddone-data/manifest.json", "mainJob": m2})
    chars["characters"] = [c1, c2]
    save(os.path.join(droot, "characters.json"), chars)
    return droot, spells, enums


def usable_text(rec, jobs):
    jl = sorted(((int(j), l) for j, l in (rec.get("levels") or {}).items()), key=lambda x: (x[1], x[0]))
    return " · ".join(f"{jobs[str(j)]['abbr']} {l}" for j, l in jl)


def main():
    tmp = tempfile.mkdtemp(prefix="ffxi-e2e-spells-")
    proc = None
    try:
        droot, spells, enums = build_fixture(tmp)
        job_ids = {j["abbr"]: int(k) for k, j in enums["records"]["jobs"].items()}
        by_name = {}
        for r in spells["records"]:
            if r.get("type") != "Trust":
                by_name.setdefault(r["en"], r)
        port = free_port()
        cfg = {"host": "127.0.0.1", "port": port, "dataRoot": droot, "webRoot": WEB,
               "campaignTicker": False, "autoImportOnStartup": True, "archiveImportedLogs": False}
        cfg_p = os.path.join(tmp, "cfg.json")
        save(cfg_p, cfg)
        proc = subprocess.Popen([sys.executable, os.path.join(SITE, "server", "server.py"), "--config", cfg_p, "--no-browser"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                    break
            except OSError:
                time.sleep(0.15)
        base = f"http://127.0.0.1:{port}"

        def ukey(text):
            return tuple((int(p.split()[1]), job_ids[p.split()[0]]) for p in text.split(" · "))

        with sync_playwright() as p:
            kw = {"executable_path": "/usr/bin/google-chrome", "args": ["--no-sandbox"]} if os.path.exists("/usr/bin/google-chrome") else {}
            br = p.chromium.launch(**kw)
            ctx = br.new_context(viewport={"width": 1280, "height": 900})
            pg = ctx.new_page()
            errs, data_reqs = [], []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
            pg.on("request", lambda r: data_reqs.append(r.url) if "/data/" in r.url else None)
            pg.goto(base + "/stats.html?c=testchar", wait_until="networkidle")
            pg.evaluate("localStorage.clear()")
            pg.goto(base + "/stats.html?c=testchar#spells/unlearned", wait_until="networkidle")
            pg.wait_for_selector("details.spell-job", timeout=15000)
            pg.wait_for_timeout(300)
            check("footer shows v1.5.2", "v1.5.2" in pg.locator("footer.foot").inner_text())

            # 2. only the main job opens
            g = groups(pg)
            by = {abbr_of(x["sum"]): x for x in g}
            opened = [k for k, x in by.items() if x["open"]]
            check("unlearned: only the main job (BLM) is open", opened == ["BLM"], str(opened))
            others_marked = [k for k, x in by.items() if k != "BLM" and "at or under level" in x["sum"]]
            check("unlearned: other jobs with spells at or under level stay collapsed but present",
                  len(others_marked) >= 1 and all(not by[k]["open"] for k in others_marked), str(others_marked))
            collapsed = next((k for k, x in by.items() if not x["open"]), None)
            pg.locator("details.spell-job summary", has_text=f"({collapsed})").click()
            check("unlearned: a collapsed job can still be expanded", any(abbr_of(x["sum"]) == collapsed and x["open"] for x in groups(pg)))
            pg.locator("details.spell-job summary", has_text=f"({collapsed})").click()

            # 1. Usable By column
            heads = pg.evaluate("() => [...document.querySelectorAll('details.spell-job')[0].querySelectorAll('thead th')].map(t => t.textContent.trim())")
            check("unlearned: columns keep Category and add Usable By", heads == ["Learn level", "Spell", "Category", "Usable By", "Element", "MP", ""], str(heads))
            all_rows = [r for x in groups(pg) for r in x["rows"] if len(r) > 4]
            wrong = [r for r in all_rows if r[1] not in by_name or r[3] != usable_text(by_name[r[1]], enums["records"]["jobs"])]
            check("unlearned: Usable By lists every job with its level, as in the reference data", all_rows and not wrong, str(wrong[:3]))
            check("unlearned: some spells are usable by several jobs", any(" · " in r[3] for r in all_rows))
            blm = by["BLM"]["rows"]
            lv = [int(r[0]) for r in blm]
            check("unlearned: default order is Learn level ascending", lv == sorted(lv), str(lv))

            # 3. sorting
            tbl = pg.locator("details.spell-job[open] table.data")
            tbl.locator("th", has_text="Learn level").click()
            rows = groups(pg)
            blm = next(x for x in rows if abbr_of(x["sum"]) == "BLM")["rows"]
            lv = [int(r[0]) for r in blm]
            check("sort: clicking Learn level again reverses to descending", lv == sorted(lv, reverse=True), str(lv))
            check("sort: open jobs stay open after sorting", sorted(abbr_of(x["sum"]) for x in rows if x["open"]) == ["BLM"])
            tbl.locator("th", has_text="Usable By").click()
            blm = next(x for x in groups(pg) if abbr_of(x["sum"]) == "BLM")["rows"]
            keys = [ukey(r[3]) for r in blm]
            check("sort: Usable By ascending orders by the shown job list", keys == sorted(keys), str([r[3] for r in blm][:8]))
            check("sort: Usable By header reports ascending", tbl.locator("th", has_text="Usable By").get_attribute("aria-sort") == "ascending")
            tbl.locator("th", has_text="Usable By").click()
            blm = next(x for x in groups(pg) if abbr_of(x["sum"]) == "BLM")["rows"]
            keys = [ukey(r[3]) for r in blm]
            check("sort: Usable By descending", keys == sorted(keys, reverse=True), str([r[3] for r in blm][:8]))
            tbl.locator("th", has_text="Learn level").click()
            if tbl.locator("th", has_text="Learn level").get_attribute("aria-sort") != "ascending":
                tbl.locator("th", has_text="Learn level").click()
            blm = next(x for x in groups(pg) if abbr_of(x["sum"]) == "BLM")["rows"]
            ties_ok, ties = True, 0
            for a, c in zip(blm, blm[1:]):
                if a[0] == c[0]:
                    ties += 1
                    ties_ok = ties_ok and ukey(a[3]) <= ukey(c[3])
            check("sort: Learn level ties are broken by Usable By", ties_ok and ties > 0, f"{ties} ties")

            # 4. element filter, unlearned
            pg.locator("details.spell-job summary", has_text="(WHM)").click()
            sel = pg.locator("select[aria-label='Filter unlearned spells by element']")
            opts = sel.locator("option").all_inner_texts()
            present = sorted({r[4] for x in groups(pg) for r in x["rows"] if len(r) > 4})
            check("filter: unlearned element options are All plus the elements present",
                  opts[0] == "All" and len(opts) > 2 and sorted(opts[1:]) == present, f"{opts} vs {present}")
            pick = "Fire" if "Fire" in opts else opts[1]
            before = {abbr_of(x["sum"]): len(x["rows"]) for x in groups(pg)}
            sel.select_option(pick)
            pg.wait_for_timeout(200)
            rows = groups(pg)
            opened = sorted(abbr_of(x["sum"]) for x in rows if x["open"])
            check("filter: expanded/collapsed state kept (BLM and WHM open)", opened == ["BLM", "WHM"], str(opened))
            bad = [r for x in rows for r in x["rows"] if len(r) > 4 and r[4] != pick]
            fewer = any(len(x["rows"]) < before[abbr_of(x["sum"])] for x in rows)
            check(f"filter: every visible unlearned row is {pick}, and some rows are hidden", not bad and fewer, str(bad[:3]))
            whm = next(x for x in rows if "(WHM)" in x["sum"])
            check("filter: job summary shows the filtered count", f" unlearned ({pick})" in whm["sum"], whm["sum"])
            sel.select_option("")
            pg.wait_for_timeout(200)
            after = {abbr_of(x["sum"]): len(x["rows"]) for x in groups(pg)}
            check("filter: All restores every row", after == before, f"{after} vs {before}")

            # 4. element filter, learned category tab
            pg.click("[role=tab][data-tab=whitemagic]")
            pg.wait_for_timeout(300)
            csel = pg.locator(PANEL + " select[aria-label='Filter White Magic by element']")
            check("learned: White Magic has an element filter", csel.count() == 1)
            total = pg.locator(PANEL + " table.data tbody tr").count()
            copts = csel.locator("option").all_inner_texts()
            lpresent = sorted(set(pg.evaluate("() => [...document.querySelectorAll('.tabpanel .tabpanel table.data tbody tr')].map(tr => tr.children[2]?.textContent.trim())")))
            check("learned: options are All plus elements present", copts[0] == "All" and len(copts) > 1 and sorted(copts[1:]) == lpresent, f"{copts} vs {lpresent}")
            csel.select_option(copts[1])
            pg.wait_for_timeout(200)
            shown = pg.evaluate("() => [...document.querySelectorAll('.tabpanel .tabpanel table.data tbody tr')].map(tr => tr.children[2]?.textContent.trim())")
            check(f"learned: White Magic filtered to {copts[1]}", 0 < len(shown) < total and all(e == copts[1] for e in shown), f"{len(shown)} of {total}: {sorted(set(shown))}")
            heads = pg.evaluate("() => [...document.querySelectorAll('.tabpanel .tabpanel table.data thead th')].map(t => t.textContent.trim())")
            check("learned: columns unchanged", heads == ["Spell", "Level · job", "Element", "MP", "Cast time"], str(heads))
            csel.select_option("")
            pg.wait_for_timeout(200)
            check("learned: All restores the rows", pg.locator(PANEL + " table.data tbody tr").count() == total)

            inline = pg.evaluate("() => [...document.querySelectorAll('[style]')].map(e => e.tagName + '.' + e.className)")
            check("no inline style attributes in the Spells tab (CSP)", all(x in ("DIV.tabpanel fit", "UL.ticker-track") for x in inline), str(inline))

            # 2. main job with no unlearned spells: none opens
            pg.goto(base + "/stats.html?c=plddone#spells/unlearned", wait_until="networkidle")
            pg.wait_for_selector("details.spell-job", timeout=15000)
            pg.wait_for_timeout(300)
            g = groups(pg)
            names = [abbr_of(x["sum"]) for x in g]
            check("no unlearned spells for the main job: PLD has no group", "PLD" not in names and len(names) > 0, str(names))
            check("no unlearned spells for the main job: no job opens", not any(x["open"] for x in g), str([abbr_of(x["sum"]) for x in g if x["open"]]))

            check("no script or console errors", not errs, "; ".join(errs))
            check("zero /data/* requests", not data_reqs, str(data_reqs))
            br.close()
    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"e2e_spells_v152: {passed}/{passed + failed} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
