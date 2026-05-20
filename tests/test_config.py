from superkino_simulator import config


def test_ball_count():
    assert config.N_BALLS == 80
    assert config.N_DRAWS == 20


def test_numbers_one_indexed_range():
    assert config.NUMBER_MIN == 1
    assert config.NUMBER_MAX == 80
