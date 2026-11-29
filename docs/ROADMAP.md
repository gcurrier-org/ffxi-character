# Roadmap

## Planned

### Bundle read-only site pages and reference data into the exe

Not started. The pages, scripts and the read-only files under `web/ref` could be frozen into
`ffxi-character-site.exe` so they cannot be edited on disk. This needs a server change: serve those
files from the bundle, but keep these loose so users can still adjust them:

- `server/config.default.json` and the user's `server/config.json`
- `web/ref/lineups/weights.json` (the Scoring page writes this)
- `logs/`
- `addon/characterinfo/` (including `data/settings.xml`)
- `examples/`

Do not bundle the adjustable files. Until this is done, the release zip still ships `web/` next to the exe.
