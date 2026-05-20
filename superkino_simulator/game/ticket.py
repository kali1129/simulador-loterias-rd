"""Ticket validation and hypergeometric theoretical distribution."""

from __future__ import annotations

from dataclasses import dataclass

from scipy.stats import hypergeom

from superkino_simulator import config
from superkino_simulator.game.prizes import prize_for_hits


@dataclass
class TicketEvaluation:
    picks: list[int]
    drawn: list[int]
    hits: int
    hit_numbers: list[int]
    prize_rd: float


def validate_picks(picks: list[int]) -> list[int]:
    if len(picks) != config.PICK_COUNT:
        raise ValueError(f"Must select exactly {config.PICK_COUNT} numbers")
    unique = sorted(set(picks))
    if len(unique) != config.PICK_COUNT:
        raise ValueError("Duplicate picks are not allowed")
    for n in unique:
        if n < config.NUMBER_MIN or n > config.NUMBER_MAX:
            raise ValueError(f"Number {n} out of range [{config.NUMBER_MIN}, {config.NUMBER_MAX}]")
    return unique


def validate_drawn(drawn: list[int]) -> list[int]:
    if len(drawn) != config.N_DRAWS:
        raise ValueError(f"Draw must contain exactly {config.N_DRAWS} numbers")
    if len(set(drawn)) != config.N_DRAWS:
        raise ValueError("Duplicate numbers in draw are not allowed")
    for n in drawn:
        if n < config.NUMBER_MIN or n > config.NUMBER_MAX:
            raise ValueError(f"Number {n} out of range [{config.NUMBER_MIN}, {config.NUMBER_MAX}]")
    return drawn


def count_hits(picks: list[int], drawn: list[int]) -> tuple[int, list[int]]:
    drawn_set = set(drawn)
    hit_numbers = [n for n in picks if n in drawn_set]
    return len(hit_numbers), hit_numbers


def resolve_prize(hits: int) -> float:
    return prize_for_hits(hits)


def evaluate_ticket(picks: list[int], drawn: list[int]) -> TicketEvaluation:
    valid = validate_picks(picks)
    valid_drawn = validate_drawn(drawn)
    hits, hit_numbers = count_hits(valid, valid_drawn)
    return TicketEvaluation(
        picks=valid,
        drawn=valid_drawn,
        hits=hits,
        hit_numbers=sorted(hit_numbers),
        prize_rd=resolve_prize(hits),
    )


def hypergeometric_pmf(k: int) -> float:
    """P(exactly k hits): population 80, K=10 player picks, n=20 drawn."""
    return float(
        hypergeom.pmf(k, config.NUMBER_MAX, config.PICK_COUNT, config.N_DRAWS)
    )


def theoretical_distribution() -> dict[int, float]:
    dist: dict[int, float] = {}
    for k in range(config.PICK_COUNT + 1):
        dist[k] = hypergeometric_pmf(k)
    total = sum(dist.values())
    if abs(total - 1.0) > 1e-9:
        dist = {k: v / total for k, v in dist.items()}
    return dist


def theoretical_expected_hits() -> float:
    return sum(k * p for k, p in theoretical_distribution().items())
