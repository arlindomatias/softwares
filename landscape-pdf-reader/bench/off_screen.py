"""Run a command on a private, off-screen display. Nothing opens on the desktop.

python3 bench/off_screen.py [--wayland] [--shot FILE.png] -- command ...
"""

import argparse
import subprocess
import sys

from first_page import BenchError, PrivateDisplay, write_png


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--wayland", action="store_true", help="use Wayland in place of X11")
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--shot", metavar="FILE", help="save the X11 screen when the time is up")
    parser.add_argument("command", nargs="+")
    args = parser.parse_args()
    if args.wayland and args.shot:
        parser.error("--shot needs X11")
    try:
        with PrivateDisplay() as display:
            env = dict(display.env)
            if args.wayland:
                del env["DISPLAY"]
                env |= {"WAYLAND_DISPLAY": "bench", "XDG_SESSION_TYPE": "wayland",
                        "GDK_BACKEND": "wayland"}
            process = subprocess.Popen(args.command, env=env)
            try:
                return process.wait(args.timeout)
            except subprocess.TimeoutExpired:
                if args.shot:
                    write_png(args.shot, display.grab())
                    return 0
                print("timeout", file=sys.stderr)
                return 124
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait()
    except BenchError as error:
        sys.exit(f"error: {error}")


if __name__ == "__main__":
    sys.exit(main())
