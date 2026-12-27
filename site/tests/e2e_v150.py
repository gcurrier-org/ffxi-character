# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Playwright E2E for Site v1.5.0 + CharacterInfo 0.6.0:
- Stats -> Currencies NPC Storage Reference & viewport-fitted scrolling
- Porter Moogle Storage Slips (0.5.0 graceful fallback + 0.6.0 populated view on Currencies & Inventories)
- Trust Lineup Save-as-Script <char>-<job>- double-prepend fix
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.request
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(SITE, "server"))
import server  # noqa: E402

SCRATCHT_DB = os.environ.get("FFXI_SCRATCHT_DB", "/workspace/v150/Scratcht.db")
SHOTS_DIR = os.environ.get("FFXI_V150_SHOTS", "")

PASS = 0
FAIL = 0


def check(name, ok, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  PASS: {name}")
    else:
        FAIL += 1
        print(f"  FAIL: {name}" + (f" ({detail})" if detail else ""))


def main():
    tmp = tempfile.mkdtemp(prefix="ffxi-e2e-v150-")
    data_root = os.path.join(tmp, "data")
    char_dir = os.path.join(data_root, "Scratcht-data")
    scripts_dir = os.path.join(tmp, "scripts")
    os.makedirs(char_dir, exist_ok=True)
    os.makedirs(scripts_dir, exist_ok=True)

    if not os.path.isfile(SCRATCHT_DB):
        print(f"Missing Scratcht DB copy at {SCRATCHT_DB}")
        sys.exit(2)
    shutil.copy2(SCRATCHT_DB, os.path.join(char_dir, "Scratcht.db"))

    cfg_path = os.path.join(tmp, "config.json")
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump({
            "host": "127.0.0.1",
            "port": 0,
            "dataRoot": data_root,
            "webRoot": os.path.join(SITE, "web"),
            "logDir": os.path.join(tmp, "logs"),
            "campaignTicker": False,
            "scriptsDir": scripts_dir,
        }, f)

    cfg = server.load_config(cfg_path)
    srv = server.make_server(cfg)
    port = srv.port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    if not srv.wait_ready(timeout=10):
        raise RuntimeError("Server did not start")
    base = f"http://127.0.0.1:{port}"

    data_reqs = []
    console_errs = []
    page_errs = []
    bad_statuses = []
    allow_404_slips = [True]

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--no-sandbox"])
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2 if SHOTS_DIR else 1)
            pg = ctx.new_page()
            pg.on("console", lambda m: console_errs.append(m.text) if (m.type == "error" and not (allow_404_slips[0] and "404" in m.text)) else None)
            pg.on("pageerror", lambda e: page_errs.append(str(e)))

            def on_resp(r):
                if "/data/" in r.url:
                    data_reqs.append(r.url)
                if r.status >= 400 and "favicon" not in r.url:
                    if allow_404_slips[0] and r.status == 404 and "/storage_slips" in r.url:
                        return
                    bad_statuses.append(f"{r.status} {r.url}")

            pg.on("response", on_resp)

            # ---- Phase 1: Real Scratcht.db copy (0.5.0, no storage_slips yet) ----
            pg.goto(f"{base}/stats.html?c=scratcht#currencies", wait_until="domcontentloaded")
            pg.wait_for_selector("#npc-storage-reference .npc-storage-table tbody tr", timeout=10000)

            footer_txt = pg.locator("footer.foot").inner_text()
            check("footer shows v1.5.1", "v1.5.1" in footer_txt, footer_txt)
            check("3 currency column cards rendered", pg.locator(".currencies-cols .cur-col-card").count() == 3)
            cols_box = pg.locator(".currencies-cols").bounding_box()
            npc_box = pg.locator("#npc-storage-reference").bounding_box()
            check(
                "NPC Storage section sits beneath the 3 columns",
                cols_box is not None and npc_box is not None and npc_box["y"] >= cols_box["y"] + cols_box["height"] - 1,
            )

            rows = pg.locator("#npc-storage-reference tbody tr")
            check("14 retail storage NPCs rendered", rows.count() == 14, f"got {rows.count()}")

            shami_txt = pg.locator('#npc-storage-reference tr[data-npc-id="shami"]').inner_text()
            check("Shami shows live seal/crest counts", "142" in shami_txt and "129" in shami_txt and "212" in shami_txt)
            ephem_txt = pg.locator('#npc-storage-reference tr[data-npc-id="ephemeral-moogle"]').inner_text()
            check("Ephemeral Moogle shows live crystal counts", "Stored (63 total)" in ephem_txt and "Lightning 21" in ephem_txt)
            roe_txt = pg.locator('#npc-storage-reference tr[data-npc-id="roe-npcs"]').inner_text()
            check("RoE NPCs show live Copper Vouchers (20)", "Stored: 20" in roe_txt)
            vw_txt = pg.locator('#npc-storage-reference tr[data-npc-id="voidwatch-officers"]').inner_text()
            check("Voidwatch Officers show live Voidstones (60)", "Stored: 60" in vw_txt)
            joachim_txt = pg.locator('#npc-storage-reference tr[data-npc-id="joachim"]').inner_text()
            check("Joachim shows live Traverser Stones (108)", "Stored: 108" in joachim_txt)

            # 0.5.0 graceful fallback on Porter Moogle row
            porter_050 = pg.locator('#npc-storage-reference tr[data-npc-id="porter-moogle"]').inner_text()
            check("0.5.0 fallback on Porter Moogle row", "Reload CharacterInfo 0.6.0+" in porter_050, porter_050)

            # Viewport no-window-scroll assertions at 1440x900
            m1440 = pg.evaluate("""() => ({
                scrollHeight: document.documentElement.scrollHeight,
                innerHeight: window.innerHeight,
                hasFitClass: document.documentElement.classList.contains('stats-currencies-fit'),
                npcScrollHeight: document.querySelector('.npc-storage-scroll').scrollHeight,
                npcClientHeight: document.querySelector('.npc-storage-scroll').clientHeight,
            })""")
            print(f"  MEASURE 1440x900 (0.5.0): scrollHeight={m1440['scrollHeight']} innerHeight={m1440['innerHeight']} npcScroll={m1440['npcScrollHeight']}/{m1440['npcClientHeight']}")
            check("1440x900: no outer window vertical scroll", m1440["scrollHeight"] <= m1440["innerHeight"])
            check("1440x900: NPC Storage internally scrollable", m1440["npcScrollHeight"] > m1440["npcClientHeight"])

            if SHOTS_DIR:
                os.makedirs(SHOTS_DIR, exist_ok=True)
                pg.screenshot(path=os.path.join(SHOTS_DIR, "01-stats-currencies-npc-storage-1440x900.png"), full_page=False)

            # 0.5.0 fallback on Inventories -> Porter Slips tab
            pg.goto(f"{base}/inventories.html?c=scratcht#porter_slips", wait_until="domcontentloaded")
            pg.wait_for_selector("#porter-slips-panel", timeout=10000)
            check("Inventories 0.5.0 fallback callout shown", "Storage Slips not captured yet" in pg.locator("#porter-slips-panel").inner_text())

            # ---- Phase 2: Ingest populated CharacterInfo 0.6.0 storage_slips snapshot into temp DB copy ----
            allow_404_slips[0] = False
            slips_payload = {
                "schemaVersion": "0.2",
                "section": "storage_slips",
                "character": {"key": "scratcht", "name": "Scratcht"},
                "generator": {"addon": "CharacterInfo", "version": "0.6.0"},
                "updatedAt": "2026-12-26T14:00:00+01:00",
                "source": "windower-slips",
                "total_slips": 3,
                "total_items": 5,
                "slips": [
                    {"slip_number": 4, "slip_id": 29315, "slip_name": "Storage Slip 04", "bag": "inventory", "bag_name": "Inventory", "slot": 40, "count": 0, "items": []},
                    {"slip_number": 11, "slip_id": 29322, "slip_name": "Storage Slip 11", "bag": "safe", "bag_name": "Mog Safe", "slot": 5, "count": 3, "items": [
                        {"id": 27667, "name": "Atrophy Chapeau +1"},
                        {"id": 27948, "name": "Atrophy Gloves +1"},
                        {"id": 27811, "name": "Atrophy Tabard +1"},
                    ]},
                    {"slip_number": 19, "slip_id": 29330, "slip_name": "Storage Slip 19", "bag": "satchel", "bag_name": "Mog Satchel", "slot": 12, "count": 2, "items": [
                        {"id": 10412, "name": "Malignance Pole"},
                        {"id": 26165, "name": "Shneddick Ring"},
                    ]},
                ],
            }
            req = urllib.request.Request(
                f"{base}/api/ingest/snapshot",
                data=json.dumps({"character": "scratcht", "name": "Scratcht", "section": "storage_slips", "payload": slips_payload}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req) as resp:
                check("POST /api/ingest/snapshot (storage_slips) returns 200", resp.status == 200)

            # Verify Currencies -> Porter Moogle row populated + searchable + expandable + zero window scroll
            pg.goto(f"{base}/stats.html?c=scratcht#currencies", wait_until="domcontentloaded")
            pg.wait_for_selector('#npc-storage-reference tr[data-npc-id="porter-moogle"] .npc-slips-details', timeout=10000)
            porter_txt = pg.locator('#npc-storage-reference tr[data-npc-id="porter-moogle"]').inner_text()
            check("Porter Moogle shows live summary (5 items across 2 slips)", "Stored (5 items across 2 slips)" in porter_txt and "Storage Slip 11 (3)" in porter_txt, porter_txt)

            # Filter NPC Storage by stored item name -> matches Porter Moogle & auto-opens details
            pg.fill(".npc-storage-filter", "Atrophy")
            check("NPC Storage search matches stored slip item 'Atrophy'", pg.locator("#npc-storage-reference tbody tr").count() == 1)
            is_open = pg.evaluate("document.querySelector('#npc-storage-reference .npc-slips-details').open")
            check("Porter Moogle <details> auto-opens on stored item search", bool(is_open))
            if SHOTS_DIR:
                pg.screenshot(path=os.path.join(SHOTS_DIR, "03-porter-moogle-slips-populated.png"), full_page=False)
            pg.fill(".npc-storage-filter", "")

            # Viewport check at 1440x900 and 1280x800 with populated slips
            m_pop_1440 = pg.evaluate("({sh: document.documentElement.scrollHeight, ih: window.innerHeight})")
            check("1440x900 (populated slips): no outer window scroll", m_pop_1440["sh"] <= m_pop_1440["ih"], str(m_pop_1440))
            pg.set_viewport_size({"width": 1280, "height": 800})
            pg.wait_for_timeout(120)
            m_pop_1280 = pg.evaluate("({sh: document.documentElement.scrollHeight, ih: window.innerHeight})")
            print(f"  MEASURE 1280x800 (populated): scrollHeight={m_pop_1280['sh']} innerHeight={m_pop_1280['ih']}")
            check("1280x800 (populated slips): no outer window scroll", m_pop_1280["sh"] <= m_pop_1280["ih"], str(m_pop_1280))

            # Zero inline styles inside Currencies layout
            inline_els = pg.evaluate("""() => {
                const root = document.querySelector('.currencies-layout');
                return [...root.querySelectorAll('[style]')].filter(e => (e.getAttribute('style') || '').trim().length > 0).length;
            }""")
            check("zero non-empty inline styles inside Currencies layout", inline_els == 0, f"got {inline_els}")

            # Verify Inventories -> Porter Slips tab & global search
            pg.set_viewport_size({"width": 1440, "height": 900})
            pg.goto(f"{base}/inventories.html?c=scratcht#porter_slips", wait_until="domcontentloaded")
            pg.wait_for_selector("#porter-slips-panel table.data tbody tr", timeout=10000)
            check("Inventories Porter Slips tab shows 5 rows", pg.locator("#porter-slips-panel table.data tbody tr").count() == 5)
            check("Inventories Porter Slips notes owned empty Storage Slip 04", "Storage Slip 04" in pg.locator("#porter-slips-panel").inner_text())
            pg.fill("#global-search", "Atrophy")
            pg.wait_for_selector("#global-results:not(.hidden) table.data tbody tr", timeout=5000)
            res_txt = pg.locator("#global-results").inner_text()
            check("Inventories global search finds Atrophy Chapeau +1 on Porter · Storage Slip 11", "Atrophy Chapeau +1" in res_txt and "Porter · Storage Slip 11" in res_txt, res_txt)
            if SHOTS_DIR:
                pg.screenshot(path=os.path.join(SHOTS_DIR, "04-inventories-porter-slips.png"), full_page=False)

            # ---- Phase 3: Trust Lineup Save-as-Script double-prepend bugfix ----
            pg.goto(f"{base}/trusts.html?c=scratcht#lineups", wait_until="domcontentloaded")
            pg.wait_for_selector("#cb-slug", timeout=10000)
            pg.fill("#cb-name", "HTM2")
            for raw_in in ["htm2", "scratcht-rdm-htm2", "scratcht-rdm-htm2.txt", "SCRATCHT-RDM-htm2"]:
                pg.fill("#cb-slug", raw_in)
                prev = pg.locator("#cb-fname-preview").inner_text()
                check(f"Save-as-Script preview normalizes '{raw_in}' -> scratcht-rdm-htm2.txt", prev == "File: scratcht-rdm-htm2.txt", prev)

            # Pick 5 learned trusts and click Save as script with already-prefixed slug
            pg.fill("#cb-slug", "scratcht-rdm-htm2")
            picks = pg.evaluate("""() => {
                const s1 = document.querySelector('#cb-slot-1');
                const opts = [...s1.querySelectorAll('option')].map(o => o.value).filter(Boolean);
                return opts.slice(0, 5);
            }""")
            for idx, name in enumerate(picks, start=1):
                pg.select_option(f"#cb-slot-{idx}", name)
            pg.click("#cb-save-script")
            pg.wait_for_function("() => document.querySelector('#cb-status').textContent.includes('Saved')", timeout=5000)
            st_txt = pg.locator("#cb-status").inner_text()
            check("Save-as-Script confirmation shows exact resolved filename", "Saved scratcht-rdm-htm2.txt" in st_txt, st_txt)
            check("scriptsDir has scratcht-rdm-htm2.txt", os.path.isfile(os.path.join(scripts_dir, "scratcht-rdm-htm2.txt")))
            check("scriptsDir does NOT have double-prepended filename", not os.path.exists(os.path.join(scripts_dir, "scratcht-rdm-scratcht-rdm-htm2.txt")))

            check("zero console errors", len(console_errs) == 0, str(console_errs))
            check("zero page errors", len(page_errs) == 0, str(page_errs))
            check("zero HTTP 4xx/5xx responses", len(bad_statuses) == 0, str(bad_statuses))
            check("zero /data/* requests", len(data_reqs) == 0, str(data_reqs))

            browser.close()
    finally:
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"SUMMARY: {PASS} passed, {FAIL} failed")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
