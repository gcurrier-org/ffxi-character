# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""SHA256 helpers for the release (sha256sum format: '<hex>  <relative/path>').

    python packaging/checksums.py write <folder> [SHA256SUMS.txt]   # every file under folder
    python packaging/checksums.py verify <folder> [SHA256SUMS.txt]  # exit 1 on any mismatch or missing file
Without Python (Windows): packaging/verify-sha256.ps1 does the same check.
"""
import hashlib
import os
import sys

SUMS = "SHA256SUMS.txt"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write(folder, out=None):
    out = out or os.path.join(folder, SUMS)
    rows = []
    for dp, dns, fns in os.walk(folder):
        dns.sort()
        for fn in sorted(fns):
            p = os.path.join(dp, fn)
            if os.path.abspath(p) == os.path.abspath(out):
                continue
            rows.append("%s  %s" % (sha256(p), os.path.relpath(p, folder).replace(os.sep, "/")))
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(rows) + "\n")
    return out


def write_files(paths, out):
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        for p in paths:
            f.write("%s  %s\n" % (sha256(p), os.path.basename(p)))
    return out


def verify(folder, sums=None):
    sums = sums or os.path.join(folder, SUMS)
    bad = 0
    for line in open(sums, encoding="utf-8"):
        line = line.rstrip("\n")
        if not line:
            continue
        want, rel = line.split("  ", 1)
        p = os.path.join(folder, *rel.split("/"))
        if not os.path.isfile(p):
            print("MISSING  " + rel)
            bad += 1
        elif sha256(p) != want:
            print("CHANGED  " + rel)
            bad += 1
    print("OK" if not bad else "%d problem(s)" % bad)
    return bad == 0


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("write", "verify"):
        sys.exit(__doc__)
    if sys.argv[1] == "write":
        print(write(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None))
    else:
        sys.exit(0 if verify(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None) else 1)
