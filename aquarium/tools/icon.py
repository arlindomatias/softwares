#!/usr/bin/env python3
"""Write the program icon: `python tools/icon.py build/aquarium.ico`, or a `.png` of 256 px for Linux."""
import io
import os
import struct
import sys
from pathlib import Path

os.environ["SDL_VIDEODRIVER"] = "dummy"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import aquarium  # noqa: E402, F401  (before pygame: it prepares numpy)
import pygame  # noqa: E402
from aquarium.core import icon  # noqa: E402
from aquarium.creatures.portrait import Portraits  # noqa: E402

pygame.init()
pygame.display.set_mode((1, 1))
portraits, images = Portraits(), []
for size in (16, 24, 32, 48, 64, 128, 256):
    surf = icon.paint(portraits, size)
    if size == 256:
        out = io.BytesIO()
        pygame.image.save(surf, out, "icon.png")
        images.append((size, out.getvalue()))
        continue
    pixels = pygame.image.tobytes(surf, "BGRA", True)                 # bottom row first
    mask = bytes((size + 31) // 32 * 4 * size)
    head = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(pixels) + len(mask), 0, 0, 0, 0)
    images.append((size, head + pixels + mask))
offset = 6 + 16 * len(images)
table = struct.pack("<HHH", 0, 1, len(images))
for size, data in images:
    table += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
    offset += len(data)
path = Path(sys.argv[1])
path.parent.mkdir(parents=True, exist_ok=True)
path.write_bytes(images[-1][1] if path.suffix == ".png" else table + b"".join(data for _, data in images))
