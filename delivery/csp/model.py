"""Wave/trip fleet-scheduling CSP model (PD4, PD5, PD11).

The model follows Option A in ``docs/csp_feasibility_analysis.md``:

- a **wave** is a discrete planning bucket ``0 .. horizon_slots - 1``;
- a **trip** is identified by ``(vehicle, slot, trip_index)`` and carries at
  most ``vehicle_capacity`` parcels;
- an **assignment** maps every parcel to exactly one trip;
- six constraints must hold: time windows (a), special-class capability (b),
  trip capacity (c), per-vehicle-wave travel budget (d), charging bays (e),
  and the twist-derived directed/fragile rule (f).

Travel costs come from the OEL API (``delivery.api.cost``) by default and can
be injected for tests.  ``cost(a, b)`` is directed and honours
``one_way_streets``; fragile trips use a dedicated fragile-safe shortest-path
matrix that forbids entering mud/ford while the parcel is undelivered.

Charging interpretation
-----------------------
A vehicle that performs **two trips in the same wave** must recharge between
them, so it occupies a charging bay during that wave.  A vehicle that performs
a single trip recharges after the wave, outside the constrained delivery
window.  Therefore constraint (e) is: at most ``charging_bays`` vehicles may
perform a two-trip wave in the same slot.  This is the operational reading of
"at most 2 vehicles charging simultaneously" and keeps charging from capping
departures or vehicles in transit (PD11).
"""

from __future__ import annotations

import hashlib
import heapq
import itertools
import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Set, Tuple, Union

import numpy as np

from delivery import api
from delivery.instance import Instance, ProjectExtension
from delivery.twists.registry import build_twist_stack
from delivery.world.grid import GridWorld

TripKey = Tuple[int, int, int]
Cell = Tuple[int, int]
CostFn = Callable[[Cell, Cell], float]

_EPS = 1e-9
_FRAGILE_TERRAINS = (2, 3)  # mud, ford

# ---------------------------------------------------------------------------
# Cached city-graph helpers
# ---------------------------------------------------------------------------

_GRAPH_CACHE: Dict[Tuple[Any, ...], List[List[Tuple[int, float]]]] = {}
_SCC_CACHE: Dict[Tuple[Any, ...], Tuple[Cell, ...]] = {}
_BUDGET_CACHE: Dict[Tuple[Any, ...], float] = {}
_FRAGILE_CELLS_CACHE: Dict[Tuple[Any, ...], Set[Cell]] = {}


def _instance_key(instance: Instance) -> Tuple[Any, ...]:
    """Returns a stable key for geometry/twist-dependent caches."""
    grid_hash = hashlib.sha256(
        np.ascontiguousarray(instance.grid, dtype=np.int8).tobytes()
    ).hexdigest()
    return (
        str(instance.id),
        int(instance.seed),
        int(instance.n),
        tuple(instance.start),
        tuple(instance.twists),
        tuple(sorted(instance.terrain_cost.items())),
        grid_hash,
    )


def _build_adjacency(
    instance: Instance,
    *,
    fragile_undelivered: bool = False,
) -> List[List[Tuple[int, float]]]:
    """Builds the exact directed city graph used by ``delivery.api.cost``.

    When ``fragile_undelivered`` is true, entering mud/ford is forbidden and
    the fragile twist state is kept undelivered; otherwise the fragile parcel
    is treated as delivered (the static travel query convention).
    """
    key = (_instance_key(instance), bool(fragile_undelivered))
    cached = _GRAPH_CACHE.get(key)
    if cached is not None:
        return cached

    world = GridWorld(instance)
    stack = build_twist_stack(instance, world)
    extra = stack.initial_extra_state(world)
    if "fragile_delivered" in stack.extra_names:
        unpacked = stack.unpack_extra(extra)
        unpacked["fragile_delivered"] = not fragile_undelivered
        extra = stack.pack_extra(unpacked)

    adjacency: List[List[Tuple[int, float]]] = [[] for _ in range(world.n2)]
    for u in range(world.n2):
        if not world.passable.flat[u]:
            continue
        ur, uc = world.rc(u)
        for action in range(4):
            v = int(world.neighbor_table[u, action])
            if v == -1:
                continue
            vr, vc = world.rc(v)
            if fragile_undelivered and int(world.grid[vr, vc]) in _FRAGILE_TERRAINS:
                continue
            if not stack.is_action_legal(
                (ur, uc), action, (vr, vc), extra, world
            ):
                continue
            base = float(world.move_cost_table[u, action])
            step_cost = stack.compute_step_cost(
                (ur, uc), action, (vr, vc), base, extra, world
            )
            if np.isfinite(step_cost) and step_cost > 0:
                adjacency[u].append((v, float(step_cost)))

    _GRAPH_CACHE[key] = adjacency
    return adjacency


