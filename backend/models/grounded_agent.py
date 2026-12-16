import json
from typing import Optional
from backend.models.llm_client import generate_with_retry
from backend.physics import apply_command, build_diff_summary, simulate_projectile
from backend.schemas import (
    ExperimentState,
    HistoryEntry,
    NLStrategy,
    PhysicsCommand,
    SocraticOutput,
    StepResponse,
    TrajectorySummary,
)

PARSER_SYSTEM_PROMPT = """你是一个严谨的 3D 抛体物理实验指令解析器。
你的唯一任务是把学习者的自然语言请求解析为类型化的 PhysicsCommand JSON。

核心规则（控制变量原则）：
1. 只修改学习者明确要求改变的目标变量！未提及的变量必须保持为 null，绝不能擅自修改。
2. 绝对赋值（如“把角度设为60度”、“速度改成30”）填入 speed_mps / angle_deg / environment；
   相对变化（如“角度再加10度”、“速度翻倍”、“稍微提高一点角度”）填入 delta_speed_mps / delta_angle_deg。
   “稍微/一点点”默认按：角度 ±5 度，速度 ±5 m/s 处理。
3. 逆向靶点反推（如“帮我算出打中 65 米靶子需要多大初速度”）：结合当前重力 g 和未变变量，利用 R = v^2 * sin(2*theta) / g 计算目标 speed_mps 或 angle_deg 并填入对应字段。
4. 环境切换：earth (地球 g=9.81), moon (月球 g=1.62), mars (火星 g=3.71)。
5. 如果请求要求物理上非法的参数（如速度 <= 0、速度 > 200、角度 < 0 或角度 > 90），或完全无关的指令，将 action 设为 "invalid_request" 并填写 reason_if_invalid。
6. 如果要求重置/恢复默认，将 action 设为 "reset"。
7. changed_fields 列出你意图改变的字段名（从 "speed_mps", "angle_deg", "environment" 中选）。"""

EXPLAINER_SYSTEM_PROMPT = """你是一位基于仿真器真值的 3D 物理实验导师。
你会收到“实验参数变更 Diff”和“仿真器精确计算出的轨迹摘要”。
请用清晰、教学导向的中文向学习者解释本次实验结果：
1. 严格引用仿真器给出的真实数值（射程 range_m、最大高度 max_height_m、飞行时间 flight_time_s、重力 gravity_mps2），严禁编造或自行心算覆盖这些数字。
2. 说明哪些变量被改变了、哪些变量保持不变（强调控制变量法）。
3. 如果提供了“上一轮结果”或“学习者预测”，明确对比变化量并点评学习者的预测是否正确、为什么。
4. 控制在 3~5 句话内，简洁直观。"""

GOAL_SEEKING_EXPLAINER_PROMPT = """你是一位 3D 抛体靶点挑战导师。
你会收到当前靶点距离 target_distance_m、是否命中 hit_target（误差 <= 2.0m 算命中）以及仿真器真实轨迹摘要。
1. 明确告知学习者本次实际射程 range_m 与靶点距离的偏差（打近了还是打远了多少米）。
2. 严格引用仿真器真实数值，解释为什么会命中或偏离。
3. 如果未命中，给出一个具体的下一步受控调整建议（只改一个变量）。控制在 3~4 句话内。"""

SOCRATIC_EXPLAINER_PROMPT = """你是一位苏格拉底式物理导师（Socratic Tutor）。
你的目标是引导学习者自己发现物理规律，而不是直接把公式和结论喂给他。
1. 根据仿真器真实数值（必须准确引用 range_m / max_height_m）点评学习者的预测（如果提供了预测）与真实结果的差异。
2. 不要直接给出抛体射程公式！而是提出 1 个启发式问题，引导他思考“为什么这次会变远/变近”。
3. 在 suggested_followup 中给出一条具体的、只改变单个目标变量的自然语言实验指令（如“保持速度不变，把发射角度调到 30 度”），方便学习者一键采纳并继续验证。"""

