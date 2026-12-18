"""Compile a typed plan into a controlled set of interventions and grounded observations."""

import re
from dataclasses import dataclass

from pydantic import ValidationError

from backend.inquiry.flight import Conditions, Flight, fly, integrate, maximize
from backend.inquiry.materials import BODIES

LABEL = {
    "speed_mps": "初速度",
    "angle_deg": "角度",
    "environment": "环境",
    "projectile": "物体",
    "mass_from": "质量来源",
    "drag": "空气阻力",
    "wind_mps": "风速",
}
ENV = {"earth": "地球", "mars": "火星", "moon": "月球"}


class Stop(Exception):
    def __init__(self, message, decision="reject"):
        super().__init__(message)
        self.decision = decision


def clarify(message):
    raise Stop(message, "clarify")


def checked(base, **diff):
    values = base.model_dump() | diff
    if (
        "projectile" in diff
        and "mass_from" not in diff
        and base.projectile != diff["projectile"]
    ):
        values["mass_from"] = None
    for name, lo, hi, unit in (
        ("speed_mps", 0, 200, "m/s"),
        ("angle_deg", 0, 90, "°"),
        ("wind_mps", -40, 40, "m/s"),
    ):
        x = values[name]
        if type(x) not in (int, float):
            clarify(f"请给出{LABEL[name]}的数值。")
        if not lo <= x <= hi or name == "speed_mps" and x == 0:
            left = "(" if name == "speed_mps" else "["
            raise Stop(
                f"{LABEL[name]} {x:g} {unit} 超出范围 {left}{lo}, {hi}] {unit}。"
            )
    if not values["drag"] and values["wind_mps"]:
        clarify("风需要空气阻力。要开启空气阻力，还是取消风速？")
    if values["drag"] and values["environment"] == "moon":
        raise Stop("月球模式没有空气，请先关闭风和空气阻力。")
    try:
        return Conditions.model_validate(values, strict=True)
    except ValidationError:
        clarify("请检查物体、星球、风向与空气阻力设置。")


def apply(base, plan):
    data = plan.model_dump(exclude_none=True, include=set(LABEL))
    if "mass_from" in plan.model_fields_set:
        data["mass_from"] = plan.mass_from
    for field in ("speed_mps", "angle_deg"):
        delta = getattr(plan, "delta_" + field)
        factor = plan.speed_factor if field == "speed_mps" else None
        if sum((field in data, delta is not None, factor is not None)) > 1:
            clarify(f"请为{LABEL[field]}指定一个目标值或增量。")
        if delta is not None:
            data[field] = getattr(base, field) + delta
        if factor is not None:
            data[field] = getattr(base, field) * factor
    return checked(base, **data)


def changes(a, b):
    return [name for name in LABEL if getattr(a, name) != getattr(b, name)]


@dataclass
class Trial:
    label: str
    flight: Flight

    @property
    def r(self):
        return self.flight.summary.range_m

    @property
    def h(self):
        return self.flight.summary.max_height_m


def intervention(a, b):
    """2x2 factorial: at each speed compare angles and vice versa."""
    if set(changes(a, b)) != {"speed_mps", "angle_deg"}:
        clarify("请选取环境、阻力和风速相同，且速度和角度都不同的两次实验。")
    designs = [
        ("基准", a),
        ("只改速度", checked(a, speed_mps=b.speed_mps)),
        ("只改角度", checked(a, angle_deg=b.angle_deg)),
        ("同时改变", b),
    ]
    ts = [Trial(name, fly(s)) for name, s in designs]
    r0, rv, ra, rb = (t.r for t in ts)
    speed, angle = rv - r0, rb - rv
    effect = f"射程从 {r0:.3f} 变为 {rb:.3f} m（{rb - r0:+.3f} m）。"
    if rb > r0 and angle < 0 and ra < r0:
        effect = (
            "飞得更远靠提速，调角度反而缩短了射程。" + effect
            if b.speed_mps > a.speed_mps
            else "角度变化抵消了部分增益。" + effect
        )
    return ts, (
        effect
        + f"\n固定 {a.angle_deg:g}°，速度从 {a.speed_mps:g} 到 {b.speed_mps:g} m/s，射程 {speed:+.3f} m。"
        f"\n固定 {b.speed_mps:g} m/s，角度从 {a.angle_deg:g}° 到 {b.angle_deg:g}°，射程 {angle:+.3f} m。"
        f"在原速度下只改角度则为 {ra - r0:+.3f} m。"
    )


