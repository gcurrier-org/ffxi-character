# Delivery decision

## Chosen: (a) offline script, run on your own PC after game updates

`py extract.py --ffxi "<FINAL FANTASY XI folder>" --out <folder>` reads the DATs read-only and writes a
drop-in `ci_names.lua` plus res-style and JSON tables. Nothing runs inside the game.

Why:
* It is the same shape as Windower's own pipeline: ResourceExtractor is an offline tool run against the
  client folder, and its output is static Lua files.
* It needs only Python 3.9 or newer (`py` on Windows). No build step, no dependencies outside the standard library.
* Titles only change when SE patches the DATs (the last changes to these files were 2026-08-30 and
  2026-11-10). Rerunning after a version update is enough.
* No new in-game failure modes: CharacterInfo keeps loading a plain Lua table, exactly as today.
* The script can print a diff report against the installed tables before anything is replaced.

## Rejected: (b) runtime reading in the addon

Would need the FFXI install path from inside Windower (not established for this setup; Windower's
resources library itself only reads `windower.windower_path .. 'res/'`), ~1.4 MB of byte-wise
decoding in Lua on load, and DAT-format error handling inside the game. More moving parts for a table
that changes a few times a year.

## C# fork of ResourceExtractor: not used

ResourceExtractor targets modern .NET and pulls in Windows-only pieces (map extraction). The tool was written on machines with no .NET SDK, so the parser is a line-by-line Python mirror of
`DMsgParser.Parse` and `Program.GetPath`, and the Lua writer follows `Serializers/LuaFile.cs`.

## Where res-style files should live: the addon folder, not Windower4\res

* Windower's updater manages `res\` from `updates\resources.xml`, which lists exactly the 42 shipped
  files. Whether it leaves extra files alone is not documented, so survival cannot be promised.
* ResourceExtractor issue #48 ("Add quests") is open. If Windower ever ships `res\quests.lua` or
  `res\missions.lua`, the updater would overwrite ours with a different schema and CharacterInfo would
  break without warning.
* `libs/resources.lua` auto-loads every `res\*.lua` (`windower.get_dir(resources_path)`), so a file there
  becomes global to all addons.
* `addons\characterinfo\` is not in Windower's addon manifest (`updates\addons.xml`, 126 addons, no
  characterinfo), so the updater never touches it.

So: install the drop-in `ci_names.lua` (the only file CharacterInfo reads today). If CharacterInfo later
wants the richer res tables (repeatable flag, chapter), put them in `addons\characterinfo\res\` and load
with `dofile(windower.addon_path .. 'res/quests.lua')`. That needs a small addon change (not made).
