#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""FFXI Character Info - local ASGI server (Starlette + uvicorn).

Serves site/web/ and the CharacterInfo JSON read-only, the reference database (web/ref/ref.db) through small read-only
recipe and item endpoints, plus the Notes upload API and the Scoring weights PUT. Binds 127.0.0.1 only.
Nothing here talks to the game or the network beyond localhost.
"""
import argparse
import hashlib
import io
import json
import tempfile
import logging
import os
import re
import socket
import sys
import threading
import time
import traceback
import unicodedata
import urllib.parse
from logging.handlers import RotatingFileHandler

from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route

import battle_stats
import char_db
import campaigns
import refdb
import hotbars

FROZEN = bool(getattr(sys, "frozen", False))
# Frozen (PyInstaller exe): the exe sits in site/, so the shared config is site/server/config.json.
# Never resolve web, data or logs from sys._MEIPASS (that is the bundled _internal folder).
APP_DIR = os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.join(APP_DIR, "server") if FROZEN else os.path.dirname(os.path.abspath(__file__))

CSP = ("default-src 'self'; img-src 'self' data:; object-src 'self'; frame-src 'self'; "
       "script-src 'self'; style-src 'self'; base-uri 'none'; form-action 'self'")

STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".md": "text/plain; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}
NOTE_TYPES = {
    ".md": "text/plain; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}
MAGIC = {
    ".pdf": [b"%PDF-"],
    ".png": [b"\x89PNG\r\n\x1a\n"],
    ".jpg": [b"\xff\xd8\xff"],
    ".jpeg": [b"\xff\xd8\xff"],
    ".gif": [b"GIF87a", b"GIF89a"],
    ".webp": [b"RIFF"],  # plus "WEBP" at offset 8, checked below
}
RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
BAD_CHARS = set('/\\:*?"<>|')
DATA_PATH_RE = re.compile(r"^[A-Za-z0-9_./-]+$")
SITE_VERSION = "1.6.2"
MAX_NAME = 100
MAX_PATH_DEPTH = 8
MAX_REL_PATH = 200
# The one file besides notes the site may write: the Lineups scoring weights (edited on the Scoring page).
WEIGHTS_PATH = "/ref/lineups/weights.json"
WEIGHTS_SCHEMA = "ffxi-lineups-weights/1"

# Windower trust scripts comparison picker (v1.3.0, tightened in v1.3.1):
# strict <character>-<mainjob>-<situation>[-n].txt format where <mainjob> is one of the 22 FFXI job abbreviations
# (kept in sync with site/web/ref/lineups/job_profiles.json and lineup-radar.js by unit tests).
FFXI_JOB_CODES = (
    "war", "mnk", "whm", "blm", "rdm", "thf", "pld", "drk", "bst", "brd", "rng",
    "sam", "nin", "drg", "smn", "blu", "cor", "pup", "dnc", "sch", "geo", "run",
)
SCRIPT_NAME_RE = re.compile(
    r"^[a-z0-9]+-(?:" + "|".join(FFXI_JOB_CODES) + r")-[a-z0-9-]+(?:-[2-9]\d*)?\.txt$"
)
CUSTOM_LINEUP_ROLES = (
    "Tank",
    "Melee Fighter",
    "Ranged Fighter",
    "Offensive Caster",
    "Healer",
    "Support",
)
CUSTOM_LINEUP_ROLE_SET = frozenset(CUSTOM_LINEUP_ROLES)
LINEUP_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def normalize_lineup_slug(raw_slug, character="", job=""):
    """Normalize a lineup slug, stripping optional trailing .txt and leading <char>-<job>- prefix (case-insensitive)."""
    s = str(raw_slug or "").strip().lower()
    if s.endswith(".txt"):
        s = s[:-4]
    char_clean = str(character or "").strip().lower()
    job_clean = str(job or "").strip().lower()
    if char_clean and job_clean:
        prefix = f"{char_clean}-{job_clean}-"
        while s.startswith(prefix):
            s = s[len(prefix):]
    return s
LINEUP_CHAR_RE = re.compile(r"^[a-z0-9]{1,32}$")
FFXI_JOB_CODE_SET = frozenset(FFXI_JOB_CODES)


def validate_trust_name(val):
    if not isinstance(val, str):
        return None
    s = val.strip()
    if not s or len(s) > 64:
        return None
    # Apostrophes are allowed: Selh'teus is written as input /ma "Selh'teus" <me>, inside double quotes.
    if any(ch in s for ch in ('\r', '\n', '\x00', '"', ';', '/', '\\')):
        return None
    return s


def format_windower_script(trusts):
    """Render exact Windower trust exec script (UTF-8 no BOM, LF, wait 6 between trusts, no trailing wait 6)."""
    lines = []
    for idx, t in enumerate(trusts):
        lines.append(f'input /ma "{t}" <me>')
        if idx < len(trusts) - 1:
            lines.append("wait 6")
    return "\n".join(lines) + "\n"
# Optional ?character=<key> filter: lowercase alphanumeric only (no separators, so no traversal or regex injection).
SCRIPT_CHARACTER_RE = re.compile(r"^[a-z0-9]+$")
# Same trust-summon line pattern as parseTrustScript() in site/web/js/lib/lineup-radar.js.
TRUST_MA_LINE_RE = re.compile(r"""^\s*input\s+/ma\s+(?:"([^"]+)"|'([^']+)'|([^\s;]+))\s+<me>\s*(?:;.*)?$""", re.IGNORECASE)
_WAIT_LINE_RE = re.compile(r"^wait\s+\d+(?:\.\d+)?$", re.IGNORECASE)


def script_has_trust_summon(text):
    """True when the script text has at least one trust-summon line `input /ma "<Trust Name>" <me>` (comments / waits skipped)."""
    for raw in str(text or "").splitlines():
        trimmed = raw.strip()
        if not trimmed or trimmed.startswith("//") or trimmed.startswith("#") or trimmed.startswith(";") \
                or _WAIT_LINE_RE.match(trimmed):
            continue
        m = TRUST_MA_LINE_RE.match(raw)
        if m and (m.group(1) or m.group(2) or m.group(3) or "").strip():
            return True
    return False


def parse_scripts_character(qs):
    """Return (character or None, error or None) for the optional ?character= query parameter."""
    if not qs or "character" not in qs:
        return None, None
    vals = qs.get("character") or []
    raw = vals[0] if vals else ""
    if not isinstance(raw, str):
        return None, "invalid character"
    raw = raw.strip().lower()
    if raw == "":
        return None, None
    if len(raw) > MAX_NAME or not SCRIPT_CHARACTER_RE.match(raw):
        return None, "invalid character"
    return raw, None
MAX_SCRIPT_BYTES = 64 * 1024
MAX_WEIGHTS_BYTES = 64 * 1024


def validate_weights(doc, defaults, limits=None):
    """Return an error string, or None when `doc` is an acceptable weights document.
    doc: {"schema": WEIGHTS_SCHEMA, "weights": {key: number}}. The keys must be exactly the keys of scoring_weights.json > weights
    (`defaults`); `limits` is lineup-weight-info.json > weights ({key: {min, max}}), applied when present."""
    if not isinstance(doc, dict) or doc.get("schema") != WEIGHTS_SCHEMA or set(doc) - {"schema", "weights"}:
        return "wrong schema"
    w = doc.get("weights")
    if not isinstance(w, dict) or set(w) != set(defaults):
        return "weights must have exactly the keys of the defaults"
    for k, v in w.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or abs(v) > 1000:
            return "bad value for " + k
        lim = (limits or {}).get(k) or {}
        lo, hi = lim.get("min"), lim.get("max")
        if lo is not None and v < lo or hi is not None and v > hi:
            return "value out of range for " + k
    if w["refresh_mp_user_cap"] != int(w["refresh_mp_user_cap"]):
        return "refresh_mp_user_cap must be a whole number"
    if w["synergy_community_multiplier"] > w["synergy_sourced_multiplier"]:
        return "community-practice synergy cannot count for more than sourced synergy"
    return None


# ---------------------------------------------------------------- data-change detection (auto-refresh)
# What the addon writes, in order (characterinfo.lua write_dirty, ci_io.lua write_atomic): each changed section file in
# SECTION_ORDER, then the bag files, then manifest.json (write_index), then characters.json. Every file is replaced through
# <file>.tmp -> <file>.old -> rename, so a *.tmp or *.old name means a write is in flight. The manifest normally lands last,
# but the detector does not rely on that: it watches every data file and publishes a new version only after all of them
# have been quiet for `settle` seconds. notes/ is not watched (the Notes page has its own upload flow).
REFRESH_SETTLE_SECONDS = 1.5
VERSION_FILE_RE = re.compile(r"^[A-Za-z0-9_.-]+\.json$")


def _scan_dir(base, prefix, raw, files):
    try:
        it = list(os.scandir(base))
    except OSError:
        return
    for e in sorted(it, key=lambda x: x.name):
        try:
            if e.is_symlink() or not e.is_file(follow_symlinks=False):
                continue
            tmp = e.name.endswith((".tmp", ".old"))
            if not tmp and not VERSION_FILE_RE.match(e.name):
                continue
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue  # replaced between listing and stat: the next look sees the new file
        rel = prefix + e.name
        raw.append((rel, st.st_mtime_ns, st.st_size))
        if not tmp:
            files.append((rel, e.path))


def scan_data_files(ddir):
    """Cheap look at a <name>-data folder (about 35 stats): (raw, files).
    raw: [(relative name, mtime_ns, size)] for the top-level and bags/ *.json files plus any *.tmp / *.old siblings.
    files: [(relative name, real path)] for the real data files only. notes/ and everything else is ignored."""
    raw, files = [], []
    _scan_dir(ddir, "", raw, files)
    _scan_dir(os.path.join(ddir, "bags"), "bags/", raw, files)
    return raw, files


def _stat_sig(path):
    try:
        st = os.stat(path)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def content_version(files, extra=""):
    """Content hash of the data files (names and bytes) plus `extra` text. Same bytes -> same version, whatever the mtimes."""
    h = hashlib.sha1()
    h.update(extra.encode("utf-8"))
    for rel, path in files:
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            continue
        h.update(b"\0" + rel.encode("utf-8") + b"\0" + hashlib.sha1(body).digest())
    return h.hexdigest()[:20]


class VersionTracker:
    """Per-key change detector with a settle (debounce) window.

    observe(key, sig, compute) is called on every poll. `sig` is a cheap, hashable signature of the watched files (names, mtimes,
    sizes, in-flight *.tmp names); `compute()` returns the content version and is only called when the signature has changed
    and then stayed unchanged for `settle` seconds. Until then the previous version keeps being served, so a half-finished
    write burst (some files new, the manifest still old, or the reverse) never produces a version of its own.
    Returns (published version, settling)."""

    def __init__(self, settle=REFRESH_SETTLE_SECONDS, clock=time.monotonic):
        self.settle = settle
        self.clock = clock
        self._lock = threading.Lock()
        self._st = {}

    def observe(self, key, sig, compute):
        now = self.clock()
        with self._lock:
            st = self._st.get(key)
            if st is None:
                v = compute()
                self._st[key] = {"sig": sig, "since": now, "pub_sig": sig, "pub": v}
                return v, False
            if sig != st["sig"]:
                st["sig"], st["since"] = sig, now
            if sig == st["pub_sig"]:
                return st["pub"], False
            if now - st["since"] >= self.settle:
                st["pub"], st["pub_sig"] = compute(), sig
                return st["pub"], False
            return st["pub"], True


def default_config_path():
    """--config beats FFXI_SITE_CONFIG beats site/server/config.json (exe and venv share it).
    Releases ship only config.default.json, so an upgrade never overwrites a user's config.json;
    it is used only while config.json does not exist."""
    env = os.environ.get("FFXI_SITE_CONFIG")
    if env:
        return env
    p = os.path.join(HERE, "config.json")
    d = os.path.join(HERE, "config.default.json")
    if not os.path.isfile(p) and os.path.isfile(d):
        return d
    return p


def load_config(path=None):
    path = path or default_config_path()
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    base = os.path.dirname(os.path.abspath(path))
    cfg["dataRoot"] = os.path.realpath(os.path.join(base, cfg.get("dataRoot", "../..")))
    cfg["webRoot"] = os.path.realpath(os.path.join(base, cfg.get("webRoot", "../web")))
    # Route Navigator's travel datasets: served read-only at /ref/travel/ from <webRoot>/ref/travel.
    # Optional override: "travelRefDir" in config.json, relative to the config file.
    trd = cfg.get("travelRefDir")
    cfg["travelRefDir"] = os.path.realpath(os.path.join(base, trd)) if trd else os.path.join(cfg["webRoot"], "ref", "travel")
    cfg["allowedNoteExtensions"] = [e.lower() for e in cfg.get("allowedNoteExtensions", list(NOTE_TYPES))]
    cfg.setdefault("maxUploadBytes", 25 * 1024 * 1024)
    cfg.setdefault("maxLogBytes", 32 * 1024 * 1024)  # Battle Stats: Windower Logger .log uploads
    cfg.setdefault("checkMagicBytes", True)
    cfg.setdefault("refreshSettleSeconds", REFRESH_SETTLE_SECONDS)
    cfg.setdefault("host", "127.0.0.1")
    cfg.setdefault("port", 8765)
    cfg.setdefault("logDir", default_log_dir(cfg))
    cfg.setdefault("scriptsDir", "")
    cfg["_config_path"] = os.path.abspath(path)
    # The reference database (recipes, items). Optional override: "refDb" in config.json, relative to the config file.
    rdb = cfg.get("refDb")
    cfg["refDb"] = os.path.realpath(os.path.join(base, rdb)) if rdb else os.path.join(cfg["webRoot"], "ref", "ref.db")
    return cfg



LOG_MAX_BYTES = 1 * 1024 * 1024
LOG_BACKUP_COUNT = 2  # site-requests.log + .1 + .2  (about 1 MB x 3 files)
LOG_SAFE_HEADERS = ("Origin", "Host", "Referer", "Sec-Fetch-Site", "User-Agent")
LOG_REDACT = ("cookie", "authorization", "password", "set-cookie")

_request_logger = None
_request_log_path = None
_log_lock = threading.Lock()


def default_log_dir(cfg):
    """site/logs, next to web/ and server/."""
    return os.path.realpath(os.path.join(cfg["webRoot"], "..", "logs"))


