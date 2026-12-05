# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Resolve FFXI file ids to DAT paths (read-only).

Mirrors Windower ResourceExtractor Program.GetPath (Program.cs, commit b079a70):
    fstream.Position = id * 2; file = u16; path = ROM/{file >> 7}/{file & 0x7F}.DAT
ResourceExtractor reads only the root FTABLE.DAT, i.e. assumes ROM. POLUtils FFXI.GetFilePath
(PlayOnline.FFXI/FFXI.cs) additionally consults VTABLE: byte[id] = ROM number (1 = ROM, n = ROMn,
0 = not present), and uses ROMn/FTABLEn.DAT for n > 1. We do the VTABLE check so a future move of a
table into ROM2..ROM9 is resolved instead of silently read from the wrong file.
"""
import os

def _read(path):
    with open(path, "rb") as f:          # read-only; never opened for writing
        return f.read()

class FfxiFiles:
    def __init__(self, ffxi_dir):
        self.root = ffxi_dir
        self._vt = {}
        self._ft = {}

    def _tables(self, n):
        if n not in self._vt:
            if n == 1:
                v, f = "VTABLE.DAT", "FTABLE.DAT"
            else:
                v, f = os.path.join("ROM%d" % n, "VTABLE%d.DAT" % n), os.path.join("ROM%d" % n, "FTABLE%d.DAT" % n)
            self._vt[n] = _read(os.path.join(self.root, v))
            self._ft[n] = _read(os.path.join(self.root, f))
        return self._vt[n], self._ft[n]

    def rom_of(self, file_id):
        vt, _ = self._tables(1)
        if file_id >= len(vt):
            raise KeyError("file id %d beyond VTABLE.DAT" % file_id)
        return vt[file_id]

    def relpath(self, file_id):
        n = self.rom_of(file_id)
        if n == 0:
            raise KeyError("file id %d not present (VTABLE byte 0)" % file_id)
        _, ft = self._tables(n)
        val = ft[2 * file_id] | (ft[2 * file_id + 1] << 8)
        rom = "ROM" if n == 1 else "ROM%d" % n
        return "%s/%d/%d.DAT" % (rom, val >> 7, val & 0x7F)

    def path(self, file_id):
        return os.path.join(self.root, *self.relpath(file_id).split("/"))

class DirectFiles:
    """For tests / box copies: a directory laid out as ROM/<dir>/<file>.DAT with a fixed id->relpath map."""
    def __init__(self, root, idmap):
        self.root, self.idmap = root, idmap
    def relpath(self, file_id):
        return self.idmap[file_id]
    def path(self, file_id):
        return os.path.join(self.root, *self.idmap[file_id].split("/"))
