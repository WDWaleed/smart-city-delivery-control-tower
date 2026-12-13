"""Experiment Numbers Export and LaTeX Macro Generator (§6.1, M9.3 / P6.1).

Reads verified full-mode experiment tables under results/tables/, builds
results/numbers.json with completeness metadata, and generates
report/generated_numbers.tex (\\newcommand macros) without manual editing.

Project metrics cover all four Semester Project tasks (Task 1 rival agent,
Task 2 CSP scheduling, Task 3 Bayesian risk, Task 4 Control Tower).  Legacy
OEL Part A/B/D and ablation metrics are still exported when their tables are
present so older report sections keep building.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict

import pandas as pd

from delivery.stamp import STAMP, banner, get_results_dir, get_tables_dir, is_quick_mode

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REPORT_DIR = PROJECT_ROOT / "report"


def _read_csv(name: str) -> pd.DataFrame:
    return pd.read_csv(get_tables_dir() / f"{name}.csv", comment="#")


def _rel(path: Path) -> str:
    return str(path.relative_to(PROJECT_ROOT)).replace("\\", "/")


def _tex_safe_macro_name(key: str) -> str:
    """Converts a snake_case key to CamelCase letters-only TeX macro name."""
    parts = re.split(r"[^A-Za-z0-9]+", key)
    out = "".join(p.capitalize() for p in parts if p)
    # TeX macro names cannot contain digits
    digit_map = {"0": "Zero", "1": "One", "2": "Two", "3": "Three", "4": "Four", "5": "Five", "6": "Six", "7": "Seven", "8": "Eight", "9": "Nine"}
    for d, word in digit_map.items():
        out = out.replace(d, word)
    return f"num{out}"


def export_numbers(write: bool = True) -> Dict[str, Any]:
    """Aggregates verified experiment numbers into numbers.json (and generated_numbers.tex in full mode).

    Args:
        write: When False, compute and return the payload without modifying any
            tracked artifact. Used by tests so ``pytest`` leaves the worktree clean.
    """
    quick = is_quick_mode()
    tables_dir = get_tables_dir()
    results_dir = get_results_dir()
    mode_label = "QUICK" if quick else "FULL"
    print(banner(f"M9.3: NUMBERS EXPORT & LATEX MACROS ({mode_label})"))

    extracted: Dict[str, Any] = {}
    provenance: Dict[str, str] = {}
    completeness: Dict[str, bool] = {}
    timing: Dict[str, Any] = {}

    # ------------------------------------------------------------------
    # Task 1: Rival agent (pruning, slip replanning, final games)
    # ------------------------------------------------------------------
    pruning_path = tables_dir / "partC_pruning_raw.csv"
    if pruning_path.exists():
        df_cp = _read_csv("partC_pruning_raw")
        n_pos = int(df_cp["pos_idx"].nunique())
        d6_own = df_cp[(df_cp["depth"] == 6) & (df_cp["ordering"] == "own")]
        own_evals = round(float(d6_own["ab_evaluations"].mean()), 1) if len(d6_own) else 0.0
        saved_mm = round(float(d6_own["saved_vs_mm_pct"].dropna().mean()), 1) if len(d6_own) else 0.0
        extracted["task1_pruning_positions"] = n_pos
        extracted["task1_pruning_d6_own_evals"] = own_evals
        extracted["task1_pruning_d6_saved_mm_pct"] = saved_mm
        # Historical Part C macro aliases (kept for earlier report sections).
        extracted["partC_pruning_positions"] = n_pos
        extracted["partC_pruning_d6_own_evals"] = own_evals
        extracted["partC_pruning_d6_saved_mm_pct"] = saved_mm
        provenance["task1_pruning"] = _rel(pruning_path)
        completeness["task1_pruning"] = n_pos >= 200
    else:
        completeness["task1_pruning"] = False

    slip_path = tables_dir / "partC_slip_raw.csv"
    if slip_path.exists():
        df_cs = _read_csv("partC_slip_raw")
        inst = df_cs[(df_cs["slip_p"] - 0.23).abs() < 1e-9]
        extracted["task1_slip_scenarios"] = int(df_cs["scenario_k"].nunique())
        extracted["task1_slip_instance_win_pct"] = round(float(inst["win"].mean() * 100.0), 1) if len(inst) else 0.0
        extracted["task1_slip_instance_replans_per_hundred"] = (
            round(float(inst["replans_per_100"].mean()), 1) if len(inst) else 0.0
        )
        extracted["task1_slip_instance_extra_cost"] = (
            round(float(inst["extra_cost_vs_0"].mean()), 1) if len(inst) else 0.0
        )
        provenance["task1_slip"] = _rel(slip_path)
        completeness["task1_slip"] = int(df_cs["scenario_k"].nunique()) >= 15
    else:
        completeness["task1_slip"] = False

    games_path = tables_dir / "partC_games_raw.csv"
    if games_path.exists():
        df_cg = _read_csv("partC_games_raw")
        tuned = df_cg[df_cg["config"] == "Tuned Weights"]
        default = df_cg[df_cg["config"] == "Default Weights"]
        games_count = int(len(tuned))
        tuned_win = round(float(tuned["win"].mean() * 100.0), 1) if len(tuned) else 0.0
        tuned_draw = round(float(tuned["draw"].mean() * 100.0), 1) if len(tuned) else 0.0
        tuned_loss = round(float(tuned["loss"].mean() * 100.0), 1) if len(tuned) else 0.0
        tuned_cost = round(float(tuned["cost"].mean()), 1) if len(tuned) else 0.0
        default_cost = round(float(default["cost"].mean()), 1) if len(default) else 0.0
        extracted["task1_games_count"] = games_count
        extracted["task1_tuned_win_pct"] = tuned_win
        extracted["task1_tuned_draw_pct"] = tuned_draw
        extracted["task1_tuned_loss_pct"] = tuned_loss
        extracted["task1_tuned_mean_cost"] = tuned_cost
        extracted["task1_default_mean_cost"] = default_cost
        # Historical Part C macro aliases.
        extracted["partC_games_count"] = games_count
        extracted["partC_tuned_win_pct"] = tuned_win
        extracted["partC_tuned_mean_cost"] = tuned_cost
        extracted["partC_default_mean_cost"] = default_cost
        provenance["task1_games"] = _rel(games_path)
        completeness["task1_games"] = games_count >= 30
    else:
        completeness["task1_games"] = False

    # ------------------------------------------------------------------
    # Task 2: CSP fleet scheduling (Backtracking+MRV+FC vs Min-Conflicts)
    # ------------------------------------------------------------------
    csp_path = tables_dir / "task2_csp_raw.csv"
    if csp_path.exists():
        df_csp = _read_csv("task2_csp_raw")
        daily = df_csp[df_csp["size_class"] == "daily"]
        stress = df_csp[df_csp["size_class"] == "stress"]
        bt = df_csp[df_csp["solver"] == "Backtracking+MRV+FC"]
        mc = df_csp[df_csp["solver"] == "Min-Conflicts"]
        n_daily = int(daily["instance_index"].nunique())
        n_stress = int(stress["instance_index"].nunique())
        extracted["task2_daily_instances"] = n_daily
        extracted["task2_stress_instances"] = n_stress
        extracted["task2_bt_solved_pct"] = round(float(bt["solved"].mean() * 100.0), 1) if len(bt) else 0.0
        extracted["task2_mc_solved_pct"] = round(float(mc["solved"].mean() * 100.0), 1) if len(mc) else 0.0
        extracted["task2_bt_mean_assignments"] = round(float(bt["assignments_tried"].mean()), 1) if len(bt) else 0.0
        extracted["task2_mc_mean_assignments"] = round(float(mc["assignments_tried"].mean()), 1) if len(mc) else 0.0
        timing["task2_bt_mean_runtime_s"] = round(float(bt["runtime_s"].mean()), 3) if len(bt) else 0.0
        timing["task2_mc_mean_runtime_s"] = round(float(mc["runtime_s"].mean()), 3) if len(mc) else 0.0
        extracted["task2_max_backtracks"] = int(bt["backtracks"].max()) if len(bt) else 0
        provenance["task2_csp"] = _rel(csp_path)
        completeness["task2_csp"] = n_daily >= 10 and n_stress >= 10
    else:
        completeness["task2_csp"] = False

    # ------------------------------------------------------------------
    # Task 3: Bayesian risk network, exact inference, rejection sampling
    # ------------------------------------------------------------------
    cpt_path = tables_dir / "task3_cpt_summary.csv"
    query_path = tables_dir / "task3_query_comparison.csv"
    explain_path = tables_dir / "task3_explaining_away.csv"
    route_path = tables_dir / "task3_route_change.csv"
    if cpt_path.exists():
        df_cpt = _read_csv("task3_cpt_summary")
        extracted["task3_episodes"] = int(df_cpt["sample_count"].max())
        extracted["task3_bn_nodes"] = int(len(df_cpt))
    if query_path.exists():
        df_q = _read_csv("task3_query_comparison")
        extracted["task3_queries"] = int(len(df_q))
        extracted["task3_max_abs_error_100k"] = round(float(df_q["Abs Error N=100,000"].max()), 5)
        extracted["task3_mean_acceptance_100k"] = round(float(df_q["Acceptance N=100,000"].mean()), 3)
    if explain_path.exists():
        df_e = _read_csv("task3_explaining_away")
        extracted["task3_explaining_away_drop"] = round(float(df_e["Difference"].max()), 4)
    if route_path.exists():
        df_r = _read_csv("task3_route_change")
        row = df_r.iloc[0]
        extracted["task3_baseline_cost"] = round(float(row["Baseline Cost"]), 2)
        extracted["task3_risk_aware_cost"] = round(float(row["Risk-Aware Cost"]), 2)
        extracted["task3_route_changed"] = int(bool(row["Route Changed"]))
        extracted["task3_route_new_cells"] = int(row["New Cells"])
        extracted["task3_route_removed_cells"] = int(row["Removed Cells"])

    if cpt_path.exists() and query_path.exists() and route_path.exists():
        provenance["task3_risk"] = _rel(query_path)
        episodes = int(extracted.get("task3_episodes", 0))
        queries = int(extracted.get("task3_queries", 0))
        completeness["task3_risk"] = episodes >= 2000 and queries >= 3
    else:
        completeness["task3_risk"] = False

    # ------------------------------------------------------------------
    # Task 4: LLM dispatcher and C0/C1/C2 Control Tower integration
    # ------------------------------------------------------------------
    dispatcher_path = tables_dir / "task4_dispatcher_raw.csv"
    if dispatcher_path.exists():
        df_disp = _read_csv("task4_dispatcher_raw")
        noval = df_disp[df_disp["mode"] == "ReAct_NoValidation"]
        withval = df_disp[df_disp["mode"] == "ReAct_WithValidation"]
        requests = int(withval["request_id"].nunique())
        extracted["task4_dispatcher_requests"] = requests
        extracted["task4_dispatcher_noval_success_pct"] = (
            round(float(noval["passed"].mean() * 100.0), 1) if len(noval) else 0.0
        )
        extracted["task4_dispatcher_withval_success_pct"] = (
            round(float(withval["passed"].mean() * 100.0), 1) if len(withval) else 0.0
        )
        timing["task4_dispatcher_withval_mean_latency_s"] = (
            round(float(withval["latency_s"].mean()), 2) if len(withval) else 0.0
        )
        fail_path = tables_dir / "task4_dispatcher_failures.csv"
        if fail_path.exists():
            df_fail = _read_csv("task4_dispatcher_failures")
            extracted["task4_dispatcher_failures"] = int(len(df_fail))
        provenance["task4_dispatcher"] = _rel(dispatcher_path)
        completeness["task4_dispatcher"] = requests >= 10
    else:
        completeness["task4_dispatcher"] = False

    integration_path = tables_dir / "task4_raw.csv"
    if integration_path.exists():
        df_int = _read_csv("task4_raw")
        days = int(df_int["day_seed"].nunique())
        configs = int(df_int["config"].nunique())
        extracted["task4_integration_days"] = days
        extracted["task4_integration_configs"] = configs
        for cfg in ("C0", "C1", "C2"):
            sub = df_int[df_int["config"] == cfg]
            key = cfg.lower()
            extracted[f"task4_{key}_on_time_pct"] = (
                round(float(sub["on_time_rate"].mean() * 100.0), 2) if len(sub) else 0.0
            )
            extracted[f"task4_{key}_mean_cost"] = (
                round(float(sub["total_route_cost"].mean()), 2) if len(sub) else 0.0
            )
            extracted[f"task4_{key}_interceptions"] = (
                round(float(sub["rival_interceptions"].mean()), 2) if len(sub) else 0.0
            )
        provenance["task4_integration"] = _rel(integration_path)
        completeness["task4_integration"] = days >= 10 and configs == 3
    else:
        completeness["task4_integration"] = False

    # ------------------------------------------------------------------
    # Failure analysis summary
    # ------------------------------------------------------------------
    failure_path = tables_dir / "failure_analysis.csv"
    if failure_path.exists():
        df_fail = _read_csv("failure_analysis")
        extracted["failure_analysis_categories"] = int(len(df_fail))
        provenance["failure_analysis"] = _rel(failure_path)
        completeness["failure_analysis"] = len(df_fail) > 0
    else:
        completeness["failure_analysis"] = False

    # ------------------------------------------------------------------
    # Legacy OEL Part A/B/D and ablation metrics (when tables are available)
    # ------------------------------------------------------------------
    reflex_path = tables_dir / "partA_reflex_scenarios.csv"
    if reflex_path.exists():
        df_a = _read_csv("partA_reflex_scenarios")
        n_a = len(df_a)
        succ_a = int((df_a["Success"] == True).sum())  # noqa: E712
        extracted["partA_reflex_scenarios"] = n_a
        extracted["partA_reflex_successes"] = succ_a
        extracted["partA_reflex_success_pct"] = round(100.0 * succ_a / max(1, n_a), 1)
        provenance["partA_reflex"] = _rel(reflex_path)
        completeness["partA_reflex"] = n_a >= 30

    heuristics_path = tables_dir / "partB_heuristics_raw.csv"
    if heuristics_path.exists():
        df_bh = _read_csv("partB_heuristics_raw")
        ucs_sub = df_bh[df_bh["algo"] == "ucs"]
        own_sub = df_bh[(df_bh["algo"] == "astar") & (df_bh["heuristic"] == "own")]
        b2_sub = df_bh[(df_bh["algo"] == "astar") & (df_bh["heuristic"] == "b2")]
        extracted["partB_scenarios"] = int(len(own_sub))
        extracted["partB_ucs_mean_exp"] = round(float(ucs_sub["expanded_nodes"].mean()), 1)
        extracted["partB_b2_mean_exp"] = round(float(b2_sub["expanded_nodes"].mean()), 1)
        extracted["partB_own_mean_exp"] = round(float(own_sub["expanded_nodes"].mean()), 1)
        extracted["partB_own_mean_cost"] = round(float(own_sub["cost"].mean()), 2)
        provenance["partB_heuristics"] = _rel(heuristics_path)
        completeness["partB_heuristics"] = len(own_sub) >= 30

    partd_path = tables_dir / "partD_llm_raw.csv"
    if partd_path.exists():
        df_d = _read_csv("partD_llm_raw")
        noval = df_d[df_d["mode"] == "ReAct_NoValidation"]
        withval = df_d[df_d["mode"] == "ReAct_WithValidation"]
        extracted["partD_requests"] = int(withval["request_id"].nunique())
        extracted["partD_noval_success_pct"] = round(float(noval["passed"].mean() * 100.0), 1)
        extracted["partD_withval_success_pct"] = round(float(withval["passed"].mean() * 100.0), 1)
        provenance["partD_llm"] = _rel(partd_path)
        completeness["partD_llm"] = withval["request_id"].nunique() == 20

    ablation_path = tables_dir / "ablation_raw.csv"
    if ablation_path.exists():
        df_ab = _read_csv("ablation_raw")
        mst_only = df_ab[df_ab["component"].str.contains("MST-Only")]
        full_own = df_ab[df_ab["component"].str.contains("Full Own")]
        extracted["m9_ablation_mst_only_exp"] = round(float(mst_only["expanded"].mean()), 1)
        extracted["m9_ablation_full_own_exp"] = round(float(full_own["expanded"].mean()), 1)
        provenance["ablation"] = _rel(ablation_path)
        completeness["ablation"] = len(full_own) >= 30

    payload = {
        "stamp": STAMP,
        "mode": "quick" if quick else "full",
        "completeness": completeness,
        "provenance": provenance,
        "full": {} if quick else extracted,
        "quick": extracted if quick else {},
        "timing": timing,
    }

    if not write:
        print("[NUMBERS EXPORT DRY-RUN] No files written.")
        return payload

    results_dir.mkdir(parents=True, exist_ok=True)
    numbers_path = results_dir / "numbers.json"
    with open(numbers_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    if not quick:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        tex_path = REPORT_DIR / "generated_numbers.tex"
        tex_lines = [
            f"% Auto-generated report numbers | {STAMP}",
            "% Do not edit manually; regenerate via python -m delivery.experiments.numbers",
        ]
        for k, v in sorted(extracted.items()):
            macro = _tex_safe_macro_name(k)
            tex_lines.append(f"\\newcommand{{\\{macro}}}{{{v}}}")

        with open(tex_path, "w", encoding="utf-8") as f:
            f.write("\n".join(tex_lines) + "\n")
        print(f"[NUMBERS EXPORT COMPLETE] Wrote {numbers_path} and {tex_path}")
    else:
        print(f"[NUMBERS EXPORT COMPLETE (QUICK)] Wrote {numbers_path} (report macros untouched)")

    return payload


if __name__ == "__main__":
    export_numbers()
