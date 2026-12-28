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
                const filt = document.querySelector('input[aria-label="Filter custom icons"]');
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
            check("filter custom icons input wide and unclipped", clip_info["filtWidth"] >= 200 and clip_info["filtRight"] <= clip_info["edRight"] + 1, str(clip_info))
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
            page.wait_for_selector("button:has-text('Load disk version')", timeout=9000)
            check("live sync shows conflict banner when dirty", page.get_by_role("button", name="Keep edits & review diff").is_visible())
            page.get_by_role("button", name="Load disk version").click()
            page.wait_for_function("() => document.querySelector('.htb-slot[data-bar=\"1\"][data-slot=\"3\"]')?.innerText.includes('ProtV2')", timeout=5000)
            check("Load disk version replaces dirty state with disk file", "ProtV2" in page.locator('.htb-slot[data-bar="1"][data-slot="3"]').inner_text())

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
            check("non-dirty file change does not trigger conflict banner", page.get_by_role("button", name="Load disk version").count() == 0)
            check("unsaved edit preserved after non-dirty file refresh", page.get_by_role("button", name="Save (1)").is_visible())

            # Point 1 & 2: Type BEFORE conflict arrives -> banner appears WITHOUT wiping typed text
            act_in = page.locator('input[aria-label="Action or command"]')
            act_in.focus()
            act_in.fill("TypingBeforeConflict")
            with open(rdm_lua, "w", encoding="utf-8") as rf:
                rf.write("xivhotbar_keybinds_job['Base'] = {\n    {'battle 1 3', 'ma', 'Protect', 'me', 'ProtV3'},\n}\nreturn xivhotbar_keybinds_job\n")
            page.wait_for_selector("button:has-text('Keep edits & review diff')", timeout=9000)
            check("conflict banner appears without wiping typed input", act_in.input_value() == "TypingBeforeConflict", act_in.input_value())
            page.wait_for_timeout(3600)
            check("live sync does not wipe typed input while conflict pending", act_in.input_value() == "TypingBeforeConflict", act_in.input_value())
            # Click Keep edits & review diff -> Close modal -> modify unrelated General.lua while input is focused
            page.get_by_role("button", name="Keep edits & review diff").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            page.get_by_role("button", name="Close").click()
            page.wait_for_timeout(200)
            act_in = page.locator('input[aria-label="Action or command"]')
            act_in.focus()
            act_in.fill("StillTypingDuringQuietMerge")
            with open(gen_lua, "w", encoding="utf-8") as gf:
                gf.write("xivhotbar_keybinds_general['Root'] = {\n    {'battle 2 1', 'ma', 'Cure', 'me', 'QuietBtn'},\n}\nreturn xivhotbar_keybinds_general\n")
            page.wait_for_timeout(3600)
            check("unrelated change after Keep edits does not re-raise conflict banner", page.get_by_role("button", name="Load disk version").count() == 0)
            check("quiet merge updates UI while input focused", "QuietBtn" in page.locator('.htb-slot[data-bar="2"][data-slot="1"]').inner_text())
            check("quiet merge preserves focused input text", page.locator('input[aria-label="Action or command"]').input_value() == "StillTypingDuringQuietMerge")
            # Now open Save modal via Save (1) and complete rebased Save!
            page.get_by_role("button", name="Save (1)").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            modal_txt = page.locator(".htb-modal").inner_text()
            check("conflict modal shows rebased notice", "Rebased onto newer disk version" in modal_txt, modal_txt[:220])
            page.get_by_role("button", name="Save changes").click()
            page.wait_for_selector(".htb-banner", timeout=5000)
            with open(rdm_lua, "r", encoding="utf-8") as rf:
                merged_txt = rf.read()
            check("rebased save wrote both disk slot 1-3 and local slot 1-5", "ProtV3" in merged_txt and "Cure" in merged_txt, merged_txt)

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
            page.get_by_role("button", name="Load disk version").click()
            page.wait_for_timeout(400)
            page.locator('.htb-slot[data-bar="1"][data-slot="3"]').click()
            page.locator('input[aria-label="Button label"]').fill("MyProt")
            page.get_by_role("button", name="Update slot").click()
            with open(rdm_lua, "w", encoding="utf-8") as rf:
                rf.write("xivhotbar_keybinds_job['Base'] = {\n    {'battle 1 3', 'ma', 'Protect', 'me', 'DiskProt'},\n}\nreturn xivhotbar_keybinds_job\n")
            page.wait_for_selector("button:has-text('Keep edits & review diff')", timeout=9000)
            page.get_by_role("button", name="Keep edits & review diff").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            c_txt = page.locator(".htb-modal").inner_text()
            check("same-slot conflict explicitly reported", "Same-slot conflict detected" in c_txt and "DiskProt" in c_txt and "MyProt" in c_txt, c_txt[:300])
            check("Save changes disabled until conflict checkbox checked", page.get_by_role("button", name="Save changes").is_disabled())
            page.get_by_label("Overwrite conflicting disk slot(s) with my edits").check()
            check("Save changes enabled after conflict checkbox checked", not page.get_by_role("button", name="Save changes").is_disabled())
            page.get_by_role("button", name="Close").click()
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
            page.locator('.htb-slot[data-bar="2"][data-slot="1"]').click()
            page.locator('select[aria-label="Target file and section"]').select_option("General.lua::Root")
            page.locator('input[aria-label="Action or command"]').fill("Cure")
            page.locator('input[aria-label="Button label"]').fill("GenA1")
            page.get_by_role("button", name="Update slot").click()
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
            page.locator('.htb-slot[data-bar="2"][data-slot="1"]').click()
            page.locator('select[aria-label="Target file and section"]').select_option("General.lua::Root")
            page.locator('input[aria-label="Button label"]').fill("GenA2")
            page.get_by_role("button", name="Update slot").click()
            # Open Save, confirm B's conflict or just check A saves cleanly by loading B first? Even better: Save (2) rebases B and saves BOTH A and B!
            page.get_by_role("button", name="Save (2)").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            page.get_by_role("button", name="Save changes").click()
            page.wait_for_timeout(500)
            with open(gen_lua, "r", encoding="utf-8") as gf:
                gen_after = gf.read()
            check("partial save: re-editing and saving A again succeeds with fresh origLine", "GenA2" in gen_after and "GenA1" not in gen_after, gen_after)

            # Gap 5: Uncommitted Slot Editor form preservation (Type, Target, Action, Label) across Add icon cancel AND clean live-sync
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
            page.wait_for_selector("button:has-text('Load disk version')", timeout=9000)
            # Save via toolbar Save (1) button (NOT "Keep edits & review diff") while banner is showing
            page.get_by_role("button", name="Save (1)").click()
            page.wait_for_selector(".htb-diff-pre", timeout=5000)
            page.get_by_role("button", name="Save changes").click()
            page.wait_for_timeout(400)
            check("toolbar Save while conflict banner is up clears the banner", page.get_by_role("button", name="Load disk version").count() == 0)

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
