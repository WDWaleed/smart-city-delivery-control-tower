"""Tests for the integrated Control Tower daily simulation loop (P4.1)."""

from __future__ import annotations

import copy

import numpy as np
import pytest

from delivery import api
from delivery.control_tower.disruptions import (
    DISRUPTION_TYPES,
    DisruptionEvent,
    DisruptionState,
    apply_disruption,
    parse_disruptions,
    road_segment_cells,
)
from delivery.control_tower.sim_loop import (
    CONFIGURATIONS,
    DayConfig,
    _reschedule,
    default_risk_cost_map,
    run_day,
    run_paired_days,
)
from delivery.csp.model import Parcel
from delivery.instance import get_canonical_project_instance


@pytest.fixture(scope="module")
def project_instance():
    return get_canonical_project_instance()


def run_small_day(
    seed: int,
    config: str,
    *,
    n_parcels: int = 6,
    **kwargs,
):
    """Runs a short canonical day with budgets that keep the test suite fast."""
    instance, project = get_canonical_project_instance()
    kwargs.setdefault("csp_time_limit_s", 3.0)
    kwargs.setdefault("min_conflicts_time_limit_s", 1.0)
    return run_day(
        seed,
        config,
        instance=instance,
        project=project,
        n_parcels=n_parcels,
        **kwargs,
    )


# ---------------------------------------------------------------------------
# Disruption parsing and handlers
# ---------------------------------------------------------------------------


def test_parse_disruptions_canonical(project_instance):
    _, project = project_instance
    events = parse_disruptions(project)

    assert len(events) == len(project.disruptions) == 3
    assert [event.slot for event in events] == sorted(event.slot for event in events)
    assert {event.type for event in events} <= set(DISRUPTION_TYPES)
    assert events[0].to_dict() == {
        "slot": events[0].slot,
        "type": events[0].type,
        "target": events[0].target,
    }


def test_parse_disruptions_rejects_invalid_inputs(project_instance):
    _, project = project_instance

    bad_type = copy.copy(project)
    bad_type.disruptions = [{"slot": 1, "type": "meteor", "target": 0}]
    with pytest.raises(ValueError, match="unknown type"):
        parse_disruptions(bad_type)

    out_of_range = copy.copy(project)
    out_of_range.disruptions = [
        {"slot": int(project.horizon_slots), "type": "rush_parcel", "target": 1}
    ]
    with pytest.raises(ValueError, match="outside"):
        parse_disruptions(out_of_range)

    duplicate = copy.copy(project)
    duplicate.disruptions = [
        {"slot": 1, "type": "rush_parcel", "target": 1},
        {"slot": 1, "type": "rival_swarm", "target": 1},
    ]
    with pytest.raises(ValueError, match="duplicate"):
        parse_disruptions(duplicate)

    bad_vehicle = copy.copy(project)
    bad_vehicle.disruptions = [
        {"slot": 1, "type": "vehicle_breakdown", "target": int(project.fleet_size)}
    ]
    with pytest.raises(ValueError, match="outside"):
        parse_disruptions(bad_vehicle)


def test_road_closures_never_strand_protected_destinations(project_instance):
    instance, _ = project_instance
    protected = [tuple(instance.start)] + [tuple(stop) for stop in instance.delivery_stops]

    for target in range(4):
        cells = road_segment_cells(instance, target, protected=protected)
        assert set(cells).isdisjoint(protected)

        blocked = copy.copy(instance)
        blocked.grid = instance.grid.copy()
        for row, col in cells:
            blocked.grid[row, col] = -1
        for stop in instance.delivery_stops:
            result = api.plan(instance.start, [stop], instance=blocked)
            assert result.success, (target, stop, result.status)


