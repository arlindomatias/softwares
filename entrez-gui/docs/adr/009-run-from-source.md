# ADR-009: The app runs from source, without installers

Status: Accepted on 2026-12-20 by the owner.

## Context

The specification planned AppImage, Debian, DMG, NSIS, and portable artifacts built with `electron-builder`. The configuration existed, but no release was ever published. Installers need signing identities, a build per platform, and tests of each artifact. The packaging tools also carried all 13 remaining `npm audit` findings, with no compatible fixes. Users of this app install Entrez Direct from the command line already.

## Decision

- The app is distributed as source. `npm ci` installs it, and `npm start` builds and opens it.
- `electron-builder`, its configuration, the `resources/` folder (entitlements, notarization hook, an unused HTML copy), and the `package` script are removed.
- Acceptance criteria PLAT-01, PLAT-02, and PLAT-03 are withdrawn. Their IDs are not reused.

## Consequences

- Users need Node.js and Git, and update with `git pull` and `npm ci`.
- `npm audit` reports no findings, also for development dependencies (2026-12-20).
- "Packaged build" in older documents means the production build in `out/`, which still loads `app://entrez-gui/` under the strict CSP.
- Installers can return later through a new ADR that replaces this one.
