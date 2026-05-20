"""Backtest walk-forward de estrategias — solo vectores_historicos (LEIDSA)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import stats

from superkino_simulator import config
from superkino_simulator.game.prizes import PRIZE_TABLE_RD, TICKET_PRICE_RD
from superkino_simulator.game.ticket import count_hits, theoretical_distribution
from superkino_simulator.persistence.historical_repository import HistoricalRepository

PRIMES = {
    2,
    3,
    5,
    7,
    11,
    13,
    17,
    19,
    23,
    29,
    31,
    37,
    41,
    43,
    47,
    53,
    59,
    61,
    67,
    71,
    73,
    79,
}

STRATEGY_CATALOG: list[dict[str, str]] = [
    {"id": "uniform_baseline", "name": "Referencia 1–10", "desc": "Ticket fijo 1..10 (línea base)."},
    {"id": "hot_frequency", "name": "Frecuencia caliente", "desc": "Top 10 más salidos en ventana."},
    {"id": "cold_overdue", "name": "Rezagados", "desc": "10 menos frecuentes en ventana."},
    {"id": "decile_41_50", "name": "Decil 41–50", "desc": "Top frecuencia en rango medio."},
    {"id": "decile_edges", "name": "Extremos", "desc": "Top en 1–10 y 71–80."},
    {"id": "odd_even_balance", "name": "Paridad balanceada", "desc": "5 impares + 5 pares (calientes)."},
    {"id": "prime_bias", "name": "Primos", "desc": "Top primos por frecuencia."},
    {"id": "last_draw_overlap", "name": "Overlap anterior", "desc": "Números del sorteo previo + relleno."},
    {
        "id": "consecutive_pair_affinity",
        "name": "Afinidad de pares",
        "desc": "Números con más co-apariciones en ventana.",
    },
]

THEORETICAL_MEAN_HITS = sum(
    k * theoretical_distribution()[k] for k in range(config.PICK_COUNT + 1)
)
THEORETICAL_EV_RD = (
    sum(theoretical_distribution()[k] * PRIZE_TABLE_RD.get(k, 0.0) for k in range(11))
    - TICKET_PRICE_RD
)


@dataclass
class BacktestResult:
    strategy_id: str
    window: int
    n_tests: int
    ticket_price_rd: float
    total_cost_rd: float
    total_prizes_rd: float
    net_profit_rd: float
    mean_hits: float
    mean_profit_rd: float
    theoretical_mean_hits: float
    theoretical_ev_rd: float
    hits_histogram: dict[int, int]
    prize_breakdown: list[dict]
    ttest_p_value: float | None
    vs_theoretical_hits: str
    bonferroni_alpha: float


def _finance_from_histogram(hist: dict[int, int], n_tests: int) -> tuple[float, float, list[dict]]:
    """Gasto = n_tests × ticket; premios = Σ count[k] × premio(k); neto = premios − gasto."""
    total_cost = float(n_tests) * TICKET_PRICE_RD
    breakdown: list[dict] = []
    total_prizes = 0.0
    for hits in range(config.PICK_COUNT + 1):
        count = int(hist.get(hits, 0))
        if count <= 0:
            continue
        prize_each = float(PRIZE_TABLE_RD.get(hits, 0.0))
        subtotal = prize_each * count
        total_prizes += subtotal
        breakdown.append(
            {
                "hits": hits,
                "count": count,
                "prize_rd_each": prize_each,
                "subtotal_rd": round(subtotal, 2),
            }
        )
    return total_cost, total_prizes, breakdown


def _window_freq(draws: list[list[int]]) -> dict[int, int]:
    freq: dict[int, int] = {}
    for draw in draws:
        for n in draw:
            freq[n] = freq.get(n, 0) + 1
    return freq


def _top_by_freq(freq: dict[int, int], pool: set[int], k: int = config.PICK_COUNT) -> list[int]:
    ranked = sorted(pool, key=lambda n: (-freq.get(n, 0), n))
    return sorted(ranked[:k])


def _fill_to_ten(picks: list[int], freq: dict[int, int]) -> list[int]:
    seen = set(picks)
    if len(seen) >= config.PICK_COUNT:
        return sorted(list(seen))[: config.PICK_COUNT]
    extras = _top_by_freq(freq, set(range(config.NUMBER_MIN, config.NUMBER_MAX + 1)) - seen)
    for n in extras:
        if n not in seen:
            seen.add(n)
        if len(seen) >= config.PICK_COUNT:
            break
    return sorted(seen)[: config.PICK_COUNT]


def build_picks(strategy_id: str, history: list[list[int]], window: list[list[int]]) -> list[int]:
    freq = _window_freq(window)
    all_nums = set(range(config.NUMBER_MIN, config.NUMBER_MAX + 1))

    if strategy_id == "uniform_baseline":
        return list(range(1, config.PICK_COUNT + 1))

    if strategy_id == "hot_frequency":
        return _top_by_freq(freq, all_nums)

    if strategy_id == "cold_overdue":
        ranked = sorted(all_nums, key=lambda n: (freq.get(n, 0), n))
        return sorted(ranked[: config.PICK_COUNT])

    if strategy_id == "decile_41_50":
        pool = {n for n in all_nums if 41 <= n <= 50}
        return _fill_to_ten(_top_by_freq(freq, pool), freq)

    if strategy_id == "decile_edges":
        pool = {n for n in all_nums if n <= 10 or n >= 71}
        return _fill_to_ten(_top_by_freq(freq, pool), freq)

    if strategy_id == "odd_even_balance":
        odds = {n for n in all_nums if n % 2 == 1}
        evens = {n for n in all_nums if n % 2 == 0}
        picks = _top_by_freq(freq, odds, 5) + _top_by_freq(freq, evens, 5)
        return _fill_to_ten(picks, freq)

    if strategy_id == "prime_bias":
        return _fill_to_ten(_top_by_freq(freq, PRIMES), freq)

    if strategy_id == "last_draw_overlap":
        if not history:
            return _top_by_freq(freq, all_nums)
        prev = set(history[-1])
        return _fill_to_ten(sorted(prev), freq)

    if strategy_id == "consecutive_pair_affinity":
        scores: dict[int, float] = {n: 0.0 for n in all_nums}
        for draw in window:
            s = set(draw)
            for a in draw:
                for b in draw:
                    if a < b and b in s:
                        scores[a] += 1
                        scores[b] += 1
        ranked = sorted(all_nums, key=lambda n: (-scores[n], -freq.get(n, 0), n))
        return sorted(ranked[: config.PICK_COUNT])

    raise ValueError(f"Unknown strategy: {strategy_id}")


def run_backtest(
    strategy_id: str,
    *,
    window: int = 200,
    min_train: int = 50,
) -> BacktestResult:
    if strategy_id not in {s["id"] for s in STRATEGY_CATALOG}:
        raise ValueError(f"Unknown strategy: {strategy_id}")

    repo = HistoricalRepository()
    draws = repo.fetch_chronological()
    if len(draws) < min_train + 1:
        raise ValueError(
            f"Need at least {min_train + 1} real draws; have {len(draws)}. Sync LEIDSA first."
        )

    window = max(min_train, window)
    hits_list: list[int] = []
    profit_list: list[float] = []
    hist: dict[int, int] = {k: 0 for k in range(config.PICK_COUNT + 1)}

    for i in range(min_train, len(draws)):
        train = draws[max(0, i - window) : i]
        picks = build_picks(strategy_id, draws[:i], train)
        hits, _ = count_hits(picks, draws[i])
        hits_list.append(hits)
        hist[hits] = hist.get(hits, 0) + 1
        profit_list.append(PRIZE_TABLE_RD.get(hits, 0.0) - TICKET_PRICE_RD)

    mean_hits = float(np.mean(hits_list))
    mean_profit = float(np.mean(profit_list))
    total_cost, total_prizes, breakdown = _finance_from_histogram(hist, len(hits_list))
    net_profit = total_prizes - total_cost
    t_p: float | None = None
    verdict = "inconclusive"
    if len(hits_list) >= 30:
        t_res = stats.ttest_1samp(hits_list, popmean=THEORETICAL_MEAN_HITS)
        t_p = float(t_res.pvalue)
        alpha = 0.05 / len(STRATEGY_CATALOG)
        if t_p < alpha:
            verdict = "differs_from_null" if abs(mean_hits - THEORETICAL_MEAN_HITS) > 0.05 else "inconclusive"
        else:
            verdict = "consistent_with_null"

    return BacktestResult(
        strategy_id=strategy_id,
        window=window,
        n_tests=len(hits_list),
        ticket_price_rd=TICKET_PRICE_RD,
        total_cost_rd=total_cost,
        total_prizes_rd=total_prizes,
        net_profit_rd=net_profit,
        mean_hits=mean_hits,
        mean_profit_rd=mean_profit,
        theoretical_mean_hits=THEORETICAL_MEAN_HITS,
        theoretical_ev_rd=THEORETICAL_EV_RD,
        hits_histogram=hist,
        prize_breakdown=breakdown,
        ttest_p_value=t_p,
        vs_theoretical_hits=verdict,
        bonferroni_alpha=0.05 / len(STRATEGY_CATALOG),
    )


def run_all_backtests(*, window: int = 200, min_train: int = 50) -> list[BacktestResult]:
    results: list[BacktestResult] = []
    for entry in STRATEGY_CATALOG:
        results.append(
            run_backtest(entry["id"], window=window, min_train=min_train)
        )
    return results


def catalog() -> list[dict[str, str]]:
    return list(STRATEGY_CATALOG)


def backtest_to_dict(result: BacktestResult) -> dict:
    return {
        "strategy_id": result.strategy_id,
        "window": result.window,
        "n_tests": result.n_tests,
        "ticket_price_rd": result.ticket_price_rd,
        "total_cost_rd": round(result.total_cost_rd, 2),
        "total_prizes_rd": round(result.total_prizes_rd, 2),
        "net_profit_rd": round(result.net_profit_rd, 2),
        "mean_hits": round(result.mean_hits, 4),
        "mean_profit_rd": round(result.mean_profit_rd, 2),
        "theoretical_mean_hits": round(result.theoretical_mean_hits, 4),
        "theoretical_ev_rd": round(result.theoretical_ev_rd, 2),
        "theoretical_total_cost_rd": round(
            result.n_tests * result.ticket_price_rd, 2
        ),
        "theoretical_net_per_test_rd": round(result.theoretical_ev_rd, 2),
        "hits_histogram": result.hits_histogram,
        "prize_breakdown": result.prize_breakdown,
        "ttest_p_value": result.ttest_p_value,
        "vs_theoretical_hits": result.vs_theoretical_hits,
        "bonferroni_alpha": result.bonferroni_alpha,
        "finance_note": (
            f"Gasto = {result.n_tests} jugadas × RD${result.ticket_price_rd:.0f}; "
            f"premios = suma por tabla LEIDSA; neto = premios − gasto."
        ),
        "disclaimer": (
            "Backtest sobre histórico LEIDSA; no implica ventaja en sorteos futuros."
        ),
    }
