"""Finds the drawn underlines on the private screen, clicks each one, accepts the
first suggestion and compares the saved file. Then it repaints the window and
counts pixels that an earlier frame left behind. Usage: underlines.py BINARY FOLDER"""
import json, os, subprocess, sys, time
import numpy as np
from PIL import Image
from gi.repository import Gio, GLib

assert not os.environ["XDG_RUNTIME_DIR"].startswith("/run/"), "live session"
assert "/run/user/" not in os.environ["DBUS_SESSION_BUS_ADDRESS"], "live bus"
KDE = os.environ["XDG_CURRENT_DESKTOP"] == "KDE"
SCALE = float(os.environ["PROBE_SCALE"])
BINARY, FOLDER = sys.argv[1:]
RED = (0xC6, 0x28, 0x28)  # Spelling, light theme.
KEYS = {"ctrl": 29, "1": 2, "s": 31, "z": 44, "esc": 1, "shift": 42, "f8": 66}
bus = Gio.bus_get_sync(Gio.BusType.SESSION)

def call(name, path, iface, method, args=None, fds=None):
    if fds:
        return bus.call_with_unix_fd_list_sync(name, path, iface, method, args, None, 0, 9000, fds, None)[0].unpack()
    return bus.call_sync(name, path, iface, method, args, None, 0, 9000, None).unpack()

def shell(code):
    return call("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval", GLib.Variant("(s)", (code,)))

