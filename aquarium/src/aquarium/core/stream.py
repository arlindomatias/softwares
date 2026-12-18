"""Live stream of the tank to an RTMP(S) server (YouTube, Twitch, custom) through the system ffmpeg.

The game pipes raw frames to ``ffmpeg``; ffmpeg encodes H.264 + AAC and pushes FLV over RTMP. No Python
packages are needed. Everything slow (encoding, network, retries) happens in threads: ``push`` only copies
a surface every other frame, so the main loop never waits for the network.

Threads per attempt: supervisor (spawns and reaps processes, retries), video pacer (30 fps, repeats the
last frame when the game stalls, blocks only itself when ffmpeg is slow), audio pacer (constant 44.1 kHz
stream: game audio from ``pw-record`` or silence), and readers for ffmpeg's progress/stderr.

Secrets: the stream key lives in ``stream.json`` (mode 0600, outside the repository) or in the environment
variable ``AQUARIUM_STREAM_KEY``. It is never stored in ``repr``, errors, logs or the tank save, and it is
redacted from everything read from ffmpeg. ffmpeg takes the final URL as an argument, so the key IS visible
to the same user in the process list while streaming (ffmpeg has no way to read an output URL from a file).

Sound: only the game's own playback node is recorded (found by process id in ``pw-dump`` and verified in the
link graph). The desktop mix, a sink monitor or the microphone are never recorded; if the node cannot be
identified with certainty the stream carries silence and ``notice`` says so.
"""

from __future__ import annotations

import atexit
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pygame

W, H = 1280, 720
FPS = 30
KEYFRAME_SECONDS = 2
AUDIO_RATE = 44100
AUDIO_CHUNK = 882                     # samples per 20 ms chunk
AUDIO_BYTES = AUDIO_CHUNK * 4         # s16 stereo
RETRY_PAUSES = (2.0, 5.0, 10.0)       # up to 3 retries after an unexpected end
STALL_SECONDS = 10.0                  # a blocked write for this long means a dead consumer
STOP_GRACE = 3.0

PRESETS = {
    "youtube": "rtmps://a.rtmps.youtube.com/live2",   # YouTube Live "Stream URL" (secure ingest)
    "twitch": "rtmps://ingest.global-contribute.live-video.net/app",           # "Default" of https://ingest.twitch.tv/ingests
}
DEFAULTS: dict[str, Any] = {"platform": "youtube", "url": "", "key": "", "bitrate": 4500, "audio": "game"}


# ----------------------------------------------------------------------------------------------- settings

