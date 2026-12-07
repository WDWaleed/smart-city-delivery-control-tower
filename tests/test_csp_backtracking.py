"""Tests for the from-scratch backtracking + MRV + forward-checking solver (P2.2)."""

from __future__ import annotations

import math

import pytest

from delivery.csp.backtracking import solve_backtracking
from delivery.csp.generator import generate_batch
from delivery.instance import get_canonical_project_instance

from tests.csp_helpers import (
    base_problem,
    brute_force_solve,
    six_parcel_problem,
    unsolvable_problem,
)


def assert_solution_is_valid(problem, solution) -> None:
    assert solution.solved is True
    assert solution.status == "SOLVED"
    assert solution.assignment is not None
    report = problem.validate_schedule(solution.assignment)
    assert report.feasible, report.violations
    assert report.violations == []
    assert solution.conflicts_final == 0
    assert solution.trips_used == report.trips_used
    assert solution.waves_used == report.waves_used


def test_bruteforce_oracle_matches_solver_on_four_parcels():
    problem = base_problem()
    oracle = brute_force_solve(problem)

    solution = solve_backtracking(problem)

    assert oracle is not None
    assert solution.solved is True
    assert_solution_is_valid(problem, solution)


def test_bruteforce_oracle_matches_solver_on_six_parcels():
    problem = six_parcel_problem()
    oracle = brute_force_solve(problem)

    solution = solve_backtracking(problem)

    assert oracle is not None
    assert solution.solved is True
    assert_solution_is_valid(problem, solution)


def test_unsolvable_fixture_matches_oracle():
    problem = unsolvable_problem()

    oracle = brute_force_solve(problem)
    solution = solve_backtracking(problem)

    assert oracle is None
    assert solution.solved is False
    assert solution.status == "UNSOLVABLE"
    assert solution.assignment is None
    assert solution.assignments_tried > 0
    assert solution.backtracks > 0


def test_mrv_and_forward_checking_reduce_assignments_tried():
    problem = base_problem()

    mrv_fc = solve_backtracking(problem, use_mrv=True, use_forward_checking=True)
    chronological = solve_backtracking(
        problem, use_mrv=False, use_forward_checking=False
    )

    assert mrv_fc.solved and chronological.solved
    assert_solution_is_valid(problem, mrv_fc)
    assert_solution_is_valid(problem, chronological)
    assert mrv_fc.assignments_tried < chronological.assignments_tried
    assert mrv_fc.backtracks <= chronological.backtracks
    assert mrv_fc.method == "backtracking_mrv_fc"
    assert chronological.method == "backtracking_chronological"


def test_daily_schedule_passes_validate_schedule_with_zero_violations():
    inst, project = get_canonical_project_instance()
    batch = generate_batch(inst, project, project.parcels_per_day, seed=2026)
    assert batch.status == "FEASIBLE"

    solution = solve_backtracking(batch.problem, time_limit_s=30.0)

    assert_solution_is_valid(batch.problem, solution)
    assert solution.assignments_tried >= project.parcels_per_day
    assert solution.constraint_checks >= solution.assignments_tried
    assert solution.runtime_s >= 0.0
    assert solution.trips_used >= math.ceil(
        project.parcels_per_day / project.vehicle_capacity
    )
    assert solution.waves_used <= solution.trips_used
    assert solution.waves_used * batch.problem.max_trips_per_vehicle_slot >= (
        solution.trips_used
    )


def test_solver_is_deterministic_for_fixed_input():
    problem = base_problem()

    first = solve_backtracking(problem)
    second = solve_backtracking(problem)

    assert first.assignment == second.assignment
    assert first.assignments_tried == second.assignments_tried
    assert first.backtracks == second.backtracks
    assert first.constraint_checks == second.constraint_checks
    assert first.status == second.status


def test_empty_domain_is_reported_as_unsolvable():
    problem = base_problem(travel_budget=1.0)

    solution = solve_backtracking(problem)

    assert solution.solved is False
    assert solution.status == "UNSOLVABLE"
    assert "empty domain" in solution.message


def test_node_budget_returns_timeout_with_partial_assignment():
    problem = base_problem()

    solution = solve_backtracking(problem, max_nodes=1)

    assert solution.solved is False
    assert solution.status == "TIMEOUT"
    assert solution.assignments_tried == 1
    assert solution.assignment is not None
    assert len(solution.assignment) < len(problem.parcels)
