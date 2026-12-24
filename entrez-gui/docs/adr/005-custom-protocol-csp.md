# ADR-005: Custom application protocol and strict production CSP

Status: Accepted in Stage 0.

## Context

Electron's `file://` origin has broad local-file privileges. Renderer content is local React output, but it displays text derived from remote NCBI responses. The security baseline requires context isolation, sandboxing, and no Node integration; Electron also recommends a restrictive CSP and origin validation for IPC senders.

## Decision

Packaged builds load the renderer from `app://entrez-gui/`, mapped only to the bundled renderer directory. Development may use `http://localhost:<port>`. Production CSP is `default-src 'none'` with `'self'` only for scripts, styles, fonts, images, and same-origin connections, plus `data:` images; no inline script/style, `eval`, remote origins, or workers. IPC handlers accept only the main frame of the owned window with an allowlisted origin. Navigation and new-window creation are denied.

## Consequences

- UI styling must use CSS classes rather than inline styles; no remote assets are loaded.
- Dev-server exceptions are isolated from packaged output and verified in tests.
- Sender validation has a stable origin to compare against in both dev and production.
- Any future feature requiring remote content needs a new ADR and a separate, explicitly sandboxed surface.

## Verification

Criteria SEC-01 through SEC-05, SEC-10, SEC-12, and SEC-13 in `docs/acceptance.md`.
