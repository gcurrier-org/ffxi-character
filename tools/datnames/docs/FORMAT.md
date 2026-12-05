# Format notes (verified against a retail client's DATs, 2026-12-05)

Every statement below was checked against the bytes of the 26 files listed in the table at the end
(copied read-only from the client folder, SHA256-verified against the originals). Sources cited inline.

## 1. File id to path

* `VTABLE.DAT` (client root): one byte per file id = ROM set (1 = `ROM`, n = `ROMn`, 0 = absent).
* `FTABLE.DAT` (or `ROMn/FTABLEn.DAT`): u16 little-endian per file id; directory = value >> 7,
  file = value & 0x7F; path `ROM{n}/{dir}/{file}.DAT`.
* Sources: Windower ResourceExtractor `Program.GetPath` (Program.cs @ b079a70, reads the root FTABLE
  only), Windower POLUtils `FFXI.GetFilePath` (PlayOnline.FFXI/FFXI.cs, adds the VTABLE / ROMn step),
  GordianXI `docs/world/dat-files.md` ("File-id resolution").
* Checked: all 28 ids resolve with VTABLE byte 1 to exactly the GordianXI paths (55741 and 56281 both
  resolve to `ROM/333/4.DAT`, as GordianXI says).

## 2. d_msg container (Windower ResourceExtractor `DMsgParser.cs` @ b079a70)

Header, 64 bytes, little-endian (C# `StructLayout(Pack = 4)`):

| off | type | field | value in all 26 files |
|---|---|---|---|
| 0x00 | u64 | format | `0x67736D5F64` = "d_msg" |
| 0x08 | u16 | unknown | |
| 0x0A | u8 | encrypted | 1 |
| 0x0C | u64 | version | `0x0000000300000003` |
| 0x14 | u32 | file size | = file length |
| 0x18 | u32 | header size | 64 |
| 0x1C | u32 | offset-table size | 0 (fixed stride) |
| 0x20 | u32 | entry size | 640 |
| 0x24 | i32 | data size | = count * 640 |
| 0x28 | i32 | count | rows |

Encrypted -> every byte of the offset table and the data is bitwise NOT (= XOR 0xFF). GordianXI states
the same rule ("XOR 0xFF on every byte when the header byte at +0x0A is non-zero").

Record (one 640-byte row): i32 sub-entry count n, then n pairs (i32 offset from the row start, i32 type).
Type 1 = i32 number at that offset; type 0 = text: a u32 `1` and 0x18 bytes of metadata, then the
NUL-terminated string at offset + 0x1C (ResourceExtractor `entryoffset += 0x1C`; GordianXI
world-state-and-resources.md "Kind 0 is text (a u32 1, 0x18 bytes of metadata, the NUL-terminated string)").

Every quest and mission row has exactly 3 sub-entries: `[0]` number = the id, `[1]` text = the title,
`[2]` text = "Client: ... Summary: ..." (quests) or "Mission Orders: ..." (missions).

## 3. What the rows mean

* **Row order is not id order** (e.g. San d'Oria quest rows end with ids 107, 59). Always key by sub 0.
* **Quest id = the bit in that log area's 0x056 offer/complete block** (GordianXI: "id = the quest's bit in
  its S2C 0x056 area block"). Confirmed here: of the 1,084 quest ids that both the DAT and CharacterInfo name, 1,062
  agree apart from punctuation/case, and the other 22 are wording differences, not shifted ids (REPORT.md).
* **`+` prefix** = repeatable quest (GordianXI). Stripped from the name, kept as `repeatable`.
* **`__` prefix** (missions) = one indent level per pair (GordianXI). Rows with no prefix in a table that uses
  prefixes are chapter / storyline headings. In SoA and RoV a heading row shares its id with the first mission
  of the chapter (e.g. SoA 110 "The Sacred City of Adoulin" and 110 "__Rumors from the West"); the mission name
  is used for the id and the heading kept as `chapter`. In CoP the headings have their own ids (101, 137, ...),
  which CharacterInfo already names.
* **Ids 1000 / 999** in mission tables: "To begin SoA..."-style start rows and SoA/TVR end rows (`__fin`, `__`).
  Not mission names; excluded.
* **Unused rows**: Japanese placeholders (`SDクエスト32`, `BSミッション24`, `ZLシナリオ1`, `ASミッション00`)
  and English stubs (`FR Quest 0`, `Windurst Quest #22`, `JNQuest`, Coalition 47 `Gather:`). Dropped.
* **Relocated rows**: the Other Areas quest table (ROM/176/64) has rows 1039-1045 and 1047-1049 (Mog Garden
  quests: Full Fields, Green Groves, ...). The Adoulin table (ROM/293/70) is missing exactly bits 39-45 and
  47-49 and has 46. CharacterInfo's bundled override (calibrated against a retail quest log 2026-11-04) already
  says Adoulin bit 39 is "Full Fields" listed under Other Areas. So row 1000+b in Other Areas = Adoulin-block bit
  b shown under Other Areas. Bit 39 is verified by the calibration; 40-45 and 47-49 follow from the same DAT rule
  but are not yet confirmed in game.
* **Text**: every kept title is printable ASCII (checked by a test); decoded as CP932 like ResourceExtractor's
  plain-text path. No FF11 control bytes occur in titles.

## 4. Table -> CharacterInfo log

| CI log | quests table | missions table |
|---|---|---|
| 0 | San d'Oria ROM/176/60 (55706) | San d'Oria ROM/176/67 (55715) |
| 1 | Bastok ROM/176/61 (55707) | Bastok ROM/176/68 (55716) |
| 2 | Windurst ROM/176/62 (55708) | Windurst ROM/176/69 (55717) |
| 3 | Jeuno ROM/176/63 (55709) | Rise of the Zilart ROM/176/70 (55718) — ids are CharacterInfo's "ROZ status ids" |
| 4 | Other Areas ROM/176/64 (55710) | Chains of Promathia ROM/176/71 (55719) |
| 5 | Outlands ROM/176/65 (55711) | Treasures of Aht Urhgan ROM/176/73 (55721) |
| 6 | Aht Urhgan ROM/176/66 (55712) | Wings of the Goddess ROM/196/7 (55723) |
| 7 | Crystal War ROM/196/6 (55722) | A Crystalline Prophecy ROM/222/18 (55735) |
| 8 | Abyssea ROM/242/64 (55713) | A Moogle Kupo d'Etat ROM/223/12 (55736) |
| 9 | Adoulin ROM/293/70 (55739) | A Shantotto Ascension ROM/223/13 (55737) |
| 10 | Coalition ROM/293/71 (55740) | Seekers of Adoulin ROM/293/69 (55738) |
| 11 | | Rhapsodies of Vana'diel ROM/333/4 (55741) |
| 12 | | The Voracious Resurgence ROM/364/36 (55742) |
| 13 | | Assault ROM/176/72 (55720) |
| 14 | | Campaign ROM/196/8 (55724) — res/json only, flagged `verified=false` |

Each pairing was confirmed by content agreement with the current ci_names.lua (per-log rates in REPORT.md),
not only by the GordianXI labels.
