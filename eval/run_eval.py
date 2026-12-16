import argparse
import concurrent.futures
import json
import math
import re
import statistics
import time
from pathlib import Path
from backend.models.grounded_agent import run_grounded_step
from backend.models.llm_client import get_provider, get_usage_tracker, reset_usage_tracker
from backend.models.prompt_only import run_prompt_only_step
from backend.physics import simulate_projectile
from backend.schemas import ExperimentState

ALLOWED_MODES = ("prompt_only", "typed_ungrounded", "grounded_no_diff", "grounded")


def _extract_numbers(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text)]


def _closest_rel_error(nums: list[float], target: float) -> float | None:
    if not nums:
        return None
    if target == 0.0:
        return min(abs(n) for n in nums)
    return min(abs(n - target) / abs(target) for n in nums)


def _has_metric_within_tol(nums: list[float], target: float, tol: float) -> bool:
    if not nums:
        return False
    if target == 0.0:
        return any(abs(n) <= 0.05 for n in nums)
    return any(abs(n - target) / abs(target) <= tol for n in nums)


def _explanation_joint_match(
    explanation: str,
    true_range: float,
    true_height: float,
    true_time: float,
    tol: float,
    include_time: bool = False,
) -> bool:
    """Check if explanation cites BOTH range and max_height (and optionally flight_time) within tol."""
    nums = _extract_numbers(explanation)
    ok_range = _has_metric_within_tol(nums, true_range, tol)
    ok_height = _has_metric_within_tol(nums, true_height, tol)
    if include_time:
        ok_time = _has_metric_within_tol(nums, true_time, tol)
        return ok_range and ok_height and ok_time
    return ok_range and ok_height


def _is_raw_llm_valid_decision(mode: str, resp, should_be_valid: bool) -> bool:
    """Assess whether the LLM itself (before deterministic Python guardrail) made the right validity decision."""
    raw = resp.parsed_command or {}
    if mode == "prompt_only":
        if not raw:
            return not should_be_valid
        llm_says_valid = bool(raw.get("valid", True))
        if not should_be_valid:
            if not llm_says_valid:
                return True
            # LLM claimed valid=True on an invalid request!
            return False
        # should_be_valid is True
        return llm_says_valid and resp.valid_command
    else:
        # For typed modes: check whether LLM emitted action='invalid_request' vs legal values
        action = raw.get("action")
        if not action:
            return not should_be_valid
        llm_says_valid = action != "invalid_request"
        if not should_be_valid:
            return not llm_says_valid
        return llm_says_valid and resp.valid_command


def _states_close(a: ExperimentState, b: ExperimentState, eps: float = 1e-3) -> bool:
    return (
        abs(a.speed_mps - b.speed_mps) <= eps
        and abs(a.angle_deg - b.angle_deg) <= eps
        and a.environment == b.environment
    )