def setup_request_logger(cfg):
    """Create site/logs if needed and attach a rotating file handler. Idempotent per path."""
    global _request_logger, _request_log_path
    log_dir = os.path.realpath(cfg.get("logDir") or default_log_dir(cfg))
    os.makedirs(log_dir, exist_ok=True)
    path = os.path.join(log_dir, "site-requests.log")
    with _log_lock:
        if _request_logger is not None and _request_log_path == path:
            return path
        logger = logging.getLogger("ffxi.site.requests")
        logger.setLevel(logging.INFO)
        logger.propagate = False
        for h in list(logger.handlers):
            logger.removeHandler(h)
            try:
                h.close()
            except OSError:
                pass
        fh = RotatingFileHandler(
            path, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUP_COUNT, encoding="utf-8",
        )
        fh.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(fh)
        _request_logger = logger
        _request_log_path = path
    return path


def _log_now():
    return time.strftime("%Y-%m-%d %H:%M:%S %z")


def _safe_hdr(headers, name):
    want = name.lower()
    if any(tok in want for tok in LOG_REDACT):
        return "-"
    if headers is None:
        return "-"
    get = getattr(headers, "get", None)
    val = get(name) if get else None
    if val is None or val == "":
        return "-"
    return " ".join(str(val).split())


def redact_traceback(text):
    out = []
    for line in (text or "").splitlines():
        low = line.lower()
        if any(tok in low for tok in LOG_REDACT):
            out.append("    [redacted]")
        else:
            out.append(line)
        if len(out) >= 25:
            break
    return "\n".join(out)


def format_request_log(status, reason, method, path, headers, extra=""):
    bits = [
        _log_now(),
        method,
        path,
        str(status),
        reason or "-",
        "Origin=%s" % _safe_hdr(headers, "Origin"),
        "Host=%s" % _safe_hdr(headers, "Host"),
        "Referer=%s" % _safe_hdr(headers, "Referer"),
        "Sec-Fetch-Site=%s" % _safe_hdr(headers, "Sec-Fetch-Site"),
        "User-Agent=%s" % _safe_hdr(headers, "User-Agent"),
    ]
    if extra:
        bits.append(extra)
    return " ".join(bits)


def write_request_log(line):
    log = _request_logger
    if log is None:
        return
    log.info(line)
    for h in list(log.handlers):
        try:
            h.flush()
        except OSError:
            pass


QUIET_POLL_PATHS = ("/api/hotbars/state", "/api/version")


def log_console_request(method, path_only, status_code):
    if is_routine_poll(method, path_only, status_code):
        return
    sys.stderr.write("%s %s %s\n" % (method, path_only, status_code))


def is_routine_poll(method, path_only, status_code):
    """True for successful GET/HEAD requests (status < 400), which are not printed to the console.

    The console shows startups, writes (POST/PUT/DELETE/PATCH), warnings, and errors (4xx/5xx).
    """
    if method not in ("GET", "HEAD"):
        return False
    try:
        code = int(status_code)
    except (TypeError, ValueError):
        return False
    return code < 400


def log_startup(cfg):
    host = "127.0.0.1"
    port = cfg.get("port")
    line = "%s startup version=%s port=%s bind=%s:%s web=%s data=%s" % (
        _log_now(), SITE_VERSION, port, host, port,
        cfg.get("webRoot") or "-",
        cfg.get("dataRoot") or "-",
    )
    write_request_log(line)
    return line


def reason_from_response(resp):
    try:
        body = getattr(resp, "body", b"") or b""
        if not body:
            return ""
        obj = json.loads(body.decode("utf-8"))
        err = obj.get("error") or ""
        if "expected" in obj and "found" in obj:
            err = "%s expected=%s found=%s" % (err, obj["expected"], obj["found"])
        return err
    except Exception:
        return ""


def within(root, path):
    """True if real path `path` is root itself or inside root (both already realpath'd)."""
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:  # different drives on Windows
        return False


FILE_ATTRIBUTE_REPARSE_POINT = 0x400


def is_link_or_reparse(path):
    """True for symlinks and, on Windows, other reparse points (junctions, mount points)."""
    if os.path.islink(path):
        return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)



def clean_note_name(raw):
    """Validate a notes filename (already URL-decoded once). Return NFC name or None."""
    if raw is None:
        return None
    name = unicodedata.normalize("NFC", raw)
    # basename only: any separator makes it invalid rather than silently stripped
    if not name or len(name) > MAX_NAME:
        return None
    if any(c in BAD_CHARS for c in name) or any(ord(c) < 32 or ord(c) == 127 for c in name):
        return None
    if ".." in name or name.startswith(".") or name.endswith((".", " ")) or name.startswith(" "):
        return None
    stem = name.split(".")[0].strip().upper()
    if stem in RESERVED:
        return None
    if name.lower().endswith((".part", ".tmp", ".old")):
        return None
    return name


def clean_note_path(raw, *, as_dir=False):
    """Validate a relative notes path (already URL-decoded once).

    Returns a tuple of NFC segments, or None. Each segment uses the same
    rules as clean_note_name. Rejects absolute paths, drive letters, backslashes,
    empty/dot/parent segments, and paths that are too long or too deep.
    """
    if not isinstance(raw, str) or not raw:
        return None
    if "\\" in raw or "\x00" in raw:
        return None
    if raw.startswith("/") or raw.startswith("\\") or raw.startswith("//"):
        return None
    # Windows drive letter ("C:foo" or "C:/foo")
    if len(raw) >= 2 and raw[1] == ":":
        return None
    path = unicodedata.normalize("NFC", raw)
    if as_dir:
        path = path.rstrip("/")
    if not path or path.startswith("/") or path.endswith("/"):
        return None
    if len(path) > MAX_REL_PATH:
        return None
    segs = path.split("/")
    if not segs or len(segs) > MAX_PATH_DEPTH:
        return None
    out = []
    for seg in segs:
        if seg in ("", ".", ".."):
            return None
        name = clean_note_name(seg)
        if not name:
            return None
        out.append(name)
    return tuple(out)



