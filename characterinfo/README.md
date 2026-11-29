# CharacterInfo 0.2.0 (Windower 4 addon)

Writes one character's data as JSON files for the FFXI Character Info site, following **CharacterInfo data spec v0.2**
(`schemaVersion "0.2"`; schemas in `spec/schemas/`). It is meant to replace fullstatdump, fullcurrdump,
fullinvdump and the NavRouter dump. Until it matches them, it runs **next to** them. It uses its own command
(`//ci`), its own settings and cache folder (`addons/CharacterInfo/data/`) and its own output tree, so it does not
conflict with the old addons.

Status: **running on retail (2026-11-29).** Login, zone and job-change updates and folder creation have been checked in game.

## Output

```
<output_root>/                       default: ..\FFXI-Character relative to the Windower folder (<FFXI-Character>)
  characters.json                    index of all characters (merged: other characters' entries are kept)
  <Name>-data/
    manifest.json                    one entry per existing file: key, path, schemaVersion, updatedAt, status
    status.json profile_stats.json skills.json equipment.json merits.json job_points.json currencies.json
    weaponskills.json abilities.json key_items.json spells.json trusts.json missions.json quests.json travel.json
    bags/<api>.json                  inventory safe storage temporary locker satchel sack case wardrobe safe2
                                     wardrobe2..wardrobe8 recycle  (file name = res.bags api name)
```

* Every section file carries the common header: `schemaVersion`, `section`, `updatedAt`, `character {name,key}`,
  `generator {addon,version}`, `trigger` (`load|login|zone|job_change|packet|manual`).
* A section file is written only once its data exists. For example, `profile_stats.json` appears only after
  0x061 and `missions.json`/`quests.json` only after 0x056. `currencies.json` and `travel.json` are always written:
  data never received is `status:"not_received"` with `null` values, never `0` or `[]`.
* Write order is: section files, then `manifest.json`, then `characters.json`.
* Every write is atomic: `<file>.tmp` is written and read back, `<file>` is renamed to `.old`, `.tmp` is renamed to
  `<file>`, and `.old` is removed. On load, `recover()` finishes or rolls back an interrupted swap for every file it owns.
* Output is UTF-8 without BOM, LF line endings, sorted keys, and 2-space indentation (`pretty_print`).
  The addon uses its own encoder (`ci_json.lua`), because Windower's `json` lib can only read.
* **Never written or read:** `site/`, other addons' folders, and any file it does not own. `notes/` is only created
  (empty, together with the other folders) for the site; the addon never writes inside it. It deletes only its own
  `.tmp`/`.old` siblings.
* **Never exported:** passwords, account data, server id, the character's entity id, linkshell, party or friends.
  The character name is the only identity.
* Private caches, which the site never reads: `data/_cache/<name>_056.lua` holds the 0x056 parts, and
  `data/_cache/<name>_state.lua` holds raw packet hex, travel blocks and WS samples. If the cache is lost, the
  travel blocks and WS samples are rebuilt from the addon's own `travel.json`/`weaponskills.json`.

## Triggers (passive events, one-shot timers only, no polling loops)

| Event | What happens |
|---|---|
| `load` (logged in) / `login` | recover files and read caches at once, then wait `login_delay` (15 s). During the wait nothing active happens: no folders, writes, flushes or packet requests; incoming packets are only cached. When it ends: create missing folders (see below), then, with `auto_update_login`, seed packets the client already has (`windower.packets.last_incoming`), request 0x061 + currencies (if allowed) and write everything; without it, write whatever arrived during the wait. |
| `zone change` | all sections. Written `zone_debounce_seconds` (3) after the first 0x056 of the zone-in burst, or after `zone_fallback_seconds` (12). Currencies are requested at most every `currency_request_minutes` (30). Maw inference (below). |
| `job change` | status, profile_stats, abilities, skills, job_points, weaponskills, equipment after `job_change_delay_seconds` (4) |
| login delay over / `job change` (with `auto_checkparam`) | one `/checkparam <me>` snapshot (see below): 3 s after the login delay ends, or `job_change_delay_seconds` + 2 s after the last job change (a new job change restarts the wait). Retried quietly every 5 s for up to 60 s while it cannot run or gets no result (e.g. the job-change menu is still open). |
| incoming 0x061 / 0x113 / 0x118 / 0x063 / 0x056 / 0x055 / 0x008 / 0x034 (HP/SG menus) | cache the packet, then rewrite only the affected sections after `packet_debounce_seconds` (4) |
| `logout` / `unload` | save caches |