def _reverse_adjacency(
    adjacency: Sequence[Sequence[Tuple[int, float]]],
) -> List[List[Tuple[int, float]]]:
    reverse: List[List[Tuple[int, float]]] = [[] for _ in range(len(adjacency))]
    for u, edges in enumerate(adjacency):
        for v, cost in edges:
            reverse[v].append((u, cost))
    return reverse


def _reachable(
    adjacency: Sequence[Sequence[Tuple[int, float]]], source: int
) -> Set[int]:
    seen = {source}
    stack = [source]
    while stack:
        u = stack.pop()
        for v, _ in adjacency[u]:
            if v not in seen:
                seen.add(v)
                stack.append(v)
    return seen


def _strongly_connected_cells(instance: Instance) -> Tuple[Cell, ...]:
    """Returns the directed strongly-connected component containing the depot.

    Reachability is computed with two plain BFS passes (forward and reverse),
    so no external graph solver is used.
    """
    key = _instance_key(instance)
    cached = _SCC_CACHE.get(key)
    if cached is not None:
        return cached

    world = GridWorld(instance)
    depot = world.idx(*instance.start)
    adjacency = _build_adjacency(instance)
    forward = _reachable(adjacency, depot)
    backward = _reachable(_reverse_adjacency(adjacency), depot)
    component = forward & backward
    cells = tuple(sorted(world.rc(i) for i in component))
    _SCC_CACHE[key] = cells
    return cells


def fragile_safe_cells(instance: Instance) -> Set[Cell]:
    """Returns cells reachable from/to the depot without entering mud/ford.

    The returned set is the fragile-safe strongly-connected component of the
    depot: a fragile parcel can start at the depot, reach the destination, and
    a later trip can still leave that destination.  The rule is applied even
    when the ``fragile_parcel`` twist is not enabled, because PD5 makes it a
    parcel-class restriction.
    """
    key = _instance_key(instance)
    cached = _FRAGILE_CELLS_CACHE.get(key)
    if cached is not None:
        return cached
    world = GridWorld(instance)
    depot = world.idx(*instance.start)
    adjacency = _build_adjacency(instance, fragile_undelivered=True)
    component = _reachable(adjacency, depot) & _reachable(
        _reverse_adjacency(adjacency), depot
    )
    cells = {world.rc(i) for i in component}
    _FRAGILE_CELLS_CACHE[key] = cells
    return cells


def calibrate_travel_budget(
    instance: Instance,
    cost_fn: Optional[CostFn] = None,
    *,
    n_stops: int = 8,
    tours: int = 200,
    pool_size: int = 48,
    quantile: float = 0.95,
    seed: int = 0,
) -> float:
    """Calibrates the per-vehicle-wave travel budget ``B`` from the city graph.

    The budget is the rounded-up ``quantile`` of the cost of ``n_stops``-stop
    nearest-neighbour tours from the depot, sampled deterministically over the
    depot's strongly-connected component.  On the project city this gives
    ``B = 490`` (see ``docs/csp_constraints.md``).

    The calibration is intentionally independent of the generated batch: it
    measures how far a fully-loaded wave can travel on this city, not how far
    a particular resampled batch happens to travel.
    """
    cells = list(_strongly_connected_cells(instance))
    if not cells:
        return 0.0
    pool = [cell for cell in cells if cell != tuple(instance.start)]
    if not pool:
        return 0.0

    cache_key = _instance_key(instance)
    cache_result = cost_fn is None
    if cache_result:
        cached = _BUDGET_CACHE.get(cache_key)
        if cached is not None:
            return cached
        cost_fn = lambda a, b: api.cost(a, b, instance=instance)  # noqa: E731

    if len(pool) > pool_size:
        indices = np.linspace(0, len(pool) - 1, pool_size).round().astype(int)
        pool = [pool[int(i)] for i in indices]

    rng = np.random.default_rng(seed)
    tour_costs: List[float] = []
    k = min(n_stops, len(pool))
    for _ in range(max(1, tours)):
        chosen = rng.choice(len(pool), size=k, replace=False)
        remaining = [pool[int(i)] for i in chosen]
        current = tuple(instance.start)
        total = 0.0
        while remaining:
            costs = [cost_fn(current, cell) for cell in remaining]
            best = int(np.argmin(costs))
            if not np.isfinite(costs[best]):
                total = float("inf")
                break
            total += float(costs[best])
            current = remaining.pop(best)
        if np.isfinite(total):
            tour_costs.append(total)

    if not tour_costs:
        budget = 0.0
    else:
        raw = float(np.quantile(np.asarray(tour_costs, dtype=np.float64), quantile))
        budget = float(math.ceil(raw / 10.0) * 10.0)

    # Never make a single-parcel trip infeasible by construction.
    single_costs = [
        cost_fn(tuple(instance.start), cell) for cell in pool
    ]
    finite_single = [c for c in single_costs if np.isfinite(c)]
    if finite_single:
        budget = max(budget, float(math.ceil(max(finite_single) / 10.0) * 10.0))

    if cache_result:
        _BUDGET_CACHE[cache_key] = budget
    return budget


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Parcel:
    """A parcel that must be delivered inside its inclusive time window."""

    parcel_id: int
    destination: Cell
    parcel_class: str
    window_start: int
    window_end: int

    def __post_init__(self) -> None:
        if self.parcel_id < 0:
            raise ValueError("parcel_id must be non-negative")
        if self.window_start < 0 or self.window_end < self.window_start:
            raise ValueError(
                f"invalid window ({self.window_start}, {self.window_end}) "
                f"for parcel {self.parcel_id}"
            )

    @property
    def window(self) -> Tuple[int, int]:
        return (self.window_start, self.window_end)


