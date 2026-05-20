"""Physical world construction facade."""

from __future__ import annotations

from superkino_simulator.physics.backend import PhysicsBackend, get_physics_backend


class PhysicalWorld:
    """Wraps backend world build for DrawSimulation."""

    def __init__(self, backend: PhysicsBackend | None = None) -> None:
        self.backend = backend or get_physics_backend()

    def build(self) -> PhysicsBackend:
        self.backend.build_world()
        return self.backend
