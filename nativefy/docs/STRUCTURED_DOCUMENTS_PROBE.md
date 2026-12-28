# Structured documents probe (NAT-005)

[Plan](../PLANNING.md) · [Document handling](DOCUMENT_HANDLING.md) · [Dependencies](DEPENDENCIES.md#structured-documents-probe)

**This experiment grants no production write support.** A "safe" range means safe in these synthetic fixtures. It is not a release gate. No shipped crate depends on `crates/nativefy-documents-probe`.

Run `cargo test -p nativefy-documents-probe`. Fixtures are in `crates/nativefy-documents-probe/fixtures`.

## Method

Each format is projected into ordered segments. A segment carries its part, source byte range, text and a safe or blocked state. One correction must fall inside safe segments of one group. A group ends at a style change or any other element. The first piece receives the replacement. Later pieces are cut. Only those source bytes are spliced. XML is never serialized again.

Unlisted structure is blocked. These are blocked in every format:

- Line breaks inside the range or control characters in the replacement.
- A combining mark or joiner at a range edge. This is not full grapheme segmentation.

The single correction tried was `recieved` to `received` in DOCX and ODT. TeX used `definately` to `definitely` in an included file.

## DOCX ranges

| Content | State | Reason |
|---|---|---|
| Plain text in a body paragraph | Safe | |
| Word split across runs with identical `w:rPr` | Safe | `proofErr` between runs is ignored |
| Word split across different run styles | Blocked | different run styles |
| Complex field instruction | Not visible | never edited |
| Complex field result, such as a citation | Blocked | field result |
| `fldSimple` result | Blocked | field result, no fixture |
| Tracked insertion | Blocked | unresolved tracked insertion |
| Tracked deletion | Not visible, blocks a crossing range | unresolved tracked deletion |
| Run with tracked formatting | Blocked | tracked formatting change, no fixture |
| Commented text | Blocked | commented text |
| Text around a comment range | Safe | a range may not cross the anchor |
| Equation | Blocked | equation |
| Unknown element and its text | Blocked | unknown structure |
| Tables, content controls, other body elements | Blocked | unknown structure, no fixture |
| Hyperlinks and bookmarks | Blocked or barrier | no fixture |
| Tabs, breaks, paragraph separators | Blocked | synthetic text |
| Comments, headers, footers, notes | Not projected | never edited |

## ODT ranges

| Content | State | Reason |
|---|---|---|
| Paragraph and heading text | Safe | |
| Table cell paragraph | Safe | |
| Word split across spans with identical style names | Safe | |
| Word split across different span styles | Blocked | different span styles |
| Text inside a named annotation range | Blocked | commented text |
| Annotation content | Not visible | never edited |
| Date field | Blocked | field or unknown element |
| Table formula result | Blocked | no fixture |
| Encoded spaces, tabs, breaks | Blocked | synthetic text, no fixture |
| Literal collapsible white space | Blocked | no fixture |
| Hyperlinks | Blocked | no fixture |
| Document with tracked changes | All blocked | no fixture |
| Headers, footers, master pages | Not projected | never edited |

Replacements with outer or double spaces are refused.

## TeX ranges

| Content | State | Reason |
|---|---|---|
| Body prose | Safe | |
| Argument of known text commands, such as `\section` and `\emph` | Safe | |
| Preamble, including `\title` there | Blocked | preamble |
| Citation keys | Blocked | citation key |
| Labels and references | Blocked | label or reference |
| Comments | Blocked | comment |
| Inline and display math, math environments | Blocked | math |
| `verbatim`, `lstlisting`, `minted`, `\verb` | Blocked | verbatim |
| Unknown macro with its arguments | Blocked | unknown macro |
| Unknown macro without arguments | Blocked to the end of group or paragraph | unknown macro |
| Unknown environment | Blocked | unknown environment, no fixture |
| Command starting with `if` | Blocked to the end of file | conditional, no fixture |
| Command names, braces, special characters | Blocked | markup |
| `\input` and `\include` | Blocked | include command |
| Text after `\end{document}` | Blocked | after end of document |

Include issues are reported and never followed: cycle, missing file, path outside the root, dynamic path and repeated file. Replacements with TeX special characters are refused.

## Invariant results

Checked on 2026-12-28, Ubuntu 26.04.1 x86_64. All 11 tests passed.

| Invariant | Result |
|---|---|
| Untouched package parts identical after decompression, including the unknown part | Pass, DOCX and ODT |
| Edited part equals the original with only the expected text changes | Pass |
| ZIP entry order preserved | Pass |
| ODT `mimetype` first, stored, without extra field | Pass |
| Original file on disk keeps its bytes | Pass, DOCX file and TeX tree. Bytes were compared, not hashes |
| Entities and non-ASCII text map to the right bytes | Pass, DOCX |
| TeX segments tile every loaded file | Pass |
| TeX copy differs only in the mapped bytes | Pass |
| Nothing outside the root read, including through links | Pass. A marker outside never appears |
| Include cycle ends | Pass |
| Nothing executed | No process is spawned by the code. A `\write18` marker file was not created |

Hostile inputs refused: oversized archive, too many entries, decompression bomb, four traversal names, duplicate names, a signature entry, a DTD with an external entity, deep nesting and malformed XML.

LibreOffice (snap) opened the original and edited DOCX and ODT headlessly with a temporary profile. Plain text export differed only in the corrected word. The export omits the equation and comments, so it does not check them. Layout, styles, comments and tracked changes were not inspected. To reproduce the files, run `cargo run -p nativefy-documents-probe --example emit -- <dir>`.

## Limits

- Archive 8 MiB, 256 entries, 32 MiB decompressed. XML nesting 64 and 200,000 nodes. DTDs are refused.
- TeX: 64 files, depth 16, 1 MiB per file, 4 MiB in total.
- These values are for the probe. They are not tuned for real manuscripts.
- Only UTF-8 is read.
- Root files are loaded whole. There is no parse time bound.
- TeX is a scanner, not a TeX engine. Category code changes and custom verbatim commands can mislead it. `\input` without braces is not followed or reported.
- A file replaced between the path check and the read is not detected.
- Encrypted DOCX is not a ZIP and fails to open. ODT encryption and signatures are refused by name, without fixtures for encryption.

## Open for NAT-023 to NAT-026

- Microsoft Word: not available. Reopening, citation refresh and layout are unchecked.
- T06: accept and reject of exported revisions is untested. No revision or comment output was built.
- T06: visual check of styles in native editors.
- T07: partial-failure recovery, staging, backups and multi-file writes.
- Save protocol, identity checks and atomic replacement.
- Real documents from Word, LibreOffice, Zotero, Mendeley and EndNote. Word adds elements such as `lastRenderedPageBreak`. These currently split a group.
- Tables, hyperlinks, content controls, headers, footers and notes.
- A minimal diff could allow some edits across different styles.
- Full grapheme segmentation.
- Document protection settings are ignored.
