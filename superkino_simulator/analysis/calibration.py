"""Herramientas para calibración físico-estadística reproducible."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from superkino_simulator import config
from superkino_simulator.simulation.draw import DrawResult
from superkino_simulator.validation.statistical_tests import StatisticalValidator


def config_fingerprint() -> str:
    payload = {
        "CYLINDER_RADIUS_M": config.CYLINDER_RADIUS_M,
        "CYLINDER_HEIGHT_M": config.CYLINDER_HEIGHT_M,
        "BALL_RADIUS_M": config.BALL_RADIUS_M,
        "BALL_MASS_NOMINAL_KG": config.BALL_MASS_NOMINAL_KG,
        "BALL_MASS_TOLERANCE_KG": config.BALL_MASS_TOLERANCE_KG,
        "RESTITUTION_BALL_ACRYLIC": config.RESTITUTION_BALL_ACRYLIC,
        "RESTITUTION_BALL_BALL": config.RESTITUTION_BALL_BALL,
        "FRICTION_BALL_ACRYLIC": config.FRICTION_BALL_ACRYLIC,
        "FRICTION_BALL_BALL": config.FRICTION_BALL_BALL,
        "FIXED_DT_S": config.FIXED_DT_S,
        "BASE_UPLIFT_FACTOR": config.BASE_UPLIFT_FACTOR,
        "SIMPLEX_SPATIAL_FREQ": config.SIMPLEX_SPATIAL_FREQ,
        "SIMPLEX_MAGNITUDE_RATIO": config.SIMPLEX_MAGNITUDE_RATIO,
        "VORTEX_MAGNITUDE_RATIO": config.VORTEX_MAGNITUDE_RATIO,
        "SUCTION_TUBE_RADIUS_M": config.SUCTION_TUBE_RADIUS_M,
        "SUCTION_TUBE_Y_MIN": config.SUCTION_TUBE_Y_MIN,
        "SUCTION_TUBE_Y_MAX": config.SUCTION_TUBE_Y_MAX,
        "PREMIX_DURATION_S": config.PREMIX_DURATION_S,
        "INTER_DRAW_PAUSE_S": config.INTER_DRAW_PAUSE_S,
        "N_DRAWS": config.N_DRAWS,
    }
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass
class CalibrationRun:
    timestamp_utc: str
    config_hash: str
    draw_count: int
    backend_name: str
    fast_test: bool
    validation_passed: bool
    validation: dict
    fallback_ratio: float
    mean_duration_s: float
    mean_ticks: float


def evaluate_results(results: list[DrawResult], *, fast_test: bool) -> CalibrationRun:
    if not results:
        raise ValueError("results must not be empty")
    report = StatisticalValidator().run_all(results)
    fallback_total = sum(r.fallback_nearest_count + r.fallback_emergent_count for r in results)
    extractions = len(results) * config.N_DRAWS
    return CalibrationRun(
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
        config_hash=config_fingerprint(),
        draw_count=len(results),
        backend_name=results[0].backend_name,
        fast_test=fast_test,
        validation_passed=report.passed,
        validation=report.details,
        fallback_ratio=(fallback_total / extractions) if extractions else 0.0,
        mean_duration_s=sum(r.duration_s for r in results) / len(results),
        mean_ticks=sum(r.physics_ticks for r in results) / len(results),
    )


def calibration_to_json(run: CalibrationRun) -> str:
    return json.dumps(asdict(run), indent=2, ensure_ascii=True)

