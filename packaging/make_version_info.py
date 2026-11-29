# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Write build/version_info.txt (Windows version resource) from SITE_VERSION in site/server/server.py.
SignPath requires product name and product version to be set and identical across the signed files of a build."""
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PRODUCT = "FFXI Character Info"


def site_version():
    src = open(os.path.join(ROOT, "site", "server", "server.py"), encoding="utf-8").read()
    m = re.search(r'^SITE_VERSION = "(\d+)\.(\d+)\.(\d+)"', src, re.M)
    if not m:
        sys.exit("SITE_VERSION not found in site/server/server.py")
    return tuple(int(x) for x in m.groups())


def main():
    v = site_version()
    ver = "%d.%d.%d" % v
    tag = os.environ.get("GITHUB_REF_NAME", "")
    if tag.startswith("v") and tag[1:] != ver:
        sys.exit("tag %s does not match SITE_VERSION %s" % (tag, ver))
    out = os.path.join(ROOT, "build", "version_info.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    text = """VSVersionInfo(
  ffi=FixedFileInfo(filevers=(%(a)d, %(b)d, %(c)d, 0), prodvers=(%(a)d, %(b)d, %(c)d, 0),
                    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'FFXI Character Info contributors'),
      StringStruct('FileDescription', 'FFXI Character Info local server'),
      StringStruct('FileVersion', '%(v)s'),
      StringStruct('InternalName', 'ffxi-character-info'),
      StringStruct('LegalCopyright', 'GPL-3.0-only'),
      StringStruct('OriginalFilename', 'ffxi-character-info.exe'),
      StringStruct('ProductName', '%(p)s'),
      StringStruct('ProductVersion', '%(v)s')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""" % {"a": v[0], "b": v[1], "c": v[2], "v": ver, "p": PRODUCT}
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    print(ver)


if __name__ == "__main__":
    main()
