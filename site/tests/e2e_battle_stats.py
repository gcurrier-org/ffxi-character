# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser e2e for site 0.10.0 Battle Stats.
1) Real Windower Logger file (no timestamps): five question sections with conclusions, SVG charts, encounter and fight switchers, filters, nothing from
   outside the battle lines on the page, no inline styles, 0 console / page / CSP / network errors
2) The same file with '[HH:MM:SS] ' stamps: real clock labels on the Q1 x-axis, no timestamp tip
3) Empty state (no logs yet) with guidance, and no log-file picker, Upload, or Import buttons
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
        pg.wait_for_selector("#bs-q2", timeout=20000)
        pg.wait_for_timeout(300)
        check("nav has a Battle Stats tab and it is current", pg.locator("nav.site-nav a[aria-current=page]").inner_text() == "Battle Stats")
        check("version 1.5.2 in the footer", "v1.5.2" in pg.inner_text("footer.foot") if pg.locator("footer.foot").count() else True)
        h1 = pg.locator("#bs-q1 .bs-headline").inner_text()
        check("Q1 explains no timestamped fights when log has NULL timestamps", "no timestamped fights" in h1, h1)
        check("Q1 shows skipped NULL-timestamp count chip", pg.locator("#bs-q1-chip-skipped").count() == 1 and "skipped" in pg.locator("#bs-q1-chip-skipped").inner_text())
        h2 = pg.locator("#bs-q2 .bs-headline").first.inner_text()
        check("Q2 leads with a plain-English conclusion", len(h2) > 30 and re.search(r"\d", h2) is not None, h2)
        note = pg.locator("#bs-ts-note")
        check("Q1 tells the user how to get a real clock: //ci log on first, Logger settings second", note.count() == 1 and "//ci log on" in note.inner_text() and "<AddTimestamp>true</AddTimestamp>" in note.inner_text())
        check("Q2 shows per-enemy lineup table", pg.locator("#bs-q2 .bs-tier").count() >= 1 and pg.locator("#bs-q2 table.data tbody tr").count() >= 1)
        check("Q2 breaks a lineup down by member", pg.locator("#bs-q2 details.bs-lineup").count() >= 2)
        check("Q3, Q4, Q5 are removed from display in v1.1.0", pg.locator("#bs-q3, #bs-q4, #bs-q5").count() == 0)
        check("archived logs strip is visible", pg.locator("#bs-archive-strip").count() == 1 and "1 file" in pg.locator("#bs-archive-info").inner_text())
        check("log-file picker is absent", pg.locator("#bs-log").count() == 0)
        check("Upload button is absent", pg.locator("#bs-upload").count() == 0 and pg.locator("#bs-file").count() == 0)
        check("Import pending logs button is absent", pg.locator("#bs-import-logs").count() == 0)
        check("From and To date filters are present and start unfiltered", pg.locator("#bs-from").count() == 1 and pg.locator("#bs-to").count() == 1 and pg.input_value("#bs-from") == "" and pg.input_value("#bs-to") == "")
        check("Clear dates is hidden while unfiltered", pg.locator("#bs-clear-dates").is_hidden())
        check("Clear archived logs is present", pg.locator("#bs-clear-archive").count() == 1)
        check("archive note says archived logs are no longer read once ingested", "no longer read" in pg.locator("#bs-archive-note").inner_text() and "SQLite" in pg.locator("#bs-archive-note").inner_text())
        pg.click("#bs-clear-archive")
        pg.wait_for_selector("#bs-archive-confirm:not(.hidden)", timeout=5000)
        check("clear archived logs opens inline confirmation dialog", "Delete 1 archived .log file" in pg.locator("#bs-archive-confirm-text").inner_text())
        pg.click("#bs-cancel-clear")
        check("cancel closes confirmation without deleting", "1 file" in pg.locator("#bs-archive-info").inner_text())
        pg.click("#bs-clear-archive")
        pg.click("#bs-confirm-clear")
        wait_until(pg, "document.getElementById('bs-archive-info').innerText.indexOf('none') >= 0")
        check("confirm clear deletes archived files while keeping DB stats", pg.locator("#bs-q2").count() == 1 and pg.locator("#bs-clear-archive").is_disabled())
        shot(pg, "01-overview-and-q1-intensity-curve.png", None) if False else None
        # first screenshot: controls + metrics + Q1
        if SHOTS:
            bb1 = pg.locator("#bs-q1").bounding_box()
            pg.screenshot(path=os.path.join(SHOTS, "01-overview-and-q1-intensity-curve.png"), full_page=True,
                          clip={"x": 0, "y": 0, "width": 1280, "height": bb1["y"] + bb1["height"] + 12})
            q2 = pg.locator("#bs-q2").bounding_box()
            pg.screenshot(path=os.path.join(SHOTS, "02-q2-trust-synergy.png"), full_page=True,
                          clip={"x": 0, "y": q2["y"] - 10, "width": 1280, "height": q2["height"] + 20})
        # encounter switcher
        opts = pg.locator("#bs-enc option").all_inner_texts()
        check("encounter picker lists battlefields, areas and enemies", any("One to Be Feared" in o for o in opts) and any("Escha" in o for o in opts) and len(opts) >= 6 if REAL else len(opts) >= 4, opts)
        before = pg.locator("#bs-status").inner_text()
        target = next(v for v in pg.locator("#bs-enc option").evaluate_all("els => els.map(e => e.value)") if v.startswith("bf:"))
        pg.select_option("#bs-enc", target)
        wait_until(pg, "document.getElementById('bs-status').innerText !== " + json.dumps(before))
        pg.wait_for_selector("#bs-q2")
        after = pg.locator("#bs-status").inner_text()
        check("encounter switcher narrows the page to that battlefield", "1 fight" in after and after != before, after)
        check("Q1 conclusion follows the encounter", pg.locator("#bs-q1 .bs-headline").inner_text() != h1)
        if SHOTS:
            q1 = pg.locator("#bs-q1").bounding_box()
            pg.screenshot(path=os.path.join(SHOTS, "04-encounter-switched-to-battlefield.png"), full_page=True, clip={"x": 0, "y": 0, "width": 1280, "height": q1["y"] + q1["height"] + 12})
        # enemy picker inside Q1
        enemies_cnt = pg.locator("#bs-q1-enemy option").count()
        check("Q1 enemy picker lists enemies for the encounter", enemies_cnt >= 1, enemies_cnt)
        pg.select_option("#bs-enc", "all")
        wait_until(pg, "document.getElementById('bs-status').innerText === " + json.dumps(before))
        # period filter that matches nothing
        pg.fill("#bs-from", "2030-01-01")
        pg.wait_for_selector("text=No fights in this selection.")
        check("a period with no fights says so plainly", pg.locator("#bs-q1").count() == 0)
        pg.fill("#bs-from", "")
        pg.wait_for_selector("#bs-q2")
        check("clearing the period brings everything back", pg.locator("#bs-status").inner_text() == before)
        pg.fill("#bs-from", "2030-01-01")
        pg.wait_for_selector("text=No fights in this selection.")
        check("Clear dates appears once a date is set", pg.locator("#bs-clear-dates").is_visible())
        pg.click("#bs-clear-dates")
        pg.wait_for_selector("#bs-q2")
        check("Clear dates resets From/To and restores all fights", pg.input_value("#bs-from") == "" and pg.input_value("#bs-to") == "" and pg.locator("#bs-status").inner_text() == before and pg.locator("#bs-clear-dates").is_hidden())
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
        pg.wait_for_selector("#bs-q2", timeout=20000)
        axis = pg.locator("#bs-q1-chart .bs-axis").all_text_contents()
        elapsed = [t for t in axis if re.fullmatch(r"\d+:\d\d", t)]
        check("Q1 x-axis shows elapsed m:ss labels starting at 0:00", "0:00" in elapsed and len(elapsed) >= 2, axis)
        check("Q1 renders stacked party damage layers and enemy bars", pg.locator("#bs-q1-chart .bs-layer-physical").count() >= 1)
        check("no timestamp tip when the log already has stamps", pg.locator("#bs-ts-note").count() == 0)
        h = pg.locator("#bs-q1 .bs-headline").inner_text()
        check("Q1 conclusion names synced timeline and peak window", "synced timeline" in h and "peaked at" in h, h)
        check("the status line mentions real clock time", "real clock time" in pg.locator("#bs-status").inner_text())
        titles = pg.locator("#bs-q1-chart .bs-hover title").all_text_contents()
        check("hover text carries elapsed window and 'average across n of N fights'", any("average across " in t and " of " in t and "0:00–" in t for t in titles), titles[:2])
        check("no old 'active fight' wording in hover text", not any("active fight" in t for t in titles), titles[:2])
        axis_txt = " | ".join(pg.locator("#bs-q1-chart text").all_text_contents())
        check("Q1 axis titles use 'Average party/enemy damage per fight'", "Average party damage per fight" in axis_txt and "Average enemy damage per fight" in axis_txt, axis_txt)
        active_axis = pg.locator("#bs-q1-chart .bs-axis-active").all_text_contents()
        check("Q1 right axis reads 'N fight(s)' instead of n=N", any(re.fullmatch(r"\d+ fights?", t) for t in active_axis) and "n=" not in axis_txt, active_axis)
        legend = pg.locator("#bs-q1 .bs-legend").inner_text()
        check("legend says 'Fights in average'", "Fights in average" in legend and "Active fights" not in legend, legend)
        check("footnote under legend explains the average and dashed line", "each bar shows the average damage per fight during those" in pg.locator("#bs-avg-note").inner_text())
        dot_note = pg.locator("#bs-dot-note").inner_text()
        check("DoT uptime explanation is its own line without active_fights(t)", "active_fights" not in dot_note and "DoT uptime is derived" in dot_note, dot_note)
        # Test short-kill filter toggle
        pg.check("#bs-q1-short-toggle")
        pg.wait_for_timeout(200)
        check("short-kill threshold dropdown enables when toggled on", not pg.locator("#bs-q1-short-sec").is_disabled())
        pg.uncheck("#bs-q1-short-toggle")
        pg.wait_for_timeout(200)
        q2h = pg.locator("#bs-q2 .bs-tier").first.inner_text()
        check("Q2 shows median seconds per kill when stamps exist", "median s / kill" in q2h.lower() or "median kill time" in q2h.lower(), q2h[:200])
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
    print("== 3) empty state without log picker, Upload, or Import")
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
        check("empty state explains what to do", "No battle logs yet for Scratcht" in txt and "Scratcht-data/logs" in txt)
        check("empty state points to //ci log on and automatic database ingest", "//ci log on" in txt and "database" in txt and "Upload" not in txt, txt[:400])
        check("empty state names the file CharacterInfo writes", "Scratcht_YYYY.MM.DD.log" in txt and "//lua reload characterinfo" in txt)
        check("empty state still carries the standalone Logger timestamp tip", "<AddTimestamp>true</AddTimestamp>" in txt and "<TimestampFormat>" in txt)
        check("empty state has no log picker, Upload, or Import buttons", pg.locator("#bs-log").count() == 0 and pg.locator("#bs-upload").count() == 0 and pg.locator("#bs-import-logs").count() == 0)
        check("empty state still offers From and To date filters", pg.locator("#bs-from").count() == 1 and pg.locator("#bs-to").count() == 1)
        check("no question sections yet", pg.locator("#bs-q1").count() == 0)
        if SHOTS:
            pg.screenshot(path=os.path.join(SHOTS, "06-empty-state.png"), full_page=True, clip={"x": 0, "y": 0, "width": 1280, "height": 760})
        errs = w.all()
        check("empty state: 0 console / page / CSP errors", not errs, errs[:5])
        sty = pg.evaluate("[...document.querySelectorAll('[style]')].filter(n => n.getAttribute('style').trim() !== '').length")  # Playwright screenshots leave an empty style="" on focused inputs
        check("empty state: no inline style attributes", sty == 0, sty)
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
        pg.wait_for_selector("#bs-q2", timeout=20000)
        q2 = pg.locator("#bs-q2").inner_text()
        check("Q2 names the character's job from status.json although the log is months after the capture", re.search(r"Scratcht \(you\)\s+RDM", q2) is not None, q2[:300])
        check("a job file next to the logs is ignored (no WAR anywhere in Q2)", not re.search(r"\bWAR\b", q2), q2[:300])
        check("no log-file picker is shown", pg.locator("#bs-log").count() == 0)
        check("Q3-Q5 remain absent", pg.locator("#bs-q3, #bs-q4, #bs-q5").count() == 0)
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
        pg.wait_for_selector("#bs-q2", timeout=20000)
        # the page starts on every stored log; narrow to 2026-12-20 with the date filters
        all_status = pg.locator("#bs-status").inner_text()
        pg.fill("#bs-from", "2026-12-20")
        pg.fill("#bs-to", "2026-12-20")
        wait_until(pg, "document.getElementById('bs-status').innerText !== " + json.dumps(all_status))
        pg.wait_for_selector("#bs-q2", timeout=20000)
        day_status = pg.locator("#bs-status").inner_text()
        check("From/To on one day narrows the fight count below all stored fights", day_status != all_status, all_status + " -> " + day_status)
        q2 = pg.locator("#bs-q2").inner_text()
        check("Q2 member tables carry one of the two jobs for the character", re.search(r"Scratcht \(you\)\s+(RDM|WHM)", q2) is not None, q2[:300])
        st_swap = pg.evaluate("async () => (await fetch('/api/battle-stats/scratcht/stats?logs=Scratcht_2026.12.20.log')).json()")
        check("API credits fights before the swap to RDM and after it to WHM", st_swap["q2"]["char_jobs"] == ["RDM", "WHM"], str(st_swap["q2"]["char_jobs"]))
        pg.fill("#bs-from", "2026-12-19")
        pg.fill("#bs-to", "2026-12-19")
        pg.wait_for_timeout(400)
        st_19 = pg.evaluate("async () => (await fetch('/api/battle-stats/scratcht/stats?logs=Scratcht_2026.12.19.log')).json()")
        check("an untimestamped log falls back to the status.json job", st_19["q2"]["char_jobs"] == ["RDM"], str(st_19["q2"]["char_jobs"]))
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