@dataclass(frozen=True, order=True)
class Trip:
    """A trip slot ``(vehicle, slot, trip_index)`` in the wave model."""

    vehicle: int
    slot: int
    trip_index: int

    def as_tuple(self) -> TripKey:
        return (self.vehicle, self.slot, self.trip_index)

    def to_dict(self) -> Dict[str, int]:
        return {
            "vehicle": self.vehicle,
            "slot": self.slot,
            "trip_index": self.trip_index,
        }


@dataclass(frozen=True)
class Violation:
    """A single violated constraint or completeness condition."""

    rule: str
    message: str
    parcel_ids: Tuple[int, ...] = ()
    trip: Optional[Trip] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rule": self.rule,
            "message": self.message,
            "parcel_ids": list(self.parcel_ids),
            "trip": self.trip.to_dict() if self.trip is not None else None,
        }


@dataclass
class ValidationReport:
    """Result of checking an assignment against all six constraints."""

    feasible: bool
    violations: List[Violation] = field(default_factory=list)
    trip_loads: Dict[Trip, int] = field(default_factory=dict)
    trip_costs: Dict[Trip, float] = field(default_factory=dict)
    wave_costs: Dict[Tuple[int, int], float] = field(default_factory=dict)
    charging_events: Dict[int, int] = field(default_factory=dict)
    trips_used: int = 0
    waves_used: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "feasible": self.feasible,
            "violations": [v.to_dict() for v in self.violations],
            "trip_loads": {str(k.as_tuple()): v for k, v in self.trip_loads.items()},
            "trip_costs": {str(k.as_tuple()): v for k, v in self.trip_costs.items()},
            "wave_costs": {f"{v}:{s}": c for (v, s), c in self.wave_costs.items()},
            "charging_events": dict(self.charging_events),
            "trips_used": self.trips_used,
            "waves_used": self.waves_used,
        }


@dataclass
class CSPSolution:
    """Common result object returned by both CSP solvers."""

    solved: bool
    assignment: Optional[Dict[int, Trip]]
    assignments_tried: int
    backtracks: int
    constraint_checks: int
    conflicts_initial: int
    conflicts_final: int
    runtime_s: float
    method: str
    status: str
    trips_used: int = 0
    waves_used: int = 0
    candidate_evaluations: int = 0
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "solved": self.solved,
            "assignment": (
                {str(pid): trip.to_dict() for pid, trip in self.assignment.items()}
                if self.assignment is not None
                else None
            ),
            "assignments_tried": self.assignments_tried,
            "backtracks": self.backtracks,
            "constraint_checks": self.constraint_checks,
            "conflicts_initial": self.conflicts_initial,
            "conflicts_final": self.conflicts_final,
            "runtime_s": self.runtime_s,
            "method": self.method,
            "status": self.status,
            "trips_used": self.trips_used,
            "waves_used": self.waves_used,
            "candidate_evaluations": self.candidate_evaluations,
            "message": self.message,
        }


# ---------------------------------------------------------------------------
# CSP problem
# ---------------------------------------------------------------------------


