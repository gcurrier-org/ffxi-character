# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Campaign ticker: the parser (saved excerpts of the official feed), time zones and DST, the cache and service, and the proof that the
ticker and the data auto-refresh do not depend on each other. No network: every fetch is a function given to the code."""
import datetime as dt
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SITE, "server"))
import campaigns as C  # noqa: E402
import server  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "campaigns")


def read(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


def utc(*a):
    return dt.datetime(*a, tzinfo=dt.timezone.utc)


NOW = utc(2026, 12, 5, 17, 30)


def period_fragment(line, label="Phase 1"):
    return "<strong>\u25a0 %s</strong><br><strong><font color=\"red\">%s</font></strong><br>" % (label, line)


class ParseDates(unittest.TestCase):
    def one(self, text):
        periods, warns = C.parse_periods(text)
        self.assertEqual(len(periods), 1, periods)
        return periods[0], warns

    def test_gmt_phase_from_a_real_post(self):
        p, w = self.one(period_fragment("Sunday, 29 November, 2026, at 8:00 a.m. (GMT) to Wednesday, 9 December, 2026, at 2:59 p.m. (GMT)", "Phase 2"))
        self.assertEqual((p["label"], p["start"], p["end"], w), ("Phase 2", "2026-11-29T08:00:00Z", "2026-12-09T14:59:00Z", []))

    def test_pst_us_format_gives_the_same_instants(self):
        p, w = self.one(period_fragment("Sunday, November 29, 2026, at 12:00 a.m. (PST) to Wednesday, December 9, 2026, at 6:59 a.m. (PST)", "Phase 2"))
        self.assertEqual((p["start"], p["end"], w), ("2026-11-29T08:00:00Z", "2026-12-09T14:59:00Z", []))

    def test_noon_and_midnight(self):
        self.assertEqual(C.iso(C.to_utc(2026, 12, 1, 12, 0, "a", "GMT")), "2026-12-01T00:00:00Z")
        self.assertEqual(C.iso(C.to_utc(2026, 12, 1, 12, 0, "p", "GMT")), "2026-12-01T12:00:00Z")
        self.assertEqual(C.iso(C.to_utc(2026, 12, 1, 12, 59, "a", "GMT")), "2026-12-01T00:59:00Z")
        self.assertEqual(C.iso(C.to_utc(2026, 12, 1, 11, 59, "p", "PST")), "2026-12-02T07:59:00Z")

    def test_dst_boundaries_us(self):
        # US clocks: 2026-03-08 02:00 PST -> 03:00 PDT; 2026-11-01 02:00 PDT -> 01:00 PST
        self.assertEqual(C.iso(C.to_utc(2026, 3, 8, 1, 59, "a", "PST")), "2026-03-08T09:59:00Z")
        self.assertEqual(C.iso(C.to_utc(2026, 3, 8, 3, 0, "a", "PDT")), "2026-03-08T10:00:00Z")  # one minute later in real time
        self.assertEqual(C.iso(C.to_utc(2026, 11, 1, 1, 59, "a", "PDT")), "2026-11-01T08:59:00Z")
        self.assertEqual(C.iso(C.to_utc(2026, 11, 1, 1, 0, "a", "PST")), "2026-11-01T09:00:00Z")
        self.assertEqual(C.iso(C.to_utc(2026, 11, 1, 3, 0, "p", "PST")), "2026-11-01T23:00:00Z")

    def test_dst_boundaries_uk(self):
        # UK clocks: 2026-03-29 01:00 GMT -> 02:00 BST; 2026-10-25 02:00 BST -> 01:00 GMT
        self.assertEqual(C.iso(C.to_utc(2026, 3, 29, 12, 59, "a", "GMT")), "2026-03-29T00:59:00Z")
        self.assertEqual(C.iso(C.to_utc(2026, 3, 29, 2, 0, "a", "BST")), "2026-03-29T01:00:00Z")
        self.assertEqual(C.iso(C.to_utc(2026, 10, 25, 12, 59, "a", "BST")), "2026-10-24T23:59:00Z")
        self.assertEqual(C.iso(C.to_utc(2026, 10, 25, 1, 0, "a", "GMT")), "2026-10-25T01:00:00Z")
        self.assertEqual(C.iso(C.to_utc(2026, 7, 4, 8, 0, "a", "BST")), "2026-07-04T07:00:00Z")
        self.assertEqual(C.iso(C.to_utc(2026, 7, 4, 8, 0, "a", "PDT")), "2026-07-04T15:00:00Z")

    def test_a_range_across_the_us_fall_back_keeps_its_real_length(self):
        p, w = self.one(period_fragment("Friday, October 30, 2026, at 12:00 a.m. (PDT) to Monday, November 2, 2026, at 6:59 a.m. (PST)"))
        self.assertEqual((p["start"], p["end"], w), ("2026-10-30T07:00:00Z", "2026-11-02T14:59:00Z", []))

    def test_unknown_or_missing_zone_gives_no_time(self):
        p, w = self.one(period_fragment("Friday, 13 November, 2026, at 8:00 a.m. (XYZ) to Monday, 23 November, 2026, at 2:59 p.m. (XYZ)"))
        self.assertEqual((p["start"], p["end"]), (None, None))
        self.assertTrue(w and "time zone" in w[0])
        p, w = self.one(period_fragment("Friday, 13 November, 2026, at 8:00 a.m. to Monday, 23 November, 2026, at 2:59 p.m."))
        self.assertEqual((p["start"], p["end"]), (None, None))
        self.assertTrue(w)

    def test_a_zone_stated_once_applies_to_both_ends(self):
        p, w = self.one(period_fragment("Friday, 13 November, 2026, at 8:00 a.m. to Monday, 23 November, 2026, at 2:59 p.m. (GMT)"))
        self.assertEqual((p["start"], p["end"], w), ("2026-11-13T08:00:00Z", "2026-11-23T14:59:00Z", []))

    def test_impossible_date_is_not_guessed(self):
        p, w = self.one(period_fragment("Monday, 31 November, 2026, at 8:00 a.m. (GMT) to Tuesday, 1 December, 2026, at 2:59 p.m. (GMT)"))
        self.assertIsNone(p["start"])
        self.assertEqual(p["end"], "2026-12-01T14:59:00Z")
        self.assertTrue(w)

    def test_weekday_mismatch_is_only_a_warning(self):
        p, w = self.one(period_fragment("Saturday, 13 November, 2026, at 8:00 a.m. (GMT) to Monday, 23 November, 2026, at 2:59 p.m. (GMT)"))
        self.assertEqual(p["start"], "2026-11-13T08:00:00Z")
        self.assertTrue(any("weekday" in x for x in w), w)

    def test_a_single_date_is_not_a_period(self):
        periods, _ = C.parse_periods("The campaigns will commence on Friday, 13 November, 2026, at 8:00 a.m. (GMT).")
        self.assertEqual(periods, [])

    def test_other_dash_styles_and_ordinals(self):
        p, _ = self.one("Fri, 13th November 2026 at 8:00 a.m. (GMT) \u2013 Mon, 23rd November 2026 at 2:59 p.m. (GMT)")
        self.assertEqual((p["start"], p["end"]), ("2026-11-13T08:00:00Z", "2026-11-23T14:59:00Z"))

    def test_feed_date_in_jst(self):
        self.assertEqual(C.parse_feed_date("Fri, 04 Dec 2026 17:00:00 JST"), "2026-12-04T08:00:00Z")
        self.assertIsNone(C.parse_feed_date("not a date"))


class ParseFeed(unittest.TestCase):
    def test_eu_excerpt(self):
        feed = C.parse_feed(read("eu_topics_excerpt.xml"))
        self.assertEqual(len(feed), 3)
        items, warns = C.build_items(feed)
        self.assertEqual([i["title"] for i in items], ["December 2026 Login Campaign", "Autumn Adventures in Vana'diel Campaign"])
        self.assertEqual(warns, [])
        login, autumn = items
        self.assertEqual(login["url"], "https://sqex.to/N3YQR")
        self.assertEqual([(p["label"], p["start"], p["end"]) for p in login["periods"]], [
            ("Point distribution", "2026-12-11T08:00:00Z", "2027-01-04T14:00:00Z"),
            ("Point exchange", "2026-12-11T08:00:00Z", "2027-01-11T14:59:00Z")])
        self.assertEqual(autumn["url"], "https://www.playonline.com/pcd2/topics/ff11eu/detail/40477/detail.html")
        self.assertEqual([(p["label"], p["start"], p["end"]) for p in autumn["periods"]], [
            ("Phase 1", "2026-11-13T08:00:00Z", "2026-11-23T14:59:00Z"),
            ("Phase 2", "2026-11-29T08:00:00Z", "2026-12-09T14:59:00Z")])
        self.assertEqual(autumn["published"], "2026-11-06T08:00:00Z")

    def test_us_feed_agrees_with_eu_feed(self):
        eu, _ = C.build_items(C.parse_feed(read("eu_topics_excerpt.xml")))
        us, _ = C.build_items(C.parse_feed(read("us_topics_excerpt.xml")))
        key = lambda items: [(i["title"], [(p["label"], p["start"], p["end"]) for p in i["periods"]]) for i in items]
        self.assertEqual(key(eu), key(us))

    def test_detail_page_excerpt(self):
        periods, warns = C.parse_periods(read("eu_detail_40477_excerpt.html"))
        self.assertEqual([(p["label"], p["end"]) for p in periods], [("Phase 1", "2026-11-23T14:59:00Z"), ("Phase 2", "2026-12-09T14:59:00Z")])
        self.assertEqual(warns, [])

    def test_post_without_period_is_listed_without_an_end(self):
        feed = [{"title": "Spring Campaign Is Coming", "link": "https://sqex.to/abc", "published": "2026-12-01T08:00:00Z", "description": "More soon!"}]
        items, warns = C.build_items(feed)
        self.assertEqual(items[0]["periods"], [])
        self.assertTrue(any("no campaign period" in w for w in warns))

    def test_unreadable_end_is_flagged(self):
        feed = [{"title": "X Campaign", "link": "https://sqex.to/abc", "published": None,
                 "description": period_fragment("Friday, 13 November, 2026, at 8:00 a.m. (GMT) to Monday, 23 November, 2026, at 2:59 p.m. (ZZZ)")}]
        items, warns = C.build_items(feed)
        self.assertIsNone(items[0]["periods"][0]["end"])
        self.assertTrue(any("no readable end" in w for w in warns))

    def test_fallback_reads_the_post_page_only_when_the_description_has_no_period(self):
        calls = []
        feed = [{"title": "Autumn Campaign", "link": "https://www.playonline.com/pcd2/topics/ff11eu/detail/40477/detail.html", "published": None, "description": "Read on."},
                {"title": "Other Campaign", "link": "https://sqex.to/zzz", "published": None, "description": "Read on."}]
        page = lambda url: calls.append(url) or read("eu_detail_40477_excerpt.html")
        items, _ = C.build_items(feed, fetch_page=page)
        self.assertEqual(calls, ["https://www.playonline.com/pcd2/topics/ff11eu/detail/40477/detail.html"])  # the sqex.to short link is not followed
        self.assertEqual(len(items[0]["periods"]), 2)
        self.assertEqual(items[1]["periods"], [])

    def test_only_campaign_posts_and_official_links(self):
        feed = [{"title": "Version Update", "link": "https://sqex.to/a", "published": None, "description": ""},
                {"title": "Evil Campaign", "link": "https://evil.example/x", "published": None, "description": ""},
                {"title": "Another Campaign", "link": "http://www.playonline.com/x", "published": None, "description": ""},
                {"title": "Fine Campaign", "link": "https://www.playonline.com/pcd2/topics/ff11eu/detail/1/detail.html", "published": None, "description": ""}]
        items, warns = C.build_items(feed)
        self.assertEqual([i["title"] for i in items], ["Fine Campaign"])
        self.assertEqual(len([w for w in warns if "outside the official hosts" in w]), 2)

    def test_not_xml_raises(self):
        with self.assertRaises(ValueError):
            C.parse_feed("<html>not a feed")

    def test_carried_over_items_expire(self):
        old = [{"title": "Old", "url": "https://sqex.to/old", "published": "2026-10-01T00:00:00Z", "periods": [{"label": "", "start": None, "end": "2026-12-20T00:00:00Z"}]},
               {"title": "Gone", "url": "https://sqex.to/gone", "published": "2026-10-01T00:00:00Z", "periods": [{"label": "", "start": None, "end": "2026-11-01T00:00:00Z"}]},
               {"title": "Stale open", "url": "https://sqex.to/so", "published": "2026-10-01T00:00:00Z", "periods": []},
               {"title": "Fresh open", "url": "https://sqex.to/fo", "published": "2026-12-01T00:00:00Z", "periods": []},
               {"title": "Bad link", "url": "https://evil.example/", "published": "2026-12-01T00:00:00Z", "periods": []}]
        kept = C.merge_items([], old, "2026-12-05T17:30:00Z")
        self.assertEqual([i["title"] for i in kept], ["Old", "Fresh open"])


class Service(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ffxi-camp-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cache = os.path.join(self.tmp, "logs", "campaigns-cache.json")
        self.xml = read("eu_topics_excerpt.xml")

    def svc(self, fetcher, **kw):
        return C.CampaignService(region="eu", cache_path=self.cache, fetcher=fetcher, clock=lambda: NOW, **kw)

    def served(self, s):
        return json.loads(s.public()[0])

    def test_refresh_saves_cache_and_serves_it(self):
        urls = []
        s = self.svc(lambda u: urls.append(u) or self.xml)
        self.assertEqual(self.served(s)["items"], [])
        self.assertIsNone(self.served(s)["asOf"])
        self.assertTrue(s.refresh())
        doc = self.served(s)
        self.assertEqual(urls, [C.FEEDS["eu"]])
        self.assertEqual(doc["asOf"], "2026-12-05T17:30:00Z")
        self.assertEqual(doc["source"]["url"], "https://www.playonline.com/ff11eu/index.html")
        self.assertEqual(len(doc["items"]), 2)
        with open(self.cache, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["items"], doc["items"])
        self.assertFalse(os.path.exists(self.cache + ".tmp"))

    def test_cache_is_used_offline_after_a_restart(self):
        self.svc(lambda u: self.xml).refresh()
        def offline(u):
            raise OSError("no network")
        s2 = self.svc(offline)
        self.assertEqual(len(self.served(s2)["items"]), 2)
        self.assertFalse(s2.refresh())
        self.assertEqual(len(self.served(s2)["items"]), 2, "a failed fetch keeps the old cache")
        self.assertIn("no network", s2.last_error)

    def test_offline_with_no_cache_is_quiet(self):
        def offline(u):
            raise OSError("no network")
        s = self.svc(offline)
        self.assertFalse(s.refresh())
        self.assertEqual(self.served(s)["items"], [])
        self.assertFalse(os.path.exists(self.cache))

    def test_bad_answers_keep_the_old_cache(self):
        s = self.svc(lambda u: self.xml)
        s.refresh()
        before = s.public()
        for bad in ("<html>maintenance</html>", "", "<rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'></rdf:RDF>"):
            s._fetch = lambda u, b=bad: b
            self.assertFalse(s.refresh())
            self.assertEqual(s.public(), before)

    def test_cache_for_another_region_or_garbage_is_ignored(self):
        self.svc(lambda u: self.xml).refresh()
        us = C.CampaignService(region="us", cache_path=self.cache, fetcher=lambda u: "")
        self.assertEqual(self.served(us)["items"], [])
        with open(self.cache, "w") as f:
            f.write("{not json")
        self.assertEqual(self.served(self.svc(lambda u: "")) ["items"], [])

    def test_disabled_serves_enabled_false_and_never_fetches(self):
        calls = []
        s = C.CampaignService(enabled=False, cache_path=self.cache, fetcher=lambda u: calls.append(u) or self.xml)
        s.start()
        self.assertFalse(s.refresh())
        self.assertEqual(self.served(s), {"enabled": False})
        self.assertEqual(calls, [])

    def test_from_config(self):
        cfg = {"logDir": self.tmp, "campaignRegion": "US", "campaignRefreshMinutes": 5, "campaignTicker": False}
        s = C.CampaignService.from_config(cfg)
        self.assertEqual((s.enabled, s.region, s.interval, s.cache_path), (False, "us", 15 * 60, os.path.join(self.tmp, "campaigns-cache.json")))
        s = C.CampaignService.from_config({"logDir": self.tmp, "campaignRegion": "mars", "campaignRefreshMinutes": "x"})
        self.assertEqual((s.enabled, s.region, s.interval), (True, "eu", 3600))

    def test_background_thread_fetches_at_start_then_on_its_timer(self):
        calls = []
        s = C.CampaignService(region="eu", cache_path=self.cache, fetcher=lambda u: calls.append(u) or self.xml, interval_minutes=15, retry_seconds=0.05)
        s.interval = 0.05  # speed the hourly timer up for the test
        s.start()
        deadline = time.time() + 5
        while len(calls) < 3 and time.time() < deadline:
            time.sleep(0.02)
        s.stop()
        self.assertGreaterEqual(len(calls), 3)

    def test_failed_fetch_retries_sooner_than_the_hour(self):
        calls = []
        def flaky(u):
            calls.append(u)
            if len(calls) < 3:
                raise OSError("down")
            return self.xml
        s = C.CampaignService(region="eu", cache_path=self.cache, fetcher=flaky, retry_seconds=0.05)
        s.start()
        deadline = time.time() + 5
        while not self.served(s)["items"] and time.time() < deadline:
            time.sleep(0.02)
        s.stop()
        self.assertEqual(len(self.served(s)["items"]), 2)
        self.assertEqual(s.interval, 3600)


class Independence(unittest.TestCase):
    """The ticker and the data auto-refresh share nothing: a hanging or failing ticker fetch never delays the version endpoint, a page
    or the server start, a ticker cache update never moves a data version, and polling never causes a ticker fetch."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ffxisite-ticker-")
        root = os.path.join(cls.tmp, "FFXI-Character")
        os.makedirs(os.path.join(root, "site"))
        shutil.copytree(os.path.join(SITE, "web"), os.path.join(root, "site", "web"))
        src = os.path.join(SITE, "tests", "fixtures", "data")
        shutil.copy(os.path.join(src, "characters.json"), root)
        shutil.copytree(os.path.join(src, "Testchar-data"), os.path.join(root, "Testchar-data"), ignore=shutil.ignore_patterns("notes"))
        cfg_path = os.path.join(root, "site", "server-config.json")
        with open(cfg_path, "w") as f:
            json.dump({"host": "127.0.0.1", "port": 0, "dataRoot": "..", "webRoot": "web", "refreshSettleSeconds": 0.2}, f)
        cls.gate = threading.Event()      # set to release the hanging fetch
        cls.calls = []
        cls.mode = ["hang"]
        cls.xml = read("eu_topics_excerpt.xml")

        def fetcher(url):
            cls.calls.append(url)
            if cls.mode[0] == "hang":
                cls.gate.wait(30)
                raise OSError("gave up")
            if cls.mode[0] == "fail":
                raise OSError("connection refused")
            return cls.xml

        cfg = server.load_config(cfg_path)
        cfg["_campaign_fetcher"] = fetcher
        cls.srv = server.make_server(cfg)
        cls.port = cls.srv.port
        cls.svc = cls.srv.cfg["_campaigns"]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        if not cls.srv.wait_ready(timeout=8):
            raise RuntimeError("server did not start")
        cls.root = root

    @classmethod
    def tearDownClass(cls):
        cls.gate.set()
        cls.svc.stop()
        cls.srv.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def get(self, path, headers=None):
        t0 = time.monotonic()
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", path, headers=headers or {})
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, body, time.monotonic() - t0, r

    def test_1_a_hanging_fetch_delays_nothing(self):
        t0 = time.monotonic()
        self.svc.start()                     # first fetch begins now and hangs
        self.assertLess(time.monotonic() - t0, 0.5, "start() returns at once")
        time.sleep(0.2)
        self.assertEqual(len(self.calls), 1)
        for path in ("/api/version", "/api/version/testchar", "/", "/stats.html", "/data/characters.json", "/api/campaigns"):
            status, _, took, _ = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertLess(took, 1.0, "%s answered in %.2fs while the ticker fetch hangs" % (path, took))
        status, body, _, _ = self.get("/api/campaigns")
        self.assertEqual(json.loads(body)["items"], [])      # no cache yet: quiet, empty
        self.assertEqual(len(self.calls), 1, "requests never start a fetch")

    def test_2_failed_fetch_then_success_does_not_touch_the_version(self):
        self.gate.set()                       # release the hanging fetch: it fails
        time.sleep(0.3)
        _, v1, _, _ = self.get("/api/version/testchar")
        _, vl1, _, _ = self.get("/api/version")
        _, c1, _, r1 = self.get("/api/campaigns")
        etag1 = r1.getheader("ETag")
        n = len(self.calls)
        # a ticker cache update (the same code path the hourly thread uses)
        self.mode[0] = "ok"
        self.assertTrue(self.svc.refresh())
        time.sleep(0.6)                       # longer than the settle window
        _, v2, _, _ = self.get("/api/version/testchar")
        _, vl2, _, _ = self.get("/api/version")
        _, c2, _, r2 = self.get("/api/campaigns")
        self.assertEqual(v1, v2, "the character's data version did not move")
        self.assertEqual(vl1, vl2, "the character list version did not move")
        self.assertNotEqual(etag1, r2.getheader("ETag"))
        self.assertEqual(len(json.loads(c2)["items"]), 2)
        self.assertEqual(len(self.calls), n + 1)
        status, body, _, _ = self.get("/api/campaigns", {"If-None-Match": r2.getheader("ETag")})
        self.assertEqual((status, body), (304, b""))

    def test_3_polling_the_version_never_fetches_and_data_changes_never_fetch(self):
        n = len(self.calls)
        for _ in range(30):
            self.get("/api/version/testchar")
            self.get("/api/version")
        # change a data file: the version moves, the ticker data and fetch count do not
        _, before, _, _ = self.get("/api/version/testchar")
        _, camp_before, _, _ = self.get("/api/campaigns")
        p = os.path.join(self.root, "Testchar-data", "currencies.json")
        with open(p, encoding="utf-8") as f:
            doc = json.load(f)
        doc["_touched"] = time.time()
        with open(p, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        time.sleep(0.8)
        self.get("/api/version/testchar")
        time.sleep(0.5)
        _, after, _, _ = self.get("/api/version/testchar")
        _, camp_after, _, _ = self.get("/api/campaigns")
        self.assertNotEqual(before, after, "a data change moves the data version")
        self.assertEqual(camp_before, camp_after, "and leaves the ticker data alone")
        self.assertEqual(len(self.calls), n, "no ticker fetch from polling or data changes")


class ServerStartup(unittest.TestCase):
    def test_make_server_does_not_start_a_fetch(self):
        tmp = tempfile.mkdtemp(prefix="ffxisite-ticker2-")
        self.addCleanup(shutil.rmtree, tmp, True)
        os.makedirs(os.path.join(tmp, "site"))
        shutil.copytree(os.path.join(SITE, "web"), os.path.join(tmp, "site", "web"))
        shutil.copy(os.path.join(SITE, "tests", "fixtures", "data", "characters.json"), tmp)
        cfg_path = os.path.join(tmp, "site", "c.json")
        with open(cfg_path, "w") as f:
            json.dump({"host": "127.0.0.1", "port": 0, "dataRoot": "..", "webRoot": "web"}, f)
        calls = []
        cfg = server.load_config(cfg_path)
        cfg["_campaign_fetcher"] = lambda u: calls.append(u) or ""
        srv = server.make_server(cfg)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.assertTrue(srv.wait_ready(timeout=8))
        time.sleep(0.3)
        c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=5)
        c.request("GET", "/api/campaigns")
        r = c.getresponse()
        body = json.loads(r.read())
        c.close()
        srv.shutdown()
        self.assertEqual(calls, [])
        self.assertEqual((r.status, body["enabled"], body["items"]), (200, True, []))

    def test_disabled_endpoint_says_so(self):
        s = C.CampaignService(enabled=False)
        self.assertEqual(json.loads(s.public()[0]), {"enabled": False})


if __name__ == "__main__":
    unittest.main()
