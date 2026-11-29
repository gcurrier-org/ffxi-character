# Routing module

`engine.js` is a pure ES module (no DOM, no fetch) implementing `findRoutes(graph, state, {from, to, options})`
per website.md v0.3 §3.5 and travel.md §6–§8. `INTERFACE_VERSION = 2`.

- `buildGraph(datasets)` merges `ref/travel/*.json` envelopes (nodes, edges_*, networks, catalogs).
- `normalizeState(...)` lives in `js/lib/state.js` and turns CharacterInfo files into the `State` object
  (`hp:<index>`, `sg:<offset>` typed ids; `null` = not captured → predicates evaluate `unknown`).
- `evalPredicate(p, state)` is three-valued (`yes` / `no` / `unknown`) over the closed vocabulary in website.md §5.6.
- Primary routes apply `DEFAULT_PRIMARY_AVOID`; paid families (special currency, Unity, waypoint currency, gil fares,
  airship/ferry) go to `alternatives` ("Paid shortcuts") unless their toggle is on. Hard excludes
  (`never:jugner_s_maw`, `mog_garden`, zone 280) apply to both lists.
- Hubs (`hub:sg`, `hub:hp`, …) expand lazily from their catalog; SG picks the gil `payOption` unless currency is allowed.
- Ranking (verified first, then seconds, gil, steps; per-method fallback seconds from navrouter's weights) is an
  engine default, not a sourced game fact.

Coordinator decisions (website.md v0.4): a registered Home Point or Survival Guide in a zone satisfies that
zone's `manual` `entryRequires` (step/zone labelled "access proven by HP/SG"); `job_level` `side:"any"` uses
`jobLevels` when captured, otherwise the current main job level, and the step is labelled so the player can judge.

Travel datasets are Route Navigator's, at `site/web/ref/travel/` (read-only; `tools/build_ref.py` never writes them).
Engine behaviour is unit-tested against a synthetic graph in `site/tests/engine.test.mjs` and against the real
datasets plus Addie's examples in `site/tests/travel.real.test.mjs`.

