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


def _layers(pg, selector):
    return pg.locator(selector).evaluate_all(
        "els => els.map(e => ({stat: e.dataset.stat, base: +e.dataset.pureBase, merit: +e.dataset.merit, added: +e.dataset.added, total: +e.dataset.total, text: (e.querySelector('.radar-axis-val, .attr-sub-lbl') || {}).textContent}))")


def _check_layers(check, where, rows, expect_merits):
    check(f"{where}: 7 attribute rows with layer data", len(rows) == 7, str(rows))
    ok_sum = all(r["base"] >= 0 and r["base"] + r["merit"] + r["added"] == r["total"] for r in rows)
    check(f"{where}: pureBase + merit + added === total for every attribute", ok_sum, str(rows))
    if expect_merits:
        check(f"{where}: merit layer present for at least one attribute", any(r["merit"] > 0 for r in rows), str(rows))
    else:
        check(f"{where}: merits absent -> merit layer 0 and pureBase = packet base", all(r["merit"] == 0 for r in rows), str(rows))
    def brk(r):
        add = ("+" if r["added"] >= 0 else "") + str(r["added"])
        return f'{r["base"]}+{r["merit"]}{add}' if r["merit"] > 0 else f'{r["base"]}{add}'
    ok_txt = all((r["text"] == f'{r["total"]} ({brk(r)})') if where.startswith("index") else (r["text"] == brk(r)) for r in rows)
    check(f"{where}: labels show the layer breakdown", ok_txt, str([r["text"] for r in rows]))


def fallback_without_merits():
    """Start a second server on a copy of the fixtures with the merits section removed."""
    tmp = tempfile.mkdtemp(prefix="ffxi-e2e-v111-nomerits-")
    proc = None
    try:
        droot = os.path.join(tmp, "data")
        shutil.copytree(FIX, droot)
        for sub in os.listdir(droot):
            mp = os.path.join(droot, sub, "merits.json")
            if os.path.isfile(mp):
                os.remove(mp)
            man = os.path.join(droot, sub, "manifest.json")
            if os.path.isfile(man):
                m = json.load(open(man, encoding="utf-8"))
                if isinstance(m.get("files"), list):
                    m["files"] = [f for f in m["files"] if f.get("key") != "merits"]
                elif isinstance(m.get("files"), dict):
                    m["files"].pop("merits", None)
                json.dump(m, open(man, "w", encoding="utf-8"))
        port = free_port()
        cfg_p = os.path.join(tmp, "cfg.json")
        json.dump({"host": "127.0.0.1", "port": port, "dataRoot": droot, "webRoot": WEB,
                   "campaignTicker": False, "autoImportOnStartup": True, "archiveImportedLogs": False}, open(cfg_p, "w", encoding="utf-8"))
        proc = subprocess.Popen([sys.executable, os.path.join(SITE, "server", "server.py"), "--config", cfg_p, "--no-browser"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                    break
            except OSError:
                time.sleep(0.15)
        import urllib.request
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/character/testchar/merits", timeout=5).read()
            merits_status = 200
        except Exception as e:
            merits_status = getattr(e, "code", None)
        check("fallback: merits section absent from DB API", merits_status == 404, str(merits_status))
        errors, data_reqs = [], []
        with sync_playwright() as p:
            kw = {"executable_path": "/usr/bin/google-chrome", "args": ["--no-sandbox"]} if os.path.exists("/usr/bin/google-chrome") else {}
            br = p.chromium.launch(**kw)
            pg = br.new_context(viewport={"width": 1280, "height": 900}).new_page()
            pg.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
            pg.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
            pg.on("request", lambda r: data_reqs.append(r.url) if "/data/" in r.url else None)
            pg.goto(f"http://127.0.0.1:{port}/index.html", wait_until="load")
            pg.wait_for_selector("svg.radar-svg", timeout=15000)
            check("fallback index: 3 radar layers still rendered", pg.locator("svg.radar-svg polygon[data-layer]").count() == 3)
            _check_layers(check, "index fallback", _layers(pg, "svg.radar-svg g.radar-lbl-group"), False)
            pg.goto(f"http://127.0.0.1:{port}/stats.html?c=testchar", wait_until="load")
            pg.wait_for_selector("g.attr-col", timeout=15000)
            check("fallback stats: no merit segments drawn", pg.locator("rect.attr-bar-merits").count() == 0)
            _check_layers(check, "stats fallback", _layers(pg, "g.attr-col"), False)
            check("fallback: ZERO /data/* requests", len(data_reqs) == 0, str(data_reqs))
            check("fallback: ZERO console/page errors (missing merits handled gracefully)", len(errors) == 0, "; ".join(errors[:5]))
            br.close()
    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)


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
            check("index: radar has 3 layers (job base, merits, gear / effects)",
                  pg.locator("svg.radar-svg polygon[data-layer]").evaluate_all("els => els.map(e => e.getAttribute('data-layer'))") == ["gear", "merits", "base"])
            leg = pg.locator(".radar-legend").inner_text()
            check("index: radar legend lists Job base, Merits, Gear / effects", all(t in leg for t in ("Job base", "Merits", "Gear / effects")), leg)
            _check_layers(check, "index radar", _layers(pg, "svg.radar-svg g.radar-lbl-group"), True)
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
            check("stats: Attributes bars have merit segments", pg.locator("rect.attr-bar-merits").count() >= 1)
            leg2 = pg.locator(".attr-chart-card .chart-legend").inner_text()
            check("stats: Attributes legend lists Job base, Merits, Gear / effects", all(t in leg2 for t in ("Job base", "Merits", "Gear / effects")), leg2)
            _check_layers(check, "stats attributes", _layers(pg, "g.attr-col"), True)
            check("stats: Character Stats redraws on merits changes (TAB_DEPS.overview includes merits)",
                  '"merits"' in (pg.evaluate("async () => (await (await fetch('js/pages/stats.js')).text())") or "").split('"trust-ascension"')[0])
            check("footer shows v1.3.2 and SQLite wording", "v1.3.2" in pg.locator("footer.foot").inner_text() and "local SQLite database view" in pg.locator("footer.foot").inner_text())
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

    fallback_without_merits()
    print(f"e2e_v110: {passed}/{passed + failed} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
