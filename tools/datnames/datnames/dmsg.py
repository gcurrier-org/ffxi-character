# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""d_msg string table decoder.

Python mirror of Windower ResourceExtractor DMsgParser.Parse (DMsgParser.cs, commit b079a70).

Header (64 bytes, C# StructLayout Pack=4), little-endian:
  +0x00 u64  format   = 0x00000067736D5F64 ("d_msg\\0\\0\\0")
  +0x08 u16  unknown
  +0x0A u8   encrypted (non-zero -> every table and data byte is bitwise NOT, i.e. XOR 0xFF)
  +0x0C u64  version  = 0x0000000300000003
  +0x14 u32  filesize
  +0x18 u32  headersize   (64 in every retail table read here)
  +0x1C u32  tablesize    (0 -> fixed stride; else count*8 bytes of (u32 offset, u32 length))
  +0x20 u32  entrysize    (fixed stride; 640 in every quest/mission table)
  +0x24 i32  datasize
  +0x28 i32  count
Record at offset o: i32 n, then n pairs (i32 rel_offset, i32 type). type 0 = text at o+rel+0x1C
(a u32 1 and 0x18 bytes of metadata precede it, per GordianXI world-state-and-resources.md),
NUL-terminated, Shift-JIS; type 1 = i32 at o+rel.
"""
import struct

FORMAT = 0x00000067736D5F64
VERSION = 0x0000000300000003

class DMsgError(ValueError):
    pass

def parse_bytes(b):
    if len(b) < 64:
        raise DMsgError("too short for a d_msg header")
    fmt, = struct.unpack_from("<Q", b, 0x00)
    if fmt != FORMAT:
        raise DMsgError("Invalid data format.")
    encrypted = b[0x0A] != 0
    version, filesize, hsz, tsz, esz, dsz, count = struct.unpack_from("<QIIIIii", b, 0x0C)
    if version != VERSION:
        raise DMsgError("Invalid format version. [%016X]" % version)
    if tsz:
        if tsz != count * 8 or esz != 0:
            raise DMsgError("Data is corrupt.")
        table = list(struct.unpack_from("<%dQ" % count, b, hsz))
        if encrypted:
            table = [(~t) & 0xFFFFFFFFFFFFFFFF for t in table]
    else:
        if dsz != count * esz:
            raise DMsgError("Data is corrupt.")
        table = None
    data = b[hsz + tsz: hsz + tsz + dsz]
    if len(data) != dsz:
        raise DMsgError("truncated data")
    if encrypted:
        data = bytes(x ^ 0xFF for x in data)
    rows = []
    for i in range(count):
        if table is not None:
            length, off = table[i] >> 32, table[i] & 0xFFFFFFFF
        else:
            length, off = esz, i * esz
        n, = struct.unpack_from("<i", data, off)
        subs = []
        for j in range(n):
            rel, typ = struct.unpack_from("<ii", data, off + 4 + j * 8)
            eo = off + rel
            if typ == 0:
                s = eo + 0x1C
                e = data.find(b"\0", s, s + length)
                if e < 0:
                    e = min(s + length, len(data))
                subs.append(bytes(data[s:e]))
            elif typ == 1:
                subs.append(struct.unpack_from("<i", data, eo)[0])
            else:
                subs.append(None)
        rows.append(subs)
    header = dict(encrypted=encrypted, filesize=filesize, headersize=hsz, tablesize=tsz,
                  entrysize=esz, datasize=dsz, count=count)
    return header, rows

def parse_file(path):
    with open(path, "rb") as f:          # read-only
        return parse_bytes(f.read())

def decode_text(raw):
    """English d_msg text. The quest/mission EN tables are ASCII; unused rows are Japanese placeholders
    (e.g. 'SDクエスト32', 'BSミッション24'). Decoded as CP932 (Shift-JIS superset), like
    ResourceExtractor's ShiftJISFF11Encoding for plain text; FF11 control bytes (0xFD, 0xEF..) do not
    occur in these tables (checked: every name is ASCII or a placeholder) and are left as-is."""
    return raw.decode("cp932", errors="replace").strip()
