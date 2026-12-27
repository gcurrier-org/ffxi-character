# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Site 1.5.2 browser checks: Stats > Spells tab (Usable By column, main-job-only auto-open, sorting, element filter).
Needs the server on 127.0.0.1:8765 (or FFXI_SITE_BASE) with Scratcht's data. Run: python e2e_spells_v152.py"""
import os
from playwright.sync_api import sync_playwright

BASE = os.environ.get("FFXI_SITE_BASE", "http://127.0.0.1:8765")
results = []

def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (("  -- " + str(detail)) if detail and not cond else ""))

PANEL = ".tabpanel .tabpanel"

def groups(pg):
    return pg.evaluate("""() => [...document.querySelectorAll('details.spell-job')].map(d => ({
        open: d.open, sum: d.querySelector('summary').textContent.trim(),
        rows: [...d.querySelectorAll('tbody tr')].map(tr => [...tr.children].map(td => td.textContent.trim()))}))""")

JOB_IDS = {"WAR": 1, "MNK": 2, "WHM": 3, "BLM": 4, "RDM": 5, "THF": 6, "PLD": 7, "DRK": 8, "BST": 9, "BRD": 10, "RNG": 11,
           "SAM": 12, "NIN": 13, "DRG": 14, "SMN": 15, "BLU": 16, "COR": 17, "PUP": 18, "DNC": 19, "SCH": 20, "GEO": 21, "RUN": 22}

def ukey(text):
    """Usable By order: shown list, level then job id."""
    return tuple((int(p.split()[1]), JOB_IDS[p.split()[0]]) for p in text.split(" · "))

