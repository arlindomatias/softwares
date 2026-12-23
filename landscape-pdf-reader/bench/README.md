# Benchmark and test tools

| File | Purpose |
|---|---|
| `first_page.py` | Times a reader from launch to its first readable page |
| `interaction.py` | Times subtab switches, scrolling and selection |
| `network_check.py` | Fails if a program uses the network |
| `network_reader.txt` | Input script of that check for our reader |
| `make_fixture.py` | Writes the example paper `Methods.pdf` |
| `x11_input.py` | Sends real input to a program off screen |
| `off_screen.py` | Runs any program off screen |

They need Python 3.11 or newer and Linux. They use only the standard library.

Run the tests from this folder. They take about 35 seconds and open no window:

```bash
python3 -m unittest
```

## Example paper

```bash
python3 bench/make_fixture.py Methods.pdf --links
```

The bytes are the same on every run. Git ignores the PDF.
It has 84 pages, labelled 1 to 84. Every page shows its number in large type.

| Page | Content |
|---|---|
| 12 | The sample sentence, a link to Figure 4 and a citation link |
| 14 | "seasonal concentration gradient estimate", broken after "concentration" |
| 16 | Accented text |
| 28 | Figure 4, a line chart |
| 66 | Landscape page |
| 70 | Page with `/Rotate 90` |
| 80 to 84 | References. Entry 17 is on page 82 |

`--links` prints both links as JSON. Units are points from the top left of the page.

## Interaction benchmark

```bash
python3 bench/interaction.py --pdf Methods.pdf -- target/release/reader-desktop
python3 bench/interaction.py --display wayland --pdf Methods.pdf -- target/release/reader-desktop
```

It sets `READER_BENCH=interaction` and reads the lines defined in `agent-tasks.md`.
It reports median, p95 and maximum for subtab switches. The target is a p95 of 100 ms.
It reports the same for selections, with the same target.
A selection runs from mouse release to the panel frame with the new excerpt.
Builds before milestone 3 print no selection lines. The report then says `NOT MEASURED`.
It reports the share of frames within 16.7 ms. The target is 95%.
It also counts frames above 25 ms, which are lost frames at 60 Hz.

The run fails on a missing `done`, a wrong line count, any other output, a crash or a timeout.
A failed run has no statistics. The exit code is then 1.
A missed target is not a failed run. The text says `MISSED` and the exit code is 0.

- The private display is not the real desktop. KWin and Xwayland compose in software.
- On X11 the reader itself can still draw on the GPU.
- On Wayland the private KWin offers no GPU buffers here. The reader drew with llvmpipe.
- The JSON lists the GPU devices that the program held open.
- `--real-desktop` measures the user's desktop. It opens a window and prints a warning.
- Record the GPU clock for real desktop runs. A GPU that saves power loses frames in every program.

## Network check

```bash
python3 bench/network_check.py -- target/release/reader-desktop Methods.pdf
```

It runs the program on a private X11 display and sends real input.
`strace` records the socket calls of the program, its threads and its children.
The exit code is 0 without network use, else 1.

The default script is `network_reader.txt`. It selects and copies text on four pages.
It also switches subtabs and closes the reader. It needs `Methods.pdf` from `make_fixture.py`.
Each `copied` line proves that a selection worked. A moved button therefore fails the run.
Use `--script FILE` for another program. The script must end the program.

| Seen | Result |
|---|---|
| `connect`, `bind` or a send with an internet address | Fails. Loopback is marked |
| Any other family, such as Bluetooth | Fails |
| DNS on port 53, or through the sockets of systemd-resolved or Avahi | Fails |
| `xdg-open` | Fails. An empty stub runs in its place |
| `io_uring` | Fails, because it can hide connections |
| Local and netlink sockets | Allowed and listed |
| An internet socket without an address | Allowed and listed |
| A crash, a timeout or a failed script line | Fails, because the run is incomplete |

The positive control tries closed ports on this computer only:

```bash
python3 bench/network_check.py --script /dev/null -- python3 bench/network_stub.py connect
```

This must print `FAILED`. The modes `ipv6`, `thread`, `child`, `orphan` and `send` must fail too.

Limits:

- It proves only what the script did. Other buttons stay untested.
- It cannot see programs that already ran, such as the system D-Bus service.
  The report lists each local socket that could reach one.
- The private display has no portals. A portal could open a browser on a real desktop.
- A send on a connected socket is not counted again. Its `connect` already failed the run.
- A lookup through `nscd` counts as a local socket.
- Only an `xdg-open` found through `PATH` is replaced. Do not test buttons that open a browser.
- Programs run without setuid rights and a little slower.
- It covers X11 only.

The report has no typed text, page text or program arguments. Strings are cut from the trace.
The trace is deleted after the run.
It needs `strace` 6.6 or newer.

## Input driver

`x11_input.py` starts a private display and one program. It then runs a script:

```bash
python3 bench/x11_input.py --screens 2 -- target/debug/reader-desktop Methods.pdf <<'END'
wait "Control Panel"
wait V1
place V1 1300 40 900 820
focus V1
origin V1
click 400 300
wheel down 5
key Page_Down
sleep 1
shot screen.png
END
```

| Command | Effect |
|---|---|
| `wait TITLE [SECONDS]` | Wait for a window |
| `windows` | Print size, position and title of each window |
| `origin [TITLE]` | Count later coordinates from this window, or from the screen |
| `focus TITLE` | Raise a window and give it the keyboard |
| `place TITLE X Y [W H]` | Move and resize a window |
| `move X Y` | Move the pointer |
| `click X Y [left, middle or right]` | Click |
| `drag X1 Y1 X2 Y2` | Drag with the left button |
| `wheel up, down, left or right [N]` | Turn the wheel |
| `key ctrl+shift+Tab` | Press a key by its X keysym name |
| `type TEXT` | Type text, accents included |
| `sleep SECONDS` | Wait |
| `copied` | Expect text on the clipboard, then empty it. Needs `tkinter` |
| `shot FILE.png` | Save the whole screen |
| `exited [SECONDS]` | Expect the program to end with code 0 |

