# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser checks for auto-refresh: a page updates itself in place (never reloads, since site 0.7.9) when the selected
character's data files change, keeps its tab and sub-tab, shows what happened, ignores touches and other characters, and
copes with no data and a stopped server. The finer partial-refresh checks are in e2e_partial_refresh.py.
Starts its own servers on temporary copies of the fixture data (nothing shared is written). Dev tool, box only."""
import json, os, shutil, sys, tempfile, threading, time
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SITE, "server"))
import server  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "data")
SETTLE = 1.0          # server-side quiet window for these runs; the browser polls every 3 s
results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))


def ensure_refdb():
    """The Recipes page reads web/ref/ref.db through the server; build it (local files only) when missing or stale
    before the web folder is copied."""
    sys.path.insert(0, os.path.join(SITE, "tools"))
    import build_refdb
    build_refdb.ensure(log=lambda m: None)


def start_server(with_data=True, two=False):
    ensure_refdb()
    tmp = tempfile.mkdtemp(prefix="ffxisite-autorefresh-")
    root = os.path.join(tmp, "FFXI-Character")
    os.makedirs(os.path.join(root, "site"))
    shutil.copytree(os.path.join(SITE, "web"), os.path.join(root, "site", "web"))
    if with_data:
        install_data(root, two)
    cfg_path = os.path.join(root, "site", "server-config.json")
    with open(cfg_path, "w") as f:
        json.dump({"host": "127.0.0.1", "port": 0, "dataRoot": "..", "webRoot": "web", "refreshSettleSeconds": SETTLE}, f)
    srv = server.make_server(server.load_config(cfg_path))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if not srv.wait_ready(timeout=8):
        raise RuntimeError("server did not start")
    return srv, tmp, root


def install_data(root, two=False):
    shutil.copytree(os.path.join(FIX, "Testchar-data"), os.path.join(root, "Testchar-data"), ignore=shutil.ignore_patterns("notes"))
    idx = json.load(open(os.path.join(FIX, "characters.json")))
    if two:
        other = os.path.join(root, "Otherchar-data")
        shutil.copytree(os.path.join(root, "Testchar-data"), other)
        for dp, _, fns in os.walk(other):
            for fn in fns:
                p = os.path.join(dp, fn)
                t = open(p, encoding="utf-8").read().replace("testchar", "otherchar").replace("Testchar", "Otherchar")
                open(p, "w", encoding="utf-8").write(t)
        e = dict(idx["characters"][0])
        e.update(key="otherchar", name="Otherchar", dataDir="Otherchar-data", manifest="Otherchar-data/manifest.json")
        idx["characters"].append(e)
    atomic(os.path.join(root, "characters.json"), json.dumps(idx, indent=1))


def atomic(path, text):
    """The addon's way: write <file>.tmp, then rename over the file."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def jload(p):
    return json.load(open(p, encoding="utf-8"))


def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())


def edit_spells(ddir, extra_ids, drop=False):
    p = os.path.join(ddir, "spells.json")
    if drop:
        os.remove(p)
        return
    d = jload(p)
    d["spellIds"] = sorted(set(d["spellIds"]) | set(extra_ids))
    d["updatedAt"] = stamp()
    atomic(p, json.dumps(d))


def edit_manifest(ddir, drop_spells=False, partial_spells=False):
    p = os.path.join(ddir, "manifest.json")
    m = jload(p)
    m["updatedAt"] = stamp()
    if drop_spells:
        m["files"] = [f for f in m["files"] if f["key"] != "spells"]
    for f in m["files"]:
        if f["key"] == "spells" and partial_spells:
            f["status"] = "partial"
    atomic(p, json.dumps(m))


def burst(ddir, manifest_first=False, **kw):
    """One flush of the addon: the section file(s), then the manifest (or the other way round to prove order does not matter)."""
    steps = [lambda: edit_spells(ddir, kw.get("ids", []), kw.get("drop", False)),
             lambda: edit_manifest(ddir, drop_spells=kw.get("drop", False), partial_spells=kw.get("partial", False))]
    if manifest_first:
        steps.reverse()
    for s in steps:
        s()
        time.sleep(0.3)