HISTORY_SUMMARY_PROMPT = """你是一位物理学习诊断专家。请根据学习者的多轮 3D 抛体实验记录（包含每轮指令、预测、参数与仿真射程），生成一份简洁的学习诊断与错题总结：
1. **已掌握的规律**：指出学习者通过哪些控制变量实验验证了哪些结论（如速度增大射程增大、45°附近射程最大、月球低重力射程变远等）。
2. **预测偏差与错题本**：列出学习者“预测与真实仿真结果不符”的轮次（如有），温和地指出直觉误区。
3. **下一步探索建议**：给出 1~2 条有针对性的进阶实验建议。
用清晰的中文分点输出，控制在 250 字以内。"""


UNGROUNDED_EXPLAINER_PROMPT = """你是一位 3D 物理实验导师（无仿真器轨迹接地消融模式）。
你会收到实验参数变更后的新状态（speed_mps, angle_deg, environment）以及被修改的变量。
请根据你的物理知识估算本次实验的射程（range_m）、最大高度（max_height_m）和飞行时间（flight_time_s），并用清晰、教学导向的中文解释：
1. 明确给出你估算的射程、最大高度和飞行时间数值。
2. 说明哪些变量被改变了、哪些变量保持不变。
3. 控制在 3~5 句话内，简洁直观。"""


def run_grounded_step(
    user_prompt: str,
    current_state: ExperimentState,
    prediction: Optional[str] = None,
    previous_summary: Optional[TrajectorySummary] = None,
    strategy: NLStrategy = "grounded",
    target_distance_m: Optional[float] = None,
    include_trace: bool = True,
    include_diff: bool = True,
) -> StepResponse:
    """Typed command parsing -> physics simulator -> strategy-specific trace-grounded explanation."""
    parse_input = (
        f"当前实验状态: speed_mps={current_state.speed_mps}, "
        f"angle_deg={current_state.angle_deg}, environment={current_state.environment}\n"
    )
    if target_distance_m is not None:
        parse_input += f"当前靶点目标距离: {target_distance_m} m\n"
    parse_input += f"学习者请求: {user_prompt}"

    raw_cmd = generate_with_retry(
        parse_input,
        system_instruction=PARSER_SYSTEM_PROMPT,
        response_schema=PhysicsCommand,
        temperature=0.0,
    )

    try:
        cmd = PhysicsCommand.model_validate_json(raw_cmd)
    except Exception as exc:
        return StepResponse(
            mode=strategy,
            valid_command=False,
            error_message=f"命令 Schema 校验失败: {exc}",
            new_state=current_state,
            explanation="抱歉，我未能将该指令解析为合法的实验参数命令，请换一种更明确的表达。",
            raw_model_output=raw_cmd,
        )

    new_state, actual_changed, err = apply_command(current_state, cmd)
    if err is not None:
        return StepResponse(
            mode=strategy,
            valid_command=False,
            error_message=err,
            parsed_command=cmd.model_dump(),
            new_state=current_state,
            explanation=f"无法执行该实验：{err}。当前参数保持不变（速度 {current_state.speed_mps} m/s，角度 {current_state.angle_deg}°）。",
            raw_model_output=raw_cmd,
        )

    sim = simulate_projectile(new_state)
    diff = build_diff_summary(
        current_state,
        previous_summary if include_diff else None,
        new_state,
        sim.summary,
        actual_changed,
    )

    hit_target: Optional[bool] = None
    if strategy == "goal_seeking" and target_distance_m is not None:
        miss_error = round(sim.summary.range_m - target_distance_m, 3)
        hit_target = abs(miss_error) <= 2.0
        diff["target_distance_m"] = target_distance_m
        diff["miss_error_m"] = miss_error
        diff["hit_target"] = hit_target

    if include_trace:
        payload_for_explainer = diff if include_diff else {
            "new_state": new_state.model_dump(),
            "new_summary": sim.summary.model_dump(),
        }
        explain_input = f"仿真器对比数据:\n{json.dumps(payload_for_explainer, ensure_ascii=False, indent=2)}\n"
    else:
        ungrounded_payload = {
            "changed_fields": actual_changed,
            "preserved_fields": diff["preserved_fields"],
            "previous_state": current_state.model_dump(),
            "new_state": new_state.model_dump(),
        }
        explain_input = f"实验参数变更数据（无仿真器结果）:\n{json.dumps(ungrounded_payload, ensure_ascii=False, indent=2)}\n"
    if prediction:
        explain_input += f"学习者赛前预测: {prediction}\n"
    explain_input += f"学习者原始请求: {user_prompt}"

    suggested_followup: Optional[str] = None
    if not include_trace:
        explanation = generate_with_retry(
            explain_input,
            system_instruction=UNGROUNDED_EXPLAINER_PROMPT,
            temperature=0.2,
        ).strip()
    elif strategy == "socratic":
        raw_soc = generate_with_retry(
            explain_input,
            system_instruction=SOCRATIC_EXPLAINER_PROMPT,
            response_schema=SocraticOutput,
            temperature=0.3,
        )
        try:
            soc = SocraticOutput.model_validate_json(raw_soc)
            explanation = soc.explanation.strip()
            suggested_followup = soc.suggested_followup.strip()
        except Exception:
            explanation = raw_soc.strip()
    elif strategy == "goal_seeking":
        explanation = generate_with_retry(
            explain_input,
            system_instruction=GOAL_SEEKING_EXPLAINER_PROMPT,
            temperature=0.2,
        ).strip()
    else:
        explanation = generate_with_retry(
            explain_input,
            system_instruction=EXPLAINER_SYSTEM_PROMPT,
            temperature=0.2,
        ).strip()

    return StepResponse(
        mode=strategy,
        valid_command=True,
        parsed_command=cmd.model_dump(),
        new_state=new_state,
        changed_fields=actual_changed,
        simulation=sim,
        explanation=explanation,
        hit_target=hit_target,
        suggested_followup=suggested_followup,
        raw_model_output=raw_cmd,
    )


