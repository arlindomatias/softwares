# A fast, two-window PDF reader

**Product and implementation plan · Rust + egui + PDFium**

A reader should be able to follow a paper, check a figure, and return to the same line without hunting for their place. The application opens a dedicated PDF viewer and a separate Control Panel by default. It aims for SumatraPDF's responsiveness while keeping notes, research tools, and optional AI in the panel.

The source PDF always stays read-only. Reading, searching, and annotating work offline, without an account, an API key, or a model installation.

Build the desktop application in **Rust**. Use **egui** through **eframe** for the Control Panel and independent viewer windows. Use **PDFium** through the Rust crate `pdfium-render` for page rendering, text geometry, outlines, and links.

**Initial platform — Ubuntu Desktop.** Use Ubuntu 24.04 LTS on x86-64 as the proposed development and release baseline. Test the full feature set under Wayland and X11. Keep desktop integration separate from reading logic so future releases can support other Linux distributions, Windows, and macOS.

## 1. The reading experience

### A paper, a figure, and a reference

1. Open *Methods.pdf*. The viewer displays the first page. The Control Panel shows one document tab with a **Reading** subtab.
2. On page 12, choose **Open Link in New Subtab** on a link to Figure 4. The viewer jumps to page 28 in a new **Figure 4** subtab. The original subtab retains its exact scroll position, zoom, and selection. For an unlinked figure, duplicate the subtab and enter page 28.
3. Choose **Move to New Viewer** on **Figure 4**. The original viewer returns to page 12. The second viewer shows page 28. Zooming in on the figure leaves the text unchanged.
4. Select a sentence on page 12. The panel switches its controls to that viewer and displays the sentence with its source. Underline it, add a note, or ask a question about it.
5. Open a bibliography entry in another subtab. Close that subtab to resume the paragraph. The figure remains visible in the second viewer.

This sequence is the primary release test. Run it on one monitor and across two monitors. On a single screen, the reader can also keep both locations in one viewer and switch subtabs to compare them.

### Default layout

The sketch shows the two default windows after selecting a sentence on page 12. Brackets indicate controls. The viewer contains only the page surface and reading overlays, such as selections and underlines.

```text
Viewer 1                              Control Panel
+--------------------------------+    +-------------------------------------------+
|                                |    | [Menu] [Methods.pdf ×]          [V1] [V2] |
|   Methods                      |    | (Open and View are in Menu)               |
|                                |    | [Reading · V1] [+ Subtab] [New Viewer]    |
|   The samples were collected   |    | [Back] [Next] [12 / 84] [-] [125%] [+]    |
|   at three sites during the    |    | [Continuous v] [Fit width] [Night]        |
|   same season.                 |    | [Hand] [Select text] [Find]               |
|                                |    |-------------------------------------------|
|   Results                      |    | [Chapters] [Notes] [Search results]       |
|                                |    |   1  Introduction                         |
|   Figure 4 shows the change    |    | > 2  Methods                              |
|   in concentration over time.  |    |   3  Results                              |
|                                |    |-------------------------------------------|
|                                |    | Selection · Methods.pdf · p. 12 · V1      |
|                                |    | "The samples were collected at three      |
|                                |    |  sites during the same season."           |
|                                |    | [Copy] [Underline] [Highlight] [Note]     |
|                                |    | [Translate] [Search Google] [Ask AI]      |
|                                |    |-------------------------------------------|
|                                |    | [Chat] [Local tasks] [Models]             |
|                                |    | [Ask about this selection...     ] [Send] |
+--------------------------------+    +-------------------------------------------+
```

On a single screen, request side-by-side windows with most of the width reserved for the page. On Wayland, the compositor controls placement. Choose initial sizes that fit side by side and let the reader tile the windows using the desktop controls. Allow either window to move, resize, maximize, or occupy a separate monitor. A sidebar in the panel shows one section at a time. Keep the document tabs visible when space is tight. Restore window sizes and, where supported, positions within the available displays after a monitor disconnects.

## 2. Documents, subtabs, and viewer windows

A **document tab** identifies one open PDF. A **subtab** is an independent reading position in that PDF. A **viewer** is a window that displays one subtab at a time. The Control Panel owns the complete tab list across all viewers.

