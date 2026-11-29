# Licensing

**This project is licensed under the GNU General Public License, version 3 only (SPDX: `GPL-3.0-only`).** The licence text is `LICENSE`
(verbatim from <https://www.gnu.org/licenses/gpl-3.0.txt>). Copyright (c) 2026 FFXI Character Info contributors. Source files
carry `SPDX-License-Identifier: GPL-3.0-only`.

## Why GPL-3.0-only

`characterinfo/ci_names.lua` (quest and mission names) is derived from [LandSandBoat](https://github.com/LandSandBoat/server),
which is GPL-3.0. A work that contains GPL-3.0 material is distributed under GPL-3.0. The project licence is **GPL-3.0-only**.

LandSandBoat's repository states GNU GPL v3. Many of its source files say "version 3 or any later version"; some files, including
quest and mission scripts, have no per-file header. GPL-3.0-only is compatible with both readings. Copyright lines in LandSandBoat
headers include "Copyright (c) 2010-2015 Darkstar Dev Teams" and "Copyright (c) 2021-2026 LandSandBoat Dev Teams".

## Corresponding source

Anyone who receives a release zip (it contains the compiled `ffxi-character-info.exe`) is entitled to the source (GPL-3.0 section 6).
The source is this repository at the tag the release was built from. `BUILDINFO.txt` in the zip records the commit.

## What is credited

| Source | Where it shows up | Licence |
|---|---|---|
| LandSandBoat | `characterinfo/ci_names.lua` (quest and mission names). `ci_name_overrides.lua` also cites LandSandBoat enums for id mapping. | GPL-3.0 |
| Windower Resources | `site/web/ref` files whose source kind is `windower-res` (spells, key items, zones, job abilities, job traits, weapon skills, enums, trust ids and names) | BSD-3-Clause, Copyright (c) 2014 Windower Team. Text in `licenses/LICENSE-windower-resources.txt` |
| FFXIclopedia, BG-Wiki and other public write-ups | Named in the headers and `ref` fields of the files that use them, including `characterinfo/ci_name_overrides.lua` and `site/web/ref` | Credited in place. The text is shipped with the project. It is not stripped or held back. |

`ci_name_overrides.lua` is part of the addon and is in the release zip. Its header lists the wiki pages and LandSandBoat files it was checked against.

## Bundled third-party components and GPL-3.0

| Component | Licence | Compatible with GPL-3.0? |
|---|---|---|
| anyio, h11, httptools, PyYAML, watchfiles, marked | MIT | Yes |
| click, idna, python-dotenv, starlette, uvicorn, websockets | BSD-3-Clause | Yes |
| typing_extensions, CPython runtime and standard library | PSF-2.0 | Yes (the FSF lists the PSF licence as GPL-compatible) |
| DOMPurify (`web/vendor`, not in the exe) | Apache-2.0 OR MPL-2.0; used under Apache-2.0 | Yes. Apache-2.0 is compatible with GPLv3 |
| PyInstaller bootloader | GPL-2.0-or-later with a bootloader exception | Yes. "Or later" allows GPLv3, and the exception allows embedding the bootloader |
| PyInstaller run-time hooks | Apache-2.0 | Yes |
| Libraries bundled with CPython on Windows (OpenSSL, libffi, zlib, bzip2, xz, mpdecimal, Expat) | permissive | Yes. Notices are in `licenses/CPython-*/LICENSE.txt` |
| Microsoft Visual C++ runtime DLLs redistributed with CPython | Microsoft redistribution terms | Treated as a System Library under GPL-3.0 section 1 |

Each component's licence text is in `licenses/`. PyInstaller is not GPL-2.0-only: it is GPL-2.0-or-later with the bootloader exception (`licenses/pyinstaller-*/COPYING.txt`).

## Windower

Windower's own addon catalogue asks for the BSD-3-Clause licence. This addon is GPL-3.0-only because it includes LandSandBoat-derived names. It is distributed from this repository, not submitted as an official Windower addon.

Not legal advice: this document records the project's licensing choice and the attributions above.
