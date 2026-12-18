"""Tests for core/stream.py. Only local targets are used: files, a closed port, 127.0.0.1 RTMP listeners
and fake ffmpeg scripts, always with a fake key. They skip cleanly without ffmpeg."""

from __future__ import annotations

import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path

import pygame
import pytest

from aquarium.core import stream

FAKE_KEY = "FAKEKEY-do-not-use-9f3a"
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                                  reason="ffmpeg/ffprobe not installed")
posix = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="uses sh scripts and pids")


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "cfg"))
    monkeypatch.setenv("AQUARIUM_STREAM_KEY", FAKE_KEY)
    monkeypatch.setattr(stream, "RETRY_PAUSES", (0.2, 0.2, 0.2))
    monkeypatch.setattr(stream, "_ENCODER", None)
    yield


def _screen() -> pygame.Surface:
    return pygame.display.get_surface() or pygame.display.set_mode((stream.W, stream.H))


def _run(st: stream.Streamer, seconds: float) -> list[float]:
    """Push moving frames at 60 fps for some seconds; returns the push costs in ms."""
    scr = _screen()
    costs, i, t0 = [], 0, time.perf_counter()
    nxt = t0
    while time.perf_counter() - t0 < seconds:
        scr.fill((10, 60, 90))
        pygame.draw.rect(scr, (255, 255, 255), ((i * 9) % 1200, 300, 80, 80))
        a = time.perf_counter()
        st.push(scr)
        costs.append((time.perf_counter() - a) * 1000)
        i += 1
        nxt += 1 / 60
        time.sleep(max(0.0, nxt - time.perf_counter()))
    return costs


def _wait(pred, timeout: float) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:                                                  # a zombie counts as gone
        return Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _probe(path: Path, *args: str) -> str:
    return subprocess.run(["ffprobe", "-v", "error", *args, str(path)], capture_output=True, text=True).stdout


# ---------------------------------------------------------------------------------------- settings / secrets

def test_settings_private_and_env_override(tmp_path, monkeypatch):
    monkeypatch.delenv("AQUARIUM_STREAM_KEY")
    path = stream.save_settings({"platform": "twitch", "key": "filekey-1", "bitrate": 3000})
    if sys.platform != "win32":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stream.settings_warning() == ""
        path.chmod(0o644)
        assert "chmod 600" in stream.settings_warning()
    s = stream.load_settings()
    assert s["platform"] == "twitch" and s["key"] == "filekey-1" and s["bitrate"] == 3000
    monkeypatch.setenv("AQUARIUM_STREAM_KEY", "envkey-2")
    assert stream.load_settings()["key"] == "envkey-2"
    assert tmp_path in path.parents                       # never the real config folder


def test_presets_are_the_documented_ingests():
    assert stream.PRESETS["youtube"].startswith("rtmps://a.rtmps.youtube.com/live2")
    assert stream.PRESETS["twitch"].startswith("rtmps://ingest.global-contribute.live-video.net/app")


def test_redact_and_repr_hide_the_key():
    assert FAKE_KEY not in stream.redact(f"Opening rtmp://x/live/{FAKE_KEY} failed", FAKE_KEY)
    st = stream.Streamer(None)
    st._key = FAKE_KEY
    assert FAKE_KEY not in repr(st)
    assert FAKE_KEY not in json.dumps(st.__dict__.get("error", ""))


def test_start_without_key_or_ffmpeg_explains(monkeypatch):
    monkeypatch.delenv("AQUARIUM_STREAM_KEY")
    st = stream.Streamer(None)
    if shutil.which("ffmpeg"):
        assert st.start() is False
        assert st.status == "error" and "key" in st.error
    monkeypatch.setattr(stream, "ffmpeg_path", lambda: None)
    st = stream.Streamer(None)
    assert st.start() is False and "ffmpeg" in st.error and st.status == "error"
    st.push(_screen())                                    # harmless when off
    st.close()


# ------------------------------------------------------------------------------------------------ PipeWire

def _node(i, cls, pid=None, client=None, name=None):
    props = {"media.class": cls, "application.process.id": pid, "client.id": client, "node.name": name}
    return {"id": i, "type": "PipeWire:Interface:Node", "info": {"props": props}}


def _client(i, pid):
    return {"id": i, "type": "PipeWire:Interface:Client", "info": {"props": {"application.process.id": pid}}}


def _link(a, b):
    return {"id": 900 + a, "type": "PipeWire:Interface:Link", "info": {"output-node-id": a, "input-node-id": b}}


