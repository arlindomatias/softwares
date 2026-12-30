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

## Revision and edit contract

Implemented in `crates/nativefy-core` for NAT-006.

- `Document` owns the buffer, its ID, revision, configuration generation and history. The buffer is one `String`.
- `Snapshot` shares the text of one revision. A clone copies no text.
- Ranges are half-open UTF-8 bytes. `OffsetIndex` converts scalar positions for one text or block. UTF-16 is left to platform tasks.
- `Proposal` is a suggested edit. Applying rechecks document, revision, generation, boundaries, expected text and protection.
- Proposals must fall on grapheme boundaries. CRLF is one cluster. User edits need scalar boundaries only, since Backspace removes single scalars.
- `apply_all` is all or nothing and one undo step. Ranges that overlap or share a start are refused.
- `Protection` lists byte ranges of one revision. Proposals may not change those bytes. A replacement may share an edge. An insertion at an edge or inside is refused. User edits ignore protection.
- Each accepted edit, undo and redo makes a new revision. An edit without effect makes none.
- One call is one undo step. A new edit drops the redo history. History is unbounded.
- `type_text` joins adjacent typed insertions into one step. Typed whitespace ends it. So do any other edit, undo, redo and `break_undo_group`.
- `Transaction::rebase` moves a finding by one revision. A change that overlaps or touches its range invalidates it. Callers still get graphemes and protection rechecked on apply.
- `Finding` is the shared alert type. NAT-008 fills it.

Buffer cost, release build, Ryzen 5 3400G, 50,040 words and 285,784 bytes, median of 101 runs:

| Operation | Time |
|---|---:|
| One keystroke with a live snapshot | 43 µs |
| `replace_text`, including the copy of its input | 139 µs |
| Build an offset index | 228 µs |
| 10,000 offset lookups | 355 µs |
| Batch of 5,560 edits, one run | 1.6 ms |
| Undo of that batch, one run | 0.7 ms |

This is far below the 181 ms layout cost in [EDITOR_LAYOUT.md](EDITOR_LAYOUT.md). No rope is needed. Rerun with `cargo test --release -p nativefy-core --test timing -- --ignored --nocapture`.

### Keeping the Iced editor in step

Used by NAT-009. NAT-011 builds on it. `text_editor::Content` holds its own copy of the text. The core `Document` is authoritative for history. Checked against `iced_widget` 0.14.2, `iced_graphics` 0.14.0 and `cosmic-text` 0.15.0.

- After an action where `Action::is_edit` is true, call `document.replace_text(&content.text())`. It records the changed span.
- `Edit::Enter` always inserts LF. In CRLF text, Enter after `ab` gave `ab\n\r\n`. Replace it with `Edit::Paste` of the document's line ending. Paste keeps the endings it is given.
- Pasted text is converted to the most frequent ending of the document.
- Backspace can remove one scalar of a cluster.
- After undo or redo, the GUI selects the changed range and pastes or deletes it. It checks the result and rebuilds with `Content::with_text` if it differs. Rebuilding reshapes the whole text. A batch of several changes always rebuilds.
- A column is a byte index within its line. Take line lengths from `Content::lines`. After edits they can differ from a fresh parse of the same text. A wrong column panics cosmic-text.
- `move_to` keeps a selection when given none. Perform a motion first.
- The BOM is kept outside the buffer, so it cannot be deleted.
- Typed characters go to `type_text`. Other edits go to `replace_text`. The GUI breaks the group after a one second pause, a caret move and each save.
- cosmic-text 0.15 panics on a line with a paragraph separator and right-to-left text. Such separators are refused.
- With mixed CR and LF, a new ending can join the next one into CRLF. The bytes are what the editor holds, but a reload shows one line less.

## Documents and source projection

