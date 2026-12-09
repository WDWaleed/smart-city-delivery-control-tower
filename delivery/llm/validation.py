"""Schema and Semantic Argument Validation Layer (§7.6, M8.5).

Blocks invalid, out-of-bounds, unknown, or contradictory tool arguments before
they can reach DispatcherToolbox (planner/simulator side effects), returning
machine-readable error feedback for bounded self-repair (<= 2 attempts).
"""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional, Tuple

from delivery.control_tower.disruptions import DISRUPTION_TYPES
from delivery.instance import Instance, ProjectExtension, get_canonical_instance, get_canonical_project_instance
from delivery.llm.tools import (
    ACTION_BY_NAME,
    TERRAIN_ID_BY_NAME,
    VALID_ALGORITHMS,
    VALID_HEURISTICS,
    VALID_RISK_VARIABLES,
    normalise_risk_evidence,
    risk_variable_states,
)


class ArgumentValidator:
    """Validates LLM tool calls against schema and instance semantics."""

    def __init__(
        self,
        instance: Optional[Instance] = None,
        project: Optional[ProjectExtension] = None,
    ):
        self.instance = instance or get_canonical_instance()
        if project is None:
            _, project = get_canonical_project_instance()
        self.project = project
        self.interventions: int = 0
        self.intervention_log: List[Dict[str, Any]] = []

    def reset(self) -> None:
        self.interventions = 0
        self.intervention_log.clear()

    def _reject(self, tool_name: str, code: str, message: str) -> str:
        self.interventions += 1
        self.intervention_log.append({
            "tool": tool_name,
            "code": code,
            "message": message,
        })
        return json.dumps({"code": code, "message": message, "tool": tool_name})

    def validate(self, tool_name: str, args: Dict[str, Any]) -> Optional[str]:
        """Returns None if valid, or a machine-readable JSON error string if invalid."""
        if not isinstance(args, dict):
            return self._reject(tool_name, "INVALID_SCHEMA", "Tool arguments must be a JSON object.")

        if tool_name == "plan_route":
            return self._validate_plan_route(args)
        if tool_name == "simulate":
            return self._validate_simulate(args)
        if tool_name == "reschedule":
            return self._validate_reschedule(args)
        if tool_name == "query_risk":
            return self._validate_query_risk(args)
        if tool_name == "inspect_twists":
            return self._validate_inspect_twists(args)
        return self._reject(tool_name, "UNKNOWN_TOOL", f"Unknown tool '{tool_name}'.")

    def _validate_plan_route(self, args: Dict[str, Any]) -> Optional[str]:
        algo = str(args.get("algorithm", "")).lower()
        if algo not in VALID_ALGORITHMS:
            return self._reject(
                "plan_route",
                "INVALID_ALGORITHM",
                f"Unknown algorithm '{algo}'. Allowed: {sorted(VALID_ALGORITHMS)}.",
            )

        heur = str(args.get("heuristic", "own")).lower()
        if heur not in VALID_HEURISTICS:
            return self._reject(
                "plan_route",
                "INVALID_HEURISTIC",
                f"Unknown heuristic '{heur}'. Allowed: {sorted(VALID_HEURISTICS)}.",
            )

        c = args.get("constraints") or {}
        if not isinstance(c, dict):
            return self._reject("plan_route", "INVALID_CONSTRAINTS", "'constraints' must be an object.")
        return self._validate_route_constraints("plan_route", c)

    def _validate_route_constraints(
        self,
        tool_name: str,
        c: Dict[str, Any],
    ) -> Optional[str]:
        """Validates routing constraints shared by plan_route and simulate."""
        # avoid_terrains
        avoid = c.get("avoid_terrains") or []
        if not isinstance(avoid, list):
            return self._reject(tool_name, "INVALID_TERRAIN", "'avoid_terrains' must be a list.")
        avoid_norm = set()
        for t in avoid:
            t_low = str(t).lower()
            if t_low not in TERRAIN_ID_BY_NAME:
                return self._reject(
                    tool_name,
                    "UNKNOWN_TERRAIN",
                    f"Unknown terrain '{t}'. Valid terrains: {sorted(TERRAIN_ID_BY_NAME.keys())}.",
                )
            avoid_norm.add(t_low)
        if len(avoid_norm) == len(TERRAIN_ID_BY_NAME):
            return self._reject(
                tool_name,
                "CONTRADICTORY_TERRAINS",
                "Cannot avoid all 4 passable terrains simultaneously.",
            )

        # target_stops
        num_stops = len(self.instance.delivery_stops)
        target_stops = c.get("target_stops")
        if target_stops is not None:
            if not isinstance(target_stops, list) or len(target_stops) == 0:
                return self._reject(tool_name, "INVALID_STOPS", "'target_stops' must be a non-empty list.")
            for idx in target_stops:
                if not isinstance(idx, int) or isinstance(idx, bool) or not (0 <= idx < num_stops):
                    return self._reject(
                        tool_name,
                        "UNKNOWN_STOP_ID",
                        f"Stop ID {idx!r} out of range [0, {num_stops - 1}].",
                    )

        # stop_order (route ordering)
        stop_order = c.get("stop_order")
        if stop_order is not None:
            if not isinstance(stop_order, list):
                return self._reject(tool_name, "INVALID_STOP_ORDER", "'stop_order' must be a list of stop IDs.")
            allowed_stops = set(target_stops) if target_stops is not None else set(range(num_stops))
            seen_order = set()
            for idx in stop_order:
                if not isinstance(idx, int) or isinstance(idx, bool) or not (0 <= idx < num_stops):
                    return self._reject(
                        tool_name,
                        "UNKNOWN_STOP_ID",
                        f"Stop ID {idx!r} out of range [0, {num_stops - 1}].",
                    )
                if idx in seen_order:
                    return self._reject(
                        tool_name,
                        "DUPLICATE_STOP_ORDER",
                        f"Stop ID {idx} appears more than once in 'stop_order'.",
                    )
                if idx not in allowed_stops:
                    return self._reject(
                        tool_name,
                        "CONTRADICTORY_STOP_ORDER",
                        f"Stop {idx} is in 'stop_order' but not in 'target_stops' {sorted(allowed_stops)}.",
                    )
                seen_order.add(idx)

        # forbidden_cells
        forbidden = c.get("forbidden_cells") or []
        if not isinstance(forbidden, list):
            return self._reject(tool_name, "INVALID_CELLS", "'forbidden_cells' must be a list.")
        forbidden_set = set()
        for cell in forbidden:
            if not isinstance(cell, (list, tuple)) or len(cell) != 2:
                return self._reject(tool_name, "INVALID_CELL_FORMAT", f"Invalid cell {cell!r}; expected [r, c].")
            r, col = cell[0], cell[1]
            if not (isinstance(r, int) and isinstance(col, int)) or isinstance(r, bool) or isinstance(col, bool):
                return self._reject(tool_name, "INVALID_CELL_TYPE", f"Cell coordinates {cell!r} must be integers.")
            if not (0 <= r < self.instance.n and 0 <= col < self.instance.n):
                return self._reject(
                    tool_name,
                    "CELL_OUT_OF_BOUNDS",
                    f"Cell {(r, col)} out of bounds for {self.instance.n}x{self.instance.n} grid.",
                )
            forbidden_set.add((r, col))

        # Contradiction check: forbidding start depot or requested stop
        if self.instance.start in forbidden_set:
            return self._reject(
                tool_name,
                "CONTRADICTORY_START_FORBIDDEN",
                f"Cannot forbid start depot {self.instance.start}.",
            )
        check_indices = target_stops if target_stops is not None else list(range(num_stops))
        for idx in check_indices:
            if self.instance.delivery_stops[idx] in forbidden_set:
                return self._reject(
                    tool_name,
                    "CONTRADICTORY_STOP_FORBIDDEN",
                    f"Cannot forbid requested Stop {idx} at {self.instance.delivery_stops[idx]}.",
                )

        # max_cost
        if "max_cost" in c and c["max_cost"] is not None:
            try:
                mc = float(c["max_cost"])
            except (TypeError, ValueError):
                return self._reject(tool_name, "INVALID_MAX_COST", "'max_cost' must be numeric.")
            if mc <= 0.0:
                return self._reject(tool_name, "NONPOSITIVE_MAX_COST", f"'max_cost' must be > 0, got {mc}.")

        return None

    def _validate_simulate(self, args: Dict[str, Any]) -> Optional[str]:
        plan = args.get("plan")
        if not isinstance(plan, list) or len(plan) == 0:
            return self._reject("simulate", "INVALID_PLAN", "'plan' must be a non-empty list of actions.")
        for act in plan:
            if isinstance(act, int) and not isinstance(act, bool):
                if not (0 <= act <= 4):
                    return self._reject("simulate", "INVALID_ACTION_CODE", f"Action code {act} out of range 0..4.")
            elif isinstance(act, str):
                if act.upper() not in ACTION_BY_NAME:
                    return self._reject("simulate", "INVALID_ACTION_NAME", f"Unknown action '{act}'.")
            else:
                return self._reject("simulate", "INVALID_ACTION_TYPE", f"Invalid action type {type(act).__name__}.")

        if "slip_p" in args and args["slip_p"] is not None:
            try:
                sp = float(args["slip_p"])
            except (TypeError, ValueError):
                return self._reject("simulate", "INVALID_SLIP_P", "'slip_p' must be numeric.")
            if not (0.0 <= sp <= 1.0):
                return self._reject("simulate", "SLIP_OUT_OF_RANGE", f"'slip_p' must be in [0.0, 1.0], got {sp}.")

        constraints = args.get("constraints")
        if constraints is not None:
            if not isinstance(constraints, dict):
                return self._reject("simulate", "INVALID_CONSTRAINTS", "'constraints' must be an object.")
            error = self._validate_route_constraints("simulate", constraints)
            if error is not None:
                return error

        return None

    def _validate_reschedule(self, args: Dict[str, Any]) -> Optional[str]:
        horizon = int(self.project.horizon_slots)
        fleet = int(self.project.fleet_size)

        current_slot = args.get("current_slot", 0)
        if (
            not isinstance(current_slot, int)
            or isinstance(current_slot, bool)
            or not (0 <= current_slot < horizon)
        ):
            return self._reject(
                "reschedule",
                "INVALID_CURRENT_SLOT",
                f"'current_slot' must be an integer in [0, {horizon - 1}], got {current_slot!r}.",
            )

        disruptions = args.get("disruptions") or []
        if not isinstance(disruptions, list):
            return self._reject("reschedule", "INVALID_DISRUPTIONS", "'disruptions' must be a list.")
        broken_vehicles = set()
        outage_slots = set()
        for index, event in enumerate(disruptions):
            if not isinstance(event, dict):
                return self._reject(
                    "reschedule",
                    "INVALID_DISRUPTION",
                    f"Disruption #{index} must be an object with slot/type/target.",
                )
            slot = event.get("slot")
            kind = event.get("type")
            target = event.get("target")
            if (
                not isinstance(slot, int)
                or isinstance(slot, bool)
                or not (0 <= slot < horizon)
            ):
                return self._reject(
                    "reschedule",
                    "INVALID_DISRUPTION_SLOT",
                    f"Disruption #{index} slot must be an integer in [0, {horizon - 1}].",
                )
            if kind not in DISRUPTION_TYPES:
                return self._reject(
                    "reschedule",
                    "UNKNOWN_DISRUPTION_TYPE",
                    f"Disruption #{index} type {kind!r} is unknown; allowed: {list(DISRUPTION_TYPES)}.",
                )
            if not isinstance(target, int) or isinstance(target, bool):
                return self._reject(
                    "reschedule",
                    "INVALID_DISRUPTION_TARGET",
                    f"Disruption #{index} target must be an integer.",
                )
            if kind == "vehicle_breakdown":
                if not (0 <= target < fleet):
                    return self._reject(
                        "reschedule",
                        "UNKNOWN_VEHICLE",
                        f"Vehicle {target} out of range [0, {fleet - 1}].",
                    )
                broken_vehicles.add(target)
            elif kind == "road_closure":
                if not (0 <= target <= 3):
                    return self._reject(
                        "reschedule",
                        "UNKNOWN_ROAD_SEGMENT",
                        f"Road segment {target} out of range [0, 3].",
                    )
            elif kind == "depot_outage":
                if not (1 <= target <= horizon):
                    return self._reject(
                        "reschedule",
                        "INVALID_DISRUPTION_TARGET",
                        f"Depot outage length must be in [1, {horizon}], got {target}.",
                    )
                outage_slots.update(range(slot, min(horizon, slot + target)))
            elif kind in ("rush_parcel", "rival_swarm"):
                if not (1 <= target <= 10):
                    return self._reject(
                        "reschedule",
                        "INVALID_DISRUPTION_TARGET",
                        f"{kind} target must be in [1, 10], got {target}.",
                    )

        parcels = args.get("parcels")
        parcel_windows: List[Tuple[int, int]] = []
        if parcels is not None:
            if not isinstance(parcels, list) or len(parcels) == 0:
                return self._reject("reschedule", "INVALID_PARCELS", "'parcels' must be a non-empty list when provided.")
            allowed_classes = {"standard"} | set(self.project.special_parcel_classes)
            seen_ids = set()
            for index, parcel in enumerate(parcels):
                if not isinstance(parcel, dict):
                    return self._reject(
                        "reschedule",
                        "INVALID_PARCEL",
                        f"Parcel #{index} must be an object.",
                    )
                parcel_id = parcel.get("parcel_id")
                if (
                    not isinstance(parcel_id, int)
                    or isinstance(parcel_id, bool)
                    or parcel_id < 0
                ):
                    return self._reject(
                        "reschedule",
                        "INVALID_PARCEL_ID",
                        f"Parcel #{index} id must be a non-negative integer.",
                    )
                if parcel_id in seen_ids:
                    return self._reject(
                        "reschedule",
                        "DUPLICATE_PARCEL_ID",
                        f"Parcel id {parcel_id} appears more than once.",
                    )
                seen_ids.add(parcel_id)

                destination = parcel.get("destination")
                if (
                    not isinstance(destination, (list, tuple))
                    or len(destination) != 2
                    or any(
                        not isinstance(value, int) or isinstance(value, bool)
                        for value in destination
                    )
                ):
                    return self._reject(
                        "reschedule",
                        "INVALID_PARCEL_DESTINATION",
                        f"Parcel {parcel_id} destination must be [r, c].",
                    )
                row, col = int(destination[0]), int(destination[1])
                if not (0 <= row < self.instance.n and 0 <= col < self.instance.n):
                    return self._reject(
                        "reschedule",
                        "PARCEL_OUT_OF_BOUNDS",
                        f"Parcel {parcel_id} destination {(row, col)} is out of bounds.",
                    )
                if self.instance.grid[row, col] < 0:
                    return self._reject(
                        "reschedule",
                        "PARCEL_ON_OBSTACLE",
                        f"Parcel {parcel_id} destination {(row, col)} is blocked.",
                    )

                parcel_class = parcel.get("parcel_class")
                if parcel_class not in allowed_classes:
                    return self._reject(
                        "reschedule",
                        "UNKNOWN_PARCEL_CLASS",
                        f"Parcel {parcel_id} class {parcel_class!r} is not in {sorted(allowed_classes)}.",
                    )

                window = parcel.get("window")
                if (
                    not isinstance(window, (list, tuple))
                    or len(window) != 2
                    or any(
                        not isinstance(value, int) or isinstance(value, bool)
                        for value in window
                    )
                ):
                    return self._reject(
                        "reschedule",
                        "INVALID_PARCEL_WINDOW",
                        f"Parcel {parcel_id} window must be [start, end].",
                    )
                start, end = int(window[0]), int(window[1])
                if not (0 <= start <= end < horizon):
                    return self._reject(
                        "reschedule",
                        "INVALID_PARCEL_WINDOW",
                        f"Parcel {parcel_id} window ({start}, {end}) is outside [0, {horizon - 1}].",
                    )
                parcel_windows.append((start, end))

        unavailable = args.get("unavailable_vehicles") or []
        if not isinstance(unavailable, list):
            return self._reject(
                "reschedule",
                "INVALID_VEHICLES",
                "'unavailable_vehicles' must be a list of vehicle IDs.",
            )
        unavailable_set = set(broken_vehicles)
        for vehicle in unavailable:
            if (
                not isinstance(vehicle, int)
                or isinstance(vehicle, bool)
                or not (0 <= vehicle < fleet)
            ):
                return self._reject(
                    "reschedule",
                    "UNKNOWN_VEHICLE",
                    f"Vehicle {vehicle!r} out of range [0, {fleet - 1}].",
                )
            unavailable_set.add(vehicle)
        if len(unavailable_set) >= fleet:
            return self._reject(
                "reschedule",
                "ALL_VEHICLES_UNAVAILABLE",
                "At least one vehicle must remain available for rescheduling.",
            )

        forbidden = args.get("forbidden_slots") or []
        if not isinstance(forbidden, list):
            return self._reject(
                "reschedule",
                "INVALID_FORBIDDEN_SLOTS",
                "'forbidden_slots' must be a list of slot indices.",
            )
        forbidden_set = set(outage_slots) | set(range(0, current_slot))
        for slot in forbidden:
            if (
                not isinstance(slot, int)
                or isinstance(slot, bool)
                or not (0 <= slot < horizon)
            ):
                return self._reject(
                    "reschedule",
                    "INVALID_FORBIDDEN_SLOT",
                    f"Slot {slot!r} out of range [0, {horizon - 1}].",
                )
            forbidden_set.add(slot)
        if len(forbidden_set) >= horizon:
            return self._reject(
                "reschedule",
                "ALL_SLOTS_FORBIDDEN",
                "Every slot is forbidden; no feasible schedule can exist.",
            )

        if parcel_windows and all(end < current_slot for _, end in parcel_windows):
            return self._reject(
                "reschedule",
                "NO_SCHEDULABLE_PARCELS",
                f"Every parcel window ends before current_slot={current_slot}.",
            )

        if "seed" in args and args["seed"] is not None:
            if not isinstance(args["seed"], int) or isinstance(args["seed"], bool):
                return self._reject("reschedule", "INVALID_SEED", "'seed' must be an integer.")
        return None

    def _validate_query_risk(self, args: Dict[str, Any]) -> Optional[str]:
        evidence = args.get("evidence")
        if not isinstance(evidence, dict):
            return self._reject(
                "query_risk",
                "INVALID_EVIDENCE",
                "'evidence' must be an object mapping risk variables to states.",
            )

        variable = str(args.get("variable", "delay")).strip().lower()
        if variable not in VALID_RISK_VARIABLES:
            return self._reject(
                "query_risk",
                "UNKNOWN_RISK_VARIABLE",
                f"Risk variable {variable!r} is unknown; allowed: {sorted(VALID_RISK_VARIABLES)}.",
            )

        states_by_variable = risk_variable_states(self.project)
        normalised, error = normalise_risk_evidence(evidence, states_by_variable)
        if error is not None:
            code = "UNKNOWN_RISK_EVIDENCE" if "variable" in error else "UNKNOWN_RISK_STATE"
            return self._reject("query_risk", code, error)
        if variable in normalised:
            return self._reject(
                "query_risk",
                "CONTRADICTORY_QUERY_EVIDENCE",
                f"Cannot query {variable!r} while observing it as {normalised[variable]!r}.",
            )

        corridor = args.get("corridor")
        if corridor is not None:
            if (
                not isinstance(corridor, (list, tuple))
                or len(corridor) != 4
                or any(
                    not isinstance(value, int) or isinstance(value, bool)
                    for value in corridor
                )
            ):
                return self._reject(
                    "query_risk",
                    "INVALID_CORRIDOR",
                    "'corridor' must be [r0, c0, r1, c1].",
                )
            r0, c0, r1, c1 = (int(value) for value in corridor)
            if not (
                0 <= min(r0, r1) <= max(r0, r1) < self.instance.n
                and 0 <= min(c0, c1) <= max(c0, c1) < self.instance.n
            ):
                return self._reject(
                    "query_risk",
                    "CORRIDOR_OUT_OF_BOUNDS",
                    f"Corridor {corridor!r} is outside the {self.instance.n}x{self.instance.n} grid.",
                )

        route = args.get("route")
        if route is not None:
            if not isinstance(route, list) or len(route) == 0:
                return self._reject(
                    "query_risk",
                    "INVALID_ROUTE",
                    "'route' must be a non-empty list of [r, c] cells.",
                )
            for cell in route:
                if (
                    not isinstance(cell, (list, tuple))
                    or len(cell) != 2
                    or any(
                        not isinstance(value, int) or isinstance(value, bool)
                        for value in cell
                    )
                ):
                    return self._reject(
                        "query_risk",
                        "INVALID_ROUTE_CELL",
                        f"Route cell {cell!r} must be [r, c].",
                    )
                row, col = int(cell[0]), int(cell[1])
                if not (0 <= row < self.instance.n and 0 <= col < self.instance.n):
                    return self._reject(
                        "query_risk",
                        "ROUTE_OUT_OF_BOUNDS",
                        f"Route cell {(row, col)} is out of bounds.",
                    )
        return None

    def _validate_inspect_twists(self, args: Dict[str, Any]) -> Optional[str]:
        pos = args.get("pos")
        if not isinstance(pos, (list, tuple)) or len(pos) != 2:
            return self._reject("inspect_twists", "INVALID_POS", "'pos' must be [r, c].")
        r, c = pos[0], pos[1]
        if not (isinstance(r, int) and isinstance(c, int)) or isinstance(r, bool) or isinstance(c, bool):
            return self._reject("inspect_twists", "INVALID_POS_TYPE", "'pos' coordinates must be integers.")
        if not (0 <= r < self.instance.n and 0 <= c < self.instance.n):
            return self._reject(
                "inspect_twists",
                "POS_OUT_OF_BOUNDS",
                f"Position {(r, c)} out of bounds for {self.instance.n}x{self.instance.n} grid.",
            )
        return None

    def __call__(self, tool_name: str, args: Dict[str, Any]) -> Optional[str]:
        return self.validate(tool_name, args)
