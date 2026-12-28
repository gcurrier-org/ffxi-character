# Job Ability Level Sources

Inputs used by `site/tools/build_ref.py` to enrich `site/web/ref/job_abilities.json` with
`job_id`, `level`, `main_only`, `merit`, and per-record `source` / `unconfirmed` flags:

1. `bgwiki_job_abilities.json` — retail FFXI job ability levels, Sub-Job Accessible vs
   Main Job Only sections, and Merit Point flags extracted from BG-Wiki job pages
   (`https://www.bg-wiki.com/ffxi/<Job>`), `SP_Ability` (confirming 1-hour SP abilities
   are available at level 1), `Blood_Pact:_Rage`, `Blood_Pact:_Ward`, `Siren_(Avatar)`,
   `Ninja_Roll`, `Quick_Draw`, and `Hover_Shot` (retrieved 2026-12-28). Preferred on any
   disagreement with LandSandBoat.
2. `abilities.sql` — LandSandBoat `sql/abilities.sql` at commit
   `e98ccd3874d76687db7708279a88e06ceaabcf17` (GPL-3.0). Used only as a fallback for
   abilities not listed on BG-Wiki (such as BST jug-pet `Monster` Ready moves and menu
   category entries). Every LandSandBoat-only record is marked
   `"unconfirmed": ["job_id", "level"]`.
   - `addType & 1` (`ADDTYPE_MERIT` in LandSandBoat `src/map/ability.h`) -> `merit`.
   - `addType & 4` (`ADDTYPE_MAIN_ONLY` in LandSandBoat `src/map/ability.h`) -> `main_only`.
   - `level == 0` for SP abilities (`recast_id == 0`) maps to `level: 1` (confirmed by BG-Wiki `SP_Ability`).
