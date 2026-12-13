# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Report the owner's name and a private path prefix inside a release zip.

    python packaging/scrub_check.py <release.zip>

Looks only at zip entries (names and text or binary contents). Two patterns, both
case-insensitive:

- "Glen" as a standalone word (not inside a longer word)

One exception (site 0.8.3): the in-game mob name "Glen Crab" is not a hit. The exception covers that
exact two-word phrase only (any letter case, words separated by spaces or tabs); every other standalone
"Glen" still fails.
- a private path prefix F:\\FFXIPAL or F:/FFXIPAL

Any hit, including under web/ref/ and addon/characterinfo/, exits 1.
"""
import os
import re
import sys
import zipfile

# Standalone word. Apostrophes and digits are not letters, so "Glen's" matches and "Glendale" does not.
GLEN = re.compile(r"(?<![A-Za-z])Glen(?![A-Za-z])", re.I)
# Private drive path only. A bare mention of the folder name without F: is not this pattern.
PRIVATE_PATH = re.compile(r"F:[\\/]+FFXIPAL", re.I)
# The mob name "Glen Crab", as a whole phrase (not "Glen Crabs" or "Glen Crabx").
GLEN_CRAB = re.compile(r"(?<![A-Za-z])Glen[ \t]+Crab(?![A-Za-z])", re.I)


def glen_found(text):
    """True if text has a standalone "Glen" that is not part of the mob name "Glen Crab"."""
    return GLEN.search(GLEN_CRAB.sub(" ", text)) is not None

def entry_blocking(name):
    """Every hit fails the release. name is unused; kept so callers stay stable."""
    return True


def _hits_in_text(label, text):
    hits = []
    for i, line in enumerate(text.splitlines(), 1):
        if glen_found(line):
            hits.append((label, i, "glen", True))
        if PRIVATE_PATH.search(line):
            hits.append((label, i, "private-path", True))
    return hits


def _hits_in_bytes(label, data):
    if b"\x00" in data[:8192]:
        # Binary: search the raw bytes for the same patterns.
        hits = []
        if glen_found(data.decode("latin1", "replace")):
            # line number is unknown; report once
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
                if (glen_found(name) if kind == "glen" else rx.search(name)):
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
