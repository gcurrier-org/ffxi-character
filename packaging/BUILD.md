# Building the Windows exe

## The release exe is built by GitHub Actions

Releases are built by `.github/workflows/release.yml` on GitHub-hosted `windows-latest` runners (CPython 3.14.10, hash-pinned dependencies).
Publishing does not require building the exe on a personal PC. To try a build before a tag, run the workflow manually
(Actions → release → Run workflow). Tick **test_build** to upload the artifact as `test-build`. Either way, a manual run
does not create a GitHub Release. A tag `v*` builds the release and opens a draft. Signing runs only when SignPath is
set up (`packaging/SIGNPATH.md`).

Download the `release-zip` or `test-build` artifact, check it against `SHA256SUMS.txt`, extract it into a scratch folder
and run it. Install and checksum steps are on the wiki ([Installation](https://github.com/gcurrier-org/ffxi-character/wiki/Installation), [Updating](https://github.com/gcurrier-org/ffxi-character/wiki/Updating)).

## Antivirus and SmartScreen with unsigned builds

Until releases are signed, expect warnings on a PyInstaller exe. They are about reputation, not about this program:

- **Windows SmartScreen** shows "Windows protected your PC" for a file with no reputation. Unsigned files start with zero
  reputation, and each new version starts again
  (<https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation>). Verify the zip's SHA256
  against `SHA256SUMS.txt`, then choose More info → Run anyway.
- **AVG / Avast CyberCapture** blocks rare, unrecognized executables the first time they are run or downloaded, uploads
  them to the vendor's Threat Labs and holds them until a verdict arrives, normally within a few hours
  (<https://support.avg.com/SupportArticleView?l=en&urlName=avg-antivirus-cybercapture>).
  A freshly built exe is always new to it, so every rebuilt exe can be held again. A local PyInstaller build on a PC
  with that product installed has been seen to freeze the machine. That is why the release exe is built in CI.
  If you build locally for development, use a clean VM or a folder your antivirus is set to ignore, on a machine you
  own, and do not run the exe from a build folder while it is being analysed.
- Signing with a SignPath Foundation certificate lets the publisher identity build reputation across versions. It does
  not remove the first-time prompt. Microsoft says even signed new binaries can warn at first.

## Building locally (developers)

This section is for people working on the source. It is not the release process. The published exe comes from GitHub Actions.

Requirements: Windows 10/11 x64 and CPython **3.14.10** x64, the same version as the workflow's `PYTHON_VERSION`.
3.14.10 is the latest 3.14.x as of 29 Nov 2026 (released 25 Oct 2026, <https://www.python.org/downloads/release/python-31410/>;
Windows installer <https://www.python.org/ftp/python/3.14.10/python-3.14.10-amd64.exe>). `actions/setup-python` publishes
that version for `windows-latest` (`python-3.14.10-win32-x64.zip` in the actions/python-versions manifest).
`py -3.14` picks whatever 3.14.x is installed; check with `py -3.14 --version`.

Run in PowerShell from the repository root. The build uses its own venv, so it never touches `site\.venv`.

```powershell
py -3.14 -m venv build\venv
build\venv\Scripts\python -m pip install --require-hashes --no-deps -r packaging\requirements-build.txt
build\venv\Scripts\python packaging\make_version_info.py
build\venv\Scripts\pyinstaller --noconfirm --clean --distpath build\dist --workpath build\work packaging\ffxi-character-info.spec
build\venv\Scripts\python packaging\collect_licenses.py --out build\legal
build\venv\Scripts\python packaging\make_release.py --dist build\dist\ffxi-character-info --legal build\legal --out build\release
```

`make_release.py` builds `web\ref\ref.db` (the Recipes page's SQLite database) fresh into the staged folder from the
committed sources in `site\tools\refdb-sources\` and `site\tools\recipe_overrides.json` (local files only); the exe
reads it read-only and never rebuilds it, since `tools\` and the sources are not shipped.

Result: `build\release\FFXI-Character-Info-v<ver>-win64.zip`, `build\release\SHA256SUMS.txt` and the staged folder
`build\release\FFXI-Character-Info-v<ver>-win64\`.
Check a folder against its list: `powershell -ExecutionPolicy Bypass -File packaging\verify-sha256.ps1 -Folder <dir>`.

Pins: `requirements-*.in` hold the exact versions. `requirements-*.txt` are generated with hashes by
`lock-requirements.sh` (uv, targeting x86_64-pc-windows-msvc / CPython 3.14.10). Do not edit the .txt files by hand.

## What the zip includes and excludes

The zip is a user-only package. Full install, addon and usage docs are on the wiki
(https://github.com/gcurrier-org/ffxi-character/wiki).

Included: the exe and `_internal\`, `web\` (including `web\ref\lineups\weights.json` and the lineup JSON the
site reads), `server\config.default.json`, user launchers `start-site.bat` and `start-site.ps1` that only
run the exe (`packaging/start-site.release.bat` and `packaging/start-site.release.ps1`; both first call
`sync-characterinfo.ps1`, copied from `packaging/sync-characterinfo.ps1` to the zip root, which brings the Windower
copy of the addon up to date and never blocks the start), an empty `logs\`
directory, optional `examples\` (fictional Testchar data as a format reference or demo),
`docs\LICENSING.md`, `docs\CODE_SIGNING.md`, the short
`packaging/README.release.md` (copied as `README.md`), and `addon\characterinfo\` taken from the
repository's `characterinfo\` folder, including `data\settings.xml` and `ci_name_overrides.lua`.

Not included: `site\tools\`, repo `tools\` (including `wiki-capture.py`), the lineup builder and validation
files under `web\ref\lineups\` (`tools\`, `reference_scorer.py`, `validate.py`, `validation.md`,
`validation_results.json`), `web\js\routing\README.md`, the addon README, developer and source-tree docs
(`DEPLOY.md`, `USAGE.md`, `ADDON.md`, `SITE_DEV.md`, `ROADMAP.md`, `scoring_spec.md`), `server\server.py`,
`server\requirements.txt`, `server\config.json` (so an upgrade does not replace yours), `.venv`,
`__pycache__`, `*.pyc`, `*.log`, `*.part`, and `site\tests`. Those files stay in the repository.

Later work (not in this zip): the pages and the read-only reference files could be frozen into the exe so they cannot
be edited on disk. Settings, saved scoring weights, logs, the addon and the examples would stay loose. See
`docs/ROADMAP.md`.

`make_release.py` refuses the zip if any excluded path is present. After the zip is written it scans that zip for the
standalone word "Glen" and for `F:\FFXIPAL` paths. Any hit fails the build and the zip is deleted, including hits
under `web\ref\` and `addon\characterinfo\`.

## Checks before a release

```powershell
python site\tests\fixtures\make_fixtures.py --check
python -m unittest discover -s packaging -p "test_*.py"
cd site
python tools\build_refdb.py
python -m unittest tests\test_server.py tests\test_weights.py tests\test_build_ref.py tests\test_build_refdb.py tests\test_refdb_endpoints.py tests\test_refresh.py tests\test_campaigns.py
cd tests
node --test
```

The tests use the fictional character in `site/tests/fixtures/`. `tests/test_build_ref.py` skips the tests that need a
Windower `res\` folder unless `FFXI_RES_DIR` is set.

## Addon sync at start

`packaging/sync-characterinfo.ps1` runs before the server starts (`site\start-site.bat` for a checkout, the two
release launchers for the zip). It compares a fingerprint of the shipped addon code files (`*.lua` and `README.md` in
`characterinfo\`; the zip has no README.md) with the same files in the installed copy and copies only those files when
they differ. It never touches `data\settings.xml` or anything the addon writes, makes no backups and, on any problem,
prints one line and lets the site start. The fingerprint is defined in the script header; `test_sync_characterinfo.py`
re-computes it in Python and runs the script (pwsh or Windows PowerShell) against temporary folders only.

The installed copy is found from, in order: `-Target`, the environment variable `FFXI_CHARACTERINFO_DIR`, the first line
of `characterinfo-path.txt` next to the launcher, then `<site folder>\..\..\Windower4\addons\characterinfo`. The default
is relative on purpose: the release scrub rejects an absolute personal path in the zip.
