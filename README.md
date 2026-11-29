# FFXI Character Site

A local-only website plus a Windower 4 addon that let you browse your Final Fantasy XI characters' stats,
inventories, trusts, missions, travel registrations and your own notes in a browser. The addon writes JSON files.
The site reads them and runs on `127.0.0.1` only.

Fan-made tool. Not affiliated with, endorsed or sponsored by the owner of Final Fantasy XI.

- **Download:** the Windows x64 zip is on the [Releases](https://github.com/gcurrier-org/ffxi-character/releases) page. No Python needed.
- **Install and use:** [docs/site/README.md](docs/site/README.md), [docs/site/DEPLOY.md](docs/site/DEPLOY.md),
  [docs/site/USAGE.md](docs/site/USAGE.md)
- **Addon:** [docs/addon/README.md](docs/addon/README.md)
- **Code signing policy:** [docs/CODE_SIGNING.md](docs/CODE_SIGNING.md). Signing is pending acceptance by SignPath Foundation; current releases are unsigned.
- **Licensing:** [docs/LICENSING.md](docs/LICENSING.md)

## Repository layout

```
site/            the web app: server/server.py (Starlette + uvicorn), web/ (pages), tools/ (developer scripts, not in the release zip), start-site.bat
characterinfo/   the CharacterInfo Windower 4 addon (Lua). The release zip places a copy at addon/characterinfo/
packaging/       PyInstaller spec, hash-pinned requirements, license collector, release assembler, checksums
.github/         release workflow (Windows x64 build, optional SignPath signing, draft GitHub Release)
docs/            user documentation
```

## Building

The release exe is built by `.github/workflows/release.yml` on GitHub-hosted `windows-latest` runners.
A local developer build is described in [packaging/BUILD.md](packaging/BUILD.md). That is not how releases are published.

## License

GNU General Public License, version 3 only (`GPL-3.0-only`), see [LICENSE](LICENSE). Copyright (c) 2026 FFXI Character Site contributors.

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License version 3 as
published by the Free Software Foundation. It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the
implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for more details.

Quest and mission names in `characterinfo/ci_names.lua` are derived from
[LandSandBoat](https://github.com/LandSandBoat/server) (GPL-3.0). Windower Resources data in `site/web/ref` is
BSD-3-Clause. See [docs/LICENSING.md](docs/LICENSING.md), [NOTICE](NOTICE) and [licenses/](licenses/).
