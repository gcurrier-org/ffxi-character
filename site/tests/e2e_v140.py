# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Playwright E2E for Site v1.4.0: Custom Lineup Builder, Windower Script Save + Overwrite UI, Battle Stats Q1 0:20 tick & Q2 descriptive reframe."""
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

SCRATCHT_DB = os.environ.get("FFXI_SCRATCHT_DB", "/workspace/v140/scratcht-copy.db")
SHOTS_DIR = os.environ.get("FFXI_V140_SHOTS", "")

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
    tmp = tempfile.mkdtemp(prefix="ffxi-e2e-v140-")
    data_root = os.path.join(tmp, "data")
    char_dir = os.path.join(data_root, "Scratcht-data")
    scripts_dir = os.path.join(tmp, "scripts")
    os.makedirs(char_dir, exist_ok=True)
    os.makedirs(scripts_dir, exist_ok=True)

    # Work strictly on a fresh temp copy of Scratcht.db (never mutate source)
    if not os.path.isfile(SCRATCHT_DB):
        print(f"Missing Scratcht DB copy at {SCRATCHT_DB}")
        sys.exit(2)
    shutil.copy2(SCRATCHT_DB, os.path.join(char_dir, "Scratcht.db"))

    # Seed a couple of Windower scripts in temp scriptsDir for overlay/comparison
    with open(os.path.join(scripts_dir, "scratcht-rdm-escha-zitah.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write('input /ma "Amchuchu" <me>\nwait 6\ninput /ma "Apururu (UC)" <me>\nwait 6\ninput /ma "Joachim" <me>\nwait 6\ninput /ma "Ulmia" <me>\nwait 6\ninput /ma "Shantotto II" <me>\n')
    with open(os.path.join(scripts_dir, "blm-equipset-5.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("input /equipset 5\n")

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
    allow_409 = [False]

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--no-sandbox"])
            ctx = browser.new_context(viewport={"width": 1360, "height": 900}, device_scale_factor=2 if SHOTS_DIR else 1)
            pg = ctx.new_page()
            pg.on("console", lambda m: console_errs.append(m.text) if (m.type == "error" and not (allow_409[0] and "409" in m.text)) else None)
            pg.on("pageerror", lambda e: page_errs.append(str(e)))
            def on_resp(r):
                if "/data/" in r.url:
                    data_reqs.append(r.url)
                if r.status >= 400:
                    if r.status == 409 and allow_409[0] and "/api/scripts/save" in r.url:
                        return
                    bad_statuses.append((r.status, r.url))
            pg.on("response", on_resp)

            # ==================== 1. Trusts -> Lineups -> Custom Lineup Builder ====================
            pg.goto(f"{base}/trusts.html?c=scratcht#lineups", wait_until="networkidle")
            pg.wait_for_selector("#builder", timeout=15000)
            pg.wait_for_selector("#cb-slot-1", timeout=15000)

            check("footer shows v1.4.1", "v1.4.1" in pg.locator("footer.foot").inner_text())
            check("pinned You slot present", pg.locator("[data-party-slot='you']").count() == 1)
            role_opts = pg.locator("#cb-your-role option").all_inner_texts()
            check("Your role offers all 6 roles including Support", len(role_opts) == 6 and "Support" in role_opts, str(role_opts))
            check("5 trust slots rendered in summon order", pg.locator("#cb-slots .cb-party-row").count() == 5)

            # Fill 5 learned trusts in summon order
            pg.fill("#cb-name", "Escha Ru'Aun Solo")
            check("slug auto-derived from name", pg.input_value("#cb-slug") == "escha-ru-aun-solo", pg.input_value("#cb-slug"))
            pg.fill("#cb-slug", "escha-ruaun-solo")
            pg.fill("#cb-notes", "Fast RDM solo farm setup")
            picks = ["Valaineral", "Apururu (UC)", "Joachim", "Ulmia", "Zeid II"]
            for i, name in enumerate(picks, start=1):
                pg.select_option(f"#cb-slot-{i}", name)

            # Verify duplicate prevention (Valaineral disabled in slot 2)
            dis_count = pg.locator("#cb-slot-2 option[value='Valaineral'][disabled]").count()
            check("duplicate trust disabled in other slots", dis_count == 1)

            # Verify live radar changes when switching Your role (Support -> Melee Fighter)
            pg.select_option("#cb-your-role", "Support")
            pts_sup = pg.locator("#cb-radar-host polygon[data-layer='base']").get_attribute("points")
            pg.select_option("#cb-your-role", "Melee Fighter")
            pts_mel = pg.locator("#cb-radar-host polygon[data-layer='base']").get_attribute("points")
            check("switching Your role updates radar live", pts_sup != pts_mel, f"{pts_sup} vs {pts_mel}")
            pg.select_option("#cb-your-role", "Support")

            # Verify Ascension toggle works on builder radar
            has_asc_on = pg.locator("#cb-radar-host polygon[data-layer='ascension']").count() == 1
            pg.uncheck("#cb-asc-toggle")
            has_asc_off = pg.locator("#cb-radar-host polygon[data-layer='ascension']").count() == 0
            pg.check("#cb-asc-toggle")
            check("Ascension toggle adds/removes teal layer on builder radar", has_asc_on and has_asc_off)

            # Verify reorder Up/Down swaps summon order + script preview
            pg.locator("[data-party-slot='1'] [data-move='down']").click()
            check("Move down swaps slot 1 and slot 2", pg.input_value("#cb-slot-1") == "Apururu (UC)" and pg.input_value("#cb-slot-2") == "Valaineral")
            pg.locator("[data-party-slot='2'] [data-move='up']").click()
            check("Move up restores slot 1", pg.input_value("#cb-slot-1") == "Valaineral")

            # Overlay compare against Windower script & generated lineup
            pg.select_option("#cb-overlay-select", "script:scratcht-rdm-escha-zitah.txt")
            pg.wait_for_selector("#cb-radar-host polygon[data-layer='script-overlay']", timeout=5000)
            check("script overlay draws dashed polygon on builder radar", pg.locator("#cb-radar-host polygon[data-layer='script-overlay']").count() == 1)
            pg.select_option("#cb-overlay-select", "gen:0")
            check("generated lineup overlay works", "Lineup 1" in pg.locator("#cb-overlay-note").inner_text())
            pg.select_option("#cb-overlay-select", "script:scratcht-rdm-escha-zitah.txt")

            # Save draft to SQLite
            pg.click("#cb-save-draft")
            pg.wait_for_selector("#cb-saved-list .cb-saved-card", timeout=5000)
            check("Save draft stores custom lineup in SQLite", "Escha Ru'Aun Solo" in pg.locator("#cb-saved-list").inner_text())

            # Capture Screenshot 1: Custom Lineup Builder (2x Retina)
            if SHOTS_DIR:
                os.makedirs(SHOTS_DIR, exist_ok=True)
                pg.set_viewport_size({"width": 1360, "height": 1400})
                pg.locator("#builder").scroll_into_view_if_needed()
                pg.wait_for_timeout(150)
                pg.locator("#builder").screenshot(path=os.path.join(SHOTS_DIR, "01-trusts-custom-builder.png"))
                pg.set_viewport_size({"width": 1360, "height": 900})

            # Reload page and verify persistence + Edit + Delete
            pg.reload(wait_until="networkidle")
            pg.wait_for_selector("#cb-saved-list .cb-saved-card", timeout=10000)
            check("saved custom lineup persists across reload", "Escha Ru'Aun Solo" in pg.locator("#cb-saved-list").inner_text())
            pg.locator("#cb-saved-list .cb-saved-card [data-act='edit']").first.click()
            check("Edit reloads saved lineup into builder", pg.input_value("#cb-name") == "Escha Ru'Aun Solo" and pg.input_value("#cb-slot-1") == "Valaineral")
            pg.fill("#cb-name", "Escha Ru'Aun v2")
            pg.click("#cb-save-draft")
            pg.wait_for_timeout(250)
            check("Update draft updates saved name", "Escha Ru'Aun v2" in pg.locator("#cb-saved-list").inner_text())

            # Save as script -> creates file in scriptsDir & refreshes Compare dropdown
            pg.click("#cb-save-script")
            pg.wait_for_timeout(300)
            saved_file = os.path.join(scripts_dir, "scratcht-rdm-escha-ruaun-solo.txt")
            check("Save as script writes file to scriptsDir", os.path.isfile(saved_file))
            if os.path.isfile(saved_file):
                raw = open(saved_file, "rb").read()
                check("saved script is UTF-8 no-BOM LF with no trailing wait 6", not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw and raw.endswith(b'input /ma "Zeid II" <me>\n'))
            cmp_opts = [o.get_attribute("value") for o in pg.locator("#scripts-file-select option").all()]
            check("Compare script dropdown refreshes immediately", "scratcht-rdm-escha-ruaun-solo.txt" in cmp_opts, str(cmp_opts))

            # Duplicate Save as script -> 409 triggers in-UI overwrite bar, confirm succeeds
            allow_409[0] = True
            pg.click("#cb-save-script")
            pg.wait_for_selector("#cb-overwrite-bar:not([hidden])", timeout=5000)
            check("duplicate script save shows in-UI overwrite confirmation", pg.locator("#cb-overwrite-bar").is_visible())
            allow_409[0] = False
            pg.click("#cb-overwrite-confirm")
            pg.wait_for_selector("#cb-overwrite-bar[hidden]", state="attached", timeout=5000)
            pg.wait_for_timeout(150)
            check("Confirm overwrite hides banner and saves", not pg.locator("#cb-overwrite-bar").is_visible() and "Saved scratcht-rdm-escha-ruaun-solo.txt" in pg.locator("#cb-status").inner_text(), f"vis={pg.locator('#cb-overwrite-bar').is_visible()} status={pg.locator('#cb-status').inner_text()!r}")

            # Delete saved lineup
            pg.locator("#cb-saved-list .cb-saved-card [data-act='delete']").first.click()
            pg.wait_for_timeout(250)
            check("Delete removes saved lineup", pg.locator("#cb-saved-list .cb-saved-card").count() == 0)

            check("Custom Lineup Builder has zero inline styles", pg.locator("#builder [style]").count() == 0)

            # ==================== 2. Battle Stats Q1 (0:20 tick) & Q2 (descriptive reframe) ====================
            pg.goto(f"{base}/battle_stats.html?c=scratcht", wait_until="networkidle")
            pg.wait_for_selector("#bs-q1-enemy", timeout=15000)
            pg.wait_for_selector("#bs-q2", timeout=15000)

            # Select Escha - Ru'Aun / Eschan Il'aern if not already selected
            enemy_vals = [o.get_attribute("value") for o in pg.locator("#bs-q1-enemy option").all()]
            if "Eschan Il'aern" in enemy_vals:
                pg.select_option("#bs-q1-enemy", "Eschan Il'aern")
                pg.wait_for_timeout(350)

            # Verify 0:20 x-axis tick label is present on Q1 synced timeline
            tick_texts = pg.locator("#bs-q1 svg text").all_text_contents()
            check("Q1 5s-bin synced timeline includes 0:20 x-axis tick", "0:20" in tick_texts, str(tick_texts))

            # Verify Q2 descriptive reframe
            q2_text = pg.locator("#bs-q2").inner_text()
            check("Q2 heading is Lineup results vs. Eschan Il'aern", "lineup results vs. eschan il'aern" in q2_text.lower(), q2_text[:160])
            check("Q2 contains zero works best wording", "works best" not in q2_text.lower())
            check("Q2 shows timestamped median seconds per kill", "median s / kill" in q2_text.lower())
            check("Q2 shows 1-lineup note or strictly historical wording", ("Only 1 lineup recorded against this enemy" in q2_text) or ("In your logs," in q2_text), q2_text[:300])
            check("Q2 shows skipped untimestamped fights chip", "without timestamps skipped" in q2_text)
            check("Q2 links to Trusts page", pg.locator("#bs-q2 a.bs-trusts-link").count() == 1)
            check("Q2 keeps collapsible Who did what table", pg.locator("#bs-q2 details.bs-lineup").count() >= 1)
            check("Battle Stats page has zero inline styles", pg.locator("[style]").count() == 0)

            # Capture Screenshot 2 & 3 (2x Retina)
            if SHOTS_DIR:
                pg.locator("#bs-q1").scroll_into_view_if_needed()
                pg.wait_for_timeout(150)
                pg.locator("#bs-q1").screenshot(path=os.path.join(SHOTS_DIR, "02-battle-stats-q1-020-tick.png"))
                pg.locator("#bs-q2").scroll_into_view_if_needed()
                pg.wait_for_timeout(150)
                pg.locator("#bs-q2").screenshot(path=os.path.join(SHOTS_DIR, "03-battle-stats-q2-reframe.png"))

            browser.close()

        check("zero /data/* requests", len(data_reqs) == 0, str(data_reqs))
        check("zero console errors", len(console_errs) == 0, str(console_errs))
        check("zero page errors", len(page_errs) == 0, str(page_errs))
        check("zero unexpected 4xx/5xx responses", len(bad_statuses) == 0, str(bad_statuses))
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\nE2E v1.4.0 summary: {PASS} passed, {FAIL} failed")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
