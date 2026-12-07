"""Unit tests for the Task 2 CSP model, constraints, and generator (P2.1)."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest

from delivery import api
from delivery.csp.generator import FEASIBILITY_FAILED, FEASIBLE, generate_batch
from delivery.csp.model import (
    CSPProblem,
    Parcel,
    Trip,
    calibrate_travel_budget,
    fragile_safe_cells,
)
from delivery.instance import Instance, ProjectExtension, get_canonical_project_instance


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
        fleet_size=2,
        vehicle_capacity=2,
        vehicle_capabilities=[["standard", "cold_chain"], ["standard", "hazmat"]],
        special_parcel_classes=["cold_chain", "hazmat"],
        parcels_per_day=4,
        stress_test_parcels=6,
        horizon_slots=3,
        time_window_width_slots=1,
        charging_bays=1,
        bn_extra_causes=["public_event", "driver_fatigue"],
        risk_lambda=1.0,
        disruptions=[],
    )
    defaults.update(overrides)
    return ProjectExtension(**defaults)


def tiny_problem(**overrides) -> CSPProblem:
    travel_budget = overrides.pop("travel_budget", 100.0)
    inst = make_instance(np.zeros((4, 4), dtype=np.int8), stops=[(3, 3)])
    parcels = [
        Parcel(0, (0, 1), "standard", 0, 1),
        Parcel(1, (0, 2), "cold_chain", 0, 1),
        Parcel(2, (1, 1), "hazmat", 1, 2),
        Parcel(3, (1, 2), "standard", 1, 2),
    ]
    return CSPProblem(
        inst,
        make_project(**overrides),
        parcels,
        travel_budget=travel_budget,
    )


def rules(report) -> set:
    return {violation.rule for violation in report.violations}


def valid_assignment() -> dict:
    return {
        0: Trip(0, 0, 0),
        1: Trip(0, 0, 0),
        2: Trip(1, 1, 0),
        3: Trip(1, 1, 0),
    }


def test_valid_assignment_passes_all_constraints():
    problem = tiny_problem()
    report = problem.validate_schedule(valid_assignment())

    assert report.feasible, report.violations
    assert report.trip_loads[Trip(0, 0, 0)] == 2
    assert report.trip_loads[Trip(1, 1, 0)] == 2
    assert report.wave_costs[(0, 0)] == pytest.approx(6.0)
    assert report.wave_costs[(1, 1)] == pytest.approx(9.0)
    assert report.charging_events == {0: 0, 1: 0}
    assert report.trips_used == 2
    assert report.waves_used == 2


def test_constraint_a_rejects_out_of_window_slot():
    problem = tiny_problem()
    assignment = valid_assignment()
    assignment[0] = Trip(0, 2, 0)

    report = problem.validate_schedule(assignment)

    assert not report.feasible
    assert "a" in rules(report)


def test_constraint_b_rejects_missing_class_capability():
    problem = tiny_problem()
    assignment = valid_assignment()
    assignment[2] = Trip(0, 1, 0)  # vehicle 0 cannot carry hazmat

    report = problem.validate_schedule(assignment)

    assert not report.feasible
    assert "b" in rules(report)


def test_constraint_c_rejects_capacity_overflow():
    inst = make_instance(np.zeros((4, 4), dtype=np.int8), stops=[(3, 3)])
    project = make_project(
        fleet_size=1,
        vehicle_capacity=2,
        vehicle_capabilities=[["standard"]],
        special_parcel_classes=[],
    )
    parcels = [
        Parcel(0, (0, 1), "standard", 0, 0),
        Parcel(1, (0, 2), "standard", 0, 0),
        Parcel(2, (1, 1), "standard", 0, 0),
    ]
    problem = CSPProblem(inst, project, parcels, travel_budget=100.0)
    assignment = {
        0: Trip(0, 0, 0),
        1: Trip(0, 0, 0),
        2: Trip(0, 0, 0),  # third parcel in a capacity-2 trip
    }

    report = problem.validate_schedule(assignment)

    assert not report.feasible
    assert rules(report) == {"c"}
    assert report.trip_loads[Trip(0, 0, 0)] == 3


def test_constraint_d_rejects_travel_budget_overflow():
    problem = tiny_problem(travel_budget=1.0)

    report = problem.validate_schedule(valid_assignment())

    assert not report.feasible
    assert "d" in rules(report)


def test_constraint_e_rejects_charging_bay_overflow():
    inst = make_instance(np.zeros((4, 4), dtype=np.int8), stops=[(3, 3)])
    project = make_project(
        fleet_size=1,
        vehicle_capabilities=[["standard"]],
        special_parcel_classes=[],
        horizon_slots=1,
        charging_bays=0,
    )
    parcels = [Parcel(i, (i, 1), "standard", 0, 0) for i in range(4)]
    problem = CSPProblem(inst, project, parcels, travel_budget=100.0)
    assignment = {
        0: Trip(0, 0, 0),
        1: Trip(0, 0, 0),
        2: Trip(0, 0, 1),
        3: Trip(0, 0, 1),
    }

    report = problem.validate_schedule(assignment)

    assert not report.feasible
    assert "e" in rules(report)
    assert report.charging_events[0] == 1

    # The same schedule is valid with one charging bay.
    allowed = CSPProblem(
        inst,
        make_project(
            fleet_size=1,
            vehicle_capabilities=[["standard"]],
            special_parcel_classes=[],
            horizon_slots=1,
            charging_bays=1,
        ),
        parcels,
        travel_budget=100.0,
    )
    assert allowed.validate_schedule(assignment).feasible


def test_constraint_f_rejects_fragile_destination_behind_mud():
    grid = [
        [0, 0, 2, 0],
        [0, -1, -1, 0],
        [0, -1, -1, 0],
        [0, -1, -1, 0],
    ]
    inst = make_instance(grid, start=(0, 0), stops=[(0, 3)])
    project = make_project(
        fleet_size=1,
        vehicle_capabilities=[["standard", "fragile"]],
        special_parcel_classes=["fragile"],
        horizon_slots=2,
        charging_bays=1,
    )
    unsafe = Parcel(0, (0, 3), "fragile", 0, 0)
    safe = Parcel(1, (0, 1), "fragile", 0, 0)

    assert (0, 3) not in fragile_safe_cells(inst)
    assert (0, 1) in fragile_safe_cells(inst)

    problem = CSPProblem(inst, project, [unsafe, safe], travel_budget=100.0)
    assert problem.domain(unsafe) == ()

    report = problem.validate_schedule(
        {0: Trip(0, 0, 0), 1: Trip(0, 0, 0)}
    )
    assert not report.feasible
    assert "f" in rules(report)

    safe_only = CSPProblem(inst, project, [safe], travel_budget=100.0)
    assert safe_only.domain(safe)
    assert safe_only.validate_schedule({1: Trip(0, 0, 0)}).feasible


def test_trip_route_matches_direct_api_cost():
    inst = make_instance(np.zeros((4, 4), dtype=np.int8), stops=[(3, 3)])
    project = make_project(
        fleet_size=1,
        vehicle_capabilities=[["standard"]],
        special_parcel_classes=[],
    )
    parcels = [
        Parcel(0, (0, 1), "standard", 0, 0),
        Parcel(1, (0, 2), "standard", 0, 0),
        Parcel(2, (1, 2), "standard", 0, 0),
    ]
    problem = CSPProblem(inst, project, parcels, travel_budget=100.0)

    best = min(
        sum(
            api.cost(a, b, instance=inst)
            for a, b in zip((inst.start,) + perm, perm)
        )
        for perm in itertools.permutations(
            [parcel.destination for parcel in parcels]
        )
    )
    order, cost = problem.trip_route(parcels)

    assert cost == pytest.approx(best)
    assert set(order) == {0, 1, 2}


def test_daily_generation_certificate_is_complete_and_deterministic():
    inst, project = get_canonical_project_instance()

    first = generate_batch(inst, project, project.parcels_per_day, seed=2026)
    second = generate_batch(inst, project, project.parcels_per_day, seed=2026)

    assert first.status == FEASIBLE
    assert first.generated_count == project.parcels_per_day
    assert len(first.parcels) == project.parcels_per_day
    assert first.attempts >= 1
    assert first.validation is not None and first.validation.feasible
    assert first.validation.trips_used >= math.ceil(
        project.parcels_per_day / project.vehicle_capacity
    )
    assert 400.0 <= first.problem.travel_budget <= 520.0

    signature = lambda batch: [  # noqa: E731
        (
            parcel.destination,
            parcel.parcel_class,
            parcel.window_start,
            parcel.window_end,
        )
        for parcel in batch.parcels
    ]
    assert signature(first) == signature(second)
    assert first.reference_assignment == second.reference_assignment


def test_stress_generation_never_reduces_parcel_count():
    inst, project = get_canonical_project_instance()

    batch = generate_batch(inst, project, project.stress_test_parcels, seed=2027)

    assert batch.status == FEASIBLE
    assert batch.generated_count == project.stress_test_parcels
    assert len(batch.parcels) == project.stress_test_parcels
    assert batch.validation is not None and batch.validation.feasible
    assert batch.validation.trips_used >= math.ceil(
        project.stress_test_parcels / project.vehicle_capacity
    )


def test_generator_reports_failure_without_shrinking_the_batch():
    inst = make_instance(np.zeros((4, 4), dtype=np.int8), stops=[(3, 3)])
    project = make_project(
        fleet_size=1,
        vehicle_capabilities=[["standard"]],
        special_parcel_classes=["hazmat"],
        parcels_per_day=10,
        stress_test_parcels=10,
        horizon_slots=2,
        charging_bays=1,
    )

    batch = generate_batch(
        inst,
        project,
        10,
        seed=99,
        max_attempts=2,
    )

    assert batch.status == FEASIBILITY_FAILED
    assert batch.generated_count == 10
    assert len(batch.parcels) == 10
    assert batch.reference_assignment is None
    assert batch.reason


def test_calibration_is_positive_and_cached():
    inst = make_instance(np.zeros((5, 5), dtype=np.int8), stops=[(4, 4)])

    first = calibrate_travel_budget(inst)
    second = calibrate_travel_budget(inst)

    assert first > 0.0
    assert first == pytest.approx(second)
