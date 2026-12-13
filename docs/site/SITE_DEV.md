# FFXI Character Info: site folder (developer notes)

User documentation is on the wiki: https://github.com/gcurrier-org/ffxi-character/wiki
The release zip ships `packaging/README.release.md` as `README.md`, plus `docs/LICENSING.md` and `docs/CODE_SIGNING.md`.

Spec: `characterinfo/spec/website.md` v0.4. Site version is `SITE_VERSION` in `server/server.py` (also `web/js/ui.js`).

```
site/
  start-site.bat              in this checkout: runs ffxi-character-info.exe if present, else .venv\Scripts\python server\server.py
                              the release zip ships packaging/start-site.release.bat as start-site.bat and
                              packaging/start-site.release.ps1 as start-site.ps1 (exe only)
                              all three first run ../packaging/sync-characterinfo.ps1 (repo root packaging/), which updates the
                              Windower copy of the addon if it differs; FFXI_CHARACTERINFO_DIR or characterinfo-path.txt next
                              to the launcher sets the folder (see packaging/BUILD.md)
  server/server.py            local ASGI server (Starlette 1.10.0 + uvicorn 0.55.0), 127.0.0.1 only. Not copied into the zip
  server/config.default.json  shipped defaults; server/config.json (yours, not in the zip) wins when present
  server/requirements.txt     exact pins for a developer .venv (Python 3.14). Not copied into the zip
  web/                        pages, scripts, vendored libraries (web/vendor), reference data (web/ref, all of it)
  tools/                      build_ref.py, build_refdb.py (+ build_recipes.py, recipe_overrides.json, refdb-sources/), make_trust_notes.py (+ trust_source_notes.py) and wiki-capture.py (wiki screenshots). Not copied into the release zip
  tests/                      unittest, node --test and optional Playwright checks. Not copied into the release zip
  logs/                       request log and the campaign cache. The directory is gitignored apart from .gitkeep; the zip ships it empty
```

The addon lives at `characterinfo/` in the repository (not under `site/`). The release zip copies it to `addon/characterinfo/`.

Developer run without the exe (Windows):

```
py -3.14 -m venv .venv
.venv\Scripts\python -m pip install -r server\requirements.txt
start-site.bat --data-root <live-FFXI-Character-folder>
# or: .venv\Scripts\python server\server.py --port 8766 --no-browser --data-root <live-FFXI-Character-folder>
```

A checkout's default `dataRoot` is the repository root (`../..` from `site/server/`), which does not contain
a `characters.json`. Point `--data-root` at the live `FFXI-Character` folder (or at `tests/fixtures/data` for
the synthetic Testchar), or set `dataRoot` in a `server/config.json`. The addon's `output_root` is relative to
the Windower4 folder, so the default `../FFXI-Character` means a folder beside Windower4; an absolute path
also works.

The published exe is built by GitHub Actions. Building that exe locally is a developer option only; see `packaging/BUILD.md`.

Path rules: the config file is `--config`, else `FFXI_SITE_CONFIG`, else `server/config.json`, else
`server/config.default.json`. `dataRoot`, `webRoot` and `travelRefDir` are relative to the config file. When frozen,
the exe's folder is `site/` and `server/` is `<folder of the exe>/server/`. Logs go to `<webRoot>/../logs/site-requests.log`.

Campaign bar: `server/campaigns.py` reads the official PlayOnline topics feed (parser, time-zone conversion and a
background `CampaignService`), `GET /api/campaigns` only serves its in-memory copy, and `web/js/lib/ticker.js` /
`ticker-ui.js` draw the bar. It is separate from the data auto-refresh (own thread, own cache file
`logs/campaigns-cache.json`, own client timer, never part of `/api/version`). A developer run fetches the live feed at
start; set `"campaignTicker": false` in `server/config.json` to stop that. Tests never touch the network: they inject a
fetcher (`cfg["_campaign_fetcher"]`) and read saved, attributed fixtures from `tests/fixtures/campaigns/`.

Data auto-refresh (partial, since 0.7.9): `web/js/lib/autorefresh.js` polls `GET /api/version/<key>` every 3 s. When
the version moves, `ui.js` waits until the user is not mid-click, mid-pick or typing (`InteractionGuard` in
`web/js/lib/partial.js`), then `CharacterData.refresh()` (`web/js/lib/data.js`) reads the manifest and only the sections the
page has used, and returns the keys whose content, status or presence really changed. The header badges are redrawn in place.
A page takes the change itself through `ctx.onUpdate(fn)`: `fn({ changed, data, ... })` redraws only what depends on those
keys and returns what it redrew (or `false` for a full redraw). Tab strips have `strip.update(key, { build, count })`: the shown
tab is rebuilt at once with fields, open details, scroll and focus kept (`web/js/lib/uistate.js`), a hidden one when it is next
opened. Pages without a handler (Missions, Characters) are redrawn as a whole, still without a reload and with the same state
kept. `location.reload()` is never used for data.

Travel reference files live at `web/ref/travel/` and are served read-only at `/ref/travel/`. Rebuild them with the
travel catalog tools, writing into `site/web/ref/travel`. An optional `travelRefDir` in `server/config.json` (relative
to `server/`) can point elsewhere. The site never writes or deletes them (`tools/build_ref.py` also refuses to write
this folder).

Rebuild other reference data: `python tools/build_ref.py` (reads `characterinfo/res/`, `spec/catalog/`, the Trust Guide).

