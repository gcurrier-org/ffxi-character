# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Tests for packaging/sync-characterinfo.ps1 (the CharacterInfo sync that start-site runs).

Every run uses temporary folders only. PowerShell (pwsh or Windows PowerShell) is needed; the tests skip when neither is on PATH.
Run: python -m unittest packaging/test_sync_characterinfo.py   (from the repository root)
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(HERE, "sync-characterinfo.ps1")
PS = os.environ.get("SYNC_TEST_SHELL") or shutil.which("pwsh") or shutil.which("powershell")  # SYNC_TEST_SHELL picks one explicitly
UPDATED = "CharacterInfo updated to {v}. If you're in game, run //lua reload characterinfo."


def sha(b):
    return hashlib.sha256(b).hexdigest()


def read(path, mode="rb"):
    with open(path, mode) as f:
        return f.read()


def fingerprint(folder, only=None):
    """Python version of the documented fingerprint: sorted names, '<name>\\t<sha256>\\n', SHA-256 of the UTF-8 text."""
    names = sorted(only if only is not None else (n for n in os.listdir(folder) if os.path.isfile(os.path.join(folder, n)) and (n.lower().endswith(".lua") or n.lower() == "readme.md")))
    text = "".join("%s\t%s\n" % (n, sha(read(os.path.join(folder, n)))) for n in names)
    return sha(text.encode("utf-8"))


def run(*args, env=None, cwd=None):
    cmd = [PS, "-NoProfile"] + (["-ExecutionPolicy", "Bypass"] if os.name == "nt" else []) + ["-File", SCRIPT] + list(args)
    e = dict(os.environ)
    e.pop("FFXI_CHARACTERINFO_DIR", None)
    e.update(env or {})
    p = subprocess.run(cmd, capture_output=True, text=True, env=e, cwd=cwd, timeout=120)
    return p.returncode, [ln for ln in p.stdout.replace("\r\n", "\n").split("\n") if ln.strip()], p.stderr


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def tree(folder):
    out = {}
    for dp, _dns, fns in os.walk(folder):
        for fn in fns:
            p = os.path.join(dp, fn)
            out[os.path.relpath(p, folder).replace(os.sep, "/")] = (sha(read(p)), os.stat(p).st_mtime_ns)
    return out


