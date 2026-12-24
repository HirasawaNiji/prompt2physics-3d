"""Interactive extension checks. No writes to the poster's frozen evaluation files."""

import argparse
import json
import time
from collections import Counter
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.inquiry import planner
from backend.main import app

# Each block starts in an isolated tab. Each line is a user turn.
CASES = [
    [
        (
            "速度改成30 m/s，角度改成60°，更远是因为角度吗？",
            "execute",
            {"speed_mps": 30, "angle_deg": 60},
            "factorial",
        ),
        ("更远是因为角度吗？", "execute", {}, "factorial"),
        ("各自贡献多少？", "execute", {}, "contributions"),
        ("角度再加10度", "execute", {"angle_deg": 70}, None),
        ("比较第1次和第2次实验", "execute", {}, "compare"),
        ("撤销上一步", "execute", {"angle_deg": 60}, None),
        ("恢复到第2次实验", "execute", {"angle_deg": 70}, None),
        ("比较当前和第0次实验", "execute", {}, "compare"),
    ],
    [
        ("飞得越高就越远吗？", "execute", {}, "witness"),
        ("比较逆风10 m/s、无风和顺风10 m/s的射程", "execute", {}, "wind"),
        ("开启空气阻力，逆风8米每秒", "execute", {"drag": True, "wind_mps": -8}, None),
        ("关闭空气阻力", "execute", {"drag": False, "wind_mps": 0}, None),
    ],
    [
        ("角度再调高一点", "clarify", {}, None),
        ("5度", "execute", {"angle_deg": 50}, None),
        ("速度不变，速度改到30", "clarify", {}, None),
        ("把速度改成500m/s", "reject", {}, None),
        ("角度增加60度", "reject", {}, None),
        ("速度不变，打中100米靶子", "reject", {}, "limit"),
        ("固定20m/s，打中30米", "execute", {}, "roots"),
        ("选低角", "execute", {"angle_deg": 23.6853}, "hit"),
        ("风速调到10米每秒", "clarify", {}, None),
        ("逆风", "execute", {"drag": True, "wind_mps": -10}, None),
    ],
]

EXTRA = [
    [
        ("Compare 30, 45 and 60 degrees on Earth at 20 m/s.", "execute", {}, "grid"),
        ("用刚才最高的那组做下一次实验", "execute", {"angle_deg": 60}, None),
        (
            "Increase the launch speed by 5 m/s without changing the angle.",
            "execute",
            {"speed_mps": 25},
            None,
        ),
        ("只把角度恢复成初始值，速度不动", "execute", {"angle_deg": 45}, None),
        ("与第一次实验相比，现在射程差多少？", "execute", {}, "compare"),
    ],
    [
        ("比较有阻力和无阻力的飞行距离", "execute", {}, "air"),
        ("开启空气阻力，逆风8米每秒，什么角度射得最远？", "execute", {}, "optimum"),
        (
            "保持发射角，怎样击中65米外的靶子？",
            "execute",
            {"speed_mps": 25.2517},
            "target",
        ),
        ("速度和角度都不要变，切换到月球", "execute", {"environment": "moon"}, None),
        (
            "以第一次为基础，把角度再增加5度",
            "execute",
            {"environment": "earth", "angle_deg": 50},
            None,
        ),
    ],
]


def check(case, r):
    trials = r["trials"]
    states = [t["sim"]["state"] for t in trials]
    ranges = [t["sim"]["summary"]["range_m"] for t in trials]
    if case == "factorial":
        return ranges == [40.775, 91.743, 35.312, 79.452]
    if case == "contributions":
        return (
            "贡献" in r["answer"]
            and abs(r["evidence"]["factorial"]["total_m"] - 38.677) < 0.001
        )
    if case == "compare":
        return len(trials) == 2 and not r["changed"]
    if case == "witness":
        return (
            len(trials) >= 2
            and r["evidence"]["citation"]["finding"] == "higher_shorter"
        )
    if case == "wind":
        return sorted(ranges) == [22.028, 31.323, 37.588]
    if case == "limit":
        return "40.775" in r["answer"]
    if case == "roots":
        return ranges == [30.0, 30.0]
    if case == "hit":
        return abs(ranges[-1] - 30) < 0.02
    if case == "grid":
        return sorted(s["angle_deg"] for s in states) == [30, 45, 60]
    if case == "air":
        return sorted(ranges) == [31.323, 40.775]
    if case == "optimum":
        return (
            all(s["wind_mps"] == -8 and s["drag"] for s in states) and max(ranges) > 23
        )
    if case == "target":
        return abs(ranges[-1] - 65) < 0.02
    return True


