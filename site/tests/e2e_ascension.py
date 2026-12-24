# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser e2e for v1.1.0 Trust Ascension (moved to stats.html#trust-ascension, removed from trusts.html):
1) Populated character (Testchar fixture) on stats.html#trust-ascension and trusts.html
2) Pre-0.3.0 graceful fallback (character without alter_ego_points / celestite)
3) Zero /data/* requests."""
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
            with urllib.request.urlopen(base + "/api/characters", timeout=2) as r:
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


def make_copy(dst, drop_ascension=False):
    shutil.copyfile(os.path.join(FIX, "characters.json"), os.path.join(dst, "characters.json"))
    shutil.copytree(os.path.join(FIX, "Testchar-data"), os.path.join(dst, "Testchar-data"))
    if drop_ascension:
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
        pop = os.path.join(tmp, "pop")
        os.makedirs(pop, exist_ok=True)
        make_copy(pop, drop_ascension=False)
        p1, base1 = start_server(pop, free_port())
        procs.append(p1)

        pre = os.path.join(tmp, "pre030")
        os.makedirs(pre, exist_ok=True)
        make_copy(pre, drop_ascension=True)
        p2, base2 = start_server(pre, free_port())
        procs.append(p2)

        with sync_playwright() as pw:
            launch_kw = {"executable_path": "/usr/bin/google-chrome", "args": ["--no-sandbox"]} if os.path.exists("/usr/bin/google-chrome") else {}
            browser = pw.chromium.launch(**launch_kw)
            pg = browser.new_page(viewport={"width": 1280, "height": 800})
            errs = []
            data_reqs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
            pg.on("request", lambda r: data_reqs.append(r.url) if "/data/" in r.url else None)

            # 1. trusts.html must NOT have #trust-ascension
            pg.goto(base1 + "/trusts.html?c=testchar", wait_until="networkidle")
            check("trusts: #trust-ascension removed from trusts.html", pg.locator("#trust-ascension").count() == 0)

            # 2. stats.html#trust-ascension has 11-bar AEP chart + Celestite
            pg.goto(base1 + "/stats.html?c=testchar#trust-ascension", wait_until="networkidle")
            pg.wait_for_selector("#trust-ascension svg.aep-chart-svg", timeout=10000)
            asc_text = pg.locator("#trust-ascension").inner_text()
            check("stats: Trust Ascension tab rendered", "Trust Ascension" in asc_text)
            check("stats: AEP chart has 11 columns", pg.locator("#trust-ascension svg.aep-chart-svg g.sk-col").count() == 11)
            check("stats: unspent 60 / 1,000 shown", "60 / 1,000" in asc_text, asc_text[:300])
            check("stats: total spent 420 / 2,310 shown", "420 / 2,310" in asc_text, asc_text[:300])
            check("stats: all 11 upgrades present",
                  all(k in asc_text for k in ("Max HP", "Max MP", "STR", "DEX", "VIT", "AGI", "INT", "MND", "CHR", "Combat Skills", "Magic Skills")))
            check("stats: verified bonuses +250 HP, +24 MP, +25 Magic Skills",
                  "+250 HP" in asc_text and "+24 MP" in asc_text and "+25 Magic Skills" in asc_text)
            check("stats: 6 owned Celestite shown", "owned celestite (6)" in asc_text.lower() and "Celestite (Defense)" in asc_text and "Celestite (M. Def.)" in asc_text)
            check("stats: all 6 combat types + Lv1 + Locked slots shown",
                  all(k in asc_text for k in ("Tank", "Melee Fighter", "Ranged Fighter", "Offensive Caster", "Healer", "Support", "Lv1", "Locked")))

            # 3. Pre-0.3.0 graceful fallback
            pg.goto(base2 + "/stats.html?c=testchar#trust-ascension", wait_until="networkidle")
            pg.wait_for_selector("#trust-ascension", timeout=10000)
            pre_st = pg.locator("#trust-ascension").inner_text()
            check("pre-0.3.0 stats: graceful fallback note shown", "CharacterInfo 0.3.0+" in pre_st, pre_st)

            check("zero /data/* requests", len(data_reqs) == 0, str(data_reqs))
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