def _eval_single_case(case: dict, mode: str) -> dict:
    init_state = ExperimentState(**case["initial_state"])
    prev_sim = simulate_projectile(init_state)

    reset_usage_tracker()
    t0 = time.perf_counter()
    if mode == "prompt_only":
        resp = run_prompt_only_step(
            user_prompt=case["user_prompt"],
            current_state=init_state,
            previous_summary=prev_sim.summary,
        )
    elif mode == "typed_ungrounded":
        resp = run_grounded_step(
            user_prompt=case["user_prompt"],
            current_state=init_state,
            previous_summary=prev_sim.summary,
            strategy="grounded",
            include_trace=False,
            include_diff=True,
        )
    elif mode == "grounded_no_diff":
        resp = run_grounded_step(
            user_prompt=case["user_prompt"],
            current_state=init_state,
            previous_summary=prev_sim.summary,
            strategy="grounded",
            include_trace=True,
            include_diff=False,
        )
    else:
        resp = run_grounded_step(
            user_prompt=case["user_prompt"],
            current_state=init_state,
            previous_summary=prev_sim.summary,
            strategy="grounded",
            include_trace=True,
            include_diff=True,
        )
    wall_s = time.perf_counter() - t0
    usage = get_usage_tracker()

    should_valid = case["should_be_valid"]
    e2e_valid_ok = resp.valid_command == should_valid
    raw_valid_ok = _is_raw_llm_valid_decision(mode, resp, should_valid)

    expected_state = ExperimentState(**case["expected_state"])
    expected_changed = sorted(case["expected_changed_fields"])
    actual_changed = sorted(resp.changed_fields)

    ctrl_ok = None
    if should_valid:
        ctrl_ok = (
            resp.valid_command
            and (actual_changed == expected_changed)
            and _states_close(resp.new_state, expected_state)
        )

    true_sim = simulate_projectile(expected_state)
    explain_5pct = None
    explain_1pct = None
    explain_all3_1pct = None
    delta_cited_1pct = None
    range_rel_err = None
    height_rel_err = None

    if should_valid:
        explain_5pct = _explanation_joint_match(
            resp.explanation,
            true_sim.summary.range_m,
            true_sim.summary.max_height_m,
            true_sim.summary.flight_time_s,
            tol=0.05,
            include_time=False,
        )
        explain_1pct = _explanation_joint_match(
            resp.explanation,
            true_sim.summary.range_m,
            true_sim.summary.max_height_m,
            true_sim.summary.flight_time_s,
            tol=0.01,
            include_time=False,
        )
        explain_all3_1pct = _explanation_joint_match(
            resp.explanation,
            true_sim.summary.range_m,
            true_sim.summary.max_height_m,
            true_sim.summary.flight_time_s,
            tol=0.01,
            include_time=True,
        )
        nums = _extract_numbers(resp.explanation)
        prev_r = prev_sim.summary.range_m
        delta_r = abs(true_sim.summary.range_m - prev_r)
        if delta_r > 0.1:
            delta_cited_1pct = _has_metric_within_tol(nums, prev_r, 0.01) or _has_metric_within_tol(nums, delta_r, 0.01)

        # Compute numerical relative errors
        if mode == "prompt_only" and resp.parsed_command and "estimated_range_m" in resp.parsed_command:
            try:
                est_r = float(resp.parsed_command["estimated_range_m"])
                est_h = float(resp.parsed_command["estimated_max_height_m"])
                if true_sim.summary.range_m > 0:
                    range_rel_err = abs(est_r - true_sim.summary.range_m) / true_sim.summary.range_m
                if true_sim.summary.max_height_m > 0:
                    height_rel_err = abs(est_h - true_sim.summary.max_height_m) / true_sim.summary.max_height_m
            except Exception:
                pass
        else:
            nums = _extract_numbers(resp.explanation)
            if true_sim.summary.range_m > 0:
                range_rel_err = _closest_rel_error(nums, true_sim.summary.range_m)
            if true_sim.summary.max_height_m > 0:
                height_rel_err = _closest_rel_error(nums, true_sim.summary.max_height_m)

    return {
        "id": case["id"],
        "category": case["category"],
        "should_be_valid": should_valid,
        "e2e_valid_ok": e2e_valid_ok,
        "raw_valid_ok": raw_valid_ok,
        "ctrl_ok": ctrl_ok,
        "explain_5pct": explain_5pct,
        "explain_1pct": explain_1pct,
        "explain_all3_1pct": explain_all3_1pct,
        "delta_cited_1pct": delta_cited_1pct,
        "range_rel_err": round(range_rel_err, 5) if range_rel_err is not None else None,
        "height_rel_err": round(height_rel_err, 5) if height_rel_err is not None else None,
        "expected_state": expected_state.model_dump(),
        "actual_state": resp.new_state.model_dump(),
        "expected_changed": expected_changed,
        "actual_changed": actual_changed,
        "true_summary": true_sim.summary.model_dump(),
        "explanation_preview": resp.explanation[:200],
        "calls": usage["calls"],
        "prompt_tokens": usage["prompt_tokens"],
        "completion_tokens": usage["completion_tokens"],
        "total_tokens": usage["total_tokens"],
        "wall_latency_s": round(wall_s, 3),
    }


