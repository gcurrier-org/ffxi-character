# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""CharacterInfo 0.4.0 built-in chat/battle log: runs tools/addon-tests/test_logger.lua (unit checks; needs Lua on PATH), then replays a made-up battle log
through the Lua logger (with Windower colour codes and auto-translate tags mixed in) and checks that battle_stats.py reads the result exactly like a
timestamped Windower Logger file."""
import os, shutil, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "server"))
import battle_stats as bs  # noqa: E402
import battle_helpers as bh  # noqa: E402
import test_battle_stats as tb  # noqa: E402

LUA = next((shutil.which(n) for n in ("lua5.1", "luajit", "lua") if shutil.which(n)), None)
SCRIPT = os.path.join("tools", "addon-tests", "test_logger.lua")


def lua(*args):
    return subprocess.run([LUA, SCRIPT] + list(args), cwd=ROOT, capture_output=True, text=True, timeout=120)


@unittest.skipUnless(LUA, "no Lua interpreter on PATH")
class AddonLogger(unittest.TestCase):
    def test_lua_suite(self):
        r = lua()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("passed", r.stdout)
        self.assertNotIn("FAIL", r.stdout)

    def replay(self, tmp, text, name="Testchar", date="2026-12-20", clock="19:00:00"):
        src = os.path.join(tmp, "in.log")
        with open(src, "wb") as f:
            f.write(text.encode("cp932"))
        r = lua("--replay", src, tmp, name, date, clock)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = os.path.join(tmp, name + "-data", "logs", "%s_%s.log" % (name, date.replace("-", ".")))
        self.assertTrue(os.path.isfile(out), out)
        with open(out, "rb") as f:
            return out, f.read()

    def test_round_trip_matches_a_timestamped_windower_logger_file(self):
        plain = tb.synthetic().replace("\r", "")
        decorated = []
        for i, line in enumerate(plain.split("\n")):
            if not line:
                continue
            mid = len(line) // 2
            # Windower colour codes (0x1E / 0x1F plus a code byte) and empty auto-translate tags: all must vanish
            decorated.append("\x1e\x01" + line[:mid] + "\xef\x27\xef\x28" + line[mid:] + "\x1f\x0f" if i % 2 else line)
        tmp = tempfile.mkdtemp(prefix="ffxisite-cilog-")
        self.addCleanup(shutil.rmtree, tmp, True)
        src = os.path.join(tmp, "in.log")
        with open(src, "wb") as f:
            f.write(b"\n".join(self.to_bytes(x) for x in decorated))
        r = lua("--replay", src, tmp, "Testchar", "2026-12-20", "19:00:00")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = os.path.join(tmp, "Testchar-data", "logs", "Testchar_2026.12.20.log")
        with open(out, "rb") as f:
            raw = f.read()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertTrue(raw.startswith(b"[19:00:00] "))
        self.assertNotIn(b"\x1e", raw)
        self.assertNotIn(b"\x1f", raw)
        self.assertNotIn(b"\xef\x27", raw)
        self.assertTrue(bs.sniff_timestamps(out))
        got = bs.parse_log(bs.decode_log(raw), "Testchar", tb.REF, "Testchar_2026.12.20.log", "2026-12-20")
        want = bs.parse_log(bh.add_timestamps(tb.synthetic(), "19:00:00", 2), "Testchar", tb.REF, "Testchar_2026.12.20.log", "2026-12-20")
        self.assertTrue(got["has_ts"])
        self.assertEqual(len(got["events"]), len(want["events"]))
        self.assertEqual([(f["start_ts"], f["end_ts"], f["party_dmg"], f["enemy_dmg"], f["kills"]) for f in got["fights"]],
                         [(f["start_ts"], f["end_ts"], f["party_dmg"], f["enemy_dmg"], f["kills"]) for f in want["fights"]])
        a = bs.build_stats([got], "Testchar", tb.REF, "all")
        b = bs.build_stats([want], "Testchar", tb.REF, "all")
        self.assertEqual(a["summary"], b["summary"])
        self.assertEqual(a["q5"], b["q5"])
        self.assertEqual(bs.build_curve([got], "Testchar", tb.REF, "all", None)["mode"], "time")

    @staticmethod
    def to_bytes(s):
        # code points below 0x100 are raw bytes (ASCII, 0x07 and the injected control bytes); anything above is real text and goes out as cp932
        return b"".join(bytes([ord(ch)]) if ord(ch) < 0x100 else ch.encode("cp932") for ch in s)

    def test_log_is_served_by_the_site_like_any_other_log(self):
        tmp = tempfile.mkdtemp(prefix="ffxisite-cilog-")
        self.addCleanup(shutil.rmtree, tmp, True)
        out, raw = self.replay(tmp, tb.synthetic().replace("\r", ""), name="Scratcht", date="2026-12-20")
        self.assertTrue(bs.LOG_NAME_RE.match(os.path.basename(out)))
        self.assertEqual(bs.log_date_from_name(os.path.basename(out)), "2026-12-20")
        self.assertTrue(bs.sniff_timestamps(out))


if __name__ == "__main__":
    unittest.main()
