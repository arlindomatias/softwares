#!/usr/bin/env python3
"""Fake readers with a known delay, for testing first_page.py."""
import argparse
import sys
import time

parser = argparse.ArgumentParser()
parser.add_argument("--delay", type=float, default=0.2, help="seconds")
parser.add_argument("--mode", choices=("event", "silent", "hang", "crash", "damage", "window"),
                    default="event")
parser.add_argument("--log", help="window mode: append the monotonic paint time here")
parser.add_argument("pdf")
args = parser.parse_args()

if args.mode == "window":
    import tkinter
    root = tkinter.Tk()
    canvas = tkinter.Canvas(root, width=500, height=600, background="white")
    canvas.pack()

    def paint():
        with open(args.pdf, "rb") as file:
            blank = b"/Contents" not in file.read()
        if not blank:
            for y in range(40, 560, 12):
                canvas.create_rectangle(40, y, 460, y + 5, fill="black")
        root.update()
        if args.log:
            with open(args.log, "a") as log:
                log.write(f"{time.monotonic_ns()}\n")

    # Show the empty window at once and the page only after the delay.
    root.update()
    root.after(int(args.delay * 1000), paint)
    root.mainloop()

if args.mode == "hang":
    time.sleep(60)
time.sleep(args.delay)
if args.mode == "damage":
    with open(args.pdf, "ab") as file:
        file.write(b"x")
if args.mode != "silent":
    print('{"event":"first_page"}', flush=True)
sys.exit(3 if args.mode == "crash" else 0)
