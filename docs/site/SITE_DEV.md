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
  tools/                      build_ref.py, build_refdb.py (+ build_recipes.py, build_extras.py, recipe_overrides.json, craft_rules.json, bgwiki_facts.json, refdb-sources/, research/), make_trust_notes.py (+ trust_source_notes.py) and wiki-capture.py (wiki screenshots). Not copied into the release zip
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
`res/races.lua`, `res/slots.lua`, `res/skills.lua`, `res/synth_ranks.lua`, `res/zones.lua`, `landsandboat/synth_recipes.sql`,
`landsandboat/item_sources.json`), each listed in `sources.json` with its URL,
revision, retrieval date, licence and SHA-256 (the build refuses a file whose hash differs), plus `tools/recipe_overrides.json`
and `tools/craft_rules.json` (site 0.8.2: tolerance tiers, success and HQ estimates, image support, rank caps and the Craft
addon delay, each with its sources; built into the `craft_rules`, `craft_ranks` and `sources` tables and returned by
`/api/recipes` as `rules`, `ranks` and `ruleSources`). `web/js/lib/recipes.js` carries the same numbers, and
`tests/recipes-tolerance.test.mjs` checks the two agree. Site 0.8.3 adds `tools/bgwiki_facts.json` (see Recipe research
below), read by `tools/build_extras.py`.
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
`sources` and `meta` (schema version, build time, input digest, counts). Schema 3 (site 0.8.3) adds: `recipe_results`
rows for HQ1–HQ3 (or `hq` when a source gives no tier) with `confirmed` and `origin`; `recipes.key_item_confirmed`,
`key_item_note`, `hq_note`, `hq_source_id`; `item_sources` (item, kind `vendor`/`guild`/`gather`/`fish`/`drop`, zone id
and text, NPC/mob/method name, position, shop price, a JSON `detail`, `origin` `bg-wiki` or `landsandboat`, `confirmed`,
`source_id`); `zones` (res zones); `desynth`, `desynth_crafts`, `desynth_results`.

The server reads it read-only (`server/refdb.py`: a fresh `mode=ro` connection per request, parameterised queries) on
127.0.0.1: `GET /api/recipes` (the list, ETag), `/api/recipes/search?q=`, `/api/recipes/detail?key=` (reasons, credits,
the result item's stats; 0.8.3: HQ results with stats, key item, desynthesis), `/api/recipes/sources?ids=` (0.8.3: material
sources for up to 200 item ids, plus which recipes desynthesize into them), `/api/items/<id>`, `/api/items?name=` and
`/api/refdb` (build info). `ref.db` itself is not served.

The recipe list, names and crystal names are the Craft addon's (so `//craft make "<name>"` works). Item ids come from res
(`en`, then the long name), then the alias table in `tools/recipe_overrides.json`; a name with several ids keeps them all.
Craft and level come from LandSandBoat when one uncommented row has the same result, crystal element and ingredients;
level 255 counts as unknown. Everything else comes from the `recipes` entries of `tools/recipe_overrides.json`: the online
check (FFXIclopedia, BG-Wiki, FFXIAH) done once while developing 0.8.0, with every value's source, page revision and date.
A level is filled only when a source gives a number and none gives a different one; the rest is listed in `unconfirmed`
with the reason. Each entry carries `sig` (the Craft recipe it was checked for); if Craft changes that recipe the entry is
not applied and the build prints it under "unused research entries". To refresh the overrides, look the recipes up again by
hand and edit the file; the build itself never goes online, and the site never does either.

### Recipe research (site 0.8.3)

HQ results, crafting key items, desynthesis and material sources come from two committed inputs, each built by a
developer-only tool in `tools/research/` (not run by the build, the server or the tests; not in the release zip):

- `tools/refdb-sources/landsandboat/item_sources.json`: vendors (NPC shop scripts), guild shops, HELM points, fishing and
  monster drops for every recipe ingredient and crystal, extracted from a LandSandBoat checkout by
  `tools/research/lsb_item_sources.py` (needs PyYAML). The file records the LandSandBoat commit and the git blob id of
  every file it read; `sources.json` lists it (kind `lsb-extract`, GPL-3.0) with its SHA-256. LandSandBoat is a
  private-server emulator, so these rows are stored as unconfirmed and the page labels them
  "LandSandBoat (private-server emulator data)".
