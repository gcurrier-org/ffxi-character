# FFXI Character Info

A local-only website plus a Windower 4 addon that let you browse your Final Fantasy XI characters' stats,
inventories, crafting recipes, trusts, missions, travel registrations and your own notes in a browser. The addon writes JSON files and pushes
snapshots and log lines to the local site server, which stores them in SQLite. The site reads only from that
database for display and runs on `127.0.0.1` only.

Fan-made tool. Not affiliated with, endorsed or sponsored by the owner of Final Fantasy XI.

**Download:** the Windows x64 zip is on the [Releases](https://github.com/gcurrier-org/ffxi-character/releases) page. No Python is needed.

**Guides:** [Installation](https://github.com/gcurrier-org/ffxi-character/wiki/Installation), [Addon](https://github.com/gcurrier-org/ffxi-character/wiki/Addon-Installation), and [Usage](https://github.com/gcurrier-org/ffxi-character/wiki/Site-Usage). Full docs are on the [wiki](https://github.com/gcurrier-org/ffxi-character/wiki).

Current versions: site **1.5.2**, CharacterInfo addon **0.6.0**.

**Spells tab update (site 1.5.2):**
- **Spells tab (Stats):** **Unlearned by job** keeps the **Category** column and adds a **Usable By** column that lists every job that learns the spell with its level, in the same format as the learned-spell tabs (for example `WHM 1 · RDM 3 · PLD 5`). Only the character's current main job opens automatically; the other jobs stay collapsed and can still be expanded. If the main job has no unlearned spells, none opens. **Learn level** and **Usable By** can be sorted by clicking their headers; clicking again reverses the order. The default order is Learn level, lowest first, with Usable By breaking ties, and sorting by Usable By uses Learn level to break ties. An **Element** filter (**All** plus the elements present in that list) is on **Unlearned by job** and on each learned-spell category tab. Sorting or filtering keeps each job's expanded or collapsed state. Jobs, levels and elements come only from the site's reference data. The CharacterInfo addon stays **0.6.0**.

**Selh'teus lineup save fix (site 1.5.1):**
- **Custom Lineup Builder:** **Save as script** and **Save draft** no longer fail with "invalid trust name" when Selh'teus is in the lineup. The server's trust-name check rejected apostrophes; it now allows them, because script lines wrap each trust name in double quotes (`input /ma "Selh'teus" <me>`). The other checks that block script injection (double quotes, semicolons, slashes, backslashes, line breaks and NUL) are unchanged, and all 122 trust names in Windower's `res/spells.lua` pass validation. The CharacterInfo addon stays **0.6.0**.
- **Battle Stats: fights no longer merge after the auto-refresh sync imports a log:** The `/api/version` sync imported pending `.log` files without the trust reference data, so the fight rebuild treated trusts such as Selh'teus and Ullegore as enemies and merged separate fights (five Harpimaira fights became three). The sync now passes the loaded reference data, every character database keeps that reference data as a fallback for rebuilds that are called without it, and a rebuild that still has no reference data no longer replaces fights that are already stored. The once-per-start derived-fight rebuild on the first Battle Stats read now waits until reference data is available, so databases that already stored merged fights are rebuilt correctly after upgrading.
- **Battle Stats: "completely resists" no longer creates a fake enemy:** A line such as `The Harpimaira completely resists the spell.` was read as an enemy named "Harpimaira completely". It is now recorded as a resist on Harpimaira.
- **Battle Stats timeline wording (site 1.5.1):** The per-mob synced fight timeline now uses plain wording. The legend says **Fights in average** instead of "Active fights n(t)", the right axis reads "5 fights" (or "1 fight"), and the axis titles are "Average party damage per fight" and "Average enemy damage per fight". The hover readout says, for example, "1:10–1:15 (average across 3 of 5 fights)". A footnote under the legend explains that every fight starts at 0:00, that each bar is the average damage per fight during those seconds, and that the dashed line shows how many fights that average is based on. The DoT uptime explanation is a separate line below it. The headline and section intro use the same wording. The dashed line and all calculations are unchanged.

**NPC Storage Reference & viewport-fitted Currencies tab (site 1.5.0):**
- **NPC Storage Reference (Stats → Currencies):** Adds an offline reference table beneath the three currency columns (`site/web/ref/npc_storage.json`) listing retail FFXI NPCs that store currencies or items for safekeeping — **Who**, **Where** (zone, in-game region, and grid coordinate verified against BG-Wiki and Windower `res/regions.lua`), **What they store**, and **What they do with it** — including Shami, Ephemeral Moogles, Monisette, Sagheera, Divainy-Gamainy, Oseem, Records of Eminence NPCs (Copper A.M.A.N. Vouchers), Greyson (Silver A.M.A.N. Vouchers), Voidwatch Officers, Joachim, Lola, Lorissa, Porter Moogles (Storage Slips 01–33), and a Nomad Moogle remote Mog House access clarification. Where `CharacterInfo` captures live stored counts in `currencies.json`, the character's current stored counts appear directly alongside each entry.
- **Viewport-fitted internal scrolling:** On desktop viewports, **Stats → Currencies** fits within the browser window with no outer window vertical scrollbar; each of the three currency columns and the NPC Storage Reference table beneath them scroll inside their own containers with sticky column headers. Switching to any other Stats tab restores standard tab layout cleanly.
- **Porter Moogle Storage Slip tracking (CharacterInfo 0.6.0 + site 1.5.0):** `CharacterInfo 0.6.0` decodes Porter Moogle Storage Slips 01–33 locally from bag item `extdata` using Windower's built-in `libs/slips.lua` (zero extra network packets), exporting `storage_slips.json` and pushing snapshots to SQLite. The **Stats → Currencies** Porter Moogle row shows live stored counts with a searchable expandable item list, and the **Inventories** page adds a **Porter Slips** tab plus cross-bag global search over all stored slip items (gracefully falling back on older `0.5.0` databases until reloaded with `//lua reload characterinfo` and `//ci update`).
- **Battle Stats DB-first controls (site 1.5.0):** Removed the log-file picker and the manual **Upload .log file** and **Import pending logs** buttons, because battle logs are already ingested into SQLite. Optional **From** / **To** date filters (inclusive local log dates, empty by default for all stored fights) narrow the summary, Q1, Q2 and encounter list together, and **Clear dates** appears when either date is set. **Clear archived logs** remains as storage maintenance; archived `.log` files are no longer read once ingested, so clearing them frees disk space without losing Battle Stats data.
- **Trust Lineup Save-as-Script filename fix:** Entering an already-prefixed name (such as `scratcht-rdm-htm2`, `scratcht-rdm-htm2.txt`, or `SCRATCHT-RDM-htm2`) in the Custom Lineup Builder slug field no longer double-prepends `<char>-<job>-`; both the client preview and `POST /api/scripts/save` normalize it to `scratcht-rdm-htm2.txt` and display the exact resolved filename on save.

**Battle Stats mid-battlefield grouping (site 1.4.1):**
- When chat logging is turned on after the party has already entered ★One to Be Feared, the `Entering the battlefield for ...` line is missing. Omega and Ultima were then stored as two separate named-enemy fights, even though the log still ends with `Battlefield clear time:`. If no battlefield name is known, the zone is Sealion's Den or was not recorded, and the last two fights before that clear line are an Omega-only fight followed by an Ultima-only fight, they are grouped as one ★One to Be Feared battlefield fight. Runs that logged the entry banner are unchanged. (★One to Be Feared is fought in Sealion's Den against Omega and Ultima: [FFXIclopedia](https://ffxiclopedia.fandom.com/wiki/%E2%98%85One_to_be_Feared).)
- The first Battle Stats read rebuilds the derived fights of every stored log once, so runs already saved by an earlier site version are regrouped. Raw stored log lines are not changed, and no re-import is needed.
- Log lines from 2026-12-25 were checked for duplicates. The raw `log_events` table keeps both the live-pushed copy and the file-imported copy, and the live copy's line numbers are 5 higher because four earlier lines from 00:00–00:01 were logged before the day's file was started again at 13:04. Battle Stats reads the canonical sequence, which keeps each of those lines once and keeps the game's three `Battlefield clear time:` lines. No deduplication change was needed.

**Custom Lineup Builder, Windower script export & Battle Stats Q1/Q2 refinements (site 1.4.0):**
- **Custom Lineup Builder (Trusts → Lineups):** Build, preview, save, edit, delete, and export custom 5-trust lineups. The party list mirrors the in-game party order: a pinned top **You** slot (Party Slot 1 — never consumes a trust slot) with a **Your role** selector covering all 6 combat roles (`Tank`, `Melee`, `Ranged`, `Offensive Caster / Magic`, `Healer`, `Support`), followed by 5 Trust slots in summon order (`1st` through `5th`) with role-grouped learned-trust dropdowns, duplicate prevention, and accessible Up/Down reorder buttons.
- **Live 6-axis radar, SQLite drafts & direct Windower export:** Previews the same 6-axis radar, Synergy badge, and optional Ascension/Celestite layer live, with an overlay selector to compare against any filtered Windower script, generated lineup, or saved custom lineup. Drafts persist in each character's SQLite database (`custom_lineups` table, schema v2 migration safe for existing DBs) via `/api/custom-lineups/<key>`. An explicit **Save as script** button (`POST /api/scripts/save`) atomically writes `<character>-<job>-<slug>.txt` (UTF-8 without BOM, LF, `wait 6` between trusts, no trailing `wait 6`) to the configured `scriptsDir`, refusing overwrites with HTTP 409 until confirmed in the UI, and refreshes the Compare script dropdown immediately.
- **Battle Stats Q2 descriptive reframe:** Reframed right under Q1's Enemy selector as **Lineup results vs. `<mob>`**, showing purely historical stats (fights, kills, median & avg seconds per kill, damage taken per kill, deaths, and the collapsible **Who did what** member table) from timestamped fights only (with a skipped count for untimestamped fights; falling back to events per kill only if zero fights for that enemy have timestamps), plus a direct link to the Trusts page for theoretical lineup planning.
- **Battle Stats Q1 x-axis tick fix:** Fixed the synced timeline chart's tick spacing (`timelineTickIndexes`) so evenly-spaced labels such as `0:20` on 5s bins are no longer skipped.

**Battle Stats log deduplication & fight splitting (site 1.3.2):**
- CharacterInfo pushes each log line live (`POST /api/ingest/log-batch`) and also writes it to `<Name>-data/logs/<Name>_YYYY.MM.DD.log`. Battle Stats reads import a pending log file without archiving it, so the same lines were stored a second time under different line numbers. Ordering by line number then interleaved the two copies: timestamps went backwards, several kills were merged into one long fight, and stray one-event fragments appeared (the `Eschan Il'aern` synced timeline showed one 16:45 fight).
- Battle Stats now reads each log once, in log order, by aligning the live-pushed copy with the file-imported copy. Lines only one copy has are kept, and identical repeated lines inside one copy (same-second multi-hits, repeated NPC lines) stay repeated. Databases that already contain the doubled lines are repaired automatically the first time Battle Stats reads them: derived fights are rebuilt and the stored line count is corrected. The raw stored lines are left in place, and no re-import is needed.
- When a day's log is archived and the addon starts a new file with the same name (archived as `<name> (2).log`), the recorded size no longer drops to the size of that small later file, and the recorded archive name stays the first archived file.
- Encounter filter note: logs that never recorded a zone (for example a log started mid-session, before any `=== Area: ... ===` or `[CharacterInfo] zone:` line) are listed as "Zone not recorded in the log". Choosing an area such as `Escha - Ru'Aun` therefore leaves those fights out; choose **All** encounters to include them.

**Compare script picker filter (site 1.3.1):**
- The **Trusts → Lineups** Compare script dropdown lists only the active character's trust scripts: `<character>-<job>-<situation>[-n].txt`, where `<character>` is the active character and `<job>` is one of the 22 three-letter FFXI job abbreviations (`war`, `mnk`, `whm`, `blm`, `rdm`, `thf`, `pld`, `drk`, `bst`, `brd`, `rng`, `sam`, `nin`, `drg`, `smn`, `blu`, `cor`, `pup`, `dnc`, `sch`, `geo`, `run`). Scripts for every job of that character stay selectable, whatever the current main job. The page passes the active character as `?character=<key>` to `/api/scripts/list` (optional; when omitted, the job-code and content checks still apply, and an invalid value is rejected with HTTP 400).
- A file whose name matches but that contains no `input /ma "<Trust>" <me>` trust-summon line (for example an equipset script saved under a trust-style name) is not listed, and `/api/scripts/file` refuses it. The ignored count covers non-standard names, other characters' scripts, and matching names without a trust-summon line (sub-folders are not scanned).

**Trust Lineup Radar Graphs & Windower Script Comparison Picker (site 1.3.0):**
- **6-axis lineup radar charts + Synergy badge:** Every generated trust lineup card on **Trusts → Lineups** renders a shared `0–100` 6-axis SVG radar (**Survivability**, **Healing & Recovery**, **Buffs & Support**, **Physical Offense**, **Magic Offense & MB**, **Utility & Control**) with deduplicated buffs (e.g. redundant Haste II does not double-count), a **Synergy badge** (documented trust pairs, SC→MB chains, and job reactions), and live redraws whenever you swap a trust in or out.
- **Optional Ascension & Celestite relative progress layer:** Toggles a teal relative progress layer from captured Alter Ego Points (`0x08E`) and Celestite (`0x08F`) with honest axis mapping (e.g. Healer `Celestite (M. Def.)` boosts Survivability rather than Healing, `Combat Skills +0` adds `0`, non-combat `Special` trusts receive no Celestite, and `Fervor`/`Conceal` display as qualitative badges) plus raw hover readouts. Falls back cleanly to Base-only when Ascension is missing or locked.
- **Windower script folder picker & Compare script card:** Persist a local Windower scripts folder (`scriptsDir` in `config.json` via `/api/scripts/config`), scan only strictly compliant `<character>-<mainjob>-<situation>[-n].txt` filenames (reporting ignored non-standard files), parse `input /ma "<Trust>" <me>` lines with unlearned/unrecognized warning chips, render a **Compare script** radar card, and optionally overlay the selected script as a dashed outline on top of every lineup card's radar.

**Battle Stats Q1 — Per-mob synced fight timeline (site 1.2.0):**
- **Per-mob synced timeline (`t = 0:00`):** Battle Stats Q1 now aligns every timestamped fight against a selected enemy to elapsed fight time from first combat event (`t = 0:00`), with adaptive time bins (`5s` for `<2m`, `15s` for `2–5m`, `20s` for `5–10m`, `30s` for `10m+`) averaged by `active_fights(t)`. Fights without timestamps are skipped with an explicit count, and an optional short-kill filter excludes brief outlier kills.
- **4-layer party damage + enemy damage + markers:** Splits party damage into **Physical**, **Magical**, **Additional Effect**, and **Skillchain** stacked above a mirrored **Enemy damage dealt** series, with distinct **Magic Burst** and **Skillchain** point markers and an interactive CSP-clean hover readout.
- **Aligned DoT uptime strip & MB target fix:** Displays an aligned DoT uptime strip (`% of active fights` for tracked DoTs like `Dia`, `Bio`, `Poison`, elemental DoTs, and `Helix` derived from cast/infliction to wear-off/defeat lines — never fabricating periodic tick damage) and fixes `classify_log_line` stripping `"Magic Burst! "` prefixes from spell targets (with safe read-time normalization for existing SQLite rows).

Install the addon once, play, then start the site. The addon writes `characters.json` and a `<Name>-data\` folder into `FFXI-Character` (by default a folder beside Windower4) and pushes each write to the site server on
`127.0.0.1:8765`; the site stores those files and pushes in each character's SQLite database.

**Database-backed redesign, HTTP ingest, log archiving & Skills column charts (site 1.0.0, addon 0.5.0):**
- **Shared SQLite database (`character_data.db`):** Separate from static `web/ref/ref.db`. Stores character registry, current section snapshots (`section_snapshots`) + append-only change history (`section_history`, including all 18 `bag:<name>` bags), **every** log line (`log_events`, never dropping non-battle lines), and deterministically rebuildable derived combat tables (`fights`, `fight_participants`, `fight_enemies`). Runs in WAL mode with versioned migrations (`schema_version`). Configurable via `characterDb` in `config.json` or `--char-db`.
- **Localhost HTTP ingest & log archiving:** `CharacterInfo 0.5.0` (`ci_ingest.lua`) pushes section snapshots (`POST /api/ingest/snapshot`) and batched base64-safe log lines (`POST /api/ingest/log-batch`) to `http://127.0.0.1:8765` using Windower 4's bundled LuaSocket with a short timeout (`0.2 s`), log batching (50 lines / 5 s), a 30 s circuit-breaker backoff when the server is offline, and full atomic disk spool fallback. It also emits `[CharacterInfo] zone: <Zone> (<id>)` markers on `//ci log on` and zone changes. On startup (or via **Import pending logs**), existing `<Name>-data/*.json` and `logs/*.log` files are imported idempotently into SQLite and successfully committed `.log` files are moved into `<Name>-data/logs/archive/` (never auto-deleted). An explicit **Clear archived logs** button (with confirmation) deletes only `.log` files inside `logs/archive/` while keeping all database records intact.
- **Battle Stats v1.0.0:** Focused on **Q1** (fight intensity curve) and **Q2** (trust lineup synergy); Q3–Q5 removed from display. Fixes DoT defeats (`"<target> falls to the ground."`), pet-despawn chain-kill grouping (e.g. `Eschan Il'aern's Spirit`), active trust lineup continuity across short kills, and separation of trusts from the player's own job row.
- **Stats → Skills column bar graphs:** Combat, Magic, and Crafting skills now render as stacked full-width vertical column bar graphs with numeric labels above every bar and BG-Wiki verified Y-axis reference caps (`424` Lv 99 A+ base cap for Combat/Magic, `110` Expert cap with `70` sub-craft cap reference line for Crafting).

**After an addon update:** the Characters page shows the new addon version only once the addon has been reloaded in game
(`//lua reload characterinfo`) and a new capture has run (`//ci update`, or the next login or zone change). Until then it
shows the version recorded by the last capture.

**Trust notes** cover every trust in the game (all Trust spells in Windower's res), not only the ones a character has
learned. Notes for trusts in the Trust Guide are checked against FFXIclopedia and BG-Wiki; notes for the other trusts are
compiled only from those pages' own lines. Each card links its sources. Anything no source states (a role, for example)
is shown as unconfirmed with the reason, and lines a wiki marks unverified keep that mark.

**Live updates without a reload (site 0.7.9):** when the addon writes new data, the open page updates in place. Only the
parts drawn from files whose content changed are redrawn (for example a new `currencies.json` redraws the Currencies tab and
nothing on the Trusts page). Your picks, open sections, filter text, scroll position and focus stay as they are, including a
Trusts lineup or Travel route you are in the middle of choosing. A hidden tab is brought up to date when you next open it, and
a redraw waits while you are clicking, picking from a list or typing. The page is never reloaded for new data.

**Recipes (site 0.8.0):** a Recipes page lists every synthesis recipe the Windower Craft addon knows, one tab per craft
plus Multi-Discipline and Special (sphere synths). Each recipe shows your skill against its level (for example
`Alchemy 9 / needs 12`), what you hold of each ingredient and the crystal, and a `//craft make "<name>"` command to copy.
Search covers recipe, ingredient and crystal names. Craft and level come from LandSandBoat; for recipes it does not settle they
were checked once on FFXIclopedia, BG-Wiki and FFXIAH while the page was built, and anything no source gives as a number is shown
as unconfirmed with the reason. The page works offline; nothing is looked up online.

**Recipes grouped by level, equipment stats (site 0.8.1):** each craft tab now lists its recipes grouped by level, lowest
first, with a small header per level and names A–Z inside each group; Multi-Discipline groups by the recipe's highest craft
level, and Special plus any recipe whose level is unconfirmed sit in an "Unconfirmed level" group at the end. The sort menu
still offers a flat Name A–Z list and level order. When a recipe makes a weapon or armor, its details show the item's level,
item level, jobs, slot, races and stat text from Windower's res files. Recipe and item data now live in a local SQLite file,
`web/ref/ref.db`, which ships in the release zip and is read through small read-only lookups on 127.0.0.1; it is still fully
offline, with no auction-house or price data.

**Crafting tolerance (site 0.8.2, addon 0.2.4):** each recipe gets a tier from the gap between its level and your skill
(Easy, Capped skill-up, Skill-up range, Risky, Too far, Can't attempt), a success estimate and an HQ estimate, both marked
as estimates. An Image Support choice (None, Regular +1, Advanced +3) shifts only the estimates and is remembered.
"Craftable now" is now **Have materials** (ingredients and crystal in your bags, clusters count as 12; skill does not
factor in), and **In skill-up range** lists the recipes from 10 below to 5 above your skill, +1 to +5 first. With
CharacterInfo 0.2.4 the addon also reads your craft ranks from the game's 0x062 packet (read only), so the page shows
the rank name and says when skill-ups stop at the rank cap until the rank test. The new rank fields appear only after
`//lua reload characterinfo` and a fresh capture; older `skills.json` files simply show no rank. Sources and credits for
the tiers and estimates are listed on the page and in `web/ref/ref.db`.

**Recipe planning (site 0.8.3):** each recipe now shows an **ingredient tree**: every ingredient that has its own recipe
opens into it (up to 6 levels, and a recipe never repeats inside its own branch), with what you hold, the tier for your
skill and what one synth makes; an ingredient with several recipes offers them in a menu. A **shopping list** takes a
number of synths and lists what to get after your bags, crystals included (a cluster counts as 12), optionally for the
whole tree, with sub-recipes rounded up by what one synth makes. **Where to get it** lists NPC vendors, guild shops,
gathering (harvesting, excavation, logging, mining, chocobo digging, Mog Garden), fishing and monster drops for every material. BG-Wiki entries are shown as
confirmed; entries only LandSandBoat has are labelled as LandSandBoat (private-server emulator data) and marked
unconfirmed. Shop prices appear as plain data; there is still no auction-house data. A recipe that needs a crafting key
item says whether you have it (from `key_items.json`), HQ1–HQ3 results are listed with their quantities (and an HQ item's
stats when it is equipment), and a result that can be desynthesized is flagged with its desynthesis results. Anything the
sources do not agree on, or only one emulator source gives, is marked unconfirmed; desynthesis rates are not in the
sources and are not shown. `//craft make` requires the Windower Craft addon. All of it is in `web/ref/ref.db`; the page
still looks nothing up online.

**Battle Stats trust fixes (site 0.10.1):** Battle Stats now recognises trusts whose combat-log name differs from the Trust spell name
(the Ark Angels: the spell **AAEV** is printed **ArkEV**, and likewise AAHM/ArkHM, AATT/ArkTT, AAMR/ArkMR, AAGK/ArkGK; also I. Shield (UC) as InvincibleShld and
Jakoh (UC) as JakohWahcondalo), and trusts that only shoot, use abilities or cast, so they are no longer counted as enemies and the damage enemies deal to them
(including every target of an area attack) is counted as damage taken. The "II", "[S]" and some "(UC)" trusts are printed under their base name
(Shantotto II as Shantotto); their job and role now follow the trust summoned in the log when that line is there. A spell result printed with a leading arrow
(`→Lumber Jill resists the spell.`) no longer adds a stray enemy name. Site only; the CharacterInfo addon stays 0.4.0.

**Battle Stats (site 0.10.0):** a new **Battle Stats** tab reads chat/battle `.log` text files (nothing is read
from the game by the site): the easiest way to get them is **`//ci log on` in game**, a new CharacterInfo 0.4.0 setting that saves every chat and battle line to
`<Name>-data\logs\<Name>_YYYY.MM.DD.log` with a `[HH:MM:SS]` stamp, with no extra addon to set up; Windower **Logger** `.log` files work as well and answers five questions, each with a plain-English conclusion first, then charts and
drill-down tables: (1) how the damage intensity curve of your party and the enemy runs, with enemy danger spikes and the windows where
weapon skills, skillchains and magic bursts landed together; (2) which trust lineup clears fastest, split by Field/CP, NM and
Battlefield and by enemy; (3) which job does the most damage by type (melee, crits, weapon skills, magic, enspell/additional effect,
skillchains, DoTs); (4) survivability and healing pressure (who took the hits, avoidance, healer workload, status removals, KOs, danger
spikes); (5) how reliably enfeebles and DoTs land versus resist, per enemy tier and spell. Put logs in `<Name>-data\logs\` (CharacterInfo writes them there) or use the
**Upload log** button; pick logs, a date range, an encounter or one fight with the controls. With the stamps CharacterInfo writes (or `<AddTimestamp>true</AddTimestamp>` plus `<TimestampFormat>[%H:%M:%S] </TimestampFormat>` in the Logger settings; the Logger's default format has no brackets and the site would not read it) the curve uses real clock time; without it the page falls back to battle-event buckets and says so. The job is
not in the log, so it is cross-referenced against the site's own data, per fight: your character's job is the latest entry of
`<Name>-data\job_history.json` (new in addon 0.4.0) at or before that fight's `[HH:MM:SS]` time, so a job swap in the middle of a session
credits the fights before it to the first job and the fights after it to the second. If there is no history, or nothing at or before the fight,
or the log has no timestamps, it uses the main job in `status.json` (whatever the log's date). Each trust's job comes from the site's trust
reference data, and anyone else stays Unknown.

**CharacterInfo 0.4.0 — built-in chat/battle log:** type `//ci log on` once (`//ci log off` stops it, `//ci log status` shows the state; it is off
until you switch it on) and the addon appends each chat-log line to `<Name>-data\logs\<Name>_YYYY.MM.DD.log`, following whichever character is logged in and
starting a new file at midnight. It only reads the text the client shows (the same Windower `incoming text` event the Logger plugin uses), strips colour and
auto-translate codes, sends nothing to the game, and does not log during the first seconds after login. No Logger setup is needed any more.

**CharacterInfo 0.4.0 — job history:** the addon now appends the main and sub job (with level) and the local time to
`<Name>-data\job_history.json` once the login window ends (`login`) and whenever you change job (`job_change`); a login with unchanged
jobs adds nothing, and entries are never rewritten or removed. It reads only Windower's own player data and sends nothing to the game.
**After updating the addon, reload it in game with `//lua reload characterinfo` and run a capture (`//ci update`, or just zone once) so
the new addon version shows up on the site.** The history starts from that first capture: fights logged before it use the
`status.json` job. Addon 0.4.0 includes the 0.3.1 login bag-readiness fix.

**Trust Ascension — Alter Ego Points & Celestite (site 0.9.0, addon 0.3.0):** CharacterInfo 0.3.0 passively records
incoming zoning packets `0x08E` (Alter Ego Points) and `0x08F` (Celestite equipment) into `alter_ego_points.json`
and `celestite.json` — strictly read-only, with no outgoing packets. The **Trusts** page adds a **Trust Ascension**
section showing unspent points (`X / 1,000`), total spent, all 11 upgrades (Max HP, Max MP, STR, DEX, VIT, AGI, INT,
MND, CHR, Combat Skills, Magic Skills) with level, bonus, next cost and progress bar, plus your registered Celestite
items and what is equipped across all 6 combat types (slots #1–#4). The **Stats** page adds a compact Alter Ego Points
summary card with a jump link to Trusts. Older character data written before addon 0.3.0 continues to work cleanly and
shows a note instead of empty numbers. To capture the new sections, reload the addon in game
(`//lua reload characterinfo`) and zone once.

**Login bag fix (addon 0.3.1):** at login the game sends each bag's contents a little after the character appears, and
the Mog Case (or Sack, Satchel, a Wardrobe) could be read before it arrived and saved as an empty bag. CharacterInfo 0.3.1
waits for the game's own "inventory finished" notice (incoming packet `0x01D`, read only) before it writes a bag, keeps the
existing file until then, and writes the bag on its own as soon as it has loaded; there is no need to open the inventory menu.
A bag that has loaded and really is empty is still written as empty. Reload the addon in game (`//lua reload characterinfo`)
to pick up the fix.

GNU General Public License, version 3 only (`GPL-3.0-only`), see [LICENSE](LICENSE). Copyright (c) 2026 FFXI Character Info contributors.

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License version 3 as
published by the Free Software Foundation. It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the
implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for more details.

**Code signing policy:** [docs/CODE_SIGNING.md](docs/CODE_SIGNING.md).

## What's new in v1.1.1

*Site-only patch release (`1.1.0` → `1.1.1`). The Windower `CharacterInfo` addon stays at `0.5.0`.*

- **3-layer attribute breakdown:** In the game's profile packet (`0x061`), points from attribute merits are included in `attributes.<stat>.base`. The Characters page Attribute radar chart and the Stats → Character Stats Attributes stacked column chart now split each attribute into **Job base**, **Merits**, and **Gear / effects** (three layers / stacked segments, shared helper `site/web/js/lib/attrs.js`). `Job base + Merits + Gear / effects` always equals the displayed total; if the merits section is missing, the merit layer is 0.
- **Wording cleanup:** The page footer now says "local SQLite database view of CharacterInfo data"; the `char_db.py` module docstring and the `--data-root` / `--char-db` `--help` texts describe the per-character databases.

## What's new in v1.1.0

*Site-only minor release (`1.0.0` → `1.1.0`). The Windower `CharacterInfo` addon stays at `0.5.0`.*

- **One SQLite database per character:** Each character's snapshots, history, ingested logs, and battle stats live in `<Name>-data/<Name>.db` (WAL mode, `foreign_keys=ON`, gitignored). On first startup, any legacy `character_data.db` is automatically migrated into per-character DBs with transactional row-count verification while leaving `character_data.db` untouched as a backup.
- **DB-only display reads:** All frontend pages read strictly from `GET /api/characters`, `GET /api/character/<key>/sections`, and `GET /api/character/<key>/<section>` (zero `/data/*` browser requests), and `GET /api/version/<key>` polls SQLite revisions instead of disk `manifest.json` mtimes.
- **Notes & static reference data stay outside SQLite:** Notes remain plain files under `<Name>-data/notes/` served via `/api/notes/<key>/...`. Static game reference data stays read-only under `site/web/ref/` (including new `merit_points.json`, generated offline from Windower `res/merit_points.lua`).
- **Characters page radar chart:** Displays the active (most-recently-updated) character alongside a 7-axis inline SVG Attribute radar chart (`STR`–`CHR`, overlaid job-base vs. base + gear/effects in 50-point rings). A compact switcher appears only when more than one character DB exists.
- **Stats page remodel (6 tabs):**
  1. **Character Stats:** Status summary strip + responsive 2×2 grid of vertical SVG column bar charts (**Attributes** stacked base + gear/effects, **Combat Skills** `0–600`, **Magic Skills** `0–450`, **Crafting Skills** `0–110`). Legacy Combat / `/checkparam` card and compact AEP summary card removed from display (raw fields remain in SQLite). The dashed cap lines on the Skills charts carry no floating value label: each chart's subtitle names its cap (`dashed 424 Lv99 A+ base cap`, `dashed 70 sub-craft cap`), and hovering the dashed line shows the same text.
  2. **Trust Ascension:** Moved off the Trusts page into its own Stats tab with an 11-bar **Alter Ego Points** vertical column chart (`0–60`), upgrade detail table, and **Registered Celestite** owned list + 6 combat-type sets.
  3. **Spells** (unchanged)
  4. **Equipment** (unchanged)
  5. **Merits & JP:** Category-grouped color-coded **Merit Points** vertical column chart (`0–15`, Job Group 1 & 2 filtered dynamically to `status.mainJob`, with `Invested only` / `Show all` toggle) + current main job's 10-category **Job Points** column chart (`0–20`).
  6. **Currencies** (unchanged)
- **Addon unchanged (`CharacterInfo 0.5.0`):** This release does not change the addon. If the addon is already `0.5.0`, no addon reload is needed. Only when upgrading the addon from a version older than `0.5.0`, reload it in game with `//lua reload characterinfo` and run a capture.