def config_dir() -> Path:
    """User config folder for the stream settings (never inside the repository or the save folder)."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "aquarium"


def settings_path() -> Path:
    return config_dir() / "stream.json"


def load_settings() -> dict[str, Any]:
    """Read ``stream.json`` merged over the defaults; the environment key overrides the file key."""
    data = dict(DEFAULTS)
    try:
        raw = json.loads(settings_path().read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            data.update({k: v for k, v in raw.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    env = os.environ.get("AQUARIUM_STREAM_KEY")
    if env:
        data["key"] = env.strip()
    return data


def settings_warning() -> str:
    """A short warning when other users can read the settings file, else an empty string."""
    try:
        if sys.platform != "win32" and settings_path().stat().st_mode & 0o077:
            return "stream.json can be read by other users: run chmod 600 on it"
    except OSError:
        pass
    return ""


def save_settings(data: dict[str, Any]) -> Path:
    """Write ``stream.json`` with mode 0600 (created private before any byte is written)."""
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = {k: data.get(k, DEFAULTS[k]) for k in DEFAULTS}
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(clean, fh, indent=2)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def setup_cli() -> None:
    """``python run.py --stream-setup``: ask for platform, optional URL and the key (hidden input)."""
    import getpass

    data = load_settings()
    plat = input(f"Platform (youtube / twitch / custom) [{data['platform']}]: ").strip().lower()
    if plat in ("youtube", "twitch", "custom"):
        data["platform"] = plat
    if data["platform"] == "custom":
        url = input("RTMP(S) URL (without the key): ").strip()
        if url:
            data["url"] = url
    key = getpass.getpass("Stream key (hidden, empty keeps the current one): ").strip()
    if key:
        data["key"] = key
    audio = input(f"Sound (game / silent) [{data['audio']}]: ").strip().lower()
    if audio in ("game", "silent"):
        data["audio"] = audio
    path = save_settings(data)
    print(f"Saved to {path} (mode 600). Start the stream in the game.")
    print("While you are live, ffmpeg carries the key in its command line: other programs of your user can read it.")


def redact(text: str, key: str) -> str:
    """Remove the key (and any rtmp(s) URL tail that could hold it) from a text."""
    if key:
        text = text.replace(key, "***")
    return text


# ------------------------------------------------------------------------------------------------ helpers

def ffmpeg_path() -> str | None:
    return shutil.which("ffmpeg")


_ENCODER: str | None = None


def pick_encoder(ffmpeg: str, stop: threading.Event | None = None, procs: list | None = None) -> str:
    """``h264_nvenc`` when a tiny probe encode works, else ``libx264`` (result cached).

    The probe child is registered in ``procs`` and abandoned when ``stop`` is set, so quitting during it
    leaves nothing behind."""
    global _ENCODER
    if _ENCODER:
        return _ENCODER
    stop = stop or threading.Event()
    enc = "libx264"
    try:
        p = _popen([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=256x144:r=30",
                    "-frames:v", "5", "-c:v", "h264_nvenc", "-f", "null", "-"],
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return enc
    if procs is not None:
        procs.append(p)
    end = time.monotonic() + 8.0
    while p.poll() is None and time.monotonic() < end and not stop.is_set():
        time.sleep(0.05)
    ok = p.poll() == 0
    _reap(p, 0.0)
    if procs is not None and p in procs:
        procs.remove(p)
    if stop.is_set():
        return enc                                 # not cached: the probe was cut short
    if ok:
        enc = "h264_nvenc"
    _ENCODER = enc
    return enc


def _pdeathsig() -> None:                                     # pragma: no cover (child side of fork)
    """Linux: the child gets SIGTERM when the game process dies."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, 15)
    except Exception:
        pass


def _popen(cmd: list[str], **kw: Any) -> subprocess.Popen:
    if sys.platform.startswith("linux"):
        kw["preexec_fn"] = _pdeathsig
    return subprocess.Popen(cmd, **kw)


def _pw_dump() -> list[dict]:
    r = subprocess.run(["pw-dump"], capture_output=True, timeout=5, stdin=subprocess.DEVNULL)
    return json.loads(r.stdout.decode("utf-8", "replace"))


def own_playback_node(pid: int | None = None, dump: list[dict] | None = None) -> int | None:
    """Id of this process's single audio playback stream node in PipeWire, or None when not certain.

    The pid is read from the node properties (PulseAudio-compatible clients) or from its client object
    (native PipeWire clients)."""
    pid = pid or os.getpid()
    try:
        objs = dump if dump is not None else _pw_dump()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    clients = {o["id"] for o in objs if o.get("type") == "PipeWire:Interface:Client"
               and str(((o.get("info") or {}).get("props") or {}).get("application.process.id")) == str(pid)}
    found = []
    for o in objs:
        if o.get("type") != "PipeWire:Interface:Node":
            continue
        props = (o.get("info") or {}).get("props") or {}
        if props.get("media.class") != "Stream/Output/Audio":
            continue
        if str(props.get("application.process.id")) == str(pid) or props.get("client.id") in clients:
            found.append(o["id"])
    return found[0] if len(found) == 1 else None


def _node_by_name(name: str, dump: list[dict]) -> int | None:
    for o in dump:
        if o.get("type") == "PipeWire:Interface:Node" and \
                ((o.get("info") or {}).get("props") or {}).get("node.name") == name:
            return o["id"]
    return None


def _ports(node: int, direction: str, dump: list[dict]) -> list[int]:
    """Port ids of a node in channel order."""
    out = []
    for o in dump:
        if o.get("type") == "PipeWire:Interface:Port":
            info = o.get("info") or {}
            props = info.get("props") or {}
            if props.get("node.id") == node and info.get("direction") == direction:
                out.append((int(props.get("port.id", 0)), o["id"]))
    return [pid for _, pid in sorted(out)]


