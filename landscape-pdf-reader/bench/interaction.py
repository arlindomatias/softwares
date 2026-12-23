#!/usr/bin/env python3
"""Time subtab switches, scrolling and selection with the script built into reader-desktop.

See README.md.
"""
import argparse
import json
import math
import os
import shutil
import signal
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from first_page import (BenchError, PrivateDisplay, environment, percentile, scrub, sha256, spawn,
                        stop, tree, tree_rss_kib, warm)

SWITCHES = 30  # exact number of lines
FRAMES = 300  # smallest number of lines
SELECTIONS = 30  # exact number of lines, or none from builds before milestone 3
SWITCH_TARGET_MS = 100
SELECTION_TARGET_MS = 100
FRAME_TARGET_MS = 16.7
FRAME_TARGET_SHARE = 0.95
LOST_FRAME_MS = 25  # one and a half intervals at 60 Hz
DISPLAYS = {
    "x11": "private Xwayland, 1280x900, scale 1, composed in software, not the real desktop",
    "wayland": "private KWin, 1280x900, scale 1, composed in software, not the real desktop",
    "real": "user session",
}


def parse(text):
    """Return the switch, frame and selection times. Any departure from the contract is an error."""
    times = {"subtab_switch": [], "frame": [], "selection": []}
    lines = text.splitlines()
    for number, line in enumerate(lines, 1):
        try:
            record = json.loads(line)
        except ValueError:
            raise BenchError(f"line {number} is not JSON: {line[:80]!r}") from None
        if record == {"event": "done"}:
            if number != len(lines):
                raise BenchError(f"output continues after done, line {number + 1}")
            break
        ms = record.get("ms") if isinstance(record, dict) else None
        if (type(ms) not in (int, float) or not math.isfinite(ms) or ms < 0
                or set(record) != {"event", "ms"} or record["event"] not in times):
            raise BenchError(f"line {number} breaks the contract: {line[:80]!r}")
        times[record["event"]].append(ms)
    else:
        raise BenchError(f"no done line after {len(lines)} lines")
    if len(times["subtab_switch"]) != SWITCHES:
        raise BenchError(f"{len(times['subtab_switch'])} subtab_switch lines, expected {SWITCHES}")
    if len(times["frame"]) < FRAMES:
        raise BenchError(f"{len(times['frame'])} frame lines, expected at least {FRAMES}")
    if len(times["selection"]) not in (0, SELECTIONS):
        raise BenchError(f"{len(times['selection'])} selection lines, expected {SELECTIONS}")
    return times


def latency(samples, target):
    p95 = percentile(samples, 95)
    return {"n": len(samples), "median_ms": statistics.median(samples), "p95_ms": p95,
            "max_ms": max(samples), "target": f"p95 at most {target} ms", "met": p95 <= target}


def summarize(times):
    frames, selections = times["frame"], times["selection"]
    share = sum(ms <= FRAME_TARGET_MS for ms in frames) / len(frames)
    return {
        "subtab_switch": latency(times["subtab_switch"], SWITCH_TARGET_MS),
        "frame": {"n": len(frames), "share_within_16_7_ms": share,
                  "p95_ms": percentile(frames, 95), "max_ms": max(frames),
                  "over_25_ms": sum(ms > LOST_FRAME_MS for ms in frames),
                  "target": f"at least {FRAME_TARGET_SHARE:.0%} within {FRAME_TARGET_MS} ms",
                  "met": share >= FRAME_TARGET_SHARE},
        "selection": latency(selections, SELECTION_TARGET_MS) if selections else None,
    }


def drivers(pid):
    """Return GPU devices held open by the process tree and whether llvmpipe threads run."""
    devices, software = set(), False
    for member in tree(pid):
        try:
            devices |= {link for fd in os.listdir(f"/proc/{member}/fd")
                        if (link := os.readlink(f"/proc/{member}/fd/{fd}")).startswith(
                            ("/dev/dri/", "/dev/nvidia"))}
            software |= any(Path(f"/proc/{member}/task/{task}/comm").read_text().startswith(
                "llvmpipe") for task in os.listdir(f"/proc/{member}/task"))
        except OSError:
            pass  # the process or one of its files is already gone
    return devices, software


def measure(command, env, timeout, seen):
    """Run the program once and return its output. Note in seen what it used."""
    try:
        process = spawn(command, env | {"READER_BENCH": "interaction"}, subprocess.PIPE)
    except OSError as error:
        raise BenchError(f"spawn failed: {error.strerror}") from None
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                text = process.communicate(timeout=0.5)[0]
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() > deadline:
                    raise BenchError("timeout waiting for exit") from None
            devices, software = drivers(process.pid)
            seen["gpu_devices_open"] = sorted(devices.union(seen["gpu_devices_open"]))
            seen["llvmpipe_threads"] |= software
            seen["peak_rss_kib"] = max(seen["peak_rss_kib"], tree_rss_kib(process.pid))
        if process.returncode:
            raise BenchError(f"exit code {process.returncode}")
        return text.decode(errors="replace")
    finally:
        stop(process)


