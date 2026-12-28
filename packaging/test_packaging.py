# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Guards for the release zip: what may ship, and the personal-info scan."""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import make_release  # noqa: E402
import scrub_check  # noqa: E402


class TestForbidden(unittest.TestCase):
    def test_removed_patterns_are_not_forbidden(self):
        allowed = [
            "characters.json",
            "examples/characters.json",
            "examples/Testchar-data/status.json",
            "examples/Testchar-data/notes/welcome.md",
            "notes/welcome.md",
            "server/config.json",
            "addon/characterinfo/data/settings.xml",
            "web/ref/lineups/weights.json",
            "web/ref/lineups/scoring_factors.json",
            "web/ref/travel/nodes.json",
            "logs",
            "logs/.gitkeep",
            "addon/characterinfo/ci_name_overrides.lua",
            "addon/characterinfo/ci_names.lua",
        ]
        for rel in allowed:
            self.assertFalse(make_release.forbidden(rel), rel)

    def test_still_excluded(self):
        blocked = [
            ".venv",
            ".venv/Scripts/python.exe",
            "site/.venv/lib/x.py",
            "__pycache__/x.pyc",
            "web/__pycache__/x.pyc",
            "web/ref/lineups/x.pyc",
            "logs/site-requests.log",
            "logs/site-requests.log.1",
            "upload.part",
            "notes/a.part",
            "tests/test_server.py",
            "tests",
            "web/ref/lineups/tools",
            "web/ref/lineups/tools/build_jobs.py",
            "web/ref/lineups/reference_scorer.py",
            "web/ref/lineups/validate.py",
            "web/ref/lineups/validation.md",
            "web/ref/lineups/validation_results.json",
            "web/js/routing/README.md",
            "addon/characterinfo/README.md",
            "docs/DEPLOY.md",
            "docs/ROADMAP.md",
            "docs/scoring_spec.md",
            "tools",
            "tools/wiki-capture.py",
        ]
        for rel in blocked:
            self.assertTrue(make_release.forbidden(rel), rel)


class TestScrub(unittest.TestCase):
    def _zip(self, entries, name="sample.zip"):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for entry, data in entries.items():
                z.writestr(entry, data)
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as f:
            f.write(buf.getvalue())
        return path

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def kinds(self, path):
        return [(h[0], h[2], h[3]) for h in scrub_check.scan_zip(path)]

    def test_word_and_path_patterns(self):
        path = self._zip({
            "docs/README.md": "Hello Glen.\nGLEN\nGlendale is fine.\nglendower\n",
            "web/ref/travel/x.json": 'F:\\\\FFXIPAL\\\\Windower4 and also F:/FFXIPAL/x\n',
            "addon/characterinfo/README.md": "Glen wrote F:\\FFXIPAL\\notes\n",
            "plain.txt": "no name here, and ffxipal without a drive letter\n",
        })
        hits = scrub_check.scan_zip(path)
        by = {}
        for name, line, kind, blocking in hits:
            by.setdefault(name, []).append((line, kind, blocking))
        self.assertTrue(any(k == "glen" and b for (_, k, b) in by["docs/README.md"]))
        self.assertGreaterEqual(len([1 for _, k, _ in by["docs/README.md"] if k == "glen"]), 2)
        self.assertTrue(all(b for _, _, b in by["web/ref/travel/x.json"]))
        self.assertTrue(any(k == "private-path" for _, k, _ in by["web/ref/travel/x.json"]))
        self.assertTrue(all(b for _, _, b in by["addon/characterinfo/README.md"]))
        self.assertNotIn("plain.txt", by)

    def test_glen_crab_mob_name_is_allowed(self):
        # site 0.8.3: the in-game mob name "Glen Crab" ships in web/ref/ref.db (item_sources), as a whole phrase only
        text = self._zip({"web/ref/sources.txt": "dropped by Glen Crab\nGLEN CRAB\nglen\tcrab\n"}, "crab-text.zip")
        binary = self._zip({"web/ref/ref.db": b"SQLite format 3\x00\x00dropped by Glen Crab\x00Glen Crab\x00"}, "crab-bin.zip")
        self.assertEqual(scrub_check.scan_zip(text), [])
        self.assertEqual(scrub_check.scan_zip(binary), [])
        self.assertEqual(scrub_check.main([text]), 0)
        self.assertEqual(scrub_check.main([binary]), 0)

    def test_other_standalone_glen_still_fails_next_to_the_mob_name(self):
        cases = {
            "alone.txt": "Glen\n",
            "both.txt": "Glen Crab and Glen\n",
            "plural.txt": "Glen Crabs\n",
            "longer.txt": "Glen Crabapple\n",
            "possessive.txt": "Glen's crab\n",
            "newline.txt": "Glen\nCrab\n",
        }
        for name, body in cases.items():
            with self.subTest(name):
                path = self._zip({name: body}, name + ".zip")
                self.assertTrue(any(h[2] == "glen" and h[3] for h in scrub_check.scan_zip(path)), name)
                self.assertEqual(scrub_check.main([path]), 1, name)
        binary = self._zip({"web/ref/ref.db": b"SQLite format 3\x00Glen Crab\x00Glen\x00"}, "crab-and-glen.zip")
        self.assertTrue(any(h[2] == "glen" for h in scrub_check.scan_zip(binary)))
        self.assertEqual(scrub_check.main([binary]), 1)

    def test_cli_fails_on_any_hit(self):
        ref_hit = self._zip({"web/ref/a.txt": "Glen\n", "addon/characterinfo/a.lua": "F:\\FFXIPAL\\x\n"}, "ref.zip")
        bad = self._zip({"docs/a.md": "Glen\n"}, "bad.zip")
        clean = self._zip({"plain.txt": "Glendale has no private path\n"}, "clean.zip")
        self.assertEqual(scrub_check.main([ref_hit]), 1)
        self.assertEqual(scrub_check.main([bad]), 1)
        self.assertEqual(scrub_check.main([clean]), 0)


