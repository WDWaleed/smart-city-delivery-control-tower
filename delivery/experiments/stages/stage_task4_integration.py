"""Task 4 (P4.3) integrated Control Tower configuration experiment.

Compares three configurations on the same paired simulated days:

- ``C0``: OEL planner only (naive parcel packing, base costs)
- ``C1``: OEL planner + CSP scheduling (base costs)
- ``C2``: OEL planner + CSP scheduling + the exact P3 risk-aware cost overlay

The stage reports mean +/- 95% CI and paired differences for on-time delivery
rate, total route cost, and rival interceptions, then writes the stamped
``task4_configurations`` table and ``task4_comparison`` figure.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from delivery.control_tower.sim_loop import CONFIGURATIONS, run_paired_days
from delivery.experiments.stats import mean_ci, paired_diff_ci
from delivery.instance import get_canonical_project_instance
from delivery.risk.bn import build_bn
from delivery.risk.cost_overlay import (
    RiskCorridor,
    RiskOverlay,
    build_risk_overlay,
    demonstrate_route_change,
    rectangle_corridor,
)
from delivery.risk.simulator import simulate_project_episodes
from delivery.stamp import banner, save_figure, save_table

CONFIG_ORDER = ("C0", "C1", "C2")
COLORS = {"C0": "#546e7a", "C1": "#ef6c00", "C2": "#2e7d32"}
METRICS = (
    ("on_time_rate", "On-Time Rate", True),
    ("total_route_cost", "Total Route Cost", False),
    ("rival_interceptions", "Rival Interceptions", False),
)
RAW_COLUMNS = (
    "config",
    "day_seed",
    "instance_id",
    "total_parcels",
    "delivered_parcels",
    "on_time_delivered",
    "on_time_rate",
    "delivered_rate",
    "total_route_cost",
    "rival_interceptions",
    "replans",
    "disruptions_handled",
    "schedule_method",
    "trips_executed",
    "steps_executed",
    "runtime_s",
    "risk_used",
)


def _select_risk_overlay(
    instance,
    project,
    quick: bool,
) -> Tuple[RiskOverlay, RiskCorridor, Any, int]:
    """Rebuilds the exact P3 risk overlay and its corridor route-change demo."""
    dataset = simulate_project_episodes(
        project,
        n_episodes=3000 if quick else 6000,
        seed=2028,
    )
    model = build_bn(dataset)
    cause1, cause2 = dataset.extra_causes
    high_evidence = {
        "weather": dataset.states("weather")[-1],
        "rush_hour": dataset.states("rush_hour")[-1],
        cause1: dataset.states(cause1)[-1],
        cause2: dataset.states(cause2)[-1],
    }
    candidates = (
        ("stop3_approach", 15, 11, 18, 13),
        ("stop3_approach_wide", 14, 10, 18, 14),
        ("south_corridor", 16, 10, 18, 14),
    )
    last_error: Optional[Exception] = None
    for name, r0, c0, r1, c1 in candidates:
        corridor = rectangle_corridor(
            name,
            r0,
            c0,
            r1,
            c1,
            high_evidence,
            description="Primary road corridor reused from the Task 3 risk overlay",
        )
        overlay = build_risk_overlay(
            instance,
            model,
            dataset,
            [corridor],
            project.risk_lambda,
        )
        try:
            demo = demonstrate_route_change(instance, overlay)
        except Exception as error:  # pragma: no cover - defensive fallback
            last_error = error
            continue
        if demo.changed:
            return overlay, corridor, demo, dataset.sample_count
    raise RuntimeError(
        "No P3 candidate corridor produced a risk-aware route change; "
        f"last planner error: {last_error!r}"
    )


def _format_ci(mean: float, low: float, high: float, percentage: bool) -> str:
    if percentage:
        low = max(0.0, low)
        high = min(1.0, high)
        return f"{mean*100:.2f}% [{low*100:.2f}, {high*100:.2f}]"
    return f"{mean:.2f} [{low:.2f}, {high:.2f}]"


def _summary_table(df_raw: pd.DataFrame) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    for config in CONFIG_ORDER:
        sub = df_raw[df_raw["config"] == config].sort_values("day_seed")
        row: Dict[str, Any] = {
            "Configuration": config,
            "Description": CONFIGURATIONS[config].description,
            "Days": len(sub),
        }
        for metric, label, percentage in METRICS:
            mean, low, high = mean_ci(sub[metric].to_numpy())
            row[f"{label} (mean [95% CI])"] = _format_ci(mean, low, high, percentage)
        row["Mean Replans"] = f"{sub['replans'].mean():.2f}"
        row["Mean Disruptions"] = f"{sub['disruptions_handled'].mean():.2f}"
        row["Mean Runtime (s)"] = f"{sub['runtime_s'].mean():.2f}"
        rows.append(row)
    return pd.DataFrame(rows)


def _paired_table(df_raw: pd.DataFrame) -> pd.DataFrame:
    comparisons = (("C1", "C0"), ("C2", "C1"), ("C2", "C0"))
    rows: List[Dict[str, Any]] = []
    for better, baseline in comparisons:
        row: Dict[str, Any] = {"Comparison": f"{better} - {baseline}"}
        for metric, label, percentage in METRICS:
            pivot = df_raw.pivot(index="day_seed", columns="config", values=metric)
            mean, low, high = paired_diff_ci(
                pivot[better].to_numpy(),
                pivot[baseline].to_numpy(),
            )
            if percentage:
                row[f"{label} Delta (mean [95% CI])"] = (
                    f"{mean*100:+.2f} pp [{low*100:+.2f}, {high*100:+.2f}]"
                )
            else:
                row[f"{label} Delta (mean [95% CI])"] = (
                    f"{mean:+.2f} [{low:+.2f}, {high:+.2f}]"
                )
            row[f"{label} CI excludes 0"] = bool(low > 0.0 or high < 0.0)
        rows.append(row)
    return pd.DataFrame(rows)


def _plot_comparison(df_raw: pd.DataFrame, n_days: int):
    fig, axes = plt.subplots(1, 3, figsize=(13.0, 4.3))
    for ax, (metric, label, percentage) in zip(axes, METRICS):
        means: List[float] = []
        errors: List[float] = []
        for config in CONFIG_ORDER:
            values = df_raw[df_raw["config"] == config][metric].to_numpy()
            mean, low, high = mean_ci(values)
            if percentage:
                low = max(0.0, low)
                high = min(1.0, high)
            scale = 100.0 if percentage else 1.0
            means.append(mean * scale)
            errors.append(max(0.0, (high - low) / 2.0) * scale)
        positions = np.arange(len(CONFIG_ORDER))
        bars = ax.bar(
            positions,
            means,
            yerr=errors,
            capsize=5,
            color=[COLORS[config] for config in CONFIG_ORDER],
            edgecolor="black",
            linewidth=0.6,
        )
        ax.set_xticks(positions, CONFIG_ORDER)
        ax.set_title(label)
        if percentage:
            ax.set_ylabel("Percent")
            ax.set_ylim(0, 110)
        elif metric == "rival_interceptions":
            ax.set_ylabel("Count")
            ax.set_ylim(0, max(means + errors + [1.0]) + 0.6)
        else:
            ax.set_ylabel("Cost units")
            ax.set_ylim(0, max(means + errors + [1.0]) * 1.25)
        for bar, value, error in zip(bars, means, errors):
            suffix = "%" if percentage else ""
            offset = 2.0 if percentage else 0.02 * max(means + [1.0])
            ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                bar.get_height() + error + offset,
                f"{value:.2f}{suffix}",
                ha="center",
                va="bottom",
                weight="bold",
            )
        ax.grid(axis="y", linestyle="--", alpha=0.45)
    fig.suptitle(
        f"Task 4 Control Tower Configurations ({n_days} paired simulated days)",
        weight="bold",
    )
    plt.tight_layout(rect=(0, 0, 1, 0.94))
    png_path, pdf_path = save_figure(fig, "task4_comparison")
    plt.close(fig)
    return png_path, pdf_path


def run_task4_integration(
    quick: bool = False,
    n_days: Optional[int] = None,
    seed_base: int = 20260,
    save_outputs: bool = True,
) -> Dict[str, Any]:
    """Runs the C0/C1/C2 paired-day comparison and writes stamped outputs."""
    print(banner("TASK 4: C0 vs C1 vs C2 CONTROL TOWER CONFIGURATIONS"))

    instance, project = get_canonical_project_instance()
    days = 3 if quick else int(n_days or 20)
    n_parcels = 12 if quick else int(project.parcels_per_day)
    csp_limit = 1.0 if quick else 3.0
    min_conflicts_limit = 0.5 if quick else 1.0

    print(
        f"  Instance: {instance.id} | days={days} | parcels/day={n_parcels} | "
        f"fleet={project.fleet_size} | horizon={project.horizon_slots} slots | "
        f"lambda={project.risk_lambda}"
    )

    overlay, corridor, demo, sample_count = _select_risk_overlay(
        instance, project, quick
    )
    print(
        f"  Risk overlay: corridor={corridor.name} | "
        f"P(delay)={overlay.corridor_probabilities[corridor.name]:.4f} | "
        f"baseline cost {demo.baseline_plan.cost:.2f} -> "
        f"risk-aware cost {demo.risk_plan.cost:.2f} | samples={sample_count}"
    )

    results = run_paired_days(
        n_days=days,
        configs=CONFIG_ORDER,
        seed_base=seed_base,
        quick=quick,
        instance=instance,
        project=project,
        risk_cost_map=overlay.cost_map,
        n_parcels=n_parcels,
        csp_time_limit_s=csp_limit,
        min_conflicts_time_limit_s=min_conflicts_limit,
    )
    df_raw = pd.DataFrame([result.to_dict() for result in results])
    df_summary = _summary_table(df_raw)
    df_paired = _paired_table(df_raw)

    print("\n  Configuration summary:")
    for _, row in df_summary.iterrows():
        print(
            f"    {row['Configuration']}: on-time {row['On-Time Rate (mean [95% CI])']} | "
            f"cost {row['Total Route Cost (mean [95% CI])']} | "
            f"interceptions {row['Rival Interceptions (mean [95% CI])']}"
        )
    print("\n  Paired differences:")
    for _, row in df_paired.iterrows():
        print(f"    {row['Comparison']}: {row['On-Time Rate Delta (mean [95% CI])']} on-time")

    png_path = None
    tables: Dict[str, Dict[str, Any]] = {}
    figures: Dict[str, Tuple[Any, Any]] = {}
    if save_outputs:
        tables["configurations"] = save_table(
            df_summary,
            name="task4_configurations",
            caption=(
                "Task 4 Control Tower configurations across "
                f"{days} paired simulated days (mean [95% CI])"
            ),
        )
        tables["paired_differences"] = save_table(
            df_paired,
            name="task4_paired_differences",
            caption="Task 4 paired configuration differences (mean [95% CI])",
        )
        tables["raw"] = save_table(
            df_raw.loc[:, RAW_COLUMNS],
            name="task4_raw",
            caption="Task 4 per-day Control Tower configuration results",
        )
        png_path, pdf_path = _plot_comparison(df_raw, days)
        figures["comparison"] = (png_path, pdf_path)
        print(f"\n[TASK 4 COMPLETE] Comparison figure saved to {png_path}")

    return {
        "status": "COMPLETED",
        "n_scenarios": days,
        "n_days": days,
        "n_parcels": n_parcels,
        "rows": len(df_raw),
        "configs": list(CONFIG_ORDER),
        "summary_df": df_summary,
        "paired_df": df_paired,
        "raw_df": df_raw,
        "overlay": overlay,
        "corridor": corridor.name,
        "risk_route_changed": bool(demo.changed),
        "tables": tables,
        "figures": figures,
        "figure_png": png_path,
    }


if __name__ == "__main__":
    run_task4_integration(quick=True)
