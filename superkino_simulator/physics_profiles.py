"""Runtime physics profiles (FAST vs realistic) without RNG in extraction."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator, Literal

PhysicsProfile = Literal["fast", "realistic"]

_VALID: frozenset[str] = frozenset({"fast", "realistic"})


def normalize_profile(value: str | None) -> PhysicsProfile:
    if value is None:
        return "fast" if os.environ.get("SUPERKINO_FAST_TEST", "1") == "1" else "realistic"
    key = value.strip().lower()
    if key in ("fast", "fast_test", "rápido", "rapido"):
        return "fast"
    if key in ("realistic", "real", "realista", "production", "prod"):
        return "realistic"
    raise ValueError(f"Perfil físico desconocido: {value!r} (use fast o realistic)")


@contextmanager
def use_physics_profile(profile: str | None) -> Iterator[PhysicsProfile]:
    """Temporarily set SUPERKINO_FAST_TEST and re-apply config overrides."""
    from superkino_simulator.config import apply_runtime_overrides

    mode = normalize_profile(profile)
    prev = os.environ.get("SUPERKINO_FAST_TEST")
    try:
        os.environ["SUPERKINO_FAST_TEST"] = "1" if mode == "fast" else "0"
        apply_runtime_overrides()
        yield mode
    finally:
        if prev is None:
            os.environ.pop("SUPERKINO_FAST_TEST", None)
        else:
            os.environ["SUPERKINO_FAST_TEST"] = prev
        apply_runtime_overrides()
