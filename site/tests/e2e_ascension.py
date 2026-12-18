# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser e2e for site 0.9.0 Trust Ascension (Alter Ego Points + Celestite):
1) Populated character (Testchar fixture) on trusts.html and stats.html
2) Pre-0.3.0 graceful fallback (character without alter_ego_points.json / celestite.json)
Runs against its own temporary server on a free 127.0.0.1 port."""
import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
FIX = os.path.join(HERE, "fixtures", "data")
SERVER = os.path.join(SITE, "server", "server.py")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_up(base, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(base + "/data/characters.json", timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError("server did not start at " + base)


def start_server(data_root, port):
    proc = subprocess.Popen(
        [sys.executable, SERVER, "--port", str(port), "--data-root", data_root, "--no-browser"],
        cwd=SITE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    wait_up(base)
    return proc, base


def make_pre030_copy(dst):
    shutil.copyfile(os.path.join(FIX, "characters.json"), os.path.join(dst, "characters.json"))
    shutil.copytree(os.path.join(FIX, "Testchar-data"), os.path.join(dst, "Testchar-data"))
    for fn in ("alter_ego_points.json", "celestite.json"):
        p = os.path.join(dst, "Testchar-data", fn)
        if os.path.exists(p):
            os.remove(p)
    mp = os.path.join(dst, "Testchar-data", "manifest.json")
    man = json.load(open(mp, encoding="utf-8"))
    man["files"] = [f for f in man["files"] if f.get("key") not in ("alter_ego_points", "celestite")]
    json.dump(man, open(mp, "w", encoding="utf-8"), indent=2)


def main():
    fails, checks = 0, 0

    def check(name, cond, detail=""):
        nonlocal fails, checks
        checks += 1
        if cond:
            print("PASS", name)
        else:
            fails += 1
            print("FAIL", name, detail)

    tmp = tempfile.mkdtemp(prefix="ffxi-asc-e2e-")
    procs = []
    try:
        p1, base1 = start_server(FIX, free_port())
        procs.append(p1)
        pre = os.path.join(tmp, "pre030")
        os.makedirs(pre, exist_ok=True)
        make_pre030_copy(pre)
        p2, base2 = start_server(pre, free_port())
        procs.append(p2)

        with sync_playwright() as pw:
            launch_kw = {"executable_path": "/usr/bin/google-chrome", "args": ["--no-sandbox"]} if os.path.exists("/usr/bin/google-chrome") else {}
            browser = pw.chromium.launch(**launch_kw)
            pg = browser.new_page(viewport={"width": 1280, "height": 800})
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)

            # 1. Populated trusts.html
            pg.goto(base1 + "/trusts.html?c=testchar", wait_until="domcontentloaded")
            pg.wait_for_selector("#trust-ascension", timeout=10000)
            asc_text = pg.locator("#trust-ascension").inner_text()
            check("trusts: Trust Ascension section rendered", "Trust Ascension" in asc_text)
            check("trusts: unspent 60 / 1,000 shown", "60 / 1,000" in asc_text, asc_text[:300])
            check("trusts: total spent 420 / 2,310 shown", "420 / 2,310" in asc_text, asc_text[:300])
            check("trusts: all 11 upgrades present including Combat & Magic Skills",
                  all(k in asc_text for k in ("Max HP", "Max MP", "STR", "DEX", "VIT", "AGI", "INT", "MND", "CHR", "Combat Skills", "Magic Skills")))
            check("trusts: verified bonuses +250 HP, +24 MP, +25 Magic Skills",
                  "+250 HP" in asc_text and "+24 MP" in asc_text and "+25 Magic Skills" in asc_text)
            check("trusts: 6 registered Celestite shown", "registered celestite (6)" in asc_text.lower() and "Celestite (Defense)" in asc_text and "Celestite (M. Def.)" in asc_text)
            check("trusts: all 6 combat types + Lv1 + Locked slots shown",
                  all(k in asc_text for k in ("Tank", "Melee Fighter", "Ranged Fighter", "Offensive Caster", "Healer", "Support", "Lv1", "Locked")))

            # 2. Populated stats.html compact summary + link
            pg.goto(base1 + "/stats.html?c=testchar", wait_until="domcontentloaded")
            pg.wait_for_selector(".aep-summary-card", timeout=10000)
            st_text = pg.locator(".aep-summary-card").inner_text()
            href = pg.locator(".aep-summary-card a.aep-link").get_attribute("href")
            check("stats: compact Alter Ego Points card shown", "alter ego points" in st_text.lower() and "60 / 1,000" in st_text and "420 / 2,310" in st_text, st_text)
            check("stats: link points to trusts.html#trust-ascension", href == "trusts.html?c=testchar#trust-ascension", str(href))

            # 3. Pre-0.3.0 graceful fallback (no alter_ego_points.json / celestite.json)
            pg.goto(base2 + "/trusts.html?c=testchar", wait_until="domcontentloaded")
            pg.wait_for_selector("#trust-ascension", timeout=10000)
            pre_tr = pg.locator("#trust-ascension").inner_text()
            check("pre-0.3.0 trusts: graceful fallback note shown", "CharacterInfo 0.3.0+" in pre_tr, pre_tr)
            pg.goto(base2 + "/stats.html?c=testchar", wait_until="domcontentloaded")
            pg.wait_for_selector(".aep-summary-card", timeout=10000)
            pre_st = pg.locator(".aep-summary-card").inner_text()
            check("pre-0.3.0 stats: graceful fallback note shown", "CharacterInfo 0.3.0+" in pre_st, pre_st)

            check("no console/page errors", len(errs) == 0, "; ".join(errs))
            browser.close()
    finally:
        for p in procs:
            p.terminate()
            try:
                p.wait(timeout=5)
            except Exception:
                p.kill()
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"ascension e2e: {checks - fails}/{checks} passed")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
