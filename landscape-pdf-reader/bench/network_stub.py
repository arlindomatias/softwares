"""Fake programs for test_network_check.py. Every address is on this computer."""
import os
import shutil
import socket
import subprocess
import sys
import threading


def closed_port(family, host, kind=socket.SOCK_STREAM):
    with socket.socket(family, kind) as probe:
        probe.bind((host, 0))
        return probe.getsockname()[1]


def connect(family=socket.AF_INET, host="127.0.0.1"):
    port = closed_port(family, host)
    with socket.socket(family) as client:
        client.connect_ex((host, port))


mode = sys.argv[1]
print("SECRET page text")
if mode == "connect":
    connect()
elif mode == "ipv6":
    connect(socket.AF_INET6, "::1")
elif mode == "thread":
    # Two threads, so that strace can interleave their calls.
    threads = [threading.Thread(target=connect) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
elif mode == "child":
    subprocess.run([sys.executable, __file__, "connect"], check=True)
elif mode == "orphan":
    # The child lives on in its own session after this program ends.
    subprocess.Popen([sys.executable, "-c", "import subprocess, sys, time; time.sleep(0.5);"
                      "subprocess.run(sys.argv[1:])", sys.executable, __file__, "connect"],
                     start_new_session=True)
elif mode == "send":
    port = closed_port(socket.AF_INET, "127.0.0.1", socket.SOCK_DGRAM)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.sendto(b"SECRET", ("127.0.0.1", port))
elif mode == "browser":
    # Only the empty xdg-open of network_check.py may run, never the real one.
    opener = shutil.which("xdg-open") or ""
    if not os.path.basename(os.path.dirname(opener)).startswith("reader-net-"):
        sys.exit("refused: this xdg-open is not the stub")
    subprocess.run([opener, "SECRET"], check=True)
elif mode == "local":
    with socket.socket(socket.AF_UNIX) as client:
        client.connect_ex("/no/such/socket")
    with socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, 0) as client:
        client.bind((0, 0))
elif mode == "crash":
    sys.exit(3)
