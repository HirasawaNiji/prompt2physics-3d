"""Physics, grounding and interaction tests for the shared experiment surface."""

from math import hypot, pi, sqrt
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.inquiry import planner
from backend.inquiry.challenge import Target, score
from backend.inquiry.flight import Conditions, fly, integrate
from backend.inquiry.materials import AIR_DENSITY, BODIES
from backend.inquiry.observation import Focus, Prediction, interpolate
from backend.inquiry.planner import Plan
from backend.inquiry.service import Journal, Request, step
from backend.main import app
from eval.interaction_eval import MATERIAL, run


@pytest.fixture
def lab():
    journal = Journal()
    session = uuid4()

    def ask(prompt, **kw):
        req = Request(
            session=session,
            revision=journal.revision,
            prompt=prompt,
            online=kw.pop("online", False),
            **kw,
        )
        return step(journal, req)

    return journal, ask


@pytest.mark.parametrize("name", list(BODIES))
def test_catalog_drives_the_trajectory(name):
    b = BODIES[name]
    vacuum = fly(Conditions(projectile=name))
    assert vacuum.summary == fly(Conditions()).summary
    assert b.area_m2 == pytest.approx(pi * b.diameter_m**2 / 4)
    for world in ("earth", "mars"):
        state = Conditions(
            environment=world,
            projectile=name,
            drag=True,
            speed_mps=160,
            angle_deg=56,
            wind_mps=-12,
        )
        assert state.drag_factor == pytest.approx(
            AIR_DENSITY[world] * b.cd * b.area_m2 / (2 * b.mass_kg)
        )
        f = fly(state)
        ref = integrate(state, dt=0.002, trace=False)
        assert f.summary.range_m == pytest.approx(ref.summary.range_m, abs=0.001)
        assert f.summary.max_height_m == pytest.approx(
            ref.summary.max_height_m, abs=0.001
        )
        assert f.points[-1].y == 0
        assert all(0 <= p.y and p.t < q.t for p, q in zip(f.points, f.points[1:]))
        assert len(f.points) <= 502
    assert b.drag_factor("moon") == 0


def test_tiny_launch_and_reversed_cotton():
    short = fly(Conditions(speed_mps=0.2, angle_deg=10))
    assert short.points[-1].t == pytest.approx(2 * 0.2 * 0.17364818 / 9.81, abs=1e-6)
    assert len(short.points) >= 3
    f = fly(Conditions(projectile="cotton", drag=True, wind_mps=-12))
    assert f.summary.range_m < 0 < max(p.x for p in f.points)
    assert min(p.vx for p in f.points) >= -12


def test_materials_preserve_controls_and_score_only_the_air_pair(lab):
    journal, ask = lab
    data = ask(
        MATERIAL,
        prediction=Prediction(direction="farther", range_m=40, note="area and mass"),
    )
    states = [t["sim"].state for t in data["trials"]]
    assert states == [
        Conditions(projectile=k, drag=d)
        for d in (False, True)
        for k in ("cotton", "watermelon")
    ]
    assert [t["sim"].summary.range_m for t in data["trials"]] == [
        40.775,
        40.775,
        1.548,
        38.064,
    ]
    assert data["feedback"]["before"] == 2 and data["feedback"]["correct"]
    assert data["feedback"]["error_m"] == pytest.approx(1.936)
    assert data["evidence"]["material_test"] == {
        "vacuum_gap_m": 0,
        "air_gap_m": 36.516,
        "interaction_m": 36.516,
    }
    assert journal.path == [0] and journal.current == Conditions()
    four = ask(
        "在空气中比较棉花、西瓜、棒球和篮球", prediction=Prediction(direction="farther")
    )
    assert four["feedback"]["before"] == 0
    assert four["feedback"]["delta_m"] == round(
        journal.last[-1].r - journal.last[0].r, 3
    )


