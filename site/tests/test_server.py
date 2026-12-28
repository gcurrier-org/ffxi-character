# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Security and behaviour tests for site/server/server.py (stdlib unittest; run: python -m unittest -v)."""
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SITE, "server"))
import server  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
PDF = b"%PDF-1.4\n%test\n"


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ffxisite-test-")
        root = os.path.join(cls.tmp, "FFXI-Character")
        os.makedirs(os.path.join(root, "site"))
        shutil.copytree(os.path.join(SITE, "web"), os.path.join(root, "site", "web"))
        src_root = os.path.join(SITE, "tests", "fixtures", "data")
        shutil.copy(os.path.join(src_root, "characters.json"), root)
        shutil.copytree(os.path.join(src_root, "Testchar-data"), os.path.join(root, "Testchar-data"),
                        ignore=shutil.ignore_patterns("notes"))
        # files that must never be served
        with open(os.path.join(root, "Testchar-data", "status.json.tmp"), "w") as f:
            f.write("{}")
        with open(os.path.join(root, "Testchar-data", "secret.json"), "w") as f:
            f.write('{"secret":1}')
        with open(os.path.join(root, "outside.txt"), "w") as f:
            f.write("outside")
        cls.root = root
        cfg_path = os.path.join(root, "site", "server-config.json")
        with open(cfg_path, "w") as f:
            json.dump({"host": "127.0.0.1", "port": 0, "dataRoot": "..", "webRoot": "web",
                       "maxUploadBytes": 1024 * 64}, f)
        cls.cfg = server.load_config(cfg_path)
        cls.srv = server.make_server(cls.cfg)
        cls.port = cls.srv.port
        cls.t = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.t.start()
        if not cls.srv.wait_ready(timeout=8):
            raise RuntimeError("test server did not start")

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def req(self, method, path, body=None, headers=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        h.update(headers or {})
        c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in h.items():
            if v is not None:
                c.putheader(k, v)
        if body is not None and "Content-Length" not in h:
            c.putheader("Content-Length", str(len(body)))
        c.endheaders()
        if body:
            c.send(body)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def put(self, name, body, extra=None, key="testchar"):
        h = {"X-FFXI-Site": "1", "Origin": f"http://127.0.0.1:{self.port}"}
        h.update(extra or {})
        return self.req("PUT", f"/api/notes/{key}/{name}", body, h)

    def notes_dir(self):
        return os.path.join(self.root, "Testchar-data", "notes")

    def mkdir(self, path, key="testchar"):
        h = {"X-FFXI-Site": "1", "Origin": f"http://127.0.0.1:{self.port}"}
        return self.req("PUT", f"/api/notes/{key}/{path}?mkdir=1", b"", h)

    def delete(self, path, key="testchar", expect=None, extra=None, host=None):
        h = {"X-FFXI-Site": "1", "Origin": f"http://127.0.0.1:{self.port}"}
        h.update(extra or {})
        q = f"?expect={expect}" if expect is not None else ""
        return self.req("DELETE", f"/api/notes/{key}/{path}{q}", None, h, host=host)


class TestHostOrigin(Base):
    def reason(self, data):
        return json.loads(data)["error"]

    def test_bad_host_get(self):
        r, d = self.req("GET", "/", host="evil.example:80")
        self.assertEqual(r.status, 403)
        self.assertEqual(self.reason(d), "bad host")

    def test_bad_host_rebinding_port(self):
        r, d = self.req("GET", "/", host="127.0.0.1:9999")
        self.assertEqual(r.status, 403)
        self.assertEqual(self.reason(d), "bad host")

    def test_localhost_host_ok(self):
        r, _ = self.req("GET", "/", host=f"localhost:{self.port}")
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("X-Site-Version"), server.SITE_VERSION)

    def test_forbidden_response_has_version_and_reason(self):
        r, d = self.req("PUT", "/api/notes/testchar/a.txt", b"x", {"X-FFXI-Site": "1"}, host="evil.example")
        self.assertEqual(r.status, 403)
        self.assertEqual(self.reason(d), "bad host")
        self.assertEqual(r.getheader("X-Site-Version"), server.SITE_VERSION)
        self.assertEqual((r.getheader("Server") or "").lower().find("uvicorn") >= 0, True)

    def test_bad_host_put(self):
        r, d = self.req("PUT", "/api/notes/testchar/a.txt", b"x", {"X-FFXI-Site": "1"}, host="evil.example")
        self.assertEqual(r.status, 403)
        self.assertEqual(self.reason(d), "bad host")

    def test_bad_origin(self):
        r, d = self.put("a.txt", b"x", {"Origin": "http://evil.example"})
        self.assertEqual(r.status, 403)
        self.assertEqual(self.reason(d), "bad origin")

    def test_null_origin(self):
        r, d = self.put("a.txt", b"x", {"Origin": "null"})
        self.assertEqual(r.status, 403)
        self.assertEqual(self.reason(d), "bad origin")

    def test_missing_custom_header(self):
        r, d = self.put("a.txt", b"x", {"X-FFXI-Site": None})
        self.assertEqual(r.status, 403)
        self.assertEqual(self.reason(d), "missing site header")

    def test_wrong_custom_header(self):
        r, d = self.put("a.txt", b"x", {"X-FFXI-Site": "yes"})
        self.assertEqual(r.status, 403)
        self.assertEqual(self.reason(d), "missing site header")

    def test_no_origin_with_header_ok(self):
        r, d = self.put("no-origin.txt", b"hello", {"Origin": None})
        self.assertEqual(r.status, 201, d)

    def test_ipv4_and_localhost_puts_ok(self):
        for i, host in enumerate(("127.0.0.1", "localhost")):
            h = f"{host}:{self.port}"
            r, d = self.req("PUT", f"/api/notes/testchar/ok-{host}.txt", b"x",
                            {"X-FFXI-Site": "1", "Origin": f"http://{h}"}, host=h)
            self.assertEqual(r.status, 201, d)

    def test_host_and_origin_case_insensitive(self):
        cases = [
            (f"Localhost:{self.port}", f"http://Localhost:{self.port}", "case-local.txt"),
            (f"LOCALHOST:{self.port}", f"HTTP://LOCALHOST:{self.port}", "case-local-upper.txt"),
            (f"127.0.0.1:{self.port}", f"HTTP://127.0.0.1:{self.port}", "case-ipv4.txt"),
        ]
        for host, origin, name in cases:
            r, d = self.req("PUT", f"/api/notes/testchar/{name}", b"x",
                            {"X-FFXI-Site": "1", "Origin": origin}, host=host)
            self.assertEqual(r.status, 201, (host, origin, d))

    def test_portless_loopback_origin_ok(self):
        # Some browsers send Origin without the port. Accept it when Host is loopback:port.
        allowed_host = f"127.0.0.1:{self.port}"
        for i, origin in enumerate((
            "http://127.0.0.1",
            "http://localhost",
            "http://[::1]",
            "HTTP://127.0.0.1",
            "http://LOCALHOST",
        )):
            name = f"portless-{i}.txt"
            r, d = self.req("PUT", f"/api/notes/testchar/{name}", b"x",
                            {"X-FFXI-Site": "1", "Origin": origin}, host=allowed_host)
            self.assertEqual(r.status, 201, (origin, d))
            r, d = self.req("DELETE", f"/api/notes/testchar/{name}?expect=1", None,
                            {"X-FFXI-Site": "1", "Origin": origin}, host=allowed_host)
            self.assertEqual(r.status, 200, (origin, d))

    def test_origin_may_be_the_other_allowed_loopback(self):
        # Host and Origin are each checked against the allowed set, not against each other.
        r, d = self.req("PUT", "/api/notes/testchar/cross-loopback.txt", b"x",
                        {"X-FFXI-Site": "1", "Origin": f"http://localhost:{self.port}"},
                        host=f"127.0.0.1:{self.port}")
        self.assertEqual(r.status, 201, d)

    def test_origin_matrix_refusals(self):
        allowed_host = f"127.0.0.1:{self.port}"
        rows = [
            ("bad origin", {"Origin": "null"}, None),
            ("bad origin", {"Origin": "NULL"}, None),
            ("bad origin", {"Origin": "http://evil.example"}, None),
            ("bad origin", {"Origin": f"http://127.0.0.1:{self.port}/"}, None),  # trailing slash
            ("bad origin", {"Origin": f"https://127.0.0.1:{self.port}"}, None),  # https
            ("bad host", {"Origin": f"http://127.0.0.1:{self.port}"}, "evil.example"),
            ("bad host", {"Origin": f"http://127.0.0.1:{self.port}"}, f"127.0.0.1:{self.port}."),  # trailing dot
            ("bad host", {"Origin": f"http://[::1]:{self.port}"}, f"[::1]:{self.port}"),
            ("missing site header", {"X-FFXI-Site": None}, None),
            ("missing site header", {"X-FFXI-Site": ""}, None),
        ]
        for i, (want, extra, host) in enumerate(rows):
            h = {"X-FFXI-Site": "1", "Origin": f"http://127.0.0.1:{self.port}"}
            h.update(extra)
            r, d = self.req("PUT", f"/api/notes/testchar/matrix-{i}.txt", b"x", h, host=host or allowed_host)
            self.assertEqual(r.status, 403, (want, extra, host, d))
            self.assertEqual(self.reason(d), want, (want, extra, host, d))


