# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Runs tools/addon-tests/test_ingest.lua under lua5.1 / lua / luajit (skipped if no Lua interpreter)."""
import os
import shutil
import subprocess
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPT = os.path.join(REPO, "tools", "addon-tests", "test_ingest.lua")
LUA = shutil.which("lua5.1") or shutil.which("luajit") or shutil.which("lua")


class AddonIngestTests(unittest.TestCase):
    @unittest.skipUnless(LUA, "no Lua interpreter on PATH")
    def test_ci_ingest_lua(self):
        r = subprocess.run([LUA, SCRIPT], cwd=REPO, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
