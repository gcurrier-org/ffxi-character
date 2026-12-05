# FFXI Character Info

A local-only website plus a Windower 4 addon that show your Final Fantasy XI characters' stats, inventories,
trusts, missions, travel and notes in a browser. The site runs at `http://127.0.0.1:8765/` on your own PC.
Nothing on the network can reach it. The only thing it fetches from the internet is the public campaign list for the
campaign bar (the PlayOnline news feed, about once an hour; nothing about you or your characters is sent). Set
`campaignTicker` to `false` in `site\server\config.json` and it makes no internet request. No Python is required.

Fan-made tool. Not affiliated with, endorsed or sponsored by the owner of Final Fantasy XI.

Full guides (install, addon, usage, configuration, troubleshooting, licensing and code signing):
https://github.com/gcurrier-org/ffxi-character/wiki

## Quick start

1. Create the folder `FFXI-Character\site\` next to your `Windower4` folder, and extract this zip into that
   `site\` folder.
2. Copy `addon\characterinfo\` into `Windower4\addons\` once. In game, type `//lua load characterinfo`.
   The addon's `output_root` is relative to the Windower4 folder, so the default `../FFXI-Character` means a
   folder beside Windower4. An absolute path also works. When a character is logged in, the addon writes
   `characters.json` and a `<Name>-data\` folder there. If you are already in game when you load it, run
   `//ci update`, or zone once, or `//lua r`.
3. Double-click `start-site.bat`. A server window opens and your browser shows the site. Close that window
   to stop the site. You can also start it from PowerShell with `.\start-site.ps1`. Downloaded scripts may
   be blocked; if PowerShell refuses to run it, use `Unblock-File .\start-site.ps1` or
   `powershell -ExecutionPolicy Bypass -File .\start-site.ps1`.
   Before the site starts, the start script checks your Windower copy of the addon and, if it is older or
   different, copies the addon files from `addon\characterinfo\` over it (never `data\settings.xml` or your data).
   If it updated the addon and you are in game, run `//lua reload characterinfo`. It expects Windower4 next to the
   folder that holds `site\`; to use another folder, set the `FFXI_CHARACTERINFO_DIR` environment variable or put
   the path to the `characterinfo` folder in a text file named `characterinfo-path.txt` next to `start-site.bat`.
   If the folder is not found it says so and the site starts anyway.
   The site shows the new addon version only once the addon has been reloaded and a new capture has run
   (`//ci update`, or the next login or zone change).

Optional: `examples\` is a fictional sample character (Testchar), included as a format reference or demo.
It is not your data. To browse it instead of a live character, start with:

   `ffxi-character-info.exe --data-root examples`

Upgrading from a build that had `ffxi-character-site.exe`: the exe is now `ffxi-character-info.exe`. Stop the
old site, extract this zip over the old `site\` folder, then delete `ffxi-character-site.exe`. The start scripts
run only the new name. Your notes, `config.json` and character data are not in the zip and stay as they are.

Windows or antivirus may warn about this exe until it is code-signed. That is a reputation prompt, not a
virus finding. How to verify the download and what to do next is in the
[Installation](https://github.com/gcurrier-org/ffxi-character/wiki/Installation) and
[Troubleshooting](https://github.com/gcurrier-org/ffxi-character/wiki/Troubleshooting) wiki pages.

## In this folder

- `ffxi-character-info.exe` and `_internal\` — the site. Keep them together.
- `start-site.bat` and `start-site.ps1` — start the exe. Arguments are passed through.
- `sync-characterinfo.ps1` — run by the start scripts to update the Windower copy of the addon (see step 3).
- `web\` — pages and reference data. The Scoring page may save `web\ref\lineups\weights.json`.
- `server\config.default.json` — default settings. Copy it to `server\config.json` if you want to change them;
  upgrades will not replace `config.json`.
- `addon\characterinfo\` — copy this into Windower, including `data\settings.xml`.
- `examples\` — optional fictional Testchar data, as a format reference or demo (see above).
- `logs\` — the site writes `site-requests.log` here.
- `LICENSE.txt`, `NOTICE.txt`, `licenses\`, `docs\LICENSING.md`, `docs\CODE_SIGNING.md` — licence, attribution
  and the code-signing policy.
- `BUILDINFO.txt` and `SHA256SUMS.txt` — build identity, and checksums of the files in this zip. The
  `SHA256SUMS.txt` on the Releases page (next to the zip) checks the zip itself.

GNU General Public License, version 3 only. See `LICENSE.txt`.
