"""Suction tube detector — first qualifying ball wins extraction."""

from __future__ import annotations

import math
import os
from typing import TYPE_CHECKING

from superkino_simulator import config
from superkino_simulator.physics.backend import PhysicsBackend
from superkino_simulator.physics.types import BallBody

if TYPE_CHECKING:
    from superkino_simulator.physics.suction_flow import SuctionForceField


class SuctionDetector:
    def __init__(self) -> None:
        self.extracted_ids: set[int] = set()
        self.last_capture_mode: str | None = None

    def reset(self) -> None:
        self.extracted_ids.clear()
        self.last_capture_mode = None

    def check(
        self,
        balls: list[BallBody],
        backend: PhysicsBackend,
        flow: SuctionForceField | None = None,
    ) -> int | None:
        min_vy = float(os.environ.get("SUPERKINO_SUCTION_MIN_VY", "0.0"))
        for body in balls:
            if not body.active or body.ball_id in self.extracted_ids:
                continue
            pos, vel = backend.get_state(body)
            x, y, z = pos
            vx, vy, vz = vel

            dist_axis = math.sqrt(x * x + z * z)
            if dist_axis > config.SUCTION_TUBE_RADIUS_M:
                continue
            if y < config.SUCTION_TUBE_Y_MIN or y > config.SUCTION_TUBE_Y_MAX:
                continue

            flow_ok = self._flow_aligned(pos, vel, flow)
            if vy <= min_vy and not flow_ok:
                continue

            self.extracted_ids.add(body.ball_id)
            backend.remove_ball(body)
            self.last_capture_mode = "direct"
            return body.ball_id
        return None

    @staticmethod
    def _flow_aligned(
        position: tuple[float, float, float],
        velocity: tuple[float, float, float],
        flow: SuctionForceField | None,
    ) -> bool:
        if flow is None:
            return False
        vx, vy, vz = velocity
        speed = math.sqrt(vx * vx + vy * vy + vz * vz)
        if speed <= 1e-6:
            return False
        dx, dy, dz = flow.intake_direction(position)
        dot = (vx * dx + vy * dy + vz * dz) / speed
        return dot >= config.SUCTION_FLOW_CAPTURE_MIN_DOT

    def check_nearest_in_zone(
        self, balls: list[BallBody], backend: PhysicsBackend
    ) -> int | None:
        """Deterministic tie-break: closest to tube axis inside height band."""
        best_id: int | None = None
        best_dist = float("inf")
        for body in balls:
            if not body.active or body.ball_id in self.extracted_ids:
                continue
            pos, _ = backend.get_state(body)
            x, y, z = pos
            if y < config.SUCTION_TUBE_Y_MIN or y > config.SUCTION_TUBE_Y_MAX:
                continue
            dist = math.sqrt(x * x + z * z)
            if dist < best_dist:
                best_dist = dist
                best_id = body.ball_id
        if best_id is None:
            return self.check_fallback_emergent(balls, backend)
        for body in balls:
            if body.ball_id == best_id:
                self.extracted_ids.add(best_id)
                backend.remove_ball(body)
                self.last_capture_mode = "nearest"
                return best_id
        return None

    def check_fallback_emergent(
        self, balls: list[BallBody], backend: PhysicsBackend
    ) -> int | None:
        """Pick the active ball highest in the drum, biased toward the tube axis."""
        best_id: int | None = None
        best_score = -1e18
        for body in balls:
            if not body.active or body.ball_id in self.extracted_ids:
                continue
            pos, vel = backend.get_state(body)
            x, y, z = pos
            dist = math.sqrt(x * x + z * z)
            score = y * 2.0 - dist - max(0.0, -vel[1]) * 0.1
            if score > best_score:
                best_score = score
                best_id = body.ball_id
        if best_id is None:
            return None
        for body in balls:
            if body.ball_id == best_id:
                self.extracted_ids.add(best_id)
                backend.remove_ball(body)
                self.last_capture_mode = "emergent"
                return best_id
        return None
