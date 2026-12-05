# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser checks for the campaign ticker: the slim bar renders on the character pages (not on Notes, Scoring or Changes), times are
shown in the viewer's time zone, expired entries drop off as the clock moves, links open the official post in a new tab with
noopener, the marquee pauses on hover, focus and the Pause button, reduced motion gets no scrolling, Notes keeps its height, and the
ticker and the data auto-refresh stay independent (polling never asks for campaigns; a ticker cache update neither reloads the page nor
moves the data version). Example data only: a temporary Testchar copy and made-up campaigns dated far in the future. Dev tool, box only."""
import datetime as dt
import json, os, re, shutil, sys, tempfile, threading, time
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SITE, "server"))
import server  # noqa: E402
import campaigns  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "data")
SHOTS = os.environ.get("TICKER_SHOTS", "")
results = []
OFFICIAL = "https://www.playonline.com/pcd2/topics/ff11eu/detail/40477/detail.html"
SHORT = "https://sqex.to/N3YQR"


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def item(title, url, periods, published=None):
    return {"title": title, "url": url, "published": published, "periods": [
        {"label": l, "start": s, "end": e, "raw": ""} for (l, s, e) in periods]}


def base_items():
    return [
        item("Winter Adventures Campaign", OFFICIAL, [("Phase 1", "2020-01-01T08:00:00Z", "2020-01-02T14:59:00Z"),
                                                       ("Phase 2", "2020-01-01T08:00:00Z", "2099-01-15T14:59:00Z")]),
        item("February Login Campaign", SHORT, [("Point distribution", "2099-02-01T08:00:00Z", "2099-02-11T14:59:00Z")]),
        item("Summer Campaign", OFFICIAL, [("", "2020-01-01T08:00:00Z", "2099-07-15T14:59:00Z")]),
        item("Mystery Campaign", SHORT, [], published=iso(now_utc())),
    ]


def feed_xml(title, end_iso):
    end = dt.datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
    wd = end.strftime("%A")
    desc = ("<![CDATA[<strong>Campaign Period:</strong><br><strong>\u25a0 Phase 1</strong><br><strong><font color=\"red\">"
            "Friday, 1 January, 2100, at 8:00 a.m. (GMT) to %s, %d %s, %d, at %d:%02d a.m. (GMT)</font></strong><br>]]>"
            % (wd, end.day, end.strftime("%B"), end.year, end.hour, end.minute))
    return ('<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/"><item rdf:about="%s"><title>%s</title><link>%s</link><description>%s</description>'
            '<dc:date>Fri, 04 Dec 2026 17:00:00 JST</dc:date></item></rdf:RDF>' % (OFFICIAL, title, OFFICIAL, desc))


def write_cache(path, items, as_of=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    doc = {"schema": campaigns.SCHEMA, "region": "eu", "fetchedAt": as_of or iso(now_utc() - dt.timedelta(minutes=7)),
           "source": {"name": "PlayOnline", "url": campaigns.SOURCE_PAGES["eu"], "feed": campaigns.FEEDS["eu"]}, "items": items, "warnings": []}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)


def start_server():
    tmp = tempfile.mkdtemp(prefix="ffxisite-ticker-e2e-")
    root = os.path.join(tmp, "FFXI-Character")
    os.makedirs(os.path.join(root, "site"))
    shutil.copytree(os.path.join(SITE, "web"), os.path.join(root, "site", "web"))
    shutil.copytree(os.path.join(FIX, "Testchar-data"), os.path.join(root, "Testchar-data"), ignore=shutil.ignore_patterns("notes"))
    shutil.copy(os.path.join(FIX, "characters.json"), os.path.join(root, "characters.json"))
    cache = os.path.join(root, "site", "logs", "campaigns-cache.json")
    write_cache(cache, base_items())
    cfg_path = os.path.join(root, "site", "server-config.json")
    with open(cfg_path, "w") as f:
        json.dump({"host": "127.0.0.1", "port": 0, "dataRoot": "..", "webRoot": "web", "refreshSettleSeconds": 1.0}, f)
    srv = server.make_server(server.load_config(cfg_path))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if not srv.wait_ready(timeout=8):
        raise RuntimeError("server did not start")
    return srv, tmp, root


def local_text(iso_s, tz, with_weekday=True):
    d = dt.datetime.fromisoformat(iso_s.replace("Z", "+00:00")).astimezone(ZoneInfo(tz))
    return d.strftime("%a ") + str(d.day) + d.strftime(" %b, %H:%M")


def main():
    srv, tmp, root = start_server()
    svc = srv.cfg["_campaigns"]
    base = f"http://127.0.0.1:{srv.port}"

    def set_doc(items, as_of=None, enabled=True):
        svc.enabled = enabled
        svc._doc = None if items is None else {"schema": campaigns.SCHEMA, "region": "eu", "fetchedAt": as_of or iso(now_utc() - dt.timedelta(minutes=7)),
                                               "source": {"name": "PlayOnline", "url": campaigns.SOURCE_PAGES["eu"]}, "items": items, "warnings": []}
        svc._publish()

    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])

            def new_ctx(tz="Europe/Berlin", **kw):
                ctx = b.new_context(viewport={"width": 1280, "height": 720}, locale="en-GB", timezone_id=tz, **kw)
                ctx.route(re.compile(r"https://(www\.playonline\.com|sqex\.to)/.*"), lambda r: r.fulfill(status=200, content_type="text/html", body="<p>official post</p>"))
                return ctx

            ctx = new_ctx()
            pg = ctx.new_page()
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))

            def goto(path, page=None):
                (page or pg).goto(f"{base}{path}", wait_until="networkidle")
                (page or pg).wait_for_timeout(700)

            def bar_text():
                loc = pg.locator("#campaign-ticker")
                return loc.inner_text() if loc.count() and loc.is_visible() else ""

            # A. where the bar is
            for name in ["", "stats", "inventories", "trusts", "missions", "travel"]:
                goto(f"/{name + '.html' if name else ''}?c=testchar" if name else "/")
                check(f"bar: shown on /{name or 'index'}", pg.locator("#campaign-ticker").is_visible(), bar_text()[:80])
            for name in ["notes", "scoring", "changes"]:
                goto(f"/{name}.html?c=testchar")
                check(f"bar: not on {name}", pg.locator("#campaign-ticker").count() == 0)

            # B. content: expired phase dropped, upcoming says starts, open says end time not stated, times in Berlin time
            goto("/stats.html?c=testchar")
            t = bar_text()
            check("content: active campaign with its phase and end in Europe/Berlin time",
                  "Winter Adventures Campaign" in t and "Phase 2" in t and ("ends " + local_text("2099-01-15T14:59:00Z", "Europe/Berlin")) in t, t)
            real = pg.eval_on_selector_all("#campaign-ticker .ticker-item:not([aria-hidden])", "els => els.map(e => e.innerText)")
            check("content: the expired phase 1 is not listed (one entry for that campaign, phase 2)", len([x for x in real if "Winter Adventures" in x]) == 1 and not any("Phase 1" in x for x in real), str(real))
            check("content: upcoming one shows start and end", ("starts " + local_text("2099-02-01T08:00:00Z", "Europe/Berlin")) in t and ("ends " + local_text("2099-02-11T14:59:00Z", "Europe/Berlin")) in t, t)
            check("content: summer entry uses summer time (CEST, +2h)", ("ends " + local_text("2099-07-15T14:59:00Z", "Europe/Berlin")) in t and "16:59" in t, t)
            check("content: a post without a readable end says so", "Mystery Campaign" in t and "end time not stated" in t, t)
            check("content: cache date and source are shown", "Campaigns as of" in t and "Source: PlayOnline" in t, t)
            src = pg.locator("#campaign-ticker a.ticker-src")
            check("content: source link goes to the official page", src.get_attribute("href") == campaigns.SOURCE_PAGES["eu"] and "noopener" in (src.get_attribute("rel") or "") and src.get_attribute("target") == "_blank")
            check("content: no money, value or spend words", not re.search(r"\b(gil|worth|value|buy|sell|spend|profit|price)\b", t, re.I), t)
            lt = ctx.new_page()
            lt.goto(f"{base}/stats.html?c=testchar", wait_until="networkidle")
            lt.close()
            ctx_la = new_ctx("America/Los_Angeles")
            pla = ctx_la.new_page()
            pla.goto(f"{base}/stats.html?c=testchar", wait_until="networkidle")
            pla.wait_for_timeout(700)
            tla = pla.locator("#campaign-ticker").inner_text()
            check("timezone: same campaign in Los Angeles time", ("ends " + local_text("2099-01-15T14:59:00Z", "America/Los_Angeles")) in tla and "06:59" in tla, tla)
            check("timezone: LA summer entry is PDT (07:59)", ("ends " + local_text("2099-07-15T14:59:00Z", "America/Los_Angeles")) in tla and "07:59" in tla, tla)
            ctx_la.close()

            # C. size and fit
            box = pg.locator("#campaign-ticker").bounding_box()
            check("slim: the bar is one line (<= 40 px high) right under the header", box["height"] <= 40 and box["y"] < 200, str(box))
            check("slim: no horizontal scroll on the page", pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth"))

            # D. links open the official post in a new tab, noopener
            link = pg.locator("#campaign-ticker a.ticker-link").first
            check("links: href is the official post, new tab, rel noopener noreferrer",
                  link.get_attribute("href") in (OFFICIAL, SHORT) and link.get_attribute("target") == "_blank" and "noopener" in link.get_attribute("rel") and "noreferrer" in link.get_attribute("rel"))
            pg.hover("#campaign-ticker .ticker-view")   # a moving target pauses under the pointer, as it does for a person
            pg.wait_for_timeout(200)
            vis = pg.evaluate_handle("""() => { const v = document.querySelector('#campaign-ticker .ticker-view').getBoundingClientRect();
                return [...document.querySelectorAll('#campaign-ticker .ticker-item:not([aria-hidden]) a.ticker-link')].find(a => { const r = a.getBoundingClientRect(); return r.left > v.left + 40 && r.right < v.right - 40; }) || null; }""").as_element()
            check("links: a link is on screen to click", vis is not None)
            link = pg.locator("#campaign-ticker a.ticker-link").first if vis is None else vis
            with ctx.expect_page() as popup_info:
                link.click()
            popup = popup_info.value
            popup.wait_for_load_state()
            check("links: clicking opens the post in a new tab with no opener", popup.url in (OFFICIAL, SHORT) and popup.evaluate("() => window.opener === null"), popup.url)
            popup.close()
            check("links: every ticker link is https on an official host", all(re.match(r"^https://(www\.playonline\.com|sqex\.to)/", h or "") for h in pg.eval_on_selector_all("#campaign-ticker a.ticker-link", "els => els.map(e => e.href)")))

            # E. short content does not scroll; long content scrolls, pauses on hover / focus / the Pause button
            set_doc(base_items()[:1])
            goto("/stats.html?c=testchar")
            check("motion: short content just sits there (no scrolling, no Pause button)", not pg.evaluate("() => document.getElementById('campaign-ticker').classList.contains('is-scrolling')") and not pg.locator("#campaign-ticker .ticker-pause").is_visible())
            long_items = [item("Extra Long Campaign Name Number %d for the Marquee Test" % i, OFFICIAL, [("Phase %d" % i, "2020-01-01T08:00:00Z", "2099-03-%02dT14:59:00Z" % (i + 1))]) for i in range(1, 8)]
            set_doc(long_items)
            goto("/stats.html?c=testchar")
            state = lambda: pg.evaluate("() => { const t = document.querySelector('#campaign-ticker .ticker-track'); const cs = getComputedStyle(t); return { name: cs.animationName, play: cs.animationPlayState, scrolling: document.getElementById('campaign-ticker').classList.contains('is-scrolling') }; }")
            s = state()
            check("motion: long content scrolls (CSS animation)", s["scrolling"] and s["name"] == "ticker-scroll" and s["play"] == "running", str(s))
            check("motion: the looped copy is hidden from assistive tech and keyboard", pg.evaluate("() => { const c = [...document.querySelectorAll('#campaign-ticker .ticker-item[aria-hidden=true] a')]; return c.length > 0 && c.every(a => a.tabIndex === -1); }"))
            pg.hover("#campaign-ticker .ticker-view")
            pg.wait_for_timeout(150)
            check("motion: hover pauses", state()["play"] == "paused", str(state()))
            pg.mouse.move(5, 500)
            pg.wait_for_timeout(150)
            check("motion: leaving resumes", state()["play"] == "running", str(state()))
            pg.focus("#campaign-ticker a.ticker-link")
            pg.wait_for_timeout(150)
            check("motion: keyboard focus on a link pauses", state()["play"] == "paused", str(state()))
            pg.evaluate("() => document.activeElement.blur()")
            pg.wait_for_timeout(150)
            check("motion: blur resumes", state()["play"] == "running", str(state()))
            pg.click("#campaign-ticker .ticker-pause")
            pg.mouse.move(5, 500)
            pg.wait_for_timeout(150)
            check("motion: the Pause button pauses and says Play", state()["play"] == "paused" and pg.locator("#campaign-ticker .ticker-pause").inner_text() == "Play" and pg.locator("#campaign-ticker .ticker-pause").get_attribute("aria-pressed") == "true")
            pg.click("#campaign-ticker .ticker-pause")
            pg.mouse.move(5, 500)
            pg.wait_for_timeout(150)
            check("motion: pressing it again resumes", state()["play"] == "running")
            check("slim: still one line with long content", pg.locator("#campaign-ticker").bounding_box()["height"] <= 40)
            shot(pg, "ticker-stats.png")

            # F. reduced motion: no scrolling, rotate one entry at a time
            rctx = new_ctx(reduced_motion="reduce")
            rpg = rctx.new_page()
            rpg.goto(f"{base}/stats.html?c=testchar", wait_until="networkidle")
            rpg.wait_for_timeout(700)
            rs = rpg.evaluate("() => { const t = document.querySelector('#campaign-ticker .ticker-track'); const bar = document.getElementById('campaign-ticker'); return { name: getComputedStyle(t).animationName, scrolling: bar.classList.contains('is-scrolling'), rotating: bar.classList.contains('is-rotating'), visible: [...bar.querySelectorAll('.ticker-item')].filter(e => getComputedStyle(e).display !== 'none').map(e => e.innerText) }; }")
            check("reduced motion: no scrolling animation", rs["name"] == "none" and not rs["scrolling"], str(rs))
            check("reduced motion: one entry at a time, rotating", rs["rotating"] and len(rs["visible"]) == 1, str(rs))
            first = rs["visible"][0]
            rpg.wait_for_timeout(7600)
            second = rpg.evaluate("() => [...document.querySelectorAll('#campaign-ticker .ticker-item')].filter(e => getComputedStyle(e).display !== 'none').map(e => e.innerText)")
            check("reduced motion: it moves on to the next entry after a few seconds", len(second) == 1 and second[0] != first, f"{first!r} -> {second!r}")
            rpg.hover("#campaign-ticker .ticker-view")
            held = rpg.evaluate("() => [...document.querySelectorAll('#campaign-ticker .ticker-item')].filter(e => getComputedStyle(e).display !== 'none').map(e => e.innerText)")
            rpg.wait_for_timeout(7600)
            still = rpg.evaluate("() => [...document.querySelectorAll('#campaign-ticker .ticker-item')].filter(e => getComputedStyle(e).display !== 'none').map(e => e.innerText)")
            check("reduced motion: hovering holds the current entry", held == still, f"{held!r} -> {still!r}")
            rctx.close()

            # G. Notes keeps its height and scroll (the bar is not there, and a long list changes nothing)
            goto("/notes.html?c=testchar")
            m = pg.evaluate("""() => { const h = (s) => { const e = document.querySelector(s); return e ? Math.round(e.getBoundingClientRect().height) : -1; };
              return { layout: h('.notes-layout'), tree: h('.note-list'), bar: document.querySelectorAll('#campaign-ticker').length }; }""")
            check("notes: no ticker bar", m["bar"] == 0, str(m))
            check("notes: the panes keep their height at 1280x720 (layout >= 380, tree >= 150)", m["layout"] >= 380 and m["tree"] >= 150, str(m))
            check("notes: the tree is still a scroll area", pg.evaluate("() => { const l = document.querySelector('.note-list'); return getComputedStyle(l).overflowY === 'auto' && l.clientHeight > 0; }"))

            # H. quiet states: no cache yet, everything expired, switched off
            set_doc(None)
            goto("/stats.html?c=testchar")
            check("quiet: no cache -> one line 'No campaign info yet'", bar_text().startswith("CAMPAIGNS") and "No campaign info yet" in bar_text(), bar_text())
            check("quiet: nothing in the bar is a link to anything but the source", pg.locator("#campaign-ticker a.ticker-link").count() == 0)
            set_doc([item("Old Campaign", OFFICIAL, [("", "2020-01-01T00:00:00Z", "2020-02-01T00:00:00Z")])])
            goto("/stats.html?c=testchar")
            check("quiet: everything expired -> 'No active or upcoming campaigns listed' with the cache date", "No active or upcoming campaigns listed" in bar_text() and "Campaigns as of" in bar_text(), bar_text())
            set_doc(base_items(), enabled=False)
            goto("/stats.html?c=testchar")
            check("quiet: switched off in the config -> no bar", not pg.locator("#campaign-ticker").is_visible())

            # I. independence from the data auto-refresh
            set_doc(base_items())
            ipg = ctx.new_page()
            reqs = []
            ipg.on("request", lambda r: reqs.append(r.url))
            navs = []
            ipg.on("framenavigated", lambda f: navs.append(f.url) if f == ipg.main_frame else None)
            ipg.clock.install()
            ipg.goto(f"{base}/stats.html?c=testchar", wait_until="networkidle")
            ipg.wait_for_timeout(600)
            ipg.evaluate("() => { window.__marker = 'same page'; }")
            camp = lambda: len([u for u in reqs if "/api/campaigns" in u])
            vers = lambda: len([u for u in reqs if "/api/version" in u])
            c0, v0 = camp(), vers()
            check("independent: the page read the campaign copy once on load", c0 == 1, str(c0))
            for _ in range(4):
                ipg.clock.run_for(3100)          # the data poll runs every 3 s; advance its timer a few times
                ipg.wait_for_timeout(250)
            check("independent: auto-refresh polled the data version several times", vers() - v0 >= 3, f"{vers() - v0}")
            check("independent: and those polls never asked for campaigns", camp() == c0, f"{camp()} vs {c0}")
            ver1 = ipg.evaluate("async () => (await (await fetch('/api/version/testchar')).json()).version")
            # a ticker cache update on the server
            svc._fetch = lambda u: feed_xml("Spring Adventures Campaign", "2099-04-10T14:59:00Z")
            check("independent: the server's own cache update works", svc.refresh() is True)
            time.sleep(1.4)                      # longer than the settle window
            ver2 = ipg.evaluate("async () => (await (await fetch('/api/version/testchar')).json()).version")
            check("independent: a ticker cache update leaves the data version alone", ver1 == ver2, f"{ver1} {ver2}")
            for _ in range(3):
                ipg.clock.run_for(3100)
                ipg.wait_for_timeout(250)
            check("independent: the page was not reloaded by it", ipg.evaluate("() => window.__marker") == "same page" and len(navs) == 1, str(navs))
            check("independent: the bar has not changed yet (it reads on its own slow timer)", "Spring Adventures" not in ipg.locator("#campaign-ticker").inner_text())
            ipg.clock.run_for(13 * 60 * 1000)    # the ticker's own 12-minute timer
            ipg.wait_for_timeout(900)
            txt = ipg.locator("#campaign-ticker").inner_text()
            check("independent: on that timer the bar re-reads the endpoint and shows the new copy, without reloading", "Spring Adventures Campaign" in txt and ipg.evaluate("() => window.__marker") == "same page", txt)
            check("independent: that was exactly one more campaign read", camp() == c0 + 1, f"{camp()} vs {c0}")
            ipg.close()

            # J. expiry as the clock moves, with no network
            soon = [item("Short Campaign", OFFICIAL, [("", "2020-01-01T00:00:00Z", iso(now_utc() + dt.timedelta(seconds=90)))]), base_items()[1]]
            set_doc(soon)
            epg = ctx.new_page()
            reqs2 = []
            epg.on("request", lambda r: reqs2.append(r.url))
            epg.clock.install()
            epg.goto(f"{base}/stats.html?c=testchar", wait_until="networkidle")
            epg.wait_for_timeout(600)
            check("expiry: an entry ending in 90 s is listed now", "Short Campaign" in epg.locator("#campaign-ticker").inner_text())
            n = len(reqs2)
            epg.clock.run_for(2 * 60 * 1000)
            epg.wait_for_timeout(500)
            check("expiry: two minutes later it has dropped off by itself", "Short Campaign" not in epg.locator("#campaign-ticker").inner_text() and "February Login Campaign" in epg.locator("#campaign-ticker").inner_text())
            check("expiry: without any request", len([u for u in reqs2[n:] if "/api/campaigns" in u]) == 0, str(reqs2[n:]))
            epg.close()

            check("no script errors", not errors, str(errors))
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
    print(f"ticker e2e: {len(results) - len(failed)}/{len(results)} passed")


def shot(pg, name):
    if not SHOTS:
        return
    os.makedirs(SHOTS, exist_ok=True)
    pg.screenshot(path=os.path.join(SHOTS, name), full_page=False)


if __name__ == "__main__":
    main()
