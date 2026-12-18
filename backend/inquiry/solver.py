"""Bounded inverse planning. Search on summaries, verify with a full trajectory."""

from math import asin, degrees, radians, sin, sqrt

from backend.inquiry.experiments import Stop, Trial, checked, clarify, describe
from backend.inquiry.flight import fly, integrate, maximize
from backend.schemas import GRAVITY_MAP

TOL = 0.02  # metres, verification after numerical inverse search


def _bisect(fn, a, b, target):
    left = fn(a) - target
    right = fn(b) - target
    if abs(left) < 0.001:
        return a
    if abs(right) < 0.001:
        return b
    if left * right > 0:
        return None
    for _ in range(28):
        x = (a + b) / 2
        err = fn(x) - target
        if abs(err) < 0.001:
            return x
        if left * err < 0:
            b = x
        else:
            a, left = x, err
    return (a + b) / 2


def solve(base, plan):
    target, axis = plan.target_m, plan.solve_for
    if target is None:
        clarify("请给出目标距离（米）。")
    if target <= 0:
        raise Stop("目标距离必须为正数。")
    if not axis:
        clarify("要固定速度调角度，还是固定角度调速度？")
    g = GRAVITY_MAP[base.environment]
    by_angle = axis == "angle_deg"
    low, high = (0.0, 90.0) if by_angle else (0.000001, 200.0)
    cache = {}

    def distance(x):
        if x not in cache:
            s = checked(base, **{axis: x})
            cache[x] = integrate(s, trace=False).summary.range_m
        return cache[x]

    if base.drag:
        peak = maximize(distance, low, high)
        maximum = distance(peak)
    else:
        peak = 45.0 if by_angle else 200.0
        maximum = (
            base.speed_mps**2 / g
            if by_angle
            else (
                0
                if base.angle_deg in (0, 90)
                else 200**2 * sin(radians(2 * base.angle_deg)) / g
            )
        )
    fixed = (
        f"速度固定为 {base.speed_mps:g} m/s"
        if by_angle
        else f"角度固定为 {base.angle_deg:g}°"
    )
    if target > maximum + 0.0005 or maximum <= 0:
        bound = "数值搜索的最大射程约为" if base.drag else "理论最大射程为"
        raise Stop(f"{fixed} 时，{bound} {maximum:.3f} m，无法命中 {target:g} m。")
    if not base.drag:
        if by_angle:
            x = degrees(asin(min(1, target / maximum))) / 2
            roots = [x, 90 - x]
        else:
            roots = [200 * sqrt(min(1, target / maximum))]
    else:
        roots = [
            _bisect(distance, a, b, target) for a, b in ((low, peak), (peak, high))
        ]
    candidates = []
    for x in roots:
        if x is None or (
            candidates and abs(x - getattr(candidates[0].state, axis)) < 1e-4
        ):
            continue
        f = fly(checked(base, **{axis: round(x, 7)}))
        if abs(f.summary.range_m - target) <= TOL:
            candidates.append(f)
    if not candidates:
        raise Stop("没有找到经仿真验证的可行解。请放宽约束。")
    if len(candidates) > 1 and plan.branch:
        candidates = [candidates[0 if plan.branch == "low" else -1]]
    trials = [
        Trial(describe(axis, round(getattr(f.state, axis), 4)), f) for f in candidates
    ]
    answer = (
        f"{fixed}，目标 {target:g} m。"
        + "；".join(f"{t.label} 落在 {t.r:.3f} m" for t in trials)
        + "。"
    )
    if len(trials) > 1:
        return (
            trials,
            answer + "两个解都能命中，未改动当前实验。请选择低角或高角。",
            None,
        )
    return [Trial("原设定", fly(base)), *trials], answer, candidates[0].state
