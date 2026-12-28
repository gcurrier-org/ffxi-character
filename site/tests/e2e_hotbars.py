#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Site 1.6.2 browser checks: Hotbars page (missing addon, missing char folder, grid, job/General sub-tabs, General
auto-switch to Field, locks,
icon chooser, editing, diff & save, reload reminder, live sync, plain either/or disk conflicts).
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
    # Fallback icon used for input/chat buttons (resolveIconRelPath); real XIVHotbar2 installs ship it.
    with open(os.path.join(htb_dir, "images", "icons", "custom", "gear3.png"), "wb") as f:
        f.write(_png())
    for sid in ("00001", "00002", "00023", "00043", "00048"):
        with open(os.path.join(htb_dir, "images", "icons", "spells", f"{sid}.png"), "wb") as f:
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

            # Verify no horizontal clipping on Filter custom icons input & Move/Swap buttons
            clip_info = page.evaluate("""() => {
                const ed = document.querySelector('.htb-editor-panel');
                const er = ed.getBoundingClientRect();
                const filt = document.querySelector('input[aria-label="Search custom icons"]');
                const mv = [...ed.querySelectorAll('button')].find(b => b.textContent.trim() === 'Move');
                const sw = [...ed.querySelectorAll('button')].find(b => b.textContent.trim() === 'Swap');
                return {
                    edRight: er.right,
                    filtWidth: filt ? filt.getBoundingClientRect().width : 0,
                    filtRight: filt ? filt.getBoundingClientRect().right : 0,
                    mvRight: mv ? mv.getBoundingClientRect().right : 0,
                    swRight: sw ? sw.getBoundingClientRect().right : 0,
                };
            }""")
            # v1.6.1 icon chooser: the search box shares a row with the category dropdown, so only check it is usable and unclipped.
            check("search custom icons input visible and unclipped", clip_info["filtWidth"] >= 100 and clip_info["filtRight"] <= clip_info["edRight"] + 1, str(clip_info))
            check("Move & Swap buttons fit inside editor panel", clip_info["mvRight"] <= clip_info["edRight"] + 1 and clip_info["swRight"] <= clip_info["edRight"] + 1, str(clip_info))

            # Stack header wording + spell fallback stack reordering
            page.get_by_role("button", name="Options").click()
            page.get_by_label("Include unlearned spells in picker (plan layouts up to level 99)").check()
            page.get_by_role("button", name="Options").click()
            page.locator('.htb-picker-box input[type="search"]').fill("Cure II")
            page.locator(".htb-picker-row button", has_text="+Tier").first.click()
            stack_head = page.locator(".htb-stack-box .htb-subhead").inner_text()
            check("stack heading reflects file order", "file order" in stack_head.lower(), stack_head)
            first_before = page.locator(".htb-stack-name").first.inner_text()
            page.locator('.htb-stack-item button[aria-label="Move tier up"]').nth(1).click()
            first_after = page.locator(".htb-stack-name").first.inner_text()
            check("spell stack reorders tiers", first_before != first_after and "Cure II" in first_after, f"{first_before} -> {first_after}")

            # Move & Swap slot
            page.locator('select[aria-label="Destination slot"]').select_option("2")
            page.get_by_role("button", name="Move", exact=True).click()
            check("Move relocated stack to slot 1-2", "Cure" in page.locator('.htb-slot[data-bar="1"][data-slot="2"]').inner_text())
            page.locator('.htb-slot[data-bar="1"][data-slot="1"]').click()
            page.locator('input[aria-label="Action or command"]').fill("Dia")
            page.locator('input[aria-label="Button label"]').fill("Dia")
            page.get_by_role("button", name="Add to slot").click()
            page.locator('select[aria-label="Destination slot"]').select_option("2")
            page.get_by_role("button", name="Swap", exact=True).click()
            check("Swap exchanged slots 1-1 and 1-2", "Dia" in page.locator('.htb-slot[data-bar="1"][data-slot="2"]').inner_text())

            # Per-character options + picker unlearned spells toggle
            page.get_by_role("button", name="Options").click()
            page.get_by_label("Include unlearned spells in picker (plan layouts up to level 99)").check()
            page.locator('.htb-picker-box input[type="search"]').fill("Cure IV")
            check("unlearned Cure IV appears in picker when option enabled", page.locator(".htb-picker-row", has_text="Cure IV").count() >= 1)
            page.get_by_role("button", name="Options").click()

            # Icon import (+ Add icon -> upload 1x1 PNG -> canvas 40x40 -> saved in custom/)
            import base64
            png_1x1 = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGMAAQAABQABDQottAAAAABJRU5ErkJggg==")
            png_tmp = os.path.join(tmp, "sample_icon.png")
            with open(png_tmp, "wb") as pf:
                pf.write(png_1x1)
            page.get_by_role("button", name="+ Add icon").click()
            page.locator('.htb-modal input[type="file"]').set_input_files(png_tmp)
            page.locator('.htb-modal input[type="text"]').fill("e2e_test_icon")
            page.wait_for_timeout(300)
            page.get_by_role("button", name="Save icon").click()
            page.wait_for_timeout(400)
            saved_icon_path = os.path.join(htb_dir, "images", "icons", "custom", "e2e_test_icon.png")
            check("imported PNG icon saved to custom/", os.path.isfile(saved_icon_path))

            # v1.6.1 icon chooser: category dropdown, search, thumbnail grid, live preview, Add icon into a category
            page.wait_for_timeout(300)
            check("icon chooser has category dropdown", page.locator('select[aria-label="Icon category"]').count() == 1)
            tiles_all = page.locator(".htb-icon-tile").count()
            check("icon chooser grid shows Default tile plus imported icon", tiles_all >= 2 and page.locator(".htb-icon-tile-default").count() == 1, str(tiles_all))
            page.locator('input[aria-label="Search custom icons"]').fill("e2e_test_icon")
            page.wait_for_timeout(200)
            names_found = page.locator(".htb-icon-tile .htb-icon-tile-name").all_inner_texts()
            check("icon search filters the grid", "e2e_test_icon" in names_found, str(names_found))
            page.locator('input[aria-label="Search custom icons"]').fill("no_such_icon_zzz")
            page.wait_for_timeout(200)
            check("icon search with no match leaves only the Default tile", page.locator(".htb-icon-tile").count() == 1, str(page.locator(".htb-icon-tile .htb-icon-tile-name").all_inner_texts()))
            page.locator('input[aria-label="Search custom icons"]').fill("")
            page.wait_for_timeout(200)
            page.locator(".htb-icon-tile", has_text="e2e_test_icon").first.click()
            page.wait_for_timeout(200)
            check("clicking an icon tile fills the icon field", page.locator('input[aria-label="Custom icon name"]').input_value() == "e2e_test_icon", page.locator('input[aria-label="Custom icon name"]').input_value())
            check("live preview names the chosen custom icon", "e2e_test_icon" in page.locator(".htb-icon-live-text").inner_text(), page.locator(".htb-icon-live-text").inner_text())
            page.locator(".htb-icon-tile-default").click()
            page.wait_for_timeout(200)
            check("Default tile clears the custom icon", page.locator('input[aria-label="Custom icon name"]').input_value() == "", page.locator('input[aria-label="Custom icon name"]').input_value())
            page.get_by_role("button", name="+ Add icon").click()
            page.wait_for_selector(".htb-modal", timeout=3000)
            check("Add icon dialog offers a category folder choice", page.locator('.htb-modal select[aria-label="Icon category folder"]').count() == 1)
            page.locator(".htb-modal").get_by_role("button", name="Cancel").click()
            page.wait_for_timeout(200)

            # Save our edits so state is clean before testing live-sync auto-refresh
            page.get_by_role("button", name="Save (1)").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            page.get_by_role("button", name="Save changes").click()
            page.wait_for_timeout(400)

            # Live sync (clean): modify RDM.lua externally and wait for auto-refresh (poll is 3s)
            char_sub = os.listdir(os.path.join(htb_dir, "data"))[0]
            job_luas = [f for f in os.listdir(os.path.join(htb_dir, "data", char_sub)) if f.endswith(".lua") and f.lower() != "general.lua"]
            rdm_lua = os.path.join(htb_dir, "data", char_sub, job_luas[0])
            with open(rdm_lua, "w", encoding="utf-8") as rf:
                rf.write("xivhotbar_keybinds_job['Base'] = {\n    {'battle 1 3', 'ma', 'Protect', 'me', 'ProtExt'},\n}\nreturn xivhotbar_keybinds_job\n")
            page.wait_for_function("() => document.querySelector('.htb-slot[data-bar=\"1\"][data-slot=\"3\"]')?.innerText.includes('ProtExt')", timeout=9000)
            check("live sync auto-refreshes clean grid", "ProtExt" in page.locator('.htb-slot[data-bar="1"][data-slot="3"]').inner_text())

            # Live sync (dirty conflict): make local edit, then change disk externally -> conflict banner appears
            page.locator('.htb-slot[data-bar="1"][data-slot="4"]').click()
            page.locator('input[aria-label="Action or command"]').fill("Shell")
            page.locator('input[aria-label="Button label"]').fill("ShellLoc")
            page.get_by_role("button", name="Add to slot").click()
            with open(rdm_lua, "w", encoding="utf-8") as rf:
                rf.write("xivhotbar_keybinds_job['Base'] = {\n    {'battle 1 3', 'ma', 'Protect', 'me', 'ProtV2'},\n}\nreturn xivhotbar_keybinds_job\n")
            page.wait_for_selector("button:has-text('Load disk file (drop my edits)')", timeout=9000)
            check("live sync shows conflict banner when dirty", page.get_by_role("button", name="Keep editor version (overwrite file)").is_visible())
            page.get_by_role("button", name="Load disk file (drop my edits)").click()
            page.wait_for_function("() => document.querySelector('.htb-slot[data-bar=\"1\"][data-slot=\"3\"]')?.innerText.includes('ProtV2')", timeout=5000)
            check("Load disk file (drop my edits) replaces dirty state with disk file", "ProtV2" in page.locator('.htb-slot[data-bar="1"][data-slot="3"]').inner_text())

            # Verify WS picker filters by selected weapon and Cure defaults target to me
            page.locator('select[aria-label="Weapon"]').select_option("Sword")
            page.get_by_role("tab", name="WS", exact=True).click()
            page.locator('.htb-picker-box input[type="search"]').fill("")
            ws_text = page.locator(".htb-picker-list").inner_text()
            check("Sword weapon filters WS picker to Sword skills", "Fast Blade" in ws_text and "Combo" not in ws_text, ws_text[:200])
            page.locator('select[aria-label="Weapon"]').select_option("")
            page.get_by_role("tab", name="Spells", exact=True).click()
            page.locator('.htb-slot[data-bar="1"][data-slot="5"]').click()
            page.locator('.htb-picker-box input[type="search"]').fill("Cure")
            page.locator(".htb-picker-row", has_text="Cure").first.get_by_role("button", name="Set").click()
            cure_tgt = page.locator('select[aria-label="Target"]').input_value()
            check("Cure defaults target to me (not enemy t)", cure_tgt == "me", cure_tgt)
            # Point 7: Plain names in Type and Target dropdowns
            type_opts = page.locator('select[aria-label="Action type"] option').all_inner_texts()
            tgt_opts = page.locator('select[aria-label="Target"] option').all_inner_texts()
            check("Type dropdown shows plain names", "Spell (ma)" in type_opts, str(type_opts[:3]))
            check("Target dropdown shows plain names", "Current target (t)" in tgt_opts, str(tgt_opts[:4]))

            # Point 4: Creating a new job file preserves unsaved edits
            page.get_by_role("button", name="+ New job file").click()
            page.locator('.htb-modal select[aria-label="Job code"]').select_option("THF")
            page.locator(".htb-modal .htb-btn-primary").click()
            page.wait_for_timeout(400)
            check("creating new job file preserves unsaved edits", page.get_by_role("button", name="Save (1)").is_visible())
            # Switch back to the original job file
            orig_job = job_luas[0][:-4].upper()
            page.locator('select[aria-label="Main job"]').select_option(orig_job)
            page.wait_for_timeout(200)

            # Point 3: Outside change to a NON-dirty file (General.lua) is absorbed quietly without conflict banner
            gen_lua = os.path.join(htb_dir, "data", char_sub, "General.lua")
            with open(gen_lua, "w", encoding="utf-8") as gf:
                gf.write("xivhotbar_keybinds_general['Root'] = {\n    {'field 1 1', 'input', '/heal', '', 'HealExt'},\n}\nreturn xivhotbar_keybinds_general\n")
            page.wait_for_timeout(3600)
            check("non-dirty file change does not trigger conflict banner", page.get_by_role("button", name="Load disk file (drop my edits)").count() == 0)
            check("unsaved edit preserved after non-dirty file refresh", page.get_by_role("button", name="Save (1)").is_visible())

            # v1.6.1 job/General sub-tabs and locks (Field: General.lua defines field 1-1 HealExt)
            tabs = page.locator(".htb-filetabs [role=tab]")
            check("job and General sub-tabs shown", tabs.all_inner_texts() == [orig_job, "General"], str(tabs.all_inner_texts()))
            check("job sub-tab selected by default", tabs.nth(0).get_attribute("aria-selected") == "true")
            page.get_by_role("button", name="Field", exact=True).click()
            page.wait_for_timeout(200)
            gslot = page.locator('.htb-slot[data-bar="1"][data-slot="1"]')
            check("job tab shows General button dimmed from the other file", "HealExt" in gslot.inner_text() and "is-other-file" in (gslot.get_attribute("class") or ""), gslot.inner_text())
            check("job tab General button has a fixed lock (no unlock)", page.locator('.htb-slot-lock.is-fixed').count() >= 1 and page.locator('button.htb-slot-lock').count() == 0)
            gslot.click()
            page.wait_for_timeout(200)
            check("job tab explains General stays locked", "stays locked" in page.locator(".htb-override-note").inner_text(), page.locator(".htb-override-note").all_inner_texts())
            check("job tab section dropdown lists only job file sections", all(t.startswith(job_luas[0]) for t in page.locator('select[aria-label="Target file and section"] option').all_inner_texts()), str(page.locator('select[aria-label="Target file and section"] option').all_inner_texts()))
            heads = page.locator(".htb-bar-files").all_inner_texts()
            check("job tab bar header says Defined in General.lua", heads[0].startswith("Defined in General.lua"), str(heads))
            check("empty bar header says Nothing defined yet", heads[-1] == "Nothing defined yet", str(heads))
            check("old bar header wording is gone", not any(h.startswith("Used by") or h == "Not used yet" for h in heads), str(heads))
            # v1.6.2: opening General while on Battle auto-switches to Field (General.lua is Field-only).
            page.get_by_role("button", name="Battle", exact=True).click()
            page.wait_for_timeout(150)
            heads_b = page.locator(".htb-bar-files").all_inner_texts()
            check("job tab Battle bar header names the job file", ("Defined in " + job_luas[0]) in heads_b, str(heads_b))
            page.locator('.htb-filetab', has_text="General").click()
            page.wait_for_timeout(200)
            check("General sub-tab selected", page.locator('.htb-filetab', has_text="General").get_attribute("aria-selected") == "true")
            check("opening a Field-only General sub-tab switches to Field", page.get_by_role("button", name="Field", exact=True).get_attribute("aria-pressed") == "true" and "HealExt" in gslot.inner_text())
            heads_g = page.locator(".htb-bar-files").all_inner_texts()
            check("General tab bar header says Defined in", heads_g[0].startswith("Defined in General.lua") and heads_g[-1] == "Nothing defined yet", str(heads_g))
            check("Slot Editor follows the auto-switched Field environment", page.locator("h3", has_text="Field · Bar").count() == 1)
            check("General tab section dropdown lists only General.lua", page.locator('select[aria-label="Target file and section"] option').all_inner_texts() == ["General.lua · Root"], str(page.locator('select[aria-label="Target file and section"] option').all_inner_texts()))
            # Job file buttons live on Battle bars in this fixture (battle 1-3), so check dimming there.
            page.get_by_role("button", name="Battle", exact=True).click()
            page.wait_for_timeout(200)
            check("Battle stays reachable on the General sub-tab", page.get_by_role("button", name="Battle", exact=True).get_attribute("aria-pressed") == "true")
            page.locator('.htb-slot[data-bar="6"][data-slot="12"]').click()
            page.wait_for_timeout(150)
            page.locator('.htb-filetab', has_text="General").click()
            page.wait_for_timeout(150)
            check("manual Battle choice on General survives re-renders", page.get_by_role("button", name="Battle", exact=True).get_attribute("aria-pressed") == "true")
            check("empty Battle slot on General is editable", page.locator("h3", has_text="Battle · Bar 6 · Slot 12").count() == 1 and not page.locator('input[aria-label="Action or command"]').is_disabled())
            job_slots = page.locator(".htb-slot.is-other-file")
            n_job = job_slots.count()
            check("General tab shows job buttons dimmed", n_job >= 1, str(n_job))
            check("General tab offers unlock toggles for dimmed job buttons", page.locator('button.htb-slot-lock').count() == n_job, str(page.locator('button.htb-slot-lock').count()))
            if n_job:
                jb = job_slots.first
                jb_bar, jb_slot = jb.get_attribute("data-bar"), jb.get_attribute("data-slot")
                jb.click()
                page.wait_for_timeout(200)
                check("locked job button on General tab blocks editing", page.locator('input[aria-label="Action or command"]').is_disabled())
                page.locator('button[aria-label="Unlock bar %s slot %s"]' % (jb_bar, jb_slot)).click()
                page.wait_for_timeout(200)
                check("unlocking a job button on General tab allows editing", not page.locator('input[aria-label="Action or command"]').is_disabled())
                check("unlocked slot marked", page.locator('.htb-slot.is-unlocked').count() == 1)
                page.locator('.htb-filetab', has_text=orig_job).click()
                page.wait_for_timeout(200)
                page.locator('.htb-filetab', has_text="General").click()
                page.wait_for_timeout(200)
                check("re-opening a Field-only General sub-tab switches to Field again", page.get_by_role("button", name="Field", exact=True).get_attribute("aria-pressed") == "true")
                page.get_by_role("button", name="Battle", exact=True).click()
                page.wait_for_timeout(200)
                check("locks reset after leaving and returning to the General tab", page.locator('.htb-slot.is-unlocked').count() == 0)
                bar_lock = page.locator('.htb-bar-lock[aria-label="Unlock bar %s for General overrides"]' % jb_bar)
                check("General tab offers Unlock bar on a bar with job buttons", bar_lock.count() == 1 and "Unlock bar" in bar_lock.inner_text(), str(bar_lock.count()))
                if bar_lock.count() == 1:
                    bar_lock.click()
                    page.wait_for_timeout(200)
                    check("Unlock bar unlocks the dimmed job buttons on that bar", page.locator('.htb-slot.is-unlocked').count() >= 1 and page.locator('.htb-bar-lock.is-unlocked').count() == 1, str(page.locator('.htb-slot.is-unlocked').count()))
                    page.locator('.htb-bar-lock[aria-label="Lock bar %s for General overrides"]' % jb_bar).click()
                    page.wait_for_timeout(200)
                    check("locking the bar again re-locks its job buttons", page.locator('.htb-slot.is-unlocked').count() == 0)
            page.locator('.htb-filetab', has_text=orig_job).click()
            page.get_by_role("button", name="Battle", exact=True).click()
            page.wait_for_timeout(200)
            # v1.6.2: auto-landing on General for a job without a file also switches to Field.
            page.locator('select[aria-label="Main job"]').select_option("MNK")
            page.wait_for_selector("button:has-text('Create MNK.lua')", timeout=5000)
            check("auto-landing on a Field-only General sub-tab switches to Field", page.locator('.htb-filetab', has_text="General").get_attribute("aria-selected") == "true" and page.get_by_role("button", name="Field", exact=True).get_attribute("aria-pressed") == "true")
            page.get_by_role("button", name="Battle", exact=True).click()
            page.wait_for_timeout(150)
            check("manual Battle choice sticks after auto-landing on General", page.get_by_role("button", name="Battle", exact=True).get_attribute("aria-pressed") == "true")
            page.locator('select[aria-label="Main job"]').select_option(orig_job)
            page.wait_for_timeout(200)
            page.locator('.htb-filetab', has_text=orig_job).click()
            page.wait_for_timeout(200)
            page.locator('.htb-slot[data-bar="1"][data-slot="5"]').click()
            page.wait_for_timeout(200)

            # Point 1 & 2: Type BEFORE conflict arrives -> banner appears WITHOUT wiping typed text
            act_in = page.locator('input[aria-label="Action or command"]')
            act_in.focus()
            act_in.fill("TypingBeforeConflict")
            with open(rdm_lua, "w", encoding="utf-8") as rf:
                rf.write("xivhotbar_keybinds_job['Base'] = {\n    {'battle 1 3', 'ma', 'Protect', 'me', 'ProtV3'},\n}\nreturn xivhotbar_keybinds_job\n")
            page.wait_for_selector("button:has-text('Keep editor version (overwrite file)')", timeout=9000)
            check("conflict banner appears without wiping typed input", act_in.input_value() == "TypingBeforeConflict", act_in.input_value())
            page.wait_for_timeout(3600)
            check("live sync does not wipe typed input while conflict pending", act_in.input_value() == "TypingBeforeConflict", act_in.input_value())
            # Click Keep editor version (overwrite file) -> Close modal -> modify unrelated General.lua while input is focused
            page.get_by_role("button", name="Keep editor version (overwrite file)").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            page.get_by_role("button", name="Close").click()
            page.wait_for_timeout(200)
            act_in = page.locator('input[aria-label="Action or command"]')
            act_in.focus()
            act_in.fill("StillTypingDuringQuietMerge")
            with open(gen_lua, "w", encoding="utf-8") as gf:
                gf.write("xivhotbar_keybinds_general['Root'] = {\n    {'battle 2 1', 'ma', 'Cure', 'me', 'QuietBtn'},\n}\nreturn xivhotbar_keybinds_general\n")
            page.wait_for_timeout(3600)
            check("unrelated change after Keep edits does not re-raise conflict banner", page.get_by_role("button", name="Load disk file (drop my edits)").count() == 0)
            check("quiet merge updates UI while input focused", "QuietBtn" in page.locator('.htb-slot[data-bar="2"][data-slot="1"]').inner_text())
            check("quiet merge preserves focused input text", page.locator('input[aria-label="Action or command"]').input_value() == "StillTypingDuringQuietMerge")
            # Now open Save modal via Save (1) and complete rebased Save!
            page.get_by_role("button", name="Save (1)").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            modal_txt = page.locator(".htb-modal").inner_text()
            check("overwrite preview says the newer disk version will be overwritten", "Overwriting the newer disk version" in modal_txt, modal_txt[:300])
            diff_txt = page.locator(".htb-diff-pre").inner_text()
            check("overwrite preview diff is against the current disk file", "ProtV3" in diff_txt, diff_txt[:400])
            page.get_by_role("button", name="Save changes").click()
            page.wait_for_selector(".htb-banner", timeout=5000)
            with open(rdm_lua, "r", encoding="utf-8") as rf:
                merged_txt = rf.read()
            # Editor version = base the editor loaded (ProtV2) plus the local slot 1-5 edit; the disk-only ProtV3 is overwritten.
            check("overwrite save wrote the editor version (ProtV2 + local slot 1-5), not the disk change", "ProtV2" in merged_txt and "ProtV3" not in merged_txt and "Cure" in merged_txt, merged_txt)
            bak_dir = os.path.join(htb_dir, "data", char_sub, "_backups")
            bak_texts = []
            for bn in sorted(os.listdir(bak_dir)) if os.path.isdir(bak_dir) else []:
                if bn.startswith(job_luas[0] + "."):
                    with open(os.path.join(bak_dir, bn), "r", encoding="utf-8") as bf:
                        bak_texts.append(bf.read())
            check("overwrite save kept a dated backup of the overwritten disk file", any("ProtV3" in t for t in bak_texts), str(len(bak_texts)))

            # Point 1b: Further outside change BETWEEN preview and save is still refused with 409
            page.locator('.htb-slot[data-bar="1"][data-slot="6"]').click()
            page.locator('input[aria-label="Action or command"]').fill("Dia")
            page.locator('input[aria-label="Button label"]').fill("Dia6")
            page.get_by_role("button", name="Add to slot").click()
            page.get_by_role("button", name="Save (1)").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            with open(rdm_lua, "w", encoding="utf-8") as rf:
                rf.write("xivhotbar_keybinds_job['Base'] = {\n    {'battle 1 3', 'ma', 'Protect', 'me', 'ProtRace'},\n}\nreturn xivhotbar_keybinds_job\n")
            page.get_by_role("button", name="Save changes").click()
            page.wait_for_timeout(400)
            err_txt = page.locator(".htb-modal .htb-err").inner_text()
            check("outside change between preview and save is refused (409)", "changed again on disk" in err_txt, err_txt)
            page.get_by_role("button", name="Close").click()

            # Point 1c: Same-slot conflict shows explicit conflict warning & requires overwrite checkbox
            page.get_by_role("button", name="Load disk file (drop my edits)").click()
            page.wait_for_timeout(400)
            page.locator('.htb-slot[data-bar="1"][data-slot="3"]').click()
            page.locator('input[aria-label="Button label"]').fill("MyProt")
            page.get_by_role("button", name="Update slot").click()
            with open(rdm_lua, "w", encoding="utf-8") as rf:
                rf.write("xivhotbar_keybinds_job['Base'] = {\n    {'battle 1 3', 'ma', 'Protect', 'me', 'DiskProt'},\n}\nreturn xivhotbar_keybinds_job\n")
            page.wait_for_selector("button:has-text('Keep editor version (overwrite file)')", timeout=9000)
            page.get_by_role("button", name="Keep editor version (overwrite file)").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            c_txt = page.locator(".htb-modal").inner_text()
            check("same-slot conflict preview offers plain overwrite of the disk version", "Overwriting the newer disk version" in c_txt, c_txt[:300])
            check("no v1.6.0 rebase or same-slot conflict wording", "Rebased onto newer disk version" not in c_txt and "Same-slot conflict detected" not in c_txt and page.get_by_label("Overwrite conflicting disk slot(s) with my edits").count() == 0)
            check("Save changes enabled for the chosen overwrite", not page.get_by_role("button", name="Save changes").is_disabled())
            same_diff = page.locator(".htb-diff-pre").inner_text()
            check("same-slot overwrite diff replaces the disk label with the editor label", "DiskProt" in same_diff and "MyProt" in same_diff, same_diff[:400])
            page.get_by_role("button", name="Close").click()
            page.wait_for_timeout(200)
            # Gap 1: Missing-job-file "Create <JOB>.lua" button preserves unsaved edits
            # Currently we have unsaved edits in orig_job (from same-slot conflict test above); switch to MNK (no file)
            page.locator('select[aria-label="Main job"]').select_option("MNK")
            page.wait_for_selector("button:has-text('Create MNK.lua')", timeout=5000)
            page.get_by_role("button", name="Create MNK.lua").click()
            page.wait_for_timeout(400)
            check("missing-job-file Create MNK.lua preserves unsaved edits", page.get_by_role("button", name="Save (1)").is_visible())
            page.locator('select[aria-label="Main job"]').select_option(orig_job)
            page.wait_for_timeout(200)
            page.get_by_role("button", name="Discard").click()
            page.wait_for_timeout(400)

            # Gap 2: Partial multi-file save (save A=General.lua, fail B=job file with 409) -> edit A again -> next save of A succeeds with fresh origLine
            # Viewing MNK (no job file) switched to the General sub-tab, which stays selected; edit A there.
            page.locator('.htb-filetab', has_text="General").click()
            page.wait_for_timeout(200)
            page.locator('.htb-slot[data-bar="2"][data-slot="1"]').click()
            page.locator('select[aria-label="Target file and section"]').select_option("General.lua::Root")
            page.locator('input[aria-label="Action or command"]').fill("Cure")
            page.locator('input[aria-label="Button label"]').fill("GenA1")
            page.get_by_role("button", name="Update slot").click()
            # The Section dropdown only lists the open file's sections: switch to the job sub-tab before editing B.
            page.locator('.htb-filetab', has_text=orig_job).click()
            page.wait_for_timeout(200)
            page.locator('.htb-slot[data-bar="1"][data-slot="4"]').click()
            page.locator('select[aria-label="Target file and section"]').select_option(f"{job_luas[0]}::Base")
            page.locator('input[aria-label="Action or command"]').fill("Dia")
            page.locator('input[aria-label="Button label"]').fill("JobB1")
            page.get_by_role("button", name="Add to slot").click()
            page.get_by_role("button", name="Save (2)").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            # Race job file B on disk after preview so A saves and B fails with 409
            with open(rdm_lua, "w", encoding="utf-8") as rf:
                rf.write("xivhotbar_keybinds_job['Base'] = {\n    {'battle 1 3', 'ma', 'Protect', 'me', 'ProtRaceB'},\n}\nreturn xivhotbar_keybinds_job\n")
            page.get_by_role("button", name="Save changes").click()
            page.wait_for_timeout(500)
            check("partial save: A saved while B failed with 409", "changed again on disk" in page.locator(".htb-modal .htb-err").inner_text())
            page.get_by_role("button", name="Close").click()
            page.wait_for_timeout(200)
            # Discard B so we can test editing & saving A again cleanly with its fresh origLine
            page.locator('.htb-filetab', has_text="General").click()
            page.wait_for_timeout(200)
            check("General with Battle buttons keeps the current environment", page.get_by_role("button", name="Battle", exact=True).get_attribute("aria-pressed") == "true")
            page.locator('.htb-slot[data-bar="2"][data-slot="1"]').click()
            page.locator('select[aria-label="Target file and section"]').select_option("General.lua::Root")
            page.locator('input[aria-label="Button label"]').fill("GenA2")
            page.get_by_role("button", name="Update slot").click()
            # Open Save, confirm B's conflict or just check A saves cleanly by loading B first? Even better: Save (2) rebases B and saves BOTH A and B!
            page.get_by_role("button", name="Save (2)").click()
            # B is still conflicted on disk, so Save asks the plain either/or choice; drop B's edits to save A alone.
            choice = page.get_by_role("dialog", name="File changed on disk")
            choice.wait_for(timeout=5000)
            check("partial save: re-saving asks the plain choice for the still-conflicted job file", "changed outside the editor since you started editing" in choice.inner_text(), choice.inner_text()[:300])
            choice.get_by_role("button", name="Load disk file (drop my edits)").click()
            page.wait_for_timeout(300)
            page.get_by_role("button", name="Save (1)").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            page.get_by_role("button", name="Save changes").click()
            page.wait_for_timeout(500)
            with open(gen_lua, "r", encoding="utf-8") as gf:
                gen_after = gf.read()
            check("partial save: re-editing and saving A again succeeds with fresh origLine", "GenA2" in gen_after and "GenA1" not in gen_after, gen_after)

            # Gap 5: Uncommitted Slot Editor form preservation (Type, Target, Action, Label) across Add icon cancel AND clean live-sync
            page.locator('.htb-filetab', has_text=orig_job).click()
            page.wait_for_timeout(200)
            page.locator('.htb-slot[data-bar="1"][data-slot="3"]').click()
            page.locator('select[aria-label="Action type"]').select_option("ja")
            page.locator('select[aria-label="Target"]').select_option("stpt")
            page.locator('input[aria-label="Action or command"]').fill("ConvertDraft")
            # Leave Label untouched so we prove untouched fields pick up disk updates!
            page.get_by_role("button", name="+ Add icon").click()
            page.wait_for_selector(".htb-modal", timeout=3000)
            page.locator(".htb-modal").get_by_role("button", name="Cancel").click()
            page.wait_for_timeout(200)
            check("Add icon cancel preserves uncommitted Type select", page.locator('select[aria-label="Action type"]').input_value() == "ja")
            check("Add icon cancel preserves uncommitted Target select", page.locator('select[aria-label="Target"]').input_value() == "stpt")
            check("Add icon cancel preserves uncommitted Action input", page.locator('input[aria-label="Action or command"]').input_value() == "ConvertDraft")

            # Clean path (dirtyFiles empty) + uncommitted form input + disk file behind form changes -> preserve touched fields, update untouched field, warn user!
            with open(rdm_lua, "w", encoding="utf-8") as rf:
                rf.write("xivhotbar_keybinds_job['Base'] = {\n    {'battle 1 3', 'ma', 'Protect', 'me', 'DiskLblNew'},\n}\nreturn xivhotbar_keybinds_job\n")
            page.wait_for_timeout(3600)
            check("clean live sync preserves touched Type select", page.locator('select[aria-label="Action type"]').input_value() == "ja")
            check("clean live sync preserves touched Target select", page.locator('select[aria-label="Target"]').input_value() == "stpt")
            check("clean live sync preserves touched Action input", page.locator('input[aria-label="Action or command"]').input_value() == "ConvertDraft")
            check("clean live sync updates untouched Label from disk", page.locator('input[aria-label="Button label"]').input_value() == "DiskLblNew", page.locator('input[aria-label="Button label"]').input_value())
            check("clean live sync warns when file behind uncommitted form changed", "uncommitted Slot Editor edits" in page.locator(".htb-banner").first.inner_text())

            # Regression test: saving via toolbar Save button while conflict banner is up clears the banner
            page.locator('.htb-slot[data-bar="1"][data-slot="6"]').click()
            page.locator('input[aria-label="Action or command"]').fill("Dia")
            page.locator('input[aria-label="Button label"]').fill("DiaToolbar")
            page.get_by_role("button", name="Add to slot").click()
            with open(rdm_lua, "w", encoding="utf-8") as rf:
                rf.write("xivhotbar_keybinds_job['Base'] = {\n    {'battle 1 3', 'ma', 'Protect', 'me', 'ProtBannerClear'},\n}\nreturn xivhotbar_keybinds_job\n")
            page.wait_for_selector("button:has-text('Load disk file (drop my edits)')", timeout=9000)
            # Save via toolbar Save (1) button (NOT "Keep editor version (overwrite file)") while banner is showing
            page.get_by_role("button", name="Save (1)").click()
            # v1.6.1: toolbar Save on a conflicted file asks the plain either/or choice before the preview.
            choice = page.get_by_role("dialog", name="File changed on disk")
            choice.wait_for(timeout=5000)
            check("toolbar Save while conflict banner is up asks the plain either/or choice", choice.get_by_role("button", name="Keep editor version (overwrite file)").is_visible() and choice.get_by_role("button", name="Load disk file (drop my edits)").is_visible())
            choice.get_by_role("button", name="Keep editor version (overwrite file)").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            page.get_by_role("button", name="Save changes").click()
            page.wait_for_timeout(400)
            check("toolbar Save while conflict banner is up clears the banner", page.get_by_role("button", name="Load disk file (drop my edits)").count() == 0)

            # Inline style check (strict CSP)
            inline_styles = page.evaluate("() => document.querySelectorAll('[style]').length")
            check("zero inline style attributes", inline_styles == 0, str(inline_styles))
            check("zero /data/* requests", len(data_reqs) == 0, str(data_reqs))
            unexpected_errors = [e for e in errors if "409 (Conflict)" not in e]
            check("zero unexpected page/console errors", len(unexpected_errors) == 0, str(unexpected_errors))

            # Point 6 (browser): Equipped weapon picker defaults to equipped weapon when switching is ON & section exists
            import sqlite3
            import char_db
            tmp3 = tempfile.mkdtemp(prefix="ffxi-htb-eq-")
            try:
                data_root3 = os.path.join(tmp3, "data")
                shutil.copytree(FIX, data_root3)
                ref3 = os.path.join(tmp3, "ref.db")
                rcon = sqlite3.connect(ref3)
                rcon.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
                rcon.execute("INSERT INTO meta VALUES ('version', 'test')")
                rcon.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL, skill INTEGER)")
                rcon.execute("INSERT INTO items VALUES (60001, 'Test Staff', 12)")  # Staff
                rcon.commit()
                rcon.close()
                db3 = char_db.CharacterDB(os.path.join(data_root3, "Testchar-data", "Testchar.db"))
                db3.upsert_snapshot("testchar", "status", {"mainJob": {"abbr": "BLM", "level": 75}}, char_name="Testchar")
                db3.upsert_snapshot("testchar", "equipment", {
                    "slots": [{"slot": "main", "item": {"id": 60001, "name": "Test Staff"}}]
                }, char_name="Testchar")
                db3.close()
                htb3 = os.path.join(tmp3, "XIVHotbar2")
                os.makedirs(os.path.join(htb3, "data", "Testchar"), exist_ok=True)
                with open(os.path.join(htb3, "xivhotbar2.lua"), "w", encoding="utf-8") as f:
                    f.write("-- stub\n")
                with open(os.path.join(htb3, "defaults.lua"), "w", encoding="utf-8") as f:
                    f.write("defaults.Hotbar.Style.HotbarCount = 6\ndefaults.Hotbar.Style.HotbarLength = 12\n")
                with open(os.path.join(htb3, "data", "settings.xml"), "w", encoding="utf-8") as f:
                    f.write("<settings><global><General><EnableWeaponSwitching>true</EnableWeaponSwitching></General></global></settings>\n")
                with open(os.path.join(htb3, "data", "Testchar", "General.lua"), "w", encoding="utf-8") as f:
                    f.write("xivhotbar_keybinds_general['Root'] = {}\nreturn xivhotbar_keybinds_general\n")
                with open(os.path.join(htb3, "data", "Testchar", "BLM.lua"), "w", encoding="utf-8") as f:
                    f.write("xivhotbar_keybinds_job['Base'] = {}\nxivhotbar_keybinds_job['Staff'] = {\n    {'battle 1 1', 'ws', 'Spirit Taker', 't', 'Spirit'},\n}\nreturn xivhotbar_keybinds_job\n")
                cfg3_dir, srv3 = start_srv({
                    "host": "127.0.0.1", "port": 0, "dataRoot": data_root3, "webRoot": WEB,
                    "logDir": os.path.join(tmp3, "logs"), "campaignTicker": False, "hotbarsDir": htb3, "refDb": ref3,
                })
                try:
                    p3 = browser.new_page(viewport={"width": 1440, "height": 900})
                    p3.goto(f"http://127.0.0.1:{srv3.port}/hotbars.html?c=testchar", wait_until="networkidle")
                    p3.wait_for_selector('select[aria-label="Weapon"]', timeout=5000)
                    wval = p3.locator('select[aria-label="Weapon"]').input_value()
                    check("Weapon picker defaults to equipped Staff when switching ON & section exists", wval == "Staff", wval)
                    p3.locator('.htb-filetab', has_text="General").click()
                    p3.wait_for_timeout(200)
                    check("empty General.lua keeps the current environment", p3.get_by_role("button", name="Battle", exact=True).get_attribute("aria-pressed") == "true")
                    p3.close()
                finally:
                    srv3.shutdown()
                    srv3.server_close()
                    shutil.rmtree(cfg3_dir, ignore_errors=True)
            finally:
                shutil.rmtree(tmp3, ignore_errors=True)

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
