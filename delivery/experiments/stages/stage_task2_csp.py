"""Task 2 CSP scheduling benchmark stage (P2.4).

Runs the from-scratch Backtracking + MRV + Forward Checking solver and the
from-scratch Min-Conflicts solver on paired daily and stress batches generated
from the canonical project instance.  Full mode uses N=10 daily and N=10
stress instances; quick mode uses 2 + 2 with compact budgets.

Outputs:
- stamped table ``task2_csp_comparison`` (summary) and
  ``task2_csp_raw`` (per-instance log);
- stamped figure ``task2_csp_scaling.png`` with assignments-tried and runtime
  scaling plus 95% confidence intervals.

Crossover analysis
------------------
On certified batches the exact solver usually assigns each parcel once because
the clustered windows and greedy reference certificate leave a consistent
value order.  Min-Conflicts must repair the capacity/charging conflicts created
by its spread-out greedy initialisation, so its move count grows with the
number of conflicts.  The exact solver is therefore expected to win on these
instances; Min-Conflicts is the scalable fallback when exact search's node
count grows exponentially (tight budgets/windows, dense constraints, weak
forward-checking pruning).  The table reports both so the crossover would be
visible if the generator or instance changed; no predicted winner is
hard-coded.
"""

from __future__ import annotations

from typing import Any, Dict, List

import matplotlib.pyplot as plt
import pandas as pd

from delivery.csp.backtracking import solve_backtracking
from delivery.csp.generator import FEASIBLE, generate_batch
from delivery.csp.min_conflicts import solve_min_conflicts
from delivery.experiments.stats import mean_ci, wilson_ci
from delivery.instance import get_canonical_project_instance
from delivery.stamp import banner, save_figure, save_table

SOLVER_BT = "Backtracking+MRV+FC"
SOLVER_MC = "Min-Conflicts"
SOLVERS = (SOLVER_BT, SOLVER_MC)
SIZE_CLASSES = ("daily", "stress")


