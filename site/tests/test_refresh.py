# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Auto-refresh: the data-change detector, its settle window, and GET /api/version (stdlib unittest)."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SITE, "server"))
sys.path.insert(0, HERE)
import server  # noqa: E402
from test_server import Base  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class TestScan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ffxisite-refresh-")
        self.d = os.path.join(self.tmp, "Testchar-data")
        for n in ("manifest.json", "status.json", "spells.json"):
            write(os.path.join(self.d, n), "{}")
        write(os.path.join(self.d, "bags", "inventory.json"), "{}")
        write(os.path.join(self.d, "notes", "plan.md"), "notes are not watched")
        write(os.path.join(self.d, "notes", "x.json"), "{}")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_watches_top_level_and_bags_only(self):
        raw, files = server.scan_data_files(self.d)
        self.assertEqual([r for r, _ in files], ["manifest.json", "spells.json", "status.json", "bags/inventory.json"])
        self.assertEqual([r[0] for r in raw], [r for r, _ in files])

    def test_notes_changes_do_not_move_the_version(self):
        _, files = server.scan_data_files(self.d)
        before = server.content_version(files, "e")
        write(os.path.join(self.d, "notes", "plan.md"), "changed")
        write(os.path.join(self.d, "notes", "new", "a.json"), "{}")
        raw2, files2 = server.scan_data_files(self.d)
        self.assertEqual(server.content_version(files2, "e"), before)
        self.assertEqual(len(raw2), 4)

    def test_tmp_and_old_are_seen_but_never_hashed(self):
        raw0, files0 = server.scan_data_files(self.d)
        v0 = server.content_version(files0)
        write(os.path.join(self.d, "spells.json.tmp"), "{")
        write(os.path.join(self.d, "status.json.old"), "{}")
        write(os.path.join(self.d, "readme.txt"), "x")
        raw, files = server.scan_data_files(self.d)
        self.assertEqual(len(raw), len(raw0) + 2)                      # in flight: the signature changes
        self.assertEqual(server.content_version(files), v0)              # but the version does not
        self.assertNotIn("spells.json.tmp", [r for r, _ in files])

    def test_same_bytes_new_mtime_same_version(self):
        raw, files = server.scan_data_files(self.d)
        v = server.content_version(files)
        os.utime(os.path.join(self.d, "status.json"), (time.time() + 50, time.time() + 50))
        raw2, files2 = server.scan_data_files(self.d)
        self.assertEqual(server.content_version(files2), v)
        self.assertNotEqual([r[1] for r in raw2], [r[1] for r in raw])  # the signature did see the touch

    def test_changed_bytes_new_version_and_extra_counts(self):
        _, files = server.scan_data_files(self.d)
        v = server.content_version(files, "a")
        self.assertNotEqual(server.content_version(files, "b"), v)
        write(os.path.join(self.d, "spells.json"), '{"spellIds":[1]}')
        self.assertNotEqual(server.content_version(server.scan_data_files(self.d)[1], "a"), v)

    def test_missing_folder_is_empty_not_an_error(self):
        raw, files = server.scan_data_files(os.path.join(self.tmp, "Nobody-data"))
        self.assertEqual((raw, files), ([], []))
        self.assertEqual(len(server.content_version([], "x")), 20)

    @unittest.skipIf(not hasattr(os, "symlink"), "no symlinks")
    def test_symlinks_are_not_followed(self):
        try:
            os.symlink(os.path.join(self.tmp, "outside.json"), os.path.join(self.d, "link.json"))
        except (OSError, NotImplementedError):
            self.skipTest("cannot symlink here")
        write(os.path.join(self.tmp, "outside.json"), "{}")
        raw, files = server.scan_data_files(self.d)
        self.assertNotIn("link.json", [r for r, _ in files])