Bags: if the inventory is not ready, the addon retries `bag_retry_count` × `bag_retry_delay_seconds` (3 × 3 s).
Outside the Mog House, a Mog House bag (Safe, Storage, Locker, Safe 2) that reads as empty is not written over an
existing file.

## Folder creation

`windower.create_dir` never returns (the game client hangs) when it is asked to create folders under `output_root`,
with or without a trailing slash, so the addon does not use it. Missing folders (`<Name>-data\`, `bags\`, `notes\`
and the addon's own `data\_cache\`) are created together by one Windows `mkdir` run through `os.execute`, once,
when the login delay ends. That briefly flashes a console window and blocks the game for a moment; it happens only
when a folder is actually missing, so normally once per new character. Each folder is tried at most once per
session. If it still does not exist afterwards, one red chat line names the folder(s) to create by hand (then
`//lua r characterinfo`), and writes that need it are skipped.

## /checkparam snapshot (combat values)

The profile packet (0x061) has attack and defense, but no accuracy or evasion. Those come only from the game's own
`/checkparam <me>` command. CharacterInfo types that command (`windower.send_command('input /checkparam <me>')`, the
same as typing it; no packet is injected) once after the login delay and once after a job change (`auto_checkparam`),
and on `//ci checkparam` (alias `//ci cp`).

* The result lines are read from incoming **0x029** (Action Message), by message id, so the game language does not
  matter: 733 `<name>:`, 731 average item level, 712 main accuracy/attack, 713 sub accuracy/attack, 714 ranged
  accuracy/attack, 715 evasion/defense (ids from Windower resources `action_messages`; numbers in Param 1 / Param 2).
  Only lines for your own character inside the capture window count. **Verified on retail (2026-11-29):** login and
  manual sends each delivered all six lines as 0x029 with actor = target = your character.
* Those lines are **blocked from the chat log only inside our own capture window** (6 s after sending, closed 1 s after
  the last line). A `/checkparam` you type yourself still shows normally.
* Stored in `profile_stats.json` as `combat`: `source:"checkparam"`, `packet:"0x029"`, `capturedAt`, `trigger`,
  `itemLevel`, `accuracy`/`attack`, `accuracySecondary`/`attackSecondary`, `rangedAccuracy`/`rangedAttack`,
  `evasion`/`defense`, `mainJob`/`subJob` at capture time and `gearItemIds` (equipped item id per slot 0-15, 0 = empty).
  A line that did not arrive is `null`, never `0`.
* Automatic sends retry quietly. While a menu is open the game refuses the command with "You must close the currently
  open window to use that command." and sends no result lines. An automatic send that gets no lines (or cannot be sent:
  zoning, cutscene, KO) is retried every 5 s until 60 s after the trigger; a new job change restarts that wait. The
  refusal line is hidden during automatic sends (matched on the English text; other languages just retry). No
  Windower menu-open check is used, because none is documented.
* The only failure flag: an automatic snapshot whose 60 s retry span ends after at least one send with no result line
  at all, or a manual send with no result line. Then `combatCheck` is `{status:"no_reply", at}` and the previous
  snapshot is kept. It clears with the next good snapshot. A manual send refused because a menu is open says so in
  chat ("a game menu is open - close it, then //ci cp again") and is not flagged.
* Never during the login delay, while zoning (0x00B until the zone change event), in a cutscene/event (status 4) or KO.
* `notProvided` lists what the game never sends anywhere: `magicAccuracy`, `magicEvasion`, `magicDefenseBonus`,
  `haste`, `storeTp`. They are not estimated.
* Debug: with `debug = true`, `trace.log` gets one line per 0x029 with a checkparam message id (and every 0x029 inside
  the window): `0x029 raw msg=… actor=… target=… p1=… p2=…`, plus any chat text seen inside the window. If the results
  ever stop arriving as 0x029, the trace shows it.

## Debug trace

With `debug = true` the addon also writes `data/trace.log`: each step of loading, character setup, folder creation and
writes, plus the first calls of each event and a few Windower functions. The file is truncated on every load and
capped at 5000 lines. Lines from before the settings are loaded are buffered and written only if debug is on. With
`debug = false` nothing is wrapped or written. A change takes effect on the next load (`//lua r characterinfo`).

## Commands (`//ci`, long form `//characterinfo`)

