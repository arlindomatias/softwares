"""Grabs Ctrl+Alt+A on the private Xwayland root and counts presses."""
import ctypes as C, os, time
assert os.environ["DISPLAY"] != ":0" and not os.environ["XDG_RUNTIME_DIR"].startswith("/run/"), "live session"
x = C.CDLL("libX11.so.6")
x.XOpenDisplay.restype = C.c_void_p
d = C.c_void_p(x.XOpenDisplay(None))
x.XDefaultRootWindow.argtypes = [C.c_void_p]; x.XDefaultRootWindow.restype = C.c_ulong
x.XKeysymToKeycode.argtypes = [C.c_void_p, C.c_ulong]
x.XGrabKey.argtypes = [C.c_void_p, C.c_int, C.c_uint, C.c_ulong, C.c_int, C.c_int, C.c_int]
x.XPending.argtypes = [C.c_void_p]; x.XNextEvent.argtypes = [C.c_void_p, C.c_void_p]
x.XSync.argtypes = [C.c_void_p, C.c_int]
root = x.XDefaultRootWindow(d)
code = x.XKeysymToKeycode(d, ord("a"))
for extra in (0, 2, 16, 18):  # with and without CapsLock and NumLock
    x.XGrabKey(d, code, 4 | 8 | extra, root, 1, 1, 1)
x.XSync(d, 0)
print("grab installed", flush=True)
event = C.create_string_buffer(192)
end = time.time() + 30
while time.time() < end:
    while x.XPending(d):
        x.XNextEvent(d, event)
        if C.cast(event, C.POINTER(C.c_int))[0] == 2:
            print("X11 grab: key press received", flush=True)
    time.sleep(0.05)
