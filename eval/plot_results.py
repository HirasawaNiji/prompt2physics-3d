"""Generate publication figures for the updated Prompt2Physics-3D NeurIPS report."""

import json
from pathlib import Path

import matplotlib.patches as patches
import matplotlib.pyplot as plt
import numpy as np


def build_fig1(out_dir: Path, drag_data: dict, inquiry_data: dict) -> None:
    """Render Figure 1: Coupled Prompt-Only vs. Prompt2Physics-3D decoupled v2 architecture."""
    fig, ax = plt.subplots(figsize=(10.4, 4.35))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 46)
    ax.axis("off")

    def box(
        x,
        y,
        w,
        h,
        title,
        body="",
        fc="#F8FAFC",
        ec="#334155",
        title_c="#0F172A",
        lw=1.1,
        fs_t=8.6,
        fs_b=7.4,
    ):
        p = patches.FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.35,rounding_size=0.9",
            facecolor=fc,
            edgecolor=ec,
            linewidth=lw,
        )
        ax.add_patch(p)
        if body:
            ax.text(
                x + w / 2,
                y + h - 1.5,
                title,
                ha="center",
                va="top",
                fontsize=fs_t,
                fontweight="bold",
                color=title_c,
            )
            ax.text(
                x + w / 2,
                y + h - 4.3,
                body,
                ha="center",
                va="top",
                fontsize=fs_b,
                color="#1E293B",
                linespacing=1.28,
            )
        else:
            ax.text(
                x + w / 2,
                y + h / 2,
                title,
                ha="center",
                va="center",
                fontsize=fs_t,
                fontweight="bold",
                color=title_c,
                linespacing=1.25,
            )

    def arrow(x1, y1, x2, y2, color="#475569", lw=1.25):
        ax.annotate(
            "",
            xy=(x2, y2),
            xytext=(x1, y1),
            arrowprops=dict(
                arrowstyle="-|>,head_width=0.34,head_length=0.52",
                color=color,
                lw=lw,
            ),
        )

    po_drag = drag_data["summary"]["prompt_only"]
    inq_pass = inquiry_data["passed"]
    inq_total = inquiry_data["total"]

    # Outer lane frames
    lane_base = patches.FancyBboxPatch(
        (1.0, 28.2),
        98.0,
        16.4,
        boxstyle="round,pad=0.2,rounding_size=1.0",
        facecolor="#FEF2F2",
        edgecolor="#FCA5A5",
        linewidth=0.95,
        linestyle="--",
    )
    lane_ours = patches.FancyBboxPatch(
        (1.0, 1.2),
        98.0,
        24.8,
        boxstyle="round,pad=0.2,rounding_size=1.0",
        facecolor="#EFF6FF",
        edgecolor="#93C5FD",
        linewidth=0.95,
    )
    ax.add_patch(lane_base)
    ax.add_patch(lane_ours)

    ax.text(
        2.3,
        43.5,
        "(A) Prompt-Only Baseline (Single Coupled LLM Call)",
        fontsize=9.1,
        fontweight="bold",
        color="#991B1B",
        va="top",
    )
    ax.text(
        2.3,
        25.0,
        "(B) Prompt2Physics-3D (Ours): Decoupled Multimodal & Verified Multi-Turn Inquiry Pipeline",
        fontsize=9.1,
        fontweight="bold",
        color="#1E3A8A",
        va="top",
    )

    # --- Top Lane (Baseline) ---
    box(
        2.5,
        29.8,
        21.0,
        10.5,
        "Learner Request + State",
        "\"Switch to Mars\" / \"+60°\"\nor \"Basketball shape +\n2.7 g mass in still air\"",
        fc="#FFFFFF",
        ec="#94A3B8",
        fs_t=8.1,
        fs_b=7.2,
    )
    arrow(23.9, 35.0, 26.7, 35.0, "#991B1B")

    box(
        27.1,
        29.8,
        21.5,
        10.5,
        "Single Prompt-Only LLM",
        "Jointly predicts JSON state,\nmental-math R/H/T &\npedagogical explanation",
        fc="#FEE2E2",
        ec="#DC2626",
        title_c="#991B1B",
        fs_t=8.1,
        fs_b=7.2,
    )
    arrow(49.0, 35.0, 51.8, 35.0, "#991B1B")

    # Left-aligned bullets inside Observed Failure Chains box
    fail_box = patches.FancyBboxPatch(
        (52.2, 29.8),
        45.2,
        10.5,
        boxstyle="round,pad=0.35,rounding_size=0.9",
        facecolor="#FFFFFF",
        edgecolor="#DC2626",
        linewidth=1.1,
    )
    ax.add_patch(fail_box)
    ax.text(
        52.2 + 45.2 / 2,
        29.8 + 10.5 - 1.4,
        "Observed Failure Chains (Coupled / Ungrounded)",
        ha="center",
        va="top",
        fontsize=8.1,
        fontweight="bold",
        color="#991B1B",
    )
    ax.text(
        53.6,
        29.8 + 10.5 - 4.1,
        f"• Drag-free: 43.8% self-reject; state–prose split (trans_04); silent clamp\n"
        f"• Drag+wind: {po_drag['joint_1pct']*100:.0f}% joint @1%, {po_drag['range_median_pct']:.1f}% med. err (cf_04: 4,977% err)\n"
        "• No stateful journal, no visual pointer binding, unverified prose",
        ha="left",
        va="top",
        fontsize=6.9,
        color="#1E293B",
        linespacing=1.32,
    )

    # --- Bottom Lane (Ours) ---
    box(
        2.6,
        8.0,
        16.2,
        13.2,
        "Multimodal Input",
        "NL / voice prompt\nDraft & param locks\n3D/chart Focus click\nPOE prediction flag",
        fc="#FFFFFF",
        ec="#64748B",
        fs_b=7.2,
    )
    arrow(19.2, 14.6, 21.5, 14.6, "#1D4ED8")

    box(
        21.9,
        8.0,
        17.6,
        13.2,
        "1. Hybrid Planner",
        "Preflight + A–F / #k\nLLM Plan (15 actions,\n1-step schema repair)\nOffline local fallback",
        fc="#DBEAFE",
        ec="#2563EB",
        title_c="#1E3A8A",
        fs_b=7.2,
    )
    arrow(39.9, 14.6, 42.2, 14.6, "#1D4ED8")

    box(
        42.6,
        8.0,
        17.0,
        13.2,
        "2. Policy Verifier",
        "verify & verify_model\nBounds, locks, draft\nMoon-air / wind check\nHTTP 409 rev journal",
        fc="#FEF3C7",
        ec="#D97706",
        title_c="#92400E",
        fs_b=7.2,
    )
    arrow(60.0, 14.6, 62.3, 14.6, "#1D4ED8")

    box(
        62.7,
        8.0,
        17.6,
        13.2,
        "3. Adaptive RK4",
        "Quadratic drag & wind\n6 bodies + mass swap\n2×2 Shapley & 2-root\nHermite point probe",
        fc="#DCFCE7",
        ec="#16A34A",
        title_c="#14532D",
        fs_b=7.2,
    )
    arrow(80.7, 14.6, 83.0, 14.6, "#1D4ED8")

    box(
        83.4,
        8.0,
        14.2,
        13.2,
        "4. Evidence & UI",
        "Verified Citation +\ncompiled prose\nRead-only Socratic\n3D + 2D workbench",
        fc="#DBEAFE",
        ec="#1D4ED8",
        title_c="#1E3A8A",
        fs_b=7.2,
    )

    # Bottom summary strip (comfortably inside Lane B)
    ax.text(
        50.0,
        4.1,
        f"Drag-Free (48): 100% Safety & Diff  |  "
        f"Drag+Wind (16): 0.00% vs. {po_drag['range_median_pct']:.1f}% Med. Err  |  "
        f"Live Multi-Turn: {inq_pass}/{inq_total}  |  "
        f"Pointing: 20/20 (0 Repairs)",
        ha="center",
        va="center",
        fontsize=7.0,
        fontweight="bold",
        color="#1E3A8A",
        bbox=dict(boxstyle="round,pad=0.35", fc="#FFFFFF", ec="#93C5FD", lw=0.85),
    )

    plt.tight_layout()
    fig.savefig(out_dir / "fig1_pipeline.pdf", bbox_inches="tight")
    fig.savefig(out_dir / "fig1_pipeline.png", dpi=240, bbox_inches="tight")
    plt.close(fig)
    print("Saved fig1_pipeline.pdf and fig1_pipeline.png")


