# Physics backends

## Priority order

1. **rapier** (`rapier3d`) — preferred in the architecture doc; not published on PyPI at the time of this project. Install manually if you build wheels for ARM64.
2. **pybullet** — fallback on Linux/ARM64 when Rapier is unavailable. Requires system GL libs in some images; may fail in minimal `python:3.11-slim`.
3. **pure** — Python reference engine (always available). Used in **production VPS** (`SUPERKINO_PHYSICS_BACKEND=pure`).

## Production decision (Oracle ARM64 VPS)

| Backend | Status on VPS |
|---------|----------------|
| rapier3d | Not installed (no PyPI wheel) |
| pybullet | Optional; not default in Docker image |
| **pure** | **Default** — ~5–8 s per draw with `SUPERKINO_FAST_TEST=1` |

Real-time FSM timings (`PREMIX_DURATION_S=12`, `INTER_DRAW_PAUSE_S=3.5`) apply when `SUPERKINO_FAST_TEST=0` (expect minutes per draw).

With `SUPERKINO_FAST_TEST=1`, draws use fixed-timestep simulation (no wall-clock wait) and a simplified uplift force field for batch throughput (~1.3 s/draw on pure in CI-like runs).

## ARM64 Docker benchmark

```bash
./scripts/benchmark_physics_arm64.sh
```

Typical VPS image (`Dockerfile.remote`): **pure** only; PyBullet may install but is not the default.

## Verify in container

```bash
docker compose exec api python -c "
from superkino_simulator.physics.backend import get_physics_backend
b = get_physics_backend()
print('active:', b.name)
"
```

## Force backend

```bash
export SUPERKINO_PHYSICS_BACKEND=pure   # or pybullet, rapier
```
