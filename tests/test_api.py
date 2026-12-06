"""Unit tests for the public OEL planning API (PD1, P1.1).

Covers:
- exact parity with ``DeliveryProblem`` + ``astar_search`` on the project city;
- directed asymmetry under ``one_way_streets``;
- ``cost_map`` scaling and route changes;
- fragile-parcel legality is preserved under a cost override;
- unreachable goals return ``inf`` / ``FAILED``;
- input validation and context/reverse-field caching.
"""

import copy
import math

import numpy as np
import pytest

from delivery import api
from delivery.heuristics.baselines import MaxRelaxedDistanceHeuristic
from delivery.instance import Instance, get_canonical_instance
from delivery.search.astar import astar_search
from delivery.search.core import SearchStatus
from delivery.search.problem import DeliveryProblem
from delivery.twists.registry import build_twist_stack
from delivery.world.grid import GridWorld


@pytest.fixture(autouse=True)
def _clear_api_cache():
    api.clear_cache()
    yield
    api.clear_cache()


def make_instance(
    grid,
    start,
    stops,
    twists=None,
    seed: int = 12345,
) -> Instance:
    """Builds a deterministic test instance around the supplied grid."""
    grid_arr = np.asarray(grid, dtype=np.int8)
    n = int(grid_arr.shape[0])
    return Instance(
        id="API-TEST",
        n=n,
        grid=grid_arr,
        terrain_cost={"road": 3, "grass": 4, "mud": 5, "ford": 7},
        obstacle_density=float(np.mean(grid_arr < 0)),
        start=tuple(start),
        delivery_stops=[tuple(p) for p in stops],
        adversary="chaser",
        slip_probability=0.0,
        adversary_search_depth=3,
        twists=list(twists or []),
        seed=seed,
        cms_ids=["TEST01"],
    )


def make_open_instance(n: int = 4, twists=None) -> Instance:
    """Creates an all-road n x n instance from (0, 0) to (0, n - 1)."""
    return make_instance(
        np.zeros((n, n), dtype=np.int8),
        start=(0, 0),
        stops=[(0, n - 1)],
        twists=twists,
    )


def test_plan_matches_delivery_problem_and_astar_on_project_instance():
    """The API must be a thin wrapper over the canonical search formulation."""
    inst = get_canonical_instance()
    world = GridWorld(inst)
    stack = build_twist_stack(inst, world)
    problem = DeliveryProblem(inst, world=world, twist_stack=stack)
    expected = astar_search(problem, MaxRelaxedDistanceHeuristic(problem))

    got = api.plan(inst.start, inst.delivery_stops, instance=inst)

    assert expected.status == SearchStatus.SUCCESS
    assert got.status == expected.status
    assert got.cost == pytest.approx(expected.cost)
    assert got.plan == expected.plan
    assert got.trajectory == expected.trajectory
    assert got.length == expected.length
    assert got.instance_id == "432382d9"
    assert got.start == inst.start
    assert got.goals == tuple(inst.delivery_stops)
    assert got.to_dict()["status"] == "SUCCESS"


def test_cost_is_directed_under_one_way_streets():
    """A one-way edge makes the reverse direction strictly more expensive."""
    inst = make_open_instance(3, twists=["one_way_streets"])
    world = GridWorld(inst)
    stack = build_twist_stack(inst, world)
    one_way = next(t for t in stack.twists if t.name == "one_way_streets")
    assert one_way.directed_edges, "fixture must produce at least one directed edge"

    u, v, _ = one_way.directed_edges[0]
    a, b = world.rc(u), world.rc(v)

    assert api.cost(a, b, instance=inst) == pytest.approx(3.0)
    assert api.cost(b, a, instance=inst) > 3.0


def test_cost_map_scaling_doubles_cost_and_preserves_path():
    """A uniform cost scale must scale the optimal cost without rerouting."""
    inst = make_open_instance(4)
    base = api.plan((0, 0), [(0, 3)], instance=inst)
    scaled_map = np.full((4, 4), 6.0, dtype=np.float64)

    scaled = api.plan((0, 0), [(0, 3)], instance=inst, cost_map=scaled_map)

    assert base.cost == pytest.approx(9.0)
    assert scaled.cost == pytest.approx(18.0)
    assert scaled.trajectory == base.trajectory
    assert api.cost((0, 0), (0, 3), instance=inst, cost_map=scaled_map) == pytest.approx(18.0)


