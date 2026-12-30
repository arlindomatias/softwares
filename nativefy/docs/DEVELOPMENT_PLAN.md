# Development backlog

[Plan](../PLANNING.md) · [Milestones](../ROADMAP.md) · [Test matrix](TESTING.md)

Every item is planned. Dependencies identify prior evidence or implementation. Complete checkboxes only with actual results. A feasibility experiment can close with a documented limitation and tested fallback. A production capability cannot be marked supported from a prototype alone. Use [agent instructions](../AGENTS.md) throughout.

## v0.1.0 · Evidence and foundations

### NAT-001 — Bootstrap the workspace

Depends on no prior task.

- [x] Create a GitHub-ready Cargo workspace with core and a small Iced host. Pin the toolchain and document supported features.
- [x] Build a release binary and run formatting, lint and unit checks on Ubuntu.
- [x] **Acceptance** — A fresh checkout builds using documented steps. No application network use on launch.

Evidence, 2026-12-28, Ubuntu 26.04.1 x86_64, Rust 1.100.1:

- `cargo fmt --check`, `cargo clippy` with `-D warnings`, `cargo test` with one test and the release build passed.
- A source copy without `target/` built with `--locked`. It reused the installed toolchain, system packages and cargo cache.
- The release binary stayed up on KDE Plasma Wayland. The protocol log showed a window titled Nativefy.
- `strace -f -e trace=network` at launch showed only `AF_UNIX` sockets. There were no `AF_INET` or `AF_INET6` calls.
- Open: clean machine build, GNOME, X11, and visual checks of typing, light and dark themes.

### NAT-002 — Audit Harper and base resources

Depends on NAT-001.

- [x] Pin Harper and trace embedded resources and transitive terms. Record the MIT distribution decision.
- [x] Check en-US and en-GB contrasts, clean cases and one grammar rule per dialect offline.
- [x] **Acceptance** — Publish the coverage and license inventory or select a cleared existing alternative before integration.

Evidence, 2026-12-28. Details in the [Harper audit](HARPER_AUDIT.md).

- `harper-core =3.2.0` pinned. Unknown origins are marked in the inventory.
- 7 tests passed, also with no network under `bwrap --unshare-net`.
- The maintainer chose to build without the trained models. `third_party/harper-brill` replaces that crate.
- Open: ship the notices with the first binary (NAT-013).

### NAT-003 — Prove the editor layout

Depends on NAT-001.

- [x] Prototype Iced highlighting, popup hit testing and keyboard navigation. Compare available renderers.
- [ ] Run T02 and T15 on both desktops with scaling and wrapped paragraphs.
- [x] **Acceptance** — A click and keyboard navigation locate the same range. Document any custom widget work.

Evidence, 2026-12-28, see [EDITOR_LAYOUT.md](EDITOR_LAYOUT.md):

- A wrapper widget around the stock editor draws underlines. Headless tests and synthetic input in isolated KWin and GNOME Shell compositors found the same ranges at scales 1 to 2.
- tiny-skia was compared with a wgpu build. tiny-skia is recommended.
- Update, 2026-12-29. `scaling.sh` finds the drawn underlines on the screen and clicks each one. It accepts the first suggestion and compares the saved file.
- It ran on isolated GNOME and Plasma at scales 1, 1.25, 1.5 and 2, and in a narrow window at 1.5. All 60 clicks corrected the right word. The text wrapped and held emoji and combining accents.
- It found one defect, now fixed. A few gray pixels stayed behind when a long notice went away.
- Rapid typing passed in NAT-011.
- Open: full desktop sessions and X11. T15 stays open because Iced 0.14 has no screen-reader support.

### NAT-004 — Probe desktop capabilities

Depends on NAT-001.

- [x] Record portal binding, menu position, tray and selection capabilities separately on GNOME and Plasma.
- [x] Use synthetic selections and denied access in T08.
- [x] **Acceptance** — A versioned matrix identifies usable fallbacks and whether a GNOME extension would help.

2026-12-28: see the [capability matrix](DESKTOP_CAPABILITIES.md). Evidence comes from private headless sessions and read-only live queries. Real login sessions and real editors remain open. So does newer-copy clipboard protection.

### NAT-005 — Probe structured documents

Depends on NAT-001.

- [x] Build a synthetic run-split DOCX, styled ODT and linked TeX sample. Map a single proposed correction.
- [x] Compare package and source invariants in T06 and T07.
- [x] **Acceptance** — Record safe and blocked ranges. This experiment grants no production write support.

Evidence, 2026-12-28, Ubuntu 26.04.1 x86_64, Rust 1.100.1:

