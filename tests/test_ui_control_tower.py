"""P5.1 Control Tower tests: five tabs, stamps, and backend parity.

These tests assert that the Streamlit dashboard is a thin presentation layer
over the same validated backends used by the CLI, CSP solvers, risk BN, and
ReAct dispatcher.  They are deterministic and do not touch tracked artifacts.
"""

from pathlib import Path

import pytest

from delivery.csp.backtracking import solve_backtracking
from delivery.csp.generator import FEASIBLE, generate_batch
from delivery.csp.min_conflicts import solve_min_conflicts
from delivery.csp.model import CSPProblem
from delivery.instance import get_canonical_project_instance
from delivery.llm.tools import DispatcherToolbox
from delivery.risk import exact_query, rejection_sampling
from delivery.stamp import STAMP
from delivery.twists.registry import build_twist_stack
from delivery.ui.backend import (
    build_ui_csp_schedule,
    build_ui_risk_context,
    run_ui_dispatcher,
    run_ui_risk_query,
)
from delivery.world.grid import GridWorld

APP_PATH = Path(__file__).resolve().parent.parent / "delivery" / "ui" / "app.py"

TAB_LABELS = [
    "1. City Map & Routing",
    "2. Fleet Schedule (CSP)",
    "3. Delivery Risk (BN)",
    "4. Rival Arena",
    "5. LLM Dispatcher",
]

SIX_CONSTRAINTS = ["A", "B", "C", "D", "E", "F"]