class CSPProblem:
    """Wave/trip fleet-scheduling CSP with the six required constraints."""

    def __init__(
        self,
        instance: Instance,
        project: ProjectExtension,
        parcels: Sequence[Parcel],
        *,
        travel_budget: Optional[float] = None,
        cost_fn: Optional[CostFn] = None,
        max_trips_per_vehicle_slot: int = 2,
        forbidden_slots: Optional[Sequence[int]] = None,
        unavailable_vehicles: Optional[Sequence[int]] = None,
    ) -> None:
        self.instance = instance
        self.project = project
        self.parcels: List[Parcel] = list(parcels)
        self.parcel_by_id: Dict[int, Parcel] = {}
        for parcel in self.parcels:
            if parcel.parcel_id in self.parcel_by_id:
                raise ValueError(f"duplicate parcel_id {parcel.parcel_id}")
            self.parcel_by_id[parcel.parcel_id] = parcel

        self.fleet_size = int(project.fleet_size)
        self.vehicle_capacity = int(project.vehicle_capacity)
        self.vehicle_capabilities = [
            list(caps) for caps in project.vehicle_capabilities
        ]
        self.horizon_slots = int(project.horizon_slots)
        self.charging_bays = int(project.charging_bays)
        self.special_parcel_classes = list(project.special_parcel_classes)
        self.max_trips_per_vehicle_slot = int(max_trips_per_vehicle_slot)
        self.forbidden_slots = frozenset(
            int(slot) for slot in (forbidden_slots or ())
        )
        self.unavailable_vehicles = frozenset(
            int(vehicle) for vehicle in (unavailable_vehicles or ())
        )

        if self.fleet_size < 1:
            raise ValueError("fleet_size must be at least 1")
        if len(self.vehicle_capabilities) != self.fleet_size:
            raise ValueError(
                "vehicle_capabilities length must equal fleet_size "
                f"({len(self.vehicle_capabilities)} != {self.fleet_size})"
            )
        if self.vehicle_capacity < 1:
            raise ValueError("vehicle_capacity must be at least 1")
        if self.horizon_slots < 1:
            raise ValueError("horizon_slots must be at least 1")
        if self.charging_bays < 0:
            raise ValueError("charging_bays must be non-negative")
        if self.max_trips_per_vehicle_slot < 1:
            raise ValueError("max_trips_per_vehicle_slot must be at least 1")
        for slot in self.forbidden_slots:
            if not (0 <= slot < self.horizon_slots):
                raise ValueError(
                    f"forbidden slot {slot} is outside 0..{self.horizon_slots - 1}"
                )
        for vehicle in self.unavailable_vehicles:
            if not (0 <= vehicle < self.fleet_size):
                raise ValueError(
                    f"unavailable vehicle {vehicle} is outside 0..{self.fleet_size - 1}"
                )

        self.depot: Cell = tuple(instance.start)  # type: ignore[assignment]
        self._world = GridWorld(instance)
        if not self._world.passable[self.depot]:
            raise ValueError(f"depot {self.depot} is blocked")

        for parcel in self.parcels:
            r, c = parcel.destination
            if not self._world.in_bounds(r, c) or not self._world.passable[r, c]:
                raise ValueError(
                    f"parcel {parcel.parcel_id} destination {parcel.destination} "
                    "is out of bounds or blocked"
                )
            if not (0 <= parcel.window_start <= parcel.window_end < self.horizon_slots):
                raise ValueError(
                    f"parcel {parcel.parcel_id} window {parcel.window} is outside "
                    f"0..{self.horizon_slots - 1}"
                )

        self._cost_fn: CostFn = cost_fn or (
            lambda a, b: api.cost(a, b, instance=instance)
        )
        self.travel_budget = (
            float(travel_budget)
            if travel_budget is not None
            else calibrate_travel_budget(instance, cost_fn=None if cost_fn is None else cost_fn)
        )

        # Cost matrices only over cells that can actually appear in a trip.
        self._cells: List[Cell] = sorted(
            {self.depot} | {parcel.destination for parcel in self.parcels}
        )
        self._cell_index: Dict[Cell, int] = {
            cell: i for i, cell in enumerate(self._cells)
        }
        self._base_matrix = self._build_cost_matrix(self._cost_fn)

        # Fragile support is only built when a fragile parcel exists.
        self._fragile_safe_cells: Set[Cell] = set()
        self._fragile_matrix: Optional[np.ndarray] = None
        if any(p.parcel_class == "fragile" for p in self.parcels):
            self._build_fragile_support()

        self._trip_route_cache: Dict[Tuple[int, ...], Tuple[Tuple[int, ...], float]] = {}
        self._domain_cache: Dict[int, Tuple[Trip, ...]] = {}
        self.domain_set: Dict[int, FrozenSet[Trip]] = {}
        for parcel in self.parcels:
            domain = self._compute_domain(parcel)
            self._domain_cache[parcel.parcel_id] = domain
            self.domain_set[parcel.parcel_id] = frozenset(domain)

    # -- construction helpers ------------------------------------------------

    def _build_cost_matrix(self, cost_fn: CostFn) -> np.ndarray:
        m = len(self._cells)
        matrix = np.full((m, m), np.inf, dtype=np.float64)
        for j, target in enumerate(self._cells):
            for i, source in enumerate(self._cells):
                try:
                    value = float(cost_fn(source, target))
                except Exception:
                    value = float("inf")
                matrix[i, j] = value if np.isfinite(value) else np.inf
        return matrix

    def _build_fragile_support(self) -> None:
        adjacency = _build_adjacency(self.instance, fragile_undelivered=True)
        depot_idx = self._world.idx(*self.depot)
        forward = _reachable(adjacency, depot_idx)
        backward = _reachable(_reverse_adjacency(adjacency), depot_idx)
        safe_indices = forward & backward
        self._fragile_safe_cells = {
            self._world.rc(i) for i in safe_indices
        }

        m = len(self._cells)
        matrix = np.full((m, m), np.inf, dtype=np.float64)
        for i, source in enumerate(self._cells):
            source_idx = self._world.idx(*source)
            if source_idx not in safe_indices:
                continue
            distances = _dijkstra(adjacency, source_idx)
            for j, target in enumerate(self._cells):
                target_idx = self._world.idx(*target)
                value = distances.get(target_idx, float("inf"))
                matrix[i, j] = value
        self._fragile_matrix = matrix

    def _compute_domain(self, parcel: Parcel) -> Tuple[Trip, ...]:
        if parcel.parcel_class == "fragile" and parcel.destination not in self._fragile_safe_cells:
            return ()
        _, single_cost = self.trip_route((parcel,))
        if not np.isfinite(single_cost) or single_cost > self.travel_budget + _EPS:
            return ()

        trips: List[Trip] = []
        for slot in range(parcel.window_start, parcel.window_end + 1):
            if slot in self.forbidden_slots:
                continue
            for vehicle in range(self.fleet_size):
                if vehicle in self.unavailable_vehicles:
                    continue
                if parcel.parcel_class not in self.vehicle_capabilities[vehicle]:
                    continue
                for trip_index in range(self.max_trips_per_vehicle_slot):
                    trips.append(Trip(vehicle, slot, trip_index))
        return tuple(trips)

    # -- travel costs --------------------------------------------------------

    def trip_route(self, parcels: Sequence[Parcel]) -> Tuple[Tuple[int, ...], float]:
        """Returns the optimal depot-to-last-stop order and cost for a trip.

        For up to six parcels every permutation is checked (capacity is four in
        the project instance); larger sets fall back to deterministic
        nearest-neighbour ordering.  Fragile trips use the fragile-safe matrix.
        """
        if not parcels:
            return ((), 0.0)
        ids = tuple(sorted(parcel.parcel_id for parcel in parcels))
        cached = self._trip_route_cache.get(ids)
        if cached is not None:
            return cached

        use_fragile = any(parcel.parcel_class == "fragile" for parcel in parcels)
        matrix = self._fragile_matrix if use_fragile else self._base_matrix
        if matrix is None:
            matrix = self._base_matrix

        depot_idx = self._cell_index[self.depot]
        by_id = {parcel.parcel_id: parcel for parcel in parcels}
        best_order: Tuple[int, ...] = ids
        best_cost = float("inf")

        if len(ids) <= 6:
            for permutation in itertools.permutations(ids):
                total = 0.0
                current = depot_idx
                for parcel_id in permutation:
                    dest = self._cell_index[by_id[parcel_id].destination]
                    total += float(matrix[current, dest])
                    current = dest
                if total < best_cost - _EPS or (
                    abs(total - best_cost) <= _EPS and permutation < best_order
                ):
                    best_cost = total
                    best_order = permutation
        else:
            remaining = list(ids)
            order: List[int] = []
            current = depot_idx
            total = 0.0
            while remaining:
                scored = []
                for parcel_id in remaining:
                    dest = self._cell_index[by_id[parcel_id].destination]
                    scored.append((float(matrix[current, dest]), parcel_id, dest))
                cost, parcel_id, dest = min(scored)
                if not np.isfinite(cost):
                    total = float("inf")
                    break
                order.append(parcel_id)
                remaining.remove(parcel_id)
                current = dest
                total += cost
            best_cost = total
            best_order = tuple(order) if np.isfinite(total) else ids

        if not np.isfinite(best_cost):
            best_cost = float("inf")
        self._trip_route_cache[ids] = (best_order, float(best_cost))
        return self._trip_route_cache[ids]

    def trip_cost(self, parcels: Sequence[Parcel]) -> float:
        return self.trip_route(parcels)[1]

    @property
    def slot_travel_budget(self) -> float:
        """Alias for the per-vehicle-wave budget used by the task contract."""
        return self.travel_budget

    def domain(self, parcel_or_id: Union[Parcel, int]) -> Tuple[Trip, ...]:
        pid = parcel_or_id.parcel_id if isinstance(parcel_or_id, Parcel) else int(parcel_or_id)
        return self._domain_cache[pid]

    # -- validation ----------------------------------------------------------

    @staticmethod
    def _coerce_trip(value: Union[Trip, TripKey]) -> Trip:
        if isinstance(value, Trip):
            return value
        return Trip(int(value[0]), int(value[1]), int(value[2]))

    def validate_schedule(
        self,
        assignment: Mapping[int, Union[Trip, TripKey]],
        *,
        require_all: bool = True,
    ) -> ValidationReport:
        """Checks an assignment against constraints (a)-(f) and completeness."""
        violations: List[Violation] = []
        trip_parcels: Dict[Trip, List[Parcel]] = defaultdict(list)
        assignment_trips: Dict[int, Trip] = {}

        for pid in sorted(self.parcel_by_id):
            if pid not in assignment:
                if require_all:
                    violations.append(
                        Violation("completeness", f"parcel {pid} is unassigned", (pid,))
                    )
                continue
            parcel = self.parcel_by_id[pid]
            trip = self._coerce_trip(assignment[pid])
            assignment_trips[pid] = trip
            trip_parcels[trip].append(parcel)

            if not (0 <= trip.vehicle < self.fleet_size):
                violations.append(
                    Violation("b", f"trip vehicle {trip.vehicle} is out of range", (pid,), trip)
                )
            elif not (0 <= trip.slot < self.horizon_slots):
                violations.append(
                    Violation("a", f"trip slot {trip.slot} is out of range", (pid,), trip)
                )
            elif not (0 <= trip.trip_index < self.max_trips_per_vehicle_slot):
                violations.append(
                    Violation(
                        "c",
                        f"trip index {trip.trip_index} exceeds "
                        f"max_trips_per_vehicle_slot={self.max_trips_per_vehicle_slot}",
                        (pid,),
                        trip,
                    )
                )

            # (a) time window
            if not (parcel.window_start <= trip.slot <= parcel.window_end):
                violations.append(
                    Violation(
                        "a",
                        f"parcel {pid} window {parcel.window} excludes slot {trip.slot}",
                        (pid,),
                        trip,
                    )
                )

            # (a) depot-outage / forbidden slot
            if trip.slot in self.forbidden_slots:
                violations.append(
                    Violation(
                        "a",
                        f"trip slot {trip.slot} is unavailable (depot outage)",
                        (pid,),
                        trip,
                    )
                )

            # (b) fleet availability / special-class capability
            if trip.vehicle in self.unavailable_vehicles:
                violations.append(
                    Violation(
                        "b",
                        f"vehicle {trip.vehicle} is unavailable (breakdown)",
                        (pid,),
                        trip,
                    )
                )
            if 0 <= trip.vehicle < self.fleet_size and parcel.parcel_class not in self.vehicle_capabilities[trip.vehicle]:
                violations.append(
                    Violation(
                        "b",
                        f"vehicle {trip.vehicle} cannot carry class "
                        f"{parcel.parcel_class!r}",
                        (pid,),
                        trip,
                    )
                )

            # (f) fragile destination reachability
            if (
                parcel.parcel_class == "fragile"
                and parcel.destination not in self._fragile_safe_cells
            ):
                violations.append(
                    Violation(
                        "f",
                        f"fragile parcel {pid} destination {parcel.destination} "
                        "is not reachable without entering mud/ford",
                        (pid,),
                        trip,
                    )
                )

        unknown = set(assignment) - set(self.parcel_by_id)
        for pid in sorted(unknown):
            violations.append(
                Violation("completeness", f"assignment contains unknown parcel {pid}", (pid,))
            )

        trip_loads: Dict[Trip, int] = {}
        trip_costs: Dict[Trip, float] = {}
        for trip, parcel_list in sorted(trip_parcels.items(), key=lambda kv: kv[0]):
            trip_loads[trip] = len(parcel_list)
            # (c) capacity
            if len(parcel_list) > self.vehicle_capacity:
                violations.append(
                    Violation(
                        "c",
                        f"trip {trip.as_tuple()} carries {len(parcel_list)} parcels "
                        f"> capacity {self.vehicle_capacity}",
                        tuple(p.parcel_id for p in parcel_list),
                        trip,
                    )
                )
            _, cost = self.trip_route(parcel_list)
            trip_costs[trip] = cost
            # (d) reachability / per-trip budget
            if not np.isfinite(cost):
                violations.append(
                    Violation(
                        "d",
                        f"trip {trip.as_tuple()} has no legal directed route",
                        tuple(p.parcel_id for p in parcel_list),
                        trip,
                    )
                )
            elif cost > self.travel_budget + _EPS:
                violations.append(
                    Violation(
                        "d",
                        f"trip {trip.as_tuple()} cost {cost:.2f} exceeds "
                        f"travel budget {self.travel_budget:.2f}",
                        tuple(p.parcel_id for p in parcel_list),
                        trip,
                    )
                )

        # (d) combined per-vehicle-wave budget
        wave_costs: Dict[Tuple[int, int], float] = defaultdict(float)
        for trip, cost in trip_costs.items():
            wave_costs[(trip.vehicle, trip.slot)] += cost
        for (vehicle, slot), cost in sorted(wave_costs.items()):
            if cost > self.travel_budget + _EPS:
                violations.append(
                    Violation(
                        "d",
                        f"vehicle {vehicle} wave {slot} cost {cost:.2f} exceeds "
                        f"travel budget {self.travel_budget:.2f}",
                        (),
                        Trip(vehicle, slot, 0),
                    )
                )

        # (e) charging bays: at most `charging_bays` two-trip vehicle-waves
        per_slot: Dict[int, Dict[int, int]] = defaultdict(lambda: defaultdict(int))
        for trip in trip_parcels:
            per_slot[trip.slot][trip.vehicle] += 1
        charging_events: Dict[int, int] = {}
        for slot in sorted(per_slot):
            multi = sum(1 for count in per_slot[slot].values() if count >= 2)
            charging_events[slot] = multi
            if multi > self.charging_bays:
                violations.append(
                    Violation(
                        "e",
                        f"slot {slot} has {multi} two-trip vehicles charging "
                        f"> charging_bays {self.charging_bays}",
                        (),
                    )
                )

        waves_used = len({(t.vehicle, t.slot) for t in trip_parcels})
        return ValidationReport(
            feasible=not violations,
            violations=violations,
            trip_loads=trip_loads,
            trip_costs=trip_costs,
            wave_costs=dict(wave_costs),
            charging_events=charging_events,
            trips_used=len(trip_parcels),
            waves_used=waves_used,
        )

    def is_feasible(self, assignment: Mapping[int, Union[Trip, TripKey]]) -> bool:
        return self.validate_schedule(assignment).feasible


