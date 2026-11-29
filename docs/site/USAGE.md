# Using the site

Start: `start-site.bat` (or `ffxi-character-site.exe`). The browser opens once the server is ready.
Stop: close the black window or press Ctrl+C in it. Only one copy can run per port. A second start says
"Port 8765 is already in use" and exits. In that case, just open `http://127.0.0.1:8765/`.

## Character list

The site reads `characters.json` from `dataRoot` (by default the folder that contains `site\`, which is where the
addon writes). Each entry registers one character and points at that character's `<Name>-data\` folder sitting next
to the file. Set `name` and `key` to the character's name, and set `dataDir` to the folder name (for example
`Yourchar-data`). Add one object per character. The addon updates this file when you run `//ci update` or
`//ci reindex` in game; you can also edit it by hand.

The `characters.json` at the root of the source repository is a setup example of that file. The checked-in example
registers Scratcht and points at her `Scratcht-data\` folder. Copy or edit that example for your own character(s).

## Example character (in the zip)

`examples\` in the release zip holds a fictional character, Testchar: `examples\characters.json`,
`examples\Testchar-data\`, and `examples\Testchar-data\notes\welcome.md`. Nothing in that folder is from a real
player. To look at Testchar instead of your own list:

```
ffxi-character-site.exe --data-root "%~dp0examples" --no-browser
```

Or pass the same `--data-root` through `start-site.bat`. Your own character files are not modified.

## Pages

| Page | Shows |
|---|---|
| Characters | one card per character in `characters.json` |
| Stats | attributes and combat values, skills, equipment, merits and job points, currencies |
| Inventories | one tab per bag, with search across all bags |
| Trusts | learned trusts by role, not-learned trusts, and lineup suggestions |
| Lineup scoring | the weights behind lineup suggestions; Save writes `web\ref\lineups\weights.json`, Reset restores defaults. What each weight means is in `docs/scoring_spec.md` |
| Missions | missions and quests as the addon captured them; partial data is labelled, never guessed |
| Travel | route planner, Home Points, Survival Guides, Waypoints, Maws and other travel data |
| Notes | your own files per character: drag in md, txt, pdf, png, jpg, gif or webp (up to 25 MB); new folders; tick boxes and **Delete selected** (one confirmation lists what will go) |

Data that the addon has not captured yet is shown as "not captured yet" or "unknown", never as zero or "none".

## Settings

The site reads `site\server\config.json` if it exists, otherwise `site\server\config.default.json`.
To change a setting, copy `config.default.json` to `config.json` and edit the copy. Upgrades ship only
`config.default.json`, so they do not replace `config.json`.

| Key | Default | Meaning |
|---|---|---|
| `port` | `8765` | listen port (always on 127.0.0.1 only) |
| `dataRoot` | `../..` | folder with `characters.json`, relative to the `server\` folder |
| `webRoot` | `../web` | folder with the pages, relative to the `server\` folder |
| `maxUploadBytes` | `26214400` | largest note upload (25 MB) |
| `allowedNoteExtensions` | md txt pdf png jpg jpeg gif webp | note types the Notes page accepts |
| `checkMagicBytes` | `true` | uploads must really be the type their extension says |
| `travelRefDir` | (unset) | optional other folder for travel reference data |

Command-line options (they override the config file):

```
ffxi-character-site.exe [--port N] [--config PATH] [--data-root DIR] [--web-root DIR] [--no-browser] [--version]
```

Environment variables: `FFXI_SITE_PORT`, `FFXI_SITE_CONFIG`. Arguments given to `start-site.bat` are passed on to
the exe. Running the server from a developer `.venv` is described in `docs/site/SITE_DEV.md` in the source repository.

## Logs

`site\logs\site-requests.log` records start-ups, refused requests (403 and 409, with the reason, method, path, and
the Origin, Host and Referer headers) and server errors. It never records cookies, passwords or file contents.
It is capped at about 1 MB × 3 files and rotates by itself. The zip ships an empty `logs\` directory and no log files.

## Security

- Listens on 127.0.0.1 only, never on your network.
- Requests must name the site itself as Host. Changes (upload, new folder, delete, saving weights) need the site's
  private request header and are refused when they carry another site's Origin (only 127.0.0.1, localhost or
  [::1] are accepted; "null" is refused). Other websites cannot change your files.
- Serves only files the addon listed in its manifest, plus your notes. Pages run under a strict
  Content-Security-Policy (no remote scripts, styles or images).

## Troubleshooting

| You see | Do this |
|---|---|
| "Port 8765 is already in use" | the site is already running: open `http://127.0.0.1:8765/`, or close the other window |
| "site pages not found" | the exe is not inside the extracted `site\` folder, or `web\` is missing: extract the whole zip again |
| "no characters.json" / no characters | load the addon in game and run `//ci update`, point `--data-root` at `examples`, or set `dataRoot` |
| a page looks old after an upgrade | press Ctrl+F5 once |
| Windows or antivirus blocked the exe | see `DEPLOY.md`. Verify the checksum first |
| an action is refused on the page | the message names the reason. The same line is in `site\logs\site-requests.log` |
