#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Playwright E2E check for Stats -> Skills stacked full-width vertical column bar graphs (v1.0.0)."""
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
        with sync_playwright() as p:
            kw = {"executable_path": "/usr/bin/google-chrome", "args": ["--no-sandbox"]} if os.path.exists("/usr/bin/google-chrome") else {}
            br = p.chromium.launch(**kw)
            ctx = br.new_context(viewport={"width": 1280, "height": 900})
            pg = ctx.new_page()
            pg.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
            pg.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
            pg.on("requestfailed", lambda r: errors.append("net:" + r.url))

            pg.goto(f"http://127.0.0.1:{port}/stats.html?c=testchar")
            pg.wait_for_selector("button[role=tab]:has-text('Skills')", timeout=15000)
            pg.click("button[role=tab]:has-text('Skills')")
            pg.wait_for_selector(".skills-chart-card svg.skills-chart-svg", timeout=15000)

            cards = pg.locator(".skills-chart-card")
            n_cards = cards.count()
            check("at least 3 skill chart cards (Combat, Magic, Crafting)", n_cards >= 3, f"got {n_cards}")

            # Verify stacked vertically (NOT side-by-side) and full width
            boxes = [cards.nth(i).bounding_box() for i in range(n_cards)]
            stacked = all(boxes[i + 1]["y"] >= boxes[i]["y"] + boxes[i]["height"] - 4 for i in range(n_cards - 1))
            full_w = all(b["width"] >= 800 for b in boxes)
            check("charts are stacked vertically one above the next", stacked, str(boxes))
            check("charts are full width", full_w, str([b["width"] for b in boxes]))

            # Verify Y-axis max labels and numeric top bar labels
            all_text = " ".join(cards.all_inner_texts())
            check("Combat/Magic Y-axis cap 424 labeled", "424" in all_text)
            check("Crafting Y-axis cap 110 labeled", "110" in all_text)
            val_labels = pg.locator(".skills-chart-svg text.sk-bar-val").count()
            check("numeric value labels above bars", val_labels >= 30, f"got {val_labels}")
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