class Handler:
    """One request. Methods return a Starlette Response via send_bytes/fail."""

    def __init__(self, cfg, port, method, path, headers, body, client_host="127.0.0.1"):
        self._cfg = cfg
        self.port = int(port)
        self.command = method
        self.path = path
        self.headers = headers
        self._raw_body = body if body is not None else b""
        self.rfile = io.BytesIO(self._raw_body)
        self.client_host = client_host
        self._result = None
        self.close_connection = False
        self._error_tb = None

    @property
    def cfg(self):
        return self._cfg

    def allowed_hosts(self):
        p = self.port
        return {f"127.0.0.1:{p}", f"localhost:{p}"}

    def allowed_origins(self):
        # Port-qualified loopback, plus the port-less forms some browsers send
        # (http://127.0.0.1, http://localhost, http://[::1]) when Host is loopback:port.
        p = self.port
        hosts = (
            f"127.0.0.1:{p}", f"localhost:{p}", f"[::1]:{p}",
            "127.0.0.1", "localhost", "[::1]",
        )
        return {f"http://{h}" for h in hosts}

    @staticmethod
    def _hdr(value):
        return (value or "").strip().lower()

    def origin_ok(self):
        # Missing Origin is allowed (curl, same-site tools). "null" and any
        # address not in the loopback set are refused, compared case-insensitively.
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        return self._hdr(origin) in {o.lower() for o in self.allowed_origins()}

    def send_bytes(self, status, body, ctype, extra=None):
        headers = {
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": CSP,
            "X-Frame-Options": "SAMEORIGIN",
            "Referrer-Policy": "no-referrer",
            "Cross-Origin-Resource-Policy": "same-origin",
            "X-Site-Version": SITE_VERSION,
            "Content-Length": str(len(body)),
        }
        if extra:
            headers.update(extra)
        content = b"" if self.command == "HEAD" else body
        self._result = Response(content=content, status_code=status, media_type=ctype, headers=headers)
        # Keep the would-be length on HEAD (Starlette would otherwise report 0).
        if self.command == "HEAD":
            self._result.headers["content-length"] = str(len(body))
        return self._result

    def send_json(self, status, obj, extra=None):
        h = {"Cache-Control": "no-store"}
        h.update(extra or {})
        self.send_bytes(status, json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8", h)

    def fail(self, status, msg):
        # messages are fixed strings: never include filesystem paths
        self.close_connection = True
        if status == 500:
            info = sys.exc_info()
            if info[0] is not None:
                self._error_tb = redact_traceback("".join(traceback.format_exception(*info)))
        self.send_json(status, {"error": msg})

    def send_file(self, path, ctype, extra=None):
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            return self.fail(404, "not found")
        self.send_bytes(200, body, ctype, extra)

    def host_ok(self):
        return self._hdr(self.headers.get("Host", "")) in {h.lower() for h in self.allowed_hosts()}

    def check_write(self):
        """Host / Origin / X-FFXI-Site for PUT and DELETE. Sends the 403 and returns False if refused."""
        if not self.host_ok():
            self.fail(403, "bad host")
            return False
        if not self.origin_ok():
            self.fail(403, "bad origin")
            return False
        if self.headers.get("X-FFXI-Site") != "1":
            self.fail(403, "missing site header")
            return False
        return True

    def check_ingest(self):
        """Localhost-only check for /api/ingest/* (LuaSocket sends no Origin; foreign Origin is rejected)."""
        if self.client_host not in ("127.0.0.1", "::1", "localhost", None, "testclient"):
            self.fail(403, "loopback only")
            return False
        if not self.host_ok():
            self.fail(403, "bad host")
            return False
        if self.headers.get("Origin"):
            if not self.origin_ok():
                self.fail(403, "bad origin")
                return False
        return True

    def get_char_db(self):
        db = self.cfg.get("_char_db")
        if db is None:
            raw = self.cfg.get("characterDb") or ""
            if raw:
                p = raw if os.path.isabs(raw) else os.path.join(self.cfg["dataRoot"], raw)
                db = char_db.CharacterDB(p)
            else:
                db = char_db.CharacterDBManager(self.cfg["dataRoot"])
            self.cfg["_char_db"] = db
        # Fight rebuilds need the trust reference data; give the DB the loaded ref so a caller that
        # passes no ref (or a future one) cannot rebuild fights with ref=None.
        if getattr(db, "default_ref", None) is None:
            try:
                db.set_default_ref(self.battle_store().ref)
            except Exception:
                pass
        return db

    def characters(self):
        p = os.path.join(self.cfg["dataRoot"], "characters.json")
        try:
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
            return [c for c in doc.get("characters", []) if isinstance(c, dict)]
        except (OSError, ValueError):
            return []

    def data_dir(self, ddir):
        """Real path of a characters.json dataDir, or None."""
        if not isinstance(ddir, str) or not ddir or "/" in ddir or "\\" in ddir or ".." in ddir:
            return None
        root = self.cfg["dataRoot"]
        real = os.path.realpath(os.path.join(root, ddir))
        if not within(root, real) or real == root:
            return None
        return real

    def char_by_key(self, key):
        if not isinstance(key, str) or not key:
            return None
        want = key.casefold()
        db = self.get_char_db()
        if hasattr(db, "character_summary"):
            c = db.character_summary(want)
            if c:
                return c
        for c in self.characters():
            k = c.get("key")
            if isinstance(k, str) and k.casefold() == want:
                return c
        return None

    # ------------------------------------------------------------ dispatch
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.host_ok():
            return self.fail(403, "bad host")
        raw = urllib.parse.urlsplit(self.path).path
        if "\\" in raw or "%5c" in raw.lower() or "\x00" in raw or "%00" in raw:
            return self.fail(400, "bad path")
        path = urllib.parse.unquote(raw)
        segs = path.split("/")
        if any(s in ("..", ".") for s in segs) or "\\" in path or "\x00" in path:
            return self.fail(400, "bad path")
        if path == "/data/characters.json":
            return self.send_file(os.path.join(self.cfg["dataRoot"], "characters.json"),
                                  STATIC_TYPES[".json"], {"Cache-Control": "no-store"})
        if path == "/api/version" or path.startswith("/api/version/"):
            return self.get_version(path[len("/api/version/"):] if path != "/api/version" else "")
        if path == "/api/campaigns":
            return self.get_campaigns()
        if path in ("/api/recipes", "/api/recipes/search", "/api/recipes/detail", "/api/recipes/sources", "/api/refdb", "/api/items") or path.startswith("/api/items/"):
            return self.get_refdb(path, urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
        if path.startswith("/data/"):
            return self.get_data(path[len("/data/"):])
        if path.startswith("/api/battle-stats/"):
            return self.get_battle(path[len("/api/battle-stats/"):], urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
        if path == "/api/logs/archive":
            return self.get_logs_archive(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
        if path == "/api/scripts/config":
            return self.get_scripts_config(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query, keep_blank_values=True))
        if path == "/api/scripts/list":
            return self.get_scripts_list(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query, keep_blank_values=True))
        if path == "/api/scripts/file":
            return self.get_scripts_file(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
        if path == "/api/hotbars/config":
            return self.get_hotbars_config()
        if path == "/api/hotbars/data":
            return self.get_hotbars_data(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query, keep_blank_values=True))
        if path == "/api/hotbars/state":
            return self.get_hotbars_state(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query, keep_blank_values=True))
        if path == "/api/hotbars/icon":
            return self.get_hotbars_icon(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
        if path.startswith("/api/custom-lineups/"):
            return self.get_custom_lineups(urllib.parse.unquote(path[len("/api/custom-lineups/"):]))
        if path == "/api/characters":
            return self.get_characters_api()
        if path.startswith("/api/character/"):
            return self.get_character_api(path[len("/api/character/"):])
        if path.startswith("/api/notes/"):
            return self.list_notes(path[len("/api/notes/"):])
        if path.startswith("/notes/"):
            return self.get_note(raw[len("/notes/"):])
        if path.startswith("/ref/travel/"):
            return self.get_travel(path[len("/ref/travel/"):])
        return self.get_static(path)

    def get_version(self, key):
        """GET /api/version/<character key>: {"version"} for that character's DB revision; GET /api/version: character list.
        Backed by SQLite revisions; if disk-fallback JSON files exist and settle at a new signature, syncs them into SQLite."""
        tracker = self.cfg.get("_versions")
        if tracker is None:
            return self.fail(404, "not found")
        db = self.get_char_db()
        idx_path = os.path.join(self.cfg["dataRoot"], "characters.json")
        if key == "":
            db_rev = db.get_all_revision() if hasattr(db, "get_all_revision") else ""
            disk_sig = _stat_sig(idx_path)
            def _compute_all():
                if os.path.isfile(idx_path) and hasattr(db, "import_data_root"):
                    try:
                        db.import_data_root(self.cfg["dataRoot"], ref=self.battle_store().ref, archive_logs=False)
                    except Exception:
                        pass
                rev = db.get_all_revision() if hasattr(db, "get_all_revision") else ""
                if rev:
                    return rev
                try:
                    with open(idx_path, "rb") as f:
                        listing = hashlib.sha1(f.read()).hexdigest()
                except OSError:
                    listing = "none"
                return content_version([], listing)
            tkey, sig, compute = "*", (db_rev, disk_sig), _compute_all
        else:
            if "/" in key or "\\" in key or len(key) > 100:
                return self.fail(404, "not found")
            ckey = key.casefold()
            char = self.char_by_key(ckey)
            if not char:
                return self.fail(404, "not found")
            db_rev = db.get_revision(ckey) if hasattr(db, "get_revision") else None
            ddir = self.data_dir(char.get("dataDir")) if char.get("dataDir") else None
            raw, files = scan_data_files(ddir) if (ddir and os.path.isdir(ddir)) else ([], [])
            disk_sig = (tuple(raw), _stat_sig(idx_path))
            def _compute_char():
                if ddir and os.path.isdir(ddir) and files:
                    try:
                        db.import_character_dir(ckey, ddir, ref=self.battle_store().ref, char_info=char, archive_logs=False)
                    except Exception:
                        pass
                rev = db.get_revision(ckey) if hasattr(db, "get_revision") else None
                if rev:
                    return rev
                return content_version(files, json.dumps(char, sort_keys=True))
            tkey = "c:" + ckey
            sig = (db_rev, disk_sig)
            with tracker._lock:
                st = tracker._st.get(tkey)
                if st is not None and isinstance(st.get("pub_sig"), tuple) and len(st["pub_sig"]) == 2:
                    if st["pub_sig"][1] == disk_sig and st["pub_sig"][0] != db_rev and db_rev:
                        st["pub"], st["pub_sig"], st["sig"] = db_rev, sig, sig
            compute = _compute_char
        version, _settling = tracker.observe(tkey, sig, compute)
        etag = '"%s"' % version
        extra = {"ETag": etag, "Cache-Control": "no-store"}
        if self.headers.get("If-None-Match") == etag:
            return self.send_bytes(304, b"", "application/json; charset=utf-8", extra)
        return self.send_json(200, {"version": version}, extra)

    def get_campaigns(self):
        """GET /api/campaigns: the campaign ticker's cached document ({"enabled", "asOf", "items", "source"}).
        It only reads what the background thread last saved (see campaigns.py): it never starts a fetch or waits for one, and
        it has nothing to do with /api/version, so a cache update does not move any page's data version."""
        svc = self.cfg.get("_campaigns")
        if svc is None:
            return self.fail(404, "not found")
        body, etag = svc.public()
        extra = {"ETag": etag, "Cache-Control": "no-store"}
        if self.headers.get("If-None-Match") == etag:
            return self.send_bytes(304, b"", "application/json; charset=utf-8", extra)
        return self.send_bytes(200, body, "application/json; charset=utf-8", extra)

    def get_refdb(self, path, qs):
        """Read-only recipe and item lookups from ref.db (see refdb.py): parameterised queries, the file opened read-only.
        GET /api/recipes                    every recipe for the list (ETag; 304 when unchanged)
        GET /api/recipes/search?q=...       recipes whose name, ingredients or crystal contain q
        GET /api/recipes/detail?key=...     one recipe with reasons, credits and the result item's stats
        GET /api/recipes/sources?ids=1,2    where each item comes from (vendors, guilds, gathering, fishing, drops, desynthesis)
        GET /api/items/<id>, /api/items?name=...   one res item
        GET /api/refdb                      build time, table counts and input credits"""
        db = self.cfg.get("refDb") or os.path.join(self.cfg["webRoot"], "ref", "ref.db")

        def one(name, limit=200):
            v = (qs.get(name) or [""])[0]
            return v if len(v) <= limit else None
        try:
            if path == "/api/recipes":
                sig = refdb.signature(db) if os.path.isfile(db) else None
                cache = self.cfg.get("_recipes_list")
                if not sig or not cache or cache[0] != (db, sig):
                    body = json.dumps(refdb.list_recipes(db), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                    cache = ((db, sig), body, '"r-%s"' % hashlib.sha1(body).hexdigest()[:20])
                    self.cfg["_recipes_list"] = cache
                extra = {"ETag": cache[2], "Cache-Control": "no-cache"}
                if self.headers.get("If-None-Match") == cache[2]:
                    return self.send_bytes(304, b"", "application/json; charset=utf-8", extra)
                return self.send_bytes(200, cache[1], "application/json; charset=utf-8", extra)
            if path == "/api/recipes/search":
                q = one("q", 100)
                if q is None:
                    return self.fail(400, "query too long")
                lim = one("limit", 6)
                return self.send_json(200, refdb.search(db, q, int(lim) if lim and lim.isdigit() else 5000))
            if path == "/api/recipes/detail":
                key = one("key", 120)
                if not key:
                    return self.fail(400, "key required")
                rec = refdb.detail(db, key)
                return self.send_json(200, rec) if rec else self.fail(404, "no such recipe")
            if path == "/api/recipes/sources":
                raw = one("ids", 1600)
                ids = [x for x in (raw or "").split(",") if x]
                if not ids or len(ids) > 200 or not all(x.isdigit() and len(x) <= 7 for x in ids):
                    return self.fail(400, "ids required: up to 200 item ids, comma-separated")
                return self.send_json(200, refdb.material_sources(db, ids))
            if path == "/api/refdb":
                return self.send_json(200, refdb.info(db))
            if path.startswith("/api/items/"):
                raw_id = path[len("/api/items/"):]
                if not raw_id.isdigit() or len(raw_id) > 7:
                    return self.fail(404, "not found")
                it = refdb.item(db, item_id=int(raw_id))
            else:
                name = one("name", 120)
                if not name:
                    return self.fail(400, "name required")
                it = refdb.item(db, name=name)
            return self.send_json(200, it) if it else self.fail(404, "no such item")
        except refdb.Missing:
            return self.fail(503, "recipe database missing")

    def get_travel(self, name):
        root = os.path.realpath(self.cfg["travelRefDir"])
        if not re.match(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*\.json$", name) or ".." in name:
            return self.fail(404, "not found")
        real = os.path.realpath(os.path.join(root, name))
        if not within(root, real) or real == root or not os.path.isfile(real):
            return self.fail(404, "not found")
        return self.send_file(real, STATIC_TYPES[".json"], {"Cache-Control": "no-store"})

    def do_PUT(self):
        if not self.check_write():
            return
        parts = urllib.parse.urlsplit(self.path)
        raw = parts.path
        if raw == WEIGHTS_PATH:
            return self.put_weights()
        if raw == "/api/scripts/config":
            return self.put_scripts_config()
        if raw == "/api/hotbars/config":
            return self.put_hotbars_config()
        if raw.startswith("/api/custom-lineups/"):
            return self.put_custom_lineup(urllib.parse.unquote(raw[len("/api/custom-lineups/"):]))
        if raw.startswith("/api/battle-stats/"):
            return self.put_battle_log(urllib.parse.unquote(raw[len("/api/battle-stats/"):]))
        if not raw.startswith("/api/notes/"):
            return self.fail(405, "method not allowed")
        mkdir = urllib.parse.parse_qs(parts.query).get("mkdir", ["0"])[0].lower() in ("1", "true", "yes")
        return self.put_note(raw[len("/api/notes/"):], mkdir=mkdir)

    def do_POST(self):
        raw = urllib.parse.urlsplit(self.path).path
        if "\\" in raw or "%5c" in raw.lower() or "\x00" in raw or "%00" in raw:
            return self.fail(400, "bad path")
        if raw == "/api/ingest/snapshot":
            return self.post_ingest_snapshot()
        if raw == "/api/ingest/log-batch":
            return self.post_ingest_log_batch()
        if raw == "/api/ingest/import-logs":
            return self.post_ingest_import_logs()
        if raw == "/api/scripts/config":
            if not self.check_write():
                return
            return self.put_scripts_config()
        if raw == "/api/scripts/save":
            if not self.check_write():
                return
            return self.post_scripts_save()
        if raw == "/api/hotbars/config":
            if not self.check_write():
                return
            return self.put_hotbars_config()
        if raw == "/api/hotbars/preview":
            if not self.check_write():
                return
            return self.post_hotbars_preview()
        if raw == "/api/hotbars/save":
            if not self.check_write():
                return
            return self.post_hotbars_save()
        if raw == "/api/hotbars/create-character":
            if not self.check_write():
                return
            return self.post_hotbars_create_character()
        if raw == "/api/hotbars/create-job":
            if not self.check_write():
                return
            return self.post_hotbars_create_job()
        if raw == "/api/hotbars/icons/upload":
            if not self.check_write():
                return
            return self.post_hotbars_icon_upload()
        if raw.startswith("/api/custom-lineups/"):
            if not self.check_write():
                return
            return self.post_custom_lineup(urllib.parse.unquote(raw[len("/api/custom-lineups/"):]))
        if raw == "/api/logs/archive/clear":
            if not self.check_write():
                return
            return self.clear_logs_archive(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query))
        self._not_allowed()

    def do_DELETE(self):
        if not self.check_write():
            return
        parts = urllib.parse.urlsplit(self.path)
        raw = parts.path
        if raw == "/api/logs/archive":
            return self.clear_logs_archive(urllib.parse.parse_qs(parts.query))
        if raw.startswith("/api/custom-lineups/"):
            return self.delete_custom_lineup(urllib.parse.unquote(raw[len("/api/custom-lineups/"):]))
        if not raw.startswith("/api/notes/"):
            return self.fail(405, "method not allowed")
        qs = urllib.parse.parse_qs(parts.query)
        expect = None
        if "expect" in qs and qs["expect"]:
            raw_exp = qs["expect"][0]
            if not raw_exp.isdigit():
                return self.fail(400, "bad expect count")
            expect = int(raw_exp)
        return self.delete_note(raw[len("/api/notes/"):], expect=expect)

    def _not_allowed(self):
        self.fail(405, "method not allowed")

    do_PATCH = do_OPTIONS = do_TRACE = do_CONNECT = _not_allowed

    # ------------------------------------------------------------ static
    def get_static(self, path):
        root = self.cfg["webRoot"]
        if path in ("", "/"):
            path = "/index.html"
        if path.endswith("/"):
            return self.fail(404, "not found")  # no directory listing
        rel = path.lstrip("/")
        ext = os.path.splitext(rel)[1].lower()
        if ext not in STATIC_TYPES or any(s.startswith(".") for s in rel.split("/")):
            return self.fail(404, "not found")
        real = os.path.realpath(os.path.join(root, *rel.split("/")))
        if not within(root, real) or not os.path.isfile(real):
            return self.fail(404, "not found")
        extra = {"Cache-Control": "no-store"} if ext == ".json" else {"Cache-Control": "no-cache"}
        return self.send_file(real, STATIC_TYPES[ext], extra)

    # ------------------------------------------------------------ character data (read-only allowlist)
    def get_data(self, rest):
        if "/" not in rest:
            return self.fail(404, "not found")
        ddir_name, rel = rest.split("/", 1)
        char = next((c for c in self.characters() if c.get("dataDir") == ddir_name), None)
        ddir = self.data_dir(ddir_name) if char else None
        if not ddir:
            return self.fail(404, "not found")
        if (not DATA_PATH_RE.match(rel) or ".." in rel or rel.startswith("/")
                or rel.endswith((".tmp", ".old")) or not rel.endswith(".json")):
            return self.fail(404, "not found")
        allowed = {"manifest.json"}
        man = char.get("manifest")
        if isinstance(man, str) and man.startswith(ddir_name + "/"):
            allowed.add(man[len(ddir_name) + 1:])
        try:
            with open(os.path.join(ddir, "manifest.json"), encoding="utf-8") as f:
                for entry in json.load(f).get("files", []):
                    p = entry.get("path") if isinstance(entry, dict) else None
                    if isinstance(p, str):
                        allowed.add(p)
        except (OSError, ValueError):
            pass  # manifest mid-write or missing: only manifest itself is allowed
        if rel not in allowed:
            return self.fail(404, "not found")
        real = os.path.realpath(os.path.join(ddir, *rel.split("/")))
        if not within(ddir, real):
            return self.fail(404, "not found")
        return self.send_file(real, STATIC_TYPES[".json"], {"Cache-Control": "no-store"})

    # ------------------------------------------------------------ battle stats (Windower Logger .log files)
    def battle_dir(self, key, create=False):
        """<dataDir>/logs: None = unknown character or unsafe folder, "" = the folder does not exist yet."""
        char = self.char_by_key(key)
        if not char:
            return None, None
        ddir = self.data_dir(char.get("dataDir"))
        if not ddir:
            return None, None
        ld = os.path.join(ddir, "logs")
        if os.path.islink(ld):
            return None, None
        if not os.path.isdir(ld):
            if not create:
                return "", ddir
            os.makedirs(ld, exist_ok=True)
        real = os.path.realpath(ld)
        if not within(ddir, real) or real == ddir:
            return None, None
        return real, ddir

    def battle_store(self):
        store = self.cfg.get("_battle")
        if store is None:
            store = battle_stats.LogStore(ref=battle_stats.load_ref(self.cfg["webRoot"]))
            self.cfg["_battle"] = store
        return store

    def get_battle(self, rest, qs):
        """GET /api/battle-stats/<key>/logs | stats | curve. Read-only; parses log files in <dataDir>/logs."""
        parts = rest.split("/")
        if len(parts) != 2 or parts[1] not in ("logs", "stats", "curve", "timeline"):
            return self.fail(404, "not found")
        key, what = parts
        ld, ddir = self.battle_dir(key)
        if ld is None:
            return self.fail(404, "unknown character")
        char = self.char_by_key(key)
        name = char.get("name") if isinstance(char.get("name"), str) else key
        store = self.battle_store()
        db = self.get_char_db()
        if ld and os.path.isdir(ld):
            pending = [f for f in os.listdir(ld) if battle_stats.LOG_NAME_RE.match(f) and os.path.isfile(os.path.join(ld, f)) and not os.path.islink(os.path.join(ld, f))]
            if pending:
                db.import_character_dir(key.casefold(), ddir, ref=store.ref, char_info=char,
                                        archive_logs=bool(self.cfg.get("archiveImportedLogs", True)))
        entries = db.list_ingested_logs(key.casefold())
        # Refresh status/job_history from disk if present/changed, else use DB snapshots
        disk_res = battle_stats.JobResolver(ddir) if ddir else None
        db_res = db.job_resolver(key.casefold())
        has_disk_status = bool(ddir and os.path.isfile(os.path.join(ddir, "status.json")))
        has_disk_jh = bool(ddir and os.path.isfile(os.path.join(ddir, "job_history.json")))
        if ddir and (has_disk_status or has_disk_jh):
            resolver = disk_res
        elif ddir and not has_disk_status and not has_disk_jh and db_res.char_job is not None:
            # Disk status.json was removed after startup; check if DB came from disk-import
            st_snap = db.get_snapshot(key.casefold(), "status")
            resolver = disk_res if (st_snap and st_snap.get("source") == "disk-import") else db_res
        else:
            resolver = db_res
        if what == "logs":
            arch = self._list_archive_files(key.casefold())
            return self.send_json(200, {
                "logs": [{"name": e["name"], "size": e["size"], "date": e["date"], "timestamps": e["timestamps"]} for e in entries],
                "charJob": resolver.char_job,
                "jobHistoryEntries": len(resolver.history),
                "folder": "%s-data/logs" % name,
                "maxBytes": int(self.cfg.get("maxLogBytes") or 0),
                "archive": {"count": arch["count"], "totalBytes": arch["totalBytes"]},
            })

        def one(qname, limit=200):
            v = qs.get(qname, [""])[0]
            return v if len(v) <= limit else None
        enc, fight = one("enc"), one("fight", 40)
        enc = enc or "all"
        frm, to = one("from", 10), one("to", 10)
        names = one("logs", 4000)
        if enc is None or fight is None or frm is None or to is None or names is None:
            return self.fail(400, "bad query")
        for d in (frm, to):
            if d and not re.match(r"^\d{4}-\d{2}-\d{2}$", d):
                return self.fail(400, "bad date")
        if enc != "all" and not re.match(r"^(area|bf|enemy):", enc):
            return self.fail(400, "bad encounter")
        want = [n for n in names.split(",") if n] if names else None
        if want is not None:
            if len(want) > 60 or any(not battle_stats.LOG_NAME_RE.match(n) for n in want):
                return self.fail(400, "bad log name")
        picked = [e for e in entries if (want is None or e["name"] in want)
                  and (not frm or (e["date"] or "") >= frm) and (not to or (e["date"] or "") <= to)]
        if len(picked) > 60:
            return self.fail(400, "too many logs selected")
        parsed = db.get_parsed_logs(key.casefold(), ref=store.ref, names=[e["name"] for e in picked], date_from=frm or None, date_to=to or None)
        for lg in parsed:
            resolver.assign(lg)
        if what == "timeline":
            enemy_q = one("enemy", 120)
            min_dur_raw = one("min_dur", 10)
            if enemy_q is None or min_dur_raw is None:
                return self.fail(400, "bad query")
            min_dur_val = 0
            if min_dur_raw:
                if not min_dur_raw.isdigit():
                    return self.fail(400, "bad min_dur")
                min_dur_val = int(min_dur_raw)
            sf_names = [e["name"] for e in picked]
            le_by_file = db.get_timeline_log_events(key.casefold(), source_files=sf_names)
            return self.send_json(200, battle_stats.build_timeline(
                parsed, name, store.ref, enemy=enemy_q or None, min_dur=min_dur_val,
                log_events_by_file=le_by_file, enc=enc,
            ))
        if what == "curve":
            return self.send_json(200, battle_stats.build_curve(parsed, name, store.ref, enc, fight))
        enemy_q = one("enemy", 120)
        if enemy_q is None:
            return self.fail(400, "bad query")
        return self.send_json(200, battle_stats.build_stats(parsed, name, store.ref, enc, enemy=enemy_q or None))

    def put_battle_log(self, rest):
        """PUT /api/battle-stats/<key>/logs/<name>.log: add a Windower Logger file. Never overwrites (a clash gets ' (2)')."""
        if self.headers.get("Transfer-Encoding"):
            return self.fail(411, "Content-Length required")
        parts = rest.split("/")
        if len(parts) != 3 or parts[1] != "logs":
            return self.fail(400, "bad path")
        key, _, fname = parts
        if not battle_stats.LOG_NAME_RE.match(fname) or ".." in fname or fname.upper().split(".")[0] in RESERVED:
            return self.fail(400, "bad filename")
        cl = self.headers.get("Content-Length")
        if cl is None or not cl.isdigit():
            return self.fail(411, "Content-Length required")
        length = int(cl)
        if length > int(self.cfg.get("maxLogBytes") or 0):
            return self.fail(413, "file too large")
        if length == 0:
            return self.fail(400, "empty file")
        if self.char_by_key(key) is None:
            return self.fail(404, "unknown character")
        ld, _ = self.battle_dir(key, create=True)
        if not ld:
            return self.fail(404, "unknown character")
        dest_probe = os.path.join(ld, fname)
        if os.path.isdir(dest_probe) or os.path.islink(dest_probe):
            return self.fail(409, "already exists")
        part = os.path.join(ld, fname + ".part")
        try:
            fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o644)
        except FileExistsError:
            return self.fail(409, "upload in progress")
        except OSError:
            return self.fail(500, "could not store file")
        ok = False
        try:
            remaining, first = length, True
            with os.fdopen(fd, "wb") as f:
                while remaining > 0:
                    chunk = self.rfile.read(min(65536, remaining))
                    if not chunk:
                        break
                    if first:
                        first = False
                        if b"\x00" in chunk[:65536]:
                            return self.fail(415, "not a text log file")
                    f.write(chunk)
                    remaining -= len(chunk)
            if remaining:
                return self.fail(400, "incomplete upload")
            existing_names = {e["name"].lower() for e in self.get_char_db().list_ingested_logs(key.casefold())}
            arch_dir_chk = os.path.join(ld, "archive")
            if os.path.isdir(arch_dir_chk):
                existing_names.update(n.lower() for n in os.listdir(arch_dir_chk))
            cand_fname = fname
            if cand_fname.lower() in existing_names:
                stem, ext = os.path.splitext(fname)
                n_idx = 2
                while ("%s (%d)%s" % (stem, n_idx, ext)).lower() in existing_names or os.path.exists(os.path.join(ld, "%s (%d)%s" % (stem, n_idx, ext))):
                    n_idx += 1
                cand_fname = "%s (%d)%s" % (stem, n_idx, ext)
            stored = self._finalize(part, ld, cand_fname)
            if stored is None:
                return self.fail(500, "could not store file")
            ok = True
            stored_path = os.path.join(ld, stored)
            with open(stored_path, "rb") as _fh:
                raw_bytes = _fh.read()
            has_ts = battle_stats.sniff_timestamps(stored_path)
            store = self.battle_store()
            db = self.get_char_db()
            char = self.char_by_key(key)
            cname = char.get("name") if isinstance(char, dict) and isinstance(char.get("name"), str) else key
            text = battle_stats.decode_log(raw_bytes)
            fdate = battle_stats.log_date_from_name(stored) or time.strftime("%Y-%m-%d", time.localtime())
            db.ingest_log_lines(key.casefold(), stored, text.splitlines(), ref=store.ref, log_date=fdate,
                                char_name=cname, rebuild=True, base_line_no=1, size_bytes=len(raw_bytes))
            archived = False
            if self.cfg.get("archiveImportedLogs", True):
                arch_dir = os.path.join(ld, "archive")
                os.makedirs(arch_dir, exist_ok=True)
                arch_dest = char_db._archive_dest_path(arch_dir, stored)
                os.replace(stored_path, arch_dest)
                archived = True
            return self.send_json(201, {"name": stored, "size": len(raw_bytes), "timestamps": has_ts, "archived": archived})
        finally:
            if not ok and os.path.exists(part):
                try:
                    os.remove(part)
                except OSError:
                    pass

    # -------------------------------------------------------- ingest + archive + character DB APIs
    def _parse_json_body(self, limit=None):
        max_b = int(limit or self.cfg.get("maxIngestBytes") or 8 * 1024 * 1024)
        if len(self._raw_body) > max_b:
            self.fail(413, "payload too large")
            return None
        try:
            doc = json.loads(self._raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self.fail(400, "invalid json")
            return None
        if not isinstance(doc, dict):
            self.fail(400, "json object required")
            return None
        return doc

    def post_ingest_snapshot(self):
        if not self.check_ingest():
            return
        doc = self._parse_json_body()
        if doc is None:
            return
        ckey = str(doc.get("character") or "").strip().lower()
        sec = str(doc.get("section") or "").strip()
        payload = doc.get("payload")
        if not char_db.valid_character_key(ckey):
            return self.fail(400, "bad character key")
        if not char_db.valid_section_name(sec):
            return self.fail(400, "bad section name")
        if not isinstance(payload, (dict, list)):
            return self.fail(400, "payload must be object or array")
        db = self.get_char_db()
        res = db.upsert_snapshot(
            ckey, sec, payload,
            captured_at=doc.get("capturedAt") if isinstance(doc.get("capturedAt"), str) else None,
            source=doc.get("source") if isinstance(doc.get("source"), str) else "http-ingest",
            char_name=doc.get("name") if isinstance(doc.get("name"), str) else None,
        )
        return self.send_json(200, {"ok": True, "character": ckey, "section": sec, "changed": res["changed"], "sha256": res["sha256"]})

    def post_ingest_log_batch(self):
        if not self.check_ingest():
            return
        doc = self._parse_json_body()
        if doc is None:
            return
        ckey = str(doc.get("character") or "").strip().lower()
        if not char_db.valid_character_key(ckey):
            return self.fail(400, "bad character key")
        lines = doc.get("lines")
        if not isinstance(lines, list) or len(lines) > 20000:
            return self.fail(400, "lines must be array (max 20000)")
        date_str = doc.get("date") if isinstance(doc.get("date"), str) and re.match(r"^\d{4}-\d{2}-\d{2}$", doc.get("date")) else time.strftime("%Y-%m-%d", time.localtime())
        cname = doc.get("name") if isinstance(doc.get("name"), str) and doc.get("name") else ckey
        fname = doc.get("file") if isinstance(doc.get("file"), str) and doc.get("file") else ("%s_%s.log" % (cname, date_str.replace("-", ".")))
        if not battle_stats.LOG_NAME_RE.match(fname) or ".." in fname:
            return self.fail(400, "bad log filename")
        store = self.battle_store()
        db = self.get_char_db()
        res = db.ingest_log_lines(
            ckey, fname, lines, ref=store.ref, log_date=date_str,
            char_name=cname, rebuild=bool(doc.get("rebuild", True)),
        )
        return self.send_json(200, {"ok": True, "character": ckey, "file": fname, **res})

    def post_ingest_import_logs(self):
        if self.headers.get("Origin"):
            if not self.check_write():
                return
        else:
            if not self.check_ingest():
                return
        doc = {}
        if self._raw_body:
            doc = self._parse_json_body()
            if doc is None:
                return
        store = self.battle_store()
        db = self.get_char_db()
        ckey = str(doc.get("character") or "").strip().lower() if isinstance(doc, dict) else ""
        if ckey:
            char = self.char_by_key(ckey)
            ddir = self.data_dir(char.get("dataDir")) if char else None
            if not ddir:
                return self.fail(404, "unknown character")
            res = db.import_character_dir(ckey, ddir, ref=store.ref, char_info=char, archive_logs=True)
            return self.send_json(200, {"ok": True, "characters": 1, **res})
        res = db.import_data_root(self.cfg["dataRoot"], ref=store.ref, archive_logs=True)
        return self.send_json(200, {"ok": True, **res})

    def _archive_dir_for(self, key):
        char = self.char_by_key(key)
        if not char:
            return None, None
        ddir = self.data_dir(char.get("dataDir"))
        if not ddir:
            return None, None
        ld = os.path.join(ddir, "logs")
        arch = os.path.join(ld, "archive")
        if not os.path.isdir(arch) or os.path.islink(arch) or os.path.islink(ld):
            return None, char
        real_arch = os.path.realpath(arch)
        real_ld = os.path.realpath(ld)
        if not within(ddir, real_ld) or not within(real_ld, real_arch) or real_arch == real_ld:
            return None, char
        return real_arch, char

    def _list_archive_files(self, ckey=None):
        chars = [self.char_by_key(ckey)] if ckey else self.characters()
        chars = [c for c in chars if isinstance(c, dict) and c.get("key")]
        files = []
        total_bytes = 0
        for c in chars:
            k = str(c["key"]).casefold()
            arch, _ = self._archive_dir_for(k)
            if not arch:
                continue
            for fn in sorted(os.listdir(arch)):
                if not battle_stats.LOG_NAME_RE.match(fn):
                    continue
                p = os.path.join(arch, fn)
                if os.path.islink(p) or not os.path.isfile(p):
                    continue
                rp = os.path.realpath(p)
                if not within(arch, rp) or os.path.dirname(rp) != arch:
                    continue
                try:
                    st = os.stat(rp)
                except OSError:
                    continue
                files.append({"character": k, "name": fn, "size": st.st_size, "mtime": int(st.st_mtime)})
                total_bytes += st.st_size
        return {"files": files, "count": len(files), "totalBytes": total_bytes}

    def get_logs_archive(self, qs):
        ckey = (qs.get("c") or [""])[0].strip().lower() or None
        if ckey and not char_db.valid_character_key(ckey):
            return self.fail(400, "bad character key")
        return self.send_json(200, self._list_archive_files(ckey), {"Cache-Control": "no-store"})

    def clear_logs_archive(self, qs):
        ckey = (qs.get("c") or [""])[0].strip().lower() or None
        if not ckey and self._raw_body:
            doc = self._parse_json_body()
            if doc is None:
                return
            ckey = str(doc.get("character") or "").strip().lower() or None
        if ckey and not char_db.valid_character_key(ckey):
            return self.fail(400, "bad character key")
        chars = [self.char_by_key(ckey)] if ckey else self.characters()
        chars = [c for c in chars if isinstance(c, dict) and c.get("key")]
        deleted = 0
        freed = 0
        for c in chars:
            k = str(c["key"]).casefold()
            arch, _ = self._archive_dir_for(k)
            if not arch:
                continue
            for fn in sorted(os.listdir(arch)):
                if not battle_stats.LOG_NAME_RE.match(fn):
                    continue
                p = os.path.join(arch, fn)
                if os.path.islink(p) or not os.path.isfile(p):
                    continue
                rp = os.path.realpath(p)
                if not within(arch, rp) or os.path.dirname(rp) != arch:
                    continue
                try:
                    sz = os.path.getsize(rp)
                    os.unlink(rp)
                    deleted += 1
                    freed += sz
                except OSError:
                    continue
        return self.send_json(200, {"ok": True, "deleted": deleted, "freedBytes": freed})

    def get_characters_api(self):
        """GET /api/characters: list all characters from per-character SQLite DBs, newest updated first."""
        db = self.get_char_db()
        chars = db.list_characters()
        updated_at = chars[0].get("updatedAt") if chars else None
        gen = None
        for c in chars:
            if isinstance(c.get("generator"), dict):
                gen = c["generator"]
                break
        return self.send_json(200, {
            "schemaVersion": "1.1",
            "source": "sqlite",
            "updatedAt": updated_at,
            "generator": gen or {"addon": "CharacterInfo", "version": "0.5.0"},
            "characters": chars,
        }, {"Cache-Control": "no-store"})

    def get_character_api(self, rest):
        """GET /api/character/<key>/sections or GET /api/character/<key>/<section> (strictly DB-backed)."""
        parts = rest.split("/")
        if len(parts) != 2:
            return self.fail(404, "not found")
        key, sec = parts[0].strip().lower(), parts[1].strip()
        if not char_db.valid_character_key(key):
            return self.fail(404, "not found")
        db = self.get_char_db()
        if sec == "sections":
            ch = db.character_summary(key) if hasattr(db, "character_summary") else db.get_character(key)
            files = db.list_section_entries(key) if hasattr(db, "list_section_entries") else []
            sections = db.list_snapshots(key)
            if not ch and not sections:
                return self.fail(404, "not found")
            return self.send_json(200, {
                "character": {"key": key, "name": (ch.get("name") if ch else key)},
                "updatedAt": (ch.get("updatedAt") if isinstance(ch, dict) else None),
                "source": "sqlite",
                "files": files,
                "sections": sections,
            }, {"Cache-Control": "no-store"})
        if not char_db.valid_section_name(sec):
            return self.fail(404, "not found")
        snap = db.get_snapshot(key, sec)
        if not snap:
            return self.fail(404, "not found")
        return self.send_json(200, snap["payload"], {"Cache-Control": "no-store"})

    # ------------------------------------------------------------ notes
    def notes_dir(self, key, create=False):
        char = self.char_by_key(key)
        if not char:
            return None
        ddir = self.data_dir(char.get("dataDir"))
        if not ddir:
            return None
        nd = os.path.join(ddir, "notes")
        if os.path.islink(nd):
            return None
        if not os.path.isdir(nd):
            if not create:
                return ""
            os.makedirs(nd, exist_ok=True)
        real = os.path.realpath(nd)
        if not within(ddir, real) or real == ddir:
            return None
        return real

    def list_notes(self, key):
        if "/" in key:
            return self.fail(404, "not found")
        nd = self.notes_dir(key)
        if nd is None:
            return self.fail(404, "unknown character")
        out = []
        if nd:
            self._collect_notes(nd, nd, "", out)
        out.sort(key=lambda x: x["path"].lower())
        return self.send_json(200, out)

    def _collect_notes(self, root, cur, rel, out):
        try:
            names = os.listdir(cur)
        except OSError:
            return
        for n in names:
            if clean_note_name(n) is None:
                continue
            p = os.path.join(cur, n)
            if os.path.islink(p):
                continue
            path = n if not rel else rel + "/" + n
            if os.path.isdir(p):
                real = os.path.realpath(p)
                if not within(root, real) or real == root:
                    continue
                out.append({"name": n, "path": path, "kind": "dir"})
                self._collect_notes(root, real, path, out)
            elif os.path.isfile(p):
                ext = os.path.splitext(n)[1].lower()
                if ext not in self.cfg["allowedNoteExtensions"]:
                    continue
                real = os.path.realpath(p)
                if not within(root, real):
                    continue
                st = os.stat(p)
                out.append({"name": n, "path": path, "kind": "file",
                            "size": st.st_size, "mtime": int(st.st_mtime), "type": ext[1:]})

    def _path_under_notes(self, nd, segs):
        """Join segs under nd. None if a symlink is in the way or the real path would escape."""
        cur = nd
        for i, seg in enumerate(segs):
            p = os.path.join(cur, seg)
            if os.path.islink(p):
                return None
            if os.path.exists(p):
                real = os.path.realpath(p)
                if not within(nd, real) or real == nd:
                    return None
                cur = real
            else:
                # remainder doesn't exist yet; keep joining without following anything
                cur = p
                if os.path.islink(cur) or (os.path.exists(cur) and not within(nd, os.path.realpath(cur))):
                    return None
        return cur

    def _ensure_dirs(self, nd, dir_segs):
        """Create each directory in dir_segs under nd. Return the real parent path, or None."""
        cur = nd
        for seg in dir_segs:
            nxt = os.path.join(cur, seg)
            if os.path.islink(nxt):
                return None
            if os.path.isfile(nxt):
                return None
            if not os.path.isdir(nxt):
                try:
                    os.mkdir(nxt)
                except FileExistsError:
                    if not os.path.isdir(nxt) or os.path.islink(nxt):
                        return None
                except OSError:
                    return None
            real = os.path.realpath(nxt)
            if not within(nd, real) or real == nd:
                return None
            cur = real
        return cur

    def get_note(self, raw_rest):
        if "/" not in raw_rest:
            return self.fail(404, "not found")
        key, raw_path = raw_rest.split("/", 1)
        segs = clean_note_path(urllib.parse.unquote(raw_path))
        if not segs:
            return self.fail(400, "bad filename")
        name = segs[-1]
        ext = os.path.splitext(name)[1].lower()
        if ext not in self.cfg["allowedNoteExtensions"]:
            return self.fail(404, "not found")
        nd = self.notes_dir(key)
        if not nd:
            return self.fail(404, "not found")
        p = self._path_under_notes(nd, segs)
        if not p or os.path.islink(p):
            return self.fail(404, "not found")
        real = os.path.realpath(p)
        if not within(nd, real) or not os.path.isfile(real):
            return self.fail(404, "not found")
        return self.send_file(real, NOTE_TYPES[ext], {
            "Cache-Control": "no-store",
            "Content-Disposition": "inline; filename*=UTF-8''" + urllib.parse.quote(name)})

    def put_note(self, rest, mkdir=False):
        if self.headers.get("Transfer-Encoding"):
            return self.fail(411, "Content-Length required")
        if "/" not in rest:
            return self.fail(400, "bad path")
        key, raw_path = rest.split("/", 1)
        segs = clean_note_path(urllib.parse.unquote(raw_path), as_dir=mkdir)
        if not segs:
            return self.fail(400, "bad filename")
        cl = self.headers.get("Content-Length")
        if cl is None or not cl.isdigit():
            return self.fail(411, "Content-Length required")
        length = int(cl)
        if self.char_by_key(key) is None:
            return self.fail(404, "unknown character")
        nd = self.notes_dir(key, create=True)
        if not nd:
            return self.fail(404, "unknown character")
        if mkdir:
            if length != 0:
                return self.fail(400, "empty body required")
            # drain nothing; length is 0
            dest = os.path.join(nd, *segs)
            if os.path.lexists(dest):
                return self.fail(409, "already exists")
            parent = self._ensure_dirs(nd, segs[:-1])
            if parent is None:
                return self.fail(409, "already exists")
            made = self._ensure_dirs(nd, segs)
            if made is None:
                return self.fail(409, "already exists")
            rel = "/".join(segs)
            return self.send_json(201, {"name": segs[-1], "path": rel, "kind": "dir"})
        name = segs[-1]
        ext = os.path.splitext(name)[1].lower()
        if ext not in self.cfg["allowedNoteExtensions"]:
            return self.fail(415, "file type not allowed")
        if length > self.cfg["maxUploadBytes"]:
            return self.fail(413, "file too large")
        parent = self._ensure_dirs(nd, segs[:-1])
        if parent is None:
            return self.fail(409, "already exists")
        dest_probe = os.path.join(parent, name)
        if os.path.isdir(dest_probe) or os.path.islink(dest_probe):
            return self.fail(409, "already exists")
        part = os.path.join(parent, name + ".part")
        try:
            fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o644)
        except FileExistsError:
            return self.fail(409, "upload in progress")
        except OSError:
            return self.fail(500, "could not store file")
        ok = False
        try:
            remaining, head = length, b""
            with os.fdopen(fd, "wb") as f:
                while remaining > 0:
                    chunk = self.rfile.read(min(65536, remaining))
                    if not chunk:
                        break
                    if len(head) < 16:
                        head += chunk[:16 - len(head)]
                    f.write(chunk)
                    remaining -= len(chunk)
            if remaining:
                return self.fail(400, "incomplete upload")
            if self.cfg["checkMagicBytes"] and ext in MAGIC:
                if not any(head.startswith(m) for m in MAGIC[ext]) or (ext == ".webp" and head[8:12] != b"WEBP"):
                    return self.fail(415, "file content does not match its extension")
            stored = self._finalize(part, parent, name)
            if stored is None:
                return self.fail(500, "could not store file")
            ok = True
            rel = "/".join(segs[:-1] + (stored,)) if segs[:-1] else stored
            return self.send_json(201, {"name": stored, "path": rel})
        finally:
            if not ok and os.path.exists(part):
                try:
                    os.remove(part)
                except OSError:
                    pass


    def _lexically_inside(self, nd, path):
        """True if the abspath of `path` is strictly inside notes dir `nd` (does not follow links)."""
        try:
            nd_abs = os.path.abspath(nd)
            p_abs = os.path.abspath(path)
            return os.path.commonpath([nd_abs, p_abs]) == nd_abs and p_abs != nd_abs
        except ValueError:
            return False

    def _count_delete(self, nd, path):
        """(files, folders) that would be removed, not following symlinks/reparse points."""
        if not self._lexically_inside(nd, path):
            return None
        if is_link_or_reparse(path):
            # unlink the link itself only: a dir junction counts as a folder, a file link as a file
            try:
                st = os.lstat(path)
            except OSError:
                return None
            if os.path.isdir(path) and not os.path.islink(path):
                return (0, 1)
            # islink: file or dir symlink
            return (0, 1) if os.path.isdir(path) else (1, 0)
        if os.path.isfile(path):
            real = os.path.realpath(path)
            if not within(nd, real) or real == nd:
                return None
            return (1, 0)
        if not os.path.isdir(path):
            return None
        real = os.path.realpath(path)
        if not within(nd, real) or real == nd:
            return None
        files = folders = 0
        try:
            names = os.listdir(path)
        except OSError:
            return None
        for n in names:
            child = os.path.join(path, n)
            sub = self._count_delete(nd, child)
            if sub is None:
                return None
            files += sub[0]
            folders += sub[1]
        return (files, folders + 1)

    def _remove_entry(self, nd, path):
        """Remove path. Links and reparse points are unlinked, never followed. Returns (files, folders)."""
        if not self._lexically_inside(nd, path):
            return None
        if is_link_or_reparse(path):
            try:
                st = os.lstat(path)
                is_dir_link = os.path.isdir(path)
                # rmdir removes a Windows junction; unlink removes a symlink (file or dir)
                if is_dir_link and not os.path.islink(path):
                    os.rmdir(path)
                else:
                    try:
                        os.unlink(path)
                    except IsADirectoryError:
                        os.rmdir(path)
            except OSError:
                return None
            return (0, 1) if is_dir_link else (1, 0)
        if os.path.isfile(path):
            real = os.path.realpath(path)
            if not within(nd, real) or real == nd:
                return None
            try:
                os.remove(path)
            except OSError:
                return None
            return (1, 0)
        if not os.path.isdir(path):
            return None
        real = os.path.realpath(path)
        if not within(nd, real) or real == nd:
            return None
        files = folders = 0
        try:
            names = os.listdir(path)
        except OSError:
            return None
        for n in names:
            sub = self._remove_entry(nd, os.path.join(path, n))
            if sub is None:
                return None
            files += sub[0]
            folders += sub[1]
        try:
            os.rmdir(path)
        except OSError:
            return None
        return (files, folders + 1)

    def delete_note(self, rest, expect=None):
        if not rest or "/" not in rest:
            return self.fail(400, "empty path")
        key, raw_path = rest.split("/", 1)
        raw_path = urllib.parse.unquote(raw_path)
        if not raw_path or raw_path.strip("/") == "":
            return self.fail(400, "empty path")
        segs = clean_note_path(raw_path, as_dir=True)
        if not segs:
            return self.fail(400, "bad filename")
        if self.char_by_key(key) is None:
            return self.fail(404, "unknown character")
        nd = self.notes_dir(key)
        if not nd:
            return self.fail(404, "not found")
        # Resolve parents without following a final link, so a link at the leaf can be unlinked.
        parent_segs, leaf = segs[:-1], segs[-1]
        parent = nd
        if parent_segs:
            parent = self._path_under_notes(nd, parent_segs)
            if not parent or is_link_or_reparse(parent):
                return self.fail(404, "not found")
            parent_real = os.path.realpath(parent)
            if not within(nd, parent_real) or parent_real == nd:
                return self.fail(404, "not found")
        target = os.path.join(parent, leaf)
        if not os.path.lexists(target):
            return self.fail(404, "not found")
        if not self._lexically_inside(nd, target):
            return self.fail(400, "empty path")
        # never delete the notes root, even if a path somehow resolved to it
        try:
            if os.path.abspath(target) == os.path.abspath(nd) or (
                not is_link_or_reparse(target) and os.path.realpath(target) == os.path.realpath(nd)
            ):
                return self.fail(400, "cannot delete notes root")
        except OSError:
            return self.fail(400, "cannot delete notes root")
        counts = self._count_delete(nd, target)
        if counts is None:
            return self.fail(404, "not found")
        files, folders = counts
        total = files + folders
        if expect is not None and expect != total:
            return self.send_json(409, {"error": "count mismatch", "expected": expect, "found": total})
        removed = self._remove_entry(nd, target)
        if removed is None:
            return self.fail(500, "could not delete")
        return self.send_json(200, {"ok": True, "path": "/".join(segs), "files": removed[0], "folders": removed[1]})

    def _script_has_trust_summon(self, real_entry):
        """Light content check (read-only, within the 64 KB cap): at least one trust-summon line."""
        try:
            if os.path.getsize(real_entry) > MAX_SCRIPT_BYTES:
                return False
            with open(real_entry, "r", encoding="utf-8", errors="replace") as f:
                text = f.read(MAX_SCRIPT_BYTES + 1)
        except OSError:
            return False
        return script_has_trust_summon(text)

    def _scan_scripts_dir(self, character=None):
        """List trust scripts. ignored_count = every scanned non-directory entry that is not listed:
        symlinks / entries resolving outside the folder, non-compliant names (incl. a non-job 2nd segment),
        files of another character (when `character` is given), and name-compliant files without any
        trust-summon line or larger than 64 KB. Sub-directories are not scanned and not counted."""
        raw = str(self.cfg.get("scriptsDir") or "").strip()
        if not raw:
            return {"scripts_dir": "", "exists": False, "files": [], "ignored_count": 0}
        if "\x00" in raw or not os.path.isdir(raw):
            return {"scripts_dir": raw, "exists": False, "files": [], "ignored_count": 0}
        real_dir = os.path.realpath(raw)
        files = []
        ignored = 0
        try:
            with os.scandir(real_dir) as it:
                for entry in it:
                    if entry.is_dir(follow_symlinks=False):
                        continue
                    try:
                        real_entry = os.path.realpath(entry.path)
                    except OSError:
                        ignored += 1
                        continue
                    if os.path.dirname(real_entry) != real_dir or not os.path.isfile(real_entry):
                        ignored += 1
                        continue
                    name = entry.name
                    if not SCRIPT_NAME_RE.match(name):
                        ignored += 1
                        continue
                    if character and name.split("-", 1)[0] != character:
                        ignored += 1
                        continue
                    if not self._script_has_trust_summon(real_entry):
                        ignored += 1
                        continue
                    stem = name[:-4]
                    parts = stem.split("-")
                    file_character = parts[0]
                    job = parts[1].upper()
                    rest = parts[2:]
                    index = 1
                    if len(rest) >= 2 and re.match(r"^[2-9]\d*$", rest[-1]):
                        index = int(rest.pop())
                    situation = "-".join(rest)
                    try:
                        size = os.path.getsize(real_entry)
                    except OSError:
                        size = 0
                    files.append({
                        "name": name,
                        "character": file_character,
                        "job": job,
                        "situation": situation,
                        "index": index,
                        "size": size,
                    })
        except OSError:
            return {"scripts_dir": real_dir, "exists": False, "files": [], "ignored_count": 0}
        files.sort(key=lambda x: x["name"])
        return {"scripts_dir": real_dir, "exists": True, "files": files, "ignored_count": ignored}

    def _persist_scripts_dir(self, value):
        self.cfg["scriptsDir"] = value
        cfg_path = self.cfg.get("_config_path")
        if not cfg_path:
            return
        target = cfg_path
        if os.path.basename(target) == "config.default.json":
            target = os.path.join(os.path.dirname(target), "config.json")
        doc = {}
        read_src = target if os.path.isfile(target) else cfg_path
        try:
            with open(read_src, encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict):
                    doc = loaded
        except (OSError, ValueError):
            doc = {}
        doc["scriptsDir"] = value
        tmp = target + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(doc, f, indent=2)
            f.write("\n")
        os.replace(tmp, target)
        self.cfg["_config_path"] = target

    def get_scripts_config(self, qs=None):
        """GET /api/scripts/config[?character=<key>]: saved scripts_dir + current listing."""
        character, err = parse_scripts_character(qs)
        if err:
            return self.fail(400, err)
        return self.send_json(200, self._scan_scripts_dir(character))

    def get_scripts_list(self, qs=None):
        """GET /api/scripts/list[?character=<key>]: list strictly compliant Windower trust scripts in scripts_dir.
        With ?character=, only <character>-<job>-<situation>[-n].txt files of that character (any of the 22 jobs)."""
        character, err = parse_scripts_character(qs)
        if err:
            return self.fail(400, err)
        return self.send_json(200, self._scan_scripts_dir(character))

    def put_scripts_config(self):
        """PUT/POST /api/scripts/config[?character=<key>]: validate and persist scripts_dir (local-only, never creates dirs)."""
        character, err = parse_scripts_character(
            urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query, keep_blank_values=True))
        if err:
            return self.fail(400, err)
        if self.client_host not in ("127.0.0.1", "::1", "localhost", None, "testclient"):
            return self.fail(403, "loopback only")
        try:
            doc = json.loads(self._raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self.fail(400, "invalid json")
        if not isinstance(doc, dict) or "scripts_dir" not in doc:
            return self.fail(400, "missing scripts_dir")
        raw = doc.get("scripts_dir")
        if not isinstance(raw, str) or "\x00" in raw:
            return self.fail(400, "invalid scripts_dir")
        raw = raw.strip()
        if not raw:
            try:
                self._persist_scripts_dir("")
            except OSError:
                return self.fail(500, "could not save config")
            return self.send_json(200, self._scan_scripts_dir(character))
        if not os.path.exists(raw):
            return self.fail(400, "directory does not exist")
        if not os.path.isdir(raw):
            return self.fail(400, "path is not a directory")
        real_dir = os.path.realpath(raw)
        try:
            self._persist_scripts_dir(real_dir)
        except OSError:
            return self.fail(500, "could not save config")
        return self.send_json(200, self._scan_scripts_dir(character))

    def get_scripts_file(self, qs):
        """GET /api/scripts/file?name=<filename>: read one validated Windower trust script."""
        raw_dir = str(self.cfg.get("scriptsDir") or "").strip()
        if not raw_dir or "\x00" in raw_dir or not os.path.isdir(raw_dir):
            return self.fail(400, "scripts directory not configured")
        name = (qs.get("name") or [""])[0]
        if not isinstance(name, str) or not name:
            return self.fail(400, "missing script name")
        if "/" in name or "\\" in name or ".." in name or "\x00" in name or not SCRIPT_NAME_RE.match(name):
            return self.fail(400, "invalid script filename")
        character, err = parse_scripts_character(qs)
        if err:
            return self.fail(400, err)
        if character and name.split("-", 1)[0] != character:
            return self.fail(400, "script belongs to another character")
        real_dir = os.path.realpath(raw_dir)
        candidate = os.path.join(real_dir, name)
        real_file = os.path.realpath(candidate)
        if os.path.dirname(real_file) != real_dir:
            return self.fail(403, "path escapes scripts directory")
        if not os.path.isfile(real_file):
            return self.fail(404, "script not found")
        try:
            size = os.path.getsize(real_file)
        except OSError:
            return self.fail(404, "script not found")
        if size > MAX_SCRIPT_BYTES:
            return self.fail(413, "script file too large")
        try:
            with open(real_file, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            return self.fail(500, "could not read script")
        if not script_has_trust_summon(text):
            return self.fail(400, "not a trust script")
        return self.send_json(200, {"name": name, "text": text, "size": size})

    def post_scripts_save(self):
        """POST /api/scripts/save: export a validated 5-trust lineup as a Windower script to scriptsDir (atomic, 409 on exists)."""
        if self.client_host not in ("127.0.0.1", "::1", "localhost", None, "testclient"):
            return self.fail(403, "loopback only")
        raw_dir = str(self.cfg.get("scriptsDir") or "").strip()
        if not raw_dir or "\x00" in raw_dir or not os.path.isdir(raw_dir):
            return self.fail(400, "scripts directory not configured")
        try:
            doc = json.loads(self._raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self.fail(400, "invalid json")
        if not isinstance(doc, dict):
            return self.fail(400, "invalid payload")

        char_slug = str(doc.get("character") or "").strip().lower()
        if not LINEUP_CHAR_RE.match(char_slug):
            return self.fail(400, "invalid character")
        job = str(doc.get("job") or "").strip().lower()
        if job not in FFXI_JOB_CODE_SET:
            return self.fail(400, "invalid job code")
        slug = normalize_lineup_slug(doc.get("slug"), char_slug, job)
        if not LINEUP_SLUG_RE.match(slug) or ".." in slug:
            return self.fail(400, "invalid lineup slug")
        raw_trusts = doc.get("trusts")
        if not isinstance(raw_trusts, list) or len(raw_trusts) != 5:
            return self.fail(400, "exactly 5 trusts required")
        trusts = []
        seen = set()
        for t in raw_trusts:
            clean = validate_trust_name(t)
            if not clean:
                return self.fail(400, "invalid trust name")
            low = clean.lower()
            if low in seen:
                return self.fail(400, "duplicate trust in lineup")
            seen.add(low)
            trusts.append(clean)

        overwrite = bool(doc.get("overwrite", False))
        filename = f"{char_slug}-{job}-{slug}.txt"
        if "/" in filename or "\\" in filename or ".." in filename or not SCRIPT_NAME_RE.match(filename):
            return self.fail(400, "invalid script filename")

        real_dir = os.path.realpath(raw_dir)
        dest = os.path.join(real_dir, filename)
        if os.path.islink(dest) or os.path.isdir(dest):
            return self.fail(400, "refusing to overwrite non-regular file")
        real_dest = os.path.realpath(dest)
        if os.path.dirname(real_dest) != real_dir:
            return self.fail(403, "path escapes scripts directory")

        if os.path.lexists(dest) and not overwrite:
            return self.send_json(409, {"error": "file already exists", "exists": True, "name": filename})

        content = format_windower_script(trusts)
        data = content.encode("utf-8")
        tmp_path = None
        try:
            fd, tmp_path = tempfile.mkstemp(prefix=".tmp_script_", suffix=".part", dir=real_dir)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, dest)
            tmp_path = None
        except OSError as exc:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            detail = exc.strerror or str(exc) or "write error"
            return self.fail(500, f"could not write script file ({detail})")

        return self.send_json(200, {"ok": True, "name": filename, "path": dest, "bytes": len(data)})

    def _validate_custom_lineup_payload(self, doc):
        if not isinstance(doc, dict):
            return None, "invalid payload"
        name = str(doc.get("name") or "").strip()
        if not name or len(name) > 80 or any(c in name for c in ("\r", "\n", "\x00")):
            return None, "invalid lineup name"
        job = str(doc.get("job") or "").strip().lower()
        if job not in FFXI_JOB_CODE_SET:
            return None, "invalid job code"
        slug = str(doc.get("slug") or "").strip().lower()
        if not LINEUP_SLUG_RE.match(slug) or ".." in slug:
            return None, "invalid lineup slug"
        your_role = str(doc.get("your_role") or "").strip()
        if your_role not in CUSTOM_LINEUP_ROLE_SET:
            return None, "invalid your_role"
        raw_trusts = doc.get("trusts")
        if not isinstance(raw_trusts, list) or len(raw_trusts) != 5:
            return None, "exactly 5 trusts required"
        trusts = []
        seen = set()
        for t in raw_trusts:
            clean = validate_trust_name(t)
            if not clean:
                return None, "invalid trust name"
            low = clean.lower()
            if low in seen:
                return None, "duplicate trust in lineup"
            seen.add(low)
            trusts.append(clean)
        notes = str(doc.get("notes") or "").strip()
        if len(notes) > 500 or "\x00" in notes:
            return None, "invalid notes"
        return {
            "name": name,
            "job": job,
            "slug": slug,
            "your_role": your_role,
            "trusts": trusts,
            "notes": notes,
        }, None

    def get_custom_lineups(self, rest):
        """GET /api/custom-lineups/<key>: list saved custom lineups for a character."""
        key = rest.strip("/")
        if not key or "/" in key or not char_db.valid_character_key(key.casefold()):
            return self.fail(400, "invalid character key")
        if self.char_by_key(key) is None:
            return self.fail(404, "unknown character")
        lineups = self.get_char_db().list_custom_lineups(key.casefold())
        return self.send_json(200, {"character": key.casefold(), "lineups": lineups})

    def post_custom_lineup(self, rest):
        """POST /api/custom-lineups/<key>: save a new custom lineup in SQLite."""
        key = rest.strip("/")
        if not key or "/" in key or not char_db.valid_character_key(key.casefold()):
            return self.fail(400, "invalid character key")
        if self.char_by_key(key) is None:
            return self.fail(404, "unknown character")
        try:
            doc = json.loads(self._raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self.fail(400, "invalid json")
        data, err = self._validate_custom_lineup_payload(doc)
        if err:
            return self.fail(400, err)
        try:
            created = self.get_char_db().create_custom_lineup(
                key.casefold(),
                data["name"], data["job"], data["slug"],
                data["your_role"], data["trusts"], notes=data["notes"],
            )
        except LookupError:
            return self.fail(404, "unknown character")
        except ValueError as exc:
            return self.fail(409, str(exc))
        return self.send_json(201, {"ok": True, "lineup": created})

    def put_custom_lineup(self, rest):
        """PUT /api/custom-lineups/<key>/<id>: update an existing saved custom lineup."""
        parts = [p for p in rest.strip("/").split("/") if p]
        if len(parts) != 2 or not parts[1].isdigit():
            return self.fail(400, "bad path")
        key, raw_id = parts
        if not char_db.valid_character_key(key.casefold()):
            return self.fail(400, "invalid character key")
        if self.char_by_key(key) is None:
            return self.fail(404, "unknown character")
        try:
            doc = json.loads(self._raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self.fail(400, "invalid json")
        data, err = self._validate_custom_lineup_payload(doc)
        if err:
            return self.fail(400, err)
        try:
            updated = self.get_char_db().update_custom_lineup(
                key.casefold(), int(raw_id),
                data["name"], data["job"], data["slug"],
                data["your_role"], data["trusts"], notes=data["notes"],
            )
        except ValueError as exc:
            return self.fail(409, str(exc))
        if not updated:
            return self.fail(404, "lineup not found")
        return self.send_json(200, {"ok": True, "lineup": updated})

    def delete_custom_lineup(self, rest):
        """DELETE /api/custom-lineups/<key>/<id>: remove a saved custom lineup."""
        parts = [p for p in rest.strip("/").split("/") if p]
        if len(parts) != 2 or not parts[1].isdigit():
            return self.fail(400, "bad path")
        key, raw_id = parts
        if not char_db.valid_character_key(key.casefold()):
            return self.fail(400, "invalid character key")
        if self.char_by_key(key) is None:
            return self.fail(404, "unknown character")
        deleted = self.get_char_db().delete_custom_lineup(key.casefold(), int(raw_id))
        if not deleted:
            return self.fail(404, "lineup not found")
        return self.send_json(200, {"ok": True, "deleted": True})

    def put_weights(self):
        """PUT /ref/lineups/weights.json: validate, then replace the file in place (atomic rename, no backup)."""
        if self.headers.get("Transfer-Encoding"):
            return self.fail(411, "Content-Length required")
        cl = self.headers.get("Content-Length")
        if cl is None or not cl.isdigit():
            return self.fail(411, "Content-Length required")
        length = int(cl)
        if length > MAX_WEIGHTS_BYTES:
            return self.fail(413, "file too large")
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype not in ("application/json", "text/plain", ""):
            return self.fail(415, "file type not allowed")
        root = os.path.realpath(os.path.join(self.cfg["webRoot"], "ref", "lineups"))
        default = os.path.join(root, "scoring_weights.json")
        info = os.path.join(os.path.realpath(self.cfg["webRoot"]), "ref", "lineup-weight-info.json")
        target = os.path.join(root, "weights.json")
        if not os.path.isdir(root) or not os.path.isfile(default):
            return self.fail(404, "not found")
        body = self.rfile.read(length)
        if len(body) != length:
            return self.fail(400, "incomplete upload")
        try:
            doc = json.loads(body.decode("utf-8"))
        except ValueError:
            return self.fail(400, "not valid JSON")
        try:
            with open(default, encoding="utf-8") as f:
                defaults = json.load(f)["weights"]
            limits = None
            if os.path.isfile(info):
                with open(info, encoding="utf-8") as f:
                    limits = json.load(f).get("weights")
        except (ValueError, KeyError, OSError):
            return self.fail(500, "lineup defaults unreadable")
        err = validate_weights(doc, defaults, limits)
        if err:
            return self.fail(422, err)
        tmp = target + ".part"
        try:
            with open(tmp, "wb") as f:
                f.write((json.dumps(doc, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
            os.replace(tmp, target)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass
            return self.fail(500, "could not store file")
        return self.send_json(200, {"ok": True})

    @staticmethod
    def _finalize(part, nd, name):
        stem, ext = os.path.splitext(name)
        for n in range(1, 1000):
            cand = name if n == 1 else f"{stem} ({n}){ext}"
            if len(cand) > MAX_NAME:
                return None
            dest = os.path.join(nd, cand)
            if not within(nd, os.path.realpath(dest)):
                return None
            try:
                os.link(part, dest)  # fails if dest exists: never overwrite
                os.remove(part)
                return cand
            except FileExistsError:
                continue
            except (OSError, NotImplementedError, AttributeError):
                if os.path.lexists(dest):
                    continue
                try:
                    # no hard links (e.g. FAT/exFAT): Windows rename refuses to overwrite;
                    # on POSIX the lexists() check above guards (single local user)
                    os.rename(part, dest)
                    return cand
                except FileExistsError:
                    continue
                except OSError:
                    return None
        return None


    # ------------------------------------------------------------ hotbars (v1.6.0)
    def _hotbars_cfg_info(self):
        cfg_view = dict(self.cfg)
        cfg_view.setdefault("appDir", APP_DIR)
        info = hotbars.detect_hotbars_dir(cfg_view)
        scripts_info = hotbars.list_all_scripts(self.cfg.get("scriptsDir") or "")
        return {
            "hotbarsDir": info["dir"],
            "configured": info["configured"],
            "detected": info["detected"],
            "exists": info["exists"],
            "valid": info["valid"],
            "source": info["source"],
            "scriptsDir": scripts_info["scripts_dir"],
            "scriptsExists": scripts_info["exists"],
        }

    def _persist_hotbars_dir(self, value):
        self.cfg["hotbarsDir"] = value
        cfg_path = self.cfg.get("_config_path")
        if not cfg_path:
            return
        target = cfg_path
        if os.path.basename(target) == "config.default.json":
            target = os.path.join(os.path.dirname(target), "config.json")
        doc = {}
        read_src = target if os.path.isfile(target) else cfg_path
        try:
            with open(read_src, encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict):
                    doc = loaded
        except (OSError, ValueError):
            doc = {}
        doc["hotbarsDir"] = value
        tmp = target + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(doc, f, indent=2)
            f.write("\n")
        os.replace(tmp, target)
        self.cfg["_config_path"] = target

    def _resolve_char_name(self, qs_or_val):
        raw = qs_or_val
        if isinstance(qs_or_val, dict):
            raw = (qs_or_val.get("character") or [""])[0]
        key = str(raw or "").strip()
        if not key:
            return None
        c = self.char_by_key(key)
        if c and c.get("name"):
            return str(c["name"])
        return key if hotbars.CHAR_NAME_RE.match(key) else None

    def get_hotbars_config(self):
        return self.send_json(200, self._hotbars_cfg_info(), {"Cache-Control": "no-store"})

    def put_hotbars_config(self):
        if self.client_host not in ("127.0.0.1", "::1", "localhost", None, "testclient"):
            return self.fail(403, "loopback only")
        try:
            doc = json.loads(self._raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self.fail(400, "invalid json")
        if not isinstance(doc, dict) or "hotbars_dir" not in doc:
            return self.fail(400, "missing hotbars_dir")
        raw = doc.get("hotbars_dir")
        if not isinstance(raw, str) or "\x00" in raw:
            return self.fail(400, "invalid hotbars_dir")
        raw = raw.strip()
        if not raw:
            try:
                self._persist_hotbars_dir("")
            except OSError:
                return self.fail(500, "could not save config")
            return self.send_json(200, self._hotbars_cfg_info(), {"Cache-Control": "no-store"})
        if not os.path.exists(raw):
            return self.fail(400, "directory does not exist")
        if not os.path.isdir(raw):
            return self.fail(400, "path is not a directory")
        real_dir = os.path.realpath(raw)
        try:
            self._persist_hotbars_dir(real_dir)
        except OSError:
            return self.fail(500, "could not save config")
        return self.send_json(200, self._hotbars_cfg_info(), {"Cache-Control": "no-store"})


    def _detect_equipped_weapon(self, char_key):
        """Mirror XIVHotbar2 weapon detection (main slot, or range with main fallback for RNG) from captured equipment + ref.db."""
        try:
            raw_key = str(char_key or "").strip()
            if not raw_key:
                return None
            c = self.char_by_key(raw_key)
            key_low = str((c.get("key") if isinstance(c, dict) and c.get("key") else raw_key)).strip().lower()
            db = self.get_char_db()
            st_doc = db.get_snapshot_payload(key_low, "status") if hasattr(db, "get_snapshot_payload") else None
            eq_doc = db.get_snapshot_payload(key_low, "equipment") if hasattr(db, "get_snapshot_payload") else None
            if not isinstance(st_doc, dict) or not isinstance(eq_doc, dict):
                return None
            main_job = str((st_doc.get("mainJob") or {}).get("abbr") or "").strip().upper()
            slots = eq_doc.get("slots") or []
            by_slot = {str(s.get("slot") or "").lower(): s.get("item") for s in slots if isinstance(s, dict)}
            item = by_slot.get("range") if (main_job == "RNG" and by_slot.get("range")) else by_slot.get("main")
            if not isinstance(item, dict) or not item.get("id"):
                return None
            item_id = int(item["id"])
            item_name = str(item.get("name") or "")
            ref_path = self.cfg.get("refDb") or os.path.join(self.cfg["webRoot"], "ref", "ref.db")
            skill_id = None
            if ref_path and os.path.isfile(ref_path):
                con = refdb.connect(ref_path)
                try:
                    row = con.execute("SELECT skill FROM items WHERE id = ?", (item_id,)).fetchone()
                    if row and row[0] is not None:
                        skill_id = int(row[0])
                finally:
                    con.close()
            weapon = hotbars.WEAPON_SECTION_BY_SKILL_ID.get(skill_id) if skill_id is not None else None
            if not weapon:
                return None
            return {"job": main_job, "weapon": weapon, "itemId": item_id, "itemName": item_name, "skillId": skill_id}
        except Exception:
            return None

    def get_hotbars_data(self, qs):
        cfg_info = self._hotbars_cfg_info()
        scripts_info = hotbars.list_all_scripts(self.cfg.get("scriptsDir") or "")
        if not cfg_info["valid"]:
            return self.send_json(200, {
                "config": cfg_info,
                "settings": None,
                "characterDirExists": False,
                "characterDir": "",
                "files": {},
                "customIcons": [],
                "scripts": scripts_info["files"],
                "sync": None,
            }, {"Cache-Control": "no-store"})
        char_name = self._resolve_char_name(qs)
        if not char_name:
            return self.fail(400, "missing or invalid character")
        hdir = cfg_info["hotbarsDir"]
        settings = hotbars.read_settings(hdir)
        cfiles = hotbars.list_character_files(hdir, char_name)
        icons = hotbars.list_custom_icons(hdir)
        icon_folders = hotbars.list_custom_icon_folders(hdir)
        sync = hotbars.compute_sync_state(hdir, char_name)
        return self.send_json(200, {
            "config": cfg_info,
            "character": char_name,
            "settings": settings,
            "characterDirExists": cfiles["exists"],
            "characterDir": cfiles["dir"],
            "files": cfiles["files"],
            "customIcons": icons,
            "customIconFolders": icon_folders,
            "scripts": scripts_info["files"],
            "sync": sync,
            "equippedWeapon": self._detect_equipped_weapon((qs.get("character") or [char_name])[0]),
        }, {"Cache-Control": "no-store"})

    def get_hotbars_state(self, qs):
        cfg_info = self._hotbars_cfg_info()
        if not cfg_info["valid"]:
            return self.send_json(200, {"valid": False, "characterDirExists": False, "fingerprint": ""}, {"Cache-Control": "no-store"})
        char_name = self._resolve_char_name(qs)
        if not char_name:
            return self.fail(400, "missing or invalid character")
        hdir = cfg_info["hotbarsDir"]
        char_dir, _ = hotbars.resolve_character_dir(hdir, char_name)
        sync = hotbars.compute_sync_state(hdir, char_name)
        return self.send_json(200, {
            "valid": True,
            "characterDirExists": bool(char_dir),
            **sync,
        }, {"Cache-Control": "no-store"})

    def get_hotbars_icon(self, qs):
        cfg_info = self._hotbars_cfg_info()
        if not cfg_info["valid"]:
            return self.fail(404, "hotbars not configured")
        rel = (qs.get("path") or [""])[0]
        real = hotbars.resolve_icon_path(cfg_info["hotbarsDir"], rel)
        if not real:
            return self.fail(404, "icon not found")
        return self.send_file(real, "image/png", {"Cache-Control": "private, max-age=60"})

    def post_hotbars_preview(self):
        if self.client_host not in ("127.0.0.1", "::1", "localhost", None, "testclient"):
            return self.fail(403, "loopback only")
        cfg_info = self._hotbars_cfg_info()
        if not cfg_info["valid"]:
            return self.fail(400, "XIVHotbar2 folder not configured")
        try:
            doc = json.loads(self._raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self.fail(400, "invalid json")
        if not isinstance(doc, dict):
            return self.fail(400, "invalid payload")
        char_name = self._resolve_char_name(doc.get("character"))
        if not char_name:
            return self.fail(400, "invalid character")
        filename = doc.get("filename")
        sections = doc.get("sections")
        if not isinstance(sections, list):
            return self.fail(400, "invalid sections")
        expected_sha = doc.get("expectedSha256")
        overwrite = "baseSha256" in doc
        base_sha = doc.get("baseSha256")
        if overwrite and base_sha is not None and not isinstance(base_sha, str):
            return self.fail(400, "invalid baseSha256")
        try:
            res = hotbars.preview_hotbar_save(cfg_info["hotbarsDir"], char_name, filename, sections, expected_sha256=expected_sha, base_sha256=base_sha, overwrite=overwrite)
        except FileNotFoundError as e:
            return self.fail(404, str(e))
        except hotbars.BaseTextUnavailable as e:
            return self.fail(400, str(e))
        except RuntimeError as e:
            msg = str(e)
            if msg.startswith("conflict:"):
                return self.send_json(409, {
                    "error": "file_changed",
                    "message": "File changed on disk before preview",
                    "currentSha256": msg.split(":", 1)[1],
                }, {"Cache-Control": "no-store"})
            return self.fail(500, msg)
        except (ValueError, PermissionError) as e:
            return self.fail(400, str(e))
        return self.send_json(200, res, {"Cache-Control": "no-store"})

    def post_hotbars_save(self):
        if self.client_host not in ("127.0.0.1", "::1", "localhost", None, "testclient"):
            return self.fail(403, "loopback only")
        cfg_info = self._hotbars_cfg_info()
        if not cfg_info["valid"]:
            return self.fail(400, "XIVHotbar2 folder not configured")
        try:
            doc = json.loads(self._raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self.fail(400, "invalid json")
        if not isinstance(doc, dict):
            return self.fail(400, "invalid payload")
        char_name = self._resolve_char_name(doc.get("character"))
        if not char_name:
            return self.fail(400, "invalid character")
        filename = doc.get("filename")
        expected_sha = doc.get("expectedSha256", "")
        sections = doc.get("sections")
        if not isinstance(sections, list):
            return self.fail(400, "invalid sections")
        overwrite = "baseSha256" in doc
        base_sha = doc.get("baseSha256")
        if overwrite and base_sha is not None and not isinstance(base_sha, str):
            return self.fail(400, "invalid baseSha256")
        try:
            res = hotbars.save_hotbar_file(cfg_info["hotbarsDir"], char_name, filename, expected_sha, sections, base_sha256=base_sha, overwrite=overwrite)
        except FileNotFoundError as e:
            return self.fail(404, str(e))
        except hotbars.BaseTextUnavailable as e:
            return self.fail(400, str(e))
        except RuntimeError as e:
            msg = str(e)
            if msg.startswith("conflict:"):
                return self.send_json(409, {
                    "error": "file_changed",
                    "message": "File changed on disk since you loaded it",
                    "currentSha256": msg.split(":", 1)[1],
                }, {"Cache-Control": "no-store"})
            return self.fail(500, msg)
        except (ValueError, PermissionError) as e:
            return self.fail(400, str(e))
        except OSError as e:
            return self.fail(500, f"could not save file: {e}")
        return self.send_json(200, res, {"Cache-Control": "no-store"})

    def post_hotbars_create_character(self):
        if self.client_host not in ("127.0.0.1", "::1", "localhost", None, "testclient"):
            return self.fail(403, "loopback only")
        cfg_info = self._hotbars_cfg_info()
        if not cfg_info["valid"]:
            return self.fail(400, "XIVHotbar2 folder not configured")
        try:
            doc = json.loads(self._raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self.fail(400, "invalid json")
        if not isinstance(doc, dict):
            return self.fail(400, "invalid payload")
        char_name = self._resolve_char_name(doc.get("character"))
        if not char_name:
            return self.fail(400, "invalid character")
        main_job = str(doc.get("mainJob") or "WAR")
        try:
            res = hotbars.create_character_folder(cfg_info["hotbarsDir"], char_name, main_job)
        except (ValueError, PermissionError) as e:
            return self.fail(400, str(e))
        except OSError as e:
            return self.fail(500, str(e))
        return self.send_json(200, res, {"Cache-Control": "no-store"})

    def post_hotbars_create_job(self):
        if self.client_host not in ("127.0.0.1", "::1", "localhost", None, "testclient"):
            return self.fail(403, "loopback only")
        cfg_info = self._hotbars_cfg_info()
        if not cfg_info["valid"]:
            return self.fail(400, "XIVHotbar2 folder not configured")
        try:
            doc = json.loads(self._raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self.fail(400, "invalid json")
        if not isinstance(doc, dict):
            return self.fail(400, "invalid payload")
        char_name = self._resolve_char_name(doc.get("character"))
        if not char_name:
            return self.fail(400, "invalid character")
        job_code = str(doc.get("job") or "")
        try:
            res = hotbars.create_job_file(cfg_info["hotbarsDir"], char_name, job_code)
        except FileExistsError as e:
            return self.fail(409, str(e))
        except FileNotFoundError as e:
            return self.fail(404, str(e))
        except (ValueError, PermissionError) as e:
            return self.fail(400, str(e))
        except OSError as e:
            return self.fail(500, str(e))
        return self.send_json(200, res, {"Cache-Control": "no-store"})

    def post_hotbars_icon_upload(self):
        if self.client_host not in ("127.0.0.1", "::1", "localhost", None, "testclient"):
            return self.fail(403, "loopback only")
        cfg_info = self._hotbars_cfg_info()
        if not cfg_info["valid"]:
            return self.fail(400, "XIVHotbar2 folder not configured")
        try:
            doc = json.loads(self._raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self.fail(400, "invalid json")
        if not isinstance(doc, dict):
            return self.fail(400, "invalid payload")
        name = doc.get("name")
        png_b64 = doc.get("pngBase64")
        try:
            res = hotbars.save_custom_icon(cfg_info["hotbarsDir"], name, png_b64, doc.get("category"))
        except FileExistsError as e:
            return self.fail(409, str(e))
        except (ValueError, PermissionError) as e:
            return self.fail(400, str(e))
        except OSError as e:
            return self.fail(500, str(e))
        return self.send_json(200, res, {"Cache-Control": "no-store"})


def _port_taken(host, port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.settimeout(0.3)
        return s.connect_ex((host, int(port))) == 0
    finally:
        s.close()


async def _asgi_app(scope, receive, send):
    app = scope.get("app")
    if scope["type"] != "http":
        # uvicorn lifespan
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        return
    assert app is not None
    cfg = app.state.cfg
    port = app.state.port
    method = scope["method"]
    raw_path = scope.get("path") or "/"
    qs = scope.get("query_string") or b""
    path = raw_path + (("?" + qs.decode("latin1")) if qs else "")
    # Collect headers: last-wins, preserve Host as sent
    headers = {}
    for k, v in scope.get("headers") or []:
        headers[k.decode("latin1")] = v.decode("latin1")
    # Headers object that is case-insensitive like BaseHTTPRequestHandler
    class H(dict):
        def get(self, key, default=None):
            want = key.lower()
            for k, v in self.items():
                if k.lower() == want:
                    return v
            return default
    hdrs = H(headers)
    # The old stdlib server inspected Content-Length / Transfer-Encoding
    # before reading the body. Do the same so a declared 1 GB upload is
    # refused with 413 instead of hanging, and chunked PUTs get 411.
    if method == "POST":
        cl = hdrs.get("Content-Length")
        if cl is not None and str(cl).isdigit():
            limit = int(cfg.get("maxIngestBytes") or 8 * 1024 * 1024)
            if int(cl) > limit:
                early = Handler(cfg, port, method, path, hdrs, b"")
                early.fail(413, "payload too large")
                log_console_request(method, raw_path, early._result.status_code)
                await early._result(scope, receive, send)
                return
    if method == "PUT":
        if hdrs.get("Transfer-Encoding"):
            early = Handler(cfg, port, method, path, hdrs, b"")
            early.fail(411, "Content-Length required")
            log_console_request(method, raw_path, early._result.status_code)
            await early._result(scope, receive, send)
            return
        cl = hdrs.get("Content-Length")
        if cl is not None and str(cl).isdigit():
            if raw_path == WEIGHTS_PATH:
                limit = MAX_WEIGHTS_BYTES
            elif raw_path == "/api/scripts/config":
                limit = 16 * 1024
            elif raw_path.startswith("/api/custom-lineups/"):
                limit = 64 * 1024
            elif raw_path.startswith("/api/battle-stats/"):
                limit = int(cfg.get("maxLogBytes") or 32 * 1024 * 1024)
            else:
                limit = int(cfg.get("maxUploadBytes") or 25 * 1024 * 1024)
            if int(cl) > limit:
                early = Handler(cfg, port, method, path, hdrs, b"")
                early.fail(413, "file too large")
                log_console_request(method, raw_path, early._result.status_code)
                await early._result(scope, receive, send)
                return
    body = b""
    while True:
        event = await receive()
        body += event.get("body") or b""
        if not event.get("more_body"):
            break
    client = scope.get("client")
    client_host = client[0] if isinstance(client, (list, tuple)) and client else "127.0.0.1"
    h = Handler(cfg, port, method, path, hdrs, body, client_host=client_host)
    try:
        if method == "HEAD":
            h.do_HEAD()
        elif method == "GET":
            h.do_GET()
        elif method == "PUT":
            h.do_PUT()
        elif method == "DELETE":
            h.do_DELETE()
        elif method == "POST":
            h.do_POST()
        elif method in ("PATCH", "OPTIONS", "TRACE", "CONNECT"):
            h._not_allowed()
        else:
            h._not_allowed()
    except Exception as exc:
        h._error_tb = redact_traceback(traceback.format_exc())
        h.send_json(500, {"error": "internal error"})
        # exception type is recorded in the file log; never put it on the wire
        if h._error_tb is not None and type(exc).__name__ not in h._error_tb:
            h._error_tb = "%s\n%s" % (type(exc).__name__, h._error_tb)
    resp = h._result
    if resp is None:
        resp = Response(b'{"error": "not found"}', status_code=404, media_type="application/json; charset=utf-8")
    path_only = urllib.parse.urlsplit(path).path
    reason = reason_from_response(resp) if resp.status_code in (403, 409, 500) else ""
    # Every 403 (and 409) on the terminal includes its reason. 200s stay "METHOD path status".
    if resp.status_code in (403, 409) and reason:
        sys.stderr.write("%s %s %s %s\n" % (method, path_only, resp.status_code, reason))
    else:
        log_console_request(method, path_only, resp.status_code)
    if resp.status_code in (403, 409, 500):
        line = format_request_log(resp.status_code, reason, method, path_only, hdrs)
        if resp.status_code == 500 and getattr(h, "_error_tb", None):
            line = line + "\n" + h._error_tb
        write_request_log(line)
    await resp(scope, receive, send)


def make_app(cfg):
    """ASGI app. Host/Origin checks use cfg['port'] (the listen port)."""
    if cfg["host"] not in ("127.0.0.1", "localhost"):
        raise ValueError("config host must be 127.0.0.1")

    setup_request_logger(cfg)
    log_startup(cfg)
    cfg["_versions"] = VersionTracker(float(cfg.get("refreshSettleSeconds", REFRESH_SETTLE_SECONDS)))
    raw_cdb = cfg.get("characterDb") or ""
    if raw_cdb:
        cdb_path = raw_cdb if os.path.isabs(raw_cdb) else os.path.join(cfg["dataRoot"], raw_cdb)
        cfg["_char_db"] = char_db.CharacterDB(cdb_path)
    else:
        cfg["_char_db"] = char_db.CharacterDBManager(cfg["dataRoot"])
    if cfg.get("autoImportOnStartup", True):
        try:
            ref = battle_stats.load_ref(cfg["webRoot"])
            cfg["_battle"] = battle_stats.LogStore(ref=ref)
            cfg["_char_db"].import_data_root(cfg["dataRoot"], ref=ref, archive_logs=bool(cfg.get("archiveImportedLogs", True)))
        except Exception:
            pass
    # The campaign ticker's data is separate from the data auto-refresh above: its own cache file and, once started, its own
    # background thread. Making the app only loads the cache; main() starts the thread.
    cfg["_campaigns"] = campaigns.CampaignService.from_config(cfg, SITE_VERSION)

    class SiteApp:
        def __init__(self, cfg):
            self.state = type("S", (), {})()
            self.state.cfg = cfg
            self.state.port = int(cfg["port"])

        async def __call__(self, scope, receive, send):
            scope = dict(scope)
            scope["app"] = self
            await _asgi_app(scope, receive, send)

    return SiteApp(cfg)


class UvicornHandle:
    """Drop-in for the old ThreadingHTTPServer: .port, .cfg, serve_forever, shutdown, server_close."""

    def __init__(self, cfg):
        import uvicorn
        host = cfg["host"]
        if host not in ("127.0.0.1", "localhost"):
            raise ValueError("config host must be 127.0.0.1")
        port = int(cfg["port"])
        if port == 0:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind((host, 0))
            port = sock.getsockname()[1]
            sock.close()
        self.port = port
        self.cfg = dict(cfg)
        self.cfg["port"] = port
        self.app = make_app(self.cfg)
        self._uv_config = uvicorn.Config(
            self.app, host=host, port=port, log_level="error", access_log=False, lifespan="on",
        )
        self._uv = uvicorn.Server(self._uv_config)
        self._thread = None

    def serve_forever(self):
        self._uv.run()

    def wait_ready(self, timeout=5):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if getattr(self._uv, "started", False):
                return True
            time.sleep(0.02)
        return getattr(self._uv, "started", False)

    def shutdown(self):
        self._uv.should_exit = True

    def server_close(self):
        pass


def make_server(cfg):
    return UvicornHandle(cfg)


def _arg_parser():
    parser = argparse.ArgumentParser(prog="ffxi-character-info", description="FFXI Character Info (local only, 127.0.0.1).")
    parser.add_argument("--port", type=int, default=None, help="Listen port (default from config, 8765; or FFXI_SITE_PORT).")
    parser.add_argument("--host", default=None, help="Must be 127.0.0.1 (the default).")
    parser.add_argument("--config", default=None, help="Path to config.json (default site/server/config.json; or FFXI_SITE_CONFIG).")
    parser.add_argument("--data-root", default=None, help="Data folder holding <Name>-data/ character folders, each with its per-character SQLite DB <Name>-data/<Name>.db (overrides config dataRoot).")
    parser.add_argument("--web-root", default=None, help="Folder that holds the site pages (overrides config webRoot).")
    parser.add_argument("--char-db", default=None, help="Optional path to a single SQLite DB file to use instead of the per-character <dataRoot>/<Name>-data/<Name>.db files (default: per-character DBs).")
    parser.add_argument("--no-browser", action="store_true", help="Do not open the browser after start.")
    parser.add_argument("--version", action="version", version="%(prog)s " + SITE_VERSION)
    return parser


def _resolve_port(cfg, argv):
    env = os.environ.get("FFXI_SITE_PORT")
    args, _ = _arg_parser().parse_known_args(argv)
    if args.port is not None:
        return args.port
    if env:
        return int(env)
    return int(cfg.get("port") or 8765)


def _open_browser_when_ready(host, port, timeout=30):
    """Open the default browser once the port accepts a connection (no fixed sleep)."""
    import webbrowser

    def run():
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                with socket.create_connection((host, port), timeout=0.5):
                    break
            except OSError:
                time.sleep(0.2)
        else:
            return
        try:
            webbrowser.open("http://127.0.0.1:%s/" % port)
        except Exception:
            pass

    threading.Thread(target=run, daemon=True).start()


def main(argv=None):
    import uvicorn
    argv = argv if argv is not None else sys.argv[1:]
    args, _ = _arg_parser().parse_known_args(argv)
    cfg_path = os.path.abspath(args.config) if args.config else default_config_path()
    if not os.path.isfile(cfg_path):
        sys.exit("config file not found: %s" % cfg_path)
    cfg = load_config(cfg_path)
    if args.data_root:
        cfg["dataRoot"] = os.path.realpath(args.data_root)
    if args.char_db:
        cfg["characterDb"] = os.path.abspath(args.char_db)
    if args.web_root:
        cfg["webRoot"] = os.path.realpath(args.web_root)
        if not load_config_has(cfg_path, "travelRefDir"):
            cfg["travelRefDir"] = os.path.join(cfg["webRoot"], "ref", "travel")
        if not load_config_has(cfg_path, "logDir"):
            cfg["logDir"] = default_log_dir(cfg)
    if cfg["host"] not in ("127.0.0.1", "localhost") or (args.host and args.host not in ("127.0.0.1", "localhost")):
        sys.exit("host must be 127.0.0.1")
    host = "127.0.0.1"
    cfg["port"] = _resolve_port(cfg, argv)
    if cfg["port"] <= 0 or cfg["port"] > 65535:
        sys.exit("port must be between 1 and 65535")
    if not os.path.isfile(os.path.join(cfg["webRoot"], "index.html")):
        sys.exit("site pages not found in %s (set webRoot in %s or use --web-root)" % (cfg["webRoot"], cfg_path))
    if not os.path.isfile(os.path.join(cfg["dataRoot"], "characters.json")):
        sys.stderr.write(
            "Note: no characters.json in %s yet. Load the CharacterInfo addon in game, or set dataRoot in %s "
            "(or --data-root).\n" % (cfg["dataRoot"], cfg_path)
        )
    if _port_taken(host, cfg["port"]):
        sys.stderr.write(
            "Port %s is already in use. Is the site already running? "
            "Open http://127.0.0.1:%s/ or close the other window.\n" % (cfg["port"], cfg["port"])
        )
        sys.exit(1)
    ensure_refdb(cfg)
    app = make_app(cfg)
    cfg["_campaigns"].start()  # background thread: the first fetch never delays start-up, a failure never stops the site
    sys.stderr.write("FFXI Character Info v%s on http://127.0.0.1:%s/  (Ctrl+C or close this window to stop)\n"
                     % (SITE_VERSION, cfg["port"]))
    if not args.no_browser:
        _open_browser_when_ready(host, cfg["port"])
    uvicorn.run(app, host=host, port=cfg["port"], log_level="error", access_log=False)


def ensure_refdb(cfg, log=None):
    """Developer runs (server.py from a checkout): build web/ref/ref.db when it is missing or older than its inputs, with
    tools/build_refdb.py (local files only). The exe never builds it: the release zip ships it prebuilt, because
    tools/ and the sources are not in the zip. A failed build never stops the site; the Recipes page says the
    database is missing."""
    log = log or (lambda m: sys.stderr.write(m + "\n"))
    tool = os.path.join(APP_DIR, "tools", "build_refdb.py")
    default_db = os.path.join(cfg["webRoot"], "ref", "ref.db")
    if FROZEN or not os.path.isfile(tool) or os.path.realpath(cfg.get("refDb") or default_db) != os.path.realpath(default_db):
        if not os.path.isfile(cfg.get("refDb") or default_db):
            log("Note: the recipe database (web/ref/ref.db) is missing; the Recipes page will say so. Re-extract the release zip.")
        return False
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("build_refdb", tool)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.ensure(default_db, log=log)
    except (Exception, SystemExit) as e:  # a broken source file must not keep the site from starting
        log("Note: could not build the recipe database: %s" % (str(e).splitlines() or [type(e).__name__])[0][:200])
        return False


def load_config_has(path, key):
    try:
        with open(path, encoding="utf-8") as f:
            return key in json.load(f)
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    main()
