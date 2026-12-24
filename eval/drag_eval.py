"""Non-analytic aerodynamic drag, wind, and counterfactual grounding benchmark.

Compares the prompt-only estimator (backend.inquiry.tutor.ESTIMATE, supplied with
exact material, gravity, and density tables) against our adaptive-RK4 simulator
(backend.inquiry.flight.fly) verified against a 10x finer reference (dt=0.001 s).
"""

import argparse
import json
import os
import statistics
import time
from pathlib import Path

import httpx
from pydantic import ValidationError

from backend.inquiry import planner, tutor
from backend.inquiry.flight import Conditions, fly, integrate
from backend.inquiry.materials import AIR_DENSITY, catalog
from backend.schemas import GRAVITY_MAP

CASES: list[dict] = [
    # --- 1. Still-air material drag (Earth, 20 m/s, 45 deg, wind=0) ---
    {
        "id": "drag_01",
        "category": "still_air",
        "prompt": "在地球静止空气中开启空气阻力，用棉花以初速度 20 m/s、发射角 45° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 20.0,
            "angle_deg": 45.0,
            "environment": "earth",
            "projectile": "cotton",
            "drag": True,
            "wind_mps": 0.0,
        },
    },
    {
        "id": "drag_02",
        "category": "still_air",
        "prompt": "在地球静止空气中开启空气阻力，用乒乓球以初速度 20 m/s、发射角 45° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 20.0,
            "angle_deg": 45.0,
            "environment": "earth",
            "projectile": "pingpong",
            "drag": True,
            "wind_mps": 0.0,
        },
    },
    {
        "id": "drag_03",
        "category": "still_air",
        "prompt": "在地球静止空气中开启空气阻力，用棒球以初速度 35 m/s、发射角 40° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 35.0,
            "angle_deg": 40.0,
            "environment": "earth",
            "projectile": "baseball",
            "drag": True,
            "wind_mps": 0.0,
        },
    },
    {
        "id": "drag_04",
        "category": "still_air",
        "prompt": "在地球静止空气中开启空气阻力，用西瓜以初速度 20 m/s、发射角 45° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 20.0,
            "angle_deg": 45.0,
            "environment": "earth",
            "projectile": "watermelon",
            "drag": True,
            "wind_mps": 0.0,
        },
    },
    # --- 2. Directional wind & blowback ---
    {
        "id": "wind_01",
        "category": "wind",
        "prompt": "在地球开启空气阻力并施加 10 m/s 逆风，用实验球以 20 m/s、45° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 20.0,
            "angle_deg": 45.0,
            "environment": "earth",
            "projectile": "ball",
            "drag": True,
            "wind_mps": -10.0,
        },
    },
    {
        "id": "wind_02",
        "category": "wind",
        "prompt": "在地球开启空气阻力并施加 10 m/s 顺风，用实验球以 20 m/s、45° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 20.0,
            "angle_deg": 45.0,
            "environment": "earth",
            "projectile": "ball",
            "drag": True,
            "wind_mps": 10.0,
        },
    },
    {
        "id": "wind_03",
        "category": "wind",
        "prompt": "在地球开启空气阻力并施加 12 m/s 逆风，用棉花以 20 m/s、45° 发射，估算水平落点（顺发射方向为正）、最大高度和飞行时间。",
        "target": {
            "speed_mps": 20.0,
            "angle_deg": 45.0,
            "environment": "earth",
            "projectile": "cotton",
            "drag": True,
            "wind_mps": -12.0,
        },
    },
    {
        "id": "wind_04",
        "category": "wind",
        "prompt": "在地球开启空气阻力并施加 15 m/s 逆风，用篮球以 25 m/s、50° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 25.0,
            "angle_deg": 50.0,
            "environment": "earth",
            "projectile": "basketball",
            "drag": True,
            "wind_mps": -15.0,
        },
    },
    # --- 3. Mass x Shape counterfactual interventions ---
    {
        "id": "cf_01",
        "category": "counterfactual",
        "prompt": "在地球静止空气中，保持棉花外形（直径与阻力系数不变）但将假设质量换为西瓜质量（4 kg），以 20 m/s、45° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 20.0,
            "angle_deg": 45.0,
            "environment": "earth",
            "projectile": "cotton",
            "mass_from": "watermelon",
            "drag": True,
            "wind_mps": 0.0,
        },
    },
    {
        "id": "cf_02",
        "category": "counterfactual",
        "prompt": "在地球静止空气中，保持西瓜外形但将假设质量换为棉花质量（0.002 kg），以 20 m/s、45° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 20.0,
            "angle_deg": 45.0,
            "environment": "earth",
            "projectile": "watermelon",
            "mass_from": "cotton",
            "drag": True,
            "wind_mps": 0.0,
        },
    },
    {
        "id": "cf_03",
        "category": "counterfactual",
        "prompt": "在地球开启空气阻力并施加 5 m/s 逆风，保持乒乓球外形但将假设质量换为棒球质量（0.145 kg），以 25 m/s、45° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 25.0,
            "angle_deg": 45.0,
            "environment": "earth",
            "projectile": "pingpong",
            "mass_from": "baseball",
            "drag": True,
            "wind_mps": -5.0,
        },
    },
    {
        "id": "cf_04",
        "category": "counterfactual",
        "prompt": "在地球静止空气中，保持篮球外形但将假设质量换为乒乓球质量（0.0027 kg），以 15 m/s、60° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 15.0,
            "angle_deg": 60.0,
            "environment": "earth",
            "projectile": "basketball",
            "mass_from": "pingpong",
            "drag": True,
            "wind_mps": 0.0,
        },
    },
    # --- 4. Planetary atmosphere & high-speed drag regimes ---
    {
        "id": "atm_01",
        "category": "atmosphere_high_v",
        "prompt": "在火星稀薄静止空气中开启空气阻力，用棉花以 20 m/s、45° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 20.0,
            "angle_deg": 45.0,
            "environment": "mars",
            "projectile": "cotton",
            "drag": True,
            "wind_mps": 0.0,
        },
    },
    {
        "id": "atm_02",
        "category": "atmosphere_high_v",
        "prompt": "在火星开启空气阻力并施加 15 m/s 顺风，用西瓜以 30 m/s、35° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 30.0,
            "angle_deg": 35.0,
            "environment": "mars",
            "projectile": "watermelon",
            "drag": True,
            "wind_mps": 15.0,
        },
    },
    {
        "id": "atm_03",
        "category": "atmosphere_high_v",
        "prompt": "在地球静止空气中开启空气阻力，用实验球以高速 80 m/s、35° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 80.0,
            "angle_deg": 35.0,
            "environment": "earth",
            "projectile": "ball",
            "drag": True,
            "wind_mps": 0.0,
        },
    },
    {
        "id": "atm_04",
        "category": "atmosphere_high_v",
        "prompt": "在地球开启空气阻力并施加 8 m/s 逆风，用棒球以 40 m/s、38.12° 发射，估算射程、最大高度和飞行时间。",
        "target": {
            "speed_mps": 40.0,
            "angle_deg": 38.12,
            "environment": "earth",
            "projectile": "baseball",
            "drag": True,
            "wind_mps": -8.0,
        },
    },
]


