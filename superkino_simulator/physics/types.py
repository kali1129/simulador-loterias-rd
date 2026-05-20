"""Shared physics types (avoids circular imports)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class BallBody:
    ball_id: int
    mass_kg: float
    handle: object = None
    active: bool = True
