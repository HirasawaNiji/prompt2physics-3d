"""Target and obstacle scoring in the same flight and journal as free exploration."""

from itertools import pairwise
from math import hypot

from pydantic import BaseModel, ConfigDict, Field

from backend.inquiry.experiments import Trial
from backend.inquiry.flight import Flight
from backend.inquiry.observation import interpolate


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    distance_m: float = Field(gt=0, le=50000)
    origin_m: float = Field(0, ge=-200000, le=200000)
    tolerance_m: float = Field(2, gt=0, le=10)
    wall_m: float | None = Field(None, gt=0, le=50000)
    wall_height_m: float = Field(0, ge=0, le=10000)


def wall_intercept(points, x, height):
    """Find the first contact with a thin vertical wall, even between samples."""
    for a, b in pairwise(points):
        if not min(a.x, b.x) <= x <= max(a.x, b.x):
            continue
        lo, hi = a.t, b.t
        for _ in range(32):
            mid = (lo + hi) / 2
            if (interpolate(points, mid).x < x) == (a.x < b.x):
                lo = mid
            else:
                hi = mid
        hit = interpolate(points, (lo + hi) / 2)
        if hit.y <= height:
            return hit
    return None


def score(flight: Flight, target: Target):
    sign = 1 if target.distance_m >= target.origin_m else -1
    contact = None
    if target.wall_m is not None:
        local_x = (target.wall_m - target.origin_m) * sign
        contact = wall_intercept(flight.points, local_x, target.wall_height_m)
    if contact:
        points = [p for p in flight.points if p.t < contact.t] + [contact]
        summary = flight.summary.model_copy(
            update={
                "range_m": round(contact.x, 3),
                "flight_time_s": round(contact.t, 3),
                "max_height_m": round(max(p.y for p in points), 3),
                "impact_speed_mps": round(hypot(contact.vx, contact.vy), 3),
            }
        )
        flight = Flight(state=flight.state, points=points, summary=summary)
    world_x = target.origin_m + sign * flight.points[-1].x
    error = world_x - target.distance_m
    hit = not contact and abs(error) <= target.tolerance_m
    record = {
        **target.model_dump(),
        "direction": sign,
        "hit": hit,
        "contact": contact,
        "world_x": world_x,
        "error_m": error,
    }
    if contact:
        message = (
            f"在 {world_x:.2f} m 处撞墙，接触高度 {contact.y:.2f} m，墙高 {target.wall_height_m:g} m。"
            "试试让轨迹在墙的位置更高。"
        )
    else:
        result = "命中" if hit else "偏右" if error > 0 else "偏左"
        message = f"落点 {world_x:.2f} m，目标 {target.distance_m:g} m。{result}，误差 {abs(error):.2f} m。"
    return [Trial("触墙" if contact else "本次发射", flight)], message, record
