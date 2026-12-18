# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Runs tools/addon-tests/test_aep_celestite.lua (CharacterInfo 0.3.0: incoming 0x08E Alter Ego Points & 0x08F
Celestite State decoders, builders, stale/locked states, and verified Scratcht capture) when Lua is on PATH."""
import os, shutil, subprocess, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LUA = next((shutil.which(n) for n in ("lua5.1", "luajit", "lua") if shutil.which(n)), None)


@unittest.skipUnless(LUA, "no Lua interpreter on PATH")
class AddonAepCelestite(unittest.TestCase):
    def test_lua_suite(self):
        r = subprocess.run([LUA, os.path.join("tools", "addon-tests", "test_aep_celestite.lua")], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("passed", r.stdout)
        self.assertNotIn("FAIL", r.stdout)


if __name__ == "__main__":
    unittest.main()