- `tools/bgwiki_facts.json`: the retail cross-check from BG-Wiki item pages (who sells or drops an item, where it is
  gathered or fished; a recipe's HQ results and key item from the craft pages; desynthesis results), with the revision id,
  permalink and timestamp of every page used. `tools/research/bgwiki_fetch.py` fetches the pages through the MediaWiki API
  (`items`, then `desynth`; 50 titles per request, 1.5 s apart) and `tools/research/bgwiki_facts.py` turns them, plus the
  0.8.0 craft pages, into the JSON. Only facts are kept, no page text.

```
python tools/research/lsb_item_sources.py --lsb ../LandSandBoat --commit <sha> --items web/ref/ref.db
python tools/research/bgwiki_fetch.py items   --db web/ref/ref.db --out research/bgitems
python tools/research/bgwiki_fetch.py desynth --db web/ref/ref.db --out research/bgdesynth --skip research/bgitems
python tools/research/bgwiki_facts.py --items research/bgitems research/bgdesynth --crafts <0.8.0 craft pages>
python tools/build_refdb.py
```

`tools/build_extras.py` merges them: a BG-Wiki fact is confirmed; a LandSandBoat source that BG-Wiki also lists (same
item, kind, zone and name) is folded into the BG-Wiki row; the rest stay unconfirmed. HQ tiers BG-Wiki does not list stay
unconfirmed, as do key items only LandSandBoat gives. Desynthesis rates are in neither source and are never shown.
Shop prices are stored as data only (no auction-house data, no price advice). The release name check (`packaging/scrub_check.py`) fails the release zip on the owner's first name as a standalone word;
since the 0.8.3 follow-up it allows the in-game mob name "Glen Crab" as that exact phrase only, so the 3 drop rows that
name this mob ship in `ref.db`. Every other standalone occurrence still fails the check.

Tests: `tests/run_all.sh` (fixture check, Python unittest, `node --test`; browser checks only if Playwright is installed;
`tests/e2e_partial_refresh.py` checks that selections, scroll and focus survive an update and that only changed parts redraw;
`tests/e2e_recipes.py` checks the Recipes page, its grouping by level, equipment stats, the 0.8.3 tree, shopping list,
sources, HQ, key item and desynthesis, and that it requests nothing outside 127.0.0.1 (run it against a server on a copy
of live data with `FFXI_SITE_BASE=http://127.0.0.1:8765 FFXI_RECIPES_CHAR=<key> FFXI_RECIPES_ALCHEMY=<skill>`);
`tests/recipes-roadmap.test.mjs` covers the tree and shopping-list logic; `tests/test_refdb_endpoints.py` covers the recipe and item endpoints).
They use a synthetic character (`Testchar`) generated by `tests/fixtures/make_fixtures.py`. Edit the generator, not the
JSON, and rerun it (`--check` fails when the files and the generator disagree). `tests/test_build_ref.py` needs a
Windower `res\` folder via `FFXI_RES_DIR`; otherwise those tests are skipped.

### Battle Stats (site 0.10.0)

- Source: `.log` files in `<Name>-data/logs/`, written by CharacterInfo 0.4.0 itself (`//ci log on`, `characterinfo/ci_logger.lua`: LF lines, always `[HH:MM:SS] ` stamped, text stripped of colour/auto-translate codes the way Windower's `strip_format` does, one file per day) or by Windower 4's Logger plugin, or uploaded. Logger files: CRLF lines, `\x07`-joined segments, optional `[HH:MM:SS] ` prefix, cp932. Read-only; `server/battle_stats.py` parses and aggregates; no names are hard-coded. The party is the character plus trusts (summon lines, `(Name)` banter, `ref/trusts.json`); foes come from hits, misses and defeats. A fight ends on a zone change, battlefield entry, a defeat or a gap of more than 90 s (timestamps) / the next engagement.
- Endpoints (local, GET are read-only, host/origin checked): `GET /api/battle-stats/<key>/logs` (files, dates, whether stamped), `GET /api/battle-stats/<key>/stats?logs=a.log,b.log&from=YYYY-MM-DD&to=YYYY-MM-DD&enc=all|enemy:<n>|bf:<n>|area:<n>` (Q1–Q5 payload), `GET .../curve?...&fight=all|<file>.<n>` (Q1 only), `PUT /api/battle-stats/<key>/logs/<name>.log` (needs `X-FFXI-Site: 1`, a plain `*.log` name, never overwrites, `maxLogBytes` default 32 MB).
- Job: not in the log, so it is cross-referenced against the site's own data, **per fight** (`JobResolver` in `server/battle_stats.py`, assigned to each fight as `fight["job"]` when the log is parsed, so Q2 members and Q3 follow it):
  1. the character: the latest `<Name>-data/job_history.json` entry (CharacterInfo 0.4.0, `mainJob.abbr`) at or before the fight's start. Entry timestamps are local wall-clock with a numeric offset; the Logger's `[HH:MM:SS]` stamps are local wall-clock too, so the offset is dropped and both are compared as naive local times. The log's date comes from its file name; the parser already carries the clock across midnight (stamps keep counting past 86,400 s), so a fight after midnight is placed on the next day;
  2. otherwise `mainJob.abbr` from `status.json` (CharacterInfo schema `mainJob: {abbr, id, level, name}`), whatever the log's date: used when the history is missing, empty or unreadable, has nothing at or before the fight, or the log has no timestamps. A missing or invalid value stays unknown;
  3. a trust: `ref/trusts.json` by name; any other combatant: unknown, never guessed. No per-log job file is read and no job swaps are inferred from log text.
  `/logs` reports `charJob` (the status.json job) and `jobHistoryEntries`; `stats` Q3 reports `main_job` (first job seen) and `char_jobs` (all, in time order). The parse cache key includes a signature of the history and status job.
- `job_history.json` (CharacterInfo 0.4.0, `characterinfo/ci_jobhistory.lua`): the usual header (`schemaVersion`, `section: "job_history"`, `updatedAt`, `character`, `generator`, `trigger`) plus `entries`: `[{timestamp (ISO 8601, local offset), mainJob {abbr, id, level}, subJob {abbr, id, level} | null, trigger: "login" | "job_change"}]`. Append-only, written with the atomic writer. The first entry is always kept; later ones only when the main or sub job id differs from the last entry (a login with unchanged jobs, or a plain level change, adds nothing). An existing file that is not a job history is left untouched. It is not a manifest section. After an addon update, reload with `//lua reload characterinfo` and capture.
- Frontend: `web/battle_stats.html`, `web/js/pages/battle_stats.js` (DOM, SVG via createElementNS, `<progress>` bars, no inline script/style) and `web/js/lib/battle_stats.js` (pure helpers that write the conclusions). Heuristics to know: DoT spells are a known-names list; NM vs field comes from the "the" article; Q5 verdict bands are reliable >=85%, mostly lands 60-84%, often resisted <60%, <5 casts too few to call.
- Tests: `site/tests/test_addon_logger.py` (runs `tools/addon-tests/test_logger.lua`, then replays a made-up log through the Lua logger, with colour/auto-translate codes mixed in, and checks `battle_stats.parse_log` returns the same fights and totals as for a timestamped Logger file), `site/tests/test_battle_stats.py` (+ `battle_helpers.py`), `site/tests/battle_stats.test.mjs`, `site/tests/e2e_battle_stats.py` (`--shots DIR` saves screenshots).

### Trust Ascension (site 0.9.0, addon 0.3.0)

- CharacterInfo `0.3.0` adds passive read-only decoders `p08e` (Alter Ego Points, incoming `0x08E`, 104 bytes; raw level byte at `0x08 + id` is the exact menu level with no +1 offset) and `p08f` (Celestite state, incoming `0x08F`, 176 bytes) writing `alter_ego_points.json` and `celestite.json`.
- `web/js/lib/ascension.js` holds pure formatting and summary helpers; `web/js/pages/trusts.js` renders the `#trust-ascension` section (with in-place refresh on `alter_ego_points.json` / `celestite.json` changes), `web/js/pages/stats.js` renders the compact summary card on Overview, and `web/js/lib/changes.js` tracks changes in both files.
- Tests: `tools/addon-tests/test_aep_celestite.lua`, `site/tests/test_addon_aep.py`, `site/tests/ascension.test.mjs`, and `site/tests/e2e_ascension.py`.

## Shared Character SQLite DB & Local HTTP Ingest (v1.0.0)

- `site/server/char_db.py` manages `character_data.db` (default `<dataRoot>/character_data.db`, configurable via `characterDb` in `config.json` or `--char-db`), strictly separate from the static read-only `web/ref/ref.db`.
- WAL mode, `busy_timeout=5000`, `foreign_keys=ON`, parameterized queries, `schema_version` migrations (currently v1).
- Tables: `characters`, `section_snapshots`, `section_history`, `ingested_logs`, `log_events` (all log lines, idempotent `dedup_hash`), `fights`, `fight_participants`, `fight_enemies`.
- Localhost-only endpoints:
  - `POST /api/ingest/snapshot` (loopback, Host/Origin validated, no browser `Origin` required for LuaSocket)
  - `POST /api/ingest/log-batch` (UTF-8 or base64 CP932/Shift-JIS lines, idempotent dedup + incremental fight rebuild)
  - `POST /api/ingest/import-logs` (imports `*.json`, `bags/*.json`, `logs/*.log`; moves committed `.log` files into `logs/archive/` without overwriting)
  - `GET /api/logs/archive`, `POST /api/logs/archive/clear`, `DELETE /api/logs/archive` (destructive clear requires `X-FFXI-Site: 1`, refuses symlinks/traversal, deletes only `.log` files strictly inside `logs/archive/`)
  - `GET /api/character/<key>/sections`, `GET /api/character/<key>/<section>` (DB-backed snapshot reads)
