"""Layout editor (E): hover an item to outline it, drag it along the sand, flip it, reset.

The editor only changes `world.drag_preview` while dragging; the drop emits MOVE_ITEM and core
validates, rebuilds the terrain and announces LAYOUT_CHANGED. Outlines are cached surfaces, so
a frame in edit mode costs a few blits.
"""

from __future__ import annotations

from functools import lru_cache

import pygame

from aquarium.core import config as C
from aquarium.core import events as E

from . import style as S

NAMES = {"stone_big": "Big stone", "stone_small": "Small stone", "diver": "Diver",
         "wreck": "Shipwreck"}
PLANTS = {"val": "Vallisneria", "rotala": "Rotala", "crypt": "Cryptocoryne",
          "macroalgae": "Macroalgae", "coral": "Coral"}
MARINE_NAMES = {"stone_big": "Big rock", "stone_small": "Small rock", "coral_branch": "Branching coral",
                "coral_plate": "Plate coral", "coral_soft": "Soft coral", "coral_garden": "Coral garden"}
HEIGHTS = {"stone": 90.0, "ornament": 110.0, "wreck": 340.0, "plant": 260.0}  # as layout.item_at
GOOD, BAD = (110, 214, 140), (232, 92, 84)


def name_of(item_id: str, tank_id: str = "freshwater") -> str:
    if tank_id == "saltwater" and item_id in MARINE_NAMES:
        return MARINE_NAMES[item_id]
    return NAMES.get(item_id) or PLANTS.get(item_id.split("_")[0], item_id.replace("_", " ").title())


@lru_cache(maxsize=64)
def _outline(w: int, h: int, color: tuple) -> pygame.Surface:
    """Soft rounded outline with a glow, w x h footprint plus a margin."""
    m = 14
    glow = pygame.Surface((w + 2 * m, h + 2 * m), pygame.SRCALPHA)
    rect = pygame.Rect(m, m, w, h)
    pygame.draw.rect(glow, (*color, 150), rect, 5, border_radius=14)
    glow = pygame.transform.gaussian_blur(glow, 5)
    pygame.draw.rect(glow, (*color, 34), rect, border_radius=14)
    pygame.draw.rect(glow, (*color, 230), rect, 2, border_radius=14)
    return glow.convert_alpha()


@lru_cache(maxsize=64)
def _grip(w: int) -> pygame.Surface:
    """Faint bar under an item on the sand: shows that it can be picked up."""
    s = pygame.Surface((w, 6), pygame.SRCALPHA)
    pygame.draw.rect(s, (220, 236, 240, 70), s.get_rect(), border_radius=3)
    return s.convert_alpha()