def run_task2_csp_experiment(
    n_daily: int = 10,
    n_stress: int = 10,
    quick: bool = False,
) -> Dict[str, Any]:
    """Runs the Task 2 CSP benchmark and writes stamped outputs."""
    print(banner("TASK 2: FLEET SCHEDULING CSP BENCHMARK"))

    n_daily = 2 if quick else max(1, n_daily)
    n_stress = 2 if quick else max(1, n_stress)
    bt_time_limit = 5.0 if quick else 30.0
    mc_steps = 1200 if quick else 5000
    mc_restarts = 2 if quick else 3
    mc_stall = 120 if quick else 250
    mc_time_limit = 5.0 if quick else 30.0

    inst, project = get_canonical_project_instance()
    print(
        f"  Instance: {inst.id} | daily n={project.parcels_per_day} "
        f"| stress n={project.stress_test_parcels} "
        f"| runs: {n_daily} daily + {n_stress} stress"
    )

    records: List[Dict[str, Any]] = []
    jobs = [
        ("daily", int(project.parcels_per_day), n_daily, 20260),
        ("stress", int(project.stress_test_parcels), n_stress, 30300),
    ]

    for size_class, n_parcels, count, seed_base in jobs:
        for index in range(count):
            seed = seed_base + index
            batch = generate_batch(inst, project, n_parcels, seed=seed)
            validation = batch.validation
            batch_record = {
                "size_class": size_class,
                "instance_index": index,
                "seed": seed,
                "parcel_count": n_parcels,
                "batch_status": batch.status,
                "batch_attempts": batch.attempts,
                "travel_budget": batch.problem.travel_budget,
                "generated_count": batch.generated_count,
                "max_wave_cost": (
                    max(validation.wave_costs.values())
                    if validation is not None and validation.wave_costs
                    else 0.0
                ),
                "charging_events": (
                    sum(validation.charging_events.values())
                    if validation is not None
                    else 0
                ),
            }
            if batch.status != FEASIBLE:
                records.append(
                    {
                        **batch_record,
                        "solver": "none",
                        "status": batch.status,
                        "solved": False,
                        "assignments_tried": 0,
                        "backtracks": 0,
                        "constraint_checks": 0,
                        "conflicts_initial": 0,
                        "conflicts_final": 0,
                        "runtime_s": 0.0,
                        "trips_used": 0,
                        "waves_used": 0,
                        "candidate_evaluations": 0,
                    }
                )
                continue

            bt = solve_backtracking(batch.problem, time_limit_s=bt_time_limit)
            records.append(
                {
                    **batch_record,
                    "solver": SOLVER_BT,
                    "status": bt.status,
                    "solved": bt.solved,
                    "assignments_tried": bt.assignments_tried,
                    "backtracks": bt.backtracks,
                    "constraint_checks": bt.constraint_checks,
                    "conflicts_initial": bt.conflicts_initial,
                    "conflicts_final": bt.conflicts_final,
                    "runtime_s": bt.runtime_s,
                    "trips_used": bt.trips_used,
                    "waves_used": bt.waves_used,
                    "candidate_evaluations": bt.candidate_evaluations,
                }
            )

            mc = solve_min_conflicts(
                batch.problem,
                seed=index,
                max_steps=mc_steps,
                max_restarts=mc_restarts,
                stall_limit=mc_stall,
                time_limit_s=mc_time_limit,
            )
            records.append(
                {
                    **batch_record,
                    "solver": SOLVER_MC,
                    "status": mc.status,
                    "solved": mc.solved,
                    "assignments_tried": mc.assignments_tried,
                    "backtracks": mc.backtracks,
                    "constraint_checks": mc.constraint_checks,
                    "conflicts_initial": mc.conflicts_initial,
                    "conflicts_final": mc.conflicts_final,
                    "runtime_s": mc.runtime_s,
                    "trips_used": mc.trips_used,
                    "waves_used": mc.waves_used,
                    "candidate_evaluations": mc.candidate_evaluations,
                }
            )

    df_raw = pd.DataFrame(records)
    df_summary = _summarise(df_raw)

    tables = save_table(
        df_summary,
        name="task2_csp_comparison",
        caption=(
            "Task 2 Fleet-Scheduling CSP: Backtracking+MRV+FC vs Min-Conflicts "
            f"({n_daily} daily + {n_stress} stress instances)"
        ),
    )
    save_table(
        df_raw,
        name="task2_csp_raw",
        caption="Task 2 CSP Benchmark Raw Per-Instance Log",
    )

    png_path, pdf_path = _plot_scaling(df_raw)
    _print_crossover(df_summary)

    print(f"\n[TASK 2 COMPLETE] Saved summary table to {tables['md']}")
    print(f"Saved scaling figure to {png_path}")
    return {
        "status": "COMPLETED",
        "summary_df": df_summary,
        "raw_df": df_raw,
        "tables": tables,
        "figure_png": png_path,
        "figure_pdf": pdf_path,
        "n_scenarios": int(n_daily + n_stress),
        "rows": int(len(df_raw)),
    }


def _summarise(df_raw: pd.DataFrame) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    for size_class in SIZE_CLASSES:
        for solver in SOLVERS:
            sub = df_raw[
                (df_raw["size_class"] == size_class)
                & (df_raw["solver"] == solver)
            ]
            if sub.empty:
                continue
            n_total = int(len(sub))
            n_solved = int(sub["solved"].sum())
            rate, rate_lo, rate_hi = wilson_ci(n_solved, n_total)
            solved = sub[sub["solved"]]
            if solved.empty:
                attempts = (0.0, 0.0, 0.0)
                runtime = (0.0, 0.0, 0.0)
                trips = 0.0
                waves = 0.0
            else:
                attempts = mean_ci(solved["assignments_tried"])
                runtime = mean_ci(solved["runtime_s"])
                # Counts and durations are non-negative; clamp the lower CI
                # bound for the small quick-mode sample (n=2).
                attempts = (attempts[0], max(0.0, attempts[1]), attempts[2])
                runtime = (runtime[0], max(0.0, runtime[1]), runtime[2])
                trips = float(solved["trips_used"].mean())
                waves = float(solved["waves_used"].mean())

            rows.append(
                {
                    "Size Class": size_class,
                    "Solver": solver,
                    "Instances": n_total,
                    "Solved Rate (95% CI)": (
                        f"{rate * 100:.1f}% "
                        f"[{rate_lo * 100:.1f}, {rate_hi * 100:.1f}]"
                    ),
                    "Assignments Tried (Mean [95% CI])": (
                        f"{attempts[0]:.1f} "
                        f"[{attempts[1]:.1f}, {attempts[2]:.1f}]"
                    ),
                    "Runtime s (Mean [95% CI])": (
                        f"{runtime[0]:.4f} "
                        f"[{runtime[1]:.4f}, {runtime[2]:.4f}]"
                    ),
                    "Initial Conflicts (Mean)": (
                        f"{sub['conflicts_initial'].mean():.2f}"
                    ),
                    "Final Conflicts (Mean)": (
                        f"{sub['conflicts_final'].mean():.2f}"
                    ),
                    "Trips (Mean)": f"{trips:.1f}",
                    "Waves (Mean)": f"{waves:.1f}",
                }
            )
    return pd.DataFrame(rows)


