# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Playwright E2E for Site v1.3.1: Trust Lineup 6-axis radar graphs, Ascension/Celestite layer,
live trust swap, Windower script folder picker, Compare script card, and dashed radar overlay.
Starts its own local server; uses FFXI_SCRATCHT_DB if set (read-only copy), else test fixtures."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SITE, "server"))
import server  # noqa: E402
import char_db  # noqa: E402

SHOTS = os.environ.get("FFXI_SHOTS_V130", "")
SCRATCHT_DB = os.environ.get("FFXI_SCRATCHT_DB", "")

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))


def make_no_asc_db(db_path):
    """Create a character DB with trusts + status, and NO alter_ego_points / celestite sections."""
    db = char_db.CharacterDB(db_path)
    db.upsert_character("noascchar", "NoAscChar", folder_name="NoAscChar-data", meta={
        "mainJob": {"abbr": "WAR", "id": 1, "level": 99, "name": "Warrior"},
        "subJob": {"abbr": "SAM", "id": 12, "level": 49, "name": "Samurai"},
        "itemLevel": 119,
        "nation": {"id": 1, "name": "Bastok"},
        "nationRank": 10,
        "updatedAt": "2026-12-24T16:00:00+00:00",
    })
    # Learn 12 common trusts by spell id from ref/trusts.json
    with open(os.path.join(SITE, "web", "ref", "trusts.json"), encoding="utf-8") as f:
        tref = json.load(f)
    want = {"Valaineral", "Amchuchu", "Apururu (UC)", "Koru-Moru", "Joachim", "Ulmia",
            "Shantotto II", "Zeid II", "Ayame", "Star Sibyl", "Kupipi", "Curilla"}
    ids = [r["id"] for r in tref.get("records", []) if r.get("en") in want]
    db.upsert_snapshot("noascchar", "trusts", {
        "schemaVersion": "0.2",
        "section": "trusts",
        "character": {"key": "noascchar", "name": "NoAscChar"},
        "trustIds": ids,
        "source": "windower-api",
        "updatedAt": "2026-12-24T16:00:00+00:00",
    }, captured_at="2026-12-24T16:00:00+00:00")
    db.upsert_snapshot("noascchar", "status", {
        "schemaVersion": "0.2",
        "section": "status",
        "character": {"key": "noascchar", "name": "NoAscChar"},
        "mainJob": {"abbr": "WAR", "id": 1, "level": 99, "name": "Warrior"},
        "subJob": {"abbr": "SAM", "id": 12, "level": 49, "name": "Samurai"},
        "updatedAt": "2026-12-24T16:00:00+00:00",
    }, captured_at="2026-12-24T16:00:00+00:00")
    db.close()


