"""Main loop, module loading, headless runs and screenshots. Owned by the orchestrator."""

from __future__ import annotations

import argparse
import ctypes
import importlib
import os
import sys
import time
import traceback
from pathlib import Path

import pygame

from . import config as C
from . import events as E
from . import icon
from . import layers as Z
from . import save as S
from .paths import FROZEN, SAVE_FILE, SCREENSHOT_DIR
from .economy import Economy
from .life import Life
from .stream import Streamer, setup_cli
from .protocols import Module
from .world import World
from .species import TANK_SPECIES

# Update order: input first, then simulation, then visuals, then sound.
MODULE_ORDER = ["ui", "ecosystem", "behavior", "scenery", "creatures", "render", "audio"]


class DebugOverlay:
    z = Z.DEBUG

    def __init__(self) -> None:
        self.visible = False
        self.font = pygame.font.Font(None, 20)

    def draw(self, screen: pygame.Surface, world: World) -> None:
        if not self.visible:
            return
        lines = [f"fps {world.stats.get('fps', 0):.0f}   day {world.day} {int(world.hour):02d}:"
                 f"{int(world.hour % 1 * 60):02d}   light {world.light:.2f}   speed x{world.speed:g}",
                 f"fish {len(world.fish)}  food {len(world.food)}  waste {len(world.waste)}  "
                 f"turbidity {world.water.turbidity:.2f}  algae {world.water.glass_algae.mean():.2f}"]
        for name in MODULE_ORDER:
            u = world.stats.get(f"{name}.update", 0.0)
            d = world.stats.get(f"{name}.draw", 0.0)
            budget = C.BUDGET_MS.get(name, 1.0)
            flag = "  OVER" if u + d > budget else ""
            lines.append(f"{name:<10} update {u:5.2f} ms  draw {d:5.2f} ms  (budget {budget}){flag}")
        pad = pygame.Surface((520, 18 * len(lines) + 10), pygame.SRCALPHA)
        pad.fill((0, 0, 0, 160))
        screen.blit(pad, (8, 8))
        for i, line in enumerate(lines):
            screen.blit(self.font.render(line, True, (230, 240, 230)), (14, 13 + 18 * i))


def load_modules(world: World, strict: bool) -> dict[str, Module]:
    modules: dict[str, Module] = {}
    for name in MODULE_ORDER:
        try:
            pkg = importlib.import_module(f"aquarium.{name}")
            mod = pkg.build(world)
            if not isinstance(mod, Module):
                raise TypeError(f"aquarium.{name}.build() must return core.protocols.Module")
            modules[name] = mod
        except Exception:
            if strict:
                raise
            print(f"[aquarium] module {name!r} failed to load, skipped:", file=sys.stderr)
            traceback.print_exc()
    return modules


def parse_actions(spec: str) -> list[tuple[float, str, tuple[float, ...]]]:
    """Scripted input for headless runs, e.g. "1:feed:820,300;3:tap:640,420;5:scrub:900,400".

    Actions: feed x,y | tap x,y | scrub x,y | siphon x,y | mist x,y | water_change f |
             lights 0/1 | freeze [0/1] | stock species_id[,n] | buy item_id[,n] | move item_id,x[,flip] | fullscreen [0/1] (no value = toggle) |
             tool name | camera zoom[,x,y] | photo |
             prune x,y | grow plant_id,growth |
             animal species_id,field,value (age, health, energy, breed, eggs, hunger of every one)
    """
    out = []
    for part in filter(None, (p.strip() for p in spec.split(";"))):
        t, name, *rest = part.split(":")
        args = tuple(float(a) for a in rest[0].split(",")) if rest and name not in ("tool", "tank", "stock", "buy", "move", "grow", "animal") else ()
        if name in ("tool", "tank") and rest:
            args = (rest[0],)  # type: ignore[assignment]
        elif name in ("stock", "buy"):
            sid, _, n = rest[0].partition(",")
            args = (sid, float(n or 1))  # type: ignore[assignment]
        elif name == "animal":
            sid, fld, val = rest[0].split(",")
            args = (sid, fld, float(val))  # type: ignore[assignment]
        elif name in ("move", "grow"):
            sid, *nums = rest[0].split(",")
            args = (sid, *(float(v) for v in nums))  # type: ignore[assignment]
        out.append((float(t), name, args))
    return sorted(out)


