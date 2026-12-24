#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Playwright E2E check for Stats -> Character Stats 2x2 vertical SVG column bar chart grid (v1.1.0)."""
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
    else:
        failed += 1
        print("FAIL:", name, detail)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main():
    tmp = tempfile.mkdtemp(prefix="ffxi-e2e-skills-")
    proc = None
    try:
        shutil.copytree(FIX, os.path.join(tmp, "data"))
        droot = os.path.join(tmp, "data")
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

        errors = []
        data_reqs = []
        with sync_playwright() as p:
            kw = {"executable_path": "/usr/bin/google-chrome", "args": ["--no-sandbox"]} if os.path.exists("/usr/bin/google-chrome") else {}
            br = p.chromium.launch(**kw)
            ctx = br.new_context(viewport={"width": 1280, "height": 900})
            pg = ctx.new_page()
            pg.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
            pg.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
            pg.on("requestfailed", lambda r: errors.append("net:" + r.url))
            pg.on("request", lambda r: data_reqs.append(r.url) if "/data/" in r.url else None)

            pg.goto(f"http://127.0.0.1:{port}/stats.html?c=testchar", wait_until="networkidle")
            pg.wait_for_selector(".stats-charts-2x2 .skills-chart-card svg.skills-chart-svg", timeout=15000)

            cards = pg.locator(".stats-charts-2x2 .skills-chart-card")
            n_cards = cards.count()
            check("at least 4 chart cards in 2x2 grid (Attributes + Combat/Magic/Crafting)", n_cards >= 4, f"got {n_cards}")

            boxes = [cards.nth(i).bounding_box() for i in range(n_cards)]
            row1_side = abs(boxes[0]["y"] - boxes[1]["y"]) < 10 and boxes[1]["x"] > boxes[0]["x"]
            row2_below = boxes[2]["y"] >= boxes[0]["y"] + boxes[0]["height"] - 4
            check("Row 1 (Attributes | Combat) side-by-side in 2x2 grid", row1_side, str(boxes[:2]))
            check("Row 2 (Magic | Crafting) stacked below Row 1", row2_below, str(boxes))

            # Verify Combat card and compact AEP summary card are removed
            body_text = pg.locator("main").inner_text()
            check("Combat card (/checkparam) removed from Character Stats", "Snapshot (/checkparam)" not in body_text)
            check("compact AEP summary card removed from Character Stats", pg.locator(".aep-summary-card").count() == 0)

            # Verify Y-axis labels and top numeric bar values
            all_text = " ".join(cards.all_inner_texts())
            check("Combat scale 600 + 424 cap labeled", "600" in all_text and "424" in all_text)
            check("Magic scale 450 + 424 cap labeled", "450" in all_text and "424" in all_text)
            check("Crafting scale 110 + 70 cap labeled", "110" in all_text and "70" in all_text)
            val_labels = pg.locator(".stats-charts-2x2 svg text.sk-bar-val").count()
            check("numeric value labels above bars", val_labels >= 37, f"got {val_labels}")

            # Verify 1-column collapse on narrow viewport
            pg.set_viewport_size({"width": 700, "height": 900})
            pg.wait_for_timeout(150)
            nboxes = [cards.nth(i).bounding_box() for i in range(n_cards)]
            collapsed = all(nboxes[i + 1]["y"] >= nboxes[i]["y"] + nboxes[i]["height"] - 4 for i in range(n_cards - 1))
            check("2x2 grid collapses cleanly to 1 column on narrow screen", collapsed, str(nboxes))

            check("zero /data/* requests", len(data_reqs) == 0, str(data_reqs))
            check("zero console/page/network errors", len(errors) == 0, str(errors))
            br.close()
    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"e2e_stats_skills: {passed}/{passed + failed} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
