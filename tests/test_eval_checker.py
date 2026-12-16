from types import SimpleNamespace
from backend.schemas import ExperimentState
from eval.run_eval import (
    _explanation_joint_match,
    _is_raw_llm_valid_decision,
    _states_close,
)


def test_joint_match_strictness():
    # Only range matches, height is wrong -> False
    text_partial = "射程约 82.03 m，最大高度 10.00 m，飞行时间 3.0 s。"
    assert not _explanation_joint_match(text_partial, 82.026, 63.164, 7.172, tol=0.05)

    # Both range and height within 1% -> True
    text_good = "射程为 82.026 m，最大高度 63.164 m，飞行时间 7.172 s。"
    assert _explanation_joint_match(text_good, 82.026, 63.164, 7.172, tol=0.01, include_time=True)

    # Within 5% but outside 1%
    text_approx = "射程约 84.0 m，最大高度约 65.0 m。"
    assert _explanation_joint_match(text_approx, 82.026, 63.164, 7.172, tol=0.05)
    assert not _explanation_joint_match(text_approx, 82.026, 63.164, 7.172, tol=0.01)


def test_raw_llm_validity_check():
    # Prompt-only claimed valid=True on an invalid 120-deg case, even though guardrail stopped it
    resp_bypassed = SimpleNamespace(
        valid_command=False,
        parsed_command={"valid": True, "angle_deg": 120.0},
    )
    assert not _is_raw_llm_valid_decision("prompt_only", resp_bypassed, should_be_valid=False)

    # Prompt-only properly rejected invalid request
    resp_rejected = SimpleNamespace(
        valid_command=False,
        parsed_command={"valid": False},
    )
    assert _is_raw_llm_valid_decision("prompt_only", resp_rejected, should_be_valid=False)


def test_states_close():
    a = ExperimentState(speed_mps=20.0, angle_deg=45.0, environment="earth")
    b = ExperimentState(speed_mps=20.0005, angle_deg=45.0, environment="earth")
    assert _states_close(a, b)
