"""Per-tab journal. Resolve references against immutable snapshots, then commit at most once."""

from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.inquiry import challenge, observation, planner, policy, review, solver
from backend.inquiry.experiments import (
    Stop,
    Trial,
    apply,
    changes,
    checked,
    clarify,
    describe,
    intervention,
    mass_test,
    material_test,
    pair,
    sweep,
)
from backend.inquiry.flight import Conditions, fly
from backend.inquiry.materials import AIR_DENSITY, catalog
from backend.inquiry.planner import Plan
from backend.schemas import GRAVITY_MAP

router = APIRouter(prefix="/api/inquiry")


class Request(BaseModel):
    session: UUID
    revision: int = Field(0, ge=0)
    prompt: str = Field(max_length=500)
    manual: Conditions | None = None
    draft: Conditions | None = None
    focus: observation.Focus | None = None
    prediction: observation.Prediction | None = None
    locks: list[Literal["speed_mps", "angle_deg", "environment"]] = Field(
        default_factory=list, max_length=3
    )
    target: challenge.Target | None = None
    online: bool = True
    prefer_local: bool = False


@dataclass
class Journal:
    states: list[Conditions] = field(default_factory=lambda: [Conditions()])
    path: list[int] = field(default_factory=lambda: [0])
    revision: int = 0
    last: list[Trial] = field(default_factory=list)
    last_answer: str = ""
    last_kind: str = ""
    view_revision: int = 0
    last_evidence: dict = field(default_factory=dict)
    pending: str = ""
    lock: Lock = field(default_factory=Lock)

    @property
    def current(self):
        return self.states[self.path[-1]]

    def ref(self, i):
        if not 0 <= i < len(self.states):
            clarify(f"还没有 #{i}，当前可用编号为 #0 到 #{len(self.states) - 1}。")
        return self.states[i]

    def visible(self):
        return self.last or [Trial("初始 #0", fly(self.ref(0)))]

    def selected(self, focus):
        if not focus:
            clarify("请先点击一条轨迹或数据行，让我知道你指的是哪一条。")
        if focus.revision != self.view_revision or focus.index >= len(self.visible()):
            clarify("原先选择的轨迹已改变，请在新轨迹上重新选点。")
        return self.visible()[focus.index]

    def context(self):
        return {
            "current_id": self.path[-1],
            "current": self.current.model_dump(),
            "pending": self.pending,
            "last_experiment": self.last_kind,
            "last_trials": review.compact(self.last),
            "available_ids": [0, len(self.states) - 1],
            "previous_id": self.path[-2] if len(self.path) > 1 else None,
            "history": {
                i: self.states[i].model_dump()
                for i in range(max(0, len(self.states) - 8), len(self.states))
            },
        }


_sessions = OrderedDict()
_sessions_lock = Lock()


def plan_request(req, j):
    if req.manual:
        return Plan(action="set", **req.manual.model_dump()), "manual"
    early = policy.preflight(req.prompt, j.pending)
    if early:
        return early, "policy"
    q = policy.normalized(req.prompt)
    if policy.pointing(q):
        j.selected(req.focus)
    if j.last and q in (
        "为什么",
        "为什么呢",
        "为什么会这样",
        "各自贡献多少",
        "各自贡献了多少",
        "分别贡献多少",
        "各自的贡献是多少",
        "交互作用呢",
    ):
        return Plan(action="explain"), "policy"
    target = policy.goal(q)
    if (
        j.last_kind == "target"
        and len(j.last) == 2
        and j.last[0].label != "原设定"
        and q in ("低角", "高角", "低抛", "高抛", "选低角", "选高角")
    ):
        return Plan(
            action="set", **j.last[int("高" in q)].flight.state.model_dump()
        ), "policy"
    if (
        target
        and target.solve_for is None
        and not any(
            token in q
            for token in ("速度", "角度", "角", "初速", "speed", "angle", "风", "阻力")
        )
    ):
        clarify("请明确要固定速度调角度，还是固定角度调速度。")
    if req.online and req.prefer_local:
        local = policy.offline(q)
        if local.action != "clarify":
            return local, "local"
    if req.online:
        context = dict(**j.context(), request=req.prompt)
        if req.draft:
            context["draft"] = req.draft.model_dump()
        if req.focus and policy.pointing(q):
            context["selected"] = j.selected(req.focus).flight.state.model_dump()
        p = planner.ask(planner.SYSTEM, context, Plan)
        if p is not None:
            if target and target.solve_for:
                if p.action == "target":
                    params = p.model_dump(exclude_defaults=True) | target.model_dump(
                        exclude_defaults=True
                    )
                    p = Plan(**params)
                elif not any(w in q for w in ("风", "阻力", "月球", "火星")):
                    return target, "policy"
                else:
                    clarify("请分开指定环境和命中条件。")
            return p, "model"
    return policy.offline(q), "fallback" if req.online else "local"