def fire_action(world: World, name: str, args) -> None:
    v = pygame.Vector2
    if name == "feed":
        world.events.emit(E.FEED, pos=v(args[0], args[1]), amount=16)
    elif name == "tap":
        world.events.emit(E.TAP_GLASS, pos=v(args[0], args[1]), strength=1.0)
    elif name == "scrub":
        world.events.emit(E.SCRUB, pos=v(args[0], args[1]), radius=40.0)
    elif name == "siphon":
        world.events.emit(E.SIPHON, pos=v(args[0], args[1]), radius=30.0)
    elif name == "mist":
        world.events.emit(E.MIST, pos=v(args[0], args[1]))
    elif name == "water_change":
        world.events.emit(E.WATER_CHANGE, fraction=args[0])
    elif name == "lights":
        world.events.emit(E.LIGHTS, on=bool(args[0]))
    elif name == "stock":
        for _ in range(int(args[1]) if len(args) > 1 else 1):
            world.add_animal(str(args[0]), reason="stock")
    elif name == "move":
        world.events.emit(E.MOVE_ITEM, item_id=str(args[0]), x=float(args[1]),
                          flip=None if len(args) < 3 else bool(float(args[2])))
    elif name == "buy":
        world.events.emit(E.BUY, item_id=str(args[0]), n=int(args[1]) if len(args) > 1 else 1)
    elif name == "freeze":
        world.events.emit(E.FREEZE, on=None if not args else bool(args[0]))
    elif name == "fullscreen":
        world.events.emit(E.FULLSCREEN, on=None if not args else bool(args[0]))
    elif name == "camera":
        world.camera.look_at(args[0], *(args[1:3] if len(args) > 2 else (C.WIDTH / 2, C.HEIGHT / 2)))
    elif name == "prune":
        world.events.emit(E.PRUNE, pos=v(args[0], args[1]))
    elif name == "grow":
        world.flora.load({str(args[0]): args[1]})
    elif name == "animal":
        sid, fld, val = args
        if fld not in ("age", "health", "energy", "breed", "eggs", "hunger"):
            raise ValueError(f"cannot set {fld!r}")
        for f in world.fish:
            if f.species.id == sid and f.alive:
                setattr(f, fld, int(val) if fld == "eggs" else val)
    elif name == "photo":
        world.events.emit(E.PHOTO)
    elif name == "tool":
        world.tool = args[0]
    elif name == "tank":
        world.events.emit(E.SWITCH_TANK, tank_id=str(args[0]) if args else None)
    else:
        raise ValueError(f"unknown action {name!r}")


def bind_core_events(world: World, headless: bool) -> None:
    """Handlers of the events core owns: LIGHTS, FREEZE, FULLSCREEN, MOVE_ITEM, LAYOUT_RESET, PRUNE."""
    def on_lights(on=None):
        world.lights_override = on
    world.events.on(E.LIGHTS, on_lights)

    def on_freeze(on=None):
        world.frozen = (not world.frozen) if on is None else bool(on)
    world.events.on(E.FREEZE, on_freeze)

    def on_move_item(item_id, x, flip=None):
        problem = world.layout.move(item_id, x, flip)
        if problem:
            world.events.emit(E.LAYOUT_REFUSED, item_id=item_id, reason=problem)
            return
        world.terrain.rebuild(world.layout)
        world.events.emit(E.LAYOUT_CHANGED, item_id=item_id)
    world.events.on(E.MOVE_ITEM, on_move_item)

    def on_prune(pos):
        cut = world.flora.prune(pos[0], pos[1], world)
        if cut is not None:
            world.events.emit(E.PRUNED, plant_id=cut[0].id, pos=pygame.Vector2(pos), amount=cut[1])
    world.events.on(E.PRUNE, on_prune)

    def on_layout_reset():
        world.layout.reset()
        world.terrain.rebuild(world.layout)
        world.events.emit(E.LAYOUT_CHANGED, item_id="*")
    world.events.on(E.LAYOUT_RESET, on_layout_reset)

    def on_fullscreen(on=None):
        """Switch between window and full screen (SCALED keeps 1280x720 and maps the mouse)."""
        want = (not world.fullscreen) if on is None else bool(on)
        if want == world.fullscreen:
            return
        if not headless:
            try:
                pygame.display.toggle_fullscreen()
            except pygame.error as exc:
                print(f"[aquarium] full screen not available: {exc}")
                return
        world.fullscreen = want
    world.events.on(E.FULLSCREEN, on_fullscreen)


