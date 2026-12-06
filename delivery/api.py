"""Public OEL planning API (PD1).

Exposes the state-independent planning primitives reused by the fleet CSP and
the risk-aware planner:

- :func:`plan` computes an optimal multi-stop route from ``start`` visiting every
  goal, honouring the full twist state (including an undelivered fragile parcel).
- :func:`cost` returns the deterministic **directed** shortest-path travel cost
  from cell ``a`` to cell ``b``.

``cost`` is a static city-graph query: it honours ``one_way_streets`` and any
cost modifiers, and treats the fragile parcel as already delivered so the result
does not depend on hidden state.  The CSP applies the fragile-class restriction
separately (PD5), using the undelivered rule to forbid ``mud``/``ford``-only
corridors for fragile parcels.

A ``cost_map`` override replaces the per-cell traversal costs (for example the
risk-aware ``c * (1 + lambda * P(delay))`` scaling from PD7) without bypassing
one-way or fragile transition legality.

Precomputed ``GridWorld`` / ``TwistStack`` / reverse-Dijkstra fields are cached
per ``(instance fingerprint, twists, cost_map hash)`` so repeated pairwise CSP
travel-time lookups are O(1).
"""

from __future__ import annotations

import copy
import hashlib
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

import numpy as np

from delivery.heuristics.baselines import MaxRelaxedDistanceHeuristic
from delivery.instance import Instance, get_canonical_instance
from delivery.search.astar import astar_search
from delivery.search.core import Metrics, SearchStatus
from delivery.search.problem import ACTION_NAMES, DeliveryProblem
from delivery.twists.base import TwistStack
from delivery.twists.registry import build_twist_stack
from delivery.world.distance import distance_field
from delivery.world.grid import GridWorld

# Reverse edges: N <-> S, E <-> W (same convention as delivery.twists.one_way).
_OPPOSITE = (2, 3, 0, 1)

_MAX_CACHE_ENTRIES = 8


@dataclass
class PlanResult:
    """Outcome of :func:`plan` (a thin, serializable view over ``SearchResult``)."""

    status: SearchStatus
    cost: float = float("inf")
    plan: Optional[List[int]] = None
    trajectory: Optional[List[Tuple[int, int]]] = None
    length: int = 0
    metrics: Metrics = field(default_factory=Metrics)
    instance_id: str = ""
    start: Tuple[int, int] = (0, 0)
    goals: Tuple[Tuple[int, int], ...] = ()
    failure_reason: Optional[str] = None

    @property
    def success(self) -> bool:
        """True when the search reached a goal state with a valid plan."""
        return self.status == SearchStatus.SUCCESS

    def to_dict(self) -> Dict[str, Any]:
        """Returns a JSON-friendly representation (action names, not indices)."""
        return {
            "instance_id": self.instance_id,
            "status": self.status.value,
            "success": self.success,
            "cost": self.cost if np.isfinite(self.cost) else None,
            "length": self.length,
            "plan": (
                [ACTION_NAMES.get(a, str(a)) for a in self.plan]
                if self.plan is not None
                else None
            ),
            "trajectory": (
                [list(p) for p in self.trajectory]
                if self.trajectory is not None
                else None
            ),
            "metrics": self.metrics.to_dict(),
            "start": list(self.start),
            "goals": [list(g) for g in self.goals],
            "failure_reason": self.failure_reason,
        }


@dataclass
class _CityContext:
    """Cached city graph, twist stack, and lazy reverse-distance fields."""

    instance: Instance
    world: GridWorld
    stack: TwistStack
    static_extra: Tuple[Any, ...]
    reverse_fields: Dict[int, np.ndarray] = field(default_factory=dict)


_CITY_CACHE: "OrderedDict[Tuple[str, str, Tuple[str, ...], str], _CityContext]" = (
    OrderedDict()
)


def clear_cache() -> None:
    """Drops all cached city contexts and distance fields."""
    _CITY_CACHE.clear()


def cache_info() -> Dict[str, int]:
    """Returns cache diagnostics for tests and experiment logs."""
    return {
        "entries": len(_CITY_CACHE),
        "max_entries": _MAX_CACHE_ENTRIES,
        "reverse_fields": sum(len(ctx.reverse_fields) for ctx in _CITY_CACHE.values()),
    }


