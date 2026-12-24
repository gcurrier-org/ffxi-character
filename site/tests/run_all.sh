#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
# Runs the fixture check, packaging tests, Python unittest and node --test.
# Browser checks need the server on 127.0.0.1:8765 and Playwright, and are skipped when that interpreter is absent.
set -e
cd "$(dirname "$0")/.."
echo "== ref.db (built from tools/refdb-sources when missing or stale; local files only)"; python3 tools/build_refdb.py --if-stale
echo "== fixtures"; python3 tests/fixtures/make_fixtures.py --check
echo "== packaging"; python3 -m unittest discover -s ../packaging -p 'test_*.py'
echo "== python: server security + build_ref + build_refdb + refdb endpoints + auto-refresh + campaign ticker + addon 0x062 + addon job_history + addon chat log (Lua; skipped without Lua) + battle stats (log parser, API, security)"; python3 -m unittest tests/test_server.py tests/test_build_ref.py tests/test_build_refdb.py tests/test_refdb_endpoints.py tests/test_weights.py tests/test_refresh.py tests/test_campaigns.py tests/test_addon_p062.py tests/test_addon_aep.py tests/test_addon_bags.py tests/test_addon_jobhistory.py tests/test_addon_logger.py tests/test_addon_ingest.py tests/test_battle_stats.py tests/test_char_db.py tests/test_merit_points_ref.py 2>&1 | grep -v '^\(GET\|PUT\|POST\|DELETE\|PATCH\) ' | tail -4
echo "== node: data loading, joins, engine"; (cd tests && node --test 2>&1 | grep -E '^ℹ (tests|pass|fail)|✖')
PY=${PLAYWRIGHT_PY:-/workspace/.venv-shots/bin/python}
if [ -x "$PY" ]; then echo "== browser e2e"; "$PY" tests/e2e_browser.py | tail -1; echo "== browser e2e: lineups + scoring (live spec data)"; "$PY" tests/e2e_lineups.py | tail -1; echo "== browser e2e: notes folder tree"; "$PY" tests/e2e_notes_tree.py | tail -1; echo "== browser e2e: notes vs old server"; "$PY" tests/e2e_notes_old_server.py | tail -1; echo "== browser e2e: auto-refresh (own servers, ~2 min)"; "$PY" tests/e2e_autorefresh.py | tail -1; echo "== browser e2e: partial refresh (own server, ~1.5 min)"; "$PY" tests/e2e_partial_refresh.py | tail -1; echo "== browser e2e: recipes (own server)"; "$PY" tests/e2e_recipes.py | tail -1; echo "== browser e2e: changes tab"; "$PY" tests/e2e_changes.py | tail -1; echo "== browser e2e: campaign ticker"; "$PY" tests/e2e_ticker.py | tail -1; echo "== browser e2e: trust ascension (own server)"; "$PY" tests/e2e_ascension.py | tail -1; echo "== browser e2e: battle stats (own servers)"; "$PY" tests/e2e_battle_stats.py | tail -1; echo "== browser e2e: stats skills column charts (own server)"; "$PY" tests/e2e_stats_skills.py | tail -1; echo "== browser e2e: v1.1.0 DB-only + UI remodel"; "$PY" tests/e2e_v110.py | tail -1; fi
