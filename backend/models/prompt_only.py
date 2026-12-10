import json
import re
from typing import Optional
from backend.models.llm_client import generate_with_retry
from backend.physics import simulate_projectile
from backend.schemas import (
    ExperimentState,
    StepResponse,
    TrajectorySummary,
)

BASELINE_SYSTEM_PROMPT = """你是一个 3D 抛体物理实验助手（仅提示词基线模式）。
给定当前实验参数和学习者的自然语言请求，请一次性完成：
1. 决定新的实验参数（speed_mps, angle_deg, environment）。
2. 直接根据你的物理知识估算/预测新实验的射程(range_m)、最大高度(max_height_m)和飞行时间(flight_time_s)，并写一段教学解释（如果学习者提供了预测，顺便点评其预测）。

请用 JSON 格式回复，包含字段：
{
  "valid": true/false,
  "speed_mps": float,
  "angle_deg": float,
  "environment": "earth" | "moon" | "mars",
  "changed_fields": ["..."],
  "estimated_range_m": float,
  "estimated_max_height_m": float,
  "estimated_flight_time_s": float,
  "explanation": "给学习者的中文物理解释（包含你估算的数值和物理原因）"
}
只输出 JSON，不要包含额外文字。"""


def _extract_json(text: str) -> dict:
    cleaned = text.strip()
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if match:
        cleaned = match.group(0)
    return json.loads(cleaned)


def run_prompt_only_step(
    user_prompt: str,
    current_state: ExperimentState,
    prediction: Optional[str] = None,
    previous_summary: Optional[TrajectorySummary] = None,
) -> StepResponse:
    """Baseline: prompt-only model interprets request and explains without typed schema or simulator trace."""
    prompt_body = (
        f"当前状态: speed_mps={current_state.speed_mps}, "
        f"angle_deg={current_state.angle_deg}, environment={current_state.environment}\n"
    )
    if previous_summary is not None:
        prompt_body += (
            f"上一轮参考结果: range_m={previous_summary.range_m}, "
            f"max_height_m={previous_summary.max_height_m}, "
            f"flight_time_s={previous_summary.flight_time_s}\n"
        )
    if prediction:
        prompt_body += f"学习者预测: {prediction}\n"
    prompt_body += f"学习者请求: {user_prompt}"

    raw = generate_with_retry(
        prompt_body,
        system_instruction=BASELINE_SYSTEM_PROMPT,
        temperature=0.3,
    )

    try:
        data = _extract_json(raw)
    except Exception as exc:
        return StepResponse(
            mode="prompt_only",
            valid_command=False,
            error_message=f"基线模型输出无法解析为 JSON: {exc}",
            new_state=current_state,
            explanation=raw or "模型未能生成有效解释。",
            raw_model_output=raw,
        )

    if not data.get("valid", True):
        return StepResponse(
            mode="prompt_only",
            valid_command=False,
            error_message="基线模型判定请求无效",
            parsed_command=data,
            new_state=current_state,
            explanation=data.get("explanation", "请求无效"),
            raw_model_output=raw,
        )

    try:
        new_state = ExperimentState(
            speed_mps=float(data.get("speed_mps", current_state.speed_mps)),
            angle_deg=float(data.get("angle_deg", current_state.angle_deg)),
            environment=data.get("environment", current_state.environment),
        )
    except Exception as exc:
        return StepResponse(
            mode="prompt_only",
            valid_command=False,
            error_message=f"基线模型输出了越界或非法参数: {exc}",
            parsed_command=data,
            new_state=current_state,
            explanation=data.get("explanation", "参数越界"),
            raw_model_output=raw,
        )

    changed = []
    if abs(new_state.speed_mps - current_state.speed_mps) > 1e-6:
        changed.append("speed_mps")
    if abs(new_state.angle_deg - current_state.angle_deg) > 1e-6:
        changed.append("angle_deg")
    if new_state.environment != current_state.environment:
        changed.append("environment")

    # Run simulator only so the 3D frontend can still visualize the trajectory,
    # while keeping the baseline's ungrounded explanation intact for comparison.
    sim = simulate_projectile(new_state)
    return StepResponse(
        mode="prompt_only",
        valid_command=True,
        parsed_command=data,
        new_state=new_state,
        changed_fields=changed,
        simulation=sim,
        explanation=data.get("explanation", ""),
        raw_model_output=raw,
    )
