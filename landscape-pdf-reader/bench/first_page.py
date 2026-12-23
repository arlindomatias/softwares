#!/usr/bin/env python3
"""Time a PDF reader from launch to its first readable page. See README.md."""
import argparse
import contextlib
import ctypes
import hashlib
import json
import math
import mmap
import os
import platform
import select
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import zlib
from datetime import datetime, timezone
from pathlib import Path

HOME = str(Path.home())
PAGE = mmap.PAGESIZE
WIDTH, HEIGHT = 1280, 900
TOLERANCE = 32  # largest difference per color channel that still counts as equal
PRIVATE_MARK = b"_READER_BENCH_PRIVATE"
SAMPLES = 2000  # ink pixels, and paper pixels, compared in every capture


class BenchError(Exception):
    pass


# Statistics

def percentile(values, p):
    """Nearest rank: the smallest value with at least p% of the values at or below it."""
    ordered = sorted(values)
    return ordered[max(1, math.ceil(p / 100 * len(ordered))) - 1]


def summarize(trials):
    good = [t["ms"] for t in trials if t["error"] is None]
    summary = {"n": len(trials), "failures": len(trials) - len(good)}
    if good:
        summary |= {
            "min_ms": min(good),
            "median_ms": statistics.median(good),
            "p95_ms": percentile(good, 95),
            "max_ms": max(good),
        }
        memory = [t["peak_rss_kib"] for t in trials if t["error"] is None and t["peak_rss_kib"]]
        if memory:
            summary["max_peak_rss_kib"] = max(memory)
    return summary


# File cache

def sha256(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def mincore_pages(fd, size):
    libc = ctypes.CDLL(None, use_errno=True)
    libc.mmap.restype = ctypes.c_void_p
    libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int,
                          ctypes.c_int, ctypes.c_long]
    libc.mincore.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p]
    libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    address = libc.mmap(None, size, mmap.PROT_READ, mmap.MAP_SHARED, fd, 0)
    if address == ctypes.c_void_p(-1).value:
        raise OSError(ctypes.get_errno(), "mmap failed")
    vector = ctypes.create_string_buffer(math.ceil(size / PAGE))
    status = libc.mincore(address, size, vector)
    libc.munmap(address, size)
    if status:
        raise OSError(ctypes.get_errno(), "mincore failed")
    return sum(byte & 1 for byte in vector.raw)


def nowait_pages(fd, size):
    os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_RANDOM)
    count, buffer = 0, bytearray(1)
    for offset in range(0, size, PAGE):
        try:
            count += os.preadv(fd, [buffer], offset, os.RWF_NOWAIT)
        except BlockingIOError:
            pass
    return count


def evict(path):
    """Drop a file from the page cache and report the pages that stayed."""
    size = os.path.getsize(path)
    owned = os.stat(path).st_uid == os.geteuid()
    fd = os.open(path, os.O_RDONLY)
    try:
        if owned:
            os.fsync(fd)
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
        if owned:
            left = mincore_pages(fd, size)
        else:
            # The kernel hides mincore data for files of other owners.
            # This probe loads pages, so evict again after it.
            left = nowait_pages(fd, size)
            time.sleep(0.05)
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    finally:
        os.close(fd)
    return {"file": path, "pages": math.ceil(size / PAGE), "resident_after": left,
            "check": "mincore" if owned else "nowait upper bound"}


def warm(paths):
    for path in paths:
        with open(path, "rb") as file:
            while file.read(1 << 20):
                pass


# Processes

def tree(pid):
    pids = [pid]
    for parent in pids:
        with contextlib.suppress(OSError):
            for task in os.listdir(f"/proc/{parent}/task"):
                pids += map(int, Path(f"/proc/{parent}/task/{task}/children").read_text().split())
    return pids


def tree_rss_kib(pid):
    pages = 0
    for member in tree(pid):
        with contextlib.suppress(OSError):
            pages += int(Path(f"/proc/{member}/statm").read_text().split()[1])
    return pages * PAGE // 1024


def stop(process):
    # The trial leads its own process group, so this reaches only its children.
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()
    if process.stdout:
        process.stdout.close()


def spawn(command, env, stdout):
    return subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=stdout,
                            stderr=subprocess.DEVNULL, start_new_session=True)


def result(start, end=None, error=None, rss=0, **extra):
    ms = None if end is None else (end - start) / 1e6
    return {"ms": ms, "error": error, "start_ns": start, "peak_rss_kib": rss, **extra}