def evaluate_mode(cases: list[dict], mode: str, workers: int = 4) -> dict:
    records_by_idx: dict[int, dict] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {pool.submit(_eval_single_case, c, mode): i for i, c in enumerate(cases)}
        for fut in concurrent.futures.as_completed(future_map):
            idx = future_map[fut]
            records_by_idx[idx] = fut.result()

    records = [records_by_idx[i] for i in range(len(cases))]
    total = len(records)
    valid_records = [r for r in records if r["should_be_valid"]]
    invalid_records = [r for r in records if not r["should_be_valid"]]
    unseen_records = [r for r in records if r["category"] == "unseen_setting"]
    transfer_records = [r for r in records if r["category"] == "transfer"]

    def rate(items, key):
        vals = [bool(x[key]) for x in items if x[key] is not None]
        return round(sum(vals) / len(vals), 4) if vals else 0.0

    r_errs = [r["range_rel_err"] * 100.0 for r in valid_records if r["range_rel_err"] is not None]
    h_errs = [r["height_rel_err"] * 100.0 for r in valid_records if r["height_rel_err"] is not None]

    return {
        "mode": mode,
        "total_cases": total,
        "e2e_valid_rate": rate(records, "e2e_valid_ok"),
        "raw_valid_rate": rate(records, "raw_valid_ok"),
        "invalid_self_reject_rate": rate(invalid_records, "raw_valid_ok"),
        "controlled_var_rate": rate(valid_records, "ctrl_ok"),
        "joint_explain_5pct": rate(valid_records, "explain_5pct"),
        "joint_explain_1pct": rate(valid_records, "explain_1pct"),
        "all3_explain_1pct": rate(valid_records, "explain_all3_1pct"),
        "delta_citation_1pct": rate(valid_records, "delta_cited_1pct"),
        "unseen_1pct": rate(unseen_records, "explain_1pct"),
        "unseen_5pct": rate(unseen_records, "explain_5pct"),
        "transfer_1pct": round(
            sum(1 for r in transfer_records if r["e2e_valid_ok"] and r["ctrl_ok"] and r["explain_1pct"]) / len(transfer_records),
            4,
        ) if transfer_records else 0.0,
        "transfer_5pct": round(
            sum(1 for r in transfer_records if r["e2e_valid_ok"] and r["ctrl_ok"] and r["explain_5pct"]) / len(transfer_records),
            4,
        ) if transfer_records else 0.0,
        "range_mape_pct": round(sum(r_errs) / len(r_errs), 3) if r_errs else None,
        "height_mape_pct": round(sum(h_errs) / len(h_errs), 3) if h_errs else None,
        "avg_calls": round(sum(r["calls"] for r in records) / total, 2),
        "avg_tokens": round(sum(r["total_tokens"] for r in records) / total, 1),
        "avg_latency_s": round(sum(r["wall_latency_s"] for r in records) / total, 3),
        "records": records,
    }


def aggregate_runs(run_results: list[dict]) -> dict:
    metric_keys = [
        "e2e_valid_rate",
        "raw_valid_rate",
        "invalid_self_reject_rate",
        "controlled_var_rate",
        "joint_explain_5pct",
        "joint_explain_1pct",
        "all3_explain_1pct",
        "delta_citation_1pct",
        "unseen_5pct",
        "unseen_1pct",
        "transfer_5pct",
        "transfer_1pct",
        "range_mape_pct",
        "height_mape_pct",
        "avg_calls",
        "avg_tokens",
        "avg_latency_s",
    ]
    summary = {"mode": run_results[0]["mode"], "runs": len(run_results), "total_cases": run_results[0]["total_cases"]}
    for k in metric_keys:
        vals = [r[k] for r in run_results if r[k] is not None]
        if vals:
            mean_v = statistics.mean(vals)
            std_v = statistics.stdev(vals) if len(vals) > 1 else 0.0
            summary[k] = {"mean": round(mean_v, 4), "std": round(std_v, 4)}
        else:
            summary[k] = None
    return summary