def catch_up(world: World, modules: dict[str, Module], minutes: float) -> float:
    """Apply `minutes` of absence (capped) through each system's optional `fast_forward`."""
    minutes = min(max(0.0, minutes), C.CATCH_UP_MAX_DAYS * 24 * 60)
    if minutes <= 0:
        return 0.0
    lives = [s for s in getattr(modules.get("core"), "systems", []) if isinstance(s, Life)]
    for system in lives:
        system.begin_absence()
    for name in ["core", *MODULE_ORDER]:
        mod = modules.get(name)
        if mod is None:
            continue
        for system in mod.systems:
            fn = getattr(system, "fast_forward", None)
            if callable(fn):
                try:
                    fn(world, minutes)
                except Exception:
                    print(f"[aquarium] {name}: fast_forward failed:", file=sys.stderr)
                    traceback.print_exc()
    for system in lives:                      # last: it needs the water the absence produced
        system.end_absence(minutes)
    world.sim_minutes += minutes
    return minutes


class Tanks:
    """Independent aquariums, loaded lazily and retained between switches."""

    def __init__(self, seed: int, hour: float, headless: bool, strict: bool,
                 real: bool, save_path: Path) -> None:
        self.seed, self.hour = seed, hour
        self.headless, self.strict, self.real = headless, strict, real
        self.save_path = save_path
        self.loaded: dict[str, tuple[World, dict[str, Module]]] = {}
        self.inactive_since: dict[str, float] = {}
        self.elapsed = 0.0
        self.active_id: str | None = None
        self.requested: str | None = None

    def path(self, tank_id: str) -> Path:
        if tank_id == "freshwater":
            return self.save_path
        return self.save_path.with_name(f"{self.save_path.stem}-saltwater{self.save_path.suffix}")

    def request(self, tank_id: str | None = None) -> None:
        target = tank_id or ("saltwater" if self.active_id == "freshwater" else "freshwater")
        if target not in TANK_SPECIES:
            raise ValueError(f"unknown tank {target!r}")
        self.requested = target

    def _activate(self, tank_id: str, active: bool) -> None:
        world, modules = self.loaded[tank_id]
        for mod in modules.values():
            for system in mod.systems:
                fn = getattr(system, "set_active", None)
                if callable(fn):
                    fn(world, active)

    def _resume(self, tank_id: str) -> None:
        since = self.inactive_since.pop(tank_id, None)
        if since is None:
            return
        world, modules = self.loaded[tank_id]
        if world.clock_mode == "real":
            world.advance_clock(0.0)
        catch_up(world, modules, (self.elapsed - since) * world.minutes_per_second)

    def _discard_save(self, path: Path, reason: str) -> None:
        bad = path.with_suffix(path.suffix + ".bad")
        try:
            os.replace(path, bad)
        except OSError:
            pass
        print(f"[aquarium] could not use the save ({reason}); set aside as {bad.name}, new tank")

    def open(self, tank_id: str, new: bool = False) -> tuple[World, dict[str, Module]]:
        if tank_id not in TANK_SPECIES:
            raise ValueError(f"unknown tank {tank_id!r}")
        self.requested = None
        if tank_id == self.active_id:
            return self.loaded[tank_id]
        old = self.active_id
        if old is not None:
            self.save_one(old)
            self._activate(old, False)
            self.inactive_since[old] = self.elapsed
        if tank_id not in self.loaded:
            world = World(self.seed, self.hour, tank_id=tank_id)
            saved = None
            path = self.path(tank_id)
            if self.real:
                world.use_real_clock()
                if new and path.exists():
                    os.replace(path, path.with_suffix(path.suffix + ".old"))
                saved = S.read(path)
                if saved is not None and saved.get("tank_id", "freshwater") != tank_id:
                    self._discard_save(path, "belongs to another aquarium")
                    saved = None
                if saved is not None:
                    try:
                        S.apply_core(world, saved)
                    except (ValueError, TypeError, KeyError) as exc:
                        world = World(self.seed, self.hour, tank_id=tank_id)
                        world.use_real_clock()
                        self._discard_save(path, str(exc))
                        saved = None
            bind_core_events(world, self.headless)
            modules = {"core": Module(systems=[Economy(world), Life(world)]),
                       **load_modules(world, self.strict)}
            if saved:
                S.apply_modules(world, saved, modules)
                away = catch_up(world, modules, S.absence_minutes(saved))
                state = "frozen" if world.frozen else f"{away / 60:.1f} h caught up"
                print(f"[aquarium] {tank_id} loaded (day {world.day + 1}, {state})")
            world.events.on(E.SWITCH_TANK, self.request)
            world.events.on(E.FREEZE, lambda on=None, sid=tank_id: self.save_one(sid))
            self.loaded[tank_id] = world, modules
        else:
            self._resume(tank_id)
        self.active_id = tank_id
        self._activate(tank_id, True)
        return self.loaded[tank_id]

    def save_one(self, tank_id: str) -> None:
        if self.real:
            world, modules = self.loaded[tank_id]
            try:
                S.save(world, modules, self.path(tank_id))
            except OSError as exc:
                print(f"[aquarium] could not save {tank_id}: {exc}")

    def save_all(self) -> None:
        for tank_id in self.loaded:
            if tank_id != self.active_id:
                self._resume(tank_id)
                self.inactive_since[tank_id] = self.elapsed
            self.save_one(tank_id)


