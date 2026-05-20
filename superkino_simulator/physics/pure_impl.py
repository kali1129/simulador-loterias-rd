"""Pure-Python 3D physics fallback (no Rapier/PyBullet required)."""

from __future__ import annotations

import math
import os
from collections import defaultdict
from dataclasses import dataclass

from superkino_simulator import config
from superkino_simulator.physics.types import BallBody


@dataclass
class _SphereState:
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    mass: float
    active: bool = True


class PurePhysicsBackend:
    name = "pure"

    def __init__(self) -> None:
        self._states: dict[int, _SphereState] = {}
        self._iterations = (
            2 if os.environ.get("SUPERKINO_FAST_TEST") == "1" else config.SOLVER_ITERATIONS
        )

    def build_world(self) -> None:
        self._states.clear()

    def create_ball(
        self,
        ball_id: int,
        position: tuple[float, float, float],
        mass_kg: float,
    ) -> BallBody:
        x, y, z = position
        self._states[ball_id] = _SphereState(x, y, z, 0.0, 0.0, 0.0, mass_kg)
        return BallBody(ball_id=ball_id, mass_kg=mass_kg, handle=ball_id)

    def apply_force(self, body: BallBody, force: tuple[float, float, float]) -> None:
        st = self._states.get(body.ball_id)
        if st is None or not st.active:
            return
        fx, fy, fz = force
        inv_m = 1.0 / st.mass
        dt = config.FIXED_DT_S
        st.vx += fx * inv_m * dt
        st.vy += fy * inv_m * dt
        st.vz += fz * inv_m * dt

    def step(self, dt: float) -> None:
        active_ids = [bid for bid, s in self._states.items() if s.active]
        for bid in active_ids:
            self._states[bid].vy -= config.GRAVITY_M_S2 * dt
        for _ in range(self._iterations):
            for bid in active_ids:
                st = self._states[bid]
                st.x += st.vx * dt
                st.y += st.vy * dt
                st.z += st.vz * dt
                self._resolve_boundaries(st)
            self._resolve_ball_collisions_spatial(active_ids)

    def _resolve_boundaries(self, st: _SphereState) -> None:
        r = config.BALL_RADIUS_M
        inner = config.CYLINDER_RADIUS_M - r

        if st.y < r:
            st.y = r
            st.vy = abs(st.vy) * config.RESTITUTION_BALL_FLOOR
            st.vx *= 1.0 - config.FRICTION_BALL_FLOOR
            st.vz *= 1.0 - config.FRICTION_BALL_FLOOR

        dist = math.hypot(st.x, st.z)
        if dist > inner and dist > 1e-9:
            nx, nz = st.x / dist, st.z / dist
            st.x, st.z = nx * inner, nz * inner
            vn = st.vx * nx + st.vz * nz
            if vn > 0:
                st.vx -= (1 + config.RESTITUTION_BALL_ACRYLIC) * vn * nx
                st.vz -= (1 + config.RESTITUTION_BALL_ACRYLIC) * vn * nz

        top = config.CYLINDER_HEIGHT_M - r
        if st.y > top:
            st.y = top
            st.vy = -abs(st.vy) * config.RESTITUTION_BALL_ACRYLIC

    def _resolve_ball_collisions_spatial(self, active_ids: list[int]) -> None:
        cell = 0.06
        min_dist = 2 * config.BALL_RADIUS_M
        min_dist_sq = min_dist * min_dist
        grid: dict[tuple[int, int, int], list[int]] = defaultdict(list)

        for bid in active_ids:
            st = self._states[bid]
            key = (int(st.x / cell), int(st.y / cell), int(st.z / cell))
            grid[key].append(bid)

        checked: set[tuple[int, int]] = set()
        for key, ids in grid.items():
            cx, cy, cz = key
            neighbors: list[int] = []
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        neighbors.extend(grid.get((cx + dx, cy + dy, cz + dz), []))
            for i, a_id in enumerate(ids):
                a = self._states[a_id]
                for b_id in neighbors:
                    if b_id <= a_id:
                        continue
                    pair = (a_id, b_id)
                    if pair in checked:
                        continue
                    checked.add(pair)
                    b = self._states[b_id]
                    dx, dy, dz = b.x - a.x, b.y - a.y, b.z - a.z
                    dist_sq = dx * dx + dy * dy + dz * dz
                    if dist_sq >= min_dist_sq or dist_sq < 1e-12:
                        continue
                    dist = math.sqrt(dist_sq)
                    nx, ny, nz = dx / dist, dy / dist, dz / dist
                    overlap = min_dist - dist
                    a.x -= nx * overlap * 0.5
                    a.y -= ny * overlap * 0.5
                    a.z -= nz * overlap * 0.5
                    b.x += nx * overlap * 0.5
                    b.y += ny * overlap * 0.5
                    b.z += nz * overlap * 0.5
                    rv = (b.vx - a.vx) * nx + (b.vy - a.vy) * ny + (b.vz - a.vz) * nz
                    if rv < 0:
                        imp = -(1 + config.RESTITUTION_BALL_BALL) * rv / (
                            1 / a.mass + 1 / b.mass
                        )
                        a.vx -= imp * nx / a.mass
                        a.vy -= imp * ny / a.mass
                        a.vz -= imp * nz / a.mass
                        b.vx += imp * nx / b.mass
                        b.vy += imp * ny / b.mass
                        b.vz += imp * nz / b.mass

    def get_state(
        self, body: BallBody
    ) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        st = self._states[body.ball_id]
        return (st.x, st.y, st.z), (st.vx, st.vy, st.vz)

    def remove_ball(self, body: BallBody) -> None:
        st = self._states.get(body.ball_id)
        if st:
            st.active = False
        body.active = False

    def active_bodies(self) -> list[BallBody]:
        return [
            BallBody(bid, self._states[bid].mass, handle=bid, active=True)
            for bid, s in self._states.items()
            if s.active
        ]

    def shutdown(self) -> None:
        self._states.clear()
