"""Portraits of the species for the shop and the look tags: ``world.portrait(species_id, w, h)``.

The animal is painted again at the size asked for (supersampled, from the real artwork), not scaled
down from the in-game sprite, so a 56 x 40 icon stays crisp. The result faces left, is centred with a
2 px margin, has a transparent background and *straight* alpha. It never depends on the tank: the
same paint seed is used for every world. Results are cached in memory and on disk.
"""

from __future__ import annotations

import numpy as np
import pygame

from aquarium.core.cache import cached_surfaces
from aquarium.core.species import SPECIES_BY_ID, Species

from .paint import Noise
from .sprites import render_frame

MARGIN = 2
PROBE_LEN = 96.0
SS = 3


def _straight(img: pygame.Surface) -> None:
    """Premultiplied -> straight alpha, in place."""
    rgb = pygame.surfarray.pixels3d(img)
    alpha = pygame.surfarray.pixels_alpha(img)
    a = np.maximum(alpha[..., None].astype(np.float32), 1.0)
    rgb[:] = np.minimum(rgb.astype(np.float32) * 255.0 / a, 255.0).astype(np.uint8)
    del rgb, alpha


def _paint(sp: Species, w: int, h: int) -> dict[str, pygame.Surface]:
    """Paint one portrait: probe the shape, then paint at the exact size that fits the tile."""
    noise = Noise(sum(map(ord, sp.id)))
    probe = render_frame(sp, 0, PROBE_LEN, ss=2, noise=noise).get_bounding_rect()
    room = (max(1, w - 2 * MARGIN), max(1, h - 2 * MARGIN))
    k = min(room[0] / max(1, probe.w), room[1] / max(1, probe.h))
    img = render_frame(sp, 0, max(4.0, PROBE_LEN * k), ss=SS, noise=noise)
    box = img.get_bounding_rect()
    crop = img.subsurface(box).copy()
    if crop.get_width() > room[0] or crop.get_height() > room[1]:     # the probe was a pixel off
        f = min(room[0] / crop.get_width(), room[1] / crop.get_height())
        crop = pygame.transform.smoothscale(crop, (max(1, int(crop.get_width() * f)),
                                                   max(1, int(crop.get_height() * f))))
    crop = pygame.transform.flip(crop, True, False)                   # painted facing right
    out = pygame.Surface((w, h), pygame.SRCALPHA)
    out.blit(crop, crop.get_rect(center=(w // 2, h // 2)), special_flags=pygame.BLEND_PREMULTIPLIED)
    _straight(out)
    return {"p": out}


class Portraits:
    """``world.portrait``: callable with an in-memory cache."""

    def __init__(self) -> None:
        self._mem: dict[tuple[str, int, int], pygame.Surface] = {}

    def __call__(self, species_id: str, width: int, height: int) -> pygame.Surface:
        """Portrait of ``species_id`` in a ``width`` x ``height`` SRCALPHA surface (shared: do not modify)."""
        width, height = max(8, int(width)), max(8, int(height))
        key = (species_id, width, height)
        img = self._mem.get(key)
        if img is None:
            sp = SPECIES_BY_ID.get(species_id)
            if sp is None:
                img = pygame.Surface((width, height), pygame.SRCALPHA)
            else:
                img = cached_surfaces(f"portrait_{species_id}_{width}x{height}", 0,
                                      lambda: _paint(sp, width, height))["p"]
            self._mem[key] = img
        return img
