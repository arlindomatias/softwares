#!/usr/bin/env python3
"""Run a program off screen with scripted input and fail if it uses the network.

python3 bench/network_check.py [--script FILE] -- target/release/reader-desktop Methods.pdf

See README.md for what strace can and cannot see.
"""
import argparse
import ipaddress
import os
import re
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

from first_page import BenchError, scrub
from x11_input import App, run_script

CALLS = "execve,execveat,socket,connect,bind,sendto,sendmsg,sendmmsg,io_uring_setup"
LINE = re.compile(r"(\d+) +(?:<\.\.\. )?(\w+)(?:\(| resumed>)(.*)")
ADDRESS = re.compile(r"sa_family=(\w+)([^}]*)")
HOST = re.compile(r'inet_addr\("([^"]+)"|"([^"]+)", &sin6_addr')
PORT = re.compile(r"port=htons\((\d+)\)")
UNIX_PATH = re.compile(r'sun_path=(@?)"([^"]*)"')
# The C library can ask these services for a host name over a local socket.
RESOLVERS = ("/run/systemd/resolve/", "/run/avahi-daemon/")


def internet(call, family, text):
    """Describe one use of a socket that is not local."""
    host, port = HOST.search(text), PORT.search(text)
    words = [call, family]
    if host:
        address = ipaddress.ip_address(host[1] or host[2])
        address = getattr(address, "ipv4_mapped", None) or address
        words.append(str(address))
    if port:
        words.append(f"port {port[1]}")
    if port and port[1] == "53":
        words.append("(DNS lookup)")
    if host and address.is_loopback:
        words.append("(loopback)")
    return " ".join(words)


def read_trace(text):
    """Count what the traced processes did. Only network holds violations."""
    seen = {name: Counter() for name in ("network", "unix", "netlink", "unused", "programs")}
    starting = {}
    for line in text.splitlines():
        match = LINE.match(line)
        if not match:
            continue
        pid, call, rest = match.groups()
        if call in ("execve", "execveat"):
            if path := re.search(r'"([^"]+)"', rest):
                starting[pid] = os.path.basename(path[1])
            if rest.endswith(" = 0") and pid in starting:
                program = starting.pop(pid)
                seen["programs"][program] += 1
                if program == "xdg-open":
                    seen["network"]["xdg-open started, which opens a browser"] += 1
        elif call == "io_uring_setup":
            seen["network"]["io_uring used, which can hide connections"] += 1
        elif call == "socket" and (made := re.match(r"(AF_\w+), [^,]+, (\w+)", rest)):
            if made[1] == "AF_NETLINK":
                seen["netlink"][made[2]] += 1
            elif made[1] != "AF_UNIX":
                seen["unused"][made[1]] += 1
        for family, address in ADDRESS.findall(rest):
            if family == "AF_UNIX":
                path = UNIX_PATH.search(address)
                name = path[1] + path[2] if path else "unnamed"
                if any(folder in name for folder in RESOLVERS):
                    seen["network"][f"{call} AF_UNIX {name} (DNS lookup)"] += 1
                else:
                    seen["unix"][f"{call} {name}"] += 1
            elif family != "AF_NETLINK":
                seen["network"][internet(call, family, address)] += 1
    return seen


def failure(error):
    """Return the message without the script line, which can hold typed text."""
    if error.__cause__ and (number := re.match(r"line \d+", str(error))):
        return f"script {number[0]}: {error.__cause__}"
    return str(error)


def check(command, lines, timeout=20):
    """Run the program under strace. Return what it did and an error or None."""
    for tool in ("strace", command[0]):
        if not shutil.which(tool):
            raise BenchError(f"command not found: {tool}")
    error = None
    with tempfile.TemporaryDirectory(prefix="reader-net-") as folder:
        trace, browser = Path(folder) / "trace", Path(folder) / "xdg-open"
        trace.touch()
        browser.write_text("#!/bin/sh\n")
        browser.chmod(0o755)
        # -s 0 keeps typed text, page text and arguments out of the trace.
        strace = ["strace", "-f", "--seccomp-bpf", "--kill-on-exit", "-qq", "-s", "0",
                  "-e", f"trace={CALLS}", "-e", "signal=none", "-o", str(trace), "--"]
        try:
            with App([*strace, *command], quiet=True,
                     env={"PATH": f"{folder}:{os.environ['PATH']}"}) as app:
                run_script(app, lines)
                # A killed strace could lose the end of the trace.
                if code := app.wait_exit(timeout):
                    raise BenchError(f"the program exited with code {code}")
        except BenchError as problem:
            error = failure(problem)
        seen = read_trace(trace.read_text(errors="replace"))
    if not seen["programs"]:
        error = "strace recorded nothing" + (f", {error}" if error else "")
    return seen, error


def summary(command, seen, error):
    def section(title, counts):
        return [f"{title}:" if counts else f"{title}: none",
                *(f"  {count} x {name}" for name, count in sorted(counts.items()))]

    lines = [f"Program: {os.path.basename(command[0])}",
             *section("Network use", seen["network"]),
             *section("Allowed, local sockets", seen["unix"]),
             *section("Allowed, netlink sockets", seen["netlink"]),
             *section("Other sockets created, not a connection yet", seen["unused"]),
             *section("Programs started", seen["programs"])]
    if error:
        lines.append(f"ERROR: {error}. The run is incomplete, so it proves nothing.")
    lines.append("FAILED" if error or seen["network"] else "PASSED: no network use was seen.")
    return scrub("\n".join(lines))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--script", default=str(Path(__file__).with_name("network_reader.txt")),
                        help="commands for x11_input.py, by default the ones for our reader")
    parser.add_argument("command", nargs="+", help="program under test, after --")
    args = parser.parse_args(argv)
    try:
        seen, error = check(args.command, Path(args.script).read_text().splitlines())
    except (BenchError, OSError) as problem:
        sys.exit(f"error: {scrub(str(problem))}")
    print(summary(args.command, seen, error))
    return 1 if error or seen["network"] else 0


if __name__ == "__main__":
    sys.exit(main())
