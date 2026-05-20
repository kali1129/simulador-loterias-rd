import os

import pytest


@pytest.fixture(autouse=True)
def fast_physics(monkeypatch):
    os.environ["SUPERKINO_FAST_TEST"] = "1"
    from superkino_simulator import config as cfg

    cfg.PREMIX_DURATION_S = 0.3
    cfg.INTER_DRAW_PAUSE_S = 0.05
    yield
    from superkino_simulator.physics import backend as be

    be.reset_backend()
