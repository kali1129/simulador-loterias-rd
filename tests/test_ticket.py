import pytest

from superkino_simulator.game.prizes import prize_for_hits
from superkino_simulator.game.ticket import (
    evaluate_ticket,
    hypergeometric_pmf,
    theoretical_distribution,
    validate_drawn,
    validate_picks,
)


def test_validate_picks_ok():
    picks = list(range(1, 11))
    assert validate_picks(picks) == picks


def test_validate_rejects_duplicates():
    with pytest.raises(ValueError):
        validate_picks([1, 1, 2, 3, 4, 5, 6, 7, 8, 9])


def test_evaluate_hits():
    picks = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    drawn = list(range(1, 21))
    ev = evaluate_ticket(picks, drawn)
    assert ev.hits == 10


def test_theoretical_sums_to_one():
    dist = theoretical_distribution()
    assert abs(sum(dist.values()) - 1.0) < 1e-6


def test_hypergeometric_pmf():
    p = hypergeometric_pmf(0)
    assert 0 < p < 1


def test_official_prize_amounts():
    assert prize_for_hits(10) == 25_000_000
    assert prize_for_hits(9) == 150_000
    assert prize_for_hits(0) == 80
    assert prize_for_hits(4) == 0
    assert prize_for_hits(2) == 0


def test_validate_drawn_ok():
    drawn = list(range(11, 31))
    assert validate_drawn(drawn) == drawn


def test_validate_drawn_rejects_wrong_length():
    with pytest.raises(ValueError):
        validate_drawn(list(range(1, 20)))


def test_validate_drawn_rejects_duplicates():
    drawn = list(range(1, 21))
    drawn[19] = 1
    with pytest.raises(ValueError):
        validate_drawn(drawn)


def test_validate_drawn_rejects_out_of_range():
    drawn = list(range(1, 20)) + [81]
    with pytest.raises(ValueError):
        validate_drawn(drawn)


def test_evaluate_zero_hits_consolation():
    picks = list(range(1, 11))
    drawn = list(range(11, 31))
    ev = evaluate_ticket(picks, drawn)
    assert ev.hits == 0
    assert ev.prize_rd == 80