def describe(axis, v):
    if axis == "projectile":
        return BODIES[v].label
    if axis == "mass_from":
        return f"假设质量 {BODIES[v].mass_kg:g} kg" if v else "预设质量"
    if axis == "angle_deg":
        return f"{v:g}°"
    if axis == "environment":
        return ENV[v]
    if axis == "drag":
        return "有阻力" if v else "无阻力"
    if axis == "wind_mps":
        return ("顺风" if v > 0 else "逆风" if v < 0 else "静风") + f" {abs(v):g} m/s"
    return f"{v:g} m/s"


def sweep(base, plan, question=""):
    axis = plan.axis
    if not axis or len(plan.values) < 2 or len(set(plan.values)) != len(plan.values):
        clarify("请选一个实验变量和至少两个不同的取值。")
    if axis == "wind_mps" and not base.drag:
        clarify("风速对照需要开启空气阻力。要开启吗？")
    if axis == "projectile":
        base = checked(base, mass_from=None)
    states = [checked(base, **{axis: v}) for v in plan.values]
    ts = [Trial(describe(axis, getattr(s, axis)), fly(s)) for s in states]
    # Test an unconstrained hypothesis adaptively. Respect explicit user grids.
    extra = False
    if axis == "angle_deg" and not re.search(
        r"\d+\s*(?:°|度)|指定|只比较|分别|仅限|只测|only", question
    ):
        if re.search(
            "最远|最优|optimal|farthest|maximum range", question, re.IGNORECASE
        ):

            def distance(angle):
                return integrate(
                    checked(base, angle_deg=angle), trace=False
                ).summary.range_m

            angle = round(maximize(distance, 0.0, 90.0), 2) if base.drag else 45.0
            if angle not in plan.values:
                winner = Trial(
                    describe(axis, angle), fly(checked(base, angle_deg=angle))
                )
                if len(ts) == 6:
                    ts.remove(
                        min(ts, key=lambda t: abs(t.flight.state.angle_deg - angle))
                    )
                ts.append(winner)
                extra = True
        elif re.search("越高|更高|higher", question, re.IGNORECASE):

            def witnessed():
                return any(y.h > x.h and y.r < x.r for x in ts for y in ts)

            for angle in (45.0, 75.0, 85.0):
                if witnessed() or len(ts) >= 6:
                    break
                if angle not in plan.values:
                    ts.append(
                        Trial(
                            describe(axis, angle), fly(checked(base, angle_deg=angle))
                        )
                    )
                    extra = True
        ts.sort(key=lambda t: t.flight.state.angle_deg)
    common = "、".join(
        describe(k, getattr(base, k))
        for k in LABEL
        if k != axis
        and (k != "wind_mps" or base.drag)
        and (k != "mass_from" or base.mass_from)
    )
    msg = f"固定{common}，只改变{LABEL[axis]}。"
    if extra:
        msg += "已根据首轮结果补测。"
    # The learner can ask about height or flight time, independently of range.
    if re.search(
        r"落地.*(?:最快|快|早|先)|先落地|earlier|lands? first", question, re.IGNORECASE
    ):
        label, unit, ranking, metric = (
            "飞行时间",
            "s",
            "最早落地",
            lambda t: t.flight.summary.flight_time_s,
        )
        best = min(map(metric, ts))
    elif re.search(
        r"滞空|飞行时间|飞得更久|落地更晚|flight time|longest", question, re.IGNORECASE
    ):
        label, unit, ranking, metric = (
            "飞行时间",
            "s",
            "飞行最久",
            lambda t: t.flight.summary.flight_time_s,
        )
        best = max(map(metric, ts))
    elif re.search(
        r"最高点|高度|谁.*高|最高|higher|height", question, re.IGNORECASE
    ) and not re.search(r"远|射程|range|farther", question, re.IGNORECASE):
        label, unit, ranking, metric = "最高点", "m", "飞得最高", lambda t: t.h
        best = max(map(metric, ts))
    else:
        label, unit, ranking, metric = "射程", "m", "最远", lambda t: t.r
        best = max(map(metric, ts))
    leaders = [t.label for t in ts if metric(t) == best]
    tied = "并列" if len(leaders) > 1 else ""
    if len(leaders) == len(ts):
        msg += f"各组{label}相同，均为 {best:.3f} {unit}。"
    else:
        msg += f"{'、'.join(leaders)}{tied}{ranking}，{label} {best:.3f} {unit}。"
    return ts, msg


