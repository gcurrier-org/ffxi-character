# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser checks for 'changes since last visit': a first load stores a baseline, later data changes
appear in a panel, auto-refresh does not reset that baseline, Hide for now only lasts for this view,
and Mark as seen writes a new baseline. Uses a temporary copy of the Testchar fixture (example data
only). Dev tool, box only."""
import json, os, shutil, sys, tempfile, threading, time
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SITE, "server"))
import server  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "data")
SETTLE = 1.0
SHOTS = os.environ.get("CHANGES_SHOTS", "")
results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))


def start_server():
    tmp = tempfile.mkdtemp(prefix="ffxisite-changes-")
    root = os.path.join(tmp, "FFXI-Character")
    os.makedirs(os.path.join(root, "site"))
    shutil.copytree(os.path.join(SITE, "web"), os.path.join(root, "site", "web"))
    shutil.copytree(os.path.join(FIX, "Testchar-data"), os.path.join(root, "Testchar-data"), ignore=shutil.ignore_patterns("notes"))
    shutil.copy(os.path.join(FIX, "characters.json"), os.path.join(root, "characters.json"))
    cfg_path = os.path.join(root, "site", "server-config.json")
    with open(cfg_path, "w") as f:
        json.dump({"host": "127.0.0.1", "port": 0, "dataRoot": "..", "webRoot": "web", "refreshSettleSeconds": SETTLE}, f)
    srv = server.make_server(server.load_config(cfg_path))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if not srv.wait_ready(timeout=8):
        raise RuntimeError("server did not start")
    return srv, tmp, root


def atomic(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


def jload(p):
    return json.load(open(p, encoding="utf-8"))


def apply_changes(root, *, spells=None, trusts=None, gil=None, blm=None, echo_delta=0):
    ddir = os.path.join(root, "Testchar-data")
    if spells is not None:
        s = jload(os.path.join(ddir, "spells.json"))
        s["spellIds"] = sorted(set(s["spellIds"]) | set(spells))
        atomic(os.path.join(ddir, "spells.json"), s)
    if trusts is not None:
        t = jload(os.path.join(ddir, "trusts.json"))
        t["trustIds"] = sorted(set(t["trustIds"]) | set(trusts))
        atomic(os.path.join(ddir, "trusts.json"), t)
    if gil is not None:
        c = jload(os.path.join(ddir, "currencies.json"))
        for row in c["currencies"]:
            if row["key"] == "gil":
                row["value"] = gil
        atomic(os.path.join(ddir, "currencies.json"), c)
    if blm is not None:
        st = jload(os.path.join(ddir, "status.json"))
        st["mainJob"]["level"] = blm
        atomic(os.path.join(ddir, "status.json"), st)
    if echo_delta:
        inv = os.path.join(ddir, "bags", "inventory.json")
        b = jload(inv)
        for it in b["items"]:
            if it["id"] == 4151:
                it["count"] += echo_delta
        atomic(inv, b)
    m = jload(os.path.join(ddir, "manifest.json"))
    m["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    atomic(os.path.join(ddir, "manifest.json"), m)


def shot(pg, name):
    if not SHOTS:
        return
    os.makedirs(SHOTS, exist_ok=True)
    pg.screenshot(path=os.path.join(SHOTS, name), full_page=False)


def main():
    srv, tmp, root = start_server()
    base = f"http://127.0.0.1:{srv.port}"
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 1280, "height": 900})
            pg = ctx.new_page()
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            navs = []
            pg.on("framenavigated", lambda f: navs.append(f.url) if f == pg.main_frame else None)

            def goto(path, **kw):
                pg.goto(f"{base}{path}", wait_until="networkidle", **kw)
                pg.wait_for_timeout(800)

            def panel_text():
                loc = pg.locator("#changes-panel")
                return loc.inner_text() if loc.count() else ""

            def reloaded(trigger, timeout=20000):
                with pg.expect_navigation(timeout=timeout):
                    trigger()
                pg.wait_for_load_state("networkidle")
                pg.wait_for_timeout(1200)

            # A. first visit stores a baseline and does not list the whole character as "new"
            goto("/stats.html?c=testchar")
            stored = pg.evaluate("() => localStorage.getItem('ffxi.changes.snapshot.testchar')")
            check("changes: first visit writes a baseline snapshot", stored is not None and '"v":1' in stored.replace(" ", ""))
            check("changes: first visit has no panel", pg.locator("#changes-panel").count() == 0)
            check("changes: first visit has no header badge", (pg.locator("#changes-badge").get_attribute("hidden") is not None) or pg.locator("#changes-badge").inner_text() == "")

            # B. data changes, then a manual reload, show the panel with names from the reference files
            apply_changes(root, spells=[144], trusts=[897], gil=49250, blm=76, echo_delta=5)
            goto("/stats.html?c=testchar")
            body = panel_text()
            check("changes: the panel is on the Stats page after data changed", "Changes since your last visit" in body, body[:200])
            check("changes: Fire is listed as a newly learned spell", "Fire" in body and "Fire II" not in body, body)
            check("changes: Naji is listed as a newly learned trust", "Naji" in body, body)
            check("changes: gil shows a signed delta", "Gil +1,000" in body and "48,250" in body and "49,250" in body, body)
            check("changes: main job level is listed", "Main job: BLM 75 → BLM 76" in body, body)
            check("changes: Echo Drops count change is across bags", "Echo Drops +5" in body and "across bags" in body, body)
            check("changes: the header badge points at the panel", "changes since last visit" in pg.locator("#changes-badge").inner_text().lower())
            check("changes: the lead says a refresh does not move the snapshot", "does not change that snapshot" in body)
            check("changes: no script errors after the panel is drawn", not errors, str(errors))
            shot(pg, "changes-stats-panel.png")

            # C. Hide for now is only for this view
            pg.click("#changes-dismiss")
            pg.wait_for_timeout(200)
            check("changes: Hide for now removes the panel", pg.locator("#changes-panel").count() == 0)
            goto("/stats.html?c=testchar")
            check("changes: the panel returns after Hide for now and a new load", pg.locator("#changes-panel").count() == 1)
            check("changes: Hide for now did not write a new baseline", "Fire" in panel_text())

            # D. auto-refresh keeps the baseline, and a second change still includes the first
            apply_changes(root, spells=[145])  # Fire II, on top of Fire
            reloaded(lambda: time.sleep(0.2))  # wait for the poll after the settle window
            # expect_navigation may have already fired from the auto-refresh; if the sleep was too short, wait explicitly
            if pg.locator("#changes-panel").count() == 0:
                pg.wait_for_selector("#changes-panel", timeout=20000)
            body = panel_text()
            check("changes: auto-refresh shows the panel (baseline not reset)", "Fire" in body and "Fire II" in body, body)
            check("changes: auto-refresh status is present and the panel is still there", pg.locator("#refresh-status").count() == 1)

            # E. Mark as seen writes a new baseline
            pg.click("#changes-mark-seen")
            pg.wait_for_timeout(200)
            check("changes: Mark as seen removes the panel", pg.locator("#changes-panel").count() == 0)
            goto("/stats.html?c=testchar")
            check("changes: a load after Mark as seen has no panel", pg.locator("#changes-panel").count() == 0)
            apply_changes(root, spells=[148])  # Fire V only as a new change
            goto("/stats.html?c=testchar")
            body = panel_text()
            check("changes: after Mark as seen, only later changes appear", "Fire V" in body and "Naji" not in body and "Fire II" not in body, body)

            # F. Characters page shows a badge and a combined panel
            goto("/")
            body = panel_text()
            check("changes: the Characters page has a panel", "Changes since your last visit" in body, body)
            check("changes: the Characters page names Testchar and Fire V", "Testchar" in body and "Fire V" in body, body)
            check("changes: the character card carries a changes badge", pg.locator("a.char-card .badge.gold").inner_text().lower().find("change") >= 0,
                  pg.locator("a.char-card").inner_text())
            shot(pg, "changes-characters-panel.png")
            b.close()
    finally:
        try:
            srv.shutdown(); srv.server_close()
        except Exception:
            pass
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [n for n, ok, d in results if not ok]
    for n, ok, d in results:
        print(("PASS " if ok else "FAIL ") + n + (f" — {d}" if (d and not ok) else ""))
    print(f"changes e2e: {len(results) - len(failed)}/{len(results)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
