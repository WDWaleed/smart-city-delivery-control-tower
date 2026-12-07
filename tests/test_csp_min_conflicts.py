"""Tests for the from-scratch min-conflicts local-search solver (P2.3)."""

from __future__ import annotations

import math

import pytest

from delivery.csp.generator import generate_batch
from delivery.csp.min_conflicts import solve_min_conflicts
from delivery.instance import get_canonical_project_instance

from tests.csp_helpers import base_problem, unsolvable_problem


def assert_solved_and_valid(problem, solution) -> None:
    assert solution.solved is True
    assert solution.status == "SOLVED"
    assert solution.assignment is not None
    report = problem.validate_schedule(solution.assignment)
    assert report.feasible, report.violations
    assert report.violations == []
    assert solution.conflicts_final == 0
    assert solution.trips_used == report.trips_used
    assert solution.waves_used == report.waves_used


@pytest.mark.parametrize("n_parcels", [100, 134, 150])
def test_min_conflicts_solves_stress_sized_instances(n_parcels):
    inst, project = get_canonical_project_instance()
    batch = generate_batch(inst, project, n_parcels, seed=3000 + n_parcels)
    assert batch.status == "FEASIBLE"
    assert batch.generated_count == n_parcels

    solution = solve_min_conflicts(
        batch.problem,
        seed=11,
        max_steps=5000,
        max_restarts=3,
        stall_limit=250,
        time_limit_s=20.0,
    )

    assert_solved_and_valid(batch.problem, solution)
    assert solution.assignments_tried > 0
    assert solution.candidate_evaluations > 0
    assert solution.conflicts_initial > 0
    assert solution.trips_used >= math.ceil(n_parcels / project.vehicle_capacity)
    assert solution.waves_used * batch.problem.max_trips_per_vehicle_slot >= (
        solution.trips_used
    )
    assert solution.runtime_s < 20.0


def test_min_conflicts_is_deterministic_for_fixed_seed():
    inst, project = get_canonical_project_instance()
    batch = generate_batch(inst, project, 100, seed=4100)
    assert batch.status == "FEASIBLE"

    first = solve_min_conflicts(batch.problem, seed=5, max_steps=5000)
    second = solve_min_conflicts(batch.problem, seed=5, max_steps=5000)

    assert first.status == second.status == "SOLVED"
    assert first.assignment == second.assignment
    assert first.assignments_tried == second.assignments_tried
    assert first.conflicts_initial == second.conflicts_initial
    assert first.conflicts_final == second.conflicts_final
    assert first.candidate_evaluations == second.candidate_evaluations


def test_min_conflicts_reports_conflicts_when_budget_is_exhausted():
    problem = unsolvable_problem()

    solution = solve_min_conflicts(
        problem,
        seed=3,
        max_steps=50,
        max_restarts=1,
        stall_limit=20,
        time_limit_s=5.0,
    )

    assert solution.solved is False
    assert solution.status in {"UNSOLVED", "TIMEOUT"}
    assert solution.conflicts_final > 0
    assert solution.assignment is not None
    assert len(solution.assignment) == len(problem.parcels)


def test_min_conflicts_empty_domain_is_unsolvable():
    problem = base_problem(travel_budget=1.0)

    solution = solve_min_conflicts(problem)

    assert solution.solved is False
    assert solution.status == "UNSOLVABLE"
    assert "empty domain" in solution.message