def test_own_playback_node_needs_exactly_one():
    mix = [_node(10, "Stream/Output/Audio", 111), _node(11, "Stream/Output/Audio", 222)]
    assert stream.own_playback_node(111, mix) == 10
    assert stream.own_playback_node(333, mix) is None
    assert stream.own_playback_node(111, mix + [_node(12, "Stream/Output/Audio", 111)]) is None
    assert stream.own_playback_node(111, [_node(5, "Audio/Source", 111)]) is None
    native = [_client(7, 444), _node(20, "Stream/Output/Audio", client=7), _node(21, "Stream/Output/Audio", client=8)]
    assert stream.own_playback_node(444, native) == 20            # pid only on the client object


def test_capture_graph_must_hear_only_our_node():
    assert stream.capture_is_own_only(20, 10, [_link(10, 20)])
    assert not stream.capture_is_own_only(20, 10, [_link(10, 20), _link(47, 20)])   # plus a microphone
    assert not stream.capture_is_own_only(20, 10, [_link(47, 20)])                   # only a microphone
    assert not stream.capture_is_own_only(20, 10, [])                                # no link at all
    assert stream.capture_is_own_only(20, 10, [_link(10, 20), _link(10, 30)])        # others' inputs ignored


def test_recorder_is_started_unlinked(monkeypatch):
    """pw-record must never be allowed to pick the default source (the microphone)."""
    seen = {}

    def fake_popen(cmd, **kw):
        seen["cmd"] = cmd
        raise OSError("stop")

    monkeypatch.setattr(stream, "_popen", fake_popen)
    stream.Streamer(None)._start_recorder(10, {})
    cmd = seen["cmd"]
    assert cmd[0] == "pw-record" and cmd[cmd.index("--target") + 1] == "0"


# ------------------------------------------------------------------------------------------- real ffmpeg

@needs_ffmpeg
def test_stream_to_file_checks_codec_size_fps_keyframes_audio(tmp_path):
    out = tmp_path / "out.flv"
    st = stream.Streamer(None)
    assert st.start(str(out))
    assert st.status in ("connecting", "live")
    costs = _run(st, 6.5)
    assert st.status == "live" and st.error == ""
    assert st.seconds > 3
    st.close()
    assert st.status == "off"
    info = json.loads(_probe(out, "-show_streams", "-of", "json"))["streams"]
    v = next(s for s in info if s["codec_type"] == "video")
    a = next(s for s in info if s["codec_type"] == "audio")
    assert (v["codec_name"], v["width"], v["height"], v["avg_frame_rate"]) == ("h264", 1280, 720, "30/1")
    assert (a["codec_name"], int(a["sample_rate"]), a["channels"]) == ("aac", 44100, 2)
    pk = _probe(out, "-select_streams", "v", "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0")
    keys = [float(l.split(",")[0]) for l in pk.splitlines() if "K" in l.split(",")[1]]
    assert len(keys) >= 2 and all(abs((b - a_) - 2.0) < 0.1 for a_, b in zip(keys, keys[1:]))
    n_frames = len(pk.splitlines())
    assert 5.0 * stream.FPS < n_frames < 7.0 * stream.FPS             # constant 30 fps in real time
    costs.sort()
    assert sum(costs) / len(costs) < 1.5                              # mean cost of push at 1280x720


@needs_ffmpeg
@posix
def test_rtmp_listener_receives_the_stream_and_close_leaves_no_ffmpeg(tmp_path):
    port = _free_port()
    rx = tmp_path / "rx.flv"
    srv = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-listen", "1", "-i",
                            f"rtmp://127.0.0.1:{port}/live/{FAKE_KEY}", "-c", "copy", "-f", "flv", str(rx)],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(0.8)
        st = stream.Streamer(None)
        assert st.start(f"rtmp://127.0.0.1:{port}/live")
        _run(st, 3.5)
        assert st.status == "live"
        pids = [p.pid for p in st._procs]
        assert pids
        st.close()                                                     # quitting while live
        assert not any(_alive(p) for p in pids)
        assert st.status == "off" and st.error == ""
        srv.wait(10)
    finally:
        if srv.poll() is None:
            srv.kill()
            srv.wait()
    assert "h264" in _probe(rx, "-show_entries", "stream=codec_name", "-of", "csv=p=0")


@needs_ffmpeg
def test_refused_server_ends_in_error_after_retries():
    st = stream.Streamer(None)
    assert st.start(f"rtmp://127.0.0.1:{_free_port()}/live")          # nothing listens there
    assert _wait(lambda: st.status == "error", 20)
    assert st.error and FAKE_KEY not in st.error
    assert "refused" in st.error or "connection" in st.error or "server" in st.error
    st.close()
    assert st.status == "error"


