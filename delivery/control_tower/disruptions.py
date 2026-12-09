"""Deterministic disruption handlers for the integrated Control Tower loop (P4.1).

The instructor script emits exactly three disruption triggers per project
instance (``project_extension["disruptions"]``).  Each trigger has the shape::

    {"slot": int, "type": str, "target": int}

and the five possible types are:

- ``road_closure``: ``target`` is a road-segment index (0..3);
- ``vehicle_breakdown``: ``target`` is a vehicle index;
- ``rush_parcel``: ``target`` is the number of extra parcels;
- ``depot_outage``: ``target`` is the number of slots the depot is closed;
- ``rival_swarm``: ``target`` is the number of additional rival agents.

Handlers are pure with respect to the OEL instance: they update an explicit
:class:`DisruptionState` and return a serializable record.  The daily loop owns
the resulting schedule and calls ``reschedule`` after applying every trigger.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np

from delivery.csp.model import Parcel, _strongly_connected_cells
from delivery.instance import Instance, ProjectExtension

Cell = Tuple[int, int]

DISRUPTION_TYPES: Tuple[str, ...] = (
    "road_closure",
    "vehicle_breakdown",
    "rush_parcel",
    "depot_outage",
    "rival_swarm",
)

# Neighbour order used to grow a road segment deterministically.
_NEIGHBOUR_ORDER: Tuple[Cell, ...] = ((0, 1), (1, 0), (0, -1), (-1, 0))


@dataclass(frozen=True)
class DisruptionEvent:
    """A validated disruption trigger from the project extension."""

    slot: int
    type: str
    target: int

    def to_dict(self) -> Dict[str, Any]:
        return {"slot": self.slot, "type": self.type, "target": self.target}


@dataclass
class DisruptionState:
    """Mutable effects accumulated across a simulated day."""

    blocked_cells: Set[Cell] = field(default_factory=set)
    forbidden_slots: Set[int] = field(default_factory=set)
    unavailable_vehicles: Set[int] = field(default_factory=set)
    new_parcels: List[Parcel] = field(default_factory=list)
    extra_rivals: List[Dict[str, Any]] = field(default_factory=list)
    records: List[Dict[str, Any]] = field(default_factory=list)
    next_parcel_id: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "blocked_cells": sorted([list(cell) for cell in self.blocked_cells]),
            "forbidden_slots": sorted(self.forbidden_slots),
            "unavailable_vehicles": sorted(self.unavailable_vehicles),
            "new_parcels": [
                {
                    "parcel_id": p.parcel_id,
                    "destination": list(p.destination),
                    "parcel_class": p.parcel_class,
                    "window": list(p.window),
                }
                for p in self.new_parcels
            ],
            "extra_rivals": [dict(rival) for rival in self.extra_rivals],
            "records": [dict(record) for record in self.records],
        }


def parse_disruptions(
    project: ProjectExtension,
    *,
    horizon_slots: Optional[int] = None,
) -> List[DisruptionEvent]:
    """Validates and returns the project disruption triggers sorted by slot."""
    horizon = int(horizon_slots if horizon_slots is not None else project.horizon_slots)
    events: List[DisruptionEvent] = []
    seen_slots: Set[int] = set()
    for index, raw in enumerate(project.disruptions):
        if not isinstance(raw, dict):
            raise ValueError(f"disruption #{index} must be an object, got {raw!r}")
        try:
            slot = int(raw["slot"])
            kind = str(raw["type"])
            target = int(raw["target"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"malformed disruption #{index}: {raw!r}") from exc

        if kind not in DISRUPTION_TYPES:
            raise ValueError(
                f"disruption #{index} has unknown type {kind!r}; "
                f"allowed: {list(DISRUPTION_TYPES)}"
            )
        if not (0 <= slot < horizon):
            raise ValueError(
                f"disruption #{index} slot {slot} is outside 0..{horizon - 1}"
            )
        if target < 0:
            raise ValueError(f"disruption #{index} target must be non-negative")
        if kind == "vehicle_breakdown" and target >= int(project.fleet_size):
            raise ValueError(
                f"vehicle_breakdown target {target} is outside "
                f"0..{int(project.fleet_size) - 1}"
            )
        if slot in seen_slots:
            # The instructor script samples distinct slots; rejecting duplicates
            # keeps the event log unambiguous if a hand-edited project file is used.
            raise ValueError(f"duplicate disruption slot {slot}")
        seen_slots.add(slot)
        events.append(DisruptionEvent(slot=slot, type=kind, target=target))

    return sorted(events, key=lambda event: (event.slot, event.type, event.target))


def _reachable_cells(
    instance: Instance,
    blocked: Set[Cell],
) -> Set[Cell]:
    """Undirected flood fill over passable cells excluding ``blocked``."""
    start = tuple(instance.start)
    if start in blocked:
        return set()
    seen: Set[Cell] = {start}
    stack: List[Cell] = [start]
    n = instance.n
    while stack:
        r, c = stack.pop()
        for dr, dc in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            nr, nc = r + dr, c + dc
            if not (0 <= nr < n and 0 <= nc < n):
                continue
            cell = (nr, nc)
            if cell in seen or cell in blocked:
                continue
            if instance.grid[nr, nc] < 0:
                continue
            seen.add(cell)
            stack.append(cell)
    return seen


def _protected_destinations(
    instance: Instance,
    active_parcels: Iterable[Parcel],
) -> Set[Cell]:
    protected = {tuple(instance.start)}
    protected.update(tuple(cell) for cell in instance.delivery_stops)
    protected.update(tuple(parcel.destination) for parcel in active_parcels)
    return protected


def road_segment_cells(
    instance: Instance,
    target: int,
    *,
    protected: Iterable[Cell] = (),
) -> Tuple[Cell, ...]:
    """Maps a road-segment index to a deterministic, safe-to-close cell set.

    The depot's strongly-connected component is partitioned into four
    deterministic segments.  The chosen segment starts at an evenly spaced
    road cell and grows by one road neighbour.  A candidate is accepted only
    when every protected destination (depot, delivery stops, and the
    destinations of currently active parcels) remains reachable, so a closure
    never silently strands an undelivered parcel.
    """
    protected_cells = {tuple(cell) for cell in protected}
    protected_cells.add(tuple(instance.start))

    component = sorted(_strongly_connected_cells(instance))
    road_candidates = [
        cell
        for cell in component
        if instance.grid[cell] >= 0
        and int(instance.grid[cell]) == 0
        and cell not in protected_cells
    ]
    if not road_candidates:
        road_candidates = [
            cell for cell in component if cell not in protected_cells
        ]
    if not road_candidates:
        return ()

    segment_index = int(target) % 4
    anchor_index = min(
        (segment_index * len(road_candidates)) // 4,
        len(road_candidates) - 1,
    )
    anchor = road_candidates[anchor_index]

    candidate_segments: List[Tuple[Cell, ...]] = []
    for dr, dc in _NEIGHBOUR_ORDER:
        neighbour = (anchor[0] + dr, anchor[1] + dc)
        if neighbour in road_candidates:
            candidate_segments.append((anchor, neighbour))
            break
    candidate_segments.append((anchor,))

    for segment in candidate_segments:
        blocked = set(segment)
        reachable = _reachable_cells(instance, blocked)
        if protected_cells <= reachable:
            return segment
    return ()


def _rush_parcel_destinations(
    instance: Instance,
    count: int,
    *,
    blocked: Set[Cell],
    seed: int,
) -> List[Cell]:
    """Samples deterministic rush-parcel destinations from the depot component."""
    rng = np.random.default_rng(seed & 0xFFFFFFFF)
    component = sorted(_strongly_connected_cells(instance))
    depot = tuple(instance.start)
    candidates = [
        cell
        for cell in component
        if cell != depot and cell not in blocked and instance.grid[cell] >= 0
    ]
    if not candidates:
        raise ValueError("no reachable destination available for rush parcels")
    indices = rng.integers(0, len(candidates), size=count)
    return [candidates[int(index)] for index in indices]


def _spawn_swarm_rivals(
    instance: Instance,
    count: int,
    *,
    vehicle_positions: Dict[int, Cell],
    blocked: Set[Cell],
    slot: int,
    seed: int,
) -> List[Dict[str, Any]]:
    """Spawns ``count`` deterministic rivals near the active fleet."""
    rng = np.random.default_rng(seed & 0xFFFFFFFF)
    n = instance.n
    anchors = sorted(vehicle_positions.values()) or [tuple(instance.start)]
    kinds = ("chaser", "blocker", "interceptor")
    rivals: List[Dict[str, Any]] = []
    for index in range(max(1, int(count))):
        anchor = anchors[index % len(anchors)]
        chosen: Optional[Cell] = None
        for radius in (2, 3, 4, 6, 8):
            candidates = [
                (anchor[0] + dr, anchor[1] + dc)
                for dr in range(-radius, radius + 1)
                for dc in range(-radius, radius + 1)
                if max(abs(dr), abs(dc)) == radius
                and 0 <= anchor[0] + dr < n
                and 0 <= anchor[1] + dc < n
                and instance.grid[anchor[0] + dr, anchor[1] + dc] >= 0
                and (anchor[0] + dr, anchor[1] + dc) not in blocked
            ]
            if candidates:
                chosen = candidates[int(rng.integers(0, len(candidates)))]
                break
        if chosen is None:
            chosen = tuple(instance.start)
        rivals.append(
            {
                "kind": kinds[index % len(kinds)],
                "pos": [int(chosen[0]), int(chosen[1])],
                "spawned_slot": int(slot),
                "source": "rival_swarm",
            }
        )
    return rivals


def apply_disruption(
    event: DisruptionEvent,
    state: DisruptionState,
    instance: Instance,
    project: ProjectExtension,
    *,
    current_slot: Optional[int] = None,
    active_parcels: Sequence[Parcel] = (),
    vehicle_positions: Optional[Dict[int, Cell]] = None,
) -> Dict[str, Any]:
    """Applies one disruption trigger and appends its record to ``state``.

    The function mutates ``state`` only.  The caller is responsible for
    rebuilding the working city grid from ``state.blocked_cells`` and for
    invoking the rescheduler after all events at the slot have been applied.
    """
    slot = int(event.slot if current_slot is None else current_slot)
    kind = event.type
    target = int(event.target)
    positions = {
        int(vehicle): (int(cell[0]), int(cell[1]))
        for vehicle, cell in (vehicle_positions or {}).items()
    }
    protected = _protected_destinations(instance, active_parcels)

    if kind == "road_closure":
        cells = road_segment_cells(instance, target, protected=protected)
        if not cells:
            # Honest fallback: record the trigger as a no-op rather than
            # disconnecting the city or blocking a parcel destination.
            record = {
                "slot": slot,
                "type": kind,
                "target": target,
                "description": "road closure skipped (no safe road segment)",
                "details": {"blocked_cells": []},
            }
        else:
            state.blocked_cells.update(cells)
            record = {
                "slot": slot,
                "type": kind,
                "target": target,
                "description": (
                    f"road segment {target} closed at "
                    f"{[list(cell) for cell in cells]}"
                ),
                "details": {"blocked_cells": [list(cell) for cell in cells]},
            }

    elif kind == "vehicle_breakdown":
        vehicle = target % int(project.fleet_size)
        state.unavailable_vehicles.add(vehicle)
        record = {
            "slot": slot,
            "type": kind,
            "target": target,
            "description": f"vehicle {vehicle} unavailable for the rest of the day",
            "details": {"vehicle": vehicle},
        }

    elif kind == "rush_parcel":
        count = max(1, target)
        destinations = _rush_parcel_destinations(
            instance,
            count,
            blocked=state.blocked_cells,
            seed=int(instance.seed) ^ (slot * 7919) ^ (count * 104729),
        )
        classes = ["standard"] + [
            parcel_class
            for parcel_class in project.special_parcel_classes
            if parcel_class != "standard"
        ]
        width = max(1, int(project.time_window_width_slots))
        window_start = min(int(slot), int(project.horizon_slots) - 1)
        window_end = min(
            int(project.horizon_slots) - 1,
            window_start + width - 1,
        )
        created: List[Parcel] = []
        next_id = int(state.next_parcel_id)
        for index, destination in enumerate(destinations):
            parcel = Parcel(
                parcel_id=next_id,
                destination=tuple(destination),
                parcel_class=classes[index % len(classes)],
                window_start=window_start,
                window_end=window_end,
            )
            next_id += 1
            state.new_parcels.append(parcel)
            created.append(parcel)
        state.next_parcel_id = next_id
        record = {
            "slot": slot,
            "type": kind,
            "target": target,
            "description": (
                f"{len(created)} rush parcel(s) injected at slot {slot} "
                f"with window ({window_start}, {window_end})"
            ),
            "details": {
                "parcels": [
                    {
                        "parcel_id": p.parcel_id,
                        "destination": list(p.destination),
                        "parcel_class": p.parcel_class,
                        "window": list(p.window),
                    }
                    for p in created
                ]
            },
        }

    elif kind == "depot_outage":
        outage = max(1, target)
        slots = sorted(
            {
                int(s)
                for s in range(slot, min(int(project.horizon_slots), slot + outage))
            }
        )
        state.forbidden_slots.update(slots)
        record = {
            "slot": slot,
            "type": kind,
            "target": target,
            "description": f"depot closed for slots {slots}",
            "details": {"forbidden_slots": slots},
        }

    elif kind == "rival_swarm":
        rivals = _spawn_swarm_rivals(
            instance,
            max(1, target),
            vehicle_positions=positions,
            blocked=state.blocked_cells,
            slot=slot,
            seed=int(instance.seed) ^ (slot * 15485863) ^ (target * 32452843),
        )
        state.extra_rivals.extend(rivals)
        record = {
            "slot": slot,
            "type": kind,
            "target": target,
            "description": f"{len(rivals)} rival(s) joined the swarm",
            "details": {"rivals": [dict(rival) for rival in rivals]},
        }

    else:  # pragma: no cover - parse_disruptions rejects unknown types
        raise ValueError(f"unknown disruption type {kind!r}")

    state.records.append(record)
    return record