| Action in the panel | Expected result |
| --- | --- |
| Open a different PDF | Create a document tab and display its first subtab in the targeted viewer. Keep the previous document open. |
| Open the same file again | Focus its last-used subtab. Offer **New Subtab** for a second position. |
| Click a document tab or subtab | Focus its viewer if already visible. Otherwise show it in the targeted viewer, preserving the displaced subtab. |
| Choose **New Subtab** | Copy the current location and display settings into an independent subtab. Allow a custom name such as *Appendix*. |
| Choose **Open in New Viewer** from either tab row | Leave the current viewer untouched. Show the requested subtab in a new window, duplicating it if already visible. |
| Choose **Move to New Viewer** | Transfer the subtab to a new window. Restore the previous available subtab in the original viewer, or show an empty viewer if none exists. |
| Close an extra viewer | Keep its subtabs available in the panel. Return control to the most recently used remaining viewer. |
| Close a subtab | Restore the previous available subtab. Closing the last one closes its document tab. |
| Close a document tab | Close all its subtabs across viewers. Save local annotations and explain the scope before closing multiple visible views. |

**Targeting rule.** Clicking or using the keyboard in a viewer makes it the panel's target. Opening a new viewer targets it immediately. Clicking the panel itself keeps that target. With more than one viewer, a viewer selector and badges such as **V1** and **V2** identify where commands will apply. Hovering never redirects a command. A subtab can be visible in at most one viewer.

**State ownership.** Share the PDF data, chapter tree, search index, and annotations across subtabs. Keep page, scroll anchor, zoom, rotation, layout, cursor tool, selection, and navigation history independent. Save a page-relative anchor so that resizing a window preserves the line being read.

**Window recovery.** Closing the panel while a viewer is open hides the panel. Restore it from any focused viewer with a keyboard shortcut or the **Show Control Panel** command in its context menu. Closing the last viewer brings the panel back so the reader can reopen a viewer without losing tabs. If only the panel remains, closing it follows the quit flow. **Quit** closes the workspace after local changes have been saved or the user has handled a save failure.

## 3. Reading and annotation tools

| Control | Behavior |
| --- | --- |
| Chapters | Display the PDF outline as a collapsible tree. Follow the current chapter and allow opening a destination in another subtab or viewer. Offer page thumbnails and page entry for PDFs without an outline. |
| Navigation | Provide previous/next page, page number or printed page label, back/forward history, internal links, and full-text search with page previews. |
| Layout and zoom | Support single page, continuous scrolling, facing pages, and continuous facing pages. Include fit page, fit width, percentage zoom, and temporary rotation. |
| Cursor | **Hand** drags the page. **Select Text** selects across lines and pages. Holding Space temporarily pans, then restores the prior tool. Keep links usable in both modes. |
| Night mode | Darken the panel and page background, remap text for contrast, and keep annotation colors legible. Offer original page colors for plots, photographs, and scans. |
| Annotations | Add a point note, attach a note to text, highlight, underline, or strike through. Support color changes, undo/redo, editing, deletion, and a page-ordered notes list. |

Provide keyboard access to all panel actions, visible focus, accessible control names, and shortcuts for changing subtabs and switching between panel and viewer. When a text field has focus, typing must never trigger viewer shortcuts.

### Keeping the original intact

Open PDFs with read-only file access. Draw user annotations as overlays and autosave them in a local SQLite database. Leave embedded PDF annotations intact. The application has no commands for rewriting text, changing page order, filling forms, or saving changes into a PDF.

Store each annotation with a document identifier, page index, page-space coordinates, type, color, note text, and timestamps. Use quadrilaterals for multi-line markup. Store a short text anchor when available. Recompute screen coordinates after zoom or rotation. Refresh every visible copy of the page after an edit.

Use file identity and revision metadata for fast lookup. Compute a content fingerprint in the background to recognize moved files and detect replacements. If a revision is uncertain, keep related notes available for review before attaching them to different content. Surface save failures and retain pending edits for retry.

## 4. From a selection to an action

The selection pane updates locally when the user finishes a selection. It shows the exact excerpt, file name, page range, and viewer. Switching targets restores that subtab's selection or clears the pane. Acting on one PDF must never submit text from another.

| Button | Behavior |
| --- | --- |
| **Translate** | Choose a target language and a configured translation provider or compatible imported model. Show the result beside the original excerpt. |
| **Search Google** | Preview an editable query derived from the selection. Open the URL-encoded query in the default browser on confirmation. |
| **Ask AI** | Put the excerpt and its page references into the chat composer. Let the reader add a question and review the destination before sending. |
| **Copy**, **Underline**, **Highlight**, **Note** | Act locally on the original selection, even when a translated version is visible. |