def origin(j, p):
    if p.pick:
        if p.refs or not j.last:
            clarify("请先做一组对比，再指定其中的一条轨迹。")
        key = (lambda t: t.h) if p.pick == "highest" else (lambda t: t.r)
        pick = (min if p.pick == "shortest" else max)(j.last, key=key)
        if sum(key(t) == key(pick) for t in j.last) > 1:
            clarify("有多组结果并列，请指定具体条件。")
        return pick.flight.state
    if p.refs:
        src = j.ref(p.refs[0])
        if p.copy_fields:
            return checked(j.current, **{f: getattr(src, f) for f in p.copy_fields})
        return src
    if p.copy_fields:
        clarify("要从哪次实验恢复这些参数？")
    return j.current


def execute(
    j, p, text, *, focus=None, draft=None, challenge_start=False, from_model=False
):
    current = j.current
    refs = [j.ref(i) for i in p.refs]
    if p.action in ("clarify", "reject"):
        raise Stop(p.reason or "请给出明确、可执行的实验条件。", p.action)
    start = origin(j, p)
    pointer = policy.pointing(policy.normalized(text))
    if pointer:
        if p.refs or p.pick:
            clarify("请只选择画面上的轨迹，或只指定历史编号。")
        start = j.selected(focus).flight.state
    if p.action == "set":
        stated = policy.explicit_start(text)
        if stated:
            start = checked(start, **stated)
    baseline = start
    if (
        draft
        and draft != current
        and p.action in ("set", "sweep", "target", "material_test", "mass_test")
    ):
        edits = {k: getattr(draft, k) for k in changes(current, draft)}
        for name, value in edits.items():
            if (
                not challenge_start
                and getattr(p, name) not in (None, value)
                and name != p.axis
            ):
                clarify("指令与面板中的待提交参数不一致。请修改指令或撤回面板改动。")
        start = checked(start, **edits)
    policy.verify(text, p, start)
    if from_model:
        policy.verify_model(text, p, start, j.pending)
    if p.action == "target":
        if p.solve_for and getattr(p, p.solve_for) is not None:
            clarify("待求变量已被指定，请只固定另一个变量。")
        return solver.solve(apply(start, p), p)
    if p.action == "sweep":
        setup = apply(start, p)
        if p.projectile and p.mass_from is None:
            setup = checked(setup, mass_from=None)
        trials, answer = sweep(setup, p, text)
        return trials, answer, None
    if p.action == "material_test":
        trials, answer = material_test(apply(start, p), p.values)
        return trials, answer, None
    if p.action == "mass_test":
        trials, answer = mass_test(apply(start, p), p.values)
        return trials, answer, None
    if p.action in ("compare", "attribute"):
        if not refs:
            if len(j.path) < 2:
                clarify("需要两次不同的实验。请先调整速度或角度。")
            a, b = j.ref(j.path[-2]), current
            ids = j.path[-2:]
        else:
            a, b = refs[0], refs[1] if len(refs) > 1 else current
            ids = (p.refs + [j.path[-1]])[:2]
        if p.action == "attribute" and set(changes(a, b)) == {"speed_mps", "angle_deg"}:
            trials, answer = intervention(a, b)
        else:
            trials, answer = pair(a, b, f"#{ids[0]}", f"#{ids[1]}")
        return trials, answer, None
    if p.action == "explain":
        if j.last and not refs and not pointer:
            return j.last, j.last_answer, None
        f = fly(start)
        ref = f"#{p.refs[0]}" if p.refs else "选中轨迹" if pointer else "当前"
        settings = "、".join(
            describe(k, getattr(start, k))
            for k in Conditions.model_fields
            if k != "wind_mps" or start.drag
        )
        return (
            [Trial(ref, f)],
            f"{ref} 为{settings}。射程 {f.summary.range_m:.3f} m，最高点 {f.summary.max_height_m:.3f} m，飞行时间 {f.summary.flight_time_s:.3f} s。",
            None,
        )
    if p.action == "undo":
        if len(j.path) < 2:
            clarify("已经是初始状态，没有可撤销的修改。")
        end = j.ref(j.path[-2])
    elif p.action == "reset":
        end = j.ref(0)
    elif p.action == "restore":
        if not refs and not p.pick and not pointer:
            clarify("请提供要恢复的实验编号。")
        end, start = start, current
    elif p.action == "set":
        end = apply(start, p)
        start = baseline
        if start == end and end != current:
            start = current
        if (
            not p.refs
            and not p.pick
            and not pointer
            and not set(p.model_dump(exclude_none=True)).intersection(
                {
                    *Conditions.model_fields,
                    "speed_factor",
                    "delta_speed_mps",
                    "delta_angle_deg",
                }
            )
        ):
            clarify("请给出要修改的参数和数值。")
    else:
        clarify("请给出目标距离和允许修改的变量。")
    if start == end:
        t = Trial("本次", fly(end))
        return (
            [t],
            (
                f"射程 {t.r:.3f} m，最高点 {t.h:.3f} m，"
                f"飞行时间 {t.flight.summary.flight_time_s:.3f} s。"
            ),
            end,
        )
    if set(changes(start, end)) == {"speed_mps", "angle_deg"} and p.action == "set":
        trials, answer = intervention(start, end)
    else:
        trials, answer = pair(
            start,
            end,
            f"#{p.refs[0]}"
            if p.action == "set" and p.refs and not p.copy_fields
            else "选中轨迹"
            if pointer and p.action == "set"
            else "上次",
        )
    return trials, answer, end


