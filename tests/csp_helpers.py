"""Shared fixtures and an independent brute-force oracle for Task 2 CSP tests."""

from __future__ import annotations

import itertools
from typing import Dict, Optional

import numpy as np

from delivery.csp.model import CSPProblem, Parcel, Trip
from delivery.instance import Instance, ProjectExtension


def make_instance(
    grid,
    *,
    start=(0, 0),
    stops=None,
    twists=None,
    seed: int = 12345,
) -> Instance:
    grid_arr = np.asarray(grid, dtype=np.int8)
    n = int(grid_arr.shape[0])
    return Instance(
        id="CSP-TEST",
        n=n,
        grid=grid_arr,
        terrain_cost={"road": 3, "grass": 4, "mud": 5, "ford": 7},
        obstacle_density=float(np.mean(grid_arr < 0)),
        start=tuple(start),
        delivery_stops=[tuple(p) for p in (stops or [(n - 1, n - 1)])],
        adversary="chaser",
        slip_probability=0.0,
        adversary_search_depth=3,
        twists=list(twists or []),
        seed=seed,
        cms_ids=["TEST01"],
    )


def make_project(**overrides) -> ProjectExtension:
    defaults = dict(
        fleet_size=1,
        vehicle_capacity=2,
        vehicle_capabilities=[["standard"]],
        special_parcel_classes=[],
        parcels_per_day=4,
        stress_test_parcels=6,
        horizon_slots=2,
        time_window_width_slots=1,
        charging_bays=1,
        bn_extra_causes=["public_event", "driver_fatigue"],
        risk_lambda=1.0,
        disruptions=[],
    )
    defaults.update(overrides)
    return ProjectExtension(**defaults)


def base_problem(**overrides) -> CSPProblem:
    """Four parcels, one vehicle, capacity two; MRV beats chronological search."""
    travel_budget = float(overrides.pop("travel_budget", 100.0))
    inst = make_instance(np.zeros((4, 4), dtype=np.int8), stops=[(3, 3)])
    project = make_project(**overrides)
    parcels = [
        Parcel(0, (0, 1), "standard", 0, 1),
        Parcel(1, (0, 2), "standard", 0, 1),
        Parcel(2, (1, 1), "standard", 0, 0),
        Parcel(3, (1, 2), "standard", 0, 0),
    ]
    return CSPProblem(inst, project, parcels, travel_budget=travel_budget)


def six_parcel_problem() -> CSPProblem:
    """Six parcels with two trip values each, small enough for exhaustive search."""
    inst = make_instance(np.zeros((6, 6), dtype=np.int8), stops=[(5, 5)])
    project = make_project(
        fleet_size=1,
        vehicle_capacity=3,
        horizon_slots=3,
        charging_bays=1,
    )
    parcels = [
        Parcel(i, (i, 1), "standard", i % 3, i % 3) for i in range(6)
    ]
    return CSPProblem(inst, project, parcels, travel_budget=100.0)


def unsolvable_problem() -> CSPProblem:
    """Two capacity-one parcels in one wave with no charging bay: impossible."""
    inst = make_instance(np.zeros((4, 4), dtype=np.int8), stops=[(3, 3)])
    project = make_project(
        fleet_size=1,
        vehicle_capacity=1,
        horizon_slots=1,
        charging_bays=0,
    )
    parcels = [
        Parcel(0, (0, 1), "standard", 0, 0),
        Parcel(1, (0, 2), "standard", 0, 0),
    ]
    return CSPProblem(inst, project, parcels, travel_budget=100.0)


def brute_force_solve(problem: CSPProblem) -> Optional[Dict[int, Trip]]:
    """Own exhaustive oracle: enumerate domains and validate every leaf.

    Deliberately independent of both solvers: it uses only ``itertools.product``
    and the public ``validate_schedule`` checker.
    """
    parcels = list(problem.parcels)
    domains = [problem.domain(parcel) for parcel in parcels]
    size = 1
    for domain in domains:
        size *= len(domain)
    if size > 100_000:
        raise AssertionError(f"oracle fixture too large: {size} leaves")

    for combination in itertools.product(*domains):
        assignment = {
            parcel.parcel_id: trip
            for parcel, trip in zip(parcels, combination)
        }
        if problem.validate_schedule(assignment).feasible:
            return assignment
    return None
