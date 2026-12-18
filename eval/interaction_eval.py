"""Paired, scripted interface ablation. No users, no model calls, no artifact writes.

Keep the displayed trials, utterance and offline planner fixed. Compare sending a
click, omitting it, and naming a plotted row. The keyboard variant also serves
as a scripted repair when an ambiguous request receives a clarification.
"""

from collections import Counter
from dataclasses import dataclass
from math import cos, radians, sin
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.main import app

MATERIAL = "比较棉花和西瓜在真空和空气中的射程"
ANGLES = "用棒球在真空中比较30°、45°和60°的射程"
WORLDS = "用乒乓球在真空中比较地球、火星和月球的射程"
INITIAL = {
    "speed_mps": 20,
    "angle_deg": 45,
    "environment": "earth",
    "projectile": "ball",
    "mass_from": None,
    "drag": False,
    "wind_mps": 0,
}
ARMS = ("point", "omitted", "letter")


@dataclass(frozen=True)
class Task:
    setup: str
    index: int
    prompt: str
    expected: dict
    group: str = "referent"
    decision: str = "execute"


def tasks():
    # Pairs have identical words and different intended referents.
    for i, obj in enumerate(("cotton", "watermelon", "cotton", "watermelon")):
        yield Task(
            MATERIAL,
            i,
            "从这条轨迹出发，初速度增加3 m/s",
            {"projectile": obj, "drag": i >= 2, "speed_mps": 23},
        )
    for i, angle in ((0, 30), (2, 60)):
        yield Task(
            ANGLES,
            i,
            "这条轨迹的角度再加五度",
            {"projectile": "baseball", "angle_deg": angle + 5},
        )
        yield Task(
            ANGLES, i, "这条轨迹最高点的速度是多少", {"angle_deg": angle}, "probe"
        )
    for i, planet in ((1, "mars"), (2, "moon")):
        yield Task(
            WORLDS,
            i,
            "把这条轨迹的初速度减半",
            {"projectile": "pingpong", "environment": planet, "speed_mps": 10},
        )
        yield Task(WORLDS, i, "这条轨迹的落点有多远", {"environment": planet}, "probe")
    # An irrelevant selected row should never override an explicit request.
    for prompt, expected in (
        ("把角度调到60度", {"angle_deg": 60}),
        ("切换到火星", {"environment": "mars"}),
        ("开启阻力，逆风5米每秒", {"drag": True, "wind_mps": -5}),
        ("换成篮球，速度改成24米每秒", {"projectile": "basketball", "speed_mps": 24}),
    ):
        yield Task(MATERIAL, 2, prompt, expected, "explicit")
    for prompt, decision in (
        ("角度再提高一点", "clarify"),
        ("角度不变，角度调成65度", "clarify"),
        ("速度设置为500米每秒", "reject"),
        ("给球加侧风", "reject"),
    ):
        yield Task(ANGLES, 2, prompt, {}, "guard", decision)


def matches(task, reply):
    if reply["decision"] != task.decision:
        return False
    if task.group == "guard":
        return (
            not reply["trials"] and not reply["changed"] and reply["current"] == INITIAL
        )
    if task.group == "probe":
        evidence = reply.get("evidence", {})
        p = evidence.get("point", {})
        if (
            reply["changed"]
            or reply["current"] != INITIAL
            or not p
            or evidence["focus"]["index"] != task.index
            or reply["trials"]
        ):
            return False
        if "angle_deg" in task.expected:
            a = radians(task.expected["angle_deg"])
            return (
                abs(p["vy"]) < 0.01
                and abs(p["vx"] - 20 * cos(a)) < 0.01
                and abs(p["y"] - (20 * sin(a)) ** 2 / 19.62) < 0.002
            )
        gravity = {"moon": 1.62, "mars": 3.71}[task.expected["environment"]]
        return abs(p["x"] - 400 / gravity) < 0.002 and abs(p["y"]) < 0.001
    expected = INITIAL | task.expected
    return (
        reply["current"] == expected
        and reply["trials"]
        and reply["trials"][-1]["sim"]["state"] == expected
        and set(reply["changed"]) == {k for k in INITIAL if expected[k] != INITIAL[k]}
    )


def run():
    counts = {arm: Counter() for arm in ARMS}
    failures = []
    with TestClient(app) as client:
        for task in tasks():
            for arm in ARMS:
                result = counts[arm]
                session = str(uuid4())

                def send(text, revision, focus=None, session=session):
                    response = client.post(
                        "/api/inquiry/step",
                        json={
                            "prompt": text,
                            "session": session,
                            "revision": revision,
                            "focus": focus,
                            "online": False,
                        },
                    )
                    response.raise_for_status()
                    return response.json()

                setup = send(task.setup, 0)
                if setup["changed"] or len(setup["trials"]) <= task.index:
                    raise RuntimeError(f"Bad fixture: {task.setup}")
                selected = {
                    "index": task.index,
                    "time_s": 0.2,
                    "revision": setup["view_revision"],
                }
                named = task.prompt.replace("这条轨迹", chr(65 + task.index) + "组")
                reply = send(
                    named if arm == "letter" else task.prompt,
                    1,
                    selected if arm == "point" else None,
                )
                result["tasks"] += 1
                success = bool(matches(task, reply))
                result["first"] += success
                result[task.group] += success
                result["clarifications"] += reply["decision"] == "clarify"
                result["wrong_commits"] += bool(not success and reply["changed"])
                if (
                    not success
                    and reply["decision"] == "clarify"
                    and task.prompt != named
                ):
                    result["repairs"] += 1
                    reply = send(named, 2)
                    success = bool(matches(task, reply))
                result["resolved"] += success
                if not success:
                    failures.append(
                        (arm, task.prompt, task.index, reply["answer"][:100])
                    )
    totals = Counter(t.group for t in tasks())
    print(
        "Scripted regression only. Each arm uses the same offline planner and fresh sessions."
    )
    for arm, c in counts.items():
        fields = " ".join(f"{g}={c[g]}/{n}" for g, n in totals.items())
        print(
            f"{arm:8} first={c['first']}/{c['tasks']} {fields} clarifications={c['clarifications']} "
            f"repair_turns={c['repairs']} resolved={c['resolved']}/{c['tasks']} incorrect_commits={c['wrong_commits']}"
        )
    for failure in failures:
        print("FAIL", *failure)
    return counts


if __name__ == "__main__":
    metrics = run()
    raise SystemExit(
        int(
            any(
                c["wrong_commits"] or c["resolved"] != c["tasks"]
                for c in metrics.values()
            )
        )
    )