- `crates/nativefy-documents-probe` passed 11 tests. [Ranges and limits](STRUCTURED_DOCUMENTS_PROBE.md).
- LibreOffice text export of edited DOCX and ODT differed only in the corrected word.
- The second item covers package and source invariants. Word, native revision handling and TeX partial-failure recovery stay open for NAT-023 to NAT-026.
- No production write support is granted.

### NAT-006 — Define revision and edit contracts

Depends on NAT-002, NAT-003.

- [x] Implement snapshot IDs, generation checks, scalar conversion, protected ranges and undo transactions.
- [x] Property-test offsets and conflicts in T02 and T03.
- [x] **Acceptance** — No stale result or overlapping edit changes text. Undo restores the initial bytes.

Evidence, 2026-12-28, Ubuntu 26.04.1 x86_64, Rust 1.100.1. [Contract](ARCHITECTURE.md#revision-and-edit-contract).

- `crates/nativefy-core` passed 12 contract tests and 6 property tests of 1,000 cases each.
- Deliberately broken checks made these tests fail.
- Open: T02 input method, wrapping and incremental scans. T03 Markdown parsing and saving belong to NAT-009 and NAT-010. The window does not use these contracts yet.

### NAT-007 — Persist preferences and user terms

Depends on NAT-001.

- [x] Implement versioned TOML, SQLite, personal add/remove, dialect and optional last saved path.
- [ ] Run T01 and simulate failed migrations and missing files.
- [ ] **Acceptance** — Defaults launch empty. No drafts persist. User entries survive restart.

Evidence, 2026-12-28, Ubuntu 26.04.1 x86_64, Rust 1.100.1:

- `crates/nativefy-settings` passed 23 tests in temporary folders.
- Simulated: failed and successful migration, newer schema, damaged TOML and database, missing files and read-only folders. Refused files stayed byte-identical.
- Preferences and terms written by one process were read by another.
- A draft marker did not appear in the persisted files.
- Open: T01 needs the finished app with both dialects, on GNOME and Plasma. Acceptance stays open until then.
- Update, 2026-12-28. NAT-009 wired the opt-in reopening of the last saved file. The window shows store problems and a missing last file. No setting changes the opt-in until NAT-011. NAT-011 added that setting.
- Update, 2026-12-29. `examples/stores.rs` drives both stores for fault tests.
- Writers were killed over 2,600 times. All 13,592 stored terms survived. Both files always opened. A kill can leave a small hidden temporary file.
- Over 60,000 damaged copies of both files were opened. No crash or hang. Refused files stayed byte-identical.
- A really full disk gave an error and kept both files. The next start with free space worked.
- The release app started on isolated GNOME and Plasma sessions with eight store states. They were missing, valid, damaged, newer, unreadable, folders, blocked folders and a missing last file. It kept running each time.
- Two defects are fixed. Saving replaced a linked `settings.toml` with a plain file. Two problems at startup showed only one message.
- Still open: T01 needs a fresh installation, so it waits for the package of NAT-013.

### NAT-008 — Implement the offline adapter

Depends on NAT-006, NAT-007.

- [x] Bundle both variants. Connect Harper, rule IDs, local explanations and five-candidate maximum.
- [ ] Run a first held-out evaluation and T01. Inspect dialect switching.
- [x] **Acceptance** — Only supported categories are advertised. Unvalidated rules stay out of high-confidence actions.

Evidence, 2026-12-28, Ubuntu 26.04.1 x86_64. [Report](LANGUAGE_REPORT.md) and [adapter](HARPER_AUDIT.md#adapter-nat-008).

- `crates/nativefy-engine` passed 16 adapter tests and 7 audit tests, also without a network.
- 27 rules are on. `capabilities` lists only their groups. No rule is High.
- The first held-out run and dialect switching are done. An AI agent wrote the set.
- Open: T01 needs the finished app on GNOME and Plasma. No interface uses the engine yet.
- Update, 2026-12-29. A [real prose run](PROSE_REPORT.md) found many false alarms. New filters cut them by about two thirds. Typos found fell from 99.2% to 98.8%.
- The maintainer raised the 1,000 word memory ceiling to 150 MB. Probable findings are shown in the MVP.

### NAT-009 — Build safe TXT and Markdown editing

Depends on NAT-006, NAT-007.

- [x] Implement single-document open, new, paste, source projection, Save, Save As and backups.
- [ ] Run T03 through T05 with mixed endings, code spans and invalid encodings.
- [x] **Acceptance** — Untouched source round-trips. Failed writes preserve originals and dirty state.

Evidence, 2026-12-28, Ubuntu 26.04.1 x86_64, Rust 1.100.1. [Save rules](DOCUMENT_HANDLING.md#txt-and-markdown-as-implemented).

- Format, lint, workspace tests and release build passed.
- T03: proposals left code, addresses and markup unchanged, singly and in batches. Undo restored the source.
- T05: read-only file and folder, changed and removed source, links, hard links and a failed backup passed. So did injected errors and process aborts at each save step. A file size limit stood in for a full disk.
- Fifteen deliberate faults in the save, projection and prompt code each failed a test.
- The release binary ran in an isolated KWin session with its own D-Bus. It reopened a file after opt-in. `strace` showed only `AF_UNIX`. A temporary build reached the portal with `OpenFile` and `SaveFile`.
- Release build, Ryzen 5 3400G, one run. A 286 KB file opened in 0.46 s. A 1 MiB file opened in 1.8 s and first drew in 0.7 s. The interface freezes meanwhile.
- Open: No real dialog was operated by hand. No input method, GNOME or X11 run. No power cut.
- Update, 2026-12-29. T03 ran on 1,178 real Markdown files from the Cargo cache. Each ran as is, with CRLF, with mixed endings and with a byte order mark. All 20,349 suggestions were accepted and saved. Undo restored every byte. A separate script found code blocks, addresses and line endings unchanged. It listed eight differences in inline code and tags. All were its own misreadings of prose.
- T05 ran on a really full disk and a read-only one. The original stayed intact and nothing was left behind. The program was killed over 1,000 times during saves, on disk and on rclone. No document broke. A kill can leave one torn newest backup or a temporary file.
- Two defects appeared on rclone and are fixed. Every save failed, and later saves reported a false conflict.
- T04 is covered by the tests of Quick Review and of a second launch.

### NAT-010 — Schedule incremental analysis

Depends on NAT-008, NAT-009.

- [x] Debounce, prioritize visible blocks, cancel stale work, support pause and full scan.
- [x] Run randomized T02 edits across sentence and fence boundaries. Measure T14.
- [x] **Acceptance** — Findings converge to full-pass results. Input remains usable while workers run.

Evidence, 2026-12-28, Ubuntu 26.04.1 x86_64, Rust 1.100.1. [Design](ARCHITECTURE.md#incremental-analysis) and [measurements](PERFORMANCE.md#incremental-analysis-nat-010).

- Format, lint, workspace tests and release build passed with `--locked`.
- Random edit traces in TXT and Markdown equal a full pass. So does the block rule against one call, on LF text without backticks, quotes or units. 3,000 cases each passed in release. The default is 32.
- Tests cover stale and cancelled passes, debounce, pause, generation change, panic recovery and order. Fourteen deliberate faults each failed a test.
- "Visible first" means nearest to the caret. Iced hides the scroll position, so scrolling alone changes no priority.
- Edited paragraph p95 stayed at 9 ms or less up to 50,000 words with blank lines between paragraphs.
- Open: without blank lines the whole text is one block. That misses the 50 ms target at 10,000 words, with p95 155 ms.
- Open: T14 power saving, resource eviction, the reference machine and a five minute idle sample. Nothing calls `release` yet.
- Open: T02 with a real input method. No GNOME or X11 run. No key was pressed by hand in a real session. A hang inside Harper is not detected.

### NAT-011 — Complete the MVP review loop

Depends on NAT-010.

- [x] Deliver English UI, themes, popup, collapsible cards, Accept, Ignore, dictionary actions and basic counts.
- [ ] Run T01, T02 and T15. Accept a suggestion, undo it, save and reopen.
- [x] **Acceptance** — A user can correct a local document entirely offline from the GUI.

Evidence, 2026-12-28, Ubuntu 26.04.1 x86_64, Rust 1.100.1. [Design](ARCHITECTURE.md#review-loop), [layout](EDITOR_LAYOUT.md#shipped-design-nat-011) and [measurements](PERFORMANCE.md#review-loop-nat-011).

- Format, lint, workspace tests and release build passed with `--locked`.
- Headless tests correct TXT and Markdown: accept, undo, redo, save and reopen.
- They cover refused accepts, ignore, dictionary, dialect, keyboard review, clicks and settings.
- Twelve deliberate faults each failed a test.
- The release binary ran in isolated KWin 6.6.7 with scratch XDG folders.
- Accept, undo, redo and save worked there. A backup was made.
- A click opened the popup. A British setting survived a restart.
- Light, dark and scales 1, 1.5 and 2 were captured.
- `strace` showed only `AF_UNIX`.
- Open: T01 on real GNOME and Plasma installations.
- Update, 2026-12-29. 48 random sessions of 40 steps mixed accept, undo, redo, typing, ignore, save and reopen. No text was lost. A reopened file gave the same findings. Twelve of these sessions run in the test suite.
- The release binary completed the cycle by keyboard on isolated GNOME and Plasma. `review-cycle.sh` compares the saved bytes after each step.
- Fast typing was complete. Brazilian dead keys gave the right accents on both desktops. An ibus input method composed Chinese text on GNOME. `typing.sh` covers both.
- Underline colors have a contrast of at least 4.9 on both themes. With simulated red or green color blindness, clarity and consistency look alike. Their patterns and names differ.
- Open: no X11 run here.
- Out of scope for now, by the maintainer: languages other than English. An input method on Plasma stays untested. The isolated session did not compose text in a KDE dialog either.
- Open: T15 fails for screen readers, a declared limitation. No person with a color vision deficiency tried it.

### NAT-012 — Enforce local-only operation

Depends on NAT-007, NAT-011.

- [x] Create the central network policy and content-free diagnostics. Implement strict mode before online features.
- [x] Exercise T11 and T12 with offline startup, local actions and restart.
- [x] **Acceptance** — No background requests, secrets or manuscript markers appear.

Evidence, 2026-12-29, Ubuntu 26.04.1 x86_64, Rust 1.100.1. [Design](SECURITY.md#local-only-enforcement-as-implemented-nat-012).

- Format, lint, workspace tests and release build passed with `--locked`.
- Policy tests cover refusal, cancellation across threads and no revival.
- Settings tests cover a 0.1.0 file and damaged files.
- A synthetic marker stayed out of settings, database and report.
- It also stayed out of a child process's stdout and stderr.
- Child processes panicked on the main and worker threads. No marker appeared.
- The release binary without a display printed only the fixed line.
- Cargo.lock holds no known network client.
- Fifteen deliberate faults each failed a test.
- The release binary ran in isolated KWin with its own D-Bus.
- Idle, accept, undo, save, ignore and full check ran there.
- Strict mode off and on, dialect change and restart ran there.
- `strace -f -e trace=network` showed only `AF_UNIX`.
- Startup also ran in a network namespace without interfaces.
- Open: no online feature exists. No transfer was ever cancelled.
- Open: T11 corrupt packs and locked credential store do not exist yet.
- Open: T12 during downloads, AI, updates and helpers.
- Open: the policy is not a sandbox. A TCP session bus would pass.
- Open: the report dialog was not operated in a real session.
- Open: `WAYLAND_DEBUG` would print the window title with the file name.
- F8 and F9 from `xdotool` under Xwayland had no effect.
- The maintainer pressed both by hand on Plasma Wayland. Both worked.
- Open: no GNOME run. No other key was confirmed by hand.

### NAT-013 — Package and qualify the MVP

Depends on NAT-004, NAT-005, NAT-012.

- [x] Assemble the x86_64 .deb, notices, fixtures, compatibility notes and benchmark report.
- [ ] Install, upgrade and remove on clean Ubuntu GNOME and Plasma. Run T01–T05 and T11–T15 where applicable.
- [x] **Acceptance** — Document the offline demo, measured misses, known gaps and tested builds. Deferred integrations are absent from release claims.

Evidence, 2026-12-29. [Release notes](RELEASE_NOTES.md), [packaging](../packaging/README.md) and [advisories](DEPENDENCIES.md#notices-and-advisories).

- `scripts/build-deb.sh` built the package on Ubuntu 26.04.1. `lintian` reported only the missing manual page.
- A minimal Ubuntu 26.04.1 installed it with its dependencies. An upgrade from a relabelled 0.0.9, removal and purge worked. User settings stayed.
- The installed program ran there without a network. It showed on isolated GNOME and Plasma sessions.
- `review-cycle.sh` passed on both and on X11 through XWayland.
- `demo.sh` passed on both. American and British checks worked. The dialect survived a restart. This covers T01 in isolated sessions.
- No Rust code changed. The last full test run was NAT-003.
- Open: a clean full installation of GNOME and Plasma. T14 with power saving on the reference machine. T15 with a screen reader.
- The maintainer installed the package on Plasma and it worked. Published on 2026-12-29 as [nativefy-v0.1.0](https://github.com/arlindomatias/softwares/releases/tag/nativefy-v0.1.0).

## v0.2 · Editing and desktop workflows

### NAT-014 — Expand local review controls

Depends on NAT-013.

- [x] Add rigor levels, rule toggles, document ignores, custom substitutions, safe Fix all and opt-in autocorrect.
- [x] Run T02 and T03 with conflicting edits and revoked personal entries.
- [x] **Acceptance** — One undo restores a batch. Disabled rules stay disabled. No protected edits.

Evidence, 2026-12-29. [Design](ARCHITECTURE.md#review-controls) and [safe rules](SAFE_RULES_REPORT.md).

- `editor/tests/controls.rs` covers Fix all, conflicts, revoked entries, Markdown, CRLF and keys.
- The random review sessions now include Fix all, autocorrect and Ignore all.
- `controls.sh` passed by keyboard on isolated GNOME and Plasma sessions.
- Settings with a new choice are refused by 0.1.0. It then uses defaults and says so.
- 267 tests passed, 0 failed. Clippy and fmt are clean.
- Not tried: the new controls with an input method. Text committed by one may skip autocorrect.
- Open: the maintainer has not tried it by hand.

### NAT-015 — Finish editor controls

Depends on NAT-013.

- [x] Add find and replace, regex preview, view controls, focus mode, context menu and keyboard remapping.
- [x] Run T15 with conflicting bindings, wrapping and empty matches.
- [x] **Acceptance** — All planned controls in UI_UX are reachable and reversible.

Evidence, 2026-12-29. [Design](ARCHITECTURE.md#editor-controls) and [interface](UI_UX.md#editor-controls-as-implemented-for-nat-015).

- `editor/tests/find.rs` covers patterns, empty matches, graphemes, CRLF and one undo.
- `editor/tests/view.rs` covers conflicting keys, looks, menu and focus mode.
- The mirror matched the editor in four looks, with a long wrapped word.
- `editing.sh` passed by keyboard on isolated GNOME and Plasma sessions.
- Twelve patterns on 1 MiB took at most 90 ms each.
- Replacing 134,430 matches took under 2 s.
- 295 tests passed, 0 failed. Clippy and fmt are clean.
- Not supported: a screen reader, because Iced 0.14 has none.
- Not tried on a desktop: right click, other keyboard layouts, input methods.
- Settings with a changed look or key are refused by 0.1.0.

### NAT-016 — Implement resident lifecycle

Depends on NAT-013.

- [x] Add per-user forwarding, tray menu, close preference, lazy unload, power saving and thread limit.
- [ ] Use T04, T08 and T14 with no tray and simultaneous activation.
- [x] **Acceptance** — No double launch, lost work, startup service or idle polling. Record resident memory.

Evidence, 2026-12-29. [Design](ARCHITECTURE.md#without-a-window), [tray](PLATFORM_INTEGRATION.md#tray-as-implemented) and [measurements](PERFORMANCE.md#without-a-window-nat-016).

- Resident memory was 15 to 21 MB PSS after files of up to 42,000 words. The ceiling is 25 MB.
- The analyzer runs in a child process, because only an exit frees its memory.
- One analyzer is the fixed thread limit. More would break the memory ceilings.
- Idle in the tray showed no wakeup in 60 s on both desktops.
- `resident.sh` passed on isolated GNOME and Plasma sessions. It covers no tray, eight launches at once, unsaved text and Quit.
- GNOME without the tray extension also passed, by a separate run. It found one defect, now fixed. A new launch did not restore a minimized window.
- `review-cycle.sh` and `controls.sh` still pass on both.
- `strace` showed only `AF_UNIX`, analyzer included.
- `editor/tests/resident.rs`, `tests/tray.rs` and `tests/child.rs` cover the rest. Seventeen deliberate faults each failed a test.
- `blocking` is held at 1.6.2, because 1.7.0 never lets its threads end.
- Settings with a changed choice here are refused by 0.1.0.
- Writing profile is missing from the menu until NAT-020.
- Open: T14 with power saving, on the reference machine and over five minutes.
- Open: real login sessions, screen lock, X11 and the menu clicked by hand.
- Fixed on 2026-12-30, after 0.2.0: a logout ended the program without asking. See [logout](PLATFORM_INTEGRATION.md#logout-as-implemented).
- `logout.sh` covers it on isolated Plasma and GNOME. It uses the real KWin, GNOME Shell and GNOME session manager.
- Open: a logout from a real login session. Without an answer both desktops still end the session.

### NAT-017 — Deliver Quick Review

Depends on NAT-016.

- [x] Bind Ctrl+Alt+A, present the action menu and separate the temporary buffer. Enable supported local actions.
- [x] Run T04 and T08 on both desktops with manual clipboard fallback.
- [x] **Acceptance** — Review survives alongside unsaved work. Remote actions wait for AI delivery.

Evidence, 2026-12-29. The maintainer moved the GUI slice before NAT-013 that day. The menu came later the same day, see the end.

- Built: [Quick Review](ARCHITECTURE.md#quick-review), a second temporary buffer.
- Entry points: `Message::QuickSelection` and `Message::OpenFile`.
- Tests: `crates/nativefy-gui/src/editor/tests/quick.rs`.
- The marker test now covers Quick Review text.
- Deliberate faults made those tests fail, then were reverted.
- A dropped resubmission makes the switching test hang.
- The release binary ran in isolated KWin 6.6.7.
- It had its own D-Bus and scratch XDG folders.
- A data-control client owned synthetic selections.
- Selection check, accept, copy and read back worked.
- Clipboard check, replace prompt and close prompt worked.
- The editor stayed empty and untouched.
- No file in the private home held the text.
- The global shortcut and the single instance are wired in.
- The release binary then ran with the real portal and injected keys.
- Consent, Ctrl+Alt+A, accept, copy and read back worked.
- KWin first refused to raise the window over another program.
- KWin's KRunner interface now raises it by exact title.
- A second launch opened its file in the first window.
- On 2026-12-29 the maintainer confirmed Ctrl+Alt+A on Plasma Wayland.
- [The menu](PLATFORM_INTEGRATION.md#action-menu-as-implemented) has five local entries. Remote ones are absent.
- `quick-review.sh` passed on isolated Plasma, GNOME and GNOME without a tray.
- It covers a refusal on GNOME, the menu over another editor, correction, copy and paste back.
- It also covers the clipboard entry, Escape, a closed window and unsaved work in the editor.
- It found one defect, now fixed. GNOME did not raise the window, so a menu key replaced the selected text in the other editor.
- `editor/tests/actions.rs` covers the rest. Eleven deliberate faults each failed a test.
- T08 with locked controls belongs to NAT-018, since nothing is written there yet.
- Open: a real GNOME session, X11 and the menu used by hand.
- Open: a silent selection owner can block the window.
- Open: the F8 and F9 `xdotool` gap under Xwayland.
- KWin first asks to allow that input.
- After approval, F9 opened KWin's window overview.
- The cause of that is unknown.

### NAT-018 — Qualify targeted replacement

Depends on NAT-017.

- [ ] Implement capability-gated capture, exclusions, rich replacement and return to previous state. Assess optional GNOME extension.
- [ ] Run T08 across priority editors including changed selections and clipboard ownership.
- [x] **Acceptance** — Only verified controls receive a single write. Publish partial and basic modes per editor.

Evidence, 2026-12-29. [Design](PLATFORM_INTEGRATION.md#replacement-as-implemented) and [matrix](PLATFORM_INTEGRATION.md#tested-matrix).

- Built: capture, exclusions, Replace original and the return to the previous state.
- The GNOME extension was assessed and is not built.
- `replace.sh` passed on isolated GNOME and Plasma with three editors. It covers replace, undo, the tray, a changed text and an exclusion.
- `editors.sh` checks the field layer alone, also with accents and an emoji.
- `tests/access.rs` uses a mock editor that lies, hangs, garbles, is read-only or has a password field.
- `editor/tests/actions.rs` covers the window. Twenty deliberate faults each failed a test.
- Only GNOME Text Editor, Kate and KWrite are written to.
- Clipboard ownership is not at stake, since the clipboard is not used for writing.
- Decision: with any exclusion, an unknown program is not read. Without one it is, since the user asked.
- Open: rich replacement. No rich editor could be verified. Those installed here are snaps.
- Open: VS Code, LibreOffice, OnlyOffice, browsers and online editors, in a real session.
- Open: Replace original by hand in a real session of either desktop.

### Release 0.2.0

Prepared on 2026-12-29. Published on 2026-12-30 as [nativefy-v0.2.0](https://github.com/arlindomatias/softwares/releases/tag/nativefy-v0.2.0). [Release notes](RELEASE_NOTES.md).

- 334 tests passed, 0 failed. Clippy and fmt are clean. `lintian` reports only the missing manual page.
- A minimal Ubuntu 26.04.1 installed the published 0.1.0 and upgraded to 0.2.0. Removal and purge worked. User settings stayed.
- `replace.sh`, `demo.sh`, `resident.sh` and `quick-review.sh` passed on isolated GNOME and Plasma sessions.
- The language test gave the same result as before.
- `zbus` was updated for an advisory of the same day.
- The maintainer installed the package on a real Plasma session and approved the release.
- Open: a real GNOME session.

### Release 0.3.0

Prepared on 2026-12-30. [Release notes](RELEASE_NOTES.md). It holds NAT-019, NAT-023, NAT-024 and the logout warning.

- 385 tests passed, 0 failed. Clippy and fmt are clean. `lintian` reports only the missing manual page.
- A minimal Ubuntu 26.04.1 installed the published 0.2.0 and upgraded to 0.3.0. Purge worked. A file in the settings folder stayed.
- `replace.sh`, `demo.sh`, `resident.sh` and `quick-review.sh` passed on isolated GNOME and Plasma sessions. So did correcting and saving a Word file.
- The maintainer checked an edited Word file in Microsoft Word and approved the release. That was a source build, not this package.
- Open: a real GNOME session. The language test was not repeated.

## v0.3 · Language resources and research

### NAT-019 — Deliver resource management

Depends on NAT-013.

- [x] Implement manual GitHub catalog access, authenticated package staging, rollback and Check for updates.
- [x] Run T11 and T12 with interrupted, incompatible and disabled resources.
- [x] **Acceptance** — No automatic download. Both bundled variants still work after failed updates.

Evidence, 2026-12-30. [Design](RESOURCES.md).

- `crates/nativefy-resources` checks, downloads, installs, updates, goes back, disables and removes.
- The Packs page of the settings shows it. The analyzer accepts the words of enabled packs.
- `tests/packs.rs` covers T11 and `tests/fetch.rs` T12 for downloads. Twenty deliberate faults there each failed a test.
- `editor/tests/packs.rs` goes from the button to the findings. It covers the acceptance in both variants.
- One download from GitHub over real TLS matched its digest. It is an ignored test.
- `strace` on isolated GNOME and Plasma: no internet socket at start, while typing or in strict mode. A press with strict mode off opened some.
- That press reached GitHub and got "no such file", since nothing is published.
- Memory in the tray is 17.6 MB PSS, about 1 MB more than before. With 1,000 words it is 145 to 147 MB.
- The maintainer made the signing key. The program holds the public part only.
- Open: no catalog is published. NAT-020 brings the first pack.
- Open: a check of the page by hand and against a real catalog.

### NAT-020 — Ship scientific profiles

Depends on NAT-014, NAT-019.

- [ ] Introduce seven profiles, Biomedical Core and discipline pack pipeline. Add reviewed packs incrementally.
  - [x] Biomedical Core and the pipeline.
  - [x] Publish the pack. The maintainer signed the catalog.
  - [ ] Seven profiles.
  - [ ] Discipline packs.
- [ ] Measure terminology false alarms and memory before and after each pack.
- [ ] **Acceptance** — Only enabled packs load. Every released dataset has provenance and a quality report.

Biomedical Core, 2026-12-30. [Report](BIOMEDICAL_PACK.md).

- 253,983 words from the SPECIALIST Lexicon and MeSH, with provenance, notice and a reproducible script.
- Alerts in new abstracts fell from 11.5 to 2.6 per 1,000 words. Known misspellings found went from 98.8% to 97.9%.
- Nativefy 0.3.0 used it on isolated GNOME and Plasma sessions. It takes about 10 MB of memory.
- Published on 2026-12-30 as [nativefy-packs](https://github.com/arlindomatias/softwares/releases/tag/nativefy-packs). The signature matches the key in the program.
- The installed 0.3.0 downloaded it from there through the Packs page on isolated GNOME and Plasma sessions. In Strict Offline Mode nothing was downloaded.
- Open: a review of the word lists by a specialist.

### NAT-021 — Expand grammar and scientific rules

Depends on NAT-020.

- [ ] Track all 19 language categories and 16 scientific checks individually. Add scope-aware indexes.
- [ ] Compare positive and negative fixtures by profile including T10.
- [ ] **Acceptance** — Record supported, partial and missing coverage per rule. No unjustified automatic corrections.

### NAT-022 — Evaluate optional offline scorers

Depends on NAT-021.

- [ ] Test configurable n-gram and compact neural classifiers independently.
- [ ] Compare held-out precision, recall and T14 costs with baseline.
- [ ] **Acceptance** — Enable only validated packages. Uninstalling restores baseline operation.

## v0.4 · Manuscripts

### NAT-023 — Deliver Quick Import

Depends on NAT-013.

- [x] Extract plain text from all five planned formats with detached write authority.
- [x] Test T03–T07 and T11. Hash each original before and after import.
- [x] **Acceptance** — Original remains unchanged even through alias attempts. Unsupported features are reported.

Evidence, 2026-12-30, Ubuntu 26.04 x86_64. [As implemented](DOCUMENT_HANDLING.md#quick-import-as-implemented).

- `tests/import.rs` runs 12 tests on synthetic files of all five formats. Bytes, inode, times and mode of each source stayed equal.
- Direct paths, links, hard links and folder links to the original were refused as targets. So was every included TeX file.
- Encrypted, cut, duplicated, deeply nested and inflated packages were refused. An entity bomb never expanded.
- Eighteen hostile TeX files of 500 KB each ended in about a second at most, in a debug build.
- Three window tests cover unsaved work, the save dialog and Word files opened by other ways.
- Real output of pandoc and python-docx was read as expected. That covered DOCX, ODT and TeX.
- The release build opened such a DOCX on isolated GNOME and Plasma. Its SHA-256 stayed equal. The window was looked at on GNOME only.
- The stand-ins `[math]`, `[cite]` and `[ref]` gave no finding in six sample sentences.
- Later the same day, DOCX and ODT files written by LibreOffice 26.8 were read as expected.
- Open: files written by Word itself. Hidden text set by a style is shown.

### NAT-024 — Implement DOCX preservation

Depends on NAT-023.

- [x] Build reversible projections and protected field handling. Patch supported text only.
- [x] Run T05 and T06 in Word and LibreOffice including bibliography refresh.
- [x] **Acceptance** — All preservation gates pass for supported structures. Unknown structures fail closed.

Evidence, 2026-12-30, Ubuntu 26.04 x86_64. [As implemented](DOCUMENT_HANDLING.md#word-files-as-implemented).

- `tests/word.rs` runs 8 tests on synthetic files. One makes 300 random edit sequences. Each was refused or read back the same. Undoing all of them restored the original bytes.
- Only the expected bytes changed in the edited parts. Every other part stayed equal, including an unknown one.
- Four window tests cover correction, refusal, Replace all, Save As, conflict, reload and discard.
- Files made by pandoc, python-docx and LibreOffice were edited. Only `word/document.xml` changed. Formats, images and entry dates stayed.
- A file with a tracked insertion and deletion, a Zotero field, a bookmark, a reference and a comment was edited. LibreOffice 26.8 and the converter of ONLYOFFICE 10.0 opened it. Their exports differed only in the corrected words.
- PDFs exported by LibreOffice before and after differed only in those words.
- The release build corrected and saved that file by keyboard on isolated GNOME and Plasma. The backup equalled the original.
- The stripped program is 29.43 MB, 363 KB more than after NAT-023.
- The maintainer edited a copy of a manuscript with citations. It opened in Microsoft Word without repair, the format was the same and the bibliography refreshed. Reported on 2026-12-30, versions not recorded.

### NAT-025 — Export Word review decisions

Depends on NAT-024.

- [ ] Add accepted changes, tracked revisions and comment-only export.
- [ ] Inspect old and new revision IDs, anchors and accept/reject behavior in T06.
- [ ] **Acceptance** — Each output reopens correctly and retains original review metadata.

### NAT-026 — Qualify ODT and linked TeX

Depends on NAT-023.

- [ ] Implement ODT patching, TeX graph traversal, file preview and recovery.
- [ ] Exercise T05–T07 including partial project writes.
- [ ] **Acceptance** — Release each format only after its independent preservation tests pass.

### NAT-027 — Integrate file actions

Depends on NAT-016, NAT-023.

- [ ] Register Nautilus actions for supported files, forwarding to the existing instance.
- [ ] Test Unicode paths, spaces, dirty work and unavailable format modes.
- [ ] **Acceptance** — Open, Analyze and Quick Import respect their documented write permissions.

## v0.5 · External AI

### NAT-028 — Build provider boundary and ledger

Depends on NAT-019.

- [ ] Implement credential storage, HTTPS adapter contract, consent, monthly reservations, history and warning-only unknown prices.
- [ ] Run T09, T11 and T12 against a mock provider with no real credentials.
- [ ] **Acceptance** — No automatic dispatch, secret leakage or duplicate billing attempts. Budget behavior is visible.

### NAT-029 — Deliver inline AI review

Depends on NAT-021, NAT-028.

- [ ] Implement all action families, revision-bound diffs, protected comparisons and menu integration.
- [ ] Run T09 and T10 for each action family and stale selection.
- [ ] **Acceptance** — Every applied change requires a user decision. Offline editing works without credentials.

## v0.6 · Reporting and editorial guidance

### NAT-030 — Deliver statistics and exports

Depends on NAT-021, NAT-029.

- [ ] Implement the full metrics panel, validate score weights and export session reports to PDF and Markdown.
- [ ] Run T13 against hand-counted samples with AI on and off.
- [ ] **Acceptance** — Explain every displayed metric. Reports match the current session and work offline.

### NAT-031 — Add editorial conventions

Depends on NAT-021.

- [ ] Version APA, AMA, Vancouver and named journal profiles with documented exceptions.
- [ ] Run paired fixtures for conflicting guides and missing context.
- [ ] **Acceptance** — Display source, scope and unimplemented conventions for each guide.

## v0.7 and later · Windows and CLI

### NAT-032 — Port desktop services

Depends on NAT-018, NAT-027, NAT-028.

- [ ] Implement Windows credential storage, IPC, shortcut, tray, Explorer verbs and selection adapters.
- [ ] Run T04, T08, T11 and T12 on Windows 10 and 11 x86_64.
- [ ] **Acceptance** — Record editor capability matrix, safe fallbacks and no auto-start.

### NAT-033 — Qualify Windows installer

Depends on NAT-025, NAT-026, NAT-030, NAT-032.

- [ ] Build an .exe installer with notices and upgrade handling.
- [ ] Clean install, upgrade, uninstall and rerun T01–T15 on Windows as applicable.
- [ ] **Acceptance** — User documents remain untouched. Publish OS-specific performance and compatibility results.

### NAT-034 — Expose shared engine through CLI

Depends on NAT-019, NAT-023.

- [ ] Offer check, explicit fix to output, profile selection, JSON and manual dictionary installation.
- [ ] Compare GUI and CLI finding IDs and ranges. Test strict mode and invalid input.
- [ ] **Acceptance** — Document exit statuses and schema. No implicit overwrite or network use.
