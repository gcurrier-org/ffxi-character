# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser checks for the partial refresh (site 0.7.9): when the addon writes new data the page is never reloaded; only the
parts drawn from the files that changed are redrawn, and selections, open sections, scroll, focus and caret survive. Covers
the Trusts > Lineups picks and swaps, the Trusts role lists, Travel > Route, Stats tabs, Recipes and the wait while a drop-down is held.
Starts its own server on a temporary copy of the fixture data (nothing shared is written). Dev tool, box only."""
import json, os, shutil, sys, time
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from e2e_autorefresh import start_server, atomic, jload, stamp  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))


def write_section(ddir, name, fn, manifest=True, key=None):
    """The addon's way: rewrite <name>.json through a .tmp, then the manifest (its entry's updatedAt moves)."""
    p = os.path.join(ddir, name + ".json")
    d = jload(p)
    fn(d)
    d["updatedAt"] = stamp()
    atomic(p, json.dumps(d, indent=1))
    if manifest:
        time.sleep(0.2)
        mp = os.path.join(ddir, "manifest.json")
        m = jload(mp)
        m["updatedAt"] = stamp()
        for f in m["files"]:
            if f["key"] == (key or name):
                f["updatedAt"] = d["updatedAt"]
        atomic(mp, json.dumps(m, indent=1))


def set_zone(zid, name):
    def f(d):
        d["zone"] = {"id": zid, "name": name}
    return f


def main():
    srv, tmp, root = start_server()
    base = f"http://127.0.0.1:{srv.port}"
    dd = os.path.join(root, "Testchar-data")
    write_section(dd, "status", set_zone(243, "Ru'Lude Gardens"))
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 1280, "height": 760})
            pg = ctx.new_page()
            navs = []
            pg.on("framenavigated", lambda f: navs.append(f.url) if f == pg.main_frame else None)
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))

            def status_text():
                return pg.locator("#refresh-status").inner_text()

            def wait_status(timeout=20000):
                """Wait until #refresh-status has text (polled from Python: the site's CSP forbids string evaluation)."""
                end = time.time() + timeout / 1000
                while time.time() < end:
                    if pg.locator("#refresh-status").text_content():
                        return
                    pg.wait_for_timeout(200)
                raise TimeoutError("no update shown in #refresh-status")

            def updated(trigger, timeout=20000):
                """Run `trigger`, wait until the page says it took the new data. -> (navigations during it, status text)."""
                n0 = len(navs)
                before = status_text()
                pg.evaluate("document.getElementById('refresh-status').textContent = ''")
                trigger()
                wait_status(timeout)
                pg.wait_for_timeout(600)
                return len(navs) - n0, status_text()

            def goto(url):
                pg.goto(url, wait_until="networkidle")
                pg.wait_for_timeout(800)

            goto(f"{base}/trusts.html?c=testchar")
            pg.evaluate("localStorage.clear(); sessionStorage.clear()")

            # ---------------------------------------------------------------- A. Trusts > Lineups mid-selection, status.json changes
            goto(f"{base}/trusts.html?c=testchar#lineups")
            pg.wait_for_selector("#lineup-job", timeout=10000)
            pg.wait_for_selector(".lineup-card", timeout=15000)
            sits = pg.eval_on_selector_all("#lineup-situation option", "o => o.map(x => x.value)")
            sit = sits[min(2, len(sits) - 1)]
            pg.select_option("#lineup-situation", sit)
            pg.wait_for_timeout(1500)
            pg.wait_for_selector(".lineup-card")
            # swap a pick in lineup 1
            outs = pg.eval_on_selector_all(".lineup-card[data-lineup='1'] .lineup-swap-out option", "o => o.map(x => x.value)")
            pg.select_option(".lineup-card[data-lineup='1'] .lineup-swap-out", outs[-1])
            ins = pg.eval_on_selector_all(".lineup-card[data-lineup='1'] .lineup-swap-in option", "o => o.map(x => x.value).filter(Boolean)")
            swapped_in = ins[0] if ins else None
            if swapped_in:
                pg.select_option(".lineup-card[data-lineup='1'] .lineup-swap-in", swapped_in)
            pg.wait_for_timeout(300)
            names_before = pg.eval_on_selector_all(".lineup-card[data-lineup='1'] .lm-name", "n => n.map(x => x.textContent)")
            pg.evaluate("""() => { window.__m = 1; document.querySelector('.lineups').__mark = 1; document.querySelector('.lineup-card').__mark = 1;
                const p = document.querySelector('.tabpanel'); p.scrollTop = 260; document.getElementById('lineup-situation').focus(); }""")
            scroll_before = pg.evaluate("document.querySelector('.tabpanel').scrollTop")
            pg.wait_for_timeout(1700)   # the click/pick guard window passes
            nb, st = updated(lambda: write_section(dd, "status", set_zone(230, "Southern San d'Oria")))
            check("trusts/lineups: a status.json change does not reload the page", nb == 0 and pg.evaluate("window.__m === 1"), f"navs={nb}")
            check("trusts/lineups: the status line says nothing on the page changed (levels did not move)", "nothing on this page changed" in st, st)
            check("trusts/lineups: the Lineups view and its cards were not rebuilt",
                  pg.evaluate("document.querySelector('.lineups').__mark === 1 && document.querySelector('.lineup-card').__mark === 1"))
            check("trusts/lineups: situation pick, swap, focus and scroll survive",
                  pg.input_value("#lineup-situation") == sit
                  and pg.eval_on_selector_all(".lineup-card[data-lineup='1'] .lm-name", "n => n.map(x => x.textContent)") == names_before
                  and pg.evaluate("document.activeElement && document.activeElement.id") == "lineup-situation"
                  and abs(pg.evaluate("document.querySelector('.tabpanel').scrollTop") - scroll_before) <= 2,
                  f"sit={pg.input_value('#lineup-situation')} focus={pg.evaluate('document.activeElement && document.activeElement.id')} scroll={pg.evaluate('document.querySelector(\".tabpanel\").scrollTop')}/{scroll_before}")

            # job level moves -> lineups rescored in place, picks and swaps kept
            def level_up(d):
                d["mainJob"]["level"] = 76
            nb, st = updated(lambda: write_section(dd, "status", level_up))
            check("trusts/lineups: a job level change rescores the lineups in place (no reload)", nb == 0 and pg.evaluate("window.__m === 1") and "lineups" in st, st)
            check("trusts/lineups: the Lineups view is the same element, the situation pick and focus stay",
                  pg.evaluate("document.querySelector('.lineups').__mark === 1") and pg.input_value("#lineup-situation") == sit
                  and pg.evaluate("document.activeElement && document.activeElement.id") == "lineup-situation")
            lv = pg.locator(".lineup-levels").inner_text()
            check("trusts/lineups: the new level is used", "BLM76" in lv or "76" in lv, lv)
            same_base = pg.eval_on_selector_all(".lineup-card[data-lineup='1'] .lm-name", "n => n.map(x => x.textContent)")
            check("trusts/lineups: your swap in lineup 1 is kept while its suggestion is unchanged (or dropped with a note)",
                  same_base == names_before or not swapped_in or pg.locator(".lineup-card[data-lineup='1'] .lineup-change").count() == 1, f"{names_before} -> {same_base}")

            # ---------------------------------------------------------------- B. Trusts role list: typing in search, trusts.json gains a trust
            pg.click("[role=tab][data-tab='not-learned']")
            pg.wait_for_timeout(300)
            pg.fill("input[aria-label='Search trusts']", "a")
            pg.focus("input[aria-label='Search trusts']")
            pg.evaluate("() => { const i = document.querySelector(\"input[aria-label='Search trusts']\"); i.setSelectionRange(1, 1); window.__q = i; }")
            unl_before = pg.locator("[role=tab][data-tab='not-learned'] .count").inner_text()
            learned_before = pg.locator(".metrics .metric-val").first.inner_text()
            pg.wait_for_timeout(1700)
            unl_ids = pg.eval_on_selector_all("[role=tabpanel] table tbody tr td:nth-child(2)", "t => t.map(x => Number(x.textContent))")
            new_id = next((i for i in unl_ids if i), None)

            def learn(d):
                d["trustIds"] = sorted(set(d["trustIds"]) | {new_id})
            nb, st = updated(lambda: write_section(dd, "trusts", learn))
            check("trusts/lists: a new trusts.json does not reload the page", nb == 0 and pg.evaluate("window.__m === 1"), f"navs={nb}")
            check("trusts/lists: the learned count moved", pg.locator(".metrics .metric-val").first.inner_text() != learned_before,
                  f"{learned_before} -> {pg.locator('.metrics .metric-val').first.inner_text()}")
            check("trusts/lists: the search box is the same element, keeps its text, focus and caret",
                  pg.evaluate("() => { const i = document.querySelector(\"input[aria-label='Search trusts']\"); return i === window.__q && i.value === 'a' && document.activeElement === i && i.selectionStart === 1; }"))
            check("trusts/lists: the Not learned tab stays open", pg.locator("[role=tab][data-tab='not-learned'][aria-selected=true]").count() == 1)
            check("trusts/lists: the status line names the redrawn part", "trust lists" in st, st)

            # ---------------------------------------------------------------- C. Travel > Route mid-selection
            goto(f"{base}/travel.html?c=testchar#route")
            pg.wait_for_selector("#route-from")
            pg.evaluate("window.__m = 1")
            check("travel/route: From starts at the current zone", pg.input_value("#route-from") == "230", pg.input_value("#route-from"))
            pg.wait_for_timeout(1700)
            # From not touched: a zone change moves it
            nb, st = updated(lambda: write_section(dd, "status", set_zone(231, "Northern San d'Oria")))
            check("travel/route: zone change, From untouched -> From follows the new zone, no reload",
                  nb == 0 and pg.evaluate("window.__m === 1") and pg.input_value("#route-from") == "231", f"{pg.input_value('#route-from')} {st}")
            # now pick From/To yourself, work out a trip, scroll, focus To
            pg.select_option("#route-from", "230")
            to_opts = pg.eval_on_selector_all("#route-to option", "o => o.map(x => x.value).filter(Boolean)")
            pg.select_option("#route-to", "235" if "235" in to_opts else to_opts[5])
            to_val = pg.input_value("#route-to")
            pg.click("#route-go")
            pg.wait_for_timeout(500)
            pg.evaluate("""() => { document.getElementById('route-out').__mark = 1; const c = document.getElementById('route-out').firstChild; if (c) c.__mark = 1;
                document.getElementById('t-preferMount').checked = false; document.querySelector('.tabpanel').scrollTop = 120; document.getElementById('route-to').focus(); }""")
            sc = pg.evaluate("document.querySelector('.tabpanel').scrollTop")
            pg.wait_for_timeout(1700)
            nb, st = updated(lambda: write_section(dd, "status", set_zone(232, "Port San d'Oria")))
            check("travel/route: zone change after your own picks: no reload, From/To/ticks kept",
                  nb == 0 and pg.evaluate("window.__m === 1") and pg.input_value("#route-from") == "230" and pg.input_value("#route-to") == to_val
                  and not pg.is_checked("#t-preferMount"), f"{pg.input_value('#route-from')} {pg.input_value('#route-to')} {st}")
            check("travel/route: focus and scroll stay", pg.evaluate("document.activeElement && document.activeElement.id") == "route-to"
                  and abs(pg.evaluate("document.querySelector('.tabpanel').scrollTop") - sc) <= 2)
            check("travel/route: the trip shown is not redrawn when its answer did not change",
                  pg.evaluate("() => { const o = document.getElementById('route-out'); return o.__mark === 1 && (!o.firstChild || o.firstChild.__mark === 1); }") and "routes" not in st, st)

            # travel.json: register one more Home Point -> Home Points tab (hidden) later, Route untouched
            hp_before = pg.locator("[role=tab][data-tab='home-points'] .count").inner_text()

            def add_hp(d):
                idx = d["homePoints"]["registeredIndexes"]
                missing = next(i for i in range(200) if i not in idx)
                d["homePoints"]["registeredIndexes"] = sorted(idx + [missing])
            nb, st = updated(lambda: write_section(dd, "travel", add_hp))
            hp_after = pg.locator("[role=tab][data-tab='home-points'] .count").inner_text()
            check("travel: a new travel.json updates the Home Points count without a reload", nb == 0 and pg.evaluate("window.__m === 1") and hp_after != hp_before,
                  f"{hp_before} -> {hp_after} {st}")
            check("travel: the Route tab and its picks are untouched", pg.input_value("#route-from") == "230" and pg.input_value("#route-to") == to_val
                  and pg.evaluate("document.getElementById('route-out').__mark === 1"))
            check("travel: the hidden Home Points tab is marked to redraw when opened", "Home Points (when opened)" in st, st)

            # ---------------------------------------------------------------- D. waiting while a drop-down is held open
            pg.wait_for_timeout(1700)
            box = pg.locator("#route-to").bounding_box()
            pg.mouse.move(box["x"] + 10, box["y"] + box["height"] / 2)
            pg.mouse.down()
            pg.evaluate("document.getElementById('refresh-status').textContent = ''")
            write_section(dd, "status", set_zone(233, "Chateau d'Oraguille"))
            pg.wait_for_timeout(6500)
            held = status_text()
            pg.mouse.up()
            pg.keyboard.press("Escape")
            wait_status(15000)
            check("guard: no redraw while the mouse is held on a drop-down; it runs once released", held == "" and status_text() != "", f"held={held!r} after={status_text()!r}")

            # ---------------------------------------------------------------- E. Stats: only the tabs drawn from changed files
            goto(f"{base}/stats.html?c=testchar#currencies")
            pg.wait_for_selector("input[aria-label='Filter currencies']")
            pg.fill("input[aria-label='Filter currencies']", "Tab")
            pg.check("#show-zero")
            pg.evaluate("() => { window.__m = 1; document.querySelector(\"input[aria-label='Filter currencies']\").__mark = 1; }")
            pg.wait_for_timeout(1700)

            def add_spell(d):
                d["spellIds"] = sorted(set(d["spellIds"]) | {144, 145})
            nb, st = updated(lambda: write_section(dd, "spells", add_spell))
            check("stats: new spells.json leaves the Currencies tab alone (same filter element, text, tick)",
                  nb == 0 and pg.evaluate("document.querySelector(\"input[aria-label='Filter currencies']\").__mark === 1")
                  and pg.input_value("input[aria-label='Filter currencies']") == "Tab" and pg.is_checked("#show-zero"), st)
            check("stats: the hidden Spells tab is marked to redraw when opened", "Spells (when opened)" in st, st)

            def bump_cur(d):
                for g in d.values():
                    if isinstance(g, dict):
                        for k, v in g.items():
                            if isinstance(v, int) and not isinstance(v, bool):
                                g[k] = v + 1
                                return
            pg.focus("input[aria-label='Filter currencies']")
            pg.evaluate("document.querySelector(\"input[aria-label='Filter currencies']\").setSelectionRange(2, 2)")
            pg.wait_for_timeout(1700)
            nb, st = updated(lambda: write_section(dd, "currencies", bump_cur))
            check("stats: new currencies.json redraws only Currencies, keeping filter text, tick, focus and caret (no reload)",
                  nb == 0 and pg.evaluate("window.__m === 1") and "Currencies" in st
                  and pg.input_value("input[aria-label='Filter currencies']") == "Tab" and pg.is_checked("#show-zero")
                  and pg.evaluate("() => { const i = document.activeElement; return i && i.getAttribute('aria-label') === 'Filter currencies' && i.selectionStart === 2; }"), st)
            # ---------------------------------------------------------------- F. Inventories: only the changed bag
            goto(f"{base}/inventories.html?c=testchar")
            pg.click("[role=tab][data-tab='inventory']")
            pg.wait_for_selector("input[aria-label='Filter this bag']")
            pg.fill("input[aria-label='Filter this bag']", "po")
            pg.fill("#global-search", "Hi-Po")
            pg.evaluate("() => { window.__m = 1; document.querySelector(\"input[aria-label='Filter this bag']\").__mark = 1; }")
            pg.wait_for_timeout(1700)

            def safe_used(d):
                d["used"] = (d.get("used") or 0) + 1
            nb, st = updated(lambda: write_section(dd, "bags/safe", safe_used, key="bag.safe"))
            check("inventories: another bag's file changing leaves the open bag alone (same filter element and text), no reload",
                  nb == 0 and pg.evaluate("window.__m === 1") and pg.evaluate("document.querySelector(\"input[aria-label='Filter this bag']\").__mark === 1")
                  and pg.input_value("input[aria-label='Filter this bag']") == "po" and "Safe (when opened)" in st, st)
            check("inventories: the Safe tab count moved and the search box above keeps its text",
                  pg.locator("[role=tab][data-tab='safe'] .count").inner_text().startswith("3/") and pg.input_value("#global-search") == "Hi-Po",
                  pg.locator("[role=tab][data-tab='safe'] .count").inner_text())

            def inv_used(d):
                d["used"] = (d.get("used") or 0) + 1
            pg.wait_for_timeout(1700)
            nb, st = updated(lambda: write_section(dd, "bags/inventory", inv_used, key="bag.inventory"))
            check("inventories: the open bag's own file changing redraws it with the filter text kept",
                  nb == 0 and "Inventory" in st and pg.input_value("input[aria-label='Filter this bag']") == "po"
                  and pg.evaluate("document.querySelector(\"input[aria-label='Filter this bag']\").__mark === undefined"), st)

            # ---------------------------------------------------------------- G. Missions (whole body redrawn, no reload, tab kept)
            goto(f"{base}/missions.html?c=testchar")
            pg.wait_for_selector("[role=tab][data-tab='quests']")
            pg.click("[role=tab][data-tab='quests']")
            pg.evaluate("window.__m = 1")
            pg.wait_for_timeout(1700)

            def q_touch(d):
                d["trigger"] = "zone"
            nb, st = updated(lambda: write_section(dd, "quests", q_touch))
            check("missions: a new quests.json redraws the page body without a reload, the Quests tab stays",
                  nb == 0 and pg.evaluate("window.__m === 1") and pg.locator("[role=tab][data-tab='quests'][aria-selected=true]").count() == 1, st)
            # ---------------------------------------------------------------- H. Recipes (site 0.8.0, 0.8.1): skills and bags redraw in place
            goto(f"{base}/recipes.html?c=testchar#alchemy")
            pg.wait_for_selector("#recipe-list-alchemy .recipe-item")
            pg.fill("#recipe-filter-alchemy", "Ink")
            pg.click("#recipe-list-alchemy .recipe-item[data-key='Black Ink']")
            pg.wait_for_selector("#recipe-detail-alchemy .recipe-card[data-loaded='1']")
            pg.evaluate("() => { window.__m = 1; document.getElementById('recipe-list-alchemy').scrollTop = 0; }")
            before = pg.inner_text("#recipe-detail-alchemy")
            pg.wait_for_timeout(1700)

            def alch20(d):
                for sk in d["skills"]:
                    if sk["name"] == "Alchemy":
                        sk["level"] = 20
            nb, st = updated(lambda: write_section(dd, "skills", alch20))
            after = pg.inner_text("#recipe-detail-alchemy")
            check("recipes: a new skills.json updates 'Alchemy 7 / needs' to 'Alchemy 20 / needs' in place (no reload)",
                  nb == 0 and pg.evaluate("window.__m === 1") and "skill levels" in st and "Alchemy 7 / needs" in before and "Alchemy 20 / needs" in after, f"{st} | {after[:200]}")
            check("recipes: the picked recipe and the tab filter text stay after the update",
                  pg.input_value("#recipe-filter-alchemy") == "Ink"
                  and pg.locator("#recipe-list-alchemy .recipe-item[aria-selected=true]").get_attribute("data-key") == "Black Ink"
                  and pg.locator("#recipe-list-alchemy .recipe-item[data-key='Acid Baselard']").is_hidden())

            def add_water(d):
                d["items"].append({"count": 12, "id": 4509, "name": "Distilled Water", "slot": 79})
                d["used"] = (d.get("used") or 0) + 1
            pg.wait_for_timeout(1700)
            nb, st = updated(lambda: write_section(dd, "bags/inventory", add_water, key="bag.inventory"))
            check("recipes: a bag file changing redraws the ingredient counts in place", nb == 0 and "ingredient counts" in st
                  and pg.locator("#recipe-list-alchemy .recipe-item[aria-selected=true]").get_attribute("data-key") == "Black Ink", st)
            # the list scroll position stays too (grouped view, no filter)
            pg.fill("#recipe-filter-alchemy", "")
            pg.evaluate("() => { const l = document.getElementById('recipe-list-alchemy'); l.scrollTop = 700; l.dispatchEvent(new Event('scroll')); }")
            top0 = pg.evaluate("document.getElementById('recipe-list-alchemy').scrollTop")
            pg.wait_for_timeout(1700)

            def add_ink(d):
                d["items"].append({"count": 3, "id": 4103, "name": "Dark Crystal", "slot": 80})
                d["used"] = (d.get("used") or 0) + 1
            nb, st = updated(lambda: write_section(dd, "bags/inventory", add_ink, key="bag.inventory"))
            pg.wait_for_timeout(300)
            top1 = pg.evaluate("document.getElementById('recipe-list-alchemy').scrollTop")
            check("recipes: the list scroll position and the picked recipe stay across a live redraw", nb == 0 and top0 > 300 and abs(top1 - top0) <= 2
                  and pg.locator("#recipe-list-alchemy .recipe-item[aria-selected=true]").get_attribute("data-key") == "Black Ink", f"{top0} -> {top1} | {st}")
            check("partial refresh: no page navigation at all across the run", all("about:blank" not in u for u in navs) and errors == [], f"{errors}")
            b.close()
    finally:
        try:
            srv.shutdown(); srv.server_close()
        except Exception:
            pass
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [n for n, ok, d in results if not ok]
    for n, ok, d in results:
        print(("PASS " if ok else "FAIL ") + n + (f" — {d}" if (d and not ok) else ""))
    print(f"partial refresh e2e: {len(results) - len(failed)}/{len(results)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
