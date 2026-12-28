#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""XIVHotbar2 non-executing Lua parser, surgical writer, settings reader, and icon manager.

Pure stdlib Python. Never executes Lua and never sends commands to the game.
"""
import base64
import collections
import threading
import datetime
import difflib
import hashlib
import os
import re
import struct
import tempfile
import xml.etree.ElementTree as ET
import zlib

FFXI_JOBS = (
    "WAR", "MNK", "WHM", "BLM", "RDM", "THF", "PLD", "DRK", "BST", "BRD", "RNG",
    "SAM", "NIN", "DRG", "SMN", "BLU", "COR", "PUP", "DNC", "SCH", "GEO", "RUN",
)
FFXI_JOB_SET = frozenset(FFXI_JOBS)

WEAPON_SECTIONS = (
    "Hand-to-hand", "Dagger", "Sword", "Great Sword", "Axe", "Great Axe",
    "Scythe", "Polearm", "Katana", "Great Katana", "Club", "Staff",
    "Bow", "Marksmanship",
)
WEAPON_SECTION_BY_SKILL_ID = {
    1: "Hand-to-hand",
    2: "Dagger",
    3: "Sword",
    4: "Great Sword",
    5: "Axe",
    6: "Great Axe",
    7: "Scythe",
    8: "Polearm",
    9: "Katana",
    10: "Great Katana",
    11: "Club",
    12: "Staff",
    25: "Bow",
    26: "Marksmanship",
}
STANCE_SECTIONS = ("Light Arts", "Dark Arts")
AVATAR_SECTIONS = (
    "Carbuncle", "Ifrit", "Shiva", "Leviathan", "Ramuh", "Fenrir",
    "Diabolos", "Alexander", "Cait Sith", "Garuda", "Odin", "Titan", "Atomos",
)

KNOWN_JOB_SECTIONS = (
    frozenset({"Base"})
    | FFXI_JOB_SET
    | frozenset(WEAPON_SECTIONS)
    | frozenset(STANCE_SECTIONS)
    | frozenset(AVATAR_SECTIONS)
)
KNOWN_JOB_SECTIONS_LOWER = {s.lower(): s for s in KNOWN_JOB_SECTIONS}

VALID_ENVS = frozenset({"battle", "field", "b", "f"})
ENV_NORM = {"battle": "battle", "b": "battle", "field": "field", "f": "field"}
VALID_TYPES = frozenset({"ma", "ja", "ws", "input", "macro", "ct", "pet", "gs"})
VALID_TARGETS = frozenset({
    # Valid FFXI target placeholders verified against BG-Wiki (https://www.bg-wiki.com/ffxi/Macro).
    # XIVHotbar2 lib/player.lua execute_action wraps the target string as <target>.
    "me", "t", "st", "stpc", "stnpc", "stpt", "stal", "lastst",
    "bt", "pet", "ht", "ft", "r", "scan", "focust",
    "p0", "p1", "p2", "p3", "p4", "p5",
    "a10", "a11", "a12", "a13", "a14", "a15",
    "a20", "a21", "a22", "a23", "a24", "a25",
})

RESERVED_NAMES = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)

MAX_LUA_BYTES = 1024 * 1024  # 1 MiB
MAX_ICON_BYTES = 512 * 1024  # 512 KiB
ICON_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_/-]{0,80}$")
CHAR_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
LUA_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}\.lua$", re.IGNORECASE)

OFFSET_ORDER = ("First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth")


def _within(root, path):
    root_real = os.path.realpath(root)
    path_real = os.path.realpath(path)
    try:
        return os.path.commonpath([root_real, path_real]) == root_real
    except ValueError:
        return False



def _read_text(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def _read_bytes(path):
    with open(path, "rb") as f:
        return f.read()

def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def is_valid_addon_dir(path):
    """Return True if path looks like an XIVHotbar2 addon folder."""
    if not path or not os.path.isdir(path):
        return False
    markers = ("xivhotbar2.lua", "defaults.lua", "data")
    return any(os.path.exists(os.path.join(path, m)) for m in markers)


def detect_hotbars_dir(cfg):
    """Resolve XIVHotbar2 directory from explicit config or auto-detection beside CharacterInfo/Windower4."""
    configured = str(cfg.get("hotbarsDir") or "").strip()
    if configured:
        if "\x00" not in configured and os.path.isdir(configured):
            real = os.path.realpath(configured)
            return {
                "configured": True,
                "detected": False,
                "dir": real,
                "exists": True,
                "valid": is_valid_addon_dir(real),
                "source": "config",
            }
        return {
            "configured": True,
            "detected": False,
            "dir": configured,
            "exists": False,
            "valid": False,
            "source": "config",
        }

    candidates = []
    scripts_dir = str(cfg.get("scriptsDir") or "").strip()
    if scripts_dir and os.path.isdir(scripts_dir):
        w_root = os.path.dirname(os.path.realpath(scripts_dir))
        candidates.append((os.path.join(w_root, "addons", "XIVHotbar2"), "scriptsDir"))

    for key in ("dataRoot", "appDir"):
        base = str(cfg.get(key) or "").strip()
        if not base or not os.path.isdir(base):
            continue
        real_base = os.path.realpath(base)
        parent = os.path.dirname(real_base)
        grand = os.path.dirname(parent)
        for p in (
            os.path.join(real_base, "addons", "XIVHotbar2"),
            os.path.join(parent, "XIVHotbar2"),
            os.path.join(parent, "addons", "XIVHotbar2"),
            os.path.join(parent, "Windower4", "addons", "XIVHotbar2"),
            os.path.join(grand, "Windower4", "addons", "XIVHotbar2"),
        ):
            candidates.append((p, "auto"))

    seen = set()
    for cand, src in candidates:
        norm = os.path.normcase(os.path.abspath(cand))
        if norm in seen:
            continue
        seen.add(norm)
        if is_valid_addon_dir(cand):
            return {
                "configured": False,
                "detected": True,
                "dir": os.path.realpath(cand),
                "exists": True,
                "valid": True,
                "source": src,
            }

    return {
        "configured": False,
        "detected": False,
        "dir": "",
        "exists": False,
        "valid": False,
        "source": "none",
    }


def _parse_defaults_lua(path):
    """Extract fallback settings from defaults.lua without executing Lua."""
    out = {
        "hotbarCount": 6,
        "hotbarLength": 12,
        "enableWeaponSwitching": False,
        "vertical": {},
    }
    if not os.path.isfile(path):
        return out
    try:
        text = _read_text(path)
    except OSError:
        return out
    m = re.search(r"defaults\.Hotbar\.Style\.HotbarCount\s*=\s*(\d+)", text)
    if m:
        out["hotbarCount"] = max(1, min(12, int(m.group(1))))
    m = re.search(r"defaults\.Hotbar\.Style\.HotbarLength\s*=\s*(\d+)", text)
    if m:
        out["hotbarLength"] = max(1, min(12, int(m.group(1))))
    m = re.search(r"defaults\.General\.EnableWeaponSwitching\s*=\s*(true|false)", text, re.IGNORECASE)
    if m:
        out["enableWeaponSwitching"] = m.group(1).lower() == "true"
    for idx, name in enumerate(OFFSET_ORDER, 1):
        m = re.search(rf"defaults\.Hotbar\.Offsets\.{name}\s*=\s*\{{[^}}]*Vertical\s*=\s*(true|false)", text, re.IGNORECASE)
        if m:
            out["vertical"][str(idx)] = m.group(1).lower() == "true"
    return out


def read_settings(hotbars_dir):
    """Read HotbarCount, HotbarLength, EnableWeaponSwitching from data/settings.xml with defaults.lua fallback."""
    defaults = _parse_defaults_lua(os.path.join(hotbars_dir, "defaults.lua"))
    result = {
        "hotbarCount": defaults["hotbarCount"],
        "hotbarLength": defaults["hotbarLength"],
        "enableWeaponSwitching": defaults["enableWeaponSwitching"],
        "vertical": dict(defaults["vertical"]),
        "source": "defaults.lua" if os.path.isfile(os.path.join(hotbars_dir, "defaults.lua")) else "builtin",
    }
    xml_path = os.path.join(hotbars_dir, "data", "settings.xml")
    if not os.path.isfile(xml_path):
        return result
    try:
        raw = _read_text(xml_path)
        if "<!DOCTYPE" in raw.upper() or "<!ENTITY" in raw.upper():
            return result
        cleaned = re.sub(r'<\?xml\s+version=["\']1\.1["\']', '<?xml version="1.0"', raw, count=1)
        root = ET.fromstring(cleaned)
    except (OSError, ET.ParseError):
        return result

    glob = root.find("global")
    if glob is None:
        return result

    result["source"] = "settings.xml"
    ews = glob.find("./General/EnableWeaponSwitching")
    if ews is not None and ews.text:
        result["enableWeaponSwitching"] = ews.text.strip().lower() == "true"

    hc = glob.find("./Hotbar/Style/HotbarCount")
    if hc is not None and hc.text and hc.text.strip().isdigit():
        result["hotbarCount"] = max(1, min(12, int(hc.text.strip())))

    hl = glob.find("./Hotbar/Style/HotbarLength")
    if hl is not None and hl.text and hl.text.strip().isdigit():
        result["hotbarLength"] = max(1, min(12, int(hl.text.strip())))

    offsets = glob.find("./Hotbar/Offsets")
    if offsets is not None:
        for idx, name in enumerate(OFFSET_ORDER, 1):
            node = offsets.find(f"./{name}/Vertical")
            if node is not None and node.text:
                result["vertical"][str(idx)] = node.text.strip().lower() == "true"

    return result


# ---------------------------------------------------------------------------
# Non-executing Lua keybind parser
# ---------------------------------------------------------------------------

def _unescape_lua_string(s):
    out = []
    i = 0
    n = len(s)
    esc = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", "'": "'", '"': '"'}
    while i < n:
        c = s[i]
        if c == "\\" and i + 1 < n:
            nxt = s[i + 1]
            if nxt in esc:
                out.append(esc[nxt])
                i += 2
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _escape_lua_string(s, quote="'"):
    s = str(s)
    s = s.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    if quote == "'":
        s = s.replace("'", "\\'")
    else:
        s = s.replace('"', '\\"')
    return f"{quote}{s}{quote}"


def _split_line_comment(line):
    """Split a Lua line into (code_part, comment_part) respecting string literals."""
    in_q = None
    i = 0
    n = len(line)
    while i < n:
        c = line[i]
        if in_q:
            if c == "\\":
                i += 2
                continue
            if c == in_q:
                in_q = None
        else:
            if c in ("'", '"'):
                in_q = c
            elif c == "-" and i + 1 < n and line[i + 1] == "-":
                return line[:i], line[i:]
        i += 1
    return line, ""


def _parse_entry_tuple(code):
    """Parse a single Lua table row { 'a', 'b', ... }[,] into (fields, quote_style, trailing_comma) or None."""
    s = code.strip()
    if not s.startswith("{"):
        return None
    trailing_comma = False
    if s.endswith(","):
        trailing_comma = True
        s = s[:-1].rstrip()
    if not s.endswith("}"):
        return None
    inner = s[1:-1]
    fields = []
    quotes = []
    i = 0
    n = len(inner)
    while i < n:
        while i < n and inner[i] in " \t":
            i += 1
        if i >= n:
            break
        c = inner[i]
        if c not in ("'", '"'):
            return None
        q = c
        quotes.append(q)
        i += 1
        start = i
        closed = False
        while i < n:
            ch = inner[i]
            if ch == "\\":
                i += 2
                continue
            if ch == q:
                fields.append(_unescape_lua_string(inner[start:i]))
                i += 1
                closed = True
                break
            i += 1
        if not closed:
            return None
        while i < n and inner[i] in " \t":
            i += 1
        if i < n:
            if inner[i] == ",":
                i += 1
            else:
                return None
    dominant_quote = quotes[0] if quotes else "'"
    return fields, dominant_quote, trailing_comma


def _parse_slot_key(raw_key):
    parts = str(raw_key or "").strip().split()
    if len(parts) != 3:
        return None, None, None, "invalid slot key"
    env_raw = parts[0].lower()
    if env_raw not in VALID_ENVS:
        return None, None, None, f"unknown environment '{parts[0]}'"
    if not parts[1].isdigit() or not parts[2].isdigit():
        return None, None, None, f"non-numeric bar/slot '{raw_key}'"
    return ENV_NORM[env_raw], int(parts[1]), int(parts[2]), None


def _entry_from_fields(fields, section, line_no, indent, quote, trailing_comma, comment):
    raw_count = len(fields)
    slot_key = fields[0] if raw_count > 0 else ""
    atype = fields[1] if raw_count > 1 else ""
    action = fields[2] if raw_count > 2 else ""
    target = fields[3] if raw_count > 3 else ""
    title = fields[4] if raw_count > 4 else ""
    icon = fields[5] if raw_count > 5 else ""
    extra = fields[6:] if raw_count > 6 else []

    env_norm, bar, slot, key_err = _parse_slot_key(slot_key)
    env_raw = slot_key.strip().split()[0] if slot_key.strip() else "battle"
    issues = []
    if key_err:
        issues.append({"code": "invalid_slot_key", "message": key_err})
    if raw_count < 5:
        issues.append({"code": "too_few_fields", "message": f"Expected at least 5 fields, got {raw_count}"})
    if raw_count > 6:
        issues.append({"code": "extra_fields", "message": f"Fields past the 6th ({raw_count} total) are ignored by XIVHotbar2"})
    atype_l = atype.strip().lower()
    if atype_l not in VALID_TYPES:
        issues.append({"code": "unknown_type", "message": f"Unknown action type '{atype}'"})
    target_l = target.strip().lower()
    if target_l:
        if target_l not in VALID_TARGETS:
            if target_l.startswith("/") or " " in target_l:
                issues.append({
                    "code": "malformed_shifted",
                    "message": f"Target field '{target}' looks like a command (shifted columns?)",
                })
            else:
                issues.append({"code": "invalid_target", "message": f"Unknown target '{target}'"})
    elif atype_l in ("ma", "ja", "ws", "pet"):
        issues.append({"code": "missing_target", "message": f"Action type '{atype_l}' normally requires a target"})

    return {
        "line": line_no,
        "section": section,
        "slotKey": slot_key,
        "envRaw": env_raw,
        "env": env_norm or "battle",
        "bar": bar,
        "slot": slot,
        "type": atype_l,
        "typeRaw": atype,
        "action": action,
        "target": target,
        "title": title,
        "icon": icon,
        "extraFields": extra,
        "indent": indent,
        "quote": quote,
        "trailingComma": trailing_comma,
        "comment": comment,
        "issues": issues,
    }


SECTION_OPEN_RE = re.compile(
    r"^(?P<indent>[ \t]*)(?P<table>xivhotbar_keybinds_(?:job|general))\s*\[\s*(?P<q>['\"])(?P<name>[^'\"]+)(?P=q)\s*\]\s*=\s*\{\s*$"
)
SECTION_EMPTY_RE = re.compile(
    r"^(?P<indent>[ \t]*)(?P<table>xivhotbar_keybinds_(?:job|general))\s*\[\s*(?P<q>['\"])(?P<name>[^'\"]+)(?P=q)\s*\]\s*=\s*\{\s*\}\s*$"
)
RETURN_RE = re.compile(r"^[ \t]*return\s+(xivhotbar_keybinds_(?:job|general))\s*;?\s*$")
TABLE_INIT_RE = re.compile(r"^[ \t]*(?:local\s+)?(xivhotbar_keybinds_(?:job|general))\s*=\s*\{\s*\}\s*$")


def parse_hotbar_lua(text, is_general=False):
    """Parse an XIVHotbar2 Lua keybind file without executing Lua."""
    has_bom = text.startswith("\ufeff")
    clean = text[1:] if has_bom else text
    eol = "\r\n" if "\r\n" in clean else "\n"
    raw_lines = clean.split(eol)
    has_trailing_nl = clean.endswith(eol)
    if has_trailing_nl and raw_lines and raw_lines[-1] == "":
        lines = raw_lines[:-1]
    else:
        lines = raw_lines

    expected_table = "xivhotbar_keybinds_general" if is_general else "xivhotbar_keybinds_job"
    sections = []
    unrecognized = []
    in_block_comment = False
    cur_section = None
    has_return = False

    for idx, line in enumerate(lines):
        line_no = idx + 1
        stripped = line.strip()

        if in_block_comment:
            end_pos = line.find("]]")
            if end_pos >= 0:
                in_block_comment = False
            continue

        if stripped.startswith("--[["):
            if "]]" not in stripped[4:]:
                in_block_comment = True
            continue

        code, comment = _split_line_comment(line)
        code_s = code.strip()
        if not code_s:
            continue

        if cur_section is None:
            m_empty = SECTION_EMPTY_RE.match(code)
            if m_empty:
                tbl = m_empty.group("table")
                sec_name = m_empty.group("name")
                if tbl != expected_table:
                    unrecognized.append({"line": line_no, "text": line, "reason": f"Expected {expected_table}, found {tbl}"})
                    continue
                sec = {
                    "name": sec_name,
                    "openLine": line_no,
                    "closeLine": line_no,
                    "quote": m_empty.group("q"),
                    "entries": [],
                    "emptyInline": True,
                }
                sections.append(sec)
                continue

            m_open = SECTION_OPEN_RE.match(code)
            if m_open:
                tbl = m_open.group("table")
                sec_name = m_open.group("name")
                if tbl != expected_table:
                    unrecognized.append({"line": line_no, "text": line, "reason": f"Expected {expected_table}, found {tbl}"})
                    continue
                sec = {
                    "name": sec_name,
                    "openLine": line_no,
                    "closeLine": None,
                    "quote": m_open.group("q"),
                    "entries": [],
                    "emptyInline": False,
                }
                sections.append(sec)
                cur_section = sec
                continue

            m_ret = RETURN_RE.match(code)
            if m_ret:
                if m_ret.group(1) == expected_table:
                    has_return = True
                else:
                    unrecognized.append({"line": line_no, "text": line, "reason": f"Unexpected return target {m_ret.group(1)}"})
                continue

            m_init = TABLE_INIT_RE.match(code)
            if m_init and m_init.group(1) == expected_table:
                continue

            unrecognized.append({"line": line_no, "text": line, "reason": "Unrecognized Lua statement outside keybind tables"})
        else:
            if code_s == "}" or code_s == "};":
                cur_section["closeLine"] = line_no
                cur_section = None
                continue
            parsed = _parse_entry_tuple(code)
            if parsed is None:
                unrecognized.append({"line": line_no, "text": line, "reason": f"Unrecognized Lua inside section '{cur_section['name']}'"})
                continue
            fields, q_style, trailing_comma = parsed
            indent = line[:len(line) - len(line.lstrip(" \t"))]
            entry = _entry_from_fields(fields, cur_section["name"], line_no, indent, q_style, trailing_comma, comment)
            cur_section["entries"].append(entry)

    if cur_section is not None:
        unrecognized.append({"line": cur_section["openLine"], "text": lines[cur_section["openLine"] - 1], "reason": "Unclosed section table"})

    return {
        "isGeneral": is_general,
        "eol": eol,
        "hasBom": has_bom,
        "hasTrailingNewline": has_trailing_nl,
        "hasReturn": has_return,
        "readOnly": len(unrecognized) > 0,
        "unrecognized": unrecognized,
        "sections": sections,
        "lineCount": len(lines),
    }


def _format_entry_line(entry, indent="    ", quote="'", trailing_comma=True, comment=""):
    env = entry.get("envRaw") or entry.get("env") or "battle"
    bar = entry.get("bar")
    slot = entry.get("slot")
    slot_key = entry.get("slotKey") if (bar is None or slot is None) else f"{env} {bar} {slot}"
    fields = [
        slot_key,
        str(entry.get("type") or ""),
        str(entry.get("action") or ""),
        str(entry.get("target") or ""),
        str(entry.get("title") or ""),
    ]
    icon = str(entry.get("icon") or "")
    if icon:
        fields.append(icon)
    quoted = ", ".join(_escape_lua_string(f, quote) for f in fields)
    comma = "," if trailing_comma else ""
    cmt = f" {comment.strip()}" if comment and comment.strip() else ""
    return f"{indent}{{{quoted}}}{comma}{cmt}"


def _entry_logical_tuple(entry):
    env = entry.get("envRaw") or entry.get("env") or "battle"
    bar = entry.get("bar")
    slot = entry.get("slot")
    slot_key = entry.get("slotKey") if (bar is None or slot is None) else f"{env} {bar} {slot}"
    return (
        slot_key,
        str(entry.get("type") or ""),
        str(entry.get("action") or ""),
        str(entry.get("target") or ""),
        str(entry.get("title") or ""),
        str(entry.get("icon") or ""),
    )


def build_edited_text(original_text, new_sections, is_general=False):
    """Apply edits minimally, preserving untouched lines, comments, indentation, quotes, and line endings."""
    table_name = "xivhotbar_keybinds_general" if is_general else "xivhotbar_keybinds_job"

    if original_text is None:
        eol = "\n"
        out_lines = []
        for sec in new_sections:
            name = sec["name"]
            out_lines.append(f"{table_name}[{_escape_lua_string(name, chr(39))}] = {{")
            for ent in sec.get("entries", []):
                out_lines.append(_format_entry_line(ent, indent="    ", quote="'", trailing_comma=True))
            out_lines.append("}")
            out_lines.append("")
        out_lines.append(f"return {table_name}")
        return eol.join(out_lines) + eol

    parsed = parse_hotbar_lua(original_text, is_general=is_general)
    if parsed["readOnly"]:
        raise ValueError("File contains unrecognized Lua and is read-only")

    eol = parsed["eol"]
    clean = original_text[1:] if parsed["hasBom"] else original_text
    raw_lines = clean.split(eol)
    if parsed["hasTrailingNewline"] and raw_lines and raw_lines[-1] == "":
        orig_lines = raw_lines[:-1]
    else:
        orig_lines = raw_lines

    new_sec_map = {s["name"]: s for s in new_sections}
    out_lines = []
    i = 0
    n = len(orig_lines)
    sec_by_open = {s["openLine"]: s for s in parsed["sections"]}
    handled_sections = set()

    while i < n:
        line_no = i + 1
        sec = sec_by_open.get(line_no)
        if sec is None:
            out_lines.append(orig_lines[i])
            i += 1
            continue

        sec_name = sec["name"]
        handled_sections.add(sec_name)
        close_line = sec["closeLine"] or line_no
        new_sec = new_sec_map.get(sec_name)

        if new_sec is None:
            i = close_line
            continue

        dom_indent = sec["entries"][0]["indent"] if sec["entries"] else "    "
        dom_quote = sec["entries"][0]["quote"] if sec["entries"] else "'"
        orig_entries_by_line = {e["line"]: e for e in sec["entries"]}
        desired = list(new_sec.get("entries", []))

        if (
            len(desired) == len(sec["entries"])
            and all(
                d.get("origLine") == o["line"] and _entry_logical_tuple(d) == _entry_logical_tuple(o)
                for d, o in zip(desired, sec["entries"])
            )
        ):
            out_lines.extend(orig_lines[line_no - 1:close_line])
            i = close_line
            continue

        if sec.get("emptyInline"):
            out_lines.append(f"{table_name}[{_escape_lua_string(sec_name, sec['quote'])}] = {{")
            for d in desired:
                out_lines.append(_format_entry_line(d, indent=dom_indent, quote=dom_quote))
            out_lines.append("}")
            i = close_line
            continue

        out_lines.append(orig_lines[line_no - 1])

        desired_by_orig = {}
        ordered_origs = []
        for idx_d, d in enumerate(desired):
            ol = d.get("origLine")
            if isinstance(ol, int) and ol in orig_entries_by_line and ol not in desired_by_orig:
                desired_by_orig[ol] = (idx_d, d)
                ordered_origs.append(ol)

        is_monotonic = ordered_origs == sorted(ordered_origs)

        if is_monotonic:
            emitted_desired = set()
            for cur_ln in range(line_no + 1, close_line):
                if cur_ln not in orig_entries_by_line:
                    out_lines.append(orig_lines[cur_ln - 1])
                    continue
                if cur_ln not in desired_by_orig:
                    continue
                idx_d, d = desired_by_orig[cur_ln]
                for pre_i in range(idx_d):
                    if pre_i not in emitted_desired and desired[pre_i].get("origLine") not in desired_by_orig:
                        out_lines.append(_format_entry_line(desired[pre_i], indent=dom_indent, quote=dom_quote))
                        emitted_desired.add(pre_i)
                orig_e = orig_entries_by_line[cur_ln]
                if _entry_logical_tuple(d) == _entry_logical_tuple(orig_e):
                    out_lines.append(orig_lines[cur_ln - 1])
                else:
                    out_lines.append(
                        _format_entry_line(
                            d,
                            indent=orig_e["indent"],
                            quote=orig_e["quote"],
                            trailing_comma=orig_e["trailingComma"],
                            comment=orig_e["comment"],
                        )
                    )
                emitted_desired.add(idx_d)
            for idx_d, d in enumerate(desired):
                if idx_d not in emitted_desired:
                    out_lines.append(_format_entry_line(d, indent=dom_indent, quote=dom_quote))
        else:
            for cur_ln in range(line_no + 1, close_line):
                if cur_ln not in orig_entries_by_line and orig_lines[cur_ln - 1].strip():
                    out_lines.append(orig_lines[cur_ln - 1])
            for d in desired:
                ol = d.get("origLine")
                if isinstance(ol, int) and ol in orig_entries_by_line:
                    orig_e = orig_entries_by_line[ol]
                    if _entry_logical_tuple(d) == _entry_logical_tuple(orig_e):
                        out_lines.append(orig_lines[ol - 1])
                    else:
                        out_lines.append(
                            _format_entry_line(
                                d,
                                indent=orig_e["indent"],
                                quote=orig_e["quote"],
                                trailing_comma=orig_e["trailingComma"],
                                comment=orig_e["comment"],
                            )
                        )
                else:
                    out_lines.append(_format_entry_line(d, indent=dom_indent, quote=dom_quote))

        out_lines.append(orig_lines[close_line - 1])
        i = close_line

    extra_sections = [s for s in new_sections if s["name"] not in handled_sections]
    if extra_sections:
        ret_idx = None
        for idx_o in range(len(out_lines) - 1, -1, -1):
            if RETURN_RE.match(out_lines[idx_o]):
                ret_idx = idx_o
                break
        block = []
        for sec in extra_sections:
            block.append("")
            block.append(f"{table_name}[{_escape_lua_string(sec['name'], chr(39))}] = {{")
            for d in sec.get("entries", []):
                block.append(_format_entry_line(d, indent="    ", quote="'", trailing_comma=True))
            block.append("}")
        if ret_idx is not None:
            block.append("")
            out_lines[ret_idx:ret_idx] = block
        else:
            out_lines.extend(block)
            out_lines.append("")
            out_lines.append(f"return {table_name}")

    result = eol.join(out_lines)
    if parsed["hasTrailingNewline"]:
        result += eol
    return result


def compute_diff_preview(original_text, new_text, filename):
    orig_lines = (original_text or "").splitlines()
    new_lines = (new_text or "").splitlines()
    diff = list(
        difflib.unified_diff(
            orig_lines,
            new_lines,
            fromfile=f"{filename} (disk)",
            tofile=f"{filename} (new)",
            lineterm="",
            n=2,
        )
    )
    added = sum(1 for ln in diff if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff if ln.startswith("-") and not ln.startswith("---"))
    return {
        "changed": original_text != new_text,
        "addedLines": added,
        "removedLines": removed,
        "diff": diff,
    }


# ---------------------------------------------------------------------------
# Character folder & file operations
# ---------------------------------------------------------------------------

def resolve_character_dir(hotbars_dir, character_name):
    """Find data/<character_name> (exact or case-insensitive) inside hotbars_dir."""
    if not CHAR_NAME_RE.match(str(character_name or "")):
        return None, None
    data_dir = os.path.join(hotbars_dir, "data")
    if not os.path.isdir(data_dir):
        return None, os.path.join(data_dir, character_name)
    exact = os.path.join(data_dir, character_name)
    if os.path.isdir(exact) and _within(data_dir, exact):
        return os.path.realpath(exact), os.path.realpath(exact)
    want = character_name.casefold()
    try:
        for name in os.listdir(data_dir):
            cand = os.path.join(data_dir, name)
            if name.casefold() == want and os.path.isdir(cand) and _within(data_dir, cand):
                return os.path.realpath(cand), os.path.realpath(cand)
    except OSError:
        pass
    return None, exact


def list_character_files(hotbars_dir, character_name):
    """List and parse all .lua files in data/<character>."""
    char_dir, target_dir = resolve_character_dir(hotbars_dir, character_name)
    if not char_dir:
        return {"exists": False, "dir": target_dir or "", "files": {}}
    files = {}
    try:
        names = sorted(os.listdir(char_dir))
    except OSError:
        return {"exists": False, "dir": char_dir, "files": {}}
    for name in names:
        if not name.lower().endswith(".lua"):
            continue
        full = os.path.join(char_dir, name)
        if not os.path.isfile(full) or not _within(char_dir, full):
            continue
        try:
            size = os.path.getsize(full)
            if size > MAX_LUA_BYTES:
                continue
            raw_bytes = _read_bytes(full)
        except OSError:
            continue
        text = raw_bytes.decode("utf-8", errors="replace")
        is_gen = name.lower() == "general.lua"
        parsed = parse_hotbar_lua(text, is_general=is_gen)
        parsed["filename"] = name
        parsed["sha256"] = _sha256_bytes(raw_bytes)
        parsed["size"] = len(raw_bytes)
        remember_served_text(char_dir, name, parsed["sha256"], text)
        files[name] = parsed
    return {"exists": True, "dir": char_dir, "files": files}


def _atomic_write_bytes(path, data):
    parent = os.path.dirname(path)
    fd, tmp_path = tempfile.mkstemp(prefix=".ffxi-htb-", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def create_character_folder(hotbars_dir, character_name, main_job="WAR"):
    """Create data/<character>/ with empty General.lua and <main_job>.lua (LF, UTF-8 without BOM)."""
    if not CHAR_NAME_RE.match(str(character_name or "")):
        raise ValueError("invalid character name")
    job = str(main_job or "WAR").strip().upper()
    if job not in FFXI_JOB_SET:
        job = "WAR"
    data_dir = os.path.join(os.path.realpath(hotbars_dir), "data")
    if not os.path.isdir(data_dir):
        os.makedirs(data_dir, exist_ok=True)
    existing, target = resolve_character_dir(hotbars_dir, character_name)
    char_dir = existing or target
    os.makedirs(char_dir, exist_ok=True)
    if not _within(data_dir, char_dir):
        raise PermissionError("character folder escapes data directory")

    created = []
    gen_path = os.path.join(char_dir, "General.lua")
    if not os.path.exists(gen_path):
        gen_text = (
            f"-- {character_name} General.lua for XIVHotbar2\n"
            "xivhotbar_keybinds_general['Root'] = {\n"
            "}\n\n"
            "return xivhotbar_keybinds_general\n"
        )
        _atomic_write_bytes(gen_path, gen_text.encode("utf-8"))
        created.append("General.lua")

    job_fname = f"{job}.lua"
    job_path = os.path.join(char_dir, job_fname)
    if not os.path.exists(job_path):
        job_text = (
            f"-- {character_name} {job}.lua for XIVHotbar2\n"
            "xivhotbar_keybinds_job['Base'] = {\n"
            "}\n\n"
            "return xivhotbar_keybinds_job\n"
        )
        _atomic_write_bytes(job_path, job_text.encode("utf-8"))
        created.append(job_fname)

    return {"dir": os.path.realpath(char_dir), "created": created}


def create_job_file(hotbars_dir, character_name, job_code):
    """Create a new <JOB>.lua file in data/<character>/ (409 if already exists)."""
    job = str(job_code or "").strip().upper()
    if job not in FFXI_JOB_SET:
        raise ValueError("invalid job code")
    char_dir, _ = resolve_character_dir(hotbars_dir, character_name)
    if not char_dir:
        raise FileNotFoundError("character hotbar folder does not exist")
    fname = f"{job}.lua"
    for existing in os.listdir(char_dir):
        if existing.lower() == fname.lower():
            raise FileExistsError(f"{existing} already exists")
    full = os.path.join(char_dir, fname)
    if not _within(char_dir, full):
        raise PermissionError("path escapes character directory")
    text = (
        f"-- {character_name} {job}.lua for XIVHotbar2\n"
        "xivhotbar_keybinds_job['Base'] = {\n"
        "}\n\n"
        "return xivhotbar_keybinds_job\n"
    )
    raw = text.encode("utf-8")
    _atomic_write_bytes(full, raw)
    return {"filename": fname, "sha256": _sha256_bytes(raw)}


def _validate_hotbar_filename(char_dir, filename):
    if not isinstance(filename, str) or not LUA_FILENAME_RE.match(filename):
        raise ValueError("invalid filename")
    if "/" in filename or "\\" in filename or ".." in filename or "\x00" in filename:
        raise ValueError("invalid filename")
    stem = filename[:-4]
    if stem.upper() in RESERVED_NAMES:
        raise ValueError("reserved filename")
    full = os.path.join(char_dir, filename)
    if os.path.islink(full) or os.path.isdir(full):
        raise PermissionError("refusing to write non-regular file")
    if not _within(char_dir, full):
        raise PermissionError("path escapes character directory")
    is_allowed_name = (
        filename.lower() == "general.lua"
        or stem.upper() in FFXI_JOB_SET
        or os.path.isfile(full)
    )
    if not is_allowed_name:
        raise ValueError("filename must be General.lua, a job code <JOB>.lua, or an existing file")
    return full


# Recently served hotbar file texts, keyed by (character dir, filename, sha256), so an
# overwrite can rebuild the editor version from the exact base text the editor loaded.
_SERVED_TEXT_CACHE = collections.OrderedDict()
_SERVED_TEXT_CACHE_MAX = 64
_SERVED_TEXT_LOCK = threading.Lock()


class BaseTextUnavailable(Exception):
    """The base text an overwrite needs is no longer cached."""


def _served_key(char_dir, filename, sha):
    return (os.path.normcase(os.path.realpath(char_dir)), str(filename).lower(), str(sha))


def remember_served_text(char_dir, filename, sha, text):
    key = _served_key(char_dir, filename, sha)
    with _SERVED_TEXT_LOCK:
        _SERVED_TEXT_CACHE[key] = text
        _SERVED_TEXT_CACHE.move_to_end(key)
        while len(_SERVED_TEXT_CACHE) > _SERVED_TEXT_CACHE_MAX:
            _SERVED_TEXT_CACHE.popitem(last=False)


def served_text(char_dir, filename, sha):
    key = _served_key(char_dir, filename, sha)
    with _SERVED_TEXT_LOCK:
        if key not in _SERVED_TEXT_CACHE:
            return None
        _SERVED_TEXT_CACHE.move_to_end(key)
        return _SERVED_TEXT_CACHE[key]


def _overwrite_base_text(char_dir, filename, base_sha256):
    """Base text for an overwrite: None when the editor loaded no file (base sha empty)."""
    base_sha = str(base_sha256 or "")
    if not base_sha:
        return None
    text = served_text(char_dir, filename, base_sha)
    if text is None:
        raise BaseTextUnavailable(
            "The version of %s the editor loaded is no longer available on the server. "
            "Reload the Hotbars page and make the edit again." % filename
        )
    return text


def preview_hotbar_save(hotbars_dir, character_name, filename, new_sections, expected_sha256=None, base_sha256=None, overwrite=False):
    char_dir, _ = resolve_character_dir(hotbars_dir, character_name)
    if not char_dir:
        raise FileNotFoundError("character hotbar folder does not exist")
    full = _validate_hotbar_filename(char_dir, filename)
    is_gen = filename.lower() == "general.lua"
    if os.path.isfile(full):
        raw_bytes = _read_bytes(full)
        orig_text = raw_bytes.decode("utf-8", errors="replace")
        orig_sha = _sha256_bytes(raw_bytes)
    else:
        orig_text = None
        orig_sha = ""
    if expected_sha256 is not None and str(expected_sha256) != orig_sha:
        raise RuntimeError(f"conflict:{orig_sha}")
    if overwrite:
        # Overwrite: the editor version is rebuilt from the base text the editor loaded,
        # not from the changed disk file (draft origLine numbers refer to the base).
        new_text = build_edited_text(_overwrite_base_text(char_dir, filename, base_sha256), new_sections, is_general=is_gen)
    else:
        new_text = build_edited_text(orig_text, new_sections, is_general=is_gen)
    diff = compute_diff_preview(orig_text or "", new_text, filename)
    return {
        "filename": filename,
        "sha256": orig_sha,
        "newSha256": _sha256_bytes(new_text.encode("utf-8")),
        **diff,
    }


def save_hotbar_file(hotbars_dir, character_name, filename, expected_sha256, new_sections, base_sha256=None, overwrite=False):
    """Hash-check, dated backup, and atomic write of a hotbar Lua file."""
    char_dir, _ = resolve_character_dir(hotbars_dir, character_name)
    if not char_dir:
        raise FileNotFoundError("character hotbar folder does not exist")
    full = _validate_hotbar_filename(char_dir, filename)
    is_gen = filename.lower() == "general.lua"

    orig_text = None
    orig_bytes = b""
    current_sha = ""
    if os.path.isfile(full):
        orig_bytes = _read_bytes(full)
        current_sha = _sha256_bytes(orig_bytes)
        orig_text = orig_bytes.decode("utf-8", errors="replace")

    if str(expected_sha256 or "") != current_sha:
        raise RuntimeError(f"conflict:{current_sha}")

    if overwrite:
        new_text = build_edited_text(_overwrite_base_text(char_dir, filename, base_sha256), new_sections, is_general=is_gen)
    else:
        new_text = build_edited_text(orig_text, new_sections, is_general=is_gen)
    diff = compute_diff_preview(orig_text or "", new_text, filename)
    new_bytes = new_text.encode("utf-8")

    backup_rel = ""
    if os.path.isfile(full):
        backup_dir = os.path.join(char_dir, "_backups")
        os.makedirs(backup_dir, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        bak_name = f"{filename}.{stamp}.bak"
        bak_path = os.path.join(backup_dir, bak_name)
        n = 1
        while os.path.exists(bak_path):
            n += 1
            bak_name = f"{filename}.{stamp}-{n}.bak"
            bak_path = os.path.join(backup_dir, bak_name)
        _atomic_write_bytes(bak_path, orig_bytes)
        backup_rel = f"_backups/{bak_name}"

    _atomic_write_bytes(full, new_bytes)
    new_sha = _sha256_bytes(new_bytes)
    return {
        "ok": True,
        "filename": filename,
        "sha256": new_sha,
        "backup": backup_rel,
        **diff,
    }


# ---------------------------------------------------------------------------
# Icons: listing, safe serving, PNG validation & upload
# ---------------------------------------------------------------------------

def list_custom_icons(hotbars_dir):
    """Return sorted relative paths (without .png, forward slashes) under images/icons/custom."""
    custom_dir = os.path.join(hotbars_dir, "images", "icons", "custom")
    if not os.path.isdir(custom_dir):
        return []
    real_custom = os.path.realpath(custom_dir)
    icons = []
    for dp, dns, fns in os.walk(real_custom):
        dns.sort()
        for fn in sorted(fns):
            if not fn.lower().endswith(".png"):
                continue
            full = os.path.join(dp, fn)
            if not _within(real_custom, full):
                continue
            rel = os.path.relpath(full, real_custom).replace(os.sep, "/")
            icons.append(rel[:-4])
    icons.sort(key=str.lower)
    return icons


def list_custom_icon_folders(hotbars_dir):
    """Return sorted relative folder paths under images/icons/custom (forward slashes), including empty folders."""
    custom_dir = os.path.join(hotbars_dir, "images", "icons", "custom")
    if not os.path.isdir(custom_dir):
        return []
    real_custom = os.path.realpath(custom_dir)
    out = []
    for dp, dns, _fns in os.walk(real_custom):
        dns.sort()
        for dn in dns:
            full = os.path.join(dp, dn)
            if os.path.islink(full) or not _within(real_custom, full):
                continue
            out.append(os.path.relpath(full, real_custom).replace(os.sep, "/"))
    out.sort(key=str.lower)
    return out


def resolve_icon_path(hotbars_dir, rel_path):
    """Resolve a .png path strictly inside <hotbars_dir>/images/icons."""
    if not isinstance(rel_path, str) or not rel_path or "\x00" in rel_path or "\\" in rel_path:
        return None
    clean = rel_path.lstrip("/")
    if not clean.lower().endswith(".png"):
        return None
    segs = clean.split("/")
    if any(s in ("", ".", "..") for s in segs):
        return None
    icons_root = os.path.realpath(os.path.join(hotbars_dir, "images", "icons"))
    if not os.path.isdir(icons_root):
        return None
    cand = os.path.realpath(os.path.join(icons_root, *segs))
    if not _within(icons_root, cand) or cand == icons_root or not os.path.isfile(cand):
        return None
    return cand


def validate_png_bytes(data):
    """Strictly validate that bytes are a real, well-formed PNG image (IHDR + CRC + IEND)."""
    if not isinstance(data, (bytes, bytearray)) or len(data) < 33:
        raise ValueError("file is too small to be a PNG")
    if len(data) > MAX_ICON_BYTES:
        raise ValueError("PNG exceeds 512 KB limit")
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("invalid PNG signature")

    pos = 8
    n = len(data)
    seen_ihdr = False
    seen_iend = False
    width = height = 0

    while pos + 12 <= n:
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        chunk_end = pos + 8 + length + 4
        if chunk_end > n:
            raise ValueError("truncated PNG chunk")
        cdata = data[pos + 8:pos + 8 + length]
        crc_expected = struct.unpack(">I", data[pos + 8 + length:chunk_end])[0]
        crc_actual = zlib.crc32(ctype + cdata) & 0xFFFFFFFF
        if crc_actual != crc_expected:
            raise ValueError(f"corrupt PNG chunk CRC ({ctype!r})")

        if not seen_ihdr:
            if ctype != b"IHDR" or length != 13:
                raise ValueError("PNG must start with valid IHDR chunk")
            width, height, bit_depth, color_type, comp, flt, interlace = struct.unpack(">IIBBBBB", cdata)
            if width < 1 or height < 1 or width > 512 or height > 512:
                raise ValueError(f"PNG dimensions out of range ({width}x{height})")
            if bit_depth not in (1, 2, 4, 8, 16) or color_type not in (0, 2, 3, 4, 6):
                raise ValueError("invalid PNG color/depth")
            seen_ihdr = True
        if ctype == b"IEND":
            seen_iend = True
            break
        pos = chunk_end

    if not seen_ihdr or not seen_iend:
        raise ValueError("incomplete PNG (missing IHDR or IEND)")
    return width, height


def _validate_icon_category(category):
    """Validate a relative category folder under images/icons/custom. Returns '' for top-level."""
    if category is None:
        return ""
    if not isinstance(category, str):
        raise ValueError("invalid icon category")
    if "\x00" in category or "\\" in category or ":" in category:
        raise ValueError("invalid icon category")
    cat = category.strip().strip("/")
    if not cat:
        return ""
    segs = cat.split("/")
    if len(segs) > 4:
        raise ValueError("icon category is too deep")
    for seg in segs:
        if seg in ("", ".", "..") or seg.upper() in RESERVED_NAMES or not re.match(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,40}$", seg):
            raise ValueError("invalid icon category")
    return "/".join(segs)


def save_custom_icon(hotbars_dir, name, png_base64, category=None):
    """Validate name and PNG bytes, then save into images/icons/custom/[category/]<name>.png without overwriting."""
    if not isinstance(name, str):
        raise ValueError("missing icon name")
    cat = _validate_icon_category(category)
    clean = name.strip().replace("\\", "/")
    if clean.lower().endswith(".png"):
        clean = clean[:-4]
    clean = clean.strip("/")
    if cat and "/" not in clean:
        clean = cat + "/" + clean
    if not ICON_NAME_RE.match(clean):
        raise ValueError("icon name must use letters, digits, underscores, hyphens, or subfolders")
    segs = clean.split("/")
    if any(s in ("", ".", "..") or s.upper() in RESERVED_NAMES for s in segs):
        raise ValueError("invalid icon path segment")

    if not isinstance(png_base64, str) or not png_base64:
        raise ValueError("missing PNG data")
    b64 = png_base64.split(",", 1)[1] if png_base64.startswith("data:") and "," in png_base64 else png_base64
    try:
        raw = base64.b64decode(b64, validate=True)
    except Exception:
        raise ValueError("invalid base64 PNG data")

    width, height = validate_png_bytes(raw)

    custom_root = os.path.realpath(os.path.join(hotbars_dir, "images", "icons", "custom"))
    os.makedirs(custom_root, exist_ok=True)
    dest = os.path.join(custom_root, *segs[:-1], segs[-1] + ".png")
    parent = os.path.dirname(dest)
    os.makedirs(parent, exist_ok=True)
    real_parent = os.path.realpath(parent)
    if not _within(custom_root, real_parent):
        raise PermissionError("icon path escapes custom icons directory")
    dest_real = os.path.join(real_parent, segs[-1] + ".png")
    try:
        existing_lower = {f.lower() for f in os.listdir(real_parent)}
    except OSError:
        existing_lower = set()
    if (segs[-1] + ".png").lower() in existing_lower or os.path.exists(dest_real):
        raise FileExistsError(f"icon '{clean}' already exists")

    _atomic_write_bytes(dest_real, raw)
    return {"name": clean, "width": width, "height": height, "size": len(raw)}


# ---------------------------------------------------------------------------
# All scripts listing (every .txt in scriptsDir, not just trust scripts)
# ---------------------------------------------------------------------------

def list_all_scripts(scripts_dir):
    raw_dir = str(scripts_dir or "").strip()
    if not raw_dir or "\x00" in raw_dir or not os.path.isdir(raw_dir):
        return {"scripts_dir": raw_dir, "exists": False, "files": []}
    real_dir = os.path.realpath(raw_dir)
    out = []
    try:
        for name in sorted(os.listdir(real_dir), key=str.lower):
            if not name.lower().endswith(".txt"):
                continue
            full = os.path.join(real_dir, name)
            if os.path.isfile(full) and os.path.dirname(os.path.realpath(full)) == real_dir:
                out.append(name)
    except OSError:
        pass
    return {"scripts_dir": real_dir, "exists": True, "files": out}


# ---------------------------------------------------------------------------
# Live sync fingerprint
# ---------------------------------------------------------------------------

def compute_sync_state(hotbars_dir, character_name):
    """Fast fingerprint of hotbar lua files, settings.xml, and custom icons for live sync."""
    h = hashlib.sha256()
    file_hashes = {}

    xml_path = os.path.join(hotbars_dir, "data", "settings.xml")
    settings_sig = ""
    if os.path.isfile(xml_path):
        try:
            st = os.stat(xml_path)
            settings_sig = f"{st.st_mtime_ns}:{st.st_size}"
        except OSError:
            pass
    h.update(f"settings:{settings_sig}\n".encode("utf-8"))

    char_dir, _ = resolve_character_dir(hotbars_dir, character_name)
    if char_dir and os.path.isdir(char_dir):
        try:
            for name in sorted(os.listdir(char_dir)):
                if not name.lower().endswith(".lua"):
                    continue
                full = os.path.join(char_dir, name)
                if not os.path.isfile(full) or not _within(char_dir, full):
                    continue
                try:
                    raw = _read_bytes(full)
                    sha = _sha256_bytes(raw)
                    file_hashes[name] = sha
                    h.update(f"lua:{name}:{sha}\n".encode("utf-8"))
                except OSError:
                    pass
        except OSError:
            pass

    custom_dir = os.path.join(hotbars_dir, "images", "icons", "custom")
    icon_count = 0
    ih = hashlib.sha256()
    if os.path.isdir(custom_dir):
        for dp, dns, fns in os.walk(custom_dir):
            dns.sort()
            for fn in sorted(fns):
                if not fn.lower().endswith(".png"):
                    continue
                full = os.path.join(dp, fn)
                try:
                    st = os.stat(full)
                    icon_count += 1
                    rel = os.path.relpath(full, custom_dir)
                    sig_line = f"icon:{rel}:{st.st_mtime_ns}:{st.st_size}\n".encode("utf-8")
                    h.update(sig_line)
                    ih.update(sig_line)
                except OSError:
                    pass

    return {
        "fingerprint": h.hexdigest()[:24],
        "files": file_hashes,
        "settingsSig": settings_sig,
        "iconsSig": ih.hexdigest()[:16],
        "customIconCount": icon_count,
    }
