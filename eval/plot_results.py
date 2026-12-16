import json
from pathlib import Path
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np


def build_fig1(out_dir: Path) -> None:
    """Render Figure 1: Baseline vs. Prompt2Physics-3D decoupled architecture."""
    fig, ax = plt.subplots(figsize=(10.5, 4.15))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 44)
    ax.axis("off")

    def box(x, y, w, h, title, body="", fc="#F8FAFC", ec="#334155", title_c="#0F172A", lw=1.1, fs_t=8.5, fs_b=7.4):
        p = patches.FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.35,rounding_size=0.9",
            facecolor=fc, edgecolor=ec, linewidth=lw,
        )
        ax.add_patch(p)
        if body:
            ax.text(x + w / 2, y + h - 2.1, title, ha="center", va="top", fontsize=fs_t, fontweight="bold", color=title_c)
            ax.text(x + w / 2, y + h - 4.7, body, ha="center", va="top", fontsize=fs_b, color="#334155", linespacing=1.28)
        else:
            ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=fs_t, fontweight="bold", color=title_c, linespacing=1.25)

    def arrow(x1, y1, x2, y2, color="#475569", lw=1.2):
        ax.annotate(
            "", xy=(x2, y2), xytext=(x1, y1),
            arrowprops=dict(arrowstyle="-|>,head_width=0.35,head_length=0.55", color=color, lw=lw),
        )

    # Outer lane backgrounds
    lane_base = patches.FancyBboxPatch((1.2, 26.5), 97.6, 15.8, boxstyle="round,pad=0.2,rounding_size=1.0",
                                       facecolor="#FEF2F2", edgecolor="#FCA5A5", linewidth=0.9, linestyle="--")
    lane_ours = patches.FancyBboxPatch((1.2, 1.5), 97.6, 22.8, boxstyle="round,pad=0.2,rounding_size=1.0",
                                       facecolor="#EFF6FF", edgecolor="#93C5FD", linewidth=0.9)
    ax.add_patch(lane_base)
    ax.add_patch(lane_ours)

    ax.text(2.4, 41.2, "(A) Prompt-Only Baseline (Single Coupled LLM Call)", fontsize=9.0, fontweight="bold", color="#991B1B", va="top")
    ax.text(2.4, 23.2, "(B) Prompt2Physics-3D (Ours): Decoupled Typed Parsing + RK4 Trace Grounding", fontsize=9.0, fontweight="bold", color="#1E3A8A", va="top")

    # --- Top Lane (Baseline) ---
    box(2.8, 28.2, 21.0, 9.8, "Learner Request + State",
        "\"Keep 31 m/s, 27°, switch\nto Mars.\" (or \"+60°\" at 45°)",
        fc="#FFFFFF", ec="#94A3B8")
    arrow(24.2, 33.1, 27.6, 33.1, "#991B1B")

    box(28.0, 28.2, 24.0, 9.8, "Single Prompt-Only LLM",
        "Jointly predicts JSON params,\nmental-math R/H/T & prose",
        fc="#FEE2E2", ec="#DC2626", title_c="#991B1B")
    arrow(52.4, 33.1, 55.8, 33.1, "#991B1B")

    box(56.2, 28.2, 41.0, 9.8, "Observed Failure Modes (Uncoupled / Unchecked)",
        "• State-text split (trans_04): JSON env=\"moon\" vs. text \"Mars\"\n"
        "• Silent clamp (inv_05): 45°+60° rewritten as 60° (valid=true)\n"
        "• Self-rejection: only 43.8%; Diff citation: 43.8%",
        fc="#FFFFFF", ec="#DC2626", title_c="#991B1B", fs_b=7.1)

    # --- Bottom Lane (Ours) ---
    box(2.8, 7.6, 15.5, 11.4, "Input Context",
        "Request u_t\nState s_t=(v0, θ, e)\nPrev summary y_{t-1}",
        fc="#FFFFFF", ec="#64748B")
    arrow(18.7, 13.3, 21.3, 13.3, "#1D4ED8")

    box(21.7, 7.6, 17.5, 11.4, "1. Typed Parser",
        "LLM (T=0.0)\nPhysicsCommand\naction, Δv0, Δθ,\nchanged_fields",
        fc="#DBEAFE", ec="#2563EB", title_c="#1E3A8A")
    arrow(39.6, 13.3, 42.2, 13.3, "#1D4ED8")

    box(42.6, 7.6, 17.8, 11.4, "2. Guardrail + RK4",
        "apply_command()\n0<v0≤200, 0≤θ≤90\nRK4 (Δt=0.01s)\nExact R, H, T, g",
        fc="#DCFCE7", ec="#16A34A", title_c="#14532D")
    arrow(60.8, 13.3, 63.4, 13.3, "#1D4ED8")

    box(63.8, 7.6, 15.6, 11.4, "3. Diff Grounding",
        "build_diff_summary\nChanged vs. kept\nExact ΔR, ΔH, ΔT\n(0.00% MAPE)",
        fc="#FEF9C3", ec="#CA8A04", title_c="#713F12")
    arrow(79.8, 13.3, 82.4, 13.3, "#1D4ED8")

    box(82.8, 7.6, 14.5, 11.4, "4. Tutor + 3D",
        "Grounded / Goal /\nSocratic reply +\nDual 3D overlay\n(100% Diff cite)",
        fc="#DBEAFE", ec="#1D4ED8", title_c="#1E3A8A")

    # Bottom status pills inside Lane B
    ax.text(50.8, 4.0,
            "Invalid Self-Rejection: 100.0%   |   Controlled-Variable Isolation: 100.0%   |   Joint Range+Height (@1%): 100.0%   |   Diff Citation (@1%): 100.0%",
            ha="center", va="center", fontsize=7.5, fontweight="bold", color="#1E3A8A",
            bbox=dict(boxstyle="round,pad=0.35", fc="#FFFFFF", ec="#93C5FD", lw=0.8))

    plt.tight_layout()
    fig.savefig(out_dir / "fig1_pipeline.pdf", bbox_inches="tight")
    fig.savefig(out_dir / "fig1_pipeline.png", dpi=220, bbox_inches="tight")
    plt.close(fig)
    print("Saved fig1_pipeline.pdf and fig1_pipeline.png")


