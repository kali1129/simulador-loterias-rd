"""Análisis longitudinal de patrones (ventanas móviles)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

import numpy as np

from superkino_simulator import config
from superkino_simulator.persistence.historical_repository import HistoricalRepository
from superkino_simulator.persistence.repository import DrawRepository


@dataclass
class WindowStats:
    start_idx: int
    end_idx: int
    overlap_mean: float
    odd_ratio: float
    max_gap_mean: float
    decile_21_30_ratio: float
    decile_41_50_ratio: float


def _load_draws(repo, table: str, col: str, order_clause: str) -> list[list[int]]:
    with repo._connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT {col}
                FROM {table}
                ORDER BY {order_clause}
                """
            )
            rows = cur.fetchall()
    return [sorted(list(r[0])) for r in rows if r and r[0]]


def _window_struct(draws: list[list[int]], start: int, end: int) -> WindowStats:
    chunk = draws[start:end]
    overlaps: list[int] = []
    odd = 0
    total = 0
    max_gaps: list[int] = []
    dec_21_30 = 0
    dec_41_50 = 0
    for i, nums in enumerate(chunk):
        total += len(nums)
        odd += sum(1 for n in nums if n % 2 == 1)
        dec_21_30 += sum(1 for n in nums if 21 <= n <= 30)
        dec_41_50 += sum(1 for n in nums if 41 <= n <= 50)
        max_gaps.append(max((nums[j + 1] - nums[j] - 1) for j in range(len(nums) - 1)))
        if i > 0:
            overlaps.append(len(set(nums).intersection(chunk[i - 1])))
    return WindowStats(
        start_idx=start,
        end_idx=end,
        overlap_mean=float(np.mean(overlaps)) if overlaps else 0.0,
        odd_ratio=(odd / total) if total else 0.0,
        max_gap_mean=float(np.mean(max_gaps)) if max_gaps else 0.0,
        decile_21_30_ratio=(dec_21_30 / total) if total else 0.0,
        decile_41_50_ratio=(dec_41_50 / total) if total else 0.0,
    )


def analyze_longitudinal(window: int = 300, step: int = 100) -> dict:
    sim_repo = DrawRepository()
    real_repo = HistoricalRepository()
    sim_draws = _load_draws(sim_repo, "draw_results", "numbers", "draw_timestamp ASC")
    real_draws = _load_draws(
        real_repo,
        "vectores_historicos",
        "matriz_numerica",
        "fecha_emision ASC, sesion ASC",
    )

    sim_windows = [
        asdict(_window_struct(sim_draws, i, i + window))
        for i in range(0, max(0, len(sim_draws) - window + 1), step)
    ]
    real_windows = [
        asdict(_window_struct(real_draws, i, i + window))
        for i in range(0, max(0, len(real_draws) - window + 1), step)
    ]

    return {
        "window": window,
        "step": step,
        "expected_overlap": (config.N_DRAWS * config.N_DRAWS) / config.NUMBER_MAX,
        "simulator_windows": sim_windows,
        "real_windows": real_windows,
    }


def longitudinal_to_json(payload: dict) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=True)

