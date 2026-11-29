# FFXI Character Site

A small website that runs only on your own PC and shows what the **CharacterInfo** Windower 4 addon writes about
your characters: stats, inventories, trusts (with lineup suggestions), missions and quests, travel registrations,
and your own notes. It opens at `http://127.0.0.1:8765/` in your normal browser. Nothing on the network can reach
it, and it never contacts the internet.

Fan-made tool. Not affiliated with, endorsed or sponsored by the owner of Final Fantasy XI.

## What you need

- Windows 10 or 11, 64-bit.
- Windower 4 with the CharacterInfo addon (included in this download, see `docs/ADDON.md`).
- A current browser (Edge, Chrome or Firefox).
- **No Python and no other installs.** `ffxi-character-site.exe` contains everything it needs.

## Quick start

1. Create the folder `FFXI-Character\site\` **next to** your `Windower4` folder (for example `D:\Games\FFXI-Character\site\` when Windower is at `D:\Games\Windower4\`).
2. Extract this zip into that `site\` folder.
3. Copy `addon\characterinfo\` into `Windower4\addons\`, then type `//lua load characterinfo` in game.
   The addon writes `characters.json` and a `<Name>-data\` folder into `FFXI-Character\`. That
   `characters.json` is the character list: each entry names a character and points at that character's
   `<Name>-data\` folder. See `docs/USAGE.md` for how to edit it. A setup example of the same file
   lives at the root of the source repository.
4. Double-click `site\start-site.bat` (or `ffxi-character-site.exe`). A black window opens and your browser
   shows the site. Close the black window to stop it.

The zip includes a fictional sample character under `examples\` (Testchar) so you can look around before the addon
has written anything. See `docs/USAGE.md`. Everyday use does not need Python.

Full steps, upgrades, checksums and uninstalling: `docs/DEPLOY.md`. Pages, settings and troubleshooting:
`docs/USAGE.md`.

## Windows warnings

Until the exe is code-signed, Windows SmartScreen may show "Windows protected your PC" for a newly downloaded
`ffxi-character-site.exe`. Signing is pending acceptance by SignPath Foundation (see the repository's
`docs/CODE_SIGNING.md`). That prompt is a reputation warning for new unsigned programs, not a virus finding. Check
the download against `SHA256SUMS.txt` (see `docs/DEPLOY.md`), then choose **More info → Run anyway**.

AVG or Avast CyberCapture can hold an unrecognized exe the first time it is run, send it for a verdict, and
release it after that verdict (often within a few hours). Details are in `docs/DEPLOY.md`.

## Your data

- The site reads the addon's files. It writes notes you add on the Notes page, scoring weights you save
  (`web\ref\lineups\weights.json`), and its own log in `site\logs\`.
- The zip does not contain your `characters.json`, your `<Name>-data\` folders, your notes, your `server\config.json`,
  or log files. It does contain `examples\` (a made-up character) and the reference file `web\ref\lineups\weights.json`.
  If you have edited those weights, copy your file aside before you extract an upgrade.
- `server\config.default.json` is the shipped settings. Your `server\config.json`, if you create one, is left alone.

## License

GNU General Public License version 3 only (GPL-3.0-only), see `LICENSE.txt`. Attribution (LandSandBoat, Windower
Resources, and the community pages named in the reference files) and third-party licences: `NOTICE.txt` and `licenses\`.
The source for a release is the repository tag named in `BUILDINFO.txt`.
