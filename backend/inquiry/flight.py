"""Flight dynamics for all interactions, including light, high-drag objects."""

from functools import lru_cache
from math import cos, hypot, radians, sin

from pydantic import ConfigDict, Field, model_validator

from backend.inquiry.materials import BODIES, Projectile
from backend.physics import simulate_projectile
from backend.schemas import (
    GRAVITY_MAP,
    ExperimentState,
    SimulationResult,
    TrajectoryPoint,
    TrajectorySummary,
)


class Conditions(ExperimentState):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    projectile: Projectile = "ball"
    # Only named preset masses can be borrowed for a controlled intervention.
    mass_from: Projectile | None = None
    drag: bool = False
    wind_mps: float = Field(0, ge=-40, le=40)  # positive along the shot

    @model_validator(mode="after")
    def consistent(self):
        if self.wind_mps and not self.drag:
            raise ValueError("风需要空气阻力。请明确开启空气阻力或将风速设为 0。")
        if self.drag and self.environment == "moon":
            raise ValueError("月球模式没有大气。请先关闭空气阻力和风。")
        return self

    @property
    def mass_kg(self):
        return BODIES[self.mass_from or self.projectile].mass_kg

    @property
    def drag_factor(self):
        if not self.drag:
            return 0.0
        shape = BODIES[self.projectile]
        return shape.drag_factor(self.environment) * (shape.mass_kg / self.mass_kg)


class Flight(SimulationResult):
    state: Conditions


def rk4_step(p, dt, gravity, k, wind):
    """Quadratic drag using air-relative velocity at every RK4 substage."""

    def derivative(state):
        _, _, vx, vy = state
        u = vx - wind
        rate = k * hypot(u, vy)
        return vx, vy, -rate * u, -gravity - rate * vy

    def advance(d, h):
        return tuple(x + h * v for x, v in zip(p, d))

    a = derivative(p)
    b = derivative(advance(a, dt / 2))
    c = derivative(advance(b, dt / 2))
    d = derivative(advance(c, dt))
    return tuple(
        x + dt * (i + 2 * j + 2 * l + m) / 6 for x, i, j, l, m in zip(p, a, b, c, d)
    )


def integrate(s, dt=0.01, *, trace=True):
    g = GRAVITY_MAP[s.environment]
    k = s.drag_factor
    theta = radians(s.angle_deg)
    p = (0.0, 0.0, s.speed_mps * cos(theta), s.speed_mps * sin(theta))
    t = peak = 0.0
    points = []

    def record(point, time):
        if not trace:
            return
        x, y, u, v = point
        if points and points[-1].t >= time:
            return
        points.append(
            TrajectoryPoint(
                t=time,
                x=round(x, 5),
                y=round(max(0.0, y), 5),
                vx=round(u, 5),
                vy=round(v, 5),
            )
        )

    def locate(index):
        # Refine the vertex (vy=0) or landing (y=0), including sub-step flights.
        lo, hi = 0.0, h
        for _ in range(32):
            mid = (lo + hi) / 2
            if rk4_step(p, mid, g, k, s.wind_mps)[index] > 0:
                lo = mid
            else:
                hi = mid
        return hi, rk4_step(p, hi, g, k, s.wind_mps)

    record(p, t)
    if s.angle_deg > 0:
        for i in range(100000):
            # A tuft of cotton at high speed can lose most of its velocity in
            # one 10 ms frame. Bound the fractional drag impulse per RK4 step.
            rate = k * hypot(p[2] - s.wind_mps, p[3])
            h = min(dt, 0.055 / rate) if rate else dt
            nxt = rk4_step(p, h, g, k, s.wind_mps)
            if p[3] > 0 >= nxt[3]:
                apex_t, apex = locate(3)
                peak = apex[1]
                record(apex, t + apex_t)
            if nxt[1] <= 0:
                impact_t, impact = locate(1)
                t += impact_t
                p = (impact[0], 0.0, *impact[2:])
                record(p, t)
                break
            t += h
            p = nxt
            if i % 2 == 0 or h < dt:
                record(p, t)
        else:
            raise ArithmeticError("未找到落点")
    summary = TrajectorySummary(
        # Inverse search must not optimize a value rounded for display.
        range_m=round(p[0], 3) if trace else p[0],
        max_height_m=round(peak, 3),
        flight_time_s=round(t, 3),
        impact_speed_mps=round(hypot(*p[2:]), 3),
        gravity_mps2=g,
    )
    return Flight(state=s, summary=summary, points=points)


@lru_cache(maxsize=64)
def fly(s: Conditions) -> Flight:
    if (
        s.drag
        or 0
        < 2 * s.speed_mps * sin(radians(s.angle_deg)) / GRAVITY_MAP[s.environment]
        <= 0.2
    ):
        result = integrate(s)
    else:
        original = simulate_projectile(s)
        result = Flight(state=s, points=original.points, summary=original.summary)
    # Decimate long trajectories for rendering only. Keep exact endpoints and peak.
    n = len(result.points)
    if n > 500:
        indices = set(range(0, n, (n + 498) // 499))
        indices.update(
            [
                n - 1,
                max(range(n), key=lambda i: result.points[i].y),
                max(range(n), key=lambda i: result.points[i].x),
            ]
        )
        return result.model_copy(
            update={"points": [result.points[i] for i in sorted(indices)]}
        )
    return result


def maximize(fn, lo, hi):
    # Bracket the best coarse sample, not just the no-drag optimum at 45°.
    grid = [lo + (hi - lo) * i / 12 for i in range(13)]
    best = max(range(13), key=lambda i: fn(grid[i]))
    a, b = grid[max(0, best - 1)], grid[min(12, best + 1)]
    for _ in range(20):
        l, r = (2 * a + b) / 3, (a + 2 * b) / 3
        if fn(l) < fn(r):
            a = l
        else:
            b = r
    return max((grid[best], (a + b) / 2), key=fn)
