# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Campaign ticker data: the official PlayOnline FFXI topics feed, parsed exactly, cached to a local file.

Why this feed. PlayOnline publishes every region's "Topics" as an RSS 1.0 (RDF) file:
    https://www.playonline.com/pcd2/topics/ff11eu/topics.xml     (Europe, times in GMT/BST)
    https://www.playonline.com/pcd2/topics/ff11us/topics.xml     (North America, times in PST/PDT)
It lists the 10 newest posts, and each item's description carries the whole "Campaign Period" block of that post, so one
request answers everything. The monthly Adventurer Campaign posts and the Login Campaign posts have titles containing
"Campaign"; those are the posts used. The HTML index pages are rendered by script and have no stable structure, so they are
not parsed. If an item's description has no parseable period, the post's own page (a playonline.com topics page) is read
once for it as a fallback. Mirrors (Vana Portal, FFXIAH) republish the same text and are not used.

Rules. Dates are read exactly as written, including the time zone stated in the post ("(GMT)", "(BST)", "(PST)", "(PDT)" ...),
and converted to UTC. A date that cannot be read, or has no known time zone, gives an item without an end time and a warning;
nothing is guessed or filled in. The server fetches once at start-up and then once an hour in a background thread (a failure is
retried after 10 minutes); a request for the data never starts a fetch. The cache is one small JSON file, kept next to the logs
and not part of any release. A failed fetch keeps the old cache.
"""
import calendar
import datetime as dt
import hashlib
import html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

SCHEMA = "ffxi-campaigns/1"
FEEDS = {
    "eu": "https://www.playonline.com/pcd2/topics/ff11eu/topics.xml",
    "us": "https://www.playonline.com/pcd2/topics/ff11us/topics.xml",
}
SOURCE_PAGES = {
    "eu": "https://www.playonline.com/ff11eu/index.html",
    "us": "https://www.playonline.com/ff11us/index.html",
}
ALLOWED_HOSTS = ("www.playonline.com", "playonline.com", "sqex.to")
DEFAULT_REGION = "eu"
DEFAULT_REFRESH_MINUTES = 60
MIN_REFRESH_MINUTES, MAX_REFRESH_MINUTES = 15, 24 * 60
RETRY_AFTER_FAILURE_SECONDS = 600
FETCH_TIMEOUT_SECONDS = 10
MAX_BYTES = 2 * 1024 * 1024
MAX_FALLBACK_PAGES = 3
KEEP_EXPIRED_DAYS = 7          # a carried-over item is dropped this long after its last end
KEEP_NO_PERIOD_DAYS = 21       # an item without any period is dropped this long after it was posted
USER_AGENT = "FFXI-Character-Info/%s (+https://github.com/gcurrier-org/ffxi-character; local personal tool; one fetch per hour)"

# Minutes east of UTC for the abbreviations PlayOnline uses. An abbreviation that is not here gives no end time.
TZ_MINUTES = {
    "UTC": 0, "GMT": 0, "WET": 0, "BST": 60, "WEST": 60, "CET": 60, "CEST": 120, "EET": 120, "EEST": 180,
    "PST": -480, "PDT": -420, "MST": -420, "MDT": -360, "CST": -360, "CDT": -300, "EST": -300, "EDT": -240,
    "JST": 540,
}
_MONTHS = {}
for _i in range(1, 13):
    _MONTHS[calendar.month_name[_i].lower()] = _i
    _MONTHS[calendar.month_abbr[_i].lower()] = _i
_MONTHS["sept"] = 9

_DT_RE = re.compile(
    r"(?:(?P<wd>(?:Mon|Tues?|Wed(?:nes)?|Thu(?:rs?)?|Fri|Sat(?:ur)?|Sun)(?:day)?)\.?,?\s+)?"
    r"(?:(?P<d1>\d{1,2})(?:st|nd|rd|th)?\s+(?P<m1>[A-Za-z]{3,9})\.?|(?P<m2>[A-Za-z]{3,9})\.?\s+(?P<d2>\d{1,2})(?:st|nd|rd|th)?)"
    r",?\s+(?P<y>\d{4}),?\s+(?:at\s+)?(?P<h>\d{1,2}):(?P<mi>\d{2})\s*(?P<ap>[ap])\.?m\.?"
    r"(?:\s*\((?P<tz>[A-Za-z]{2,5})\))?",
    re.I)
_JOIN_RE = re.compile(r"^\s*(?:to|until|through|-|\u2013|\u2014|~|\uff5e)\s*$", re.I)
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_FEED_DATE_RE = re.compile(r"(\d{1,2})\s+([A-Za-z]{3})\s+(\d{4})\s+(\d{2}):(\d{2}):(\d{2})\s+([A-Za-z]{2,5})")


# ------------------------------------------------------------------ text and dates
def html_to_lines(fragment):
    """HTML fragment -> list of non-empty text lines (tags dropped, <br>/<p>/<div>/<hr> become line breaks)."""
    s = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", fragment or "")
    s = re.sub(r"(?i)<\s*(?:br|hr)\s*/?\s*>|</?\s*(?:p|div|li|ul|ol|h\d|tr|table)\b[^>]*>", "\n", s)
    s = re.sub(r"<[^>]*>", "", s)
    s = html.unescape(s).replace("\u00a0", " ").replace("\u3000", " ")
    out = []
    for line in s.split("\n"):
        line = re.sub(r"[ \t]+", " ", line).strip()
        if line:
            out.append(line)
    return out


def to_utc(year, month, day, hour12, minute, ampm, tz):
    """A written date and 12-hour time plus its stated zone abbreviation -> aware UTC datetime. ValueError if unreadable."""
    offset = TZ_MINUTES.get((tz or "").upper())
    if offset is None:
        raise ValueError("unknown or missing time zone: %r" % tz)
    if not 1 <= hour12 <= 12 or not 0 <= minute <= 59:
        raise ValueError("bad time")
    hour = hour12 % 12 + (12 if ampm.lower() == "p" else 0)
    local = dt.datetime(year, month, day, hour, minute)  # ValueError for 31 November and the like
    return (local - dt.timedelta(minutes=offset)).replace(tzinfo=dt.timezone.utc)


def iso(d):
    return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _scan_datetimes(line):
    """All date-time mentions in a line: [(start, end, raw, fields-or-None, tz, warning)]. fields None when the date is unreadable."""
    found = []
    for m in _DT_RE.finditer(line):
        g = m.groupdict()
        day = g["d1"] or g["d2"]
        mon_name = (g["m1"] or g["m2"] or "").lower()
        month = _MONTHS.get(mon_name)
        if month is None:
            continue  # not a date after all (for example "Phase 2, 3:00 p.m.")
        found.append({"s": m.start(), "e": m.end(), "raw": m.group(0).strip(), "y": int(g["y"]), "mo": month, "d": int(day),
                      "h": int(g["h"]), "mi": int(g["mi"]), "ap": g["ap"], "tz": g["tz"], "wd": g["wd"]})
    return found


def _resolve(item, tz_fallback):
    """-> (utc datetime or None, warning or None)."""
    tz = item["tz"] or tz_fallback
    try:
        when = to_utc(item["y"], item["mo"], item["d"], item["h"], item["mi"], item["ap"], tz)
    except ValueError as e:
        return None, "%s (%s)" % (e, item["raw"])
    warn = None
    wd = (item["wd"] or "").lower()
    if wd:
        written = [w for w in _WEEKDAYS if w.startswith(wd[:3])][0]
        if _WEEKDAYS[dt.date(item["y"], item["mo"], item["d"]).weekday()] != written:
            warn = "weekday does not match the date (%s)" % item["raw"]
    return when, warn


def _label_for(lines, idx):
    """The nearest heading above a period line: '■ Phase 1' -> 'Phase 1', 'Point distribution period:' -> 'Point distribution'."""
    for back in range(1, 4):
        j = idx - back
        if j < 0:
            break
        text = lines[j]
        if _DT_RE.search(text):
            break
        m = re.match(r"^[\u25a0\u25a1\u25cf\u25cb\u25c6\u25c7*\-]\s*(.+?)\s*:?$", text)
        if not m and text.endswith(":"):
            m = re.match(r"^(.+?)\s*:$", text)
        if m:
            label = m.group(1).strip()
            label = re.sub(r"\s+period$", "", label, flags=re.I).strip()
            if label.lower() in ("campaign", "campaign period", "period", "="):
                return ""
            if re.fullmatch(r"=+", label):
                continue
            return label[:60]
    return ""


def parse_periods(fragment):
    """Campaign periods in a post's HTML fragment -> (periods, warnings).
    A period is {"label", "start", "end", "raw"}; start/end are UTC ISO strings, or None when the date could not be read."""
    lines = html_to_lines(fragment)
    periods, warnings = [], []
    for idx, line in enumerate(lines):
        mentions = _scan_datetimes(line)
        k = 0
        while k + 1 < len(mentions):
            a, b = mentions[k], mentions[k + 1]
            if not _JOIN_RE.match(line[a["e"]:b["s"]]):
                k += 1
                continue
            tz_a = a["tz"] or b["tz"]
            tz_b = b["tz"] or a["tz"]
            start, w1 = _resolve(a, tz_a)
            end, w2 = _resolve(b, tz_b)
            for w in (w1, w2):
                if w:
                    warnings.append(w)
            periods.append({"label": _label_for(lines, idx), "start": iso(start) if start else None,
                            "end": iso(end) if end else None, "raw": line[a["s"]:b["e"]].strip()})
            k += 2
    return periods, warnings


def parse_feed_date(text):
    """'Fri, 04 Dec 2026 17:00:00 JST' -> ISO UTC, or None."""
    m = _FEED_DATE_RE.search(text or "")
    if not m:
        return None
    day, mon, year, hh, mm, ss, tz = m.groups()
    month, offset = _MONTHS.get(mon.lower()), TZ_MINUTES.get(tz.upper())
    if month is None or offset is None:
        return None
    try:
        local = dt.datetime(int(year), month, int(day), int(hh), int(mm), int(ss))
    except ValueError:
        return None
    return iso((local - dt.timedelta(minutes=offset)).replace(tzinfo=dt.timezone.utc))


# ------------------------------------------------------------------ feed
def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def safe_link(url):
    """Only https links on the official hosts are ever served."""
    try:
        u = urllib.parse.urlsplit((url or "").strip())
    except ValueError:
        return None
    if u.scheme != "https" or (u.hostname or "").lower() not in ALLOWED_HOSTS or u.username or u.password:
        return None
    return urllib.parse.urlunsplit(u)


def clean_title(title):
    t = html.unescape(re.sub(r"\s+", " ", title or "")).strip()
    t = re.sub(r"^Announcing\s+(?:the\s+)?", "", t, flags=re.I)
    return t[:140]


def parse_feed(xml_text):
    """RSS 1.0 topics feed -> list of {"title","link","published","description"} for every <item> (raises ValueError if unreadable)."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise ValueError("feed is not valid XML: %s" % e)
    items = []
    for el in root.iter():
        if _local(el.tag) != "item":
            continue
        rec = {"title": "", "link": "", "published": None, "description": ""}
        for ch in el:
            n = _local(ch.tag)
            if n == "title":
                rec["title"] = ch.text or ""
            elif n == "link":
                rec["link"] = (ch.text or "").strip()
            elif n == "description":
                rec["description"] = ch.text or ""
            elif n == "date":
                rec["published"] = parse_feed_date(ch.text or "")
        items.append(rec)
    return items


