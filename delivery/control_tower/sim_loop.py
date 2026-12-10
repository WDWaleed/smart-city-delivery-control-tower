"""Integrated daily Control Tower simulation loop (P4.1).

One simulated day executes the complete Task 4 pipeline:

1. generate the certified daily parcel batch and schedule it across the fleet
   (``C1``/``C2`` use Backtracking+MRV+FC with a Min-Conflicts fallback;
   ``C0`` uses a deliberately naive packer with no CSP solver);
2. route every trip with the OEL planner (``delivery.api.plan``), using the
   risk-aware cost map for ``C2`` and base costs for ``C0``/``C1``;
3. execute each trip step by step with the simulator slip probability and
   active rival interaction (``chaser``/``blocker``/``interceptor``);
4. apply every disruption trigger at its slot, update the working city,
   fleet availability, and slot constraints, then reschedule all remaining
   undelivered parcels;
5. report on-time delivery rate, total route cost, rival interceptions,
   replans, and disruptions handled.

All randomness is drawn from explicit ``numpy.random.Generator`` streams so a
day is reproducible from its integer seed.  The slip and rival streams are
independent, which keeps paired ``C0``/``C1``/``C2`` days comparable even when
their routes differ.
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple, Union

import numpy as np

from delivery import api
from delivery.control_tower.disruptions import (
    DisruptionEvent,
    DisruptionState,
    apply_disruption,
    parse_disruptions,
)
from delivery.csp.backtracking import solve_backtracking
from delivery.csp.generator import FEASIBLE, generate_batch
from delivery.csp.min_conflicts import solve_min_conflicts
from delivery.csp.model import CSPProblem, Parcel, ScheduleState, Trip
from delivery.instance import (
    Instance,
    ProjectExtension,
    get_canonical_project_instance,
)
from delivery.twists.base import TwistStack
from delivery.twists.registry import build_twist_stack
from delivery.world.grid import GridWorld

Cell = Tuple[int, int]

# Cardinal actions match the OEL convention: N, E, S, W, WAIT.
NORTH, EAST, SOUTH, WEST, WAIT = 0, 1, 2, 3, 4
ACTION_DELTAS: Dict[int, Cell] = {
    NORTH: (-1, 0),
    EAST: (0, 1),
    SOUTH: (1, 0),
    WEST: (0, -1),
    WAIT: (0, 0),
}
PERPENDICULAR_CANDIDATES: Dict[int, Tuple[int, int]] = {
    NORTH: (EAST, WEST),
    SOUTH: (EAST, WEST),
    EAST: (NORTH, SOUTH),
    WEST: (NORTH, SOUTH),
}
RIVAL_KINDS = ("chaser", "blocker", "interceptor")


@dataclass(frozen=True)
class DayConfig:
    """One Control Tower configuration."""

    name: str
    use_csp: bool
    use_risk: bool
    description: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "use_csp": self.use_csp,
            "use_risk": self.use_risk,
            "description": self.description,
        }


CONFIGURATIONS: Dict[str, DayConfig] = {
    "C0": DayConfig(
        name="C0",
        use_csp=False,
        use_risk=False,
        description="OEL planner only (naive parcel packing, base costs)",
    ),
    "C1": DayConfig(
        name="C1",
        use_csp=True,
        use_risk=False,
        description="OEL planner + CSP scheduling (base costs)",
    ),
    "C2": DayConfig(
        name="C2",
        use_csp=True,
        use_risk=True,
        description="OEL planner + CSP scheduling + risk-aware costs",
    ),
}


@dataclass
class DayResult:
    """Metrics and audit trail for one simulated day."""

    config: str
    day_seed: int
    instance_id: str
    total_parcels: int
    delivered_parcels: int
    on_time_delivered: int
    on_time_rate: float
    delivered_rate: float
    total_route_cost: float
    rival_interceptions: int
    replans: int
    disruptions_handled: int
    schedule_method: str
    trips_executed: int
    steps_executed: int
    missed_parcels: List[int]
    disruption_records: List[Dict[str, Any]]
    parcel_records: List[Dict[str, Any]]
    runtime_s: float
    risk_used: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "config": self.config,
            "day_seed": self.day_seed,
            "instance_id": self.instance_id,
            "total_parcels": self.total_parcels,
            "delivered_parcels": self.delivered_parcels,
            "on_time_delivered": self.on_time_delivered,
            "on_time_rate": self.on_time_rate,
            "delivered_rate": self.delivered_rate,
            "total_route_cost": self.total_route_cost,
            "rival_interceptions": self.rival_interceptions,
            "replans": self.replans,
            "disruptions_handled": self.disruptions_handled,
            "schedule_method": self.schedule_method,
            "trips_executed": self.trips_executed,
            "steps_executed": self.steps_executed,
            "missed_parcels": list(self.missed_parcels),
            "disruption_records": [dict(record) for record in self.disruption_records],
            "parcel_records": [dict(record) for record in self.parcel_records],
            "runtime_s": self.runtime_s,
            "risk_used": self.risk_used,
        }

    def summary(self) -> Dict[str, Any]:
        return {
            "config": self.config,
            "day_seed": self.day_seed,
            "total_parcels": self.total_parcels,
            "on_time_rate": self.on_time_rate,
            "delivered_rate": self.delivered_rate,
            "total_route_cost": self.total_route_cost,
            "rival_interceptions": self.rival_interceptions,
            "replans": self.replans,
            "disruptions_handled": self.disruptions_handled,
            "schedule_method": self.schedule_method,
        }


def default_risk_cost_map(instance: Instance) -> np.ndarray:
    """Deterministic stand-in risk map for tests and quick smoke runs.

    Production experiments pass the exact P3 risk overlay instead.  The
    stand-in scales a fixed road corridor by 1.5, which is enough to exercise
    the ``C2`` risk-aware routing path without importing the Bayesian network.
    """
    base = GridWorld(instance).cost_map.copy()
    road = instance.grid == 0
    risk = base.copy()
    corridor = np.zeros_like(road)
    corridor[14:19, 10:15] = True
    risk[road & corridor] = base[road & corridor] * 1.5
    risk[~road] = base[~road]
    return risk


# ---------------------------------------------------------------------------
# Scheduling helpers
# ---------------------------------------------------------------------------


def _solve_csp(
    problem: CSPProblem,
    *,
    seed: int,
    csp_time_limit_s: float,
    min_conflicts_time_limit_s: float,
) -> Tuple[Optional[Dict[int, Trip]], str]:
    """Runs Backtracking+MRV+FC, then Min-Conflicts, and validates the result."""
    bt = solve_backtracking(problem, time_limit_s=csp_time_limit_s)
    if bt.solved and bt.assignment is not None:
        if problem.validate_schedule(bt.assignment).feasible:
            return dict(bt.assignment), "backtracking_mrv_fc"

    mc = solve_min_conflicts(
        problem,
        seed=int(seed),
        time_limit_s=min_conflicts_time_limit_s,
    )
    if mc.solved and mc.assignment is not None:
        if problem.validate_schedule(mc.assignment).feasible:
            return dict(mc.assignment), "min_conflicts"
    return None, "unsolved"


def _greedy_assignment(
    problem: CSPProblem,
    *,
    order: str = "edf",
) -> Tuple[Dict[int, Trip], str]:
    """Checked greedy fallback that honours all six CSP constraints."""
    if order == "id":
        parcels = sorted(problem.parcels, key=lambda parcel: parcel.parcel_id)
    else:
        parcels = sorted(
            problem.parcels,
            key=lambda parcel: (
                parcel.window_end,
                parcel.window_start,
                parcel.parcel_id,
            ),
        )
    state = ScheduleState(problem)
    for parcel in parcels:
        candidates = [
            trip
            for trip in problem.domain(parcel)
            if state.can_assign(parcel.parcel_id, trip)[0]
        ]
        if not candidates:
            continue
        chosen = min(candidates, key=lambda trip: (trip.slot, trip.vehicle, trip.trip_index))
        state.assign(parcel.parcel_id, chosen)
    return dict(state.assignment), "greedy_checked"


def _naive_pack(problem: CSPProblem) -> Tuple[Dict[int, Trip], str]:
    """C0 baseline: pack parcels in ID order with no CSP solver or budget check.

    Time windows, class capability, capacity, depot outages, and vehicle
    availability are still respected, but the per-vehicle-wave travel budget
    and charging-bay coupling are ignored.  This isolates the contribution of
    the CSP scheduler in the ``C0`` vs ``C1`` comparison.
    """
    loads: Dict[Trip, int] = defaultdict(int)
    assignment: Dict[int, Trip] = {}
    for parcel in sorted(problem.parcels, key=lambda item: item.parcel_id):
        placed = False
        for slot in range(parcel.window_start, parcel.window_end + 1):
            if slot in problem.forbidden_slots:
                continue
            for vehicle in range(problem.fleet_size):
                if vehicle in problem.unavailable_vehicles:
                    continue
                if parcel.parcel_class not in problem.vehicle_capabilities[vehicle]:
                    continue
                trip = Trip(vehicle, slot, 0)
                if loads[trip] >= problem.vehicle_capacity:
                    continue
                loads[trip] += 1
                assignment[parcel.parcel_id] = trip
                placed = True
                break
            if placed:
                break
    return assignment, "naive_pack"


def _make_cost_fn(
    instance: Instance,
    risk_cost_map: Optional[np.ndarray],
):
    if risk_cost_map is None:
        return lambda a, b: api.cost(a, b, instance=instance)

    def _cost(a: Cell, b: Cell) -> float:
        return api.cost(a, b, instance=instance, cost_map=risk_cost_map)

    return _cost


# ---------------------------------------------------------------------------
# Execution engine
# ---------------------------------------------------------------------------


class _DayExecutor:
    """Step-by-step multi-vehicle executor with slip and rival dynamics."""

    def __init__(
        self,
        instance: Instance,
        working_instance: Instance,
        risk_cost_map: Optional[np.ndarray],
        *,
        slip_p: float,
        slip_rng: np.random.Generator,
        rival_rng: np.random.Generator,
        rivals: Sequence[Mapping[str, Any]],
        vehicle_positions: Mapping[int, Cell],
    ) -> None:
        self.instance = instance
        self.working_instance = working_instance
        self.risk_cost_map = risk_cost_map
        self.slip_p = float(slip_p)
        self.slip_rng = slip_rng
        self.rival_rng = rival_rng
        self.rivals: List[Dict[str, Any]] = [
            {
                "kind": str(rival.get("kind", "chaser")),
                "pos": tuple(int(v) for v in rival["pos"]),
                "spawned_slot": int(rival.get("spawned_slot", 0)),
                "source": str(rival.get("source", "initial")),
            }
            for rival in rivals
        ]
        self.vehicle_positions: Dict[int, Cell] = {
            int(vehicle): tuple(int(v) for v in pos)
            for vehicle, pos in vehicle_positions.items()
        }
        self.unavailable: Set[int] = set()
        self.rival_clock: int = 0
        self.world = GridWorld(self.working_instance)
        self.twists = build_twist_stack(self.working_instance, self.world)
        self.extra_state = self.twists.initial_extra_state(self.world)

    def rebuild_world(self) -> None:
        """Rebuilds the traversal tables after a road closure.

        The one-way ``allowed`` mask only depends on the original passability
        and the instance seed, so it is reused; blocked cells are enforced by
        the rebuilt ``GridWorld`` passability tables.  This avoids re-running
        the expensive one-way reachability certification on every closure.
        """
        self.world = GridWorld(self.working_instance)
        # A closure changes the passability tables, which changes the
        # deterministic one-way edge selection; rebuild the stack so the
        # executor and the OEL planner agree on every legal transition.
        self.twists = build_twist_stack(self.working_instance, self.world)
        self.extra_state = self.twists.initial_extra_state(self.world)

    # -- planning ------------------------------------------------------------

    def plan(self, start: Cell, goals: Sequence[Cell]):
        unique = sorted({tuple(goal) for goal in goals if tuple(goal) != tuple(start)})
        if not unique:
            return None
        try:
            result = api.plan(
                start,
                unique,
                instance=self.working_instance,
                cost_map=self.risk_cost_map,
            )
        except (ValueError, RuntimeError):
            return None
        if not result.success or result.plan is None:
            return None
        return result

    # -- movement ------------------------------------------------------------

    def _step_vehicle(
        self,
        pos: Cell,
        action: int,
    ) -> Tuple[Cell, float, bool, bool]:
        """Returns ``(new_pos, step_cost, slipped, illegal)``."""
        dr, dc = ACTION_DELTAS[int(action)]
        target = (pos[0] + dr, pos[1] + dc)
        u = self.world.idx(*pos)
        legal = (
            self.world.in_bounds(*target)
            and bool(self.world.passable[target])
            and self.twists.is_action_legal(
                pos, int(action), target, self.extra_state, self.world
            )
        )
        if not legal:
            self.extra_state = self.twists.update_extra_state(
                self.extra_state, WAIT, pos, pos, self.world
            )
            return pos, 3.0, False, True

        if self.slip_p > 0.0 and self.slip_rng.random() < self.slip_p:
            eligible: List[Tuple[int, Cell]] = []
            for candidate in PERPENDICULAR_CANDIDATES[int(action)]:
                cdr, cdc = ACTION_DELTAS[candidate]
                candidate_pos = (pos[0] + cdr, pos[1] + cdc)
                if (
                    self.world.in_bounds(*candidate_pos)
                    and bool(self.world.passable[candidate_pos])
                    and self.twists.is_action_legal(
                        pos,
                        candidate,
                        candidate_pos,
                        self.extra_state,
                        self.world,
                    )
                ):
                    eligible.append((candidate, candidate_pos))
            if eligible:
                chosen_action, chosen_pos = eligible[
                    int(self.slip_rng.integers(0, len(eligible)))
                ]
                base = float(self.world.move_cost_table[u, chosen_action])
                step_cost = self.twists.compute_step_cost(
                    pos,
                    chosen_action,
                    chosen_pos,
                    base,
                    self.extra_state,
                    self.world,
                )
                self.extra_state = self.twists.update_extra_state(
                    self.extra_state, chosen_action, pos, chosen_pos, self.world
                )
                return chosen_pos, float(step_cost), True, False
            self.extra_state = self.twists.update_extra_state(
                self.extra_state, WAIT, pos, pos, self.world
            )
            return pos, 3.0, True, False

        base = float(self.world.move_cost_table[u, int(action)])
        step_cost = self.twists.compute_step_cost(
            pos, int(action), target, base, self.extra_state, self.world
        )
        self.extra_state = self.twists.update_extra_state(
            self.extra_state, int(action), pos, target, self.world
        )
        return target, float(step_cost), False, False

    # -- rivals --------------------------------------------------------------

    def add_rivals(self, rivals: Iterable[Mapping[str, Any]]) -> None:
        for rival in rivals:
            self.rivals.append(
                {
                    "kind": str(rival.get("kind", "chaser")),
                    "pos": tuple(int(v) for v in rival["pos"]),
                    "spawned_slot": int(rival.get("spawned_slot", 0)),
                    "source": str(rival.get("source", "rival_swarm")),
                }
            )

    def _rival_target(
        self,
        rival: Mapping[str, Any],
        vehicle_pos: Cell,
        next_goal: Optional[Cell],
        lookahead: Cell,
    ) -> Cell:
        kind = rival.get("kind", "chaser")
        if kind == "blocker" and next_goal is not None:
            return tuple(next_goal)
        if kind == "interceptor":
            return tuple(lookahead)
        return tuple(vehicle_pos)

    def _move_rival(self, rival: Dict[str, Any], target: Cell) -> Cell:
        pos = tuple(rival["pos"])
        if pos == tuple(target):
            return pos
        depot = tuple(self.instance.start)
        candidates: List[Tuple[int, Cell]] = []
        for action, (dr, dc) in ACTION_DELTAS.items():
            if action == WAIT:
                continue
            nr, nc = pos[0] + dr, pos[1] + dc
            if (
                self.world.in_bounds(nr, nc)
                and bool(self.world.passable[nr, nc])
                # The depot is a safe base: rivals cannot camp on the vehicles.
                and (nr, nc) != depot
            ):
                candidates.append((action, (nr, nc)))
        if not candidates:
            return pos
        chosen = min(
            candidates,
            key=lambda item: (
                abs(item[1][0] - target[0]) + abs(item[1][1] - target[1]),
                item[0],
            ),
        )[1]
        rival["pos"] = chosen
        return chosen

    def _rivals_step(
        self,
        vehicle_pos: Cell,
        next_goal: Optional[Cell],
        lookahead: Cell,
    ) -> bool:
        # Rivals move at half the fleet's step rate; this keeps them active and
        # dangerous without turning every long route into a guaranteed capture.
        self.rival_clock += 1
        if self.rival_clock % 2 != 0:
            return any(tuple(rival["pos"]) == tuple(vehicle_pos) for rival in self.rivals)
        for rival in self.rivals:
            self._move_rival(
                rival,
                self._rival_target(rival, vehicle_pos, next_goal, lookahead),
            )
            if tuple(rival["pos"]) == tuple(vehicle_pos):
                return True
        return False

    def _lookahead_pos(self, pos: Cell, actions: Sequence[int]) -> Cell:
        current = tuple(pos)
        for action in actions:
            dr, dc = ACTION_DELTAS[int(action)]
            candidate = (current[0] + dr, current[1] + dc)
            if (
                self.world.in_bounds(*candidate)
                and bool(self.world.passable[candidate])
            ):
                current = candidate
        return current

    # -- trip execution ------------------------------------------------------

    def execute_trip(
        self,
        vehicle: int,
        trip: Trip,
        parcel_list: Sequence[Parcel],
    ) -> Dict[str, Any]:
        """Executes one trip and returns delivered/lost parcels and costs."""
        remaining = list(parcel_list)
        depot = tuple(self.instance.start)
        pos = self.vehicle_positions.get(vehicle, depot)
        delivered: Dict[int, Dict[str, Any]] = {}
        cost = 0.0
        steps = 0
        replans = 0
        intercepted = False

        def deliver_here() -> None:
            nonlocal remaining
            if not remaining:
                return
            here = [parcel for parcel in remaining if tuple(parcel.destination) == pos]
            for parcel in here:
                delivered[parcel.parcel_id] = {
                    "slot": int(trip.slot),
                    "destination": list(parcel.destination),
                    "on_time": int(trip.slot) <= int(parcel.window_end),
                    "parcel_class": parcel.parcel_class,
                }
            remaining = [
                parcel for parcel in remaining if tuple(parcel.destination) != pos
            ]

        def plan_to_nearest(
            start: Cell,
            goals: Sequence[Cell],
        ) -> Tuple[Optional[Any], Cell, int]:
            """Plans to the nearest reachable goal; recovers to the depot if needed."""
            ordered = sorted(
                {tuple(goal) for goal in goals if tuple(goal) != tuple(start)},
                key=lambda cell: (
                    abs(cell[0] - start[0]) + abs(cell[1] - start[1]),
                    cell,
                ),
            )
            for goal in ordered:
                result = self.plan(start, [goal])
                if result is not None:
                    return result, start, 0
            if tuple(start) != depot:
                for goal in ordered:
                    result = self.plan(depot, [goal])
                    if result is not None:
                        return result, depot, 1
            return None, start, 0

        deliver_here()
        goals = sorted({tuple(parcel.destination) for parcel in remaining})
        plan_result = self.plan(pos, goals)
        recovered = 0
        if plan_result is None and tuple(pos) != depot:
            plan_result = self.plan(depot, goals)
            if plan_result is not None:
                pos = depot
                recovered = 1
        if plan_result is None:
            plan_result, pos, recovered = plan_to_nearest(pos, goals)
        replans += recovered
        self.vehicle_positions[vehicle] = pos
        if plan_result is None:
            return {
                "delivered": delivered,
                "lost": remaining,
                "cost": cost,
                "steps": steps,
                "replans": replans,
                "intercepted": False,
            }

        actions = list(plan_result.plan or [])
        index = 0
        slips_since_replan = 0
        while remaining:
            if index >= len(actions):
                # The plan ended before every parcel was delivered (for example
                # a stop was delivered out of order); replan the remainder.
                goals = sorted({tuple(parcel.destination) for parcel in remaining})
                plan_result, pos, recovered = plan_to_nearest(pos, goals)
                replans += 1 + recovered
                self.vehicle_positions[vehicle] = pos
                slips_since_replan = 0
                if plan_result is None:
                    break
                actions = list(plan_result.plan or [])
                index = 0
                if not actions:
                    break
                continue

            action = int(actions[index])
            new_pos, step_cost, slipped, illegal = self._step_vehicle(pos, action)
            cost += step_cost
            steps += 1
            pos = new_pos
            self.vehicle_positions[vehicle] = pos
            deliver_here()

            # A rival occupying the vehicle's cell captures it immediately.
            if any(tuple(rival["pos"]) == pos for rival in self.rivals):
                intercepted = True
                break

            next_goal = (
                min(
                    (tuple(parcel.destination) for parcel in remaining),
                    key=lambda cell: (
                        abs(cell[0] - pos[0]) + abs(cell[1] - pos[1]),
                        cell,
                    ),
                )
                if remaining
                else None
            )
            lookahead = self._lookahead_pos(pos, actions[index + 1 : index + 4])
            if self._rivals_step(pos, next_goal, lookahead):
                intercepted = True
                break

            if illegal or (slipped and slips_since_replan >= 1):
                # A blocked move or a second consecutive perturbation means the
                # open-loop plan is no longer trustworthy: replan to the nearest
                # remaining goal (the cheap OEL recovery query).
                replans += 1
                goals = sorted({tuple(parcel.destination) for parcel in remaining})
                plan_result, pos, recovered = plan_to_nearest(pos, goals)
                replans += recovered
                self.vehicle_positions[vehicle] = pos
                slips_since_replan = 0
                if plan_result is None:
                    break
                actions = list(plan_result.plan or [])
                index = 0
                continue

            if slipped:
                slips_since_replan += 1
            else:
                slips_since_replan = 0
            index += 1

        return {
            "delivered": delivered,
            "lost": remaining,
            "cost": float(cost),
            "steps": steps,
            "replans": replans,
            "intercepted": intercepted,
        }


# ---------------------------------------------------------------------------
# Day driver
# ---------------------------------------------------------------------------


def _initial_rivals(
    instance: Instance,
    *,
    enabled: bool,
    rng: np.random.Generator,
) -> List[Dict[str, Any]]:
    if not enabled:
        return []
    start = tuple(instance.start)
    n = instance.n
    seen = np.zeros((n, n), dtype=bool)
    queue = [start]
    seen[start] = True
    farthest = start
    head = 0
    while head < len(queue):
        r, c = queue[head]
        head += 1
        farthest = (r, c)
        for dr, dc in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            nr, nc = r + dr, c + dc
            if (
                0 <= nr < n
                and 0 <= nc < n
                and not seen[nr, nc]
                and instance.grid[nr, nc] >= 0
            ):
                seen[nr, nc] = True
                queue.append((nr, nc))
    kind = str(instance.adversary)
    if kind not in RIVAL_KINDS:
        kind = "chaser"
    return [
        {
            "kind": kind,
            "pos": [int(farthest[0]), int(farthest[1])],
            "spawned_slot": 0,
            "source": "initial",
        }
    ]


def _reschedule(
    active: Mapping[int, Parcel],
    *,
    working_instance: Instance,
    project: ProjectExtension,
    current_slot: int,
    forbidden_slots: Set[int],
    unavailable_vehicles: Set[int],
    risk_cost_map: Optional[np.ndarray],
    use_csp: bool,
    use_risk: bool,
    seed: int,
    csp_time_limit_s: float,
    min_conflicts_time_limit_s: float,
    travel_budget: Optional[float] = None,
) -> Tuple[Dict[int, Trip], str]:
    """Reassigns every undelivered parcel from ``current_slot`` onward."""
    if not active:
        return {}, "none"
    reschedulable = {
        pid: parcel
        for pid, parcel in active.items()
        if int(parcel.window_end) >= int(current_slot)
    }
    if not reschedulable:
        return {}, "none"

    slots = set(int(slot) for slot in forbidden_slots)
    slots.update(range(0, int(current_slot)))
    available_vehicles = [
        vehicle
        for vehicle in range(int(project.fleet_size))
        if vehicle not in unavailable_vehicles
    ]
    # A parcel is serviceable only when an available vehicle has its class and
    # at least one non-forbidden slot remains inside its window.  Filtering
    # unserviceable parcels here is what lets the CSP solve the feasible
    # remainder instead of failing the whole day when a breakdown or
    # interception removes the only capable vehicle.
    serviceable: Dict[int, Parcel] = {}
    for pid, parcel in reschedulable.items():
        start = max(int(parcel.window_start), int(current_slot))
        end = int(parcel.window_end)
        if start > end:
            continue
        if all(slot in slots for slot in range(start, end + 1)):
            continue
        if not any(
            parcel.parcel_class in project.vehicle_capabilities[vehicle]
            for vehicle in available_vehicles
        ):
            continue
        serviceable[pid] = parcel
    if not serviceable:
        return {}, "none"

    cost_fn = _make_cost_fn(
        working_instance, risk_cost_map if use_risk else None
    )
    problem = CSPProblem(
        working_instance,
        project,
        list(serviceable.values()),
        travel_budget=travel_budget,
        cost_fn=cost_fn,
        forbidden_slots=sorted(slots),
        unavailable_vehicles=sorted(unavailable_vehicles),
    )

    if not use_csp:
        assignment, method = _naive_pack(problem)
        return assignment, method

    assignment, method = _solve_csp(
        problem,
        seed=seed,
        csp_time_limit_s=csp_time_limit_s,
        min_conflicts_time_limit_s=min_conflicts_time_limit_s,
    )
    if assignment is not None:
        return assignment, method

    greedy, _ = _greedy_assignment(problem, order="edf")
    if greedy:
        # Keep the checked partial assignment: every assigned parcel obeys all
        # six constraints, while the unassigned remainder stays active and is
        # reported as missed instead of silently discarding the whole day.
        return greedy, "greedy_partial"
    return {}, "reschedule_failed"


def run_day(
    day_seed: int,
    config: Union[str, DayConfig] = "C1",
    *,
    instance: Optional[Instance] = None,
    project: Optional[ProjectExtension] = None,
    risk_cost_map: Optional[np.ndarray] = None,
    disruption_events: Optional[Sequence[DisruptionEvent]] = None,
    slip_p: Optional[float] = None,
    rival_enabled: bool = True,
    enable_disruptions: bool = True,
    n_parcels: Optional[int] = None,
    csp_time_limit_s: float = 15.0,
    min_conflicts_time_limit_s: float = 5.0,
) -> DayResult:
    """Runs one full simulated day for the requested configuration.

    Args:
        day_seed: Deterministic seed controlling parcels, slip, and rivals.
        config: ``"C0"``, ``"C1"``, ``"C2"``, or an explicit :class:`DayConfig`.
        instance: Optional OEL city; defaults to the canonical project instance.
        project: Optional project extension; defaults to the canonical project.
        risk_cost_map: Exact P3 risk overlay for ``C2``; a deterministic
            stand-in is used when omitted.
        disruption_events: Optional override for the project disruption list.
        slip_p: Optional slip override; defaults to ``instance.slip_probability``.
        rival_enabled: Spawn the assigned rival at the start of the day.
        enable_disruptions: Apply the project disruption triggers.
        n_parcels: Optional parcel-count override (tests/quick runs).
        csp_time_limit_s: Backtracking budget per scheduling call.
        min_conflicts_time_limit_s: Min-Conflicts fallback budget.
    """
    started = time.perf_counter()
    cfg = CONFIGURATIONS[config] if isinstance(config, str) else config
    if cfg.name not in CONFIGURATIONS:
        raise ValueError(f"unknown configuration {cfg.name!r}")

    if instance is None or project is None:
        instance, project = get_canonical_project_instance()
    n_parcels = int(n_parcels if n_parcels is not None else project.parcels_per_day)
    if n_parcels < 1:
        raise ValueError("n_parcels must be at least 1")

    batch = generate_batch(
        instance,
        project,
        n_parcels,
        seed=int(day_seed),
    )
    if batch.status != FEASIBLE:
        raise RuntimeError(
            f"daily batch generation failed for seed {day_seed}: "
            f"{batch.status} ({batch.reason})"
        )

    working_instance = replace(instance, grid=instance.grid.copy())
    risk_map = (
        risk_cost_map
        if risk_cost_map is not None
        else (default_risk_cost_map(instance) if cfg.use_risk else None)
    )
    slip = float(instance.slip_probability if slip_p is None else slip_p)
    slip_rng = np.random.default_rng((int(day_seed) ^ 0x5EED) & 0xFFFFFFFF)
    rival_rng = np.random.default_rng((int(day_seed) ^ 0xA11CE) & 0xFFFFFFFF)

    # -- initial schedule ----------------------------------------------------
    active: Dict[int, Parcel] = {
        parcel.parcel_id: parcel for parcel in batch.parcels
    }
    all_parcels: Dict[int, Parcel] = dict(active)
    next_parcel_id = max(active) + 1 if active else 0

    if cfg.use_csp:
        schedule_problem = batch.problem
        if cfg.use_risk:
            schedule_problem = CSPProblem(
                instance,
                project,
                batch.parcels,
                travel_budget=batch.problem.travel_budget,
                cost_fn=_make_cost_fn(instance, risk_map),
            )
        assignment, schedule_method = _solve_csp(
            schedule_problem,
            seed=int(day_seed),
            csp_time_limit_s=csp_time_limit_s,
            min_conflicts_time_limit_s=min_conflicts_time_limit_s,
        )
        if assignment is None:
            # A risk-aware budget can be tighter than the base certificate;
            # fall back to the base CSP rather than silently dropping parcels.
            if cfg.use_risk:
                assignment, schedule_method = _solve_csp(
                    batch.problem,
                    seed=int(day_seed),
                    csp_time_limit_s=csp_time_limit_s,
                    min_conflicts_time_limit_s=min_conflicts_time_limit_s,
                )
                if assignment is not None:
                    schedule_method = f"base_{schedule_method}"
            if assignment is None and batch.reference_assignment is not None:
                if batch.problem.validate_schedule(batch.reference_assignment).feasible:
                    assignment = dict(batch.reference_assignment)
                    schedule_method = "reference_certificate"
            if assignment is None:
                assignment, schedule_method = _greedy_assignment(
                    batch.problem, order="edf"
                )
    else:
        assignment, schedule_method = _naive_pack(batch.problem)

    schedule: Dict[int, Trip] = dict(assignment)
    vehicle_positions: Dict[int, Cell] = {
        vehicle: tuple(instance.start) for vehicle in range(int(project.fleet_size))
    }
    executor = _DayExecutor(
        instance,
        working_instance,
        risk_map if cfg.use_risk else None,
        slip_p=slip,
        slip_rng=slip_rng,
        rival_rng=rival_rng,
        rivals=_initial_rivals(instance, enabled=rival_enabled, rng=rival_rng),
        vehicle_positions=vehicle_positions,
    )

    # -- disruption setup ----------------------------------------------------
    events = (
        list(disruption_events)
        if disruption_events is not None
        else (parse_disruptions(project) if enable_disruptions else [])
    )
    events_by_slot: Dict[int, List[DisruptionEvent]] = defaultdict(list)
    for event in events:
        events_by_slot[int(event.slot)].append(event)
    disruption_state = DisruptionState(next_parcel_id=next_parcel_id)

    delivered: Dict[int, Dict[str, Any]] = {}
    missed: Set[int] = set()
    total_parcels = len(batch.parcels)
    total_cost = 0.0
    interceptions = 0
    replans = 0
    disruptions_handled = 0
    trips_executed = 0
    steps_executed = 0
    pending_reschedule = False

    for slot in range(int(project.horizon_slots)):
        triggered = sorted(
            events_by_slot.get(slot, []),
            key=lambda event: (event.type, event.target),
        )
        if triggered:
            previous_blocked = set(disruption_state.blocked_cells)
            for event in triggered:
                apply_disruption(
                    event,
                    disruption_state,
                    working_instance,
                    project,
                    current_slot=slot,
                    active_parcels=list(active.values()),
                    vehicle_positions=executor.vehicle_positions,
                )
                disruptions_handled += 1

            if (
                disruption_state.blocked_cells
                and disruption_state.blocked_cells != previous_blocked
            ):
                for row, col in disruption_state.blocked_cells:
                    working_instance.grid[row, col] = -1
                executor.rebuild_world()
                for vehicle, pos in executor.vehicle_positions.items():
                    if not executor.world.passable[pos]:
                        executor.vehicle_positions[vehicle] = tuple(instance.start)
                for rival in executor.rivals:
                    if not executor.world.passable[tuple(rival["pos"])]:
                        rival["pos"] = tuple(instance.start)

            for parcel in disruption_state.new_parcels:
                if parcel.parcel_id not in all_parcels:
                    all_parcels[parcel.parcel_id] = parcel
                    active[parcel.parcel_id] = parcel
                    total_parcels += 1
            disruption_state.new_parcels.clear()

            if disruption_state.extra_rivals:
                executor.add_rivals(disruption_state.extra_rivals)
                disruption_state.extra_rivals.clear()

            schedule, reschedule_method = _reschedule(
                active,
                working_instance=working_instance,
                project=project,
                current_slot=slot,
                forbidden_slots=disruption_state.forbidden_slots,
                unavailable_vehicles=(
                    set(disruption_state.unavailable_vehicles)
                    | executor.unavailable
                ),
                risk_cost_map=risk_map,
                use_csp=cfg.use_csp,
                use_risk=cfg.use_risk,
                seed=int(day_seed) + slot * 7919,
                csp_time_limit_s=csp_time_limit_s,
                min_conflicts_time_limit_s=min_conflicts_time_limit_s,
                travel_budget=batch.problem.travel_budget,
            )
            replans += 1
            schedule_method = f"{schedule_method}+{reschedule_method}"
            pending_reschedule = False

        # -- execute this slot's trips --------------------------------------
        # Each wave starts at the depot; inter-wave repositioning happens
        # outside the constrained delivery window (PD4).
        for vehicle in range(int(project.fleet_size)):
            if vehicle not in executor.unavailable:
                executor.vehicle_positions[vehicle] = tuple(instance.start)
        slot_trips = sorted(
            {
                trip
                for pid, trip in schedule.items()
                if int(trip.slot) == slot and pid in active
            },
            key=lambda trip: (trip.vehicle, trip.trip_index, trip.slot),
        )
        for trip in slot_trips:
            if trip.vehicle in executor.unavailable:
                pending_reschedule = True
                continue
            parcel_ids = [
                pid
                for pid, assigned in schedule.items()
                if assigned == trip and pid in active
            ]
            if not parcel_ids:
                continue
            parcel_list = [active[pid] for pid in parcel_ids]
            outcome = executor.execute_trip(trip.vehicle, trip, parcel_list)
            trips_executed += 1
            steps_executed += int(outcome["steps"])
            total_cost += float(outcome["cost"])
            replans += int(outcome["replans"])

            for pid, record in outcome["delivered"].items():
                delivered[pid] = dict(record)
                active.pop(pid, None)
            for pid in parcel_ids:
                schedule.pop(pid, None)

            if outcome["intercepted"]:
                interceptions += 1
                executor.unavailable.add(trip.vehicle)
                pending_reschedule = True
            elif outcome["lost"]:
                pending_reschedule = True

        # -- expire parcels whose window closed before the next slot -------
        next_slot = slot + 1
        expired = [
            pid
            for pid, parcel in active.items()
            if int(parcel.window_end) < next_slot
        ]
        for pid in expired:
            active.pop(pid, None)
            schedule.pop(pid, None)
            missed.add(pid)

        if pending_reschedule and active and next_slot < int(project.horizon_slots):
            schedule, reschedule_method = _reschedule(
                active,
                working_instance=working_instance,
                project=project,
                current_slot=next_slot,
                forbidden_slots=disruption_state.forbidden_slots,
                unavailable_vehicles=(
                    set(disruption_state.unavailable_vehicles)
                    | executor.unavailable
                ),
                risk_cost_map=risk_map,
                use_csp=cfg.use_csp,
                use_risk=cfg.use_risk,
                seed=int(day_seed) + next_slot * 7919,
                csp_time_limit_s=csp_time_limit_s,
                min_conflicts_time_limit_s=min_conflicts_time_limit_s,
                travel_budget=batch.problem.travel_budget,
            )
            replans += 1
            schedule_method = f"{schedule_method}+{reschedule_method}"
            pending_reschedule = False

    missed.update(pid for pid in active if pid not in delivered)

    on_time = sum(1 for record in delivered.values() if record.get("on_time"))
    parcel_records: List[Dict[str, Any]] = []
    for pid in sorted(all_parcels):
        parcel = all_parcels[pid]
        if pid in delivered:
            record = delivered[pid]
            status = "on_time" if record.get("on_time") else "late"
        elif pid in missed:
            status = "undelivered"
        else:
            status = "undelivered"
        parcel_records.append(
            {
                "parcel_id": pid,
                "destination": list(parcel.destination),
                "parcel_class": parcel.parcel_class,
                "window": list(parcel.window),
                "status": status,
                "delivery_slot": delivered.get(pid, {}).get("slot"),
            }
        )

    total = max(1, total_parcels)
    return DayResult(
        config=cfg.name,
        day_seed=int(day_seed),
        instance_id=instance.id,
        total_parcels=total_parcels,
        delivered_parcels=len(delivered),
        on_time_delivered=int(on_time),
        on_time_rate=float(on_time) / total,
        delivered_rate=float(len(delivered)) / total,
        total_route_cost=float(total_cost),
        rival_interceptions=int(interceptions),
        replans=int(replans),
        disruptions_handled=int(disruptions_handled),
        schedule_method=schedule_method,
        trips_executed=int(trips_executed),
        steps_executed=int(steps_executed),
        missed_parcels=sorted(missed),
        disruption_records=list(disruption_state.records),
        parcel_records=parcel_records,
        runtime_s=time.perf_counter() - started,
        risk_used=bool(cfg.use_risk),
    )


def run_paired_days(
    n_days: int = 20,
    configs: Sequence[str] = ("C0", "C1", "C2"),
    *,
    seed_base: int = 20260,
    quick: bool = False,
    instance: Optional[Instance] = None,
    project: Optional[ProjectExtension] = None,
    risk_cost_map: Optional[np.ndarray] = None,
    **kwargs: Any,
) -> List[DayResult]:
    """Runs the same day seeds across every configuration (PD8 pairing)."""
    if instance is None or project is None:
        instance, project = get_canonical_project_instance()
    count = 3 if quick else max(1, int(n_days))
    results: List[DayResult] = []
    for index in range(count):
        seed = int(seed_base) + index
        for config in configs:
            results.append(
                run_day(
                    seed,
                    config=config,
                    instance=instance,
                    project=project,
                    risk_cost_map=risk_cost_map,
                    **kwargs,
                )
            )
    return results
