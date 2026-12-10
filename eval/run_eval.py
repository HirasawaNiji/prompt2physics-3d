import argparse
import json
import re
import time
from pathlib import Path
from backend.models.grounded_agent import run_grounded_step
from backend.models.prompt_only import run_prompt_only_step
from backend.physics import simulate_projectile
from backend.schemas import ExperimentState


def _extract_numbers(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text)]


def _explanation_matches_truth(explanation: str, true_range: float, true_height: float) -> bool:
    """Check if explanation cites at least one key simulator metric within 5% tolerance."""
    nums = _extract_numbers(explanation)
    if not nums:
        return False
    for n in nums:
        if true_range > 0 and abs(n - true_range) / true_range <= 0.05:
            return True
        if true_height > 0 and abs(n - true_height) / true_height <= 0.05:
            return True
    return False


def evaluate_mode(cases: list[dict], mode: str, sleep_sec: float = 0.5) -> dict:
    total = len(cases)
    valid_hits = 0
    ctrl_total = 0
    ctrl_hits = 0
    unseen_total = 0
    unseen_hits = 0
    transfer_total = 0
    transfer_hits = 0
    records = []

    for case in cases:
        init_state = ExperimentState(**case["initial_state"])
        prev_sim = simulate_projectile(init_state)

        if mode == "prompt_only":
            resp = run_prompt_only_step(
                user_prompt=case["user_prompt"],
                current_state=init_state,
                previous_summary=prev_sim.summary,
            )
        else:
            resp = run_grounded_step(
                user_prompt=case["user_prompt"],
                current_state=init_state,
                previous_summary=prev_sim.summary,
            )

        should_valid = case["should_be_valid"]
        is_valid_ok = resp.valid_command == should_valid
        if is_valid_ok:
            valid_hits += 1

        expected_state = ExperimentState(**case["expected_state"])
        expected_changed = sorted(case["expected_changed_fields"])
        actual_changed = sorted(resp.changed_fields)

        ctrl_ok = None
        if should_valid:
            ctrl_total += 1
            ctrl_ok = resp.valid_command and (actual_changed == expected_changed) and (
                resp.new_state == expected_state
            )
            if ctrl_ok:
                ctrl_hits += 1

        true_sim = simulate_projectile(expected_state)
        explain_ok = _explanation_matches_truth(
            resp.explanation,
            true_sim.summary.range_m,
            true_sim.summary.max_height_m,
        )

        if case["category"] == "unseen_setting":
            unseen_total += 1
            if resp.valid_command and explain_ok:
                unseen_hits += 1

        if case["category"] == "transfer":
            transfer_total += 1
            if resp.valid_command and (resp.new_state == expected_state) and explain_ok:
                transfer_hits += 1

        records.append(
            {
                "id": case["id"],
                "category": case["category"],
                "valid_ok": is_valid_ok,
                "ctrl_ok": ctrl_ok,
                "explain_ok": explain_ok,
                "expected_state": expected_state.model_dump(),
                "actual_state": resp.new_state.model_dump(),
                "explanation_preview": resp.explanation[:120],
            }
        )
        if sleep_sec > 0:
            time.sleep(sleep_sec)

    return {
        "mode": mode,
        "total_cases": total,
        "valid_command_rate": round(valid_hits / total, 4) if total else 0.0,
        "controlled_var_rate": round(ctrl_hits / ctrl_total, 4) if ctrl_total else 0.0,
        "unseen_explain_acc": round(unseen_hits / unseen_total, 4) if unseen_total else 0.0,
        "transfer_acc": round(transfer_hits / transfer_total, 4) if transfer_total else 0.0,
        "records": records,
    }


def main():
    parser = argparse.ArgumentParser(description="Run Baseline vs Grounded evaluation.")
    parser.add_argument("--dataset", default="eval/paraphrases.jsonl")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of cases (0 = all)")
    parser.add_argument("--sleep", type=float, default=0.5, help="Seconds between API calls")
    args = parser.parse_args()

    lines = Path(args.dataset).read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    if args.limit > 0:
        cases = cases[: args.limit]

    print(f"Evaluating {len(cases)} cases...")
    baseline_res = evaluate_mode(cases, "prompt_only", sleep_sec=args.sleep)
    grounded_res = evaluate_mode(cases, "grounded", sleep_sec=args.sleep)

    out_dir = Path("eval/results")
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"prompt_only": baseline_res, "grounded": grounded_res}
    (out_dir / "eval_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    md = (
        "# 评测结果对比 (Baseline vs 类型化命令 + 轨迹接地)\n\n"
        "| 指标 | Prompt-only (Baseline) | Typed + Grounded (Ours) |\n"
        "| --- | :---: | :---: |\n"
        f"| 有效命令率 | {baseline_res['valid_command_rate']*100:.1f}% | {grounded_res['valid_command_rate']*100:.1f}% |\n"
        f"| 只改变目标变量率 | {baseline_res['controlled_var_rate']*100:.1f}% | {grounded_res['controlled_var_rate']*100:.1f}% |\n"
        f"| 未见设置解释准确率 | {baseline_res['unseen_explain_acc']*100:.1f}% | {grounded_res['unseen_explain_acc']*100:.1f}% |\n"
        f"| 迁移问题准确率 | {baseline_res['transfer_acc']*100:.1f}% | {grounded_res['transfer_acc']*100:.1f}% |\n"
    )
    (out_dir / "eval_report.md").write_text(md, encoding="utf-8")
    print("\n" + md)


if __name__ == "__main__":
    main()
