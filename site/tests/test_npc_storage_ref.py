# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Unit tests for site/web/ref/npc_storage.json (site v1.5.0)."""
import json
import pathlib
import re
import unittest

REPO = pathlib.Path(__file__).resolve().parents[2]
REF_PATH = REPO / "site" / "web" / "ref" / "npc_storage.json"
FORBIDDEN_NAME = "gl" + "en"
ALLOWED_RE = re.compile(rf"\b{FORBIDDEN_NAME}\b(?!\s+crab\b)", re.IGNORECASE)

REQUIRED_IDS = {
    "shami",
    "ephemeral-moogle",
    "monisette",
    "sagheera",
    "divainy-gamainy",
    "oseem",
    "roe-npcs",
    "greyson",
    "voidwatch-officers",
    "joachim",
    "lola",
    "lorissa",
    "porter-moogle",
    "nomad-moogle",
}

KNOWN_REGIONS = {
    "San d'Oria",
    "Bastok",
    "Windurst",
    "Jeuno",
    "Ronfaure",
    "Zulkheim",
    "Norvallen",
    "Gustaberg",
    "Derfland",
    "Sarutabaruta",
    "Kolshushu",
    "Aragoneu",
    "Kuzotz",
    "Elshimo Lowlands",
    "Tavnazian Archipelago",
    "West Aht Urhgan",
    "Arrapago Islands",
    "The Ronfaure Front",
    "The Norvallen Front",
    "The Gustaberg Front",
    "The Derfland Front",
    "The Sarutabaruta Front",
    "The Aragoneu Front",
    "The Sacred City of Adoulin",
    "The Adoulin Islands",
    "East Ulbuka Territory",
    "Escha",
}


class NpcStorageRefTests(unittest.TestCase):
    def test_file_encoding_and_lf(self):
        raw = REF_PATH.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "UTF-8 BOM not allowed")
        self.assertNotIn(b"\r", raw, "CRLF line endings not allowed")
        text = raw.decode("utf-8")
        self.assertIsNone(ALLOWED_RE.search(text), "Owner real name must not appear")

    def test_schema_and_required_npcs(self):
        data = json.loads(REF_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data.get("schema"), "ffxi-ref/1")
        self.assertEqual(data.get("dataset"), "npc_storage")
        records = data.get("records")
        self.assertIsInstance(records, list)
        ids = {r["id"] for r in records}
        self.assertTrue(REQUIRED_IDS.issubset(ids), f"Missing required NPCs: {REQUIRED_IDS - ids}")
        self.assertEqual(len(ids), len(records), "Duplicate NPC ids found")

    def test_record_fields_and_locations(self):
        data = json.loads(REF_PATH.read_text(encoding="utf-8"))
        grid_re = re.compile(r"^[A-Z]-\d{1,2}$|^Mog Garden$")
        key_re = re.compile(r"^[a-z0-9_]+$")
        for r in data["records"]:
            for field in ("id", "who", "where", "stores", "does", "category"):
                self.assertIsInstance(r.get(field), str, f"{r.get('id')}.{field} must be str")
                self.assertTrue(r[field].strip(), f"{r.get('id')}.{field} must be non-empty")
            locs = r.get("locations")
            self.assertIsInstance(locs, list)
            self.assertGreaterEqual(len(locs), 1, f"{r['id']} must have >= 1 location")
            for loc in locs:
                self.assertIn(loc["region"], KNOWN_REGIONS, f"Unknown region {loc['region']} in {r['id']}")
                self.assertRegex(loc["grid"], grid_re, f"Invalid grid {loc['grid']} in {r['id']}")
                # Verify where text mentions both zone and (Region)
                self.assertIn(f"{loc['zone']} ({loc['region']})", r["where"])
            ckeys = r.get("currency_keys", [])
            self.assertIsInstance(ckeys, list)
            for k in ckeys:
                self.assertRegex(k, key_re, f"Invalid currency key {k} in {r['id']}")
            self.assertIsInstance(r.get("sources"), list)
            self.assertGreaterEqual(len(r["sources"]), 1)


if __name__ == "__main__":
    unittest.main()