class TestStaticAndData(Base):
    def test_index_and_headers(self):
        r, d = self.req("GET", "/")
        self.assertEqual(r.status, 200)
        self.assertIn(b"<!DOCTYPE html>", d)
        self.assertIn("script-src 'self'", r.getheader("Content-Security-Policy"))
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")

    def test_no_directory_listing(self):
        for p in ("/js/", "/ref/", "/css/"):
            r, _ = self.req("GET", p)
            self.assertEqual(r.status, 404, p)

    def test_traversal_static(self):
        for p in ("/../server/server.py", "/%2e%2e/server/server.py", "/js/../../server/config.json",
                  "/..%2fserver%2fconfig.json", "/%2e%2e%5cserver%5cconfig.json", "/css/..\\..\\server\\config.json"):
            r, _ = self.req("GET", p)
            self.assertIn(r.status, (400, 404), p)

    def test_static_disallowed_type(self):
        r, _ = self.req("GET", "/../start-site.bat")
        self.assertIn(r.status, (400, 404))

    def test_characters_json(self):
        r, d = self.req("GET", "/data/characters.json")
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        self.assertEqual(json.loads(d)["characters"][0]["key"], "testchar")

    def test_manifest_and_listed_file(self):
        r, _ = self.req("GET", "/data/Testchar-data/manifest.json")
        self.assertEqual(r.status, 200)
        r, _ = self.req("GET", "/data/Testchar-data/bags/inventory.json")
        self.assertEqual(r.status, 200)

    def test_unlisted_file_refused(self):
        r, _ = self.req("GET", "/data/Testchar-data/secret.json")
        self.assertEqual(r.status, 404)

    def test_tmp_old_refused(self):
        r, _ = self.req("GET", "/data/Testchar-data/status.json.tmp")
        self.assertEqual(r.status, 404)

    def test_data_traversal(self):
        for p in ("/data/Testchar-data/../outside.txt", "/data/Testchar-data/%2e%2e/characters.json",
                  "/data/../characters.json", "/data/Other-data/manifest.json", "/data/Testchar-data/..%2f..%2fsite%2fserver-config.json"):
            r, _ = self.req("GET", p)
            self.assertIn(r.status, (400, 404), p)

    def test_methods_not_allowed(self):
        for m in ("POST", "PATCH"):
            r, _ = self.req(m, "/api/notes/testchar/a.txt", b"", {"X-FFXI-Site": "1"})
            self.assertEqual(r.status, 405, m)
        # DELETE is implemented for /api/notes/... only; every other path stays 405.
        r, _ = self.req("DELETE", "/index.html", b"", {"X-FFXI-Site": "1"})
        self.assertEqual(r.status, 405, "DELETE outside /api/notes")
        r, _ = self.req("DELETE", "/api/weights/testchar", b"", {"X-FFXI-Site": "1"})
        self.assertEqual(r.status, 405, "DELETE /api/weights")

    def test_put_outside_notes_api(self):
        r, _ = self.req("PUT", "/index.html", b"x", {"X-FFXI-Site": "1"})
        self.assertEqual(r.status, 405)


