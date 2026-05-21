"""Tests for LEIDSA analysis and strategy backtest (no Postgres required)."""

from __future__ import annotations

import pytest

from superkino_simulator import config
from superkino_simulator.analysis.real_profile import DECILE_LABELS, _deciles_from_freq
from superkino_simulator.analysis.strategy_backtest import (
    STRATEGY_CATALOG,
    THEORETICAL_EV_RD,
    THEORETICAL_MEAN_HITS,
    backtest_to_dict,
    build_picks,
    build_rankings,
    catalog,
    filter_labeled_by_days,
    run_backtest,
    suggest_next_draw,
)
from superkino_simulator.game.prizes import PRIZE_TABLE_RD, TICKET_PRICE_RD
from superkino_simulator.game.ticket import count_hits, theoretical_distribution


def _synthetic_draws(n: int) -> list[list[int]]:
    """Deterministic draws for walk-forward tests."""
    out: list[list[int]] = []
    for i in range(n):
        base = (i * 7) % 60
        nums = sorted({((base + k * 3) % 80) + 1 for k in range(20)})
        while len(nums) < 20:
            nums.append((len(nums) + i + 1) % 80 or 80)
        out.append(sorted(nums[:20]))
    return out


def _assert_valid_picks(picks: list[int]) -> None:
    assert len(picks) == config.PICK_COUNT
    assert len(set(picks)) == config.PICK_COUNT
    assert all(config.NUMBER_MIN <= n <= config.NUMBER_MAX for n in picks)


@pytest.mark.parametrize("strategy_id", [s["id"] for s in STRATEGY_CATALOG])
def test_build_picks_valid_ticket(strategy_id: str) -> None:
    window = _synthetic_draws(30)
    history = window[:-1]
    picks = build_picks(strategy_id, history, window[-10:])
    _assert_valid_picks(picks)


def test_uniform_baseline_fixed() -> None:
    picks = build_picks("uniform_baseline", [], [])
    assert picks == list(range(1, config.PICK_COUNT + 1))


def test_hot_frequency_favors_frequent() -> None:
    window = [[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]]
    picks = build_picks("hot_frequency", [], window)
    assert set(picks) <= set(range(1, 21))


def test_theoretical_constants_match_ticket_module() -> None:
    dist = theoretical_distribution()
    expected_hits = sum(k * dist[k] for k in range(config.PICK_COUNT + 1))
    expected_ev = (
        sum(dist[k] * PRIZE_TABLE_RD.get(k, 0.0) for k in range(11)) - TICKET_PRICE_RD
    )
    assert abs(THEORETICAL_MEAN_HITS - expected_hits) < 1e-9
    assert abs(THEORETICAL_EV_RD - expected_ev) < 1e-6


def test_deciles_from_freq_eight_buckets() -> None:
    freq = {n: 1 for n in range(1, 81)}
    total = sum(freq.values())
    deciles = _deciles_from_freq(freq, total)
    assert len(deciles) == 8
    assert [d["label"] for d in deciles] == DECILE_LABELS
    assert abs(sum(d["pct"] for d in deciles) - 100.0) < 0.01


def test_backtest_to_dict_keys() -> None:
    from superkino_simulator.analysis.strategy_backtest import BacktestResult

    result = BacktestResult(
        strategy_id="hot_frequency",
        window=10,
        n_tests=5,
        ticket_price_rd=25.0,
        total_cost_rd=125.0,
        total_prizes_rd=100.0,
        net_profit_rd=-25.0,
        mean_hits=2.5,
        mean_profit_rd=-10.0,
        total_hits=12,
        max_hits=4,
        plays_ge_5=1,
        plays_ge_6=0,
        plays_ge_7=0,
        rate_ge_6=0.0,
        roi_pct=-20.0,
        theoretical_mean_hits=THEORETICAL_MEAN_HITS,
        theoretical_ev_rd=THEORETICAL_EV_RD,
        hits_histogram={2: 3, 3: 2},
        prize_breakdown=[],
        ttest_p_value=0.5,
        vs_theoretical_hits="consistent_with_null",
        bonferroni_alpha=0.05 / len(STRATEGY_CATALOG),
    )
    d = backtest_to_dict(result)
    assert d["strategy_id"] == "hot_frequency"
    assert d["total_cost_rd"] == 125.0
    assert d["net_profit_rd"] == -25.0
    assert d["total_hits"] == 12
    assert d["max_hits"] == 4
    assert d["rate_ge_6"] == 0.0
    assert "disclaimer" in d
    assert d["n_tests"] == 5


def test_finance_from_histogram() -> None:
    from superkino_simulator.analysis.strategy_backtest import _finance_from_histogram

    hist = {2: 100, 5: 10, 10: 1}
    cost, prizes, breakdown = _finance_from_histogram(hist, 111)
    assert cost == 111 * 25.0
    assert len(breakdown) == 3
    assert prizes == 10 * 60.0 + 1 * 25_000_000.0
    assert cost < prizes


