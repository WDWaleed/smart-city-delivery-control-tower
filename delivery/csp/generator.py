"""Deterministic daily/stress batch generator with a feasibility certificate.

Implements the PD11 contract:

- parcel count is exactly ``n`` and is never silently reduced;
- destinations come from the depot's directed strongly-connected component so
  every pair used by a trip is reachable under ``one_way_streets``;
- classes are balanced against per-class vehicle capacity;
- windows of width ``time_window_width_slots`` are spread across the horizon;
- a deterministic greedy reference schedule is validated against all six
  constraints before the batch is returned;
- if no certificate is found, the generator resamples deterministically up to
  ``max_attempts`` and then returns an honest ``FEASIBILITY_FAILED`` status.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from delivery.csp.model import (
    CSPProblem,
    Parcel,
    ScheduleState,
    Trip,
    ValidationReport,
    _strongly_connected_cells,
    fragile_safe_cells,
)
from delivery.instance import Instance, ProjectExtension

FEASIBLE = "FEASIBLE"
FEASIBILITY_FAILED = "FEASIBILITY_FAILED"


@dataclass
class GeneratedBatch:
    """A parcel batch plus its feasibility certificate."""

    parcels: List[Parcel]
    problem: CSPProblem
    reference_assignment: Optional[Dict[int, Trip]]
    validation: Optional[ValidationReport]
    attempts: int
    status: str
    seed: int
    requested_count: int
    generated_count: int
    reason: str = ""

    @property
    def feasible(self) -> bool:
        return self.status == FEASIBLE

    def to_dict(self) -> Dict[str, object]:
        return {
            "status": self.status,
            "feasible": self.feasible,
            "seed": self.seed,
            "requested_count": self.requested_count,
            "generated_count": self.generated_count,
            "attempts": self.attempts,
            "reason": self.reason,
            "travel_budget": self.problem.travel_budget,
            "reference_feasible": bool(
                self.validation is not None and self.validation.feasible
            ),
            "trips_used": (
                self.validation.trips_used if self.validation is not None else 0
            ),
        }


def generate_batch(
    instance: Instance,
    project: ProjectExtension,
    n_parcels: int,
    *,
    seed: Optional[int] = None,
    max_attempts: int = 20,
    travel_budget: Optional[float] = None,
    cost_fn=None,
) -> GeneratedBatch:
    """Generates a certified daily or stress batch.

    Args:
        instance: OEL city instance.
        project: Project extension with fleet/capacity/class/horizon fields.
        n_parcels: Exact parcel count (60 daily, 134 stress on the project).
        seed: Deterministic seed; defaults to a value derived from the instance.
        max_attempts: Bounded deterministic resampling attempts.
        travel_budget: Optional override for calibration (used by tests and
            sensitivity runs).
        cost_fn: Optional injected travel-cost function.
    """
    n_parcels = int(n_parcels)
    if n_parcels < 1:
        raise ValueError("n_parcels must be at least 1")
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")

    base_seed = (
        int(seed)
        if seed is not None
        else (int(instance.seed) ^ (n_parcels * 1_000_003)) & 0xFFFFFFFF
    )

    last_parcels: List[Parcel] = []
    last_problem: Optional[CSPProblem] = None
    last_reason = "no attempt completed"

    for attempt in range(max_attempts):
        attempt_seed = (base_seed + attempt * 7919) & 0xFFFFFFFF
        rng = np.random.default_rng(attempt_seed)
        parcels = _sample_parcels(instance, project, n_parcels, rng)
        if len(parcels) != n_parcels:
            raise AssertionError(
                f"generator produced {len(parcels)} parcels, expected {n_parcels}"
            )
        problem = CSPProblem(
            instance,
            project,
            parcels,
            travel_budget=travel_budget,
            cost_fn=cost_fn,
        )
        last_parcels = parcels
        last_problem = problem

        assignment = _greedy_assignment(problem)
        if assignment is None:
            last_reason = "greedy reference schedule could not place every parcel"
            continue

        report = problem.validate_schedule(assignment)
        if report.feasible:
            return GeneratedBatch(
                parcels=parcels,
                problem=problem,
                reference_assignment=assignment,
                validation=report,
                attempts=attempt + 1,
                status=FEASIBLE,
                seed=base_seed,
                requested_count=n_parcels,
                generated_count=len(parcels),
            )
        rules = sorted({v.rule for v in report.violations})
        last_reason = f"reference schedule failed constraints {rules}"

    assert last_problem is not None
    return GeneratedBatch(
        parcels=last_parcels,
        problem=last_problem,
        reference_assignment=None,
        validation=None,
        attempts=max_attempts,
        status=FEASIBILITY_FAILED,
        seed=base_seed,
        requested_count=n_parcels,
        generated_count=len(last_parcels),
        reason=last_reason,
    )


# ---------------------------------------------------------------------------
# Sampling
# ---------------------------------------------------------------------------


def _class_pool(
    project: ProjectExtension, n_parcels: int, rng: np.random.Generator
) -> List[str]:
    classes = ["standard"] + [c for c in project.special_parcel_classes if c != "standard"]
    if not classes:
        classes = ["standard"]
    pool: List[str] = []
    base = n_parcels // len(classes)
    remainder = n_parcels % len(classes)
    for index, parcel_class in enumerate(classes):
        pool.extend([parcel_class] * (base + (1 if index < remainder else 0)))
    rng.shuffle(pool)
    return pool


def _select_anchors(cells: Sequence[Tuple[int, int]], depot: Tuple[int, int], k: int) -> List[Tuple[int, int]]:
    """Farthest-point anchors used to cluster each wave's destinations."""
    if not cells:
        return [depot]
    anchors = [depot]
    while len(anchors) < max(1, k):
        best_cell = None
        best_distance = -1
        for cell in cells:
            distance = min(
                abs(cell[0] - anchor[0]) + abs(cell[1] - anchor[1])
                for anchor in anchors
            )
            if distance > best_distance or (
                distance == best_distance and best_cell is not None and cell < best_cell
            ):
                best_distance = distance
                best_cell = cell
        if best_cell is None or best_cell in anchors:
            # Small components: repeat anchors deterministically.
            best_cell = cells[len(anchors) % len(cells)]
        anchors.append(best_cell)
    return anchors


