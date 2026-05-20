from superkino_simulator.entropy.collector import EntropyCollector


def test_seed_length():
    ec = EntropyCollector()
    seed = ec.get_seed_bytes()
    assert len(seed) == 32


def test_ball_seeds_differ():
    ec = EntropyCollector()
    s0 = ec.get_ball_seed(0)
    s1 = ec.get_ball_seed(1)
    assert s0 != s1