Trust notes (`web/ref/trust_notes.json`) cover every Trust spell in res. `tools/make_trust_notes.py` makes them: a trust in
the Trust Guide keeps its guide text once FFXIclopedia (first) or BG-Wiki confirms it; every other trust gets a record
compiled only from the source lines of its FFXIclopedia page (BG-Wiki when FFXIclopedia has none), by
`tools/trust_source_notes.py`. Nothing is paraphrased or filled in: a field no source states is left empty and listed in
`unconfirmed` with the reason, and lines a wiki itself marks unverified keep that mark and are listed too. Then rerun
`tools/build_ref.py` (it joins the notes into `trusts.json`) and `web/ref/lineups/tools/build_trust_features.py`
(`LINEUP_REF` = this `web/ref`), which rebuilds `trust_features.json` for every trust.

Recipes and items (`web/ref/ref.db`, a SQLite file, the Recipes page) are built by `tools/build_refdb.py` from local files
only, with the standard-library `sqlite3`; it makes no network calls (`tests/test_build_refdb.py` checks the imports of it,
`build_recipes.py` and `build_ref.py`, and runs it with sockets disabled). Its inputs are committed verbatim in
`tools/refdb-sources/` (`craft/recipes.lua`, `res/items.lua`, `res/item_descriptions.lua`, `res/key_items.lua`, `res/jobs.lua`,
`res/races.lua`, `res/slots.lua`, `res/skills.lua`, `res/synth_ranks.lua`, `landsandboat/synth_recipes.sql`), each listed in `sources.json` with its URL,
revision, retrieval date, licence and SHA-256 (the build refuses a file whose hash differs), plus `tools/recipe_overrides.json`
and `tools/craft_rules.json` (site 0.8.2: tolerance tiers, success and HQ estimates, image support, rank caps and the Craft
addon delay, each with its sources; built into the `craft_rules`, `craft_ranks` and `sources` tables and returned by
`/api/recipes` as `rules`, `ranks` and `ruleSources`). `web/js/lib/recipes.js` carries the same numbers, and
`tests/recipes-tolerance.test.mjs` checks the two agree.
Git keeps only those sources and the script; `ref.db` is gitignored.

```
python tools/build_refdb.py                 # writes web/ref/ref.db (about 3 s)
python tools/build_refdb.py --if-stale      # only when it is missing or its inputs changed
```

`server.py` runs the `--if-stale` check itself when it starts from a checkout (so `start-site.bat` in a dev folder builds it),
and `packaging/make_release.py` builds a fresh copy into the staged release, which is how the exe gets it: the exe never
rebuilds `ref.db` (tools/ and the sources are not in the zip); if the file is missing the endpoints answer 503 and the page
says so. To refresh a source, copy the new file over the old one in `tools/refdb-sources/`, update its entry (revision, date,
hash) in `sources.json`, rebuild and rerun the tests.

Tables: `items` (with `level`, `item_level`, `superior_level`, `jobs`/`races`/`slots` bitmasks as in res, `skill`, `damage`,
`delay`, `shield_size`, `description`), `jobs`, `races`, `slots`, `skills`, `tabs`, `recipes` (`group_level` is the level the
page groups by: the craft level, the highest one for Multi-Discipline, NULL for Special and any unconfirmed level),
`recipe_results` (with a `quality` column, `nq` today, for HQ results later), `recipe_crafts`, `recipe_ingredients`,
`recipe_ingredient_items`, `recipe_crystal_items`, `recipe_sources`, `unconfirmed` (field, reason, range), `recipe_differs`,
`sources` and `meta` (schema version, build time, input digest, counts). `item_sources` (vendors, guild shops, mob drops) is
created empty for material sourcing later.

The server reads it read-only (`server/refdb.py`: a fresh `mode=ro` connection per request, parameterised queries) on
127.0.0.1: `GET /api/recipes` (the list, ETag), `/api/recipes/search?q=`, `/api/recipes/detail?key=` (reasons, credits,
the result item's stats), `/api/items/<id>`, `/api/items?name=` and `/api/refdb` (build info). `ref.db` itself is not served.

The recipe list, names and crystal names are the Craft addon's (so `//craft make "<name>"` works). Item ids come from res
(`en`, then the long name), then the alias table in `tools/recipe_overrides.json`; a name with several ids keeps them all.
Craft and level come from LandSandBoat when one uncommented row has the same result, crystal element and ingredients;
level 255 counts as unknown. Everything else comes from the `recipes` entries of `tools/recipe_overrides.json`: the online
check (FFXIclopedia, BG-Wiki, FFXIAH) done once while developing 0.8.0, with every value's source, page revision and date.
A level is filled only when a source gives a number and none gives a different one; the rest is listed in `unconfirmed`
with the reason. Each entry carries `sig` (the Craft recipe it was checked for); if Craft changes that recipe the entry is
not applied and the build prints it under "unused research entries". To refresh the overrides, look the recipes up again by
hand and edit the file; the build itself never goes online, and the site never does either.

Tests: `tests/run_all.sh` (fixture check, Python unittest, `node --test`; browser checks only if Playwright is installed;
`tests/e2e_partial_refresh.py` checks that selections, scroll and focus survive an update and that only changed parts redraw;
`tests/e2e_recipes.py` checks the Recipes page, its grouping by level, equipment stats and that it requests nothing outside
127.0.0.1; `tests/test_refdb_endpoints.py` covers the recipe and item endpoints).
They use a synthetic character (`Testchar`) generated by `tests/fixtures/make_fixtures.py`. Edit the generator, not the
JSON, and rerun it (`--check` fails when the files and the generator disagree). `tests/test_build_ref.py` needs a
Windower `res\` folder via `FFXI_RES_DIR`; otherwise those tests are skipped.
