#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Comprehensive v1.1.0 Playwright E2E + Retina 2x screenshot suite:
- Auto-migrates legacy character_data.db -> Scratcht-data/Scratcht.db (verifies exact row counts & untouched backup)
- Visits EVERY page and EVERY tab asserting ZERO /data/* network requests and ZERO console/page/CSP/network errors
- Verifies index.html 7-axis Attribute radar chart, stats.html 6-tab order & charts, trusts.html without #trust-ascension
- Optionally captures 5 Retina 2x PNG screenshots when --screenshots-dir is passed."""
import argparse
import hashlib
import json
import os
import shutil
import socket
import sqlite3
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
    else:
        failed += 1
        print("FAIL:", name, detail)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--legacy-db", default=None, help="Optional path to legacy character_data.db to migrate & test")
    ap.add_argument("--screenshots-dir", default=None, help="Optional output folder for 5 Retina 2x PNG screenshots")
    args = ap.parse_args()

    tmp = tempfile.mkdtemp(prefix="ffxi-e2e-v110-")
    proc = None
    try:
        droot = os.path.join(tmp, "data")
        os.makedirs(droot, exist_ok=True)
        legacy_sha_before = None
        char_key = "testchar"

        if args.legacy_db and os.path.isfile(args.legacy_db):
            dst_legacy = os.path.join(droot, "character_data.db")
            shutil.copy2(args.legacy_db, dst_legacy)
            legacy_sha_before = hashlib.sha256(open(dst_legacy, "rb").read()).hexdigest()
            char_key = "scratcht"
        else:
            shutil.copytree(FIX, droot, dirs_exist_ok=True)

        port = free_port()
        cfg = {
            "host": "127.0.0.1", "port": port, "dataRoot": droot, "webRoot": WEB,
            "campaignTicker": False, "autoImportOnStartup": True, "archiveImportedLogs": False,
        }
        cfg_p = os.path.join(tmp, "cfg.json")
        with open(cfg_p, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh)

        proc = subprocess.Popen(
            [sys.executable, os.path.join(SITE, "server", "server.py"), "--config", cfg_p, "--no-browser"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                    break
            except OSError:
                time.sleep(0.15)

        if legacy_sha_before is not None:
            legacy_sha_after = hashlib.sha256(open(os.path.join(droot, "character_data.db"), "rb").read()).hexdigest()
            check("legacy character_data.db untouched byte-for-byte", legacy_sha_before == legacy_sha_after)
            sdb = os.path.join(droot, "Scratcht-data", "Scratcht.db")
            check("Scratcht-data/Scratcht.db created by auto-migration", os.path.isfile(sdb))
            if os.path.isfile(sdb):
                c = sqlite3.connect(sdb)
                cnts = {t: c.execute("SELECT COUNT(*) FROM " + t).fetchone()[0]
                        for t in ("characters", "section_snapshots", "section_history", "ingested_logs", "log_events", "fights")}
                c.close()
                check("migrated Scratcht.db row counts match",
                      cnts == {"characters": 1, "section_snapshots": 37, "section_history": 61, "ingested_logs": 3, "log_events": 14608, "fights": 96},
                      str(cnts))

        errors = []
        data_reqs = []
        base = f"http://127.0.0.1:{port}"
        shots = args.screenshots_dir
        if shots:
            os.makedirs(shots, exist_ok=True)

        with sync_playwright() as p:
            kw = {"executable_path": "/usr/bin/google-chrome", "args": ["--no-sandbox"]} if os.path.exists("/usr/bin/google-chrome") else {}
            br = p.chromium.launch(**kw)
            ctx = br.new_context(viewport={"width": 1280, "height": 1600 if shots else 900}, device_scale_factor=2 if shots else 1)
            pg = ctx.new_page()
            pg.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
            pg.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
            pg.on("requestfailed", lambda r: errors.append("net:" + r.url))
            pg.on("request", lambda r: data_reqs.append(r.url) if "/data/" in r.url else None)

            # 1. index.html — active character + 7-axis Attribute radar chart
            pg.goto(f"{base}/index.html", wait_until="networkidle")
            pg.wait_for_selector("svg.radar-svg", timeout=15000)
            check("index: 7-axis Attribute radar SVG rendered", pg.locator("svg.radar-svg polygon.radar-poly-total").count() == 1 and pg.locator("svg.radar-svg polygon.radar-poly-base").count() == 1)
            check("index: 7 vertex labels rendered", pg.locator("svg.radar-svg text.radar-axis-name").count() == 7)
            if shots:
                pg.screenshot(path=os.path.join(shots, "01-index-radar-chart.png"), full_page=True)

            # 2. stats.html — verify exact 6-tab order and visit every tab
            pg.goto(f"{base}/stats.html?c={char_key}", wait_until="networkidle")
            pg.wait_for_selector(".stats-charts-2x2 .skills-chart-card", timeout=15000)
            tab_labels = pg.locator("[role=tablist]").first.locator("button[role=tab]").all_inner_texts()
            expected_tabs = ["Character Stats", "Trust Ascension", "Spells", "Equipment", "Merits & JP", "Currencies"]
            check("stats: exact 6-tab order", tab_labels == expected_tabs, str(tab_labels))
            check("stats: 2x2 grid has 4 chart cards", pg.locator(".stats-charts-2x2 .skills-chart-card").count() == 4)
            check("stats: no 'undefined' text in any SVG", "undefined" not in pg.locator("main").inner_text())
            if shots:
                pg.screenshot(path=os.path.join(shots, "02-stats-character-stats-2x2.png"), full_page=True)

            # Tab 2: Trust Ascension
            pg.click("button[role=tab]:has-text('Trust Ascension')")
            pg.wait_for_selector("#trust-ascension svg.aep-chart-svg", timeout=10000)
            check("stats: Trust Ascension 11-bar AEP chart rendered", pg.locator("#trust-ascension svg.aep-chart-svg g.sk-col").count() == 11)
            if shots:
                pg.screenshot(path=os.path.join(shots, "03-stats-trust-ascension.png"), full_page=True)

            # Tab 3: Spells
            pg.click("button[role=tab]:has-text('Spells')")
            pg.wait_for_timeout(350)

            # Tab 4: Equipment
            pg.click("button[role=tab]:has-text('Equipment')")
            pg.wait_for_timeout(200)

            # Tab 5: Merits & JP
            pg.click("button[role=tab]:has-text('Merits & JP')")
            pg.wait_for_selector("svg.merits-chart-svg", timeout=10000)
            pg.wait_for_selector("svg.jp-chart-svg", timeout=10000)
            check("stats: Merits category-grouped column chart rendered", pg.locator("svg.merits-chart-svg g.sk-col").count() >= 10)
            check("stats: JP 10-category column chart rendered", pg.locator("svg.jp-chart-svg g.sk-col").count() == 10)
            if shots:
                pg.screenshot(path=os.path.join(shots, "04-stats-merits-jp.png"), full_page=True)

            # Tab 6: Currencies
            pg.click("button[role=tab]:has-text('Currencies')")
            pg.wait_for_timeout(200)

            # 3. trusts.html — confirm Trust Ascension completely removed
            pg.goto(f"{base}/trusts.html?c={char_key}", wait_until="networkidle")
            pg.wait_for_selector(".trust-card", timeout=15000)
            check("trusts: #trust-ascension completely removed", pg.locator("#trust-ascension").count() == 0)
            if shots:
                pg.screenshot(path=os.path.join(shots, "05-trusts-no-ascension.png"), full_page=True)

            # 4. Visit every remaining page to verify ZERO /data/* requests across the entire site
            for page_name in ("battle_stats.html", "inventories.html", "recipes.html", "scoring.html", "missions.html", "travel.html", "notes.html", "changes.html"):
                pg.goto(f"{base}/{page_name}?c={char_key}", wait_until="networkidle")
                pg.wait_for_timeout(150)

            check("ZERO /data/* requests across EVERY page and tab", len(data_reqs) == 0, str(data_reqs[:10]))
            check("ZERO console/page/network/CSP errors across EVERY page and tab", len(errors) == 0, "; ".join(errors[:10]))
            br.close()
    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"e2e_v110: {passed}/{passed + failed} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