def run(args, env):
    executable = shutil.which(args.command[0])
    if not executable:
        raise BenchError(f"command not found: {args.command[0]}")
    executable = os.path.realpath(executable)
    pdf = os.path.realpath(args.pdf)
    digest = sha256(pdf)
    args.private_display = args.display != "real"
    report = {
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": args.note,
        "command": args.command,
        "percentile_method": "nearest rank",
        "timeout_s": args.timeout,
        "environment": environment(args, executable) | {"display": DISPLAYS[args.display]},
        "pdf": {"name": os.path.basename(pdf), "bytes": os.path.getsize(pdf), "sha256": digest},
        "observed": {"gpu_devices_open": [], "llvmpipe_threads": False, "peak_rss_kib": 0},
        "error": None,
    }
    warm([pdf, executable])
    try:
        text = measure([*args.command, pdf],
                       env | dict(item.split("=", 1) for item in args.env), args.timeout,
                       report["observed"])
        report["samples_ms"] = parse(text)
        report["summary"] = summarize(report["samples_ms"])
    except BenchError as error:
        report["error"] = str(error)
    report["pdf"]["unchanged"] = sha256(pdf) == digest
    return scrub(report)


def rendering(observed):
    """Say what the open devices prove. An open GPU device does not prove its use."""
    if observed["gpu_devices_open"]:
        return "the program held a GPU device open, so it probably drew on the GPU"
    if observed["llvmpipe_threads"]:
        return "the program drew in software with llvmpipe"
    return "unknown, no GPU device and no llvmpipe thread was seen"


def latency_lines(name, summary):
    return [f"{name}, {summary['n']} samples: median {summary['median_ms']:.1f} ms, "
            f"p95 {summary['p95_ms']:.1f} ms, max {summary['max_ms']:.1f} ms",
            f"  Target {summary['target']}: {'met' if summary['met'] else 'MISSED'}"]


def text_summary(report):
    lines = [f"Program: {' '.join(report['command'])}", f"PDF: {report['pdf']['name']}",
             f"Display: {report['environment']['display']}", f"Note: {report['note'] or 'none'}",
             f"Rendering: {rendering(report['observed'])}", ""]
    if report["error"]:
        lines.append(f"FAILED: {report['error']}. No statistics.")
    else:
        frame, selection = report["summary"]["frame"], report["summary"]["selection"]
        lines += [
            *latency_lines("Subtab switch", report["summary"]["subtab_switch"]),
            f"Frames, {frame['n']} samples: {frame['share_within_16_7_ms']:.1%} within "
            f"{FRAME_TARGET_MS} ms, p95 {frame['p95_ms']:.1f} ms, max {frame['max_ms']:.1f} ms",
            f"  Target {frame['target']}: {'met' if frame['met'] else 'MISSED'}",
            f"  Above {LOST_FRAME_MS} ms, a lost frame at 60 Hz: {frame['over_25_ms']}",
            *(latency_lines("Selection", selection) if selection else
              ["Selection: NOT MEASURED. The program printed no selection lines."]),
            f"Percentile: {report['percentile_method']}.",
        ]
    lines.append("PDF unchanged." if report["pdf"]["unchanged"] else "ERROR: THE PDF CHANGED.")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--timeout", type=float, default=120, help="seconds for the whole run")
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--display", choices=("x11", "wayland"), default="x11",
                       help="kind of private display")
    where.add_argument("--real-desktop", dest="display", action="store_const", const="real",
                       help="open a window on the user's desktop")
    parser.add_argument("--env", action="append", default=[], metavar="KEY=VALUE")
    parser.add_argument("--version-command", help='for example "reader-desktop --version"')
    parser.add_argument("--screen-scale", type=float)
    parser.add_argument("--note", default="")
    parser.add_argument("--out", default=str(Path(__file__).parent / "results"))
    parser.add_argument("command", nargs="+", help="program under test, after --")
    args = parser.parse_args(argv)
    if any("=" not in item for item in args.env):
        parser.error("--env needs KEY=VALUE")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        if args.display == "real":
            print("WARNING: a window will open on your desktop and take the keyboard focus.",
                  file=sys.stderr, flush=True)
            report = run(args, dict(os.environ))
        else:
            with PrivateDisplay() as display:
                report = run(args, display.wayland_env() if args.display == "wayland"
                             else display.env)
    except BenchError as error:
        sys.exit(f"error: {error}")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = out / f"interaction-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}"
    summary = text_summary(report)
    Path(f"{stem}.json").write_text(json.dumps(report, indent=1) + "\n")
    Path(f"{stem}.txt").write_text(summary + "\n")
    print(f"{summary}\nSaved: {scrub(str(stem))}.json")
    return 1 if report["error"] or not report["pdf"]["unchanged"] else 0


if __name__ == "__main__":
    sys.exit(main())
