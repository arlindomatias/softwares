"""View transform (F11): zoom and pan over the 1280x720 tank. Owned by the orchestrator.

Every layer below `layers.UI` draws in world coordinates, as always. When the view is zoomed, core
draws them to an off-screen scene and scales the visible part up to the screen. Layers at `UI` and
above draw in screen coordinates: they convert with `to_screen` / `to_world`.

`ui` drives the camera with `zoom_at`, `pan` and `reset`; core calls `update` every frame, which
eases the view toward the target.
"""

from __future__ import annotations

import math

import pygame

from . import config as C

ZOOM_MAX = 4.0
EASE = 14.0          # 1/s, how fast the view follows its target


def _clamp(zoom: float, cx: float, cy: float) -> tuple[float, float, float]:
    """Keep the visible rectangle inside the tank."""
    zoom = min(max(zoom, 1.0), ZOOM_MAX)
    hw, hh = C.WIDTH / (2.0 * zoom), C.HEIGHT / (2.0 * zoom)
    return zoom, min(max(cx, hw), C.WIDTH - hw), min(max(cy, hh), C.HEIGHT - hh)


class Camera:
    def __init__(self) -> None:
        self.zoom, self.cx, self.cy = 1.0, C.WIDTH / 2.0, C.HEIGHT / 2.0
        self._target = (self.zoom, self.cx, self.cy)

    # ------------------------------------------------------------- queries
    @property
    def zoomed(self) -> bool:
        return self.zoom > 1.0

    @property
    def target_zoom(self) -> float:
        return self._target[0]

    def view(self) -> tuple[float, float, float, float]:
        """Visible part of the world: x, y, width, height."""
        w, h = C.WIDTH / self.zoom, C.HEIGHT / self.zoom
        return self.cx - w / 2.0, self.cy - h / 2.0, w, h

    def to_world(self, pos) -> tuple[float, float]:
        if not self.zoomed:
            return pos[0], pos[1]
        x, y, _, _ = self.view()
        return x + pos[0] / self.zoom, y + pos[1] / self.zoom

    def to_screen(self, pos) -> tuple[float, float]:
        if not self.zoomed:
            return pos[0], pos[1]
        x, y, _, _ = self.view()
        return (pos[0] - x) * self.zoom, (pos[1] - y) * self.zoom

    # ------------------------------------------------------------ commands
    def zoom_at(self, screen_pos, factor: float) -> None:
        """Multiply the zoom by `factor`, keeping the world point under `screen_pos` in place."""
        z, cx, cy = self._target
        dx, dy = screen_pos[0] - C.WIDTH / 2.0, screen_pos[1] - C.HEIGHT / 2.0
        new = min(max(z * factor, 1.0), ZOOM_MAX)
        if new < 1.02:
            new = 1.0
        self._target = _clamp(new, cx + dx / z - dx / new, cy + dy / z - dy / new)

    def pan(self, dx: float, dy: float) -> None:
        """Drag the picture by (dx, dy) screen pixels (1:1 with the mouse, no easing)."""
        z, cx, cy = self._target
        self._target = _clamp(z, cx - dx / z, cy - dy / z)
        self.zoom, self.cx, self.cy = _clamp(self.zoom, self.cx - dx / self.zoom, self.cy - dy / self.zoom)

    def look_at(self, zoom: float, x: float, y: float, snap: bool = False) -> None:
        self._target = _clamp(zoom, x, y)
        if snap:
            self.zoom, self.cx, self.cy = self._target

    def reset(self) -> None:
        self._target = (1.0, C.WIDTH / 2.0, C.HEIGHT / 2.0)

    # ---------------------------------------------------------- core only
    def update(self, dt: float) -> None:
        z, cx, cy = self._target
        if (self.zoom, self.cx, self.cy) == self._target:
            return
        k = 1.0 - math.exp(-dt * EASE)
        if abs(z - self.zoom) < 0.002 * z and abs(cx - self.cx) + abs(cy - self.cy) < 0.2:
            self.zoom, self.cx, self.cy = self._target
            return
        # Zoom and visible rectangle ease together, so the point under the mouse does not swim.
        inv = 1.0 / self.zoom + (1.0 / z - 1.0 / self.zoom) * k
        self.zoom, self.cx, self.cy = _clamp(1.0 / inv, self.cx + (cx - self.cx) * k, self.cy + (cy - self.cy) * k)

    def present(self, scene: pygame.Surface, screen: pygame.Surface) -> None:
        """Scale the visible part of `scene` (the whole tank) onto `screen`."""
        x, y, w, h = self.view()
        # Whole source pixels, then a sub-pixel shift in the destination: no jitter while panning.
        x0, y0 = int(x), int(y)
        x1, y1 = min(C.WIDTH, math.ceil(x + w) + 1), min(C.HEIGHT, math.ceil(y + h) + 1)
        src = scene.subsurface((x0, y0, x1 - x0, y1 - y0))
        size = (round(src.get_width() * self.zoom), round(src.get_height() * self.zoom))
        screen.blit(pygame.transform.smoothscale(src, size), (round((x0 - x) * self.zoom), round((y0 - y) * self.zoom)))
