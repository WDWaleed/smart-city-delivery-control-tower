"""Task 3 delivery-risk benchmark stage (P3.4).

Runs the complete Task 3 pipeline on the canonical project instance:

1. simulate >= 2,000 risk episodes and count every CPT;
2. build the pgmpy network, validate it, and run the predictive, diagnostic,
   and explaining-away exact queries;
3. compare exact inference with from-scratch rejection sampling at
   N=1,000 and N=100,000, and plot the convergence curve;
4. apply the risk-aware cost overlay to a primary corridor, plan the same
   delivery with base and risk costs, and render the route change.

Outputs are stamped tables ``task3_cpt_summary``, ``task3_cpt_details``,
``task3_query_comparison``, ``task3_explaining_away``, and
``task3_route_change``, plus the stamped figures ``task3_bn_graph.png``,
``task3_sampling_vs_exact.png``, and ``task3_risk_route_change.png``.
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Rectangle

from delivery.experiments.stats import mean_ci
from delivery.instance import get_canonical_project_instance
from delivery.risk import (
    RiskCorridor,
    RiskOverlay,
    RouteChangeDemo,
    build_bn,
    build_risk_overlay,
    canonical_query_specs,
    cpt_records,
    cpt_summary_records,
    demonstrate_route_change,
    explaining_away_analysis,
    rectangle_corridor,
    rejection_sampling_for_query,
    render_bn_graph,
    run_exact_queries,
    simulate_project_episodes,
)
from delivery.stamp import banner, save_figure, save_table
from delivery.viz.render import NORM, TERRAIN_CMAP, TERRAIN_COLORS


def run_task3_risk_experiment(quick: bool = False) -> Dict[str, Any]:
    """Runs the Task 3 risk benchmark and writes stamped outputs."""
    print(banner("TASK 3: DELIVERY RISK BAYESIAN NETWORK"))

    instance, project = get_canonical_project_instance()
    n_episodes = 3000 if quick else 6000
    n_small = 1000
    n_large = 100_000
    print(
        f"  Instance: {instance.id} | episodes={n_episodes} "
        f"| extra causes={project.bn_extra_causes} "
        f"| lambda={project.risk_lambda}"
    )

    dataset = simulate_project_episodes(project, n_episodes=n_episodes, seed=2028)
    model = build_bn(dataset)
    if not model.check_model():
        raise RuntimeError("pgmpy model.check_model() returned False")

    specs = canonical_query_specs(dataset)
    exact_results = run_exact_queries(model, dataset, specs)
    explaining_away = explaining_away_analysis(model, dataset)
    if not explaining_away.holds:
        raise RuntimeError(
            "Explaining-away inequality did not hold: "
            f"baseline={explaining_away.baseline.estimate:.6f}, "
            f"conditioned={explaining_away.conditioned.estimate:.6f}"
        )

    print(
        f"  BN: {len(model.nodes())} nodes | "
        f"P(delay|Rain,Peak)={exact_results[0].estimate:.4f} | "
        f"P(congestion|Delayed)={exact_results[1].estimate:.4f} | "
        f"explaining-away delta={explaining_away.delta:.4f}"
    )

    tables: Dict[str, Dict[str, Any]] = {}
    tables["cpt_summary"] = save_table(
        pd.DataFrame(cpt_summary_records(dataset)),
        name="task3_cpt_summary",
        caption=(
            "Task 3 CPT Summary: counted from "
            f"{dataset.sample_count} simulated episodes"
        ),
    )
    tables["cpt_details"] = save_table(
        pd.DataFrame(cpt_records(dataset)),
        name="task3_cpt_details",
        caption="Task 3 CPT Details (counts, probabilities, smoothing flags)",
    )

    query_df, rejection_records = _query_comparison(
        dataset,
        specs,
        exact_results,
        n_small=n_small,
        n_large=n_large,
    )
    tables["query_comparison"] = save_table(
        query_df,
        name="task3_query_comparison",
        caption=(
            "Task 3 Exact Inference vs From-Scratch Rejection Sampling "
            f"(N={n_small:,} and N={n_large:,})"
        ),
    )

    ea_df = pd.DataFrame(
        [
            {
                "Query": "P(congestion=High | delay=Delayed)",
                "Exact Probability": explaining_away.baseline.estimate,
            },
            {
                "Query": (
                    "P(congestion=High | delay=Delayed, "
                    f"{dataset.extra_causes[1]}={dataset.states(dataset.extra_causes[1])[-1]})"
                ),
                "Exact Probability": explaining_away.conditioned.estimate,
            },
        ]
    )
    ea_df["Difference"] = [
        explaining_away.delta,
        0.0,
    ]
    ea_df["Strict Inequality Holds"] = [explaining_away.holds, explaining_away.holds]
    tables["explaining_away"] = save_table(
        ea_df,
        name="task3_explaining_away",
        caption=(
            "Task 3 Explaining-Away Check: observing the competing cause "
            "lowers P(congestion=High | delay=Delayed)"
        ),
    )

    figures: Dict[str, Tuple[Any, Any]] = {}
    figures["bn_graph"] = render_bn_graph(model, dataset, name="task3_bn_graph")
    figures["sampling_vs_exact"] = _plot_convergence(
        dataset,
        specs,
        exact_results,
        quick=quick,
    )

    overlay, corridor, route_demo = _select_route_change(
        instance,
        model,
        dataset,
        project.risk_lambda,
    )
    if not route_demo.changed:
        raise RuntimeError("Risk overlay did not change the planned route")
    route_df = pd.DataFrame([_route_record(instance, overlay, corridor, route_demo)])
    tables["route_change"] = save_table(
        route_df,
        name="task3_route_change",
        caption=(
            "Task 3 Risk-Aware Route Change: baseline vs "
            f"c*(1 + {project.risk_lambda} * P(delay)) on a primary corridor"
        ),
    )
    figures["route_change"] = _plot_route_change(
        instance,
        overlay,
        corridor,
        route_demo,
    )

    _print_summary(query_df, explaining_away, route_df)
    print(f"\n[TASK 3 COMPLETE] Saved query table to {tables['query_comparison']['md']}")
    print(f"Saved convergence figure to {figures['sampling_vs_exact'][0]}")
    print(f"Saved route-change figure to {figures['route_change'][0]}")

    return {
        "status": "COMPLETED",
        "n_scenarios": len(specs),
        "rows": len(query_df),
        "sample_count": dataset.sample_count,
        "model_nodes": len(model.nodes()),
        "exact_results": exact_results,
        "explaining_away": explaining_away,
        "query_df": query_df,
        "rejection_records": rejection_records,
        "route_df": route_df,
        "overlay": overlay,
        "corridor": corridor,
        "route_demo": route_demo,
        "tables": tables,
        "figures": figures,
        "figure_png": figures["route_change"][0],
    }


def _query_comparison(
    dataset,
    specs: Sequence[Any],
    exact_results: Sequence[Any],
    n_small: int,
    n_large: int,
) -> Tuple[pd.DataFrame, List[Any]]:
    rows: List[Dict[str, Any]] = []
    rejection_records: List[Any] = []
    for spec, exact in zip(specs, exact_results):
        small = rejection_sampling_for_query(
            dataset,
            spec,
            n_samples=n_small,
            seed=0,
            exact_probability=exact.estimate,
        )
        large = rejection_sampling_for_query(
            dataset,
            spec,
            n_samples=n_large,
            seed=1000,
            exact_probability=exact.estimate,
        )
        rejection_records.extend([small, large])
        rows.append(
            {
                "Query": spec.name,
                "Kind": spec.kind,
                "Exact": f"{exact.estimate:.6f}",
                f"Rejection N={n_small:,}": f"{small.estimate:.6f}",
                f"Rejection N={n_large:,}": f"{large.estimate:.6f}",
                f"Abs Error N={n_small:,}": f"{small.abs_error_vs_exact:.6f}",
                f"Abs Error N={n_large:,}": f"{large.abs_error_vs_exact:.6f}",
                f"Acceptance N={n_small:,}": f"{small.acceptance_rate:.4f}",
                f"Acceptance N={n_large:,}": f"{large.acceptance_rate:.4f}",
                f"Runtime s N={n_small:,}": f"{small.runtime_s:.4f}",
                f"Runtime s N={n_large:,}": f"{large.runtime_s:.4f}",
            }
        )
    return pd.DataFrame(rows), rejection_records


def _plot_convergence(
    dataset,
    specs: Sequence[Any],
    exact_results: Sequence[Any],
    quick: bool,
):
    sample_sizes = (1000, 10_000, 100_000) if quick else (1000, 5000, 10_000, 50_000, 100_000)
    replicates = 3 if quick else 5
    colors = ("#1565c0", "#2e7d32", "#c62828")

    fig, ax = plt.subplots(figsize=(8.6, 5.4))
    for spec, exact, color in zip(specs, exact_results, colors):
        means: List[float] = []
        lowers: List[float] = []
        uppers: List[float] = []
        for size_index, size in enumerate(sample_sizes):
            errors = [
                rejection_sampling_for_query(
                    dataset,
                    spec,
                    n_samples=size,
                    seed=10_000 * size_index + replicate,
                    exact_probability=exact.estimate,
                ).abs_error_vs_exact
                for replicate in range(replicates)
            ]
            mean, lower, upper = mean_ci(errors)
            means.append(mean)
            lowers.append(max(0.0, lower))
            uppers.append(upper)

        ax.errorbar(
            sample_sizes,
            means,
            yerr=[
                [max(0.0, mean - lower) for mean, lower in zip(means, lowers)],
                [max(0.0, upper - mean) for mean, upper in zip(means, uppers)],
            ],
            marker="o",
            color=color,
            capsize=4,
            linewidth=1.8,
            label=spec.name.split(":")[0],
        )

    ax.set_xscale("log")
    ax.set_xlabel("Rejection samples N (log scale)")
    ax.set_ylabel("Absolute error vs exact inference")
    ax.set_title("Task 3 Rejection Sampling Convergence (mean, 95% CI)")
    ax.grid(True, which="both", linestyle="--", alpha=0.4)
    ax.legend(title="Query", fontsize=8)
    plt.tight_layout()
    png_path, pdf_path = save_figure(fig, "task3_sampling_vs_exact")
    plt.close(fig)
    return png_path, pdf_path


def _select_route_change(
    instance,
    model,
    dataset,
    risk_lambda: float,
) -> Tuple[RiskOverlay, RiskCorridor, RouteChangeDemo]:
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
    last_error: Exception | None = None
    for name, r0, c0, r1, c1 in candidates:
        corridor = rectangle_corridor(
            name,
            r0,
            c0,
            r1,
            c1,
            high_evidence,
            description="Primary road corridor used for the risk-aware route demo",
        )
        overlay = build_risk_overlay(
            instance,
            model,
            dataset,
            [corridor],
            risk_lambda,
        )
        try:
            demo = demonstrate_route_change(instance, overlay)
        except Exception as error:  # pragma: no cover - defensive fallback
            last_error = error
            continue
        if demo.changed:
            return overlay, corridor, demo
    raise RuntimeError(
        "No candidate corridor produced a route change; "
        f"last planner error: {last_error!r}"
    )


def _route_record(
    instance,
    overlay: RiskOverlay,
    corridor: RiskCorridor,
    demo: RouteChangeDemo,
) -> Dict[str, Any]:
    road_cells = sum(1 for row, col in corridor.cells if instance.grid[row, col] == 0)
    return {
        "Corridor": corridor.name,
        "Risk Lambda": overlay.risk_lambda,
        "High-Risk Road Cells": road_cells,
        "Background P(Delay)": f"{overlay.background_probability:.6f}",
        "Corridor P(Delay)": f"{overlay.corridor_probabilities[corridor.name]:.6f}",
        "Baseline Cost": f"{demo.baseline_plan.cost:.2f}",
        "Baseline Length": demo.baseline_plan.length,
        "Baseline Cost Under Risk Map": f"{demo.baseline_cost_under_risk:.2f}",
        "Risk-Aware Cost": f"{demo.risk_plan.cost:.2f}",
        "Risk-Aware Length": demo.risk_plan.length,
        "Route Changed": demo.changed,
        "New Cells": len(demo.new_cells),
        "Removed Cells": len(demo.removed_cells),
    }


def _plot_route_change(
    instance,
    overlay: RiskOverlay,
    corridor: RiskCorridor,
    demo: RouteChangeDemo,
):
    fig, axes = plt.subplots(1, 2, figsize=(14.5, 6.6))
    corridor_cells = set(corridor.cells)

    for ax, plan_result, title in (
        (
            axes[0],
            demo.baseline_plan,
            f"Baseline costs: C={demo.baseline_plan.cost:.1f}, L={demo.baseline_plan.length}",
        ),
        (
            axes[1],
            demo.risk_plan,
            f"Risk-aware: C={demo.risk_plan.cost:.1f}, L={demo.risk_plan.length}",
        ),
    ):
        ax.imshow(
            instance.grid,
            cmap=TERRAIN_CMAP,
            norm=NORM,
            origin="upper",
            extent=(0, instance.n, instance.n, 0),
        )
        for row, col in corridor_cells:
            ax.add_patch(
                Rectangle(
                    (col, row),
                    1,
                    1,
                    facecolor="#ff1744",
                    alpha=0.22,
                    edgecolor="#d50000",
                    linewidth=0.8,
                    zorder=2,
                )
            )
        if plan_result.trajectory:
            xs = [col + 0.5 for _, col in plan_result.trajectory]
            ys = [row + 0.5 for row, _ in plan_result.trajectory]
            ax.plot(xs, ys, color="#e65100", linewidth=2.8, linestyle="--", zorder=3)
        sr, sc = instance.start
        ax.plot(sc + 0.5, sr + 0.5, marker="s", markersize=11, color="#ffb300", markeredgecolor="#5d4037", zorder=4)
        for index, (row, col) in enumerate(instance.delivery_stops, start=1):
            ax.plot(col + 0.5, row + 0.5, marker="o", markersize=10, color="#e53935", markeredgecolor="white", zorder=4)
            ax.text(col + 0.5, row + 0.5, str(index), ha="center", va="center", fontsize=7, color="white", fontweight="bold", zorder=5)
        ax.set_title(title, fontsize=10.5, fontweight="bold")
        ax.set_xlabel("Grid Column")
        ax.set_ylabel("Grid Row")
        ax.set_xticks(np.arange(0, instance.n, 5))
        ax.set_yticks(np.arange(0, instance.n, 5))
        ax.grid(color="#ffffff", linestyle="-", linewidth=0.4, alpha=0.4)

    legend_elements = [
        Rectangle((0, 0), 1, 1, facecolor="#ff1744", alpha=0.25, edgecolor="#d50000", label="High-risk corridor"),
        plt.Line2D([0], [0], color="#e65100", linewidth=2.8, linestyle="--", label="Planned route"),
        plt.Line2D([0], [0], marker="s", color="w", markerfacecolor="#ffb300", markersize=9, label="Depot"),
        plt.Line2D([0], [0], marker="o", color="w", markerfacecolor="#e53935", markersize=8, label="Delivery stop"),
    ]
    axes[0].legend(handles=legend_elements, loc="upper left", fontsize=7.5, framealpha=0.95)
    fig.suptitle(
        "Task 3 Risk-Aware Routing: "
        f"P(delay) background={overlay.background_probability:.3f}, "
        f"corridor={overlay.corridor_probabilities[corridor.name]:.3f}",
        fontsize=12,
        fontweight="bold",
    )
    plt.tight_layout()
    png_path, pdf_path = save_figure(fig, "task3_risk_route_change")
    plt.close(fig)
    return png_path, pdf_path


def _print_summary(query_df: pd.DataFrame, explaining_away, route_df: pd.DataFrame) -> None:
    print("\n[QUERY COMPARISON]")
    print(query_df.to_string(index=False))
    print(
        "\n[EXPLAINING AWAY] "
        f"baseline={explaining_away.baseline.estimate:.6f}, "
        f"conditioned={explaining_away.conditioned.estimate:.6f}, "
        f"delta={explaining_away.delta:.6f}, holds={explaining_away.holds}"
    )
    print("\n[ROUTE CHANGE]")
    print(route_df.to_string(index=False))


if __name__ == "__main__":
    run_task3_risk_experiment()
