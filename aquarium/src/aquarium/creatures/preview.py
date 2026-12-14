"""Close-up contact sheet of every species on a plain background (QA helper).

Run from the project folder::

    PYTHONPATH=src conda run -n aquarium python -m aquarium.creatures.preview

Writes ``screenshots/creatures-closeup.png`` (large renders) and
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
from aquarium.creatures.sprites import SpriteBook, render_frame

_ROOT = Path(__file__).resolve().parents[3]
INK = (42, 52, 56)


def main() -> None:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((64, 64))
    font = pygame.font.Font(None, 28)
    out = _ROOT / "screenshots"
    out.mkdir(parents=True, exist_ok=True)

    sheet = pygame.Surface((1600, 1350))
    sheet.fill((196, 208, 210))
    pygame.draw.rect(sheet, (46, 78, 76), (800, 0, 800, 1350))
    for i, sp in enumerate(SPECIES):
        cy = 115 + i * 224
        for j, (frame, bg_x) in enumerate(((0, 400), (5, 1200))):
            surf = render_frame(sp, frame, 380.0 if sp.kind == "fish" else 340.0, ss=2)
            sheet.blit(surf, surf.get_rect(center=(bg_x, cy)),
                       special_flags=pygame.BLEND_PREMULTIPLIED)
        sheet.blit(font.render(sp.common_name, True, INK), (16, cy - 100))
    pygame.image.save(sheet, str(out / "creatures-closeup.png"))

    t0 = time.perf_counter()
    book = SpriteBook(World(seed=0))
    print(f"[creatures] sprite build {time.perf_counter() - t0:.2f} s")
    small = pygame.Surface((520, 420))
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
