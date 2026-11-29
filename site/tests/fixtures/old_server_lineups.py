#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""FFXI Character Info - local server (Python standard library only).

Serves site/web/ and the CharacterInfo JSON read-only, plus the Notes upload API.
Binds 127.0.0.1 only. Spec: characterinfo/spec/website.md v0.3 section 1.
Nothing here talks to the game or the network beyond localhost.
"""
import json
import os
import re
import sys
import unicodedata
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))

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
MAX_NAME = 100
# The one file besides notes the site may write: the Lineups scoring weights (edited on the Scoring page).
WEIGHTS_PATH = "/ref/lineups/weights.json"
WEIGHTS_SCHEMA = "ffxi-lineups-weights/1"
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


def load_config(path=None):
    path = path or os.path.join(HERE, "config.json")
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
    cfg.setdefault("checkMagicBytes", True)
    cfg.setdefault("host", "127.0.0.1")
    cfg.setdefault("port", 8765)
    return cfg


def within(root, path):
    """True if real path `path` is root itself or inside root (both already realpath'd)."""
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:  # different drives on Windows
        return False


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


class SiteServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, cfg, handler):
        self.cfg = cfg
        super().__init__((cfg["host"], cfg["port"]), handler)
        self.port = self.server_address[1]


class Handler(BaseHTTPRequestHandler):
    server_version = "FFXISite/0.3"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------ logging: method path status only
    def log_request(self, code="-", size="-"):
        path = urllib.parse.urlsplit(self.path).path if hasattr(self, "path") else "-"
        try:
            code = int(code)
        except (TypeError, ValueError):
            pass
        sys.stderr.write(f"{getattr(self, 'command', '-')} {path} {code}\n")

    def log_error(self, *a):
        pass

    def log_message(self, *a):
        pass

    # ------------------------------------------------------------ helpers
    @property
    def cfg(self):
        return self.server.cfg

    def allowed_hosts(self):
        p = self.server.port
        return {f"127.0.0.1:{p}", f"localhost:{p}"}

    def send_common(self, status, ctype, length, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def send_bytes(self, status, body, ctype, extra=None):
        self.send_common(status, ctype, len(body), extra)
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, status, obj, extra=None):
        h = {"Cache-Control": "no-store"}
        h.update(extra or {})
        self.send_bytes(status, json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8", h)

    def fail(self, status, msg):
        # messages are fixed strings: never include filesystem paths
        self.close_connection = True
        self.send_json(status, {"error": msg})

    def send_file(self, path, ctype, extra=None):
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            return self.fail(404, "not found")
        self.send_bytes(200, body, ctype, extra)

    def host_ok(self):
        return self.headers.get("Host", "") in self.allowed_hosts()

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
        for c in self.characters():
            if c.get("key") == key:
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
        if path.startswith("/data/"):
            return self.get_data(path[len("/data/"):])
        if path.startswith("/api/notes/"):
            return self.list_notes(path[len("/api/notes/"):])
        if path.startswith("/notes/"):
            return self.get_note(raw[len("/notes/"):])
        if path.startswith("/ref/travel/"):
            return self.get_travel(path[len("/ref/travel/"):])
        return self.get_static(path)

    def get_travel(self, name):
        root = os.path.realpath(self.cfg["travelRefDir"])
        if not re.match(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*\.json$", name) or ".." in name:
            return self.fail(404, "not found")
        real = os.path.realpath(os.path.join(root, name))
        if not within(root, real) or real == root or not os.path.isfile(real):
            return self.fail(404, "not found")
        return self.send_file(real, STATIC_TYPES[".json"], {"Cache-Control": "no-store"})

    def do_PUT(self):
        if not self.host_ok():
            return self.fail(403, "bad host")
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{self.headers.get('Host')}":
            return self.fail(403, "bad origin")
        if self.headers.get("X-FFXI-Site") != "1":
            return self.fail(403, "missing X-FFXI-Site header")
        raw = urllib.parse.urlsplit(self.path).path
        if raw == WEIGHTS_PATH:
            return self.put_weights()
        if not raw.startswith("/api/notes/"):
            return self.fail(405, "method not allowed")
        return self.put_note(raw[len("/api/notes/"):])

    def _not_allowed(self):
        self.fail(405, "method not allowed")

    do_POST = do_DELETE = do_PATCH = do_OPTIONS = do_TRACE = do_CONNECT = _not_allowed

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
            for n in sorted(os.listdir(nd), key=str.lower):
                p = os.path.join(nd, n)
                ext = os.path.splitext(n)[1].lower()
                if clean_note_name(n) is None or ext not in self.cfg["allowedNoteExtensions"]:
                    continue
                if os.path.islink(p) or not os.path.isfile(p):
                    continue
                st = os.stat(p)
                out.append({"name": n, "size": st.st_size, "mtime": int(st.st_mtime), "type": ext[1:]})
        return self.send_json(200, out)

    def get_note(self, raw_rest):
        if "/" not in raw_rest:
            return self.fail(404, "not found")
        key, raw_name = raw_rest.split("/", 1)
        name = clean_note_name(urllib.parse.unquote(raw_name))
        if not name:
            return self.fail(400, "bad filename")
        ext = os.path.splitext(name)[1].lower()
        if ext not in self.cfg["allowedNoteExtensions"]:
            return self.fail(404, "not found")
        nd = self.notes_dir(key)
        if not nd:
            return self.fail(404, "not found")
        p = os.path.join(nd, name)
        if os.path.islink(p):
            return self.fail(404, "not found")
        real = os.path.realpath(p)
        if not within(nd, real) or not os.path.isfile(real):
            return self.fail(404, "not found")
        return self.send_file(real, NOTE_TYPES[ext], {
            "Cache-Control": "no-store",
            "Content-Disposition": "inline; filename*=UTF-8''" + urllib.parse.quote(name)})

    def put_note(self, rest):
        if self.headers.get("Transfer-Encoding"):
            return self.fail(411, "Content-Length required")
        if "/" not in rest:
            return self.fail(400, "bad path")
        key, raw_name = rest.split("/", 1)
        if "/" in raw_name or "%2f" in raw_name.lower() or "%5c" in raw_name.lower():
            return self.fail(400, "bad filename")
        name = clean_note_name(urllib.parse.unquote(raw_name))
        if not name:
            return self.fail(400, "bad filename")
        ext = os.path.splitext(name)[1].lower()
        if ext not in self.cfg["allowedNoteExtensions"]:
            return self.fail(415, "file type not allowed")
        cl = self.headers.get("Content-Length")
        if cl is None or not cl.isdigit():
            return self.fail(411, "Content-Length required")
        length = int(cl)
        if length > self.cfg["maxUploadBytes"]:
            return self.fail(413, "file too large")
        if self.char_by_key(key) is None:
            return self.fail(404, "unknown character")
        nd = self.notes_dir(key, create=True)
        if not nd:
            return self.fail(404, "unknown character")
        part = os.path.join(nd, name + ".part")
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
            stored = self._finalize(part, nd, name)
            if stored is None:
                return self.fail(500, "could not store file")
            ok = True
            return self.send_json(201, {"name": stored})
        finally:
            if not ok and os.path.exists(part):
                try:
                    os.remove(part)
                except OSError:
                    pass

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


def make_server(cfg):
    return SiteServer(cfg, Handler)


def main():
    cfg = load_config()
    if cfg["host"] not in ("127.0.0.1", "localhost"):
        sys.exit("config host must be 127.0.0.1")
    try:
        srv = make_server(cfg)
    except OSError:
        sys.stderr.write(f"Port {cfg['port']} is already in use. Is the site already running? "
                         f"Open http://127.0.0.1:{cfg['port']}/ or close the other window.\n")
        sys.exit(1)
    sys.stderr.write(f"FFXI Character Info on http://127.0.0.1:{srv.port}/  (Ctrl+C to stop)\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
