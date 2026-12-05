# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""datnames: read FFXI mission and quest log titles from the player's own retail DAT files.

Modeled on Windower ResourceExtractor (https://github.com/Windower/ResourceExtractor):
  - file id -> path:   Program.GetPath (FTABLE) + POLUtils FFXI.GetFilePath (VTABLE / ROMn)
  - d_msg tables:      DMsgParser.Parse
  - Lua output shape:  Serializers/LuaFile.Write + LuaEntry
"""
__version__ = "0.1.0"
