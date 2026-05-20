from datetime import datetime, timezone

from superkino_simulator.simulation.draw import DrawResult
from superkino_simulator.validation.statistical_tests import StatisticalValidator


def _fake_draw(nums: list[int]) -> DrawResult:
    return DrawResult(
        draw_id="x",
        timestamp=datetime.now(timezone.utc),
        numbers=nums,
        entropy_seed_hex="00",
        duration_s=1.0,
        physics_ticks=100,
    )


def test_validator_runs_on_synthetic():
    results = [
        _fake_draw(list(range(1, 21))),
        _fake_draw(list(range(21, 41))),
    ]
    report = StatisticalValidator().run_all(results)
    assert "chi_square" in report.details


def test_gap_test_passes_on_random_draws():
    import numpy as np

    rng = np.random.default_rng(42)
    results = []
    for _ in range(2000):
        nums = sorted((rng.choice(80, 20, replace=False) + 1).tolist())
        results.append(_fake_draw(nums))
    gap = StatisticalValidator()._gap_test(results)
    assert gap["pass_ratio"] >= 0.9
