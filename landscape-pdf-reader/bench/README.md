# First page benchmark

`first_page.py` times a PDF reader from launch to its first readable page.
It needs Python 3.11 or newer and Linux. It uses only the standard library.

## Run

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

Run the tests from this folder:

```bash
python3 -m unittest
```

The PDF path is added after the command. The default is 30 warm and 30 cold trials.
Results go to `bench/results/`, which git ignores. Each run saves JSON with raw samples and a text summary.
The exit code is 1 if any trial failed or the PDF changed.

## Event detector

The harness sets `READER_BENCH=first-page` and starts the clock just before launch.
The program prints `{"event":"first_page"}` on one line, then exits with code 0.
The clock stops when that line arrives. This trusts the program to report honestly.

## Pixel detector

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

- The private screen uses software rendering. Times are not desktop times.
- Compare only pixel runs with pixel runs.
- Without `GSK_RENDERER=cairo`, Evince was still blank or loading after 4 seconds here.
- Portals, accessibility and the Evince daemon are absent.
- Each trial records its capture gap as `uncertainty_ms`.
- Evince picks its own zoom and window size. Match them in our reader first.
- The screen has no window manager. New windows can cover older ones.

It needs `kwin_wayland`, `Xwayland`, `dbus-daemon`, `libX11` and `pdfinfo`.
The Ubuntu packages are `kwin-wayland`, `xwayland`, `dbus-daemon`, `libx11-6` and `poppler-utils`.

## Warm and cold runs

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

## Statistics

Percentiles use the nearest rank method. For 30 trials, p95 is the 29th smallest value.
Statistics cover successful trials only. The failure count is always shown beside them.

Memory is the largest sampled sum of resident memory in the process tree.
Samples are about 50 ms apart, so short peaks can be missed. Shared pages count once per process.

## Privacy

The home folder becomes `~` in results. User and host names are not collected.
Program error output is discarded, because it can contain paths.
Text you pass in options is saved.
