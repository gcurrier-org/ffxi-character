# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser checks for the Recipes page (site 0.8.0, 0.8.1): ten tabs, recipes grouped by level (the default view, with
the other sorts as alternatives), the character's skill against each level, the copy command, search with highlighting,
the filters, equipment stats in the details, the read-only /api/recipes endpoints (ref.db), the selected recipe and the
list scroll position kept across a live redraw, and that the page asks for nothing outside 127.0.0.1 (it works offline).
Default: starts its own server on a temporary copy of the Testchar fixture (Alchemy 7, Cooking 10).
FFXI_SITE_BASE=http://127.0.0.1:8765 FFXI_RECIPES_CHAR=scratcht FFXI_RECIPES_ALCHEMY=9 runs it against a running server
with real data instead (read-only: the live-redraw checks, which write a data file, run only on the fixture). Dev tool, box only."""
import json, os, shutil, sys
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
            check(f"recipes: Black Ink shows 'Alchemy {alch} / needs 4' as met", f"Alchemy {alch} / needs 4" in det and "skill too low" not in det, det[:300])
            check("recipes: repeated ingredients are grouped with a count (Win. Tea Leaves x2)",
                  rp.locator("#recipe-detail-alchemy tr", has_text="Win. Tea Leaves").count() == 1 and "2" in rp.locator("#recipe-detail-alchemy tr", has_text="Win. Tea Leaves").inner_text())
            rp.click("#recipe-list-alchemy .recipe-item[data-key='Acid Baselard']")
            rp.wait_for_selector("#recipe-detail-alchemy .recipe-card[data-loaded='1']")
            det = rp.inner_text("#recipe-detail-alchemy")
            check(f"recipes: Acid Baselard shows 'Alchemy {alch} / needs' marked skill too low", f"Alchemy {alch} / needs" in det and "skill too low" in det, det[:300])
            rp.click("[data-act=copy-craft]")
            rp.wait_for_timeout(300)
            check("recipes: the copy button says what it copied and the clipboard has it",
                  rp.inner_text(".copy-status") == 'Copied: //craft make "Acid Baselard"' and rp.evaluate("navigator.clipboard.readText()") == '//craft make "Acid Baselard"',
                  rp.inner_text(".copy-status"))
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
            check("recipes: 'Craftable now' is off by default", not rp.is_checked("#recipe-craftable"))
            rp.check("#recipe-craftable")
            rp.wait_for_timeout(200)
            n_now = sum(int(x) for x in rp.locator(".tab-btn .count").all_inner_texts())
            check("recipes: 'Craftable now' keeps only recipes the skills and the bags cover", n_now < total // 4, f"{n_now}/{total}")
            rp.uncheck("#recipe-craftable")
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
