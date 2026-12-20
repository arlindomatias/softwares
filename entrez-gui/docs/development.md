# entrez-gui — Development Guide

## Setup

### Prerequisites

- Node.js 22.12 or later (CI uses Node.js 24)
- pnpm or npm
- Git

### Installing

```bash
# Clone the repository
git clone <repository-url>
cd entrez-gui

# Install dependencies
npm install

# Or using pnpm
pnpm install
```

### Development Mode

```bash
# Start the app in development mode with hot reload
npm run dev
```

This uses `electron-vite` to start the Electron app with Vite HMR for the renderer process.

### Building

```bash
# Build the Electron app
npm run build
```

This produces:
- `out/main/index.js` — Main process bundle
- `out/preload/index.js` — Preload script bundle
- `out/renderer/index.html` — Renderer bundle

### Type Checking

```bash
npm run typecheck
```

Checks TypeScript configurations for both node and web targets. Exit 0 on success.

### Linting

```bash
npm run lint
```

Runs ESLint. Exit 0 on success (1 pre-existing Node MODULE_TYPELESS warning).

### Testing

```bash
# Run all tests (vitest, no network required)
npm test
```

Runs the vitest unit tests offline, with no network access.

```bash
# Integration tests
npm run test:integration
```

Runs the handlers against a fake `ProcessRunner`. `tests/integration/process-tree.test.ts` is the exception: it uses the real runner with fake tools that do not `exec` (POSIX only).

```bash
# E2E tests
npm run test:e2e
```

Runs the Playwright tests against the built app (`npm run build` first) and the fake Entrez Direct tools. A display is required; on a headless machine use `xvfb-run -a npm run test:e2e`.

The process-tree tests (`tests/unit/core/realRunnerKillTree.test.ts`, `tests/integration/process-tree.test.ts`, `tests/e2e/process-tree.spec.ts`) start real shell scripts with `sleep` children, record their PIDs in a temp file, and check that the PIDs are gone after Cancel, timeout, output limit, window close, quit, and SIGINT. They are skipped on Windows, wait on conditions, and kill only the PIDs they recorded.

The GitHub Actions workflow `.github/workflows/entrez-gui.yml`, at the root of the `projects` repository, runs all of these checks on Linux.

```bash
# Specific test suites
npx vitest run tests/unit/core/<filename>.test.ts
```

## Project Structure

```
entrez-gui/
├── docs/              # Documentation
├── src/
│   ├── core/          # Core backend modules
│   │   ├── commands/  # Command builders (nquire, esearch, esummary, efetch, elink, epost, xtract)
│   │   ├── discovery/ # Binary discovery and resolution
│   │   ├── export/    # Export format handlers
│   │   ├── freeCommand/ # Free Command parser and validator
│   │   ├── history/   # History management (epost, WebEnv)
│   │   ├── ipc/       # IPC message types and validation
│   │   ├── parser/    # XML/HTML parsers (search result parsing in searchResults.ts)
│   │   └── runner/    # ProcessRunner and pipeline orchestration
│   ├── main/          # Electron main process
│   │   ├── adapters/  # EDirect adapters (Windows, macOS, Linux)
│   │   ├── handlers.ts # registerHandlers entry: builds the context, registers each group
│   │   ├── handlers/  # IPC handlers, one file per group
│   │   │   ├── context.ts      # HandlerDeps, per-registration context (in-flight map, runner, redaction, cache)
│   │   │   ├── execution.ts    # Binary resolution, running a plan, failure and upstream-error mapping
│   │   │   ├── search.ts       # Search (nquire, esummary, history session)
│   │   │   ├── records.ts      # Summary, Fetch, Links, Epost
│   │   │   ├── freeCommand.ts  # Free Command preview and run, command cancel
│   │   │   ├── history.ts      # History channels
│   │   │   └── system.ts       # App status, settings, secrets, diagnostics, parser, export
│   │   ├── ipc.ts     # IPC communication setup
│   │   ├── routes.ts  # Route definitions
│   │   └── window.ts  # BrowserWindow configuration
│   ├── preload/       # Preload script (typed bridge)
│   │   └── index.ts   # Preload API definition
│   ├── shared/        # Shared types and utilities
│   │   ├── api.ts     # API client types
│   │   ├── errors.ts  # Error types
│   │   ├── ipc.ts     # IPC payload schemas (Zod)
│   │   ├── limits.ts  # Validation limits
│   │   ├── parser.ts  # Parser utilities
│   │   ├── domain.ts  # Domain types
│   │   ├── persistence.ts # Persistence layer
│   │   └── index.ts   # Barrel exports
│   └── renderer/      # React frontend
│       ├── components/ # UI components
│       ├── hooks/      # Custom React hooks
│       ├── lib/        # Utility functions
│       ├── stores/     # Zustand stores
│       ├── views/      # Page-level components
│       ├── App.tsx     # Root component
│       ├── index.html  # HTML entry point
│       └── main.tsx    # JS entry point
├── tests/             # Test suites
│   ├── unit/          # Unit tests (vitest, no network)
│   ├── integration/   # Integration tests (fake ProcessRunner)
│   └── e2e/           # End-to-end (playwright)
├── scripts/           # Build and CI scripts
├── electron-builder.yml  # Packaging configuration
└── package.json       # Project metadata and scripts
```

