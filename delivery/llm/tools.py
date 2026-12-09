"""Deterministic Dispatcher Tools & JSON Schemas (§7.6, M8.2, P4.2).

Tools:
1. plan_route(algorithm, heuristic, constraints): invokes Part B search planners
   with constrained DeliveryProblem (avoid_terrains, forbidden_cells, target_stops,
   stop_order, max_cost, return_to_depot).
2. simulate(plan, slip_p, seed): runs DeliveryEnv simulation and reports outcome
   and constraint checks, including the order in which stops were delivered.
3. reschedule(disruptions, parcels, current_slot, ...): rebuilds the fleet CSP
   after disruptions and returns a feasible assignment for the remaining parcels.
4. query_risk(evidence, variable, corridor, route): exact Bayesian-network delay
   or congestion risk query with an optional corridor/route focus.
5. inspect_twists(pos, fragile_delivered): twist-specific inspection for assigned
   twists (one_way_streets, fog_partial_observability, fragile_parcel).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from delivery.heuristics.base import ZeroHeuristic
from delivery.heuristics.baselines import ManhattanNearestStopHeuristic, MaxRelaxedDistanceHeuristic
from delivery.heuristics.own import CombinedMSTHeuristic
from delivery.instance import (
    Instance,
    ProjectExtension,
    get_canonical_instance,
    get_canonical_project_instance,
)
from delivery.search.astar import astar_search
from delivery.search.bfs import breadth_first_search
from delivery.search.core import Limits, SearchStatus
from delivery.search.dls import depth_limited_search
from delivery.search.greedy import greedy_best_first_search
from delivery.search.ids import iterative_deepening_search
from delivery.search.problem import ACTION_DELTAS, ACTION_NAMES, EAST, NORTH, SOUTH, WAIT, WEST, DeliveryProblem
from delivery.search.ucs import uniform_cost_search
from delivery.sim.env import DeliveryEnv
from delivery.twists.base import TwistStack
from delivery.twists.registry import build_twist_stack
from delivery.world.grid import GridWorld

VALID_ALGORITHMS = {"bfs", "ucs", "dls", "ids", "greedy", "astar"}
VALID_HEURISTICS = {"zero", "b1", "b2", "own"}
TERRAIN_ID_BY_NAME = {"road": 0, "grass": 1, "mud": 2, "ford": 3}
ACTION_BY_NAME = {v: k for k, v in ACTION_NAMES.items()}
VALID_RISK_VARIABLES = {"delay", "congestion"}
RISK_STATE_ALIASES = {
    "clear": "Clear",
    "sunny": "Clear",
    "dry": "Clear",
    "rain": "Rain",
    "rainy": "Rain",
    "wet": "Rain",
    "storm": "Storm",
    "stormy": "Storm",
    "offpeak": "OffPeak",
    "off_peak": "OffPeak",
    "normal": "OffPeak",
    "peak": "Peak",
    "rush": "Peak",
    "rush_hour": "Peak",
    "busy": "Peak",
    "low": "Low",
    "high": "High",
    "ontime": "OnTime",
    "on_time": "OnTime",
    "delayed": "Delayed",
    "delay": "Delayed",
    "absent": "Absent",
    "present": "Present",
    "rested": "Rested",
    "tired": "Tired",
    "fatigued": "Tired",
    "good": "Good",
    "poor": "Poor",
    "operational": "Operational",
    "outage": "Outage",
}


def risk_variable_states(
    project: Optional[ProjectExtension] = None,
) -> Dict[str, Tuple[str, ...]]:
    """Returns the Task 3 risk-network state space for the project causes."""
    from delivery.risk.simulator import build_variable_specs

    if project is None:
        _, project = get_canonical_project_instance()
    specs = build_variable_specs(project.bn_extra_causes)
    return {name: tuple(spec.states) for name, spec in specs.items()}


def normalise_risk_evidence(
    evidence: Mapping[str, Any],
    states_by_variable: Mapping[str, Sequence[str]],
) -> Tuple[Dict[str, str], Optional[str]]:
    """Normalises evidence names/states and returns ``(evidence, error)``."""
    if not isinstance(evidence, Mapping):
        return {}, "evidence must be an object mapping variable names to states"
    normalised: Dict[str, str] = {}
    for raw_variable, raw_state in evidence.items():
        variable = str(raw_variable).strip().lower().replace("-", "_").replace(" ", "_")
        if variable not in states_by_variable:
            return {}, f"unknown risk evidence variable {raw_variable!r}"
        states = list(states_by_variable[variable])
        if isinstance(raw_state, bool):
            state = states[-1] if raw_state else states[0]
        elif isinstance(raw_state, int):
            if not (0 <= raw_state < len(states)):
                return {}, f"risk state index {raw_state} out of range for {variable!r}"
            state = states[raw_state]
        else:
            text = str(raw_state).strip()
            by_lower = {value.lower(): value for value in states}
            key = text.lower().replace("-", "_").replace(" ", "_")
            if text.lower() in by_lower:
                state = by_lower[text.lower()]
            elif key in RISK_STATE_ALIASES and RISK_STATE_ALIASES[key] in states:
                state = RISK_STATE_ALIASES[key]
            else:
                return {}, (
                    f"unknown state {raw_state!r} for risk variable {variable!r}; "
                    f"expected one of {states!r}"
                )
        normalised[variable] = state
    return normalised, None


def _risk_level(probability: float) -> str:
    if probability < 0.35:
        return "low"
    if probability < 0.65:
        return "medium"
    return "high"



TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "plan_route",
            "description": "Plan a delivery route using a Part B search algorithm and optional heuristic/constraints.",
            "parameters": {
                "type": "object",
                "properties": {
                    "algorithm": {
                        "type": "string",
                        "enum": sorted(VALID_ALGORITHMS),
                        "description": "Search algorithm to run.",
                    },
                    "heuristic": {
                        "type": "string",
                        "enum": sorted(VALID_HEURISTICS),
                        "description": "Heuristic for A* or Greedy (default: own).",
                    },
                    "constraints": {
                        "type": "object",
                        "description": "Optional routing constraints: avoid_terrains, forbidden_cells, target_stops, stop_order, max_cost, return_to_depot.",
                        "properties": {
                            "avoid_terrains": {"type": "array", "items": {"type": "string"}},
                            "forbidden_cells": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}},
                            "target_stops": {"type": "array", "items": {"type": "integer"}},
                            "stop_order": {
                                "type": "array",
                                "items": {"type": "integer"},
                                "description": "Stop IDs that must be visited in this order before any other requested stop.",
                            },
                            "max_cost": {"type": "number"},
                            "return_to_depot": {"type": "boolean"},
                        },
                    },
                },
                "required": ["algorithm"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "simulate",
            "description": "Simulate a planned sequence of actions (integer codes 0..4 or names NORTH/EAST/SOUTH/WEST/WAIT) in DeliveryEnv.",
            "parameters": {
                "type": "object",
                "properties": {
                    "plan": {
                        "type": "array",
                        "items": {"type": ["integer", "string"]},
                        "description": "Sequence of actions to simulate.",
                    },
                    "slip_p": {
                        "type": "number",
                        "description": "Optional slip probability override (default 0.0 for deterministic verification).",
                    },
                    "seed": {
                        "type": "integer",
                        "description": "Optional RNG seed for stochastic simulation.",
                    },
                    "constraints": {
                        "type": "object",
                        "description": "Optional routing constraints used when the plan was produced with a stop order or subset.",
                        "properties": {
                            "avoid_terrains": {"type": "array", "items": {"type": "string"}},
                            "forbidden_cells": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}},
                            "target_stops": {"type": "array", "items": {"type": "integer"}},
                            "stop_order": {"type": "array", "items": {"type": "integer"}},
                            "max_cost": {"type": "number"},
                            "return_to_depot": {"type": "boolean"},
                        },
                    },
                },
                "required": ["plan"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reschedule",
            "description": "Reschedule undelivered parcels after Control Tower disruptions (road closure, vehicle breakdown, rush parcel, depot outage, rival swarm).",
            "parameters": {
                "type": "object",
                "properties": {
                    "disruptions": {
                        "type": "array",
                        "description": "Disruption triggers as {slot, type, target} objects.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "slot": {"type": "integer"},
                                "type": {
                                    "type": "string",
                                    "enum": [
                                        "road_closure",
                                        "vehicle_breakdown",
                                        "rush_parcel",
                                        "depot_outage",
                                        "rival_swarm",
                                    ],
                                },
                                "target": {"type": "integer"},
                            },
                            "required": ["slot", "type", "target"],
                        },
                    },
                    "parcels": {
                        "type": "array",
                        "description": "Optional parcel list; defaults to a deterministic daily batch.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "parcel_id": {"type": "integer"},
                                "destination": {
                                    "type": "array",
                                    "items": {"type": "integer"},
                                },
                                "parcel_class": {"type": "string"},
                                "window": {
                                    "type": "array",
                                    "items": {"type": "integer"},
                                },
                            },
                            "required": ["parcel_id", "destination", "parcel_class", "window"],
                        },
                    },
                    "current_slot": {
                        "type": "integer",
                        "description": "First slot that can still be scheduled (default 0).",
                    },
                    "unavailable_vehicles": {
                        "type": "array",
                        "items": {"type": "integer"},
                    },
                    "forbidden_slots": {
                        "type": "array",
                        "items": {"type": "integer"},
                    },
                    "seed": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_risk",
            "description": "Query the Task 3 Bayesian network for the probability of delay or congestion given evidence, optionally focused on a corridor or route.",
            "parameters": {
                "type": "object",
                "properties": {
                    "evidence": {
                        "type": "object",
                        "description": "Evidence mapping, e.g. {weather: Rain, rush_hour: Peak, public_event: Present}.",
                        "additionalProperties": {"type": ["string", "boolean", "integer"]},
                    },
                    "variable": {
                        "type": "string",
                        "enum": ["delay", "congestion"],
                        "description": "Risk variable to query (default: delay).",
                    },
                    "corridor": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "Optional inclusive rectangle [r0, c0, r1, c1].",
                    },
                    "route": {
                        "type": "array",
                        "items": {"type": "array", "items": {"type": "integer"}},
                        "description": "Optional [r, c] route cells to score.",
                    },
                },
                "required": ["evidence"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_twists",
            "description": "Inspect assigned twist rules (one_way_streets, fog_partial_observability, fragile_parcel) at a grid position.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pos": {
                        "type": "array",
                        "items": {"type": "integer"},
                        "description": "[row, col] coordinate to inspect.",
                    },
                    "fragile_delivered": {
                        "type": "boolean",
                        "description": "Whether the fragile parcel stop has already been delivered.",
                    },
                },
                "required": ["pos"],
            },
        },
    },
]


class DispatcherToolbox:
    """Deterministic tool executor bound to an Instance, GridWorld, and TwistStack."""

    def __init__(
        self,
        instance: Optional[Instance] = None,
        world: Optional[GridWorld] = None,
        twists: Optional[TwistStack] = None,
        project: Optional[ProjectExtension] = None,
        precedence: Optional[Mapping[int, int]] = None,
    ):
        self.instance = instance or get_canonical_instance()
        self.world = world or GridWorld(self.instance)
        self.twists = twists or build_twist_stack(self.instance, self.world)
        if project is None:
            _, project = get_canonical_project_instance()
        self.project = project
        self.precedence = {int(k): int(v) for k, v in (precedence or {}).items()}
        self.call_history: List[Dict[str, Any]] = []
        self._risk_dataset = None
        self._risk_model = None
        self._default_parcels = None

    def _build_constrained_instance(
        self,
        constraints: Optional[Dict[str, Any]],
    ) -> Tuple[Instance, GridWorld, TwistStack, bool]:
        c = constraints or {}
        grid = self.instance.grid.copy()

        # 1. Avoid terrains
        for t_name in c.get("avoid_terrains", []):
            t_id = TERRAIN_ID_BY_NAME.get(str(t_name).lower())
            if t_id is not None:
                grid[grid == t_id] = -1

        # 2. Forbidden cells
        for cell in c.get("forbidden_cells", []):
            r, col = int(cell[0]), int(cell[1])
            if 0 <= r < self.instance.n and 0 <= col < self.instance.n:
                grid[r, col] = -1

        # 3. Target stops subset and required visiting order
        target_indices = c.get("target_stops")
        if target_indices is not None:
            target_indices = [int(i) for i in target_indices]
        else:
            target_indices = list(range(len(self.instance.delivery_stops)))
        stop_order = [int(i) for i in (c.get("stop_order") or [])]
        ordered_indices = list(stop_order) + [
            idx for idx in target_indices if idx not in stop_order
        ]
        stops = [self.instance.delivery_stops[idx] for idx in ordered_indices]
        precedence: Dict[int, int] = {}
        if stop_order:
            for pos in range(len(stop_order) - 1):
                precedence[pos + 1] = pos
            last = len(stop_order) - 1
            for pos in range(len(stop_order), len(ordered_indices)):
                precedence[pos] = last

        return_to_depot = bool(c.get("return_to_depot", False))

        # Keep start passable? No—if user forbade start or terrain of start, let search detect infeasibility!
        c_inst = Instance(
            id=f"{self.instance.id}-constrained",
            n=self.instance.n,
            grid=grid,
            terrain_cost=dict(self.instance.terrain_cost),
            obstacle_density=self.instance.obstacle_density,
            start=self.instance.start,
            delivery_stops=stops,
            adversary=self.instance.adversary,
            slip_probability=0.0,
            adversary_search_depth=self.instance.adversary_search_depth,
            twists=list(self.instance.twists),
            seed=self.instance.seed,
            cms_ids=list(self.instance.cms_ids),
        )
        c_world = GridWorld(c_inst)
        c_twists = build_twist_stack(c_inst, c_world)
        return c_inst, c_world, c_twists, return_to_depot, precedence

    def plan_route(
        self,
        algorithm: str = "astar",
        heuristic: str = "own",
        constraints: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        algo = str(algorithm).lower()
        heur_name = str(heuristic).lower()
        c = constraints or {}

        target_indices = c.get("target_stops")
        if target_indices is None:
            target_indices = list(range(len(self.instance.delivery_stops)))
        if (
            not isinstance(target_indices, list)
            or not target_indices
            or any(
                not isinstance(idx, int)
                or isinstance(idx, bool)
                or not (0 <= idx < len(self.instance.delivery_stops))
                for idx in target_indices
            )
        ):
            return {
                "status": "INVALID_ARG",
                "reason_codes": ["INVALID_TARGET_STOPS"],
                "constraints_satisfied": [],
                "constraints_violated": ["target_stops"],
            }

        stop_order = c.get("stop_order") or []
        if (
            not isinstance(stop_order, list)
            or any(
                not isinstance(idx, int)
                or isinstance(idx, bool)
                or idx not in target_indices
                for idx in stop_order
            )
            or len(set(stop_order)) != len(stop_order)
        ):
            return {
                "status": "INVALID_ARG",
                "reason_codes": ["INVALID_STOP_ORDER"],
                "constraints_satisfied": [],
                "constraints_violated": ["stop_order"],
            }

        ordered_indices = list(stop_order) + [
            idx for idx in target_indices if idx not in stop_order
        ]

        c_inst, c_world, c_twists, return_to_depot, precedence = (
            self._build_constrained_instance(c)
        )
        problem = DeliveryProblem(
            c_inst,
            world=c_world,
            twist_stack=c_twists,
            constraints=precedence,
            return_to_depot=return_to_depot,
        )
        max_cost = c.get("max_cost")
        limits = Limits(
            max_time_seconds=15.0,
            max_expanded=100_000,
            max_cost=float(max_cost) if max_cost is not None else None,
        )

        # Heuristic
        h_obj = None
        if algo in ("astar", "greedy"):
            if heur_name == "zero":
                h_obj = ZeroHeuristic()
            elif heur_name == "b1":
                h_obj = ManhattanNearestStopHeuristic()
            elif heur_name == "b2":
                h_obj = MaxRelaxedDistanceHeuristic(problem)
            elif heur_name == "own":
                h_obj = CombinedMSTHeuristic(problem)
            else:
                return {
                    "status": "INVALID_ARG",
                    "reason_codes": [f"UNKNOWN_HEURISTIC:{heur_name}"],
                    "constraints_satisfied": [],
                    "constraints_violated": ["heuristic"],
                }

        if algo == "bfs":
            res = breadth_first_search(problem, limits=limits)
        elif algo == "ucs":
            res = uniform_cost_search(problem, limits=limits)
        elif algo == "dls":
            res = depth_limited_search(problem, depth_limit=80, limits=limits)
        elif algo == "ids":
            res = iterative_deepening_search(problem, max_depth=80, limits=limits)
        elif algo == "greedy":
            res = greedy_best_first_search(problem, heuristic=h_obj, limits=limits)
        elif algo == "astar":
            res = astar_search(problem, heuristic=h_obj, limits=limits)
        else:
            return {
                "status": "INVALID_ARG",
                "reason_codes": [f"UNKNOWN_ALGORITHM:{algo}"],
                "constraints_satisfied": [],
                "constraints_violated": ["algorithm"],
            }

        satisfied: List[str] = []
        violated: List[str] = []
        reason_codes: List[str] = [f"SEARCH_{res.status.value}"]

        if res.status == SearchStatus.SUCCESS:
            satisfied.extend(["reach_all_stops"])
            if max_cost is not None:
                if res.cost <= float(max_cost) + 1e-9:
                    satisfied.append("max_cost")
                else:
                    violated.append("max_cost")
                    reason_codes.append("EXCEEDED_MAX_COST")
            if c.get("avoid_terrains"):
                satisfied.append("avoid_terrains")
            if c.get("forbidden_cells"):
                satisfied.append("forbidden_cells")
            if stop_order:
                satisfied.append("stop_order")
            if return_to_depot:
                satisfied.append("return_to_depot")
        else:
            violated.append("feasible_route")
            if res.status == SearchStatus.FAILED:
                reason_codes.append("PROVEN_INFEASIBLE")
            else:
                reason_codes.append("RESOURCE_LIMIT")

        final_status = res.status.value
        if violated and final_status == "SUCCESS":
            final_status = "INFEASIBLE"

        return {
            "status": final_status,
            "cost": float(res.cost) if np.isfinite(res.cost) else None,
            "plan": list(res.plan) if res.plan is not None else None,
            "route_summary": {
                "algorithm": algo,
                "heuristic": heur_name if algo in ("astar", "greedy") else "none",
                "num_actions": len(res.plan) if res.plan is not None else 0,
                "expanded_nodes": res.metrics.expanded_nodes,
                "stops_count": len(c_inst.delivery_stops),
                "stop_order": ordered_indices,
                "ordered_goals": [list(goal) for goal in c_inst.delivery_stops],
            },
            "constraints_satisfied": satisfied,
            "constraints_violated": violated,
            "reason_codes": reason_codes,
        }

    def simulate(
        self,
        plan: Sequence[Any],
        slip_p: float = 0.0,
        seed: Optional[int] = None,
        constraints: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        parsed_actions: List[int] = []
        for a in plan:
            if isinstance(a, int):
                parsed_actions.append(a)
            elif isinstance(a, str) and a.upper() in ACTION_BY_NAME:
                parsed_actions.append(ACTION_BY_NAME[a.upper()])
            else:
                return {
                    "status": "INVALID_ARG",
                    "reason_codes": [f"INVALID_ACTION:{a}"],
                    "constraints_satisfied": [],
                    "constraints_violated": ["valid_actions"],
                }

        if constraints:
            c_inst, c_world, c_twists, _, precedence = self._build_constrained_instance(
                constraints
            )
            world, twists = c_world, c_twists
        else:
            c_inst = self.instance
            world, twists, precedence = self.world, self.twists, self.precedence

        env = DeliveryEnv(
            world=world,
            twists=twists,
            slip_p=float(slip_p),
            seed=seed if seed is not None else self.instance.seed,
            precedence=precedence,
        )
        illegal_steps = 0
        delivery_order: List[int] = []
        for act in parsed_actions:
            before_mask = env.delivered_mask
            _, _, ev = env.step(act)
            if ev.get("illegal_move"):
                illegal_steps += 1
            new_bits = env.delivered_mask & ~before_mask
            if new_bits:
                for idx in range(len(env.stops)):
                    if new_bits & (1 << idx):
                        delivery_order.append(idx)
            if env.is_done():
                break

        delivered = [
            idx for idx in range(len(env.stops))
            if (env.delivered_mask & (1 << idx))
        ]
        all_done = env.is_done()
        satisfied = ["legal_execution"] if illegal_steps == 0 else []
        violated = ["legal_execution"] if illegal_steps > 0 else []
        if all_done:
            satisfied.append("all_stops_delivered")
        else:
            violated.append("all_stops_delivered")

        return {
            "status": "SUCCESS" if all_done else "INCOMPLETE",
            "cost": float(env.total_cost),
            "route_summary": {
                "steps_executed": env.step_count,
                "final_pos": list(env.agent_pos),
                "delivered_stops": delivered,
                "delivery_order": delivery_order,
                "illegal_steps": illegal_steps,
            },
            "constraints_satisfied": satisfied,
            "constraints_violated": violated,
            "reason_codes": ["SIM_COMPLETED" if all_done else "SIM_INCOMPLETE"],
        }

    def reschedule(
        self,
        disruptions: Optional[Sequence[Mapping[str, Any]]] = None,
        parcels: Optional[Sequence[Mapping[str, Any]]] = None,
        current_slot: int = 0,
        unavailable_vehicles: Optional[Sequence[int]] = None,
        forbidden_slots: Optional[Sequence[int]] = None,
        seed: int = 2026,
    ) -> Dict[str, Any]:
        """Rebuilds the fleet CSP after disruptions and reschedules parcels.

        The tool is deliberately self-contained: it applies the disruption
        handlers to a working copy of the city, rebuilds the CSP with past
        slots and broken vehicles forbidden, runs Backtracking+MRV+FC with a
        Min-Conflicts fallback, and returns the validated assignment plus the
        per-trip routes and costs.
        """
        from delivery.control_tower.disruptions import (
            DISRUPTION_TYPES,
            DisruptionEvent,
            DisruptionState,
            apply_disruption,
        )
        from delivery.csp.backtracking import solve_backtracking
        from delivery.csp.min_conflicts import solve_min_conflicts
        from delivery.csp.model import CSPProblem, Parcel, Trip

        horizon = int(self.project.horizon_slots)
        fleet = int(self.project.fleet_size)

        # -- parcels ---------------------------------------------------------
        if parcels is None:
            if self._default_parcels is None:
                from delivery.csp.generator import FEASIBLE, generate_batch

                n_default = min(8, int(self.project.parcels_per_day))
                batch = generate_batch(
                    self.instance,
                    self.project,
                    n_default,
                    seed=int(seed),
                )
                if batch.status != FEASIBLE:
                    return {
                        "status": "INFEASIBLE",
                        "reason_codes": ["DEFAULT_BATCH_INFEASIBLE"],
                        "constraints_satisfied": [],
                        "constraints_violated": ["daily_batch"],
                    }
                self._default_parcels = list(batch.parcels)
            parcel_list = list(self._default_parcels)
        else:
            parcel_list = []
            for raw in parcels:
                if not isinstance(raw, Mapping):
                    return {
                        "status": "INVALID_ARG",
                        "reason_codes": ["INVALID_PARCEL"],
                        "constraints_satisfied": [],
                        "constraints_violated": ["parcels"],
                    }
                try:
                    parcel_id = int(raw["parcel_id"])
                    destination = tuple(int(v) for v in raw["destination"])
                    parcel_class = str(raw["parcel_class"])
                    window = tuple(int(v) for v in raw["window"])
                except (KeyError, TypeError, ValueError):
                    return {
                        "status": "INVALID_ARG",
                        "reason_codes": ["INVALID_PARCEL"],
                        "constraints_satisfied": [],
                        "constraints_violated": ["parcels"],
                    }
                if len(destination) != 2 or len(window) != 2:
                    return {
                        "status": "INVALID_ARG",
                        "reason_codes": ["INVALID_PARCEL"],
                        "constraints_satisfied": [],
                        "constraints_violated": ["parcels"],
                    }
                row, col = destination
                if not (0 <= row < self.instance.n and 0 <= col < self.instance.n):
                    return {
                        "status": "INVALID_ARG",
                        "reason_codes": ["PARCEL_OUT_OF_BOUNDS"],
                        "constraints_satisfied": [],
                        "constraints_violated": ["parcels"],
                    }
                allowed_classes = {"standard"} | set(self.project.special_parcel_classes)
                if parcel_class not in allowed_classes:
                    return {
                        "status": "INVALID_ARG",
                        "reason_codes": ["UNKNOWN_PARCEL_CLASS"],
                        "constraints_satisfied": [],
                        "constraints_violated": ["parcels"],
                    }
                if not (0 <= window[0] <= window[1] < horizon):
                    return {
                        "status": "INVALID_ARG",
                        "reason_codes": ["INVALID_PARCEL_WINDOW"],
                        "constraints_satisfied": [],
                        "constraints_violated": ["parcels"],
                    }
                parcel_list.append(
                    Parcel(parcel_id, destination, parcel_class, window[0], window[1])
                )
        if len({parcel.parcel_id for parcel in parcel_list}) != len(parcel_list):
            return {
                "status": "INVALID_ARG",
                "reason_codes": ["DUPLICATE_PARCEL_ID"],
                "constraints_satisfied": [],
                "constraints_violated": ["parcels"],
            }

        # -- disruptions -----------------------------------------------------
        events: List[Any] = []
        for raw in disruptions or []:
            if not isinstance(raw, Mapping):
                return {
                    "status": "INVALID_ARG",
                    "reason_codes": ["INVALID_DISRUPTION"],
                    "constraints_satisfied": [],
                    "constraints_violated": ["disruptions"],
                }
            try:
                slot = int(raw["slot"])
                kind = str(raw["type"])
                target = int(raw["target"])
            except (KeyError, TypeError, ValueError):
                return {
                    "status": "INVALID_ARG",
                    "reason_codes": ["INVALID_DISRUPTION"],
                    "constraints_satisfied": [],
                    "constraints_violated": ["disruptions"],
                }
            if kind not in DISRUPTION_TYPES or not (0 <= slot < horizon):
                return {
                    "status": "INVALID_ARG",
                    "reason_codes": ["INVALID_DISRUPTION"],
                    "constraints_satisfied": [],
                    "constraints_violated": ["disruptions"],
                }
            if kind == "vehicle_breakdown" and not (0 <= target < fleet):
                return {
                    "status": "INVALID_ARG",
                    "reason_codes": ["UNKNOWN_VEHICLE"],
                    "constraints_satisfied": [],
                    "constraints_violated": ["disruptions"],
                }
            if kind == "road_closure" and not (0 <= target <= 3):
                return {
                    "status": "INVALID_ARG",
                    "reason_codes": ["UNKNOWN_ROAD_SEGMENT"],
                    "constraints_satisfied": [],
                    "constraints_violated": ["disruptions"],
                }
            if kind in ("rush_parcel", "rival_swarm") and target < 1:
                return {
                    "status": "INVALID_ARG",
                    "reason_codes": ["INVALID_DISRUPTION_TARGET"],
                    "constraints_satisfied": [],
                    "constraints_violated": ["disruptions"],
                }
            if kind == "depot_outage" and not (1 <= target <= horizon):
                return {
                    "status": "INVALID_ARG",
                    "reason_codes": ["INVALID_DISRUPTION_TARGET"],
                    "constraints_satisfied": [],
                    "constraints_violated": ["disruptions"],
                }
            events.append(DisruptionEvent(slot=slot, type=kind, target=target))

        if not (0 <= int(current_slot) < horizon):
            return {
                "status": "INVALID_ARG",
                "reason_codes": ["INVALID_CURRENT_SLOT"],
                "constraints_satisfied": [],
                "constraints_violated": ["current_slot"],
            }

        working_instance = replace(self.instance, grid=self.instance.grid.copy())
        state = DisruptionState(
            next_parcel_id=max((parcel.parcel_id for parcel in parcel_list), default=-1) + 1
        )
        positions = {vehicle: tuple(self.instance.start) for vehicle in range(fleet)}
        for event in events:
            apply_disruption(
                event,
                state,
                working_instance,
                self.project,
                current_slot=event.slot,
                active_parcels=parcel_list,
                vehicle_positions=positions,
            )
        for row, col in state.blocked_cells:
            working_instance.grid[row, col] = -1
        parcel_list.extend(state.new_parcels)

        forbidden = set(range(0, int(current_slot)))
        forbidden.update(int(slot) for slot in (forbidden_slots or []))
        forbidden.update(state.forbidden_slots)
        if any(not (0 <= slot < horizon) for slot in forbidden):
            return {
                "status": "INVALID_ARG",
                "reason_codes": ["INVALID_FORBIDDEN_SLOT"],
                "constraints_satisfied": [],
                "constraints_violated": ["forbidden_slots"],
            }
        unavailable = {int(vehicle) for vehicle in (unavailable_vehicles or [])}
        unavailable.update(state.unavailable_vehicles)
        if any(not (0 <= vehicle < fleet) for vehicle in unavailable):
            return {
                "status": "INVALID_ARG",
                "reason_codes": ["UNKNOWN_VEHICLE"],
                "constraints_satisfied": [],
                "constraints_violated": ["unavailable_vehicles"],
            }

        if len(unavailable) >= fleet:
            return {
                "status": "INFEASIBLE",
                "reason_codes": ["ALL_VEHICLES_UNAVAILABLE"],
                "route_summary": {
                    "scheduled": 0,
                    "unscheduled": sorted(parcel.parcel_id for parcel in parcel_list),
                    "method": "none",
                    "disruptions_applied": [dict(record) for record in state.records],
                    "forbidden_slots": sorted(forbidden),
                    "unavailable_vehicles": sorted(unavailable),
                },
                "constraints_satisfied": [],
                "constraints_violated": ["fleet_availability"],
            }
        if len(forbidden) >= horizon:
            return {
                "status": "INFEASIBLE",
                "reason_codes": ["ALL_SLOTS_FORBIDDEN"],
                "route_summary": {
                    "scheduled": 0,
                    "unscheduled": sorted(parcel.parcel_id for parcel in parcel_list),
                    "method": "none",
                    "disruptions_applied": [dict(record) for record in state.records],
                    "forbidden_slots": sorted(forbidden),
                    "unavailable_vehicles": sorted(unavailable),
                },
                "constraints_satisfied": [],
                "constraints_violated": ["depot_availability"],
            }
        schedulable = [
            parcel
            for parcel in parcel_list
            if int(parcel.window_end) >= int(current_slot)
        ]
        if not schedulable:
            return {
                "status": "INFEASIBLE",
                "reason_codes": ["NO_SCHEDULABLE_PARCELS"],
                "route_summary": {
                    "scheduled": 0,
                    "unscheduled": sorted(parcel.parcel_id for parcel in parcel_list),
                    "method": "none",
                    "disruptions_applied": [dict(record) for record in state.records],
                    "forbidden_slots": sorted(forbidden),
                    "unavailable_vehicles": sorted(unavailable),
                },
                "constraints_satisfied": [],
                "constraints_violated": ["time_windows"],
            }

        problem = CSPProblem(
            working_instance,
            self.project,
            schedulable,
            forbidden_slots=sorted(forbidden),
            unavailable_vehicles=sorted(unavailable),
        )
        assignment: Optional[Dict[int, Trip]] = None
        method = "none"
        bt = solve_backtracking(problem, time_limit_s=3.0)
        if bt.solved and bt.assignment is not None:
            if problem.validate_schedule(bt.assignment).feasible:
                assignment = dict(bt.assignment)
                method = "backtracking_mrv_fc"
        if assignment is None:
            mc = solve_min_conflicts(problem, seed=int(seed), time_limit_s=1.0)
            if mc.solved and mc.assignment is not None:
                if problem.validate_schedule(mc.assignment).feasible:
                    assignment = dict(mc.assignment)
                    method = "min_conflicts"
        if assignment is None:
            return {
                "status": "INFEASIBLE",
                "reason_codes": ["RESCHEDULE_FAILED"],
                "route_summary": {
                    "scheduled": 0,
                    "unscheduled": sorted(parcel.parcel_id for parcel in schedulable),
                    "method": "none",
                    "disruptions_applied": [dict(record) for record in state.records],
                    "forbidden_slots": sorted(forbidden),
                    "unavailable_vehicles": sorted(unavailable),
                },
                "constraints_satisfied": [],
                "constraints_violated": ["feasible_schedule"],
            }

        by_trip: Dict[Trip, List[Any]] = {}
        for parcel_id, trip in assignment.items():
            by_trip.setdefault(trip, []).append(problem.parcel_by_id[parcel_id])
        routes: List[Dict[str, Any]] = []
        total_cost = 0.0
        for trip in sorted(by_trip, key=lambda item: (item.slot, item.vehicle, item.trip_index)):
            trip_parcels = by_trip[trip]
            order, cost = problem.trip_route(trip_parcels)
            total_cost += float(cost)
            routes.append(
                {
                    "vehicle": trip.vehicle,
                    "slot": trip.slot,
                    "trip_index": trip.trip_index,
                    "parcel_ids": sorted(parcel.parcel_id for parcel in trip_parcels),
                    "visit_order": list(order),
                    "cost": float(cost),
                }
            )

        scheduled_ids = sorted(assignment)
        unscheduled_ids = sorted(
            parcel.parcel_id
            for parcel in parcel_list
            if parcel.parcel_id not in assignment
        )
        return {
            "status": "SUCCESS",
            "cost": float(total_cost),
            "route_summary": {
                "scheduled": len(scheduled_ids),
                "scheduled_ids": scheduled_ids,
                "unscheduled": unscheduled_ids,
                "method": method,
                "routes": routes,
                "disruptions_applied": [dict(record) for record in state.records],
                "forbidden_slots": sorted(forbidden),
                "unavailable_vehicles": sorted(unavailable),
                "current_slot": int(current_slot),
            },
            "constraints_satisfied": [
                "time_windows",
                "vehicle_capacity",
                "capabilities",
                "charging_bays",
                "travel_budget",
                "fleet_availability",
                "depot_availability",
            ],
            "constraints_violated": [],
            "reason_codes": ["RESCHEDULE_OK"],
        }

    def query_risk(
        self,
        evidence: Mapping[str, Any],
        variable: str = "delay",
        corridor: Optional[Sequence[int]] = None,
        route: Optional[Sequence[Sequence[int]]] = None,
    ) -> Dict[str, Any]:
        """Runs one exact Bayesian-network risk query (Task 3)."""
        from delivery.risk.bn import build_bn, exact_query
        from delivery.risk.simulator import simulate_project_episodes

        variable_name = str(variable or "delay").strip().lower()
        if variable_name not in VALID_RISK_VARIABLES:
            return {
                "status": "INVALID_ARG",
                "reason_codes": [f"UNKNOWN_RISK_VARIABLE:{variable_name}"],
                "constraints_satisfied": [],
                "constraints_violated": ["variable"],
            }
        states_by_variable = risk_variable_states(self.project)
        normalised, error = normalise_risk_evidence(evidence, states_by_variable)
        if error is not None:
            return {
                "status": "INVALID_ARG",
                "reason_codes": ["INVALID_RISK_EVIDENCE"],
                "reason": error,
                "constraints_satisfied": [],
                "constraints_violated": ["evidence"],
            }
        if variable_name in normalised:
            return {
                "status": "INVALID_ARG",
                "reason_codes": ["CONTRADICTORY_QUERY_EVIDENCE"],
                "reason": (
                    f"cannot query {variable_name!r} while also observing it as "
                    f"{normalised[variable_name]!r}"
                ),
                "constraints_satisfied": [],
                "constraints_violated": ["evidence"],
            }

        if self._risk_dataset is None or self._risk_model is None:
            dataset = simulate_project_episodes(
                self.project,
                n_episodes=6000,
                seed=2028,
            )
            self._risk_dataset = dataset
            self._risk_model = build_bn(dataset)
        dataset = self._risk_dataset
        model = self._risk_model
        query_state = "Delayed" if variable_name == "delay" else "High"
        result = exact_query(
            model,
            dataset,
            variable_name,
            normalised,
            query_state,
            name=f"dispatcher:{variable_name}",
        )
        probability = float(result.estimate)
        summary: Dict[str, Any] = {
            "variable": variable_name,
            "query_state": query_state,
            "evidence": dict(normalised),
            "probability": probability,
            "probabilities": dict(result.probabilities),
            "risk_level": _risk_level(probability),
            "sample_count": int(dataset.sample_count),
        }

        if corridor is not None:
            if (
                not isinstance(corridor, (list, tuple))
                or len(corridor) != 4
                or any(
                    not isinstance(value, int) or isinstance(value, bool)
                    for value in corridor
                )
            ):
                return {
                    "status": "INVALID_ARG",
                    "reason_codes": ["INVALID_CORRIDOR"],
                    "constraints_satisfied": [],
                    "constraints_violated": ["corridor"],
                }
            r0, c0, r1, c1 = (int(value) for value in corridor)
            r0, r1 = sorted((r0, r1))
            c0, c1 = sorted((c0, c1))
            if not (
                0 <= r0 <= r1 < self.instance.n
                and 0 <= c0 <= c1 < self.instance.n
            ):
                return {
                    "status": "INVALID_ARG",
                    "reason_codes": ["CORRIDOR_OUT_OF_BOUNDS"],
                    "constraints_satisfied": [],
                    "constraints_violated": ["corridor"],
                }
            road_cells = [
                (row, col)
                for row in range(r0, r1 + 1)
                for col in range(c0, c1 + 1)
                if self.instance.grid[row, col] == 0
            ]
            summary["corridor"] = {
                "bounds": [r0, c0, r1, c1],
                "road_cells": len(road_cells),
                "mean_delay_probability": probability if road_cells else 0.0,
                "max_delay_probability": probability if road_cells else 0.0,
            }

        if route is not None:
            if not isinstance(route, (list, tuple)):
                return {
                    "status": "INVALID_ARG",
                    "reason_codes": ["INVALID_ROUTE"],
                    "constraints_satisfied": [],
                    "constraints_violated": ["route"],
                }
            cells: List[Tuple[int, int]] = []
            for cell in route:
                if (
                    not isinstance(cell, (list, tuple))
                    or len(cell) != 2
                    or any(
                        not isinstance(value, int) or isinstance(value, bool)
                        for value in cell
                    )
                ):
                    return {
                        "status": "INVALID_ARG",
                        "reason_codes": ["INVALID_ROUTE_CELL"],
                        "constraints_satisfied": [],
                        "constraints_violated": ["route"],
                    }
                row, col = int(cell[0]), int(cell[1])
                if not (0 <= row < self.instance.n and 0 <= col < self.instance.n):
                    return {
                        "status": "INVALID_ARG",
                        "reason_codes": ["ROUTE_OUT_OF_BOUNDS"],
                        "constraints_satisfied": [],
                        "constraints_violated": ["route"],
                    }
                cells.append((row, col))
            summary["route"] = {
                "cells": len(cells),
                "mean_delay_probability": probability if cells else 0.0,
                "max_delay_probability": probability if cells else 0.0,
            }

        return {
            "status": "SUCCESS",
            "cost": None,
            "route_summary": summary,
            "constraints_satisfied": ["valid_evidence"],
            "constraints_violated": [],
            "reason_codes": ["RISK_QUERY_OK"],
        }

    def inspect_twists(
        self,
        pos: Sequence[int],
        fragile_delivered: bool = False,
    ) -> Dict[str, Any]:
        r, c = int(pos[0]), int(pos[1])
        if not self.world.in_bounds(r, c):
            return {
                "status": "INVALID_ARG",
                "reason_codes": ["OUT_OF_BOUNDS"],
                "constraints_satisfied": [],
                "constraints_violated": ["in_bounds"],
            }

        extra_state = (bool(fragile_delivered),) if self.twists.extra_names else ()
        allowed_dirs = []
        blocked_dirs = []
        for a in (NORTH, EAST, SOUTH, WEST):
            dr, dc = ACTION_DELTAS[a]
            nr, nc = r + dr, c + dc
            if not self.world.in_bounds(nr, nc) or not self.world.passable[nr, nc]:
                blocked_dirs.append(ACTION_NAMES[a])
            elif self.twists.is_action_legal((r, c), a, (nr, nc), extra_state, self.world):
                allowed_dirs.append(ACTION_NAMES[a])
            else:
                blocked_dirs.append(ACTION_NAMES[a])

        return {
            "status": "SUCCESS",
            "cost": 0.0,
            "route_summary": {
                "pos": [r, c],
                "terrain_id": int(self.world.grid[r, c]),
                "allowed_directions": allowed_dirs,
                "blocked_directions": blocked_dirs,
                "active_twists": [t.name for t in self.twists.twists if t.enabled],
            },
            "constraints_satisfied": ["twist_inspection"],
            "constraints_violated": [],
            "reason_codes": ["INSPECT_OK"],
        }

    def execute(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        self.call_history.append({"tool": tool_name, "arguments": dict(arguments)})
        if tool_name == "plan_route":
            return self.plan_route(**arguments)
        if tool_name == "simulate":
            return self.simulate(**arguments)
        if tool_name == "reschedule":
            return self.reschedule(**arguments)
        if tool_name == "query_risk":
            return self.query_risk(**arguments)
        if tool_name == "inspect_twists":
            return self.inspect_twists(**arguments)
        return {
            "status": "UNKNOWN_TOOL",
            "reason_codes": [f"UNKNOWN_TOOL:{tool_name}"],
            "constraints_satisfied": [],
            "constraints_violated": ["known_tool"],
        }
