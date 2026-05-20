"""Leidsa Super Kino TV prize table (RD$)."""

from __future__ import annotations

# Official-style LEIDSA Super Kino TV tier amounts (RD$).
PRIZE_TABLE_RD: dict[int, float] = {
    10: 25_000_000.0,
    9: 150_000.0,
    8: 10_000.0,
    7: 1_000.0,
    6: 300.0,
    5: 60.0,
    0: 80.0,
    1: 0.0,
    2: 0.0,
    3: 0.0,
    4: 0.0,
}

TICKET_PRICE_RD = 25.0


def prize_for_hits(hits: int) -> float:
    return PRIZE_TABLE_RD.get(hits, 0.0)