## Adding New Features

### Core Backend

1. Add command builder in `src/core/commands/builders.ts`
2. Add parser in `src/core/parser.ts` if XML/HTML parsing is needed
3. Add the handler in the matching file under `src/main/handlers/` (or a new group file registered from `src/main/handlers.ts`) with `setHandler(routes, channel, handler)`. The channel and its schema come from `src/main/routes.ts`. Run command plans with `runChecked` from `execution.ts`, which also redacts the output and maps failures. Keep state in the context (`createHandlerContext`), never at module level: tests register handlers many times in one process.
4. Add preload API in `src/preload/index.ts` if renderer access is needed
5. Add renderer components in `src/renderer/components/`

### IPC Design

All IPC messages go through Zod schemas validation in `src/shared/ipc/`. The flow is:

1. Renderer sends message with payload
2. Main process validates schema
3. Main process dispatches to core handler
4. Handler returns result or error
5. Response sent back to renderer with normalized format

### Testing Guidelines

- All tests must run offline (no network access)
- Use fixtures under `tests/fixtures/` for mock data
- Integration tests use fake `ProcessRunner`
- E2E tests use `tests/fixtures/qa/offline-binaries/`
- Never use `ENTREZ_LIVE_TEST` in CI

## Available Scripts

| Script | Description |
|---|---|
| `npm run dev` | Start app in development mode |
| `npm run build` | Build Electron app |
| `npm run typecheck` | Type-check TypeScript configs |
| `npm run lint` | Lint with ESLint |
| `npm test` | Run vitest unit tests |
| `npm run test:integration` | Run vitest integration tests |
| `npm run test:e2e` | Run Playwright E2E tests |
| `npm run package` | Package the app for the current platform |

## Packaging

### Linux

```bash
npm run build && npx electron-builder --linux dir --config electron-builder.yml
```

Produces AppImage and Debian packages. Set `electronDist` to local Electron if download is blocked.

### macOS

```bash
npm run build && npx electron-builder --mac app --config electron-builder.yml
```

Produces DMG and ZIP archives. Notarization requires `NOTARIZE=1` with `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD`, `APPLE_TEAM_ID`.

### Windows

```bash
npm run build && npx electron-builder --win nsis --config electron-builder.yml
```

Produces NSIS installer and portable ZIP. Code signing requires `CSC_LINK` / `CSC_KEY_PASSWORD` env vars.

See `electron-builder.yml` for detailed platform configuration.