"""ext-data-control client with no window and no focus. Usage: datacontrol.py read|write"""
import os, sys
import wl
c = wl.Client()
if "ext_data_control_manager_v1" not in c.globals:
    print("data-control: not offered by this compositor")
    sys.exit()
offers, current = {}, {}
def offer_handler(oid):
    offers[oid] = []
    return lambda op, body: offers[oid].append(body[4:4 + int.from_bytes(body[:4], "little") - 1].decode())
def device(op, body):
    oid = int.from_bytes(body[:4], "little") if body else 0
    if op == 0:
        c.handlers[oid] = offer_handler(oid)
    elif op == 1:
        current["clipboard"] = oid
    elif op == 3:
        current["primary"] = oid
seat = c.bind("wl_seat", 1)
manager = c.bind("ext_data_control_manager_v1", 1)
dev = c.new(device)
c.send(manager, 1, wl.u(dev) + wl.u(seat))
c.roundtrip(); c.roundtrip()

if sys.argv[1] == "read":
    for name in ("clipboard", "primary"):
        oid = current.get(name)
        if not oid:
            print(f"data-control {name}: empty")
            continue
        r, w = os.pipe()
        mime = "text/plain;charset=utf-8"
        c.send(oid, 0, wl.string(mime), [w])
        os.close(w)
        c.roundtrip()
        os.set_blocking(r, False)
        data = b""
        for _ in range(40):
            c.pump(0.05)
            try:
                chunk = os.read(r, 4096)
                if not chunk:
                    break
                data += chunk
            except BlockingIOError:
                pass
        print(f"data-control {name}: {data.decode()!r}")
else:
    def source(op, body):
        if op == 0 and c.fds:
            fd = c.fds.pop(0)
            os.write(fd, b"SYNTH-WRITE")
            os.close(fd)
    for op in (0, 2):
        src = c.new(source)
        c.send(manager, 0, wl.u(src))
        c.send(src, 0, wl.string("text/plain;charset=utf-8"))
        c.send(src, 0, wl.string("text/plain"))
        c.send(dev, op, wl.u(src))
    c.roundtrip()
    print("data-control: wrote both selections", flush=True)
    c.pump(15)
