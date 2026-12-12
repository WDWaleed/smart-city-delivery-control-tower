"""Experiment stages registry in dependency order (M11.1 / P6.1).

``STAGES`` is the canonical Semester Project pipeline:

    task1_pruning -> task1_slip -> task1_games -> task2_csp -> task3_risk
    -> task4_dispatcher -> task4_integration -> failure -> numbers

The earlier OEL Part A/B/D and ablation stages remain registered as
supplementary stages.  They can still be run explicitly with
``python run_all.py --only partA_reflex,...`` (or ``--all``); they are kept out
of the default project pipeline so that ``run_all.py --quick`` stays a fast,
project-focused smoke test under ``results/quick/``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List

from delivery.experiments.failure_analysis import run_failure_analysis
from delivery.experiments.numbers import export_numbers
from delivery.experiments.stages.stage1_world_benchmark import run_stage1
from delivery.experiments.stages.stage_ablation import run_ablation_study
from delivery.experiments.stages.stage_games import run_final_games
from delivery.experiments.stages.stage_heuristics import run_heuristics_benchmark
from delivery.experiments.stages.stage_ids_memory import run_ids_memory_budget_experiment
from delivery.experiments.stages.stage_inadmissible import run_inadmissible_benchmark
from delivery.experiments.stages.stage_llm import run_partD_evaluation
from delivery.experiments.stages.stage_pruning import run_pruning_experiment
from delivery.experiments.stages.stage_reflex import run_reflex_benchmark
from delivery.experiments.stages.stage_six_algorithms import run_full_algorithms_benchmark
from delivery.experiments.stages.stage_slip import run_slip_experiment
from delivery.experiments.stages.stage_task2_csp import run_task2_csp_experiment
from delivery.experiments.stages.stage_task3_risk import run_task3_risk_experiment
from delivery.experiments.stages.stage_task4_dispatcher import run_task4_dispatcher
from delivery.experiments.stages.stage_task4_integration import run_task4_integration


@dataclass(frozen=True)
class StageSpec:
    name: str
    runner: Callable[..., Any]
    dependencies: List[str]
    description: str


STAGE_SPECS: Dict[str, StageSpec] = {
    # ------------------------------------------------------------------
    # Semester Project Task 1: Rival Agent (Minimax / Alpha-Beta, slip, games)
    # ------------------------------------------------------------------
    "task1_pruning": StageSpec(
        name="task1_pruning",
        runner=lambda quick=False, **_: run_pruning_experiment(quick=quick),
        dependencies=[],
        description="Task 1: Minimax vs Alpha-Beta move-ordering pruning study",
    ),
    "task1_slip": StageSpec(
        name="task1_slip",
        runner=lambda quick=False, **_: run_slip_experiment(quick=quick),
        dependencies=[],
        description="Task 1: Stochastic slip & replanning mismatch analysis",
    ),
    "task1_games": StageSpec(
        name="task1_games",
        runner=lambda quick=False, **_: run_final_games(quick=quick),
        dependencies=[],
        description="Task 1: Final games vs Chaser (Default vs Tuned weights)",
    ),
    # ------------------------------------------------------------------
    # Semester Project Task 2: CSP fleet scheduling
    # ------------------------------------------------------------------
    "task2_csp": StageSpec(
        name="task2_csp",
        runner=lambda quick=False, **_: run_task2_csp_experiment(quick=quick),
        dependencies=[],
        description="Task 2: Fleet-scheduling CSP benchmark (Backtracking+MRV+FC vs Min-Conflicts)",
    ),
    # ------------------------------------------------------------------
    # Semester Project Task 3: Delivery-risk Bayesian network
    # ------------------------------------------------------------------
    "task3_risk": StageSpec(
        name="task3_risk",
        runner=lambda quick=False, **_: run_task3_risk_experiment(quick=quick),
        dependencies=[],
        description="Task 3: Delivery-risk Bayesian network and risk-aware routing benchmark",
    ),
    # ------------------------------------------------------------------
    # Semester Project Task 4: Control Tower dispatcher and integration
    # ------------------------------------------------------------------
    "task4_dispatcher": StageSpec(
        name="task4_dispatcher",
        runner=lambda quick=False, llm_mode="replay", **_: run_task4_dispatcher(
            llm_mode=llm_mode, quick=quick
        ),
        dependencies=["task3_risk"],
        description="Task 4: 10-request Control Tower dispatcher with and without validation",
    ),
    "task4_integration": StageSpec(
        name="task4_integration",
        runner=lambda quick=False, **_: run_task4_integration(quick=quick),
        dependencies=["task3_risk", "task4_dispatcher"],
        description="Task 4: C0 vs C1 vs C2 integrated Control Tower comparison",
    ),
    # ------------------------------------------------------------------
    # Supplementary OEL Part A/B/D and ablation stages (not in default pipeline)
    # ------------------------------------------------------------------
    "partA_benchmark": StageSpec(
        name="partA_benchmark",
        runner=lambda quick=False, **_: run_stage1(quick=quick),
        dependencies=[],
        description="Part A: NumPy vectorized vs pure-Python world cost-map benchmark",
    ),
    "partA_reflex": StageSpec(
        name="partA_reflex",
        runner=lambda quick=False, **_: run_reflex_benchmark(quick=quick),
        dependencies=[],
        description="Part A: Simple reflex agent failure benchmark",
    ),
    "partB_heuristics": StageSpec(
        name="partB_heuristics",
        runner=lambda quick=False, **_: run_heuristics_benchmark(quick=quick),
        dependencies=[],
        description="Part B: Own heuristic vs baselines paired comparison",
    ),
    "partB_inadmissible": StageSpec(
        name="partB_inadmissible",
        runner=lambda quick=False, **_: run_inadmissible_benchmark(quick=quick),
        dependencies=[],
        description="Part B: Weighted A* inadmissible suboptimality gap",
    ),
    "partB_ids_memory": StageSpec(
        name="partB_ids_memory",
        runner=lambda quick=False, **_: run_ids_memory_budget_experiment(quick=quick),
        dependencies=[],
        description="Part B: IDS vs A* under stored-record budget",
    ),
    "partB_six_algorithms": StageSpec(
        name="partB_six_algorithms",
        runner=lambda quick=False, **_: run_full_algorithms_benchmark(quick=quick),
        dependencies=[],
        description="Part B: Six-algorithm comparison (BFS, UCS, DLS, IDS, Greedy, A*)",
    ),
    "partD": StageSpec(
        name="partD",
        runner=lambda quick=False, llm_mode="replay", **_: run_partD_evaluation(
            llm_mode=llm_mode, quick=quick
        ),
        dependencies=[],
        description="Part D: LLM dispatcher vs direct planner evaluation",
    ),
    "ablation": StageSpec(
        name="ablation",
        runner=lambda quick=False, **_: run_ablation_study(quick=quick),
        dependencies=["partB_heuristics"],
        description="M9.1: Heuristic component ablation study",
    ),
    # ------------------------------------------------------------------
    # Project aggregation stages
    # ------------------------------------------------------------------
    "failure": StageSpec(
        name="failure",
        runner=lambda **_: {"status": "COMPLETED", "rows": len(run_failure_analysis())},
        dependencies=[
            "task1_games",
            "task2_csp",
            "task3_risk",
            "task4_dispatcher",
            "task4_integration",
        ],
        description="M9.2: Cross-stage failure analysis aggregation",
    ),
    "numbers": StageSpec(
        name="numbers",
        runner=lambda **_: export_numbers(),
        dependencies=[
            "task1_pruning",
            "task1_slip",
            "task1_games",
            "task2_csp",
            "task3_risk",
            "task4_dispatcher",
            "task4_integration",
            "failure",
        ],
        description="M9.3: Numbers JSON and LaTeX macro export",
    ),
}

# Canonical Semester Project pipeline (dependency-ordered).
PROJECT_STAGES: List[str] = [
    "task1_pruning",
    "task1_slip",
    "task1_games",
    "task2_csp",
    "task3_risk",
    "task4_dispatcher",
    "task4_integration",
    "failure",
    "numbers",
]

# Earlier OEL experiment stages, available through --only / --all.
SUPPLEMENTARY_STAGES: List[str] = [
    "partA_benchmark",
    "partA_reflex",
    "partB_heuristics",
    "partB_inadmissible",
    "partB_ids_memory",
    "partB_six_algorithms",
    "partD",
    "ablation",
]

# Default `python run_all.py` schedule.
STAGES: List[str] = list(PROJECT_STAGES)

STAGE_ALIASES: Dict[str, str] = {
    # Task 1 canonical names and their historical Part C names.
    "partC_pruning": "task1_pruning",
    "partC_slip": "task1_slip",
    "partC_games": "task1_games",
    "stage4_pruning_efficiency": "task1_pruning",
    "stage5_slip_replanning": "task1_slip",
    # Supplementary OEL stage aliases.
    "stage1_world_benchmark": "partA_benchmark",
    "stage_reflex": "partA_reflex",
    "stage_heuristics": "partB_heuristics",
    "stage2_search_comparison": "partB_six_algorithms",
    "stage3_heuristic_proof": "partB_heuristics",
    "stage6_llm_benchmark": "partD",
    "stage7_ablation": "ablation",
    "stage8_consolidation": "numbers",
    # Task 2-4 module aliases.
    "stage_task2_csp": "task2_csp",
    "stage_task3_risk": "task3_risk",
    "stage_task4_dispatcher": "task4_dispatcher",
    "stage_task4_integration": "task4_integration",
}

__all__ = [
    "PROJECT_STAGES",
    "STAGES",
    "STAGE_SPECS",
    "STAGE_ALIASES",
    "SUPPLEMENTARY_STAGES",
    "StageSpec",
    "run_reflex_benchmark",
    "run_heuristics_benchmark",
]