def _install_rate_limit_retry(max_retries: int = 12, base_sleep: float = 3.0):
    """Wrap planner.httpx.post during --live eval so channel HTTP 429s back off cleanly."""
    orig_post = planner.httpx.post
    stats = {"http_calls": 0, "rate_limits": 0}

    def polite_post(*args, **kwargs):
        for attempt in range(max_retries):
            stats["http_calls"] += 1
            r = orig_post(*args, **kwargs)
            if r.status_code != 429:
                return r
            stats["rate_limits"] += 1
            time.sleep(min(base_sleep * (1.5**attempt), 25.0))
        return r

    planner.httpx.post = polite_post
    return orig_post, stats


def run(live, *, save_path: str | None = None, delay_s: float = 0.0):
    passed = 0
    routes = Counter()
    reviews = Counter()
    suite = CASES + EXTRA
    turns_log = []
    orig_post = None
    http_stats = {}
    if live:
        orig_post, http_stats = _install_rate_limit_retry()
    try:
        with TestClient(app) as client:
            for i, scenario in enumerate(suite):
                state = {
                    "speed_mps": 20.0,
                    "angle_deg": 45.0,
                    "environment": "earth",
                    "projectile": "ball",
                    "mass_from": None,
                    "drag": False,
                    "wind_mps": 0.0,
                }
                session = str(uuid4())
                for revision, (prompt, decision, diff, case) in enumerate(scenario):
                    state.update(diff)
                    response = client.post(
                        "/api/inquiry/step",
                        json={
                            "session": session,
                            "revision": revision,
                            "prompt": prompt,
                            "online": live,
                        },
                    )
                    response.raise_for_status()
                    r = response.json()
                    routes[r["source"]] += 1
                    reviewer = r.get("evidence", {}).get("reviewer")
                    if reviewer:
                        reviews[reviewer] += 1
                    ok = (
                        r["decision"] == decision
                        and all(
                            abs(r["current"][k] - v) < 0.001
                            if type(v) in (int, float)
                            else r["current"][k] == v
                            for k, v in state.items()
                        )
                        and (
                            r["decision"] == "execute"
                            or (not r["changed"] and not r["trials"])
                        )
                        and check(case, r)
                    )
                    if ok:
                        passed += 1
                    else:
                        print(
                            f"FAIL {i + 1}.{revision + 1} {prompt} {r['plan']} {r['current']} {r['answer'][:110]}",
                            flush=True,
                        )
                    turns_log.append(
                        {
                            "turn": f"{i + 1}.{revision + 1}",
                            "prompt": prompt,
                            "expected_decision": decision,
                            "actual_decision": r["decision"],
                            "source": r["source"],
                            "reviewer": reviewer,
                            "passed": ok,
                            "plan": r["plan"],
                            "changed": r["changed"],
                            "answer": r["answer"][:200],
                        }
                    )
                    if live and r["source"] in ("model", "fallback") and delay_s > 0:
                        time.sleep(delay_s)
    finally:
        if orig_post is not None:
            planner.httpx.post = orig_post
    total = sum(routes.values())
    print(
        f"Inquiry only: {passed}/{total} turns. Planning: {dict(routes)}. Evidence: {dict(reviews)}."
    )
    if save_path:
        out = Path(save_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(
                {
                    "live": live,
                    "model": planner.model_name() if live else "offline",
                    "passed": passed,
                    "total": total,
                    "pass_rate": round(passed / total, 4) if total else 0.0,
                    "planning_sources": dict(routes),
                    "evidence_reviewers": dict(reviews),
                    "http_stats": http_stats,
                    "turns": turns_log,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    return passed == total


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live",
        action="store_true",
        help="Call the configured model for the same dialogue cases",
    )
    parser.add_argument(
        "--save",
        default=None,
        help="Optional path to save detailed JSON turn results",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=2.0,
        help="Seconds between live model calls to avoid rate limits",
    )
    args = parser.parse_args()
    raise SystemExit(
        0 if run(args.live, save_path=args.save, delay_s=args.delay) else 1
    )
