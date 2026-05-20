"""PyBullet physics backend (fallback when Rapier unavailable)."""

from __future__ import annotations

import math

import pybullet as p
import pybullet_data

from superkino_simulator import config
from superkino_simulator.physics.types import BallBody


class PyBulletBackend:
    name = "pybullet"

    def __init__(self) -> None:
        self._client: int | None = None
        self._bodies: dict[int, int] = {}

    def build_world(self) -> None:
        self._client = p.connect(p.DIRECT)
        p.setAdditionalSearchPath(pybullet_data.getDataPath())
        p.setGravity(0, -config.GRAVITY_M_S2, 0)
        p.setTimeStep(config.FIXED_DT_S)
        p.setPhysicsEngineParameter(
            numSolverIterations=config.SOLVER_ITERATIONS,
            enableCCD=1,
        )

        floor_col = p.createCollisionShape(p.GEOM_PLANE)
        p.createMultiBody(0, floor_col)

        inner = config.CYLINDER_RADIUS_M
        h = config.CYLINDER_HEIGHT_M
        for i in range(config.WALL_SEGMENTS):
            angle = 2 * math.pi * i / config.WALL_SEGMENTS
            cx = math.cos(angle) * inner
            cz = math.sin(angle) * inner
            col = p.createCollisionShape(
                p.GEOM_BOX,
                halfExtents=[0.01, h / 2, 0.05],
            )
            orn = p.getQuaternionFromEuler([0, angle, 0])
            p.createMultiBody(0, col, basePosition=[cx, h / 2, cz], baseOrientation=orn)

        self._bodies.clear()

    def create_ball(
        self,
        ball_id: int,
        position: tuple[float, float, float],
        mass_kg: float,
    ) -> BallBody:
        col = p.createCollisionShape(p.GEOM_SPHERE, radius=config.BALL_RADIUS_M)
        body = p.createMultiBody(
            mass_kg,
            col,
            basePosition=list(position),
        )
        p.changeDynamics(
            body,
            -1,
            restitution=config.RESTITUTION_BALL_BALL,
            lateralFriction=config.FRICTION_BALL_BALL,
        )
        self._bodies[ball_id] = body
        return BallBody(ball_id=ball_id, mass_kg=mass_kg, handle=body)

    def apply_force(self, body: BallBody, force: tuple[float, float, float]) -> None:
        if body.handle is None:
            return
        p.applyExternalForce(
            body.handle,
            -1,
            forceObj=force,
            posObj=[0, 0, 0],
            flags=p.WORLD_FRAME,
        )

    def step(self, dt: float) -> None:
        p.setTimeStep(dt)
        p.stepSimulation()

    def get_state(
        self, body: BallBody
    ) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        pos, orn = p.getBasePositionAndOrientation(body.handle)
        vel, ang = p.getBaseVelocity(body.handle)
        return (pos[0], pos[1], pos[2]), (vel[0], vel[1], vel[2])

    def remove_ball(self, body: BallBody) -> None:
        if body.handle is not None:
            p.removeBody(body.handle)
        body.active = False
        self._bodies.pop(body.ball_id, None)

    def active_bodies(self) -> list[BallBody]:
        return [
            BallBody(bid, 0, handle=h, active=True)
            for bid, h in list(self._bodies.items())
        ]

    def shutdown(self) -> None:
        if self._client is not None:
            p.disconnect(self._client)
            self._client = None
        self._bodies.clear()