def is_campaign_title(title):
    return re.search(r"\bcampaigns?\b", title or "", re.I) is not None


def build_items(feed_items, fetch_page=None):
    """Campaign posts of the feed -> (items, warnings). fetch_page(url) -> HTML text, used only when the description has no period."""
    items, warnings, fallbacks = [], [], 0
    for rec in feed_items:
        if not is_campaign_title(rec["title"]):
            continue
        link = safe_link(rec["link"])
        if not link:
            warnings.append("skipped a post with a link outside the official hosts: %s" % rec["title"][:60])
            continue
        periods, warns = parse_periods(rec["description"])
        if not periods and fetch_page and fallbacks < MAX_FALLBACK_PAGES and "/pcd2/topics/" in link:
            fallbacks += 1
            try:
                periods, warns = parse_periods(fetch_page(link))
            except Exception as e:  # noqa: BLE001 - any fetch problem just means no period
                warns = ["post page not readable: %s" % e]
        name = clean_title(rec["title"])
        item = {"title": name, "url": link, "published": rec["published"], "periods": periods}
        if not periods:
            warns = warns + ["no campaign period found in the post"]
        if any(p["end"] is None for p in periods):
            warns = warns + ["a period has no readable end time"]
        if warns:
            item["warnings"] = warns
            warnings.extend("%s: %s" % (name, w) for w in warns)
        items.append(item)
    return items, warnings