def _dijkstra(
    adjacency: Sequence[Sequence[Tuple[int, float]]], source: int
) -> Dict[int, float]:
    """Plain Dijkstra used for the fragile-safe cost matrix."""
    distances: Dict[int, float] = {source: 0.0}
    heap: List[Tuple[float, int]] = [(0.0, source)]
    while heap:
        current, u = heapq.heappop(heap)
        if current > distances.get(u, float("inf")) + _EPS:
            continue
        for v, cost in adjacency[u]:
            candidate = current + cost
            if candidate < distances.get(v, float("inf")) - _EPS:
                distances[v] = candidate
                heapq.heappush(heap, (candidate, v))
    return distances


# ---------------------------------------------------------------------------
# Incremental schedule state
# ---------------------------------------------------------------------------


class ScheduleState:
    """Mutable incremental state shared by the generator and both solvers.

    ``assign`` enforces the six constraints and is used by the generator and
    backtracking.  ``force_assign`` / ``force_move`` skip the checks and are
    used by min-conflicts, whose conflict function repairs violations.
    """

    def __init__(self, problem: CSPProblem) -> None:
        self.problem = problem
        self.assignment: Dict[int, Trip] = {}
        self.trip_parcels: Dict[Trip, Set[int]] = defaultdict(set)
        self.trip_costs: Dict[Trip, float] = defaultdict(float)
        self.wave_costs: Dict[Tuple[int, int], float] = defaultdict(float)
        self.vehicle_slot_trips: Dict[Tuple[int, int], Set[Trip]] = defaultdict(set)
        self.multi_counts: Dict[int, int] = defaultdict(int)

    # -- internals -----------------------------------------------------------

    def _plist(self, trip: Trip) -> List[Parcel]:
        return [self.problem.parcel_by_id[pid] for pid in self.trip_parcels[trip]]

    def _recompute_trip(self, trip: Trip) -> float:
        old = self.trip_costs.get(trip, 0.0)
        if self.trip_parcels[trip]:
            _, new = self.problem.trip_route(self._plist(trip))
        else:
            new = 0.0
        self.trip_costs[trip] = new
        self.wave_costs[(trip.vehicle, trip.slot)] += new - old
        return new

    def _add_to_trip(self, pid: int, trip: Trip) -> None:
        wave = (trip.vehicle, trip.slot)
        was_present = bool(self.trip_parcels[trip])
        self.assignment[pid] = trip
        self.trip_parcels[trip].add(pid)
        if not was_present:
            existing = self.vehicle_slot_trips[wave]
            if len(existing) == 1:
                self.multi_counts[trip.slot] += 1
            existing.add(trip)
        self._recompute_trip(trip)

    def _remove_from_trip(self, pid: int) -> Trip:
        trip = self.assignment.pop(pid)
        wave = (trip.vehicle, trip.slot)
        self.trip_parcels[trip].discard(pid)
        self._recompute_trip(trip)
        if not self.trip_parcels[trip]:
            existing = self.vehicle_slot_trips[wave]
            existing.discard(trip)
            if len(existing) == 1:
                self.multi_counts[trip.slot] -= 1
            if self.multi_counts[trip.slot] < 0:
                self.multi_counts[trip.slot] = 0
        return trip

    # -- checked assignment (generator + backtracking) -----------------------

    def can_assign(self, pid: int, trip: Trip) -> Tuple[bool, str]:
        if pid in self.assignment:
            return False, "parcel already assigned"
        if pid not in self.problem.parcel_by_id:
            return False, "unknown parcel"
        if trip not in self.problem.domain_set[pid]:
            return False, "trip outside parcel domain"

        load = len(self.trip_parcels[trip])
        if load >= self.problem.vehicle_capacity:
            return False, "trip is full"

        existing = self._plist(trip)
        parcel = self.problem.parcel_by_id[pid]
        _, new_cost = self.problem.trip_route(existing + [parcel])
        if not np.isfinite(new_cost):
            return False, "trip has no legal directed route"

        wave = (trip.vehicle, trip.slot)
        old_cost = self.trip_costs.get(trip, 0.0)
        wave_after = self.wave_costs[wave] - old_cost + new_cost
        if wave_after > self.problem.travel_budget + _EPS:
            return False, "vehicle-wave travel budget exceeded"

        would_multi = not existing and len(self.vehicle_slot_trips[wave]) == 1
        if would_multi and self.multi_counts[trip.slot] >= self.problem.charging_bays:
            return False, "charging bays exhausted for this slot"
        return True, ""

    def assign(self, pid: int, trip: Trip) -> bool:
        ok, _ = self.can_assign(pid, trip)
        if not ok:
            return False
        self._add_to_trip(pid, trip)
        return True

    def undo(self, pid: int) -> None:
        if pid in self.assignment:
            self._remove_from_trip(pid)

    # -- unchecked assignment (min-conflicts) --------------------------------

    def force_assign(self, pid: int, trip: Trip) -> None:
        if pid in self.assignment:
            self._remove_from_trip(pid)
        self._add_to_trip(pid, trip)

    def force_move(self, pid: int, trip: Trip) -> None:
        self.force_assign(pid, trip)

    # -- conflict measures ---------------------------------------------------

    def capacity_violation(self) -> float:
        return float(
            sum(
                max(0, len(parcels) - self.problem.vehicle_capacity)
                for parcels in self.trip_parcels.values()
            )
        )

    def budget_violation(self) -> float:
        budget = max(self.problem.travel_budget, 1.0)
        return float(
            sum(
                max(0.0, cost - self.problem.travel_budget) / budget
                for cost in self.wave_costs.values()
            )
        )

    def charging_violation(self) -> float:
        return float(
            sum(
                max(0, count - self.problem.charging_bays)
                for count in self.multi_counts.values()
            )
        )

    def total_conflicts(self) -> float:
        return (
            self.capacity_violation()
            + self.budget_violation()
            + self.charging_violation()
        )

    def violated_constraint_count(self) -> int:
        capacity = sum(
            1
            for parcels in self.trip_parcels.values()
            if len(parcels) > self.problem.vehicle_capacity
        )
        budget = sum(
            1
            for cost in self.wave_costs.values()
            if cost > self.problem.travel_budget + _EPS
        )
        charging = sum(
            1
            for count in self.multi_counts.values()
            if count > self.problem.charging_bays
        )
        return int(capacity + budget + charging)

    def conflicted_parcels(self) -> Set[int]:
        conflicted: Set[int] = set()
        for trip, parcels in self.trip_parcels.items():
            if len(parcels) > self.problem.vehicle_capacity:
                conflicted.update(parcels)
            if self.wave_costs[(trip.vehicle, trip.slot)] > self.problem.travel_budget + _EPS:
                conflicted.update(parcels)
        for slot, count in self.multi_counts.items():
            if count > self.problem.charging_bays:
                for trip, parcels in self.trip_parcels.items():
                    if trip.slot == slot:
                        conflicted.update(parcels)
        return conflicted

    def local_conflict_delta(self, pid: int, new_trip: Trip) -> float:
        """Returns the change in total conflicts from moving ``pid`` to ``new_trip``."""
        old_trip = self.assignment[pid]
        if old_trip == new_trip:
            return 0.0
        old_slot = old_trip.slot
        new_slot = new_trip.slot
        old_wave = (old_trip.vehicle, old_slot)
        new_wave = (new_trip.vehicle, new_slot)

        def penalty(trip: Trip) -> float:
            cap = max(0, len(self.trip_parcels[trip]) - self.problem.vehicle_capacity)
            return float(cap)

        def wave_penalty(wave: Tuple[int, int]) -> float:
            return max(0.0, self.wave_costs[wave] - self.problem.travel_budget) / max(
                self.problem.travel_budget, 1.0
            )

        def slot_penalty(slot: int) -> float:
            return float(max(0, self.multi_counts[slot] - self.problem.charging_bays))

        before = (
            penalty(old_trip)
            + penalty(new_trip)
            + wave_penalty(old_wave)
            + wave_penalty(new_wave)
            + slot_penalty(old_slot)
            + slot_penalty(new_slot)
        )
        self.force_move(pid, new_trip)
        after = (
            penalty(old_trip)
            + penalty(new_trip)
            + wave_penalty(old_wave)
            + wave_penalty(new_wave)
            + slot_penalty(old_slot)
            + slot_penalty(new_slot)
        )
        self.force_move(pid, old_trip)
        return float(after - before)
