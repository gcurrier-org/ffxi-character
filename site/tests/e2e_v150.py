# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Playwright E2E for Site v1.5.0: Stats -> Currencies NPC Storage Reference & viewport-fitted scrolling."""
import json
import os
import shutil
import sys
import tempfile
import threading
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
    os.makedirs(char_dir, exist_ok=True)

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

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--no-sandbox"])
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2 if SHOTS_DIR else 1)
            pg = ctx.new_page()
            pg.on("console", lambda m: console_errs.append(m.text) if m.type == "error" else None)
            pg.on("pageerror", lambda e: page_errs.append(str(e)))

            def on_resp(r):
                if "/data/" in r.url:
                    data_reqs.append(r.url)
                if r.status >= 400 and "favicon" not in r.url:
                    bad_statuses.append(f"{r.status} {r.url}")

            pg.on("response", on_resp)

            # 1. Load Stats -> Currencies at 1440x900
            pg.goto(f"{base}/stats.html?c=scratcht#currencies", wait_until="networkidle")
            pg.wait_for_selector("#npc-storage-reference .npc-storage-table tbody tr", timeout=10000)

            footer_txt = pg.locator("footer.foot").inner_text()
            check("footer shows v1.5.0", "v1.5.0" in footer_txt, footer_txt)

            # Check 3 currency columns above NPC Storage section
            col_cards = pg.locator(".currencies-cols .cur-col-card")
            check("3 currency column cards rendered", col_cards.count() == 3, f"got {col_cards.count()}")
            cols_box = pg.locator(".currencies-cols").bounding_box()
            npc_box = pg.locator("#npc-storage-reference").bounding_box()
            check(
                "NPC Storage section sits beneath the 3 columns",
                cols_box is not None and npc_box is not None and npc_box["y"] >= cols_box["y"] + cols_box["height"] - 1,
                f"cols={cols_box}, npc={npc_box}",
            )

            # Check required table headers
            headers = [h.strip() for h in pg.locator("#npc-storage-reference thead th").all_inner_texts()]
            check(
                "table headers are Who, Where, What they store, What they do with it",
                headers == ["WHO", "WHERE", "WHAT THEY STORE", "WHAT THEY DO WITH IT"]
                or headers == ["Who", "Where", "What they store", "What they do with it"],
                f"headers={headers}",
            )

            # Check required NPCs present
            rows = pg.locator("#npc-storage-reference tbody tr")
            check("14 retail storage NPCs rendered", rows.count() == 14, f"got {rows.count()}")
            table_text = pg.locator("#npc-storage-reference tbody").inner_text()
            for npc_name in [
                "Shami",
                "Ephemeral Moogle",
                "Monisette",
                "Sagheera",
                "Divainy-Gamainy",
                "Oseem",
                "Rolandienne",
                "Greyson",
                "Voidwatch Officers",
                "Joachim",
                "Lola",
                "Lorissa",
                "Porter Moogle",
                "Nomad Moogle",
            ]:
                check(f"NPC present: {npc_name}", npc_name in table_text)

            # Check live stored counts joined factually
            shami_txt = pg.locator('#npc-storage-reference tr[data-npc-id="shami"]').inner_text()
            check("Shami shows live seal/crest counts", "142" in shami_txt and "129" in shami_txt and "212" in shami_txt, shami_txt)
            ephem_txt = pg.locator('#npc-storage-reference tr[data-npc-id="ephemeral-moogle"]').inner_text()
            check("Ephemeral Moogle shows live crystal counts", "Stored (63 total)" in ephem_txt and "Lightning 21" in ephem_txt, ephem_txt)
            roe_txt = pg.locator('#npc-storage-reference tr[data-npc-id="roe-npcs"]').inner_text()
            check("RoE NPCs show live Copper Vouchers (20)", "Stored: 20" in roe_txt, roe_txt)
            vw_txt = pg.locator('#npc-storage-reference tr[data-npc-id="voidwatch-officers"]').inner_text()
            check("Voidwatch Officers show live Voidstones (60)", "Stored: 60" in vw_txt, vw_txt)
            joachim_txt = pg.locator('#npc-storage-reference tr[data-npc-id="joachim"]').inner_text()
            check("Joachim shows live Traverser Stones (108)", "Stored: 108" in joachim_txt, joachim_txt)

            # Zero spending nudges
            lower_npc = table_text.lower()
            for forbidden in ("don't forget to spend", "you should spend", "reminder:", "use them before", "near cap"):
                check(f"no spending nudge ({forbidden})", forbidden not in lower_npc)

            # Viewport no-window-scroll assertions at 1440x900
            m1440 = pg.evaluate("""() => {
                const colScrolls = [...document.querySelectorAll('.cur-col-card .cur-col-scroll')].map(el => ({
                    scrollHeight: el.scrollHeight, clientHeight: el.clientHeight,
                    overflowY: getComputedStyle(el).overflowY
                }));
                const npcScroll = document.querySelector('.npc-storage-scroll');
                return {
                    scrollHeight: document.documentElement.scrollHeight,
                    innerHeight: window.innerHeight,
                    hasFitClass: document.documentElement.classList.contains('stats-currencies-fit'),
                    colScrolls,
                    npcScrollHeight: npcScroll ? npcScroll.scrollHeight : 0,
                    npcClientHeight: npcScroll ? npcScroll.clientHeight : 0,
                    npcOverflowY: npcScroll ? getComputedStyle(npcScroll).overflowY : '',
                };
            }""")
            print(f"  MEASURE 1440x900: scrollHeight={m1440['scrollHeight']} innerHeight={m1440['innerHeight']} npcScroll={m1440['npcScrollHeight']}/{m1440['npcClientHeight']}")
            check("1440x900: html has stats-currencies-fit class", m1440["hasFitClass"])
            check("1440x900: no outer window vertical scroll", m1440["scrollHeight"] <= m1440["innerHeight"], f"{m1440['scrollHeight']} > {m1440['innerHeight']}")
            check("1440x900: 3-column cards have internal scroll containers", all(c["overflowY"] in ("auto", "scroll") for c in m1440["colScrolls"]), str(m1440["colScrolls"]))
            check("1440x900: NPC Storage container is internally scrollable", m1440["npcOverflowY"] in ("auto", "scroll") and m1440["npcScrollHeight"] > m1440["npcClientHeight"], str(m1440))

            if SHOTS_DIR:
                os.makedirs(SHOTS_DIR, exist_ok=True)
                pg.screenshot(path=os.path.join(SHOTS_DIR, "01-stats-currencies-npc-storage-1440x900.png"), full_page=False)

            # Test scrolling inside NPC Storage container (sticky header stays at top)
            scrolled_top = pg.evaluate("""() => {
                const sc = document.querySelector('.npc-storage-scroll');
                sc.scrollTop = 260;
                return sc.scrollTop;
            }""")
            check("NPC Storage container scrolls internally", scrolled_top > 100, f"scrollTop={scrolled_top}")
            if SHOTS_DIR:
                pg.screenshot(path=os.path.join(SHOTS_DIR, "02-stats-currencies-npc-storage-scrolled.png"), full_page=False)
            pg.evaluate("document.querySelector('.npc-storage-scroll').scrollTop = 0")

            # Test NPC Storage inline search filter
            pg.fill(".npc-storage-filter", "Jeuno")
            jeuno_count = pg.locator("#npc-storage-reference tbody tr").count()
            check("NPC Storage filter narrows rows for 'Jeuno'", 4 <= jeuno_count <= 7, f"got {jeuno_count}")
            pg.fill(".npc-storage-filter", "")
            check("NPC Storage filter reset restores all 14 rows", pg.locator("#npc-storage-reference tbody tr").count() == 14)

            # Viewport no-window-scroll assertions at 1280x800
            pg.set_viewport_size({"width": 1280, "height": 800})
            pg.wait_for_timeout(150)
            m1280 = pg.evaluate("""() => {
                const npcScroll = document.querySelector('.npc-storage-scroll');
                return {
                    scrollHeight: document.documentElement.scrollHeight,
                    innerHeight: window.innerHeight,
                    npcScrollHeight: npcScroll ? npcScroll.scrollHeight : 0,
                    npcClientHeight: npcScroll ? npcScroll.clientHeight : 0,
                };
            }""")
            print(f"  MEASURE 1280x800: scrollHeight={m1280['scrollHeight']} innerHeight={m1280['innerHeight']} npcScroll={m1280['npcScrollHeight']}/{m1280['npcClientHeight']}")
            check("1280x800: no outer window vertical scroll", m1280["scrollHeight"] <= m1280["innerHeight"], f"{m1280['scrollHeight']} > {m1280['innerHeight']}")
            check("1280x800: NPC Storage container is internally scrollable", m1280["npcScrollHeight"] > m1280["npcClientHeight"], str(m1280))

            # Zero inline styles on our Currencies + NPC Storage elements
            inline_els = pg.evaluate("""() => {
                const root = document.querySelector('.currencies-layout');
                if (!root) return ['NO_ROOT'];
                return [...root.querySelectorAll('[style]')].filter(e => (e.getAttribute('style') || '').trim().length > 0).map(e => e.tagName + '.' + e.className + ':' + e.getAttribute('style'));
            }""")
            check("zero inline style attributes inside Currencies layout", len(inline_els) == 0, str(inline_els))

            # Switching to another Stats tab restores normal layout
            pg.click('button[role="tab"][data-tab="overview"]')
            pg.wait_for_timeout(100)
            has_fit_after = pg.evaluate("document.documentElement.classList.contains('stats-currencies-fit')")
            check("switching away from Currencies removes stats-currencies-fit", not has_fit_after)
            pg.click('button[role="tab"][data-tab="currencies"]')
            pg.wait_for_timeout(100)
            has_fit_back = pg.evaluate("document.documentElement.classList.contains('stats-currencies-fit')")
            check("switching back to Currencies restores stats-currencies-fit", has_fit_back)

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