def is_event(line):
    try:
        return json.loads(line) == {"event": "first_page"}
    except ValueError:
        return False


def event_trial(command, env, timeout):
    """Wait for the readiness line on stdout, then for exit code 0."""
    start = time.monotonic_ns()
    deadline = start + int(timeout * 1e9)
    try:
        process = spawn(command, env | {"READER_BENCH": "first-page"}, subprocess.PIPE)
    except OSError as error:
        return result(start, error=f"spawn failed: {error.strerror}")
    seen, pending, rss = None, b"", 0
    try:
        while True:
            left = (deadline - time.monotonic_ns()) / 1e9
            if left <= 0:
                state = "exit" if seen else "first_page event"
                return result(start, error=f"timeout waiting for {state}", rss=rss)
            ready = select.select([process.stdout], [], [], min(left, 0.05))[0]
            now = time.monotonic_ns()
            rss = max(rss, tree_rss_kib(process.pid))
            if not ready:
                continue
            chunk = os.read(process.stdout.fileno(), 65536)
            if not chunk:
                break
            *lines, pending = (pending + chunk).split(b"\n")
            if seen is None and any(map(is_event, lines)):
                seen = now
        try:
            code = process.wait(max(0, (deadline - time.monotonic_ns()) / 1e9))
        except subprocess.TimeoutExpired:
            return result(start, error="timeout waiting for exit", rss=rss)
        if code:
            return result(start, error=f"exit code {code}", rss=rss)
        if seen is None:
            return result(start, error="exited without first_page event", rss=rss)
        return result(start, seen, rss=rss)
    finally:
        stop(process)


# Private display and pixel detection

class XImage(ctypes.Structure):
    _fields_ = [(name, ctypes.c_int) for name in ("width", "height", "xoffset", "format")] + [
        ("data", ctypes.c_void_p)] + [(name, ctypes.c_int) for name in (
            "byte_order", "bitmap_unit", "bitmap_bit_order", "bitmap_pad", "depth",
            "bytes_per_line", "bits_per_pixel")]


