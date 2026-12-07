"""From-scratch min-conflicts local search for the fleet-scheduling CSP (P2.3).

The solver starts from a complete greedy-random assignment and repeatedly moves
a conflicted parcel to the trip that minimises the local conflict delta.  The
conflict function covers capacity (c), the per-vehicle-wave travel budget (d),
and charging bays (e); time windows (a), class capability (b), and fragile
reachability (f) are enforced by the parcel domains, so they never become
violated.

A fixed ``np.random.Generator`` seed makes the search reproducible.  When the
search stalls it restarts from a fresh greedy-random assignment, up to
``max_restarts``; the best assignment seen is retained.
"""

from __future__ import annotations

import time
from typing import Dict, List, Optional, Set, Tuple

import numpy as np

from delivery.csp.model import CSPProblem, CSPSolution, ScheduleState, Trip

_EPS = 1e-9


def solve_min_conflicts(
    problem: CSPProblem,
    *,
    seed: int = 0,
    max_steps: int = 5000,
    max_restarts: int = 3,
    stall_limit: int = 250,
    noise: float = 0.10,
    time_limit_s: float = 30.0,
) -> CSPSolution:
    """Solves the CSP with min-conflicts local search.

    Args:
        problem: CSP instance.
        seed: Seed for ``np.random.default_rng`` (deterministic).
        max_steps: Steps per restart.
        max_restarts: Maximum independent restarts.
        stall_limit: Restart after this many non-improving steps.
        noise: Probability of a random-walk move when no improving move exists.
        time_limit_s: Wall-clock budget (``0`` or negative disables it).
    """
    start = time.perf_counter()
    deadline = start + time_limit_s if time_limit_s and time_limit_s > 0 else None
    rng = np.random.default_rng(seed)

    empty = [p.parcel_id for p in problem.parcels if not problem.domain(p)]
    if empty:
        return CSPSolution(
            solved=False,
            assignment=None,
            assignments_tried=0,
            backtracks=0,
            constraint_checks=0,
            conflicts_initial=0,
            conflicts_final=0,
            runtime_s=time.perf_counter() - start,
            method="min_conflicts",
            status="UNSOLVABLE",
            message=f"empty domain for parcels {empty}",
        )

    total_moves = 0
    total_evaluations = 0
    initial_conflicts = 0
    best_assignment: Optional[Dict[int, Trip]] = None
    best_conflicts = float("inf")
    best_violations = 0
    timed_out = False
    stalled_out = False

    for restart in range(max(1, max_restarts)):
        state = _initialise(problem, rng)
        current = state.total_conflicts()
        if restart == 0:
            initial_conflicts = state.violated_constraint_count()
        if current < best_conflicts - _EPS:
            best_conflicts = current
            best_assignment = dict(state.assignment)
            best_violations = state.violated_constraint_count()

        if current <= _EPS:
            return _solution_from_state(
                problem,
                dict(state.assignment),
                start,
                total_moves,
                total_evaluations,
                initial_conflicts,
                status="SOLVED",
            )

        last_improvement = 0
        for step in range(max_steps):
            if deadline is not None and (step & 63) == 0 and time.perf_counter() > deadline:
                timed_out = True
                break

            conflicted = state.conflicted_parcels()
            if not conflicted:
                break
            conflicted_list = sorted(conflicted)
            pid = conflicted_list[int(rng.integers(0, len(conflicted_list)))]
            current_trip = state.assignment[pid]
            candidates = list(problem.domain(pid))

            best_delta = float("inf")
            best_candidates: List[Trip] = []
            for trip in candidates:
                if trip == current_trip:
                    delta = 0.0
                else:
                    delta = state.local_conflict_delta(pid, trip)
                total_evaluations += 1
                if delta < best_delta - _EPS:
                    best_delta = delta
                    best_candidates = [trip]
                elif abs(delta - best_delta) <= _EPS:
                    best_candidates.append(trip)

            moved = False
            if best_delta < -_EPS and best_candidates:
                chosen = best_candidates[int(rng.integers(0, len(best_candidates)))]
                if chosen != current_trip:
                    state.force_move(pid, chosen)
                    total_moves += 1
                    moved = True
            elif rng.random() < noise:
                chosen = candidates[int(rng.integers(0, len(candidates)))]
                if chosen != current_trip:
                    state.force_move(pid, chosen)
                    total_moves += 1
                    moved = True
            elif best_candidates:
                # Sideways move on a plateau.
                chosen = best_candidates[int(rng.integers(0, len(best_candidates)))]
                if chosen != current_trip:
                    state.force_move(pid, chosen)
                    total_moves += 1
                    moved = True

            new_conflicts = state.total_conflicts()
            if new_conflicts < current - _EPS:
                current = new_conflicts
                last_improvement = step
                if current < best_conflicts - _EPS:
                    best_conflicts = current
                    best_assignment = dict(state.assignment)
                    best_violations = state.violated_constraint_count()
            elif new_conflicts > current + _EPS:
                current = new_conflicts

            if current <= _EPS:
                return _solution_from_state(
                    problem,
                    dict(state.assignment),
                    start,
                    total_moves,
                    total_evaluations,
                    initial_conflicts,
                    status="SOLVED",
                )

            if moved and step - last_improvement >= stall_limit:
                break

        if timed_out:
            break
        if best_conflicts <= _EPS:
            break
        if restart == max_restarts - 1:
            stalled_out = True

    elapsed = time.perf_counter() - start
    if best_assignment is not None and best_conflicts <= _EPS:
        # Defensive validation: a zero-conflict state must satisfy all six rules.
        report = problem.validate_schedule(best_assignment)
        if report.feasible:
            return _solution_from_state(
                problem,
                best_assignment,
                start,
                total_moves,
                total_evaluations,
                initial_conflicts,
                status="SOLVED",
            )
        return CSPSolution(
            solved=False,
            assignment=best_assignment,
            assignments_tried=total_moves,
            backtracks=0,
            constraint_checks=total_evaluations,
            conflicts_initial=initial_conflicts,
            conflicts_final=len(report.violations),
            runtime_s=elapsed,
            method="min_conflicts",
            status="INVALID",
            trips_used=len({trip for trip in best_assignment.values()}),
            waves_used=len({(t.vehicle, t.slot) for t in best_assignment.values()}),
            candidate_evaluations=total_evaluations,
            message=f"zero-conflict state failed validation: {[v.rule for v in report.violations]}",
        )

    status = "TIMEOUT" if timed_out else ("UNSOLVED" if stalled_out or best_assignment is None else "UNSOLVED")
    return CSPSolution(
        solved=False,
        assignment=best_assignment,
        assignments_tried=total_moves,
        backtracks=0,
        constraint_checks=total_evaluations,
        conflicts_initial=initial_conflicts,
        conflicts_final=best_violations,
        runtime_s=elapsed,
        method="min_conflicts",
        status=status,
        trips_used=len({trip for trip in best_assignment.values()}) if best_assignment else 0,
        waves_used=(
            len({(t.vehicle, t.slot) for t in best_assignment.values()})
            if best_assignment
            else 0
        ),
        candidate_evaluations=total_evaluations,
        message="restart/stall budget exhausted" if status == "UNSOLVED" else "",
    )