`crates/nativefy-documents` owns file access for TXT and Markdown. It also extracts text for [Quick Import](DOCUMENT_HANDLING.md#quick-import-as-implemented) and edits [Word files](DOCUMENT_HANDLING.md#word-files-as-implemented). It has no GUI dependency. See [the save rules](DOCUMENT_HANDLING.md#txt-and-markdown-as-implemented).

`project` splits a source into prose ranges and protected ranges. Both are UTF-8 bytes and cover the text exactly. `Projection::protection` gives the core `Protection`. Plain text is one prose range.

For Markdown it uses pulldown-cmark offsets. Prose is the text the parser reports unchanged. Everything else is protected:

- Markup, fences, indented code, code spans, math and front matter.
- Link destinations, titles, definitions, autolinks, and text that is also a label.
- HTML, and the content of `code`, `pre`, `kbd`, `samp`, `var`, `script` and `style` elements.
- Entities, escapes, line breaks and words that look like addresses.

pulldown-cmark misreads a lone CR. The projection parses a copy with LF in its place. Offsets are the same.

Protection cannot stop a replacement that itself adds markup. Call `keeps_structure` on the result before applying a Markdown proposal. NAT-011 must do this.

### Offline analyzer

Implemented in `crates/nativefy-engine` for NAT-008.

- `Analyzer` takes a `Snapshot` and sorted prose ranges. One call covers one block or the whole text.
- Text between the ranges of a call is hidden from Harper. A sentence must not cross calls.
- It is not `Send`. The worker thread owns it.
- It loads on the first text. `release` drops what Harper allows to be dropped. See [the analyzer process](#analyzer-process).
- On a dialect change call `set_dialect` and `Document::advance_generation`.
- `capabilities` lists what the interface may advertise.

## Incremental analysis

Implemented for NAT-010 in `crates/nativefy-engine/src/schedule.rs`.

**Threads.** The window submits a `Request` after each update that changed the text. It holds a `Snapshot`, a projection function, the caret offset and a `Config`. The `Scheduler` keeps only the newest request. One worker thread owns the `Analyzer`. Projection, analysis and merge run there. The engine does not depend on the documents crate. The window passes the projection function.

**Timing.** A new revision waits for 400 ms without another submission. A new document does not wait. The worker sleeps on a condition variable. It has no timer while idle.

**Blocks.** The text is cut at blank lines, with any line ending. No context crosses a block. A block's prose is the projection clipped to it. Findings depend only on the text from the first to the last prose byte, the ranges within it and the configuration. The cache is keyed by the first two. A change of generation, dialect or terms empties it.

**Why this is correct.** No dirty tracking exists. The projection runs on the whole text each pass. An edit that opens a fence changes the ranges of later blocks. Their keys change, so they are checked again. An untouched block has the same key and the same findings. Only entries of the last complete pass are kept.

**Reference.** `full_pass` checks every block without the cache. Random edit traces compare both. A second test compares the block rule with one call over the whole text. They agree on LF text without backticks or quotes. They differ on purpose elsewhere:

- One call pairs backticks across blank lines.
- Harper's lexer sees no paragraph break in CRLF or CR text.
- Heuristics for quotes, sentence starts, units and clinical words would read the previous paragraph.

**Order and cancellation.** Blocks nearest the caret are checked first. A partial report follows the first one and then every 200 ms. A newer request or a pause stops the pass before the next block. A block in progress cannot be stopped.

**Failure.** A panic ends the worker thread. A new one starts with a new analyzer. A `Failed` report names the revision. The same request is not retried until an edit or a full check. A hang inside Harper is not detected.

**Window state.** Reports for another document, revision or generation are dropped. On each edit the window moves old findings with `Transaction::rebase`. Touched ones are dropped. The status says checking until the current revision is complete.

### Analyzer process

Implemented for NAT-016 in `crates/nativefy-engine/src/remote.rs`.

Harper keeps its dictionary in statics until its process ends. After `release` one process still held 119 MB. So the window starts its own program again with one argument. That child holds the analyzer.

- The two talk over the child's stdin and stdout. No socket or file is used.
- A message is a length and that many bytes. Broken input ends the child.
- The child gets no environment and no bus address.
- One call carries the settings or one block. The cache stays in the window.
- The window checks each returned range against its own text.
- `/proc/self/exe` names the program, so a package upgrade does no harm.
- The child ends when its pipe closes. So it never outlives the window.
- A child that dies gives a `Failed` report. The next check starts another.
- The scheduler ends it after an idle time. That is one timer, not polling.

Alternatives considered:

- `malloc_trim` alone. It gives back 3 MB of 122.
- A separate program file. It needs packaging and a version check.
- One child for each processor core. Each one costs about 120 MB. One thread already meets the time targets. So the limit is one analyzer.

Tests call the analyzer in a thread, without a child. `tests/child.rs` compares both.

## Review loop

Implemented for NAT-011 in `crates/nativefy-gui/src/editor`.

- `annotate.rs` holds the widget content and its [mirror](EDITOR_LAYOUT.md#shipped-design-nat-011).
- `review.rs` holds the panel, popup and actions.
- `settings.rs` holds the settings panel.
- Accept needs a report for the current revision.
- It then checks structure, protection and the source slice.
- One accepted replacement is one undo step.
- An ignore keeps the finding's range, rule, word and replacements.
- It moves with edits. Changing the word drops it.
- A new document or restart forgets ignores.
- A dialect or dictionary change sets a new config.
- It also advances the generation, so old findings vanish.
- The delay reaches the worker through `Scheduler::set_debounce`.
- A launch with default settings writes nothing.

### Review controls

Implemented for NAT-014.

- `Config` carries rigor, disabled rules and substitutions to the worker.
- Any change advances the generation. Old findings and previews end.
- Conservative shows High. Balanced adds Probable. Strict adds what `noise.rs` hides.
- A disabled rule is skipped by ID. Another rule may still report the range.
- Substitutions are literal whole words. Case counts. Both sides use NFC.
- They skip code, links and paths. They may replace a whole gene name.
- A replacement that contains its own source is refused.
- Fix all takes current findings that are not `manual_only`.
- Findings that overlap each other are left to the user.
- The batch goes through `Document::apply_all`, so one undo restores it.
- A batch that would change Markdown structure is refused as a whole.
- Autocorrect runs in the window when a blank ends a word.
- It uses substitutions only. Harper would block typing while it loads.
- It is its own undo step. After undo that word stays until edited.
- Ignore all keeps the rule and word until the document is replaced.

### Editor controls

Implemented for NAT-015.

- `keys.rs` holds one table of commands, IDs and default keys.
- `Listener` wraps the page and takes command keys first.
- So no text field or editor can type or swallow them.
- Settings store only keys that differ from the default.
- Stored keys that clash are all dropped, and the user is told.
- `find.rs` searches the visible text again after each change.
- Patterns use the `regex` crate, whose time is linear.
- A compiled pattern may take 1 MiB. A search may take 300 ms.
- A search that stops early cannot be used for Replace all.
- A match must cover whole graphemes.
- Replacing is a user edit, so it ignores protected ranges.
- It goes through `Document::apply_all` as one undo step.
- `Look` gives the editor and its mirror the same layout.
- Line numbers are drawn in the left padding of the editor.

## Quick Review

Implemented for NAT-017 in `crates/nativefy-gui/src/editor/quick.rs`.

- A `Session` holds one document and its view state.
- The window holds the visible session and the parked one.
- Switching swaps them. File state belongs to the editor.
- One `Worker` owns the scheduler, delay and dialect.
- Both sessions use it, so Harper loads once.
- Each session keeps its own findings.
- Each takes only reports for its document.
- A switch resubmits an unfinished view.
- A finished view is not checked again.
- The block cache holds only the last text.
- So the first edit after a switch rechecks everything.

**Entry points.** `desktop.rs` in the GUI sends these messages.

| Message | Effect |
|---|---|
| `Desktop(Activated)` | Raise the window and show the action menu. Nothing is read |
| `Choose(n)` | Run that entry of the menu |
| `QuickSelection` | Raise the window, read PRIMARY once, show Quick Review |
| `OpenFile(path)` | Open a file as if chosen with Open |

**Way back.** `Target` holds the field and the selection that the visible text came from. It travels with its text, also through the replace prompt. One write takes it away. `Trip` remembers how the window was before the shortcut.

**Action menu.** `actions.rs` holds it.

- It takes digits, Enter and Escape. Other typing does nothing.
- The view, its text and its prompts stay as they were.
- The program and field are found before the window comes forward. Afterwards they would not have the focus.
- The selection is read after the choice, once.
- Finished file work leaves the menu open. Any command closes it.

**One kind of issue.** Fix spelling and Fix grammar check the whole text. `Analysis` shows one kind and keeps the others aside. Both follow every edit. The first issue opens by itself, unless the text was edited. Only four rules are proven for Fix all, so nothing more is applied at once.

**Selection read.** Wayland gives PRIMARY only to the focused window. A focused window reads at once. Otherwise the read waits for the focus event. It then waits 100 ms more. The clipboard library learns of focus on its own thread. After two seconds without focus, a hint appears. Nothing polls.

**Raising the window.** Sources: iced 0.14.0, iced_winit 0.14.1, winit 0.30.13.

- `gain_focus` does nothing on Wayland.
- Unminimizing does nothing on Wayland.
- `request_user_attention` asks for an activation token. It has no input serial. It then activates the window. The compositor decides what happens.
- winit applies an outside token only to new windows.
- iced exposes no token setting.
- GNOME sends a token with each press. `wayland.rs` in `nativefy-platform` hands it to the compositor.
- Without that, GNOME only showed a notice. The next keys then went to the other program.
- It uses the Wayland connection of winit. This needs one unsafe block.
- Later launches bring a token too. It is used the same way.
- KWin refused the request while another program was in use.
- Plasma sends no token. There `nativefy-platform` asks KWin's KRunner interface.
- It activates only the window with Nativefy's exact title.

In isolated KWin 6.6.7 this raised the window over an active program. PRIMARY was then read. The maintainer confirmed the shortcut on a real Plasma session. GNOME worked in isolated sessions.

**Limits.** iced reads the clipboard on the event loop. A source program that never answers blocks the window. No public API bounds that read.

## Local-only enforcement

Implemented for NAT-012. [Controls and limits](SECURITY.md#local-only-enforcement-as-implemented-nat-012).

- `nativefy-core` holds `NetworkPolicy` and `Diagnostics`. Neither does I/O.
- The window owns one of each. Online features must use that policy.
- The policy is one shared counter. Each change of mode advances it.
- A permit is valid while the counter is unchanged.
- The window writes the diagnostic report through the documents crate.
- `panic.rs` in the GUI installs the hook before anything else.
- `settings.toml` keeps schema 1. New keys are written only when off.
- So 0.1.0 still reads a file with default choices.
- After turning one off, 0.1.0 reports the file as damaged.
- It then keeps the file unchanged.

## Lifetime

One logical GUI instance per user. A lightweight resident may launch a separate on-demand editor process if profiling justifies it. Keep a single owner for documents, shortcut and budget writes. Use a user-scoped session bus name or access-controlled local IPC. Validate command kinds, path lengths and caller identity. Forward open requests and activation signals without text in process arguments. Serialize simultaneous requests.

`crates/nativefy-platform` implements forwarding and the shortcut on Linux.

- The first process owns `nativefy.Instance` on the session bus. A bus name needs a dot. The app ID stays `nativefy`.
- A later launch calls `Activate` or `Open`, then exits. `Open` carries the path as bytes. Paths are absolute and at most 4096 bytes.
- The owner checks that the caller is its own user.
- Without a usable bus, the app runs alone. So does a launch that gets no answer.
- The answer means the request is queued, not handled.
- One thread serves the portal. It waits for events only.

### Without a window

Implemented for NAT-016 in `crates/nativefy-gui/src/editor/resident.rs`.

- iced runs as a daemon. Closing the window drops its surface, fonts and renderer.
- The documents, history, ignores and findings stay in the one process.
- The laid out text is dropped. It is built again with the same caret.
- The scroll position is not kept.
- The analyzer ends at once, unless the user keeps it.
- Unsaved text is asked about first. Closing again keeps it in memory.
- The window is then only minimized, even with a tray. Its renderer stays loaded.
- That window is what Plasma closes at a logout. It is raised, never replaced. A new window would let the logout go on.
- On GNOME, unsaved text holds an objection to the logout.
- Save and Discard answer the prompt, and then the window closes.
- Quit always asks about unsaved text. It opens the window for that.
- A finished dialog or failed save also opens the window.
- Closing quits if another launch could not reach this process.
- The window pool has two threads. One per core only cost memory.

`crates/nativefy-platform/src/tray.rs` serves StatusNotifierItem and dbusmenu. The item has its own bus connection. Closing that is the only way to remove an item. It registers again when the watcher returns.

Default to lazy loading. Drop inactive analyzers, indexes and disposable rendering resources after a configurable idle interval. Offer immediate release and keep-warm options. Never evict dirty buffers. Pause workers on idle. Wake on events only. Select worker count using measured scaling and user limit. Power saving reduces concurrency and defers nonessential metrics.

## Persistence

| Location | Contents |
|---|---|
| XDG config or Windows per-user configuration | Versioned TOML preferences, mode, shortcuts, optional last path |
| XDG data or local app data | SQLite user words, replacements, disabled rules and usage ledger. Installed packs with their `state.toml`, see [resources](RESOURCES.md) |
| XDG cache or Windows local cache | Rebuildable indexes without manuscript content |
| Secret Service or Windows Credential Manager | Provider keys only |
| Process memory | Quick buffers, undo, transient source handles, analysis cache |

Use atomic settings replacement and transactional, versioned database migrations. On incompatible schema, retain prior data and open in safe read-only mode with recovery instructions. Never reset user dictionaries automatically.

`crates/nativefy-settings` implements preferences and personal terms. The files are `settings.toml` and `user.db`. Both are readable by the user only.

- Personal terms compare byte for byte. `pH`, `PH` and `ph` are three terms. There is no case folding or Unicode normalization. Surrounding spaces are trimmed. The engine compares in NFC. A lowercase term also matches its capitalized form at sentence start.
- A damaged, newer or unreadable store is never rewritten. It refuses changes and returns recovery steps. Preferences then show the defaults. Terms are listed on a best effort basis.
- A failed migration rolls back in one transaction. Released migrations are never edited.
- The last saved path is stored only after opt-in. Opting out erases it. A missing file is reported once.
