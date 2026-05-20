from superkino_simulator import config
from superkino_simulator.physics.suction import SuctionDetector
from superkino_simulator.physics.suction_flow import SuctionForceField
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


def test_suction_flow_pulls_toward_axis():
    field = SuctionForceField()
    y = (config.SUCTION_TUBE_Y_MIN + config.SUCTION_TUBE_Y_MAX) / 2
    fx, _, fz = field.compute_force((0.08, y, 0.04), 0.0045, intensity=1.0)
    assert fx < 0.0
    assert fz < 0.0


def test_flow_aligned_capture_without_positive_vy():
    det = SuctionDetector()
    flow = SuctionForceField()
    y = (config.SUCTION_TUBE_Y_MIN + config.SUCTION_TUBE_Y_MAX) / 2
    direction = flow.intake_direction((0.01, y, 0.0))
    states = {0: ((0.01, y, 0.0), direction)}
    backend = _FakeBackend(states)
    captured = det.check([_body(0)], backend, flow)
    assert captured == 0
    assert det.last_capture_mode == "direct"