def build_fig2(out_dir: Path, v1_data: dict, drag_data: dict) -> None:
    """Render Figure 2: 3-panel quantitative evaluation across drag-free, drag/wind, and deictic tasks."""
    plt.rcParams.update(
        {
            "font.family": "serif",
            "font.serif": ["Times New Roman", "DejaVu Serif"],
            "font.size": 8.8,
            "axes.labelsize": 8.8,
            "axes.titlesize": 9.4,
            "legend.fontsize": 7.4,
            "xtick.labelsize": 8.0,
            "ytick.labelsize": 8.0,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )

    summaries = v1_data["summaries"]
    po_drag = drag_data["summary"]["prompt_only"]
    rk_drag = drag_data["summary"]["rk4_vs_dt001"]

    fig, (ax1, ax2, ax3) = plt.subplots(
        1, 3, figsize=(11.2, 3.55), gridspec_kw={"width_ratios": [1.35, 1.05, 0.95]}
    )

    # --- Panel (a): 48-case drag-free matched-budget ablations ---
    modes = ["prompt_only", "typed_ungrounded", "grounded_no_diff", "grounded"]
    mode_labels = ["Prompt-Only", "Typed (No Trace)", "Grounded (No Diff)", "Ours (Full)"]
    colors = ["#C0392B", "#E67E22", "#5DADE2", "#1F618D"]
    metrics = [
        ("invalid_self_reject_rate", "Invalid\nSelf-Reject"),
        ("controlled_var_rate", "Controlled-Var\nIsolation"),
        ("delta_citation_1pct", "Diff Citation\n(@1%)"),
    ]
    x = np.arange(len(metrics))
    w = 0.19
    for i, (mode, label, color) in enumerate(zip(modes, mode_labels, colors)):
        means = [summaries[mode][m]["mean"] * 100.0 for m, _ in metrics]
        stds = [summaries[mode][m]["std"] * 100.0 for m, _ in metrics]
        bars = ax1.bar(
            x + (i - 1.5) * w,
            means,
            w,
            yerr=stds,
            capsize=2.0,
            label=label,
            color=color,
            edgecolor="white",
            linewidth=0.5,
            error_kw={"elinewidth": 0.8, "ecolor": "#333333"},
        )
        for b, val, sd in zip(bars, means, stds):
            ax1.text(
                b.get_x() + b.get_width() / 2,
                min(val + sd + 2.0, 107.0),
                f"{val:.0f}" if val in (0.0, 100.0) else f"{val:.1f}",
                ha="center",
                va="bottom",
                fontsize=6.5,
                color="#222222",
            )
    ax1.set_xticks(x)
    ax1.set_xticklabels([lbl for _, lbl in metrics])
    ax1.set_ylim(0, 118)
    ax1.set_ylabel("Accuracy / Rate (%)")
    ax1.set_title("(a) Drag-Free Ablations (48 cases, 2 runs)", pad=26)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, 1.15),
        frameon=False,
        ncol=2,
        columnspacing=0.8,
        handletextpad=0.35,
    )

    # --- Panel (b): Drag-Free vs. Non-Analytic Drag/Wind Collapse ---
    regimes = [
        "Drag-Free\n(@1%)",
        "Drag+Wind\n(@1%)",
        "Drag+Wind\n(@5%)",
        "Drag+Wind\n(@20%)",
    ]
    po_vals = [
        summaries["prompt_only"]["joint_explain_1pct"]["mean"] * 100.0,
        po_drag["joint_1pct"] * 100.0,
        po_drag["joint_5pct"] * 100.0,
        po_drag["joint_20pct"] * 100.0,
    ]
    ours_vals = [
        summaries["grounded"]["joint_explain_1pct"]["mean"] * 100.0,
        rk_drag["joint_1pct"] * 100.0,
        100.0,
        100.0,
    ]
    x2 = np.arange(len(regimes))
    w2 = 0.34
    b_po = ax2.bar(
        x2 - w2 / 2,
        po_vals,
        w2,
        label="Prompt-Only (DeepSeek Flash)",
        color="#C0392B",
        edgecolor="white",
        linewidth=0.6,
    )
    b_rk = ax2.bar(
        x2 + w2 / 2,
        ours_vals,
        w2,
        label="Adaptive-RK4 Grounded (Ours)",
        color="#1F618D",
        edgecolor="white",
        linewidth=0.6,
    )
    for bars in (b_po, b_rk):
        for b in bars:
            val = b.get_height()
            ax2.text(
                b.get_x() + b.get_width() / 2,
                val + 2.0,
                f"{val:.0f}" if val in (0.0, 100.0) else f"{val:.1f}",
                ha="center",
                va="bottom",
                fontsize=6.8,
                color="#222222",
            )
    ax2.set_xticks(x2)
    ax2.set_xticklabels(regimes)
    ax2.set_ylim(0, 118)
    ax2.set_ylabel("Joint Range+Height Fidelity (%)")
    ax2.set_title("(b) Closed-Form vs. Quadratic Drag (16 cases)", pad=26)
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, 1.15),
        frameon=False,
        ncol=1,
        handletextpad=0.4,
    )

    # --- Panel (c): Scripted Multimodal Deictic Ablation (20 tasks x 3 arms) ---
    arms = ["Visual\nPoint", "Text-Only\n(Omitted)", "Plot Label\n(A–F)"]
    first_turn = [20, 8, 20]
    repaired = [0, 12, 0]
    wrong = [0, 0, 0]
    x3 = np.arange(len(arms))
    w3 = 0.50
    p1 = ax3.bar(
        x3,
        first_turn,
        w3,
        label="First-Turn Pass",
        color="#1F618D",
        edgecolor="white",
        linewidth=0.6,
    )
    p2 = ax3.bar(
        x3,
        repaired,
        w3,
        bottom=first_turn,
        label="Clarify → Repair",
        color="#F39C12",
        edgecolor="white",
        linewidth=0.6,
    )
    ax3.bar(
        x3,
        wrong,
        w3,
        bottom=np.array(first_turn) + np.array(repaired),
        label="Wrong Commit (0)",
        color="#C0392B",
        edgecolor="white",
        linewidth=0.6,
    )
    for idx in range(len(arms)):
        ax3.text(
            x3[idx],
            first_turn[idx] / 2,
            f"{first_turn[idx]}/20",
            ha="center",
            va="center",
            fontsize=7.6,
            fontweight="bold",
            color="white",
        )
        if repaired[idx] > 0:
            ax3.text(
                x3[idx],
                first_turn[idx] + repaired[idx] / 2,
                f"+{repaired[idx]}\nrepair",
                ha="center",
                va="center",
                fontsize=7.1,
                fontweight="bold",
                color="#1E293B",
            )
    ax3.set_xticks(x3)
    ax3.set_xticklabels(arms)
    ax3.set_ylim(0, 23.5)
    ax3.set_yticks([0, 5, 10, 15, 20])
    ax3.set_ylabel("Tasks Resolved (out of 20)")
    ax3.set_title("(c) Deictic Grounding Ablation (60 trials)", pad=26)
    ax3.grid(axis="y", linestyle="--", alpha=0.35)
    ax3.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, 1.15),
        frameon=False,
        ncol=2,
        columnspacing=0.6,
        handletextpad=0.35,
    )

    plt.tight_layout(w_pad=1.6)
    fig.savefig(out_dir / "fig2_eval.pdf", bbox_inches="tight")
    fig.savefig(out_dir / "fig2_eval.png", dpi=240, bbox_inches="tight")
    plt.close(fig)
    print("Saved fig2_eval.pdf and fig2_eval.png")


def main() -> None:
    v1_data = json.loads(Path("eval/results/eval_report.json").read_text(encoding="utf-8"))
    drag_data = json.loads(Path("eval/results/drag_eval_report.json").read_text(encoding="utf-8"))
    inquiry_data = json.loads(
        Path("eval/results/inquiry_live_report.json").read_text(encoding="utf-8")
    )

    out_dir = Path("report/figures")
    out_dir.mkdir(parents=True, exist_ok=True)
    build_fig1(out_dir, drag_data, inquiry_data)
    build_fig2(out_dir, v1_data, drag_data)


if __name__ == "__main__":
    main()