def _plot_scaling(df_raw: pd.DataFrame):
    fig, (ax_assign, ax_time) = plt.subplots(1, 2, figsize=(13, 5))
    styles = {
        SOLVER_BT: ("#1565c0", "o", "-"),
        SOLVER_MC: ("#ef6c00", "s", "--"),
    }

    for solver in SOLVERS:
        xs: List[int] = []
        assign_mean: List[float] = []
        assign_lo: List[float] = []
        assign_hi: List[float] = []
        time_mean: List[float] = []
        time_lo: List[float] = []
        time_hi: List[float] = []
        for size_class in SIZE_CLASSES:
            sub = df_raw[
                (df_raw["size_class"] == size_class)
                & (df_raw["solver"] == solver)
                & (df_raw["solved"])
            ]
            if sub.empty:
                continue
            xs.append(int(sub["parcel_count"].iloc[0]))
            mean, lo, hi = mean_ci(sub["assignments_tried"])
            assign_mean.append(mean)
            assign_lo.append(max(0.0, lo))
            assign_hi.append(hi)
            mean, lo, hi = mean_ci(sub["runtime_s"])
            time_mean.append(mean)
            time_lo.append(max(0.0, lo))
            time_hi.append(hi)

        if not xs:
            continue
        color, marker, linestyle = styles[solver]
        ax_assign.errorbar(
            xs,
            assign_mean,
            yerr=[
                [max(0.0, m - lo) for m, lo in zip(assign_mean, assign_lo)],
                [max(0.0, hi - m) for m, hi in zip(assign_mean, assign_hi)],
            ],
            marker=marker,
            color=color,
            linestyle=linestyle,
            capsize=5,
            linewidth=2.0,
            label=solver,
        )
        ax_time.errorbar(
            xs,
            time_mean,
            yerr=[
                [max(0.0, m - lo) for m, lo in zip(time_mean, time_lo)],
                [max(0.0, hi - m) for m, hi in zip(time_mean, time_hi)],
            ],
            marker=marker,
            color=color,
            linestyle=linestyle,
            capsize=5,
            linewidth=2.0,
            label=solver,
        )

    for ax, ylabel, title in (
        (ax_assign, "Assignments Tried (mean, 95% CI)", "Search Effort vs Batch Size"),
        (ax_time, "Runtime s (mean, 95% CI)", "Solver Latency vs Batch Size"),
    ):
        ax.set_xlabel("Parcels per Batch")
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.grid(True, linestyle="--", alpha=0.5)
        ax.legend()

    plt.tight_layout()
    png_path, pdf_path = save_figure(fig, "task2_csp_scaling")
    plt.close(fig)
    return png_path, pdf_path


def _print_crossover(df_summary: pd.DataFrame) -> None:
    print("\n[CROSSOVER] Certified batches usually give exact search a linear, "
          "greedy-consistent value order; Min-Conflicts repairs conflicts created "
          "by its spread-out initial assignment. Both are reported so a crossover "
          "is visible if the generator or budget changes.")
    if not df_summary.empty:
        for _, row in df_summary.iterrows():
            print(
                f"  {row['Size Class']:>6} | {row['Solver']:<20} | "
                f"solved {row['Solved Rate (95% CI)']} | "
                f"attempts {row['Assignments Tried (Mean [95% CI])']} | "
                f"runtime {row['Runtime s (Mean [95% CI])']}"
            )


if __name__ == "__main__":
    run_task2_csp_experiment()
