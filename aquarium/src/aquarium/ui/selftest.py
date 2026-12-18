"""Self-test of the ui module with fake input, plus UI screenshots.

    PYTHONPATH=src python -m aquarium.ui.selftest [--shots]
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from aquarium.core import config as C  # noqa: E402
from aquarium.core import events as E  # noqa: E402
from aquarium.core.world import World  # noqa: E402

import aquarium.ui as ui_pkg  # noqa: E402

DT = 1.0 / C.FPS
SHOTS = Path(__file__).resolve().parents[3] / "screenshots"
FAILED: list[str] = []


class Rig:
    """A World plus the ui module, driven frame by frame."""

    def __init__(self) -> None:
        self.world = World(seed=0)

        def on_lights(on=None):  # what core does
            self.world.lights_override = on
        self.world.events.on(E.LIGHTS, on_lights)

        def on_freeze(on=None):  # what core does
            self.world.frozen = (not self.world.frozen) if on is None else bool(on)
        self.world.events.on(E.FREEZE, on_freeze)
        self.ui = ui_pkg.build(self.world).systems[0]
        self.got: list[tuple[str, float, dict]] = []
        for name in E.ALL:
            self.world.events.on(name, lambda _n=name, **kw: self.got.append((_n, self.ui.now, kw)))
        self.pos = (700, 400)
        self.down = False

    def frame(self, *events) -> None:
        inp = self.world.input
        inp.events = list(events)
        inp.mouse_pos = self.pos
        inp.mouse_buttons = (self.down, False, False)
        dt = 0.0 if self.world.frozen else DT * self.world.speed
        self.world.advance_clock(dt)
        self.ui.update(self.world, dt)

    def run(self, seconds: float, move=(0, 0)) -> None:
        for _ in range(round(seconds * C.FPS)):
            self.pos = (self.pos[0] + move[0], self.pos[1] + move[1])
            self.frame()

    def key(self, key: int, char: str = "") -> None:
        self.frame(pygame.event.Event(pygame.KEYDOWN, key=key, unicode=char, mod=0))

    def press(self, pos, button: int = 1) -> None:
        self.pos = pos
        self.down = button == 1
        self.frame(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=button))

    def release(self) -> None:
        self.down = False
        self.frame(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=self.pos, button=1))

    def click(self, pos, button: int = 1) -> None:
        self.press(pos, button)
        self.release()

    def of(self, name: str) -> list[tuple[float, dict]]:
        return [(t, kw) for n, t, kw in self.got if n == name]


def check(name: str, ok: bool, info: str = "") -> None:
    print(f"  {'ok  ' if ok else 'FAIL'} {name}" + (f"  [{info}]" if info else ""))
    if not ok:
        FAILED.append(name)


def gaps_ok(events: list, gap: float) -> bool:
    return all(b[0] - a[0] >= gap - 1e-6 for a, b in zip(events, events[1:]))


def test_tools() -> None:
    r = Rig()
    for n, tool in enumerate(("look", "feed", "scrub", "siphon", "tap", "mist"), start=1):
        r.key(getattr(pygame, f"K_{n}"), str(n))
        check(f"key {n} selects {tool}", r.world.tool == tool)
    r.click((700, 400), button=3)
    check("right click returns to look", r.world.tool == "look")
    r.click(r.ui.toolbar.centers[1])
    check("toolbar button selects feed", r.world.tool == "feed" and not r.of(E.FEED))
    r.click(r.ui.toolbar.fs_center)
    check("full-screen button emits FULLSCREEN, keeps tool",
          len(r.of(E.FULLSCREEN)) == 1 and r.world.tool == "feed" and not r.of(E.FEED))


def test_feed() -> None:
    r = Rig()
    r.world.tool = "feed"
    r.click((900, 400))
    ev = r.of(E.FEED)
    check("feed payload", len(ev) == 1 and ev[0][1]["pos"] == pygame.Vector2(900, C.WATER_TOP)
          and ev[0][1]["amount"] == 16, str(ev[:1]))
    r.click((900, 400))
    check("feed limited to one per 0.4 s", len(r.of(E.FEED)) == 1)
    r.run(0.4)
    r.click((100, 300))
    ev = r.of(E.FEED)
    check("feed over land clamps to open water", len(ev) == 2 and ev[1][1]["pos"].x > 440,
          f"x={ev[-1][1]['pos'].x:.0f}")


def test_scrub_siphon_mist() -> None:
    r = Rig()
    r.world.tool = "scrub"
    r.press((600, 400))
    r.run(1.0, move=(5, 0))
    r.release()
    ev = r.of(E.SCRUB)
    check("scrub every 0.05 s while moving", 18 <= len(ev) <= 22 and gaps_ok(ev, 0.05),
          f"{len(ev)} in 1 s")
    check("scrub payload", ev[0][1]["radius"] == 40.0 and ev[0][1]["pos"] == pygame.Vector2(600, 400))
    n = len(ev)
    r.press((600, 400))
    r.run(1.0)
    r.release()
    still = r.of(E.SCRUB)[n:]
    steps = [b[0] - a[0] for a, b in zip(still, still[1:])]
    check("scrub held still every 0.2 s", 5 <= len(still) <= 6 and all(abs(d - 0.2) < 1e-6 for d in steps),
          f"{len(still)} in 1 s")
    n = len(r.of(E.SCRUB))
    r.press((600, 90))
    r.run(0.3, move=(4, 0))
    r.release()
    check("scrub ignores above water", len(r.of(E.SCRUB)) == n)
    r.run(0.3, move=(4, 0))
    check("no scrub after release", len(r.of(E.SCRUB)) == n)

    r.world.tool = "siphon"
    r.press((900, 600))
    r.run(1.0)
    r.release()
    ev = r.of(E.SIPHON)
    check("siphon every 0.1 s while held", 10 <= len(ev) <= 11 and gaps_ok(ev, 0.1), f"{len(ev)} in 1 s")
    check("siphon payload", ev[0][1]["radius"] == 30.0)

    r.world.tool = "mist"
    r.press((300, 70))
    r.run(2.0)
    r.release()
    ev = r.of(E.MIST)
    check("mist max 2 per second", 4 <= len(ev) <= 5 and gaps_ok(ev, 0.5), f"{len(ev)} in 2 s")
    r.run(0.6)
    r.click((700, 400))
    check("mist ignores under water", len(r.of(E.MIST)) == len(ev))


def test_tap() -> None:
    r = Rig()
    r.world.tool = "tap"
    for _ in range(4):
        r.click((700, 450))
        r.run(0.15)
    s = [kw["strength"] for _, kw in r.of(E.TAP_GLASS)]
    check("tap strength grows with fast clicks", len(s) == 4 and s == sorted(s) and s[0] < s[-1] <= 1.0,
          " ".join(f"{v:.2f}" for v in s))
    r.run(2.0)
    r.click((700, 450))
    check("tap strength resets", r.of(E.TAP_GLASS)[-1][1]["strength"] == s[0])


def test_water_change() -> None:
    r = Rig()
    r.world.tool = "feed"
    r.click(r.ui.toolbar.centers[6])
    r.run(2.0)
    r.click(r.ui.toolbar.centers[6])
    r.key(pygame.K_7, "7")
    check("water change keeps tool, waits", r.world.tool == "feed" and not r.of(E.WATER_CHANGE))
    r.key(pygame.K_SPACE)
    r.run(5.0)
    check("Space emits FREEZE", len(r.of(E.FREEZE)) == 1 and r.of(E.FREEZE)[0][1] == {"on": None})
    check("water change waits while frozen", r.world.frozen and not r.of(E.WATER_CHANGE))
    r.key(pygame.K_SPACE)
    r.run(2.1)
    ev = r.of(E.WATER_CHANGE)
    check("water change emitted once after 4 s", len(ev) == 1 and ev[0][1] == {"fraction": 0.25})
    check("water change toast", "Water change 25 % done" in r.ui.toasts.messages)


def test_keys() -> None:
    r = Rig()
    seq = []
    for _ in range(4):
        r.key(pygame.K_l, "l")
        seq.append(r.world.lights_override)
    check("L cycles schedule/on/off", seq == [True, False, None, True], str(seq))
    check("lights toast", "Lights off" in r.ui.toasts.messages)

    t0 = r.ui.now
    r.key(pygame.K_PLUS, "+")
    r.key(pygame.K_MINUS, "-")
    check("speed keys do nothing", r.world.speed == 1.0)
    r.run(1.0)
    check("ui clock runs in real seconds", abs(r.ui.now - t0 - 1.0 - 2 * DT) < 1e-6)

    r.key(pygame.K_m, "m")
    check("M mutes", r.world.muted)
    r.key(pygame.K_RIGHTBRACKET, "]")
    r.key(pygame.K_RIGHTBRACKET, "]")
    r.key(pygame.K_RIGHTBRACKET, "]")
    r.key(pygame.K_RIGHTBRACKET, "]")
    check("volume clamps at 1", r.world.volume == 1.0)
    r.key(pygame.K_LEFTBRACKET, "[")
    check("volume down", r.world.volume == 0.9)

    check("panel starts collapsed", not r.ui.panel.open and r.ui.panel.shown.get_height() == 26)
    r.key(pygame.K_TAB)
    check("Tab expands panel", r.ui.panel.open and r.ui.panel.shown.get_height() > 150)
    r.key(pygame.K_TAB)
    check("Tab collapses panel", not r.ui.panel.open)
    r.pos = (40, 24)
    r.frame()
    check("hover expands panel", r.ui.panel.open)
    r.pos = (40, 150)
    r.frame()
    check("panel stays open over its full area", r.ui.panel.open)
    r.pos = (600, 400)
    r.frame()
    check("panel collapses when the mouse leaves", not r.ui.panel.open)
    r.world.tool = "mist"
    r.press((330, 66))
    r.pos = (40, 24)
    r.frame()
    check("no hover expansion while a tool is held", not r.ui.panel.open)
    r.release()
    r.world.tool = "feed"
    r.key(pygame.K_h, "h")
    check("H opens help", r.ui.help.visible)
    r.click((900, 400))
    check("click closes help without acting", not r.ui.help.visible and not r.of(E.FEED))
    r.key(pygame.K_SLASH, "?")
    check("? opens help", r.ui.help.visible)
    r.key(pygame.K_u, "u")
    check("U hides all UI", r.ui.hidden and not r.ui.help.visible)
    r.click(r.ui.toolbar.centers[0])
    check("hidden toolbar does not capture clicks", r.world.tool == "feed" and len(r.of(E.FEED)) == 1)
    r.run(3.0)
    check("toasts expire", not r.ui.toasts.items)


def test_freeze_lights_rest() -> None:
    r = Rig()
    tb = r.ui.toolbar
    right = max(c[0] for c in tb.pos.values()) + tb.R
    check("toolbar clears the filter pipe", tb.rect.right <= 1200 and right <= 1200)

    r.click(tb.pos[tb.FREEZE])
    check("freeze button freezes", r.world.frozen and r.world.tool == "look")
    check("freeze toast", any("frozen" in m for m in r.ui.toasts.messages))
    check("panel shows frozen", ("Tank", "frozen") in hud_rows(r.world)[1])
    r.run(0.5)
    r.click(tb.pos[tb.FREEZE])
    check("freeze button unfreezes", not r.world.frozen and "Tank unfrozen" in r.ui.toasts.messages)

    seq = []
    for _ in range(3):
        r.click(tb.pos[tb.LIGHTS])
        seq.append(r.world.lights_override)
    check("lights button cycles", seq == [True, False, None], str(seq))

    import datetime as dt
    r.world.clock_mode = "real"
    r.world.wall = dt.datetime(2026, 12, 17, 17, 45)
    r.world.created = dt.date(2026, 12, 15)
    clock = hud_rows(r.world)[0]
    check("real clock shows date, time, day", clock == "Thu 17 Dec · 17:45 · Day 3", clock)
    r.world.clock_mode = "sim"

    r.world.tool = "feed"
    r.click(tb.pos[tb.REST])
    check("rest button enters rest mode", r.world.rest_mode and r.ui.toasts.messages[-1]
          == "Press R to show the controls")
    r.click((900, 400))
    r.key(pygame.K_2, "2")
    r.key(pygame.K_SPACE, " ")
    check("rest mode ignores clicks and keys", not r.of(E.FEED) and not r.world.frozen
          and r.world.tool == "feed")
    r.frame(pygame.event.Event(pygame.MOUSEMOTION, pos=(5, 5), rel=(3, 3), buttons=(0, 0, 0)))
    check("mouse moves keep rest mode", r.world.rest_mode)
    screen = pygame.display.get_surface()
    screen.fill((40, 90, 110))
    before = pygame.image.tobytes(screen, "RGB")
    r.ui.toasts.items.clear()
    r.ui.draw(screen, r.world)
    check("rest mode draws nothing", pygame.image.tobytes(screen, "RGB") == before)
    r.key(pygame.K_r, "r")
    check("R leaves rest mode", not r.world.rest_mode)
    r.key(pygame.K_r, "r")
    r.key(pygame.K_ESCAPE)
    check("Esc leaves rest mode", not r.world.rest_mode)
    r.key(pygame.K_r, "r")
    check("R enters rest mode", r.world.rest_mode)
    r.key(pygame.K_r, "r")


def hud_rows(world):
    from aquarium.ui import hud
    return hud.panel_rows(world)


def test_cursor_and_look() -> None:
    r = Rig()
    r.frame()
    check("look keeps system cursor", r.ui.cursor_visible is True)
    r.key(pygame.K_4, "4")
    check("siphon hides system cursor", r.ui.cursor_visible is False)
    r.pos = r.ui.toolbar.centers[3]
    r.frame()
    check("system cursor over toolbar", r.ui.cursor_visible is True)
    fish = r.world.fish[0]
    near = (fish.pos.x + 5, fish.pos.y + 5)
    check("hover finds fish within 30 px", r.ui.tag.find(r.world, near) is not None)
    r.world.fish[:] = [fish]
    check("no fish beyond 30 px", r.ui.tag.find(r.world, (fish.pos.x + 31, fish.pos.y)) is None)


# ------------------------------------------------------------------ screenshots
def backdrop(world) -> pygame.Surface:
    """Simple stand-in tank so the UI can be judged in isolation."""
    s = pygame.Surface((C.WIDTH, C.HEIGHT))
    for y in range(C.HEIGHT):
        if y < C.WATER_TOP:
            col = (66 + y // 8, 72 + y // 8, 70 + y // 10)
        else:
            t = (y - C.WATER_TOP) / (C.HEIGHT - C.WATER_TOP)
            col = (int(78 - 50 * t), int(132 - 70 * t), int(132 - 66 * t))
        pygame.draw.line(s, col, (0, y), (C.WIDTH, y))
    pygame.draw.polygon(s, (58, 74, 46), world.terrain.land_polygon)
    for x in range(640, C.WIDTH, 6):
        y = world.terrain.substrate_y(x)
        pygame.draw.rect(s, (142, 124, 96), (x, y, 6, C.HEIGHT - y))
    return s


def shot(r: Rig, name: str, base: pygame.Surface | None = None) -> None:
    screen = pygame.display.get_surface()
    screen.blit(base or backdrop(r.world), (0, 0))
    for f in r.world.fish:
        pygame.draw.ellipse(screen, (206, 150, 110), (f.pos.x - 14, f.pos.y - 5, 28, 10))
    r.ui.draw(screen, r.world)
    SHOTS.mkdir(exist_ok=True)
    pygame.image.save(screen, str(SHOTS / f"ui-{name}.png"))


def editor_shots() -> None:
    r = Rig()
    r.key(pygame.K_e, "e")
    r.pos = _item_point(r, "wreck", 0, 90)
    r.run(0.2)
    shot(r, "editor-hover")
    r.pos = _item_point(r, "stone_big")
    r.run(0.1)
    r.press(r.pos)
    r.pos = (r.pos[0] + 100, r.pos[1])
    r.run(0.2)
    shot(r, "editor-dragging-valid")
    r.pos = (r.world.layout.get("diver").x + 20, r.pos[1])
    r.run(0.2)
    shot(r, "editor-dragging-invalid")
    r.release()
    r.pos = (700, 300)
    r.run(0.2)
    shot(r, "editor-banner")


def screenshots() -> None:
    editor_shots()
    camera_shots()
    r = Rig()
    w = r.world.water
    w.ammonia, w.nitrate, w.turbidity = 0.4, 52.0, 0.12
    fish = r.world.fish[0]
    fish.pos.update(760, 380)
    r.pos = (762, 383)
    r.run(0.3)
    shot(r, "look")
    r.pos = (40, 24)
    r.run(0.1)
    shot(r, "panel")
    r.pos = r.ui.toolbar.centers[2]
    r.run(0.1)
    shot(r, "tooltip")
    r.pos = (700, 450)
    r.key(pygame.K_SPACE, " ")
    r.key(pygame.K_l, "l")
    r.key(pygame.K_7, "7")
    r.run(1.6)
    shot(r, "toasts")
    r.pos = r.ui.toolbar.pos["lights"]
    r.run(0.1)
    shot(r, "toolbar-frozen")
    r.key(pygame.K_h, "h")
    shot(r, "help")

    cursors = Rig()
    screen = pygame.display.get_surface()
    base = backdrop(cursors.world)
    sheet = pygame.Surface((C.WIDTH, C.HEIGHT))
    cells = [("feed", (210, 150)), ("scrub", (640, 150)), ("siphon", (1060, 250)),
             ("tap", (210, 500)), ("mist", (640, 500))]
    sheet.blit(base, (0, 0))
    screen.blit(base, (0, 0))
    cursors.ui.hidden = True
    for tool, pos in cells:
        cursors.world.tool = tool
        cursors.pos = pos
        if tool == "tap":
            cursors.click(pos)
            cursors.run(0.12)
        elif tool in ("mist", "siphon"):
            cursors.press(pos if tool == "siphon" else (pos[0], 100))
            cursors.pos = (pos[0], pos[1] if tool == "siphon" else 100)
            cursors.run(0.18)
        cursors.ui.draw(screen, cursors.world)
        if cursors.down:
            cursors.release()
        cursors.ui.ring_fx.clear()
        cursors.ui.spray_at = -10.0
    pygame.image.save(screen, str(SHOTS / "ui-cursors.png"))


def _item_point(r: Rig, item_id: str, dx: int = 0, dy: int = 30) -> tuple[int, int]:
    p = r.world.layout.get(item_id)
    return int(p.x) + dx, int(r.world.terrain.substrate_y(p.x)) - dy


def test_editor() -> None:
    r = Rig()
    r.key(pygame.K_e, "e")
    check("E enters the editor", r.world.edit_mode and r.world.ui_modal)
    r.pos = _item_point(r, "stone_big")
    r.run(0.1)
    check("hover picks the big stone", r.ui.editor.hover == "stone_big")
    r.press(r.pos)
    r.pos = (r.pos[0] - 80, r.pos[1])
    r.run(0.1)
    check("drag fills the preview", abs(r.world.drag_preview["stone_big"][0] - 863) < 1)
    r.release()
    moves = r.of(E.MOVE_ITEM)
    check("drop emits MOVE_ITEM", len(moves) == 1 and abs(moves[0][1]["x"] - 863) < 1)
    r.key(pygame.K_ESCAPE)
    check("Esc leaves the editor", not r.world.edit_mode and not r.world.ui_modal)


def test_camera() -> None:
    r = Rig()
    cam = r.world.camera
    r.pos = (900, 400)
    r.frame(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=4))
    cam.look_at(cam.target_zoom, *cam._target[1:], snap=True)
    check("wheel zooms", cam.zoom > 1.5, f"{cam.zoom:.2f}x")
    r.key(pygame.K_5, "5")
    r.click((500, 300))
    tap = r.of(E.TAP_GLASS)
    check("tap uses tank coordinates",
          bool(tap) and tuple(tap[-1][1]["pos"]) == tuple(pygame.Vector2(cam.to_world((500, 300)))))
    r.key(pygame.K_0, "0")
    check("0 resets the view", cam.target_zoom == 1.0)
    r.key(pygame.K_p, "p")
    check("P enters photo mode", r.world.photo_mode and r.world.ui_modal)
    r.key(pygame.K_RETURN)
    check("Enter takes a photo", len(r.of(E.PHOTO)) == 1)
    r.key(pygame.K_ESCAPE)
    check("Esc leaves photo mode", not r.world.photo_mode)
    r.key(pygame.K_8, "8")
    r.click((700, 450))
    check("prune tool emits PRUNE once", len(r.of(E.PRUNE)) == 1)


def cam_scene(world) -> pygame.Surface:
    """Backdrop with the plant groups as green stems (the cut line needs something to cut)."""
    s = backdrop(world)
    for p in world.flora.plants.values():
        item = world.layout.get(p.id)
        floor = world.terrain.substrate_y(item.x)
        for k in range(-3, 4):
            x = item.x + k * item.half_width / 3.5
            pygame.draw.line(s, (60, 130, 70), (x, floor), (x + k, floor - p.height_now * (1 - abs(k) * 0.08)), 3)
    return s


def cam_shot(r: Rig, name: str) -> None:
    scene = cam_scene(r.world)
    for f in r.world.fish:
        pygame.draw.ellipse(scene, (206, 150, 110), (f.pos.x - 14, f.pos.y - 5, 28, 10))
    screen = pygame.display.get_surface()
    r.world.camera.present(scene, screen)
    r.ui.draw(screen, r.world)
    SHOTS.mkdir(exist_ok=True)
    pygame.image.save(screen, str(SHOTS / f"ui-cam-{name}.png"))


def camera_shots() -> None:
    r = Rig()
    r.pos = (500, 330)
    r.run(0.1)
    cam_shot(r, "toolbar-zoom1")
    r.world.camera.look_at(2.3, 400, 420, snap=True)
    r.key(pygame.K_5, "5")
    r.click((700, 400))
    r.run(0.1)
    cam_shot(r, "zoomed-pill")
    r.key(pygame.K_8, "8")
    item = r.world.layout.get("rotala_b")
    r.world.camera.look_at(2.0, item.x, 420, snap=True)
    r.pos = tuple(int(v) for v in r.world.camera.to_screen((item.x, r.world.terrain.substrate_y(item.x) - 150)))
    r.run(0.1)
    cam_shot(r, "prune-cut-line")
    r.key(pygame.K_e, "e")
    big = r.world.layout.get("stone_big")
    r.world.camera.look_at(2.0, big.x, 540, snap=True)
    r.pos = tuple(int(v) for v in r.world.camera.to_screen((big.x, r.world.terrain.substrate_y(big.x) - 30)))
    r.run(0.1)
    cam_shot(r, "editor-zoomed")
    r.key(pygame.K_p, "p")
    r.run(0.1)
    cam_shot(r, "photo")
    r.key(pygame.K_RETURN)
    r.run(0.05)
    cam_shot(r, "photo-flash")


def timings() -> None:
    screen = pygame.display.get_surface()
    print("timings (update + draw, mean ms over 600 frames):")
    for label, tool, held in (("look", "look", False), ("siphon held", "siphon", True),
                              ("mist held", "mist", True), ("help open", "look", False),
                              ("frozen", "scrub", True), ("editing", "look", False),
                          ("zoomed pruning", "prune", False), ("photo mode", "look", False)):
        r = Rig()
        r.world.tool = tool
        if label == "help open":
            r.ui.help.visible = True
        if label == "frozen":
            r.world.frozen = True
        if label == "zoomed pruning":
            r.world.camera.look_at(2.5, 640, 400, snap=True)
        if label == "photo mode":
            r.key(pygame.K_p, "p")
        if label == "editing":
            r.key(pygame.K_e, "e")
            r.pos = _item_point(r, "stone_big")
            r.press(r.pos)
        if held:
            r.press((700, 100) if tool == "mist" else (700, 450))
        total = 0.0
        for i in range(600):
            r.pos = (600 + i % 200, r.pos[1])
            t0 = time.perf_counter()
            r.frame()
            r.ui.draw(screen, r.world)
            total += time.perf_counter() - t0
        ms = total / 600 * 1e3
        check(f"{label} within 1 ms", ms <= C.BUDGET_MS["ui"], f"{ms:.3f} ms")


def main() -> None:
    pygame.init()
    pygame.display.set_mode((C.WIDTH, C.HEIGHT))
    for test in (test_tools, test_feed, test_scrub_siphon_mist, test_tap, test_water_change,
                 test_keys, test_freeze_lights_rest, test_cursor_and_look, test_editor, test_camera):
        print(test.__name__)
        test()
    timings()
    if "--shots" in sys.argv:
        screenshots()
        print(f"screenshots -> {SHOTS}/ui-*.png")
    pygame.quit()
    print("ALL PASSED" if not FAILED else f"{len(FAILED)} FAILED: {FAILED}")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
