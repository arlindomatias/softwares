# Runtime and ownership

[Plan](../PLANNING.md) · A Rust Cargo workspace grows with capabilities. Start with core, engine, documents and GUI. Extract other crates when their first consumer arrives. Prefix names below with nativefy-.

| Boundary | Owns | Must stay independent of |
|---|---|---|
| core | Document IDs, revisions, range conversion, findings, edits, policies | GUI, file formats, network |
| engine | Harper adapter, incremental scheduling, merge and ranking | Window state |
| dictionaries / rules | Pack indexes, user terms, offline rules and explanations | Provider keys |
| scientific / statistics | Profile checks, protected spans, counts and report model | Network |
| documents | Read-only extraction, source maps, safe save, export and TeX project graph | Iced widgets |
| settings | TOML, SQLite migrations, secret references and preferences | Manuscript text |
| platform / tray | Per-user IPC, shortcut, credentials, selection, capabilities and lifetime | Language analysis |
| ai | Provider adapters, price estimates, reservations, diff proposals | Direct document writes |
| gui / cli | Iced views and future terminal commands over the same application services | Engine internals |

## One edit through the system

1. The GUI commits an edit to the active buffer. Increment its revision. Record the edit in the undo group. Mark changed blocks and dependent neighbors dirty. Quick Review has its own ID, revision and history.
2. A cancellable timer coalesces changes for 400 ms by default. Send an immutable snapshot, dirty block IDs, dialect, profile and configuration generation to a bounded worker queue. Never queue every keystroke.
3. Project prose from the source while retaining reversible offsets. Run enabled local analyzers. Return findings tagged with document ID, revision and generation. Publish only current results. Preserve unaffected findings by rebasing their ranges or scheduling a clean rescan.
4. On acceptance, recheck identity, source slice, boundaries and protection policy. Apply one undoable transaction. Reject stale edits. Reconcile document-wide rules asynchronously.
5. Changing profile, dialect, pack version or rules invalidates dependent caches. A full pass on the same snapshot is the reference for incremental results.

**Coordinate contract.** Use half-open UTF-8 byte ranges internally, anchored to a block and revision. Index scalar-to-byte offsets per changed block. Convert UTF-16 positions at platform boundaries. Map display graphemes through layout. Never split a grapheme or infer a formatted source offset from visible text length. Exclude synthetic separators from edits.

## Lifetime

One logical GUI instance per user. A lightweight resident may launch a separate on-demand editor process if profiling justifies it. Keep a single owner for documents, shortcut and budget writes. Use a user-scoped session bus name or access-controlled local IPC. Validate command kinds, path lengths and caller identity. Forward open requests and activation signals without text in process arguments. Serialize simultaneous requests.

Default to lazy loading. Drop inactive analyzers, indexes and disposable rendering resources after a configurable idle interval. Offer immediate release and keep-warm options. Never evict dirty buffers. Pause workers on idle. Wake on events only. Select worker count using measured scaling and user limit. Power saving reduces concurrency and defers nonessential metrics.

## Persistence

| Location | Contents |
|---|---|
| XDG config or Windows per-user configuration | Versioned TOML preferences, mode, shortcuts, optional last path |
| XDG data or local app data | SQLite user words, replacements, disabled rules, installed pack metadata and usage ledger. Versioned resource files alongside it |
| XDG cache or Windows local cache | Rebuildable indexes without manuscript content |
| Secret Service or Windows Credential Manager | Provider keys only |
| Process memory | Quick buffers, undo, transient source handles, analysis cache |

Use atomic settings replacement and transactional, versioned database migrations. On incompatible schema, retain prior data and open in safe read-only mode with recovery instructions. Never reset user dictionaries automatically.

`crates/nativefy-settings` implements preferences and personal terms. The files are `settings.toml` and `user.db`. Both are readable by the user only.

- Personal terms compare byte for byte. `pH`, `PH` and `ph` are three terms. There is no case folding or Unicode normalization. Surrounding spaces are trimmed. Matching at sentence start is left to NAT-008.
- A damaged, newer or unreadable store is never rewritten. It refuses changes and returns recovery steps. Preferences then show the defaults. Terms are listed on a best effort basis.
- A failed migration rolls back in one transaction. Released migrations are never edited.
- The last saved path is stored only after opt-in. Opting out erases it. A missing file is reported once.
