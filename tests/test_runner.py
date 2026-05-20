from superkino_simulator.physics.backend import reset_backend
from superkino_simulator.simulation.runner import SimulationRunner


def test_run_single_returns_twenty_unique_numbers():
    reset_backend()
    runner = SimulationRunner()
    result = runner.run_single()
    assert len(result.numbers) == 20
    assert len(set(result.numbers)) == 20
    assert all(1 <= n <= 80 for n in result.numbers)
    assert result.backend_name
