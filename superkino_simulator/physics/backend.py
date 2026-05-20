"""Physics backend selection: rapier3d > pybullet > pure Python."""

from __future__ import annotations

import logging
from typing import Protocol

from superkino_simulator.physics.types import BallBody

logger = logging.getLogger(__name__)

_BACKEND: "PhysicsBackend | None" = None


class PhysicsBackend(Protocol):
    """Common interface for Rapier, PyBullet, and pure-Python engines."""

    name: str

    def build_world(self) -> None: ...

    def create_ball(self, ball_id: int, position: tuple[float, float, float], mass_kg: float) -> BallBody: ...

    def apply_force(self, body: BallBody, force: tuple[float, float, float]) -> None: ...

    def step(self, dt: float) -> None: ...

    def get_state(self, body: BallBody) -> tuple[tuple[float, float, float], tuple[float, float, float]]: ...

    def remove_ball(self, body: BallBody) -> None: ...

    def active_bodies(self) -> list[BallBody]: ...

    def shutdown(self) -> None: ...


def get_physics_backend(force: str | None = None) -> PhysicsBackend:
    global _BACKEND
    if _BACKEND is not None and force is None:
        return _BACKEND

    import os

    env_force = os.environ.get("SUPERKINO_PHYSICS_BACKEND", "").strip().lower()
    if force is None and env_force:
        force = env_force

    order = [force] if force else ("rapier", "pybullet", "pure")
    last_error: Exception | None = None

    for name in order:
        if not name:
            continue
        try:
            if name == "rapier":
                from superkino_simulator.physics.rapier_impl import RapierBackend

                backend = RapierBackend()
            elif name == "pybullet":
                from superkino_simulator.physics.pybullet_impl import PyBulletBackend

                backend = PyBulletBackend()
            elif name == "pure":
                from superkino_simulator.physics.pure_impl import PurePhysicsBackend

                backend = PurePhysicsBackend()
            else:
                continue
            backend.build_world()
            logger.info("Using physics backend: %s", backend.name)
            if force is None:
                _BACKEND = backend
            return backend
        except Exception as exc:
            last_error = exc
            logger.debug("Backend %s unavailable: %s", name, exc)

    raise RuntimeError(f"No physics backend available: {last_error}")


def reset_backend() -> None:
    global _BACKEND
    if _BACKEND is not None:
        _BACKEND.shutdown()
        _BACKEND = None
