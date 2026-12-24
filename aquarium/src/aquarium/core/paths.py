"""Where files live, from source and inside the packaged executable. Owned by the orchestrator.

From source everything stays in the project folder. PyInstaller unpacks the bundle into a
temporary folder that is deleted on exit, so there the writable files go to a per-user folder.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))


def _user_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "Aquarium"


if FROZEN:
    RESOURCE_DIR = Path(sys._MEIPASS)              # type: ignore[attr-defined]  # read-only
    DATA_DIR = _user_dir()                         # writable
else:
    RESOURCE_DIR = DATA_DIR = Path(__file__).resolve().parents[3]

ASSETS_DIR = RESOURCE_DIR / "assets"
CACHE_DIR = DATA_DIR / "cache"
SCREENSHOT_DIR = DATA_DIR / "screenshots"
SAVE_FILE = DATA_DIR / "save" / "tank.json"   # real-clock tank (core/save.py); git-ignored