def _instance_fingerprint(instance: Instance) -> str:
    """Hashes the geometry and twist-affecting fields of an instance."""
    h = hashlib.sha256()
    h.update(np.ascontiguousarray(instance.grid, dtype=np.int8).tobytes())
    h.update(
        repr(
            (
                int(instance.n),
                tuple(instance.start),
                tuple(tuple(p) for p in instance.delivery_stops),
                int(instance.seed),
                tuple(sorted(instance.terrain_cost.items())),
            )
        ).encode("utf-8")
    )
    return h.hexdigest()


def _cost_map_hash(cost_map: Optional[np.ndarray]) -> str:
    """Hashes a cost-map override for cache keying (``none`` when absent)."""
    if cost_map is None:
        return "none"
    arr = np.ascontiguousarray(cost_map, dtype=np.float64)
    return f"{arr.shape[0]}x{arr.shape[1]}:{hashlib.sha256(arr.tobytes()).hexdigest()}"


def _normalise_twists(
    instance: Instance,
    twists: Optional[Union[Sequence[str], TwistStack]],
) -> Tuple[str, ...]:
    """Returns the ordered twist-name tuple used to build the city graph."""
    if twists is None:
        return tuple(instance.twists)
    if isinstance(twists, TwistStack):
        return tuple(t.name for t in twists.twists if t.enabled)
    return tuple(str(t) for t in twists)


def _build_context(
    instance: Instance,
    twist_names: Tuple[str, ...],
    cost_map: Optional[np.ndarray],
) -> _CityContext:
    """Builds a world and twist stack for the requested city configuration."""
    world = GridWorld(instance, cost_map=cost_map)

    if tuple(instance.twists) == twist_names:
        stack = build_twist_stack(instance, world)
    else:
        override = copy.copy(instance)
        override.twists = list(twist_names)
        stack = build_twist_stack(override, world)

    # Static cost queries assume the fragile parcel is already delivered.
    static_extra = stack.initial_extra_state(world)
    if "fragile_delivered" in stack.extra_names:
        extra = stack.unpack_extra(static_extra)
        extra["fragile_delivered"] = True
        static_extra = stack.pack_extra(extra)

    return _CityContext(
        instance=instance,
        world=world,
        stack=stack,
        static_extra=static_extra,
    )


def _get_context(
    instance: Optional[Instance],
    twists: Optional[Union[Sequence[str], TwistStack]],
    cost_map: Optional[np.ndarray],
) -> _CityContext:
    """Returns a cached context, rebuilding it only when the key changes."""
    inst = instance if instance is not None else get_canonical_instance()
    twist_names = _normalise_twists(inst, twists)
    key = (
        inst.id,
        _instance_fingerprint(inst),
        twist_names,
        _cost_map_hash(cost_map),
    )

    ctx = _CITY_CACHE.get(key)
    if ctx is None:
        ctx = _build_context(inst, twist_names, cost_map)
        _CITY_CACHE[key] = ctx
        while len(_CITY_CACHE) > _MAX_CACHE_ENTRIES:
            _CITY_CACHE.popitem(last=False)
    else:
        _CITY_CACHE.move_to_end(key)
    return ctx


def _validate_cell(world: GridWorld, pos: Iterable[int], label: str) -> Tuple[int, int]:
    """Validates an in-bounds, passable (row, col) coordinate."""
    try:
        r, c = (int(v) for v in pos)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a (row, col) pair, got {pos!r}") from None
    if not world.in_bounds(r, c):
        raise ValueError(f"{label} ({r}, {c}) is out of bounds for {world.n}x{world.n}")
    if not world.passable[r, c]:
        raise ValueError(f"{label} ({r}, {c}) is a blocked cell")
    return r, c


class _DirectedEdgeModel:
    """Exact directed edge provider for reverse-Dijkstra travel costs.

    Unlike ``TwistStack.relaxed_graph`` (used for admissible heuristics), this
    model keeps one-way restrictions and applies the active cost modifiers.
    """

    def __init__(
        self,
        world: GridWorld,
        stack: TwistStack,
        extra: Tuple[Any, ...],
    ):
        self.world = world
        self.stack = stack
        self.extra = extra

    def get_edges(self, u: int, reverse: bool = False) -> List[Tuple[int, float]]:
        """Returns outgoing edges (forward) or predecessors (reverse) of ``u``."""
        world = self.world
        ur, uc = world.rc(u)
        edges: List[Tuple[int, float]] = []

        for d in range(4):
            v = int(world.neighbor_table[u, d])
            if v == -1:
                continue
            vr, vc = world.rc(v)

            if reverse:
                # Edge v -> u: step in direction OPPOSITE[d] from v into u.
                action = _OPPOSITE[d]
                if not self.stack.is_action_legal(
                    (vr, vc), action, (ur, uc), self.extra, world
                ):
                    continue
                base = float(world.move_cost_table[v, action])
                step_cost = self.stack.compute_step_cost(
                    (vr, vc), action, (ur, uc), base, self.extra, world
                )
                edges.append((v, step_cost))
            else:
                if not self.stack.is_action_legal(
                    (ur, uc), d, (vr, vc), self.extra, world
                ):
                    continue
                base = float(world.move_cost_table[u, d])
                step_cost = self.stack.compute_step_cost(
                    (ur, uc), d, (vr, vc), base, self.extra, world
                )
                edges.append((v, step_cost))

        return edges