@needs_ffmpeg
@posix
def test_server_dying_midstream_retries_then_errors(tmp_path):
    port = _free_port()
    srv = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-listen", "1", "-t", "2.5", "-i",
                            f"rtmp://127.0.0.1:{port}/live/{FAKE_KEY}", "-c", "copy", "-f", "flv",
                            str(tmp_path / "rx.flv")],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(0.8)
        st = stream.Streamer(None)
        assert st.start(f"rtmp://127.0.0.1:{port}/live")
        scr = _screen()
        t0 = time.time()
        while time.time() - t0 < 25 and st.status != "error":
            st.push(scr)
            time.sleep(1 / 60)
        assert st.status == "error"
        assert FAKE_KEY not in st.error
        st.close()
    finally:
        if srv.poll() is None:
            srv.kill()
        srv.wait()


def _fake_ffmpeg(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "fake-ffmpeg"
    p.write_text("#!/bin/sh\n" + body + "\n")
    p.chmod(0o755)
    return p


@posix
def test_stalled_consumer_never_blocks_push_and_is_reaped(tmp_path, monkeypatch):
    fake = _fake_ffmpeg(tmp_path, "echo $$ > " + str(tmp_path / "pid") + "\nexec sleep 60")
    monkeypatch.setattr(stream, "ffmpeg_path", lambda: str(fake))
    monkeypatch.setattr(stream, "_ENCODER", "libx264")
    monkeypatch.setattr(stream, "STALL_SECONDS", 1.0)
    monkeypatch.setattr(stream, "RETRY_PAUSES", (0.1,))
    st = stream.Streamer(None)
    assert st.start(str(tmp_path / "x.flv"))
    costs = _run(st, 4.0)                                              # the fake never reads stdin
    assert max(costs) < 50 and sum(costs) / len(costs) < 2
    assert st.dropped > 0                                              # frames were dropped, not queued
    assert _wait(lambda: st.status == "error", 10)
    assert "stopped accepting" in st.error
    pid = int((tmp_path / "pid").read_text())
    st.close()
    assert not _alive(pid)


@posix
def test_close_while_connecting_kills_the_child(tmp_path, monkeypatch):
    fake = _fake_ffmpeg(tmp_path, "echo $$ > " + str(tmp_path / "pid") + "\nexec sleep 60")
    monkeypatch.setattr(stream, "ffmpeg_path", lambda: str(fake))
    monkeypatch.setattr(stream, "_ENCODER", "libx264")
    st = stream.Streamer(None)
    assert st.start(str(tmp_path / "x.flv"))
    assert _wait(lambda: (tmp_path / "pid").exists(), 5)
    pid = int((tmp_path / "pid").read_text())
    t0 = time.time()
    st.close()
    assert time.time() - t0 < 8
    assert not _alive(pid)
    assert st.status == "off"


@needs_ffmpeg
def test_nothing_prints_the_key(tmp_path, capfd):
    st = stream.Streamer(None)
    st.start(f"rtmp://127.0.0.1:{_free_port()}/live")
    _wait(lambda: st.status == "error", 20)
    st.close()
    out = capfd.readouterr()
    for text in (out.out, out.err, st.error, st.notice, repr(st)):
        assert FAKE_KEY not in text


@posix
def test_close_during_encoder_probe_leaves_no_child(tmp_path, monkeypatch):
    fake = _fake_ffmpeg(tmp_path, "echo $$ > " + str(tmp_path / "pid") + "\nexec sleep 60")
    monkeypatch.setattr(stream, "ffmpeg_path", lambda: str(fake))
    st = stream.Streamer(None)                                          # the first child is the probe
    assert st.start(str(tmp_path / "x.flv"))
    assert _wait(lambda: (tmp_path / "pid").exists(), 5)
    pid = int((tmp_path / "pid").read_text())
    st.close()
    assert not _alive(pid)


@needs_ffmpeg
def test_stop_and_start_at_once_keeps_one_stream(tmp_path):
    st = stream.Streamer(None)
    try:
        assert st.start(str(tmp_path / "a.flv"))
        _run(st, 1.0)
        old = st._thread
        st.stop()
        assert st.start(str(tmp_path / "b.flv"))
        assert st.active and st.status == "connecting"
        for _ in range(40):
            _run(st, 0.25)
            if st.status == "live":
                break
        assert st.status == "live" and not old.is_alive()
        assert sum(p.poll() is None for p in st._procs if "ffmpeg" in str(p.args[0])) == 1
        st.stop()
        assert not st.active and st.status == "off"
    finally:
        st.close()
    assert not st._procs
