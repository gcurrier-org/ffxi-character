# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser checks for the Changes tab: it is the last nav entry on every page, the panel appears only on that tab (never on
Notes or any other page, so Notes keeps its panes and scrolling), a first visit says plainly that a snapshot was saved, later
data changes are listed, auto-refresh does not reset the baseline, Hide for now only lasts for this view, and Mark as seen
writes a new baseline. The Characters page has no Reference-data tile. Uses a temporary copy of the Testchar fixture
(example data only). Dev tool, box only."""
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


def shot(pg, name, height=900):
    """Only when CHANGES_SHOTS is set: a 1440-wide picture for the wiki, then the 1280x720 test viewport again."""
    if not SHOTS:
        return
    os.makedirs(SHOTS, exist_ok=True)
    pg.set_viewport_size({"width": 1440, "height": height})
    pg.wait_for_timeout(300)
    pg.screenshot(path=os.path.join(SHOTS, name), full_page=False)
    pg.set_viewport_size({"width": 1280, "height": 720})
    pg.wait_for_timeout(300)


def main():
    srv, tmp, root = start_server()
    base = f"http://127.0.0.1:{srv.port}"
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 1280, "height": 720})
            pg = ctx.new_page()
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            navs = []
            pg.on("framenavigated", lambda f: navs.append(f.url) if f == pg.main_frame else None)

            def goto(path, **kw):
                pg.goto(f"{base}{path}", wait_until="networkidle", **kw)
                pg.wait_for_timeout(900)

            def panel_text():
                loc = pg.locator("#changes-panel")
                return loc.inner_text() if loc.count() else ""

            def slot_text():
                loc = pg.locator("#changes-slot")
                return loc.inner_text() if loc.count() else ""

            def nav_count():
                loc = pg.locator("#changes-nav-count")
                if not loc.count() or loc.get_attribute("hidden") is not None:
                    return ""
                return loc.inner_text().strip()

            def reloaded(trigger, timeout=20000):
                """Since site 0.7.9 new data is taken in place (no reload): wait until the header says it was."""
                n0 = len(navs)
                pg.evaluate("document.getElementById('refresh-status').textContent = ''")
                trigger()
                end = time.time() + timeout / 1000
                while time.time() < end and not (pg.locator("#refresh-status").text_content() or ""):
                    pg.wait_for_timeout(200)
                pg.wait_for_timeout(1200)
                check("changes tab: new data is taken without a page reload", len(navs) == n0)

            snap = lambda: pg.evaluate("() => localStorage.getItem('ffxi.changes.snapshot.testchar')")

            # A. the nav: Changes is the last entry, after Notes, on every page; no old panel or badge in the page chrome
            pages = ["stats", "inventories", "trusts", "scoring", "missions", "travel", "notes", "changes"]
            for name in pages:
                goto(f"/{name}.html?c=testchar")
                links = pg.evaluate("() => [...document.querySelectorAll('nav.site-nav a')].map(a => a.firstChild.textContent)")
                check(f"nav: {name} lists Notes then Changes last", links[-2:] == ["Notes", "Changes"], str(links))
                check(f"nav: {name} has no #changes-panel unless it is the Changes tab", (pg.locator("#changes-panel").count() == 0) or name == "changes")
                check(f"nav: {name} has no header badge", pg.locator("#changes-badge").count() == 0)
            goto("/")
            links = pg.evaluate("() => [...document.querySelectorAll('nav.site-nav a')].map(a => a.firstChild.textContent)")
            check("nav: the Characters page lists Changes last", links[-1] == "Changes", str(links))
            check("characters page: no 'Reference data built' tile", "reference data built" not in pg.locator("main").inner_text().lower())
            check("characters page: no changes panel", pg.locator("#changes-panel").count() == 0)
            pg.evaluate("() => localStorage.clear()")

            # B. first visit on the Changes tab: a snapshot is saved and the page explains it
            goto("/changes.html?c=testchar")
            stored = snap()
            check("changes tab: first visit writes a baseline snapshot", stored is not None and '"v":1' in stored.replace(" ", ""))
            body = slot_text().lower()
            check("changes tab: first visit says a snapshot was saved", "snapshot saved" in body and "first time" in body, body)
            check("changes tab: first visit says changes show after CharacterInfo writes new data", "characterinfo writes new data" in body, body)
            check("changes tab: first visit has no panel and no buttons", pg.locator("#changes-panel").count() == 0 and pg.locator("#changes-mark-seen").count() == 0)
            check("changes tab: first visit has no nav count", nav_count() == "")
            shot(pg, "changes-tab-first-visit.png", 330)

            # C. a second look with nothing new says so
            goto("/changes.html?c=testchar")
            body = slot_text().lower()
            check("changes tab: with a baseline and no change it says nothing differs", "no changes" in body and "nothing differs" in body, body)

            # D. data changes: the tab lists them, the other pages show only a count
            apply_changes(root, spells=[144], trusts=[897], gil=49250, blm=76, echo_delta=5)
            goto("/changes.html?c=testchar")
            body = panel_text()
            check("changes tab: the panel is shown after data changed", "Changes since your last visit" in body, body[:200])
            check("changes tab: Fire is listed as a newly learned spell", "Fire" in body and "Fire II" not in body, body)
            check("changes tab: Naji is listed as a newly learned trust", "Naji" in body, body)
            check("changes tab: gil shows a signed delta", "Gil +1,000" in body and "48,250" in body and "49,250" in body, body)
            check("changes tab: main job level is listed", "Main job: BLM 75 → BLM 76" in body, body)
            check("changes tab: Echo Drops count change is across bags", "Echo Drops +5" in body and "across bags" in body, body)
            check("changes tab: the lead says a refresh does not move the snapshot", "does not change that snapshot" in body)
            check("changes tab: the nav link carries the count", nav_count() == "5", nav_count())
            check("changes tab: no script errors", not errors, str(errors))
            shot(pg, "changes-tab-panel.png", 460)

            goto("/stats.html?c=testchar")
            check("stats: no panel, only the count on the Changes link", pg.locator("#changes-panel").count() == 0 and nav_count() == "5", nav_count())
            shot(pg, "changes-nav-count.png", 330)
            if SHOTS:
                # picture only: a recent update time and an item level on the temporary copy of the example index
                cj = jload(os.path.join(root, "characters.json"))
                cj["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
                cj["characters"][0].update({"itemLevel": 119, "updatedAt": cj["updatedAt"]})
                atomic(os.path.join(root, "characters.json"), cj)
                goto("/")
                shot(pg, "characters.png")

            # E. the Notes page keeps its panes and its scrolling while changes are waiting (this was the bug)
            goto("/notes.html?c=testchar")
            m = pg.evaluate("""() => { const b = (s) => { const e = document.querySelector(s); return e ? Math.round(e.getBoundingClientRect().height) : -1; };
              return { layout: b('.notes-layout'), tree: b('.note-list'), viewer: b('.viewer'), panel: document.querySelectorAll('#changes-panel').length, count: document.querySelector('#changes-nav-count') && !document.querySelector('#changes-nav-count').hidden }; }""")
            check("notes: no changes panel on the Notes page", m["panel"] == 0, str(m))
            check("notes: the panes keep their height at 1280x720 (layout >= 380, tree >= 150)", m["layout"] >= 380 and m["tree"] >= 150, str(m))
            check("notes: the nav still shows the count", m["count"] is True, str(m))
            box = pg.locator(".note-list").bounding_box()
            pg.mouse.move(box["x"] + 20, box["y"] + 20)
            check("notes: the tree list is a real scroll area (can scroll when content is taller)",
                  pg.evaluate("() => { const l = document.querySelector('.note-list'); const css = getComputedStyle(l).overflowY; return css === 'auto' && l.clientHeight > 0; }"))

            # F. Hide for now is only for this view
            goto("/changes.html?c=testchar")
            pg.click("#changes-dismiss")
            pg.wait_for_timeout(200)
            check("changes tab: Hide for now replaces the list with a note", pg.locator("#changes-panel").count() == 0 and "hidden for this view only" in slot_text().lower(), slot_text())
            check("changes tab: Hide for now clears the nav count for this view", nav_count() == "")
            goto("/changes.html?c=testchar")
            check("changes tab: the panel returns after Hide for now and a new load", pg.locator("#changes-panel").count() == 1)
            check("changes tab: Hide for now did not write a new baseline", "Fire" in panel_text())

            # G. auto-refresh keeps the baseline, and a second change still includes the first
            apply_changes(root, spells=[145])  # Fire II, on top of Fire
            reloaded(lambda: time.sleep(0.2))  # wait for the poll after the settle window
            if pg.locator("#changes-panel").count() == 0:
                pg.wait_for_selector("#changes-panel", timeout=20000)
            body = panel_text()
            check("changes tab: auto-refresh shows the panel (baseline not reset)", "Fire" in body and "Fire II" in body, body)
            check("changes tab: auto-refresh status is present", pg.locator("#refresh-status").count() == 1)

            # H. Mark as seen writes a new baseline
            pg.click("#changes-mark-seen")
            pg.wait_for_timeout(200)
            check("changes tab: Mark as seen replaces the list with a note", pg.locator("#changes-panel").count() == 0 and "marked as seen" in slot_text().lower(), slot_text())
            check("changes tab: Mark as seen clears the nav count", nav_count() == "")
            goto("/changes.html?c=testchar")
            check("changes tab: a load after Mark as seen shows no changes", pg.locator("#changes-panel").count() == 0 and "no changes" in slot_text().lower(), slot_text())
            apply_changes(root, spells=[148])  # Fire V only as a new change
            goto("/changes.html?c=testchar")
            body = panel_text()
            check("changes tab: after Mark as seen, only later changes appear", "Fire V" in body and "Naji" not in body and "Fire II" not in body, body)
            check("changes tab: the count follows", nav_count() == "1", nav_count())

            # I. the very first look at another page also saves the baseline, and the tab then says nothing differs yet
            pg.evaluate("() => localStorage.clear()")
            goto("/stats.html?c=testchar")
            check("stats first: saves the baseline and shows no panel and no count", snap() is not None and pg.locator("#changes-panel").count() == 0 and nav_count() == "")
            goto("/changes.html?c=testchar")
            check("stats first, then the tab: explains nothing differs yet and when changes will show", "characterinfo writes new data" in slot_text().lower(), slot_text())

            # J. the Characters page: no panel or card badges
            goto("/")
            check("characters page: still no panel and no card badge", pg.locator("#changes-panel").count() == 0 and pg.locator("a.char-card .badge.gold").count() == 0)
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