class TestTracker(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.tr = server.VersionTracker(settle=2.0, clock=self.clock)
        self.calls = 0
        self.content = "A"

    def compute(self):
        self.calls += 1
        return "v-" + self.content

    def poll(self, sig):
        return self.tr.observe("k", sig, self.compute)

    def test_first_look_publishes_at_once(self):
        self.assertEqual(self.poll("s1"), ("v-A", False))
        self.assertEqual(self.calls, 1)

    def test_unchanged_signature_never_recomputes(self):
        self.poll("s1")
        for _ in range(5):
            self.clock.t += 3
            self.assertEqual(self.poll("s1"), ("v-A", False))
        self.assertEqual(self.calls, 1)

    def test_change_is_held_until_quiet_then_published(self):
        self.poll("s1")
        self.content = "B"
        self.clock.t += 1
        self.assertEqual(self.poll("s2"), ("v-A", True))      # just changed: old version, settling
        self.clock.t += 1.9
        self.assertEqual(self.poll("s2"), ("v-A", True))      # 1.9 s quiet: still held
        self.clock.t += 0.2
        self.assertEqual(self.poll("s2"), ("v-B", False))     # 2.1 s quiet: published
        self.assertEqual(self.calls, 2)

    def test_write_burst_collapses_into_one_version(self):
        self.poll("s1")
        outs = []
        for i, sig in enumerate(["s2", "s3", "s4", "s5"]):     # files land one by one, 1 s apart (shorter than the window)
            self.content = "C" + str(i)
            self.clock.t += 1
            outs.append(self.poll(sig))
        self.assertTrue(all(o == ("v-A", True) for o in outs))  # never an intermediate version
        self.clock.t += 2.5
        self.assertEqual(self.poll("s5"), ("v-C3", False))
        self.assertEqual(self.calls, 2)                          # computed once for the burst, not once per file

    def test_manifest_first_or_last_gives_the_same_single_version(self):
        for order in (["files", "manifest"], ["manifest", "files"]):
            tr = server.VersionTracker(settle=2.0, clock=self.clock)
            seen = []
            tr.observe("o", ("m0", "f0"), lambda: "old")
            state = {"m": "m0", "f": "f0"}
            for step in order:
                state["m" if step == "manifest" else "f"] = step + "1"
                self.clock.t += 0.5
                seen.append(tr.observe("o", (state["m"], state["f"]), lambda: "new:" + state["m"] + state["f"]))
            self.assertEqual({v for v, _ in seen}, {"old"})
            self.clock.t += 2.5
            v, settling = tr.observe("o", (state["m"], state["f"]), lambda: "new:" + state["m"] + state["f"])
            self.assertEqual((v, settling), ("new:manifest1files1", False))

    def test_tmp_file_in_flight_keeps_the_window_open(self):
        self.poll(("a",))
        self.clock.t += 3
        self.assertEqual(self.poll(("a", "x.json.tmp")), ("v-A", True))   # a write started
        self.clock.t += 1.5
        self.assertEqual(self.poll(("a", "x.json.tmp")), ("v-A", True))
        self.content = "B"
        self.clock.t += 1
        self.assertEqual(self.poll(("b",)), ("v-A", True))                 # renamed into place: restart the window
        self.clock.t += 2.1
        self.assertEqual(self.poll(("b",)), ("v-B", False))

    def test_touch_that_changes_nothing_republishes_the_same_version(self):
        self.poll("s1")
        self.clock.t += 5
        self.poll("s2")
        self.clock.t += 2.5
        self.assertEqual(self.poll("s2"), ("v-A", False))                  # signature moved, content did not

    def test_change_back_to_published_signature_needs_no_recompute(self):
        self.poll("s1")
        self.clock.t += 1
        self.poll("s2")
        self.clock.t += 1
        self.assertEqual(self.poll("s1"), ("v-A", False))
        self.assertEqual(self.calls, 1)

    def test_keys_are_independent(self):
        self.tr.observe("a", 1, lambda: "A1")
        self.tr.observe("b", 1, lambda: "B1")
        self.clock.t += 1
        self.assertEqual(self.tr.observe("a", 2, lambda: "A2"), ("A1", True))
        self.assertEqual(self.tr.observe("b", 1, lambda: "B1"), ("B1", False))


class TestVersionEndpoint(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.srv.cfg["_versions"].settle = 0.4
        cls.data = os.path.join(cls.root, "Testchar-data")

    def version(self, key="testchar", extra=None):
        r, body = self.req("GET", f"/api/version/{key}", headers=extra)
        return r, (json.loads(body) if body else None)

    def quiesce(self):
        """Wait until earlier tests' writes have been published (two equal polls a settle window apart)."""
        last = None
        for _ in range(40):
            v = self.version()[1]["version"]
            if v == last:
                return v
            last = v
            time.sleep(0.6)
        self.fail("version never settled")

    def wait_for_change(self, old, key="testchar", timeout=5.0):
        end = time.time() + timeout
        while time.time() < end:
            r, d = self.version(key)
            if d and d["version"] != old:
                return d["version"]
            time.sleep(0.1)
        return None

    def test_shape_headers_and_etag(self):
        r, d = self.version()
        self.assertEqual(r.status, 200)
        self.assertEqual(set(d), {"version"})
        self.assertEqual(r.getheader("ETag"), '"%s"' % d["version"])
        self.assertEqual(r.getheader("Cache-Control"), "no-store")
        self.assertIn("application/json", r.getheader("Content-Type"))
        self.assertIsNotNone(r.getheader("X-Site-Version"))

    def test_if_none_match_gives_304_without_a_body(self):
        r, d = self.version()
        r2, body = self.req("GET", "/api/version/testchar", headers={"If-None-Match": r.getheader("ETag")})
        self.assertEqual((r2.status, body), (304, b""))
        r3, d3 = self.version(extra={"If-None-Match": '"something-else"'})
        self.assertEqual(r3.status, 200)

    def test_case_insensitive_key_unknown_key_and_bad_keys(self):
        self.assertEqual(self.version("TESTCHAR")[0].status, 200)
        for k in ("nobody", "a%2Fb", "x" * 200):
            self.assertEqual(self.req("GET", f"/api/version/{k}")[0].status, 404, k)
        for k in ("..", "..%5Cx", "a%00b"):
            self.assertIn(self.req("GET", f"/api/version/{k}")[0].status, (400, 404), k)

    def test_bad_host_is_refused(self):
        r, _ = self.req("GET", "/api/version/testchar", host="evil.example:80")
        self.assertEqual(r.status, 403)

    def test_post_is_refused_and_head_works(self):
        self.assertEqual(self.req("POST", "/api/version/testchar", b"")[0].status, 405)
        r, body = self.req("HEAD", "/api/version/testchar")
        self.assertEqual((r.status, body), (200, b""))

    def test_character_list_version(self):
        r, body = self.req("GET", "/api/version")
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("ETag"), '"%s"' % json.loads(body)["version"])

    def test_rewriting_a_file_moves_the_version_after_the_settle_window(self):
        self.quiesce()
        _, d0 = self.version()
        path = os.path.join(self.data, "spells.json")
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        doc["spellIds"] = doc["spellIds"] + [999]
        write(path, json.dumps(doc))
        _, d1 = self.version()
        self.assertEqual(d1["version"], d0["version"])                  # inside the window: still the old version
        new = self.wait_for_change(d0["version"])
        self.assertIsNotNone(new)
        time.sleep(0.6)
        self.assertEqual(self.version()[1]["version"], new)             # and it stays put
        write(path, json.dumps(doc))                                    # same bytes written again
        time.sleep(0.9)
        self.assertEqual(self.version()[1]["version"], new)

    def test_burst_with_the_manifest_written_first_is_one_change(self):
        self.quiesce()
        _, d0 = self.version()
        man = os.path.join(self.data, "manifest.json")
        with open(man, encoding="utf-8") as f:
            m = json.load(f)
        m["updatedAt"] = "2030-01-01T00:00:00+00:00"
        write(man, json.dumps(m))                                       # manifest first ...
        time.sleep(0.2)
        seen = {self.version()[1]["version"]}
        write(os.path.join(self.data, "status.json.tmp"), "{")          # ... then a file mid-write ...
        time.sleep(0.2)
        seen.add(self.version()[1]["version"])
        os.remove(os.path.join(self.data, "status.json.tmp"))
        st = os.path.join(self.data, "status.json")
        with open(st, encoding="utf-8") as f:
            s = json.load(f)
        s["itemLevel"] = 777
        write(st, json.dumps(s))                                        # ... then the file itself
        self.assertEqual(seen, {d0["version"]})                         # nothing was published mid-burst
        new = self.wait_for_change(d0["version"])
        self.assertIsNotNone(new)

    def test_notes_upload_does_not_change_the_version(self):
        self.quiesce()
        _, d0 = self.version()
        r, _ = self.put("refresh-check.md", b"# hi\n")
        self.assertEqual(r.status, 201)
        time.sleep(0.9)
        self.assertEqual(self.version()[1]["version"], d0["version"])

    def test_missing_spells_file_is_a_normal_state(self):
        path = os.path.join(self.data, "spells.json")
        with open(path, "rb") as f:
            keep = f.read()
        self.quiesce()
        _, d0 = self.version()
        try:
            os.remove(path)
            new = self.wait_for_change(d0["version"])
            self.assertIsNotNone(new)
            self.assertEqual(self.version()[0].status, 200)
        finally:
            with open(path, "wb") as f:
                f.write(keep)


class TestNoData(unittest.TestCase):
    def test_empty_data_root_and_data_appearing(self):
        import http.client
        import threading
        tmp = tempfile.mkdtemp(prefix="ffxisite-refresh-empty-")
        try:
            root = os.path.join(tmp, "FFXI-Character")
            os.makedirs(os.path.join(root, "site"))
            shutil.copytree(os.path.join(SITE, "web"), os.path.join(root, "site", "web"))
            cfgp = os.path.join(root, "site", "server-config.json")
            write(cfgp, json.dumps({"host": "127.0.0.1", "port": 0, "dataRoot": "..", "webRoot": "web", "refreshSettleSeconds": 0.3}))
            srv = server.make_server(server.load_config(cfgp))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            self.assertTrue(srv.wait_ready(timeout=8))

            def get(path):
                c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
                c.request("GET", path, headers={"Host": f"127.0.0.1:{srv.port}"})
                r = c.getresponse()
                b = r.read()
                c.close()
                return r.status, (json.loads(b) if b else None)

            self.assertEqual(get("/api/version/testchar")[0], 404)          # no characters yet
            st, d0 = get("/api/version")
            self.assertEqual(st, 200)                                      # the list itself can be watched
            src = os.path.join(SITE, "tests", "fixtures", "data")
            shutil.copy(os.path.join(src, "characters.json"), root)
            shutil.copytree(os.path.join(src, "Testchar-data"), os.path.join(root, "Testchar-data"), ignore=shutil.ignore_patterns("notes"))
            end, d1 = time.time() + 5, d0
            while time.time() < end and d1["version"] == d0["version"]:
                time.sleep(0.1)
                d1 = get("/api/version")[1]
            self.assertNotEqual(d1["version"], d0["version"])
            self.assertEqual(get("/api/version/testchar")[0], 200)
            srv.shutdown()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
