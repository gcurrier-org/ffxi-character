# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser end-to-end checks (headless Chrome via Playwright). Dev tool, box only.
Needs the server running on 127.0.0.1:8765 with the test data. Run: python e2e_browser.py"""
import os, sys, tempfile
from playwright.sync_api import sync_playwright

BASE = os.environ.get("FFXI_SITE_BASE", "http://127.0.0.1:8765")
results = []

def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))

def clean_uploads():
    import glob
    notes = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "Scratcht-data", "notes")
    for pat in ("E2E upload*", "E2E via-127.md", "E2E via-localhost.md"):
        for f in glob.glob(os.path.join(notes, pat)):
            try: os.remove(f)  # the notes check uploads these through the UI; leave the folder as it was
            except OSError: pass

def main():
    clean_uploads()
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 1280, "height": 900})
        dialogs = []
        # every page loads without script errors
        for path in ["/", "/stats.html?c=scratcht", "/inventories.html?c=scratcht", "/recipes.html?c=scratcht", "/trusts.html?c=scratcht", "/travel.html?c=scratcht", "/notes.html?c=scratcht"]:
            pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
            pg.on("console", lambda m, errs=errs: errs.append(m.text) if m.type == "error" else None)
            pg.goto(BASE + path, wait_until="networkidle")
            pg.wait_for_timeout(300)
            check(f"no errors: {path}", not errs, "; ".join(errs))
            check(f"footer drawn: {path}", pg.locator("footer.foot").count() == 1)
            pg.close()

        pg = ctx.new_page()
        pg.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
        pg.goto(BASE + "/stats.html?c=scratcht", wait_until="networkidle")
        txt = pg.inner_text("main")
        check("stats: STR shown total 246", "246" in txt)
        check("stats: no checkparam snapshot yet", "No snapshot yet" in txt and "Magic accuracy: Varies by magic category" in txt, txt[:400])
        pg.click("[role=tab][data-tab='currencies']")
        check("stats: Tabs label", pg.locator("td", has_text="Tabs").count() >= 1)
        check("stats: no 'Valor Points' label", pg.locator("td", has_text="Valor Points").count() == 0)
        pg.click("[role=tab][data-tab='overview']")
        check("stats: zone unknown", "zone unknown" in txt)

        pg.goto(BASE + "/stats.html?c=nobody", wait_until="networkidle")
        check("unknown character -> message", "Character not found" in pg.inner_text("main"))

        pg.goto(BASE + "/inventories.html?c=scratcht", wait_until="networkidle")
        check("inventories: 18 tabs", pg.locator(".tab-btn").count() == 18)
        pg.fill("#global-search", "Echo Drops")
        pg.wait_for_timeout(200)
        check("inventories: global search finds Echo Drops", pg.locator("#global-results tbody tr").count() >= 1 and "Echo Drops" in pg.inner_text("#global-results"))
        pg.click("button[data-bag='storage']")
        check("inventories: Mog House last-seen badge", "last seen" in pg.inner_text("main"))

        pg.goto(BASE + "/trusts.html?c=scratcht", wait_until="networkidle")
        counts = pg.evaluate("() => [...document.querySelectorAll('[role=tab]')].map(t => [t.dataset.tab, Number(t.querySelector('.count')?.textContent)])")
        learned = sum(c for k, c in counts if k not in ("not-learned", "lineups"))
        check("trusts: role tabs sum to 77 learned", learned == 77, str(counts))
        check("trusts: 45 under Not learned", dict(counts).get("not-learned") == 45, str(counts))
        pg.click("[role=tab][data-tab='Healer']")
        check("trusts: Healer tab shows 7 cards (Nashmeira II is a Healer on FFXIclopedia)", pg.locator("article.trust-card").count() == 7)
        body = pg.inner_text("main").lower()
        check("trusts: nothing says unconfirmed, no banner", "unconfirmed" not in body and pg.locator(".callout.warn").count() == 0)
        check("trusts: learned badge names its source (spell list)", pg.locator(".learned-wrap .learned-src").first.inner_text() == "spell list")
        check("trusts: each card links its FFXIclopedia page", pg.locator("article.trust-card .trust-src a[href^='https://ffxiclopedia.fandom.com/wiki/Trust:_']").count() == 7)
        pg.click("[role=tab][data-tab='not-learned']")
        check("trusts: not-learned list is names only (no cards)", pg.locator("article.trust-card").count() == 0 and pg.locator("#main .tabpanel tbody tr").count() == 45)

        # notes: upload via the UI, then view sanitized markdown
        tmp = tempfile.mkdtemp()
        good = os.path.join(tmp, "E2E upload.md")
        with open(good, "w") as f:
            f.write("# E2E\n[link](https://example.com)\n<script>alert('x')</script><img src=x onerror=alert('y')>\n")
        bad = os.path.join(tmp, "evil.html")
        with open(bad, "w") as f:
            f.write("<b>x</b>")
        pg.goto(BASE + "/notes.html?c=scratcht", wait_until="networkidle")
        pg.set_input_files("#note-file", [good, bad])
        pg.wait_for_selector(".msg.ok", timeout=8000)
        pg.wait_for_selector(".md-body h1", timeout=8000)
        msgs = pg.inner_text("[role=status]")
        check("notes: md uploaded via UI", "Added E2E upload.md" in msgs or "Added as E2E upload" in msgs, msgs)
        check("notes: .html refused client-side", "evil.html: only" in msgs, msgs)
        pg.wait_for_timeout(500)
        body = pg.locator(".md-body")
        check("notes: markdown rendered", body.locator("h1").count() == 1)
        check("notes: script removed", body.locator("script").count() == 0)
        check("notes: onerror removed", body.locator("[onerror]").count() == 0)
        rel = body.locator("a").first.get_attribute("rel") if body.locator("a").count() else None
        check("notes: links rel=noopener noreferrer", rel == "noopener noreferrer", str(rel))
        check("notes: no dialogs fired", not dialogs, str(dialogs))
        check("notes: raw HTML shown as text", "<script>" in body.inner_text() and body.locator("img").count() == 0, body.inner_text()[:200])
        # re-upload same name -> suffixed, not overwritten
        pg.set_input_files("#note-file", [good])
        pg.wait_for_selector("text=Added as", timeout=5000)
        check("notes: duplicate gets suffix", "(2)" in pg.inner_text("[role=status]"))
        pg.wait_for_selector("button[data-name='E2E upload (2).md'][aria-current='true']", timeout=8000)
        pg.wait_for_selector(".md-body h1", timeout=8000)
        pg.locator("button[data-name$='.txt']").first.click()
        pg.wait_for_timeout(300)
        pg.wait_for_selector(".viewer pre", timeout=5000)
        check("notes: txt shown as text", pg.locator(".viewer pre").count() == 1 and "<b>" in pg.inner_text(".viewer pre"), pg.inner_text(".viewer")[:200])
        pg.locator("button[data-name$='.pdf']").first.click()
        pg.wait_for_timeout(300)
        check("notes: pdf in native viewer iframe", pg.locator(".viewer iframe").count() == 1)
        pg.locator("button[data-name$='.png']").first.click()
        pg.wait_for_timeout(300)
        nat = pg.evaluate("() => { const i = document.querySelector('.viewer img'); return i ? i.naturalWidth : 0; }")
        check("notes: image displayed", nat == 320, str(nat))

        # cross-origin PUT from another origin is refused
        other = ctx.new_page()
        other.goto("about:blank")
        st = other.evaluate("""async () => { try { const r = await fetch('http://127.0.0.1:8765/api/notes/scratcht/x.txt', {method:'PUT', body:'x', headers:{'X-FFXI-Site':'1'}}); return r.status; } catch (e) { return 'blocked'; } }""")
        check("notes: PUT from another origin blocked", st in ("blocked", 403), str(st))

        # uploads work from both loopback addresses the start script and typists use
        def upload_at(base, filename):
            caps = []
            pg2 = ctx.new_page()
            cdp = ctx.new_cdp_session(pg2)
            cdp.send("Network.enable")
            def on_extra(params, caps=caps):
                headers = params.get("headers") or {}
                if headers.get("X-FFXI-Site") or headers.get("x-ffxi-site"):
                    if any(k.lower() == "host" for k in headers):
                        caps.append({k: headers[k] for k in headers})
            cdp.on("Network.requestWillBeSentExtraInfo", on_extra)
            pg2.goto(base + "/notes.html?c=scratcht", wait_until="networkidle")
            path = os.path.join(tmp, filename)
            with open(path, "w") as f:
                f.write(f"# {filename}\n")
            pg2.set_input_files("#note-file", [path])
            pg2.wait_for_selector(".msg.ok", timeout=8000)
            msg = pg2.inner_text("[role=status]")
            pg2.close()
            return msg, caps

        for base, fname in (("http://127.0.0.1:8765", "E2E via-127.md"), ("http://localhost:8765", "E2E via-localhost.md")):
            msg, caps = upload_at(base, fname)
            check(f"notes: upload at {base} succeeds", f"Added {fname}" in msg or f"Added as {fname}" in msg, msg)
            host = next((c.get("Host") or c.get("host") for c in caps if (c.get("Host") or c.get("host"))), "")
            origin = next((c.get("Origin") or c.get("origin") for c in caps if (c.get("Origin") or c.get("origin"))), "")
            expect_host = base.split("://", 1)[1]
            check(f"notes: {base} PUT Host is {expect_host}", host.lower() == expect_host.lower(), str(caps)[:400])
            check(f"notes: {base} PUT Origin is {base}", origin.lower() == base.lower(), str(caps)[:400])

        pg.goto(BASE + "/travel.html?c=scratcht", wait_until="networkidle")
        pg.evaluate("localStorage.clear()")
        pg.click("[role=tab][data-tab='home-points']")
        check("travel: HP count 106 of 121", "106 of 121" in pg.inner_text("main"))
        pg.click("[role=tab][data-tab='survival-guides']")
        check("travel: SG count 93 of 98", "93 of 98" in pg.inner_text("main"))
        body0 = pg.inner_text("body").lower()
        check("travel: no 'Travel data is Route Navigator's draft' banner", "travel data is route navigator's draft" not in body0, body0[:400])
        check("travel: no 'decoding waits for a retail capture' text", "decoding waits" not in body0 and "retail capture" not in body0)
        tabs = pg.evaluate("() => [...document.querySelectorAll('[role=tablist]:not(.sub) [role=tab]')].map(t => t.dataset.tab)")
        check("travel: Waypoints tab sits next to Home Points and Survival Guides", tabs == ["route", "home-points", "survival-guides", "waypoints", "maws", "other"], str(tabs))
        pg.click("[role=tab][data-tab='waypoints']")
        wpt = pg.inner_text("[role=tabpanel]").lower()
        check("travel: waypoints unknown until a list is opened", wpt.strip() == "open a waypoint list in game to capture." or "open a waypoint list in game to capture" in wpt, wpt[:400])
        check("travel: waypoints unknown is a single line, not a zero count", pg.locator("[role=tab][data-tab='waypoints'] .count").count() == 0 and "0 of" not in wpt and "none learned" not in wpt, pg.locator("[role=tab][data-tab='waypoints']").inner_text() + " | " + wpt[:200])
        pg.click("[role=tab][data-tab='route']")
        t = ""
        pg.click("#route-go")
        pg.wait_for_timeout(200)
        check("travel: asks for endpoints", "choose a start" in pg.inner_text("#route-out"))
        pg.select_option("#route-from", "232")
        pg.select_option("#route-to", "246")
        pg.click("#route-go")
        pg.wait_for_timeout(500)
        ro = pg.text_content("#route-out").lower()
        check("travel: route found with RN data", "route 1" in ro, ro[:300])
        check("travel: airship only under Paid shortcuts", "paid shortcut" in ro and "airship" in ro.split("paid shortcut", 1)[1] and "airship" not in ro.split("paid shortcut", 1)[0], ro[:600])
        check("travel: unusable warps explained", "set home point not captured" in ro, ro[-400:])
        pg.click("[role=tab][data-tab='other']")
        check("travel: RN datasets listed", "edges_walk" in pg.inner_text("main"))
        other_dts = [x.strip() for x in pg.evaluate("() => [...document.querySelectorAll('[role=tabpanel] dt')].map(e => e.textContent)")]
        check("travel: Other tab does not list Waypoints", "Waypoints" not in other_dts, str(other_dts))
        check("travel: Other tab has no retail-capture decoding text", "decoding waits" not in pg.inner_text("[role=tabpanel]").lower() and "retail capture" not in pg.inner_text("[role=tabpanel]").lower())
        pg.click("[role=tab][data-tab='route']")
        # Tavnazian Safehold (26) from Southern San d'Oria (230): registered HP proves entry
        pg.select_option("#route-from", "230")
        pg.select_option("#route-to", "26")
        pg.click("#route-go")
        pg.wait_for_timeout(500)
        ro2 = (pg.text_content("#route-out") or "").lower()
        check("travel: Tavnazian routes without allow unverified", "route 1" in ro2 and "no verified route" not in ro2, ro2[:400])
        check("travel: access proven by HP/SG badge", "access proven by hp/sg" in ro2, ro2[:600])
        check("travel: no extra mount tab", pg.locator("[role=tab][data-tab='mount-conflicts']").count() == 0)
        pg.click("[role=tab][data-tab='route']")
        pg.select_option("#route-from", "230")
        pg.select_option("#route-to", "126")
        pg.click("#route-go")
        pg.wait_for_timeout(500)
        ro3 = (pg.text_content("#route-out") or "").lower()
        check("travel: Qufim step shows Mounts allowed, observed in game", "mounts allowed" in ro3 and "observed in game" in ro3, ro3[:500])
        pg.select_option("#route-from", "230")
        pg.select_option("#route-to", "14")
        pg.click("#route-go")
        pg.wait_for_timeout(500)
        ro4 = (pg.text_content("#route-out") or "").lower()
        check("travel: unknown mission shown, not hidden", "route 1" in ro4 and "can't be checked yet" in ro4, ro4[:500])

        # ------------------------------------------------------------ tabs (v0.5), 1024x800
        small = b.new_context(viewport={"width": 1024, "height": 800})
        tabbed = {"stats": ("/stats.html?c=scratcht", ["overview", "spells", "skills", "equipment", "merits", "currencies"]),
                  "inventories": ("/inventories.html?c=scratcht", None),
                  "trusts": ("/trusts.html?c=scratcht", None),
                  "travel": ("/travel.html?c=scratcht", ["route", "home-points", "survival-guides", "waypoints", "maws", "other"]),
                  "missions": ("/missions.html?c=scratcht", ["missions", "quests"])}
        for name, (url, expect) in tabbed.items():
            tp = small.new_page()
            tp.goto(BASE + url, wait_until="networkidle")
            tp.evaluate("localStorage.clear()")
            tp.goto(BASE + url, wait_until="networkidle")
            tp.wait_for_timeout(400)
            check(f"tabs {name}: tablist/tab/tabpanel roles", tp.locator("[role=tablist]").count() >= 1 and tp.locator("[role=tab]").count() >= 2 and tp.locator("[role=tabpanel]").count() >= 1)
            labels = [x.lower() for x in tp.evaluate("() => [...document.querySelectorAll('[role=tab] .tab-label')].map(e => e.textContent.trim())")]
            check(f"tabs {name}: no 'All' tab", not any(l == "all" or l.startswith("all ") for l in labels), str(labels))
            check(f"tabs {name}: exactly one tab selected per strip", tp.locator("[role=tablist]").count() == tp.locator("[role=tab][aria-selected=true]").count())
            h = tp.evaluate("document.documentElement.scrollHeight")
            check(f"tabs {name}: page at 1024x800 under 1.3 screens", h <= 800 * 1.3, f"{h}px")
            if expect:
                keys = tp.evaluate("() => [...document.querySelectorAll('[role=tablist]:not(.sub) [role=tab]')].map(t => t.dataset.tab)")
                check(f"tabs {name}: expected tabs {expect}", keys == expect, str(keys))
            tp.close()

        # keyboard + remembered tab + hash deep link (stats)
        tp = small.new_page()
        tp.goto(BASE + "/stats.html?c=scratcht", wait_until="networkidle")
        tp.evaluate("localStorage.clear()")
        tp.goto(BASE + "/stats.html?c=scratcht", wait_until="networkidle")
        first = tp.locator("[role=tab]").first
        first.focus()
        tp.keyboard.press("ArrowRight")
        check("tabs: ArrowRight selects the next tab", tp.locator("[role=tablist]:not(.sub) [role=tab][aria-selected=true]").get_attribute("data-tab") == "spells")
        tp.keyboard.press("End")
        check("tabs: End selects the last tab", tp.locator("[role=tablist]:not(.sub) [role=tab][aria-selected=true]").get_attribute("data-tab") == "currencies")
        tp.keyboard.press("ArrowRight")
        check("tabs: ArrowRight wraps to the first tab", tp.locator("[role=tablist]:not(.sub) [role=tab][aria-selected=true]").get_attribute("data-tab") == "overview")
        tp.keyboard.press("ArrowLeft")
        check("tabs: ArrowLeft wraps to the last tab", tp.locator("[role=tablist]:not(.sub) [role=tab][aria-selected=true]").get_attribute("data-tab") == "currencies")
        tp.click("[role=tab][data-tab='equipment']")
        check("tabs: choosing a tab writes the URL hash", tp.evaluate("location.hash") == "#equipment")
        check("tabs: panel shows the selected tab's content", "Main" in tp.inner_text("[role=tabpanel]") or "slot" in tp.inner_text("[role=tabpanel]").lower())
        check("tabs: remembered per page and character in localStorage", tp.evaluate("localStorage.getItem('ffxi.tab.stats.scratcht')") == "equipment")
        tp.goto(BASE + "/stats.html?c=scratcht", wait_until="networkidle")
        check("tabs: last tab remembered after reload", tp.locator("[role=tablist]:not(.sub) [role=tab][aria-selected=true]").get_attribute("data-tab") == "equipment")
        tp.goto("about:blank")
        tp.goto(BASE + "/stats.html?c=scratcht#currencies", wait_until="networkidle")
        check("tabs: URL hash beats the remembered tab", tp.locator("[role=tablist]:not(.sub) [role=tab][aria-selected=true]").get_attribute("data-tab") == "currencies")
        tp.goto("about:blank")
        tp.goto(BASE + "/stats.html?c=scratcht#nonsense", wait_until="networkidle")
        check("tabs: unknown hash falls back to the remembered tab", tp.locator("[role=tablist]:not(.sub) [role=tab][aria-selected=true]").get_attribute("data-tab") == "currencies")
        tp.evaluate("location.hash = '#skills'")
        tp.wait_for_timeout(200)
        check("tabs: changing the hash on the open page switches tab", tp.locator("[role=tablist]:not(.sub) [role=tab][aria-selected=true]").get_attribute("data-tab") == "skills")
        tp.click("[role=tab][data-tab='skills']")
        sticky = tp.evaluate("() => { const th = document.querySelector('[role=tabpanel] table.data thead th'); return th ? getComputedStyle(th).position : null; }")
        check("tabs: table headers are sticky inside the panel", sticky == "sticky", str(sticky))
        # ------------------------------------------------------------ stats: Spells tab
        sp = small.new_page()
        sp.goto(BASE + "/stats.html?c=scratcht", wait_until="networkidle")
        sp.evaluate("localStorage.clear()")
        sp.goto(BASE + "/stats.html?c=scratcht#spells", wait_until="networkidle")
        sp.wait_for_timeout(500)
        sub = sp.evaluate("() => [...document.querySelectorAll('[role=tablist].sub [role=tab]')].map(t => [t.dataset.tab, t.textContent.trim()])")
        check("spells: one sub-tab per category, Unlearned by job last", [k for k, _ in sub] == ["whitemagic", "blackmagic", "bardsong", "ninjutsu", "summonerpact", "bluemagic", "geomancy", "unlearned"], str(sub))
        import re as _re
        check("spells: category tabs carry a count, no All tab", all(_re.fullmatch(r".+ \(\d+\)", t) for k, t in sub[:-1]) and sub[-1][1] == "Unlearned by job" and not any(t.lower().startswith("all") for _, t in sub), str(sub))
        sp.click("[role=tab][data-tab=whitemagic]")
        sp.wait_for_timeout(200)
        wm_n = int(_re.search(r"\((\d+)\)", dict(sub)["whitemagic"]).group(1))
        wm_head = sp.evaluate("() => [...document.querySelectorAll('.tabpanel .tabpanel table.data thead th')].map(t => t.textContent.trim())")
        check("spells: columns are spell, level and job, element, MP, cast time", wm_head == ["Spell", "Level · job", "Element", "MP", "Cast time"], str(wm_head))
        check("spells: row count equals the tab count", sp.locator(".tabpanel .tabpanel table.data tbody tr").count() == wm_n, str(wm_n))
        check("spells: Cure is listed with a job and level", "Cure" in sp.inner_text(".tabpanel .tabpanel") and "WHM 1" in sp.inner_text(".tabpanel .tabpanel"))
        check("spells: nested tab is written to the URL hash", sp.evaluate("location.hash") == "#spells/whitemagic", sp.evaluate("location.hash"))
        sp.click("[role=tab][data-tab=unlearned]")
        sp.wait_for_timeout(200)
        check("spells: unlearned rows are marked when at or under the job level", sp.locator(".tabpanel .tabpanel tr.buy .badge").count() >= 1)
        check("spells: unlearned groups are named by job", "White Mage (WHM)" in sp.inner_text(".tabpanel .tabpanel"))
        check("spells: panel stays within about one screen at 1024x800", sp.evaluate("document.documentElement.scrollHeight") <= 800 * 1.3, str(sp.evaluate("document.documentElement.scrollHeight")))
        sp.close()
        tp.goto(BASE + "/inventories.html?c=scratcht", wait_until="networkidle")
        tp.evaluate("localStorage.clear()")
        tp.goto(BASE + "/inventories.html?c=scratcht", wait_until="networkidle")
        tp.click("[role=tab][data-tab='satchel']")
        tp.goto(BASE + "/inventories.html?c=scratcht", wait_until="networkidle")
        check("tabs: inventories remembers the bag tab", tp.locator("[role=tablist]:not(.sub) [role=tab][aria-selected=true]").get_attribute("data-tab") == "satchel")
        ph = tp.evaluate("() => { const p = document.querySelector('[role=tabpanel]'); return [p.scrollHeight > p.clientHeight, p.clientHeight]; }")
        check("tabs: long bag table scrolls inside the panel, not the page", ph[0] is True and tp.evaluate("document.documentElement.scrollHeight") <= 1040, str(ph))
        tp.fill("#global-search", "Echo")
        tp.wait_for_timeout(300)
        check("tabs: cross-bag search stays a box above the tabs (no All tab)", tp.locator("#global-results").is_visible() and tp.locator("[role=tab]", has_text="All").count() == 0)
        # tab memory is per character: another character key keeps its own value
        tp.evaluate("localStorage.setItem('ffxi.tab.inventories.other', 'safe')")
        check("tabs: keys are namespaced per character", tp.evaluate("localStorage.getItem('ffxi.tab.inventories.scratcht')") == "satchel")
        tp.close()

        # ------------------------------------------------------------ missions page
        tp = small.new_page()
        errs = []
        tp.on("pageerror", lambda e: errs.append(str(e)))
        tp.goto(BASE + "/missions.html?c=scratcht", wait_until="networkidle")
        tp.evaluate("localStorage.clear()")
        tp.goto(BASE + "/missions.html?c=scratcht", wait_until="networkidle")
        mt = tp.inner_text("main")
        check("missions: nav entry present", tp.locator("nav.site-nav a", has_text="Missions").count() == 1)
        check("missions: source packet-0x056 and age shown", "packet-0x056" in mt and "data updated" in mt)
        check("missions: San d'Oria 'no mission in progress' + Mission #6 / #9", "no mission in progress" in mt and "Mission #6" in mt and "Mission #9" in mt, mt[:300])
        sub = tp.evaluate("() => [...document.querySelectorAll('.tablist.sub [role=tab]')].map(t => t.dataset.tab)")
        check("missions: one tab per completed[] storyline (empty Bastok/Windurst included) + Current only", sub == ["san_d_oria", "bastok", "windurst", "rise_of_the_zilart", "treasures_of_aht_urhgan", "wings_of_the_goddess", "current-only"], str(sub))
        tp.click("[role=tab][data-tab='bastok']")
        bk = tp.inner_text("[role=tabpanel]")
        check("missions: empty Bastok still appears", "no missions completed in this line" in bk.lower() and "0 completed" in bk.lower(), bk[:300])
        tp.click("[role=tab][data-tab='current-only']")
        co = tp.inner_text("[role=tabpanel] [role=tabpanel]")
        check("missions: unmapped shown as 'unknown mission #14', never hidden", "unknown mission #14" in co and "Moogle" in co, co[:300])
        check("missions: only Current shown, earlier missions implied but not listed", "implied but not listed" in co and "completed up to" not in tp.inner_text("main").lower())
        check("missions: current-only line shows its current mission", "The Last Verse" in co and "A New Force Arises" in co)
        check("missions: URL hash holds both levels", tp.evaluate("location.hash") == "#missions/current-only", tp.evaluate("location.hash"))
        tp.click("[role=tab][data-tab='wings_of_the_goddess']")
        check("missions: WotG null names -> Mission #id", "Mission #29" in tp.inner_text("main"))
        tp.click("[role=tab][data-tab='quests']")
        check("missions: quests tab, hash #quests", tp.evaluate("location.hash").startswith("#quests"))
        tp.click("[role=tab][data-tab='jeuno']")
        qt = tp.inner_text("main")
        check("missions: Jeuno #175 and #186 are 'Quest #id'", "Quest #175" in qt and "Quest #186" in qt)
        check("missions: empty logs listed, not tabs", "No quests recorded in: Aht Urhgan, Abyssea" in qt and tp.locator("[role=tab][data-tab='abyssea']").count() == 0)
        tp.goto("about:blank")
        tp.goto(BASE + "/missions.html?c=scratcht#quests/crystal_war", wait_until="networkidle")
        check("missions: deep link #quests/crystal_war", tp.locator("[role=tab][data-tab='crystal_war'][aria-selected=true]").count() == 1 and tp.locator("[role=tab][data-tab='quests'][aria-selected=true]").count() == 1)
        tp.goto(BASE + "/missions.html?c=scratcht", wait_until="networkidle")
        check("missions: quests remembered as outer tab", tp.locator("[role=tab][data-tab='quests'][aria-selected=true]").count() == 1)
        check("missions: no script errors", not errs, str(errs))
        tp.close()

        # partial manifest status + the thin PC1 file: banner, nothing hidden or invented
        import json as _json
        fixt = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "missions.partial.json")).read()
        pp = small.new_page()
        def fix_manifest(route):
            r = route.fetch()
            m = r.json()
            for f in m["files"]:
                if f["key"] == "missions":
                    f["status"] = "partial"
            route.fulfill(response=r, body=_json.dumps(m), headers={"content-type": "application/json"})
        pp.route("**/Scratcht-data/manifest.json", fix_manifest)
        pp.route("**/Scratcht-data/missions.json", lambda route: route.fulfill(body=fixt, headers={"content-type": "application/json"}))
        pp.goto(BASE + "/missions.html?c=scratcht", wait_until="networkidle")
        pp.click("[role=tab][data-tab='missions']")
        pt = pp.inner_text("main")
        check("missions: partial -> 'not captured yet - zone once in game' banner", "not captured yet - zone once in game" in pt and pp.locator("[data-banner='missions']").count() == 1, pt[:300])
        check("missions: partial file still renders (Current only, TVR nothing recorded)", "The Voracious Resurgence" in pt, pt[:400])
        pp.close()
        # missing missions entry -> message, not a blank page
        mp = small.new_page()
        def drop_missions(route):
            r = route.fetch()
            m = r.json()
            m["files"] = [f for f in m["files"] if f["key"] != "missions"]
            route.fulfill(response=r, body=_json.dumps(m), headers={"content-type": "application/json"})
        mp.route("**/Scratcht-data/manifest.json", drop_missions)
        mp.goto(BASE + "/missions.html?c=scratcht", wait_until="networkidle")
        mt2 = mp.inner_text("main")
        check("missions: no manifest entry -> 'not captured yet', quests still shown", "not captured yet - zone once in game" in mt2 and "Jeuno" in mt2, mt2[:300])
        mp.goto("about:blank"); mp.goto(BASE + "/missions.html?c=scratcht#jeuno", wait_until="networkidle")
        check("missions: only quests exist -> no outer strip, deep link still lands on its log", mp.locator("[role=tab][data-tab='jeuno'][aria-selected=true]").count() == 1, mp.evaluate("location.hash"))
        mp.close()

        # ------------------------------------------------------------ maws tab
        tp = small.new_page()
        tp.goto(BASE + "/travel.html?c=scratcht", wait_until="networkidle")
        tp.click("[role=tab][data-tab='maws']")
        mw = tp.inner_text("[role=tabpanel]")
        n = tp.locator("[role=tabpanel] tbody tr").count()
        check("maws: table lists the catalog (19 maws)", n == 19, str(n))
        import re as _re
        mwl = mw.lower()
        closed_left = "closed" in _re.sub(r"not closed\.?", "", mwl)
        vunk = tp.locator("tr", has_text="Abyssea - Vunkerl").inner_text().lower()
        check("maws: 6 past-side opened; Abyssea 217 is unknown (not inherited from zone 104)", "abyssea - vunkerl" in mwl and "maw:abyssea:217" in mw and "opened" in mwl and "unknown" in vunk and not closed_left, mw[:400] + " | vunkerl=" + vunk)
        check("maws: Jugner [S] listed with 'never used in routes'", "never used in routes" in mw)
        check("maws: Abyssea list not captured yet (null or missing)", "abysseaopenedids has not been captured yet" in mw.lower() or "addon update has not landed" in mw.lower() or "abysseaopenedids is null" in mw.lower(), mw[-400:])
        check("maws: source and age shown", "navrouter_import" in mw)
        check("maws: tab count shows past-side opened maws (not + abyssea 217)", tp.locator("[role=tab][data-tab='maws'] .count").text_content() == "6", tp.locator("[role=tab][data-tab='maws'] .count").text_content())

        # waypoints: Addie's examples/travel.json and the live character file are still not_received / registeredOffsets null,
        # so inject the 42-offset fixture (tests/fixtures/travel.waypoints-ok.json) without writing Scratcht-data
        wp_page = small.new_page()
        wp_offs = [0,1,2,3,4,5,7,8,15,16,17,18,19,20,21,22,23,32,34,35,38,39,40,41,64,65,68,70,96,97,99,102,103,104,105,106,128,134,135,136,137,138]
        def inject_wp(route):
            r = route.fetch()
            body = _json.loads(r.body())
            body["waypoints"] = {
                "status": "ok",
                "capturedAt": "2026-11-28T22:18:00+01:00",
                "menuId": 5005,
                "raw": body.get("waypoints", {}).get("raw") or ["0x00000000"] * 8,
                "registeredOffsets": wp_offs,
            }
            route.fulfill(response=r, body=_json.dumps(body), headers={"content-type": "application/json"})
        wp_page.route("**/Scratcht-data/travel.json", inject_wp)
        wp_page.goto(BASE + "/travel.html?c=scratcht", wait_until="networkidle")
        wp_page.evaluate("localStorage.clear()")
        wp_page.goto(BASE + "/travel.html?c=scratcht#waypoints", wait_until="networkidle")
        wp_page.wait_for_timeout(400)
        wpl = wp_page.inner_text("main")
        check("waypoints: tab count 40/50 after a captured list", wp_page.locator("[role=tab][data-tab='waypoints'] .count").text_content() == "40/50", wp_page.locator("[role=tab][data-tab='waypoints']").inner_text())
        check("waypoints: joined by lsbOffset (Western Adoulin #1 learned; offset 4 ignored)", "40 of 50" in wpl and "Western Adoulin" in wpl, wpl[:500])
        check("waypoints: enigmatic devices noted, not listed as routes", "enigmatic devices captured (not used as routes)" in wpl.lower() and "offset 128" in wpl.lower() and "always available" in wpl.lower(), wpl[-800:])
        check("waypoints: ignored auction-house offsets are not listed as orphans", "offset 20" not in wpl.lower() or "learned offsets with no catalog row" not in wpl.lower(), wpl[-400:])
        os.makedirs("/workspace/ffxi-site-shots", exist_ok=True)
        wp_page.screenshot(path="/workspace/ffxi-site-shots/travel-waypoints.png", full_page=False)
        wp_page.close()

        # rendered travel (and other) pages must not mention the owner by name
        banned = ("gl" + "en").lower()
        gp = small.new_page()
        pages = ["/", "/stats.html?c=scratcht", "/inventories.html?c=scratcht", "/trusts.html?c=scratcht",
                      "/travel.html?c=scratcht", "/missions.html?c=scratcht", "/notes.html?c=scratcht"]
        for path in pages:
            gp.goto(BASE + path, wait_until="networkidle")
            gp.wait_for_timeout(300)
            body = gp.inner_text("body")
            hit = banned in body.lower()
            check(f"no owner name in rendered text: {path}", not hit, body[max(0, body.lower().find(banned)-50):body.lower().find(banned)+50] if hit else "")
            if path.startswith("/travel.html"):
                gp.click("[role=tab][data-tab='route']")
                gp.wait_for_timeout(200)
                gp.select_option("#route-from", "230")
                gp.select_option("#route-to", "126")
                gp.click("#route-go")
                gp.wait_for_timeout(400)
                for tab in ["route", "home-points", "survival-guides", "waypoints", "maws", "other"]:
                    gp.click(f"[role=tab][data-tab='{tab}']")
                    gp.wait_for_timeout(200)
                    t = gp.inner_text("body")
                    hit = banned in t.lower()
                    check(f"no owner name in travel tab {tab}", not hit, t[max(0, t.lower().find(banned)-50):t.lower().find(banned)+50] if hit else "")
        gp.close()
        tp.close()
        small.close()
        b.close()
    clean_uploads()
    ok = sum(1 for r in results if r[1])
    for n, c, d in results:
        print(("PASS " if c else "FAIL ") + n + (f"  [{d}]" if d and not c else ""))
    print(f"{ok}/{len(results)} browser checks passed")
    return 0 if ok == len(results) else 1

if __name__ == "__main__":
    sys.exit(main())