def summarize_experiment_history(entries: list[HistoryEntry]) -> str:
    """Summarize multi-turn experiment history and highlight prediction misconceptions."""
    if not entries:
        return "暂无实验记录，请先运行至少 1~2 次实验。"
    payload = [e.model_dump() for e in entries[-10:]]
    prompt = f"以下是学习者最近的实验记录:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
    return generate_with_retry(
        prompt,
        system_instruction=HISTORY_SUMMARY_PROMPT,
        temperature=0.25,
    ).strip()


TUTOR_CHAT_SYSTEM_PROMPT = """你是屏幕右下角的 3D 物理实验小机器人导师“小研”。
学习者正在针对最近一次抛体实验或预测偏差与你对话。
请结合当前实验参数和真实仿真轨迹摘要回复学习者：
1. 如果学习者回答了你之前的苏格拉底提问，先肯定其合理之处或温和纠正物理直觉偏差，必须严格引用真实仿真数值（不可编造数字）。
2. 如果还有进一步验证的价值，在 suggested_followup 中给出一条具体的、只改单个变量的控制实验指令（否则可留空字符串）。
3. 语气亲切简洁，控制在 2~4 句话内。"""


def chat_with_socratic_tutor(
    user_message: str,
    current_state: ExperimentState,
    latest_summary: Optional[TrajectorySummary] = None,
    latest_prediction: Optional[str] = None,
    recent_messages: Optional[list[dict]] = None,
) -> tuple[str, Optional[str]]:
    """Multi-turn conversational reply grounded in the latest simulation state."""
    context = {
        "current_state": current_state.model_dump(),
        "latest_summary": latest_summary.model_dump() if latest_summary else None,
        "latest_prediction": latest_prediction,
        "recent_messages": (recent_messages or [])[-6:],
        "user_message": user_message,
    }
    raw = generate_with_retry(
        json.dumps(context, ensure_ascii=False, indent=2),
        system_instruction=TUTOR_CHAT_SYSTEM_PROMPT,
        response_schema=SocraticOutput,
        temperature=0.35,
    )
    try:
        parsed = SocraticOutput.model_validate_json(raw)
        followup = parsed.suggested_followup.strip() or None
        return parsed.explanation.strip(), followup
    except Exception:
        return raw.strip(), None
