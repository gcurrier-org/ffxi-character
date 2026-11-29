#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
# Re-lock the Windows x64 / CPython 3.14.10 requirements with hashes. Run from packaging/ (needs uv).
# Pins live in the .in files; the .txt files are generated, do not edit them by hand.
set -e
cd "$(dirname "$0")"
for n in runtime build; do
  uv pip compile "requirements-$n.in" --python-platform x86_64-pc-windows-msvc --python-version 3.14.10 \
    --generate-hashes --no-header -o "requirements-$n.txt"
done
