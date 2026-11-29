# FFXI Character site (local)

A small website that shows what the CharacterInfo Windower addon writes about your characters:
stats, inventories, trusts, travel registrations and your own notes. It runs only on your PC, at
http://127.0.0.1:8765/, and nothing on the network can reach it. It only reads the addon's files
(it never writes to the game or the addon's data, except the `notes\` folder you upload into).

User install guide: `docs/site/README.md`, `docs/site/DEPLOY.md` and `docs/site/USAGE.md`.
The Windows exe is built by GitHub Actions (`.github/workflows/release.yml`), not on a personal PC.
This folder's `start-site.bat` runs that exe when it is present, and otherwise a developer `.venv`.
The release zip ships a launcher that only runs the exe.

Spec: `characterinfo/spec/website.md` v0.4. Site version 0.6.0.

## Folder layout

```
FFXI-Character\
  characters.json            character list (this checkout: a setup example at the repo root; edit it for your own character(s))
  <Name>-data\               that character's data folder, sitting next to characters.json
    manifest.json, status.json, ..., bags\*.json
    notes\                   your uploaded notes (created on first upload)
  site\
    start-site.bat           double-click to start
    README.md                this file
    server\server.py         the local server (Starlette + uvicorn)
    server\config.json       your settings, if you create them (config.default.json ships instead)
    web\                     the pages, styles, scripts, vendored libraries, reference data
    tools\                   build_ref.py and make_trust_notes.py (developer checkout only; not in the release zip)
    tests\                   developer tests (not needed to run the site)
```

## What you need to install

- For the release zip: nothing. `ffxi-character-site.exe` includes the server. See `docs/site/DEPLOY.md`.
- For a developer checkout: Python 3.14 and `pip install -r server/requirements.txt` inside `site/.venv`.
  A current browser (Edge, Chrome or Firefox). PDFs open in the browser's own viewer.

## Start / stop

1. Extract the release zip into `FFXI-Character\site\` (next to `characters.json`), or work from this checkout.
2. Double-click `site\start-site.bat`. It starts the exe, or `server\server.py` from `.venv` if there is no exe.
   The server opens http://127.0.0.1:8765/ once the port answers.
3. To stop, close the black server window (or press Ctrl+C in it).

If it says the port is already in use, the site is probably already running: just open http://127.0.0.1:8765/.
To use another port, edit `server\config.json` ("port").

## Pages

Pages with distinct categories use a tab strip (arrow keys, Home/End; the last tab is remembered per page and
character, and a link like `stats.html?c=Name#currencies` opens a tab directly). Long tables scroll inside their
panel with sticky headers. Short pages (Characters, Notes) have no tabs.

- **Characters** – one card per character from `characters.json`.
- **Stats** – tabs: Attributes & combat (status, attributes with base/added/shown total, attack/defense, the stats the
  game does not send, shown as "not available"), Skills, Equipment, Merits & JP, Currencies.
- **Inventories** – one tab per bag (used/max, sortable/filterable tables, "last seen" for Mog House bags, charge
  badges). A "where is…" search across all bags shows its results above the tabs.
- **Trusts** – tabs are the Trust Guide roles (learned trusts only), plus "Not learned" (names only). Search and a
  situation filter sit above the tabs. Guide notes are marked unconfirmed until sourced.
- **Missions** – from `missions.json` and `quests.json` (packet 0x056; names come with the data). Missions: one tab per
  `completed[]` storyline (including empty ones such as Bastok and Windurst), plus "Current only" for lines where the
  file only has the current mission (earlier missions are implied, never listed or guessed). Join is by `chapterKey`
  when present, with suffix-stripping of `storylineKey` only as a fallback for older files. Quests: one tab per log
  with entries. Null names show as "Mission #id" / "Quest #id"; unmapped current missions show as "unknown mission #id".
  A partial or missing file shows "not captured yet - zone once in game".
- **Travel** – tabs: Route (planner over Route Navigator's datasets, primary routes plus "Paid shortcuts"), Home
  Points, Survival Guides, Waypoints (joined from `travel.json` `registeredOffsets` to `catalog_wp` by `lsbOffset`,
  not the `wp:<n>` id; a missing list, a status other than ok, or `registeredOffsets: null` means unknown — open a
  Waypoint list in game — never "none learned"; Auction House offsets 4 and 20 are ignored; enigmatic devices 128–131 are
  noted when captured and are not used as routes; Lower Jeuno has no offset and is always available), Maws (past-side ids and Abyssea ids are separate lists:
  `openedZoneIds` vs `abysseaOpenedIds`; Opened = (list ∪ manual add) − manual remove, joined on `maw:<zone>` or
  `maw:abyssea:<zone>`; a null or missing `abysseaOpenedIds` leaves every Abyssea maw unknown, never closed), Other
  travel data. Routes that use unconfirmed data or uncaptured requirements are labelled.
- **Notes** – drag files in (md, txt, pdf, png, jpg, gif, webp; up to 25 MB). Files are never overwritten (a second
  "plan.md" becomes "plan (2).md") and cannot be deleted from the site: use File Explorer for that.

## Security (summary)

Listens on 127.0.0.1 only; rejects requests whose Host is not 127.0.0.1/localhost on the configured port; uploads
need the site's own header and same-origin; only files listed in the manifest are served; `.tmp`/`.old` files are
never read; uploads are checked (name, type, content, size), written to `.part` then renamed; the log shows only
method, path and status. Pages run under a strict Content-Security-Policy (no remote scripts, images or styles).

## Travel data location

Route Navigator's travel files (`_manifest.json`, `nodes.json`, `edges_*.json`, `networks.json`, `catalog_*.json`,
`rules.json`, `enums.json`) live at `site\web\ref\travel\` and are served read-only at `/ref/travel/`.
Rebuild them with the travel catalog tools, writing into `site/web/ref/travel`.
An optional `travelRefDir` in `server\config.json` (relative to `server\`) can point elsewhere.
The site never writes or deletes them (`tools/build_ref.py` also refuses to write this folder).

## Developer notes (build box only)

- Rebuild reference data: `python tools/build_ref.py` (reads `characterinfo/res/`, `spec/catalog/`, the Trust Guide).
- Tests: `tests/run_all.sh` (Python unittest, `node --test`, optional Playwright browser checks).
