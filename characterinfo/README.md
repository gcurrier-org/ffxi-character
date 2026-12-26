# CharacterInfo 0.6.0 (Windower 4 addon)

Writes one character's data as JSON files for the FFXI-Character site, following **CharacterInfo data spec v0.2**
(`schemaVersion "0.2"`; schemas in `spec/schemas/`). It is meant to replace fullstatdump, fullcurrdump,
fullinvdump and the NavRouter dump. Until it matches them, it runs **next to** them. It uses its own command
(`//ci`), its own settings and cache folder (`addons/CharacterInfo/data/`) and its own output tree, so it does not
conflict with the old addons.

Status: **0.6.0** (adds local Porter Moogle Storage Slip 01–33 decoding via Windower `libs/slips.lua`, zero extra packets). After updating the addon files, reload it in game with `//lua reload characterinfo` and run a capture (`//ci update`, or the next login or zone change).

## Site storage (site v1.1.0)

The addon itself does not open or write any database. Its output files stay as described below and act as the
durable spool. On the site side, the local server stores what it receives in **one SQLite database per character**,
`<Name>-data/<Name>.db`:

* Snapshots pushed to `POST /api/ingest/snapshot`, and batched log lines pushed to `POST /api/ingest/log-batch`.
* On server startup, existing `<Name>-data/*.json`, `logs/*.log` and a legacy shared `character_data.db` (from site
  1.0.0) are imported into the character's database. The legacy `character_data.db` is left untouched as a backup.
* Log files that were imported successfully are moved to `<Name>-data/logs/archive/`; they are never deleted
  automatically.
* The `[CharacterInfo] zone: <Zone> (<id>)` markers let the site split fights by zone.
* Notes in `<Name>-data/notes/` stay plain files and are not stored in the database.

## Output

```
<output_root>/                       default: ..\FFXI-Character relative to the Windower folder
  characters.json                    index of all characters (merged: other characters' entries are kept)
  <Name>-data/
    manifest.json                    one entry per existing file: key, path, schemaVersion, updatedAt, status
    status.json profile_stats.json skills.json equipment.json merits.json job_points.json currencies.json
    weaponskills.json abilities.json key_items.json spells.json trusts.json missions.json quests.json travel.json
    alter_ego_points.json celestite.json storage_slips.json
    job_history.json                 (since 0.4.0) append-only list of main/sub job with the local time, on login and job change
    logs/<Name>_YYYY.MM.DD.log       (since 0.4.0, only after `//ci log on`) the chat/battle log, one stamped line per message
    bags/<api>.json                  inventory safe storage temporary locker satchel sack case wardrobe safe2
                                     wardrobe2..wardrobe8 recycle  (file name = res.bags api name)
```

* Every section file carries the common header: `schemaVersion`, `section`, `updatedAt`, `character {name,key}`,
  `generator {addon,version}`, `trigger` (`load|login|zone|job_change|packet|manual`).
* A section file is written only once its data exists. For example, `profile_stats.json` appears only after
  0x061 and `missions.json`/`quests.json` only after 0x056. `currencies.json` and `travel.json` are always written:
  data never received is `status:"not_received"` with `null` values, never `0` or `[]`.
* Write order is: section files, then `manifest.json`, then `characters.json`.
* `job_history.json` (since 0.4.0) is not a manifest section: it has the common header plus `entries`, each
  `{timestamp (ISO 8601 with the local offset), mainJob {abbr,id,level}, subJob {abbr,id,level} or null, trigger "login"|"job_change"}`.
  Entries are only ever appended; the first one is always written, later ones only when the main or sub job changed (no noise for a login with
  unchanged jobs). A file the addon cannot read is left as it is. The site (Battle Stats) uses it to tell which job a past fight was played on.
  After updating the addon, reload it with `//lua reload characterinfo` and capture.
