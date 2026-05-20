#!/usr/bin/env bash
# Quick backend timing inside Docker (ARM64-friendly).
set -euo pipefail
cd "$(dirname "$0")/.."

docker compose build api
docker compose run --rm --no-deps api python - <<'PY'
import os
import time
from superkino_simulator.config import apply_runtime_overrides

apply_runtime_overrides()
from superkino_simulator.simulation.runner import SimulationRunner

for backend in ("pure", "pybullet"):
    os.environ["SUPERKINO_PHYSICS_BACKEND"] = backend
    try:
        from superkino_simulator.physics.backend import reset_backend, get_physics_backend

        reset_backend()
        b = get_physics_backend()
        if b.name != backend and backend != "pure":
            print(f"{backend}: skip (active={b.name})")
            continue
        t0 = time.perf_counter()
        r = SimulationRunner().run_single()
        dt = time.perf_counter() - t0
        print(f"{r.backend_name}: {dt:.2f}s draw, {len(r.numbers)} numbers")
    except Exception as exc:
        print(f"{backend}: error {exc}")
PY