@lru_cache(maxsize=64)
def _label(title: str, hint: str, color: tuple) -> pygame.Surface:
    a, b = S.text(title, color, 14, bold=True), S.text(hint, S.DIM, 13)
    w = a.get_width() + (b.get_width() + 14 if hint else 0) + 22
    surf = S.panel(w, 28, radius=8, color=(12, 19, 23, 215), edge=S.DARK_EDGE)
    surf.blit(a, (11, (28 - a.get_height()) // 2))
    if hint:
        surf.blit(b, (11 + a.get_width() + 14, (28 - b.get_height()) // 2))
    return surf


class Editor:
    """State, input and drawing of the layout editor."""

    BANNER_H = 30

    def __init__(self, tank_id: str = "freshwater") -> None:
        self.tank_id = tank_id
        self.active = False
        self.hover: str | None = None
        self.drag: str | None = None
        self.grab = 0.0                 # cursor-to-anchor offset at pick-up
        self.flip = False               # mirror of the dragged item
        self.confirm = False            # "reset the layout?" asked
        self.rects: dict[str, pygame.Rect] = {}   # banner buttons, set in draw
        self._banner_key: tuple | None = None
        self._banner: pygame.Surface | None = None
        self._banner_rect = pygame.Rect(0, 0, 0, 0)
        self._local: dict[str, pygame.Rect] = {}

    # ------------------------------------------------------------ modes
    def enter(self, world) -> None:
        self.active = True
        world.edit_mode = True
        self.hover, self.drag, self.confirm = None, None, False

    def leave(self, world) -> None:
        self.active = False
        self.cancel(world)
        self.hover, self.confirm = None, False
        world.edit_mode = False

    def toggle(self, world) -> None:
        self.leave(world) if self.active else self.enter(world)

    def escape(self, world) -> None:
        """Esc: cancel a drag, then the reset question, then leave the editor."""
        if self.drag is not None:
            self.cancel(world)
        elif self.confirm:
            self.confirm = False
        else:
            self.leave(world)

    def cancel(self, world) -> None:
        if self.drag is not None:
            world.drag_preview.pop(self.drag, None)
        self.drag = None

    # ------------------------------------------------------------ input
    def over_banner(self, pos) -> bool:
        return self.active and self._banner_rect.collidepoint(pos)

    def pick(self, world, pos) -> str | None:
        p = world.layout.item_at(pos[0], pos[1], world.terrain)
        return p.id if p else None

    def banner_click(self, world, pos) -> str | None:
        """A click on the banner; returns "reset" when the reset was confirmed."""
        for name, rect in self.rects.items():
            if rect.collidepoint(pos):
                if name == "reset":
                    self.confirm = True
                elif name == "no":
                    self.confirm = False
                elif name == "yes":
                    return self.confirm_reset(world)
                elif name == "done":
                    self.leave(world)
                return name
        return None

    def confirm_reset(self, world) -> str:
        self.confirm = False
        self.cancel(world)
        world.events.emit(E.LAYOUT_RESET)
        return "reset"

    def press(self, world, pos) -> None:
        item = self.pick(world, pos)
        if item is None:
            return
        p = world.layout.get(item)
        self.drag, self.grab, self.flip = item, p.x - pos[0], p.flip
        self._follow(world, pos)

    def _follow(self, world, pos) -> None:
        lo, hi = world.layout.limits(self.drag)
        x = min(max(pos[0] + self.grab, lo), hi)
        world.drag_preview[self.drag] = (x, self.flip)

    def problem(self, world) -> str | None:
        if self.drag is None or self.drag not in world.drag_preview:
            return None
        return world.layout.problem(self.drag, world.drag_preview[self.drag][0])

    def release(self, world) -> str | None:
        """Drop: emit MOVE_ITEM, or return the reason it cannot go there."""
        item = self.drag
        if item is None:
            return None
        x, flip = world.drag_preview.get(item, (world.layout.get(item).x, self.flip))
        reason = world.layout.problem(item, x)
        self.cancel(world)
        if reason:
            return reason
        p = world.layout.get(item)
        if abs(x - p.x) > 0.5 or flip != p.flip:
            world.events.emit(E.MOVE_ITEM, item_id=item, x=float(x), flip=bool(flip))
        return None

    def flip_item(self, world, pos) -> None:
        """F or right click: mirror the dragged item, else the hovered one at once."""
        if self.drag is not None:
            self.flip = not self.flip
            x = world.drag_preview[self.drag][0]
            world.drag_preview[self.drag] = (x, self.flip)
            return
        item = self.hover or self.pick(world, pos)
        if item is not None:
            p = world.layout.get(item)
            world.events.emit(E.MOVE_ITEM, item_id=item, x=float(p.x), flip=not p.flip)

    def update(self, world, pos, mouse_free: bool) -> None:
        if self.drag is not None:
            self._follow(world, pos)
        self.hover = self.pick(world, pos) if mouse_free and self.drag is None else None

    # ------------------------------------------------------------ draw
    def _banner_surface(self, confirm: bool) -> pygame.Surface:
        if self._banner is not None and self._banner_key == (confirm,):
            return self._banner
        text = "Reset the layout?" if confirm else "Editing layout"
        buttons = ("yes", "no") if confirm else ("reset", "done")
        labels = {"yes": "Yes", "no": "No", "reset": "Reset layout", "done": "Done"}
        label = S.text(text, S.TEXT, 13)
        rendered = {b: S.text(labels[b], S.TEXT, 13, bold=True) for b in buttons}
        w = 14 + label.get_width() + 12 + sum(r.get_width() + 22 + 6 for r in rendered.values()) + 4
        surf = S.panel(w, self.BANNER_H, radius=15, color=S.DARK, edge=(130, 220, 160, 130))
        pygame.draw.circle(surf, GOOD, (14, self.BANNER_H // 2), 4)
        surf.blit(label, (24, (self.BANNER_H - label.get_height()) // 2))
        x = 24 + label.get_width() + 12
        self._local = {}
        for b, r in rendered.items():
            rect = pygame.Rect(x, 4, r.get_width() + 22, self.BANNER_H - 8)
            pygame.draw.rect(surf, (255, 255, 255, 30), rect, border_radius=11)
            pygame.draw.rect(surf, (210, 230, 234, 90), rect, 1, border_radius=11)
            surf.blit(r, (rect.x + 11, rect.y + (rect.h - r.get_height()) // 2))
            self._local[b] = rect
            x += rect.w + 6
        self._banner, self._banner_key = surf.convert_alpha(), (confirm,)
        return self._banner

    def draw(self, screen, world, mouse, anchor_right: int) -> None:
        """Everything over the tank goes through the camera; the banner stays in screen pixels."""
        if not self.active:
            return
        cam = world.camera
        terr, layout = world.terrain, world.layout
        for p in layout.items.values():
            x = world.drag_preview.get(p.id, (p.x, p.flip))[0]
            sx, sy = cam.to_screen((x - p.half_width, terr.substrate_y(x) + 5))
            screen.blit(_grip(max(2, int(p.half_width * 2 * cam.zoom))), (sx, sy))
        shown = self.drag or self.hover
        if shown is not None:
            self._draw_item(screen, world, shown, mouse)
        banner = self._banner_surface(self.confirm)
        rect = banner.get_rect(topright=(anchor_right, 18))
        self._banner_rect = rect
        self.rects = {b: r.move(rect.topleft) for b, r in self._local.items()}
        screen.blit(banner, rect)

    def _draw_item(self, screen, world, item_id: str, mouse) -> None:
        cam = world.camera
        p = world.layout.get(item_id)
        x, flip = world.drag_preview.get(item_id, (p.x, p.flip))
        reason = self.problem(world)
        bad = self.drag is not None and reason is not None
        color = BAD if bad else GOOD
        hw, h = int(p.half_width), int(HEIGHTS[p.kind])
        floor = world.terrain.substrate_y(x)
        if not cam.zoomed:
            out = _outline(2 * hw, h + 12, color)
            screen.blit(out, (x - hw - 14, floor - h - 14))
        else:
            self._draw_outline_zoomed(screen, cam, (x - hw, floor - h, 2 * hw, h + 12), color)
        sx, sy = cam.to_screen((x, floor - h - 14 - 34))
        top = max(8, sy)
        if bad:
            label = _label(f"Can't place here: {reason}", "", BAD)
        elif self.drag is not None:
            label = _label(name_of(item_id, self.tank_id), "release to drop \u00b7 F flip", GOOD)
        else:
            label = _label(name_of(item_id, self.tank_id), "drag to move \u00b7 F flip", GOOD)
        lx = min(max(sx - label.get_width() / 2, 8), C.WIDTH - label.get_width() - 8)
        screen.blit(label, (lx, min(top, C.HEIGHT - 40)))

    @staticmethod
    def _draw_outline_zoomed(screen, cam, rect, color) -> None:
        """Outline of a tank rectangle at the current zoom: crisp, no glow (it would be huge)."""
        x, y = cam.to_screen(rect[:2])
        r = pygame.Rect(round(x), round(y), round(rect[2] * cam.zoom), round(rect[3] * cam.zoom))
        view = screen.get_rect().inflate(16, 16)
        clip = r.clip(view.inflate(0, 0))
        if clip.w <= 0 or clip.h <= 0:
            return
        ov = pygame.Surface(clip.size, pygame.SRCALPHA)
        local = r.move(-clip.x, -clip.y)
        radius = max(6, int(14 * cam.zoom))
        pygame.draw.rect(ov, (*color, 34), local, border_radius=radius)
        pygame.draw.rect(ov, (*color, 110), local, 6, border_radius=radius)
        pygame.draw.rect(ov, (*color, 230), local, 2, border_radius=radius)
        screen.blit(ov, clip.topleft)
