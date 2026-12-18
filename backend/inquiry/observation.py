"""Bind a learner's pointer to a server-owned trajectory, never client-supplied physics."""

import itertools
import re
from bisect import bisect_right
from math import hypot
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.inquiry.experiments import Trial, clarify
from backend.inquiry.materials import BODIES
from backend.schemas import TrajectoryPoint


class Focus(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    index: int = Field(ge=0, le=5)
    time_s: float = Field(ge=0)
    revision: int = Field(ge=0)
    alignment: Literal["time", "progress"] = "time"


class Prediction(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    range_m: float | None = Field(None, ge=-50000, le=50000)
    direction: Literal["farther", "shorter", "equal"] | None = None
    note: str = Field("", max_length=240)


def interpolate(points, time_s):
    """Cubic Hermite interpolation with measured velocities at both ends."""
    i = bisect_right(points, time_s, key=lambda p: p.t)
    if i == 0 or i == len(points):
        return points[0 if not i else -1]
    a, b = points[i - 1], points[i]
    h = b.t - a.t
    u = (time_s - a.t) / h

    def component(x, y, v, w):
        d = y - x
        r, s = 3 * d - h * (2 * v + w), h * (v + w) - 2 * d
        return x + u * (h * v + u * (r + u * s)), v + u * (2 * r + 3 * u * s) / h

    x, vx = component(a.x, b.x, a.vx, b.vx)
    y, vy = component(a.y, b.y, a.vy, b.vy)
    return TrajectoryPoint(t=time_s, x=x, y=max(y, 0.0), vx=vx, vy=vy)


def measure(t: Trial, time_s):
    f = t.flight
    s = f.state
    if time_s > f.points[-1].t + 0.00051:
        clarify("这个时刻所选物体已落地。请在它的飞行轨迹上重新选点。")
    p = interpolate(f.points, time_s)
    rel_x = p.vx - s.wind_mps
    rate = s.drag_factor * hypot(rel_x, p.vy)
    ax, ay = -rate * rel_x, -rate * p.vy - f.summary.gravity_mps2
    speed = hypot(p.vx, p.vy)
    return {
        **p.model_dump(),
        "speed_mps": speed,
        "ax": ax,
        "ay": ay,
        "drag_n": rate * hypot(rel_x, p.vy) * s.mass_kg,
        "gravity_n": f.summary.gravity_mps2 * s.mass_kg,
        "speed_rate": (p.vx * ax + p.vy * ay) / speed if speed > 1e-6 else 0.0,
    }


def apex_time(points):
    for a, b in itertools.pairwise(points):
        if a.vy > 0 >= b.vy:
            # The stored positions can be rounded. Locate the zero of the same
            # Hermite derivative that is used to draw and read the trajectory.
            if b.vy == 0:
                return b.t
            lo, hi = a.t, b.t
            for _ in range(24):
                mid = (lo + hi) / 2
                if interpolate(points, mid).vy > 0:
                    lo = mid
                else:
                    hi = mid
            return (lo + hi) / 2
    return points[-1].t


def probe(trials, focus, prompt="", shot=None):
    t = trials[focus.index]
    state = t.flight.state
    points = t.flight.points
    if re.search(r"最高点|顶点|apex|peak", prompt, re.IGNORECASE):
        if points[-1].vy > 0 and shot and shot.get("contact"):
            clarify("这次发射在上升时就触墙了，轨迹没有到达抛物线顶点。")
        focus = focus.model_copy(update={"time_s": apex_time(points)})
    elif re.search(r"落点|落地|着地|触墙|撞墙|impact|landing", prompt, re.IGNORECASE):
        focus = focus.model_copy(update={"time_s": points[-1].t})
    elif re.search(r"起点|发射时|刚发射|at launch", prompt, re.IGNORECASE):
        focus = focus.model_copy(update={"time_s": 0.0})
    event = measure(t, focus.time_s)
    p = event
    what = BODIES[state.projectile].label
    label = t.label if what in t.label else f"{t.label}（{what}）"
    if state.mass_from:
        label = f"{what}（假设质量 {state.mass_kg:g} kg）"

    def fmt(value):
        return f"{value:.2f}" if abs(value) >= 0.005 else "0.00"

    speed_rate = p["speed_rate"]
    direction = (
        "加快" if speed_rate > 0.005 else "减慢" if speed_rate < -0.005 else "近似不变"
    )
    answer = (
        f"{label}，{p['t']:.3f} s 时水平位移 {fmt(p['x'])} m，高度 {fmt(p['y'])} m。"
        f"速率为 {p['speed_mps']:.2f} m/s，水平和竖直分量为 {fmt(p['vx'])}、{fmt(p['vy'])} m/s。"
        f"此刻速率{direction}。"
    )
    if state.drag:
        answer += (
            f"重力 {p['gravity_n']:.3g} N 向下，阻力 {p['drag_n']:.3g} N 与相对风速反向。"
            f"合加速度为 ({fmt(p['ax'])}, {fmt(p['ay'])}) m/s²。"
        )
    elif abs(p["vy"]) < 0.01:
        answer += "竖直速度接近零，重力加速度依然向下。"
    else:
        answer += "只受向下的重力，水平速度不变，竖直速度随时间减小。"
    relative = focus.alignment == "progress"
    if relative and any(row.flight.points[-1].t == 0 for row in trials):
        clarify("有轨迹在发射时已经落地，请切回按时间同步。")
    portion = p["t"] / points[-1].t if relative else 0
    comparison = f"各自飞行时间的 {portion:.1%} 处，" if relative else "同一时刻，"
    peers = []
    for i, row in enumerate(trials):
        if i == focus.index:
            continue
        peer_time = portion * row.flight.points[-1].t if relative else p["t"]
        if row.flight.points[-1].t < peer_time - 0.00051:
            peers.append({"index": i, "landed": True})
        else:
            other = measure(row, peer_time)
            peers.append({"index": i, "landed": False, **other})
    if len(peers) == 1:
        peer = peers[0]
        label = trials[peer["index"]].label
        if peer["landed"]:
            answer += f"此时{label}已落地。"
        else:
            answer += comparison + f"{label}的速率为 {peer['speed_mps']:.2f} m/s。"
    elif peers:
        samples = [
            chr(65 + other["index"])
            + " "
            + ("已落地" if other["landed"] else f"{other['speed_mps']:.2f} m/s")
            for other in peers
        ]
        answer += comparison + "，".join(samples) + "。"
    return answer, {"focus": focus.model_dump(), "point": event, "peers": peers}


def feedback(prediction, trials, *, material_test=False, shot=None):
    """Score the final displayed trial against the first, or air pair for a 2×2."""
    first = 2 if material_test else 0
    before, after = trials[first], trials[-1]
    delta = round(after.r - before.r, 3)
    result = {
        "before": first,
        "after": len(trials) - 1,
        "actual_m": round(shot["world_x"], 3) if shot else after.r,
        "delta_m": delta,
        "prediction": prediction.model_dump(exclude_none=True),
    }
    if prediction.range_m is not None:
        result["error_m"] = round(prediction.range_m - result["actual_m"], 3)
    if prediction.direction and not shot:
        direction = "farther" if delta > 0 else "shorter" if delta < 0 else "equal"
        result.update(direction=direction, correct=direction == prediction.direction)
    return result