def _last_end(item):
    ends = [p["end"] for p in item.get("periods", []) if p.get("end")]
    return max(ends) if ends else None


def merge_items(new_items, old_items, now_iso):
    """New items plus earlier cached ones that dropped out of the feed's 10 newest posts but have not expired yet."""
    have = {it["url"] for it in new_items}
    keep = list(new_items)
    cutoff_end = iso(dt.datetime.fromisoformat(now_iso.replace("Z", "+00:00")) - dt.timedelta(days=KEEP_EXPIRED_DAYS))
    cutoff_post = iso(dt.datetime.fromisoformat(now_iso.replace("Z", "+00:00")) - dt.timedelta(days=KEEP_NO_PERIOD_DAYS))
    for it in old_items:
        if it.get("url") in have or not safe_link(it.get("url")):
            continue
        end = _last_end(it)
        if end is not None:
            if end >= cutoff_end:
                keep.append(it)
        elif (it.get("published") or "") >= cutoff_post:
            keep.append(it)
    return keep


def build_document(region, feed_items, fetch_page, old_items, now):
    if not feed_items:
        raise ValueError("the feed has no items")
    items, warnings = build_items(feed_items, fetch_page)
    now_iso = iso(now)
    return {
        "schema": SCHEMA,
        "region": region,
        "source": {"name": "PlayOnline", "url": SOURCE_PAGES[region], "feed": FEEDS[region]},
        "fetchedAt": now_iso,
        "items": merge_items(items, old_items or [], now_iso),
        "warnings": warnings,
    }