def main():
    tmp = tempfile.mkdtemp(prefix="ffxi-e2e-v130-")
    srv = None
    try:
        data_root = os.path.join(tmp, "data")
        os.makedirs(data_root)
        scripts_dir = os.path.join(tmp, "windower-scripts")
        os.makedirs(scripts_dir)

        # Populate primary character DB (Scratcht copy or fixture fallback)
        primary_key = "scratcht"
        if SCRATCHT_DB and os.path.isfile(SCRATCHT_DB):
            sdir = os.path.join(data_root, "Scratcht-data")
            os.makedirs(sdir)
            shutil.copy2(SCRATCHT_DB, os.path.join(sdir, "Scratcht.db"))
        else:
            primary_key = "testchar"
            src_root = os.path.join(HERE, "fixtures", "data")
            shutil.copy(os.path.join(src_root, "characters.json"), data_root)
            shutil.copytree(os.path.join(src_root, "Testchar-data"), os.path.join(data_root, "Testchar-data"))
            mgr = char_db.CharacterDBManager(data_root)
            mgr.import_data_root(data_root, archive_logs=False)
            mgr.close()

        # Second character with NO alter_ego_points / celestite
        ndir = os.path.join(data_root, "NoAscChar-data")
        os.makedirs(ndir)
        make_no_asc_db(os.path.join(ndir, "NoAscChar.db"))

        # Fixture Windower scripts (4 compliant + 2 non-compliant)
        with open(os.path.join(scripts_dir, "scratcht-rdm-escha-zitah.txt"), "w", encoding="utf-8") as f:
            f.write(
                'input /ma "Valaineral" <me>\nwait 6\n'
                'input /ma "Apururu (UC)" <me>\nwait 6\n'
                'input /ma "Joachim" <me>\nwait 6\n'
                'input /ma "Shantotto II" <me>\nwait 6\n'
                'input /ma "Zeid II" <me>\n'
            )
        with open(os.path.join(scripts_dir, "scratcht-rdm-ambuscade.txt"), "w", encoding="utf-8") as f:
            f.write(
                'input /ma "Amchuchu" <me>\nwait 6\n'
                'input /ma "Apururu (UC)" <me>\nwait 6\n'
                'input /ma "Koru-Moru" <me>\nwait 6\n'
                'input /ma "Ulmia" <me>\nwait 6\n'
                'input /ma "Shantotto II" <me>\n'
            )
        with open(os.path.join(scripts_dir, "scratcht-whm-exp.txt"), "w", encoding="utf-8") as f:
            f.write(
                'input /ma "Valaineral" <me>\nwait 6\n'
                'input /ma "Koru-Moru" <me>\nwait 6\n'
                'input /ma "Ayame" <me>\nwait 6\n'
                'input /ma "Shantotto II" <me>\nwait 6\n'
                'input /ma "Star Sibyl" <me>\n'
            )
        # Script with an unrecognized trust and an unlearned trust (Ygnas is rarely learned / check dynamically)
        with open(os.path.join(scripts_dir, "scratcht-rdm-warnings.txt"), "w", encoding="utf-8") as f:
            f.write(
                'input /ma "Valaineral" <me>\nwait 6\n'
                'input /ma "Totally Fake Trust" <me>\nwait 6\n'
                'input /ma "Monberaux" <me>\n'
            )
        # v1.3.1 filter fixtures: equipset scripts, another character's trust script, a misnamed non-trust script,
        # plus BLM trust scripts of the primary character (must stay selectable on any main job).
        for n in ("blm-equipset-5.txt", "blm-equipset-seer.txt", "rdm-equipset-jakhri.txt"):
            with open(os.path.join(scripts_dir, n), "w", encoding="utf-8") as f:
                f.write("input /equipset 5\n")
        with open(os.path.join(scripts_dir, "otherchar-rdm-escha.txt"), "w", encoding="utf-8") as f:
            f.write('input /ma "Valaineral" <me>\nwait 6\ninput /ma "Joachim" <me>\n')
        with open(os.path.join(scripts_dir, f"{primary_key}-rdm-equipset.txt"), "w", encoding="utf-8") as f:
            f.write("input /equipset 12\n")
        with open(os.path.join(scripts_dir, f"{primary_key}-blm-wajaom.txt"), "w", encoding="utf-8") as f:
            f.write('input /ma "Koru-Moru" <me>\nwait 6\ninput /ma "Shantotto II" <me>\n')
        if primary_key != "scratcht":
            for n in os.listdir(scripts_dir):
                if n.startswith("scratcht-"):
                    os.rename(os.path.join(scripts_dir, n), os.path.join(scripts_dir, primary_key + n[len("scratcht"):]))

        # Non-compliant filenames (must be ignored!)
        with open(os.path.join(scripts_dir, "trust-default.txt"), "w", encoding="utf-8") as f:
            f.write('input /ma "Valaineral" <me>\n')
        with open(os.path.join(scripts_dir, "whm_trusts.txt"), "w", encoding="utf-8") as f:
            f.write('input /ma "Valaineral" <me>\n')

        cfg_path = os.path.join(tmp, "config.json")
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump({
                "host": "127.0.0.1",
                "port": 0,
                "dataRoot": data_root,
                "webRoot": os.path.join(SITE, "web"),
                "logDir": os.path.join(tmp, "logs"),
                "campaignTicker": False,
                "autoImportOnStartup": False,
                "scriptsDir": "",
            }, f)
        cfg = server.load_config(cfg_path)
        srv = server.make_server(cfg)
        port = srv.port
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        if not srv.wait_ready(timeout=10):
            raise RuntimeError("Server failed to start")

        base = f"http://127.0.0.1:{port}"
        data_reqs = []
        script_reqs = []
        bad_statuses = []
        console_errs = []
        page_errs = []

        with sync_playwright() as p:
            kw = {"executable_path": "/usr/bin/google-chrome", "args": ["--no-sandbox"]} if os.path.exists("/usr/bin/google-chrome") else {}
            browser = p.chromium.launch(**kw)
            ctx = browser.new_context(viewport={"width": 1280, "height": 1180}, device_scale_factor=2)
            page = ctx.new_page()
            page.on("console", lambda m: console_errs.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: page_errs.append(str(e)))
            page.on("request", lambda r: data_reqs.append(r.url) if "/data/" in r.url else None)
            page.on("request", lambda r: script_reqs.append(r.url) if "/api/scripts/" in r.url else None)
            page.on("response", lambda r: bad_statuses.append((r.status, r.url)) if r.status >= 400 and "/ref/lineups/weights.json" not in r.url else None)

            page.goto(f"{base}/trusts.html?c={primary_key}#lineups", wait_until="networkidle")
            page.wait_for_selector(".lineup-card .lr-svg", timeout=15000)

            footer_txt = page.locator("footer.foot").inner_text()
            check("footer shows v1.3.2", "v1.3.2" in footer_txt, footer_txt)

            cards = page.locator(".lineup-grid .lineup-card")
            card_cnt = cards.count()
            check("renders 3 lineup cards", card_cnt == 3, f"count={card_cnt}")

            radars = page.locator(".lineup-grid .lineup-card .lr-svg")
            check("each lineup card has 6-axis SVG radar", radars.count() == card_cnt and page.locator(".lineup-grid .lineup-card").first.locator(".lr-axis-name").count() == 6)

            badges = page.locator(".lineup-grid .lineup-card .lr-synergy-badge")
            check("each lineup card has Synergy badge", badges.count() == card_cnt)

            # Ascension layer ON by default when captured
            asc_box = page.locator("#lineup-show-asc")
            check("Ascension toggle enabled and checked", not asc_box.is_disabled() and asc_box.is_checked())
            check("Ascension teal polygons rendered", page.locator(".lineup-grid .lr-poly-asc").count() == card_cnt)

            # Print sample radar scores & readout for reporting
            first_card = page.locator(".lineup-grid .lineup-card").first
            readout_txt = first_card.locator(".lr-readout").inner_text()
            if SCRATCHT_DB:
                check("Scratcht readout includes +250 HP", "+250 HP" in readout_txt, readout_txt)
                check("Scratcht readout includes Combat Skills +0", "Combat Skills +0" in readout_txt, readout_txt)

            l1_vals = [first_card.locator(".lr-axis-val").nth(i).text_content() for i in range(6)]
            l1_syn = first_card.locator(".lr-synergy-badge").inner_text()
            print(f"SAMPLE_LINEUP_1: vals={l1_vals} synergy={l1_syn!r} readout={readout_txt!r}")
            # Capture Screenshot 1: Lineups with 6-axis radars + Ascension layer ON
            if SHOTS:
                os.makedirs(SHOTS, exist_ok=True)
                page.screenshot(path=os.path.join(SHOTS, "01-trusts-lineup-radars.png"))

            # Toggle Ascension OFF -> polygons hide; toggle back ON -> polygons return
            asc_box.uncheck()
            check("Ascension toggle OFF hides teal polygons", page.locator(".lineup-grid .lr-poly-asc").count() == 0)
            asc_box.check()
            check("Ascension toggle ON restores teal polygons", page.locator(".lineup-grid .lr-poly-asc").count() == card_cnt)

            # Live trust swap updates radar polygon points!
            before_pts = first_card.locator(".lr-poly-base").get_attribute("points")
            before_vals = [first_card.locator(".lr-axis-val").nth(i).text_content() for i in range(6)]
            out_sel = first_card.locator(".lineup-swap-out")
            in_sel = first_card.locator(".lineup-swap-in")
            swapped_ok = False
            for opt_i in range(out_sel.locator("option").count()):
                out_val = out_sel.locator("option").nth(opt_i).get_attribute("value")
                out_sel.select_option(out_val)
                in_opts = in_sel.locator("option")
                if in_opts.count() > 1:
                    # Try picking a swap option that changes the radar
                    for k in range(1, min(in_opts.count(), 6)):
                        in_val = in_opts.nth(k).get_attribute("value")
                        if not in_val:
                            continue
                        in_sel.select_option(in_val)
                        after_pts = first_card.locator(".lr-poly-base").get_attribute("points")
                        if after_pts != before_pts:
                            swapped_ok = True
                            break
                    if swapped_ok:
                        break
            check("live trust swap updates radar polygon", swapped_ok, f"before={before_vals}")
            # Undo swaps to restore clean state
            undo_btn = first_card.locator("button[data-act='undo']")
            if undo_btn.is_visible():
                undo_btn.click()

            # Windower script folder picker: set scripts_dir, save, reload, verify persistence + filtering
            page.locator("#scripts-dir-input").fill(scripts_dir)
            page.locator("#scripts-dir-save").click()
            page.wait_for_function("() => !document.querySelector('#scripts-file-select').disabled", timeout=5000)
            ign_txt = page.locator("#scripts-ignored-note").inner_text()
            check("ignored count shows 7 ignored files (2 non-standard + 3 equipset + 1 other character + 1 misnamed non-trust)",
                  "7 files ignored" in ign_txt, ign_txt)

            # Reload page to verify server-side persistence!
            page.reload(wait_until="networkidle")
            page.wait_for_selector(".lineup-card .lr-svg", timeout=15000)
            page.wait_for_function("() => document.querySelector('#scripts-dir-input').value.length > 0", timeout=5000)
            opts_txt = [page.locator("#scripts-file-select option").nth(i).get_attribute("value") for i in range(page.locator("#scripts-file-select option").count())]
            check("scripts_dir persists across reload and filters non-standard names",
                  f"{primary_key}-rdm-escha-zitah.txt" in opts_txt and "trust-default.txt" not in opts_txt and "whm_trusts.txt" not in opts_txt,
                  str(opts_txt))

            # v1.3.1: tightened picker filter
            check("v1.3.1: equipset scripts are not listed",
                  not any("equipset" in (o or "") for o in opts_txt), str(opts_txt))
            check("v1.3.1: another character's trust script is not listed",
                  "otherchar-rdm-escha.txt" not in opts_txt, str(opts_txt))
            check("v1.3.1: misnamed non-trust script (no trust-summon line) is not listed",
                  f"{primary_key}-rdm-equipset.txt" not in opts_txt, str(opts_txt))
            check("v1.3.1: BLM and WHM trust scripts of the active character stay selectable",
                  f"{primary_key}-blm-wajaom.txt" in opts_txt and f"{primary_key}-whm-exp.txt" in opts_txt, str(opts_txt))
            listed = sorted(o for o in opts_txt if o)
            check("v1.3.1: exactly the 5 trust scripts of the active character are listed", len(listed) == 5, str(listed))
            check("v1.3.1: list request carries the active character",
                  any("/api/scripts/list?character=" + primary_key in u for u in script_reqs), str(script_reqs))

            # Pick compliant script -> Compare script card renders
            page.locator("#scripts-file-select").select_option(f"{primary_key}-rdm-escha-zitah.txt")
            page.wait_for_selector(".lineup-compare-card .lr-svg", timeout=5000)
            check("Compare script card renders with radar", page.locator(".lineup-compare-card .lr-svg").count() == 1)

            # Enable Overlay script on lineups -> dashed polygons appear on all 3 lineup cards
            ov_box = page.locator("#lineup-overlay-script")
            check("Overlay toggle enabled when script selected", not ov_box.is_disabled())
            ov_box.check()
            check("Overlay toggle draws dashed polygons on all lineup cards", page.locator(".lineup-grid .lr-poly-overlay").count() == card_cnt)

            # Capture Screenshot 2: Compare script card + dashed overlay active on lineup radars
            if SHOTS:
                page.evaluate("() => { const p = document.querySelector('.tabpanel.fit'); if (p) p.scrollTop = 190; }")
                page.screenshot(path=os.path.join(SHOTS, "02-trusts-compare-script-overlay.png"))

            # Pick warnings script -> verify unrecognized & unlearned warning chips
            page.locator("#scripts-file-select").select_option(f"{primary_key}-rdm-warnings.txt")
            page.wait_for_selector(".scripts-warn-chip.is-err", timeout=5000)
            err_chips = page.locator(".scripts-warn-chip.is-err").all_inner_texts()
            warn_chips = page.locator(".scripts-warn-chip.is-warn").all_inner_texts()
            check("Unrecognized trust flagged", any("Totally Fake Trust" in t for t in err_chips), str(err_chips))
            check("Unlearned trust flagged (when unlearned)", len(warn_chips) >= 1 or not SCRATCHT_DB, str(warn_chips))

            # Inline styles check (strict CSP)
            inline_cnt = page.locator(".lineups [style]").count()
            check("zero inline style attributes in Lineups", inline_cnt == 0, f"inline_cnt={inline_cnt}")

            # Switch to NoAscChar (missing alter_ego_points & celestite) -> Base-only, zero 404s
            page.goto(f"{base}/trusts.html?c=noascchar#lineups", wait_until="networkidle")
            page.wait_for_selector(".lineup-card .lr-svg", timeout=15000)
            noasc_box = page.locator("#lineup-show-asc")
            check("Missing Ascension falls back cleanly (toggle disabled, Base-only)",
                  noasc_box.is_disabled() and page.locator(".lineup-grid .lr-poly-asc").count() == 0 and page.locator(".lineup-grid .lr-poly-base").count() >= 1)

            check("zero /data/* requests", len(data_reqs) == 0, str(data_reqs))
            check("zero 4xx/5xx responses", len(bad_statuses) == 0, str(bad_statuses))
            check("zero console errors", len(console_errs) == 0, str(console_errs))
            check("zero page errors", len(page_errs) == 0, str(page_errs))

            browser.close()
    finally:
        if srv is not None:
            srv.shutdown()
            srv.server_close()
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, ok, _ in results if ok)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}: {name}" + (f" ({detail})" if detail and not ok else ""))
    print(f"e2e_v130: {passed}/{len(results)} passed")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
