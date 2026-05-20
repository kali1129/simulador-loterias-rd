"""Simulación de presupuesto walk-forward — solo vectores_historicos (LEIDSA)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from superkino_simulator.analysis.strategy_backtest import (
    STRATEGY_CATALOG,
    _finance_from_histogram,
    build_picks,
)
from superkino_simulator.game.prizes import PRIZE_TABLE_RD, TICKET_PRICE_RD
from superkino_simulator.game.ticket import count_hits
from superkino_simulator.persistence.historical_repository import HistoricalRepository

VALID_STRATEGY_IDS = {s["id"] for s in STRATEGY_CATALOG}
LEDGER_DEFAULT_LIMIT = 100

_HISTORICAL_CACHE: dict[str, Any] | None = None


def _empty_lifetime() -> dict[str, Any]:
    return {
        "total_cost_rd": 0.0,
        "total_prizes_rd": 0.0,
        "net_profit_rd": 0.0,
        "total_gained_rd": 0.0,
        "total_lost_rd": 0.0,
        "cost_before_first_prize_rd": None,
        "first_prize_draw_index": None,
        "n_draws_played": 0,
        "n_periods_closed": 0,
    }


def lifetime_from_dict(data: dict[str, Any] | None) -> dict[str, Any]:
    base = _empty_lifetime()
    if not data:
        return base
    for key in base:
        if key in data and data[key] is not None:
            base[key] = data[key]
    base["net_profit_rd"] = round(base["total_prizes_rd"] - base["total_cost_rd"], 2)
    base["total_gained_rd"] = round(max(0.0, base["net_profit_rd"]), 2)
    base["total_lost_rd"] = round(max(0.0, -base["net_profit_rd"]), 2)
    return base


def apply_draw_to_lifetime(
    lifetime: dict[str, Any], cost_rd: float, prizes_rd: float, draw_index: int
) -> dict[str, Any]:
    """Acumula gasto y premios de un sorteo (gasto ya aplicado antes de premio en UI)."""
    out = lifetime_from_dict(lifetime)
    out["total_cost_rd"] = round(out["total_cost_rd"] + cost_rd, 2)
    out["total_prizes_rd"] = round(out["total_prizes_rd"] + prizes_rd, 2)
    out["n_draws_played"] = int(out["n_draws_played"]) + 1
    if prizes_rd > 0 and out["cost_before_first_prize_rd"] is None:
        out["cost_before_first_prize_rd"] = round(out["total_cost_rd"] - cost_rd, 2)
        out["first_prize_draw_index"] = draw_index
    out["net_profit_rd"] = round(out["total_prizes_rd"] - out["total_cost_rd"], 2)
    out["total_gained_rd"] = round(max(0.0, out["net_profit_rd"]), 2)
    out["total_lost_rd"] = round(max(0.0, -out["net_profit_rd"]), 2)
    return out


def close_period_snapshot(
    *,
    period_cost_rd: float,
    period_prizes_rd: float,
    balance_end_rd: float,
    n_draws: int,
    draw_index_end: int,
    reset_kind: str,
) -> dict[str, Any]:
    net = period_prizes_rd - period_cost_rd
    return {
        "period_cost_rd": round(period_cost_rd, 2),
        "period_prizes_rd": round(period_prizes_rd, 2),
        "period_net_rd": round(net, 2),
        "balance_end_rd": round(balance_end_rd, 2),
        "n_draws": n_draws,
        "draw_index_end": draw_index_end,
        "reset_kind": reset_kind,
    }


@dataclass
class BankrollSimConfig:
    initial_credits_rd: float
    strategy_ids: list[str]
    share_bankroll: bool = True
    window: int = 200
    min_train: int = 50
    stop_on_broke: bool = True
    max_draws: int | None = None
    ledger_limit: int = LEDGER_DEFAULT_LIMIT


@dataclass
class BankrollSimResult:
    initial_credits_rd: float
    share_bankroll: bool
    strategy_ids: list[str]
    window: int
    min_train: int
    ticket_price_rd: float
    n_draws_played: int
    total_cost_rd: float
    total_prizes_rd: float
    net_profit_rd: float
    final_balance_rd: float
    min_balance_rd: float
    max_drawdown_rd: float
    roi_pct: float
    stopped_reason: str | None
    per_strategy: list[dict]
    balance_curve: list[dict]
    ledger: list[dict]
    ledger_truncated: bool
    lifetime: dict[str, Any] = field(default_factory=_empty_lifetime)
    disclaimer: str = ""


@dataclass
class StepResult:
    played: bool
    draw_index: int
    next_draw_index: int
    ledger_entry: dict | None
    balances: dict[str, float]
    balance_after_rd: float
    lifetime: dict[str, Any]
    cost_rd: float
    prizes_rd: float
    stopped_reason: str | None
    can_continue: bool


def _validate_config(cfg: BankrollSimConfig) -> None:
    if not cfg.strategy_ids:
        raise ValueError("strategy_ids must not be empty")
    unknown = set(cfg.strategy_ids) - VALID_STRATEGY_IDS
    if unknown:
        raise ValueError(f"Unknown strategy ids: {sorted(unknown)}")
    if cfg.initial_credits_rd < TICKET_PRICE_RD:
        raise ValueError(
            f"initial_credits_rd must be at least RD${TICKET_PRICE_RD:.0f}"
        )
    if cfg.max_draws is not None and cfg.max_draws < 1:
        raise ValueError("max_draws must be positive when set")


def _cost_for_draw(cfg: BankrollSimConfig, active_ids: list[str]) -> float:
    return len(active_ids) * TICKET_PRICE_RD


def _init_balances(cfg: BankrollSimConfig) -> dict[str, float]:
    if cfg.share_bankroll:
        return {"__shared__": float(cfg.initial_credits_rd)}
    return {sid: float(cfg.initial_credits_rd) for sid in cfg.strategy_ids}


def balances_from_dict(
    cfg: BankrollSimConfig, data: dict[str, float] | None
) -> dict[str, float]:
    if data:
        return {k: float(v) for k, v in data.items()}
    return _init_balances(cfg)


def _active_strategy_ids(
    cfg: BankrollSimConfig, balances: dict[str, float]
) -> list[str]:
    if cfg.share_bankroll:
        return list(cfg.strategy_ids)
    return [sid for sid in cfg.strategy_ids if balances.get(sid, 0) >= TICKET_PRICE_RD]


def _get_spendable(
    balances: dict[str, float], cfg: BankrollSimConfig, active_ids: list[str]
) -> bool:
    if not active_ids:
        return False
    if cfg.share_bankroll:
        return balances.get("__shared__", 0) >= _cost_for_draw(cfg, active_ids)
    return all(balances.get(sid, 0) >= TICKET_PRICE_RD for sid in active_ids)


def _deduct_cost(
    balances: dict[str, float], cfg: BankrollSimConfig, active_ids: list[str]
) -> float:
    if cfg.share_bankroll:
        cost = _cost_for_draw(cfg, active_ids)
        balances["__shared__"] = balances.get("__shared__", 0) - cost
        return cost
    cost = 0.0
    for sid in active_ids:
        balances[sid] = balances.get(sid, 0) - TICKET_PRICE_RD
        cost += TICKET_PRICE_RD
    return cost


def _credit_prizes(
    balances: dict[str, float],
    cfg: BankrollSimConfig,
    prizes_by_strategy: dict[str, float],
) -> float:
    total = 0.0
    if cfg.share_bankroll:
        for prize in prizes_by_strategy.values():
            balances["__shared__"] = balances.get("__shared__", 0) + prize
            total += prize
        return total
    for sid, prize in prizes_by_strategy.items():
        balances[sid] = balances.get(sid, 0) + prize
        total += prize
    return total


def _balance_snapshot(balances: dict[str, float], cfg: BankrollSimConfig) -> float:
    if cfg.share_bankroll:
        return float(balances.get("__shared__", 0))
    return float(sum(balances.get(sid, 0) for sid in cfg.strategy_ids))


def load_historical_data() -> tuple[list[tuple[str, int, list[int]]], list[list[int]]]:
    global _HISTORICAL_CACHE
    if _HISTORICAL_CACHE is not None:
        return _HISTORICAL_CACHE["labeled"], _HISTORICAL_CACHE["draws"]
    repo = HistoricalRepository()
    labeled = repo.fetch_chronological_labeled()
    draws = [row[2] for row in labeled]
    _HISTORICAL_CACHE = {"labeled": labeled, "draws": draws}
    return labeled, draws


def clear_historical_cache() -> None:
    global _HISTORICAL_CACHE
    _HISTORICAL_CACHE = None


def get_historical_bounds(min_train: int = 50) -> dict[str, Any]:
    labeled, _ = load_historical_data()
    n = len(labeled)
    if n < min_train + 1:
        raise ValueError(
            f"Need at least {min_train + 1} real draws; have {n}. Sync LEIDSA first."
        )
    return {
        "min_train": min_train,
        "n_draws": n,
        "first_play_index": min_train,
        "last_play_index": n - 1,
    }


def play_one_draw(
    draw_index: int,
    *,
    draws: list[list[int]],
    labeled: list[tuple[str, int, list[int]]],
    cfg: BankrollSimConfig,
    balances: dict[str, float],
    per_hits: dict[str, dict[int, int]] | None = None,
) -> tuple[dict | None, dict[str, float], float, float, str | None]:
    """
    Un sorteo: gasto → premios → saldo.
    Retorna (ledger_entry|None, balances, cost, prizes, stopped_reason).
    """
    window = max(cfg.min_train, cfg.window)
    if draw_index < cfg.min_train or draw_index >= len(draws):
        return None, balances, 0.0, 0.0, "draw_index_out_of_range"

    active_ids = _active_strategy_ids(cfg, balances)
    if not active_ids:
        return None, balances, 0.0, 0.0, "all_strategies_broke"

    if not _get_spendable(balances, cfg, active_ids):
        return None, balances, 0.0, 0.0, "insufficient_credits"

    train = draws[max(0, draw_index - window) : draw_index]
    fecha, sesion, _ = labeled[draw_index]
    cost_rd = _deduct_cost(balances, cfg, active_ids)

    plays: list[dict] = []
    prizes_by_strategy: dict[str, float] = {}
    draw_prizes = 0.0

    for sid in active_ids:
        picks = build_picks(sid, draws[:draw_index], train)
        hits, matched = count_hits(picks, draws[draw_index])
        prize = float(PRIZE_TABLE_RD.get(hits, 0.0))
        prizes_by_strategy[sid] = prize
        draw_prizes += prize
        if per_hits is not None:
            per_hits.setdefault(sid, {k: 0 for k in range(11)})
            per_hits[sid][hits] = per_hits[sid].get(hits, 0) + 1
        plays.append(
            {
                "strategy_id": sid,
                "picks": picks,
                "hits": hits,
                "matched": matched,
                "prize_rd": prize,
                "cost_rd": TICKET_PRICE_RD if not cfg.share_bankroll else None,
            }
        )

    _credit_prizes(balances, cfg, prizes_by_strategy)
    bal_after = _balance_snapshot(balances, cfg)
    entry = {
        "draw_index": draw_index,
        "fecha_emision": fecha,
        "sesion": sesion,
        "cost_rd": round(cost_rd, 2),
        "prizes_rd": round(draw_prizes, 2),
        "net_rd": round(draw_prizes - cost_rd, 2),
        "balance_after_rd": round(bal_after, 2),
        "plays": plays,
    }
    return entry, balances, cost_rd, draw_prizes, None


def run_simulate_step(
    draw_index: int,
    *,
    cfg: BankrollSimConfig,
    balances: dict[str, float] | None = None,
    lifetime: dict[str, Any] | None = None,
) -> StepResult:
    _validate_config(cfg)
    labeled, draws = load_historical_data()
    bounds = get_historical_bounds(cfg.min_train)
    bal = balances_from_dict(cfg, balances)
    life = lifetime_from_dict(lifetime)

    if draw_index > bounds["last_play_index"]:
        return StepResult(
            played=False,
            draw_index=draw_index,
            next_draw_index=draw_index,
            ledger_entry=None,
            balances=bal,
            balance_after_rd=_balance_snapshot(bal, cfg),
            lifetime=life,
            cost_rd=0.0,
            prizes_rd=0.0,
            stopped_reason="end_of_history",
            can_continue=False,
        )

    entry, bal, cost, prizes, reason = play_one_draw(
        draw_index, draws=draws, labeled=labeled, cfg=cfg, balances=bal
    )

    if entry is None:
        next_idx = draw_index + 1 if not cfg.stop_on_broke else draw_index
        can = next_idx <= bounds["last_play_index"]
        return StepResult(
            played=False,
            draw_index=draw_index,
            next_draw_index=next_idx,
            ledger_entry=None,
            balances=bal,
            balance_after_rd=_balance_snapshot(bal, cfg),
            lifetime=life,
            cost_rd=0.0,
            prizes_rd=0.0,
            stopped_reason=reason,
            can_continue=can,
        )

    life = apply_draw_to_lifetime(life, cost, prizes, draw_index)
    next_idx = draw_index + 1
    can = next_idx <= bounds["last_play_index"]
    if can and cfg.stop_on_broke:
        peek_active = _active_strategy_ids(cfg, bal)
        if not peek_active or not _get_spendable(cfg=cfg, balances=bal, active_ids=peek_active):
            can = False
            if not reason:
                reason = (
                    "insufficient_credits"
                    if peek_active
                    else "all_strategies_broke"
                )

    return StepResult(
        played=True,
        draw_index=draw_index,
        next_draw_index=next_idx,
        ledger_entry=entry,
        balances=bal,
        balance_after_rd=_balance_snapshot(bal, cfg),
        lifetime=life,
        cost_rd=cost,
        prizes_rd=prizes,
        stopped_reason=reason if not can else None,
        can_continue=can,
    )


def step_to_dict(step: StepResult) -> dict[str, Any]:
    return {
        "played": step.played,
        "draw_index": step.draw_index,
        "next_draw_index": step.next_draw_index,
        "ledger_entry": step.ledger_entry,
        "balances": step.balances,
        "balance_after_rd": round(step.balance_after_rd, 2),
        "lifetime": step.lifetime,
        "cost_rd": round(step.cost_rd, 2),
        "prizes_rd": round(step.prizes_rd, 2),
        "stopped_reason": step.stopped_reason,
        "can_continue": step.can_continue,
        "ticket_price_rd": TICKET_PRICE_RD,
    }


def run_bankroll_simulation(cfg: BankrollSimConfig) -> BankrollSimResult:
    _validate_config(cfg)
    labeled, draws = load_historical_data()
    if len(draws) < cfg.min_train + 1:
        raise ValueError(
            f"Need at least {cfg.min_train + 1} real draws; have {len(draws)}. Sync LEIDSA first."
        )

    window = max(cfg.min_train, cfg.window)
    balances = _init_balances(cfg)
    per_hits: dict[str, dict[int, int]] = {
        sid: {k: 0 for k in range(11)} for sid in cfg.strategy_ids
    }
    ledger_full: list[dict] = []
    balance_curve: list[dict] = []
    lifetime = _empty_lifetime()
    stopped_reason: str | None = None
    peak_balance = _balance_snapshot(balances, cfg)
    min_balance = peak_balance
    max_drawdown = 0.0

    indices = range(cfg.min_train, len(draws))
    if cfg.max_draws is not None:
        indices = range(cfg.min_train, min(len(draws), cfg.min_train + cfg.max_draws))

    for i in indices:
        entry, balances, cost_rd, draw_prizes, reason = play_one_draw(
            i,
            draws=draws,
            labeled=labeled,
            cfg=cfg,
            balances=balances,
            per_hits=per_hits,
        )
        if entry is None:
            stopped_reason = reason
            break
        lifetime = apply_draw_to_lifetime(lifetime, cost_rd, draw_prizes, i)
        bal_after = entry["balance_after_rd"]
        peak_balance = max(peak_balance, bal_after)
        min_balance = min(min_balance, bal_after)
        max_drawdown = max(max_drawdown, peak_balance - bal_after)
        ledger_full.append(entry)
        balance_curve.append({"draw_index": i, "balance_rd": bal_after})

    final_balance = _balance_snapshot(balances, cfg)
    net_profit = lifetime["net_profit_rd"]
    total_cost = lifetime["total_cost_rd"]
    roi_pct = (net_profit / total_cost * 100.0) if total_cost > 0 else 0.0

    per_strategy: list[dict] = []
    for sid in cfg.strategy_ids:
        n_tests = sum(per_hits[sid].values())
        cost_s, prizes_s, breakdown = _finance_from_histogram(per_hits[sid], n_tests)
        per_strategy.append(
            {
                "strategy_id": sid,
                "n_tests": n_tests,
                "total_cost_rd": round(cost_s, 2),
                "total_prizes_rd": round(prizes_s, 2),
                "net_profit_rd": round(prizes_s - cost_s, 2),
                "final_balance_rd": round(
                    balances.get("__shared__", balances.get(sid, 0))
                    if cfg.share_bankroll
                    else balances.get(sid, 0),
                    2,
                ),
                "hits_histogram": per_hits[sid],
                "prize_breakdown": breakdown,
            }
        )

    limit = max(1, cfg.ledger_limit)
    ledger_truncated = len(ledger_full) > limit
    ledger = ledger_full[-limit:] if ledger_truncated else ledger_full

    return BankrollSimResult(
        initial_credits_rd=cfg.initial_credits_rd,
        share_bankroll=cfg.share_bankroll,
        strategy_ids=list(cfg.strategy_ids),
        window=window,
        min_train=cfg.min_train,
        ticket_price_rd=TICKET_PRICE_RD,
        n_draws_played=int(lifetime["n_draws_played"]),
        total_cost_rd=round(total_cost, 2),
        total_prizes_rd=round(lifetime["total_prizes_rd"], 2),
        net_profit_rd=round(net_profit, 2),
        final_balance_rd=round(final_balance, 2),
        min_balance_rd=round(min_balance, 2),
        max_drawdown_rd=round(max_drawdown, 2),
        roi_pct=round(roi_pct, 2),
        stopped_reason=stopped_reason,
        per_strategy=per_strategy,
        balance_curve=balance_curve,
        ledger=ledger,
        ledger_truncated=ledger_truncated,
        lifetime=lifetime,
        disclaimer=(
            "Simulación sobre histórico LEIDSA; créditos ficticios. "
            "No implica ventaja en sorteos futuros."
        ),
    )


def bankroll_to_dict(result: BankrollSimResult) -> dict:
    mode = "shared" if result.share_bankroll else "per_strategy"
    return {
        "initial_credits_rd": result.initial_credits_rd,
        "share_bankroll": result.share_bankroll,
        "bankroll_mode": mode,
        "strategy_ids": result.strategy_ids,
        "window": result.window,
        "min_train": result.min_train,
        "ticket_price_rd": result.ticket_price_rd,
        "n_draws_played": result.n_draws_played,
        "total_cost_rd": result.total_cost_rd,
        "total_prizes_rd": result.total_prizes_rd,
        "net_profit_rd": result.net_profit_rd,
        "final_balance_rd": result.final_balance_rd,
        "min_balance_rd": result.min_balance_rd,
        "max_drawdown_rd": result.max_drawdown_rd,
        "roi_pct": result.roi_pct,
        "stopped_reason": result.stopped_reason,
        "per_strategy": result.per_strategy,
        "balance_curve": result.balance_curve,
        "ledger": result.ledger,
        "ledger_truncated": result.ledger_truncated,
        "lifetime": result.lifetime,
        "finance_note": (
            f"Modo {mode}: por sorteo primero gasto "
            f"({'N×' if result.share_bankroll else ''}RD${result.ticket_price_rd:.0f}), "
            "luego premios, luego saldo."
        ),
        "disclaimer": result.disclaimer,
    }