def main():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 1280, "height": 900})
        pg = ctx.new_page()
        errs, data_reqs, inline = [], [], []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("request", lambda r: data_reqs.append(r.url) if "/data/" in r.url else None)
        pg.goto(BASE + "/stats.html?c=scratcht", wait_until="networkidle")
        pg.evaluate("localStorage.clear()")
        pg.goto(BASE + "/stats.html?c=scratcht#spells/unlearned", wait_until="networkidle")
        pg.wait_for_selector("details.spell-job")
        pg.wait_for_timeout(300)
        check("footer shows v1.5.2", "v1.5.2" in pg.locator("footer.foot").inner_text())

        g = groups(pg)
        by = {x["sum"].split(" (")[1].split(")")[0]: x for x in g}
        opened = [k for k, x in by.items() if x["open"]]
        check("unlearned: only the main job (RDM) is open", opened == ["RDM"], str(opened))
        check("unlearned: other jobs with spells at or under level stay collapsed but present",
              all(k in by and not by[k]["open"] for k in ("WHM", "BLM", "NIN")), str(list(by)))
        for job, want in (("RDM", "25 at or under level"), ("BLM", "21 at or under level"), ("WHM", "13 at or under level"), ("NIN", "14 at or under level")):
            check(f"unlearned: {job} summary says {want}", want in by.get(job, {}).get("sum", ""), by.get(job, {}).get("sum"))
        heads = pg.evaluate("() => [...document.querySelectorAll('details.spell-job')[0].querySelectorAll('thead th')].map(t => t.textContent.trim())")
        check("unlearned: columns keep Category and add Usable By", heads == ["Learn level", "Spell", "Category", "Usable By", "Element", "MP", ""], str(heads))
        rdm = by["RDM"]["rows"]
        ice = next((r for r in rdm if r[1] == "Ice Spikes"), None)
        check("unlearned: Usable By lists every job with its level (Ice Spikes)", ice and ice[3] == "BLM 20 · RDM 40 · SCH 50 · RUN 65", str(ice))
        levels = [int(r[0]) for r in rdm]
        check("unlearned: default order is Learn level ascending", levels == sorted(levels), str(levels))

        # sorting
        tbl = pg.locator("details.spell-job[open] table.data")
        tbl.locator("th", has_text="Learn level").click()
        rows = groups(pg)
        rdm = next(x for x in rows if x["open"])["rows"]
        levels = [int(r[0]) for r in rdm]
        check("sort: clicking Learn level again reverses to descending", levels == sorted(levels, reverse=True), str(levels))
        check("sort: job stays open after sorting", sum(1 for x in rows if x["open"]) == 1)
        tbl.locator("th", has_text="Usable By").click()
        rows = groups(pg)
        rdm = next(x for x in rows if x["open"])["rows"]
        keys = [ukey(r[3]) for r in rdm]
        check("sort: Usable By ascending orders by the shown job list", keys == sorted(keys), str([r[3] for r in rdm][:8]))
        check("sort: Usable By header reports ascending", tbl.locator("th", has_text="Usable By").get_attribute("aria-sort") == "ascending")
        tbl.locator("th", has_text="Usable By").click()
        rdm = next(x for x in groups(pg) if x["open"])["rows"]
        keys = [ukey(r[3]) for r in rdm]
        check("sort: Usable By descending", keys == sorted(keys, reverse=True), str([r[3] for r in rdm][:8]))

        # tie-break: back to Learn level ascending; rows with the same learn level follow Usable By order
        tbl.locator("th", has_text="Learn level").click()
        if tbl.locator("th", has_text="Learn level").get_attribute("aria-sort") != "ascending":
            tbl.locator("th", has_text="Learn level").click()
        rdm = next(x for x in groups(pg) if x["open"])["rows"]
        ties_ok, ties = True, 0
        for a, c in zip(rdm, rdm[1:]):
            if a[0] == c[0]:
                ties += 1
                ka, kc = ukey(a[3]), ukey(c[3])
                ties_ok = ties_ok and ka <= kc
        check("sort: Learn level ties are broken by Usable By", ties_ok, f"{ties} ties")

        # expand/collapse kept across filtering
        pg.locator("details.spell-job summary", has_text="Black Mage (BLM)").click()
        sel = pg.locator("select[aria-label='Filter unlearned spells by element']")
        opts = sel.locator("option").all_inner_texts()
        check("filter: unlearned element options are All plus the elements present", opts[0] == "All" and len(opts) > 2 and len(set(opts)) == len(opts), str(opts))
        pick = "Fire" if "Fire" in opts else opts[1]
        sel.select_option(pick)
        pg.wait_for_timeout(200)
        rows = groups(pg)
        opened = sorted(x["sum"].split(" (")[1].split(")")[0] for x in rows if x["open"])
        check("filter: expanded/collapsed state kept (RDM and BLM open)", opened == ["BLM", "RDM"], str(opened))
        bad = [r for x in rows for r in x["rows"] if len(r) > 4 and r[4] != pick and r[1] != "No unlearned spells of this element for this job."]
        check(f"filter: every visible unlearned row is {pick}", not bad, str(bad[:3]))
        blm = next(x for x in rows if "(BLM)" in x["sum"])
        check("filter: job summary shows the filtered count", f" unlearned ({pick})" in blm["sum"], blm["sum"])
        sel.select_option("")
        pg.wait_for_timeout(200)
        rows = groups(pg)
        blm = next(x for x in rows if "(BLM)" in x["sum"])
        check("filter: All restores every row", blm["rows"] and len(blm["rows"]) == 59 and "59 unlearned" in blm["sum"], blm["sum"])

        # learned category tabs
        pg.click("[role=tab][data-tab=whitemagic]")
        pg.wait_for_timeout(300)
        csel = pg.locator(PANEL + " select[aria-label='Filter White Magic by element']")
        check("learned: White Magic has an element filter", csel.count() == 1)
        total = pg.locator(PANEL + " table.data tbody tr").count()
        copts = csel.locator("option").all_inner_texts()
        check("learned: options are All plus elements present", copts[0] == "All" and len(copts) > 1, str(copts))
        csel.select_option(copts[1])
        pg.wait_for_timeout(200)
        shown = pg.evaluate("() => [...document.querySelectorAll('.tabpanel .tabpanel table.data tbody tr')].map(tr => tr.children[2]?.textContent.trim())")
        check(f"learned: White Magic filtered to {copts[1]}", 0 < len(shown) < total and all(e == copts[1] for e in shown), f"{len(shown)} of {total}: {sorted(set(shown))}")
        heads = pg.evaluate("() => [...document.querySelectorAll('.tabpanel .tabpanel table.data thead th')].map(t => t.textContent.trim())")
        check("learned: columns unchanged", heads == ["Spell", "Level · job", "Element", "MP", "Cast time"], str(heads))
        csel.select_option("")
        pg.wait_for_timeout(200)
        check("learned: All restores the rows", pg.locator(PANEL + " table.data tbody tr").count() == total)

        # the tab panels (fit height) and the campaign ticker set style properties from script; nothing in the Spells tab may add more
        inline = pg.evaluate("() => [...document.querySelectorAll('[style]')].map(e => e.tagName + '.' + e.className)")
        check("no inline style attributes in the Spells tab (CSP)", all(x in ("DIV.tabpanel fit", "UL.ticker-track") for x in inline), str(inline))
        check("no script or console errors", not errs, "; ".join(errs))
        check("zero /data/* requests", not data_reqs, str(data_reqs))
        b.close()
    n = sum(1 for r in results if r[1])
    print(f"spells v1.5.2 e2e: {n}/{len(results)} passed")

if __name__ == "__main__":
    main()