def main():
    srv, tmp, root = start_server(two=True)
    base = f"http://127.0.0.1:{srv.port}"
    test_dd = os.path.join(root, "Testchar-data")
    other_dd = os.path.join(root, "Otherchar-data")
    notes_dir = os.path.join(test_dd, "notes")
    srv2 = tmp2 = root2 = None
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 1280, "height": 900})
            pg = ctx.new_page()
            navs = []
            pg.on("framenavigated", lambda f: navs.append(f.url) if f == pg.main_frame else None)
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))

            def count_label(k="blackmagic"):
                return pg.locator(f"[role=tab][data-tab={k}] .tab-label").inner_text()

            def status_now():
                return pg.locator("#refresh-status").text_content() or ""

            def reloaded(trigger, timeout=20000):
                """Run `trigger`, wait until the page has taken the new data in place. -> 1 when it did (and did not navigate)."""
                n0 = len(navs)
                pg.evaluate("document.getElementById('refresh-status').textContent = ''")
                trigger()
                end = time.time() + timeout / 1000
                while time.time() < end and not status_now():
                    pg.wait_for_timeout(200)
                pg.wait_for_timeout(1200)           # parts draw in stages
                return 1 if status_now() and len(navs) == n0 else 0

            def quiet(seconds=7.5):
                """Nothing happens: no navigation and no update shown. -> number of navigations + updates."""
                n0 = len(navs)
                pg.evaluate("document.getElementById('refresh-status').textContent = ''")
                pg.wait_for_timeout(int(seconds * 1000))
                return len(navs) - n0 + (1 if status_now() else 0)

            def open_spells(sub="blackmagic"):
                pg.goto(f"{base}/stats.html?c=testchar#spells/{sub}", wait_until="networkidle")
                pg.evaluate("localStorage.clear(); sessionStorage.clear()")
                pg.goto(f"{base}/stats.html?c=testchar#spells/{sub}", wait_until="networkidle")
                pg.wait_for_selector(f"[role=tab][data-tab={sub}][aria-selected=true]", timeout=8000)

            # ---------------------------------------------------------------- A. spells sub-tab survives a refresh
            open_spells("blackmagic")
            n_before = int(count_label().split("(")[1].rstrip(")"))
            check("autorefresh: a quiet page does not reload (7 s, two polls)", quiet(7.5) == 0)
            pg.evaluate("window.__m = 1")
            nb = reloaded(lambda: burst(test_dd, ids=[144, 145]))
            n_after = int(count_label().split("(")[1].rstrip(")"))
            check("autorefresh: new spells.json + manifest update the page in place, once", nb == 1, str(nb))
            check("autorefresh: the page was not reloaded", pg.evaluate("window.__m === 1"))
            check("autorefresh: the new data is on the page (Black Magic count)", n_after == n_before + 2, f"{n_before} -> {n_after}")
            check("autorefresh: Stats > Spells > Black Magic is still selected", pg.evaluate("location.hash") == "#spells/blackmagic"
                  and pg.locator("[role=tab][data-tab=spells][aria-selected=true]").count() == 1
                  and pg.locator("[role=tab][data-tab=blackmagic][aria-selected=true]").count() == 1)
            st = pg.locator("#refresh-status").inner_text()
            check("autorefresh: the status says what happened, plainly", st.startswith("Updated ") and "Spells" in st
                  and "wait" not in st.lower(), st)
            check("autorefresh: the data-age badge was redrawn (no longer thousands of days)", "days ago" not in pg.locator(".head-meta .badge").nth(1).inner_text(),
                  pg.locator(".head-meta").inner_text())
            check("autorefresh: no script errors", not errors, str(errors))

            # ---------------------------------------------------------------- B. burst with the manifest first, partial status shown
            nb = reloaded(lambda: burst(test_dd, manifest_first=True, ids=[148], partial=True))
            check("autorefresh: manifest written first, file after: still one update", nb == 1, str(nb))
            check("autorefresh: count includes the second burst", int(count_label().split("(")[1].rstrip(")")) == n_after + 1)
            check("autorefresh: the files-not-ok banner updated with the refresh", "spells (partial)" in pg.locator(".head-meta").inner_text(),
                  pg.locator(".head-meta").inner_text())
            def fixture_manifest():
                shutil.copy(os.path.join(FIX, "Testchar-data", "manifest.json"), os.path.join(test_dd, "manifest.json"))
                edit_manifest(test_dd)
            nb = reloaded(fixture_manifest)
            check("autorefresh: manifest alone changing is also noticed, and spells drops out of the banner", nb == 1 and "spells (partial)" not in pg.locator(".head-meta").inner_text(),
                  pg.locator(".head-meta").inner_text())

            # ---------------------------------------------------------------- C. a touch with the same bytes is not a change
            sp = os.path.join(test_dd, "spells.json")
            t = time.time() + 30
            os.utime(sp, (t, t))
            check("autorefresh: touching a file without changing it does nothing", quiet(8) == 0)

            # ---------------------------------------------------------------- D. other characters and notes do not reload this page
            check("autorefresh: another character's data change does not touch this page", (edit_spells(other_dd, [144]), edit_manifest(other_dd), quiet(8))[2] == 0)
            os.makedirs(notes_dir, exist_ok=True)
            with open(os.path.join(notes_dir, "refresh-check.md"), "w") as f:
                f.write("# note\n")
            check("autorefresh: a new note does not touch the page (notes/ is not watched)", quiet(8) == 0)

            # ---------------------------------------------------------------- E. filter + tab on another stats tab are kept
            pg.goto(f"{base}/stats.html?c=testchar#currencies", wait_until="networkidle")
            pg.wait_for_selector("input[aria-label='Filter currencies']")
            pg.fill("input[aria-label='Filter currencies']", "Tabs")
            pg.check("#show-zero")
            pg.wait_for_timeout(300)
            pg.evaluate("window.__m = 1")
            nb = reloaded(lambda: burst(test_dd, ids=[]))
            check("autorefresh: currencies refresh updates once, in place", nb == 1 and pg.evaluate("window.__m === 1"))
            check("autorefresh: the Currencies tab is still selected", pg.locator("[role=tab][data-tab=currencies][aria-selected=true]").count() == 1)
            check("autorefresh: the filter text and tick come back", pg.input_value("input[aria-label='Filter currencies']") == "Tabs" and pg.is_checked("#show-zero"),
                  pg.input_value("input[aria-label='Filter currencies']"))

            # ---------------------------------------------------------------- F. missing spells.json
            open_spells("unlearned")
            nb = reloaded(lambda: burst(test_dd, drop=True))
            body = pg.locator("[role=tabpanel]").first.inner_text()
            check("autorefresh: spells.json removed -> 'Spells have not been captured yet.' and the Spells tab stays", nb == 1
                  and "Spells have not been captured yet." in body and pg.locator("[role=tab][data-tab=spells][aria-selected=true]").count() == 1, body[:200])
            def restore_spells():
                shutil.copy(os.path.join(FIX, "Testchar-data", "spells.json"), sp)
                shutil.copy(os.path.join(FIX, "Testchar-data", "manifest.json"), os.path.join(test_dd, "manifest.json"))
                edit_manifest(test_dd)
            nb = reloaded(restore_spells)
            pg.wait_for_selector("[role=tab][data-tab=unlearned][aria-selected=true]", timeout=8000)
            check("autorefresh: spells.json back: the Unlearned sub-tab you were on returns with it", nb == 1)

            # ---------------------------------------------------------------- G. character switching
            pg.goto(f"{base}/stats.html?c=otherchar#equipment", wait_until="networkidle")
            pg.wait_for_selector("[role=tab][data-tab=equipment][aria-selected=true]")
            check("autorefresh: other character page opened", "otherchar" in pg.url)
            n0 = len(navs)
            burst(test_dd, ids=[144])
            check("autorefresh: the selected character's page ignores the first character's data", quiet(8) == 0)
            nb = reloaded(lambda: burst(other_dd, ids=[144]))
            check("autorefresh: the selected character's own data change updates it", nb == 1 and "otherchar" in pg.url
                  and pg.locator("[role=tab][data-tab=equipment][aria-selected=true]").count() == 1)

            # ---------------------------------------------------------------- H. pages that opt out
            pg.goto(f"{base}/notes.html?c=testchar", wait_until="networkidle")
            burst(test_dd, ids=[144])
            check("autorefresh: the Notes page never refreshes (own upload flow)", quiet(8) == 0)
            pg.goto(f"{base}/scoring.html?c=testchar", wait_until="networkidle")
            burst(test_dd, ids=[145])
            check("autorefresh: the Scoring page never refreshes (unsaved weights)", quiet(8) == 0)

            # ---------------------------------------------------------------- I. Characters page watches the list
            pg.goto(f"{base}/", wait_until="networkidle")
            pg.evaluate("window.__m = 1")
            def change_list():
                idx = jload(os.path.join(root, "characters.json"))
                idx["characters"][0]["itemLevel"] = 321
                idx["updatedAt"] = stamp()
                atomic(os.path.join(root, "characters.json"), json.dumps(idx))
            nb = reloaded(change_list)
            check("autorefresh: the Characters page updates in place when characters.json changes", nb == 1 and "321" in pg.locator("main").inner_text()
                  and pg.evaluate("window.__m === 1"))

            # ---------------------------------------------------------------- J. no data at all, then data appears; then the server stops
            srv2, tmp2, root2 = start_server(with_data=False)
            base2 = f"http://127.0.0.1:{srv2.port}"
            pg.goto(f"{base2}/stats.html", wait_until="load")
            pg.wait_for_selector("text=No characters yet.", timeout=8000)
            check("autorefresh: no data: the plain 'No characters yet.' message", "No characters yet." in pg.locator("main").inner_text())
            nb = reloaded(lambda: install_data(root2))
            check("autorefresh: data appearing refreshes the empty page into the Stats page", pg.locator("[role=tab]").count() >= 2 and "No characters yet." not in pg.locator("main").inner_text(),
                  f"navigations={nb}")
            srv2.shutdown()
            pg.wait_for_selector("#refresh-status:has-text('not reachable')", timeout=25000)
            check("autorefresh: server stopped -> plain 'Auto-refresh paused' status", "Auto-refresh paused" in pg.locator("#refresh-status").inner_text())
            b.close()
    finally:
        for s in (srv, srv2):
            if s:
                try:
                    s.shutdown(); s.server_close()
                except Exception:
                    pass
        for d in (tmp, tmp2):
            if d:
                shutil.rmtree(d, ignore_errors=True)

    failed = [n for n, ok, d in results if not ok]
    for n, ok, d in results:
        print(("PASS " if ok else "FAIL ") + n + (f" — {d}" if (d and not ok) else ""))
    print(f"auto-refresh e2e: {len(results) - len(failed)}/{len(results)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