class TestAssemble(unittest.TestCase):
    def test_zip_contents_and_nonblocking_report(self):
        tmp = tempfile.mkdtemp()
        try:
            dist = os.path.join(tmp, "dist")
            os.makedirs(dist)
            with open(os.path.join(dist, "ffxi-character-info"), "wb") as f:
                f.write(b"dry-run")
            legal = os.path.join(tmp, "legal")
            os.makedirs(os.path.join(legal, "licenses"))
            shutil.copy(os.path.join(ROOT, "NOTICE"), os.path.join(legal, "NOTICE"))
            with open(os.path.join(legal, "licenses", "SAMPLE.txt"), "w", encoding="utf-8") as f:
                f.write("sample\n")
            out = os.path.join(tmp, "out")
            r = subprocess.run(
                [sys.executable, os.path.join(ROOT, "packaging", "make_release.py"),
                 "--dist", dist, "--legal", legal, "--out", out, "--allow-non-windows"],
                cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + "\n" + r.stderr)
            self.assertIn("scrub report: no Glen", r.stdout)
            zips = [n for n in os.listdir(out) if n.endswith(".zip")]
            self.assertEqual(len(zips), 1)
            with zipfile.ZipFile(os.path.join(out, zips[0])) as z:
                names = set(z.namelist())
            need = [
                "examples/characters.json",
                "examples/Testchar-data/status.json",
                "examples/Testchar-data/notes/welcome.md",
                "web/ref/lineups/weights.json",
                "web/ref/lineups/situations.json",
                "web/ref/ref.db",
                "addon/characterinfo/data/settings.xml",
                "addon/characterinfo/ci_name_overrides.lua",
                "addon/characterinfo/ci_names.lua",
                "addon/characterinfo/ci_mission_order.lua",
                "logs/.gitkeep",
                "server/config.default.json",
                "start-site.bat",
                "start-site.ps1",
                "sync-characterinfo.ps1",
                "README.md",
                "SHA256SUMS.txt",
                "docs/LICENSING.md",
                "docs/CODE_SIGNING.md",
                "LICENSE.txt",
                "NOTICE.txt",
            ]
            for n in need:
                self.assertIn(n, names, n)
            self.assertNotIn("server/config.json", names)
            self.assertNotIn("server/server.py", names)
            self.assertNotIn("server/requirements.txt", names)
            self.assertNotIn("tools/build_ref.py", names)
            self.assertNotIn("tools/make_trust_notes.py", names)
            self.assertFalse(any(n == "tools" or n.startswith("tools/") for n in names))
            self.assertNotIn("web/ref/lineups/scoring_spec.md", names)
            self.assertNotIn("web/ref/lineups/reference_scorer.py", names)
            self.assertNotIn("web/ref/lineups/validate.py", names)
            self.assertNotIn("web/ref/lineups/validation.md", names)
            self.assertNotIn("web/ref/lineups/validation_results.json", names)
            self.assertFalse(any(n == "web/ref/lineups/tools" or n.startswith("web/ref/lineups/tools/") for n in names))
            for n in ("docs/DEPLOY.md", "docs/USAGE.md", "docs/ADDON.md", "docs/SITE_DEV.md",
                      "docs/ROADMAP.md", "docs/scoring_spec.md", "web/js/routing/README.md",
                      "addon/characterinfo/README.md"):
                self.assertNotIn(n, names)
            with zipfile.ZipFile(os.path.join(out, zips[0])) as z:
                bat = z.read("start-site.bat").decode("utf-8", "replace")
                ps1 = z.read("start-site.ps1").decode("utf-8", "replace")
                readme = z.read("README.md").decode("utf-8", "replace")
                sums = z.read("SHA256SUMS.txt").decode("utf-8", "replace")
                sync = z.read("sync-characterinfo.ps1").decode("utf-8", "replace")
            self.assertIn("sync-characterinfo.ps1", bat)
            self.assertIn('-ConfigDir "%~dp0."', bat)
            self.assertIn("sync-characterinfo.ps1", ps1)
            self.assertIn("ExecutionPolicy Bypass", bat)
            self.assertIn("ExecutionPolicy Bypass", ps1)
            self.assertIn("FFXI_CHARACTERINFO_DIR", sync)
            self.assertIn("characterinfo-path.txt", sync)
            self.assertIn("sync-characterinfo.ps1", sums)
            self.assertIn("ffxi-character-info.exe", bat)
            self.assertNotIn(".venv", bat)
            self.assertNotIn("server.py", bat)
            self.assertIn("ffxi-character-info.exe", ps1)
            self.assertIn("$PSScriptRoot", ps1)
            self.assertNotIn(".venv", ps1)
            self.assertNotIn("server.py", ps1)
            self.assertIn("start-site.ps1", sums)
            self.assertIn("start-site.bat", sums)
            self.assertIn("https://github.com/gcurrier-org/ffxi-character/wiki", readme)
            self.assertIn("start-site.ps1", readme)
            self.assertIn("Unblock-File", readme)
            self.assertIn("ExecutionPolicy Bypass", readme)
            self.assertNotIn(".venv", readme)
            self.assertNotIn("server.py", readme)
            self.assertNotIn("SITE_DEV", readme)
            self.assertFalse(any(n == "characters.json" or n.endswith("/characters.json") and not n.startswith("examples/") for n in names))
            self.assertFalse(any(n.startswith("tests/") or n.endswith(".pyc") or n.endswith(".log") or n.endswith(".part") or "/.venv/" in n or "__pycache__" in n for n in names))
            with zipfile.ZipFile(os.path.join(out, zips[0])) as z:
                chars = z.read("examples/characters.json").decode("utf-8")
                note = z.read("examples/Testchar-data/notes/welcome.md").decode("utf-8")
            self.assertIn("Testchar", chars)
            self.assertNotIn("Scratcht", chars)
            self.assertIn("Testchar", note)
            # the reference database ships prebuilt (the exe cannot rebuild it), is listed in SHA256SUMS, and the
            # recipe JSON of 0.8.0 is gone
            self.assertIn("web/ref/ref.db", sums)
            self.assertNotIn("web/ref/recipes.json", names)
            self.assertFalse(any(n.startswith("tools/") or "refdb-sources" in n for n in names))
            with zipfile.ZipFile(os.path.join(out, zips[0])) as z:
                db = os.path.join(tmp, "shipped-ref.db")
                with open(db, "wb") as f:
                    f.write(z.read("web/ref/ref.db"))
            import sqlite3
            con = sqlite3.connect(db)
            try:
                self.assertGreater(con.execute("SELECT COUNT(*) FROM recipes").fetchone()[0], 4000)
                self.assertGreater(con.execute("SELECT COUNT(*) FROM items").fetchone()[0], 20000)
                self.assertEqual(con.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0], "3")
                # site 0.8.2: rank caps and the credited crafting rules ship in the database
                self.assertEqual(con.execute("SELECT COUNT(*) FROM craft_ranks").fetchone()[0], 11)
                self.assertGreater(con.execute("SELECT COUNT(*) FROM craft_rules").fetchone()[0], 5)
                # site 0.8.3: material sources, HQ results and desynthesis ship in the database (no fetch at run time)
                self.assertGreater(con.execute("SELECT COUNT(*) FROM item_sources").fetchone()[0], 10000)
                self.assertGreater(con.execute("SELECT COUNT(*) FROM item_sources WHERE origin = 'landsandboat' AND confirmed = 0").fetchone()[0], 0)
                self.assertGreater(con.execute("SELECT COUNT(*) FROM recipe_results WHERE quality != 'nq'").fetchone()[0], 4000)
                self.assertGreater(con.execute("SELECT COUNT(*) FROM desynth_results").fetchone()[0], 1000)
                self.assertGreater(con.execute("SELECT COUNT(*) FROM zones").fetchone()[0], 200)
            finally:
                con.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestCollectLicenses(unittest.TestCase):
    def test_collect_licenses_writes_notice_credits(self):
        # The checks job runs packaging tests before runtime packages or PyInstaller are installed.
        # Point collect_licenses.py at a temporary site-packages of stub distributions so the
        # script still runs and writes NOTICE, without skipping this test.
        script = os.path.join(HERE, "collect_licenses.py")
        tmp = tempfile.mkdtemp(prefix="collect-licenses-")
        try:
            site_pkgs = os.path.join(tmp, "site-packages")
            os.makedirs(site_pkgs)
            names = []
            req = os.path.join(HERE, "requirements-runtime.txt")
            with open(req, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or line.startswith("--"):
                        continue
                    name = line.split("==", 1)[0].strip()
                    if name:
                        names.append(name)
            names.append("pyinstaller")
            for name in names:
                dist_name = name.replace("-", "_") + "-0.0.0.dist-info"
                dist = os.path.join(site_pkgs, dist_name)
                os.makedirs(dist)
                with open(os.path.join(dist, "METADATA"), "w", encoding="utf-8", newline="\n") as f:
                    f.write("Metadata-Version: 2.1\nName: %s\nVersion: 0.0.0\n" % name)
                with open(os.path.join(dist, "LICENSE"), "w", encoding="utf-8", newline="\n") as f:
                    f.write("stub license for %s\n" % name)
                with open(os.path.join(dist, "RECORD"), "w", encoding="utf-8", newline="\n") as f:
                    f.write("%s/METADATA,,\n%s/LICENSE,,\n%s/RECORD,,\n" % (dist_name, dist_name, dist_name))
            py_lic = os.path.join(tmp, "PYTHON-LICENSE.txt")
            with open(py_lic, "w", encoding="utf-8", newline="\n") as f:
                f.write("stub CPython license\n")
            out = os.path.join(tmp, "out")
            proc = subprocess.run(
                [sys.executable, script, "--out", out, "--site-packages", site_pkgs, "--python-license", py_lic],
                cwd=ROOT, capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            notice_path = os.path.join(out, "NOTICE")
            self.assertTrue(os.path.isfile(notice_path))
            with open(notice_path, encoding="utf-8") as f:
                notice = f.read()
            self.assertIn("web/ref/job_abilities.json carries job ability names", notice)
            self.assertIn("web/ref/ref.db (the Recipes page's SQLite database", notice)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
