import math
from backend.schemas import ExperimentState, PhysicsCommand
from backend.physics import simulate_projectile, apply_command


def test_projectile_matches_analytical_earth():
    state = ExperimentState(speed_mps=20.0, angle_deg=45.0, environment="earth")
    res = simulate_projectile(state)
    expected_range = (20.0 ** 2) * math.sin(math.radians(90.0)) / 9.81
    expected_height = (20.0 * math.sin(math.radians(45.0))) ** 2 / (2 * 9.81)
    assert abs(res.summary.range_m - expected_range) < 0.05
    assert abs(res.summary.max_height_m - expected_height) < 0.05
    assert res.points[-1].y == 0.0


def test_projectile_moon_transfer():
    earth = simulate_projectile(ExperimentState(speed_mps=20.0, angle_deg=45.0, environment="earth"))
    moon = simulate_projectile(ExperimentState(speed_mps=20.0, angle_deg=45.0, environment="moon"))
    # Moon gravity is ~1/6 of Earth, so range should be ~6x larger
    ratio = moon.summary.range_m / earth.summary.range_m
    assert 6.0 < ratio < 6.1


def test_apply_command_controlled_variable_and_bounds():
    cur = ExperimentState(speed_mps=20.0, angle_deg=30.0, environment="earth")
    cmd = PhysicsCommand(
        action="run_experiment",
        delta_angle_deg=15.0,
        changed_fields=["angle_deg"],
    )
    new_state, changed, err = apply_command(cur, cmd)
    assert err is None
    assert changed == ["angle_deg"]
    assert new_state.angle_deg == 45.0
    assert new_state.speed_mps == 20.0

    bad_cmd = PhysicsCommand(
        action="run_experiment",
        angle_deg=120.0,
        changed_fields=["angle_deg"],
    )
    _, _, bad_err = apply_command(cur, bad_cmd)
    assert bad_err is not None