def test_marker_probes_and_letters_are_read_only(lab):
    journal, ask = lab
    ask(MATERIAL)
    old = journal.last
    for q, finding in (
        ("比较A和C", "drag"),
        ("compare A and B", "projectile"),
        ("A组和D组有什么不同？", "confounded"),
    ):
        result = ask(q)
        assert result["evidence"]["citation"]["finding"] == finding
        assert not result["changed"] and result["trials"] == []
    assert ask("比较B和F")["decision"] == "clarify"
    assert ask("比较B和B")["decision"] == "clarify"
    apex = ask("B组最高点的速度是多少")["evidence"]["point"]
    assert abs(apex["vy"]) < 0.001 and apex["vx"] == pytest.approx(sqrt(200), abs=0.01)
    assert ask("C组落地有多远")["evidence"]["point"]["x"] == pytest.approx(
        1.548, abs=0.001
    )
    assert journal.last is old and journal.view_revision == 1
    assert ask("以C为基础，角度再加五度")["current"] == Conditions(
        projectile="cotton", drag=True, angle_deg=50
    )


def test_linked_time_and_progress_probes(lab):
    journal, ask = lab
    ask(MATERIAL)

    def probe(alignment):
        return ask(
            "这里的速度和受力是多少？",
            focus=Focus(revision=1, index=3, time_s=1.4, alignment=alignment),
        )

    actual = probe("time")["evidence"]
    assert actual["peers"][2]["landed"] and actual["point"][
        "gravity_n"
    ] == pytest.approx(39.24)
    relative = probe("progress")["evidence"]
    assert relative["point"] == actual["point"]
    peer = relative["peers"][2]
    assert not peer["landed"]
    expected = (
        1.4 / journal.last[3].flight.points[-1].t * journal.last[2].flight.points[-1].t
    )
    assert peer["t"] == pytest.approx(expected)
    f = journal.last[2].flight
    p = interpolate(f.points, peer["t"])
    assert peer["drag_n"] == pytest.approx(
        0.002 * f.state.drag_factor * hypot(p.vx, p.vy) ** 2
    )
    assert not journal.current.drag
    old = Focus(revision=1, index=2, time_s=1.4)
    assert ask("这里速度多少", focus=old)["decision"] == "clarify"
    ask("角度设为60度")
    assert ask("把这条轨迹的速度减半", focus=old)["decision"] == "clarify"
    assert journal.current == Conditions(angle_deg=60)


@pytest.mark.parametrize(
    ("command", "delta"),
    [
        ("把角度从45度改到60度", {"angle_deg": 60}),
        ("从45°改到60°", {"angle_deg": 60}),
        ("再加五度", {"angle_deg": 50}),
        ("再加两点五米每秒", {"speed_mps": 22.5}),
        ("速度提高50%", {"speed_mps": 30}),
        ("初速度降低25%", {"speed_mps": 15}),
        (
            "Use a cotton ball at 30 degrees and 5 m/s in air.",
            {"projectile": "cotton", "speed_mps": 5, "angle_deg": 30, "drag": True},
        ),
        ("把西瓜换成棉花", {"projectile": "cotton"}),
        ("Set the launch angle to 35 degrees.", {"angle_deg": 35}),
    ],
)
def test_composed_instructions(lab, command, delta):
    _, ask = lab
    r = ask(command)
    assert r["decision"] == "execute"
    assert r["current"] == Conditions(**delta)


@pytest.mark.parametrize(
    "command",
    [
        "换成棉花还是西瓜",
        "不要换成西瓜",
        "角度不变，角度调高10度",
        "比较棉花和羽毛",
        "月球上施加逆风10米每秒",
        "不要空气阻力但加逆风3米每秒",
        "改棉花的质量为100克",
        "切换到木星",
        "从这条轨迹出发角度增加5度",
    ],
)
def test_ambiguous_requests_never_commit(lab, command):
    journal, ask = lab
    r = ask(command)
    assert r["decision"] != "execute"
    assert not r["trials"] and not r["changed"] and journal.states == [Conditions()]


