# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
"""Folder upload / mkdir against a copy of the pre-folder server (lineups-era, 22:29).
The new Notes JS must show the server's real reason, not claim the page address is wrong."""
import importlib.util, json, os, shutil, sys, tempfile, threading
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
OLD_PY = os.path.join(HERE, "fixtures", "old_server_lineups.py")

results = []

def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))


def load_old_server():
    spec = importlib.util.spec_from_file_location("old_server_lineups", OLD_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def start_server():
    old = load_old_server()
    tmp = tempfile.mkdtemp(prefix="ffxisite-old-notes-")
    root = os.path.join(tmp, "FFXI-Character")
    os.makedirs(os.path.join(root, "site"))
    shutil.copytree(os.path.join(SITE, "web"), os.path.join(root, "site", "web"))
    src_root = os.path.join(HERE, "fixtures", "data")   # fictional Testchar (the release examples/ data)
    shutil.copy(os.path.join(src_root, "characters.json"), root)
    shutil.copytree(os.path.join(src_root, "Testchar-data"), os.path.join(root, "Testchar-data"),
                    ignore=shutil.ignore_patterns("notes"))
    cfg_path = os.path.join(root, "site", "server-config.json")
    with open(cfg_path, "w") as f:
        json.dump({"host": "127.0.0.1", "port": 0, "dataRoot": "..", "webRoot": "web",
                   "maxUploadBytes": 1024 * 64}, f)
    cfg = old.load_config(cfg_path)
    srv = old.make_server(cfg)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, tmp


def main():
    srv, tmp = start_server()
    base = f"http://127.0.0.1:{srv.port}"
    try:
        # Direct probe of what the old server returns for a mkdir-style PUT (the earlier maps folder-upload case).
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
        body = b""
        headers = {
            "Host": f"127.0.0.1:{srv.port}",
            "Origin": f"http://127.0.0.1:{srv.port}",
            "X-FFXI-Site": "1",
            "Content-Length": "0",
        }
        conn.request("PUT", "/api/notes/testchar/maps?mkdir=1", body=body, headers=headers)
        r = conn.getresponse()
        raw = r.read()
        conn.close()
        check("old server: mkdir of a bare folder name is 415 file type not allowed",
              r.status == 415 and b"file type not allowed" in raw,
              f"{r.status} {raw}")

        conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
        conn.request("PUT", "/api/notes/testchar/maps/east.md", body=b"x", headers={
            "Host": f"127.0.0.1:{srv.port}",
            "Origin": f"http://127.0.0.1:{srv.port}",
            "X-FFXI-Site": "1",
            "Content-Length": "1",
        })
        r2 = conn.getresponse()
        raw2 = r2.read()
        conn.close()
        check("old server: a nested folder path is 400 bad filename",
              r2.status == 400 and b"bad filename" in raw2,
              f"{r2.status} {raw2}")

        with sync_playwright() as p:
            b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 1280, "height": 800})
            pg = ctx.new_page()
            pg.goto(base + "/notes.html?c=testchar", wait_until="networkidle")
            pg.click("#note-new-folder")
            pg.fill("#note-new-folder-name", "maps")
            pg.click("#note-new-folder-create")
            pg.wait_for_selector(".msg.err", timeout=8000)
            text = pg.inner_text("[role=status]")
            # site-errors.js says "out of date" only when the response proves it (version header, or 404/405 from
            # the old stdlib server); a 415 is shown verbatim (same rule as site-errors.test.mjs).
            check("old server UI: mkdir shows the server's own reason (415 file type not allowed)",
                  "maps: not added: 415 file type not allowed" in text, text)
            check("old server UI: does not claim the page address is wrong when it matches",
                  "isn't this site's address" not in text, text)
            pg.close()
            b.close()
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [n for n, ok, d in results if not ok]
    for n, ok, d in results:
        print(("PASS " if ok else "FAIL ") + n + (f" — {d}" if (d and not ok) else ""))
    print(f"notes old-server e2e: {len(results) - len(failed)}/{len(results)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
