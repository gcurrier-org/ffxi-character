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



class StorageSlipsIngestTests(unittest.TestCase):
    def test_storage_slips_section_ingest_and_api(self):
        import os, shutil, sys, tempfile, threading, urllib.request, urllib.error
        sys.path.insert(0, str(REPO / "site" / "server"))
        import char_db, server as srv_mod

        self.assertTrue(char_db.valid_section_name("storage_slips"))
        tmp = tempfile.mkdtemp(prefix="ffxi-slips-test-")
        try:
            data_root = os.path.join(tmp, "data")
            os.makedirs(os.path.join(data_root, "Scratcht-data"), exist_ok=True)
            cfg_path = os.path.join(tmp, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({"host": "127.0.0.1", "port": 0, "dataRoot": data_root, "webRoot": str(REPO / "site" / "web"), "campaignTicker": False}, f)
            srv = srv_mod.make_server(srv_mod.load_config(cfg_path))
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            self.assertTrue(srv.wait_ready(timeout=5))
            base = f"http://127.0.0.1:{srv.port}"
            try:
                # Before ingest -> 404
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/api/character/scratcht/storage_slips")
                self.assertEqual(ctx.exception.code, 404)

                # Ingest storage_slips snapshot -> 200
                payload = {
                    "schemaVersion": "0.2",
                    "section": "storage_slips",
                    "character": {"key": "scratcht", "name": "Scratcht"},
                    "generator": {"addon": "CharacterInfo", "version": "0.6.0"},
                    "updatedAt": "2026-12-26T14:00:00+01:00",
                    "source": "windower-slips",
                    "total_slips": 2,
                    "total_items": 2,
                    "slips": [
                        {"slip_number": 4, "slip_id": 29315, "slip_name": "Storage Slip 04", "bag": "inventory", "bag_name": "Inventory", "slot": 40, "count": 0, "items": []},
                        {"slip_number": 11, "slip_id": 29322, "slip_name": "Storage Slip 11", "bag": "safe", "bag_name": "Mog Safe", "slot": 5, "count": 2, "items": [{"id": 27667, "name": "Atrophy Chapeau +1"}, {"id": 27811, "name": "Atrophy Tabard +1"}]},
                    ],
                }
                req = urllib.request.Request(
                    f"{base}/api/ingest/snapshot",
                    data=json.dumps({"character": "scratcht", "name": "Scratcht", "section": "storage_slips", "payload": payload}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req) as resp:
                    self.assertEqual(resp.status, 200)

                # Read back via GET /api/character/scratcht/storage_slips
                with urllib.request.urlopen(f"{base}/api/character/scratcht/storage_slips") as resp:
                    self.assertEqual(resp.status, 200)
                    got = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(got["total_slips"], 2)
                self.assertEqual(got["total_items"], 2)
                self.assertEqual(got["slips"][1]["items"][0]["name"], "Atrophy Chapeau +1")
            finally:
                srv.shutdown()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

if __name__ == "__main__":
    unittest.main()
