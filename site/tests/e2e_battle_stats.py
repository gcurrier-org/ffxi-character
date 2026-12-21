# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser e2e for site 0.10.0 Battle Stats.
1) Real Windower Logger file (no timestamps): five question sections with conclusions, SVG charts, encounter and fight switchers, filters, nothing from
   outside the battle lines on the page, no inline styles, 0 console / page / CSP / network errors
2) The same file with '[HH:MM:SS] ' stamps: real clock labels on the Q1 x-axis, no timestamp tip
3) Empty state (no logs yet) with guidance, then an upload from the page, and a refused upload
Each scenario runs against its own temporary server on a free 127.0.0.1 port.
Usage: e2e_battle_stats.py [--shots DIR]   (screenshots only when DIR is given)"""
import json, os, re, shutil, sys, tempfile
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import battle_helpers as bh  # noqa: E402
import test_battle_stats as tb  # noqa: E402  (the made-up log builder)

REAL = tb.REAL if os.path.isfile(tb.REAL) else None
SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None
FORBIDDEN = ["excluded", "ignored", "chat", "unclassified", "non-battle", "junk", "debug", "trisvain", "kupower", "weather report", "records of eminence", "sparks"]
fails = checks = 0


def check(name, cond, detail=""):
    global fails, checks
    checks += 1
    if cond:
        print("PASS", name)
    else:
        fails += 1
        print("FAIL", name, detail)


class Watch:
    """Collects everything that must stay at zero."""
    def __init__(self, page):
        self.items = []
        page.add_init_script("window.__csp = []; document.addEventListener('securitypolicyviolation', e => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI));")
        page.on("console", lambda m: self.items.append(("console." + m.type, m.text)) if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: self.items.append(("pageerror", str(e))))
        page.on("requestfailed", lambda r: self.items.append(("requestfailed", r.url)))
        page.on("response", lambda r: self.items.append(("http %d" % r.status, r.url)) if r.status >= 400 else None)
        self.page = page

    def all(self):
        return self.items + [("csp", x) for x in self.page.evaluate("window.__csp")]


def wait_until(page, expr, timeout=15000):
    """Poll with page.evaluate: wait_for_function evals a string, which the strict CSP rightly refuses."""
    waited = 0
    while waited < timeout:
        if page.evaluate(expr):
            return
        page.wait_for_timeout(100)
        waited += 100
    raise AssertionError("timed out waiting for: " + expr)


def launch(pw):
    kw = {"executable_path": "/usr/bin/google-chrome", "args": ["--no-sandbox"]} if os.path.exists("/usr/bin/google-chrome") else {}
    return pw.chromium.launch(**kw)


def shot(page, name, sel=None, pad=10, height=None):
    if not SHOTS:
        return
    os.makedirs(SHOTS, exist_ok=True)
    path = os.path.join(SHOTS, name)
    if sel:
        bb = page.locator(sel).first.bounding_box()
        h = bb["height"] + 2 * pad if height is None else height
        page.screenshot(path=path, full_page=True, clip={"x": max(bb["x"] - pad, 0), "y": bb["y"] - pad, "width": bb["width"] + 2 * pad, "height": h})
    else:
        page.screenshot(path=path, full_page=True)


def make_char(tmp, name="Scratcht", logs=None, status_day="2026-12-20"):
    root = os.path.join(tmp, "FFXI-Character")
    ddir = bh.make_root(root, name=name, job="RDM", status_day=status_day)
    for fname, data in (logs or {}).items():
        bh.put_log(ddir, fname, data=data)
    return root, ddir


def clean_page(page, w, label):
    sty = page.evaluate("[...document.querySelectorAll('[style]')].filter(n => n.getAttribute('style').trim() !== '').map(n => n.outerHTML.slice(0, 160))")
    check(label + ": no inline style attributes anywhere (CSP style-src 'self')", not sty, sty)
    nan = page.evaluate("[...document.querySelectorAll('svg *')].filter(n => [...n.attributes].some(a => /NaN|undefined|Infinity/.test(a.value))).length")
    check(label + ": no NaN / undefined in any SVG attribute", nan == 0, nan)
    low = page.inner_text("body").lower()
    leaks = [w_ for w_ in FORBIDDEN if w_ in low]
    check(label + ": no junk-log wording or non-battle lines on the page", not leaks, leaks)
    errs = w.all()
    check(label + ": 0 console / page / CSP / network errors", not errs, errs[:5])


def scenario_real(pw):
    print("== 1) real log, no timestamps")
    if not REAL:
        print("SKIP real Logger file not present; using the made-up log instead")
        data = tb.synthetic().encode()
    else:
        data = open(REAL, "rb").read()
    tmp = tempfile.mkdtemp(prefix="ffxi-bs-e2e-")
    proc = None
    try:
        root, ddir = make_char(tmp, logs={"Scratcht_2026.12.20.log": data})
        proc, base = bh.start_server(root)
        b = launch(pw)
        pg = b.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=2)
        w = Watch(pg)
        pg.goto(base + "/battle_stats.html?c=scratcht")
        pg.wait_for_selector("#bs-q5", timeout=20000)
        pg.wait_for_timeout(300)
        check("nav has a Battle Stats tab and it is current", pg.locator("nav.site-nav a[aria-current=page]").inner_text() == "Battle Stats")
        check("version 0.10.0 in the footer", "v0.10.0" in pg.inner_text("footer.foot") if pg.locator("footer.foot").count() else True)
        for i in range(1, 6):
            hl = pg.locator("#bs-q%d .bs-headline" % i).first.inner_text()
            check("Q%d leads with a plain-English conclusion" % i, len(hl) > 30 and (i == 3 or re.search(r"\d", hl) is not None), hl)
        h1 = pg.locator("#bs-q1 .bs-headline").inner_text()
        check("Q1 names a party peak and an enemy burst", "peaked at" in h1 and "biggest enemy burst" in h1, h1)
        svgs = pg.locator("#bs-q1 svg.bs-chart")
        check("Q1 draws one SVG chart", svgs.count() == 1)
        d_party = pg.locator("#bs-q1 .bs-party-line").get_attribute("d") or ""
        d_enemy = pg.locator("#bs-q1 .bs-enemy-line").get_attribute("d") or ""
        check("Q1 has a party series and an enemy series", d_party.startswith("M") and d_enemy.startswith("M") and d_party.count("L") > 10)
        check("Q1 marks enemy danger spikes and in-sync windows", pg.locator("#bs-q1 .bs-spike").count() >= 1 and pg.locator("#bs-q1 .bs-sync").count() >= 1)
        axis = pg.locator("#bs-q1 svg .bs-axis").all_text_contents()
        check("Q1 x-axis falls back to battle events without timestamps", any("Battle events" in t for t in axis), axis[-3:])
        note = pg.locator("#bs-ts-note")
        check("Q1 tells the user how to get a real clock: //ci log on first, Logger settings second", note.count() == 1 and "//ci log on" in note.inner_text() and "<AddTimestamp>true</AddTimestamp>" in note.inner_text())
        check("Q2 shows lineup tables for the content types", pg.locator("#bs-q2 .bs-tier").count() >= 2 and pg.locator("#bs-q2 table.data tbody tr").count() >= 4)
        check("Q2 breaks a lineup down by member", pg.locator("#bs-q2 details.bs-lineup").count() >= 2)
        check("Q3 shows damage-type cards", pg.locator("#bs-q3 .bs-cat").count() >= 6)
        check("Q3 cards each carry a conclusion", all(len(t) > 20 for t in pg.locator("#bs-q3 .bs-cat .bs-headline").all_inner_texts()))
        check("Q4 shows who took the hits, healers and removals", pg.locator("#bs-q4 table.data").count() >= 3 and pg.locator("#bs-q4 .bs-danger li").count() >= 3)
        check("Q5 lists enfeebles with a verdict", pg.locator("#bs-q5 table.data tbody tr").count() >= 4 and pg.locator("#bs-q5 .badge").count() >= 4)
        shot(pg, "01-overview-and-q1-intensity-curve.png", None) if False else None
        # first screenshot: controls + metrics + Q1
        if SHOTS:
            bb1 = pg.locator("#bs-q1").bounding_box()
            pg.screenshot(path=os.path.join(SHOTS, "01-overview-and-q1-intensity-curve.png"), full_page=True,
                          clip={"x": 0, "y": 0, "width": 1280, "height": bb1["y"] + bb1["height"] + 12})
            q2 = pg.locator("#bs-q2").bounding_box(); q3 = pg.locator("#bs-q3").bounding_box()
            pg.screenshot(path=os.path.join(SHOTS, "02-q2-trust-synergy-and-q3-job-damage-types.png"), full_page=True,
                          clip={"x": 0, "y": q2["y"] - 10, "width": 1280, "height": q3["y"] + q3["height"] - q2["y"] + 20})
            q4 = pg.locator("#bs-q4").bounding_box(); q5 = pg.locator("#bs-q5").bounding_box()
            pg.screenshot(path=os.path.join(SHOTS, "03-q4-survivability-and-q5-enfeebles.png"), full_page=True,
                          clip={"x": 0, "y": q4["y"] - 10, "width": 1280, "height": q5["y"] + q5["height"] - q4["y"] + 20})
        # encounter switcher
        opts = pg.locator("#bs-enc option").all_inner_texts()
        check("encounter picker lists battlefields, areas and enemies", any("One to Be Feared" in o for o in opts) and any("Escha" in o for o in opts) and len(opts) >= 6 if REAL else len(opts) >= 4, opts)
        before = pg.locator("#bs-status").inner_text()
        target = next(v for v in pg.locator("#bs-enc option").evaluate_all("els => els.map(e => e.value)") if v.startswith("bf:"))
        pg.select_option("#bs-enc", target)
        wait_until(pg, "document.getElementById('bs-status').innerText !== " + json.dumps(before))
        pg.wait_for_selector("#bs-q5")
        after = pg.locator("#bs-status").inner_text()
        check("encounter switcher narrows the page to that battlefield", "1 fight" in after and after != before, after)
        check("Q1 conclusion follows the encounter", pg.locator("#bs-q1 .bs-headline").inner_text() != h1)
        if SHOTS:
            q1 = pg.locator("#bs-q1").bounding_box()
            pg.screenshot(path=os.path.join(SHOTS, "04-encounter-switched-to-battlefield.png"), full_page=True, clip={"x": 0, "y": 0, "width": 1280, "height": q1["y"] + q1["height"] + 12})
        # fight picker inside Q1
        fights = pg.locator("#bs-fight option").count()
        h_enc = pg.locator("#bs-q1 .bs-headline").inner_text()
        pg.select_option("#bs-fight", index=1)
        wait_until(pg, "document.querySelector('#bs-q1 .bs-headline').innerText !== " + json.dumps(h_enc) + " || " + str(fights <= 2).lower())
        check("Q1 fight picker redraws the chart for one fight", pg.locator("#bs-q1 svg.bs-chart").count() == 1)
        pg.select_option("#bs-enc", "all")
        wait_until(pg, "document.getElementById('bs-status').innerText === " + json.dumps(before))
        # period filter that matches nothing
        pg.fill("#bs-from", "2030-01-01")
        pg.wait_for_selector("text=No fights in this selection.")
        check("a period with no fights says so plainly", pg.locator("#bs-q1").count() == 0)
        pg.fill("#bs-from", "")
        pg.wait_for_selector("#bs-q5")
        check("clearing the period brings everything back", pg.locator("#bs-status").inner_text() == before)
        clean_page(pg, w, "real log")
        b.close()
    finally:
        if proc:
            proc.terminate()
        shutil.rmtree(tmp, ignore_errors=True)


def scenario_timestamps(pw):
    print("== 2) the same log with timestamps")
    text = bh.add_timestamps(tb.bs.decode_log(open(REAL, "rb").read()) if REAL else tb.synthetic(), "19:00:00", 2)
    tmp = tempfile.mkdtemp(prefix="ffxi-bs-e2e-")
    proc = None
    try:
        root, ddir = make_char(tmp, logs={"Scratcht_2026.12.20.log": text.encode()})
        proc, base = bh.start_server(root)
        b = launch(pw)
        pg = b.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=2)
        w = Watch(pg)
        pg.goto(base + "/battle_stats.html?c=scratcht")
        pg.wait_for_selector("#bs-q5", timeout=20000)
        axis = pg.locator("#bs-q1 svg .bs-axis").all_text_contents()
        clocks = [t for t in axis if re.fullmatch(r"\d\d:\d\d:\d\d", t)]
        check("Q1 x-axis shows real HH:MM:SS labels", len(clocks) >= 4, axis)
        check("Q1 axis title says clock time", any("Clock time" in t for t in axis))
        check("no timestamp tip when the log already has stamps", pg.locator("#bs-ts-note").count() == 0)
        h = pg.locator("#bs-q1 .bs-headline").inner_text()
        check("Q1 conclusion quotes a clock time", re.search(r"starting \d\d:\d\d:\d\d", h) is not None, h)
        check("the status line mentions real clock time", "real clock time" in pg.locator("#bs-status").inner_text())
        titles = pg.locator("#bs-q1 .bs-hover title").all_text_contents()
        check("hover text carries the clock time", any(re.match(r"\d\d:\d\d:\d\d ·", t) for t in titles))
        q2h = pg.locator("#bs-q2 .bs-tier").first.inner_text()
        check("Q2 ranks by seconds per kill when stamps exist", "Seconds per kill" in q2h or "seconds per kill" in q2h, q2h[:200])
        if SHOTS:
            q1 = pg.locator("#bs-q1").bounding_box()
            pg.screenshot(path=os.path.join(SHOTS, "05-q1-with-real-timestamps.png"), full_page=True, clip={"x": 0, "y": q1["y"] - 10, "width": 1280, "height": q1["height"] + 20})
        clean_page(pg, w, "timestamped log")
        b.close()
    finally:
        if proc:
            proc.terminate()
        shutil.rmtree(tmp, ignore_errors=True)


def scenario_empty_and_upload(pw):
    print("== 3) empty state and upload")
    tmp = tempfile.mkdtemp(prefix="ffxi-bs-e2e-")
    proc = None
    try:
        root, ddir = make_char(tmp, logs={})
        proc, base = bh.start_server(root)
        b = launch(pw)
        pg = b.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=2)
        w = Watch(pg)
        pg.goto(base + "/battle_stats.html?c=scratcht")
        pg.wait_for_selector("#bs-empty", timeout=20000)
        txt = pg.inner_text("#app")
        check("empty state explains what to do", "No battle logs yet for Scratcht" in txt and "Scratcht-data/logs" in txt and "Upload" in txt)
        check("empty state points to //ci log on first, then to Logger files and upload", "//ci log on" in txt and "Windower's Logger" in txt and "Upload" in txt and txt.index("//ci log on") < txt.index("Windower's Logger"), txt[:400])
        check("empty state names the file CharacterInfo writes", "Scratcht_YYYY.MM.DD.log" in txt and "//lua reload characterinfo" in txt)
        check("empty state still carries the standalone Logger timestamp tip", "<AddTimestamp>true</AddTimestamp>" in txt and "<TimestampFormat>" in txt)
        check("upload button is there", pg.locator("#bs-upload").is_visible())
        check("no question sections yet", pg.locator("#bs-q1").count() == 0)
        if SHOTS:
            pg.screenshot(path=os.path.join(SHOTS, "06-empty-state.png"), full_page=True, clip={"x": 0, "y": 0, "width": 1280, "height": 760})
        # a refused file first
        bad = os.path.join(tmp, "notes.txt")
        open(bad, "w").write("hello")
        pg.set_input_files("#bs-file", bad)
        pg.wait_for_selector("#bs-msg .callout.warn")
        check("a non-.log file is refused with a clear message", "only .log files (saved by CharacterInfo or Windower's Logger)" in pg.locator("#bs-msg").inner_text())
        check("nothing was written for the refused file", not os.path.isdir(os.path.join(ddir, "logs")) or not os.listdir(os.path.join(ddir, "logs")))
        # then a real upload
        good = os.path.join(tmp, "Scratcht_2026.12.20.log")
        with open(good, "wb") as f:
            f.write(open(REAL, "rb").read() if REAL else tb.synthetic().encode())
        pg.set_input_files("#bs-file", good)
        pg.wait_for_selector("#bs-q5", timeout=20000)
        check("uploading a log fills the page", pg.locator("#bs-q1 .bs-headline").inner_text().startswith("Your party peaked"))
        check("the file landed in <Name>-data/logs", os.path.isfile(os.path.join(ddir, "logs", "Scratcht_2026.12.20.log")))
        check("the log picker lists the new file", any("Scratcht_2026.12.20.log" in o for o in pg.locator("#bs-log option").all_inner_texts()))
        check("an upload confirmation is shown", "1 log added" in pg.locator("#bs-msg").inner_text())
        # refused uploads are 4xx on purpose: those two network errors are the expected ones, nothing else
        errs = [e for e in w.all() if not (e[0].startswith("http 4") or (e[0] == "console.error" and "status of 4" in e[1]))]
        check("empty state + upload: 0 console / page / CSP errors", not errs, errs[:5])
        sty = pg.evaluate("[...document.querySelectorAll('[style]')].filter(n => n.getAttribute('style').trim() !== '').length")  # Playwright screenshots leave an empty style="" on focused inputs
        check("empty state + upload: no inline style attributes", sty == 0, sty)
        b.close()
    finally:
        if proc:
            proc.terminate()
        shutil.rmtree(tmp, ignore_errors=True)


def scenario_jobs(pw):
    print("== 4) job from status.json (any log date), trusts from ref/trusts.json, no job sidecar")
    data = open(REAL, "rb").read() if REAL else tb.synthetic().encode()
    tmp = tempfile.mkdtemp(prefix="ffxi-bs-e2e-")
    proc = None
    try:
        # status.json captured long before the log's date, and a leftover per-log job file that must be ignored
        root, ddir = make_char(tmp, logs={"Scratcht_2026.12.20.log": data}, status_day="2026-10-01")
        with open(os.path.join(ddir, "logs", "jobs.json"), "w") as f:
            json.dump({"Scratcht_2026.12.20.log": "WAR"}, f)
        proc, base = bh.start_server(root)
        b = launch(pw)
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        w = Watch(pg)
        pg.goto(base + "/battle_stats.html?c=scratcht")
        pg.wait_for_selector("#bs-q5", timeout=20000)
        q3 = pg.locator("#bs-q3").inner_text()
        check("Q3 names the character's job from status.json although the log is months after the capture", re.search(r"RDM \(Scratcht", q3) is not None, q3[:300])
        check("a job file next to the logs is ignored (no WAR anywhere in Q3)", not re.search(r"\bWAR\b", q3), q3[:300])
        check("the character's job is never reported as missing", "not on file yet" not in q3)
        check("a jobs.json file is not listed as a log", pg.locator("#bs-log option").count() == 2 and "jobs" not in " ".join(pg.locator("#bs-log option").all_inner_texts()).lower())
        trust_jobs = pg.locator("#bs-q3 .bs-cat").all_inner_texts()
        check("trust jobs from ref/trusts.json show up (BLM leads nukes via Shantotto)" if REAL else "trust jobs from ref/trusts.json show up", any(re.search(r"BLM \(Shantotto", t) for t in trust_jobs) or not REAL, trust_jobs[:2])
        low = pg.inner_text("body").lower()
        check("no mention of a job sidecar file on the page", "jobs.json" not in low and "capture day" not in low)
        clean_page(pg, w, "job source")
        b.close()
    finally:
        if proc:
            proc.terminate()
        shutil.rmtree(tmp, ignore_errors=True)


def scenario_swap(pw):
    print("== 5) mid-session job swap from job_history.json, and the fallbacks")
    text = bh.add_timestamps(tb.bs.decode_log(open(REAL, "rb").read()) if REAL else tb.synthetic(), "19:00:00", 2)
    tmp = tempfile.mkdtemp(prefix="ffxi-bs-e2e-")
    proc = None
    try:
        root, ddir = make_char(tmp, logs={"Scratcht_2026.12.20.log": text.encode(), "Scratcht_2026.12.19.log": (REAL and open(REAL, "rb").read() or tb.synthetic().encode())})
        swap = "2026-12-20T20:30:00+01:00" if REAL else "2026-12-20T19:01:07+01:00"
        bh.put_history(ddir, [("2026-12-20T18:30:00+01:00", "RDM", "login"), (swap, "WHM", "job_change")])
        proc, base = bh.start_server(root)
        b = launch(pw)
        pg = b.new_page(viewport={"width": 1280, "height": 900}, device_scale_factor=2)
        w = Watch(pg)
        pg.goto(base + "/battle_stats.html?c=scratcht")
        pg.wait_for_selector("#bs-q5", timeout=20000)
        # the page starts on every log; pick the timestamped one so the swap sits inside it
        pg.select_option("#bs-log", label=next(o for o in pg.locator("#bs-log option").all_inner_texts() if "2026.12.20" in o))
        wait_until(pg, "document.querySelector('#bs-q3') !== null && document.getElementById('bs-q3').innerText.indexOf('WHM (Scratcht') >= 0")
        q3 = pg.locator("#bs-q3").inner_text()
        check("Q3 credits fights before the swap to RDM and after it to WHM", "RDM (Scratcht" in q3 and "WHM (Scratcht" in q3, q3[:300])
        check("Q3 says the job changed during the logs", "Your job changed during these logs (RDM, then WHM)" in q3, q3[:400])
        rows = [re.sub(r"\s+", " ", t).strip() for t in pg.locator("#bs-q3 details table tbody tr").all_text_contents()]
        check("the all-jobs table lists both of the character's jobs", any(r.startswith("RDM") for r in rows) and any(r.startswith("WHM") for r in rows), rows[:5])
        q2 = pg.locator("#bs-q2").inner_text()
        check("Q2 member tables carry one of the two jobs for the character", re.search(r"Scratcht \(you\)\s+(RDM|WHM)", q2) is not None, q2[:300])
        if SHOTS:
            q3b = pg.locator("#bs-q3").bounding_box()
            pg.screenshot(path=os.path.join(SHOTS, "07-q3-job-swap-mid-session.png"), full_page=True, clip={"x": 0, "y": q3b["y"] - 10, "width": 1280, "height": q3b["height"] + 20})
        # the untimestamped log of the 19th has no clock: status.json job (RDM), whatever the history says
        pg.select_option("#bs-log", label=next(o for o in pg.locator("#bs-log option").all_inner_texts() if "2026.12.19" in o))
        wait_until(pg, "document.getElementById('bs-q3') !== null && document.getElementById('bs-q3').innerText.indexOf('WHM (Scratcht') < 0")
        q3 = pg.locator("#bs-q3").inner_text()
        check("an untimestamped log falls back to the status.json job", "RDM (Scratcht" in q3 and "WHM (Scratcht" not in q3 and "Your job changed" not in q3, q3[:300])
        clean_page(pg, w, "job swap")
        b.close()
    finally:
        if proc:
            proc.terminate()
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    with sync_playwright() as pw:
        scenario_real(pw)
        scenario_timestamps(pw)
        scenario_empty_and_upload(pw)
        scenario_jobs(pw)
        scenario_swap(pw)
    print("%d checks, %d failed" % (checks, fails))
    print("PASS" if fails == 0 else "FAIL", "e2e_battle_stats")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
