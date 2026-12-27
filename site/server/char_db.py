#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Per-character mutable SQLite databases for FFXI Character Info (one <Name>-data/<Name>.db per character since site v1.1.0).

Separate from the static read-only ref.db. Stores:
  - characters registry
  - section_snapshots (current per-character JSON sections, incl. bag:<name>)
  - section_history (append-only history when payload sha256 changes)
  - ingested_logs (imported/live log file index)
  - log_events (ALL timestamped log lines, never dropping non-battle lines, idempotent dedup)
  - fights, fight_participants, fight_enemies (derived combat tables, deterministically rebuildable)

Read-only toward the game. Parameterized queries only. WAL mode with busy_timeout.
"""
import base64
import collections
import datetime
import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading

import battle_stats

SCHEMA_VERSION = 2

SECTION_NAMES = {
    "abilities", "alter_ego_points", "celestite", "currencies", "equipment",
    "job_history", "job_points", "key_items", "manifest", "merits",
    "missions", "profile_stats", "quests", "skills", "spells",
    "status", "storage_slips", "travel", "trusts", "weaponskills",
}
BAG_SECTION_RE = re.compile(r"^bag:[a-z0-9_]{1,32}$")
CHAR_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

# Non-battle and battle event classification patterns for log_events
_RE_CP = re.compile(r"gains (\d[\d,]*) capacity points?\b", re.I)
_RE_LP = re.compile(r"gains (\d[\d,]*) limit points?\b", re.I)
_RE_EXP = re.compile(r"gains (\d[\d,]*) experience points?\b", re.I)
_RE_MERIT = re.compile(r"merit point", re.I)
_RE_JP = re.compile(r"job point", re.I)
_RE_SPARKS = re.compile(r"(\d[\d,]*) sparks of eminence", re.I)
_RE_ACCOLADES = re.compile(r"(\d[\d,]*) unity accolades", re.I)
_RE_DROP = re.compile(r"(?:finds|obtains) (?:a |an |the )?(.+?)\.", re.I)
_RE_RING = re.compile(r"(?:Capacity|Trizek|Facility|Echad|Empress|Emperor|Chariot|Caliber|Endorsement|Vocation) Ring", re.I)
_RE_ROE = re.compile(r"Records of Eminence:", re.I)
_RE_CHAT = re.compile(r"^(?:\[[^\]]+\]|\([^)]+\)|<[^>]+>|\{[^}]+\}|.+\s+(?:says|tells|shouts|yells):)")


def _utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text):
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def valid_character_key(key):
    return isinstance(key, str) and bool(CHAR_KEY_RE.match(key))


def normalize_section_name(sec):
    """Normalize bag.<name> to canonical DB key bag:<name>."""
    if isinstance(sec, str) and sec.startswith("bag."):
        return "bag:" + sec[4:]
    return sec


def display_section_key(sec):
    """Convert canonical DB key bag:<name> to frontend manifest key bag.<name>."""
    if isinstance(sec, str) and sec.startswith("bag:"):
        return "bag." + sec[4:]
    return sec


def valid_section_name(sec):
    sec = normalize_section_name(sec)
    return isinstance(sec, str) and (sec in SECTION_NAMES or bool(BAG_SECTION_RE.match(sec)))


def _int_val(s):
    try:
        return int(str(s).replace(",", ""))
    except (ValueError, TypeError):
        return None


def clean_entity(raw):
    """Normalize an actor/target entity name: strip result arrow, leading 'Magic Burst! ', and leading 'The '."""
    s = (raw or "").strip()
    if s.startswith(battle_stats.RESULT_ARROW):
        s = s[len(battle_stats.RESULT_ARROW):].lstrip()
    if s.lower().startswith("magic burst! "):
        s = s[13:].lstrip()
    return battle_stats.THE_RE.sub("", s).strip()


def classify_log_line(raw_line, char_name=None, ref=None):
    """Classify any single log line (with optional [HH:MM:SS] prefix) into a structured log_events record.
    Never drops a line: unrecognised lines get event_type='other'."""
    ts_str = None
    body = raw_line
    m = battle_stats.TS_RE.match(raw_line)
    if m:
        ts_str = "%s:%s:%s" % (m.group(1), m.group(2), m.group(3))
        body = raw_line[m.end():]
    segs = body.split("\x07")
    a = segs[0].strip()
    b = segs[1].strip() if len(segs) > 1 else ""
    out = {
        "ts_hms": ts_str,
        "event_type": "other",
        "actor": None,
        "target": None,
        "ability_or_spell": None,
        "value": None,
        "zone": None,
        "meta": {},
    }
    if not a:
        return out
    if "magic burst!" in body.lower():
        out["meta"]["mb"] = True

    # Zone markers
    mz = battle_stats.P_AREA.match(a) or battle_stats.P_CI_ZONE.match(a)
    if mz:
        out["event_type"] = "zone"
        out["zone"] = mz.group(1)
        return out
    mbf = battle_stats.P_BF_ENTER.match(a)
    if mbf:
        out["event_type"] = "zone"
        out["zone"] = battle_stats.clean_bf_name(mbf.group(1))
        out["meta"]["battlefield"] = True
        return out
    if battle_stats.P_BF_CLEAR.match(a):
        out["event_type"] = "zone"
        out["meta"]["battlefield_clear"] = True
        return out

    # Defeats (direct + DoT falls to the ground)
    md = battle_stats.P_DEFEATS.match(a)
    if md:
        out["event_type"] = "defeat"
        out["actor"] = battle_stats.THE_RE.sub("", md.group(1)).strip()
        out["target"] = battle_stats.THE_RE.sub("", md.group(2)).strip()
        return out
    mf = battle_stats.P_FALLS.match(a)
    if mf:
        out["event_type"] = "defeat"
        out["target"] = battle_stats.THE_RE.sub("", mf.group(1)).strip()
        out["meta"]["dot_or_ko"] = True
        return out

    # Combat damage / WS / spells / cures / enfeebles / buffs
    mh = battle_stats.P_HIT.match(a)
    if mh:
        out["event_type"] = "damage"
        out["actor"] = battle_stats.THE_RE.sub("", mh.group(1)).strip()
        out["target"] = battle_stats.THE_RE.sub("", mh.group(2)).strip()
        out["value"] = int(mh.group(3))
        return out
    mr = battle_stats.P_RANGED_HIT.match(a)
    if mr:
        out["event_type"] = "damage"
        out["actor"] = battle_stats.THE_RE.sub("", mr.group(1)).strip()
        out["target"] = battle_stats.THE_RE.sub("", mr.group(2)).strip()
        out["value"] = int(mr.group(3))
        out["meta"]["sub"] = "ranged"
        return out
    mc = battle_stats.P_CRIT.match(a) or battle_stats.P_RANGED_CRIT.match(a)
    if mc:
        out["event_type"] = "damage"
        out["actor"] = battle_stats.THE_RE.sub("", mc.group(1)).strip()
        out["meta"]["crit"] = True
        if b:
            mt = battle_stats.P_TAKES.match(b)
            if mt:
                out["target"] = battle_stats.THE_RE.sub("", mt.group(1)).strip()
                out["value"] = int(mt.group(2))
        return out
    mu = battle_stats.P_USES.match(a)
    if mu:
        nm = mu.group(2)
        ws_set = (ref or {}).get("ws") or set()
        out["event_type"] = "ws" if nm.lower() in ws_set else "damage"
        out["actor"] = battle_stats.THE_RE.sub("", mu.group(1)).strip()
        out["ability_or_spell"] = nm
        if mu.group(3):
            out["target"] = battle_stats.THE_RE.sub("", mu.group(3)).strip()
        if b:
            mt = battle_stats.P_TAKES.match(b)
            mrec = battle_stats.P_RECOVERS.match(b)
            if mt:
                out["target"] = battle_stats.THE_RE.sub("", mt.group(1)).strip()
                out["value"] = int(mt.group(2))
            elif mrec:
                out["event_type"] = "cure"
                out["target"] = battle_stats.THE_RE.sub("", mrec.group(1)).strip()
                out["value"] = int(mrec.group(2))
        return out
    mcast = battle_stats.P_CASTS.match(a)
    if mcast:
        out["event_type"] = "spell"
        out["actor"] = battle_stats.THE_RE.sub("", mcast.group(1)).strip()
        out["ability_or_spell"] = mcast.group(2)
        if b:
            mrec = battle_stats.P_RECOVERS.match(b)
            mt = battle_stats.P_TAKES.match(b)
            mg = battle_stats.P_GAINS.match(b)
            ma = battle_stats.P_AFFLICT.match(b)
            mres = battle_stats.P_RESISTS.match(b)
            if mrec:
                out["event_type"] = "cure"
                out["target"] = battle_stats.THE_RE.sub("", mrec.group(1)).strip()
                out["value"] = int(mrec.group(2))
            elif mt:
                out["target"] = battle_stats.THE_RE.sub("", mt.group(1)).strip()
                out["value"] = int(mt.group(2))
            elif mg:
                out["event_type"] = "buff"
                out["target"] = battle_stats.THE_RE.sub("", mg.group(1)).strip()
            elif ma or mres:
                out["event_type"] = "enfeeble"
                out["target"] = clean_entity((ma or mres).group(1))
        return out
    mt = battle_stats.P_TAKES.match(a)
    if mt:
        out["event_type"] = "damage"
        out["target"] = battle_stats.THE_RE.sub("", mt.group(1)).strip()
        out["value"] = int(mt.group(2))
        return out
    mrec = battle_stats.P_RECOVERS.match(a)
    if mrec:
        out["event_type"] = "cure"
        out["target"] = battle_stats.THE_RE.sub("", mrec.group(1)).strip()
        out["value"] = int(mrec.group(2))
        return out
    madd = battle_stats.P_ADDL.match(a)
    if madd:
        out["event_type"] = "damage"
        out["target"] = battle_stats.THE_RE.sub("", madd.group(1)).strip()
        out["value"] = int(madd.group(2))
        out["meta"]["sub"] = "addl"
        return out
    msc = battle_stats.P_SC.match(a)
    if msc:
        out["event_type"] = "ws"
        out["ability_or_spell"] = msc.group(1)
        out["meta"]["sub"] = "sc"
        if b:
            mt2 = battle_stats.P_TAKES.match(b)
            if mt2:
                out["target"] = battle_stats.THE_RE.sub("", mt2.group(1)).strip()
                out["value"] = int(mt2.group(2))
        return out
    if battle_stats.P_GAINS.match(a):
        mg = battle_stats.P_GAINS.match(a)
        out["event_type"] = "buff"
        out["target"] = battle_stats.THE_RE.sub("", mg.group(1)).strip()
        out["ability_or_spell"] = mg.group(2)
        return out
    if battle_stats.P_AFFLICT.match(a) or battle_stats.P_RESISTS.match(a) or battle_stats.P_NOEFFECT.match(a):
        out["event_type"] = "enfeeble"
        return out

    # Progression, currencies, drops, RoE, rings, chat
    if _RE_ROE.search(a):
        out["event_type"] = "roe"
        return out
    mcp = _RE_CP.search(a)
    if mcp:
        out["event_type"] = "cp"
        out["value"] = _int_val(mcp.group(1))
        return out
    mlp = _RE_LP.search(a)
    if mlp:
        out["event_type"] = "lp"
        out["value"] = _int_val(mlp.group(1))
        return out
    msp = _RE_SPARKS.search(a)
    if msp:
        out["event_type"] = "sparks"
        out["value"] = _int_val(msp.group(1))
        return out
    macc = _RE_ACCOLADES.search(a)
    if macc:
        out["event_type"] = "accolades"
        out["value"] = _int_val(macc.group(1))
        return out
    if _RE_JP.search(a):
        out["event_type"] = "jp"
        return out
    if _RE_MERIT.search(a):
        out["event_type"] = "merit"
        return out
    if _RE_RING.search(a):
        out["event_type"] = "ring"
        return out
    mdr = _RE_DROP.search(a)
    if mdr:
        out["event_type"] = "drop"
        out["ability_or_spell"] = mdr.group(1).strip()
        return out
    if _RE_CHAT.match(a):
        out["event_type"] = "chat"
        return out
    return out


def _archive_dest_path(archive_dir, filename):
    """Pick a collision-free destination path inside archive_dir (never overwrites)."""
    dest = os.path.join(archive_dir, filename)
    if not os.path.exists(dest):
        return dest
    stem, ext = os.path.splitext(filename)
    n = 2
    while True:
        cand = os.path.join(archive_dir, "%s (%d)%s" % (stem, n, ext))
        if not os.path.exists(cand):
            return cand
        n += 1


def _merge_line_streams(a, b):
    """Merge two in-order copies of the same log stream into one sequence.

    Lines present in both copies are kept once; lines only one copy has (for example lines written
    while the site server was offline, which only the file import sees) are kept in place.
    Identical repeated lines inside one copy (multi-hits, repeated NPC dialogue) stay repeated,
    because alignment only collapses lines that match ACROSS the two copies."""
    import difflib
    if not a:
        return list(b)
    if not b:
        return list(a)
    ta = [r["raw_text"] for r in a]
    tb = [r["raw_text"] for r in b]
    if ta == tb:
        return list(a)
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal" or tag == "delete":
            out.extend(a[i1:i2])
        elif tag == "insert":
            out.extend(b[j1:j2])
        else:
            out.extend(a[i1:i2])
            out.extend(b[j1:j2])
    return out


def canonical_log_rows(character_key, source_file, rows):
    """Return the log lines of one source file once each, in log order.

    rows: sqlite rows (id order) with id, line_no, raw_text, dedup_hash and any other columns.
    A line reaches log_events through two paths whose dedup keys differ:
      * file import (startup, Battle Stats reads, upload): key includes the file line number;
      * live push from CharacterInfo (/api/ingest/log-batch, no line number): key includes "live".
    When the same day's file is imported after its lines were already pushed live (Battle Stats
    imports pending logs/*.log without archiving them), every line is stored twice, and the live
    copies get line numbers that drift away from the file line numbers. Ordering by line_no then
    interleaves the two copies, which scrambles timestamps and fight boundaries.
    Rows are split back into the file-import stream (ordered by file position, split into separate
    files whenever the line number restarts, e.g. a new file archived as "<name> (2).log") and the
    live stream (arrival order), then merged. Without live rows the stored order is returned as is."""
    rows = list(rows)
    explicit, live = [], []
    for r in rows:
        ek = _sha256_text("%s\0%s\0%d\0%s" % (character_key, source_file, int(r["line_no"]), r["raw_text"]))
        (explicit if ek == r["dedup_hash"] else live).append(r)
    gens, cur = [], []
    for r in explicit:
        if cur and int(r["line_no"]) <= int(cur[-1]["line_no"]):
            gens.append(cur)
            cur = []
        cur.append(r)
    if cur:
        gens.append(cur)
    if not live and len(gens) <= 1:
        return sorted(rows, key=lambda r: (int(r["line_no"]), int(r["id"])))
    file_stream = []
    for g in gens:
        g_sorted = sorted(g, key=lambda r: (int(r["line_no"]), int(r["id"])))
        file_stream = g_sorted if not file_stream else _merge_line_streams(file_stream, g_sorted)
    if not live:
        return file_stream
    return _merge_line_streams(live, file_stream)


class _DbJobResolver:
    """JobResolver backed by section_snapshots in SQLite (with optional disk fallback)."""

    def __init__(self, status_payload, job_history_payload):
        self.char_job = None
        if isinstance(status_payload, dict):
            mj = status_payload.get("mainJob")
            if isinstance(mj, dict) and isinstance(mj.get("abbr"), str) and mj["abbr"]:
                self.char_job = mj["abbr"]
        self.history = []
        if isinstance(job_history_payload, dict) and isinstance(job_history_payload.get("entries"), list):
            for e in job_history_payload["entries"]:
                if not isinstance(e, dict):
                    continue
                raw_at = e.get("timestamp") or e.get("at")
                ts = None
                if isinstance(raw_at, str) and len(raw_at) >= 19:
                    try:
                        ts = datetime.datetime.strptime(raw_at[:19], "%Y-%m-%dT%H:%M:%S").timestamp()
                    except ValueError:
                        ts = None
                mj_raw = e.get("mainJob")
                mj = mj_raw.get("abbr") if isinstance(mj_raw, dict) else e.get("main")
                if ts is not None and isinstance(mj, str) and mj:
                    self.history.append((ts, mj))
            self.history.sort(key=lambda x: x[0])

    def job_at(self, date_str, start_ts):
        if self.history and date_str and start_ts is not None:
            try:
                y, m, d = (int(p) for p in date_str.split("-"))
                dt = datetime.datetime(y, m, d) + datetime.timedelta(seconds=int(start_ts))
                t = dt.timestamp()
            except (ValueError, OverflowError, OSError):
                t = None
            if t is not None:
                found = None
                for hts, job in self.history:
                    if hts <= t:
                        found = job
                    else:
                        break
                if found:
                    return found
        return self.char_job

    def assign(self, parsed):
        parsed["job"] = self.char_job
        for f in parsed["fights"]:
            f["job"] = self.job_at(parsed.get("date"), f.get("start_ts"))


class CharacterDB:
    """Thread-safe shared SQLite store for all characters, snapshots, log_events, and derived fights."""

    def __init__(self, db_path):
        self.path = os.path.abspath(db_path)
        self._lock = threading.RLock()
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, timeout=10.0)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._migrate()
        self._dup_repaired = False
        # Reference data (trust names etc.) used when a caller rebuilds fights without passing ref.
        self.default_ref = None

    def set_default_ref(self, ref):
        if ref:
            self.default_ref = ref

    def _fight_ref(self, ref):
        return ref if ref is not None else self.default_ref

    def close(self):
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def _migrate(self):
        c = self._conn
        c.execute(
            "CREATE TABLE IF NOT EXISTS schema_version ("
            "  version INTEGER PRIMARY KEY,"
            "  applied_at TEXT NOT NULL"
            ")"
        )
        row = c.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
        cur = int(row["v"]) if row and row["v"] is not None else 0
        if cur < 1:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS characters (
                    character_key TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    server TEXT,
                    folder_name TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    meta_json TEXT NOT NULL DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS section_snapshots (
                    character_key TEXT NOT NULL,
                    section TEXT NOT NULL,
                    captured_at TEXT,
                    source TEXT,
                    sha256 TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (character_key, section),
                    FOREIGN KEY (character_key) REFERENCES characters(character_key) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS section_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    character_key TEXT NOT NULL,
                    section TEXT NOT NULL,
                    captured_at TEXT,
                    source TEXT,
                    sha256 TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    FOREIGN KEY (character_key) REFERENCES characters(character_key) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_section_history_char_sec
                    ON section_history (character_key, section, id);

                CREATE TABLE IF NOT EXISTS ingested_logs (
                    character_key TEXT NOT NULL,
                    source_file TEXT NOT NULL,
                    log_date TEXT,
                    sha256 TEXT NOT NULL,
                    line_count INTEGER NOT NULL DEFAULT 0,
                    has_ts INTEGER NOT NULL DEFAULT 0,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    archived_path TEXT,
                    ingested_at TEXT NOT NULL,
                    PRIMARY KEY (character_key, source_file),
                    FOREIGN KEY (character_key) REFERENCES characters(character_key) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS log_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    character_key TEXT NOT NULL,
                    event_ts TEXT,
                    event_date TEXT,
                    source_file TEXT NOT NULL,
                    line_no INTEGER NOT NULL,
                    dedup_hash TEXT NOT NULL UNIQUE,
                    zone TEXT,
                    main_job TEXT,
                    sub_job TEXT,
                    event_type TEXT NOT NULL,
                    actor TEXT,
                    target TEXT,
                    ability_or_spell TEXT,
                    value INTEGER,
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    raw_text TEXT NOT NULL,
                    FOREIGN KEY (character_key) REFERENCES characters(character_key) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_log_events_char_file
                    ON log_events (character_key, source_file, line_no, id);
                CREATE INDEX IF NOT EXISTS idx_log_events_char_type
                    ON log_events (character_key, event_type, event_date);

                CREATE TABLE IF NOT EXISTS fights (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    character_key TEXT NOT NULL,
                    source_file TEXT NOT NULL,
                    fight_no INTEGER NOT NULL,
                    log_date TEXT,
                    area TEXT,
                    bf TEXT,
                    label TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    kills INTEGER NOT NULL DEFAULT 0,
                    party_dmg INTEGER NOT NULL DEFAULT 0,
                    enemy_dmg INTEGER NOT NULL DEFAULT 0,
                    combat_events INTEGER NOT NULL DEFAULT 0,
                    start_ts INTEGER,
                    end_ts INTEGER,
                    char_job TEXT,
                    trusts_json TEXT NOT NULL DEFAULT '[]',
                    enemies_json TEXT NOT NULL DEFAULT '[]',
                    parsed_json TEXT NOT NULL DEFAULT '{}',
                    UNIQUE (character_key, source_file, fight_no),
                    FOREIGN KEY (character_key) REFERENCES characters(character_key) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_fights_char_file
                    ON fights (character_key, source_file, fight_no);

                CREATE TABLE IF NOT EXISTS fight_participants (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fight_id INTEGER NOT NULL,
                    character_key TEXT NOT NULL,
                    name TEXT NOT NULL,
                    is_char INTEGER NOT NULL DEFAULT 0,
                    job TEXT,
                    role TEXT,
                    dmg INTEGER NOT NULL DEFAULT 0,
                    taken INTEGER NOT NULL DEFAULT 0,
                    healed INTEGER NOT NULL DEFAULT 0,
                    ws INTEGER NOT NULL DEFAULT 0,
                    sc INTEGER NOT NULL DEFAULT 0,
                    mb INTEGER NOT NULL DEFAULT 0,
                    deaths INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (fight_id) REFERENCES fights(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_fight_participants_fight
                    ON fight_participants (fight_id);

                CREATE TABLE IF NOT EXISTS fight_enemies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fight_id INTEGER NOT NULL,
                    character_key TEXT NOT NULL,
                    name TEXT NOT NULL,
                    kills INTEGER NOT NULL DEFAULT 0,
                    dmg_dealt INTEGER NOT NULL DEFAULT 0,
                    dmg_taken INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (fight_id) REFERENCES fights(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_fight_enemies_fight
                    ON fight_enemies (fight_id);
                """
            )
            c.execute(
                "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
                (1, _utc_now()),
            )
            c.commit()
            cur = 1
        if cur < 2:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS custom_lineups (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    character_key TEXT NOT NULL,
                    name TEXT NOT NULL,
                    job TEXT NOT NULL,
                    slug TEXT NOT NULL,
                    your_role TEXT NOT NULL,
                    trusts_json TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_custom_lineups_char_job_slug
                    ON custom_lineups (character_key, job, slug);
                CREATE INDEX IF NOT EXISTS idx_custom_lineups_char
                    ON custom_lineups (character_key, updated_at DESC);
                """
            )
            c.execute(
                "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
                (2, _utc_now()),
            )
            c.commit()

    def schema_version(self):
        with self._lock:
            row = self._conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
            return int(row["v"]) if row and row["v"] is not None else 0

    # -------------------------------------------------------------- characters
    def upsert_character(self, character_key, name=None, server=None, folder_name=None, meta=None):
        if not valid_character_key(character_key):
            raise ValueError("invalid character_key")
        now = _utc_now()
        nm = name or character_key
        meta_s = json.dumps(meta or {}, sort_keys=True)
        with self._lock:
            row = self._conn.execute(
                "SELECT character_key, name, server, folder_name, meta_json FROM characters WHERE character_key = ?",
                (character_key,),
            ).fetchone()
            if row is None:
                self._conn.execute(
                    "INSERT INTO characters (character_key, name, server, folder_name, created_at, updated_at, meta_json) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (character_key, nm, server, folder_name, now, now, meta_s),
                )
            else:
                self._conn.execute(
                    "UPDATE characters SET name = ?, server = COALESCE(?, server), "
                    "folder_name = COALESCE(?, folder_name), updated_at = ?, meta_json = ? "
                    "WHERE character_key = ?",
                    (name or row["name"], server, folder_name, now, meta_s if meta is not None else row["meta_json"], character_key),
                )
            self._conn.commit()

    def list_characters(self):
        with self._lock:
            rows = self._conn.execute(
                "SELECT character_key, name, server, folder_name, created_at, updated_at, meta_json "
                "FROM characters ORDER BY name COLLATE NOCASE"
            ).fetchall()
            out = []
            for r in rows:
                out.append({
                    "key": r["character_key"],
                    "name": r["name"],
                    "server": r["server"],
                    "folder_name": r["folder_name"],
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                    "meta": json.loads(r["meta_json"] or "{}"),
                })
            return out

    def get_character(self, character_key):
        with self._lock:
            r = self._conn.execute(
                "SELECT character_key, name, server, folder_name, created_at, updated_at, meta_json "
                "FROM characters WHERE character_key = ?",
                (character_key,),
            ).fetchone()
            if not r:
                return None
            return {
                "key": r["character_key"],
                "name": r["name"],
                "server": r["server"],
                "folder_name": r["folder_name"],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
                "meta": json.loads(r["meta_json"] or "{}"),
            }

    # -------------------------------------------------------------- snapshots
    def upsert_snapshot(self, character_key, section, payload, captured_at=None, source=None, char_name=None):
        section = normalize_section_name(section)
        if not valid_character_key(character_key):
            raise ValueError("invalid character_key")
        if not valid_section_name(section):
            raise ValueError("invalid section")
        if not isinstance(payload, (dict, list)):
            raise ValueError("payload must be JSON object or array")
        payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        sha = _sha256_text(payload_json)
        now = _utc_now()
        cap = captured_at
        if not cap and isinstance(payload, dict):
            cap = payload.get("updatedAt") or payload.get("capturedAt")
        src = source or (payload.get("source") if isinstance(payload, dict) else None)
        with self._lock:
            if not self.get_character(character_key):
                self.upsert_character(character_key, name=char_name or character_key)
            prev = self._conn.execute(
                "SELECT sha256 FROM section_snapshots WHERE character_key = ? AND section = ?",
                (character_key, section),
            ).fetchone()
            changed = (prev is None) or (prev["sha256"] != sha)
            self._conn.execute(
                "INSERT INTO section_snapshots (character_key, section, captured_at, source, sha256, payload_json, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(character_key, section) DO UPDATE SET "
                "captured_at = excluded.captured_at, source = excluded.source, "
                "sha256 = excluded.sha256, payload_json = excluded.payload_json, updated_at = excluded.updated_at",
                (character_key, section, cap, src, sha, payload_json, now),
            )
            if changed:
                self._conn.execute(
                    "INSERT INTO section_history (character_key, section, captured_at, source, sha256, payload_json, recorded_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (character_key, section, cap, src, sha, payload_json, now),
                )
            self._conn.commit()
            return {"changed": changed, "sha256": sha}

    def get_snapshot(self, character_key, section):
        section = normalize_section_name(section)
        with self._lock:
            r = self._conn.execute(
                "SELECT payload_json, captured_at, source, sha256, updated_at "
                "FROM section_snapshots WHERE character_key = ? AND section = ?",
                (character_key, section),
            ).fetchone()
            if not r:
                return None
            return {
                "section": section,
                "payload": json.loads(r["payload_json"]),
                "captured_at": r["captured_at"],
                "source": r["source"],
                "sha256": r["sha256"],
                "updated_at": r["updated_at"],
            }

    def get_snapshot_payload(self, character_key, section):
        s = self.get_snapshot(character_key, section)
        return s["payload"] if s else None

    def list_snapshots(self, character_key):
        with self._lock:
            rows = self._conn.execute(
                "SELECT section, captured_at, source, sha256, updated_at "
                "FROM section_snapshots WHERE character_key = ? ORDER BY section",
                (character_key,),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_section_entries(self, character_key):
        """Manifest-equivalent metadata list for GET /api/character/<key>/sections (bag:<name> -> bag.<name>)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT section, captured_at, updated_at, source, sha256, payload_json "
                "FROM section_snapshots WHERE character_key = ? ORDER BY section",
                (character_key,),
            ).fetchall()
            out = []
            for r in rows:
                sec = r["section"]
                if sec == "manifest":
                    continue
                dkey = display_section_key(sec)
                status = "ok"
                updated_at = r["updated_at"]
                try:
                    p = json.loads(r["payload_json"])
                    if isinstance(p, dict):
                        if isinstance(p.get("status"), str):
                            status = p["status"]
                        if isinstance(p.get("updatedAt"), str) and p["updatedAt"]:
                            updated_at = p["updatedAt"]
                except ValueError:
                    pass
                path = ("bags/" + sec[4:] + ".json") if sec.startswith("bag:") else (sec + ".json")
                out.append({
                    "key": dkey,
                    "path": path,
                    "status": status,
                    "updatedAt": updated_at,
                    "capturedAt": r["captured_at"],
                    "source": r["source"],
                    "sha256": r["sha256"],
                })
            return out

    def get_revision(self, character_key):
        """Deterministic content-based revision hash computed purely from SQLite rows (no disk manifest polling)."""
        with self._lock:
            h = hashlib.sha1()
            ch = self._conn.execute(
                "SELECT name, meta_json FROM characters WHERE character_key = ?",
                (character_key,),
            ).fetchone()
            if ch:
                h.update((ch["name"] or "").encode("utf-8"))
                h.update(b"\0")
                h.update((ch["meta_json"] or "").encode("utf-8"))
            h.update(b"\n")
            for r in self._conn.execute(
                "SELECT section, sha256 FROM section_snapshots "
                "WHERE character_key = ? ORDER BY section",
                (character_key,),
            ).fetchall():
                h.update(r["section"].encode("utf-8"))
                h.update(b"=")
                h.update((r["sha256"] or "").encode("utf-8"))
                h.update(b"\n")
            for r in self._conn.execute(
                "SELECT source_file, line_count, sha256 FROM ingested_logs "
                "WHERE character_key = ? ORDER BY source_file",
                (character_key,),
            ).fetchall():
                h.update(b"log:")
                h.update(r["source_file"].encode("utf-8"))
                h.update(b":")
                h.update(str(r["line_count"]).encode("utf-8"))
                h.update(b"=")
                h.update((r["sha256"] or "").encode("utf-8"))
                h.update(b"\n")
            return h.hexdigest()[:16]

    def character_summary(self, character_key):
        """Rich character metadata dict for GET /api/characters, derived strictly from SQLite."""
        with self._lock:
            ch = self.get_character(character_key)
            if not ch:
                return None
            meta = ch.get("meta") if isinstance(ch.get("meta"), dict) else {}
            status_snap = self.get_snapshot(character_key, "status")
            sp = status_snap["payload"] if (status_snap and isinstance(status_snap.get("payload"), dict)) else {}
            max_row = self._conn.execute(
                "SELECT MAX(updated_at) AS mx FROM section_snapshots WHERE character_key = ?",
                (character_key,),
            ).fetchone()
            snap_max = max_row["mx"] if max_row else None
            candidates = [
                sp.get("updatedAt") if isinstance(sp.get("updatedAt"), str) else None,
                meta.get("updatedAt") if isinstance(meta.get("updatedAt"), str) else None,
                snap_max,
                ch.get("updated_at"),
            ]
            updated_at = max((c for c in candidates if c), default=ch.get("updated_at") or "")
            folder = ch.get("folder_name") or meta.get("dataDir") or (ch["name"] + "-data")
            out = {
                "key": ch["key"],
                "name": ch["name"],
                "dataDir": folder,
                "updatedAt": updated_at,
            }
            if ch.get("server"):
                out["server"] = ch["server"]
            for fld in ("mainJob", "subJob", "itemLevel", "superiorLevel", "masterLevel", "zone", "nation", "nationRank"):
                if sp.get(fld) is not None:
                    out[fld] = sp[fld]
                elif meta.get(fld) is not None:
                    out[fld] = meta[fld]
            if isinstance(sp.get("generator"), dict):
                out["generator"] = sp["generator"]
            elif isinstance(meta.get("generator"), dict):
                out["generator"] = meta["generator"]
            return out

    def job_resolver(self, character_key):
        return _DbJobResolver(
            self.get_snapshot_payload(character_key, "status"),
            self.get_snapshot_payload(character_key, "job_history"),
        )

    # -------------------------------------------------------------- log_events + fights
    def ingest_log_lines(self, character_key, source_file, lines, ref=None, log_date=None,
                         char_name=None, rebuild=True, base_line_no=1, size_bytes=None):
        """Idempotently insert raw log lines into log_events and optionally rebuild derived fights.
        lines: list of str (decoded UTF-8 lines) OR dicts {line_no?, text?, text_b64?}.
        Returns {inserted, skipped, total, fights}."""
        if not valid_character_key(character_key):
            raise ValueError("invalid character_key")
        if not source_file or "/" in source_file or "\\" in source_file or ".." in source_file:
            raise ValueError("invalid source_file")
        date_str = log_date or battle_stats.log_date_from_name(source_file) or datetime.date.today().isoformat()
        ref = self._fight_ref(ref)
        with self._lock:
            ch = self.get_character(character_key)
            if not ch:
                self.upsert_character(character_key, name=char_name or character_key)
                ch = self.get_character(character_key)
            cname = char_name or ch["name"]
            status_p = self.get_snapshot_payload(character_key, "status") or {}
            mj = (status_p.get("mainJob") or {}).get("abbr") if isinstance(status_p, dict) else None
            sj = (status_p.get("subJob") or {}).get("abbr") if isinstance(status_p, dict) else None

            # Determine next line_no for append batches when line_no is not explicitly supplied
            row_max = self._conn.execute(
                "SELECT COALESCE(MAX(line_no), 0) AS mx FROM log_events WHERE character_key = ? AND source_file = ?",
                (character_key, source_file),
            ).fetchone()
            next_ln = max(int(row_max["mx"]) + 1, int(base_line_no))

            cur_zone = None
            last_z = self._conn.execute(
                "SELECT zone FROM log_events WHERE character_key = ? AND source_file = ? AND zone IS NOT NULL "
                "ORDER BY line_no DESC, id DESC LIMIT 1",
                (character_key, source_file),
            ).fetchone()
            if last_z:
                cur_zone = last_z["zone"]

            inserted = 0
            skipped = 0
            has_ts_any = False
            occ_counts = collections.Counter()

            rows_to_insert = []
            for idx, item in enumerate(lines):
                if isinstance(item, dict):
                    if item.get("text_b64") is not None:
                        raw_bytes = base64.b64decode(item["text_b64"])
                        raw_text = battle_stats.decode_log(raw_bytes)
                    else:
                        raw_text = str(item.get("text", ""))
                    ln = item.get("line_no")
                    explicit_ln = isinstance(ln, int) and ln > 0
                else:
                    raw_text = str(item)
                    explicit_ln = True
                    ln = base_line_no + idx

                raw_text = raw_text.rstrip("\r\n")
                if not raw_text:
                    continue

                if explicit_ln:
                    dedup_key = "%s\0%s\0%d\0%s" % (character_key, source_file, ln, raw_text)
                    use_ln = ln
                else:
                    occ_counts[raw_text] += 1
                    dedup_key = "%s\0%s\0live\0%s\0%d" % (character_key, source_file, raw_text, occ_counts[raw_text])
                    use_ln = next_ln
                    next_ln += 1

                dh = _sha256_text(dedup_key)
                info = classify_log_line(raw_text, cname, ref)
                if info["zone"]:
                    cur_zone = info["zone"]
                if info["ts_hms"]:
                    has_ts_any = True
                    event_ts = "%sT%s" % (date_str, info["ts_hms"])
                else:
                    event_ts = None

                rows_to_insert.append((
                    character_key, event_ts, date_str, source_file, use_ln, dh,
                    cur_zone, mj, sj, info["event_type"], info["actor"], info["target"],
                    info["ability_or_spell"], info["value"],
                    json.dumps(info["meta"], sort_keys=True) if info["meta"] else "{}",
                    raw_text,
                ))

            for r in rows_to_insert:
                cur = self._conn.execute(
                    "INSERT OR IGNORE INTO log_events "
                    "(character_key, event_ts, event_date, source_file, line_no, dedup_hash, "
                    " zone, main_job, sub_job, event_type, actor, target, ability_or_spell, value, meta_json, raw_text) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    r,
                )
                if cur.rowcount > 0:
                    inserted += 1
                else:
                    skipped += 1

            # Update ingested_logs summary
            tot_row = self._conn.execute(
                "SELECT COUNT(*) AS n, SUM(CASE WHEN event_ts IS NOT NULL THEN 1 ELSE 0 END) AS hts "
                "FROM log_events WHERE character_key = ? AND source_file = ?",
                (character_key, source_file),
            ).fetchone()
            total_lines = len(self._canonical_rows_locked(character_key, source_file))
            has_ts_flag = 1 if (has_ts_any or int(tot_row["hts"] or 0) > 0) else 0
            fhash = _sha256_text("%s:%d:%s" % (source_file, total_lines, date_str))
            self._conn.execute(
                "INSERT INTO ingested_logs (character_key, source_file, log_date, sha256, line_count, has_ts, size_bytes, ingested_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(character_key, source_file) DO UPDATE SET "
                "log_date = COALESCE(excluded.log_date, ingested_logs.log_date), "
                "sha256 = excluded.sha256, line_count = excluded.line_count, "
                "has_ts = MAX(ingested_logs.has_ts, excluded.has_ts), "
                "size_bytes = CASE "
                "WHEN excluded.size_bytes <= 0 THEN ingested_logs.size_bytes "
                "WHEN excluded.size_bytes >= ingested_logs.size_bytes THEN excluded.size_bytes "
                "WHEN ? > 0 THEN ingested_logs.size_bytes + excluded.size_bytes "
                "ELSE ingested_logs.size_bytes END, "
                "ingested_at = excluded.ingested_at",
                (character_key, source_file, date_str, fhash, total_lines, has_ts_flag, int(size_bytes or 0), _utc_now(),
                 inserted),
            )

            fights_count = 0
            if rebuild and (inserted > 0 or self._fights_missing(character_key, source_file)):
                fights_count = self._rebuild_fights_locked(character_key, source_file, cname, date_str, ref)
            else:
                fc = self._conn.execute(
                    "SELECT COUNT(*) AS n FROM fights WHERE character_key = ? AND source_file = ?",
                    (character_key, source_file),
                ).fetchone()
                fights_count = int(fc["n"])
            self._conn.commit()
            return {"inserted": inserted, "skipped": skipped, "total": total_lines, "fights": fights_count}

    def _fights_missing(self, character_key, source_file):
        r = self._conn.execute(
            "SELECT COUNT(*) AS n FROM fights WHERE character_key = ? AND source_file = ?",
            (character_key, source_file),
        ).fetchone()
        return int(r["n"]) == 0

    def rebuild_fights(self, character_key, source_file, ref=None, char_name=None):
        """Deterministically rebuild derived fights, fight_participants, fight_enemies from log_events."""
        ref = self._fight_ref(ref)
        with self._lock:
            ch = self.get_character(character_key)
            cname = char_name or (ch["name"] if ch else character_key)
            lr = self._conn.execute(
                "SELECT log_date FROM ingested_logs WHERE character_key = ? AND source_file = ?",
                (character_key, source_file),
            ).fetchone()
            date_str = (lr["log_date"] if lr else None) or battle_stats.log_date_from_name(source_file)
            n = self._rebuild_fights_locked(character_key, source_file, cname, date_str, ref)
            self._conn.commit()
            return n

    def _canonical_rows_locked(self, character_key, source_file):
        """log_events of one source file once each, in log order (see canonical_log_rows)."""
        rows = self._conn.execute(
            "SELECT id, line_no, event_ts, event_type, actor, target, ability_or_spell, value, meta_json, raw_text, dedup_hash "
            "FROM log_events WHERE character_key = ? AND source_file = ? ORDER BY id ASC",
            (character_key, source_file),
        ).fetchall()
        return canonical_log_rows(character_key, source_file, rows)

    def repair_duplicated_logs(self, character_key=None, ref=None):
        """Rebuild derived fights from the canonical (deduplicated, log-ordered) lines of every log.
        Raw log_events rows are kept as stored; reads use the canonical sequence. Also corrects
        line_count to the canonical line count. Runs once per process on the first Battle Stats read,
        so fights stored by an earlier parser are refreshed. Returns the number of source files rebuilt."""
        rebuilt = 0
        ref = self._fight_ref(ref)
        with self._lock:
            if character_key:
                logs = self._conn.execute(
                    "SELECT character_key, source_file, log_date, line_count FROM ingested_logs WHERE character_key = ?",
                    (character_key,),
                ).fetchall()
            else:
                logs = self._conn.execute(
                    "SELECT character_key, source_file, log_date, line_count FROM ingested_logs"
                ).fetchall()
            for lr in logs:
                ck, sf = lr["character_key"], lr["source_file"]
                canon = self._canonical_rows_locked(ck, sf)
                # Derived fights are rebuilt for every log once per process, not only for duplicated
                # logs, so a parser change (site 1.4.1 mid-battlefield grouping) is applied to fights
                # that were stored by an earlier site version. Raw log_events rows are not changed.
                ch = self.get_character(ck)
                cname = ch["name"] if ch else ck
                date_str = lr["log_date"] or battle_stats.log_date_from_name(sf)
                self._rebuild_fights_locked(ck, sf, cname, date_str, ref)
                self._conn.execute(
                    "UPDATE ingested_logs SET line_count = ? WHERE character_key = ? AND source_file = ?",
                    (len(canon), ck, sf),
                )
                rebuilt += 1
            self._conn.commit()
        return rebuilt

    def _rebuild_fights_locked(self, character_key, source_file, char_name, date_str, ref):
        rows = self._canonical_rows_locked(character_key, source_file)
        text = "\n".join(r["raw_text"] for r in rows)
        if ref is None and not self._fights_missing(character_key, source_file):
            # No trust reference data: a rebuild would treat trusts such as Selh'teus or Ullegore as
            # enemies and merge fights. Keep the stored derived fights instead of overwriting them.
            fc = self._conn.execute(
                "SELECT COUNT(*) AS n FROM fights WHERE character_key = ? AND source_file = ?",
                (character_key, source_file),
            ).fetchone()
            return int(fc["n"])
        parsed = battle_stats.parse_log(text, char_name, ref, file_name=source_file, file_date=date_str)
        resolver = self.job_resolver(character_key)
        parsed["job"] = resolver.char_job

        # Group events by fight id
        ev_by_fight = collections.defaultdict(list)
        for e in parsed["events"]:
            ev_by_fight[e["f"]].append(e)

        # Delete existing derived rows for this (character_key, source_file)
        self._conn.execute(
            "DELETE FROM fights WHERE character_key = ? AND source_file = ?",
            (character_key, source_file),
        )

        ck = battle_stats.pkey(char_name)
        for f in parsed["fights"]:
            fjob = resolver.job_at(parsed.get("date"), f.get("start_ts"))
            f["job"] = fjob
            fevs = ev_by_fight.get(f["id"], [])
            # Store compact fight-level parsed payload so build_stats/build_curve can read directly from DB
            blob = {
                "events": fevs,
                "areas": parsed["areas"],
                "party": parsed["party"],
                "foes": parsed["foes"],
                "article": parsed["article"],
                "summoned": parsed["summoned"],
                "has_ts": parsed["has_ts"],
                "lines": parsed["lines"],
            }
            cur = self._conn.execute(
                "INSERT INTO fights "
                "(character_key, source_file, fight_no, log_date, area, bf, label, tier, kills, "
                " party_dmg, enemy_dmg, combat_events, start_ts, end_ts, char_job, trusts_json, enemies_json, parsed_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    character_key, source_file, f["id"], parsed.get("date"),
                    f.get("area"), f.get("bf"), f["label"], f["tier"],
                    int(f["kills"]), int(f["party_dmg"]), int(f["enemy_dmg"]), int(f["combat_events"]),
                    f.get("start_ts"), f.get("end_ts"), fjob,
                    json.dumps(f.get("trusts") or []),
                    json.dumps(f.get("enemies") or []),
                    json.dumps(blob, separators=(",", ":")),
                ),
            )
            fight_id = cur.lastrowid

            # Populate fight_participants (character + trusts, strictly separated by is_char)
            mstats = battle_stats._member_stats(fevs, ref)
            seen_names = set()
            for actor_name, m in mstats.items():
                is_char = 1 if battle_stats.pkey(actor_name) == ck else 0
                dnm = battle_stats.dname(actor_name, ref)
                seen_names.add(dnm)
                tref = None if is_char else battle_stats._trust_of(actor_name, ref, parsed.get("summoned"))
                job = fjob if is_char else (tref["job"] if tref else None)
                role = None if is_char else (tref["role"] if tref else None)
                self._conn.execute(
                    "INSERT INTO fight_participants "
                    "(fight_id, character_key, name, is_char, job, role, dmg, taken, healed, ws, sc, mb, deaths) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        fight_id, character_key, dnm, is_char, job, role,
                        int(m["dmg"]), int(m["taken"]), int(m["healed"]),
                        int(m["ws"]), int(m["sc"]), int(m["mb"]), int(m["ko"]),
                    ),
                )
            # Also record carried-forward trusts that had 0 combat events in this short kill
            for tname in (f.get("trusts") or []):
                if tname not in seen_names:
                    tref = battle_stats._trust_of(tname, ref, parsed.get("summoned"))
                    self._conn.execute(
                        "INSERT INTO fight_participants "
                        "(fight_id, character_key, name, is_char, job, role, dmg, taken, healed, ws, sc, mb, deaths) "
                        "VALUES (?, ?, ?, 0, ?, ?, 0, 0, 0, 0, 0, 0, 0)",
                        (fight_id, character_key, tname, tref["job"] if tref else None, tref["role"] if tref else None),
                    )

            # Populate fight_enemies
            ekills = collections.Counter(e["e"] for e in fevs if e["k"] == "defeat" and e.get("e"))
            edmg_taken = collections.Counter()
            edmg_dealt = collections.Counter()
            for e in fevs:
                if e["k"] == "dmg" and e.get("e"):
                    edmg_taken[e["e"]] += e["amt"]
                elif e["k"] == "hit" and e.get("e"):
                    edmg_dealt[e["e"]] += e["amt"]
            for ename in (f.get("enemies") or []):
                self._conn.execute(
                    "INSERT INTO fight_enemies (fight_id, character_key, name, kills, dmg_dealt, dmg_taken) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (fight_id, character_key, ename, int(ekills[ename]), int(edmg_dealt[ename]), int(edmg_taken[ename])),
                )
        return len(parsed["fights"])

    # -------------------------------------------------------------- DB-backed reads
    def list_ingested_logs(self, character_key):
        with self._lock:
            rows = self._conn.execute(
                "SELECT source_file, log_date, line_count, has_ts, size_bytes, archived_path, ingested_at "
                "FROM ingested_logs WHERE character_key = ? ORDER BY log_date DESC, source_file DESC",
                (character_key,),
            ).fetchall()
            return [
                {
                    "name": r["source_file"],
                    "date": r["log_date"],
                    "lines": int(r["line_count"]),
                    "timestamps": bool(r["has_ts"]),
                    "size": int(r["size_bytes"]),
                    "archived_path": r["archived_path"],
                    "ingested_at": r["ingested_at"],
                }
                for r in rows
            ]

    def get_parsed_logs(self, character_key, ref=None, names=None, date_from=None, date_to=None):
        """Reconstruct battle_stats.parse_log-compatible dicts directly from SQLite (no raw .log file reads)."""
        ref = self._fight_ref(ref)
        if not self._dup_repaired and ref is not None:
            # Only mark done once a rebuild with reference data ran, so a ref-less read cannot
            # use up the once-per-process rebuild and leave fights parsed without trust names.
            self._dup_repaired = True
            self.repair_duplicated_logs(ref=ref)
        with self._lock:
            ch = self.get_character(character_key)
            cname = ch["name"] if ch else character_key
            resolver = self.job_resolver(character_key)
            sql = "SELECT source_file, log_date, line_count, has_ts FROM ingested_logs WHERE character_key = ?"
            params = [character_key]
            if date_from:
                sql += " AND log_date >= ?"
                params.append(date_from)
            if date_to:
                sql += " AND log_date <= ?"
                params.append(date_to)
            sql += " ORDER BY log_date ASC, LOWER(source_file) ASC"
            log_rows = self._conn.execute(sql, params).fetchall()
            if names is not None:
                want = set(names)
                log_rows = [r for r in log_rows if r["source_file"] in want]

            out = []
            for lr in log_rows:
                sf = lr["source_file"]
                frows = self._conn.execute(
                    "SELECT fight_no, log_date, area, bf, label, tier, kills, party_dmg, enemy_dmg, "
                    "       combat_events, start_ts, end_ts, char_job, trusts_json, enemies_json, parsed_json "
                    "FROM fights WHERE character_key = ? AND source_file = ? ORDER BY fight_no ASC",
                    (character_key, sf),
                ).fetchall()
                fights = []
                events = []
                areas = []
                party = set()
                foes = set()
                article = {}
                summoned = set()
                has_ts = bool(lr["has_ts"])
                line_count = int(lr["line_count"])
                for fr in frows:
                    blob = json.loads(fr["parsed_json"] or "{}")
                    if not areas and blob.get("areas"):
                        areas = blob["areas"]
                    party.update(blob.get("party") or [])
                    foes.update(blob.get("foes") or [])
                    for k, v in (blob.get("article") or {}).items():
                        article[k] = v
                    summoned.update(blob.get("summoned") or [])
                    events.extend(blob.get("events") or [])
                    fights.append({
                        "id": int(fr["fight_no"]),
                        "area": fr["area"],
                        "bf": fr["bf"],
                        "label": fr["label"],
                        "enemies": json.loads(fr["enemies_json"] or "[]"),
                        "tier": fr["tier"],
                        "kills": int(fr["kills"]),
                        "party_dmg": int(fr["party_dmg"]),
                        "enemy_dmg": int(fr["enemy_dmg"]),
                        "combat_events": int(fr["combat_events"]),
                        "start_ts": fr["start_ts"],
                        "end_ts": fr["end_ts"],
                        "job": fr["char_job"] or resolver.char_job,
                        "trusts": json.loads(fr["trusts_json"] or "[]"),
                    })
                out.append({
                    "name": sf,
                    "date": lr["log_date"],
                    "has_ts": has_ts,
                    "lines": line_count,
                    "events": events,
                    "fights": fights,
                    "areas": areas,
                    "party": sorted(party),
                    "foes": sorted(foes),
                    "article": article,
                    "char": cname,
                    "summoned": sorted(summoned),
                    "job": resolver.char_job,
                })
            return out

    def get_timeline_log_events(self, character_key, source_files=None):
        """Return log_events relevant to Q1 DoT uptime and Magic Burst verification, grouped by source_file.
        Normalizes actor/target on read (stripping legacy 'Magic Burst! ' / 'The ' prefixes) without mutating SQLite.
        Uses the canonical (deduplicated, log-ordered) lines; line_no is the canonical position, matching the
        line numbers stored in the derived fight events."""
        with self._lock:
            if source_files is None:
                sf_list = [r["source_file"] for r in self._conn.execute(
                    "SELECT DISTINCT source_file FROM log_events WHERE character_key = ? ORDER BY source_file ASC",
                    (character_key,),
                ).fetchall()]
            else:
                sf_list = sorted(set(s for s in source_files if s))
            grouped = {}
            for sf in sf_list:
                out = []
                for pos, r in enumerate(self._canonical_rows_locked(character_key, sf), start=1):
                    rt = r["raw_text"] or ""
                    et = r["event_type"] or ""
                    if not (et in ("spell", "enfeeble", "buff", "defeat")
                            or "wears off" in rt or "disappears" in rt or "no longer poisoned" in rt
                            or "is poisoned" in rt or "Magic Burst" in rt):
                        continue
                    out.append({
                        "line_no": pos,
                        "event_ts": r["event_ts"],
                        "event_type": r["event_type"],
                        "actor": clean_entity(r["actor"]) if r["actor"] else None,
                        "target": clean_entity(r["target"]) if r["target"] else None,
                        "ability_or_spell": r["ability_or_spell"],
                        "value": r["value"],
                        "meta": json.loads(r["meta_json"] or "{}"),
                        "raw_text": rt,
                    })
                if out:
                    grouped[sf] = out
            return grouped

    # -------------------------------------------------------------- disk import + archiving
    # --------------------------------------------------------- custom_lineups
    @staticmethod
    def _row_to_custom_lineup(row):
        try:
            trusts = json.loads(row["trusts_json"])
        except Exception:
            trusts = []
        if not isinstance(trusts, list):
            trusts = []
        return {
            "id": int(row["id"]),
            "character_key": row["character_key"],
            "name": row["name"],
            "job": row["job"],
            "slug": row["slug"],
            "your_role": row["your_role"],
            "trusts": trusts,
            "notes": row["notes"] or "",
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_custom_lineups(self, character_key):
        ckey = (character_key or "").strip().lower()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, character_key, name, job, slug, your_role, trusts_json, notes, created_at, updated_at
                FROM custom_lineups
                WHERE character_key = ?
                ORDER BY updated_at DESC, id DESC
                """,
                (ckey,),
            ).fetchall()
            return [self._row_to_custom_lineup(r) for r in rows]

    def get_custom_lineup(self, character_key, lineup_id):
        ckey = (character_key or "").strip().lower()
        with self._lock:
            row = self._conn.execute(
                """
                SELECT id, character_key, name, job, slug, your_role, trusts_json, notes, created_at, updated_at
                FROM custom_lineups
                WHERE character_key = ? AND id = ?
                """,
                (ckey, int(lineup_id)),
            ).fetchone()
            return self._row_to_custom_lineup(row) if row else None

    def create_custom_lineup(self, character_key, name, job, slug, your_role, trusts, notes=""):
        ckey = (character_key or "").strip().lower()
        if not valid_character_key(ckey):
            raise ValueError("invalid character_key")
        now = _utc_now()
        trusts_s = json.dumps(list(trusts), ensure_ascii=False)
        with self._lock:
            try:
                cur = self._conn.execute(
                    """
                    INSERT INTO custom_lineups
                        (character_key, name, job, slug, your_role, trusts_json, notes, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (ckey, name, job, slug, your_role, trusts_s, notes or "", now, now),
                )
                self._conn.commit()
            except sqlite3.IntegrityError as exc:
                self._conn.rollback()
                raise ValueError("duplicate custom lineup slug for this job") from exc
            row = self._conn.execute(
                """
                SELECT id, character_key, name, job, slug, your_role, trusts_json, notes, created_at, updated_at
                FROM custom_lineups WHERE id = ?
                """,
                (cur.lastrowid,),
            ).fetchone()
            return self._row_to_custom_lineup(row)

    def update_custom_lineup(self, character_key, lineup_id, name, job, slug, your_role, trusts, notes=""):
        ckey = (character_key or "").strip().lower()
        now = _utc_now()
        trusts_s = json.dumps(list(trusts), ensure_ascii=False)
        with self._lock:
            exists = self._conn.execute(
                "SELECT id FROM custom_lineups WHERE character_key = ? AND id = ?",
                (ckey, int(lineup_id)),
            ).fetchone()
            if not exists:
                return None
            try:
                self._conn.execute(
                    """
                    UPDATE custom_lineups
                    SET name = ?, job = ?, slug = ?, your_role = ?, trusts_json = ?, notes = ?, updated_at = ?
                    WHERE character_key = ? AND id = ?
                    """,
                    (name, job, slug, your_role, trusts_s, notes or "", now, ckey, int(lineup_id)),
                )
                self._conn.commit()
            except sqlite3.IntegrityError as exc:
                self._conn.rollback()
                raise ValueError("duplicate custom lineup slug for this job") from exc
            row = self._conn.execute(
                """
                SELECT id, character_key, name, job, slug, your_role, trusts_json, notes, created_at, updated_at
                FROM custom_lineups WHERE character_key = ? AND id = ?
                """,
                (ckey, int(lineup_id)),
            ).fetchone()
            return self._row_to_custom_lineup(row) if row else None

    def delete_custom_lineup(self, character_key, lineup_id):
        ckey = (character_key or "").strip().lower()
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM custom_lineups WHERE character_key = ? AND id = ?",
                (ckey, int(lineup_id)),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def import_character_dir(self, character_key, data_dir, ref=None, char_info=None, archive_logs=True):
        """Idempotently import all *.json, bags/*.json, and logs/*.log from a character's data dir.
        Once a .log file is fully committed into SQLite with 0 errors and archive_logs=True,
        moves it into <data_dir>/logs/archive/ (never overwrites, never deletes)."""
        if not valid_character_key(character_key) or not os.path.isdir(data_dir):
            return {"snapshots": 0, "logs_imported": 0, "logs_archived": 0, "errors": []}

        cinfo = char_info if isinstance(char_info, dict) else {}
        cname = cinfo.get("name") or character_key
        self.upsert_character(
            character_key,
            name=cname,
            server=cinfo.get("server"),
            folder_name=os.path.basename(data_dir),
            meta={k: v for k, v in cinfo.items() if k not in ("key", "name", "server")},
        )

        snaps = 0
        errors = []
        # 1. Import top-level section JSONs
        for sec in sorted(SECTION_NAMES):
            p = os.path.join(data_dir, sec + ".json")
            if not os.path.isfile(p):
                continue
            try:
                with open(p, "r", encoding="utf-8") as fh:
                    payload = json.load(fh)
                self.upsert_snapshot(character_key, sec, payload, source="disk-import", char_name=cname)
                snaps += 1
            except (OSError, ValueError) as exc:
                errors.append("%s.json: %s" % (sec, exc))

        # 2. Import bags/*.json as bag:<name>
        bags_dir = os.path.join(data_dir, "bags")
        if os.path.isdir(bags_dir):
            for fn in sorted(os.listdir(bags_dir)):
                if not fn.endswith(".json"):
                    continue
                bname = fn[:-5].lower()
                sec = "bag:" + bname
                if not valid_section_name(sec):
                    continue
                p = os.path.join(bags_dir, fn)
                if not os.path.isfile(p):
                    continue
                try:
                    with open(p, "r", encoding="utf-8") as fh:
                        payload = json.load(fh)
                    self.upsert_snapshot(character_key, sec, payload, source="disk-import", char_name=cname)
                    snaps += 1
                except (OSError, ValueError) as exc:
                    errors.append("bags/%s: %s" % (fn, exc))

        # 3. Import logs/*.log (strictly top-level logs/, NOT logs/archive/)
        logs_dir = os.path.join(data_dir, "logs")
        logs_imported = 0
        logs_archived = 0
        if os.path.isdir(logs_dir):
            archive_dir = os.path.join(logs_dir, "archive")
            for fn in sorted(os.listdir(logs_dir)):
                if not battle_stats.LOG_NAME_RE.match(fn):
                    continue
                src_path = os.path.join(logs_dir, fn)
                if not os.path.isfile(src_path) or os.path.islink(src_path):
                    continue
                try:
                    with open(src_path, "rb") as _fh:
                        raw_bytes = _fh.read()
                    text = battle_stats.decode_log(raw_bytes)
                    lines = text.splitlines()
                    fdate = battle_stats.log_date_from_name(fn) or datetime.date.fromtimestamp(os.path.getmtime(src_path)).isoformat()
                    self.ingest_log_lines(
                        character_key, fn, lines, ref=ref, log_date=fdate,
                        char_name=cname, rebuild=True, base_line_no=1, size_bytes=len(raw_bytes),
                    )
                    logs_imported += 1
                    if archive_logs:
                        os.makedirs(archive_dir, exist_ok=True)
                        dest = _archive_dest_path(archive_dir, fn)
                        shutil.move(src_path, dest)
                        with self._lock:
                            self._conn.execute(
                                "UPDATE ingested_logs SET archived_path = COALESCE(archived_path, ?) WHERE character_key = ? AND source_file = ?",
                                (os.path.basename(dest), character_key, fn),
                            )
                            self._conn.commit()
                        logs_archived += 1
                except (OSError, ValueError, sqlite3.Error) as exc:
                    errors.append("logs/%s: %s" % (fn, exc))

        return {"snapshots": snaps, "logs_imported": logs_imported, "logs_archived": logs_archived, "errors": errors}

    def import_data_root(self, data_root, ref=None, archive_logs=True):
        """Auto-import every character listed in <data_root>/characters.json."""
        idx_path = os.path.join(data_root, "characters.json")
        if not os.path.isfile(idx_path):
            return {"characters": 0, "snapshots": 0, "logs_imported": 0, "logs_archived": 0, "errors": []}
        try:
            with open(idx_path, "r", encoding="utf-8") as _fh:
                idx = json.load(_fh)
        except (OSError, ValueError):
            return {"characters": 0, "snapshots": 0, "logs_imported": 0, "logs_archived": 0, "errors": ["bad characters.json"]}
        chars = idx.get("characters") if isinstance(idx, dict) else None
        if not isinstance(chars, list):
            return {"characters": 0, "snapshots": 0, "logs_imported": 0, "logs_archived": 0, "errors": []}
        tot = {"characters": 0, "snapshots": 0, "logs_imported": 0, "logs_archived": 0, "errors": []}
        real_root = os.path.realpath(data_root)
        for c in chars:
            if not isinstance(c, dict):
                continue
            key = c.get("key")
            rel = c.get("dataDir")
            if not valid_character_key(key) or not isinstance(rel, str):
                continue
            ddir = os.path.realpath(os.path.join(real_root, rel))
            if not (ddir == real_root or ddir.startswith(real_root + os.sep)) or not os.path.isdir(ddir):
                continue
            res = self.import_character_dir(key, ddir, ref=ref, char_info=c, archive_logs=archive_logs)
            tot["characters"] += 1
            tot["snapshots"] += res["snapshots"]
            tot["logs_imported"] += res["logs_imported"]
            tot["logs_archived"] += res["logs_archived"]
            tot["errors"].extend(res["errors"])
        return tot


# ------------------------------------------------------------------ per-character DB manager (v1.1.0)
_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_ .-]{0,63}$")


def _safe_within(root_real, candidate):
    try:
        cand_real = os.path.realpath(candidate)
        return os.path.commonpath([root_real, cand_real]) == root_real and cand_real != root_real
    except ValueError:
        return False


def _clean_db_stem(name, fallback):
    raw = (name or "").strip()
    if raw and _SAFE_SEGMENT_RE.match(raw) and "/" not in raw and "\\" not in raw and ".." not in raw:
        return raw
    return fallback


class CharacterDBManager:
    """Manages one SQLite DB per character at <dataRoot>/<Name>-data/<Name>.db."""

    def __init__(self, data_root):
        self._data_root = os.path.realpath(os.path.abspath(data_root))
        os.makedirs(self._data_root, exist_ok=True)
        self._lock = threading.RLock()
        self._dbs = {}
        self._paths = {}
        self.default_ref = None

    def set_default_ref(self, ref):
        """Reference data for fight rebuilds when a caller passes no ref (applied to every character DB)."""
        if not ref:
            return
        self.default_ref = ref
        with self._lock:
            for db in self._dbs.values():
                db.set_default_ref(ref)

    def _apply_default_ref(self, db):
        if self.default_ref is not None:
            db.set_default_ref(self.default_ref)
        return db
        self.discover_dbs()

    @property
    def data_root(self):
        return self._data_root

    def close(self):
        with self._lock:
            for db in self._dbs.values():
                try:
                    db.close()
                except Exception:
                    pass
            self._dbs.clear()

    def _safe_char_dir(self, folder_name):
        if not isinstance(folder_name, str) or not folder_name.strip():
            return None
        fn = folder_name.strip()
        if "/" in fn or "\\" in fn or ".." in fn or not _SAFE_SEGMENT_RE.match(fn):
            return None
        cand = os.path.join(self._data_root, fn)
        if os.path.islink(cand):
            return None
        if os.path.exists(cand) and not _safe_within(self._data_root, cand):
            return None
        return cand

    def db_path_for(self, character_key, name=None, folder_name=None):
        ckey = (character_key or "").strip().lower()
        if not valid_character_key(ckey):
            raise ValueError("invalid character_key")
        with self._lock:
            if ckey in self._paths:
                return self._paths[ckey]
        stem = _clean_db_stem(name, None)
        if not stem and isinstance(folder_name, str) and folder_name.endswith("-data"):
            stem = _clean_db_stem(folder_name[:-5], None)
        if not stem:
            stem = _clean_db_stem(ckey.capitalize(), ckey)
        folder = folder_name if (isinstance(folder_name, str) and self._safe_char_dir(folder_name)) else (stem + "-data")
        cdir = self._safe_char_dir(folder)
        if not cdir:
            raise ValueError("unsafe character data folder")
        db_file = os.path.join(cdir, stem + ".db")
        if os.path.islink(db_file):
            raise ValueError("refusing symlink db path")
        return db_file

    def discover_dbs(self):
        """Scan <dataRoot>/*-data/*.db and register any per-character DBs."""
        with self._lock:
            try:
                entries = sorted(os.listdir(self._data_root))
            except OSError:
                return
            for fn in entries:
                if not fn.endswith("-data"):
                    continue
                cdir = self._safe_char_dir(fn)
                if not cdir or not os.path.isdir(cdir):
                    continue
                stem = fn[:-5]
                expected = os.path.join(cdir, stem + ".db")
                candidates = []
                if os.path.isfile(expected) and not os.path.islink(expected):
                    candidates.append(expected)
                else:
                    try:
                        for sub in sorted(os.listdir(cdir)):
                            if sub.endswith(".db") and not os.path.islink(os.path.join(cdir, sub)):
                                candidates.append(os.path.join(cdir, sub))
                    except OSError:
                        continue
                for dbp in candidates:
                    if not _safe_within(self._data_root, dbp):
                        continue
                    key = stem.lower()
                    if not valid_character_key(key):
                        continue
                    if key not in self._paths:
                        self._paths[key] = dbp

    def get_db(self, character_key, create=False, name=None, folder_name=None):
        ckey = (character_key or "").strip().lower()
        if not valid_character_key(ckey):
            return None
        with self._lock:
            if ckey in self._dbs:
                return self._dbs[ckey]
            self.discover_dbs()
            if ckey in self._paths and os.path.isfile(self._paths[ckey]):
                db = self._apply_default_ref(CharacterDB(self._paths[ckey]))
                self._dbs[ckey] = db
                return db
            if not create:
                return None
            dbp = self.db_path_for(ckey, name=name, folder_name=folder_name)
            os.makedirs(os.path.dirname(dbp), exist_ok=True)
            if not _safe_within(self._data_root, os.path.dirname(dbp)):
                raise ValueError("character dir escapes dataRoot")
            db = self._apply_default_ref(CharacterDB(dbp))
            self._paths[ckey] = dbp
            self._dbs[ckey] = db
            return db

    def migrate_from_legacy_db(self, legacy_path=None):
        """One-time migration from legacy <dataRoot>/character_data.db into <Name>-data/<Name>.db (read-only on legacy)."""
        lpath = legacy_path or os.path.join(self._data_root, "character_data.db")
        if not os.path.isfile(lpath) or os.path.islink(lpath):
            return {"legacy_exists": False, "migrated": [], "skipped": []}
        uri = "file:" + os.path.abspath(lpath).replace("?", "%3F") + "?mode=ro"
        src = sqlite3.connect(uri, uri=True)
        src.row_factory = sqlite3.Row
        migrated = []
        skipped = []
        try:
            chars = src.execute("SELECT * FROM characters ORDER BY character_key").fetchall()
            for ch in chars:
                ckey = ch["character_key"]
                cname = ch["name"] or ckey
                folder = ch["folder_name"] or (cname + "-data")
                if not valid_character_key(ckey):
                    continue
                dbp = self.db_path_for(ckey, name=cname, folder_name=folder)
                if os.path.isfile(dbp):
                    skipped.append({"character_key": ckey, "db_path": dbp})
                    with self._lock:
                        self._paths[ckey] = dbp
                    continue
                os.makedirs(os.path.dirname(dbp), exist_ok=True)
                dst = self._apply_default_ref(CharacterDB(dbp))
                try:
                    counts = self._copy_character_rows(src, dst, ckey)
                    migrated.append({"character_key": ckey, "db_path": dbp, "counts": counts})
                    with self._lock:
                        self._paths[ckey] = dbp
                        self._dbs[ckey] = dst
                except Exception:
                    dst.close()
                    for suffix in ("", "-wal", "-shm"):
                        p = dbp + suffix
                        if os.path.exists(p):
                            try:
                                os.unlink(p)
                            except OSError:
                                pass
                    raise
        finally:
            src.close()
        return {"legacy_exists": True, "migrated": migrated, "skipped": skipped}

    @staticmethod
    def _copy_character_rows(src, dst, ckey):
        with dst._lock:
            conn = dst._conn
            with conn:
                c_rows = src.execute("SELECT * FROM characters WHERE character_key = ?", (ckey,)).fetchall()
                for r in c_rows:
                    conn.execute(
                        "INSERT OR REPLACE INTO characters(character_key, name, server, folder_name, created_at, updated_at, meta_json) "
                        "VALUES(?,?,?,?,?,?,?)",
                        (r["character_key"], r["name"], r["server"], r["folder_name"],
                         r["created_at"], r["updated_at"], r["meta_json"]),
                    )
                s_rows = src.execute("SELECT * FROM section_snapshots WHERE character_key = ?", (ckey,)).fetchall()
                for r in s_rows:
                    conn.execute(
                        "INSERT OR REPLACE INTO section_snapshots(character_key, section, captured_at, source, sha256, payload_json, updated_at) "
                        "VALUES(?,?,?,?,?,?,?)",
                        (r["character_key"], r["section"], r["captured_at"], r["source"],
                         r["sha256"], r["payload_json"], r["updated_at"]),
                    )
                h_rows = src.execute("SELECT * FROM section_history WHERE character_key = ? ORDER BY id", (ckey,)).fetchall()
                for r in h_rows:
                    conn.execute(
                        "INSERT INTO section_history(character_key, section, captured_at, source, sha256, payload_json, recorded_at) "
                        "VALUES(?,?,?,?,?,?,?)",
                        (r["character_key"], r["section"], r["captured_at"], r["source"],
                         r["sha256"], r["payload_json"], r["recorded_at"]),
                    )
                il_rows = src.execute("SELECT * FROM ingested_logs WHERE character_key = ?", (ckey,)).fetchall()
                for r in il_rows:
                    conn.execute(
                        "INSERT OR REPLACE INTO ingested_logs(character_key, source_file, log_date, sha256, line_count, has_ts, size_bytes, archived_path, ingested_at) "
                        "VALUES(?,?,?,?,?,?,?,?,?)",
                        (r["character_key"], r["source_file"], r["log_date"], r["sha256"],
                         r["line_count"], r["has_ts"], r["size_bytes"], r["archived_path"], r["ingested_at"]),
                    )
                le_rows = src.execute("SELECT * FROM log_events WHERE character_key = ? ORDER BY id", (ckey,)).fetchall()
                conn.executemany(
                    "INSERT OR IGNORE INTO log_events("
                    "character_key, event_ts, event_date, source_file, line_no, dedup_hash, zone, "
                    "main_job, sub_job, event_type, actor, target, ability_or_spell, value, meta_json, raw_text"
                    ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    [
                        (r["character_key"], r["event_ts"], r["event_date"], r["source_file"],
                         r["line_no"], r["dedup_hash"], r["zone"], r["main_job"], r["sub_job"],
                         r["event_type"], r["actor"], r["target"], r["ability_or_spell"],
                         r["value"], r["meta_json"], r["raw_text"])
                        for r in le_rows
                    ],
                )
                f_rows = src.execute("SELECT * FROM fights WHERE character_key = ? ORDER BY id", (ckey,)).fetchall()
                id_map = {}
                for r in f_rows:
                    cur = conn.execute(
                        "INSERT INTO fights("
                        "character_key, source_file, fight_no, log_date, area, bf, label, tier, "
                        "kills, party_dmg, enemy_dmg, combat_events, start_ts, end_ts, char_job, "
                        "trusts_json, enemies_json, parsed_json"
                        ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (r["character_key"], r["source_file"], r["fight_no"], r["log_date"],
                         r["area"], r["bf"], r["label"], r["tier"], r["kills"], r["party_dmg"],
                         r["enemy_dmg"], r["combat_events"], r["start_ts"], r["end_ts"],
                         r["char_job"], r["trusts_json"], r["enemies_json"], r["parsed_json"]),
                    )
                    id_map[r["id"]] = cur.lastrowid
                fp_rows = src.execute(
                    "SELECT fp.* FROM fight_participants fp JOIN fights f ON fp.fight_id = f.id "
                    "WHERE f.character_key = ? ORDER BY fp.id",
                    (ckey,),
                ).fetchall()
                conn.executemany(
                    "INSERT INTO fight_participants("
                    "fight_id, character_key, name, is_char, job, role, dmg, taken, healed, ws, sc, mb, deaths"
                    ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    [
                        (id_map[r["fight_id"]], r["character_key"], r["name"], r["is_char"],
                         r["job"], r["role"], r["dmg"], r["taken"], r["healed"],
                         r["ws"], r["sc"], r["mb"], r["deaths"])
                        for r in fp_rows
                    ],
                )
                fe_rows = src.execute(
                    "SELECT fe.* FROM fight_enemies fe JOIN fights f ON fe.fight_id = f.id "
                    "WHERE f.character_key = ? ORDER BY fe.id",
                    (ckey,),
                ).fetchall()
                conn.executemany(
                    "INSERT INTO fight_enemies("
                    "fight_id, character_key, name, kills, dmg_dealt, dmg_taken"
                    ") VALUES(?,?,?,?,?,?)",
                    [
                        (id_map[r["fight_id"]], r["character_key"], r["name"],
                         r["kills"], r["dmg_dealt"], r["dmg_taken"])
                        for r in fe_rows
                    ],
                )
            expected = {
                "characters": len(c_rows),
                "section_snapshots": len(s_rows),
                "section_history": len(h_rows),
                "ingested_logs": len(il_rows),
                "log_events": len(le_rows),
                "fights": len(f_rows),
                "fight_participants": len(fp_rows),
                "fight_enemies": len(fe_rows),
            }
            actual = {t: conn.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in expected}
            if actual != expected:
                raise RuntimeError("Migration count mismatch for %s: expected=%s actual=%s" % (ckey, expected, actual))
            return actual

    def import_data_root(self, data_root=None, ref=None, archive_logs=True):
        root = os.path.realpath(os.path.abspath(data_root)) if data_root else self._data_root
        mig = self.migrate_from_legacy_db(os.path.join(root, "character_data.db"))
        totals = {"characters": 0, "snapshots": 0, "logs_imported": 0, "logs_archived": 0,
                  "errors": [], "migrated": mig["migrated"]}
        seen_keys = set()
        idx_path = os.path.join(root, "characters.json")
        if os.path.isfile(idx_path):
            try:
                with open(idx_path, "r", encoding="utf-8") as fh:
                    idx = json.load(fh)
                for c in idx.get("characters") or []:
                    if not isinstance(c, dict):
                        continue
                    ckey = (c.get("key") or "").strip().lower()
                    ddir_name = c.get("dataDir")
                    if not valid_character_key(ckey) or not isinstance(ddir_name, str):
                        continue
                    ddir = self._safe_char_dir(ddir_name)
                    if not ddir or not os.path.isdir(ddir):
                        continue
                    db = self.get_db(ckey, create=True, name=c.get("name"), folder_name=ddir_name)
                    r = db.import_character_dir(ckey, ddir, ref=ref, char_info=c, archive_logs=archive_logs)
                    seen_keys.add(ckey)
                    totals["characters"] += 1
                    totals["snapshots"] += r["snapshots"]
                    totals["logs_imported"] += r["logs_imported"]
                    totals["logs_archived"] += r["logs_archived"]
                    totals["errors"].extend(r["errors"])
            except (OSError, ValueError) as exc:
                totals["errors"].append("characters.json: %s" % exc)

        try:
            entries = sorted(os.listdir(root))
        except OSError:
            entries = []
        for fn in entries:
            if not fn.endswith("-data"):
                continue
            ddir = self._safe_char_dir(fn)
            if not ddir or not os.path.isdir(ddir):
                continue
            cname = fn[:-5]
            ckey = cname.lower()
            if not valid_character_key(ckey) or ckey in seen_keys:
                continue
            db = self.get_db(ckey, create=True, name=cname, folder_name=fn)
            r = db.import_character_dir(ckey, ddir, ref=ref, char_info={"name": cname, "dataDir": fn}, archive_logs=archive_logs)
            seen_keys.add(ckey)
            totals["characters"] += 1
            totals["snapshots"] += r["snapshots"]
            totals["logs_imported"] += r["logs_imported"]
            totals["logs_archived"] += r["logs_archived"]
            totals["errors"].extend(r["errors"])
        return totals

    def import_character_dir(self, character_key, data_dir, ref=None, char_info=None, archive_logs=True):
        cinfo = char_info if isinstance(char_info, dict) else {}
        db = self.get_db(character_key, create=True, name=cinfo.get("name"), folder_name=os.path.basename(data_dir))
        return db.import_character_dir(character_key, data_dir, ref=ref, char_info=char_info, archive_logs=archive_logs)

    def list_characters(self):
        self.discover_dbs()
        with self._lock:
            keys = list(self._paths.keys())
        out = []
        for k in keys:
            db = self.get_db(k, create=False)
            if not db:
                continue
            summary = db.character_summary(k)
            if summary:
                out.append(summary)
        out.sort(key=lambda c: (c.get("updatedAt") or "", (c.get("name") or "").lower()), reverse=True)
        return out

    def get_character(self, character_key):
        db = self.get_db(character_key, create=False)
        return db.get_character(character_key.strip().lower()) if db else None

    def character_summary(self, character_key):
        db = self.get_db(character_key, create=False)
        return db.character_summary(character_key.strip().lower()) if db else None

    def upsert_character(self, character_key, name=None, server=None, folder_name=None, meta=None):
        db = self.get_db(character_key, create=True, name=name, folder_name=folder_name)
        return db.upsert_character(character_key.strip().lower(), name=name, server=server, folder_name=folder_name, meta=meta)

    def upsert_snapshot(self, character_key, section, payload, captured_at=None, source=None, char_name=None):
        ckey = character_key.strip().lower()
        if isinstance(payload, dict) and isinstance(payload.get("character"), dict):
            char_name = char_name or payload["character"].get("name")
        db = self.get_db(ckey, create=True, name=char_name)
        return db.upsert_snapshot(ckey, section, payload, captured_at=captured_at, source=source, char_name=char_name)

    def get_snapshot(self, character_key, section):
        db = self.get_db(character_key, create=False)
        return db.get_snapshot(character_key.strip().lower(), section) if db else None

    def get_snapshot_payload(self, character_key, section):
        db = self.get_db(character_key, create=False)
        return db.get_snapshot_payload(character_key.strip().lower(), section) if db else None

    def list_snapshots(self, character_key):
        db = self.get_db(character_key, create=False)
        return db.list_snapshots(character_key.strip().lower()) if db else []

    def list_section_entries(self, character_key):
        db = self.get_db(character_key, create=False)
        return db.list_section_entries(character_key.strip().lower()) if db else []

    def job_resolver(self, character_key):
        ckey = character_key.strip().lower()
        db = self.get_db(ckey, create=False)
        return db.job_resolver(ckey) if db else _DbJobResolver(None, None)

    def ingest_log_lines(self, character_key, source_file, lines, *args, **kwargs):
        ckey = character_key.strip().lower()
        db = self.get_db(ckey, create=True, name=kwargs.get("char_name"))
        return db.ingest_log_lines(ckey, source_file, lines, *args, **kwargs)

    def list_ingested_logs(self, character_key):
        db = self.get_db(character_key, create=False)
        return db.list_ingested_logs(character_key.strip().lower()) if db else []

    def get_parsed_logs(self, character_key, ref=None, names=None, date_from=None, date_to=None):
        db = self.get_db(character_key, create=False)
        return db.get_parsed_logs(character_key.strip().lower(), ref=ref, names=names,
                                  date_from=date_from, date_to=date_to) if db else []

    def get_timeline_log_events(self, character_key, source_files=None):
        db = self.get_db(character_key, create=False)
        return db.get_timeline_log_events(character_key.strip().lower(), source_files=source_files) if db else {}

    def rebuild_fights(self, character_key, source_file, ref=None, char_name=None):
        db = self.get_db(character_key, create=False)
        return db.rebuild_fights(character_key.strip().lower(), source_file, ref=ref, char_name=char_name) if db else 0

    def list_custom_lineups(self, character_key):
        ckey = character_key.strip().lower()
        db = self.get_db(ckey, create=False)
        return db.list_custom_lineups(ckey) if db else []

    def get_custom_lineup(self, character_key, lineup_id):
        ckey = character_key.strip().lower()
        db = self.get_db(ckey, create=False)
        return db.get_custom_lineup(ckey, lineup_id) if db else None

    def create_custom_lineup(self, character_key, name, job, slug, your_role, trusts, notes=""):
        ckey = character_key.strip().lower()
        db = self.get_db(ckey, create=False)
        if not db:
            raise LookupError("unknown character")
        return db.create_custom_lineup(ckey, name, job, slug, your_role, trusts, notes=notes)

    def update_custom_lineup(self, character_key, lineup_id, name, job, slug, your_role, trusts, notes=""):
        ckey = character_key.strip().lower()
        db = self.get_db(ckey, create=False)
        return db.update_custom_lineup(ckey, lineup_id, name, job, slug, your_role, trusts, notes=notes) if db else None

    def delete_custom_lineup(self, character_key, lineup_id):
        ckey = character_key.strip().lower()
        db = self.get_db(ckey, create=False)
        return db.delete_custom_lineup(ckey, lineup_id) if db else False

    def get_revision(self, character_key):
        db = self.get_db(character_key, create=False)
        return db.get_revision(character_key.strip().lower()) if db else None

    def get_all_revision(self):
        self.discover_dbs()
        with self._lock:
            keys = sorted(self._paths.keys())
        h = hashlib.sha1()
        for k in keys:
            db = self.get_db(k, create=False)
            if db:
                h.update(k.encode("utf-8"))
                h.update(b":")
                h.update(db.get_revision(k).encode("utf-8"))
                h.update(b"\n")
        return h.hexdigest()[:16]
