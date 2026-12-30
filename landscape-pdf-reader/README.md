<img src="landscape.svg" alt="" width="96">

# Landscape PDF Reader

A fast PDF reader for Linux and Windows with two windows. One window shows only the page. The other, the Control Panel, holds the tabs, tools, notes and chat. Its sidebar switches between chapters, pages, notes, search results and chat.

The reader never changes your PDFs. Reading, search and notes work offline.

## Features

- **Two or more windows.** Read the text in one and keep a figure open in another.
- **Subtabs.** Each one keeps its own page, zoom, selection and history in the same PDF.
- **Page layouts.** Single, continuous, facing and continuous facing pages, with rotation.
- **Night mode.** Dark pages, or a dark panel with the original page colors.
- **Navigation.** Chapters, thumbnails, links, history and full-text search.
- **Session.** The next start opens the same documents at the same pages.
- **Notes.** Highlight, underline, strike out and point notes, with undo and redo.
- **Translation.** DeepL translates the selected text.
- **Chat.** Ask about a selection, a page or the whole document. Answers link to the pages.

## Install on Linux

You need Linux on x86-64, a C compiler, `curl` and [rustup](https://rustup.rs). It was tested on Ubuntu 26.04 with KDE Plasma.

```bash
sudo apt install build-essential curl
git clone https://github.com/arlindomatias/softwares.git
cd softwares/landscape-pdf-reader
scripts/fetch-pdfium.sh
cargo build --release --workspace
scripts/install-desktop.sh
```

The last command adds the reader to the application menu and to **Open With** for PDFs in the file manager. It does not change your default PDF program. The menu entry opens the program in this folder. Run the command again if you move the folder.

You can also start it from a terminal:

```bash
target/release/reader-desktop file.pdf
```

If the reader already runs, the file opens there as a tab.

## Build a package for Ubuntu

The package works on Ubuntu 24.04 and newer. Build it on Ubuntu 24.04, because one from a newer system does not start there.

```bash
sudo apt install build-essential curl git python3 desktop-file-utils
scripts/build-deb.sh
sudo apt install ./target/deb/landscape-pdf-reader_0.1.3_amd64.deb
```

It adds the reader to the menu and to **Open With**. Your default PDF program stays the same. Removing the package keeps your notes.

If you ran `scripts/install-desktop.sh` before, delete `~/.local/share/applications/landscape-pdf-reader.desktop`. Otherwise the menu still opens the program in this folder.

## Build for Windows

GitHub builds the program for 64-bit Windows. You need no Windows computer.

1. Open **Actions** and choose **Build Landscape PDF Reader**.
2. Click **Run workflow**. Tick the box to also publish a GitHub release.
3. When it ends, download one of these from the page of the run.
   - `landscape-pdf-reader-windows-setup` is the installer. Extract it and open it.
   - `landscape-pdf-reader-windows-x64` needs no installation. Extract the folder and open `Landscape PDF Reader.exe`. Keep its files together.

The installer needs no administrator. It adds the reader to the Start menu and to **Open With**. Your default PDF program stays the same. Removing the reader keeps your notes.

Windows can warn about an unknown publisher, because the program is not signed.

## Shortcuts

| Keys | Action |
|---|---|
| `Ctrl+O` | Open a PDF |
| `Ctrl+F` | Find |
| `F3`, `Shift+F3` | Next or previous match |
| `Ctrl+T`, `Ctrl+W` | New subtab, close subtab |
| `Ctrl+Tab`, `Ctrl+Shift+Tab` | Next or previous subtab |
| `Alt+Left`, `Alt+Right` | Back, forward |
| `F6` | Switch between the windows |
| `Ctrl+H` | Hide or show the Control Panel |
| `F11` | Full screen of the page, on and off. `Esc` leaves it too |
| `Left`, `Right` | Previous or next page. A page wider than the window moves sideways first |
| `Up`, `Down` | Scroll. With `Shift`, 5 times faster |
| Mouse wheel | Scroll. With `Shift`, 2 times faster. With `Alt`, sideways |
| `Ctrl+Plus`, `Ctrl+Minus` | Zoom |
| `Ctrl+0`, `Ctrl+1`, `Ctrl+2` | Fit page, 100%, fit width |
| `Ctrl+R` | Rotate |
| `Ctrl+I` | Switch between day and night |
| `Ctrl+M` | Switch between Hand and Select Text |
| `Ctrl+Z`, `Ctrl+Shift+Z` | Undo, redo |
| `Ctrl+Q` | Quit |

Hold `Space` to drag the page while you select text.

Hold `Ctrl` and click to follow a link. Links to the web open in your browser. The address shows when the pointer rests on the link.

**Menu > Open** opens a PDF. **Menu > View** has the page modes, the fits, **Rotate**, and day and night. The tabs of the open PDFs are beside **Menu**. When they do not fit, drag the bar below them or turn the mouse wheel over them. Drag a tab to change the order. **Move Left** and **Move Right** in the menu of a tab do the same. The reader keeps the order for the next start.

**Menu > Navigation** has **New Viewer** and the subtab commands. The panel shows the subtabs and the viewers only when there is more than one.

**Menu > Shortcuts** lists every shortcut. **Menu > Document Properties** shows the title, the author and the dates of the PDF.

**Menu > Settings** changes the speed of `Shift` with an arrow and of `Shift` with the mouse wheel. It also shows the scroll bar.

## Online services

Translation and chat are optional. Each needs your own API key, except a model on your computer.

| Use | Services |
|---|---|
| Translation | DeepL |
| Chat | Gemini, OpenAI, Claude, Ollama, or another address with the OpenAI chat format |

- Selecting text sends nothing.
- The panel shows what will be sent, and to whom. You send it with a button.
- Keys stay in the password store of the system.
- With a free Gemini or DeepL key, the service may keep and use your text.

## Your data

| Content | Linux | Windows |
|---|---|---|
| Notes | `~/.local/share/landscape-pdf-reader/notes.sqlite` | `%LOCALAPPDATA%\landscape-pdf-reader\notes.sqlite` |
| Open tabs and positions | `~/.local/share/landscape-pdf-reader/session.json` | `%LOCALAPPDATA%\landscape-pdf-reader\session.json` |
| Settings | `~/.config/landscape-pdf-reader/settings.json` | `%APPDATA%\landscape-pdf-reader\settings.json` |
| Chat settings, without keys | `~/.config/landscape-pdf-reader/chat.json` | `%APPDATA%\landscape-pdf-reader\chat.json` |

The password of a PDF is never stored. The reader asks again at each start.

Conversations are not stored. They end when the document closes.

## Limits

- In a PDF with a password, marks keep their place but not their text. Its subtabs lose their names at the next start.
- Scanned pages have no text to select, search or send.
- Only the first running reader keeps its open tabs. One started without a file beside it is empty.
- Local models for summaries, translation and images are planned, but on hold.
- The Windows version passed automatic tests only. Nobody used it on a real computer yet.

## Development

```bash
cargo build --workspace
cargo test --workspace
cargo clippy --workspace --all-targets
```

| Folder | Content |
|---|---|
| `crates/reader-core` | State, commands and messages, without interface code |
| `crates/reader-desktop` | Windows, input and Control Panel |
| `crates/reader-pdf` | Separate process that reads PDFs with PDFium |
| `crates/reader-store` | Notes in SQLite |
| `crates/reader-services` | Translation, chat and keys |
| `bench` | Benchmarks and window tests off screen |

- [Plan](landscape-pdf-reader-plan.md) and [task list](agent-tasks.md)
- [Pinned versions](versions.md)
- Test results: [reading prototype](milestone-1.md), [workspace](milestone-2.md), [study tools](milestone-3.md), [chat](milestone-4.md), [release checks](milestone-6.md)

## License

[MIT](../LICENSE)
