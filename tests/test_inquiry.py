"""Extension regression tests. No network, no modification of frozen poster inputs."""

import itertools
import math
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.inquiry import planner, review, solver
from backend.inquiry.experiments import Stop, checked, intervention, sweep
from backend.inquiry.flight import Conditions, fly, integrate
from backend.inquiry.planner import Plan
from backend.inquiry.service import Journal, Request, execute, step
from backend.main import app
from backend.physics import simulate_projectile
from backend.schemas import GRAVITY_MAP, ExperimentState
from eval.inquiry_eval import run


@pytest.mark.parametrize("env", ["earth", "mars", "moon"])
def test_original_flight_unchanged(env):
    original = simulate_projectile(ExperimentState(environment=env))
    extended = fly(Conditions(environment=env))
    assert original.summary == extended.summary
    s = integrate(Conditions(environment=env))
    assert s.summary.range_m == pytest.approx(400 / GRAVITY_MAP[env], abs=0.001)
    assert extended.points[0] == original.points[0]
    assert extended.points[-1] == original.points[-1]


@pytest.mark.parametrize(
    "angle,speed,wind,env",
    [
        (45, 20, -10, "earth"),
        (60, 30, 12, "earth"),
        (77, 190, 40, "mars"),
        (90, 20, -20, "earth"),
        (0.01, 10, 0, "earth"),
        (0, 10, 0, "earth"),
    ],
)
def test_rk4_converges_and_lands(angle, speed, wind, env):
    s = Conditions(
        drag=True, angle_deg=angle, speed_mps=speed, wind_mps=wind, environment=env
    )
    a, b = integrate(s), integrate(s, dt=0.005)
    for key in ["range_m", "max_height_m", "flight_time_s", "impact_speed_mps"]:
        assert getattr(a.summary, key) == pytest.approx(
            getattr(b.summary, key), abs=0.001
        )
    assert a.points[-1].y == 0
    assert a.points[-1].x == pytest.approx(a.summary.range_m, abs=0.001)
    assert all(p.y >= 0 for p in a.points)
    assert all(p.t < q.t for p, q in zip(a.points, a.points[1:]))


def test_drag_has_physical_direction_and_dissipates_in_still_air():
    def result(w):
        return fly(Conditions(drag=True, wind_mps=w))

    assert (
        result(-10).summary.range_m
        < result(0).summary.range_m
        < result(10).summary.range_m
    )
    assert result(0).summary.range_m < fly(Conditions()).summary.range_m

    def energy(p):
        return 9.81 * p.y + (p.vx**2 + p.vy**2) / 2

    energies = list(map(energy, result(0).points))
    assert all(b <= a + 0.001 for a, b in itertools.pairwise(energies))
    assert fly(Conditions(angle_deg=90, wind_mps=-12, drag=True)).summary.range_m < 0
    assert fly(Conditions(angle_deg=90, wind_mps=12, drag=True)).summary.range_m > 0


@pytest.mark.parametrize(
    "kwargs",
    [
        {"wind_mps": 2},
        {"drag": True, "environment": "moon"},
        {"wind_mps": 41, "drag": True},
        {"angle_deg": 91},
        {"speed_mps": 0},
        {"speed_mps": float("nan")},
    ],
)
def test_bad_conditions(kwargs):
    with pytest.raises(ValidationError):
        Conditions(**kwargs)


@pytest.mark.parametrize(
    "state",
    [Conditions(), Conditions(environment="moon"), Conditions(drag=True, wind_mps=-5)],
)
def test_factorial_both_orders(state):
    end = checked(state, speed_mps=30, angle_deg=60)
    ts, _ = intervention(state, end)
    assert [(t.flight.state.speed_mps, t.flight.state.angle_deg) for t in ts] == [
        (20, 45),
        (30, 45),
        (20, 60),
        (30, 60),
    ]
    assert all(
        t.flight.state.environment == state.environment
        and t.flight.state.wind_mps == state.wind_mps
        for t in ts
    )
    metrics = review.attribution(ts)
    reverse = review.attribution(intervention(end, state)[0])
    assert metrics["speed_m"] + metrics["angle_m"] == pytest.approx(metrics["total_m"])
    assert metrics["speed_m"] == -reverse["speed_m"]
    assert metrics["angle_m"] == -reverse["angle_m"]


def test_confounded_experiment_is_not_called_an_angle_effect():
    a = Conditions()
    b = Conditions(speed_mps=30, angle_deg=60, environment="mars")
    with pytest.raises(Stop):
        intervention(a, b)
    trials, answer, _ = execute(
        Journal(),
        Plan(action="set", speed_mps=30, angle_deg=60, environment="mars"),
        "",
    )
    assert "不能归因" in answer
    assert review.supported(*trials) == "confounded"