def test_control_tower_renders_five_tabs_with_stamps():
    """The app starts cleanly, exposes all five tabs, and stamps every one."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(APP_PATH), default_timeout=180).run()

    assert not at.exception, [exc.value for exc in at.exception]
    assert [tab.label for tab in at.tabs] == TAB_LABELS

    tab_stamps = [
        caption.value
        for caption in at.caption
        if caption.value.startswith("Tab Stamp:")
    ]
    assert len(tab_stamps) == len(TAB_LABELS)
    assert all(STAMP in value for value in tab_stamps)

    # Header and footer stamps are rendered as HTML markdown on every rerun.
    assert any(STAMP in markdown.value for markdown in at.markdown)
    assert not at.error


def test_ui_csp_schedule_matches_direct_solvers_and_six_constraints():
    """UI CSP output matches direct Backtracking / Min-Conflicts execution."""
    instance, project = get_canonical_project_instance()
    ui = build_ui_csp_schedule(instance, project, n_parcels=12, seed=20260)

    assert ui["feasible"] is True
    assert ui["status"] == "SOLVED"
    assert [row["Rule"] for row in ui["constraints"]] == SIX_CONSTRAINTS
    for row in ui["constraints"]:
        assert row["backtracking"] == "PASS", row
        assert row["min_conflicts"] == "PASS", row

    batch = generate_batch(instance, project, 12, seed=20260)
    assert batch.status == FEASIBLE
    direct_backtracking = solve_backtracking(batch.problem, time_limit_s=5.0)
    direct_min_conflicts = solve_min_conflicts(
        batch.problem, seed=20260, time_limit_s=3.0
    )

    for solver, direct in (
        ("backtracking", direct_backtracking),
        ("min_conflicts", direct_min_conflicts),
    ):
        reported = ui["solvers"][solver]
        assert reported["solved"] is True
        assert reported["status"] == direct.status
        assert reported["assignments_tried"] == direct.assignments_tried
        assert reported["backtracks"] == direct.backtracks
        assert reported["trips_used"] == direct.trips_used
        assert direct.assignment is not None
        assert batch.problem.validate_schedule(direct.assignment).feasible is True


def test_ui_disruption_reschedule_matches_direct_constrained_problem():
    """Disruption injection rebuilds the same constrained CSP the daily loop uses."""
    instance, project = get_canonical_project_instance()
    ui = build_ui_csp_schedule(
        instance,
        project,
        n_parcels=12,
        seed=20260,
        disruption={"type": "vehicle_breakdown", "target": 9, "slot": 6},
    )

    assert ui["disruption"]["type"] == "vehicle_breakdown"
    assert ui["disruption"]["details"]["vehicle"] == 1
    assert ui["unavailable_vehicles"] == [1]
    assert ui["status"] == "SOLVED"
    assert all(row["backtracking"] == "PASS" for row in ui["constraints"])
    assert all(row["min_conflicts"] == "PASS" for row in ui["constraints"])
    assert all(
        not row["Backtracking"].startswith("V1 ") for row in ui["parcels"]
    )

    batch = generate_batch(instance, project, 12, seed=20260)
    constrained = CSPProblem(
        instance,
        project,
        batch.parcels,
        unavailable_vehicles=[1],
    )
    direct = solve_backtracking(constrained, time_limit_s=5.0)
    reported = ui["solvers"]["backtracking"]
    assert direct.solved is True
    assert reported["assignments_tried"] == direct.assignments_tried
    assert reported["backtracks"] == direct.backtracks
    assert reported["trips_used"] == direct.trips_used
    assert constrained.validate_schedule(direct.assignment).feasible is True

    # Road closures must rebuild the working grid and still honour all six rules.
    closed = build_ui_csp_schedule(
        instance,
        project,
        n_parcels=12,
        seed=20260,
        disruption={"type": "road_closure", "target": 2, "slot": 3},
    )
    assert closed["disruption"]["type"] == "road_closure"
    assert closed["blocked_cells"]
    assert all(row["backtracking"] == "PASS" for row in closed["constraints"])
    assert all(row["min_conflicts"] == "PASS" for row in closed["constraints"])


def test_ui_risk_query_matches_exact_inference_and_rejection_sampling():
    """The UI risk query returns the same posterior as the Task 3 backend."""
    evidence = {"weather": "Rain", "rush_hour": "Peak", "public_event": "Present"}
    ui = run_ui_risk_query(
        evidence=evidence,
        variable="delay",
        query_state="Delayed",
        n_samples=2000,
        seed=7,
        n_episodes=2000,
    )

    context = build_ui_risk_context(n_episodes=2000)
    direct_exact = exact_query(
        context["model"],
        context["dataset"],
        "delay",
        evidence,
        "Delayed",
    )
    assert ui["exact"]["estimate"] == pytest.approx(direct_exact.estimate)
    assert ui["exact"]["probabilities"] == pytest.approx(direct_exact.probabilities)

    direct_sampling = rejection_sampling(
        context["dataset"],
        "delay",
        evidence,
        "Delayed",
        n_samples=2000,
        seed=7,
        exact_probability=direct_exact.estimate,
    )
    assert ui["sampling"]["estimate"] == pytest.approx(direct_sampling.estimate)
    assert ui["sampling"]["accepted_count"] == direct_sampling.accepted_count
    assert ui["sampling"]["acceptance_rate"] == pytest.approx(
        direct_sampling.acceptance_rate
    )
    assert ui["sampling"]["probabilities"] == pytest.approx(
        direct_sampling.probabilities
    )


def test_ui_dispatcher_calls_match_direct_toolbox_and_validator_toggle():
    """UI dispatcher traces are produced by the same tools and validator."""
    instance, project = get_canonical_project_instance()
    world = GridWorld(instance)
    twists = build_twist_stack(instance, world)
    toolbox = DispatcherToolbox(instance=instance, world=world, twists=twists)

    request = (
        "Deliver Stop 3 first, then complete the remaining deliveries, "
        "using A* with our own heuristic."
    )
    ui = run_ui_dispatcher(
        instance,
        request_text=request,
        llm_mode="replay",
        use_validation=True,
        project_mode=True,
        request_id="P4-01",
    )
    direct = toolbox.plan_route(
        algorithm="astar",
        heuristic="own",
        constraints={"stop_order": [3]},
    )

    assert ui["status"] == "COMPLETED"
    assert ui["tool_calls_count"] == 1
    assert ui["validation_interventions"] == 0
    tool_steps = [step for step in ui["steps"] if step["tool_name"]]
    assert tool_steps[0]["tool_name"] == "plan_route"
    assert tool_steps[0]["observation"] == direct
    assert tool_steps[0]["observation"]["constraints_satisfied"] == [
        "reach_all_stops",
        "stop_order",
    ]

    # P4-05's scripted first action hallucinates vehicle 9; the validator must
    # intercept it and produce the repaired, feasible reschedule.
    breakdown = (
        "Vehicle 2 breaks down at slot 6. "
        "Reschedule the remaining parcels for the rest of the day."
    )
    guarded = run_ui_dispatcher(
        instance,
        request_text=breakdown,
        llm_mode="replay",
        use_validation=True,
        project_mode=True,
        request_id="P4-05",
    )
    assert guarded["status"] == "COMPLETED"
    assert guarded["validation_interventions"] == 1
    assert guarded["steps"][0]["validation_error"]
    assert guarded["steps"][0]["tool_name"] == "reschedule"
    assert guarded["steps"][1]["tool_name"] == "reschedule"
    assert not guarded["steps"][1]["validation_error"]
    assert guarded["final_payload"]["status"] == "SUCCESS"

    unguarded = run_ui_dispatcher(
        instance,
        request_text=breakdown,
        llm_mode="replay",
        use_validation=False,
        project_mode=True,
        request_id="P4-05",
    )
    assert unguarded["status"] == "COMPLETED"
    assert unguarded["validation_interventions"] == 0
    assert all(not step["validation_error"] for step in unguarded["steps"])
