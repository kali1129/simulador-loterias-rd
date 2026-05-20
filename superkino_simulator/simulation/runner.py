"""Batch and single draw orchestration."""

from __future__ import annotations

import logging
import os
from concurrent.futures import ProcessPoolExecutor, as_completed

from superkino_simulator.physics.backend import reset_backend
from superkino_simulator.simulation.draw import DrawResult, DrawSimulation

logger = logging.getLogger(__name__)


def _run_single_draw_worker(profile: str | None = None) -> DrawResult:
    return SimulationRunner().run_single(profile=profile)


class SimulationRunner:
    def run_single(self, profile: str | None = None) -> DrawResult:
        from superkino_simulator.physics_profiles import normalize_profile, use_physics_profile

        with use_physics_profile(profile) as mode:
            return self._run_single_in_profile(mode)

    def _run_single_in_profile(self, mode: str) -> DrawResult:
        sim = DrawSimulation()
        try:
            result = sim.run()
            result.physics_profile = mode
            logger.info(
                "Draw %s complete: %s (%.1fs, %d ticks, backend=%s, fallback=%d)",
                result.draw_id,
                result.numbers,
                result.duration_s,
                result.physics_ticks,
                result.backend_name,
                result.fallback_nearest_count + result.fallback_emergent_count,
            )
            return result
        finally:
            sim.cleanup()
            reset_backend()

    def run_batch(self, n_draws: int) -> list[DrawResult]:
        workers = int(os.environ.get("SUPERKINO_BATCH_WORKERS", "0"))
        if (
            os.environ.get("SUPERKINO_FAST_TEST") == "1"
            and workers > 1
            and n_draws >= 20
        ):
            return self._run_batch_parallel(n_draws, workers)
        results: list[DrawResult] = []
        for i in range(1, n_draws + 1):
            results.append(self.run_single())
            if i % 100 == 0:
                logger.info("Batch progress: %d / %d draws", i, n_draws)
        return results

    def _run_batch_parallel(self, n_draws: int, workers: int) -> list[DrawResult]:
        results: list[DrawResult] = []
        with ProcessPoolExecutor(max_workers=workers) as pool:
            profile = "fast" if os.environ.get("SUPERKINO_FAST_TEST") == "1" else "realistic"
            futures = [
                pool.submit(_run_single_draw_worker, profile) for _ in range(n_draws)
            ]
            for i, fut in enumerate(as_completed(futures), start=1):
                results.append(fut.result())
                if i % 100 == 0:
                    logger.info("Batch progress: %d / %d draws", i, n_draws)
        return results