def test_adaptive_search_does_not_expand_explicit_grid():
    proposal = Plan(action="sweep", axis="angle_deg", values=[10, 25, 35])
    expanded, _ = sweep(Conditions(), proposal, "飞得越高就越远吗？")
    assert len(expanded) > 3
    assert review.select(expanded, "", False)[0].finding == "higher_shorter"
    fixed, _ = sweep(Conditions(), proposal, "只比较10、25、35度")
    assert len(fixed) == 3
    optimum, _ = sweep(Conditions(drag=True, wind_mps=-8), proposal, "什么角度最远？")
    best = max(optimum, key=lambda t: t.r)
    assert 37 < best.flight.state.angle_deg < 39 and best.r > 24.70


def test_model_cannot_invent_citation(monkeypatch):
    ts, _ = sweep(
        Conditions(), Plan(action="sweep", axis="angle_deg", values=[30, 45, 60])
    )
    for i in [0, 100, -1]:
        wrong = review.Citation(
            before=i, after=2, direction="farther", finding="higher_shorter"
        )
        monkeypatch.setattr(planner, "ask", lambda *a, wrong=wrong, **kw: wrong)
        c, source = review.select(ts, "", True)
        assert source == "verified_fallback"
        assert review.valid(c, ts) and c.direction == "shorter"


def test_no_commit_on_out_of_bounds_or_stale_state():
    j = Journal()
    req = Request(session=uuid4(), prompt="角度增加60度", online=False)
    assert step(j, req)["decision"] == "reject"
    assert j.current == Conditions() and len(j.states) == 1
    with pytest.raises(HTTPException) as e:
        step(j, req)
    assert e.value.status_code == 409 and j.revision == 1


def test_guard_catches_silent_clamp(monkeypatch):
    j = Journal()
    monkeypatch.setattr(planner, "ask", lambda *a: Plan(action="set", angle_deg=60))
    r = step(j, Request(session=uuid4(), prompt="角度增加60度"))
    assert r["decision"] != "execute" and j.current == Conditions()


@pytest.mark.parametrize("drag,wind", [(False, 0), (True, -5), (True, 8)])
def test_target_solver_never_claims_an_unverified_hit(drag, wind):
    base = Conditions(drag=drag, wind_mps=wind)
    for field, distance in [("speed_mps", 38), ("angle_deg", 15)]:
        ts, _, end = solver.solve(
            base, Plan(action="target", target_m=distance, solve_for=field)
        )
        if field == "angle_deg":
            assert len(ts) == 2 and end is None
            assert ts[0].flight.state.angle_deg < ts[1].flight.state.angle_deg
        else:
            assert end.angle_deg == 45
        assert abs(ts[-1].r - distance) <= solver.TOL
    with pytest.raises(Stop):
        solver.solve(base, Plan(action="target", target_m=300, solve_for="angle_deg"))


def test_zero_or_vertical_target_and_no_drag_bound():
    for a in (0, 90):
        with pytest.raises(Stop):
            solver.solve(
                Conditions(angle_deg=a),
                Plan(action="target", solve_for="speed_mps", target_m=25),
            )
    _, _, s = solver.solve(
        Conditions(), Plan(action="target", solve_for="angle_deg", target_m=400 / 9.81)
    )
    assert math.isclose(s.angle_deg, 45, abs_tol=0.001)


def test_legacy_and_inquiry_are_isolated():
    client = TestClient(app)
    assert client.get("/api/health").json() == {"status": "ok"}
    old = client.post("/api/simulate", json={}).json()
    assert "drag" not in old["state"] and old["summary"]["range_m"] == 40.775
    assert client.get("/.env").status_code == 404
    assert client.get("/backend/inquiry/planner.py").status_code == 404

    def shot(session):
        return client.post(
            "/api/inquiry/step",
            json={"session": session, "prompt": "角度增加10度", "online": False},
        )

    a, b = str(uuid4()), str(uuid4())
    assert shot(a).json()["current"]["angle_deg"] == 55
    assert shot(a).status_code == 409
    assert shot(b).json()["current"]["angle_deg"] == 55


def test_offline_dialogues():
    assert run(False)


def test_explicit_reference_beats_planner_number(monkeypatch):
    j = Journal(
        states=[Conditions(), Conditions(speed_mps=25), Conditions(speed_mps=33)],
        path=[0, 1, 2],
    )
    monkeypatch.setattr(
        planner, "ask", lambda *args: Plan(action="set", refs=[0], delta_angle_deg=5)
    )
    r = step(j, Request(session=uuid4(), prompt="以第一次为基础，把角度再增加5度"))
    assert r["current"] == Conditions(speed_mps=25, angle_deg=50)
    assert r["plan"]["refs"] == [1]


