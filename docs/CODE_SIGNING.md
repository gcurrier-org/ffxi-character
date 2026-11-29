# Code signing policy

**Status: releases are currently UNSIGNED.** The release workflow is ready for signing, but the project has not yet
been accepted by SignPath Foundation. When it is, this page will say:

> Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by
> [SignPath Foundation](https://signpath.org/).

The project is licensed GPL-3.0-only (an OSI-approved licence, no dual licensing); see `LICENSE` and `docs/LICENSING.md`.

Only `ffxi-character-site.exe` is signed. It is built from this repository by the GitHub Actions workflow
`.github/workflows/release.yml` on GitHub-hosted runners. Third-party files in `_internal\` (for example the
Python runtime DLLs) are shipped as their publishers provide them.

## Team roles

- Committers and reviewers: **[TO FILL: GitHub user(s) or team link]**
- Approvers (approve each signing request): **[TO FILL: GitHub user(s) or team link]**

All team members use multi-factor authentication for GitHub and SignPath.

## Privacy

This program will not transfer any information to other networked systems unless specifically requested by the
user or the person installing or operating it. The site listens on 127.0.0.1 only and makes no internet requests.
The CharacterInfo addon writes local files only.