def run(seconds: float | None = None, headless: bool = False, seed: int = 0,
        start_hour: float | None = None, screenshot: str | None = None,
        warmup_minutes: float = 0.0, actions: str = "", strict: bool = False,
        report: bool = False, fullscreen: bool = False, save_path: Path | None = None,
        new_tank: bool = False, tank_id: str = "freshwater") -> World:
    """Run the game. Real clock (PC time, saved tank) unless headless or `start_hour` is given;
    `save_path` forces saving (also headless, e.g. tests)."""
    real = save_path is not None or (not headless and start_hour is None)
    save_path = save_path or SAVE_FILE
    if headless:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        os.environ["SDL_AUDIODRIVER"] = "dummy"
    if FROZEN and sys.platform == "win32":     # tells the installer that the game is open (packaging/windows.iss)
        ctypes.windll.kernel32.CreateMutexW(None, False, "AquariumPaludarium")
    pygame.init()
    try:
        pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
    except pygame.error:
        pass
    flags = pygame.SCALED | (pygame.FULLSCREEN if fullscreen else 0)
    screen = pygame.display.set_mode((C.WIDTH, C.HEIGHT), 0 if headless else flags)
    pygame.display.set_caption(C.TITLE)

    tanks = Tanks(seed, C.START_HOUR if start_hour is None else start_hour,
                  headless, strict, real, save_path)
    world, modules = tanks.open(tank_id, new=new_tank)
    world.fullscreen = fullscreen and not headless
    if world.portrait:
        pygame.display.set_icon(icon.paint(world.portrait, 64))

    last_save = time.monotonic()
    systems = [(name, s) for name, m in modules.items() for s in m.systems]
    debug = DebugOverlay()
    layers = [(name, l) for name, m in modules.items() for l in m.layers] + [("core", debug)]
    layers.sort(key=lambda nl: nl[1].z)

    scene = pygame.Surface((C.WIDTH, C.HEIGHT)).convert()   # the tank when the view is zoomed
    photo_wanted = [False]
    world.events.on(E.PHOTO, lambda: photo_wanted.__setitem__(0, True))

    streamer = None if headless else Streamer(world)
    world.stream = streamer
    if streamer is not None:
        world.events.on(E.STREAM, lambda on: streamer.start() if on else streamer.stop())
    bound = {world.tank_id}

    def switch_tank() -> None:
        nonlocal world, modules, systems, layers, streamer
        target = tanks.requested
        if target is None or target == world.tank_id:
            tanks.requested = None
            return
        full = world.fullscreen
        if streamer is not None:
            streamer.close()
            world.stream = None
        world, modules = tanks.open(target)
        world.fullscreen = full
        world.input.events = []
        world.input.mouse_buttons = (False, False, False)
        world.drag_preview.clear()
        systems = [(name, s) for name, m in modules.items() for s in m.systems]
        layers = [(name, l) for name, m in modules.items() for l in m.layers] + [("core", debug)]
        layers.sort(key=lambda nl: nl[1].z)
        photo_wanted[0] = False
        streamer = None if headless else Streamer(world)
        world.stream = streamer
        if world.tank_id not in bound:
            world.events.on(E.PHOTO, lambda: photo_wanted.__setitem__(0, True))
            if not headless:
                world.events.on(E.STREAM, lambda on: streamer.start() if on else streamer.stop())
            bound.add(world.tank_id)
        timings.clear()
        pygame.display.set_caption(f"{C.TITLE} - {world.tank_id.title()}")

    def save_photo() -> None:
        """Save the current view (called before the ui layers are drawn)."""
        photo_wanted[0] = False
        stem = time.strftime("photo-%Y%m%d-%H%M%S")
        path, n = SCREENSHOT_DIR / f"{stem}.png", 1
        while path.exists():
            n += 1
            path = SCREENSHOT_DIR / f"{stem}-{n}.png"
        try:
            SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
            pygame.image.save(screen, str(path))
        except (OSError, pygame.error) as exc:
            print(f"[aquarium] could not save the photo: {exc}")
            world.events.emit(E.PHOTO_SAVED, path="")
            return
        print(f"[aquarium] saved {path}")
        world.events.emit(E.PHOTO_SAVED, path=str(path))

    clock = pygame.time.Clock()
    fixed_dt = 1.0 / C.FPS
    timings: dict[str, float] = {}
    frame_times: list[float] = []

    def step(dt: float, draw: bool) -> None:
        for key in list(timings):
            timings[key] = 0.0
        sim_dt = dt * world.speed   # frozen: animation goes on, world.minutes_per_second is 0
        world.advance_clock(sim_dt)
        world.camera.update(dt)
        for name, s in systems:
            t0 = time.perf_counter()
            s.update(world, sim_dt)
            timings[f"{name}.update"] = timings.get(f"{name}.update", 0.0) + (time.perf_counter() - t0) * 1e3
        if draw:
            zoomed = world.camera.zoomed
            target = scene if zoomed else screen
            target.fill((0, 0, 0))
            in_world = True
            for name, l in layers:
                if in_world and l.z >= Z.UI:       # the tank is complete: show the view, then the ui
                    in_world = False
                    if zoomed:
                        t0 = time.perf_counter()
                        world.camera.present(scene, screen)
                        timings["camera.draw"] = (time.perf_counter() - t0) * 1e3
                        target = screen
                    if photo_wanted[0]:
                        save_photo()
                    if streamer is not None and streamer.active:    # viewers see the tank, never the ui
                        t0 = time.perf_counter()
                        streamer.push(screen)
                        timings["stream.draw"] = (time.perf_counter() - t0) * 1e3
                t0 = time.perf_counter()
                l.draw(target, world)
                timings[f"{name}.draw"] = timings.get(f"{name}.draw", 0.0) + (time.perf_counter() - t0) * 1e3
        # Exponential smoothing so the overlay is readable.
        for key, val in timings.items():
            world.stats[key] = world.stats.get(key, val) * 0.9 + val * 0.1
        world.frame += 1

    # Warm-up: simulate without drawing (e.g. let algae grow before a screenshot).
    if warmup_minutes > 0:
        speed = world.speed
        world.speed = 10.0
        n = int(warmup_minutes / max(world.minutes_per_second, 1e-9) / world.speed / (1 / 30))
        for _ in range(n):
            step(1 / 30, draw=False)
        world.speed = speed

    pending = parse_actions(actions) if actions else []
    pygame.display.set_caption(f"{C.TITLE} - {world.tank_id.title()}")
    running = True
    while running:
        if headless:
            dt = fixed_dt
        else:
            dt = min(clock.tick(C.FPS) / 1000.0, 0.05)
        world.input.events = pygame.event.get()
        world.input.mouse_pos = pygame.mouse.get_pos()
        world.input.world_pos = world.camera.to_world(world.input.mouse_pos)
        world.input.mouse_buttons = pygame.mouse.get_pressed()[:3]
        for ev in world.input.events:
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    if world.rest_mode or world.ui_modal:   # ui leaves rest mode / closes its panel
                        pass
                    elif world.fullscreen:          # Esc first leaves full screen, then quits
                        world.events.emit(E.FULLSCREEN, on=False)
                    else:
                        running = False
                elif ev.key == pygame.K_F11 or (
                        ev.key == pygame.K_RETURN and ev.mod & pygame.KMOD_ALT):
                    world.events.emit(E.FULLSCREEN, on=None)
                elif ev.key == pygame.K_F3:
                    debug.visible = not debug.visible
                elif ev.key == pygame.K_F12:
                    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
                    path = SCREENSHOT_DIR / time.strftime("shot-%Y%m%d-%H%M%S.png")
                    pygame.image.save(screen, str(path))
                    print(f"[aquarium] saved {path}")
        elapsed = tanks.elapsed
        while pending and pending[0][0] <= elapsed:
            _, name, args = pending.pop(0)
            fire_action(world, name, args)
            switch_tank()

        if real and time.monotonic() - last_save >= C.AUTOSAVE_SECONDS:
            tanks.save_all()
            last_save = time.monotonic()

        t0 = time.perf_counter()
        step(dt, draw=True)
        frame_times.append((time.perf_counter() - t0) * 1e3)
        world.stats["fps"] = clock.get_fps() if not headless else 1000.0 / max(frame_times[-1], 1e-3)
        if not headless:
            pygame.display.flip()
        tanks.elapsed += dt
        switch_tank()
        if seconds is not None and headless and len(frame_times) * fixed_dt >= seconds:
            running = False
        elif seconds is not None and not headless and elapsed >= seconds:
            running = False

    tanks.save_all()
    if streamer is not None:
        streamer.close()
    if screenshot:
        Path(screenshot).parent.mkdir(parents=True, exist_ok=True)
        pygame.image.save(screen, screenshot)
        print(f"[aquarium] screenshot -> {screenshot}")
    if report and frame_times:
        ft = sorted(frame_times[min(30, len(frame_times) - 1):])
        print(f"[aquarium] frames {len(frame_times)}  mean {sum(ft) / len(ft):.2f} ms  "
              f"p95 {ft[int(0.95 * (len(ft) - 1))]:.2f} ms  (60 fps budget 16.7 ms)")
        if "camera.draw" in world.stats:
            print(f"  camera     present {world.stats['camera.draw']:.2f}")
        for name in MODULE_ORDER:
            u = world.stats.get(f"{name}.update", 0.0)
            d = world.stats.get(f"{name}.draw", 0.0)
            budget = C.BUDGET_MS.get(name, 1.0)
            flag = "  OVER BUDGET" if u + d > budget else ""
            loaded = "" if name in modules else "  (not loaded)"
            print(f"  {name:<10} update {u:6.2f}  draw {d:6.2f}  budget {budget}{flag}{loaded}")
    pygame.quit()
    return world


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="aquarium", description="Freshwater and saltwater paludariums.")
    p.add_argument("--tank", choices=tuple(TANK_SPECIES), default="freshwater",
                   help="initial aquarium; F2 switches during play")
    p.add_argument("--seconds", type=float, help="quit after N seconds (headless: simulated)")
    p.add_argument("--headless", action="store_true", help="no window, fixed 60 fps steps")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--hour", type=float, default=None,
                   help="demo clock starting at this hour (0-24); without it the window uses the PC clock")
    p.add_argument("--warmup", type=float, default=0.0, help="simulated minutes before starting")
    p.add_argument("--screenshot", help="save the last frame to this PNG")
    p.add_argument("--actions", default="", help='scripted input, e.g. "1:feed:820,300;3:tap:640,420"')
    p.add_argument("--strict", action="store_true", help="crash if any module fails to load")
    p.add_argument("--report", action="store_true", help="print frame-time report per module")
    p.add_argument("--fullscreen", action="store_true", help="start in full screen (F11 toggles)")
    p.add_argument("--stock", default="", help='add animals at start, e.g. "betta:1,dart_frog:2" (testing; saved in real mode)')
    p.add_argument("--new", action="store_true", help="start a new tank (the old save is kept as .old)")
    p.add_argument("--stream-setup", action="store_true",
                   help="choose the live stream platform and type its key (kept outside the project)")
    a = p.parse_args(argv)
    if a.stream_setup:
        setup_cli()
        return
    stock = ";".join(f"0:stock:{sid.strip()},{n or 1}" for sid, _, n in
                     (item.partition(":") for item in a.stock.split(",") if item.strip()))
    actions = ";".join(filter(None, (stock, a.actions)))
    run(seconds=a.seconds, headless=a.headless, seed=a.seed, start_hour=a.hour,
        screenshot=a.screenshot, warmup_minutes=a.warmup, actions=actions,
         strict=a.strict, report=a.report, fullscreen=a.fullscreen, new_tank=a.new, tank_id=a.tank)
