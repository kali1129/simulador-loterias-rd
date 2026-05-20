"""Procedural turbulent air force field (opensimplex)."""

from __future__ import annotations

import math
import os

from opensimplex import OpenSimplex

from superkino_simulator import config


class TurbulentForceField:
  def __init__(self, time_offset_ns: int) -> None:
    self._time_offset_ns = time_offset_ns
    self._noise_x = OpenSimplex(seed=config.SIMPLEX_SEED_X)
    self._noise_y = OpenSimplex(seed=config.SIMPLEX_SEED_Y)
    self._noise_z = OpenSimplex(seed=config.SIMPLEX_SEED_Z)

  def compute_force(
    self,
    position: tuple[float, float, float],
    velocity: tuple[float, float, float],
    mass_kg: float,
    t_elapsed_s: float,
  ) -> tuple[float, float, float]:
    x, y, z = position
    vx, vy, vz = velocity

    if os.environ.get("SUPERKINO_FAST_TEST") == "1":
      # Near-neutral uplift: fixed-timestep gravity integrates once per tick, so
      # uplift ≈ 1.0 keeps balls in the drum volume for suction-driven extraction.
      uplift = 1.0
      f_y = mass_kg * config.GRAVITY_M_S2 * uplift
      return (0.0, f_y, 0.0)

    f_base_y = mass_kg * config.GRAVITY_M_S2 * config.BASE_UPLIFT_FACTOR
    f_base = (0.0, f_base_y, 0.0)

    t_phase = (self._time_offset_ns / 1e9 + t_elapsed_s) * 0.5
    freq = config.SIMPLEX_SPATIAL_FREQ
    nx = self._noise_x.noise3(x * freq, y * freq, t_phase)
    ny = self._noise_y.noise3(x * freq + 100, y * freq, t_phase)
    nz = self._noise_z.noise3(x * freq, y * freq + 100, t_phase)
    scale = f_base_y * config.SIMPLEX_MAGNITUDE_RATIO
    f_simplex = (nx * scale, ny * scale, nz * scale)

    r_len = math.sqrt(x * x + z * z)
    if r_len > 1e-9:
      tx, tz = -z / r_len, x / r_len
    else:
      tx, tz = 1.0, 0.0
    vortex_mag = f_base_y * config.VORTEX_MAGNITUDE_RATIO
    f_vortex = (tx * vortex_mag, 0.0, tz * vortex_mag)

    speed = math.sqrt(vx * vx + vy * vy + vz * vz)
    if speed > 1e-9:
      drag_mag = (
        0.5
        * config.AIR_DENSITY_KG_M3
        * speed**2
        * config.BALL_DRAG_COEFFICIENT
        * config.BALL_CROSS_SECTION_M2
      )
      f_drag = (-vx / speed * drag_mag, -vy / speed * drag_mag, -vz / speed * drag_mag)
    else:
      f_drag = (0.0, 0.0, 0.0)

    return (
      f_base[0] + f_simplex[0] + f_vortex[0] + f_drag[0],
      f_base[1] + f_simplex[1] + f_vortex[1] + f_drag[1],
      f_base[2] + f_simplex[2] + f_vortex[2] + f_drag[2],
    )
