# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Headless screenshots of each page + console/CSP error capture. Dev tool (box only).
Usage: python shots.py [page ...]  (server must be running on 127.0.0.1:8765)"""
import json, sys
from playwright.sync_api import sync_playwright

OUT = "/workspace/ffxi-site-shots"
BASE = "http://127.0.0.1:8765"
PAGES = {
    "index": "/", "stats": "/stats.html?c=scratcht", "inventories": "/inventories.html?c=scratcht",
    "trusts": "/trusts.html?c=scratcht", "travel": "/travel.html?c=scratcht", "notes": "/notes.html?c=scratcht",
}
EXTRA = {
    "inventories-search": ("/inventories.html?c=scratcht", "inv-search"),
    "trusts-unlearned": ("/trusts.html?c=scratcht", "trusts-unlearned"),
    "notes-md": ("/notes.html?c=scratcht", "notes-md"),
    "notes-pdf": ("/notes.html?c=scratcht", "notes-pdf"),
    "notes-img": ("/notes.html?c=scratcht", "notes-img"),
    "travel-route": ("/travel.html?c=scratcht", "travel-route"),
    "travel-tavnazian": ("/travel.html?c=scratcht", "travel-tavnazian"),
    "travel-mountconflict": ("/travel.html?c=scratcht", "travel-mountconflict"),
}

def act(page, what):
    if what == "inv-search":
        page.fill("#global-search", "Echo")
        page.wait_for_timeout(300)
    elif what == "trusts-unlearned":
        page.check("#show-unlearned")
        page.wait_for_timeout(300)
    elif what == "travel-route":
        page.select_option("#route-from", "232")
        page.select_option("#route-to", "246")
        page.click("#route-go")
        page.wait_for_timeout(600)
    elif what == "travel-tavnazian":
        page.select_option("#route-from", "230")
        page.select_option("#route-to", "26")
        page.click("#route-go")
        page.wait_for_timeout(600)
    elif what == "travel-mountconflict":
        page.select_option("#route-from", "230")
        page.select_option("#route-to", "126")
        page.click("#route-go")
        page.wait_for_timeout(600)
        # Stay at the top so the full-page stitch is not broken by a sticky header.
    elif what.startswith("notes-"):
        ext = {"notes-md": ".md", "notes-pdf": ".pdf", "notes-img": ".png"}[what]
        page.locator(f"button[data-name$='{ext}']").first.click()
        page.wait_for_timeout(1200)

def main(names):
    report = {}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=1)
        todo = [(n, PAGES[n], None) for n in names if n in PAGES] + [(n, EXTRA[n][0], EXTRA[n][1]) for n in names if n in EXTRA]
        for name, url, action in todo:
            page = ctx.new_page()
            errs = []
            page.on("console", lambda m, errs=errs: errs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
            page.on("pageerror", lambda e, errs=errs: errs.append(f"pageerror: {e}"))
            page.goto(BASE + url, wait_until="networkidle")
            page.wait_for_timeout(500)
            if action:
                act(page, action)
            path = f"{OUT}/{name}.png"
            page.screenshot(path=path, full_page=True)
            report[name] = {"shot": path, "console": errs}
            page.close()
        b.close()
    print(json.dumps(report, indent=1))

if __name__ == "__main__":
    main(sys.argv[1:] or list(PAGES) + list(EXTRA))
