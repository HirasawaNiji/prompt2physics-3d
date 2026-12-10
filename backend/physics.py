import math
from typing import Optional
from backend.schemas import (
    GRAVITY_MAP,
    ExperimentState,
    PhysicsCommand,
    SimulationResult,
    TrajectoryPoint,
    TrajectorySummary,
)


def simulate_projectile(
    state: ExperimentState,
    dt: float = 0.01,
    max_steps: int = 100000,
) -> SimulationResult:
    """Simulate 2D projectile motion with RK4 integration and exact ground-impact interpolation."""
    g = GRAVITY_MAP[state.environment]
    theta = math.radians(state.angle_deg)
    vx = state.speed_mps * math.cos(theta)
    vy = state.speed_mps * math.sin(theta)

    t = 0.0
    x = 0.0
    y = 0.0
    max_height = 0.0

    points: list[TrajectoryPoint] = [
        TrajectoryPoint(t=0.0, x=0.0, y=0.0, vx=round(vx, 4), vy=round(vy, 4))
    ]

    if state.angle_deg == 0.0:
        summary = TrajectorySummary(
            range_m=0.0,
            max_height_m=0.0,
            flight_time_s=0.0,
            impact_speed_mps=round(state.speed_mps, 3),
            gravity_mps2=g,
        )
        return SimulationResult(state=state, summary=summary, points=points)

    # Analytical peak height for comparison/accuracy (also tracked numerically)
    for step in range(max_steps):
        prev_t, prev_x, prev_y, prev_vy = t, x, y, vy

        # RK4 step for constant gravity: dx/dt = vx, dy/dt = vy, dvx/dt = 0, dvy/dt = -g
        k1_x, k1_y, k1_vy = vx, vy, -g
        k2_x, k2_y, k2_vy = vx, vy + 0.5 * dt * k1_vy, -g
        k3_x, k3_y, k3_vy = vx, vy + 0.5 * dt * k2_vy, -g
        k4_x, k4_y, k4_vy = vx, vy + dt * k3_vy, -g

        x_next = x + (dt / 6.0) * (k1_x + 2 * k2_x + 2 * k3_x + k4_x)
        y_next = y + (dt / 6.0) * (k1_y + 2 * k2_y + 2 * k3_y + k4_y)
        vy_next = vy + (dt / 6.0) * (k1_vy + 2 * k2_vy + 2 * k3_vy + k4_vy)
        t_next = t + dt

        if y_next > max_height:
            max_height = y_next

        # Check if we crossed y = 0 downward
        if step > 0 and y_next <= 0.0:
            frac = prev_y / (prev_y - y_next) if (prev_y - y_next) > 0 else 1.0
            t_land = prev_t + frac * dt
            x_land = prev_x + frac * (x_next - prev_x)
            vy_land = prev_vy + frac * (vy_next - prev_vy)
            points.append(
                TrajectoryPoint(
                    t=round(t_land, 4),
                    x=round(x_land, 4),
                    y=0.0,
                    vx=round(vx, 4),
                    vy=round(vy_land, 4),
                )
            )
            impact_speed = math.hypot(vx, vy_land)
            # Refine max_height with exact vertex if vy crossed 0
            exact_peak = (state.speed_mps * math.sin(theta)) ** 2 / (2.0 * g)
            max_height = max(max_height, exact_peak)
            summary = TrajectorySummary(
                range_m=round(x_land, 3),
                max_height_m=round(max_height, 3),
                flight_time_s=round(t_land, 3),
                impact_speed_mps=round(impact_speed, 3),
                gravity_mps2=g,
            )
            return SimulationResult(state=state, summary=summary, points=points)

        t, x, y, vy = t_next, x_next, y_next, vy_next
        # Subsample every 2 steps (0.02s) to keep JSON payload compact while smooth at 50+ fps
        if step % 2 == 0:
            points.append(
                TrajectoryPoint(
                    t=round(t, 4),
                    x=round(x, 4),
                    y=round(y, 4),
                    vx=round(vx, 4),
                    vy=round(vy, 4),
                )
            )

    summary = TrajectorySummary(
        range_m=round(x, 3),
        max_height_m=round(max_height, 3),
        flight_time_s=round(t, 3),
        impact_speed_mps=round(math.hypot(vx, vy), 3),
        gravity_mps2=g,
    )
    return SimulationResult(state=state, summary=summary, points=points)


def apply_command(
    current: ExperimentState, cmd: PhysicsCommand
) -> tuple[ExperimentState, list[str], Optional[str]]:
    """Apply a typed PhysicsCommand to current state, enforcing bounds and tracking changed fields."""
    if cmd.action == "invalid_request":
        return current, [], cmd.reason_if_invalid or "请求包含非法或不支持的物理参数"

    if cmd.action == "reset":
        default_state = ExperimentState()
        changed = [
            f
            for f in ("speed_mps", "angle_deg", "environment")
            if getattr(current, f) != getattr(default_state, f)
        ]
        return default_state, changed, None

    new_speed = current.speed_mps
    new_angle = current.angle_deg
    new_env = current.environment

    if cmd.speed_mps is not None:
        new_speed = float(cmd.speed_mps)
    elif cmd.delta_speed_mps is not None:
        new_speed = float(current.speed_mps + cmd.delta_speed_mps)

    if cmd.angle_deg is not None:
        new_angle = float(cmd.angle_deg)
    elif cmd.delta_angle_deg is not None:
        new_angle = float(current.angle_deg + cmd.delta_angle_deg)

    if cmd.environment is not None:
        new_env = cmd.environment

    # Validate physical bounds
    if not (0.0 < new_speed <= 200.0):
        return (
            current,
            [],
            f"初速度 {new_speed:.2f} m/s 超出有效范围 (0, 200] m/s",
        )
    if not (0.0 <= new_angle <= 90.0):
        return (
            current,
            [],
            f"发射角度 {new_angle:.2f}° 超出有效范围 [0, 90]°",
        )

    new_state = ExperimentState(
        speed_mps=round(new_speed, 3),
        angle_deg=round(new_angle, 3),
        environment=new_env,
    )

    actual_changed: list[str] = []
    if abs(new_state.speed_mps - current.speed_mps) > 1e-6:
        actual_changed.append("speed_mps")
    if abs(new_state.angle_deg - current.angle_deg) > 1e-6:
        actual_changed.append("angle_deg")
    if new_state.environment != current.environment:
        actual_changed.append("environment")

    return new_state, actual_changed, None


def build_diff_summary(
    prev_state: ExperimentState,
    prev_summary: Optional[TrajectorySummary],
    new_state: ExperimentState,
    new_summary: TrajectorySummary,
    changed_fields: list[str],
) -> dict:
    """Create a structured diff between previous and current experiment runs."""
    diff = {
        "changed_fields": changed_fields,
        "preserved_fields": [
            f
            for f in ("speed_mps", "angle_deg", "environment")
            if f not in changed_fields
        ],
        "previous_state": prev_state.model_dump(),
        "new_state": new_state.model_dump(),
        "new_summary": new_summary.model_dump(),
    }
    if prev_summary is not None:
        diff["previous_summary"] = prev_summary.model_dump()
        diff["deltas"] = {
            "range_m": round(new_summary.range_m - prev_summary.range_m, 3),
            "max_height_m": round(
                new_summary.max_height_m - prev_summary.max_height_m, 3
            ),
            "flight_time_s": round(
                new_summary.flight_time_s - prev_summary.flight_time_s, 3
            ),
        }
    return diff
