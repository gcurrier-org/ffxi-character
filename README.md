# FFXI Character Info

A local-only website plus a Windower 4 addon that let you browse your Final Fantasy XI characters' stats,
inventories, trusts, missions, travel registrations and your own notes in a browser. The addon writes JSON files.
The site reads them and runs on `127.0.0.1` only.

Fan-made tool. Not affiliated with, endorsed or sponsored by the owner of Final Fantasy XI.

**Download:** the Windows x64 zip is on the [Releases](https://github.com/gcurrier-org/ffxi-character/releases) page. No Python is needed.

**Guides:** [Installation](https://github.com/gcurrier-org/ffxi-character/wiki/Installation), [Addon](https://github.com/gcurrier-org/ffxi-character/wiki/Addon-Installation), and [Usage](https://github.com/gcurrier-org/ffxi-character/wiki/Site-Usage). Full docs are on the [wiki](https://github.com/gcurrier-org/ffxi-character/wiki).

Current versions: site **0.7.8**, CharacterInfo addon **0.2.3**.

Install the addon once, play, then start the site. The addon writes `characters.json` and a `<Name>-data\` folder into `FFXI-Character` (by default a folder beside Windower4); the site reads them.

**After an addon update:** the Character page shows the new addon version only once the addon has been reloaded in game
(`//lua reload characterinfo`) and a new capture has run (`//ci update`, or the next login or zone change). Until then it
shows the version recorded by the last capture.

**Trust notes** cover every trust in the game (all Trust spells in Windower's res), not only the ones a character has
learned. Notes for trusts in the Trust Guide are checked against FFXIclopedia and BG-Wiki; notes for the other trusts are
compiled only from those pages' own lines. Each card links its sources. Anything no source states (a role, for example)
is shown as unconfirmed with the reason, and lines a wiki marks unverified keep that mark.

GNU General Public License, version 3 only (`GPL-3.0-only`), see [LICENSE](LICENSE). Copyright (c) 2026 FFXI Character Info contributors.

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License version 3 as
published by the Free Software Foundation. It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the
implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for more details.

**Code signing policy:** [docs/CODE_SIGNING.md](docs/CODE_SIGNING.md).
