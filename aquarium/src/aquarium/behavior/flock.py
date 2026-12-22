"""Neighbour maths for all animals at once (numpy, once per frame)."""

from __future__ import annotations

import numpy as np

from ..core.world import Fish
from .mind import Mind


class Flock:
    """Schooling sums per animal plus the pairs that overlap on screen."""

    def __init__(self) -> None:
        #: fish id -> (sep x, sep y, heading x, heading y, n_aligned, mean x, mean y, n_mates)
        self.rows: dict[int, tuple] = {}
        #: index pairs that overlap on screen (i < j)
        self.overlaps: list[tuple[int, int]] = []
        #: fish id -> (x, y) push away from animals that crowd its personal space
        #: (bottom dwellers keep a body length apart, feeding fish stagger)
        self.space: dict[int, tuple[float, float]] = {}
        #: fish id -> (x, y), length <= 1: away from the bodies of other feeding swimmers
        self.room: dict[int, tuple[float, float]] = {}

    def update(self, fish: list[Fish], minds: list[Mind], now: float) -> None:
        n = len(fish)
        self.rows = {}
        self.overlaps = []
        self.space = {}
        self.room = {}
        if n < 2:
            return
        data = np.array([
            (f.pos.x, f.pos.y, f.vel.x, f.vel.y, m.length,
             m.length * m.tune.sep_r * (0.7 if now < m.alarm_until else 1.0),
             m.length * m.tune.align_r)
            for f, m in zip(fish, minds)])
        codes: dict[str, int] = {}
        species = np.array([codes.setdefault(f.species.id, len(codes)) for f in fish])
        x, y, vx, vy, length, sep_r, align_r = data.T

        dx = x[:, None] - x[None, :]
        dy = y[:, None] - y[None, :]
        d2 = dx * dx + dy * dy
        same = species[:, None] == species[None, :]
        np.fill_diagonal(same, False)

        # Separation: mates use the species radius, strangers just avoid overlap.
        radius = np.where(same, sep_r[:, None], (length[:, None] + length[None, :]) * 0.35)
        d = np.sqrt(d2)
        near = (d2 > 0.01) & (d < radius)
        weight = np.where(near, (1.0 - d / radius) / np.maximum(d, 0.1), 0.0)
        weight *= np.where(same, 1.0, 0.6)
        sx = (dx * weight).sum(axis=1)
        sy = (dy * weight).sum(axis=1)

        speed = np.hypot(vx, vy)
        moving = speed > 4.0
        hx = np.where(moving, vx / np.maximum(speed, 4.0), 0.0)
        hy = np.where(moving, vy / np.maximum(speed, 4.0), 0.0)
        aligned = same & moving[None, :] & (d2 < (align_r * align_r)[:, None])
        n_al = aligned.sum(axis=1)
        ax = np.where(aligned, hx, 0.0).sum(axis=1) / np.maximum(n_al, 1)
        ay = np.where(aligned, hy, 0.0).sum(axis=1) / np.maximum(n_al, 1)

        n_co = same.sum(axis=1)
        cx = np.where(same, x, 0.0).sum(axis=1) / np.maximum(n_co, 1)
        cy = np.where(same, y, 0.0).sum(axis=1) / np.maximum(n_co, 1)

        table = np.column_stack((sx, sy, ax, ay, n_al, cx, cy, n_co)).tolist()
        self.rows = {f.id: row for f, row in zip(fish, table)}

        # Personal space: radius per animal (0 = none), pair radius is the mean.
        own = length * np.array([
            m.tune.feed_space if f.state == "feed" else m.tune.space
            for f, m in zip(fish, minds)])
        if own.any():
            pair = 0.5 * (own[:, None] + own[None, :])
            pair = np.where((own[:, None] > 0) & (own[None, :] > 0), pair, 0.0)
            dyy = dy * 1.6                       # bodies are long, not tall
            dd = np.sqrt(dx * dx + dyy * dyy)
            hit = (dd > 0.01) & (dd < pair)
            w = np.where(hit, (1.0 - dd / np.maximum(pair, 1.0)) / np.maximum(dd, 0.1), 0.0)
            px = (dx * w).sum(axis=1)
            py = (dyy * w).sum(axis=1)
            # exactly stacked animals: push apart along x by id so they never stay glued
            glued = (dd <= 0.01) & (own[:, None] > 0) & (own[None, :] > 0)
            np.fill_diagonal(glued, False)
            px = px + np.where(glued, np.sign(np.arange(n)[:, None] - np.arange(n)[None, :]), 0.0).sum(axis=1)
            self.space = {f.id: (a, b) for f, a, b in zip(fish, px.tolist(), py.tolist()) if a or b}
        # Feeding swimmers keep their bodies apart (an ellipse per pair, sized by both).
        idx = [i for i, f in enumerate(fish) if f.state == "feed" and not f.species.bottom_dweller]
        if len(idx) > 1:
            body = length[idx]
            high = body * np.array([fish[i].species.body_ratio for i in idx])
            ux = dx[np.ix_(idx, idx)] / (0.55 * (body[:, None] + body[None, :]))
            uy = dy[np.ix_(idx, idx)] / (0.9 * (high[:, None] + high[None, :]))
            q = np.hypot(ux, uy)
            w = np.where((q > 0.01) & (q < 1.0), (1.0 - q) / np.maximum(q, 0.01), 0.0)
            px, py = (ux * w).sum(axis=1), (uy * w).sum(axis=1)
            norm = np.maximum(np.hypot(px, py), 1.0)
            self.room = {fish[i].id: (a, b) for i, a, b in zip(idx, (px / norm).tolist(),
                                                              (py / norm).tolist()) if a or b}
        close = (np.abs(dx) < 26.0) & (np.abs(dy) < 18.0)
        i, j = np.nonzero(np.triu(close, 1))
        self.overlaps = list(zip(i.tolist(), j.tolist()))
