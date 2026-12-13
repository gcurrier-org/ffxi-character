# refdb-sources

Verbatim copies of the local files `tools/build_refdb.py` turns into `web/ref/ref.db` (the Recipes page's database).
The build reads only these files, `tools/recipe_overrides.json` and `tools/craft_rules.json` (the curated crafting rules
behind the tolerance tiers and rank caps, with their sources; since site 0.8.2) and `tools/bgwiki_facts.json` (BG-Wiki facts with page revisions; since site 0.8.3); it never goes online, and neither does the site.
`sources.json` lists each file with its upstream URL, revision, retrieval date, licence and SHA-256; the build refuses a
file whose hash does not match.

| Folder | Upstream | Licence |
|---|---|---|
| `craft/recipes.lua` | Windower Craft addon, https://github.com/Windower/Lua (addons/craft) | BSD-3-Clause, Copyright (c) 2017 Mojo (`licenses/LICENSE-windower-craft.txt`) |
| `res/*.lua` | Windower Resources, https://github.com/Windower/Resources | BSD-3-Clause, Copyright (c) 2014 Windower Team (`licenses/LICENSE-windower-resources.txt`) |
| `landsandboat/synth_recipes.sql` | LandSandBoat, https://github.com/LandSandBoat/server (commit in `sources.json`) | GPL-3.0 |
| `landsandboat/item_sources.json` | Derived extract (site 0.8.3) of LandSandBoat `data/zones/*/mobs.yaml`, `scripts/zones/*/npcs/*.lua`, `scripts/globals/shop.lua`, `scripts/data/guild_shops.lua`, `scripts/globals/hobbies/helm/data.lua`, `sql/fishing_*.sql`, `sql/zone_settings.sql`, `scripts/enum/item.lua`, `data/enums/drop_rate.yaml`; commit and per-file git blob ids inside the file. Private-server emulator data, stored as unconfirmed | GPL-3.0 |

To refresh one: copy the new file over the old one, update its revision, `retrievedAt` and `sha256` in `sources.json`,
run `python tools/build_refdb.py` and the tests (`tests/test_build_refdb.py`). These files are not in the release zip.

`landsandboat/item_sources.json` is not a verbatim copy: regenerate it with `tools/research/lsb_item_sources.py`
(needs PyYAML) from a LandSandBoat checkout, then update its entry. `tools/bgwiki_facts.json` comes from
`tools/research/bgwiki_fetch.py` and `tools/research/bgwiki_facts.py`; see `docs/site/SITE_DEV.md` ("Recipe research").
