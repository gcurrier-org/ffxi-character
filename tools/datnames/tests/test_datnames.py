# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Run: python -m unittest discover -s tests   (real-DAT tests run when DATNAMES_DAT points at a copy
laid out as ROM/<dir>/<file>.DAT; without it those tests are skipped)."""
import os, struct, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from datnames import dmsg, ffxipath, tables, extract, emit, lualit, compare

def make_dmsg(rows, encrypted=True, stride=640, use_table=False):
    blobs = []
    for rid, name in rows:
        rec = bytearray()
        n = 2
        rec += struct.pack("<i", n)
        head = 4 + 8 * n
        rec += struct.pack("<ii", head, 1)                 # sub 0: number
        rec += struct.pack("<ii", head + 4, 0)             # sub 1: text
        rec += struct.pack("<i", rid)
        rec += struct.pack("<I", 1) + b"\0" * 0x18 + name.encode("cp932") + b"\0"
        if not use_table:
            rec += b"\0" * (stride - len(rec))
        blobs.append(bytes(rec))
    if use_table:
        offs, data = [], b""
        for bl in blobs:
            offs.append((len(bl) << 32) | len(data)); data += bl
        table = b"".join(struct.pack("<Q", o) for o in offs)
        esz = 0
    else:
        data, table, esz = b"".join(blobs), b"", stride
    if encrypted:
        data = bytes(x ^ 0xFF for x in data)
        table = bytes(x ^ 0xFF for x in table)
    hdr = bytearray(64)
    struct.pack_into("<Q", hdr, 0, dmsg.FORMAT)
    hdr[0x0A] = 1 if encrypted else 0
    struct.pack_into("<QIIIIii", hdr, 0x0C, dmsg.VERSION, 64 + len(table) + len(data), 64, len(table), esz, len(data), len(rows))
    return bytes(hdr) + table + data

class Synthetic(unittest.TestCase):
    def test_fixed_encrypted_and_plain(self):
        for enc in (True, False):
            h, rows = dmsg.parse_bytes(make_dmsg([(0, "A Sentry's Peril"), (59, "+Trial by Ice")], encrypted=enc))
            self.assertEqual(h["encrypted"], enc)
            self.assertEqual(rows, [[0, b"A Sentry's Peril"], [59, b"+Trial by Ice"]])

    def test_offset_table(self):
        h, rows = dmsg.parse_bytes(make_dmsg([(1, "x"), (2, "yy")], use_table=True))
        self.assertEqual([r[0] for r in rows], [1, 2])

    def test_rejects_bad_magic(self):
        with self.assertRaises(dmsg.DMsgError):
            dmsg.parse_bytes(b"\0" * 64)

    def test_placeholders(self):
        for s in ("SDクエスト32", "FR Quest 0", "Windurst Quest #22", "JNQuest", "Gather:", ""):
            self.assertTrue(extract.is_placeholder(s), s)
        for s in ("A Sentry's Peril", "Trust: Bastok", "Sally Forth!", "20 in Pirate Years", "...Into the Fire"):
            self.assertFalse(extract.is_placeholder(s), s)

    def test_ffxipath(self):
        with tempfile.TemporaryDirectory() as d:
            vt = bytearray(60000); ft = bytearray(120000)
            vt[55706] = 1; struct.pack_into("<H", ft, 2 * 55706, 176 * 128 + 60)
            for fn, b in (("VTABLE.DAT", vt), ("FTABLE.DAT", ft)):
                with open(os.path.join(d, fn), "wb") as f:
                    f.write(b)
            self.assertEqual(ffxipath.FfxiFiles(d).relpath(55706), "ROM/176/60.DAT")
            with self.assertRaises(KeyError):
                ffxipath.FfxiFiles(d).relpath(55707)

    def test_lualit(self):
        v = lualit.load_return('-- c\nreturn { a = 1, [2] = "x\\"y", {k = true}, --[[ b ]] [0] = { [5] = \'s\' } }, {"id"}')
        self.assertEqual(v[0]["a"], 1); self.assertEqual(v[0][2], 'x"y'); self.assertEqual(v[0][1], {"k": True})
        self.assertEqual(v[0][0], {5: "s"}); self.assertEqual(v[1], {1: "id"})

    def test_classify(self):
        self.assertEqual(compare.classify("Tiger's Teeth", "Tigers Teeth"), "apostrophe/punctuation dropped (+case)")
        self.assertEqual(compare.classify("A Squire's Test II", "A Squires Test Ii"), "apostrophe/punctuation dropped (+case)")
        self.assertTrue(compare.classify("Message on the Wind", "Message on the Winds").startswith("text differs"))

class MissionOrder(unittest.TestCase):
    def tab(self, log, area, rows):
        recs = []
        for i, (rid, name, lvl) in enumerate(rows):
            recs.append({"row": i, "datId": rid, "name": name, "level": lvl, "placeholder": False,
                         "chapterHeading": lvl == 0 and rid not in extract.SPECIAL_MISSION_IDS,
                         **({"special": "x"} if rid in extract.SPECIAL_MISSION_IDS else {})})
        return {"kind": "missions", "log": log, "area": area, "records": recs}

    def test_headings_and_specials(self):
        o = emit.mission_order([self.tab(10, "Seekers of Adoulin", [(110, "The Sacred City of Adoulin", 0),
              (110, "Rumors from the West", 1), (112, "The Geomagnetron", 1), (999, "fin", 1), (1000, "To begin SoA...", 0)])])
        self.assertEqual([(r["id"], r["heading"]) for r in o[10]], [(110, True), (110, False), (112, False)])

    def test_title_row_of_addon_scenarios(self):
        t = self.tab(7, "A Crystalline Prophecy", [(0, "A Crystalline Prophecy", 0), (1, "The Echo Awakens", 0)])
        for r in t["records"]:
            r["chapterHeading"] = False          # ACP has no "__" levels, so the extractor marks no headings
        o = emit.mission_order([t])
        self.assertEqual([(r["id"], r["heading"]) for r in o[7]], [(0, True), (1, False)])

    def test_out_of_order_ids_fail(self):
        with self.assertRaises(emit.OrderError):
            emit.mission_order([self.tab(4, "Chains of Promathia", [(101, "A", 0), (118, "B", 1), (110, "C", 1)])])

    def test_other_logs_ignored(self):
        self.assertEqual(emit.mission_order([self.tab(5, "Treasures of Aht Urhgan", [(1, "x", 0), (0, "y", 0)])]), {})

DAT = os.environ.get("DATNAMES_DAT", "")
HAVE = os.path.isfile(os.path.join(DAT, "ROM", "176", "60.DAT"))

@unittest.skipUnless(HAVE, "no DAT copies")
class RealDats(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tabs = extract.read_all(ffxipath.DirectFiles(DAT, tables.idmap()))
        cls.maps = extract.name_maps(cls.tabs)

    def test_headers(self):
        for t in self.tabs:
            self.assertTrue(t["header"]["encrypted"], t["path"])
            self.assertEqual((t["header"]["headersize"], t["header"]["tablesize"], t["header"]["entrysize"]), (64, 0, 640), t["path"])

    def test_known_rows(self):
        q, m = self.maps["quests"], self.maps["missions"]
        self.assertEqual(q[0][0]["name"], "A Sentry's Peril")
        self.assertTrue(q[0][59]["repeatable"])
        self.assertEqual(m[0][0]["name"], "Smash the Orcish Scouts")
        self.assertEqual(m[4][101]["name"], "Ancient Flames Beckon")
        self.assertEqual(m[10][110]["name"], "Rumors from the West")
        self.assertEqual(m[10][110]["chapter"], "The Sacred City of Adoulin")
        self.assertEqual(m[9][6]["name"], "Sugar-coated Subterfuge")       # LSB ASA enum id 6 agrees

    def test_relocation_complementarity(self):
        rel = {r["id"] for r in self.maps["relocated"]}
        self.assertEqual(rel, {39, 40, 41, 42, 43, 44, 45, 47, 48, 49})
        self.assertFalse(rel & set(self.maps["quests"][9]))                 # Adoulin table lacks exactly these bits
        self.assertIn(46, self.maps["quests"][9])

    def test_mission_order(self):
        o = emit.mission_order(self.tabs)                 # raises if any ordered storyline breaks the rule
        self.assertEqual(sorted(o), [4, 7, 8, 9, 10, 11, 12])
        ids = lambda log: [r["id"] for r in o[log] if not r["heading"]]
        self.assertEqual(ids(4)[0], 110)
        self.assertEqual(ids(4)[-1], 850)                 # The Last Verse
        self.assertIn(280, ids(10))                       # A New Force Arises
        self.assertEqual(ids(11).index(332) - ids(11).index(254), 33)   # The Orb's Radiance is RoV 3-34
        self.assertEqual(ids(7), list(range(1, 12)))

    def test_ascii_only_names(self):
        for t in self.tabs:
            for r in t["records"]:
                if not r["placeholder"]:
                    self.assertTrue(all(0x20 <= ord(c) < 0x7F for c in r["name"]), (t["path"], r["datId"], r["name"]))

if __name__ == "__main__":
    unittest.main()