def test_apply_disruption_covers_every_type(project_instance):
    instance, project = project_instance
    state = DisruptionState(next_parcel_id=100)
    positions = {vehicle: tuple(instance.start) for vehicle in range(project.fleet_size)}

    closure = apply_disruption(
        DisruptionEvent(slot=2, type="road_closure", target=2),
        state,
        instance,
        project,
        current_slot=2,
        active_parcels=[],
        vehicle_positions=positions,
    )
    assert closure["type"] == "road_closure"
    assert state.blocked_cells
    assert set(state.blocked_cells).isdisjoint(
        {tuple(instance.start)} | {tuple(stop) for stop in instance.delivery_stops}
    )

    breakdown = apply_disruption(
        DisruptionEvent(slot=3, type="vehicle_breakdown", target=1),
        state,
        instance,
        project,
        current_slot=3,
        active_parcels=[],
        vehicle_positions=positions,
    )
    assert breakdown["details"]["vehicle"] == 1
    assert 1 in state.unavailable_vehicles

    rush = apply_disruption(
        DisruptionEvent(slot=4, type="rush_parcel", target=5),
        state,
        instance,
        project,
        current_slot=4,
        active_parcels=[],
        vehicle_positions=positions,
    )
    assert len(rush["details"]["parcels"]) == 5
    assert len(state.new_parcels) == 5
    assert {p.parcel_id for p in state.new_parcels} == set(range(100, 105))
    for parcel in state.new_parcels:
        assert 0 <= parcel.window_start <= parcel.window_end < int(project.horizon_slots)
        assert parcel.parcel_class in (
            ["standard"] + list(project.special_parcel_classes)
        )
        assert instance.grid[parcel.destination] >= 0

    outage = apply_disruption(
        DisruptionEvent(slot=6, type="depot_outage", target=2),
        state,
        instance,
        project,
        current_slot=6,
        active_parcels=[],
        vehicle_positions=positions,
    )
    assert outage["details"]["forbidden_slots"] == [6, 7]
    assert {6, 7} <= state.forbidden_slots

    swarm = apply_disruption(
        DisruptionEvent(slot=5, type="rival_swarm", target=3),
        state,
        instance,
        project,
        current_slot=5,
        active_parcels=[],
        vehicle_positions=positions,
    )
    assert len(swarm["details"]["rivals"]) == 3
    assert len(state.extra_rivals) == 3
    for rival in state.extra_rivals:
        row, col = rival["pos"]
        assert instance.grid[row, col] >= 0
        assert rival["kind"] in {"chaser", "blocker", "interceptor"}

    assert [record["type"] for record in state.records] == [
        "road_closure",
        "vehicle_breakdown",
        "rush_parcel",
        "depot_outage",
        "rival_swarm",
    ]


# ---------------------------------------------------------------------------
# Full-day execution
# ---------------------------------------------------------------------------


def test_normal_day_completes_without_disruptions():
    result = run_small_day(
        101,
        "C1",
        enable_disruptions=False,
        rival_enabled=False,
        slip_p=0.0,
    )

    assert result.total_parcels == 6
    assert result.delivered_parcels == 6
    assert result.on_time_delivered == 6
    assert result.on_time_rate == pytest.approx(1.0)
    assert result.delivered_rate == pytest.approx(1.0)
    assert result.total_route_cost > 0.0
    assert result.rival_interceptions == 0
    assert result.replans == 0
    assert result.disruptions_handled == 0
    assert result.disruption_records == []
    assert result.missed_parcels == []
    assert result.steps_executed > 0
    assert result.runtime_s >= 0.0
    assert "backtracking" in result.schedule_method


def test_disruption_day_handles_all_five_types():
    events = [
        DisruptionEvent(slot=0, type="road_closure", target=2),
        DisruptionEvent(slot=1, type="depot_outage", target=1),
        DisruptionEvent(slot=2, type="rush_parcel", target=3),
        DisruptionEvent(slot=3, type="vehicle_breakdown", target=1),
        DisruptionEvent(slot=4, type="rival_swarm", target=2),
    ]
    result = run_small_day(
        202,
        "C1",
        disruption_events=events,
        slip_p=0.1,
        rival_enabled=True,
    )

    assert result.disruptions_handled == len(events)
    assert [record["type"] for record in result.disruption_records] == [
        "road_closure",
        "depot_outage",
        "rush_parcel",
        "vehicle_breakdown",
        "rival_swarm",
    ]
    assert result.total_parcels == 6 + 3
    assert result.replans >= len(events)
    assert 0 <= result.delivered_parcels <= result.total_parcels
    assert 0.0 <= result.on_time_rate <= 1.0
    assert 0.0 <= result.delivered_rate <= 1.0
    assert np.isfinite(result.total_route_cost)
    assert result.runtime_s >= 0.0
    assert result.trips_executed > 0


def test_all_configurations_execute_end_to_end():
    seen = {}
    for config in ("C0", "C1", "C2"):
        result = run_small_day(
            303,
            config,
            enable_disruptions=False,
            slip_p=0.1,
            rival_enabled=True,
        )
        seen[config] = result

        assert result.config == config
        assert result.total_parcels == 6
        assert 0 <= result.delivered_parcels <= result.total_parcels
        assert 0.0 <= result.on_time_rate <= 1.0
        assert np.isfinite(result.total_route_cost)
        assert result.total_route_cost >= 0.0
        assert result.rival_interceptions >= 0
        assert result.steps_executed > 0
        assert result.schedule_method
        assert result.risk_used is (config == "C2")

    assert "naive_pack" in seen["C0"].schedule_method
    assert "naive_pack" not in seen["C1"].schedule_method
    assert "naive_pack" not in seen["C2"].schedule_method
    assert CONFIGURATIONS["C0"].use_csp is False
    assert CONFIGURATIONS["C1"].use_csp is True
    assert CONFIGURATIONS["C2"].use_risk is True


