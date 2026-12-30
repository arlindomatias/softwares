"""Save and load the tank between runs (real clock mode only). Owned by the orchestrator.

One JSON file (`paths.SAVE_FILE`), written atomically (temporary file + rename), versioned.
Core saves the clock, settings, water, fish and waste; each module adds what it needs through
the optional `save_state` / `load_state` methods of its systems (see core/protocols.py), stored
under `"modules": {"<module>": [state of system 0, state of system 1, ...]}`.

Loading never crashes on an old or damaged file: unknown keys are ignored, missing keys keep the
defaults, and a file that cannot be read is renamed to `tank.json.bad` and a new tank starts.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import time
from pathlib import Path
from typing import Any

import numpy as np
import pygame

from . import config as C
from . import life
from .paths import SAVE_FILE
from .species import SPECIES_BY_ID
from .world import Fish, Waste, WaterState, World

VERSION = 1


# ------------------------------------------------------------------ helpers
def _vec(v: pygame.Vector2) -> list[float]:
    return [round(v.x, 2), round(v.y, 2)]


def _algae_to_str(grid: np.ndarray) -> str:
    q = np.clip(np.rint(grid * 255.0), 0, 255).astype(np.uint8)
    return base64.b64encode(q.tobytes()).decode("ascii")


def _algae_from_str(text: str, shape: tuple[int, int]) -> np.ndarray | None:
    raw = np.frombuffer(base64.b64decode(text), dtype=np.uint8)
    if raw.size != shape[0] * shape[1]:
        return None
    return (raw.reshape(shape).astype(np.float32) / 255.0)


# ------------------------------------------------------------------- export
def world_to_dict(world: World, modules: dict[str, Any] | None = None) -> dict:
    """Everything needed to restore the tank. `modules` maps module name -> core.protocols.Module."""
    w = world.water
    water = {k: getattr(w, k) for k in WaterState.__dataclass_fields__ if k != "glass_algae"}
    water["glass_algae"] = _algae_to_str(w.glass_algae)
    fish = [{
        "id": f.id, "species": f.species.id, "pos": _vec(f.pos), "vel": _vec(f.vel),
        "depth": round(f.depth, 4), "size": round(f.size, 4), "hunger": round(f.hunger, 5),
        "health": round(f.health, 5), "alive": f.alive, "facing": f.facing,
        "gut": round(f.gut, 5), "age": round(f.age, 4), "sex": f.sex, "energy": round(f.energy, 5),
        "breed": round(f.breed, 5), "eggs": f.eggs, "decay": round(f.decay, 4),
    } for f in world.fish]
    waste = [{
        "pos": _vec(p.pos), "size": round(p.size, 2), "age": round(p.age, 1),
        "settled": p.settled, "seed": p.seed, "kind": p.kind,
    } for p in world.waste]
    mods: dict[str, list] = {}
    for name, mod in (modules or {}).items():
        states = []
        for system in mod.systems:
            fn = getattr(system, "save_state", None)
            states.append(fn(world) if callable(fn) else None)
        if any(s is not None for s in states):
            mods[name] = states
    return {
        "version": VERSION,
        "tank_id": world.tank_id,
        "saved_at": time.time(),
        "created": world.created.isoformat(),
        "sim_minutes": world.sim_minutes,
        "time": world.time,
        "frozen": world.frozen,
        "lights_override": world.lights_override,
        "volume": world.volume,
        "muted": world.muted,
        "coins": world.coins,
        "layout": world.layout.to_dict(),
        "flora": world.flora.to_dict(),
        "heater_on": world.heater_on,
        "heater_setpoint": world.heater_setpoint,
        "water": water,
        "fish": fish,
        "next_animal_id": world.next_animal_id,
        "waste": waste,
        "modules": mods,
    }


def save(world: World, modules: dict[str, Any] | None = None, path: Path = SAVE_FILE) -> Path:
    """Write the tank to `path` atomically and return the path."""
    data = world_to_dict(world, modules)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)
    return path


# ------------------------------------------------------------------- import
def read(path: Path = SAVE_FILE) -> dict | None:
    """The saved dict, or None if there is no usable save (a damaged file is set aside)."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "version" not in data:
            raise ValueError("not a tank save")
        return data
    except (OSError, ValueError) as exc:
        bad = path.with_suffix(path.suffix + ".bad")
        try:
            os.replace(path, bad)
        except OSError:
            pass
        print(f"[aquarium] could not read the save ({exc}); set aside as {bad.name}, new tank")
        return None