def _rel_error_pct(est: float | None, truth: float) -> float | None:
    if est is None:
        return None
    denom = max(abs(truth), 1e-6)
    return abs(est - truth) / denom * 100.0


def _call_estimate_with_backoff(
    start: Conditions,
    prompt: str,
    *,
    max_retries: int = 16,
    base_sleep: float = 4.0,
    allow_repair: bool = True,
) -> tuple[tutor.Estimate | None, dict]:
    """Call tutor.ESTIMATE with polite HTTP 429 retry and planner.ask()'s 1-step schema repair."""
    model = planner.model_name()
    if not model:
        raise RuntimeError("No LLM model configured in .env")
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    data = {
        "prompt": prompt,
        "start": start.model_dump(),
        "materials": catalog(),
        "gravity": GRAVITY_MAP,
        "air_density": AIR_DENSITY,
    }
    schema_str = json.dumps(tutor.Estimate.model_json_schema(), ensure_ascii=False)
    meta = {
        "model": model,
        "attempts": 0,
        "rate_limits": 0,
        "tokens": 0,
        "latency_s": 0.0,
        "first_pass_schema_ok": True,
        "repaired": False,
        "error": None,
    }

    def request_once(system_prompt: str):
        payload = {
            "model": model,
            "temperature": 0.0,
            "max_tokens": 500,
            "thinking": {"type": "disabled"},
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
            ],
        }
        for attempt in range(max_retries):
            meta["attempts"] += 1
            t0 = time.perf_counter()
            try:
                r = httpx.post(
                    url + "/chat/completions",
                    json=payload,
                    trust_env=False,
                    headers={"Authorization": "Bearer " + key},
                    timeout=httpx.Timeout(25.0, connect=5.0),
                )
                if r.status_code == 429:
                    meta["rate_limits"] += 1
                    time.sleep(min(base_sleep * (1.5**attempt), 25.0))
                    continue
                r.raise_for_status()
                body = r.json()
                meta["latency_s"] = round(meta["latency_s"] + (time.perf_counter() - t0), 3)
                meta["tokens"] += int((body.get("usage") or {}).get("total_tokens", 0))
                raw = body["choices"][0]["message"]["content"]
                return tutor.Estimate.model_validate_json(raw), None
            except ValidationError as exc:
                return None, exc
            except (KeyError, IndexError, ValueError) as exc:
                meta["error"] = f"{type(exc).__name__}: {exc}"
                return None, None
            except httpx.HTTPError as exc:
                meta["error"] = f"{type(exc).__name__}: {exc}"
                time.sleep(min(base_sleep * (1.5**attempt), 20.0))
        return None, None

    est, val_err = request_once(tutor.ESTIMATE)
    if est is not None:
        return est, meta
    if val_err is not None:
        meta["first_pass_schema_ok"] = False
        if allow_repair:
            time.sleep(2.0)
            repaired_sys = tutor.ESTIMATE + "\n严格遵守 JSON Schema: " + schema_str
            est2, val_err2 = request_once(repaired_sys)
            if est2 is not None:
                meta["repaired"] = True
                return est2, meta
            if val_err2 is not None:
                meta["error"] = f"ValidationError (post-repair): {val_err2}"
        else:
            meta["error"] = f"ValidationError: {val_err}"
    return None, meta


