# Files, buffers and safe revision

[Plan](../PLANNING.md) · [Fixtures](TESTING.md)

## Three workflows

| Entry | Buffer | Write authority |
|---|---|---|
| Open file | One bound Document Editor | Save or Save As after validation |
| Quick Import | Detached plain text in the editor slot | Save As a new file only. Never overwrite the source, including through an alias. |
| Analyze | Independent reusable Quick Review | Explicit Replace original, Copy corrected text, Save As or Discard |

Quick Import reads the source to extract prose without launching its associated editor, binding it as a writable document or modifying it. Prompt before replacing dirty work. Save As from Quick Review must not displace the editor. With a second selection, offer Copy, Save As, Discard or Cancel if unsaved edits exist. Only one full document is open. A linked TeX project counts as one document.

Start empty by default. Opt-in restoration reopens the last saved path from disk, with no draft persistence. Handle missing files without repeated prompts. No autosave, durable undo history or recent-file collection. A close-to-tray action may retain unsaved work in memory. Prompt before actual exit or replacement.

## Quick Review as implemented

NAT-017 built this part. [Replace original](PLATFORM_INTEGRATION.md#replacement-as-implemented) came with NAT-018. Save As is not built.

- It is plain text in memory only.
- Nothing writes it to disk, settings or diagnostics.
- Add word stores only that word.
- Save, Save As, New and Open do nothing there.
- Copy corrected text copies the whole buffer.
- The clipboard is read only on your request.
- The selection is read once for each request. From the shortcut that is after the choice in the menu.
- New text replaces unedited or copied text at once.
- Otherwise a prompt offers Copy, Discard or Cancel.
- The new text waits for that answer.
- Newer text replaces the waiting one.
- Closing with edits asks the same question.
- Copy then keeps the window open for pasting.
- Discard removes the text and its history.
- The limit is the paste limit of 1 MiB.
- NUL and paragraph separators are refused.
- Incoming line endings are kept. Enter uses the most frequent.
- The Wayland clipboard library turns CRLF into LF. It does so for `text/plain` offers.

## Format release gates

| Format | Read and analyze | Direct save |
|---|---|---|
| TXT | Start with UTF-8, detect BOM and line endings. Warn about unsupported encodings. | Preserve untouched bytes, BOM, final newline and line endings. Never silently substitute invalid bytes. |
| Markdown | Parse prose by source ranges. Exclude code, URLs and markup. | Patch the source. Keep link destinations, fences, front matter and whitespace intact. |
| DOCX | Read original package parts and text runs. Quick Import can ship first. | Patch only verified ranges. Preserve styles, fonts, bold, italic, underline, subscript, superscript, lists, headings, tables, images, captions, equations, headers, footers, footnotes, endnotes, references, fields, relationships, comments and existing tracked revisions. |
| ODT | Project paragraphs, spans and tables from package XML. | Preserve styles, manifests, objects, fields, annotations and unchanged parts. Test in LibreOffice. |
| TeX | Analyze prose including textual heading arguments. Skip commands, labels, citation keys, references, comments, math and verbatim. | Patch source files individually with project-level recovery. Never invoke TeX or shell commands. |

## Preserving a manuscript

The [NAT-005 probe](STRUCTURED_DOCUMENTS_PROBE.md) records safe and blocked ranges on synthetic fixtures. It grants no production write support.

A DOCX word can span multiple runs. Build a projection from each visible interval to its XML part, node and intra-node positions. Keep opaque content including Zotero, Mendeley and EndNote field instructions and results outside editable ranges. For a split word, preserve identical styling or require an unambiguous run allocation. Block changes crossing protected fields, incompatible styles, unresolved revisions or unknown structure. Provide a reason and offer detached text review.

Keep the original package for standard editing. Preserve untouched parts byte-for-byte after decompression, including unknown parts. Compare semantic structure and relationships in changed XML. Do not rebuild a document from its extracted text. Digitally signed or encrypted documents require explicit support. Otherwise fail safely and explain. Never strip a signature silently.

Offer three DOCX outputs. Apply accepted edits while preserving earlier revisions, emit new insertions/deletions as Track Changes, or anchor suggestions as comments without changing body text. Allocate unique IDs and correct relationships. Never accept pre-existing changes implicitly. Validate with Word and LibreOffice, including citation refresh on synthetic documents. If a fixture fails, withhold that save path.

For TeX, resolve literal local `\input` and `\include` within a chosen root. Detect cycles, aliases, missing files and expansion limits. Skip dynamic paths. Map findings to file and range. Preview affected files, stage and validate all changes, back up all originals and keep a recovery record for partial failure. Never claim cross-file atomicity.

## Quick Import as implemented

NAT-023 built this part in `crates/nativefy-documents`. Import, Ctrl+U, reads TXT, Markdown, DOCX, ODT and TeX. Open does the same for OpenDocument files. It also does so for [Word files that cannot be edited in place](#word-files-as-implemented).

**Write authority.** The text has no file. Save asks for a name and suggests `NAME-text.txt`. Every file that was read is refused as a target. Links, hard links and other paths to it are refused too. This lasts until another document replaces the text. Plain text is never saved under a Word or OpenDocument name.

**Text.** Paragraphs, list items and table cells are apart by a blank line. No check reads across them. Footnotes and endnotes follow the text. Text boxes follow their paragraph. Formatting is not shown.

**Report.** The window counts what the text does not show. That covers images, objects, comments, deletions, hidden text, headers, symbols, code, linked files and TeX commands. Formulas, citations and references in TeX appear as `[math]`, `[cite]` and `[ref]`. Formulas in DOCX and ODT appear as `[math]`.

**DOCX.** Tracked insertions count as accepted and deletions are left out. Field results are shown, so formatted citations stay readable. Field codes are not shown. Hidden text is found only where a run sets it, not through a style.

**ODT.** The same rules. Encrypted files are refused.

**TeX.** Nothing is run or expanded. `\input` and `\include` are followed inside the folder of the chosen file only. Unknown commands are left out with their arguments and counted. Without a preamble the whole file is text.

**Limits.** A package holds 512 MB, 10,000 entries and 64 MB for each part read. XML may nest 200 levels. A DTD is refused, so no entity expands. A TeX project may hold 64 files and 4 MB. The text may hold 1 MiB. Pictures and macros are never read. Old `.doc` files and encrypted files get a clear refusal.

## Word files as implemented

NAT-024 built this part. Open edits a `.docx` in place. The window shows the same text as Quick Import, without formatting.

**What can change.** Words inside a paragraph of the body, a table cell, a link, a footnote or an endnote. Commented text can change too.

**What stays.** Every other text is shown but refuses edits, with a reason in the window. This covers fields such as Zotero citations, content controls, tracked insertions and runs with tracked formatting. It also covers text boxes, formulas, tabs, line breaks and unknown structure. Paragraphs cannot be added, joined or removed. Nothing is reported in these parts. Replace all skips them and says how many.

**Format of new text.** An edit is compared with the original by whole words. A corrected word keeps its format. New text takes the format of the text before it.

**Saving.** Only the bytes of changed text nodes are replaced. At times a node also gets the attribute that keeps its outer blanks. All other parts are copied still compressed. Then the result is checked before any file is touched:

- Both XML trees must match in elements, attributes and all other text.
- The changed nodes must hold exactly the expected text.
- The packages must match in names, order, sizes and checksums of all other parts.

If a check fails, nothing is saved. The [save protocol](#save-protocol) then applies as for text files, with backups. Undoing every edit and saving gives back the original bytes.

**Only imported.** Signed files, files with restricted editing, files over 64 MB and formats such as `.docm` or `.doc`. The window says why. Save As needs a name that ends in `.docx`.

**Track Changes.** Existing revisions stay as they are. Edits made here are not tracked, even if the file asks for it. The window says so. NAT-025 adds tracked output.

**Limits.** The file stays in memory while it is open. A paragraph rewritten over thousands of words is taken as one change. Its new text then takes the format at its start. Headers, footers and comments cannot be edited.

## Save protocol

1. Check identity and modification fingerprint since load. On conflict offer reload with dirty-work protection, Save As or cancel. Reject source aliases in detached import.
2. Serialize a sibling temporary file with restricted permissions. Flush, reopen, validate and check preserved content. Avoid following untrusted links.
3. Before overwriting, make a verified backup of the previous file, including for Save As over an existing target. Use a visible collision-safe backup path with equivalent access controls. Stop if backup fails.
4. Recheck the destination, use platform-supported atomic replacement where available and flush directory metadata as appropriate. On unsupported storage offer a separate copy. Keep the buffer dirty after any failure. Explain backup location and recovery.
5. Confirm success only after reopening and checking the committed result. Surface recovery options if verification fails. No-op saves should avoid unnecessary rewrites.

## TXT and Markdown as implemented

`crates/nativefy-documents` implements NAT-009. Linux only.

**Opening.** UTF-8 only, with or without a byte order mark. UTF-16, UTF-32, NUL bytes and invalid UTF-8 are refused. Nothing is substituted. The limit is 1 MiB, about 170,000 words. Only regular files open.

The separators U+001C to U+001E, U+0085 and U+2029 are also refused. The editor crashes on a line that mixes one with right-to-left text. Paste refuses them too.

**Text.** The buffer holds the file without its mark. Saving puts the mark back. Line endings are kept as they are. Enter and paste use the most frequent ending. A tie goes to the first one. New documents use LF.

**Fingerprint.** Device, inode and the full bytes. A changed modification time alone is not a conflict. On FUSE only the bytes count, because rclone changes inodes by itself.

**Links.** A symbolic link is followed when opening and in Save As. The link itself is never replaced. A link to nothing is refused. A link that appears at a bound location is a conflict. A file with several hard links opens but is never overwritten.

**Refused targets.** Read-only files, files of another user, folders, devices and existing files over 1 MiB.

**Access.** A replaced file keeps its permission bits, group, POSIX ACL and `user.` attributes. The save fails if they cannot be copied. New files are readable by the user only.

**Temporary file.** `.NAME.nativefy-tmp-XXXXXX` beside the target, mode 600. NAME is cut at 40 characters. It is removed after any failure. A crash can leave it behind. It may then hold the unsaved text. Nativefy never reads or deletes it.

**Backups.** `paper.md` is copied to `paper.backup-1.md`, then `-2` and so on. Every save that changes an existing file makes one. None is ever overwritten. After a confirmed save the ten newest are kept and older ones are deleted. The maintainer chose this limit on 2026-12-28. Each backup carries the attribute `user.nativefy.backup` with its modification time. Only an unedited file with that mark is deleted. Without attribute support no backup is deleted. Google Drive through rclone is such a place, so backups pile up there. A save with no change writes nothing. If the backup name is too long, the save stops.

**Conflicts.** A plain Save offers reload, Save As or cancel. Save As onto the changed file is still refused. A removed file can be saved again in its old place.

**Failures.** The buffer stays marked unsaved. The message names the backup, if one exists.

**Limits.** Another program can still write between the last check and the rename. The window is very short. The backup then holds the older content. Programs that keep the file open write to the replaced file. A power cut was not simulated.

**rclone.** Tried with version 1.60.1 over a local folder, with `--vfs-cache-mode writes` and `full`. It answers with an input error when asked for attributes. On FUSE that now means no attributes. It has no exclusive rename. A new file then takes its name with an empty file first. A crash in between leaves that empty file. A real cloud account was not tried. rclone uploads after the save, so a save does not mean the file is in the cloud.