def apply_core(world: World, data: dict) -> None:
    """Restore clock, settings, water, fish and waste into a fresh World (before modules are built)."""
    if data.get("tank_id", "freshwater") != world.tank_id:
        raise ValueError("save belongs to another aquarium")
    try:
        world.created = dt.date.fromisoformat(data.get("created", world.created.isoformat()))
    except ValueError:
        pass
    world.sim_minutes = float(data.get("sim_minutes", world.sim_minutes))
    world.time = float(data.get("time", world.time))
    world.frozen = bool(data.get("frozen", False))
    lo = data.get("lights_override")
    world.lights_override = None if lo is None else bool(lo)
    world.volume = float(data.get("volume", world.volume))
    world.muted = bool(data.get("muted", world.muted))
    try:
        world.coins = max(0, int(data.get("coins", world.coins)))
    except (TypeError, ValueError):
        pass
    if isinstance(data.get("layout"), dict):
        world.layout.load(data["layout"])
        world.terrain.rebuild(world.layout)
    if isinstance(data.get("flora"), dict):
        world.flora.load(data["flora"])
    world.heater_on = bool(data.get("heater_on", world.heater_on))
    lo_c, hi_c = C.HEATER_RANGE_C
    world.heater_setpoint = min(hi_c, max(lo_c, float(data.get("heater_setpoint", world.heater_setpoint))))

    water = data.get("water") or {}
    for key in WaterState.__dataclass_fields__:
        if key == "glass_algae" or key not in water:
            continue
        try:
            setattr(world.water, key, float(water[key]))
        except (TypeError, ValueError):
            pass
    if isinstance(water.get("glass_algae"), str):
        grid = _algae_from_str(water["glass_algae"], world.water.glass_algae.shape)
        if grid is not None:
            world.water.glass_algae = grid

    if "fish" in data:
        fish: list[Fish] = []
        for d in data["fish"]:
            sp = SPECIES_BY_ID.get(d.get("species", ""))
            if sp is None or sp.tank_id != world.tank_id:
                continue
            try:
                age, sex = life.start_traits(sp.id, world.seed, int(d["id"]))    # saves older than life.py
                fish.append(Fish(
                    id=int(d["id"]), species=sp, pos=pygame.Vector2(d["pos"]),
                    vel=pygame.Vector2(d.get("vel", (0.0, 0.0))),
                    depth=float(d.get("depth", 0.5)), size=float(d.get("size", 1.0)),
                    hunger=float(d.get("hunger", 0.3)), health=float(d.get("health", 1.0)),
                    alive=bool(d.get("alive", True)), facing=float(d.get("facing", 1.0)),
                    gut=float(d.get("gut", 0.0)), age=float(d.get("age", age)),
                    sex="m" if d.get("sex", sex) == "m" else "f", energy=float(d.get("energy", 1.0)),
                    breed=float(d.get("breed", 0.0)), eggs=max(0, int(d.get("eggs", 0))),
                    decay=float(d.get("decay", 0.0)),
                    state="cruise" if d.get("alive", True) else "dead",
                ))
            except (KeyError, TypeError, ValueError):
                continue
        # Keep animals where they can live if the layout changed since the save.
        for f in fish:
            if f.species.habitat != "water":
                continue          # land animals stand on the land (behavior keeps them there)
            if not world.terrain.in_water(f.pos.x, f.pos.y) or world.terrain.solid(f.pos.x, f.pos.y):
                f.pos = world.terrain.random_water_point(world.rng)
        world.fish = fish
        world.next_animal_id = max([int(data.get("next_animal_id", 0))] + [f.id + 1 for f in fish])

    waste: list[Waste] = []
    for d in data.get("waste", []):
        try:
            waste.append(Waste(pos=pygame.Vector2(d["pos"]), vel=pygame.Vector2(),
                               size=float(d.get("size", 2.0)), age=float(d.get("age", 0.0)),
                               settled=bool(d.get("settled", True)), seed=int(d.get("seed", 0)),
                               kind=str(d.get("kind", "mulm"))))
        except (KeyError, TypeError, ValueError):
            continue
    world.waste = waste


def apply_modules(world: World, data: dict, modules: dict[str, Any]) -> None:
    """Give each system its saved state (after the modules are built)."""
    saved = data.get("modules") or {}
    for name, mod in modules.items():
        states = saved.get(name)
        if not isinstance(states, list):
            continue
        for system, state in zip(mod.systems, states):
            fn = getattr(system, "load_state", None)
            if callable(fn) and state is not None:
                try:
                    fn(world, state)
                except Exception as exc:  # an old save must never stop the game
                    print(f"[aquarium] {name}: could not restore saved state ({exc})")


def absence_minutes(data: dict, now: float | None = None) -> float:
    """Real minutes since the save was written (0 if the tank was frozen or the clock went back)."""
    if data.get("frozen"):
        return 0.0
    now = time.time() if now is None else now
    return max(0.0, (now - float(data.get("saved_at", now))) / 60.0)
