from superkino_simulator import config
from superkino_simulator.physics.suction import SuctionDetector
from superkino_simulator.physics.types import BallBody


class _FakeBackend:
    def __init__(self, states: dict[int, tuple[tuple[float, float, float], tuple[float, float, float]]]):
        self._states = states

    def get_state(self, body: BallBody):
        return self._states[body.ball_id]

    def remove_ball(self, body: BallBody) -> None:
        body.active = False


def _body(ball_id: int) -> BallBody:
    return BallBody(ball_id=ball_id, mass_kg=0.0045, active=True)


def test_check_captures_ascending_ball_in_tube():
    det = SuctionDetector()
    y = (config.SUCTION_TUBE_Y_MIN + config.SUCTION_TUBE_Y_MAX) / 2
    states = {
        0: ((0.01, y, 0.0), (0.0, 1.0, 0.0)),
        1: ((0.5, 0.1, 0.0), (0.0, -1.0, 0.0)),
    }
    backend = _FakeBackend(states)
    captured = det.check([_body(0), _body(1)], backend)
    assert captured == 0
    assert 0 in det.extracted_ids


def test_check_ignores_ball_outside_tube_radius():
    det = SuctionDetector()
    y = (config.SUCTION_TUBE_Y_MIN + config.SUCTION_TUBE_Y_MAX) / 2
    states = {0: ((0.2, y, 0.0), (0.0, 1.0, 0.0))}
    backend = _FakeBackend(states)
    assert det.check([_body(0)], backend) is None
