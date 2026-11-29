#!/bin/sh
# Runs every test on the build box. Browser checks need the server on 127.0.0.1:8765 and Playwright.
set -e
cd "$(dirname "$0")/.."
echo "== python: server security + build_ref"; python3 -m unittest tests/test_server.py tests/test_build_ref.py tests/test_weights.py 2>&1 | grep -v '^\(GET\|PUT\|POST\|DELETE\|PATCH\) ' | tail -4
echo "== node: data loading, joins, engine"; (cd tests && node --test 2>&1 | grep -E '^ℹ (tests|pass|fail)|✖')
PY=${PLAYWRIGHT_PY:-/workspace/.venv-shots/bin/python}
if [ -x "$PY" ]; then echo "== browser e2e"; "$PY" tests/e2e_browser.py | tail -1; echo "== browser e2e: lineups + scoring (live spec data)"; "$PY" tests/e2e_lineups.py | tail -1; echo "== browser e2e: notes folder tree"; "$PY" tests/e2e_notes_tree.py | tail -1; echo "== browser e2e: notes vs old server"; "$PY" tests/e2e_notes_old_server.py | tail -1; fi
