"""Perfil estadístico del histórico LEIDSA (vectores_historicos)."""

from __future__ import annotations

from superkino_simulator import config
from superkino_simulator.analysis.history_compare import _structural_from_repo
from superkino_simulator.persistence.historical_repository import HistoricalRepository

DECILE_LABELS = [
    "1–10",
    "11–20",
    "21–30",
    "31–40",
    "41–50",
    "51–60",
    "61–70",
    "71–80",
]

EXPECTED_OVERLAP = (config.N_DRAWS * config.N_DRAWS) / config.NUMBER_MAX


def _deciles_from_freq(freq: dict[int, int], total_slots: int) -> list[dict]:
    buckets = [0.0] * 8
    for n, c in freq.items():
        idx = min(7, (n - 1) // 10)
        buckets[idx] += c
    denom = total_slots or 1
    return [
        {"label": DECILE_LABELS[i], "pct": round(100.0 * buckets[i] / denom, 3)}
        for i in range(8)
    ]


def build_real_profile() -> dict:
    repo = HistoricalRepository()
    count = repo.count()
    freq = repo.frequency_map()
    total_slots = count * config.N_DRAWS
    numbers = []
    for n in range(config.NUMBER_MIN, config.NUMBER_MAX + 1):
        c = freq.get(n, 0)
        numbers.append(
            {
                "numero": n,
                "count": c,
                "pct": round(100.0 * c / total_slots, 4) if total_slots else 0.0,
            }
        )
    structural = _structural_from_repo(
        repo, "vectores_historicos", "matriz_numerica", profile=None
    )
    deciles = _deciles_from_freq(freq, total_slots)
    peak = max(deciles, key=lambda d: d["pct"])
    valley = min(deciles, key=lambda d: d["pct"])
    return {
        "draw_count": count,
        "earliest": repo.earliest_date().isoformat() if repo.earliest_date() else None,
        "latest": repo.latest_date().isoformat() if repo.latest_date() else None,
        "expected_overlap": EXPECTED_OVERLAP,
        "numbers": numbers,
        "deciles": deciles,
        "peak_decile": peak,
        "valley_decile": valley,
        "structural": structural,
        "disclaimer": (
            "Patrones históricos describen el pasado; no garantizan ventaja futura frente al azar."
        ),
    }
