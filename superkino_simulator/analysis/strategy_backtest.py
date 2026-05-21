"""Backtest walk-forward de estrategias — solo vectores_historicos (LEIDSA)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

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

HORIZON_CATALOG: list[dict[str, Any]] = [
    {"id": "full", "label": "Histórico completo", "lookback_days": None},
    {"id": "days_360", "label": "Últimos 360 días", "lookback_days": 360},
    {"id": "days_30", "label": "Últimos 30 días", "lookback_days": 30},
]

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
    total_hits: int
    max_hits: int
    plays_ge_5: int
    plays_ge_6: int
    plays_ge_7: int
    rate_ge_6: float
    roi_pct: float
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


def _parse_draw_date(fecha: str) -> date:
    return date.fromisoformat(str(fecha)[:10])


def filter_labeled_by_days(
    labeled: list[tuple[str, int, list[int]]],
    lookback_days: int | None,
) -> list[tuple[str, int, list[int]]]:
    if lookback_days is None or not labeled:
        return labeled
    latest = _parse_draw_date(labeled[-1][0])
    cutoff = latest - timedelta(days=lookback_days)
    return [row for row in labeled if _parse_draw_date(row[0]) >= cutoff]


def load_draws_for_horizon(
    lookback_days: int | None,
) -> tuple[list[list[int]], list[tuple[str, int, list[int]]]]:
    repo = HistoricalRepository()
    labeled = filter_labeled_by_days(repo.fetch_chronological_labeled(), lookback_days)
    draws = [nums for _, _, nums in labeled]
    return draws, labeled


def _min_train_for_horizon(n_draws: int, lookback_days: int | None) -> int:
    if lookback_days == 30:
        return max(5, min(15, n_draws - 2))
    if lookback_days == 360:
        return max(15, min(50, n_draws // 5))
    return 50 if n_draws >= 55 else max(5, min(50, n_draws - 5))


def run_backtest(
    strategy_id: str,
    *,
    window: int = 200,
    min_train: int = 50,
    draws: list[list[int]] | None = None,
) -> BacktestResult:
    if strategy_id not in {s["id"] for s in STRATEGY_CATALOG}:
        raise ValueError(f"Unknown strategy: {strategy_id}")

    if draws is None:
        draws, _ = load_draws_for_horizon(None)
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

    n_tests = len(hits_list)
    mean_hits = float(np.mean(hits_list)) if n_tests else 0.0
    mean_profit = float(np.mean(profit_list)) if n_tests else 0.0
    total_cost, total_prizes, breakdown = _finance_from_histogram(hist, n_tests)
    net_profit = total_prizes - total_cost
    total_hits = int(sum(hits_list))
    max_hits = int(max(hits_list)) if hits_list else 0
    plays_ge_5 = sum(1 for h in hits_list if h >= 5)
    plays_ge_6 = sum(1 for h in hits_list if h >= 6)
    plays_ge_7 = sum(1 for h in hits_list if h >= 7)
    rate_ge_6 = plays_ge_6 / n_tests if n_tests else 0.0
    roi_pct = (net_profit / total_cost * 100.0) if total_cost > 0 else 0.0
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
        n_tests=n_tests,
        ticket_price_rd=TICKET_PRICE_RD,
        total_cost_rd=total_cost,
        total_prizes_rd=total_prizes,
        net_profit_rd=net_profit,
        mean_hits=mean_hits,
        mean_profit_rd=mean_profit,
        total_hits=total_hits,
        max_hits=max_hits,
        plays_ge_5=plays_ge_5,
        plays_ge_6=plays_ge_6,
        plays_ge_7=plays_ge_7,
        rate_ge_6=rate_ge_6,
        roi_pct=roi_pct,
        theoretical_mean_hits=THEORETICAL_MEAN_HITS,
        theoretical_ev_rd=THEORETICAL_EV_RD,
        hits_histogram=hist,
        prize_breakdown=breakdown,
        ttest_p_value=t_p,
        vs_theoretical_hits=verdict,
        bonferroni_alpha=0.05 / len(STRATEGY_CATALOG),
    )


def run_all_backtests(
    *,
    window: int = 200,
    min_train: int = 50,
    draws: list[list[int]] | None = None,
) -> list[BacktestResult]:
    results: list[BacktestResult] = []
    for entry in STRATEGY_CATALOG:
        results.append(
            run_backtest(
                entry["id"],
                window=window,
                min_train=min_train,
                draws=draws,
            )
        )
    return results


def catalog() -> list[dict[str, str]]:
    return list(STRATEGY_CATALOG)


def horizon_catalog() -> list[dict[str, Any]]:
    return list(HORIZON_CATALOG)


def suggest_next_draw(
    *,
    window: int | None = None,
    min_train: int = 50,
    featured_strategy_id: str | None = None,
    featured_reason: str = "best_rate_ge_6",
    lookback_days: int | None = None,
    draws: list[list[int]] | None = None,
    labeled: list[tuple[str, int, list[int]]] | None = None,
) -> dict[str, Any]:
    """
    Ticket sugerido para el próximo sorteo real: misma lógica walk-forward que el
    backtest, usando histórico LEIDSA (completo o recorte por días).
    """
    if draws is None or labeled is None:
        draws, labeled = load_draws_for_horizon(lookback_days)
    min_train = _min_train_for_horizon(len(draws), lookback_days)
    max_window = min(2000, max(min_train, len(draws) - min_train))
    effective_window = max_window if window is None else min(
        max(min_train, int(window)), max_window
    )

    if len(draws) < min_train:
        raise ValueError(
            f"Need at least {min_train} real draws; have {len(draws)}. Sync LEIDSA first."
        )

    train = draws[-effective_window:] if effective_window else draws
    last_labeled = labeled[-1] if labeled else None

    strategies_out: list[dict[str, Any]] = []
    for entry in STRATEGY_CATALOG:
        picks = build_picks(entry["id"], draws, train)
        strategies_out.append(
            {
                "strategy_id": entry["id"],
                "name": entry["name"],
                "desc": entry["desc"],
                "picks": picks,
            }
        )

    featured = featured_strategy_id
    featured_row = next(
        (s for s in strategies_out if s["strategy_id"] == featured), None
    )
    if featured_row is None and strategies_out:
        featured = strategies_out[0]["strategy_id"]
        featured_row = strategies_out[0]
        featured_reason = "default"

    return {
        "lookback_days": lookback_days,
        "window": effective_window,
        "min_train": min_train,
        "reference_last_draw": {
            "date": last_labeled[0] if last_labeled else None,
            "session": last_labeled[1] if last_labeled else None,
            "numbers": last_labeled[2] if last_labeled else None,
        },
        "featured_strategy_id": featured,
        "featured_reason": featured_reason,
        "featured_picks": featured_row["picks"] if featured_row else [],
        "strategies": strategies_out,
        "disclaimer": (
            "Sugerencia determinística a partir del histórico LEIDSA; no sustituye el "
            "azar del próximo sorteo ni garantiza ≥6 aciertos."
        ),
    }


def get_backtest_bounds(*, min_train: int = 50) -> dict[str, Any]:
    """Límites por horizonte (completo, 360 d, 30 d)."""
    repo = HistoricalRepository()
    labeled_all = repo.fetch_chronological_labeled()
    horizons: list[dict[str, Any]] = []
    for entry in HORIZON_CATALOG:
        labeled = filter_labeled_by_days(labeled_all, entry["lookback_days"])
        n = len(labeled)
        mt = _min_train_for_horizon(n, entry["lookback_days"])
        max_window = min(2000, max(mt, n - mt)) if n > mt else 0
        horizons.append(
            {
                "id": entry["id"],
                "label": entry["label"],
                "lookback_days": entry["lookback_days"],
                "n_draws": n,
                "min_train": mt,
                "max_window": max_window,
                "default_window": max_window,
                "n_tests_at_max_window": max(0, n - mt),
                "earliest": labeled[0][0] if labeled else None,
                "latest": labeled[-1][0] if labeled else None,
                "ready": n >= mt + 1,
            }
        )
    full = next(h for h in horizons if h["id"] == "full")
    if not full["ready"]:
        raise ValueError(
            f"Need at least {full['min_train'] + 1} real draws; have {full['n_draws']}. "
            "Sync LEIDSA first."
        )
    return {
        "horizons": horizons,
        "horizon_catalog": horizon_catalog(),
        "min_train": full["min_train"],
        "n_draws": full["n_draws"],
        "n_tests_at_max_window": full["n_tests_at_max_window"],
        "max_window": full["max_window"],
        "default_window": full["default_window"],
        "earliest": full["earliest"],
        "latest": full["latest"],
    }


def run_analysis_bundle(
    *,
    horizon_id: str,
    lookback_days: int | None = None,
    window: int | None = None,
) -> dict[str, Any]:
    """Backtest 9 estrategias + rankings + sugerencia próximo sorteo para un horizonte."""
    entry = next((h for h in HORIZON_CATALOG if h["id"] == horizon_id), None)
    if entry is None:
        raise ValueError(f"Unknown horizon: {horizon_id}")
    if lookback_days is None:
        lookback_days = entry["lookback_days"]

    draws, labeled = load_draws_for_horizon(lookback_days)
    n = len(draws)
    min_train = _min_train_for_horizon(n, lookback_days)
    if n < min_train + 1:
        raise ValueError(
            f"[{entry['label']}] Se necesitan al menos {min_train + 1} sorteos; hay {n}."
        )
    max_window = min(2000, max(min_train, n - min_train))
    effective_window = max_window if window is None else min(
        max(min_train, int(window)), max_window
    )

    results = run_all_backtests(
        window=effective_window,
        min_train=min_train,
        draws=draws,
    )
    rows = [backtest_to_dict(r) for r in results]
    rankings = build_rankings(rows)
    featured_id = rankings.get("best_rate_ge_6", {}).get("strategy_id")
    next_draw = suggest_next_draw(
        window=effective_window,
        min_train=min_train,
        featured_strategy_id=featured_id,
        featured_reason="best_rate_ge_6",
        lookback_days=lookback_days,
        draws=draws,
        labeled=labeled,
    )
    earliest = labeled[0][0] if labeled else None
    latest = labeled[-1][0] if labeled else None
    n_tests = rows[0]["n_tests"] if rows else 0
    return {
        "horizon_id": horizon_id,
        "label": entry["label"],
        "lookback_days": lookback_days,
        "window": effective_window,
        "min_train": min_train,
        "n_tests_per_strategy": n_tests,
        "ticket_price_rd": TICKET_PRICE_RD,
        "theoretical_ev_per_test_rd": THEORETICAL_EV_RD,
        "draw_range": {
            "earliest": earliest,
            "latest": latest,
            "n_draws": n,
        },
        "strategies": rows,
        "rankings": rankings,
        "best_net_profit_id": rankings["best_net_profit"]["strategy_id"],
        "next_draw": next_draw,
        "disclaimer": (
            "Backtest walk-forward sobre histórico LEIDSA; patrones pasados "
            "no garantizan ventaja en sorteos futuros."
        ),
    }


def run_all_horizons(*, window: int | None = None) -> dict[str, Any]:
    """Tres análisis independientes: histórico completo, 360 d y 30 d."""
    bundles: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for entry in HORIZON_CATALOG:
        w = window if entry["id"] == "full" else None
        try:
            bundles[entry["id"]] = run_analysis_bundle(
                horizon_id=entry["id"],
                lookback_days=entry["lookback_days"],
                window=w,
            )
        except ValueError as exc:
            errors[entry["id"]] = str(exc)
            bundles[entry["id"]] = {
                "horizon_id": entry["id"],
                "label": entry["label"],
                "lookback_days": entry["lookback_days"],
                "error": str(exc),
            }
    primary = bundles.get("full") or {}
    return {
        "horizons": bundles,
        "horizon_catalog": horizon_catalog(),
        "errors": errors,
        "window": primary.get("window"),
        "min_train": primary.get("min_train"),
        "n_tests_per_strategy": primary.get("n_tests_per_strategy"),
        "ticket_price_rd": TICKET_PRICE_RD,
        "theoretical_ev_per_test_rd": THEORETICAL_EV_RD,
        "draw_range": primary.get("draw_range"),
        "strategies": primary.get("strategies", []),
        "rankings": primary.get("rankings", {}),
        "best_net_profit_id": primary.get("best_net_profit_id"),
        "next_draw": primary.get("next_draw"),
        "disclaimer": primary.get("disclaimer"),
    }


def _rank_entry(rows: list[dict], key: str, *, reverse: bool = True) -> dict[str, Any]:
    if not rows:
        return {"strategy_id": None, "value": None}
    best = max(rows, key=lambda r: r[key]) if reverse else min(rows, key=lambda r: r[key])
    return {"strategy_id": best["strategy_id"], "value": best[key]}


def build_rankings(rows: list[dict]) -> dict[str, dict[str, Any]]:
    """Ganadores por dimensión (9 estrategias)."""
    return {
        "best_total_hits": _rank_entry(rows, "total_hits"),
        "best_max_hits": _rank_entry(rows, "max_hits"),
        "best_total_prizes": _rank_entry(rows, "total_prizes_rd"),
        "worst_total_prizes": _rank_entry(rows, "total_prizes_rd", reverse=False),
        "best_net_profit": _rank_entry(rows, "net_profit_rd"),
        "worst_net_profit": _rank_entry(rows, "net_profit_rd", reverse=False),
        "best_mean_hits": _rank_entry(rows, "mean_hits"),
        "best_plays_ge_6": _rank_entry(rows, "plays_ge_6"),
        "best_rate_ge_6": _rank_entry(rows, "rate_ge_6"),
        "best_roi_pct": _rank_entry(rows, "roi_pct"),
        "worst_roi_pct": _rank_entry(rows, "roi_pct", reverse=False),
    }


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
        "total_hits": result.total_hits,
        "max_hits": result.max_hits,
        "plays_ge_5": result.plays_ge_5,
        "plays_ge_6": result.plays_ge_6,
        "plays_ge_7": result.plays_ge_7,
        "rate_ge_6": round(result.rate_ge_6, 6),
        "roi_pct": round(result.roi_pct, 4),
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