def plan(
    start: Iterable[int],
    goals: Iterable[Iterable[int]],
    instance: Optional[Instance] = None,
    cost_map: Optional[np.ndarray] = None,
    twists: Optional[Union[Sequence[str], TwistStack]] = None,
    constraints: Optional[Dict[int, int]] = None,
) -> PlanResult:
    """Plans an optimal route from ``start`` visiting every goal.

    Args:
        start: ``(row, col)`` starting cell.
        goals: Iterable of distinct ``(row, col)`` delivery goals (any order).
        instance: Base city instance; defaults to the canonical project instance.
        cost_map: Optional per-cell traversal-cost override (risk-aware scaling).
        twists: Optional twist names (or a ``TwistStack`` whose names are used);
            defaults to ``instance.twists``.
        constraints: Optional precedence map
            ``{dependent_goal_index: prerequisite_goal_index}``.

    Returns:
        A :class:`PlanResult`; on an unreachable goal the status is ``FAILED``
        and ``cost`` is ``inf``.
    """
    ctx = _get_context(instance, twists, cost_map)
    world = ctx.world

    start_pos = _validate_cell(world, start, "start")
    goal_list = [_validate_cell(world, goal, "goal") for goal in goals]
    if len(set(goal_list)) != len(goal_list):
        raise ValueError(f"goals must be distinct, got {goal_list!r}")

    if constraints:
        for dependent, prerequisite in constraints.items():
            if not (0 <= int(dependent) < len(goal_list)):
                raise ValueError(f"constraint dependent index {dependent} is out of range")
            if not (0 <= int(prerequisite) < len(goal_list)):
                raise ValueError(f"constraint prerequisite index {prerequisite} is out of range")
            if int(dependent) == int(prerequisite):
                raise ValueError(f"constraint {dependent}->{prerequisite} is self-referential")

    planning_instance = copy.copy(ctx.instance)
    planning_instance.start = start_pos
    planning_instance.delivery_stops = goal_list

    problem = DeliveryProblem(
        planning_instance,
        world=world,
        twist_stack=ctx.stack,
        constraints=constraints,
    )
    heuristic = MaxRelaxedDistanceHeuristic(problem)
    result = astar_search(problem, heuristic)

    return PlanResult(
        status=result.status,
        cost=result.cost,
        plan=result.plan,
        trajectory=result.trajectory,
        length=result.length,
        metrics=result.metrics,
        instance_id=ctx.instance.id,
        start=start_pos,
        goals=tuple(goal_list),
        failure_reason=result.failure_reason,
    )


def cost(
    a: Iterable[int],
    b: Iterable[int],
    instance: Optional[Instance] = None,
    cost_map: Optional[np.ndarray] = None,
    twists: Optional[Union[Sequence[str], TwistStack]] = None,
) -> float:
    """Returns the directed shortest-path cost from ``a`` to ``b``.

    The query is static (fragile parcel treated as delivered) and honours
    ``one_way_streets`` plus any active cost modifiers.  Unreachable pairs
    return ``float('inf')``.  The first query to a target computes and caches
    its reverse-Dijkstra field; subsequent pairs are O(1) lookups.
    """
    ctx = _get_context(instance, twists, cost_map)
    world = ctx.world

    a_pos = _validate_cell(world, a, "a")
    b_pos = _validate_cell(world, b, "b")

    target = world.idx(*b_pos)
    field = ctx.reverse_fields.get(target)
    if field is None:
        model = _DirectedEdgeModel(world, ctx.stack, ctx.static_extra)
        field = distance_field(world, source=b_pos, reverse=True, edge_model=model)
        ctx.reverse_fields[target] = field

    return float(field[a_pos])
