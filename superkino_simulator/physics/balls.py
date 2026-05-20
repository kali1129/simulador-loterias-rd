"""Ball creation with entropy-derived initial conditions."""

from __future__ import annotations

import math
import struct
from typing import TYPE_CHECKING

from superkino_simulator import config
from superkino_simulator.entropy.collector import EntropyCollector
from superkino_simulator.physics.types import BallBody

if TYPE_CHECKING:
    from superkino_simulator.physics.backend import PhysicsBackend


def _bytes_to_unit(seed: bytes, offset: int) -> float:
    chunk = seed[offset : offset + 4]
    if len(chunk) < 4:
        chunk = chunk.ljust(4, b"\x00")
    value = struct.unpack(">I", chunk)[0]
    return value / 0xFFFFFFFF


def _gaussian_from_seed(seed: bytes) -> float:
    u1 = max(_bytes_to_unit(seed, 0), 1e-12)
    u2 = _bytes_to_unit(seed, 4)
    z0 = math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
    return z0


def _derive_position(seed: bytes, radius_scale: float = 1.0) -> tuple[float, float, float]:
    inner_r = config.CYLINDER_RADIUS_M - config.BALL_RADIUS_M
    fx = _bytes_to_unit(seed, 0) * 2.0 - 1.0
    fy = _bytes_to_unit(seed, 4)
    fz = _bytes_to_unit(seed, 8) * 2.0 - 1.0
    x = fx * inner_r * radius_scale
    z = fz * inner_r * radius_scale
    y = config.DROP_HEIGHT_MIN_M + fy * (config.DROP_HEIGHT_MAX_M - config.DROP_HEIGHT_MIN_M)
    return x, y, z


def _derive_mass(seed: bytes) -> float:
    z = _gaussian_from_seed(seed)
    mass = config.BALL_MASS_NOMINAL_KG + z * config.BALL_MASS_SIGMA_KG
    low = config.BALL_MASS_NOMINAL_KG - config.BALL_MASS_TOLERANCE_KG
    high = config.BALL_MASS_NOMINAL_KG + config.BALL_MASS_TOLERANCE_KG
    return max(low, min(high, mass))


def create_balls(entropy: EntropyCollector, backend: "PhysicsBackend") -> list[BallBody]:
    """Create 80 balls with entropy-derived positions and masses."""
    bodies: list[BallBody] = []
    masses: list[float] = []

    for i in range(config.N_BALLS):
        pos_seed = entropy.get_ball_seed(i)
        radius_scale = 1.0
        position = _derive_position(pos_seed, radius_scale)
        for _ in range(20):
            x, y, z = position
            if math.sqrt(x * x + z * z) < config.CYLINDER_RADIUS_M - config.BALL_RADIUS_M:
                break
            radius_scale *= 0.95
            position = _derive_position(pos_seed, radius_scale)

        mass_seed = entropy.get_ball_seed(i + 100)
        mass = _derive_mass(mass_seed)
        masses.append(mass)

    low = config.BALL_MASS_NOMINAL_KG - config.BALL_MASS_TOLERANCE_KG
    high = config.BALL_MASS_NOMINAL_KG + config.BALL_MASS_TOLERANCE_KG
    display_eps = 1e-9
    for idx in range(len(masses)):
        peers = {round(masses[j], 9) for j in range(idx)}
        n = 0
        while round(masses[idx], 9) in peers:
            n += 1
            delta = n * display_eps * (1 if n % 2 else -1)
            masses[idx] = max(low, min(high, masses[idx] + delta))
        peers.add(round(masses[idx], 9))

    for i in range(config.N_BALLS):
        pos_seed = entropy.get_ball_seed(i)
        position = _derive_position(pos_seed, 1.0)
        x, y, z = position
        if math.sqrt(x * x + z * z) >= config.CYLINDER_RADIUS_M - config.BALL_RADIUS_M:
            inner = config.CYLINDER_RADIUS_M - config.BALL_RADIUS_M - 0.001
            angle = _bytes_to_unit(pos_seed, 12) * 2 * math.pi
            x = math.cos(angle) * inner * 0.9
            z = math.sin(angle) * inner * 0.9

        body = backend.create_ball(i, (x, y, z), masses[i])
        bodies.append(body)

    return bodies
