from superkino_simulator.physics.force_field import TurbulentForceField


def test_force_has_vertical_component():
    field = TurbulentForceField(1_000_000_000)
    fx, fy, fz = field.compute_force((0.1, 0.3, 0.1), (0, 0, 0), 0.0045, 1.0)
    assert fy > 0
