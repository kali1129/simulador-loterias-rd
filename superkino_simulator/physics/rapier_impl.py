"""Rapier3d physics backend (preferred when package is installed)."""

from __future__ import annotations

import math

import rapier3d as rp

from superkino_simulator import config
from superkino_simulator.physics.types import BallBody


class RapierBackend:
    name = "rapier"

    def __init__(self) -> None:
        self._pipeline: rp.Pipeline | None = None
        self._bodies: dict[int, tuple[object, object]] = {}
        self._ball_refs: dict[int, BallBody] = {}

    def build_world(self) -> None:
        gravity = [0.0, -config.GRAVITY_M_S2, 0.0]
        integration = rp.IntegrationParameters()
        integration.dt = config.FIXED_DT_S
        integration.max_velocity_iterations = config.SOLVER_ITERATIONS
        integration.max_position_iterations = config.SOLVER_ITERATIONS
        self._pipeline = rp.Pipeline(gravity, integration)

        for i in range(config.WALL_SEGMENTS):
            angle = 2 * math.pi * i / config.WALL_SEGMENTS
            cx = math.cos(angle) * config.CYLINDER_RADIUS_M
            cz = math.sin(angle) * config.CYLINDER_RADIUS_M
            rb = self._pipeline.world.create_rigid_body(rp.RigidBody.fixed())
            half = [0.01, config.CYLINDER_HEIGHT_M / 2, 0.05]
            col = rp.Collider.cuboid(half[0], half[1], half[2])
            col.set_restitution(config.RESTITUTION_BALL_ACRYLIC)
            col.set_friction(config.FRICTION_BALL_ACRYLIC)
            self._pipeline.world.create_collider(col, rb)

        floor_rb = self._pipeline.world.create_rigid_body(rp.RigidBody.fixed())
        floor_col = rp.Collider.cuboid(1.0, 0.01, 1.0)
        floor_col.set_translation(0.0, -0.01, 0.0)
        floor_col.set_restitution(config.RESTITUTION_BALL_FLOOR)
        floor_col.set_friction(config.FRICTION_BALL_FLOOR)
        self._pipeline.world.create_collider(floor_col, floor_rb)

        self._bodies.clear()
        self._ball_refs.clear()

    def create_ball(
        self,
        ball_id: int,
        position: tuple[float, float, float],
        mass_kg: float,
    ) -> BallBody:
        rb = self._pipeline.world.create_rigid_body(rp.RigidBody.dynamic())
        rb.set_translation(position)
        col = rp.Collider.ball(config.BALL_RADIUS_M)
        col.set_mass(mass_kg)
        col.set_restitution(config.RESTITUTION_BALL_BALL)
        col.set_friction(config.FRICTION_BALL_BALL)
        self._pipeline.world.create_collider(col, rb)
        body = BallBody(ball_id=ball_id, mass_kg=mass_kg, handle=(rb, col))
        self._bodies[ball_id] = (rb, col)
        self._ball_refs[ball_id] = body
        return body

    def apply_force(self, body: BallBody, force: tuple[float, float, float]) -> None:
        rb, _ = self._bodies.get(body.ball_id, (None, None))
        if rb is not None:
            rb.add_force(force, True)

    def step(self, dt: float) -> None:
        self._pipeline.step()

    def get_state(
        self, body: BallBody
    ) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        rb, _ = self._bodies[body.ball_id]
        t = rb.translation()
        v = rb.linvel()
        return (t[0], t[1], t[2]), (v[0], v[1], v[2])

    def remove_ball(self, body: BallBody) -> None:
        rb, col = self._bodies.pop(body.ball_id, (None, None))
        if rb is not None:
            self._pipeline.world.remove_rigid_body(rb)
        body.active = False
        self._ball_refs.pop(body.ball_id, None)

    def active_bodies(self) -> list[BallBody]:
        return [b for b in self._ball_refs.values() if b.active]

    def shutdown(self) -> None:
        self._bodies.clear()
        self._ball_refs.clear()
        self._pipeline = None