# ------------------------------------------------------------------ network
class _SameSiteRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not safe_link(newurl):
            raise urllib.error.URLError("redirect to a host that is not allowed: %s" % newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_get(url, timeout=FETCH_TIMEOUT_SECONDS, version="0"):
    """One polite GET: official hosts only, hard overall deadline, size cap, honest User-Agent."""
    if not safe_link(url):
        raise ValueError("not an official PlayOnline address")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT % version, "Accept-Encoding": "identity",
                                               "Accept": "application/xml, text/xml, text/html;q=0.8"})
    opener = urllib.request.build_opener(_SameSiteRedirect)
    deadline = time.monotonic() + timeout
    with opener.open(req, timeout=timeout) as resp:
        if not safe_link(resp.geturl()):
            raise ValueError("answered from a host that is not allowed")
        body, total = [], 0
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError("took longer than %s s" % timeout)
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_BYTES:
                raise ValueError("answer is too large")
            body.append(chunk)
    raw = b"".join(body)
    return raw.decode("utf-8", errors="replace")


# ------------------------------------------------------------------ service
class CampaignService:
    """Holds the current campaign document, loads and saves the cache, and refreshes it in a background thread.
    Requests only read `public()`; they never start a fetch and never wait for one."""

    def __init__(self, *, enabled=True, region=DEFAULT_REGION, cache_path=None, interval_minutes=DEFAULT_REFRESH_MINUTES,
                 timeout=FETCH_TIMEOUT_SECONDS, fetcher=None, version="0", clock=None, retry_seconds=RETRY_AFTER_FAILURE_SECONDS):
        self.enabled = bool(enabled)
        self.region = region if region in FEEDS else DEFAULT_REGION
        self.cache_path = cache_path
        self.interval = max(MIN_REFRESH_MINUTES, min(MAX_REFRESH_MINUTES, int(interval_minutes or DEFAULT_REFRESH_MINUTES))) * 60
        self.retry = retry_seconds
        self.timeout = timeout
        self._fetch = fetcher or (lambda url: http_get(url, timeout=timeout, version=version))
        self._clock = clock or (lambda: dt.datetime.now(dt.timezone.utc))
        self._lock = threading.Lock()
        self._doc = None
        self._body = None
        self._etag = None
        self.last_error = None
        self._stop = threading.Event()
        self._thread = None
        if self.enabled:
            self._load_cache()
        self._publish()

    @classmethod
    def from_config(cls, cfg, version="0"):
        region = str(cfg.get("campaignRegion", DEFAULT_REGION)).lower()
        try:
            minutes = int(cfg.get("campaignRefreshMinutes", DEFAULT_REFRESH_MINUTES))
        except (TypeError, ValueError):
            minutes = DEFAULT_REFRESH_MINUTES
        path = cfg.get("campaignCacheFile") or os.path.join(cfg.get("logDir") or ".", "campaigns-cache.json")
        return cls(enabled=cfg.get("campaignTicker", True) is not False, region=region, cache_path=path,
                   interval_minutes=minutes, fetcher=cfg.get("_campaign_fetcher"), version=version)

    # --- cache
    def _load_cache(self):
        if not self.cache_path:
            return
        try:
            with open(self.cache_path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            return
        if (isinstance(doc, dict) and doc.get("schema") == SCHEMA and doc.get("region") == self.region
                and isinstance(doc.get("items"), list) and isinstance(doc.get("fetchedAt"), str)):
            self._doc = doc

    def _save_cache(self, doc):
        if not self.cache_path:
            return
        try:
            os.makedirs(os.path.dirname(self.cache_path) or ".", exist_ok=True)
            tmp = self.cache_path + ".tmp"
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=True)
            os.replace(tmp, self.cache_path)
        except OSError as e:
            self.last_error = "cache not written: %s" % e

    def _publish(self):
        d = self._doc
        if not self.enabled:
            out = {"enabled": False}
        elif d is None:
            out = {"enabled": True, "region": self.region, "asOf": None, "items": [],
                   "source": {"name": "PlayOnline", "url": SOURCE_PAGES[self.region]}}
        else:
            out = {"enabled": True, "region": d["region"], "asOf": d["fetchedAt"], "items": d["items"],
                   "source": {"name": "PlayOnline", "url": d.get("source", {}).get("url") or SOURCE_PAGES[self.region]}}
        body = json.dumps(out, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        with self._lock:
            self._body, self._etag = body, '"%s"' % hashlib.sha1(body).hexdigest()[:20]

    def public(self):
        """(JSON bytes, ETag) of what GET /api/campaigns serves. Cheap, never blocks on the network."""
        with self._lock:
            return self._body, self._etag

    # --- refresh
    def refresh(self):
        """One fetch + parse + save. True on success; on any failure the old document is kept."""
        if not self.enabled:
            return False
        try:
            xml = self._fetch(FEEDS[self.region])
            old = (self._doc or {}).get("items", [])
            doc = build_document(self.region, parse_feed(xml), self._fetch, old, self._clock())
        except Exception as e:  # noqa: BLE001 - offline, DNS, timeout, bad XML: keep serving the cache
            self.last_error = "%s: %s" % (type(e).__name__, e)
            return False
        self.last_error = None
        self._doc = doc
        self._save_cache(doc)
        self._publish()
        return True

    def _run(self):
        while not self._stop.is_set():
            ok = False
            try:
                ok = self.refresh()
            except Exception:  # noqa: BLE001 - the thread must survive anything
                pass
            self._stop.wait(self.interval if ok else min(self.interval, self.retry))

    def start(self):
        """Start the background refresh (first fetch right away, then hourly). Returns at once."""
        if not self.enabled or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="campaign-ticker", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
