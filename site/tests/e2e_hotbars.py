#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Site 1.6.0 browser checks: Hotbars page (missing addon, missing char folder, grid, editing, diff & save, reload reminder).
Self-contained: starts its own server on a free port with synthetic fixtures. Run: python e2e_hotbars.py"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from playwright.sync_api import sync_playwright

SITE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
WEB = os.path.join(SITE, "web")
FIX = os.path.join(SITE, "tests", "fixtures", "data")
sys.path.insert(0, os.path.join(SITE, "server"))
import server  # noqa: E402

passed = 0
failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("PASS", name)
    else:
        failed += 1
        print("FAIL:", name, detail)


def start_srv(cfg_dict):
    td = tempfile.mkdtemp(prefix="ffxi-e2e-htb-")
    cfg_path = os.path.join(td, "config.json")
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump(cfg_dict, f)
    cfg = server.load_config(cfg_path)
    srv = server.make_server(cfg)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    if not srv.wait_ready(timeout=10):
        raise RuntimeError("server did not start")
    return td, srv


def main():
    tmp1 = tempfile.mkdtemp(prefix="ffxi-htb-fix1-")
    data_root1 = os.path.join(tmp1, "data")
    shutil.copytree(FIX, data_root1)
    tmp = tempfile.mkdtemp(prefix="ffxi-htb-fix2-")
    data_root = os.path.join(tmp, "data")
    shutil.copytree(FIX, data_root)

    # First: server with NO XIVHotbar2 installed -> missing addon screen
    cfg1_dir, srv1 = start_srv({
        "host": "127.0.0.1",
        "port": 0,
        "dataRoot": data_root1,
        "webRoot": WEB,
        "logDir": os.path.join(tmp1, "logs1"),
        "campaignTicker": False,
        "scriptsDir": "",
        "hotbarsDir": "",
    })

    # Second: server WITH XIVHotbar2 installed (no character folder yet)
    htb_dir = os.path.join(tmp, "Windower4", "addons", "XIVHotbar2")
    scr_dir = os.path.join(tmp, "Windower4", "scripts")
    os.makedirs(os.path.join(htb_dir, "data"), exist_ok=True)
    os.makedirs(os.path.join(htb_dir, "images", "icons", "custom"), exist_ok=True)
    os.makedirs(os.path.join(htb_dir, "images", "icons", "spells"), exist_ok=True)
    import struct, zlib
    def _png():
        def ch(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
        return b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)) + ch(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\x00")) + ch(b"IEND", b"")
    with open(os.path.join(htb_dir, "images", "icons", "spells", "00001.png"), "wb") as f:
        f.write(_png())
    os.makedirs(scr_dir, exist_ok=True)
    with open(os.path.join(htb_dir, "xivhotbar2.lua"), "w", encoding="utf-8") as f:
        f.write("-- stub\n")
    with open(os.path.join(htb_dir, "defaults.lua"), "w", encoding="utf-8") as f:
        f.write("defaults.Hotbar.Style.HotbarCount = 6\ndefaults.Hotbar.Style.HotbarLength = 12\n")
    with open(os.path.join(scr_dir, "custom_macro.txt"), "w", encoding="utf-8") as f:
        f.write("input /echo hi\n")

    cfg2_dir, srv2 = start_srv({
        "host": "127.0.0.1",
        "port": 0,
        "dataRoot": data_root,
        "webRoot": WEB,
        "logDir": os.path.join(tmp, "logs2"),
        "campaignTicker": False,
        "scriptsDir": scr_dir,
        "hotbarsDir": "",
    })

    try:
        with sync_playwright() as p:
            chrome = "/usr/bin/google-chrome" if os.path.exists("/usr/bin/google-chrome") else None
            browser = p.chromium.launch(headless=True, executable_path=chrome, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors = []
            data_reqs = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.on("request", lambda r: data_reqs.append(r.url) if "/data/" in r.url else None)

            # 1. Missing addon screen
            page.goto(f"http://127.0.0.1:{srv1.port}/hotbars.html?c=testchar", wait_until="networkidle")
            body1 = page.locator("main").inner_text()
            check("missing addon message shown", "XIVHotbar2 Not Found" in body1)
            check("XIVHotbar2-main rename note shown", "XIVHotbar2-main" in body1)
            check("GitHub button present", page.locator('a[href="https://github.com/Technyze/XIVHotbar2"]').count() == 1)
            check("Check again button present", page.get_by_role("button", name="Check again").count() == 1)

            # 2. Addon installed, missing character folder -> create folder -> grid + edit + save
            page.goto(f"http://127.0.0.1:{srv2.port}/hotbars.html?c=testchar", wait_until="networkidle")
            body2 = page.locator("main").inner_text()
            check("missing character folder prompt shown", "Create character hotbar folder" in body2)

            page.get_by_role("button", name="Create character hotbar folder").click()
            page.wait_for_selector(".htb-slot", timeout=8000)
            check("grid renders 6x12 = 72 slots", page.locator(".htb-slot").count() == 72, str(page.locator(".htb-slot").count()))

            # Field / Battle switch
            page.get_by_role("button", name="Field", exact=True).click()
            check("Field mode active", page.get_by_role("button", name="Field", exact=True).get_attribute("aria-pressed") == "true")
            page.get_by_role("button", name="Battle", exact=True).click()

            # Add an entry to slot 1-1 via Slot Editor
            page.locator('.htb-slot[data-bar="1"][data-slot="1"]').click()
            page.locator('input[aria-label="Action or command"]').fill("Cure")
            page.locator('input[aria-label="Button label"]').fill("Cure")
            page.get_by_role("button", name="Add to slot").click()
            check("slot 1-1 shows Cure", "Cure" in page.locator('.htb-slot[data-bar="1"][data-slot="1"]').inner_text())

            # Preview & Save modal
            page.get_by_role("button", name="Save (1)").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            diff_text = page.locator(".htb-diff-pre").inner_text()
            check("diff preview shows added Cure line", "+    {'battle 1 1', 'ma', 'Cure'" in diff_text, diff_text[:200])

            page.get_by_role("button", name="Save changes").click()
            page.wait_for_selector(".htb-banner", timeout=5000)
            banner_text = page.locator(".htb-banner").inner_text()
            check("save reminder mentions //htb reload", "//htb reload" in banner_text, banner_text)

            # Inline style check (strict CSP)
            inline_styles = page.evaluate("() => document.querySelectorAll('[style]').length")
            check("zero inline style attributes", inline_styles == 0, str(inline_styles))
            check("zero /data/* requests", len(data_reqs) == 0, str(data_reqs))
            check("zero page/console errors", len(errors) == 0, str(errors))

            browser.close()
    finally:
        srv1.shutdown()
        srv1.server_close()
        srv2.shutdown()
        srv2.server_close()
        shutil.rmtree(cfg1_dir, ignore_errors=True)
        shutil.rmtree(cfg2_dir, ignore_errors=True)
        shutil.rmtree(tmp1, ignore_errors=True)
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"Summary: {passed}/{passed + failed} passed")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
