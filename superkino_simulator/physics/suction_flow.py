"""Localized pneumatic suction inflow field (tube axis intake)."""

from __future__ import annotations

import math

from superkino_simulator import config


class SuctionForceField:
    """Radial inflow + axial lift toward the suction tube intake."""

    def intake_direction(
        self, position: tuple[float, float, float]
    ) -> tuple[float, float, float]:
        x, y, z = position
        r = math.hypot(x, z)
        radial = (-x / r, 0.0, -z / r) if r > 1e-9 else (0.0, 0.0, 0.0)
        axial = 1.0
        if y < config.SUCTION_TUBE_Y_MIN:
            axial += (config.SUCTION_TUBE_Y_MIN - y) / max(config.SUCTION_TUBE_Y_MIN, 1e-6)
        ix = radial[0] * config.SUCTION_FLOW_RADIAL_DIR_WEIGHT
        iy = axial * config.SUCTION_FLOW_AXIAL_DIR_WEIGHT
        iz = radial[2] * config.SUCTION_FLOW_RADIAL_DIR_WEIGHT
        norm = math.sqrt(ix * ix + iy * iy + iz * iz)
        if norm <= 1e-9:
            return (0.0, 1.0, 0.0)
        return (ix / norm, iy / norm, iz / norm)

    def compute_force(
        self,
        position: tuple[float, float, float],
        mass_kg: float,
        intensity: float = 1.0,
    ) -> tuple[float, float, float]:
        if intensity <= 0.0:
            return (0.0, 0.0, 0.0)

        x, y, z = position
        if y < config.SUCTION_INFLOW_Y_MIN or y > config.SUCTION_TUBE_Y_MAX:
            return (0.0, 0.0, 0.0)

        r = math.hypot(x, z)
        if r > config.SUCTION_INFLOW_RADIUS_M:
            return (0.0, 0.0, 0.0)

        span = max(config.SUCTION_TUBE_Y_MAX - config.SUCTION_INFLOW_Y_MIN, 1e-6)
        height_ratio = max(0.0, min(1.0, (y - config.SUCTION_INFLOW_Y_MIN) / span))
        height_weight = max(
            config.SUCTION_INFLOW_HEIGHT_FLOOR,
            height_ratio**config.SUCTION_INFLOW_HEIGHT_EXP,
        )
        radial_weight = (1.0 - r / config.SUCTION_INFLOW_RADIUS_M) ** 2
        radial_weight = max(config.SUCTION_INFLOW_RADIAL_FLOOR, radial_weight)
        envelope = radial_weight * height_weight * intensity
        if intensity >= 1.0:
            envelope *= config.SUCTION_DETECT_BOOST
        if envelope <= 0.0:
            return (0.0, 0.0, 0.0)

        g = config.GRAVITY_M_S2
        pull = mass_kg * g * config.SUCTION_INFLOW_RADIAL_GAIN * envelope
        lift = mass_kg * g * config.SUCTION_INFLOW_AXIAL_GAIN * envelope
        if y < config.SUCTION_TUBE_Y_MIN:
            lift *= 1.0 + (config.SUCTION_TUBE_Y_MIN - y) / max(config.SUCTION_TUBE_Y_MIN, 1e-6)

        fx = fz = 0.0
        if r > 1e-9:
            fx = (-x / r) * pull
            fz = (-z / r) * pull
        return (fx, lift, fz)

    def add_to_force(
        self,
        base_force: tuple[float, float, float],
        position: tuple[float, float, float],
        mass_kg: float,
        intensity: float = 1.0,
    ) -> tuple[float, float, float]:
        sx, sy, sz = self.compute_force(position, mass_kg, intensity)
        fx, fy, fz = base_force
        return (fx + sx, fy + sy, fz + sz)