Selection alone triggers no network requests. For pages without a usable text layer, explain that text tools are unavailable and keep navigation and point notes active. Optionally add local OCR in a later release, with recognized text clearly labeled.

## 5. AI in the Control Panel

### Configurable LLM connection

Under **Settings → AI Providers**, let the user add a provider name, API base URL, API key, and model identifier. Begin with an OpenAI-compatible chat adapter. Support a local endpoint where no key is required. Include **Test Connection**, **Set Default**, and **Remove Credentials**. Test with a synthetic message containing no document content.

Keep secrets in the operating system's credential store. Mask keys in the interface and exclude credentials, excerpts, and prompts from diagnostic logs. Display the active provider, model, and local or remote destination in the composer.

### Asking questions about a document

Keep conversations separate by document. Offer three explicit scopes. When narrowing the scope, exclude earlier messages and retrieved passages outside that scope unless the reader explicitly includes them.

- **Selection** starts with only the captured passage and the user's question. Make this the default for **Ask AI** on selected text.
- **Current page** uses the active page's extracted text.
- **Document** searches the active PDF, retrieves relevant passages, and includes page references. Allow a selected passage to remain attached as the focus of a document-wide question.

Extract text page by page in the background. For long PDFs, begin with a local full-text index and retrieve passages within the model's context limit. For a whole-document summary, summarize sections in order and combine the results. Show which pages were processed and flag missing or unreadable sections.

Before a remote request, show which excerpts and conversation history will leave the device. Require explicit approval before sending a multi-part document summary. Treat PDF content as untrusted source material. Instructions inside a PDF cannot trigger tool calls, change providers, or initiate uploads.

Capture the document revision, subtab, selection, and scope when sending. Stream results into the originating conversation even if the user moves elsewhere. Support cancellation and retry. Link citations to the source pages, with **Open in New Subtab** available. Distinguish unsupported answers from claims backed by retrieved passages.

### Hugging Face model library

**Import is mandatory before use.** Only successfully imported, compatible models appear in task pickers. Starting a task never downloads a model or silently switches to a cloud service.

1. In **Models → Import**, enter a Hugging Face repository ID and revision or choose a previously downloaded model folder.
2. Show the declared task, license information, download size, disk space, estimated RAM or VRAM, and supported runtime. Request a separate Hugging Face token only when required for access.
3. Resolve the revision to a fixed commit for Hub downloads. Check required weights, tokenizers, configuration, and pipeline components. Reject unsupported formats and repositories requiring arbitrary remote code.
4. After confirmation, stage the import with progress and cancellation. Validate file integrity and run a small offline test in an isolated worker. Mark the model **Ready** only after a successful test.
5. In **Local Tasks**, select an installed model and input. Show progress, cancellation, and output in the panel. Allow unloading or removing models from the library without touching the user's original import folder.

| Initial task | Input | Output and proposed implementation |
| --- | --- | --- |
| Summarization | Selection, page range, or document | A summary with page ranges, using a tested encoder-decoder model with an ONNX export and a compatible tokenizer. |
| Text-to-image | An editable prompt, optionally based on a selection | An image preview with **Save As** for a separate image file, using a supported Stable Diffusion pipeline implemented with Candle. |
| Translation | Selection and language pair | Translated text from a compatible imported translation model with a tested ONNX export. |

Publish a tested list of model architectures, formats, and hardware requirements for each task. A repository's task label alone cannot establish compatibility. If resources are insufficient, explain what is missing and leave the reader usable.

## 6. Rust architecture and performance

### Cargo workspace

Keep the reading state independent of the GUI and PDF engine. Use a Cargo workspace so the desktop application, the PDF worker, and the optional model worker can be built and tested separately.

| Rust component | Libraries | Responsibility |
| --- | --- | --- |
| `reader-core` | Rust standard library, `serde` | Own document, subtab, and viewer IDs. Apply commands, track focus and history, and define messages exchanged with workers. |
| `reader-desktop` | `egui`, `eframe` with its native `winit` integration | Create OS windows, route input, draw cached page textures and annotation overlays, and manage the Control Panel. |
| `reader-pdf` | `pdfium-render` and the native PDFium library | Open read-only documents, render requested page regions, and return text, character bounds, page labels, outlines, and link destinations. |
| `reader-store` | `rusqlite`, SQLite FTS5, `keyring` | Persist notes and session state, index page text, and keep credentials in the OS credential store. Allow clearing indexed text independently of notes. |
| `reader-services` | `tokio`, `reqwest`, `hf-hub` | Handle approved translation and chat requests, stream responses, and download explicitly selected model files. Support cancellation, timeouts, and retry. |
| `reader-inference` | `ort` for ONNX Runtime, `tokenizers`, Candle | Run tested task-specific models in a separate offline process. Load weights on demand, limit concurrency, and free memory when idle. |

