"""From-scratch backtracking CSP solver with MRV and forward checking (P2.2).

No library solver is used.  Variables are parcels; values are trip slots
``(vehicle, slot, trip_index)``.  The solver supports two modes:

- ``use_mrv=True, use_forward_checking=True``: the required MRV + FC solver;
- ``use_mrv=False, use_forward_checking=False``: a chronological baseline used
  by the tests to demonstrate that MRV/FC reduces the number of assignments
  tried.

Both modes still reject a value immediately when it violates capacity, the
per-vehicle-wave travel budget, or charging bays; the difference is the
variable order and the domain pruning of unassigned parcels.
"""

from __future__ import annotations

import time
from typing import Dict, List, Optional, Set, Tuple

from delivery.csp.model import CSPProblem, CSPSolution, ScheduleState, Trip


class _Timeout(Exception):
    """Internal control-flow exception for the solver budget."""


def solve_backtracking(
    problem: CSPProblem,
    *,
    time_limit_s: float = 30.0,
    max_nodes: Optional[int] = None,
    use_mrv: bool = True,
    use_forward_checking: bool = True,
    seed: int = 0,
) -> CSPSolution:
    """Solves the CSP with backtracking, MRV variable order, and FC.

    Args:
        problem: CSP instance.
        time_limit_s: Wall-clock budget (``0`` or negative disables it).
        max_nodes: Optional cap on value assignments attempted.
        use_mrv: Use minimum-remaining-values variable ordering.
        use_forward_checking: Prune unassigned domains after each assignment.
        seed: Unused by the deterministic exact search; accepted so both
            solvers share the experiment interface.
    """
    del seed  # exact search is deterministic
    start = time.perf_counter()
    deadline = start + time_limit_s if time_limit_s and time_limit_s > 0 else None

    parcels = list(problem.parcels)
    domains: Dict[int, Set[Trip]] = {
        parcel.parcel_id: set(problem.domain(parcel)) for parcel in parcels
    }
    empty = [pid for pid, domain in domains.items() if not domain]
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
            method=_method_name(use_mrv, use_forward_checking),
            status="UNSOLVABLE",
            message=f"empty domain for parcels {empty}",
        )

    state = ScheduleState(problem)
    stats = {
        "assignments_tried": 0,
        "backtracks": 0,
        "constraint_checks": 0,
        "nodes": 0,
    }

    def check_budget() -> None:
        if max_nodes is not None and stats["assignments_tried"] >= max_nodes:
            raise _Timeout
        if deadline is not None and (stats["nodes"] & 1023) == 0:
            if time.perf_counter() > deadline:
                raise _Timeout

    def order_values(pid: int) -> List[Trip]:
        parcel = problem.parcel_by_id[pid]

        def score(trip: Trip) -> Tuple[float, ...]:
            existing = [
                problem.parcel_by_id[other]
                for other in state.trip_parcels[trip]
            ]
            load = len(existing)
            _, new_cost = problem.trip_route(existing + [parcel])
            wave = (trip.vehicle, trip.slot)
            wave_after = state.wave_costs[wave] - state.trip_costs[trip] + new_cost
            creates_multi = (
                not existing and len(state.vehicle_slot_trips[wave]) == 1
            )
            return (
                1 if creates_multi else 0,
                -load,
                wave_after / max(problem.travel_budget, 1.0),
                trip.slot,
                trip.vehicle,
                trip.trip_index,
            )

        return sorted(domains[pid], key=score)

    def prune(pid: int, trip: Trip, trail: List[Tuple[int, Trip]]) -> bool:
        """Removes ``trip`` from ``pid``'s domain; returns False if empty."""
        if trip in domains[pid]:
            domains[pid].remove(trip)
            trail.append((pid, trip))
            return bool(domains[pid])
        return bool(domains[pid])

    def forward_check(
        pid: int,
        trip: Trip,
        trail: List[Tuple[int, Trip]],
    ) -> bool:
        unassigned = [other for other in domains if other not in state.assignment]
        if len(state.trip_parcels[trip]) >= problem.vehicle_capacity:
            for other in unassigned:
                if not prune(other, trip, trail):
                    return False

        # If the charging budget is already saturated in this slot, no vehicle
        # with one trip in the slot may take a second trip there.
        slot = trip.slot
        if state.multi_counts[slot] >= problem.charging_bays:
            for vehicle in range(problem.fleet_size):
                used = state.vehicle_slot_trips[(vehicle, slot)]
                if len(used) == 1:
                    used_index = next(iter(used)).trip_index
                    for other_index in range(problem.max_trips_per_vehicle_slot):
                        if other_index == used_index:
                            continue
                        blocked = Trip(vehicle, slot, other_index)
                        for other in unassigned:
                            if not prune(other, blocked, trail):
                                return False
        return True

    def undo_trail(trail: List[Tuple[int, Trip]]) -> None:
        for pid, trip in reversed(trail):
            domains[pid].add(trip)

    def backtrack() -> bool:
        check_budget()
        unassigned = [pid for pid in domains if pid not in state.assignment]
        if not unassigned:
            return True

        if use_mrv:
            pid = min(unassigned, key=lambda value: (len(domains[value]), value))
        else:
            pid = min(unassigned)

        for trip in order_values(pid):
            stats["assignments_tried"] += 1
            stats["nodes"] += 1
            stats["constraint_checks"] += 1
            if not state.assign(pid, trip):
                stats["backtracks"] += 1
                continue

            trail: List[Tuple[int, Trip]] = []
            if use_forward_checking and not forward_check(pid, trip, trail):
                undo_trail(trail)
                state.undo(pid)
                stats["backtracks"] += 1
                continue

            try:
                if backtrack():
                    return True
            except _Timeout:
                raise
            undo_trail(trail)
            state.undo(pid)
            stats["backtracks"] += 1

        return False

    try:
        solved = backtrack()
    except _Timeout:
        elapsed = time.perf_counter() - start
        return CSPSolution(
            solved=False,
            assignment=dict(state.assignment) if state.assignment else None,
            assignments_tried=stats["assignments_tried"],
            backtracks=stats["backtracks"],
            constraint_checks=stats["constraint_checks"],
            conflicts_initial=0,
            conflicts_final=state.violated_constraint_count(),
            runtime_s=elapsed,
            method=_method_name(use_mrv, use_forward_checking),
            status="TIMEOUT",
            trips_used=len(state.trip_parcels),
            waves_used=len(state.vehicle_slot_trips),
            message="solver budget exhausted",
        )

    elapsed = time.perf_counter() - start
    if solved:
        assignment = dict(state.assignment)
        return CSPSolution(
            solved=True,
            assignment=assignment,
            assignments_tried=stats["assignments_tried"],
            backtracks=stats["backtracks"],
            constraint_checks=stats["constraint_checks"],
            conflicts_initial=0,
            conflicts_final=0,
            runtime_s=elapsed,
            method=_method_name(use_mrv, use_forward_checking),
            status="SOLVED",
            trips_used=len({trip for trip in assignment.values()}),
            waves_used=len({(trip.vehicle, trip.slot) for trip in assignment.values()}),
        )

    return CSPSolution(
        solved=False,
        assignment=None,
        assignments_tried=stats["assignments_tried"],
        backtracks=stats["backtracks"],
        constraint_checks=stats["constraint_checks"],
        conflicts_initial=0,
        conflicts_final=0,
        runtime_s=elapsed,
        method=_method_name(use_mrv, use_forward_checking),
        status="UNSOLVABLE",
        message="search space exhausted",
    )


def _method_name(use_mrv: bool, use_forward_checking: bool) -> str:
    if use_mrv and use_forward_checking:
        return "backtracking_mrv_fc"
    if not use_mrv and not use_forward_checking:
        return "backtracking_chronological"
    parts = ["backtracking"]
    parts.append("mrv" if use_mrv else "chronological")
    parts.append("fc" if use_forward_checking else "no_fc")
    return "_".join(parts)