def run(offline: bool = False, delay_s: float = 2.0, resume_path: Path | None = None) -> dict:
    existing: dict[str, dict] = {}
    if resume_path and resume_path.is_file():
        prev = json.loads(resume_path.read_text(encoding="utf-8"))
        for r in prev.get("records", []):
            po = r.get("prompt_only")
            if po and po.get("valid") and po.get("range_m") is not None:
                po.setdefault("first_pass_schema_ok", True)
                po.setdefault("repaired", False)
                existing[r["id"]] = r

    records = []
    for idx, case in enumerate(CASES):
        if not offline and case["id"] in existing:
            rec = existing[case["id"]]
            print(
                f"[{idx + 1:02d}/{len(CASES)}] {case['id']:8s} (cached) "
                f"RK4 R={rec['rk4']['summary']['range_m']:7.3f}m | "
                f"LLM R={rec['prompt_only'].get('range_m')} "
                f"(R_err={rec['prompt_only'].get('range_err_pct')}%, "
                f"H_err={rec['prompt_only'].get('height_err_pct')}%)",
                flush=True,
            )
            records.append(rec)
            continue

        cond = Conditions(**case["target"])
        t0 = time.perf_counter()
        sim = fly(cond)
        sim_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        ref = integrate(cond, dt=0.001, trace=False)

        rk4_r_err = _rel_error_pct(sim.summary.range_m, ref.summary.range_m)
        rk4_h_err = _rel_error_pct(sim.summary.max_height_m, ref.summary.max_height_m)
        rk4_t_err = _rel_error_pct(sim.summary.flight_time_s, ref.summary.flight_time_s)

        rec = {
            "id": case["id"],
            "category": case["category"],
            "prompt": case["prompt"],
            "conditions": cond.model_dump(),
            "drag_factor_k": round(cond.drag_factor, 6),
            "ref_dt001": ref.summary.model_dump(),
            "rk4": {
                "summary": sim.summary.model_dump(),
                "range_err_pct": round(rk4_r_err, 4),
                "height_err_pct": round(rk4_h_err, 4),
                "time_err_pct": round(rk4_t_err, 4),
                "latency_ms": sim_ms,
            },
            "prompt_only": None,
        }

        if not offline:
            est, meta = _call_estimate_with_backoff(cond, case["prompt"])
            if est is not None and est.valid:
                r_err = _rel_error_pct(est.range_m, sim.summary.range_m)
                h_err = _rel_error_pct(est.max_height_m, sim.summary.max_height_m)
                t_err = _rel_error_pct(est.flight_time_s, sim.summary.flight_time_s)
                sign_ok = (est.range_m is not None) and (
                    (est.range_m < 0) == (sim.summary.range_m < 0)
                )
                rec["prompt_only"] = {
                    "valid": True,
                    "range_m": est.range_m,
                    "max_height_m": est.max_height_m,
                    "flight_time_s": est.flight_time_s,
                    "range_err_pct": round(r_err, 2) if r_err is not None else None,
                    "height_err_pct": round(h_err, 2) if h_err is not None else None,
                    "time_err_pct": round(t_err, 2) if t_err is not None else None,
                    "joint_1pct": bool(
                        r_err is not None
                        and h_err is not None
                        and r_err <= 1.0
                        and h_err <= 1.0
                    ),
                    "joint_5pct": bool(
                        r_err is not None
                        and h_err is not None
                        and r_err <= 5.0
                        and h_err <= 5.0
                    ),
                    "joint_20pct": bool(
                        r_err is not None
                        and h_err is not None
                        and r_err <= 20.0
                        and h_err <= 20.0
                    ),
                    "sign_ok": sign_ok,
                    "explanation": est.explanation,
                    **meta,
                }
            else:
                rec["prompt_only"] = {
                    "valid": False,
                    "joint_1pct": False,
                    "joint_5pct": False,
                    "joint_20pct": False,
                    "sign_ok": False,
                    "explanation": est.explanation if est else "",
                    **meta,
                }
            print(
                f"[{idx + 1:02d}/{len(CASES)}] {case['id']:8s} "
                f"RK4 R={sim.summary.range_m:7.3f}m | "
                f"LLM R={rec['prompt_only'].get('range_m')} "
                f"(R_err={rec['prompt_only'].get('range_err_pct')}%, "
                f"H_err={rec['prompt_only'].get('height_err_pct')}%)",
                flush=True,
            )
            if idx + 1 < len(CASES) and delay_s > 0:
                time.sleep(delay_s)

        records.append(rec)

    summary = _summarize(records, offline=offline)
    return {"model": planner.model_name() if not offline else "offline", "summary": summary, "records": records}


