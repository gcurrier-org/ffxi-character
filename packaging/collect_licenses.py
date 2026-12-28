# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Copy the real license files of every bundled package into <out>/licenses/ and write <out>/NOTICE.

Run in the BUILD environment after `pip install --require-hashes -r packaging/requirements-build.txt`, so the
texts come from the exact installed distributions (their *.dist-info), never from memory:
    python packaging/collect_licenses.py --out build/legal
Fails if a bundled package ships no license file.
Bundled = every package in requirements-runtime.txt, PyInstaller (its bootloader is inside the exe),
the CPython runtime (python3XX.dll + stdlib; on Windows its LICENSE.txt also lists OpenSSL, libffi, zlib, ...),
and the vendored browser libraries in site/web/vendor.
"""
import argparse
import importlib.metadata as md
import os
import re
import shutil
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LICENSE_RE = re.compile(r"(licen[cs]e|copying|notice|authors|patents)", re.I)


def req_names(path):
    names = []
    for line in open(path, encoding="utf-8"):
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]*\])?==", line.strip())
        if m:
            names.append(m.group(1))
    return names


def find_dist(name, paths):
    norm = re.sub(r"[-_.]+", "-", name).lower()
    for d in md.distributions(path=paths) if paths else md.distributions():
        if re.sub(r"[-_.]+", "-", d.metadata["Name"]).lower() == norm:
            return d
    raise SystemExit("not installed: %s" % name)


def license_files(dist):
    out = []
    for f in dist.files or []:
        parts = str(f).replace("\\", "/").split("/")
        if parts[0].endswith(".dist-info") and LICENSE_RE.search(parts[-1]) and not parts[-1].endswith((".py", ".pyc")):
            out.append(f)
    return out


def license_label(dist):
    m = dist.metadata
    expr = m.get("License-Expression")
    if expr:
        return expr
    lic = (m.get("License") or "").strip()
    if lic and "\n" not in lic and len(lic) < 80:
        return lic
    cls = [c.split("::")[-1].strip() for c in m.get_all("Classifier") or [] if c.startswith("License ::")]
    return ", ".join(cls) or "see license file"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--site-packages", action="append", default=None,
                    help="look up distributions here instead of the running environment (box dry runs)")
    ap.add_argument("--python-license", default=None,
                    help="CPython LICENSE file (default: <sys.base_prefix>/LICENSE.txt of the build Python)")
    a = ap.parse_args()

    out = os.path.abspath(a.out)
    lic_dir = os.path.join(out, "licenses")
    if os.path.isdir(lic_dir):
        shutil.rmtree(lic_dir)
    os.makedirs(lic_dir)

    names = req_names(os.path.join(ROOT, "packaging", "requirements-runtime.txt")) + ["pyinstaller"]
    rows = []
    for n in names:
        d = find_dist(n, a.site_packages)
        name, ver = d.metadata["Name"], d.version
        files = license_files(d)
        if not files:
            raise SystemExit("no license file shipped in %s %s - add it by hand from the sdist" % (name, ver))
        dest = os.path.join(lic_dir, "%s-%s" % (name, ver))
        os.makedirs(dest)
        for f in files:
            src = d.locate_file(f)
            shutil.copyfile(src, os.path.join(dest, os.path.basename(str(f))))
        rows.append((name, ver, license_label(d), sorted(os.listdir(dest)),
                     (d.metadata.get("Home-page") or next((u.split(",", 1)[1].strip() for u in d.metadata.get_all("Project-URL") or []
                                                           if u.lower().startswith(("source", "homepage", "repository"))), ""))))

    import sysconfig
    py_lic = a.python_license or next((p for p in (os.path.join(sys.base_prefix, "LICENSE.txt"),       # Windows
                                                   os.path.join(sysconfig.get_paths()["stdlib"], "LICENSE.txt"),  # POSIX
                                                   os.path.join(sys.base_prefix, "LICENSE")) if os.path.isfile(p)), None)
    if not py_lic or not os.path.isfile(py_lic):
        raise SystemExit("CPython license not found; pass --python-license")
    py_ver = "%d.%d.%d" % sys.version_info[:3]   # the build Python is the one frozen into the exe
    dest = os.path.join(lic_dir, "CPython-%s" % py_ver)
    os.makedirs(dest)
    shutil.copyfile(py_lic, os.path.join(dest, "LICENSE.txt"))

    vend = os.path.join(ROOT, "site", "web", "vendor")
    vend_rows = []
    for fn in sorted(os.listdir(vend)):
        if fn.startswith("LICENSE"):
            shutil.copyfile(os.path.join(vend, fn), os.path.join(lic_dir, fn))
            vend_rows.append(fn)

    wr_lic = os.path.join(ROOT, "packaging", "third-party", "LICENSE-windower-resources.txt")
    shutil.copyfile(wr_lic, os.path.join(lic_dir, "LICENSE-windower-resources.txt"))
    wc_lic = os.path.join(ROOT, "packaging", "third-party", "LICENSE-windower-craft.txt")
    shutil.copyfile(wc_lic, os.path.join(lic_dir, "LICENSE-windower-craft.txt"))

    L = ["FFXI Character Info - notices", "",
         "This project is licensed under the GNU General Public License, version 3 only (SPDX: GPL-3.0-only); see LICENSE.",
         "Copyright (c) 2026 FFXI Character Info contributors.", "",
         "Derived data",
         "------------",
         "characterinfo/ci_names.lua (addon/characterinfo/ci_names.lua in the release zip) holds quest and mission names.",
         "Since CharacterInfo 0.2.1 they are generated by tools/datnames (not in the release zip) from the d_msg title tables in a retail FFXI client's",
         "own DAT files, so they use the in-game wording. The game's own names and text belong to their owner. Before CharacterInfo 0.2.1 the table was",
         "derived from LandSandBoat (https://github.com/LandSandBoat/server), GNU General Public License v3.0:",
         "    Copyright (c) 2010-2015 Darkstar Dev Teams",
         "    Copyright (c) 2021-2026 LandSandBoat Dev Teams (the copyright lines in LandSandBoat's file headers)",
         "and the id layout still follows the addon's existing log and packet-id scheme. The file is GPL-3.0-only.",
         "characterinfo/ci_name_overrides.lua ships with the addon and keeps only what the DATs do not settle on their own.",
         "characterinfo/ci_mission_order.lua (since CharacterInfo 0.2.2) holds the story order of seven mission storylines, generated the same way.",
         "tools/datnames follows the structure of Windower ResourceExtractor (https://github.com/Windower/ResourceExtractor), which",
         "publishes no licence file; see tools/datnames/README.md. No game files are in this repository.",
         "Other community sources (FFXIclopedia, BG-Wiki and similar) are credited in the files that use them. That text is included.", "",
         "The reference files in web/ref/ that carry the source kind \"windower-res\" (spells, key items, zones, job abilities, job traits, weapon skills,",
         "enums and the trust ids and names) are derived from Windower's Resources (https://github.com/Windower/Resources), BSD-3-Clause,",
         "Copyright (c) 2014 Windower Team; its licence text is licenses/LICENSE-windower-resources.txt. The game's own names and text belong to their owner.", "",
         "web/ref/job_abilities.json carries job ability names, types and recast IDs from Windower's Resources (above), enriched since site",
         "1.6.0 by site/tools/build_ref.py from site/tools/job-ability-sources/:",
         "  * retail job levels, main-job-only flags and merit flags cross-checked against BG-Wiki (https://www.bg-wiki.com, job pages,",
         "    SP_Ability, Blood Pact lists, Avatar pages, Quick_Draw, Ninja_Roll and Hover_Shot; facts only, credited per record);",
         "  * fallback entries not listed on BG-Wiki (such as Beastmaster jug-pet Ready moves and menu headers) from LandSandBoat's",
         "    sql/abilities.sql (https://github.com/LandSandBoat/server, commit e98ccd3), GNU General Public License v3.0, copyright lines",
         "    as above; LandSandBoat is a private-server emulator so fallback entries are explicitly marked unconfirmed.",
         "",
         "web/ref/ref.db (the Recipes page's SQLite database, since site 0.8.1; site 0.8.0 shipped the same data as web/ref/recipes.json) is",
         "built from local files only, by site/tools/build_refdb.py, and read by the site through read-only endpoints on 127.0.0.1:",
         "  * the recipe list (names, crystals, ingredients) from the Windower Craft addon's recipes.lua (https://github.com/Windower/Lua,",
         "    addons/craft), BSD-3-Clause, Copyright (c) 2017 Mojo; its licence text is licenses/LICENSE-windower-craft.txt. The addon scraped",
         "    that list from BG-Wiki.",
         "  * craft and skill level from LandSandBoat's sql/synth_recipes.sql (https://github.com/LandSandBoat/server, commit e98ccd3),",
         "    GNU General Public License v3.0, copyright lines as above.",
         "  * item ids, names and equipment stats (level, jobs, races, slots, skill, damage, delay, and the description text of",
         "    res/item_descriptions.lua) from Windower's Resources (above).",
         "  * for recipes LandSandBoat does not settle, craft and level as FFXIclopedia, BG-Wiki and FFXIAH state them, looked up once while",
         "    the site was developed and kept with their page, revision and date in the file's sources (site/tools/recipe_overrides.json in",
         "    the source repository). The site does not look anything up online.",
         "  The database's sources table lists every input file with its URL, revision, retrieval date, licence and SHA-256.", "",
         "Third-party software",
         "--------------------",
         "Every package's own license text, copied from the installed package at build time, is in licenses/<name>-<version>/.",
         "All components below are under licenses that can be combined with GPL-3.0: MIT, BSD-3-Clause and PSF-2.0 are GPL-compatible",
         "permissive licenses; Apache-2.0 is compatible with GPLv3 (not with GPLv2); PyInstaller's bootloader carries an exception",
         "(below). See docs/LICENSING.md in the source repository.", "",
         "Bundled in ffxi-character-info.exe and _internal/:", ""]
    for name, ver, label, files, url in rows:
        L.append("- %s %s - %s%s" % (name, ver, label, (" - " + url) if url else ""))
        L.append("    licenses/%s-%s/: %s" % (name, ver, ", ".join(files)))
    L += ["- CPython %s runtime (python3XX.dll and standard library) - PSF License Agreement" % py_ver,
          "    licenses/CPython-%s/LICENSE.txt (on Windows this file also carries the notices for the libraries" % py_ver,
          "    CPython bundles, such as OpenSSL, libffi, zlib, bzip2, xz, mpdecimal and Expat)",
          "- Microsoft Visual C++ runtime (vcruntime140.dll and related), redistributed with CPython under",
          "    Microsoft's redistribution terms for that runtime", "",
          "PyInstaller is GPL-2.0-or-later WITH its bootloader exception: the exception allows distributing the",
          "bootloader (the start-up part of ffxi-character-info.exe) together with programs under any license.",
          "PyInstaller's run-time hooks, embedded in the exe, are Apache-2.0. The full text, including the exception, is in",
          "licenses/pyinstaller-*/COPYING.txt.", "",
          "Used by the web pages in web/vendor/ (not part of the exe). DOMPurify is offered under Apache-2.0 OR MPL-2.0; this project uses it",
          "under Apache-2.0 (the text shipped here). marked is MIT:"]
    for fn in vend_rows:
        L.append("- %s (licenses/%s)" % (fn.replace("LICENSE-", "").rsplit(".", 1)[0], fn))
    L += ["", "Final Fantasy XI is a trademark of its owner. This project is a fan-made tool. It is not",
          "affiliated with, endorsed or sponsored by the owner of Final Fantasy XI.", ""]
    with open(os.path.join(out, "NOTICE"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    print("licenses for %d packages + CPython + %d vendored -> %s" % (len(rows), len(vend_rows), out))


if __name__ == "__main__":
    main()
