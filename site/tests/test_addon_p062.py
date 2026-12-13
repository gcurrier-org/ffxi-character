# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Runs tools/addon-tests/test_p062.lua (CharacterInfo 0.2.4: the incoming 0x062 decoder on synthetic fixtures, the
skills.json rank fields and the last-good guard) when a Lua 5.1 interpreter is on PATH; skips cleanly otherwise."""
import os, shutil, subprocess, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LUA = next((shutil.which(n) for n in ("lua5.1", "luajit", "lua") if shutil.which(n)), None)


@unittest.skipUnless(LUA, "no Lua interpreter on PATH")
class AddonP062(unittest.TestCase):
    def test_lua_suite(self):
        r = subprocess.run([LUA, os.path.join("tools", "addon-tests", "test_p062.lua")], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("passed", r.stdout)
        self.assertNotIn("FAIL", r.stdout)


if __name__ == "__main__":
    unittest.main()
