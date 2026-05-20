import math

from superkino_simulator import config
from superkino_simulator.entropy.collector import EntropyCollector
from superkino_simulator.physics.balls import create_balls
from superkino_simulator.physics.types import BallBody


class _StubBackend:
    name = "stub"

    def __init__(self) -> None:
        self.positions: list[tuple[float, float, float]] = []

    def build_world(self) -> None:
        pass

    def create_ball(self, ball_id, position, mass_kg):
        self.positions.append(position)
        return BallBody(ball_id=ball_id, mass_kg=mass_kg, active=True)

    def apply_force(self, body, force) -> None:
        pass

    def step(self, dt) -> None:
        pass

    def get_state(self, body):
        return (0.0, 0.5, 0.0), (0.0, 0.0, 0.0)

    def remove_ball(self, body) -> None:
        body.active = False

    def active_bodies(self):
        return []

    def shutdown(self) -> None:
        pass


def test_create_balls_count_and_masses():
    entropy = EntropyCollector()
    backend = _StubBackend()
    balls = create_balls(entropy, backend)
    assert len(balls) == config.N_BALLS
    masses = [b.mass_kg for b in balls]
    assert len(set(round(m, 9) for m in masses)) == len(masses)


def test_create_balls_positions_inside_cylinder():
    entropy = EntropyCollector()
    backend = _StubBackend()
    create_balls(entropy, backend)
    inner = config.CYLINDER_RADIUS_M - config.BALL_RADIUS_M
    for x, y, z in backend.positions:
        assert config.DROP_HEIGHT_MIN_M <= y <= config.DROP_HEIGHT_MAX_M
        assert math.sqrt(x * x + z * z) < inner