def test_stated_baseline_is_not_the_active_experiment():
    j = Journal(
        states=[
            Conditions(),
            Conditions(speed_mps=24, angle_deg=5, environment="moon"),
        ],
        path=[0, 1],
    )
    trials, _, end = execute(
        j,
        Plan(action="set", speed_mps=30, angle_deg=60, environment="earth"),
        "从地球 20 m/s、45° 改到 30 m/s、60°，更远是因为角度吗？",
    )
    assert [t.r for t in trials] == [40.775, 91.743, 35.312, 79.452]
    assert end == Conditions(speed_mps=30, angle_deg=60)


def test_pending_goal_resolution_and_study_memory():
    j = Journal()

    def ask(q):
        return step(
            j, Request(session=uuid4(), prompt=q, revision=j.revision, online=False)
        )

    assert ask("打中100米靶子")["decision"] == "clarify"
    assert ask("调角度")["decision"] == "reject"
    assert j.current == Conditions()
    ask("飞得越高就越远吗？")
    assert j.current == Conditions() and len(j.last) == 4
    assert ask("用刚才最高的那组做下一次实验")["current"].angle_deg == 75
    assert ask("恢复到第99次实验")["decision"] == "clarify"
    assert j.current.angle_deg == 75


def test_plan_repair_once_and_no_external_redirect(monkeypatch):
    class Fake:
        def __init__(self, content):
            self.content = content

        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": self.content}}]}

    calls = []

    def fake_post(url, **kwargs):
        calls.append(url)
        assert kwargs.get("follow_redirects", False) is False
        assert kwargs["json"]["model"] == planner.MODEL
        return Fake("invalid" if len(calls) == 1 else '{"action":"set","angle_deg":55}')

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", planner.BASE)
    monkeypatch.setattr(planner.httpx, "post", fake_post)
    assert planner.ask(planner.SYSTEM, {}, Plan).angle_deg == 55
    assert calls == [planner.BASE + "/chat/completions"] * 2
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://example.invalid")
    assert planner.ask(planner.SYSTEM, {}, Plan) is None and len(calls) == 2


@pytest.mark.parametrize(
    "q,decision",
    [
        ("速度保持不变，把初速度加倍", "clarify"),
        ("角度不变，角度调成70度", "clarify"),
        ("关闭空气阻力并加顺风10m/s", "clarify"),
        ("请增加5米每秒侧风", "reject"),
        ("角度改成200度", "reject"),
    ],
)
def test_conflicts_never_change_state(q, decision):
    j = Journal()
    r = step(j, Request(session=uuid4(), prompt=q, online=False))
    assert r["decision"] == decision and not r["changed"] and j.path == [0]


def test_query_number_reads_without_switching():
    j = Journal(
        states=[Conditions(), Conditions(angle_deg=55), Conditions(speed_mps=35)],
        path=[0, 1, 2],
    )
    req = Request(session=uuid4(), prompt="第一次实验的角度是多少？", online=False)
    r = step(j, req)
    assert r["current_id"] == 2 and not r["changed"]
    assert "55°" in r["answer"] and r["trials"][0]["sim"].state == j.states[1]


def test_loopback_does_not_allow_unrelated_site_to_use_model():
    client = TestClient(app, base_url="http://127.0.0.1:8014")
    request = {"session": str(uuid4()), "prompt": "飞得越高就越远吗？", "online": False}
    assert (
        client.post(
            "/api/inquiry/step",
            json=request,
            headers={"origin": "https://example.invalid"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/inquiry/step",
            json=request,
            headers={"origin": "http://127.0.0.1:8014"},
        ).status_code
        == 200
    )


def test_repeated_request_cannot_commit_twice(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from backend.inquiry.service import inquiry

    entered, release = Event(), Event()

    def pause(*args, **kwargs):
        entered.set()
        assert release.wait(3)
        return Plan(action="set", delta_angle_deg=5)

    monkeypatch.setattr(planner, "ask", pause)
    req = Request(session=uuid4(), prompt="角度加5度")
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(inquiry, req)
        try:
            assert entered.wait(2)
            with pytest.raises(HTTPException) as conflict:
                inquiry(req)
            assert conflict.value.status_code == 409
        finally:
            release.set()
        assert first.result()["current"].angle_deg == 50
    with pytest.raises(HTTPException):
        inquiry(req)


def test_search_uses_full_precision_before_rounding():
    trials, _, end = execute(
        Journal(),
        Plan(
            action="sweep",
            axis="angle_deg",
            values=[15, 30, 45, 60, 75],
            drag=True,
            wind_mps=-8,
        ),
        "逆风下什么角度最远？",
    )
    best = max(trials, key=lambda t: t.r)
    assert end is None and best.r == 24.711
    assert best.flight.state.angle_deg == pytest.approx(38.12, abs=0.02)
