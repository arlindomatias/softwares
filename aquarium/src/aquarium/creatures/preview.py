"""Close-up contact sheet of every species on a plain background (QA helper).

Run from the project folder::

    PYTHONPATH=src conda run -n aquarium python -m aquarium.creatures.preview

Writes ``screenshots/creatures-<species id>.png`` (large renders of every pose) and
``screenshots/creatures-ingame-size.png`` (cached sprites at game size, zoomed
3x with no filtering). It is not imported by the game.
"""

from __future__ import annotations

import math
import os
import time
from pathlib import Path

import pygame

from aquarium.core.species import SPECIES
from aquarium.core.world import Fish, World
from aquarium.creatures.sprites import VARIANTS, SpriteBook, render_frame

_ROOT = Path(__file__).resolve().parents[3]
INK = (42, 52, 56)


def main() -> None:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((64, 64))
    font = pygame.font.Font(None, 28)
    out = _ROOT / "screenshots"
    out.mkdir(parents=True, exist_ok=True)

    # One close-up strip per species: every pose, two animation frames, light and dark background.
    for sp in SPECIES:
        n_var = VARIANTS.get(sp.id, VARIANTS.get(sp.kind, 1))
        big = 380.0 if sp.kind == "fish" else 300.0
        tiles = [render_frame(sp, fr, big, ss=2, variant=v) for v in range(n_var) for fr in (0, 6)]
        w = max(t.get_width() for t in tiles) + 20
        h = max(t.get_height() for t in tiles) + 20
        cols = 2 if n_var == 1 else 2 * n_var
        strip = pygame.Surface((w * cols, h))
        for i, t in enumerate(tiles):
            strip.fill((196, 208, 210) if i % 2 == 0 else (46, 78, 76), (i * w, 0, w, h))
            strip.blit(t, t.get_rect(center=(i * w + w // 2, h // 2)), special_flags=pygame.BLEND_PREMULTIPLIED)
        strip.blit(font.render(sp.common_name, True, INK if True else INK), (8, 6))
        pygame.image.save(strip, str(out / f"creatures-{sp.id}.png"))

    t0 = time.perf_counter()
    book = SpriteBook(World(seed=0))
    print(f"[creatures] sprite build {time.perf_counter() - t0:.2f} s")
    small = pygame.Surface((520, 70 * len(SPECIES)))
    small.fill((52, 86, 80))
    poses = ((1.0, 0.0, 0.95, 1.0), (-1.0, 0.0, 0.95, 1.0), (1.0, 0.45, 0.6, 1.0),
             (-0.5, -0.35, 0.3, 1.0), (1.0, 0.0, 0.1, 0.1))
    for i, sp in enumerate(SPECIES):
        for j, (facing, pitch, depth, light) in enumerate(poses):
            fish = Fish(id=j, species=sp, pos=pygame.Vector2(55 + j * 100, 35 + i * 68),
                        vel=pygame.Vector2(), depth=depth, size=1.0, facing=facing,
                        pitch=pitch, swim_phase=j * math.pi / 3, mouth_open=1.0 if j == 0 else 0.0)
            p = book.get(fish, light)
            small.blit(p.surf, p.topleft, special_flags=pygame.BLEND_PREMULTIPLIED)
            if p.mouth is not None:
                pygame.draw.circle(small, (52, 34, 32), p.mouth, p.mouth_r)
    pygame.image.save(pygame.transform.scale_by(small, 3), str(out / "creatures-ingame-size.png"))
    print(f"[creatures] close-ups -> {out}")
    pygame.quit()


if __name__ == "__main__":
    main()