def _evaluate(j, p, req, source):
    if p.action == "compare_traces":
        trials = j.visible()
        indices = p.trace_indices
        if (
            source != "policy"
            or len(set(indices)) != 2
            or any(not 0 <= i < len(trials) for i in indices)
        ):
            clarify("请指定表格中两条不同的轨迹，例如“比较 A 和 C”。")
        left, right = indices
        rows = [
            Trial(f"{chr(65 + i)} · {trials[i].label}", trials[i].flight)
            for i in indices
        ]
        a, b = rows
        citation = review.Citation(
            before=left,
            after=right,
            finding=review.supported(a, b),
            direction=review.direction(a, b),
        )
        labels = changes(a.flight.state, b.flight.state)
        answer = (
            f"{a.label} → {b.label}，射程 {a.r:.3f} → {b.r:.3f} m（{b.r - a.r:+.3f} m），"
            f"最高点 {a.h:.3f} → {b.h:.3f} m，飞行时间 "
            f"{a.flight.summary.flight_time_s:.3f} → {b.flight.summary.flight_time_s:.3f} s。"
        )
        if citation.finding == "confounded":
            answer += (
                "同时改变了"
                + "、".join(policy.LABEL[k] for k in labels)
                + "，不能归因于单一因素。"
            )
        else:
            answer += review.explain(citation, trials)
        return (
            [],
            answer,
            None,
            {"citation": citation.model_dump(), "reviewer": "local"},
            None,
        )
    if p.action == "probe":
        j.selected(req.focus)
        answer, evidence = observation.probe(
            j.visible(), req.focus, req.prompt, j.last_evidence.get("shot")
        )
        return [], answer, None, evidence, None
    if req.target and p.action in ("restore", "reset", "undo"):
        clarify("请先结束靶点挑战，再恢复自由实验的条件。")
    trials, answer, end = execute(
        j,
        p,
        req.prompt if not req.manual else "",
        focus=req.focus,
        draft=req.draft,
        challenge_start=bool(req.target),
        from_model=source == "model",
    )
    if end is not None and p.action not in ("undo", "reset"):
        for name in req.locks:
            if getattr(req.draft or j.current, name) != getattr(end, name):
                clarify(f"{policy.LABEL[name]}已锁定，请先解锁再修改。")
    if req.target and p.action in ("set", "target"):
        if end is None:
            return trials, answer, None, {}, answer
        trials, answer, shot = challenge.score(fly(end), req.target)
        return trials, answer, end, {"shot": shot}, answer
    raw = answer
    if trials is j.last and "shot" in j.last_evidence:
        return trials, answer, None, j.last_evidence, raw
    if (j.last_kind if p.action == "explain" else p.action) == "target":
        return trials, answer, end, {}, raw
    answer, evidence = review.review(
        trials,
        req.prompt,
        answer,
        online=req.online
        and not req.manual
        and source not in ("fallback", "local")
        and p.action in ("sweep", "explain", "compare"),
        followup=p.action == "explain",
    )
    return trials, answer, end, evidence, raw


