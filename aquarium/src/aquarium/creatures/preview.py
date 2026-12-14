"""Close-up contact sheet of every species, drawn large on a plain background.

Run from the project folder::

    conda run -n aquarium python -m aquarium.creatures.preview

Writes ``screenshots/creatures-closeup.png``. This is a QA helper only: it is
not imported by the game and never touches world state.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pygame

# Allow both ``python -m aquarium.creatures.preview`` and direct file execution.
_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))

from aquarium.core.species import SPECIES  # noqa: E402
from aquarium.core.world import Fish, World  # noqa: E402

from aquarium.creatures.sprites import SpriteBook, draw_appendages  # noqa: E402

WIDTH, HEIGHT = 1200, 900
BG = (232, 237, 238)
INK = (42, 52, 56)


def main() -> None:
    import os
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    screen.fill(BG)
    font = pygame.font.Font(None, 26)
    small = pygame.font.Font(None, 19)

    world = World(seed=0)
    book = SpriteBook(world)

    for i, sp in enumerate(SPECIES):
        col, row = i % 2, i // 2
        cx, cy = 90 + col * 600, 40 + row * 290
        pygame.draw.rect(screen, (222, 228, 230), (cx - 20, cy - 12, 570, 264))
        screen.blit(font.render(sp.common_name, True, INK), (cx, cy))
        screen.blit(small.render(sp.scientific_name, True, (96, 106, 110)), (cx, cy + 28))
        for j, (phase, facing, pitch) in enumerate(((0.0, 1.0, 0.0),
                                                    (math.pi, -0.55, 0.14))):
            fish = Fish(
                id=i * 2 + j, species=sp,
                pos=pygame.Vector2(cx + 170 + j * 260, cy + 145),
                vel=pygame.Vector2(40, 0), depth=0.9, size=1.0,
                swim_phase=phase, facing=facing, pitch=pitch,
                mouth_open=0.45 if j == 0 else 0.0,
            )
            placed = book.get(fish, 1.0, extra_scale=2.4)
            surf = placed.surf
            screen.blit(surf, (round(placed.x - surf.get_width() * 0.5),
                               round(placed.y - surf.get_height() * 0.5)))
            draw_appendages(screen, fish, placed)

    out = _ROOT / "screenshots" / "creatures-closeup.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    pygame.image.save(screen, str(out))
    print(f"[creatures] close-up -> {out}")
    pygame.quit()


if __name__ == "__main__":
    main()
