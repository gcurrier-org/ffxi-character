# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser checks for the Recipes page (site 0.8.0, 0.8.1, 0.8.2): ten tabs, recipes grouped by level (the default view, with
the other sorts as alternatives), the character's skill against each level, the copy command, search with highlighting,
the filters, equipment stats in the details, the read-only /api/recipes endpoints (ref.db), the selected recipe and the
list scroll position kept across a live redraw, and that the page asks for nothing outside 127.0.0.1 (it works offline).
0.8.2: tolerance tier badges, success and HQ estimates, the Image Support toggle (persisted), "Have materials", the
"In skill-up range" view, the rank cap from skills.json (fixture: Cooking 10 at the Amateur cap; live 0.2.3 data has no
rank, which checks the fallback), the Craft addon delay note and the rule credits.
0.8.3: the "Requires the Windower Craft addon" note, the key item against key_items.json, HQ results (with an HQ item's
stats), desynthesis, the ingredient tree (nested recipe, alternatives), the shopping list (synths, clusters, whole tree)
and where the materials come from (BG-Wiki confirmed, LandSandBoat labelled as emulator data).
Default: starts its own server on a temporary copy of the Testchar fixture (Alchemy 7, Cooking 10).
FFXI_SITE_BASE=http://127.0.0.1:8765 FFXI_RECIPES_CHAR=scratcht FFXI_RECIPES_ALCHEMY=9 runs it against a running server
with real data instead (read-only: the live-redraw checks, which write a data file, run only on the fixture). Dev tool, box only."""
import json, os, re, shutil, sys
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from e2e_autorefresh import start_server  # noqa: E402
from e2e_partial_refresh import write_section  # noqa: E402

# the group headers of a tab's list, in order: data-level ("1", "2", ... or "unconfirmed"), shown or not, and the
# keys of the recipes under each one
GROUPS_JS = """(id) => { const out = []; let cur = null;
  for (const n of document.getElementById(id).children) {
    if (n.classList.contains('recipe-group-head')) { cur = { level: n.dataset.level, hidden: n.hidden, count: +n.querySelector('.count').textContent, keys: [], names: [], shown: 0 }; out.push(cur); }
    else if (n.classList.contains('recipe-item') && cur) { cur.keys.push(n.dataset.key); cur.names.push(n.querySelector('.recipe-name').textContent); if (!n.hidden) cur.shown++; }
  }
  for (const g of out) g.sorted = g.names.every((x, i) => i === 0 || g.names[i - 1].localeCompare(x) <= 0);
  return out; }"""

SORTED_JS = "(id) => { const n = [...document.querySelectorAll('#' + id + ' .recipe-item .recipe-name')].map((x) => x.textContent); return n.every((x, i) => i === 0 || n[i - 1].localeCompare(x) <= 0); }"

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))


CRAFT_ADDON_NOTE = "Requires the Windower Craft addon."
CRAFT_DELAY_NOTE = "Craft addon waits 24 s between synths by default (minimum 11): //craft delay N. It resets to 24 when the addon reloads."


def tier_label(d):
    return ("Easy" if d <= -11 else "Capped skill-up" if d <= 0 else "Skill-up range" if d <= 5 else "Risky" if d <= 9
            else "Too far" if d <= 27 else "Can't attempt")


def success(d):
    return 95 if d <= 0 else max(0, 95 - 10 * d)


TABS = ["Woodworking", "Smithing", "Goldsmithing", "Clothcraft", "Leathercraft", "Bonecraft", "Alchemy", "Cooking", "Multi-Discipline", "Special"]


def main():
    base = os.environ.get("FFXI_SITE_BASE")
    char = os.environ.get("FFXI_RECIPES_CHAR", "testchar")
    alch = os.environ.get("FFXI_RECIPES_ALCHEMY", "7")
    srv = tmp = _root = None
    if not base:
        srv, tmp, _root = start_server()
        base = f"http://127.0.0.1:{srv.port}"
    outside = []
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 1280, "height": 900})
            ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)

            def guard(route):
                if urlparse(route.request.url).hostname not in ("127.0.0.1", "localhost"):
                    outside.append(route.request.url)
                    return route.abort()
                return route.continue_()
            ctx.route("**/*", guard)
            rp = ctx.new_page()
            errors = []
            rp.on("pageerror", lambda e: errors.append(str(e)))
            rp.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            rp.goto(f"{base}/recipes.html?c={char}#alchemy", wait_until="networkidle")
            rp.wait_for_selector("#recipe-list-alchemy .recipe-item")
            rp.wait_for_selector("#recipe-detail-alchemy .recipe-card[data-loaded='1']")
            check("recipes: ten tabs, no All tab", rp.locator(".tab-btn .tab-label").all_inner_texts() == TABS,
                  str(rp.locator(".tab-btn .tab-label").all_inner_texts()))
            check("recipes: Recipes is in the top navigation", rp.locator("nav a[href^='recipes.html']").count() == 1)
            head = rp.inner_text("main")
            check(f"recipes: crafting skills from skills.json in the header (Alchemy {alch})", f"Alchemy {alch}" in head and "Cooking 10" in head, head[:300])
            # ---- grouped by level (site 0.8.1): the default view
            api = rp.evaluate("async () => { const r = await fetch('/api/recipes'); return { status: r.status, body: await r.json() }; }")
            recs = {r["key"]: r for r in api["body"].get("records", [])}
            check("recipes: /api/recipes answers from ref.db (no recipes.json)", api["status"] == 200 and len(recs) > 4000
                  and ctx.request.get(f"{base}/ref/recipes.json").status == 404, str(api["status"]))
            check("recipes: 'Grouped by level' is the default sort", rp.input_value("#recipe-sort") == "group"
                  and rp.locator("#recipe-sort option").all_inner_texts()[0] == "Grouped by level", rp.input_value("#recipe-sort"))
            order_ok, unconf_last, names_ok, bad = True, True, True, []
            for tab in ("woodworking", "smithing", "goldsmithing", "clothcraft", "leathercraft", "bonecraft", "alchemy", "cooking", "multi"):
                rp.click(f"[role=tab][data-tab='{tab}']")
                rp.wait_for_selector(f"#recipe-list-{tab} .recipe-group-head")
                gs = rp.evaluate(GROUPS_JS, f"recipe-list-{tab}")
                lv = [g["level"] for g in gs]
                nums = [int(x) for x in lv if x != "unconfirmed"]
                order_ok &= nums == sorted(nums) and len(set(nums)) == len(nums)
                unconf_last &= "unconfirmed" not in lv or lv.index("unconfirmed") == len(lv) - 1
                for g in gs:
                    names_ok &= g["sorted"]
                    for k in g["keys"]:
                        r = recs[k]
                        lvls = [c["level"] for c in r["crafts"]]
                        want = None if (r["tab"] == "special" or not lvls or any(x is None for x in lvls) or r.get("unconfirmed")) else (max(lvls) if tab == "multi" else lvls[0])
                        if (g["level"] == "unconfirmed" and want is not None and r["groupLevel"] is not None) or (g["level"] != "unconfirmed" and str(r["groupLevel"]) != g["level"]):
                            bad.append(f"{tab}:{k}")
                        if g["level"] != "unconfirmed" and tab == "multi" and int(g["level"]) != max(lvls):
                            bad.append(f"multi-not-highest:{k}")
            check("recipes: every craft tab and Multi-Discipline list levels in ascending order, one header per level", order_ok)
            check("recipes: the 'Unconfirmed level' group comes last", unconf_last)
            check("recipes: names are A–Z inside each level group", names_ok)
            check("recipes: each recipe sits under its level (Multi-Discipline: the highest craft level)", not bad, str(bad[:5]))
            rp.click("[role=tab][data-tab='special']")
            gs = rp.evaluate(GROUPS_JS, "recipe-list-special")
            check("recipes: Special is one 'Unconfirmed level' group", [g["level"] for g in gs] == ["unconfirmed"]
                  and "Unconfirmed level" in rp.locator("#recipe-list-special .recipe-group-head").text_content(), str([g["level"] for g in gs]))
            rp.click("[role=tab][data-tab='alchemy']")
            rp.fill("#recipe-filter-alchemy", "ink")
            rp.wait_for_timeout(200)
            gs = rp.evaluate(GROUPS_JS, "recipe-list-alchemy")
            shown = [g for g in gs if not g["hidden"]]
            check("recipes: the tab filter works in the grouped view and hides empty groups",
                  0 < len(shown) < len(gs) and all(g["shown"] > 0 and g["count"] == g["shown"] for g in shown) and all(g["shown"] == 0 for g in gs if g["hidden"]),
                  f"{len(shown)}/{len(gs)}")
            rp.fill("#recipe-filter-alchemy", "")
            rp.select_option("#recipe-sort", "name")
            rp.wait_for_timeout(200)
            flat = rp.locator("#recipe-list-alchemy .recipe-item .recipe-name").all_inner_texts()
            check("recipes: 'Name A–Z' is still there as a flat list", rp.locator("#recipe-list-alchemy .recipe-group-head").count() == 0
                  and rp.evaluate(SORTED_JS, "recipe-list-alchemy"), str(flat[:4]))
            rp.select_option("#recipe-sort", "level-asc")
            rp.wait_for_timeout(200)
            check("recipes: 'Level, low first' is still there as a flat list", rp.locator("#recipe-list-alchemy .recipe-group-head").count() == 0
                  and rp.locator("#recipe-list-alchemy .recipe-item").count() == len(flat))
            rp.select_option("#recipe-sort", "group")
            rp.wait_for_timeout(200)
            # ---- equipment stats from res (site 0.8.1)
            rp.click("[role=tab][data-tab='smithing']")
            rp.click("#recipe-list-smithing .recipe-item[data-key='Bronze Sword']")
            rp.wait_for_selector("#recipe-detail-smithing .recipe-card[data-loaded='1'] .recipe-equip")
            eq = rp.inner_text("#recipe-detail-smithing .recipe-equip")
            want = rp.evaluate("async () => (await (await fetch('/api/recipes/detail?key=Bronze%20Sword')).json()).results[0]")
            check("recipes: a crafted weapon shows level, jobs, slot, races, skill and its res description",
                  all(w in eq for w in ("Level", "Jobs", "Slot", "Races", "Skill", "Sword", str(want.get("level")), "DMG:"))
                  and (want.get("description") or "x").splitlines()[0] in eq, eq[:300])
            rp.click("[role=tab][data-tab='goldsmithing']")
            rp.fill("#recipe-filter-goldsmithing", "brass cap")
            rp.locator("#recipe-list-goldsmithing .recipe-item:not([hidden])").first.click()
            rp.wait_for_selector("#recipe-detail-goldsmithing .recipe-card[data-loaded='1'] .recipe-equip")
            eq = rp.inner_text("#recipe-detail-goldsmithing .recipe-equip")
            check("recipes: crafted armor shows its slot and DEF", "Head" in eq and "DEF:" in eq, eq[:300])
            rp.fill("#recipe-filter-goldsmithing", "")
            rp.click("[role=tab][data-tab='cooking']")
            rp.click("#recipe-list-cooking .recipe-item[data-key='Fish Mithkabob']")
            rp.wait_for_selector("#recipe-detail-cooking .recipe-card[data-loaded='1']")
            check("recipes: food has no equipment block", rp.locator("#recipe-detail-cooking .recipe-equip").count() == 0)
            rp.click("[role=tab][data-tab='alchemy']")
            rp.click("#recipe-list-alchemy .recipe-item[data-key='Black Ink']")
            rp.wait_for_selector("#recipe-detail-alchemy .recipe-card[data-loaded='1']")
            det = rp.inner_text("#recipe-detail-alchemy")
            check(f"recipes: Black Ink shows 'Alchemy {alch} / needs 4' as met", f"Alchemy {alch} / needs 4" in det and "skill too low" not in det
                  and rp.locator("#recipe-detail-alchemy .badge.tier").first.inner_text() == "Capped skill-up", det[:300])
            check("recipes: repeated ingredients are grouped with a count (Win. Tea Leaves x2)",
                  rp.locator("#recipe-detail-alchemy .recipe-ings tr", has_text="Win. Tea Leaves").count() == 1 and "2" in rp.locator("#recipe-detail-alchemy .recipe-ings tr", has_text="Win. Tea Leaves").inner_text())
            rp.click("#recipe-list-alchemy .recipe-item[data-key='Acid Baselard']")
            rp.wait_for_selector("#recipe-detail-alchemy .recipe-card[data-loaded='1']")
            det = rp.inner_text("#recipe-detail-alchemy")
            ab = recs["Acid Baselard"]
            ab_d = ab["crafts"][0]["level"] - int(alch)
            tier = rp.locator("#recipe-detail-alchemy .recipe-level .badge.tier").first
            check(f"recipes: Acid Baselard shows 'Alchemy {alch} / needs' with the tier for d={ab_d} ({tier_label(ab_d)})",
                  f"Alchemy {alch} / needs" in det and tier.inner_text() == tier_label(ab_d), det[:300])
            want = "Can't attempt" if ab_d > 27 else f"Success ~{success(ab_d)}% (estimate)"
            check("recipes: the success estimate is shown and labelled as an estimate", want in det, det[:500])
            check("recipes: the Craft addon delay note sits next to //craft make (Craft addon v1.1.3)",
                  rp.inner_text("#recipe-detail-alchemy .craft-delay") == CRAFT_DELAY_NOTE)
            rp.click("[data-act=copy-craft]")
            rp.wait_for_timeout(300)
            check("recipes: the copy button says what it copied and the clipboard has it",
                  rp.inner_text(".copy-status") == 'Copied: //craft make "Acid Baselard"' and rp.evaluate("navigator.clipboard.readText()") == '//craft make "Acid Baselard"',
                  rp.inner_text(".copy-status"))
            # ---- 0.8.3
            check("recipes: 'Requires the Windower Craft addon' sits next to //craft make, the delay note kept",
                  rp.inner_text("#recipe-detail-alchemy .craft-addon") == CRAFT_ADDON_NOTE
                  and rp.locator("#recipe-detail-alchemy .craft-cmd + .craft-addon + .craft-delay").count() == 1)
            kis = rp.evaluate("""async (c) => { const cs = await (await fetch('/data/characters.json')).json();
                const ch = (cs.characters || cs).find((x) => x.key === c); const r = await fetch('/data/' + ch.dataDir + '/key_items.json');
                return r.ok ? ((await r.json()).keyItemIds || null) : null; }""", char)
            for key, kid in (("Animal Glue 2", 2035), ("Amplifier", 2037)):
                rp.fill("#recipe-filter-alchemy", key)
                rp.click(f"#recipe-list-alchemy .recipe-item[data-key='{key}']")
                rp.wait_for_selector(f"#recipe-detail-alchemy .recipe-card[data-key='{key}'][data-loaded='1']")
                st = rp.get_attribute("#recipe-detail-alchemy .recipe-keyitem", "data-state")
                want = "unknown" if kis is None else ("have" if kid in kis else "missing")
                check(f"recipes: {key} needs key item {kid}; the page says '{want}' from key_items.json", st == want, f"{st} vs {want}")
            check("recipes: a key item LandSandBoat alone gives is marked unconfirmed (Amplifier)",
                  "unconfirmed" in rp.inner_text("#recipe-detail-alchemy .recipe-keyitem"))
            rp.fill("#recipe-filter-alchemy", "")
            rp.click("#recipe-list-alchemy .recipe-item[data-key='Black Ink']")
            rp.wait_for_selector("#recipe-detail-alchemy .recipe-card[data-key='Black Ink'][data-loaded='1']")
            tree = rp.locator("#recipe-detail-alchemy .recipe-tree")
            dw = tree.locator("li[data-item='4509']").first
            check("recipes: the ingredient tree nests Distilled Water's own recipe with bag counts and a tier",
                  tree.count() == 1 and dw.locator(".tree-recipe button.linkish").count() == 1 and dw.locator(".tree-level").count() >= 1
                  and "makes" in dw.locator(".tree-recipe").inner_text(), dw.inner_text()[:300] if dw.count() else "no node")
            rp.click("#recipe-detail-alchemy .recipe-shopping > summary")
            rp.fill("#recipe-detail-alchemy .recipe-qty", "3")
            rp.wait_for_timeout(200)
            sh = rp.locator("#recipe-detail-alchemy .recipe-shopping")
            crow = sh.locator(".shopping-table .crystal-row").first.inner_text()
            check("recipes: the shopping list counts 3 synths: 3 crystals, Win. Tea Leaves x6, Distilled Water x3",
                  "3 synths" in sh.inner_text() and crow.split("\t")[1].strip() == "3"
                  and sh.locator("tr", has_text="Win. Tea Leaves").locator("td").nth(1).inner_text() == "6"
                  and sh.locator("tr", has_text="Distilled Water").locator("td").nth(1).inner_text() == "3", crow)
            sh.locator(".recipe-whole").check()
            rp.wait_for_timeout(200)
            dw_row = sh.locator(".shopping-table tr", has_text="Distilled Water")
            dw_bags = int(dw_row.locator("td").nth(2).inner_text()) if dw_row.count() else None
            dw_y = recs["Distilled Water"].get("yield") or 1
            want_dw = f"Distilled Water: {-(-(3 - min(3, dw_bags or 0)) // dw_y)} synth"
            check("recipes: 'Whole tree' crafts the 3 Distilled Water rounded up by its yield, or takes them from the bags when they cover it",
                  (dw_row.count() == 0 and want_dw in sh.inner_text() and f"makes {dw_y}" in sh.inner_text())
                  or (dw_bags == 3 and "Distilled Water:" not in sh.inner_text()), sh.inner_text()[:600])
            rp.click("#recipe-detail-alchemy .recipe-sources > summary")
            rp.wait_for_selector("#recipe-detail-alchemy .item-sources")
            srcs = rp.inner_text("#recipe-detail-alchemy .recipe-sources")
            check("recipes: material sources load (vendors, drops, ...) with BG-Wiki credits and the emulator label",
                  rp.locator("#recipe-detail-alchemy .item-sources").count() >= 2 and "BG-Wiki" in srcs and "private-server emulator" in srcs
                  and rp.locator("#recipe-detail-alchemy .src-kind.confirmed").count() >= 1, srcs[:400])
            check("recipes: LandSandBoat-only sources sit in their own group marked unconfirmed",
                  all("unconfirmed" in x.inner_text() for x in rp.locator("#recipe-detail-alchemy .src-emulator > summary").all()))
            rp.click("#recipe-list-alchemy .recipe-item[data-key='Enchanted Ink']")
            rp.wait_for_selector("#recipe-detail-alchemy .recipe-card[data-key='Enchanted Ink'][data-loaded='1']")
            bi = rp.locator("#recipe-detail-alchemy .recipe-tree li[data-item='929']").first
            alts = bi.locator("select.tree-alt").first
            n_alt = alts.locator("option").count() if alts.count() else 0
            check("recipes: Black Ink (10 recipes) offers them in Enchanted Ink's tree, with Distilled Water nested a level down",
                  n_alt == 10 and bi.locator("li[data-item='4509']").count() >= 1, f"{n_alt} options")
            if n_alt > 1:
                before = alts.input_value()
                alts.select_option(index=1)
                rp.wait_for_timeout(200)
                alts = rp.locator("#recipe-detail-alchemy .recipe-tree li[data-item='929'] select.tree-alt").first
                check("recipes: picking another Black Ink recipe redraws the tree with it", alts.input_value() != before, f"{before} -> {alts.input_value()}")
            rp.click("[role=tab][data-tab='cooking']")
            rp.fill("#recipe-filter-cooking", "Hard-boiled Egg")
            rp.click("#recipe-list-cooking .recipe-item[data-key='Hard-boiled Egg']")
            rp.wait_for_selector("#recipe-detail-cooking .recipe-card[data-key='Hard-boiled Egg'][data-loaded='1']")
            hq = rp.locator("#recipe-detail-cooking .recipe-hq")
            check("recipes: HQ results: HQ1 Soft-boiled Egg confirmed, HQ2/HQ3 LandSandBoat-only marked unconfirmed",
                  hq.count() == 1 and "HQ1: Soft-boiled Egg ×1" in hq.inner_text()
                  and hq.locator("li[data-quality='hq1'] .badge").count() == 0 and hq.locator("li[data-quality='hq2'] .badge").count() == 1, hq.inner_text() if hq.count() else "")
            rp.fill("#recipe-filter-cooking", "")
            rp.click("[role=tab][data-tab='smithing']")
            rp.fill("#recipe-filter-smithing", "Aspis")
            rp.click("#recipe-list-smithing .recipe-item[data-key='Aspis']")
            rp.wait_for_selector("#recipe-detail-smithing .recipe-card[data-key='Aspis'][data-loaded='1']")
            det = rp.inner_text("#recipe-detail-smithing")
            dsy = rp.locator("#recipe-detail-smithing .recipe-desynth")
            check("recipes: an HQ result that is equipment shows its stats (Aspis +1)",
                  rp.locator("#recipe-detail-smithing .recipe-hq .recipe-equip").count() == 1 and "Aspis +1" in det)
            check("recipes: a desynthesizable result is flagged and its desynthesis listed (NQ Ash Lumber, HQ Bronze Ingot)",
                  "can be desynthesized" in det and dsy.count() == 1 and "Ash Lumber" in dsy.inner_text() and "Bronze Ingot" in dsy.inner_text()
                  and "rates" in dsy.inner_text(), dsy.inner_text() if dsy.count() else det[-600:])
            rp.fill("#recipe-filter-smithing", "")
            rp.click("[role=tab][data-tab='alchemy']")
            rp.wait_for_selector("#recipe-detail-alchemy .recipe-card[data-loaded='1']")
            rp.fill("#recipe-search", "distilled water")
            rp.wait_for_timeout(600)
            check("recipes: global search lists matches from several tabs with the hit marked (grouped view on)",
                  rp.locator("#recipe-results li").count() > 20 and rp.locator("#recipe-results mark").count() > 20 and "Cooking" in rp.inner_text("#recipe-results")
                  and rp.input_value("#recipe-sort") == "group")
            rp.fill("#recipe-search", "amphiptere")
            rp.wait_for_timeout(600)
            rp.locator("#recipe-results button.linkish", has_text="Amphiptere Leather").first.click()
            rp.wait_for_timeout(300)
            check("recipes: a search result opens its tab with the recipe picked",
                  rp.locator("[role=tab][aria-selected=true]").get_attribute("data-tab") == "leathercraft"
                  and (rp.locator("#recipe-list-leathercraft .recipe-item[aria-selected=true]").get_attribute("data-key") or "").startswith("Amphiptere Leather"))
            rp.fill("#recipe-search", "")
            total = sum(int(x) for x in rp.locator(".tab-btn .count").all_inner_texts())
            rp.select_option("#recipe-crystal", "Geo Crystal")
            rp.wait_for_timeout(200)
            n_geo = sum(int(x) for x in rp.locator(".tab-btn .count").all_inner_texts())
            check("recipes: the crystal filter narrows every tab", 0 < n_geo < total, f"{n_geo}/{total}")
            rp.select_option("#recipe-crystal", "")
            check("recipes: 'Craftable now' is gone; 'Have materials' is off by default",
                  rp.locator("#recipe-craftable").count() == 0 and not rp.is_checked("#recipe-materials") and "Craftable now" not in rp.inner_text("main"))
            rp.check("#recipe-materials")
            rp.wait_for_timeout(200)
            n_now = sum(int(x) for x in rp.locator(".tab-btn .count").all_inner_texts())
            mats = rp.evaluate("() => [...document.querySelectorAll('.recipe-list .recipe-item')].map((b) => b.querySelector('.recipe-meta').innerText)")
            check("recipes: 'Have materials' keeps only recipes whose ingredients and crystal are in the bags",
                  0 <= n_now < total // 4 and all("materials" in m for m in mats), f"{n_now}/{total}")
            rp.uncheck("#recipe-materials")
            # ---- In skill-up range (0.8.2)
            rp.click("[role=tab][data-tab='alchemy']")
            rp.check("#recipe-skillup")
            rp.wait_for_timeout(300)
            bands = rp.evaluate("""() => { const out = []; let band = null;
              for (const n of document.getElementById('recipe-list-alchemy').children) {
                if (n.classList.contains('recipe-group-head')) band = +n.dataset.band;
                else if (n.classList.contains('recipe-item')) out.push({ band, key: n.dataset.key, mats: n.querySelector('.recipe-meta').innerText.includes('materials') });
              } return out; }""")
            lvl = {r["key"]: r["crafts"][0]["level"] for r in recs.values() if r["tab"] == "alchemy" and r["crafts"] and r["crafts"][0]["level"] is not None}
            ds = [lvl.get(x["key"], 999) - int(alch) for x in bands]
            check("recipes: 'In skill-up range' lists Alchemy recipes from -10 to +5, +1 to +5 first", bands and all(-10 <= d <= 5 for d in ds)
                  and [x["band"] for x in bands] == sorted(x["band"] for x in bands) and all((d >= 1) == (x["band"] == 1) for d, x in zip(ds, bands)), str(ds[:20]))
            in_band = lambda b: [x["mats"] for x in bands if x["band"] == b]
            check("recipes: inside each band, recipes with materials come first",
                  all(m == sorted(m, reverse=True) for m in (in_band(1), in_band(2))))
            want_n = sum(1 for k, v in lvl.items() if -10 <= v - int(alch) <= 5)
            check("recipes: the skill-up list has every single-craft Alchemy recipe in range", len(bands) == want_n, f"{len(bands)} vs {want_n}")
            rp.click("[role=tab][data-tab='cooking']")
            rp.wait_for_timeout(300)
            cook_n = rp.locator("#recipe-list-cooking .recipe-item").count()
            if srv:
                check("recipes: rank cap respected: Cooking at the Amateur cap has no skill-up list",
                      cook_n == 0 and "No recipe in skill-up range here." in rp.inner_text("#recipe-list-cooking"))
            else:
                check("recipes: live data: Cooking (below its rank cap) still has a skill-up list", cook_n > 0, str(cook_n))
            rp.uncheck("#recipe-skillup")
            rp.wait_for_timeout(300)
            # ---- rank cap and the no-rank fallback
            ck = sorted(r["key"] for r in recs.values() if r["tab"] == "cooking" and len(r["crafts"]) == 1 and r["crafts"][0]["level"] == 12)[0]
            rp.click(f"#recipe-list-cooking .recipe-item[data-key='{ck}']")
            rp.wait_for_selector("#recipe-detail-cooking .recipe-card[data-loaded='1']")
            det = rp.inner_text("#recipe-detail-cooking")
            head = rp.inner_text(".metrics")
            if srv:
                check("recipes: the rank name shows (Cooking 10 (Amateur)) and the capped message replaces the skill-up tier",
                      "Cooking 10 (Amateur)" in head and "Skill-ups stop at 10 until the rank test (available from 8)." in det
                      and rp.locator("#recipe-detail-cooking .badge.tier").first.inner_text() == "Rank cap" and "Skill-up range" not in det, det[:400])
            elif re.search(r"Cooking \d+ \((Amateur|Recruit|Initiate|Novice|Apprentice|Journeyman|Craftsman|Artisan|Adept|Veteran|Expert)\)", head):
                # 0.2.4 skills.json carries craftRanks: the rank name shows and nothing says it is missing
                check("recipes: live skills.json with ranks: the rank name shows and the header does not say 'rank not captured'",
                      "rank not captured yet" not in head and rp.locator("#recipe-detail-cooking .badge.tier").count() >= 1, head[:300])
            else:
                check("recipes: no rank in skills.json: no rank name, no capped message, the header says rank not captured",
                      "Amateur" not in head and "Recruit" not in head and "rank not captured yet" in head and "Skill-ups stop at" not in det
                      and rp.locator("#recipe-detail-cooking .badge.tier").first.inner_text() == "Skill-up range", head[:300])
            # ---- Image Support toggle (persisted; shifts only the estimates)
            near = sorted(r["key"] for r in recs.values() if r["tab"] == "alchemy" and len(r["crafts"]) == 1 and r["crafts"][0]["level"] == int(alch) + 2)
            ab_d = 2
            rp.click("[role=tab][data-tab='alchemy']")
            rp.click(f"#recipe-list-alchemy .recipe-item[data-key='{near[0]}']")
            rp.wait_for_selector("#recipe-detail-alchemy .recipe-card[data-loaded='1']")
            det = rp.inner_text("#recipe-detail-alchemy")
            check(f"recipes: {near[0]} (2 above) shows ~75% and the unconfirmed-retail note for 1-3 below",
                  "Success ~75% (estimate)" in det and "Retail values at 1–3 levels below are unconfirmed" in det
                  and "unconfirmed" in (rp.locator("#recipe-detail-alchemy .recipe-estimate").get_attribute("title") or ""), det[:500])
            check("recipes: Image Support defaults to None", rp.input_value("#recipe-support") == "none")
            rp.select_option("#recipe-support", "advanced")
            rp.wait_for_timeout(300)
            det = rp.inner_text("#recipe-detail-alchemy")
            want = "Can't attempt" if ab_d > 27 else f"Success ~{success(ab_d - 3)}% (estimate)"
            check("recipes: Advanced +3 shifts the success estimate but not the tier",
                  want in det and rp.locator("#recipe-detail-alchemy .badge.tier").first.inner_text() == tier_label(ab_d), det[:400])
            rp.reload(wait_until="networkidle")
            rp.wait_for_selector("#recipe-list-alchemy .recipe-item")
            check("recipes: the Image Support choice is remembered (localStorage, per character)",
                  rp.input_value("#recipe-support") == "advanced" and rp.evaluate(f"localStorage.getItem('ffxi.recipes.{char}.support')") == "advanced")
            rp.select_option("#recipe-support", "none")
            rp.wait_for_timeout(200)
            rp.click("#recipe-rule-sources summary")
            src = rp.inner_text("#recipe-rule-sources")
            check("recipes: the tiers and estimates credit their sources (BG-Wiki, Square Enix forum, LandSandBoat, Craft addon)",
                  all(x in src for x in ("bg-wiki.com/ffxi/Category:Craft", "forum.square-enix.com/ffxi/threads/46976", "LandSandBoat", "Craft addon")), src[:500])
            rp.click("[role=tab][data-tab='special']")
            rp.locator("#recipe-list-special .recipe-item").first.click()
            rp.wait_for_selector("#recipe-detail-special .recipe-card[data-loaded='1']")
            det = rp.inner_text("#recipe-detail-special")
            check("recipes: sphere recipes say their level is unconfirmed, with the reason", "Unconfirmed" in det and "unknown" in det.lower(), det[:400])
            # ---- live redraw (fixture only: writes skills.json in the temporary data copy)
            if srv:
                rp.click("[role=tab][data-tab='alchemy']")
                rp.click("#recipe-list-alchemy .recipe-item[data-key='Black Ink']")
                rp.wait_for_selector("#recipe-detail-alchemy .recipe-card[data-loaded='1']")
                rp.evaluate("() => { const l = document.getElementById('recipe-list-alchemy'); l.scrollTop = 900; l.dispatchEvent(new Event('scroll')); window.__m = 1; }")
                top0 = rp.evaluate("document.getElementById('recipe-list-alchemy').scrollTop")
                rp.wait_for_timeout(1700)

                def alch20(d):
                    for sk in d["skills"]:
                        if sk["name"] == "Alchemy":
                            sk["level"] = 20
                write_section(os.path.join(_root, "Testchar-data"), "skills", alch20)
                try:
                    rp.wait_for_function("() => (document.getElementById('recipe-detail-alchemy')?.innerText || '').includes('Alchemy 20 / needs')", timeout=20000)
                    redrawn = True
                except Exception:
                    redrawn = False
                rp.wait_for_timeout(300)
                top1 = rp.evaluate("document.getElementById('recipe-list-alchemy').scrollTop")
                check("recipes: a live redraw keeps the picked recipe (no reload)", redrawn and rp.evaluate("window.__m === 1")
                      and rp.locator("#recipe-list-alchemy .recipe-item[aria-selected=true]").get_attribute("data-key") == "Black Ink"
                      and rp.locator("#recipe-detail-alchemy .recipe-card[data-loaded='1']").count() == 1)
                check("recipes: a live redraw keeps the list scroll position and the grouped view", top0 > 500 and abs(top1 - top0) <= 2
                      and rp.locator("#recipe-list-alchemy .recipe-group-head").count() > 3, f"{top0} -> {top1}")
            check("recipes: no script or console errors", errors == [], str(errors))
            check("recipes: nothing requested outside 127.0.0.1 (works offline)", outside == [], str(outside))
            b.close()
    finally:
        if srv:
            try:
                srv.shutdown(); srv.server_close()
            except Exception:
                pass
            shutil.rmtree(tmp, ignore_errors=True)
    failed = [n for n, ok, d in results if not ok]
    for n, ok, d in results:
        print(("PASS " if ok else "FAIL ") + n + (f" — {d}" if (d and not ok) else ""))
    print(f"recipes e2e: {len(results) - len(failed)}/{len(results)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