def material_test(base, values):
    """Paired counterfactuals. An air comparison must not also vary the wind."""
    if (
        len(values) != 2
        or len(set(values)) != 2
        or any(v not in BODIES for v in values)
    ):
        clarify("请选择两种不同的物体，在真空和静止空气中各发射一次。")
    if base.environment == "moon":
        raise Stop("月球没有大气。可在地球或火星做有无阻力的对照。")
    if base.wind_mps:
        clarify("有风时无法只改变空气阻力。请先设为静风，或指定零风速再比较。")
    trials = []
    for drag in (False, True):
        for obj in values:
            state = checked(base, projectile=obj, drag=drag, mass_from=None)
            label = BODIES[obj].label + (" · 空气" if drag else " · 真空")
            trials.append(Trial(label, fly(state)))
    a, _, c, d = trials
    first, second = (BODIES[v].label for v in values)
    answer = (
        f"{ENV[base.environment]}，同为 {base.speed_mps:g} m/s、{base.angle_deg:g}°。"
        f"真空中{first}和{second}都飞了 {a.r:.3f} m。"
        f"在静止空气中分别飞了 {c.r:.3f} 和 {d.r:.3f} m，相差 {abs(d.r - c.r):.3f} m。"
    )
    return trials, answer


def mass_test(base, values):
    """Cross two preset aerodynamic profiles with two masses, keeping the air fixed."""
    if (
        len(values) != 2
        or len(set(values)) != 2
        or any(v not in BODIES for v in values)
    ):
        clarify("请给出两个不同的物体预设，用来拆分质量和外形的影响。")
    trials = []
    for shape in values:
        for donor in values:
            s = checked(
                base, projectile=shape, mass_from=None if donor == shape else donor
            )
            weight = (
                f"{s.mass_kg * 1000:.4g} g" if s.mass_kg < 1 else f"{s.mass_kg:g} kg"
            )
            trials.append(Trial(f"{BODIES[shape].label} · {weight}", fly(s)))
    a, b, c, d = trials
    settings = "、".join(
        describe(k, getattr(base, k))
        for k in ("environment", "speed_mps", "angle_deg", "drag", "wind_mps")
        if k != "wind_mps" or base.drag
    )
    return trials, (
        f"固定{settings}。A 和 D 是原预设，B 和 C 是假设组合。\n"
        f"A → B 只换质量，射程 {b.r - a.r:+.3f} m。A → C 保持质量，只换直径与阻力系数，射程 {c.r - a.r:+.3f} m。"
        f"A → D 两项都换，射程 {d.r - a.r:+.3f} m。"
    )


def shape_only(a, b):
    return (
        a.projectile != b.projectile
        and a.mass_kg == b.mass_kg
        and set(changes(a, b)) <= {"projectile", "mass_from"}
    )


def pair(a, b, left="上次", right="本次"):
    x, y = Trial(left, fly(a)), Trial(right, fly(b))
    changed = changes(a, b)
    change = "、".join(LABEL[k] for k in changed)
    prefix = f"变化项为{change}。" if changed else "两组条件相同。"
    if shape_only(a, b):
        prefix = "质量保持不变，只改变物体外形参数。"
    elif len(changed) > 1:
        prefix += "多个变量同时改变，不能归因于单一因素。"
    return (
        [x, y],
        prefix
        + f"{left} → {right}，射程 {x.r:.3f} → {y.r:.3f} m（{y.r - x.r:+.3f} m），最高点 {x.h:.3f} → {y.h:.3f} m。",
    )