def _sample_destination(
    cells: Sequence[Tuple[int, int]],
    anchor: Tuple[int, int],
    rng: np.random.Generator,
    *,
    forbidden: Tuple[int, int],
    allowed: Optional[set] = None,
) -> Tuple[int, int]:
    for radius in (2, 3, 4, 6, 8, 12):
        candidates = [
            cell
            for cell in cells
            if cell != forbidden
            and max(abs(cell[0] - anchor[0]), abs(cell[1] - anchor[1])) <= radius
            and (allowed is None or cell in allowed)
        ]
        if candidates:
            return candidates[int(rng.integers(0, len(candidates)))]
    fallback = [
        cell
        for cell in cells
        if cell != forbidden and (allowed is None or cell in allowed)
    ]
    if not fallback:
        raise ValueError("no passable destination cells available for this batch")
    return fallback[int(rng.integers(0, len(fallback)))]


def _sample_parcels(
    instance: Instance,
    project: ProjectExtension,
    n_parcels: int,
    rng: np.random.Generator,
) -> List[Parcel]:
    cells = list(_strongly_connected_cells(instance))
    if not cells:
        raise ValueError("the depot has no reachable passable cells")
    horizon = int(project.horizon_slots)
    width = max(1, int(project.time_window_width_slots))
    anchors = _select_anchors(cells, tuple(instance.start), horizon)
    classes = _class_pool(project, n_parcels, rng)

    fragile_allowed = None
    if any(parcel_class == "fragile" for parcel_class in classes):
        fragile_allowed = fragile_safe_cells(instance)
        if not fragile_allowed:
            raise ValueError("fragile parcels requested but no fragile-safe cell exists")

    parcels: List[Parcel] = []
    for index in range(n_parcels):
        target_wave = index % horizon
        anchor = anchors[target_wave % len(anchors)]
        parcel_class = classes[index]
        destination = _sample_destination(
            cells,
            anchor,
            rng,
            forbidden=tuple(instance.start),
            allowed=fragile_allowed if parcel_class == "fragile" else None,
        )
        window_start = target_wave - int(rng.integers(0, width))
        window_start = max(0, min(window_start, horizon - width))
        window_end = window_start + width - 1
        parcels.append(
            Parcel(
                parcel_id=index,
                destination=destination,
                parcel_class=parcel_class,
                window_start=window_start,
                window_end=window_end,
            )
        )
    return parcels


# ---------------------------------------------------------------------------
# Greedy reference certificate
# ---------------------------------------------------------------------------


def _greedy_orderings(problem: CSPProblem) -> List[List[Parcel]]:
    parcels = list(problem.parcels)
    class_rank = {
        parcel_class: index
        for index, parcel_class in enumerate(
            ["standard"] + list(problem.special_parcel_classes)
        )
    }
    return [
        sorted(
            parcels,
            key=lambda p: (
                len(problem.domain(p)),
                p.window_start,
                class_rank.get(p.parcel_class, 99),
                p.parcel_id,
            ),
        ),
        sorted(
            parcels,
            key=lambda p: (
                p.window_end,
                p.window_start,
                len(problem.domain(p)),
                p.parcel_id,
            ),
        ),
        sorted(
            parcels,
            key=lambda p: (
                class_rank.get(p.parcel_class, 99),
                p.window_start,
                p.parcel_id,
            ),
        ),
    ]


def _greedy_assignment(problem: CSPProblem) -> Optional[Dict[int, Trip]]:
    for ordering in _greedy_orderings(problem):
        state = ScheduleState(problem)
        failed = False
        for parcel in ordering:
            candidates = [
                trip
                for trip in problem.domain(parcel)
                if state.can_assign(parcel.parcel_id, trip)[0]
            ]
            if not candidates:
                failed = True
                break

            def score(trip: Trip) -> Tuple[float, ...]:
                existing = list(state.trip_parcels[trip])
                load = len(existing)
                _, new_cost = problem.trip_route(
                    [problem.parcel_by_id[pid] for pid in existing] + [parcel]
                )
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

            chosen = min(candidates, key=score)
            if not state.assign(parcel.parcel_id, chosen):
                failed = True
                break

        if failed:
            continue
        if problem.validate_schedule(state.assignment).feasible:
            return dict(state.assignment)
    return None