def test_manual_lock_and_typed_language_share_one_journal(lab):
    journal, ask = lab
    initial = ask("", manual=Conditions())
    assert len(initial["trials"]) == 1 and initial["current_id"] == 0
    stage = Conditions(projectile="watermelon", speed_mps=27, angle_deg=18)
    result = ask("发射", manual=stage, draft=stage, locks=["angle_deg"])
    assert result["current"] == stage and result["current_id"] == 1
    assert ask("角度加五度", locks=["angle_deg"])["decision"] == "clarify"
    draft = stage.model_copy(update={"projectile": "cotton", "drag": True})
    assert ask("换成篮球", draft=draft)["decision"] == "clarify"
    assert journal.current == stage
    data = ask("角度加五度", draft=draft)
    assert data["current"] == Conditions(
        projectile="cotton", speed_mps=27, angle_deg=23, drag=True
    )
    assert ask("撤销")["current"] == stage


def test_obstacle_clips_the_real_trace_and_relay_scores_world_coordinates(lab):
    contact = Target(distance_m=65, wall_m=28, wall_height_m=13)
    low = fly(Conditions(speed_mps=40, angle_deg=10))
    trials, _, record = score(low, contact)
    clipped = trials[0].flight
    assert not record["hit"] and record["contact"] == clipped.points[-1]
    assert clipped.points[-1].x == pytest.approx(28, abs=1e-6)
    assert (
        0 < clipped.points[-1].y < 13
        and clipped.summary.flight_time_s < low.summary.flight_time_s
    )
    assert low.points[-1].y == 0
    high = fly(Conditions(speed_mps=27, angle_deg=60))
    _, _, record = score(high, contact)
    assert record["contact"] is None and record["hit"]
    _, ask = lab
    r = ask(
        "",
        manual=Conditions(),
        target=Target(origin_m=100, distance_m=60),
        prediction=Prediction(range_m=60),
    )
    assert r["evidence"]["shot"]["direction"] == -1
    assert r["feedback"]["actual_m"] == 59.225 and r["feedback"]["error_m"] == 0.775
    assert ask("撤销", target=contact)["decision"] == "clarify"


def test_planner_cannot_smuggle_an_extra_edit(lab, monkeypatch):
    journal, ask = lab
    for changed in (
        {"angle_deg": 70},
        {"speed_mps": 55},
        {"environment": "mars"},
        {"drag": True},
    ):

        def wrong(*args, edit=changed, **kwargs):
            return Plan(action="set", projectile="watermelon", **edit)

        monkeypatch.setattr(planner, "ask", wrong)
        r = ask("把实验球换成西瓜", online=True)
        assert r["decision"] == "clarify" and journal.current == Conditions()


def test_preview_is_stateless_and_the_journal_is_authoritative(monkeypatch):
    monkeypatch.setattr(planner, "ask", lambda *args, **kwargs: None)
    with TestClient(app) as client:
        catalog = client.get("/api/inquiry/catalog").json()
        assert set(catalog["bodies"]) == set(BODIES)
        preview = client.post(
            "/api/inquiry/preview", json={"projectile": "cotton", "drag": True}
        ).json()
        assert preview["summary"]["range_m"] == 1.548
        assert (
            client.post(
                "/api/inquiry/preview", json={"environment": "moon", "drag": True}
            ).status_code
            == 422
        )
        session = str(uuid4())
        r = client.post(
            "/api/inquiry/step",
            json={"session": session, "prompt": "换成西瓜", "online": True},
        ).json()
        assert (
            r["source"] == "fallback"
            and r["current"]["projectile"] == "watermelon"
            and not r["current"]["drag"]
        )
        assert (
            client.post(
                "/api/inquiry/estimate", json={"start": {}, "prompt": "改成30度"}
            ).status_code
            == 503
        )
        assert (
            client.post(
                "/api/inquiry/discuss",
                json={
                    "mode": "question",
                    "question": "为什么",
                    "turns": [{"prompt": "换成西瓜", "observations": []}],
                },
            ).status_code
            == 503
        )
        with pytest.raises(ValidationError):
            Focus(index=0, time_s=0, revision=1, speed_mps=999)
        assert client.get("/").text.count('id="viewport"') == 1
        assert "/#challenge" in client.get("/challenge.html").text


def test_matched_interaction_ablation():
    experiment = run()
    assert experiment["point"]["first"] == experiment["letter"]["first"] == 20
    assert experiment["omitted"]["repairs"] == 12
    for condition in experiment.values():
        assert condition["resolved"] == 20 and condition["wrong_commits"] == 0