def test_cost_map_override_changes_route():
    """Penalising a corridor must make the planner detour around it."""
    inst = make_open_instance(4)
    targeted = np.full((4, 4), 3.0, dtype=np.float64)
    targeted[0, 1] = 100.0
    targeted[0, 2] = 100.0

    result = api.plan((0, 0), [(0, 3)], instance=inst, cost_map=targeted)

    assert result.cost == pytest.approx(15.0)
    assert result.trajectory is not None
    assert (0, 1) not in result.trajectory
    assert (0, 2) not in result.trajectory


def test_cost_map_does_not_bypass_fragile_transition_rule():
    """Even a cheap mud cell stays illegal while the fragile parcel is undelivered."""
    grid = [
        [0, 2, 0],
        [0, 0, 0],
        [0, 0, 0],
    ]
    inst = make_instance(grid, start=(0, 0), stops=[(0, 2)])
    cheap_mud = np.full((3, 3), 3.0, dtype=np.float64)
    cheap_mud[0, 1] = 0.1

    result = api.plan(
        (0, 0),
        [(0, 2)],
        instance=inst,
        twists=["fragile_parcel"],
        cost_map=cheap_mud,
    )

    assert result.cost == pytest.approx(12.0)
    assert result.trajectory is not None
    assert (0, 1) not in result.trajectory


def test_unreachable_goal_returns_inf_and_failed():
    """A passable but disconnected goal is reported honestly."""
    grid = [
        [0, 0, 0],
        [-1, -1, -1],
        [0, 0, 0],
    ]
    inst = make_instance(grid, start=(0, 0), stops=[(2, 2)])

    result = api.plan((0, 0), [(2, 2)], instance=inst)

    assert result.status == SearchStatus.FAILED
    assert math.isinf(result.cost)
    assert math.isinf(api.cost((0, 0), (2, 2), instance=inst))


def test_cost_matches_single_goal_astar():
    """``cost(a, b)`` must equal an exact single-goal A* search."""
    inst = make_open_instance(4, twists=["one_way_streets"])
    world = GridWorld(inst)
    stack = build_twist_stack(inst, world)

    pairs = [
        ((0, 0), (0, 3)),
        ((0, 3), (0, 0)),
        ((0, 0), (3, 3)),
        ((3, 3), (0, 0)),
        ((1, 2), (2, 1)),
    ]
    for a, b in pairs:
        planning = copy.copy(inst)
        planning.start = a
        planning.delivery_stops = [b]
        problem = DeliveryProblem(planning, world=world, twist_stack=stack)
        expected = astar_search(problem, MaxRelaxedDistanceHeuristic(problem))
        got = api.cost(a, b, instance=inst)

        if expected.status == SearchStatus.SUCCESS:
            assert got == pytest.approx(expected.cost), f"{a}->{b}"
        else:
            assert math.isinf(got), f"{a}->{b}"


def test_invalid_inputs_raise():
    """Invalid coordinates and cost maps fail loudly instead of silently."""
    inst = make_open_instance(4)

    with pytest.raises(ValueError):
        api.plan((0, 0), [(0, 4)], instance=inst)
    with pytest.raises(ValueError):
        api.cost((-1, 0), (0, 0), instance=inst)
    with pytest.raises(ValueError):
        api.plan((0, 0), [(0, 3)], instance=inst, cost_map=np.ones((3, 3)))
    with pytest.raises(ValueError):
        api.plan((0, 0), [(0, 3), (0, 3)], instance=inst)

    zero_cost = np.full((4, 4), 3.0, dtype=np.float64)
    zero_cost[1, 1] = 0.0
    with pytest.raises(ValueError):
        api.cost((0, 0), (0, 3), instance=inst, cost_map=zero_cost)


def test_context_and_reverse_fields_are_cached():
    """Repeated pairwise queries reuse one context and one reverse field per target."""
    inst = make_open_instance(4)

    first = api.cost((0, 0), (0, 3), instance=inst)
    info_after_first = api.cache_info()
    second = api.cost((1, 1), (0, 3), instance=inst)
    info_after_second = api.cache_info()

    assert first == pytest.approx(9.0)
    assert second == pytest.approx(9.0)
    assert info_after_first["entries"] == 1
    assert info_after_first["reverse_fields"] == 1
    assert info_after_second["entries"] == 1
    assert info_after_second["reverse_fields"] == 1
