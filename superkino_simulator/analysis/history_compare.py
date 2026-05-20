"""Comparar frecuencias: histórico real vs gemelo FAST vs gemelo realista."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import stats

from superkino_simulator import config
from superkino_simulator.persistence.historical_repository import HistoricalRepository
from superkino_simulator.persistence.repository import DrawRepository


@dataclass
class HistoryComparison:
    real_draw_count: int
    simulator_draw_count: int
    numbers: list[dict]
    chi2_p_value: float | None
    chi2_passed: bool | None
    mean_abs_freq_delta: float
    sim_vs_historico_real: dict


@dataclass
class TripleHistoryComparison:
    real_draw_count: int
    fast_draw_count: int
    realistic_draw_count: int
    numbers: list[dict]
    pairs: dict


def _freq_vector(freq: dict[int, int], draws: int) -> np.ndarray:
    if draws <= 0:
        return np.zeros(config.NUMBER_MAX)
    vec = np.zeros(config.NUMBER_MAX, dtype=float)
    for n in range(config.NUMBER_MIN, config.NUMBER_MAX + 1):
        vec[n - 1] = freq.get(n, 0) / (draws * config.N_DRAWS)
    return vec


def _chi2_vs_reference(obs_freq: dict[int, int], obs_draws: int, ref_freq: dict[int, int], ref_draws: int) -> tuple[float | None, bool | None]:
    if obs_draws <= 0 or ref_draws <= 0:
        return None, None
    ref_obs = np.array(
        [ref_freq.get(n, 0) for n in range(config.NUMBER_MIN, config.NUMBER_MAX + 1)],
        dtype=float,
    )
    sim_obs = np.array(
        [obs_freq.get(n, 0) for n in range(config.NUMBER_MIN, config.NUMBER_MAX + 1)],
        dtype=float,
    )
    if ref_obs.sum() <= 0 or sim_obs.sum() <= 0:
        return None, None
    expected = ref_obs * (sim_obs.sum() / ref_obs.sum())
    _, chi2_p = stats.chisquare(sim_obs, f_exp=expected)
    chi2_ok = bool(chi2_p > config.CHI_SQUARE_ALPHA)
    return float(chi2_p), chi2_ok


def _frequency_map_for_profile(repo: DrawRepository, profile: str | None) -> tuple[dict[int, int], int]:
    if profile:
        count_sql = "SELECT COUNT(*) FROM draw_results WHERE physics_profile = %s"
        freq_sql = """
                SELECT n::int, COUNT(*)::bigint
                FROM draw_results, unnest(numbers) AS n
                WHERE physics_profile = %s
                GROUP BY n
                """
        params: tuple = (profile,)
    else:
        count_sql = "SELECT COUNT(*) FROM draw_results"
        freq_sql = """
                SELECT n::int, COUNT(*)::bigint
                FROM draw_results, unnest(numbers) AS n
                GROUP BY n
                """
        params = ()
    with repo._connect() as conn:
        with conn.cursor() as cur:
            cur.execute(count_sql, params)
            count = int(cur.fetchone()[0])
            cur.execute(freq_sql, params)
            rows = cur.fetchall()
    return {int(n): int(f) for n, f in rows}, count


def compare_histories() -> HistoryComparison:
    real_repo = HistoricalRepository()
    sim_repo = DrawRepository()
    real_count = real_repo.count()
    sim_freq, sim_count = _frequency_map_for_profile(sim_repo, profile=None)

    real_freq = real_repo.frequency_map()

    real_vec = _freq_vector(real_freq, real_count)
    sim_vec = _freq_vector(sim_freq, sim_count)

    rows: list[dict] = []
    for n in range(config.NUMBER_MIN, config.NUMBER_MAX + 1):
        r = real_freq.get(n, 0)
        s = sim_freq.get(n, 0)
        r_pct = (r / (real_count * config.N_DRAWS) * 100) if real_count else 0.0
        s_pct = (s / (sim_count * config.N_DRAWS) * 100) if sim_count else 0.0
        rows.append(
            {
                "numero": n,
                "real_count": r,
                "simulator_count": s,
                "real_pct": round(r_pct, 4),
                "simulator_pct": round(s_pct, 4),
                "delta_pct": round(s_pct - r_pct, 4),
            }
        )

    chi2_p, chi2_ok = _chi2_vs_reference(sim_freq, sim_count, real_freq, real_count)

    sim_struct = _structural_from_repo(sim_repo, table="draw_results", col="numbers")
    real_struct = _structural_from_repo(
        real_repo, table="vectores_historicos", col="matriz_numerica"
    )
    overlap_delta = sim_struct["overlap_mean"] - real_struct["overlap_mean"]
    gap_delta = sim_struct["max_gap_mean"] - real_struct["max_gap_mean"]
    odd_delta = sim_struct["odd_ratio"] - real_struct["odd_ratio"]

    return HistoryComparison(
        real_draw_count=real_count,
        simulator_draw_count=sim_count,
        numbers=rows,
        chi2_p_value=chi2_p,
        chi2_passed=chi2_ok,
        mean_abs_freq_delta=float(np.mean(np.abs(sim_vec - real_vec))),
        sim_vs_historico_real={
            "frequency": {
                "chi2_p_value": chi2_p,
                "chi2_passed": chi2_ok,
                "mean_abs_freq_delta": float(np.mean(np.abs(sim_vec - real_vec))),
            },
            "structural": {
                "real": real_struct,
                "simulator": sim_struct,
                "delta": {
                    "overlap_mean": float(overlap_delta),
                    "max_gap_mean": float(gap_delta),
                    "odd_ratio": float(odd_delta),
                },
            },
        },
    )


def compare_histories_triple() -> TripleHistoryComparison:
    real_repo = HistoricalRepository()
    sim_repo = DrawRepository()
    real_count = real_repo.count()
    real_freq = real_repo.frequency_map()
    fast_freq, fast_count = _frequency_map_for_profile(sim_repo, "fast")
    realist_freq, realist_count = _frequency_map_for_profile(sim_repo, "realistic")

    real_vec = _freq_vector(real_freq, real_count)
    fast_vec = _freq_vector(fast_freq, fast_count)
    realist_vec = _freq_vector(realist_freq, realist_count)

    rows: list[dict] = []
    for n in range(config.NUMBER_MIN, config.NUMBER_MAX + 1):
        r = real_freq.get(n, 0)
        f = fast_freq.get(n, 0)
        z = realist_freq.get(n, 0)
        denom_r = real_count * config.N_DRAWS
        denom_f = fast_count * config.N_DRAWS
        denom_z = realist_count * config.N_DRAWS
        r_pct = (r / denom_r * 100) if denom_r else 0.0
        f_pct = (f / denom_f * 100) if denom_f else 0.0
        z_pct = (z / denom_z * 100) if denom_z else 0.0
        rows.append(
            {
                "numero": n,
                "real_pct": round(r_pct, 4),
                "fast_pct": round(f_pct, 4),
                "realistic_pct": round(z_pct, 4),
                "fast_delta_vs_real": round(f_pct - r_pct, 4),
                "realistic_delta_vs_real": round(z_pct - r_pct, 4),
                "realistic_delta_vs_fast": round(z_pct - f_pct, 4),
            }
        )

    fast_chi2_p, fast_chi2_ok = _chi2_vs_reference(fast_freq, fast_count, real_freq, real_count)
    realist_chi2_p, realist_chi2_ok = _chi2_vs_reference(
        realist_freq, realist_count, real_freq, real_count
    )
    fast_vs_realist_chi2_p, fast_vs_realist_chi2_ok = _chi2_vs_reference(
        realist_freq, realist_count, fast_freq, fast_count
    )

    real_struct = _structural_from_repo(
        real_repo, table="vectores_historicos", col="matriz_numerica"
    )
    fast_struct = _structural_from_repo(
        sim_repo,
        table="draw_results",
        col="numbers",
        profile="fast",
    )
    realist_struct = _structural_from_repo(
        sim_repo,
        table="draw_results",
        col="numbers",
        profile="realistic",
    )

    return TripleHistoryComparison(
        real_draw_count=real_count,
        fast_draw_count=fast_count,
        realistic_draw_count=realist_count,
        numbers=rows,
        pairs={
            "fast_vs_real": {
                "chi2_p_value": fast_chi2_p,
                "chi2_passed": fast_chi2_ok,
                "mean_abs_freq_delta": float(np.mean(np.abs(fast_vec - real_vec))),
                "structural_delta": _struct_delta(fast_struct, real_struct),
            },
            "realistic_vs_real": {
                "chi2_p_value": realist_chi2_p,
                "chi2_passed": realist_chi2_ok,
                "mean_abs_freq_delta": float(np.mean(np.abs(realist_vec - real_vec))),
                "structural_delta": _struct_delta(realist_struct, real_struct),
            },
            "realistic_vs_fast": {
                "chi2_p_value": fast_vs_realist_chi2_p,
                "chi2_passed": fast_vs_realist_chi2_ok,
                "mean_abs_freq_delta": float(np.mean(np.abs(realist_vec - fast_vec))),
                "structural_delta": _struct_delta(realist_struct, fast_struct),
            },
        },
    )


def _struct_delta(sim: dict, ref: dict) -> dict:
    return {
        "overlap_mean": float(sim["overlap_mean"] - ref["overlap_mean"]),
        "max_gap_mean": float(sim["max_gap_mean"] - ref["max_gap_mean"]),
        "odd_ratio": float(sim["odd_ratio"] - ref["odd_ratio"]),
    }


def _simulator_frequency_map(repo: DrawRepository) -> dict[int, int]:
    freq, _ = _frequency_map_for_profile(repo, profile=None)
    return freq


def _structural_from_repo(repo, table: str, col: str, profile: str | None = None) -> dict:
    if table == "draw_results":
        order_expr = "draw_timestamp ASC"
        profile_clause = "WHERE physics_profile = %s" if profile else ""
        params: tuple = (profile,) if profile else ()
    else:
        order_expr = "fecha_emision ASC, sesion ASC"
        profile_clause = ""
        params = ()
    with repo._connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT {col}
                FROM {table}
                {profile_clause}
                ORDER BY {order_expr}
                """,
                params,
            )
            rows = cur.fetchall()
    draws = [sorted(list(r[0])) for r in rows if r and r[0]]
    if len(draws) < 2:
        return {"overlap_mean": 0.0, "max_gap_mean": 0.0, "odd_ratio": 0.0}

    overlaps: list[int] = []
    max_gaps: list[int] = []
    odd = 0
    total = 0
    for i, nums in enumerate(draws):
        total += len(nums)
        odd += sum(1 for n in nums if n % 2 == 1)
        max_gaps.append(max((nums[j + 1] - nums[j] - 1) for j in range(len(nums) - 1)))
        if i > 0:
            overlaps.append(len(set(nums).intersection(draws[i - 1])))

    return {
        "overlap_mean": float(np.mean(overlaps)) if overlaps else 0.0,
        "max_gap_mean": float(np.mean(max_gaps)) if max_gaps else 0.0,
        "odd_ratio": (odd / total) if total else 0.0,
    }
