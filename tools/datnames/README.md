# datnames

Reads the mission and quest log titles out of **your own** retail FINAL FANTASY XI client files and writes the
name tables that the CharacterInfo addon (`characterinfo/ci_names.lua`) uses. Python 3.9 or newer, standard
library only. It opens the game files read-only and writes only into the `--out` folder.

This is a developer tool. It is not part of the release zip, and the repository contains none of the game's
files: no DATs and no extracted dumps. Only the tool's source, tests and notes are here.

## Run it (also after a game update)

Titles only change when the game's DAT files change, so rerun this after a client update.

1. Update the game as usual, then close it.
2. From a checkout of this repository, in PowerShell (use your own FFXI folder: the one that holds
   `VTABLE.DAT`, `FTABLE.DAT` and the `ROM` folders):

   ```
   cd tools\datnames
   py extract.py --ffxi "C:\Program Files (x86)\PlayOnline\SquareEnix\FINAL FANTASY XI" --out out ^
      --compare-names ..\..\characterinfo\ci_names.lua --compare-overrides ..\..\characterinfo\ci_name_overrides.lua
   ```

   `out` is a scratch folder (git-ignored). Nothing in the game folder or the Windower folder is touched.
3. Read `out\REPORT.md`. It lists every name that changed against the current `characterinfo\ci_names.lua`,
   what was filled in, and what was held back as unverified. Check anything unexpected before you go on.
4. If the report looks right, copy `out\ci_names.lua` over `characterinfo\ci_names.lua` and
   `out\ci_mission_order.lua` over `characterinfo\ci_mission_order.lua`. Use
   `out\ci_name_overrides.candidate.lua` only if you mean to change the overrides, and review its diff first.
5. Run the checks below, commit the new tables, and ship them with the next site release.
6. After installing the updated addon, reload it in game (`//lua reload characterinfo`) and zone once so
   missions and quests are rewritten with the new names.

The extractor stops with an error if a table's header is not the layout it expects, so a game update that
changes the file format fails loudly instead of writing bad names.

## Checks

```
python -m unittest discover -s tests
```

The format and unit tests run anywhere. The tests that read real DAT files run only when `DATNAMES_DAT`
points at a folder with copies laid out as `ROM\<dir>\<file>.DAT`. Keep such copies outside the repository.

## Outputs (in `--out`)

`ci_names.lua` (drop-in names), `ci_mission_order.lua` (drop-in story order of CoP, ACP, AMK, ASA, SoA, RoV and
TVR: DAT row order, heading rows flagged; the run stops if mission ids do not rise with the row order),
`ci_name_overrides.candidate.lua`, `res\quests.lua`, `res\missions.lua`,
`json\*.json`, `REPORT.md`, `report.json` and `dat-manifest.json` (which DAT files were read, with SHA256).

Id scheme: `id = log * 10000 + index`, where `log` is CharacterInfo's log id (quests 0-10 as in `ci_build.lua`
`QUEST_LOGS`, missions 0-14 as in `MLOG`) and `index` is the DAT row id (the 0x056 quest bit or the mission id).
Campaign and TVR id 0 are held back as unverified. See `docs\FORMAT.md` (format and sources) and
`docs\DELIVERY.md` (why this is an offline script).

## Licence and credits

The tool's own code is GPL-3.0-only, like the rest of this repository.

The file-id lookup, the `d_msg` reader and the Lua writer follow the structure of
[Windower ResourceExtractor](https://github.com/Windower/ResourceExtractor)
(`Program.GetPath`, `DMsgParser.Parse`, `Serializers/LuaFile.cs`, read at commit `b079a70`), with the VTABLE/ROMn
step from Windower POLUtils `FFXI.GetFilePath`. The file locations were cross-checked against the
[GordianXI](https://github.com/jimmy58663/GordianXI) notes on the client's DAT files. The Python code is a
port written for this project; it does not include the C# source.

**Licence note:** the ResourceExtractor repository does not publish a licence file (GitHub shows none), so its
terms are not stated. Windower's separate Resources repository, which this project already credits, is BSD-3-Clause;
that does not automatically cover ResourceExtractor. The maintainers should confirm with the Windower team
before this tool is distributed beyond this repository.
