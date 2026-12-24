# Live stream to YouTube and other platforms (user request, 2026-12-18)

The player can broadcast the tank live. The game pipes frames to the system `ffmpeg`, which encodes H.264 + AAC and
pushes RTMP(S). No new Python packages. `ffmpeg` missing = the option explains it, the game runs as before.

## Files
`src/aquarium/core/stream.py` and `tests/test_stream.py` (stream agent). The orchestrator wires `core/app.py`,
`core/events.py`, `core/world.py`; the ui button comes later.

## Contract
- `class Streamer(world)`; `start(target=None) -> bool`, `stop()`, `push(surface)` once per drawn frame,
  `close()` at exit, `status` = "off" | "connecting" | "live" | "error", `error` (short human text, no secrets),
  `seconds` live, `dropped` frames.
- `push` runs in the main loop: at most ~1 ms mean at 1280x720. Copy the pixels only for frames that are due
  (30 fps output, 60 fps game), hand them to a writer thread through a small queue and DROP frames when ffmpeg or
  the network is slow. The game never waits for the network. Output keeps a constant 30 fps in real time
  (repeat the last frame when the game stalls), so audio and video stay in step.
- `start`/`stop` must not block the loop: ffmpeg is started, watched and ended by threads. An unexpected end gives
  status "error" and up to 3 retries with a growing pause, then stays "error". Always reap the process: no orphan
  ffmpeg after exit or a crash of the writer.
- Encoder: `h264_nvenc` if a short probe encode works, else `libx264 -preset veryfast`; yuv420p, 720p30, CBR-like
  4500 kbit/s (configurable), keyframe every 2 s; AAC 128 kbit/s 44.1 kHz stereo.

## Settings and the stream key (a secret)
- File `stream.json` in the user's config folder (`$XDG_CONFIG_HOME` or `~/.config`, `%APPDATA%` on Windows) /
  `aquarium/`, outside the repository; created with mode 0600 by `save_settings`; a warning if others can read it.
  Fields: `platform` ("youtube" | "twitch" | "custom"), `url` (custom only), `key`, `bitrate`, `audio`.
  The environment variable `AQUARIUM_STREAM_KEY` overrides `key`.
- Presets: YouTube `rtmps://a.rtmps.youtube.com/live2`, Twitch `rtmps://ingest.global-contribute.live-video.net/app`. Confirm both in the
  platforms' own documentation.
- The key never appears in logs, errors, `repr`, exceptions, the tank save, or the screen. ffmpeg prints its output URL:
  redact the key from everything read from its stderr before using it. The key is visible to the same user in the process
  list because ffmpeg takes the URL as an argument: avoid it if ffmpeg offers a way, otherwise document it.
- `python run.py --stream-setup` (function `setup_cli()`) asks for the platform and reads the key with `getpass`.

## Sound
Only the game's own sound, NEVER the desktop or microphone (a monitor of the whole output could broadcast the user's
calls or music). `audio`: "game" | "silent". "game" on Linux/PipeWire: find this process's own playback node
(`pw-dump`, matching our pid) and record only that node with `pw-record --target`; if that node cannot be identified with
certainty use silence (`anullsrc`) and say so in `notice`. Other systems: silence for now.

## Safety while developing
NEVER connect to YouTube, Twitch or any other outside server and never ask for or use a real key. Test with a fake key
and a local target: a file, or a local `ffmpeg -listen 1` RTMP server on 127.0.0.1.
