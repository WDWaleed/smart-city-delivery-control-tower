"""Fleet-scheduling CSP package (Task 2).

The package implements the Option A wave/trip model from
``docs/csp_feasibility_analysis.md``:

- ``model.py``: parcels, trips, six constraints, schedule validation, and the
  incremental state used by both solvers;
- ``generator.py``: deterministic daily/stress batch generation with a
  feasibility certificate;
- ``backtracking.py``: from-scratch backtracking with MRV + forward checking;
- ``min_conflicts.py``: from-scratch min-conflicts local search.
"""

from delivery.csp.backtracking import solve_backtracking
from delivery.csp.generator import (
    FEASIBILITY_FAILED,
    FEASIBLE,
    GeneratedBatch,
    generate_batch,
)
from delivery.csp.min_conflicts import solve_min_conflicts
from delivery.csp.model import (
    CSPProblem,
    CSPSolution,
    Parcel,
    ScheduleState,
    Trip,
    ValidationReport,
    Violation,
    calibrate_travel_budget,
    fragile_safe_cells,
)

__all__ = [
    "CSPProblem",
    "CSPSolution",
    "FEASIBILITY_FAILED",
    "FEASIBLE",
    "GeneratedBatch",
    "Parcel",
    "ScheduleState",
    "Trip",
    "ValidationReport",
    "Violation",
    "calibrate_travel_budget",
    "fragile_safe_cells",
    "generate_batch",
    "solve_backtracking",
    "solve_min_conflicts",
]