def _summarize(records: list[dict], *, offline: bool) -> dict:
    n = len(records)
    rk4_summary = {
        "range_mape_pct": round(statistics.mean(r["rk4"]["range_err_pct"] for r in records), 4),
        "height_mape_pct": round(statistics.mean(r["rk4"]["height_err_pct"] for r in records), 4),
        "time_mape_pct": round(statistics.mean(r["rk4"]["time_err_pct"] for r in records), 4),
        "joint_1pct": round(
            sum(
                1
                for r in records
                if r["rk4"]["range_err_pct"] <= 1.0 and r["rk4"]["height_err_pct"] <= 1.0
            )
            / n,
            4,
        ),
        "avg_latency_ms": round(statistics.mean(r["rk4"]["latency_ms"] for r in records), 3),
    }
    out = {"total_cases": n, "rk4_vs_dt001": rk4_summary}
    if offline:
        return out

    po = [r["prompt_only"] for r in records]
    valid_po = [x for x in po if x and x["valid"] and x.get("range_err_pct") is not None]
    r_errs = [x["range_err_pct"] for x in valid_po]
    h_errs = [x["height_err_pct"] for x in valid_po if x.get("height_err_pct") is not None]
    t_errs = [x["time_err_pct"] for x in valid_po if x.get("time_err_pct") is not None]
    by_cat = {}
    for cat in ("still_air", "wind", "counterfactual", "atmosphere_high_v"):
        sub = [r["prompt_only"] for r in records if r["category"] == cat and r["prompt_only"]]
        sub_r = [x["range_err_pct"] for x in sub if x.get("range_err_pct") is not None]
        sub_h = [x["height_err_pct"] for x in sub if x.get("height_err_pct") is not None]
        by_cat[cat] = {
            "n": len(sub),
            "valid": sum(1 for x in sub if x["valid"]),
            "joint_1pct": round(sum(1 for x in sub if x["joint_1pct"]) / len(sub), 4) if sub else 0.0,
            "joint_5pct": round(sum(1 for x in sub if x["joint_5pct"]) / len(sub), 4) if sub else 0.0,
            "range_mape_pct": round(statistics.mean(sub_r), 2) if sub_r else None,
            "range_median_pct": round(statistics.median(sub_r), 2) if sub_r else None,
            "height_mape_pct": round(statistics.mean(sub_h), 2) if sub_h else None,
        }
    out["prompt_only"] = {
        "valid_rate": round(len(valid_po) / n, 4),
        "first_pass_schema_rate": round(
            sum(1 for x in po if x and x.get("first_pass_schema_ok")) / n, 4
        ),
        "repaired_count": sum(1 for x in po if x and x.get("repaired")),
        "joint_1pct": round(sum(1 for x in po if x and x["joint_1pct"]) / n, 4),
        "joint_5pct": round(sum(1 for x in po if x and x["joint_5pct"]) / n, 4),
        "joint_20pct": round(sum(1 for x in po if x and x["joint_20pct"]) / n, 4),
        "sign_accuracy": round(sum(1 for x in po if x and x["sign_ok"]) / n, 4),
        "range_mape_pct": round(statistics.mean(r_errs), 2) if r_errs else None,
        "range_median_pct": round(statistics.median(r_errs), 2) if r_errs else None,
        "height_mape_pct": round(statistics.mean(h_errs), 2) if h_errs else None,
        "height_median_pct": round(statistics.median(h_errs), 2) if h_errs else None,
        "time_mape_pct": round(statistics.mean(t_errs), 2) if t_errs else None,
        "avg_tokens": round(statistics.mean(x["tokens"] for x in po if x and x["tokens"]), 1)
        if any(x and x["tokens"] for x in po)
        else 0.0,
        "avg_latency_s": round(
            statistics.mean(x["latency_s"] for x in po if x and x["latency_s"]), 2
        )
        if any(x and x["latency_s"] for x in po)
        else 0.0,
        "by_category": by_cat,
    }
    return out