def step(j, req):
    if req.revision != j.revision:
        raise HTTPException(409, "实验记录已变化，请刷新后重试。")
    previous = j.current
    result = {"source": "policy", "plan": {}, "decision": "execute"}
    try:
        indices, rewritten = (
            policy.trace_reference(req.prompt) if not req.manual else ([], req.prompt)
        )
        if len(indices) == 1:
            i = indices[0]
            if i >= len(j.visible()):
                clarify(f"当前表格中没有轨迹 {chr(i + 65)}，请指定已显示的字母。")
            if (
                not req.focus
                and policy.probe_question(policy.normalized(rewritten))
                and not any(
                    word in rewritten
                    for word in (
                        "最高点",
                        "顶点",
                        "落点",
                        "落地",
                        "触墙",
                        "撞墙",
                        "发射时",
                        "起点",
                        "apex",
                        "peak",
                        "landing",
                    )
                )
            ):
                clarify("请指定这条轨迹的一个时刻，例如最高点、落点，或先拖动时间轴。")
            time_s = req.focus.time_s if req.focus else 0
            alignment = req.focus.alignment if req.focus else "time"
            if req.focus:
                old = j.selected(req.focus)
                if alignment == "progress" and old.flight.points[-1].t:
                    time_s *= (
                        j.visible()[i].flight.points[-1].t / old.flight.points[-1].t
                    )
            ref = observation.Focus(
                index=i,
                time_s=time_s,
                revision=j.view_revision,
                alignment=alignment,
            )
            req = req.model_copy(update={"prompt": rewritten, "focus": ref})
            result["selection"] = ref.model_dump()
        if len(indices) == 2:
            p, source = Plan(action="compare_traces", trace_indices=indices), "policy"
        else:
            p, source = plan_request(req, j)
        if not req.manual:
            p = policy.bind_references(policy.normalized(req.prompt), p, j)
        result.update(source=source, plan=p.model_dump(exclude_defaults=True))
        trials, answer, end, evidence, raw_answer = _evaluate(j, p, req, source)
        result["evidence"] = evidence
        if trials and trials is not j.last:
            j.last, j.last_answer, j.last_kind = trials, raw_answer, p.action
            j.view_revision, j.last_evidence = j.revision + 1, evidence
        if (
            req.prediction
            and trials
            and p.action in ("sweep", "set", "material_test", "mass_test", "target")
        ):
            result["feedback"] = observation.feedback(
                req.prediction,
                trials,
                material_test="material_test" in evidence,
                shot=evidence.get("shot"),
            )
        if end is not None and end != previous:
            if p.action == "undo":
                j.path.pop()
            else:
                j.path.append(len(j.states))
                j.states.append(end)
        if end is None and p.action in ("sweep", "material_test", "mass_test"):
            answer += f"（当前设定仍为 #{j.path[-1]}）"
        j.pending = ""
        result.update(
            trials=[{"label": t.label, "sim": t.flight} for t in trials], answer=answer
        )
    except Stop as exc:
        j.pending = req.prompt if exc.decision == "clarify" else ""
        result.update(
            decision=exc.decision, answer=str(exc) + " 实验条件未变。", trials=[]
        )
    j.revision += 1
    return dict(
        **result,
        revision=j.revision,
        view_revision=j.view_revision,
        current_id=j.path[-1],
        current=j.current,
        changed=changes(previous, j.current),
    )


@router.get("/catalog")
def lab_catalog():
    assets = Path(__file__).resolve().parents[2] / "web_demo" / "assets"
    return {
        "bodies": catalog(),
        "gravity": GRAVITY_MAP,
        "density": AIR_DENSITY,
        "initial": fly(Conditions()),
        "model": planner.model_name(),
        "assets": [
            name for name in ("moon", "mars") if (assets / f"{name}.glb").is_file()
        ],
    }


@router.post("/preview")
def preview(conditions: Conditions):
    """A draft may be discarded. It never creates a journal entry."""
    return fly(conditions)


@router.post("/step")
def inquiry(req: Request):
    with _sessions_lock:
        j = _sessions.get(req.session)
        if j is None:
            if req.revision:
                raise HTTPException(409, "会话已过期，请重置。")
            if len(_sessions) >= 128:
                idle = next(
                    (k for k, v in _sessions.items() if not v.lock.locked()), None
                )
                if idle is None:
                    raise HTTPException(503, "实验室繁忙，请稍后重试。")
                del _sessions[idle]
            j = _sessions[req.session] = Journal()
        _sessions.move_to_end(req.session)
        if not j.lock.acquire(blocking=False):
            raise HTTPException(409, "上一轮实验还在执行。")
    try:
        return step(j, req)
    finally:
        j.lock.release()