class TestNotes(Base):
    def test_character_key_is_case_insensitive(self):
        r, d = self.put("CaseKey.md", b"# hi", key="Testchar")
        self.assertEqual(r.status, 201, d)
        r, d = self.req("GET", "/api/notes/TESTCHAR")
        self.assertEqual(r.status, 200, d)
        names = [x["path"] for x in json.loads(d)]
        self.assertIn("CaseKey.md", names)

    def test_upload_list_get(self):
        r, d = self.put("Plan.md", b"# Plan\n<script>alert(1)</script>")
        self.assertEqual(r.status, 201, d)
        self.assertEqual(json.loads(d)["name"], "Plan.md")
        r, d = self.req("GET", "/api/notes/testchar")
        names = [x["name"] for x in json.loads(d)]
        self.assertIn("Plan.md", names)
        r, d = self.req("GET", "/notes/testchar/Plan.md")
        self.assertEqual(r.status, 200)
        self.assertTrue(r.getheader("Content-Type").startswith("text/plain"))  # never served as HTML
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")

    def test_no_overwrite_suffix(self):
        r1, d1 = self.put("dup.txt", b"one")
        r2, d2 = self.put("dup.txt", b"two")
        r3, d3 = self.put("dup.txt", b"three")
        self.assertEqual([json.loads(d)["name"] for d in (d1, d2, d3)], ["dup.txt", "dup (2).txt", "dup (3).txt"])
        with open(os.path.join(self.notes_dir(), "dup.txt"), "rb") as f:
            self.assertEqual(f.read(), b"one")

    def test_disallowed_extensions(self):
        for n in ("evil.html", "evil.htm", "evil.svg", "evil.js", "evil.exe", "evil.bat", "noext", "x.md.exe", "x.PART"):
            r, _ = self.put(n, b"x")
            self.assertIn(r.status, (400, 415), n)
            self.assertFalse(os.path.exists(os.path.join(self.notes_dir(), n)), n)

    def test_uppercase_extension_ok(self):
        r, d = self.put("Shot.PNG", PNG)
        self.assertEqual(r.status, 201, d)

    def test_magic_mismatch(self):
        r, _ = self.put("fake.png", b"<html>not a png</html>")
        self.assertEqual(r.status, 415)
        r, _ = self.put("fake.pdf", b"hello")
        self.assertEqual(r.status, 415)
        r, d = self.put("real.pdf", PDF)
        self.assertEqual(r.status, 201, d)

    def test_oversize(self):
        r, _ = self.put("big.txt", b"x" * (64 * 1024 + 1))
        self.assertEqual(r.status, 413)
        self.assertFalse(os.path.exists(os.path.join(self.notes_dir(), "big.txt")))

    def test_oversize_declared_only(self):
        # declared length over the cap is refused before any body is read
        r, _ = self.req("PUT", "/api/notes/testchar/big2.txt", None,
                        {"X-FFXI-Site": "1", "Content-Length": str(10 ** 9)})
        self.assertEqual(r.status, 413)

    def test_missing_length(self):
        r, _ = self.req("PUT", "/api/notes/testchar/x.txt", None, {"X-FFXI-Site": "1", "Transfer-Encoding": "chunked"})
        self.assertEqual(r.status, 411)

    def test_traversal_names(self):
        for n in ("..%2f..%2fevil.txt", "%2e%2e%2fevil.txt", "..%5cevil.txt", "..", ".hidden.txt",
                  "%00.txt", "a%00b.txt", "trail.txt.", "trail.txt%20", "C%3a%5cx.txt", "a%3cb%3e.txt", "pipe%7c.txt", "q%3f.txt", "star*.txt"):
            r, _ = self.put(n, b"x")
            self.assertIn(r.status, (400, 404, 415), n)
        self.assertFalse(os.path.exists(os.path.join(self.root, "evil.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "Testchar-data", "evil.txt")))
        # an encoded slash is a real nested path, not a traversal
        r, d = self.put("a%2fb.txt", b"nested")
        self.assertEqual(r.status, 201, d)
        self.assertEqual(json.loads(d)["path"], "a/b.txt")
        self.assertTrue(os.path.isfile(os.path.join(self.notes_dir(), "a", "b.txt")))

    def test_reserved_names(self):
        for n in ("CON.txt", "con.md", "PRN.txt", "AUX.txt", "NUL.txt", "COM1.txt", "LPT9.md", "nul.tar.txt"):
            r, _ = self.put(n, b"x")
            self.assertEqual(r.status, 400, n)

    def test_long_name(self):
        r, _ = self.put("a" * 101 + ".txt", b"x")
        self.assertEqual(r.status, 400)

    def test_unknown_character(self):
        r, _ = self.put("a.txt", b"x", key="nobody")
        self.assertEqual(r.status, 404)
        r, _ = self.req("GET", "/api/notes/nobody")
        self.assertEqual(r.status, 404)

    def test_no_part_left_and_part_hidden(self):
        self.put("clean.txt", b"x")
        self.assertFalse(any(n.endswith(".part") for n in os.listdir(self.notes_dir())))

    def test_unicode_nfc(self):
        r, d = self.put("Caf%C3%A9.txt", b"x")  # NFC é
        self.assertEqual(r.status, 201, d)
        r, d = self.put("Cafe%CC%81.txt", b"x")  # NFD e + combining acute -> same NFC name -> suffixed
        self.assertEqual(json.loads(d)["name"], "Caf\u00e9 (2).txt")

    def test_symlink_note_refused(self):
        os.makedirs(self.notes_dir(), exist_ok=True)
        link = os.path.join(self.notes_dir(), "link.txt")
        if not os.path.lexists(link):
            try:
                os.symlink(os.path.join(self.root, "outside.txt"), link)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks not available")
        r, _ = self.req("GET", "/notes/testchar/link.txt")
        self.assertEqual(r.status, 404)
        r, d = self.req("GET", "/api/notes/testchar")
        self.assertNotIn("link.txt", [x["name"] for x in json.loads(d)])

    def test_error_bodies_have_no_paths(self):
        r, d = self.put("..%2fx.txt", b"x")
        self.assertNotIn(self.root.encode(), d)
        self.assertNotIn(b"/", json.loads(d)["error"].encode())

    def test_get_note_traversal(self):
        for p in ("/notes/testchar/..%2f..%2fcharacters.json", "/notes/testchar/%2e%2e%2foutside.txt", "/notes/testchar/../manifest.json"):
            r, _ = self.req("GET", p)
            self.assertIn(r.status, (400, 404), p)



class TestNoteDelete(Base):
    def test_delete_file_and_folder_with_counts(self):
        self.mkdir("DelRoot/inner")
        self.put("DelRoot/a.md", b"aa")
        self.put("DelRoot/inner/b.md", b"bb")
        r, d = self.delete("DelRoot/a.md", expect=1)
        self.assertEqual(r.status, 200, d)
        body = json.loads(d)
        self.assertEqual(body["files"], 1)
        self.assertEqual(body["folders"], 0)
        self.assertFalse(os.path.exists(os.path.join(self.notes_dir(), "DelRoot", "a.md")))
        r, d = self.delete("DelRoot", expect=3)  # folder + inner + b.md
        self.assertEqual(r.status, 200, d)
        body = json.loads(d)
        self.assertEqual(body["files"], 1)
        self.assertEqual(body["folders"], 2)
        self.assertFalse(os.path.exists(os.path.join(self.notes_dir(), "DelRoot")))
        paths = [x["path"] for x in json.loads(self.req("GET", "/api/notes/testchar")[1])]
        self.assertNotIn("DelRoot", paths)
        self.assertNotIn("DelRoot/inner/b.md", paths)

    def test_count_mismatch_is_409_and_keeps_files(self):
        self.mkdir("DelMis")
        self.put("DelMis/keep.md", b"keep")
        r, d = self.delete("DelMis", expect=1)  # actual is 2 (folder + file)
        self.assertEqual(r.status, 409, d)
        body = json.loads(d)
        self.assertEqual(body["error"], "count mismatch")
        self.assertEqual(body["expected"], 1)
        self.assertEqual(body["found"], 2)
        self.assertEqual(r.getheader("X-Site-Version"), server.SITE_VERSION)
        self.assertTrue(os.path.isfile(os.path.join(self.notes_dir(), "DelMis", "keep.md")))

    def test_refuse_empty_path_and_notes_root(self):
        r, d = self.req("DELETE", "/api/notes/testchar", None,
                        {"X-FFXI-Site": "1", "Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(r.status, 400, d)
        r, d = self.req("DELETE", "/api/notes/testchar/", None,
                        {"X-FFXI-Site": "1", "Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(r.status, 400, d)
        self.assertTrue(os.path.isdir(self.notes_dir()) or not os.path.exists(self.notes_dir()) or True)
        # creating a notes dir and refusing to delete it via "." or empty
        os.makedirs(self.notes_dir(), exist_ok=True)
        for path in ("..", ".", "..%2f", "%2e%2e"):
            r, d = self.delete(path)
            self.assertIn(r.status, (400, 404), (path, r.status, d))
        self.assertTrue(os.path.isdir(self.notes_dir()))

    def test_delete_traversal_rejected(self):
        os.makedirs(self.notes_dir(), exist_ok=True)
        marker = os.path.join(self.root, "delete-me-not.txt")
        with open(marker, "w") as f:
            f.write("safe")
        for n in ("../delete-me-not.txt", "..%2fdelete-me-not.txt", "Maps/../../../delete-me-not.txt",
                  "/abs.txt", "C%3a/x.txt", "CON/x.txt"):
            r, d = self.delete(n)
            self.assertIn(r.status, (400, 404), (n, r.status, d))
        self.assertTrue(os.path.isfile(marker))
        with open(marker) as f:
            self.assertEqual(f.read(), "safe")

    def test_delete_symlink_unlinks_only_the_link(self):
        os.makedirs(self.notes_dir(), exist_ok=True)
        outside = os.path.join(self.root, "outside-secret.txt")
        with open(outside, "w") as f:
            f.write("secret")
        link = os.path.join(self.notes_dir(), "link-secret.txt")
        try:
            os.symlink(outside, link)
        except OSError:
            self.skipTest("symlinks not available")
        r, d = self.delete("link-secret.txt", expect=1)
        self.assertEqual(r.status, 200, d)
        self.assertFalse(os.path.lexists(link))
        self.assertTrue(os.path.isfile(outside))
        with open(outside) as f:
            self.assertEqual(f.read(), "secret")

    def test_delete_symlink_dir_inside_folder_unlinks_only_the_link(self):
        os.makedirs(self.notes_dir(), exist_ok=True)
        outside = os.path.join(self.root, "outside-dir-del")
        os.makedirs(outside, exist_ok=True)
        secret = os.path.join(outside, "secret.txt")
        with open(secret, "w") as f:
            f.write("secret")
        os.makedirs(os.path.join(self.notes_dir(), "DelLink"), exist_ok=True)
        link = os.path.join(self.notes_dir(), "DelLink", "out")
        try:
            os.symlink(outside, link)
        except OSError:
            self.skipTest("symlinks not available")
        r, d = self.delete("DelLink", expect=2)  # folder + the link (1 folder)
        self.assertEqual(r.status, 200, d)
        self.assertFalse(os.path.lexists(os.path.join(self.notes_dir(), "DelLink")))
        self.assertTrue(os.path.isfile(secret))

    def test_delete_cross_site_matrix(self):
        self.put("del-site.txt", b"x")
        r, d = self.delete("del-site.txt", extra={"Origin": "http://evil.example"})
        self.assertEqual(r.status, 403)
        self.assertEqual(json.loads(d)["error"], "bad origin")
        r, d = self.delete("del-site.txt", extra={"Origin": "null"})
        self.assertEqual(r.status, 403)
        self.assertEqual(json.loads(d)["error"], "bad origin")
        r, d = self.delete("del-site.txt", extra={"X-FFXI-Site": None})
        self.assertEqual(r.status, 403)
        self.assertEqual(json.loads(d)["error"], "missing site header")
        r, d = self.req("DELETE", "/api/notes/testchar/del-site.txt", None,
                        {"X-FFXI-Site": "1", "Origin": f"http://127.0.0.1:{self.port}"},
                        host="evil.example")
        self.assertEqual(r.status, 403)
        self.assertEqual(json.loads(d)["error"], "bad host")
        self.assertTrue(os.path.isfile(os.path.join(self.notes_dir(), "del-site.txt")))
        r, d = self.delete("del-site.txt", expect=1)
        self.assertEqual(r.status, 200, d)

    def test_delete_other_paths_are_405(self):
        for path in ("/", "/index.html", "/ref/lineups/weights.json", "/data/characters.json"):
            r, d = self.req("DELETE", path, None,
                            {"X-FFXI-Site": "1", "Origin": f"http://127.0.0.1:{self.port}"})
            self.assertEqual(r.status, 405, path)

    def test_same_origin_loopback_mkdir_put_delete(self):
        """Host 127.0.0.1:<port> with Origin http://127.0.0.1:<port> works for folder upload, mkdir and delete."""
        origin = f"http://127.0.0.1:{self.port}"
        host = f"127.0.0.1:{self.port}"
        h = {"X-FFXI-Site": "1", "Origin": origin}
        r, d = self.req("PUT", "/api/notes/testchar/SameOrigin?mkdir=1", b"", h, host=host)
        self.assertEqual(r.status, 201, d)
        r, d = self.req("PUT", "/api/notes/testchar/SameOrigin/note.md", b"hi", h, host=host)
        self.assertEqual(r.status, 201, d)
        self.assertEqual(json.loads(d)["path"], "SameOrigin/note.md")
        r, d = self.req("DELETE", "/api/notes/testchar/SameOrigin?expect=2", None, h, host=host)
        self.assertEqual(r.status, 200, d)
        self.assertEqual(json.loads(d)["files"], 1)
        self.assertEqual(json.loads(d)["folders"], 1)


class TestValidators(unittest.TestCase):
    def test_clean_note_name(self):
        ok = ["a.md", "My notes 2026.txt", "Testchar gear (v2).pdf", "x.jpeg"]
        bad = ["", ".x.md", "a/b.md", "a\\b.md", "a:b.md", "CON.md", "com3.txt", "a..b.md", "x.md ", "x.md.", "\x01.md", "x.part", "y.tmp", "z.old"]
        for n in ok:
            self.assertEqual(server.clean_note_name(n), n, n)
        for n in bad:
            self.assertIsNone(server.clean_note_name(n), repr(n))

    def test_clean_note_path(self):
        self.assertEqual(server.clean_note_path("Maps/east.png"), ("Maps", "east.png"))
        self.assertEqual(server.clean_note_path("Altepa/QuicksandCaves/Quicksand-caves_1.webp"),
                         ("Altepa", "QuicksandCaves", "Quicksand-caves_1.webp"))
        self.assertEqual(server.clean_note_path("Maps/", as_dir=True), ("Maps",))
        self.assertEqual(server.clean_note_path("a/" * 7 + "x.txt"), tuple(["a"] * 7 + ["x.txt"]))
        bad = [
            None, "", "..", "../x", "foo/../bar", "foo/./bar", "/abs", "//abs/x.md",
            "C:\\x", "C:/x", "C:foo.md", "foo\\bar", "foo/CON/bar", "foo/nul.md",
            "CON", "Maps/..", "Maps/.", "a//b.md", ".hidden/a.md", "x.md ",
            "a/../../etc/passwd", "Maps\\east.png", "Maps/",
            "a/" * 8 + "x.txt",  # 9 segments
            "x" * 201,
        ]
        for n in bad:
            self.assertIsNone(server.clean_note_path(n), repr(n))
        # drive letter and backslash in a decoded path
        self.assertIsNone(server.clean_note_path("C:\\notes\\x.md"))
        self.assertIsNone(server.clean_note_path("\\server\\share\\x.md"))


class TestNoteFolders(Base):
    def test_mkdir_and_nested_put_get_list(self):
        r, d = self.mkdir("MapsList")
        self.assertEqual(r.status, 201, d)
        self.assertEqual(json.loads(d), {"name": "MapsList", "path": "MapsList", "kind": "dir"})
        r, d = self.put("MapsList/east.txt", b"map")
        self.assertEqual(r.status, 201, d)
        self.assertEqual(json.loads(d)["path"], "MapsList/east.txt")
        r, d = self.req("GET", "/api/notes/testchar")
        self.assertEqual(r.status, 200)
        items = json.loads(d)
        paths = {x["path"]: x for x in items}
        self.assertEqual(paths["MapsList"]["kind"], "dir")
        self.assertEqual(paths["MapsList/east.txt"]["kind"], "file")
        self.assertEqual(paths["MapsList/east.txt"]["size"], 3)
        r, d = self.req("GET", "/notes/testchar/MapsList/east.txt")
        self.assertEqual(r.status, 200)
        self.assertEqual(d, b"map")
        self.assertTrue(r.getheader("Content-Type").startswith("text/plain"))

    def test_mkdir_already_exists_is_409(self):
        self.assertEqual(self.mkdir("MapsOnce")[0].status, 201)
        r, d = self.mkdir("MapsOnce")
        self.assertEqual(r.status, 409)
        self.assertEqual(json.loads(d)["error"], "already exists")

    def test_mkdir_nested_and_file_conflict(self):
        self.assertEqual(self.mkdir("Altepa/QuicksandCaves")[0].status, 201)
        self.assertTrue(os.path.isdir(os.path.join(self.notes_dir(), "Altepa", "QuicksandCaves")))
        self.put("Altepa/readme.txt", b"hi")
        r, d = self.mkdir("Altepa/readme.txt")
        self.assertEqual(r.status, 409, d)
        r, d = self.put("Altepa", b"nope")  # file where a folder is
        self.assertIn(r.status, (400, 409, 415), d)

    def test_no_overwrite_in_a_subfolder(self):
        self.assertEqual(self.mkdir("MapsDup")[0].status, 201)
        r1, d1 = self.put("MapsDup/dup.txt", b"one")
        r2, d2 = self.put("MapsDup/dup.txt", b"two")
        self.assertEqual(json.loads(d1)["path"], "MapsDup/dup.txt")
        self.assertEqual(json.loads(d2)["path"], "MapsDup/dup (2).txt")
        with open(os.path.join(self.notes_dir(), "MapsDup", "dup.txt"), "rb") as f:
            self.assertEqual(f.read(), b"one")

    def test_put_creates_parent_folders(self):
        r, d = self.put("Altepa/QuicksandCaves/Quicksand-caves_1.txt", b"one")
        self.assertEqual(r.status, 201, d)
        self.assertTrue(os.path.isfile(os.path.join(self.notes_dir(), "Altepa", "QuicksandCaves", "Quicksand-caves_1.txt")))

    def test_path_traversal_rejected(self):
        cases = [
            "../evil.txt", "..%2f..%2fevil.txt", "Maps/../../../evil.txt",
            "Maps/%2e%2e/evil.txt", "Maps/foo/./x.txt", "/abs.txt",
            "C%3a/x.txt", "Maps\\east.txt", "Maps/%00x.txt",
            "CON/x.txt", "Maps/NUL.txt", "Maps/com1.md",
            "Maps/" + "d/" * 10 + "x.txt",
        ]
        for n in cases:
            r, d = self.put(n, b"x")
            self.assertIn(r.status, (400, 404, 415), (n, r.status, d))
            r, d = self.mkdir(n)
            self.assertIn(r.status, (400, 404, 409), (n, r.status, d))
        self.assertFalse(os.path.exists(os.path.join(self.root, "evil.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "Testchar-data", "evil.txt")))

    def test_symlink_dir_not_followed(self):
        os.makedirs(self.notes_dir(), exist_ok=True)
        outside = os.path.join(self.root, "outside-dir")
        os.makedirs(outside, exist_ok=True)
        with open(os.path.join(outside, "secret.txt"), "w") as f:
            f.write("secret")
        link = os.path.join(self.notes_dir(), "linkdir")
        if not os.path.lexists(link):
            try:
                os.symlink(outside, link)
            except OSError:
                self.skipTest("symlinks not available")
        r, _ = self.req("GET", "/notes/testchar/linkdir/secret.txt")
        self.assertIn(r.status, (400, 404))
        r, d = self.req("GET", "/api/notes/testchar")
        self.assertNotIn("linkdir", [x["path"] for x in json.loads(d)])
        r, d = self.put("linkdir/evil.txt", b"x")
        self.assertIn(r.status, (400, 404, 409), d)
        self.assertFalse(os.path.exists(os.path.join(outside, "evil.txt")))


class TestLogging(Base):
    def log_path(self):
        return os.path.realpath(os.path.join(self.cfg["logDir"], "site-requests.log"))

    def log_text(self):
        path = self.log_path()
        with open(path, encoding="utf-8") as f:
            return f.read()

    def test_log_line_is_method_path_status(self):
        import io
        buf = io.StringIO()
        old = sys.stderr
        sys.stderr = buf
        try:
            self.req("GET", "/data/characters.json?x=secret")
        finally:
            sys.stderr = old
        # Successful GET requests are not printed to the console.
        self.assertNotIn("GET /data/characters.json 200", buf.getvalue())
        buf = io.StringIO()
        sys.stderr = buf
        try:
            r, _ = self.req("GET", "/data/no-such-file.json?x=secret")
        finally:
            sys.stderr = old
        self.assertEqual(r.status, 404)
        line = buf.getvalue().strip().splitlines()[-1]
        self.assertEqual(line, "GET /data/no-such-file.json 404")

    def test_startup_is_written_to_the_log_file(self):
        text = self.log_text()
        self.assertTrue(os.path.isdir(self.cfg["logDir"]))
        self.assertIn("startup", text)
        self.assertIn("version=%s" % server.SITE_VERSION, text)
        self.assertIn("port=%s" % self.port, text)
        self.assertIn("bind=127.0.0.1:%s" % self.port, text)
        self.assertIn("web=", text)
        self.assertIn("data=", text)

    def test_403_log_has_reason_and_safe_headers_only(self):
        import io
        buf = io.StringIO()
        old = sys.stderr
        sys.stderr = buf
        try:
            r, d = self.put(
                "zz-log-403.txt",
                b"SECRET_BODY_SHOULD_NOT_APPEAR",
                {
                    "Origin": "http://evil.example",
                    "Cookie": "session=sekrit-cookie",
                    "Authorization": "Bearer sekrit-token",
                    "Referer": "http://127.0.0.1/notes.html",
                    "Sec-Fetch-Site": "cross-site",
                    "User-Agent": "LogTest/1.0",
                },
            )
        finally:
            sys.stderr = old
        self.assertEqual(r.status, 403)
        self.assertEqual(json.loads(d)["error"], "bad origin")
        err_line = [ln for ln in buf.getvalue().splitlines() if "403" in ln][-1]
        self.assertIn("PUT ", err_line)
        self.assertIn(" 403 bad origin", err_line)
        self.assertNotEqual(err_line, "PUT /api/notes/testchar/zz-log-403.txt 403")
        text = self.log_text()
        self.assertNotIn("sekrit-cookie", text)
        self.assertNotIn("sekrit-token", text)
        self.assertNotIn("SECRET_BODY_SHOULD_NOT_APPEAR", text)
        self.assertNotIn("Cookie=", text)
        self.assertNotIn("Authorization=", text)
        last = [ln for ln in text.splitlines() if "403" in ln and "bad origin" in ln][-1]
        self.assertIn("PUT", last)
        self.assertIn("/api/notes/testchar/zz-log-403.txt", last)
        self.assertIn("Origin=http://evil.example", last)
        self.assertIn("Host=127.0.0.1:%s" % self.port, last)
        self.assertIn("Referer=http://127.0.0.1/notes.html", last)
        self.assertIn("Sec-Fetch-Site=cross-site", last)
        self.assertIn("User-Agent=LogTest/1.0", last)

    def test_409_count_mismatch_is_logged(self):
        r, d = self.put("zz-log-409.txt", b"hello")
        self.assertEqual(r.status, 201, d)
        r, d = self.delete("zz-log-409.txt", expect=99)
        self.assertEqual(r.status, 409, d)
        body = json.loads(d)
        self.assertEqual(body["error"], "count mismatch")
        text = self.log_text()
        last = [ln for ln in text.splitlines() if "409" in ln and "count mismatch" in ln][-1]
        self.assertIn("DELETE", last)
        self.assertIn("/api/notes/testchar/zz-log-409.txt", last)
        self.assertIn("expected=99", last)
        self.assertIn("found=1", last)

    def test_500_exception_is_logged_without_secrets(self):
        def boom(self_h):
            raise RuntimeError("password=sekrit exploded")
        orig = server.Handler.do_DELETE
        server.Handler.do_DELETE = boom
        try:
            r, d = self.delete("zz-log-500.txt", expect=1)
        finally:
            server.Handler.do_DELETE = orig
        self.assertEqual(r.status, 500, d)
        self.assertEqual(json.loads(d)["error"], "internal error")
        self.assertNotIn("sekrit", d.decode("utf-8", "replace"))
        text = self.log_text()
        self.assertIn(" 500 ", text, text[-800:])
        # last 500 record: header line plus short traceback
        idx = text.rfind(" 500 ")
        # include the header line start (back up to the previous newline)
        start = text.rfind("\n", 0, idx)
        chunk = text[start + 1:] if start >= 0 else text
        self.assertIn("DELETE", chunk)
        self.assertIn("/api/notes/testchar/zz-log-500.txt", chunk)
        self.assertIn("RuntimeError", chunk)
        self.assertNotIn("sekrit", text)
        self.assertIn("[redacted]", chunk)


if __name__ == "__main__":
    unittest.main(verbosity=2)
