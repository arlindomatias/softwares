"""Minimal Wayland wire client for probing. Only ever run inside iso.sh."""
import array, os, select, socket, struct, time

assert not os.environ["XDG_RUNTIME_DIR"].startswith("/run/"), "live session"

def u(v):
    return struct.pack("<I", v)

def fixed(v):
    return struct.pack("<i", int(v * 256))

def string(s):
    b = s.encode() + b"\0"
    return u(len(b)) + b + b"\0" * (-len(b) % 4)

class Client:
    def __init__(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"]))
        self.next_id, self.buf, self.fds, self.handlers = 2, b"", [], {}
        self.globals = {}
        registry = self.new(self._global)
        self.send(1, 1, u(registry))
        self.registry = registry
        self.roundtrip()

    def _global(self, op, body):
        if op == 0:
            name, n = struct.unpack_from("<II", body)
            iface = body[8:8 + n - 1].decode()
            version, = struct.unpack_from("<I", body, 8 + n + (-n % 4))
            self.globals.setdefault(iface, (name, version))

    def new(self, handler=None):
        i = self.next_id
        self.next_id += 1
        if handler:
            self.handlers[i] = handler
        return i

    def bind(self, iface, version, handler=None):
        name, offered = self.globals[iface]
        i = self.new(handler)
        self.send(self.registry, 0, u(name) + string(iface) + u(min(version, offered)) + u(i))
        return i

    def send(self, obj, op, body=b"", fds=()):
        msg = struct.pack("<II", obj, ((8 + len(body)) << 16) | op) + body
        anc = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", fds))] if fds else []
        self.sock.sendmsg([msg], anc)

    def pump(self, seconds, done=lambda: False):
        end = time.time() + seconds
        while time.time() < end and not done():
            if not select.select([self.sock], [], [], 0.05)[0]:
                continue
            data, anc, _, _ = self.sock.recvmsg(65536, socket.CMSG_SPACE(64 * 4))
            if not data:
                raise ConnectionError("compositor closed the connection")
            for level, kind, payload in anc:
                if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                    self.fds += array.array("i", payload[:len(payload) // 4 * 4]).tolist()
            self.buf += data
            while len(self.buf) >= 8:
                obj, word = struct.unpack_from("<II", self.buf)
                size, op = word >> 16, word & 0xFFFF
                if len(self.buf) < size:
                    break
                body, self.buf = self.buf[8:size], self.buf[size:]
                if obj == 1 and op == 0:
                    raise ConnectionError("protocol error: %r" % body)
                if obj in self.handlers:
                    self.handlers[obj](op, body)

    def roundtrip(self):
        done = []
        cb = self.new(lambda op, body: done.append(1))
        self.send(1, 0, u(cb))
        self.pump(5, lambda: done)