if KDE:
    import wl
    c = wl.Client()
    fake = c.bind("org_kde_kwin_fake_input", 4)
    c.send(fake, 0, wl.string("probe") + wl.string("isolated test"))
    def key(code, down): c.send(fake, 10, wl.u(code) + wl.u(int(down))); c.roundtrip()
    def button(down): c.send(fake, 2, wl.u(272) + wl.u(int(down))); c.roundtrip()
    def move(x, y): c.send(fake, 9, wl.fixed(x) + wl.fixed(y)); c.roundtrip()
    def capture():
        r, w = os.pipe()
        fds = Gio.UnixFDList.new()
        fds.append(w)
        info, = call("org.kde.KWin", "/org/kde/KWin/ScreenShot2", "org.kde.KWin.ScreenShot2", "CaptureWorkspace",
                     GLib.Variant("(a{sv}h)", ({"native-resolution": GLib.Variant("b", True)}, 0)), fds)
        os.close(w)
        with os.fdopen(r, "rb") as pipe:
            raw = pipe.read(info["stride"] * info["height"])
        a = np.frombuffer(raw, np.uint8).reshape(info["height"], info["stride"])[:, :info["width"] * 4]
        return a.reshape(info["height"], info["width"], 4)[:, :, 2::-1]
    count = iter(range(99))
    def maximize(on=True):
        js = FOLDER + "/max.js"
        on = str(on).lower()
        open(js, "w").write('workspace.windowList().filter(w => w.caption.includes("Nativefy")).forEach(w => { w.setMaximize(%s, %s); workspace.activeWindow = w; });' % (on, on))
        n, = call("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "loadScript", GLib.Variant("(ss)", (js, "max%d" % next(count))))
        call("org.kde.KWin", "/Scripting/Script%d" % n, "org.kde.kwin.Script", "run")
else:
    D = "org.gnome.Mutter.DisplayConfig"
    state = call(D, "/org/gnome/Mutter/DisplayConfig", D, "GetCurrentState")
    connector, mode = state[1][0][0][0], state[1][0][1][0]
    SCALE = min(mode[5], key=lambda s: abs(s - SCALE))
    call(D, "/org/gnome/Mutter/DisplayConfig", D, "ApplyMonitorsConfig", GLib.Variant(
        "(uua(iiduba(ssa{sv}))a{sv})", (state[0], 1, [(0, 0, SCALE, 0, True, [(connector, mode[0], {})])], {})))
    time.sleep(1)
    NAME = "org.gnome.Mutter.RemoteDesktop"
    session, = call(NAME, "/org/gnome/Mutter/RemoteDesktop", NAME, "CreateSession")
    remote = lambda method, args=None: call(NAME, session, NAME + ".Session", method, args)
    remote("Start")
    time.sleep(0.7)
    def key(code, down): remote("NotifyKeyboardKeycode", GLib.Variant("(ub)", (code, down)))
    def button(down): remote("NotifyPointerButton", GLib.Variant("(ib)", (272, down)))
    def move(x, y):
        for _ in range(20):  # The desktop accelerates the motion.
            px, py = json.loads(shell("global.get_pointer().slice(0, 2)")[1])
            if abs(px - x) < 2 and abs(py - y) < 2:
                break
            remote("NotifyPointerMotionRelative", GLib.Variant("(dd)", ((x - px) * 0.7, (y - py) * 0.7)))
            time.sleep(0.03)
    def capture():
        path = FOLDER + "/shot.png"
        call("org.gnome.Shell.Screenshot", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot", "Screenshot",
             GLib.Variant("(bbs)", (False, False, path)))
        return np.array(Image.open(path).convert("RGB"))
    shell("Main.messageTray.bannerBlocked = true; true")
    def maximize(on=True):
        shell("global.get_window_actors().forEach(a => a.meta_window.%s()); true" % ("maximize" if on else "unmaximize"))

def press(*names):
    for down, order in ((True, names), (False, names[::-1])):
        for name in order:
            key(KEYS[name], down)
            time.sleep(0.01)

def underlines(image):
    """Centers in logical pixels, in reading order."""
    ratio = SCALE
    y, x = np.nonzero((image[:, :, 0].astype(int) - image[:, :, 1:].max(axis=2) > 60) & (image[:, :, 0] > 190))
    boxes = []
    for px, py in sorted(zip(x, y)):
        for b in boxes:
            if px - b[2] <= 4 * ratio and b[1] - 4 * ratio <= py <= b[3] + 4 * ratio:
                b[1], b[2], b[3] = min(b[1], py), max(b[2], px), max(b[3], py)
                break
        else:
            boxes.append([px, py, px, py])
    boxes = [b for b in boxes if b[2] - b[0] > 14 * ratio and b[3] - b[1] < 5 * ratio]
    boxes.sort(key=lambda b: (round(b[1] / (8 * ratio)), b[0]))
    return [((b[0] + b[2]) / 2 / ratio, b[3] / ratio, (b[2] - b[0]) / ratio) for b in boxes]

def leftovers(name):
    """Pixels that change when the same window is painted anew. The caret blinks."""
    before = capture()
    maximize(False)
    time.sleep(0.5)
    maximize()
    time.sleep(0.8)
    after = capture()
    changed = (np.abs(before.astype(int) - after) > 4).any(axis=2)
    for x in np.nonzero(changed.any(axis=0))[0]:
        if changed[:, x].sum() >= 14 * SCALE:
            changed[:, x] = False
    if changed.any():
        Image.fromarray(before).save("%s/left-%s.png" % (FOLDER, name))
        y, x = np.nonzero(changed)
        print("LEFT", name, int(changed.sum()), "pixels, x %d-%d, y %d-%d" % (x.min(), x.max(), y.min(), y.max()))
    return int(changed.sum())

PIECES = ("The measured response of teh cells was stable, and this long paragraph keeps running so that it wraps ",
          "several times. The family 👨‍👩‍👧‍👦 and the flag 🇧🇷 come before teh middle, and a cafe\u0301 was near ",
          "the laboratory when we repeated teh analysis of every sample in the cohort.\r\n\r\n",
          "Short line with teh word.\n", "\n",
          "The final paragraph is also long enough to wrap in a narrow window, because we describe how the 👩🏽‍🔬 ",
          "and her colleagues compared teh groups before the end of the study, and then teh")
TEXT = "".join(PIECES)
path = FOLDER + "/a.txt"
read = lambda: open(path, newline="", encoding="utf-8").read()
open(path, "w", newline="", encoding="utf-8").write(TEXT)
starts = [i for i in range(len(TEXT)) if TEXT.startswith("teh", i)]
app = subprocess.Popen([BINARY, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2.5)
maximize()
time.sleep(1.5)
press("shift")
move(600, 400)
time.sleep(0.4)
image = capture()
Image.fromarray(image).save(FOLDER + "/first.png")
found = underlines(image)
good = left = 0
for i in range(min(len(found), len(starts))):
    now = underlines(capture())
    if len(now) != len(starts):
        print("BAD count", i, len(now))
        continue
    x, bottom, _ = now[i]
    move(x, bottom - 8)
    time.sleep(0.1)
    button(True); button(False)
    time.sleep(0.3)
    if i == 2:
        Image.fromarray(capture()).save(FOLDER + "/popup.png")
        left += leftovers("popup")
    press("ctrl", "1")
    time.sleep(0.15)
    press("ctrl", "s")
    time.sleep(0.4)
    at = starts[i]
    if read() == TEXT[:at] + "the" + TEXT[at + 3:]:
        good += 1
    else:
        print("BAD", i, (round(x), round(bottom)), [j for j, s in enumerate(starts) if read()[s:s + 3] == "the"])
    press("ctrl", "z")
    time.sleep(0.1)
    press("ctrl", "s")
    time.sleep(1.2)
    if read() != TEXT:
        print("BAD undo", i)
        break
    if i < 3:
        press("ctrl", "s")  # A short notice replaces a long one.
        time.sleep(0.4)
        left += leftovers("undo%d" % i)
widths = sorted(round(w) for _, _, w in found)
print("result scale %.2f, image %dx%d: %d underlines of %d, %d right, %d pixels left over, widths %s" % (
    SCALE, image.shape[1], image.shape[0], len(found), len(starts), good, left, widths))
app.kill()