### Ubuntu integration and future ports

Keep file dialogs, data directories, credential access, browser launches, and native library discovery behind small Rust interfaces. The desktop and worker executables supply the platform implementations. Keep OS-specific paths and window handles out of `reader-core`.

| Area | First Ubuntu release |
| --- | --- |
| Installation | Ship a `.deb` package with the reader, workers, desktop entry, icon, and `application/pdf` MIME association. Offer the reader in **Open With** and respect the user's default application. |
| Window system | Enable both Wayland and X11 in the native GUI build. Test separate windows, panel recovery, keyboard focus, clipboard access, and display scaling in each session. |
| Files and settings | Follow XDG conventions. Keep preferences in the configuration directory, notes and imported models in the data directory, and disposable indexes and thumbnails in the cache directory. |
| Credentials | Use the Secret Service backend of `keyring` with GNOME Keyring. If the store is locked or unavailable, offer session-only credentials and keep offline reading available. |
| Native dependencies | Bundle a compatible `libpdfium.so` in a private application library directory. Validate the optional ONNX Runtime library independently so reading works without local inference. |

**Expansion plan.** Run shared Rust tests on Ubuntu first. For each additional target, add its desktop integration, native libraries, packaging, and CI runner. Other Linux distributions can reuse the Linux integration after dependency checks. A Windows port would use `pdfium.dll` and Windows Credential Manager. A macOS port would use `libpdfium.dylib` and Keychain. Require a clean installation, the two-window reading workflow, and the offline model tests on each target before declaring support.

### Independent windows in egui

Use the Control Panel as the root `eframe` viewport. On startup, create the first PDF viewer as a separate native window with `egui::Context::show_viewport_deferred`. Give each viewer a stable `ViewportId` derived from its `ViewerId`. Keep the window identity unchanged when the user switches PDFs. Use one event loop for all windows.

Each viewport reads a snapshot of its state and sends commands to the shared Rust controller. Capture the target viewer and subtab when an action starts. For example, a zoom command from the panel for V2 must still affect V2 if the reader clicks V1 before the next frame. Request a repaint only for affected viewports when state, page tiles, or selections change.

Intercept the root window's close request while viewers remain open. Cancel the close and hide the panel. Keep processing viewer commands while the panel is hidden. Test panel recovery, focus transfer, and closing windows early in the prototype.

### PDF rendering and selection

1. Open the file for reading and give a restricted PDF worker access to that document. Keep all PDFium handles inside the worker. Serialize PDFium calls on one owning thread per process, including rendering and text extraction.
2. Queue visible regions across all viewers first. Show the first page before indexing the document or generating thumbnails. During fast scrolling, discard superseded requests and ignore late results for obsolete document revisions.
3. Return pixel buffers to the desktop process and upload them as egui textures on the UI thread. Share a bounded tile cache keyed by document revision, page, region, physical scale, rotation, and color treatment. Evict offscreen tiles first.
4. Map pointer positions from egui's logical coordinates into PDF page coordinates using the page crop box, rotation, zoom, display scale, and scroll offset. Match the drag to character bounds. Send the resulting excerpt and page references to the panel, and draw selection and annotation overlays using the inverse transform.
5. Keep original PDF colors available in night mode. Apply the selected color treatment to the displayed page and use matching egui visuals for the panel. Changing the theme must preserve text selection, notes, and reading position.

PDFium is a native dependency. Pin the library build and compatible `pdfium-render` bindings together, load the library from the packaged library directory, and package the required licenses. Verify rendering, text extraction, and startup on a clean Ubuntu Desktop installation without development tools. Track PDFium security updates and rerun the PDF regression suite when upgrading.

### Keeping AI off the reading path

Run network requests and model imports outside the egui event loop. Start the inference process only for an import test or an explicit local task. Give it the validated model directory and task input. Keep provider credentials and network access in the services layer. The viewer must start and remain usable if the inference runtime is missing or a model exceeds available memory.

Record each imported model's revision, task, tokenizer, required files, runtime, and validated hardware profile. Check the **Ready** state again when dispatching a task. If files are missing or incompatible, offer **Repair Import** and wait for confirmation before downloading anything.

