import pytest

from superkino_simulator.physics.backend import get_physics_backend, reset_backend
from superkino_simulator.simulation.draw import DrawSimulation


@pytest.mark.slow
def test_full_draw_completes():
    reset_backend()
    backend = get_physics_backend("pure")
    sim = DrawSimulation(backend=backend)
    try:
        result = sim.run()
    finally:
        sim.cleanup()
        reset_backend()
    assert len(result.numbers) == 20
    assert all(1 <= n <= 80 for n in result.numbers)
    assert len(set(result.numbers)) == 20