| Command | |
|---|---|
| `//ci` / `//ci help` | command list |
| `//ci update [all \| <section> … \| bags [bagKey]]` | write now (`trigger:"manual"`). Requests stats/currencies first when allowed, waits `request_wait_seconds` silently, then prints ONE line: `updated 15 sections + 18 bags - site shows it on next page load.` (small updates name the sections). Anything that did not fully work gets a second line, e.g. `not fully updated - currencies: no reply from server (last known values used)`. Aliases: `stats`, `jp`, `ki`, `ws`. |
| `//ci status` | capture health per section (`ok`, or exactly which data type is not captured yet); travel also prints learned counts (`Home Points 106 learned`) which are not a problem |
| `//ci auto [zone\|login\|jobchange] [on\|off]` | show/toggle the auto-update switches |
| `//ci set <setting> <value>` · `//ci set sections.<name> on\|off` · `//ci settings` | change/list settings (saved to `data/settings.xml`) |
| `//ci path` | output root and this character's data folder |
| `//ci checkparam` / `//ci cp` | `/checkparam <me>` snapshot now; prints one line with the values saved (the game's own lines are hidden). Says why when it cannot run (login delay, zoning, cutscene). |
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
| `auto_checkparam` | `true` | `/checkparam <me>` snapshot after the login delay and after a job change (see /checkparam snapshot) |
| `login_delay` | `15` | seconds after login (or a load while logged in) before the addon does anything active; `//ci update` and `//ci reindex` say "try again in a moment" until then |
| `zone_debounce_seconds` / `zone_fallback_seconds` | `3` / `12` | |
| `job_change_delay_seconds` / `packet_debounce_seconds` | `4` / `4` | |
| `bag_retry_count` / `bag_retry_delay_seconds` | `3` / `3` | |
| `pretty_print` | `true` | |
| `allow_packet_requests` | **`true`** | **Changed from the spec draft (`false`) on 2026-11-28.** Lets the addon send the same info requests the client sends when you open the status/currency menus: outgoing 0x061, 0x10F, 0x115. Nothing else is ever sent. |
| `currency_request_minutes` | `30` | throttle for the zone-change currency request (`0` = never on zone change) |
| `request_wait_seconds` | `2` | |
| `announce_auto_updates` | `false` | `true`: automatic updates (login, zone, job change) print the same single summary line; off = silent |
| `import_fullstatdump_cache` | `true` | at login, fill missing mission/quest parts from `addons\fullstatdump\data\<Name>_056_cache.lua` (read-only). Parts received live always win. `//ci status` says how many parts came from there. |
| `capture_minutes` | `30` | |
| `waypoint_menu_ids` | empty | optional EXTRA Waypoint menu ids (comma list). Empty is fine: the built-in defaults (5000-5008 per waypoint, 10121 Lower Jeuno; layout verified on retail with 5005 in Western Adoulin) are always active, never need editing, and sync automatically whenever a Waypoint teleport list opens (capture mode not needed). |
| `visited_zones_verified` | `false` | set to `true` only after bit n = zone id n is confirmed. Until then `visitedZones.zoneIds` is `null` and only `raw` is written. |
| `maw_inference` | `true` | |
| `debug` | `false` | extra chat lines, and `data/trace.log` (see Debug trace) |
| `sections.<name>` | all `true` | per-section on/off (`status` … `travel`, `bags`) |

## Data sources and decisions

* **API** (`get_player/get_items/get_spells/get_key_items/get_abilities/get_info`): status, skills, equipment, bags,
  spells/trusts (`res.spells type == "Trust"`), key items, abilities, WS (sampled per main-hand weapon type and
  accumulated), merits invested, job-point categories, gil, zone.
* **Packets** (offsets from Windower `libs/packets/fields.lua`; see `ci_decode.lua`):
  * 0x061: attributes base/added, attack, defense, 8 resistances, nation rank, home point (`homePointSet`), Unity,
    master level.
  * 0x063 order 2: merits unspent/max and limit points. Order 5: JP/CP per job, which overrides the API like
    fullstatdump does.
  * 0x113/0x118: 191 currencies (`ci_currency_fields.lua`, generated from fields.lua with offsets summed from the
    field sizes). Deeds is read as uint16 at 0xF8, the fullcurrdump fix. fields.lua's "E0" comment for Lightning
    Crystals is a typo for F0.
  * 0x056: quest logs and missions.
  * 0x034: menus 8700–8704 give Home Points (index = bit − 32). Menus 8500/8501 give Survival Guides
    (offset = bit − 96; Rhapsody in White = p1 & 0x2000). All 8 raw words are kept.
  * 0x008: visited zones (raw only).
* **/checkparam** (0x029 messages 731, 712-715): item level, accuracy/attack per hand, ranged accuracy/attack,
  evasion/defense, as a timestamped snapshot (`profile_stats.combat`).
* **Never sent by the game:** magic accuracy, magic evasion, magic defense bonus, haste, Store TP
  (`profile_stats.notProvided`). Magic accuracy depends on the spell's magic skill, and magic evasion on the element,
  so there is no single in-game value; the site lists the magic skill levels instead.
* Maws: a zone change between a past (S) zone and its present twin marks the present zone opened. Manual
  add/remove is applied by the site (`(opened + add) − remove`).

## What is live-verified and what is not

The addon runs on retail. The table below says how far each data source is proven.

| Item | Status |
|---|---|
| 0x034 HP/SG bit decoding | layout proven by NavRouter on a retail client (121/121 HP, 98/98 SG); CharacterInfo's own decoder is tested offline only |
| 0x113/0x118 currencies, 0x061 attributes/attack/defense, 0x063 merits, 0x056 bitfields | same layouts as fullcurrdump/fullstatdump/NavRouter, which work on PC1. Offline test: quest/mission counts and hex match the spec examples taken from the old outputs. |
| 0x061 attack, defense, 8 resistances | **verified** on retail (2026-11-29): equal to the in-game equipment menu (all resistances 0, defense 777) |
| 0x061 master level (0x65), home point field meaning, Unity bit order | **unverified** (fields.lua only) |
| /checkparam results as 0x029 messages 733/731/712-715 | **verified** on retail (2026-11-29, `debug` trace): six lines per send, actor = target = own character |
| 0x063 order 5 (JP/CP per job) | **unverified** (fields.lua only) |
| Enchanted-item charges (extdata) | **unverified**: no real enchanted-item capture yet |
| HP-menu Rhapsody in White | not decoded (`null`) |
| visitedZones bit→zone | raw only, by design |
| Mission/quest **names** | bundled from FullStatDump v5.5's tables (1084 quest names, 502 mission names). Offline test: every name the old addon printed for the captured data is reproduced. See Known gaps for ids with no name. |
| Windows atomic rename sequence | same pattern as NavRouter (`navrouter.lua:427-428`); tested on Linux Lua 5.1 only |
| NavRouter import | file formats verified against copies of the real files from PC1 (`navrouter\hp_index.lua`/`sg_index.lua` rows with `index`/`offset` + `learned`, `Nav-Points.lua` `character`, `maws_opened` zone names, `hp_synced_t`/`sg_synced_t`); import test uses those real copies; the chat line reports home points, survival guides and maws read from the files |

## Missions / quests and the zone-in burst

The client sends the quest and mission log parts (0x056) only when you zone in. An addon loaded later never sees them
(`last_incoming` keeps just the final one, type 0xFFFE = The Voracious Resurgence). CharacterInfo therefore (1) keeps every part it
has seen in its own cache, and (2) fills parts it never saw from FullStatDump's cache file. Without either, `missions.json` is
`partial` and quests are not rewritten until you zone once.

## Known gaps

1. **Names:** `ci_names.lua` is generated from FullStatDump's `quest_names.lua` (LandSandBoat enum, some apostrophes missing) and the
   `MISSION_NAMES` table of `missions.lua`. Ids with no name in those tables stay `name:null`. In one retail capture
   that is now only 2 quests (Jeuno #175 and #186): those bits are in the Jeuno packet log, but LandSandBoat's Jeuno
   enum does not have them (the same numbers in the Abyssea log are different quests, already named there). San d'Oria
   #6 and #9, WotG #15–#53 (including current 53 "Lest We Forget") and AMK #4–#14 (including current 14
   "A Moogle Kupo d'Etat (Fin.)") are filled in `ci_name_overrides.lua` from FFXIclopedia, cross-checked against
   BG-Wiki and LandSandBoat; packet id = wiki mission number minus 1. The old FullStatDump WotG 15–28 and AMK 4–11
   names were wrong and are corrected. The old addon's "id 0 can mean first mission or not started" rule is kept
   (`state:"active"` plus that note). Precedence of corrections: `data/name_overrides.lua` (yours, optional) >
   `ci_name_overrides.lua` (bundled) > `ci_names.lua`.
   Format of `name_overrides.lua`: `return { names = {[log]={[id]='Name'}}, missions = {[missionLog]={[id]='Name'}}, hide = {[log]={[id]=true}}, relocate = {{from_log=,id=,to_log=,name=}} }`.
2. Assault/Campaign completed bitfields (0xC0 second half, 0x30/0x38) are not exported, which matches the old
   outputs.
3. Manifest `stale` is never emitted: the site derives staleness from `updatedAt`.
4. No auto-detection of a character rename. The data folder is keyed by name.