def _initialise(problem: CSPProblem, rng: np.random.Generator) -> ScheduleState:
    """Greedy-random complete assignment: least-loaded compatible trip."""
    state = ScheduleState(problem)
    order = sorted(
        problem.parcels,
        key=lambda parcel: (len(problem.domain(parcel)), parcel.parcel_id),
    )
    for parcel in order:
        domain = list(problem.domain(parcel))
        loads = [len(state.trip_parcels[trip]) for trip in domain]
        minimum = min(loads)
        choices = [
            trip for trip, load in zip(domain, loads) if load == minimum
        ]
        chosen = choices[int(rng.integers(0, len(choices)))]
        state.force_assign(parcel.parcel_id, chosen)
    return state


def _solution_from_state(
    problem: CSPProblem,
    assignment: Dict[int, Trip],
    start: float,
    moves: int,
    evaluations: int,
    initial_conflicts: int,
    *,
    status: str,
) -> CSPSolution:
    report = problem.validate_schedule(assignment)
    return CSPSolution(
        solved=report.feasible,
        assignment=assignment,
        assignments_tried=moves,
        backtracks=0,
        constraint_checks=evaluations,
        conflicts_initial=initial_conflicts,
        conflicts_final=0 if report.feasible else len(report.violations),
        runtime_s=time.perf_counter() - start,
        method="min_conflicts",
        status=status if report.feasible else "INVALID",
        trips_used=report.trips_used,
        waves_used=report.waves_used,
        candidate_evaluations=evaluations,
        message=f"initial_conflicts={initial_conflicts}",
    )
