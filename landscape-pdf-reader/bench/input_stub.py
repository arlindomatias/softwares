"""Two windows that log every pointer and key event as JSON lines, for test_x11_input.py."""
import json
import sys
import tkinter

log = open(sys.argv[1], "a", buffering=1)


def watch(window, name):
    def note(kind, **data):
        log.write(json.dumps({"window": name, "kind": kind, **data}) + "\n")

    window.title(name)
    window.bind("<Button>", lambda e: note("press", button=e.num, x=e.x, y=e.y))
    window.bind("<ButtonRelease>", lambda e: note("release", button=e.num, x=e.x, y=e.y))
    window.bind("<Motion>", lambda e: note("motion", state=e.state, x=e.x, y=e.y))
    window.bind("<Key>", lambda e: note("key", name=e.keysym, char=e.char, state=e.state))


root = tkinter.Tk()
root.geometry("300x200+50+60")
root.configure(background="#ff0000")
other = tkinter.Toplevel(root, background="#0000ff")
other.geometry("300x200+500+60")
watch(root, "First window")
watch(other, "Second window")
root.bind("<Control-c>", lambda _: (root.clipboard_clear(), root.clipboard_append("SECRET")))
root.bind("<Control-q>", lambda _: root.destroy())
root.mainloop()