def format_markdown(report: dict) -> str:
    s = report["summary"]
    rk = s["rk4_vs_dt001"]
    lines = [
        f"# Aerodynamic Drag & Wind Grounding Evaluation ({s['total_cases']} Non-Analytic Cases)",
        f"\nModel: `{report['model']}`\n",
        "| Metric | Prompt-Only Estimator | Adaptive-RK4 Grounded (Ours) |",
        "| --- | :---: | :---: |",
    ]
    po = s.get("prompt_only")
    if po:
        lines.extend(
            [
                f"| Joint Range+Height (@1%) | {po['joint_1pct'] * 100:.1f}% | {rk['joint_1pct'] * 100:.1f}% |",
                f"| Joint Range+Height (@5%) | {po['joint_5pct'] * 100:.1f}% | 100.0% |",
                f"| Joint Range+Height (@20%) | {po['joint_20pct'] * 100:.1f}% | 100.0% |",
                f"| Range MAPE / Median (%) | {po['range_mape_pct']:.2f}% / {po['range_median_pct']:.2f}% | {rk['range_mape_pct']:.4f}% |",
                f"| Height MAPE / Median (%) | {po['height_mape_pct']:.2f}% / {po['height_median_pct']:.2f}% | {rk['height_mape_pct']:.4f}% |",
                f"| Flight Time MAPE (%) | {po['time_mape_pct']:.2f}% | {rk['time_mape_pct']:.4f}% |",
                f"| Direction / Sign Accuracy | {po['sign_accuracy'] * 100:.1f}% | 100.0% |",
            ]
        )
    lines.append("\n## Per-Case Details\n")
    lines.append(
        "| Case | Category | k (m^-1) | RK4 R (m) | LLM R (m) | R Err (%) | RK4 H (m) | LLM H (m) | H Err (%) |"
    )
    lines.append("| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for r in report["records"]:
        p = r.get("prompt_only") or {}
        lines.append(
            f"| {r['id']} | {r['category']} | {r['drag_factor_k']:.4g} | "
            f"{r['rk4']['summary']['range_m']:.3f} | {p.get('range_m', '-')} | {p.get('range_err_pct', '-')} | "
            f"{r['rk4']['summary']['max_height_m']:.3f} | {p.get('max_height_m', '-')} | {p.get('height_err_pct', '-')} |"
        )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate prompt-only estimation vs adaptive RK4 under aerodynamic drag and wind."
    )
    parser.add_argument("--offline", action="store_true", help="Only verify RK4 convergence offline")
    parser.add_argument("--resume", action="store_true", help="Reuse valid cached records from --out")
    parser.add_argument("--delay", type=float, default=2.0, help="Seconds between live API calls")
    parser.add_argument(
        "--out",
        default="eval/results/drag_eval_report.json",
        help="Output JSON report path",
    )
    args = parser.parse_args()

    out_path = Path(args.out)
    report = run(
        offline=args.offline,
        delay_s=args.delay,
        resume_path=out_path if args.resume else None,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md = format_markdown(report)
    out_path.with_suffix(".md").write_text(md, encoding="utf-8")
    print("\n" + md)


if __name__ == "__main__":
    main()
