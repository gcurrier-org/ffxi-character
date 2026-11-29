# Install, upgrade, verify and uninstall

## Folder layout

```
<somewhere>\
  Windower4\
    addons\characterinfo\            the addon (copied from addon\characterinfo\ in this zip)
  FFXI-Character\                    the addon's default output folder (sibling of Windower4)
    characters.json                  written by the addon; also a setup example (see USAGE.md)
    <Name>-data\                     written by the addon, one folder per character
      notes\                         your notes
    site\                            extract the release zip here
      ffxi-character-site.exe        the local server (no Python needed)
      _internal\                     runtime files the exe needs - keep next to the exe
      start-site.bat                 starts the exe (this copy only runs the exe)
      web\                           pages, scripts, and web\ref (including weights.json; lineup builders are not in the zip)
      server\config.default.json     default settings (used while server\config.json does not exist)
      server\config.json             your settings, if you create them (not in the zip)
      logs\                          empty in the zip; the site creates site-requests.log on first start
      examples\                      fictional Testchar data and an example note (not your characters)
      addon\characterinfo\           the addon, including data\settings.xml, to copy into Windower
      docs\  licenses\  LICENSE.txt  NOTICE.txt  BUILDINFO.txt  SHA256SUMS.txt
```

If the addon writes somewhere else (its `output_root` setting), either extract the zip into a `site\` folder
inside that output folder, or set `dataRoot` (see "Settings" in `USAGE.md`).

## First install

1. Download `FFXI-Character-Site-v<version>-win64.zip` and the `SHA256SUMS.txt` that sits next to it on the
   Releases page. That file lists the zip itself (and is what step 2 checks). A second `SHA256SUMS.txt`, inside
   the zip, lists every extracted file; use that one after extract (step 4 of Upgrade, or the same command from
   inside `site\`).
2. Verify the zip (PowerShell, in the download folder):
   ```powershell
   (Get-FileHash .\FFXI-Character-Site-v<version>-win64.zip -Algorithm SHA256).Hash.ToLower()
   ```
   The result must equal the line for the zip in the Releases-page `SHA256SUMS.txt`.
3. Right-click the zip → Properties → tick **Unblock** if shown → OK. Extract into `FFXI-Character\site\`.
4. Install the addon: copy `site\addon\characterinfo\` to `Windower4\addons\characterinfo\`. The copy includes
   `data\settings.xml` (basic settings; `output_root` is `..\FFXI-Character`). In game:
   `//lua load characterinfo`, then `//ci update`. To load it automatically, add `lua load characterinfo` to
   `Windower4\scripts\init.txt`.
5. Start the site with `site\start-site.bat`.

To browse the sample character before the addon has written files, start the exe with
`--data-root` pointing at the `examples` folder (see `USAGE.md`).

### Warnings from Windows or your antivirus (unsigned releases)

While releases are unsigned, Windows SmartScreen may show "Windows protected your PC". An unsigned file has no
reputation, and every new version starts again at zero
(<https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation>). After you have checked
the SHA256 in step 2, choose More info > Run anyway.

AVG and Avast CyberCapture hold rare, unrecognized executables the first time they are run or downloaded, upload
them to the vendor's Threat Labs, and keep them until a verdict arrives, normally within a few hours
(<https://support.avg.com/SupportArticleView?l=en&urlName=avg-antivirus-cybercapture>). A newly published exe is
new to that check, so it can be held again after each release. Wait for the verdict, or add the `site\` folder to
the product's exclusions if you trust the download you verified. The program makes no internet requests and
listens on 127.0.0.1 only. If the SHA256 does not match, do not run the file.

## Upgrade

1. Close the site's black window (the old server must not be running).
2. If you have changed `web\ref\lineups\weights.json`, copy it aside. The zip includes that reference file, so
   extracting replaces it. Your `characters.json`, `<Name>-data\` folders (including notes), `server\config.json`
   and log files are outside the files the zip replaces: they sit next to `site\` or are not in the zip.
3. Extract the new zip into the same `site\` folder and allow it to replace files.
4. Optional check that every shipped file arrived intact (PowerShell, inside `site\`):
   ```powershell
   Get-Content .\SHA256SUMS.txt | ForEach-Object { $h,$p = $_ -split '  ',2
     if ((Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash.ToLower() -ne $h) { "CHANGED $p" } }
   ```
   This uses the `SHA256SUMS.txt` inside the extracted `site\` folder, which lists the shipped files rather than
   the zip. No output means all files match. Or run `packaging\verify-sha256.ps1` from a source checkout.
5. Start `start-site.bat`, then press Ctrl+F5 once in the browser so it loads the new pages.
6. If the addon changed, unload it in game (`//lua unload characterinfo`), replace
   `Windower4\addons\characterinfo\` with the new copy, and keep the existing `data\` folder if you have changed
   settings. Then load the addon again. A first install can use the `data\settings.xml` from the zip.

## Uninstall

- Site: close its window and delete `FFXI-Character\site\`. Your character data and notes are outside it.
- Addon: `//lua unload characterinfo`, remove the line from `scripts\init.txt` if you added it, and delete
  `Windower4\addons\characterinfo\`. Its `data\` subfolder holds its settings.
- Character data: delete `FFXI-Character\characters.json` and the `<Name>-data\` folders only if you no longer want them
  (this also deletes your notes).

The site installs no service, writes nothing to the registry and creates no shortcuts.

## Later work

A later release may fold the pages and the read-only reference files into the exe so they cannot be edited on disk.
Your settings, saved scoring weights, logs, the addon and the example character would stay as loose files. See
`docs/ROADMAP.md` in the source repository.
