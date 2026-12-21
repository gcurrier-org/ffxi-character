# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Shared test helpers for Battle Stats (site 0.10.0): a throw-away data root with one character and synthetic or real Logger logs."""
import json
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
FIX = os.path.join(HERE, "fixtures", "data")
REAL_LOG = os.path.join(HERE, "fixtures", "logs", "Scratcht_2026.12.20.log")


def _load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _dump(obj, p):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)


def make_root(dst, name="Scratcht", job="RDM", status_day="2026-12-20"):
    """dst/characters.json + dst/<name>-data (copied from the Testchar fixture, renamed). Returns the data dir path."""
    os.makedirs(dst, exist_ok=True)
    ddir = os.path.join(dst, "%s-data" % name)
    shutil.copytree(os.path.join(FIX, "Testchar-data"), ddir, ignore=shutil.ignore_patterns("notes"))
    idx = _load(os.path.join(FIX, "characters.json"))
    c = idx["characters"][0]
    c.update({"key": name.lower(), "name": name, "dataDir": "%s-data" % name, "manifest": "%s-data/manifest.json" % name})
    c["mainJob"] = {"abbr": job, "id": 5, "level": 99, "name": "Red Mage"}
    c["subJob"] = {"abbr": "WHM", "id": 3, "level": 49, "name": "White Mage"}
    _dump(idx, os.path.join(dst, "characters.json"))
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    mp = os.path.join(ddir, "manifest.json")
    man = _load(mp)
    man["updatedAt"] = now
    for f in man.get("files", []):
        if isinstance(f, dict):
            f["status"] = "ok"
    _dump(man, mp)
    st_path = os.path.join(ddir, "status.json")
    st = _load(st_path)
    st["character"] = {"key": name.lower(), "name": name}
    st["mainJob"] = {"abbr": job, "id": 5, "level": 99, "name": "Red Mage"}
    st["subJob"] = {"abbr": "WHM", "id": 3, "level": 49, "name": "White Mage"}
    st["updatedAt"] = status_day + "T23:30:25+01:00"
    st["vitals"]["capturedAt"] = status_day + "T23:30:25+01:00"
    _dump(st, st_path)
    return ddir


def free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(root, port=None, timeout=60.0):
    """Start site/server/server.py on 127.0.0.1 against root. Returns (process, base url). Caller must terminate it."""
    import subprocess, sys, time, urllib.request
    port = port or free_port()
    proc = subprocess.Popen([sys.executable, os.path.join(SITE, "server", "server.py"), "--port", str(port), "--data-root", root, "--no-browser"],
                            cwd=SITE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = "http://127.0.0.1:%d" % port
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(base + "/data/characters.json", timeout=2) as r:
                if r.status == 200:
                    return proc, base
        except Exception:
            time.sleep(0.2)
    proc.terminate()
    raise RuntimeError("server did not start")


def put_history(ddir, rows, as_text=None):
    """<Name>-data/job_history.json as CharacterInfo 0.4.0 writes it. rows: [(iso timestamp, main abbr, trigger)] (sub job fixed to WHM 49)."""
    ids = {"RDM": 5, "WHM": 3, "BLM": 4, "WAR": 1}
    entries = [{"timestamp": ts, "mainJob": {"abbr": a, "id": ids[a], "level": 99}, "subJob": {"abbr": "WHM", "id": 3, "level": 49}, "trigger": trig} for ts, a, trig in rows]
    doc = {"schemaVersion": "0.2", "section": "job_history", "updatedAt": rows[-1][0] if rows else None, "character": {"name": "Testchar", "key": "testchar"},
           "generator": {"addon": "CharacterInfo", "version": "0.4.0"}, "entries": entries}
    path = os.path.join(ddir, "job_history.json")
    with open(path, "w", encoding="utf-8") as f:
        f.write(as_text if as_text is not None else json.dumps(doc, indent=2))
    return path


def put_log(ddir, fname, text=None, data=None):
    os.makedirs(os.path.join(ddir, "logs"), exist_ok=True)
    p = os.path.join(ddir, "logs", fname)
    if data is None:
        data = text.encode("utf-8")
    with open(p, "wb") as f:
        f.write(data)
    return p


def add_timestamps(text, start="19:00:00", step=2):
    """Prefix every line with a Windower '[HH:MM:SS] ' stamp, +step seconds per line (test data, not game data)."""
    h, m, s = [int(x) for x in start.split(":")]
    t = h * 3600 + m * 60 + s
    out = []
    for line in text.replace("\r", "").split("\n"):
        if line == "":
            out.append(line)
            continue
        out.append("[%02d:%02d:%02d] %s" % ((t // 3600) % 24, (t // 60) % 60, t % 60, line))
        t += step
    return "\r\n".join(out)
