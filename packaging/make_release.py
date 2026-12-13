# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Assemble the Windows release zip.

The zip's root is the contents of the site folder. Extract it into
<FFXI-Character>\\site\\ next to the addon's characters.json.

    python packaging/make_release.py --dist dist/ffxi-character-info --legal build/legal --out release

The zip is a user-only package. Full install, addon and usage docs live on the wiki
(https://github.com/gcurrier-org/ffxi-character/wiki). Collaborators and anyone building from source
use the repository, not this zip.

What the zip contains, besides the exe and _internal/:
- site pages, including web/ref (weights.json and the lineup JSON the site reads)
- web/ref/ref.db, the reference database for the Recipes page, built here from site/tools/refdb-sources and
  site/tools/recipe_overrides.json by site/tools/build_refdb.py (local files only). It is never taken from a developer's
  web/ref folder, and the exe cannot rebuild it (the tools and sources are not in the zip)
- server/config.default.json only (never server.py, requirements.txt, or server/config.json,
  so an upgrade does not overwrite a user's config)
- packaging/start-site.release.bat, copied as start-site.bat, and packaging/start-site.release.ps1,
  copied as start-site.ps1; both only run the exe (after packaging/sync-characterinfo.ps1, copied to the zip root,
  has brought the Windower copy of the addon up to date)
- an empty logs/ directory, LICENSE, NOTICE, licenses/, docs/LICENSING.md, docs/CODE_SIGNING.md,
  BUILDINFO, checksums, and packaging/README.release.md (copied as README.md)
- addon/characterinfo/ copied from the repository's characterinfo/ folder, including
  data/settings.xml and ci_name_overrides.lua (the addon README is not shipped; see the wiki)
- examples/characters.json, examples/Testchar-data/ and an example note, from the synthetic fixtures

Kept out of the zip: site/tools/, repo tools/ (including wiki-capture.py), the lineup
builder/validation files under web/ref/lineups/, web/js/routing/README.md, developer and
source-tree docs (DEPLOY, USAGE, ADDON, SITE_DEV, ROADMAP, scoring_spec, the addon README),
server/server.py, server/requirements.txt, .venv, __pycache__, *.pyc, *.log, *.part, and the
test suite.
The personal-info scan runs only on the finished zip (see scrub_check.py).
"""
import argparse
import fnmatch
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checksums  # noqa: E402
import scrub_check  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SITE = os.path.join(ROOT, "site")
ADDON = os.path.join(ROOT, "characterinfo")
FIXTURES = os.path.join(SITE, "tests", "fixtures", "data")
EXE_NAME = "ffxi-character-info.exe"

# Copied from site/ into the zip. config.json is the user's file and is not in this list.
# server.py and requirements.txt stay in the repo for developers and are not shipped.
# start-site.bat and start-site.ps1 are the user launchers from packaging/start-site.release.* (exe only).
SITE_FILES = ["server/config.default.json"]
SITE_DIRS = ["web"]
RELEASE_BAT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "start-site.release.bat")
RELEASE_PS1 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "start-site.release.ps1")
SYNC_PS1 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sync-characterinfo.ps1")
RELEASE_README = os.path.join(os.path.dirname(os.path.abspath(__file__)), "README.release.md")
# tests/ and tools/ must not slip in (site/tools or repo-root tools/, e.g. wiki-capture.py).
# Lineup builders/validation and other developer files stay in the repo; strip_from_zip removes them.
STRIP_FROM_ZIP = [
    "web/ref/lineups/tools",
    "web/ref/lineups/reference_scorer.py",
    "web/ref/lineups/validate.py",
    "web/ref/lineups/validation.md",
    "web/ref/lineups/validation_results.json",
    "web/js/routing/README.md",
    "addon/characterinfo/README.md",
]
FORBIDDEN = [
    ".venv", ".venv/*", "*/.venv", "*/.venv/*",
    "__pycache__", "__pycache__/*", "*/__pycache__", "*/__pycache__/*",
    "*.pyc", "*.log", "*.log.*", "*.part",
    "tests", "tests/*",
    "tools", "tools/*",
    "web/ref/lineups/tools", "web/ref/lineups/tools/*",
    "web/ref/lineups/reference_scorer.py",
    "web/ref/lineups/validate.py",
    "web/ref/lineups/validation.md",
    "web/ref/lineups/validation_results.json",
    "web/js/routing/README.md",
    "addon/characterinfo/README.md",
    "docs/DEPLOY.md", "docs/USAGE.md", "docs/ADDON.md", "docs/SITE_DEV.md",
    "docs/ROADMAP.md", "docs/scoring_spec.md",
]
SKIP_NAMES = {"__pycache__", ".DS_Store", "Thumbs.db", ".venv"}


def build_refdb(stage):
    """Build web/ref/ref.db into the staged folder (fresh, from the committed sources). Returns the table counts."""
    sys.path.insert(0, os.path.join(SITE, "tools"))
    try:
        import build_refdb as BRDB
    finally:
        sys.path.pop(0)
    ref = os.path.join(stage, "web", "ref")
    for fn in os.listdir(ref):
        if fn == "ref.db" or (fn.startswith(".ref-") and fn.endswith(".part")):
            os.remove(os.path.join(ref, fn))           # never ship a developer's copy
    out = os.path.join(ref, "ref.db")
    counts = BRDB.build(out, quiet=True)["counts"]
    if counts.get("recipes", 0) < 1 or counts.get("items", 0) < 1:
        raise SystemExit("ref.db came out empty: %s" % counts)
    return counts


def site_version():
    src = open(os.path.join(SITE, "server", "server.py"), encoding="utf-8").read()
    return re.search(r'^SITE_VERSION = "([^"]+)"', src, re.M).group(1)


def forbidden(rel):
    rel = rel.replace(os.sep, "/")
    return any(fnmatch.fnmatch(rel.lower(), pat.lower()) for pat in FORBIDDEN)


def strip_from_zip(stage):
    for rel in STRIP_FROM_ZIP:
        p = os.path.join(stage, *rel.split("/"))
        if os.path.isdir(p):
            shutil.rmtree(p)
        elif os.path.isfile(p):
            os.remove(p)


def copy_tree(src, dst):
    for dp, dns, fns in os.walk(src):
        dns[:] = [d for d in dns if d not in SKIP_NAMES]
        for fn in fns:
            if fn in SKIP_NAMES or fn.endswith(".pyc") or fn.endswith(".log") or fn.endswith(".part"):
                continue
            s = os.path.join(dp, fn)
            rel = os.path.relpath(s, src).replace(os.sep, "/")
            d = os.path.join(dst, rel)
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.copy2(s, d)


def guard(stage):
    bad = []
    for dp, dns, fns in os.walk(stage):
        for n in dns + fns:
            rel = os.path.relpath(os.path.join(dp, n), stage).replace(os.sep, "/")
            if forbidden(rel):
                bad.append(rel)
    if bad:
        raise SystemExit("release staging contains excluded files:\n  " + "\n  ".join(sorted(bad)))


def git_rev():
    try:
        return subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return os.environ.get("GITHUB_SHA", "unknown")


def _pyi_version():
    try:
        import importlib.metadata as md
        return md.version("pyinstaller")
    except Exception:
        return "unknown"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", required=True, help="PyInstaller onedir output (holds ffxi-character-info.exe)")
    ap.add_argument("--legal", required=True, help="output of collect_licenses.py (NOTICE + licenses/)")
    ap.add_argument("--out", default="release")
    ap.add_argument("--allow-non-windows", action="store_true", help="assemble on a non-Windows machine (tests, dry run)")
    a = ap.parse_args()

    ver = site_version()
    exe = os.path.join(a.dist, EXE_NAME if not a.allow_non_windows else
                       (EXE_NAME if os.path.isfile(os.path.join(a.dist, EXE_NAME)) else "ffxi-character-info"))
    if not os.path.isfile(exe):
        raise SystemExit("exe not found: %s" % exe)
    if not os.path.isdir(ADDON):
        raise SystemExit("addon folder missing: %s" % ADDON)
    if not os.path.isfile(os.path.join(FIXTURES, "characters.json")):
        raise SystemExit("example fixtures missing: %s (run site/tests/fixtures/make_fixtures.py)" % FIXTURES)
    settings = os.path.join(ADDON, "data", "settings.xml")
    if not os.path.isfile(settings):
        raise SystemExit("settings.xml missing: %s" % settings)

    name = "FFXI-Character-Info-v%s-win64" % ver
    out = os.path.abspath(a.out)
    stage = os.path.join(out, name)
    if os.path.isdir(stage):
        shutil.rmtree(stage)
    os.makedirs(stage)

    copy_tree(a.dist, stage)
    if not os.path.isfile(RELEASE_BAT):
        raise SystemExit("release launcher missing: %s" % RELEASE_BAT)
    if not os.path.isfile(RELEASE_PS1):
        raise SystemExit("release launcher missing: %s" % RELEASE_PS1)
    if not os.path.isfile(SYNC_PS1):
        raise SystemExit("addon sync script missing: %s" % SYNC_PS1)
    shutil.copy2(SYNC_PS1, os.path.join(stage, "sync-characterinfo.ps1"))
    shutil.copy2(RELEASE_BAT, os.path.join(stage, "start-site.bat"))
    shutil.copy2(RELEASE_PS1, os.path.join(stage, "start-site.ps1"))
    for rel in SITE_FILES:
        d = os.path.join(stage, rel)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        shutil.copy2(os.path.join(SITE, rel), d)
    for rel in SITE_DIRS:
        copy_tree(os.path.join(SITE, rel), os.path.join(stage, rel))
    counts = build_refdb(stage)
    print("ref.db: %d recipes, %d items" % (counts["recipes"], counts["items"]))
    copy_tree(ADDON, os.path.join(stage, "addon", "characterinfo"))
    copy_tree(FIXTURES, os.path.join(stage, "examples"))

    os.makedirs(os.path.join(stage, "logs"), exist_ok=True)
    keep = os.path.join(stage, "logs", ".gitkeep")
    if not os.path.exists(keep):
        open(keep, "w", encoding="utf-8").close()

    shutil.copy2(os.path.join(ROOT, "LICENSE"), os.path.join(stage, "LICENSE.txt"))
    shutil.copy2(os.path.join(a.legal, "NOTICE"), os.path.join(stage, "NOTICE.txt"))
    copy_tree(os.path.join(a.legal, "licenses"), os.path.join(stage, "licenses"))
    if not os.path.isfile(RELEASE_README):
        raise SystemExit("release README missing: %s" % RELEASE_README)
    shutil.copy2(RELEASE_README, os.path.join(stage, "README.md"))
    os.makedirs(os.path.join(stage, "docs"), exist_ok=True)
    for doc in ("LICENSING.md", "CODE_SIGNING.md"):
        src = os.path.join(ROOT, "docs", doc)
        if not os.path.isfile(src):
            raise SystemExit("user doc missing: %s" % src)
        shutil.copy2(src, os.path.join(stage, "docs", doc))
    strip_from_zip(stage)

    with open(os.path.join(stage, "BUILDINFO.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("product: FFXI Character Info\nversion: %s\ncommit: %s\nbuilt: %s\npython: %s\nplatform: %s\n"
                "pyinstaller: %s\nsigned: %s\nlicense: GPL-3.0-only\n" % (
                    ver, git_rev(), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), platform.python_version(),
                    platform.platform(), _pyi_version(), os.environ.get("FFXI_SIGNED", "no")))
    guard(stage)
    checksums.write(stage, os.path.join(stage, "SHA256SUMS.txt"))

    zpath = os.path.join(out, name + ".zip")
    if os.path.exists(zpath):
        os.remove(zpath)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for dp, dns, fns in os.walk(stage):
            dns.sort()
            for fn in sorted(fns):
                p = os.path.join(dp, fn)
                z.write(p, os.path.relpath(p, stage).replace(os.sep, "/"))
    checksums.write_files([zpath], os.path.join(out, "SHA256SUMS.txt"))

    hits = scrub_check.scan_zip(zpath)
    blocking = [h for h in hits if h[3]]
    if hits:
        print("scrub report: %d hit(s), %d blocking" % (len(hits), len(blocking)))
        for h in hits:
            print("  " + scrub_check.format_hit(h))
    else:
        print("scrub report: no Glen or F:\\FFXIPAL hits")
    if blocking:
        os.remove(zpath)
        raise SystemExit("scrub check failed on the release zip (%d hit(s))" % len(blocking))
    print(zpath)


if __name__ == "__main__":
    main()
