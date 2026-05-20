"""Tests for bankroll strategy simulation (no Postgres required)."""

from __future__ import annotations

import pytest

from superkino_simulator.analysis.strategy_bankroll import (
    BankrollSimConfig,
    _init_balances,
    apply_draw_to_lifetime,
    clear_historical_cache,
    lifetime_from_dict,
    run_bankroll_simulation,
    run_simulate_step,
)
from superkino_simulator.game.prizes import TICKET_PRICE_RD


def _synthetic_labeled(n: int) -> list[tuple[str, int, list[int]]]:
    out: list[tuple[str, int, list[int]]] = []
    for i in range(n):
        base = (i * 7) % 60
        nums = sorted({((base + k * 3) % 80) + 1 for k in range(20)})
        while len(nums) < 20:
            nums.append((len(nums) + i + 1) % 80 or 80)
        out.append((f"2020-01-{(i % 28) + 1:02d}", i % 3, sorted(nums[:20])))
    return out


def _patch_repo(monkeypatch: pytest.MonkeyPatch, labeled: list) -> None:
    class FakeRepo:
        def fetch_chronological_labeled(self):
            return labeled

        def fetch_chronological(self):
            return [row[2] for row in labeled]

    monkeypatch.setattr(
        "superkino_simulator.analysis.strategy_bankroll.HistoricalRepository",
        FakeRepo,
    )
    clear_historical_cache()


def test_shared_bankroll_cost_per_draw(monkeypatch: pytest.MonkeyPatch) -> None:
    labeled = _synthetic_labeled(40)
    _patch_repo(monkeypatch, labeled)
    cfg = BankrollSimConfig(
        initial_credits_rd=500.0,
        strategy_ids=["uniform_baseline", "hot_frequency"],
        share_bankroll=True,
        window=15,
        min_train=10,
        stop_on_broke=True,
    )
    result = run_bankroll_simulation(cfg)
    assert result.share_bankroll is True
    if result.n_draws_played > 0:
        assert result.total_cost_rd == result.n_draws_played * 2 * TICKET_PRICE_RD


def test_shared_stops_when_insufficient(monkeypatch: pytest.MonkeyPatch) -> None:
    labeled = _synthetic_labeled(40)
    _patch_repo(monkeypatch, labeled)
    cfg = BankrollSimConfig(
        initial_credits_rd=40.0,
        strategy_ids=["uniform_baseline", "hot_frequency"],
        share_bankroll=True,
        window=15,
        min_train=10,
        stop_on_broke=True,
    )
    result = run_bankroll_simulation(cfg)
    assert result.stopped_reason == "insufficient_credits"
    assert result.n_draws_played == 0


def test_per_strategy_separate_wallets(monkeypatch: pytest.MonkeyPatch) -> None:
    labeled = _synthetic_labeled(40)
    _patch_repo(monkeypatch, labeled)
    cfg = BankrollSimConfig(
        initial_credits_rd=50.0,
        strategy_ids=["uniform_baseline", "hot_frequency"],
        share_bankroll=False,
        window=15,
        min_train=10,
        stop_on_broke=True,
    )
    result = run_bankroll_simulation(cfg)
    assert result.share_bankroll is False
    assert len(result.per_strategy) == 2
    for row in result.per_strategy:
        assert row["n_tests"] >= 0
        assert row["total_cost_rd"] == row["n_tests"] * TICKET_PRICE_RD


def test_expense_before_prize_order(monkeypatch: pytest.MonkeyPatch) -> None:
    labeled = _synthetic_labeled(25)
    _patch_repo(monkeypatch, labeled)
    cfg = BankrollSimConfig(
        initial_credits_rd=10_000.0,
        strategy_ids=["uniform_baseline"],
        share_bankroll=True,
        window=10,
        min_train=5,
        max_draws=3,
    )
    result = run_bankroll_simulation(cfg)
    assert result.n_draws_played == 3
    entry = result.ledger[0]
    assert entry["cost_rd"] == TICKET_PRICE_RD
    assert entry["balance_after_rd"] == pytest.approx(
        10_000.0 - TICKET_PRICE_RD + entry["prizes_rd"],
        abs=0.01,
    )


def test_invalid_strategy_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    labeled = _synthetic_labeled(20)
    _patch_repo(monkeypatch, labeled)
    cfg = BankrollSimConfig(
        initial_credits_rd=1000.0,
        strategy_ids=["not_a_strategy"],
        share_bankroll=True,
        min_train=5,
    )
    with pytest.raises(ValueError, match="Unknown strategy"):
        run_bankroll_simulation(cfg)


def test_apply_draw_lifetime_first_prize() -> None:
    life = lifetime_from_dict(None)
    life = apply_draw_to_lifetime(life, 25.0, 0.0, 10)
    assert life["cost_before_first_prize_rd"] is None
    life = apply_draw_to_lifetime(life, 25.0, 60.0, 11)
    assert life["cost_before_first_prize_rd"] == 25.0
    assert life["first_prize_draw_index"] == 11
    assert life["total_gained_rd"] == 10.0
    assert life["total_lost_rd"] == 0.0


def test_step_accumulates_lifetime(monkeypatch: pytest.MonkeyPatch) -> None:
    labeled = _synthetic_labeled(40)
    _patch_repo(monkeypatch, labeled)
    cfg = BankrollSimConfig(
        initial_credits_rd=10_000.0,
        strategy_ids=["uniform_baseline"],
        share_bankroll=True,
        window=15,
        min_train=10,
    )
    step1 = run_simulate_step(10, cfg=cfg)
    assert step1.played is True
    assert step1.lifetime["total_cost_rd"] == TICKET_PRICE_RD
    step2 = run_simulate_step(
        11,
        cfg=cfg,
        balances=step1.balances,
        lifetime=step1.lifetime,
    )
    assert step2.lifetime["total_cost_rd"] == 2 * TICKET_PRICE_RD


def test_lifetime_persists_across_reset_periods(monkeypatch: pytest.MonkeyPatch) -> None:
    labeled = _synthetic_labeled(40)
    _patch_repo(monkeypatch, labeled)
    cfg = BankrollSimConfig(
        initial_credits_rd=200.0,
        strategy_ids=["uniform_baseline"],
        share_bankroll=True,
        window=15,
        min_train=10,
        stop_on_broke=False,
    )
    life = lifetime_from_dict(None)
    bal = _init_balances(cfg)
    for i in range(10, 13):
        s = run_simulate_step(i, cfg=cfg, balances=bal, lifetime=life)
        if s.played:
            life = s.lifetime
            bal = s.balances
    cost_after_period1 = life["total_cost_rd"]
    bal = _init_balances(cfg)
    for i in range(13, 15):
        s = run_simulate_step(i, cfg=cfg, balances=bal, lifetime=life)
        if s.played:
            life = s.lifetime
    assert life["total_cost_rd"] > cost_after_period1


def test_step_advances_index_when_stop_on_broke_false(monkeypatch: pytest.MonkeyPatch) -> None:
    labeled = _synthetic_labeled(40)
    _patch_repo(monkeypatch, labeled)
    cfg = BankrollSimConfig(
        initial_credits_rd=25.0,
        strategy_ids=["uniform_baseline", "hot_frequency"],
        share_bankroll=True,
        window=15,
        min_train=10,
        stop_on_broke=False,
    )
    step = run_simulate_step(20, cfg=cfg)
    assert step.played is False
    assert step.stopped_reason == "insufficient_credits"
    assert step.next_draw_index == 21
    assert step.can_continue is True
