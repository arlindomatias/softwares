"""Disk cache for pre-rendered surfaces (start-up time). Owned by the orchestrator.

Static art (backdrop, terrain, plants, sprites) is expensive to paint but never changes for a
given code version and seed. Wrap the painting in `cached_surfaces`:

    from aquarium.core.cache import cached_surfaces

    surfs = cached_surfaces("hardscape", world.seed, lambda: {"terrain": t, "backdrop": b})

The first run paints and saves PNGs under `cache/<name>-s<seed>-<hash>/`; later runs only load them.
Each seed keeps its own entry (tests use seed 1, the game seed 0); a code change drops the stale
entry of that seed. Entries are written to a temporary folder and renamed, so parallel runs never
see a half-written entry.
The hash covers every .py file of the calling package and of `core/`, plus the seed, so any
code change rebuilds automatically. The packaged executable carries the entries painted while it was
built (`prebuilt/`, see `.github/workflows/build-aquarium.yml`) and only loads them. Values must be plain dicts {key: Surface} (keys are file
names: letters, digits, `_`, `-`). Set AQUARIUM_NO_CACHE=1 to bypass. `cache/` is git-ignored.
"""

from __future__ import annotations

import hashlib
import inspect
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Callable

import pygame

from .paths import CACHE_DIR, FROZEN, RESOURCE_DIR

SRC = Path(__file__).resolve().parents[1]          # src/aquarium
_KEY = re.compile(r"^[A-Za-z0-9_\-]+$")


def _code_hash(package_dir: Path, seed: int) -> str:
    h = hashlib.sha1(str(seed).encode())
    if FROZEN:  # no .py files in the bundle: a different executable means different code
        st = os.stat(sys.executable)
        h.update(f"{st.st_size}-{st.st_mtime_ns}".encode())
        return h.hexdigest()[:12]
    for folder in (SRC / "core", package_dir):
        for p in sorted(folder.rglob("*.py")):
            h.update(p.name.encode())
            h.update(p.read_bytes())
    return h.hexdigest()[:12]


def _load(folder: Path) -> dict[str, pygame.Surface]:
    out: dict[str, pygame.Surface] = {}
    for p in folder.glob("*.png"):
        key, kind = p.stem.rsplit(".", 1)
        img = pygame.image.load(str(p))
        out[key] = img.convert_alpha() if kind == "a" else img.convert()
    return out


def cached_surfaces(name: str, seed: int,
                    build: Callable[[], dict[str, pygame.Surface]]) -> dict[str, pygame.Surface]:
    """Return `build()`'s surfaces, loading them from disk when the code and seed are unchanged.

    Call after the display exists. Surfaces with per-pixel alpha come back `convert_alpha()`ed,
    the others `convert()`ed.
    """
    if os.environ.get("AQUARIUM_NO_CACHE"):
        return build()
    if FROZEN:
        ready = next((RESOURCE_DIR / "prebuilt").glob(f"{name}-s{seed}-*"), None)
        if ready:
            return _load(ready)
    caller = Path(inspect.stack()[1].filename).resolve()
    package_dir = caller.parent
    folder = CACHE_DIR / f"{name}-s{seed}-{_code_hash(package_dir, seed)}"
    done = folder / ".complete"
    if done.exists():
        return _load(folder)

    surfs = build()
    tmp = CACHE_DIR / f".tmp-{folder.name}-{os.getpid()}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for key, s in surfs.items():
        if not _KEY.match(key):
            raise ValueError(f"cache key {key!r} must match {_KEY.pattern}")
        kind = "a" if s.get_flags() & pygame.SRCALPHA else "o"
        pygame.image.save(s, str(tmp / f"{key}.{kind}.png"))
    (tmp / ".complete").touch()
    # Drop stale versions of this name and seed (and old entries without a seed), then publish.
    for old in CACHE_DIR.glob(f"{name}-*"):
        stale_seed = old.name.startswith(f"{name}-s{seed}-")
        no_seed = not re.match(rf"^{re.escape(name)}-s\d+-", old.name)
        if old != folder and (stale_seed or no_seed):
            shutil.rmtree(old, ignore_errors=True)
    try:
        tmp.rename(folder)
    except OSError:  # another process published it first
        shutil.rmtree(tmp, ignore_errors=True)
    return surfs
