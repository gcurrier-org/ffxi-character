# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
"""Report the owner's name and a private path prefix inside a release zip.

    python packaging/scrub_check.py <release.zip>

Looks only at zip entries (names and text or binary contents). Two patterns, both
case-insensitive:

- "Glen" as a standalone word (not inside a longer word)
- a private path prefix F:\\FFXIPAL or F:/FFXIPAL

Hits under web/ref/ are printed and do not fail the command: that reference data
ships as it is. Hits under addon/characterinfo/ are printed and do not fail the
command: those are the addon's own sources, shipped unchanged. Any other hit
exits 1. This file is not itself a reason to edit web/ref.
"""
import os
import re
import sys
import zipfile

# Standalone word. Apostrophes and digits are not letters, so "Glen's" matches and "Glendale" does not.
GLEN = re.compile(r"(?<![A-Za-z])Glen(?![A-Za-z])", re.I)
# Private drive path only. A bare mention of the folder name without F: is not this pattern.
PRIVATE_PATH = re.compile(r"F:[\\/]+FFXIPAL", re.I)

# Printed, never a failure. web/ref is reference data. The addon tree is shipped unchanged.
REPORT_ONLY_PREFIXES = ("web/ref/", "addon/characterinfo/")


def entry_blocking(name):
    rel = name.replace("\\", "/").lstrip("./")
    while rel.startswith("/"):
        rel = rel[1:]
    if rel.endswith("/"):
        rel = rel[:-1]
    for prefix in REPORT_ONLY_PREFIXES:
        if rel == prefix[:-1] or rel.startswith(prefix):
            return False
    return True


def _hits_in_text(label, text):
    hits = []
    for i, line in enumerate(text.splitlines(), 1):
        if GLEN.search(line):
            hits.append((label, i, "glen", True))
        if PRIVATE_PATH.search(line):
            hits.append((label, i, "private-path", True))
    return hits


def _hits_in_bytes(label, data):
    if b"\x00" in data[:8192]:
        # Binary: search the raw bytes for the same patterns.
        hits = []
        if GLEN.search(data.decode("latin1", "replace")):
            # line number is unknown; report once
            if re.search(GLEN.pattern.encode("ascii"), data, re.I):
                hits.append((label, 0, "glen", False))
        if re.search(PRIVATE_PATH.pattern.encode("ascii"), data, re.I):
            hits.append((label, 0, "private-path", False))
        return hits
    return _hits_in_text(label, data.decode("utf-8", "replace"))


def scan_zip(path):
    """Return a list of (entry, line, kind, blocking). line 0 means a binary hit or a file name."""
    hits = []
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            name = info.filename
            blocking_name = entry_blocking(name)
            for kind, rx in (("glen", GLEN), ("private-path", PRIVATE_PATH)):
                if rx.search(name):
                    hits.append((name, 0, kind + " in file name", blocking_name))
            if info.is_dir():
                continue
            data = z.read(info)
            for label, line, kind, _text in _hits_in_bytes(name, data):
                hits.append((name, line, kind, entry_blocking(name)))
    return hits


def format_hit(hit):
    name, line, kind, blocking = hit
    where = "%s:%d" % (name, line) if line else name
    flag = "blocking" if blocking else "report"
    return "%s [%s, %s]" % (where, kind, flag)


def main(argv):
    if len(argv) != 1 or not argv[0].lower().endswith(".zip"):
        sys.exit("usage: python packaging/scrub_check.py <release.zip>")
    path = argv[0]
    if not os.path.isfile(path):
        sys.exit("not a file: %s" % path)
    hits = scan_zip(path)
    blocking = [h for h in hits if h[3]]
    if hits:
        print("scrub report: %d hit(s), %d blocking" % (len(hits), len(blocking)))
        for h in hits:
            print("  " + format_hit(h))
    else:
        print("scrub report: no Glen or F:\\FFXIPAL hits in %s" % os.path.basename(path))
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
