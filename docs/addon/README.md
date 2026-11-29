# CharacterInfo (Windower 4 addon)

CharacterInfo writes one character's data as JSON files that the FFXI Character Site reads. Version **0.2.0**,
data format "CharacterInfo data spec v0.2" (`schemaVersion "0.2"`). Commands: `//ci` (long form `//characterinfo`).

The addon's development notes, including what has and has not been checked in game, are in `characterinfo/README.md`
in the repository. This page is the install guide that ships in the release zip.

> Third-party addons are not made or supported by the game's publisher.

## Install

1. From the release zip, copy `addon\characterinfo\` into `Windower4\addons\`.
   In a source checkout the same folder is `characterinfo\` at the repository root.
2. The folder includes `data\settings.xml` with the basic settings (`output_root` is `..\FFXI-Character`,
   packet requests allowed, every section on).
3. In game: `//lua load characterinfo`. To unload: `//lua unload characterinfo`.
4. Optional autoload: add `lua load characterinfo` to `Windower4\scripts\init.txt`.

## Output

```
<output_root>\                     default ..\FFXI-Character relative to the Windower folder
  characters.json                  index of all characters (other characters' entries are kept).
                                   Each entry names a character and points at its <Name>-data folder.
                                   A setup example of this file is at the root of the source repository.
  <Name>-data\
    manifest.json                  one entry per existing file
    status.json  profile_stats.json  skills.json  equipment.json  merits.json  job_points.json  currencies.json
    weaponskills.json  abilities.json  key_items.json  spells.json  trusts.json  missions.json  quests.json  travel.json
    bags\<bag>.json
    notes\                         created by the website, not by the addon
```

- Writes are atomic (a temp file, then a swap).
- UTF-8, LF, sorted keys, 2-space indentation.
- The addon does not send anything except the client's own information requests (stats and currencies), and only
  while `allow_packet_requests` is on. It does not contact the internet.

## Names

Quest and mission names in `ci_names.lua` are derived from LandSandBoat (GPL-3.0). Corrections in
`ci_name_overrides.lua` are included; that file's header credits FFXIclopedia, BG-Wiki and LandSandBoat.
Your own `data\name_overrides.lua`, if you add one, wins over both. See `docs/LICENSING.md`.

## Commands

| Command | |
|---|---|
| `//ci` / `//ci help` | command list |
| `//ci update` | write the current character now |
| `//ci status` | capture health per section |
| `//ci settings` | list settings |
| `//ci path` | output folder and this character's data folder |
| `//ci reindex` | rebuild `manifest.json` and `characters.json` from the files on disk |

The full command list is in `characterinfo/README.md` in the source repository.