def test_day_result_is_deterministic_for_a_fixed_seed():
    first = run_small_day(
        404,
        "C2",
        enable_disruptions=True,
        slip_p=0.15,
        rival_enabled=True,
    )
    second = run_small_day(
        404,
        "C2",
        enable_disruptions=True,
        slip_p=0.15,
        rival_enabled=True,
    )

    first_dict = first.to_dict()
    second_dict = second.to_dict()
    first_dict.pop("runtime_s")
    second_dict.pop("runtime_s")
    assert first_dict == second_dict


def test_risk_cost_map_is_deterministic_and_positive(project_instance):
    instance, _ = project_instance
    first = default_risk_cost_map(instance)
    second = default_risk_cost_map(instance)

    assert first.shape == instance.grid.shape
    assert np.array_equal(first, second)
    road = instance.grid == 0
    assert np.all(first[road] > 0)
    assert np.all(np.isfinite(first[road]))


def test_run_paired_days_uses_the_same_seed_for_every_configuration():
    results = run_paired_days(
        1,
        configs=("C0", "C1", "C2"),
        quick=False,
        n_parcels=4,
        enable_disruptions=False,
        rival_enabled=False,
        slip_p=0.0,
        csp_time_limit_s=2.0,
        min_conflicts_time_limit_s=1.0,
    )

    assert len(results) == 3
    assert {result.config for result in results} == {"C0", "C1", "C2"}
    assert {result.day_seed for result in results} == {20260}


def test_quick_paired_mode_runs_three_days_per_configuration():
    results = run_paired_days(
        5,
        configs=("C0", "C1"),
        quick=True,
        n_parcels=3,
        enable_disruptions=False,
        rival_enabled=False,
        slip_p=0.0,
        csp_time_limit_s=2.0,
        min_conflicts_time_limit_s=1.0,
    )

    assert len(results) == 6
    assert [result.day_seed for result in results] == [
        20260,
        20260,
        20261,
        20261,
        20262,
        20262,
    ]


def test_reschedule_keeps_partial_assignment_after_capability_loss(project_instance):
    instance, project = project_instance
    stops = [tuple(cell) for cell in instance.delivery_stops]

    # Vehicles 0 and 3 are the only cold-chain-capable vehicles.  Once both are
    # unavailable, the cold-chain parcels are honestly unserviceable, but the
    # standard parcels must still be rescheduled instead of dropping the day.
    active = {
        parcel_id: Parcel(
            parcel_id=parcel_id,
            destination=stops[parcel_id % len(stops)],
            parcel_class="cold_chain" if parcel_id < 3 else "standard",
            window_start=0,
            window_end=7,
        )
        for parcel_id in range(6)
    }
    schedule, method = _reschedule(
        active,
        working_instance=instance,
        project=project,
        current_slot=1,
        forbidden_slots=set(),
        unavailable_vehicles={0, 3},
        risk_cost_map=None,
        use_csp=True,
        use_risk=False,
        seed=7,
        csp_time_limit_s=1.0,
        min_conflicts_time_limit_s=0.5,
        travel_budget=460.0,
    )
    assert schedule
    assert set(schedule) <= {3, 4, 5}
    assert method in {"backtracking_mrv_fc", "min_conflicts", "greedy_partial"}

    # A full-horizon problem that cannot fit is answered with a checked partial
    # assignment rather than an empty schedule.
    overloaded = {
        parcel_id: Parcel(
            parcel_id=parcel_id,
            destination=stops[parcel_id % len(stops)],
            parcel_class="standard",
            window_start=0,
            window_end=7,
        )
        for parcel_id in range(20)
    }
    partial, method = _reschedule(
        overloaded,
        working_instance=instance,
        project=project,
        current_slot=7,
        forbidden_slots=set(),
        unavailable_vehicles={0, 3},
        risk_cost_map=None,
        use_csp=True,
        use_risk=False,
        seed=11,
        csp_time_limit_s=1.0,
        min_conflicts_time_limit_s=0.5,
        travel_budget=460.0,
    )
    assert method == "greedy_partial"
    assert 0 < len(partial) < len(overloaded)


def test_invalid_configuration_is_rejected():
    instance, project = get_canonical_project_instance()
    with pytest.raises(ValueError, match="unknown configuration"):
        run_day(
            1,
            DayConfig(name="C9", use_csp=True, use_risk=False),
            instance=instance,
            project=project,
            n_parcels=2,
        )