A title matches in full, or as a part that only one window has.
A failed command stops the script with exit code 1.

From Python:

```python
from x11_input import App

with App(["target/debug/reader-desktop", "Methods.pdf"], window="V1", screens=2) as app:
    viewer = app.window("V1")
    app.click(viewer.x + 400, viewer.y + 300, "right")
    app.shot("screen.png")
```

A click does not move the keyboard focus or raise a window. Use `focus` for that.
One screen has no window manager. New windows open at the top left, so use `place`.

Two screens are 1280x900 each, side by side. The second one starts at x 1280.
The private KWin places the windows and draws title bars.
Screenshots stack the windows without title bars.
Input works only on X11. Wayland programs get two screens but no input.

The driver never touches the desktop. It takes no display name on the command line.
It refuses the session's `DISPLAY` and `WAYLAND_DISPLAY`.
It also refuses any X server without the mark that `PrivateDisplay` sets.

## First page benchmark

`first_page.py` times a PDF reader from launch to its first readable page.

### Run

Time our reader with its own signal, off screen:

```bash
python3 bench/first_page.py --private-display --pdf paper.pdf \
  --evict target/release/reader-pdf-worker --evict vendor/pdfium/lib/libpdfium.so \
  -- target/release/reader-desktop
```

Without `--private-display` it measures the real desktop.
It then opens a window for every trial, and each one takes the keyboard focus.

Compare with Evince. Run both programs with the same detector:

```bash
python3 bench/first_page.py --detect pixels --pdf paper.pdf -- target/release/reader-desktop
python3 bench/first_page.py --detect pixels --page-area 247,52,436,544 --pdf paper.pdf \
  --env GSK_RENDERER=cairo --version-command "evince --version" -- evince
```

`--page-area` leaves out the toolbar and sidebar of Evince 49.
Check the area against the saved `page` image.

Run any other program off screen:

```bash
python3 bench/off_screen.py --wayland -- target/debug/examples/live_check paper.pdf
python3 bench/off_screen.py --timeout 5 --shot screen.png -- target/debug/reader-desktop paper.pdf
```

The PDF path is added after the command. The default is 30 warm and 30 cold trials.
Results go to `bench/results/`, which git ignores. Each run saves JSON with raw samples and a text summary.
The exit code is 1 if any trial failed or the PDF changed.

### Event detector

The harness sets `READER_BENCH=first-page` and starts the clock just before launch.
The program prints `{"event":"first_page"}` on one line, then exits with code 0.
The clock stops when that line arrives. This trusts the program to report honestly.

### Pixel detector

This works for any reader, Evince included. Nothing opens on your desktop.

1. A private `kwin_wayland --virtual` hosts a private Xwayland screen.
2. The program gets its own D-Bus, settings and data folders.
3. The harness opens a blank PDF with the same page sizes. It saves the settled window.
4. It opens the real PDF and saves the settled window again.
5. Pixels that differ are page ink. The other pixels around them are paper.
6. Each trial captures the screen until 90% of the ink and 90% of the paper match.

An empty window or a loading message does not match. Calibration stops if a blank page would pass.
Look at the saved `blank` and `page` images before trusting a run. Both must show the same layout.

Limits:

- The private screen is composed in software. Times are not desktop times.
- Our reader can still draw on the GPU there.
- Compare only pixel runs with pixel runs.
- Without `GSK_RENDERER=cairo`, Evince was still blank or loading after 4 seconds here.
- Portals, accessibility and the Evince daemon are absent.
- Each trial records its capture gap as `uncertainty_ms`.
- Evince picks its own zoom and window size. Match them in our reader first.
- The screen has no window manager. New windows can cover older ones.

It needs `kwin_wayland`, `Xwayland`, `dbus-daemon`, `libX11` and `pdfinfo`.
The input driver also needs `libXtst`.
The Ubuntu packages are `kwin-wayland`, `xwayland`, `dbus-daemon`, `libx11-6`, `libxtst6` and `poppler-utils`.

### Warm and cold runs

A warm run reads the files first and makes one untimed launch.

A cold run evicts the PDF, the program and every `--evict` file before each trial.
It uses `posix_fadvise` and needs no root. The JSON records the pages that stayed.
A trial fails if any page of the PDF stayed.

- For your own files, `mincore` gives the exact count.
- The kernel hides that count for files of other owners.
- A `preadv2` probe then gives an upper bound. The file is evicted again after it.

This is not a cold boot:

- Pages in use by other programs stay cached. Shared GTK libraries are an example.
- Libraries not passed with `--evict` stay cached.
- Directory entries, fonts, settings and shader caches stay warm.
- The disk may keep its own cache.
- If the command is a script, only its interpreter is evicted. Pass the script with `--evict`.

### Statistics

Percentiles use the nearest rank method. For 30 trials, p95 is the 29th smallest value.
Statistics cover successful trials only. The failure count is always shown beside them.

Memory is the largest sampled sum of resident memory in the process tree.
Samples are about 50 ms apart, so short peaks can be missed. Shared pages count once per process.

## Privacy

The home folder becomes `~` in results. User and host names are not collected.
Program error output is discarded, because it can contain paths.
Text you pass in options is saved.