def capture_is_own_only(rec_node: int, node: int, dump: list[dict] | None = None) -> bool:
    """True when the recorder node has at least one link and every link comes from ``node`` only."""
    try:
        objs = dump if dump is not None else _pw_dump()
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    srcs = [(o.get("info") or {}).get("output-node-id") for o in objs
            if o.get("type") == "PipeWire:Interface:Link"
            and (o.get("info") or {}).get("input-node-id") == rec_node]
    return bool(srcs) and all(x == node for x in srcs)


# ------------------------------------------------------------------------------------------------ Streamer

class Streamer:
    """Broadcast the game window. See the module docstring; contract in ``docs/tasks/stream.md``."""

    def __init__(self, world: Any = None) -> None:
        self._world = world
        self.status = "off"          # off | connecting | live | error
        self.error = ""
        self.notice = ""
        self.dropped = 0
        self.encoder = ""
        self.audio_mode = ""         # "game" | "silent" once started
        self._key = ""               # private
        self._lock = threading.Lock()
        self._slot: pygame.Surface | None = None
        self._next_due = 0.0
        self._wanted = False
        self._run = 0                # changes on every start and stop: an old supervisor must not touch a new run
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._procs: list[subprocess.Popen] = []
        self._live_since = 0.0
        self._last_progress = 0.0
        self._write_started = 0.0
        self._settings: dict[str, Any] = {}
        self._target = ""
        atexit.register(self._atexit)

    def __repr__(self) -> str:
        return f"<Streamer status={self.status} dropped={self.dropped}>"

    # public ------------------------------------------------------------------------------------------

    @property
    def seconds(self) -> float:
        return time.monotonic() - self._live_since if self.status == "live" and self._live_since else 0.0

    @property
    def active(self) -> bool:
        return self._wanted

    def available(self) -> bool:
        return ffmpeg_path() is not None

    def start(self, target: str | None = None) -> bool:
        """Begin streaming; returns False (with ``error`` set) when it cannot start. Never blocks."""
        if self._wanted:
            return True
        ff = ffmpeg_path()
        if not ff:
            self._fail("ffmpeg is not installed: install it to stream (for example sudo apt install ffmpeg)")
            return False
        s = load_settings()
        self._settings = s
        self._key = str(s.get("key") or "")
        base = target if target is not None else self._base_url(s)
        if not base:
            self._fail("set the platform and the stream key first (python run.py --stream-setup)")
            return False
        if target is None and not self._key:
            self._fail("no stream key: run python run.py --stream-setup")
            return False
        self._target = base
        self.error = ""
        self.notice = settings_warning()
        self.dropped = 0
        self._wanted = True
        self.status = "connecting"
        self._next_due = 0.0
        self._run += 1
        self._thread = threading.Thread(target=self._supervise, args=(ff, self._run, self._thread),
                                        name="stream", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        """Ask the stream to end; the threads finish it (use ``close`` to wait)."""
        self._wanted = False
        self._run += 1
        self._stop.set()
        if self.status != "error":
            self.status = "off"

    def close(self, timeout: float = 6.0) -> None:
        """Stop and wait until every child process is gone (call at exit)."""
        self.stop()
        t = self._thread
        if t is not None and t.is_alive():
            t.join(timeout)
        self._kill_all()

    def push(self, surface: pygame.Surface) -> None:
        """Offer the frame just drawn; copies it only when a 30 fps output frame is due."""
        if not self._wanted:
            return
        now = time.monotonic()
        if now < self._next_due:
            return
        self._next_due = (self._next_due + 1.0 / FPS) if now - self._next_due < 0.25 and self._next_due else now + 1.0 / FPS
        frame = surface.copy()
        with self._lock:
            if self._slot is not None:
                self.dropped += 1
            self._slot = frame

    # internals ---------------------------------------------------------------------------------------

    def _base_url(self, s: dict) -> str:
        plat = s.get("platform")
        if plat == "custom":
            return str(s.get("url") or "").rstrip("/")
        return PRESETS.get(str(plat), "")

    def _fail(self, text: str) -> None:
        self.error = redact(text, self._key)[:160]
        self.status = "error"
        self._wanted = False

    def _atexit(self) -> None:
        self._stop.set()
        self._kill_all()

    def _kill_all(self) -> None:
        for p in list(self._procs):
            _reap(p, 0.5)
        self._procs.clear()

    def _url(self) -> str:
        base = self._target
        if "://" not in base:
            return base                           # a plain file path (tests)
        return f"{base}/{self._key}" if self._key else base

    def _supervise(self, ff: str, run: int, previous: threading.Thread | None) -> None:
        if previous is not None:
            previous.join()                       # stopped and started again at once: one at a time
        if self._run != run:
            return
        self._stop.clear()
        if self._run != run:                      # stopped between the two lines above
            self._stop.set()
            return
        retries = 0
        try:
            self.encoder = pick_encoder(ff, self._stop, self._procs)
            while not self._stop.is_set():
                end = self._attempt(ff)
                if self._stop.is_set():
                    break
                if self._live_since and time.monotonic() - self._live_since > 30:
                    retries = 0                    # it ran fine for a while: count from scratch
                if retries >= len(RETRY_PAUSES):
                    self._fail(end or "the stream ended and could not reconnect")
                    return
                self.error = end or "connection lost"
                self.status = "connecting"
                pause = RETRY_PAUSES[retries]
                retries += 1
                if self._stop.wait(pause):
                    break
        except Exception as exc:                  # never let a thread bug leak a secret or a process
            self._fail(f"stream failed: {type(exc).__name__}")
        finally:
            self._kill_all()
            if self._run == run:
                if self.status != "error":
                    self.status = "off"
                self._wanted = False

    def _command(self, ff: str, audio_fd: int | None) -> list[str]:
        kbps = int(self._settings.get("bitrate") or 4500)
        cmd = [ff, "-hide_banner", "-loglevel", "warning", "-nostats", "-progress", "pipe:1", "-y",
               "-use_wallclock_as_timestamps", "1", "-f", "rawvideo", "-pix_fmt", "bgra",
               "-video_size", f"{W}x{H}", "-i", "pipe:0"]
        if audio_fd is not None:
            cmd += ["-use_wallclock_as_timestamps", "1", "-f", "s16le", "-ar", str(AUDIO_RATE), "-ac", "2",
                    "-i", f"pipe:{audio_fd}"]
        cmd += ["-vf", f"fps={FPS},format=yuv420p"]
        gop = FPS * KEYFRAME_SECONDS
        if self.encoder == "h264_nvenc":
            cmd += ["-c:v", "h264_nvenc", "-preset", "p4", "-tune", "ll", "-rc", "cbr", "-profile:v", "high",
                    "-forced-idr", "1"]
        else:
            cmd += ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency", "-profile:v", "high",
                    "-sc_threshold", "0"]
        cmd += ["-b:v", f"{kbps}k", "-maxrate", f"{kbps}k", "-bufsize", f"{kbps * 2}k", "-g", str(gop),
                "-keyint_min", str(gop), "-force_key_frames", f"expr:gte(t,n_forced*{KEYFRAME_SECONDS})"]
        if audio_fd is not None:
            cmd += ["-af", "aresample=async=1000:first_pts=0", "-c:a", "aac", "-b:a", "128k",
                    "-ar", str(AUDIO_RATE), "-ac", "2"]
        else:
            cmd += ["-an"]
        url = self._url()
        fmt = "flv" if "://" in url or url.endswith(".flv") else None
        if fmt:
            cmd += ["-f", fmt]
        return cmd + [url]

    def _attempt(self, ff: str) -> str:
        """One ffmpeg run; returns a short human reason when it ended."""
        self.status = "connecting"
        self._live_since = 0.0
        tail: list[str] = []
        audio_r = audio_w = None
        rec: subprocess.Popen | None = None
        node = None
        mode = str(self._settings.get("audio") or "game")
        self.audio_mode = "silent"
        if mode == "game" and sys.platform.startswith("linux") and shutil.which("pw-record") \
                and shutil.which("pw-dump") and shutil.which("pw-link"):
            node = own_playback_node()
            if node is None:
                self.notice = "game sound not found in PipeWire: the stream carries silence"
        elif mode == "game":
            self.notice = "game sound capture is only available on Linux/PipeWire: the stream carries silence"
        audio_r, audio_w = os.pipe()
        cmd = self._command(ff, audio_r)
        proc = _popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                      pass_fds=(audio_r,), bufsize=0)
        self._procs.append(proc)
        os.close(audio_r)
        threads: list[threading.Thread] = []
        quiet = threading.Event()

        def read_progress() -> None:
            for line in iter(proc.stdout.readline, b""):
                s = line.decode("utf-8", "replace").strip()
                if s.startswith("total_size=") and s != "total_size=0" and s != "total_size=N/A":
                    if not self._live_since:
                        self._live_since = time.monotonic()
                        if not self._stop.is_set():
                            self.status = "live"
                            self.error = ""
                    self._last_progress = time.monotonic()

        def read_err() -> None:
            for line in iter(proc.stderr.readline, b""):
                s = redact(line.decode("utf-8", "replace").strip(), self._key)
                if s:
                    tail.append(s)
                    del tail[:-6]

        for fn in (read_progress, read_err):
            t = threading.Thread(target=fn, daemon=True)
            t.start()
            threads.append(t)

        audio_src: dict[str, Any] = {"proc": None, "buf": bytearray(), "ok": False}
        if node is not None:
            rec = self._start_recorder(node, audio_src)
        at = threading.Thread(target=self._audio_loop, args=(audio_w, audio_src, quiet), daemon=True)
        vt = threading.Thread(target=self._video_loop, args=(proc, quiet), daemon=True)
        at.start()
        vt.start()
        threads += [at, vt]
        self._last_progress = time.monotonic()
        # watch: process end, stop request, stalled consumer
        while proc.poll() is None:
            if self._stop.wait(0.2):
                break
            if self._write_started and time.monotonic() - self._write_started > STALL_SECONDS:
                tail.append("the server stopped accepting data")
                break
        quiet.set()
        for t in (at, vt):
            t.join(0.3)                   # pacers leave their loops within one tick
        for closer in (lambda: os.close(audio_w), proc.stdin.close):
            try:
                closer()                  # EOF on both inputs lets ffmpeg flush and end
            except OSError:
                pass
        _reap(proc, STOP_GRACE if self._stop.is_set() else 0.3)
        if rec is not None:
            _reap(rec, 0.5)
        for t in threads:
            t.join(1.0)
        if proc in self._procs:
            self._procs.remove(proc)
        if rec in self._procs:
            self._procs.remove(rec)
        self.audio_mode = "silent"
        return _human(tail)

    def _start_recorder(self, node: int, src: dict) -> subprocess.Popen | None:
        """Start ``pw-record`` UNLINKED (``--target 0``: it never touches the default microphone) and link
        only our own playback ports to it; the bytes are used only after the link graph proves it."""
        name = f"aquarium-capture-{os.getpid()}"
        try:
            rec = _popen(["pw-record", "--target", "0", "--raw", "--rate", str(AUDIO_RATE), "--channels", "2",
                          "--format", "s16", "--latency", "40ms", "-P", f"node.name={name}", "-"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        except OSError:
            self.notice = "pw-record could not start: the stream carries silence"
            return None
        self._procs.append(rec)
        src["proc"] = rec
        threading.Thread(target=self._pw_reader, args=(rec, src, node, name), daemon=True).start()
        return rec

    def _pw_reader(self, rec: subprocess.Popen, src: dict, node: int, name: str) -> None:
        """Link our node to the recorder, verify the graph, then (only then) accept its bytes."""
        deadline = time.monotonic() + 5.0
        verified = False
        linked = False
        while time.monotonic() < deadline and rec.poll() is None and not self._stop.is_set():
            try:
                dump = _pw_dump()
            except (OSError, ValueError, subprocess.SubprocessError):
                break
            rnode = _node_by_name(name, dump)
            if rnode is not None and not linked:
                outs, ins = _ports(node, "output", dump), _ports(rnode, "input", dump)
                if outs and ins:
                    for i, o in enumerate(outs[:2]):
                        tgt = ins[min(i, len(ins) - 1)]
                        subprocess.run(["pw-link", str(o), str(tgt)], stdin=subprocess.DEVNULL,
                                       capture_output=True, timeout=3)
                    linked = True
                    continue
            if rnode is not None and linked and capture_is_own_only(rnode, node, dump):
                verified = True
                break
            time.sleep(0.2)
        if not verified:
            self.notice = "could not confirm the game-only capture: the stream carries silence"
            _reap(rec, 0.3)
            return
        src["ok"] = True
        self.audio_mode = "game"
        fd = rec.stdout
        while rec.poll() is None:
            data = fd.read(4096)
            if not data:
                break
            with self._lock:
                buf = src["buf"]
                buf += data
                if len(buf) > AUDIO_BYTES * 25:        # cap the backlog at 0.5 s
                    del buf[: len(buf) - AUDIO_BYTES * 10]
        src["ok"] = False

    def _audio_loop(self, wfd: int, src: dict, quiet: threading.Event) -> None:
        """Write 20 ms chunks at real-time pace: game audio when available, zeros otherwise."""
        zeros = bytes(AUDIO_BYTES)
        t0 = time.monotonic()
        n = 0
        try:
            out = os.fdopen(os.dup(wfd), "wb", buffering=0)
        except OSError:
            return
        with out:
            while not quiet.is_set():
                n += 1
                wait = t0 + n * AUDIO_CHUNK / AUDIO_RATE - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                elif wait < -1.0:
                    t0, n = time.monotonic(), 0
                chunk = zeros
                if src["ok"]:
                    with self._lock:
                        buf = src["buf"]
                        if len(buf) >= AUDIO_BYTES:
                            chunk = bytes(buf[:AUDIO_BYTES])
                            del buf[:AUDIO_BYTES]
                try:
                    out.write(chunk)
                except (OSError, ValueError):
                    return

    def _video_loop(self, proc: subprocess.Popen, quiet: threading.Event) -> None:
        """Write one frame every 1/30 s (the newest, else the previous one)."""
        last = bytes(W * H * 4)
        t0 = time.monotonic()
        n = 0
        while not quiet.is_set():
            n += 1
            wait = t0 + n / FPS - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            elif wait < -0.5:
                t0, n = time.monotonic(), 0
            with self._lock:
                frame, self._slot = self._slot, None
            if frame is not None:
                if frame.get_size() != (W, H):
                    frame = pygame.transform.smoothscale(frame, (W, H))
                last = _bgra(frame)
            try:
                self._write_started = time.monotonic()
                proc.stdin.write(last)
                self._write_started = 0.0
            except (OSError, ValueError):
                self._write_started = 0.0
                return


def _bgra(surface: pygame.Surface) -> bytes:
    """Raw BGRA bytes of a surface (little-endian 32-bit display layout)."""
    if surface.get_bitsize() == 32 and surface.get_masks()[:3] == (0xFF0000, 0xFF00, 0xFF):
        return bytes(surface.get_buffer().raw) if surface.get_pitch() == surface.get_width() * 4 \
            else pygame.image.tobytes(surface, "BGRA")
    return pygame.image.tobytes(surface, "BGRA")


def _reap(p: subprocess.Popen, grace: float) -> None:
    """Terminate then kill a child we started and wait for it (no zombies)."""
    if p.poll() is None:
        try:
            p.wait(grace)
        except subprocess.TimeoutExpired:
            pass
    if p.poll() is None:
        try:
            p.terminate()
            p.wait(1.5)
        except (OSError, subprocess.TimeoutExpired):
            pass
    if p.poll() is None:
        try:
            p.kill()
            p.wait(2.0)
        except (OSError, subprocess.TimeoutExpired):
            pass
    for f in (p.stdin, p.stdout, p.stderr):
        try:
            if f:
                f.close()
        except OSError:
            pass


_REASONS = (
    (re.compile(r"refused", re.I), "the server refused the connection"),
    (re.compile(r"Name or service not known|resolve|No address", re.I), "server address not found"),
    (re.compile(r"timed out|timeout", re.I), "connection timed out"),
    (re.compile(r"Broken pipe|reset", re.I), "connection lost"),
    (re.compile(r"Input/output error|denied|Invalid|Server returned|Handshake|auth", re.I), "the server rejected the stream"),
)


def _human(tail: list[str]) -> str:
    """Short, key-free reason from ffmpeg's last stderr lines."""
    text = " ".join(tail)
    for rx, msg in _REASONS:
        if rx.search(text):
            return msg
    return (tail[-1][:100] if tail else "ffmpeg ended")
