"""Cross-Stage Failure Analysis Aggregator (§6.1, M9.2 / P6.1).

Aggregates actual failures traced directly to raw experiment CSVs across the
Semester Project tasks (and, when present, the earlier OEL Part A/B/D logs):

- Task 1: Rival game losses (captures) and draws (step-cap / excess cost)
- Task 2: CSP batches left unsolved or timed out
- Task 3: Rejection-sampling error above 2 pp and explaining-away violations
- Task 4: LLM dispatcher failures and late/undelivered integrated days
- OEL Part A/B/D: historical submission logs (kept when the CSVs exist)
- UI / Runtime: P5.2 five-tab manual verification outcome

Exports stamped results/tables/failure_analysis.csv/.md/.tex.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from delivery.stamp import banner, get_tables_dir, save_table

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def _read_csv_skip_stamp(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, comment="#")


def _add(
    rows: List[Dict[str, Any]],
    category: str,
    count: Any,
    total: Any,
    example: str,
    root_cause: str,
    mitigation: str,
) -> None:
    rows.append(
        {
            "Category": category,
            "Count": count,
            "Total_Evaluated": total,
            "Example_Seed_Or_Request": example,
            "Root_Cause": root_cause,
            "Mitigation": mitigation,
        }
    )


def run_failure_analysis() -> pd.DataFrame:
    """Aggregates cross-stage failures from raw experiment tables."""
    print(banner("M9.2: CROSS-STAGE FAILURE ANALYSIS"))
    tables_dir = get_tables_dir()

    rows: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------
    # Optional historical OEL Part A/B/D logs
    # ------------------------------------------------------------------
    reflex_raw = tables_dir / "partA_reflex_scenarios.csv"
    if reflex_raw.exists():
        df_a = _read_csv_skip_stamp(reflex_raw)
        fails_a = df_a[df_a["Success"] == False]  # noqa: E712
        ex_seed = str(fails_a.iloc[0]["Key"]) if len(fails_a) > 0 else "N/A"
        _add(
            rows,
            "Part A: Reflex Agent Failures",
            int(len(fails_a)),
            int(len(df_a)),
            ex_seed,
            "Stateless greedy/reflex agent trapped in local minima/wall oscillations without memory.",
            "Replace with stateful A* search planner.",
        )

    six_raw = tables_dir / "partB_six_algorithms_raw.csv"
    if six_raw.exists():
        df_b = _read_csv_skip_stamp(six_raw)
        fails_b = df_b[df_b["success"] == False]  # noqa: E712
        ex_b = f"{fails_b.iloc[0]['algo']} ({fails_b.iloc[0]['scenario_key']})" if len(fails_b) > 0 else "N/A"
        _add(
            rows,
            "Part B: Uninformed Bounded Search DNF (DLS/IDS)",
            int(len(fails_b)),
            int(len(df_b)),
            ex_b,
            "DLS(d=10) hits CUTOFF below optimal depth; DLS(d=25)/IDS hit NODELIMIT on 5-stop branching.",
            "Use A* with admissible CombinedMSTHeuristic.",
        )

    # ------------------------------------------------------------------
    # Task 1: rival games
    # ------------------------------------------------------------------
    games_raw = tables_dir / "partC_games_raw.csv"
    if games_raw.exists():
        df_c = _read_csv_skip_stamp(games_raw)
        losses_c = df_c[df_c["loss"] == True]  # noqa: E712
        draws_c = df_c[df_c["draw"] == True]  # noqa: E712
        ex_loss = f"{losses_c.iloc[0]['config']} k={losses_c.iloc[0]['scenario_k']}" if len(losses_c) > 0 else "N/A"
        ex_draw = f"{draws_c.iloc[0]['config']} k={draws_c.iloc[0]['scenario_k']}" if len(draws_c) > 0 else "N/A"
        _add(
            rows,
            "Task 1: Rival Capture Losses",
            int(len(losses_c)),
            int(len(df_c)),
            ex_loss,
            "Stochastic slip (p=0.23) pushed the agent toward the Chaser or into a corridor trap.",
            "Tactical Alpha-Beta window evasion plus slip-triggered A* replanning.",
        )
        _add(
            rows,
            "Task 1: Step-Cap / Excess-Cost Draws",
            int(len(draws_c)),
            int(len(df_c)),
            ex_draw,
            "Repeated rival evasion and slip detours exhausted T_max or the kappa*C* budget.",
            "Route-heavy tuned evaluation weights reduced draws and mean cost.",
        )

    # ------------------------------------------------------------------
    # Task 2: CSP scheduling
    # ------------------------------------------------------------------
    csp_raw = tables_dir / "task2_csp_raw.csv"
    if csp_raw.exists():
        df_csp = _read_csv_skip_stamp(csp_raw)
        fails_csp = df_csp[df_csp["solved"] == False]  # noqa: E712
        ex_csp = (
            f"{fails_csp.iloc[0]['solver']} {fails_csp.iloc[0]['size_class']}"
            f"-{fails_csp.iloc[0]['instance_index']}"
            if len(fails_csp) > 0
            else "N/A"
        )
        _add(
            rows,
            "Task 2: CSP Unsolved / Timeout Batches",
            int(len(fails_csp)),
            int(len(df_csp)),
            ex_csp,
            "Wave/trip CSP exhausted its time or assignment budget, or the generated batch was infeasible.",
            "Backtracking+MRV+FC with the wave/trip model; Min-Conflicts restart/stall limits; feasibility certificate.",
        )

    # ------------------------------------------------------------------
    # Task 3: Bayesian risk inference
    # ------------------------------------------------------------------
    query_raw = tables_dir / "task3_query_comparison.csv"
    if query_raw.exists():
        df_q = _read_csv_skip_stamp(query_raw)
        errors = df_q["Abs Error N=100,000"]
        high_error = df_q[errors > 0.02]
        ex_q = str(high_error.iloc[0]["Query"]) if len(high_error) > 0 else "N/A"
        _add(
            rows,
            "Task 3: Rejection Sampling Error > 2 pp (N=100k)",
            int(len(high_error)),
            int(len(df_q)),
            ex_q,
            "Finite-sample rejection variance at N=100,000.",
            "Reported CPT queries use exact pgmpy enumeration; the 100k rejection run is a convergence check.",
        )

    explain_raw = tables_dir / "task3_explaining_away.csv"
    if explain_raw.exists():
        df_e = _read_csv_skip_stamp(explain_raw)
        violations = df_e[df_e["Strict Inequality Holds"] == False]  # noqa: E712
        _add(
            rows,
            "Task 3: Explaining-Away Violations",
            int(len(violations)),
            int(len(df_e)),
            "N/A" if len(violations) == 0 else str(violations.iloc[0]["Query"]),
            "Conditioning on an additional cause should reduce P(congestion=High); a violation would signal a CPT error.",
            "Exact enumeration on the pgmpy network; asserting the strict inequality after every rebuild.",
        )

    # ------------------------------------------------------------------
    # Task 4: LLM dispatcher and integrated Control Tower
    # ------------------------------------------------------------------
    dispatcher_raw = tables_dir / "task4_dispatcher_raw.csv"
    if dispatcher_raw.exists():
        df_disp = _read_csv_skip_stamp(dispatcher_raw)
        react = df_disp[df_disp["mode"] != "Direct_Planner"]
        fails_disp = react[react["passed"] == False]  # noqa: E712
        ex_disp = (
            f"{fails_disp.iloc[0]['request_id']} ({fails_disp.iloc[0]['mode']})"
            if len(fails_disp) > 0
            else "N/A"
        )
        fail_table = tables_dir / "task4_dispatcher_failures.csv"
        categories = []
        if fail_table.exists():
            df_fail = _read_csv_skip_stamp(fail_table)
            categories = sorted(set(df_fail["category"].astype(str)))
        cause = "ReAct plan repair failures: " + ", ".join(categories) if categories else "ReAct tool-call errors."
        _add(
            rows,
            "Task 4: LLM Dispatcher Failures",
            int(len(fails_disp)),
            int(len(react)),
            ex_disp,
            cause,
            "ArgumentValidator blocks or repairs out-of-bounds, invented, and contradictory tool arguments before planning.",
        )

    integration_raw = tables_dir / "task4_raw.csv"
    if integration_raw.exists():
        df_int = _read_csv_skip_stamp(integration_raw)
        shortfalls = df_int[df_int["on_time_delivered"] < df_int["total_parcels"]]
        ex_int = (
            f"{shortfalls.iloc[0]['config']} day={shortfalls.iloc[0]['day_seed']}"
            if len(shortfalls) > 0
            else "N/A"
        )
        _add(
            rows,
            "Task 4: Late / Undelivered Parcel Days",
            int(len(shortfalls)),
            int(len(df_int)),
            ex_int,
            "Rival interceptions and capability-loss disruptions removed or delayed parcels.",
            "C1 CSP rescheduling after disruptions and C2 risk-aware costs; disruption slots reported separately.",
        )

    partd_raw = tables_dir / "partD_llm_raw.csv"
    partd_fail = tables_dir / "partD_failures.csv"
    if partd_raw.exists() and partd_fail.exists():
        df_pf = _read_csv_skip_stamp(partd_fail)
        df_pr = _read_csv_skip_stamp(partd_raw)
        real_fails = df_pf[df_pf["request_id"] != "NONE"]
        ex_pd = f"{real_fails.iloc[0]['request_id']} ({real_fails.iloc[0]['mode']})" if len(real_fails) > 0 else "N/A"
        _add(
            rows,
            "Part D: LLM Dispatcher Failures (Live Groq)",
            int(len(real_fails)),
            int(len(df_pr[df_pr["mode"] != "Direct_Planner"])),
            ex_pd,
            "Groq free-tier HTTP 429 rate limits, tool JSON schema errors, and premature stop.",
            "ArgumentValidator improved accuracy and blocked contradictions.",
        )

    # ------------------------------------------------------------------
    # UI / runtime (P5.2 manual verification completed)
    # ------------------------------------------------------------------
    _add(
        rows,
        "UI / Runtime Failures (P5.2 manual verification)",
        0,
        5,
        "5 Control Tower tabs",
        "None observed during the stamped P5.2 manual checklist and live-change drills.",
        "Persistent stamping, rerun/state guards, and offline replay; see docs/project_ui_manual_test.md.",
    )

    df_out = pd.DataFrame(rows)
    tables = save_table(
        df_out,
        name="failure_analysis",
        caption="Cross-Stage Failure Analysis Summary Traced to Raw Logs",
    )
    print(f"[FAILURE ANALYSIS COMPLETE] Saved to {tables['md']}")
    return df_out


if __name__ == "__main__":
    run_failure_analysis()