@unittest.skipUnless(PS, "PowerShell (pwsh or powershell) is not on PATH")
class SyncCharacterInfo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ci-sync-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src = os.path.join(self.tmp, "src", "characterinfo")
        write(os.path.join(self.src, "characterinfo.lua"), "_addon.name = 'CharacterInfo'\n_addon.version = '9.9.9'\n")
        write(os.path.join(self.src, "ci_build.lua"), "-- build v2\n")
        write(os.path.join(self.src, "ci_names.lua"), "return {}\n")
        write(os.path.join(self.src, "README.md"), "# readme v2\n")
        write(os.path.join(self.src, "data", "settings.xml"), "<settings>shipped default</settings>\n")
        self.addons = os.path.join(self.tmp, "Windower4", "addons")
        self.dest = os.path.join(self.addons, "characterinfo")
        # an older install: one file changed, user settings and data the addon wrote
        os.makedirs(self.dest)
        for n in ("characterinfo.lua", "ci_build.lua", "ci_names.lua", "README.md"):
            shutil.copy2(os.path.join(self.src, n), os.path.join(self.dest, n))
        write(os.path.join(self.dest, "ci_build.lua"), "-- build v1 (old)\n")
        write(os.path.join(self.dest, "data", "settings.xml"), "<settings>MY OWN SETTINGS</settings>\n")
        write(os.path.join(self.dest, "data", "name_overrides.lua"), "return {names={}}\n")
        write(os.path.join(self.dest, "my_extra.lua"), "-- not shipped, never touched\n")

    def test_fingerprint_matches_the_documented_definition(self):
        rc, out, _ = run("-Source", self.src, "-PrintFingerprint")
        self.assertEqual(rc, 0)
        self.assertEqual(out, [fingerprint(self.src)])
        # a release zip has no README.md: the fingerprint then covers the .lua files only
        os.remove(os.path.join(self.src, "README.md"))
        rc, out, _ = run("-Source", self.src, "-PrintFingerprint")
        self.assertEqual(out, [fingerprint(self.src)])

    def test_real_repository_addon_fingerprints(self):
        src = os.path.join(ROOT, "characterinfo")
        rc, out, _ = run("-Source", src, "-PrintFingerprint")
        self.assertEqual((rc, out), (0, [fingerprint(src)]))

    def test_differs_then_copies_only_shipped_files(self):
        before = tree(self.dest)
        rc, out, err = run("-Source", self.src, "-Target", self.dest)
        self.assertEqual((rc, out), (0, [UPDATED.format(v="9.9.9")]), err)
        for n in ("characterinfo.lua", "ci_build.lua", "ci_names.lua", "README.md"):
            self.assertEqual(read(os.path.join(self.dest, n)), read(os.path.join(self.src, n)), n)
        after = tree(self.dest)
        for keep in ("data/settings.xml", "data/name_overrides.lua", "my_extra.lua"):
            self.assertEqual(after[keep], before[keep], keep + " must be untouched")
        self.assertEqual(sorted(after), sorted(before), "no files added (no backups) and none removed")
        self.assertEqual(fingerprint(self.dest, only=sorted(n for n in os.listdir(self.src) if n.endswith((".lua", ".md")))), fingerprint(self.src))

    def test_match_prints_up_to_date_and_writes_nothing(self):
        run("-Source", self.src, "-Target", self.dest)
        before = tree(self.dest)
        rc, out, err = run("-Source", self.src, "-Target", self.dest)
        self.assertEqual((rc, out), (0, ["CharacterInfo up to date (9.9.9)"]), err)
        self.assertEqual(tree(self.dest), before, "a matching install is not rewritten (same contents and times)")

    def test_a_missing_installed_file_counts_as_different(self):
        os.remove(os.path.join(self.dest, "ci_names.lua"))
        rc, out, _ = run("-Source", self.src, "-Target", self.dest)
        self.assertEqual(out, [UPDATED.format(v="9.9.9")])
        self.assertTrue(os.path.isfile(os.path.join(self.dest, "ci_names.lua")))

    def test_without_readme_in_the_source_the_installed_readme_is_left_alone(self):
        os.remove(os.path.join(self.src, "README.md"))
        write(os.path.join(self.dest, "README.md"), "# installed readme\n")
        rc, out, _ = run("-Source", self.src, "-Target", self.dest)
        self.assertEqual(out, [UPDATED.format(v="9.9.9")])
        self.assertEqual(read(os.path.join(self.dest, "README.md"), "r"), "# installed readme\n")
        rc, out, _ = run("-Source", self.src, "-Target", self.dest)
        self.assertEqual(out, ["CharacterInfo up to date (9.9.9)"])

    def test_missing_windower_addons_folder_is_reported_and_skipped(self):
        gone = os.path.join(self.tmp, "NoWindower", "addons", "characterinfo")
        rc, out, _ = run("-Source", self.src, "-Target", gone)
        self.assertEqual(rc, 0)
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("Windower addons folder not found: "), out)
        self.assertIn("CharacterInfo sync skipped", out[0])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "NoWindower")), "nothing is created")

    def test_missing_characterinfo_folder_is_reported_and_skipped(self):
        os.makedirs(os.path.join(self.tmp, "W2", "addons"))
        rc, out, _ = run("-Source", self.src, "-Target", os.path.join(self.tmp, "W2", "addons", "characterinfo"))
        self.assertEqual(rc, 0)
        self.assertIn("CharacterInfo is not installed in ", out[0])
        self.assertIn("Sync skipped", out[0])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "W2", "addons", "characterinfo")))

    def test_missing_source_never_fails(self):
        rc, out, _ = run("-Source", os.path.join(self.tmp, "nope"), "-Target", self.dest)
        self.assertEqual(rc, 0)
        self.assertTrue(out[0].startswith("CharacterInfo sync skipped: the addon files that ship with this site were not found"), out)

    def test_target_from_environment_variable(self):
        rc, out, _ = run("-Source", self.src, "-ConfigDir", self.tmp, env={"FFXI_CHARACTERINFO_DIR": self.dest})
        self.assertEqual(out, [UPDATED.format(v="9.9.9")])

    def test_target_from_config_file_next_to_the_launcher(self):
        cfg = os.path.join(self.tmp, "site")
        write(os.path.join(cfg, "characterinfo-path.txt"), "# where Windower keeps the addon\n\n%s\n" % self.dest)
        rc, out, _ = run("-Source", self.src, "-ConfigDir", cfg)
        self.assertEqual(out, [UPDATED.format(v="9.9.9")])

    def test_environment_variable_beats_the_config_file(self):
        cfg = os.path.join(self.tmp, "site")
        write(os.path.join(cfg, "characterinfo-path.txt"), os.path.join(self.tmp, "wrong", "addons", "characterinfo") + "\n")
        rc, out, _ = run("-Source", self.src, "-ConfigDir", cfg, env={"FFXI_CHARACTERINFO_DIR": self.dest})
        self.assertEqual(out, [UPDATED.format(v="9.9.9")])

    def test_default_target_is_windower4_next_to_the_ffxi_character_folder(self):
        site = os.path.join(self.tmp, "FFXI-Character", "site")
        os.makedirs(site)
        rc, out, _ = run("-Source", self.src, "-ConfigDir", site)  # <tmp>/FFXI-Character/site/../../Windower4/addons/characterinfo
        self.assertEqual(out, [UPDATED.format(v="9.9.9")])

    def test_script_has_no_private_paths_or_names(self):
        text = read(SCRIPT, "r").lower()
        self.assertNotIn("ffxipal", text)
        self.assertNotIn("glen", text)


if __name__ == "__main__":
    unittest.main()