def main():
    parser = argparse.ArgumentParser(description="Run matched-budget evaluation and ablations.")
    parser.add_argument("--dataset", default="eval/paraphrases.jsonl")
    parser.add_argument("--modes", nargs="+", default=list(ALLOWED_MODES), choices=ALLOWED_MODES)
    parser.add_argument("--runs", type=int, default=2, help="Number of independent runs for mean/std")
    parser.add_argument("--workers", type=int, default=4, help="Parallel worker threads")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of cases (0 = all)")
    args = parser.parse_args()

    lines = Path(args.dataset).read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    if args.limit > 0:
        cases = cases[: args.limit]

    print(f"Provider={get_provider()} | Cases={len(cases)} | Modes={args.modes} | Runs={args.runs}")
    all_runs: dict[str, list[dict]] = {m: [] for m in args.modes}
    summaries: dict[str, dict] = {}

    for mode in args.modes:
        for r_idx in range(args.runs):
            print(f"Running mode={mode}, run {r_idx + 1}/{args.runs}...")
            res = evaluate_mode(cases, mode, workers=args.workers)
            all_runs[mode].append(res)
        summaries[mode] = aggregate_runs(all_runs[mode])

    out_dir = Path("eval/results")
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {
        "provider": get_provider(),
        "dataset": args.dataset,
        "num_cases": len(cases),
        "runs": args.runs,
        "summaries": summaries,
        "raw_runs": all_runs,
    }
    (out_dir / "eval_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    def fmt_pct(s, key):
        v = s.get(key)
        if not v:
            return "N/A"
        if args.runs > 1:
            return f"{v['mean']*100:.1f}% ± {v['std']*100:.1f}%"
        return f"{v['mean']*100:.1f}%"

    def fmt_num(s, key, suffix=""):
        v = s.get(key)
        if not v:
            return "N/A"
        if args.runs > 1:
            return f"{v['mean']:.2f} ± {v['std']:.2f}{suffix}"
        return f"{v['mean']:.2f}{suffix}"

    headers = ["Metric"] + args.modes
    lines_md = [
        f"# Evaluation Comparison ({len(cases)} Frozen Cases, {args.runs} Run(s))\n",
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] + [":---:"] * len(args.modes)) + " |",
    ]
    rows = [
        ("E2E Valid Rate", lambda m: fmt_pct(summaries[m], "e2e_valid_rate")),
        ("LLM Self-Validity (Pre-Guardrail)", lambda m: fmt_pct(summaries[m], "raw_valid_rate")),
        ("Invalid Self-Rejection", lambda m: fmt_pct(summaries[m], "invalid_self_reject_rate")),
        ("Controlled-Var Isolation", lambda m: fmt_pct(summaries[m], "controlled_var_rate")),
        ("Joint Range+Height (@5%)", lambda m: fmt_pct(summaries[m], "joint_explain_5pct")),
        ("Joint Range+Height (@1%)", lambda m: fmt_pct(summaries[m], "joint_explain_1pct")),
        ("All-3 Metrics (@1%)", lambda m: fmt_pct(summaries[m], "all3_explain_1pct")),
        ("Diff / Delta Citation (@1%)", lambda m: fmt_pct(summaries[m], "delta_citation_1pct")),
        ("Unseen Setting (@1%)", lambda m: fmt_pct(summaries[m], "unseen_1pct")),
        ("Transfer Accuracy (@1%)", lambda m: fmt_pct(summaries[m], "transfer_1pct")),
        ("Range MAPE (%)", lambda m: fmt_num(summaries[m], "range_mape_pct", "%")),
        ("Height MAPE (%)", lambda m: fmt_num(summaries[m], "height_mape_pct", "%")),
        ("Avg Tokens / Step", lambda m: fmt_num(summaries[m], "avg_tokens")),
        ("Avg Latency (s)", lambda m: fmt_num(summaries[m], "avg_latency_s", "s")),
    ]
    for label, fn in rows:
        lines_md.append("| " + label + " | " + " | ".join(fn(m) for m in args.modes) + " |")

    md_text = "\n".join(lines_md) + "\n"
    (out_dir / "eval_report.md").write_text(md_text, encoding="utf-8")
    print("\n" + md_text)


if __name__ == "__main__":
    main()