def test_build_rankings_picks_winners() -> None:
    rows = [
        {
            "strategy_id": "a",
            "total_hits": 100,
            "max_hits": 7,
            "total_prizes_rd": 500.0,
            "net_profit_rd": -50.0,
            "mean_hits": 2.5,
            "plays_ge_6": 2,
            "rate_ge_6": 0.02,
            "roi_pct": -4.0,
        },
        {
            "strategy_id": "b",
            "total_hits": 120,
            "max_hits": 8,
            "total_prizes_rd": 1000.0,
            "net_profit_rd": 200.0,
            "mean_hits": 3.0,
            "plays_ge_6": 5,
            "rate_ge_6": 0.05,
            "roi_pct": 8.0,
        },
    ]
    r = build_rankings(rows)
    assert r["best_total_hits"]["strategy_id"] == "b"
    assert r["best_max_hits"]["strategy_id"] == "b"
    assert r["best_total_prizes"]["strategy_id"] == "b"
    assert r["worst_net_profit"]["strategy_id"] == "a"
    assert r["best_rate_ge_6"]["strategy_id"] == "b"


def test_filter_labeled_by_days_keeps_recent() -> None:
    labeled = [
        ("2020-01-01", 1, list(range(1, 21))),
        ("2020-06-01", 1, list(range(2, 22))),
        ("2021-01-01", 1, list(range(3, 23))),
    ]
    out = filter_labeled_by_days(labeled, 400)
    assert len(out) == 3
    out30 = filter_labeled_by_days(labeled, 30)
    assert len(out30) == 1
    assert out30[0][0] == "2021-01-01"


def test_suggest_next_draw_all_strategies(monkeypatch: pytest.MonkeyPatch) -> None:
    draws = _synthetic_draws(80)

    class FakeRepo:
        def fetch_chronological(self) -> list[list[int]]:
            return draws

        def fetch_chronological_labeled(self) -> list[tuple[str, int, list[int]]]:
            return [
                (f"2020-01-{i + 1:02d}", 1, row) for i, row in enumerate(draws)
            ]

    monkeypatch.setattr(
        "superkino_simulator.analysis.strategy_backtest.HistoricalRepository",
        FakeRepo,
    )
    monkeypatch.setattr(
        "superkino_simulator.analysis.strategy_backtest.load_draws_for_horizon",
        lambda lookback_days: (draws, [(f"2020-01-{i + 1:02d}", 1, row) for i, row in enumerate(draws)]),
    )
    out = suggest_next_draw(
        window=30, min_train=10, featured_strategy_id="hot_frequency"
    )
    assert len(out["strategies"]) == len(STRATEGY_CATALOG)
    assert out["featured_strategy_id"] == "hot_frequency"
    assert len(out["featured_picks"]) == config.PICK_COUNT
    for row in out["strategies"]:
        _assert_valid_picks(row["picks"])


def test_run_all_horizons_structure(monkeypatch: pytest.MonkeyPatch) -> None:
    draws = _synthetic_draws(80)
    labeled = [(f"2020-01-{i + 1:02d}", 1, row) for i, row in enumerate(draws)]

    class FakeRepo:
        def fetch_chronological_labeled(self) -> list[tuple[str, int, list[int]]]:
            return labeled

        def fetch_chronological(self) -> list[list[int]]:
            return draws

    monkeypatch.setattr(
        "superkino_simulator.analysis.strategy_backtest.HistoricalRepository",
        FakeRepo,
    )
    from superkino_simulator.analysis.strategy_backtest import run_all_horizons

    out = run_all_horizons()
    assert "horizons" in out
    full = out["horizons"]["full"]
    assert "rankings" in full
    assert len(full["strategies"]) == len(STRATEGY_CATALOG)
    assert "best_net_profit" in full["rankings"]


def test_run_backtest_walk_forward_monkeypatch(monkeypatch: pytest.MonkeyPatch) -> None:
    draws = _synthetic_draws(60)

    class FakeRepo:
        def fetch_chronological(self) -> list[list[int]]:
            return draws

        def fetch_chronological_labeled(self) -> list[tuple[str, int, list[int]]]:
            return [(f"2026-01-{i:02d}", i, d) for i, d in enumerate(draws, start=1)]

    monkeypatch.setattr(
        "superkino_simulator.analysis.strategy_backtest.HistoricalRepository",
        FakeRepo,
    )
    result = run_backtest("hot_frequency", window=20, min_train=10)
    assert result.n_tests == 50
    assert result.strategy_id == "hot_frequency"
    assert 0 <= result.mean_hits <= config.PICK_COUNT
    assert result.total_hits >= 0
    assert 0 <= result.max_hits <= config.PICK_COUNT
    assert 0.0 <= result.rate_ge_6 <= 1.0


def test_count_hits_on_synthetic() -> None:
    picks = list(range(1, 11))
    drawn = list(range(1, 21))
    hits, matched = count_hits(picks, drawn)
    assert hits == 10
    assert matched == picks


def test_catalog_matches_strategy_ids() -> None:
    ids = {s["id"] for s in catalog()}
    assert ids == {s["id"] for s in STRATEGY_CATALOG}