def main():
    report_path = Path("eval/results/eval_report.json")
    data = json.loads(report_path.read_text(encoding="utf-8"))
    summaries = data["summaries"]

    out_dir = Path("report/figures")
    out_dir.mkdir(parents=True, exist_ok=True)
    build_fig1(out_dir)

    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "DejaVu Serif"],
        "font.size": 9.5,
        "axes.labelsize": 9.5,
        "axes.titlesize": 10.5,
        "legend.fontsize": 8.2,
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "axes.spines.top": False,
        "axes.spines.right": False,
    })

    modes = ["prompt_only", "typed_ungrounded", "grounded_no_diff", "grounded"]
    mode_labels = [
        "Prompt-Only\n(Baseline)",
        "Typed\n(No Trace)",
        "Grounded\n(No Diff)",
        "Typed + Trace\n(Ours)",
    ]
    colors = ["#C0392B", "#E67E22", "#5DADE2", "#1F618D"]

    # --- Figure 2: Main Bar Comparison + Error vs Cost ---
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(10.2, 3.6), gridspec_kw={"width_ratios": [1.55, 1.0]}
    )

    metrics = [
        ("raw_valid_rate", "LLM Self-Validity"),
        ("invalid_self_reject_rate", "Invalid Self-Reject"),
        ("controlled_var_rate", "Controlled-Var Isol."),
        ("delta_citation_1pct", "Diff Citation (@1%)"),
    ]

    x = np.arange(len(metrics))
    width = 0.19

    for i, (mode, label, color) in enumerate(zip(modes, mode_labels, colors)):
        means = [summaries[mode][m]["mean"] * 100.0 for m, _ in metrics]
        stds = [summaries[mode][m]["std"] * 100.0 for m, _ in metrics]
        offset = (i - 1.5) * width
        bars = ax1.bar(
            x + offset,
            means,
            width,
            yerr=stds,
            capsize=2.5,
            label=label.replace("\n", " "),
            color=color,
            edgecolor="white",
            linewidth=0.6,
            error_kw={"elinewidth": 0.9, "ecolor": "#333333"},
        )
        for b, val, sd in zip(bars, means, stds):
            ax1.text(
                b.get_x() + b.get_width() / 2,
                min(val + sd + 2.0, 106.0),
                f"{val:.0f}" if val in (100.0, 0.0) else f"{val:.1f}",
                ha="center",
                va="bottom",
                fontsize=7.0,
                color="#222222",
            )

    ax1.set_xticks(x)
    ax1.set_xticklabels([label for _, label in metrics])
    ax1.set_ylim(0, 116)
    ax1.set_ylabel("Accuracy / Rate (%)")
    ax1.set_title("(a) Reliability & Trace Grounding Breakdown (48 cases, 2 runs)", pad=26)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, 1.13),
        frameon=False,
        ncol=4,
        columnspacing=0.9,
        handletextpad=0.4,
    )

    # Panel (b): Numerical Error (Max of Range/Height MAPE) vs Token Cost
    short_labels = ["Prompt-Only", "Typed (No Trace)", "Grounded (No Diff)", "Ours (Full)"]
    tokens = [summaries[m]["avg_tokens"]["mean"] for m in modes]
    delta_scores = [summaries[m]["delta_citation_1pct"]["mean"] * 100.0 for m in modes]
    reject_scores = [summaries[m]["invalid_self_reject_rate"]["mean"] * 100.0 for m in modes]
    overall_reliability = [
        (summaries[m]["invalid_self_reject_rate"]["mean"]
         + summaries[m]["controlled_var_rate"]["mean"]
         + summaries[m]["delta_citation_1pct"]["mean"]) / 3.0 * 100.0
        for m in modes
    ]
    latencies = [summaries[m]["avg_latency_s"]["mean"] for m in modes]

    for mode, slabel, color, tok, rel, lat in zip(
        modes, short_labels, colors, tokens, overall_reliability, latencies
    ):
        ax2.scatter(tok, rel, s=110, color=color, edgecolors="#222222", linewidths=0.8, zorder=4)
        if mode == "prompt_only":
            xytext = (tok + 25, rel + 2)
        elif mode == "typed_ungrounded":
            xytext = (tok - 265, rel + 4.5)
        elif mode == "grounded_no_diff":
            xytext = (tok - 285, rel - 11.5)
        else:
            xytext = (tok - 245, rel - 8.5)
        ax2.annotate(
            f"{slabel}\n({rel:.1f}%, {lat:.1f}s)",
            xy=(tok, rel),
            xytext=xytext,
            fontsize=7.6,
            color="#111111",
            arrowprops=dict(arrowstyle="-", color=color, lw=0.8, shrinkA=2, shrinkB=5),
            bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=color, alpha=0.94, lw=0.9),
        )

    ax2.set_xlim(900, 1820)
    ax2.set_ylim(48, 108)
    ax2.set_xlabel("Average Tokens per Step (Matched Model: DeepSeek Flash)")
    ax2.set_ylabel("Composite Reliability Score (%)")
    ax2.set_title("(b) Reliability vs. Token Cost Frontier", pad=26)
    ax2.grid(True, linestyle="--", alpha=0.35)

    plt.tight_layout()
    fig.savefig(out_dir / "fig2_eval.pdf", bbox_inches="tight")
    fig.savefig(out_dir / "fig2_eval.png", dpi=220, bbox_inches="tight")
    plt.close(fig)
    print("Saved fig2_eval.pdf and fig2_eval.png")


if __name__ == "__main__":
    main()