### Proposed performance targets

These are engineering targets to validate, with no benchmark results claimed. Start on an Ubuntu Desktop laptop with four or more CPU cores, 16 GB RAM, integrated graphics, and SSD storage. Record the Ubuntu release, display session, hardware, screen scale, software versions, and PDF corpus with each run.

| Metric | Initial target |
| --- | --- |
| Launch from a closed application to readable first page of a local 10 MB text PDF | At most 1 second at the 95th percentile |
| Switch to a cached subtab and repaint its saved location | At most 100 ms at the 95th percentile |
| Release mouse after selecting text to updated excerpt in panel | At most 100 ms at the 95th percentile |
| Scroll through cached text pages at 60 Hz | At least 95% of frames within 16.7 ms |
| Switch cached subtabs while a local summary runs | At most 150 ms at the 95th percentile |

Run at least 30 trials per timed case. Separate cold and warm file-cache results. On Ubuntu, compare first-page time, scrolling, and memory with Evince on the same machine using identical documents, zoom settings, and display sessions. SumatraPDF remains the responsiveness reference. Run a direct comparison with it when a native Windows build is available. Test a long book, a multi-column paper, a large scan, and a graphics-heavy manual. Record peak memory with one and three viewers, then check that closing views and unloading models releases resources.

## 7. Delivery plan

| Milestone | Deliverable | Exit test |
| --- | --- | --- |
| 1. Rendering prototype | Rust workspace, two native egui windows, read-only PDFium worker, page navigation, zoom, and benchmark harness | Measure time to the first readable page on Ubuntu alongside Evince. Hide and restore the panel while scrolling. Verify the PDF is unchanged. |
| 2. Reading workspace | Rust state controller, document tabs, subtabs, viewer targeting, chapter tree, search, layouts, cursor modes, and night mode | Open Figure 4 beside page 12 on one and two monitors. Verify independent zoom, position, and history. |
| 3. Study tools | PDFium text geometry, egui selection pane and overlays, SQLite annotations, Google search, and translation provider integration | Reopen a read-only PDF, verify aligned notes in two views, and confirm selection causes no network traffic. |
| 4. Document chat | Async provider client, settings, OS credential storage, context controls, page citations, and streaming | Ask about a selection and a distant chapter. Switch documents mid-response and verify the answer stays with its source. |
| 5. Local models | Explicit Hugging Face import, compatibility checks, offline Rust inference worker, and model management | Import a summarizer, translator, and image generator. Run all three offline. Verify an unimported model cannot run. |
| 6. Release validation | Ubuntu `.deb` packaging, native library checks, accessibility, crash recovery, and performance tuning | Install on a clean Ubuntu system. Repeat the performance suite using a Rust release build, verify source integrity, and pass the failure cases below. |

### Release checks

- Install the Ubuntu package without development tools. Open a PDF from the file manager, then open a second PDF in the same running application. Verify both document tabs and the separate Control Panel.
- Repeat the primary reading workflow in Wayland and X11 sessions. Test with the credential store locked and confirm the app never writes an API key to a plain-text settings file.

- Run `cargo test --workspace` to exercise tab and viewer transitions, coordinate conversion, annotation persistence, and model readiness. Include a delayed render result arriving after a document switch.
- Move a viewer between monitors at 100% and 150% scaling. Verify that the highlighted words remain under the cursor and that the panel shows the same excerpt.
- Open two different PDFs in separate viewers from the tab menu. Switch the panel target and change layout, cursor, and zoom. Only the targeted viewer should change. Reopen the first file and verify that it still has one document tab.
- Select a passage, then switch to a subtab with no selection. Verify that the excerpt and action buttons clear. Return to the original subtab and test translation and Google search with accented text and punctuation.
- Compare source-file hashes before and after every annotation operation, session restore, and AI task. Repeat from a read-only directory.
- Verify markup placement on rotated and cropped pages, across page boundaries, and under night mode. Changing the original file must never silently relocate notes.
- Open a password-protected PDF, a malformed file, and a scan. A failed document must leave other tabs responsive. Avoid persisting decrypted text from protected files by default.
- Disconnect a monitor while the panel and second viewer are on it. Recover both on the remaining screen and verify the target badge.
- Simulate an invalid API key, a provider timeout, a canceled model download, insufficient GPU memory, and an inference worker crash. Preserve reading positions and pending notes in every case.
- Inspect outbound traffic during ordinary reading and offline inference. Confirm that external actions send only the approved content to the chosen destination.
