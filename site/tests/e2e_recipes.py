# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser checks for the Recipes page (site 0.8.0): ten tabs, the character's skill against each level, the copy command,
search with highlighting, the filters, and that the page asks for nothing outside 127.0.0.1 (it works offline).
Default: starts its own server on a temporary copy of the Testchar fixture (Alchemy 7, Cooking 10).
FFXI_SITE_BASE=http://127.0.0.1:8765 FFXI_RECIPES_CHAR=scratcht FFXI_RECIPES_ALCHEMY=9 runs it against a running server
with real data instead. Dev tool, box only."""
import os, shutil, sys
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from e2e_autorefresh import start_server  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))


TABS = ["Woodworking", "Smithing", "Goldsmithing", "Clothcraft", "Leathercraft", "Bonecraft", "Alchemy", "Cooking", "Multi-Discipline", "Special"]


def main():
    base = os.environ.get("FFXI_SITE_BASE")
    char = os.environ.get("FFXI_RECIPES_CHAR", "testchar")
    alch = os.environ.get("FFXI_RECIPES_ALCHEMY", "7")
    srv = tmp = None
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
            check("recipes: ten tabs, no All tab", rp.locator(".tab-btn .tab-label").all_inner_texts() == TABS,
                  str(rp.locator(".tab-btn .tab-label").all_inner_texts()))
            check("recipes: Recipes is in the top navigation", rp.locator("nav a[href^='recipes.html']").count() == 1)
            head = rp.inner_text("main")
            check(f"recipes: crafting skills from skills.json in the header (Alchemy {alch})", f"Alchemy {alch}" in head and "Cooking 10" in head, head[:300])
            rp.click("#recipe-list-alchemy .recipe-item[data-key='Black Ink']")
            det = rp.inner_text("#recipe-detail-alchemy")
            check(f"recipes: Black Ink shows 'Alchemy {alch} / needs 4' as met", f"Alchemy {alch} / needs 4" in det and "skill too low" not in det, det[:300])
            check("recipes: repeated ingredients are grouped with a count (Win. Tea Leaves x2)",
                  rp.locator("#recipe-detail-alchemy tr", has_text="Win. Tea Leaves").count() == 1 and "2" in rp.locator("#recipe-detail-alchemy tr", has_text="Win. Tea Leaves").inner_text())
            rp.click("#recipe-list-alchemy .recipe-item[data-key='Acid Baselard']")
            det = rp.inner_text("#recipe-detail-alchemy")
            check(f"recipes: Acid Baselard shows 'Alchemy {alch} / needs' marked skill too low", f"Alchemy {alch} / needs" in det and "skill too low" in det, det[:300])
            rp.click("[data-act=copy-craft]")
            rp.wait_for_timeout(300)
            check("recipes: the copy button says what it copied and the clipboard has it",
                  rp.inner_text(".copy-status") == 'Copied: //craft make "Acid Baselard"' and rp.evaluate("navigator.clipboard.readText()") == '//craft make "Acid Baselard"',
                  rp.inner_text(".copy-status"))
            rp.fill("#recipe-search", "distilled water")
            rp.wait_for_timeout(300)
            check("recipes: global search lists matches from several tabs with the hit marked",
                  rp.locator("#recipe-results li").count() > 20 and rp.locator("#recipe-results mark").count() > 20 and "Cooking" in rp.inner_text("#recipe-results"))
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
            det = rp.inner_text("#recipe-detail-special")
            check("recipes: sphere recipes say their level is unconfirmed, with the reason", "Unconfirmed" in det and "unknown" in det.lower(), det[:400])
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
