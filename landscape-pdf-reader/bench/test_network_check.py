import contextlib
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import network_check
from test_x11_input import FIRST, TOOLS
from test_x11_input import STUB as WINDOWS

STUB = [sys.executable, str(Path(__file__).with_name("network_stub.py"))]
TRACE = """\
10 execve("/usr/bin/reader", [""...], 0x7ffd /* 9 vars */) = 0
10 execve("/usr/local/bin/missing", [""...], 0x7ffd /* 9 vars */) = -1 ENOENT (No such file)
11 execve("/usr/bin/worker", [""...], 0x7ffd /* 9 vars */ <unfinished ...>
10 connect(3, {sa_family=AF_UNIX, sun_path=@"/tmp/.X11-unix/X1"}, 20) = 0
11 <... execve resumed>) = 0
10 socket(AF_NETLINK, SOCK_RAW|SOCK_CLOEXEC, NETLINK_ROUTE) = 4
10 bind(4, {sa_family=AF_NETLINK, nl_pid=0, nl_groups=00000000}, 12) = 0
10 socket(AF_INET, SOCK_DGRAM, IPPROTO_IP) = 5
10 sendmsg(3, {msg_name=NULL, msg_namelen=0, msg_iov=[{iov_base=""..., iov_len=9}]}, 0) = 9
"""


class Trace(unittest.TestCase):
    def test_local_sockets_pass(self):
        seen = network_check.read_trace(TRACE)
        self.assertEqual(seen, {
            "network": {}, "unix": {"connect @/tmp/.X11-unix/X1": 1},
            "netlink": {"NETLINK_ROUTE": 1}, "unused": {"AF_INET": 1},
            "programs": {"reader": 1, "worker": 1}})

    def test_network_use(self):
        for line, name in (
                ('connect(5, {sa_family=AF_INET, sin_port=htons(443), '
                 'sin_addr=inet_addr("192.0.2.1")}, 16 <unfinished ...>',
                 "connect AF_INET 192.0.2.1 port 443"),
                ('connect(5, {sa_family=AF_INET, sin_port=htons(53), '
                 'sin_addr=inet_addr("127.0.0.53")}, 16) = 0',
                 "connect AF_INET 127.0.0.53 port 53 (DNS lookup) (loopback)"),
                ('sendto(5, ""..., 9, 0, {sa_family=AF_INET6, sin6_port=htons(9), '
                 'sin6_flowinfo=htonl(0), inet_pton(AF_INET6, "::ffff:127.0.0.1", &sin6_addr), '
                 'sin6_scope_id=0}, 28) = 9', "sendto AF_INET6 127.0.0.1 port 9 (loopback)"),
                ('<... sendmmsg resumed>[{msg_hdr={msg_name={sa_family=AF_INET, '
                 'sin_port=htons(9), sin_addr=inet_addr("192.0.2.1")}}}], 1, 0) = 1',
                 "sendmmsg AF_INET 192.0.2.1 port 9"),
                ('connect(5, {sa_family=AF_UNIX, '
                 'sun_path="/run/systemd/resolve/io.systemd.Resolve"}, 42) = 0',
                 "connect AF_UNIX /run/systemd/resolve/io.systemd.Resolve (DNS lookup)"),
                ('connect(5, {sa_family=AF_BLUETOOTH, sa_data=""...}, 16) = 0',
                 "connect AF_BLUETOOTH"),
                ("io_uring_setup(8, {flags=0}) = 6", "io_uring used, which can hide connections")):
            with self.subTest(name):
                self.assertEqual(network_check.read_trace(f"12345 {line}\n")["network"], {name: 1})


@unittest.skipUnless(all(map(shutil.which, (*TOOLS, "strace"))),
                     "needs strace, " + ", ".join(TOOLS))
class Control(unittest.TestCase):
    def run_check(self, script, *command):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "script"
            path.write_text(script)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = network_check.main(["--script", str(path), "--", *command])
        self.assertNotIn("SECRET", out.getvalue())
        return code, out.getvalue()

    def test_attempts_are_detected(self):
        for mode, name, count in (("connect", "connect AF_INET 127.0.0.1", 1),
                                  ("ipv6", "connect AF_INET6 ::1", 1),
                                  ("thread", "connect AF_INET 127.0.0.1", 2),
                                  ("child", "connect AF_INET 127.0.0.1", 1),
                                  ("orphan", "connect AF_INET 127.0.0.1", 1),
                                  ("send", "sendto AF_INET 127.0.0.1", 1),
                                  ("browser", "xdg-open started", 1)):
            with self.subTest(mode):
                code, text = self.run_check("", *STUB, mode)
                self.assertEqual((code, text.count(name)), (1, count), text)
                self.assertNotIn("ERROR", text)

    def test_local_sockets_pass(self):
        code, text = self.run_check("", *STUB, "local")
        self.assertEqual(code, 0, text)
        self.assertIn("1 x connect /no/such/socket", text)
        self.assertIn("1 x NETLINK_ROUTE", text)

    def test_incomplete_runs_fail(self):
        code, text = self.run_check("", *STUB, "crash")
        self.assertEqual(code, 1)
        self.assertIn("exited with code 3", text)

    def test_window_program_with_input(self):
        with tempfile.TemporaryDirectory() as folder:
            command = [*WINDOWS, f"{folder}/events"]
            start = f'wait "{FIRST}"\nfocus "{FIRST}"\ntype SECRET\n'
            code, text = self.run_check(start + "key ctrl+q\nexited 5\n", *command)
            self.assertEqual(code, 0, text)
            self.assertIn(".X11-unix", text)
            code, text = self.run_check(start + "type SECRET SECRET\n", *command)
            self.assertEqual(code, 1)
            self.assertIn("ERROR: script line 4", text)


if __name__ == "__main__":
    unittest.main()