@pytest.mark.parametrize("scope", ["地球静风空气中", "火星静风空气中", "月球真空中"])
def test_mass_shape_counterfactuals_are_fully_controlled(lab, scope):
    journal, ask = lab
    data = ask("在" + scope + "拆分棉花和西瓜的质量与外形影响")
    assert data["plan"]["action"] == "mass_test"
    a, b, c, d = journal.last
    states = [row.flight.state for row in journal.last]
    assert [s.mass_kg for s in states] == [0.002, 4, 0.002, 4]
    assert [s.projectile for s in states] == [
        "cotton",
        "cotton",
        "watermelon",
        "watermelon",
    ]
    assert all((s.speed_mps, s.angle_deg, s.wind_mps) == (20, 45, 0) for s in states)
    assert states[0].drag_factor == pytest.approx(states[1].drag_factor * 2000)
    assert states[2].drag_factor == pytest.approx(states[3].drag_factor * 2000)
    ev = data["evidence"]["mass_test"]
    assert ev["total_m"] == pytest.approx(ev["mass_m"] + ev["shape_m"])
    assert ev["interaction_m"] == pytest.approx((d.r - c.r) - (b.r - a.r), abs=1e-6)
    if "月球" in scope:
        assert a.r == b.r == c.r == d.r and ev["total_m"] == 0
    else:
        assert b.r > d.r > a.r > c.r
    assert ask("比较 A 和 C")["evidence"]["citation"]["finding"] == "shape"
    assert ask("比较 A 和 B")["evidence"]["citation"]["finding"] == "mass"
    assert "先改质量" in ask("各自贡献多少")["answer"]
    assert journal.path == [0]
    assert ask("采用B组")["current"] == states[1]
    assert ask("角度增加10度")["current"].mass_kg == 4
    r = ask(
        "这条轨迹最高点有多高",
        focus=Focus(index=1, time_s=0, revision=journal.view_revision),
    )
    assert r["evidence"]["point"]["gravity_n"] == pytest.approx(
        4 * b.flight.summary.gravity_mps2
    )
    assert ask("换成篮球")["current"].mass_from is None
    assert ask("撤销")["current"].mass_from == "watermelon"
    default = Conditions(projectile="cotton")
    assert ask("", manual=default)["current"] == default
    assert (
        ask("在地球静风空气中，拆分棉花和西瓜的质量与外形影响")["trials"][1][
            "sim"
        ].summary.range_m
        == 39.801
    )


@pytest.mark.parametrize(
    ("prompt", "field", "value"),
    [
        ("Increase the speed by 20%.", "speed_mps", 24),
        ("Angle +5°", "angle_deg", 50),
        ("角度从45度减到30度", "angle_deg", 30),
        ("保持其他参数不变，将角度从45°提升到60°", "angle_deg", 60),
        ("速度每秒二十五米，角度四十五度", "speed_mps", 25),
        ("初速度三十，发射角四十五度", "speed_mps", 30),
    ],
)
def test_relative_and_spoken_edit_values(lab, prompt, field, value):
    _, ask = lab
    result = ask(prompt)
    assert result["current"] == Conditions(**{field: value})


def test_grid_units_and_question_focus(lab):
    _, ask = lab
    assert ask("比较顺风5米每秒和逆风5米每秒")["plan"]["values"] == [5, -5]
    assert ask("比较15、20、30、35、40、45和60度")["decision"] == "clarify"
    assert ask("角度三十度、六十度和七十五度，其他不变")["plan"]["values"] == [
        30,
        60,
        75,
    ]
    assert (
        ask("对比棉花和西瓜，有和没有空气阻力时有什么区别？")["plan"]["action"]
        == "material_test"
    )
    assert (
        "棉花最早落地"
        in ask("在地球空气中抛出一团棉花和一个西瓜，谁落地更快？")["answer"]
    )
    assert "各组最高点相同" in ask("在地球真空中比较棉花和西瓜的高度")["answer"]
    assert ask("空气中向左吹5米每秒的风")["decision"] == "clarify"
    assert ask("加顺风5米每秒")["current"].wind_mps == 5
    assert ask("让风停下来")["current"] == Conditions(drag=True)