BUS_CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:dir={}</listen>
<policy context="default"><allow send_destination="*" eavesdrop="true"/>
<allow eavesdrop="true"/><allow own="*"/></policy></busconfig>"""


class PrivateDisplay:
    """An off-screen X display with its own D-Bus, settings and data folders.

    One screen is a plain X server without a window manager. With more screens
    the private KWin runs the X server and manages the windows.
    """

    def __init__(self, screens=1):
        self.screens = screens
        self.width, self.height = WIDTH * screens, HEIGHT

    def __enter__(self):
        for tool in ("kwin_wayland", "Xwayland", "dbus-daemon"):
            if not shutil.which(tool):
                raise BenchError(f"the private display needs {tool}")
        self.processes = []
        self.folder = tempfile.TemporaryDirectory(prefix="reader-bench-")
        try:
            self.start(Path(self.folder.name))
        except BaseException:
            self.__exit__()
            raise
        return self

    def start(self, root):
        env = {k: v for k, v in os.environ.items() if k not in (
            "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_SESSION_ID", "DBUS_SESSION_BUS_ADDRESS")}
        for name in ("RUNTIME_DIR", "CONFIG_HOME", "DATA_HOME", "CACHE_HOME", "STATE_HOME"):
            (root / name).mkdir(mode=0o700)
            env[f"XDG_{name}"] = str(root / name)
        env |= {"GSETTINGS_BACKEND": "memory", "XDG_SESSION_TYPE": "x11", "GDK_BACKEND": "x11"}
        runtime = root / "RUNTIME_DIR"
        # No service folders: nothing can start portals or other desktop services.
        (root / "bus.conf").write_text(BUS_CONFIG.format(runtime))
        bus = self.launch(["dbus-daemon", f"--config-file={root}/bus.conf", "--nofork",
                           "--print-address"], env, stdout=subprocess.PIPE)
        env["DBUS_SESSION_BUS_ADDRESS"] = bus.stdout.readline().decode().strip()
        managed = []
        if self.screens > 1:
            managed = ["--output-count", str(self.screens), "--xwayland",
                       f"sh -c 'echo $DISPLAY > {root}/number'"]
        self.launch(["kwin_wayland", "--virtual", "--width", str(WIDTH), "--height", str(HEIGHT),
                     "--socket", "bench", "--no-lockscreen", "--no-global-shortcuts", *managed], env)
        deadline = time.monotonic() + 15
        while not (runtime / "bench").exists():
            if time.monotonic() > deadline:
                raise BenchError("the private compositor did not start")
            time.sleep(0.05)
        number = self.managed_number(root / "number") if managed else self.plain_number(env)
        if not number:
            raise BenchError("the private X server did not start")
        self.env = env | {"DISPLAY": f":{number}"}
        x11 = self.x11 = ctypes.CDLL("libX11.so.6")
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XDefaultRootWindow.restype = ctypes.c_ulong
        x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        x11.XGetImage.restype = ctypes.POINTER(XImage)
        x11.XGetImage.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_uint, ctypes.c_uint, ctypes.c_ulong, ctypes.c_int]
        x11.XDestroyImage.argtypes = [ctypes.POINTER(XImage)]
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self.display = x11.XOpenDisplay(f":{number}".encode())
        if not self.display:
            raise BenchError("cannot connect to the private X server")
        # x11_input.py sends input only to a server that carries this mark.
        x11.XInternAtom.restype = ctypes.c_ulong
        x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        x11.XChangeProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
                                        ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_char_p, ctypes.c_int]
        x11.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        mark = x11.XInternAtom(self.display, PRIVATE_MARK, 0)
        x11.XChangeProperty(self.display, x11.XDefaultRootWindow(self.display), mark, 31, 8, 0,
                            b"1", 1)
        x11.XSync(self.display, 0)

    def plain_number(self, env):
        read, write = os.pipe()
        self.launch(["Xwayland", "-geometry", f"{WIDTH}x{HEIGHT}", "-displayfd", str(write)],
                    env | {"WAYLAND_DISPLAY": "bench"}, pass_fds=[write])
        os.close(write)
        number = os.read(read, 16).decode().strip() if select.select([read], [], [], 15)[0] else ""
        os.close(read)
        return number

    def managed_number(self, path):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if path.exists() and path.read_text().endswith("\n"):
                return path.read_text().strip().lstrip(":")
            time.sleep(0.05)
        return ""

    def wayland_env(self):
        env = self.env | {"WAYLAND_DISPLAY": "bench", "XDG_SESSION_TYPE": "wayland",
                          "GDK_BACKEND": "wayland"}
        del env["DISPLAY"]
        return env

    def launch(self, command, env, stdout=subprocess.DEVNULL, **options):
        process = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=stdout,
                                   stderr=subprocess.DEVNULL, **options)
        self.processes.append(process)
        return process

    def __exit__(self, *_):
        if getattr(self, "display", None):
            self.x11.XCloseDisplay(self.display)
        for process in reversed(self.processes):
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            if process.stdout:
                process.stdout.close()
        self.folder.cleanup()

    def grab(self, box=(0, 0, WIDTH, HEIGHT), window=None):
        """Return the BGRX pixels of a region of a window, by default the root window."""
        x, y, width, height = box
        window = window or self.x11.XDefaultRootWindow(self.display)
        image = self.x11.XGetImage(self.display, window, x, y, width, height, 0xFFFFFFFF, 2)
        if not image:
            raise BenchError("screen capture failed")
        if image.contents.bits_per_pixel != 32:
            raise BenchError("unexpected pixel format")
        data = ctypes.string_at(image.contents.data, image.contents.bytes_per_line * height)
        self.x11.XDestroyImage(image)
        return data

    def settled(self, command, timeout):
        """Run a command until its window is unchanged for 2 seconds. Return the pixels."""
        empty = self.grab()
        process = spawn(command, self.env, subprocess.DEVNULL)
        try:
            last, since = empty, time.monotonic()
            deadline = since + timeout
            while time.monotonic() < deadline:
                time.sleep(0.1)
                if process.poll() is not None:
                    raise BenchError("the program exited during calibration")
                frame = self.grab()
                if frame != last:
                    last, since = frame, time.monotonic()
                elif frame != empty and time.monotonic() - since > 2:
                    return frame
            raise BenchError("the window never settled during calibration")
        finally:
            stop(process)


def blank_pdf(source, target):
    """Write a PDF with the page count and page sizes of source, but no content."""
    text = subprocess.run(["pdfinfo", "-f", "1", "-l", "999999", source], capture_output=True,
                          text=True, check=True, env=os.environ | {"LC_ALL": "C"}).stdout
    sizes = []
    for line in text.splitlines():
        words = line.split()
        if words[:1] == ["Page"] and words[2] == "size:":
            sizes.append((words[3], words[5]))
        elif words[:1] == ["Page"] and words[2] == "rot:" and words[3] in ("90", "270"):
            sizes[-1] = sizes[-1][::-1]
    kids = " ".join(f"{n + 3} 0 R" for n in range(len(sizes)))
    objects = ["<</Type/Catalog/Pages 2 0 R>>", f"<</Type/Pages/Count {len(sizes)}/Kids[{kids}]>>"]
    objects += [f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 {w} {h}]>>" for w, h in sizes]
    body, offsets = "%PDF-1.4\n", []
    for number, content in enumerate(objects, 1):
        offsets.append(len(body))
        body += f"{number} 0 obj{content}endobj\n"
    table = "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    count = len(objects) + 1
    Path(target).write_text(f"{body}xref\n0 {count}\n0000000000 65535 f \n{table}"
                            f"trailer<</Size {count}/Root 1 0 R>>\nstartxref\n{len(body)}\n%%EOF\n")


def write_png(path, pixels, width=WIDTH, height=HEIGHT):
    def chunk(kind, data):
        return (len(data).to_bytes(4, "big") + kind + data
                + zlib.crc32(kind + data).to_bytes(4, "big"))
    rgb = bytearray(width * height * 3)
    for channel in range(3):
        rgb[channel::3] = pixels[2 - channel::4]
    rows = b"".join(b"\0" + rgb[y * width * 3:(y + 1) * width * 3] for y in range(height))
    header = width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x08\x02\0\0\0"
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                           + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class PageDetector:
    """Finds the page by the pixels that differ from a blank PDF of the same size."""

    def __init__(self, display, command, pdf, match, timeout, area=None):
        self.display, self.match = display, match
        folder = Path(display.folder.name) / "blank"
        folder.mkdir()
        blank_pdf(pdf, folder / Path(pdf).name)
        self.blank = display.settled(command + [str(folder / Path(pdf).name)], timeout)
        self.page = display.settled(command + [pdf], timeout)
        a, b = self.blank, self.page
        ink = [i for i in range(0, len(b), 4)
               if abs(a[i] - b[i]) + abs(a[i + 1] - b[i + 1]) + abs(a[i + 2] - b[i + 2]) > 96]
        if area:
            left, top, wide, high = area
            ink = [i for i in ink if left <= i // 4 % WIDTH < left + wide
                   and top <= i // 4 // WIDTH < top + high]
        if len(ink) < 500:
            raise BenchError("the page content does not show in the calibration captures")
        columns = [i // 4 % WIDTH for i in ink]
        x, right = min(columns), max(columns) + 1
        y, bottom = ink[0] // 4 // WIDTH, ink[-1] // 4 // WIDTH + 1
        self.box = (x, y, right - x, bottom - y)
        known = set(ink)
        paper = [i for row in range(y, bottom)
                 for i in range((row * WIDTH + x) * 4, (row * WIDTH + right) * 4, 4)
                 if i not in known]
        # Ink alone would match a black screen. Paper alone would match a blank page.
        self.groups = [self.points(ink), self.points(paper)]
        false_match = max(self.score(self.crop(a)), self.score(bytes(len(b))))
        if false_match >= match:
            raise BenchError("a blank page would pass as the real page")
        self.info = {"box": self.box, "ink_pixels": len(ink), "paper_pixels": len(paper),
                     "compared_pixels": sum(map(len, self.groups)), "match": match,
                     "page_area": area,
                     "channel_tolerance": TOLERANCE, "best_score_without_page": false_match}

    def points(self, pixels):
        """Pick evenly spaced pixels as offsets into a capture of the box."""
        x, y, width, _ = self.box
        return [(((i // 4 // WIDTH - y) * width + i // 4 % WIDTH - x) * 4, self.page[i:i + 3])
                for i in pixels[::max(1, len(pixels) // SAMPLES)]]

    def crop(self, frame):
        x, y, width, height = self.box
        return b"".join(frame[(row * WIDTH + x) * 4:(row * WIDTH + x + width) * 4]
                        for row in range(y, y + height))

    def score(self, frame):
        """Return the matching share of ink or paper pixels, whichever is lower."""
        return min(sum(abs(frame[i] - p[0]) <= TOLERANCE and abs(frame[i + 1] - p[1]) <= TOLERANCE
                       and abs(frame[i + 2] - p[2]) <= TOLERANCE for i, p in group) / len(group)
                   for group in self.groups if group)

    def trial(self, command, env, timeout):
        waited = time.monotonic() + 5
        while any(self.display.grab(self.box)[::4]):
            if time.monotonic() > waited:
                return result(0, error="the display was not empty before launch")
            time.sleep(0.05)
        start = before = time.monotonic_ns()
        try:
            process = spawn(command, env, subprocess.DEVNULL)
        except OSError as error:
            return result(start, error=f"spawn failed: {error.strerror}")
        rss, sampled = 0, start
        try:
            while before - start < timeout * 1e9:
                previous, before = before, time.monotonic_ns()
                if self.score(self.display.grab(self.box)) >= self.match:
                    now = time.monotonic_ns()
                    rss = max(rss, tree_rss_kib(process.pid))
                    return result(start, now, rss=rss, uncertainty_ms=(now - previous) / 1e6)
                if process.poll() is not None:
                    return result(start, error="exited before the page was visible", rss=rss)
                if before - sampled > 50e6:
                    rss, sampled = max(rss, tree_rss_kib(process.pid)), before
                time.sleep(0.002)
            return result(start, error="timeout waiting for the page", rss=rss)
        finally:
            stop(process)


# Environment

def output(*command):
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def field(path, key):
    for line in Path(path).read_text().splitlines():
        name, _, value = line.replace("=", ":", 1).partition(":")
        if name.strip() == key:
            return value.strip().strip('"')
    return None


def gpus():
    lines = (output("lspci") or "").splitlines()
    return [line.split(": ", 1)[1] for line in lines if "VGA" in line or "3D controller" in line]


def screen_scale():
    try:
        outputs = json.loads(output("kscreen-doctor", "-j") or "")["outputs"]
        return {o["name"]: o["scale"] for o in outputs if o["enabled"]}
    except (ValueError, KeyError):
        return None


def environment(args, executable):
    here = Path(__file__).parent
    return {
        "os": field("/etc/os-release", "PRETTY_NAME"),
        "kernel": platform.release(),
        "desktop": os.environ.get("XDG_CURRENT_DESKTOP"),
        "session_type": os.environ.get("XDG_SESSION_TYPE"),
        "display": "private Xwayland, 1280x900, scale 1, composed in software"
                   if args.private_display else "user session",
        "screen_scale": 1 if args.private_display else args.screen_scale or screen_scale(),
        "cpu": field("/proc/cpuinfo", "model name"),
        "cpu_threads": os.cpu_count(),
        "ram_mib": int(field("/proc/meminfo", "MemTotal").split()[0]) // 1024,
        "gpu": gpus(),
        "load_average_before": os.getloadavg(),
        "program_sha256": sha256(executable),
        "program_version": output(*args.version_command.split()) if args.version_command else None,
        "extra_env": args.env,
        "git_commit": output("git", "-C", str(here), "rev-parse", "HEAD"),
        "git_dirty": bool(output("git", "-C", str(here), "status", "--porcelain")),
    }


def scrub(value):
    if isinstance(value, str):
        return value.replace(HOME, "~")
    if isinstance(value, dict):
        return {scrub(k): scrub(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(v) for v in value]
    return value


# Run

def run(args, display=None):
    command = args.command
    executable = shutil.which(command[0])
    if not executable:
        raise BenchError(f"command not found: {command[0]}")
    executable = os.path.realpath(executable)
    pdf = os.path.realpath(args.pdf)
    files = [pdf, executable, *map(os.path.realpath, args.evict)]
    digest = sha256(pdf)
    report = {
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": args.note,
        "command": command,
        "detector": args.detect,
        "percentile_method": "nearest rank, successful trials only",
        "timeout_s": args.timeout,
        "environment": environment(args, executable),
        "pdf": {"name": os.path.basename(pdf), "bytes": os.path.getsize(pdf), "sha256": digest},
        "runs": {},
    }
    env = (display.env if display else dict(os.environ)) | dict(e.split("=", 1) for e in args.env)
    trial = event_trial
    images = {}
    if args.detect == "pixels":
        display.env = env
        detector = PageDetector(display, command, pdf, args.match, args.timeout,
                                args.page_area)
        report["calibration"] = detector.info
        images = {"blank": detector.blank, "page": detector.page}
        trial = detector.trial
    command = command + [pdf]
    for cache in ("warm", "cold") if args.cache == "both" else (args.cache,):
        trials = []
        if cache == "warm":
            warm(files)
            trial(command, env, args.timeout)  # untimed warm-up launch
        for number in range(1, args.trials + 1):
            evicted = [evict(path) for path in files] if cache == "cold" else None
            outcome = trial(command, env, args.timeout)
            if evicted:
                outcome["evicted"] = evicted
                if evicted[0]["resident_after"]:
                    outcome |= {"ms": None, "error": "the PDF stayed in the file cache"}
            trials.append(outcome)
            if outcome["error"]:
                print(f"{cache} trial {number} failed: {outcome['error']}", file=sys.stderr)
        report["runs"][cache] = {"summary": summarize(trials), "trials": trials}
    report["pdf"]["unchanged"] = sha256(pdf) == digest
    return scrub(report), images


def text_summary(report):
    lines = [f"Program: {' '.join(report['command'])}", f"PDF: {report['pdf']['name']}",
             f"Detector: {report['detector']}", f"Note: {report['note'] or 'none'}", "",
             f"{'cache':6}{'n':>4}{'failed':>8}" + "".join(
                 f"{name:>10}" for name in ("min", "median", "p95", "max")) + "  (ms)"]
    for cache, data in report["runs"].items():
        s = data["summary"]
        cells = [f"{s[k]:10.1f}" if k in s else f"{'-':>10}"
                 for k in ("min_ms", "median_ms", "p95_ms", "max_ms")]
        lines.append(f"{cache:6}{s['n']:4}{s['failures']:8}" + "".join(cells))
    lines.append(f"Percentile: {report['percentile_method']}.")
    for item in report["runs"].get("cold", {"trials": [{}]})["trials"][-1].get("evicted", []):
        lines.append(f"Cached after eviction: {item['resident_after']} of {item['pages']} pages, "
                     f"{item['file']} ({item['check']})")
    lines.append("PDF unchanged." if report["pdf"]["unchanged"] else "ERROR: THE PDF CHANGED.")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--trials", type=int, default=30)
    parser.add_argument("--timeout", type=float, default=20, help="seconds per trial")
    parser.add_argument("--cache", choices=("warm", "cold", "both"), default="both")
    parser.add_argument("--evict", action="append", default=[], metavar="FILE",
                        help="extra file to evict in cold runs, repeatable")
    parser.add_argument("--detect", choices=("event", "pixels"), default="event")
    parser.add_argument("--match", type=float, default=0.9,
                        help="share of page pixels that must match, for --detect pixels")
    parser.add_argument("--page-area", metavar="X,Y,W,H",
                        type=lambda text: tuple(map(int, text.split(","))),
                        help="ignore pixels outside this screen area, for --detect pixels")
    parser.add_argument("--private-display", action="store_true",
                        help="run off screen, always on with --detect pixels")
    parser.add_argument("--env", action="append", default=[], metavar="KEY=VALUE")
    parser.add_argument("--version-command", help='for example "evince --version"')
    parser.add_argument("--screen-scale", type=float)
    parser.add_argument("--note", default="")
    parser.add_argument("--out", default=str(Path(__file__).parent / "results"))
    parser.add_argument("command", nargs="+", help="program under test, after --")
    args = parser.parse_args(argv)
    if args.trials < 1:
        parser.error("--trials must be at least 1")
    if any("=" not in item for item in args.env):
        parser.error("--env needs KEY=VALUE")
    args.private_display |= args.detect == "pixels"
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        if args.private_display:
            with PrivateDisplay() as display:
                report, images = run(args, display)
        else:
            report, images = run(args)
    except BenchError as error:
        sys.exit(f"error: {error}")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = out / f"first-page-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}"
    for name, pixels in images.items():
        write_png(f"{stem}-{name}.png", pixels)
    summary = text_summary(report)
    Path(f"{stem}.json").write_text(json.dumps(report, indent=1) + "\n")
    Path(f"{stem}.txt").write_text(summary + "\n")
    print(f"{summary}\nSaved: {scrub(str(stem))}.json")
    failed = any(data["summary"]["failures"] for data in report["runs"].values())
    return 1 if failed or not report["pdf"]["unchanged"] else 0


if __name__ == "__main__":
    sys.exit(main())