* **Chat/battle log (since 0.4.0, `characterinfo/ci_logger.lua`; off by default).** `//ci log on` makes the addon append every chat-log line the
  game shows to `<Name>-data/logs/<Name>_YYYY.MM.DD.log` (the folder is created the first time a line is written, `mkdir` only, as for the data folders).
  This is exactly what Windower's Logger plugin does, so **no other addon or Logger setting is needed**; the site's Battle Stats page reads these files.
  Each line is `[HH:MM:SS] <text>` (24 h local time, LF line ending, a new file at midnight), text taken from the `incoming text` event after the other
  addons' changes (`modified`), with Windower's colour codes (`0x1E`/`0x1F`/`0x7F` and the byte after) and auto-translate brackets (`EF 27`/`EF 28`)
  removed, as Windower's `strip_format` does. A message with embedded line breaks becomes one stamped line per break. Blocked or empty lines are skipped.
  It follows whoever is logged in (log in as another character and the lines go to that character's folder) and logs nothing in the first
  `login_delay` seconds after login (the same window in which the addon itself stays idle). It never sends anything to the game, only reads the text
  the client already shows. The log is not a manifest section and is never rewritten or deleted by the addon, it is append-only; it grows over
  time, so delete old files when you like. `//ci log on|off` is remembered in `settings.xml` (`chat_log`). The log holds chat as shown (tells, linkshell and party talk
  included), so keep the folder private.
* **Localhost HTTP ingest & zone markers (since 0.5.0, `characterinfo/ci_ingest.lua`).** After each atomic section/bag write, the addon pushes the snapshot to `POST http://127.0.0.1:8765/api/ingest/snapshot` (configurable via `ingest_url`, `ingest_enabled`, `ingest_timeout` in `settings.xml`). While `//ci log on` is active, it emits `[HH:MM:SS] [CharacterInfo] zone: <Zone Name> (<id>)` on enable and on zone changes, and flushes batched base64-encoded log lines (50 lines or 5 s) to `POST /api/ingest/log-batch` using Windower 4's bundled `socket.http` + `ltn12`. To guarantee the game thread never stalls, socket timeout is `0.2 s` and any failure activates a `30 s` circuit-breaker backoff while disk files remain the durable spool.
  Settings: `ingest_enabled` (default `true`), `ingest_url` (default `http://127.0.0.1:8765`) and `ingest_timeout`
  (default `0.2` seconds). Since site v1.1.0 the server stores these pushes in `<Name>-data/<Name>.db` (see Site storage).
* Every write is atomic: `<file>.tmp` is written and read back, `<file>` is renamed to `.old`, `.tmp` is renamed to
  `<file>`, and `.old` is removed. On load, `recover()` finishes or rolls back an interrupted swap for every file it owns.
* `skills.json` (since 0.2.4): each crafting skill (ids 48–57, Fishing to Synergy) can also carry `rank` (0–10, the
  synthesis rank id), `rankName` (its name from Windower `res.synth_ranks`, `null` if res has no name) and `capped`
  (`true` when the game says skill-ups have stopped until the rank test). The top level then has
  `craftRanks: {source: "packet 0x062", at: <time the packet arrived>}`. These fields are **absent** (not `0`, not
  `null`) until an incoming 0x062 has been seen, so a file from 0.2.3, or from 0.2.4 before the packet, simply has no
  rank. The last good 0x062 is kept in the state cache, so a reload or a later write never replaces known ranks with
  nothing. **The new fields only appear after `//lua reload characterinfo` and a fresh capture** (the game sends 0x062
  again, or the client still has it and the addon seeds it on load).
* Output is UTF-8 without BOM, LF line endings, sorted keys, and 2-space indentation (`pretty_print`).
  The addon uses its own encoder (`ci_json.lua`), because Windower's `json` lib can only read.
* **Never written or read:** `notes/`, `site/`, other addons' folders, and any file it does not own. It deletes only
  its own `.tmp`/`.old` siblings.
* **Never exported:** passwords, account data, server id, the character's entity id, linkshell, party or friends.
  The character name is the only identity.
* Private caches, which the site never reads: `data/_cache/<name>_056.lua` holds the 0x056 parts, and
  `data/_cache/<name>_state.lua` holds raw packet hex, travel blocks and WS samples. If the cache is lost, the
  travel blocks and WS samples are rebuilt from the addon's own `travel.json`/`weaponskills.json`.

## Triggers (passive events, one-shot timers only, no polling loops)

| Event | What happens |
|---|---|
| `load` (logged in) / `login` (+10 s) | (0.4.0) first entry in `job_history.json`, or one more if the jobs differ from the last entry; then recover files, read caches, seed packets the client already has (`windower.packets.last_incoming`), request 0x061 + currencies (if allowed), write everything |
| `zone change` | all sections. Written `zone_debounce_seconds` (3) after the first 0x056 of the zone-in burst, or after `zone_fallback_seconds` (12). Currencies are requested at most every `currency_request_minutes` (30). Maw inference (below). |
| `job change` | (0.4.0) one entry in `job_history.json` at once when the main or sub job changed (read from Windower's job change event, else the player table). Then: status, profile_stats, abilities, skills, job_points, weaponskills, equipment after `job_change_delay_seconds` (4) |
| incoming 0x061 / 0x062 / 0x113 / 0x118 / 0x063 / 0x056 / 0x055 / 0x008 / 0x08D / 0x034 (HP/SG menus) | cache the packet, then rewrite only the affected sections after `packet_debounce_seconds` (4) |
| `incoming text` (0.4.0, only when `chat_log` is on) | one `[HH:MM:SS] <text>` line appended to the day's log file for the logged-in character (not during the login window, never blocked text); nothing is rewritten and no data section is touched |
| `logout` / `unload` | save caches |

Bags: if the inventory is not ready, the addon retries `bag_retry_count` × `bag_retry_delay_seconds` (3 × 3 s).
Outside the Mog House, a Mog House bag (Safe, Storage, Locker, Safe 2) that reads as empty is not written over an
existing file.

## Commands (`//ci`, long form `//characterinfo`)

| Command | |
|---|---|
| `//ci` / `//ci help` | command list |
| `//ci update [all \| <section> … \| bags [bagKey]]` | write now (`trigger:"manual"`). Requests stats/currencies first when allowed, waits silently until the game has answered, at most `request_timeout_seconds`, then prints ONE line: `updated 15 sections + 18 bags - site shows it on next page load.` (small updates name the sections). If the game did not answer a request, a calm second line says what was kept, e.g. `currencies: kept values from 4 Dec 23:39 (no reply this time)`, and that section is written with manifest status `stale` and its last-received time. Anything else that did not fully work gets a `not fully updated - ...` line. Aliases: `stats`, `jp`, `ki`, `ws`. |
| `//ci status` | capture health per section (`ok`, or exactly which data type is not captured yet); travel also prints learned counts (`Home Points 106 learned`) which are not a problem |
| `//ci auto [zone\|login\|jobchange] [on\|off]` | show/toggle the auto-update switches |
| `//ci set <setting> <value>` · `//ci set sections.<name> on\|off` · `//ci settings` | change/list settings (saved to `data/settings.xml`) |
| `//ci path` | output root and this character's data folder |
| `//ci log [on\|off\|status]` | (0.4.0) switch the built-in chat/battle log on or off (saved in `settings.xml` as `chat_log`, default off), or show whether it is on, the folder and today's file, and how many lines were written this session |
| `//ci reindex` | rebuild `manifest.json` + `characters.json` from the files on disk (deletes nothing) |
| `//ci request <stats\|currencies>` | send the client's own info request once (only with `allow_packet_requests`) |
| `//ci capture <on\|off\|note text>` | one-time layout capture: logs incoming 0x032/0x033/0x034/0x05C menu id + parameter bytes (no NPC id) to `data/_capture/menus-YYYYMMDD.jsonl`. Turns itself off after `capture_minutes`. |
| `//ci maw <add\|remove\|list> [zone]` | manual Cavernous Maw overrides (present-day zone name or id) |
| `//ci import navrouter` | one-time **read-only** import of NavRouter's HP/SG/maw state (sandboxed load of `addons/navrouter/data/*.lua`). Refused if the file names another character. Never overwrites a live menu capture. |

## Settings (`data/settings.xml`; `<global>` plus an optional per-character block)

| Setting | Default | |
|---|---|---|
| `output_root` | `../FFXI-Character` | relative to the Windower folder, or absolute |
| `auto_update_zone` / `auto_update_login` / `auto_update_job_change` | `true` | |
| `zone_debounce_seconds` / `zone_fallback_seconds` | `3` / `12` | |
| `job_change_delay_seconds` / `packet_debounce_seconds` | `4` / `4` | |
| `bag_retry_count` / `bag_retry_delay_seconds` | `3` / `3` | |
| `pretty_print` | `true` | |
| `ingest_enabled` / `ingest_url` / `ingest_timeout` | `true` / `http://127.0.0.1:8765` / `0.2` | (0.5.0) push snapshots and batched log lines to the local site server over localhost HTTP. |
| `chat_log` | **`false`** | (0.4.0) write the chat/battle log to `<Name>-data/logs/`. Switch it with `//ci log on` / `//ci log off`; it is not written until you turn it on. |
| `allow_packet_requests` | **`true`** | **Changed from the spec draft (`false`) by a project decision of 2026-11-28.** Lets the addon send the same info requests the client sends when you open the status/currency menus: outgoing 0x061, 0x10F, 0x115. Nothing else is ever sent. |
| `currency_request_minutes` | `30` | throttle for the zone-change currency request (`0` = never on zone change) |
| `request_wait_seconds` | `2` | Automatic updates (login, job change): wait this long for the requested packets before writing. |
| `request_timeout_seconds` | `6` | `//ci update`: longest wait for the game's answer to the stats / currency request. It writes as soon as both answers are in. |
| `announce_auto_updates` | `false` | `true`: automatic updates (login, zone, job change) print the same single summary line; off = silent |
| `import_fullstatdump_cache` | `true` | at login, fill missing mission/quest parts from `addons\fullstatdump\data\<Name>_056_cache.lua` (read-only). Parts received live always win. `//ci status` says how many parts came from there. |
| `capture_minutes` | `30` | |
| `waypoint_menu_ids` | empty | optional EXTRA Waypoint menu ids (comma list). Empty is fine: the built-in defaults (5000-5008 per waypoint, 10121 Lower Jeuno; layout verified on retail with 5005 in Western Adoulin) are always active, never need editing, and sync automatically whenever a Waypoint teleport list opens (capture mode not needed). |
| `visited_zones_verified` | `false` | **Ignored since 0.2.2.** The bit order of 0x008 is now cited (bit n = zone id n, see Data sources), so `visitedZones.zoneIds` is always written. Kept only so older settings files still load. |
| `maw_inference` | `true` | |
| `debug` | `false` | extra chat lines |
| `sections.<name>` | all `true` | per-section on/off (`status` … `travel`, `bags`) |

## Data sources and decisions

* **API** (`get_player/get_items/get_spells/get_key_items/get_abilities/get_info`): status, skills, equipment, bags,
  spells/trusts (`res.spells type == "Trust"`), key items, abilities, WS (sampled per main-hand weapon type and
  accumulated), merits invested, job-point categories, gil, zone.
  An empty or clearly partial `get_spells()` (empty, or more than 10% / 2 ids smaller than the file already on disk)
  does not overwrite `spells.json` / `trusts.json`.
* **Packets** (offsets from Windower `libs/packets/fields.lua`; see `ci_decode.lua`):
  * 0x061: attributes base/added, attack, defense, 8 resistances, nation rank, home point (`homePointSet`), Unity,
    master level.
  * 0x062 (since 0.2.4): craft rank, level and the Capped flag, read only (the addon never sends or asks for 0x062).
    Layout from Windower `addons/libs/packets/fields.lua` (copy dated 2026-12-05, sha256 d378474f…): `types.craft_skill`
    (line 3126) = `bit[5] Rank` (fn `srank`, i.e. `res.synth_ranks`), `bit[10] Level`, `boolbit Capped`; incoming 0x062
    (lines 3133–3138) = `char[124] _junk1`, then `combat_skill[0x30]` at 0x80, then `craft_skill[0x0A]` at 0xE0 (one
    16-bit word per craft, skill ids 0x30–0x39), then `unsigned short[6]` at 0xF4. CharacterInfo reads the word at
    `0xE0 + 2*i` little-endian: Rank = bits 0–4, Level = bits 5–14, Capped = bit 15 (bits taken from the low end, as
    in the addon's other bit-field decoders). A packet shorter than 0xF4 bytes or with every skill word zero is ignored.
    `level` in `skills.json` still comes from the API; the packet adds only rank and capped.
  * 0x063 order 2: merits unspent/max and limit points. Order 5: JP/CP per job, which overrides the API like
    fullstatdump does.
  * Job-point category ranks come from `get_player().job_points`, which only has them after the 0x08D Job Points
    packets arrived (fields.lua 0x08D; XiPackets `world/server/0x008D`). 0x063 order 5 can arrive first, so a write can
    see `spent > 0` with every rank 0 (seen once: a `//ci update` wrote RDM spent 27 with all ranks 0). Since 0.2.2 such
    all-zero ranks never replace the ranks already in `job_points.json` for that job (`categoriesStatus:
    "kept_previous"`; with nothing on disk: `"not_received"`, section `partial`). Spent/unspent/CP still update, and an
    incoming 0x08D rewrites `job_points.json`.
  * 0x113/0x118: 191 currencies (`ci_currency_fields.lua`, generated from fields.lua with offsets summed from the
    field sizes). Deeds is read as uint16 at 0xF8, the fullcurrdump fix. fields.lua's "E0" comment for Lightning
    Crystals is a typo for F0.
  * 0x056: quest logs and missions. Completed bitfields exist only for the nations and Zilart (type 0x00D0) and
    ToAU/WotG (0x00D8). CoP, ACP, AMK, ASA, SoA, RoV and TVR send only the current mission (0xFFFF / 0xFFFE); the client
    itself shows their completed missions from that value (XiPackets `world/server/0x0056`, fields.lua 0x056 comment).
    Since 0.2.2 `missions.json` lists those as `completed[]` entries with `source: "derived-from-current"`: every
    mission before the current one in story order, taken from `ci_mission_order.lua` (DAT row order, which the datnames
    extractor checks rises with the mission id; LandSandBoat's mission enums agree). Chapter-heading rows are not
    missions and are skipped. Value 0 = nothing; 999 (SoA/RoV/TVR) = whole storyline completed. Inside The Road Forks
    and Three Paths only the missions before the branch are listed (the branch progress field is not decoded). TVR is
    `source: "not_captured"` while active (its packet value is not proven to be the DAT id). Bitfield entries carry
    `source: "packet-0x056"`.
  * 0x034: menus 8700–8704 give Home Points (index = bit − 32). Menus 8500/8501 give Survival Guides
    (offset = bit − 96; Rhapsody in White = p1 & 0x2000). All 8 raw words are kept.
  * 0x008: visited zones. Bit n = zone id n, least significant bit first: the client tests
    `EnterZoneTbl[zid >> 3] & (1 << (zid & 7))` (XiPackets `world/server/0x0008`), and LandSandBoat copies its
    zone-id-indexed visited list straight into the packet. `zoneIds` is written with `raw`; an all-zero table is
    `not_received`.
* **Not available** (2026-11-28): Accuracy, Evasion, Magic Accuracy, Magic Evasion and the rest of
  `profile_stats.notProvided`. No /checkparam parsing.
* Maws: a zone change between a past (S) zone and its present twin marks the present zone opened. Manual
  add/remove is applied by the site (`(opened + add) − remove`).

## What is live-verified and what is not

Version 0.2.0 runs in game. The 0.2.2 changes (derived missions, visited zone ids, job-point guard), the 0.2.3 request wait (reply-aware wait, `stale` status, plain no-reply wording) and the 0.2.4 craft ranks (0x062) are tested offline only; the 0.2.2 data was checked against packet bytes captured in game. The table below says how far each source is proven.

| Item | Status |
|---|---|
| 0x034 HP/SG bit decoding | layout proven by NavRouter on a retail client (121/121 HP, 98/98 SG); CharacterInfo's own decoder is tested offline only |
| 0x113/0x118 currencies, 0x061 attributes/attack/defense, 0x063 merits, 0x056 bitfields | same layouts as fullcurrdump/fullstatdump/NavRouter, which work on PC1. Offline test: quest/mission counts and hex match the spec examples taken from the old outputs. |
| 0x061 resistances, master level (0x65), home point field meaning, Unity bit order | **unverified** (fields.lua only) |
| 0x062 craft rank / Capped bits (0.2.4) | **unverified** (fields.lua only); offline test with synthetic fixtures (`tools/addon-tests/test_p062.lua`) |
| 0x063 order 5 (JP/CP per job) | matches the in-game totals (RDM spent 27 = the cost of the ranks the API reports) |
| Enchanted-item charges (extdata) | **unverified**: no real enchanted-item capture yet |
| HP-menu Rhapsody in White | not decoded (`null`) |
| visitedZones bit→zone | cited (XiPackets client handler, LandSandBoat); a retail capture decodes to 224 real zone ids, no Abyssea zones (not started) |
| Mission/quest **names** | bundled from the local FFXI client DAT title tables (1121 quest names, 595 mission names), with a short `ci_name_overrides.lua` for nation-mission disambiguation and Adoulin quest relocations. See Known gaps. |
| Windows atomic rename sequence | same pattern as NavRouter (`navrouter.lua:427-428`); tested on Linux Lua 5.1 only |
| NavRouter import | file formats verified against copies of the real files from PC1 (`navrouter\hp_index.lua`/`sg_index.lua` rows with `index`/`offset` + `learned`, `Nav-Points.lua` `character`, `maws_opened` zone names, `hp_synced_t`/`sg_synced_t`); import test uses those real copies; the chat line reports home points, survival guides and maws read from the files |

## Missions / quests and the zone-in burst

The client sends the quest and mission log parts (0x056) only when you zone in. An addon loaded later never sees them
(`last_incoming` keeps just the final one, type 0xFFFE = The Voracious Resurgence). CharacterInfo therefore (1) keeps every part it
has seen in its own cache, and (2) fills parts it never saw from FullStatDump's cache file. Without either, `missions.json` is
`partial` and quests are not rewritten until you zone once.

## Known gaps

1. **Names:** `ci_names.lua` is generated from the local FFXI client DAT title tables (the same wording as the in-game
   Missions / Quests windows, including apostrophes). Ids with no name in those tables stay `name:null`. A short
   `ci_name_overrides.lua` keeps only what the DATs do not settle on their own: nation rank-2 branch titles that the
   client repeats (e.g. San d'Oria 8–9 "Journey to Bastok (2)" / "Journey to Windurst (2)") and the Adoulin-block
   quest relocations (Other Areas bits 39–45 and 47–49 → Adoulin). ASA titles follow the client (e.g. "That Which
   Curdles Blood", not the older wiki wording). The old addon's "id 0 can mean first mission or not started" rule is
   kept (`state:"active"` plus that note). Precedence: `data/name_overrides.lua` (yours, optional) >
   `ci_name_overrides.lua` (bundled) > `ci_names.lua`.
   Format of `name_overrides.lua`: `return { names = {[log]={[id]='Name'}}, missions = {[missionLog]={[id]='Name'}}, hide = {[log]={[id]=true}}, relocate = {{from_log=,id=,to_log=,name=}} }`.
2. Assault/Campaign completed bitfields (0xC0 second half, 0x30/0x38) are not exported, which matches the old
   outputs. Their bit-to-mission mapping is not verified.
3. Manifest `stale` (since 0.2.3) is written for `currencies` and `profile_stats` only, when the addon asked the game for fresh values and no answer has arrived. `currencies.json` then carries the last-received time as `updatedAt`; the values are the last ones received. The next answer rewrites the section as `ok`.
4. No auto-detection of a character rename. The data folder is keyed by name.

## Bag readiness (0.3.1)

Bags are written only after the game has finished sending them since login. The addon reads incoming `0x01D`
(Inventory Finish; Windower 4 `libs/packets/fields.lua`): `Flag` @0x04 is 0 when one bag finished updating and 1 when all
bags finished loading; `Bag` @0x05 names the bag (0x12 with Flag 1); the bag bits @0x08 cover bags 0-17, where a set bit
means finished and a clear bit does not necessarily mean unfinished. Rules (`ci_build.bag_decision`):

* Not yet finished: the bag stays dirty and its file on disk is left as is (an empty read then cannot be told from a
  really empty bag); it is written as soon as `0x01D` reports it. A manual `//ci update` writes an unconfirmed bag only
  when it holds items.
* Finished: written literally, slot by slot (an empty bag becomes `used: 0, items: []`).
* Mog House bags read outside the Mog House while empty still keep their file (unchanged).
* The finished state is cleared on logout; when the addon is loaded mid-session it starts from the last `0x01D` the client
  holds (`windower.packets.last_incoming`). Nothing is ever sent to the server for this.
