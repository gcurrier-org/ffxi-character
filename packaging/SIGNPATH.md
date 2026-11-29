# SignPath Foundation (free OSS code signing): findings and what the maintainer must do

Researched 29 Nov 2026 from the official pages:
- Terms and conditions: https://signpath.org/terms (also https://signpath.org/terms.html)
- Application form: https://signpath.org/apply.html (an embedded HubSpot form; the fields could not be read without a browser)
- Overview: https://signpath.org/
- GitHub integration: https://docs.signpath.io/trusted-build-systems/github
- Artifact configuration syntax: https://docs.signpath.io/artifact-configuration/syntax
- Action: https://github.com/SignPath/github-action-submit-signing-request (pinned to v3.2, commit a2c5b60d9c75f073142b653c354b632eedce097b)

## Requirements (from https://signpath.org/terms)

Project eligibility:
- No malware or potentially unwanted programs.
- OSI-approved license, without commercial dual-licensing, **for all components**. This project is GPL-3.0-only, which the OSI lists as an
  approved licence (https://opensource.org/license/gpl-3-0), and there is no dual licensing. Reference data credits LandSandBoat (GPL-3.0),
  Windower Resources (BSD-3-Clause), and community pages such as FFXIclopedia and BG-Wiki where those pages were used (`docs/LICENSING.md`).
  That material ships with the project; it is not stripped out for the application. Bundled third-party components: MIT, BSD-3-Clause,
  PSF-2.0, Apache-2.0 and PyInstaller's GPL-2.0-or-later with bootloader exception are OSI-approved and GPL-3.0-compatible.
- No proprietary components. System libraries are allowed (the terms point to GPLv3 section 1 for the definition; the Microsoft Visual C++
  runtime redistributed with CPython is the one item to confirm against it [TO CONFIRM]).
- Actively maintained.
- **Already released in the form to be signed.** So publish at least one unsigned release on GitHub first.
- Functionality described on the download page (the README or Releases page).
- For executables, SignPath requires "a certain verifiable reputation" of the project. A brand-new repository may
  be declined.

With the SignPath Foundation certificate (the certificate is issued to SignPath Foundation, which becomes the publisher):
- Sign only your own project and binaries built from your own source. Upstream binaries (for example Python DLLs)
  may be included unsigned but must not be signed with the project's certificate. Our artifact configuration signs
  only `ffxi-character-info.exe`.
- No hacking tools (scanning or exploiting vulnerabilities, or circumventing security measures).
- Respect privacy. Announce system changes. Provide uninstall instructions (the wiki Updating page has them).
- Every team member uses MFA on GitHub and SignPath.
- Define roles: Authors (committers), Reviewers (review outside changes), Approvers (approve every signing request).
- The project home page must have a section or link titled **"Code signing policy"**, stating "Free code signing
  provided by SignPath.io, certificate by SignPath Foundation", the team roles and members, and a privacy statement.
  Draft: docs/CODE_SIGNING.md.
- Signed binaries must have product name and product version metadata set, the same across the build, and
  enforced with file metadata restrictions. Done: packaging/make_version_info.py writes the version resource, and
  signpath-artifact-configuration.xml restricts product-name and product-version.
- Builds must be verifiably from source, on GitHub-hosted runners (the workflow uses windows-latest), and **every
  release needs manual approval** in SignPath.

## How the workflow uses it

`.github/workflows/release.yml` signs only on `v*` tag builds, and only when the secret `SIGNPATH_API_TOKEN` and the
variable `SIGNPATH_ORGANIZATION_ID` exist. Until then those steps are skipped and the draft release says "UNSIGNED".
With signing set up, the run waits (up to 60 minutes) for the approver to approve the request in SignPath, then
checks `Get-AuthenticodeSignature` is Valid before it builds the zip.

## What the maintainer must do

1. Publish the repository on GitHub with LICENSE (GPL-3.0-only), README (what it does), docs/CODE_SIGNING.md, and at least one
   **unsigned** release built by the workflow.
2. Turn on MFA for every GitHub account with write access.
3. Fill in the team roles in docs/CODE_SIGNING.md, and link "Code signing policy" from README and the release notes.
4. Apply at https://signpath.org/apply.html with the repository URL, the license, the Releases URL and a project
   description. Wait for the decision. SignPath decides on its own, with no appeal.
5. If accepted: create the SignPath account with MFA, and install the SignPath GitHub App on the repository. In
   SignPath, set up the project with the predefined trusted build system "GitHub.com" linked to the project, the
   artifact configuration (paste packaging/signpath-artifact-configuration.xml), and a release signing policy with
   an approver.
6. In GitHub → Settings → Secrets and variables → Actions, add:
   - secret `SIGNPATH_API_TOKEN` (a SignPath API token for a user with submitter rights; never commit or print it)
   - variables `SIGNPATH_ORGANIZATION_ID`, `SIGNPATH_PROJECT_SLUG`, `SIGNPATH_SIGNING_POLICY_SLUG`
7. Tag the next release. Approve the signing request in SignPath when the run asks for it.
