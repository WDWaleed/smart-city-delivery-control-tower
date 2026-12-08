"""Risk-aware cost overlay and route-change demonstration (P3.4).

The overlay converts exact posterior delay probabilities into the PD7 edge cost

``c_risk = c * (1 + lambda * P(delay = Delayed | evidence))``

on road cells.  Non-road terrain keeps its base cost, and blocked cells remain
impassable.  A ``RiskCorridor`` binds one evidence assignment to a set of cells,
so a primary corridor can be penalised while the rest of the city uses a
low-risk background.

The resulting cost map is accepted directly by ``delivery.api.plan``; the
planner still enforces the full directed twist state, including one-way streets
and fog partial observability.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from delivery.api import PlanResult, plan
from delivery.instance import Instance
from delivery.risk.bn import exact_query
from delivery.risk.simulator import RiskDataset
from delivery.world.grid import GridWorld


@dataclass
class RiskCorridor:
    """A named set of cells with one evidence assignment."""

    name: str
    cells: Tuple[Tuple[int, int], ...]
    evidence: Dict[str, str]
    description: str = ""


@dataclass
class RiskOverlay:
    """A risk-scaled cost map plus the probabilities that produced it."""

    instance_id: str
    cost_map: np.ndarray
    base_cost_map: np.ndarray
    delay_probabilities: np.ndarray
    background_probability: float
    corridor_probabilities: Dict[str, float]
    corridors: Tuple[RiskCorridor, ...]
    risk_lambda: float

    def summary(self) -> Dict[str, Any]:
        return {
            "instance_id": self.instance_id,
            "risk_lambda": self.risk_lambda,
            "background_probability": self.background_probability,
            "corridor_probabilities": dict(self.corridor_probabilities),
            "corridors": [
                {
                    "name": corridor.name,
                    "cells": len(corridor.cells),
                    "evidence": dict(corridor.evidence),
                    "description": corridor.description,
                }
                for corridor in self.corridors
            ],
        }


@dataclass
class RouteChangeDemo:
    """Baseline versus risk-aware plan on the same start/goals."""

    baseline_plan: PlanResult
    risk_plan: PlanResult
    baseline_cost_under_risk: float
    changed: bool
    new_cells: Tuple[Tuple[int, int], ...]
    removed_cells: Tuple[Tuple[int, int], ...]

    def summary(self) -> Dict[str, Any]:
        return {
            "baseline_cost": self.baseline_plan.cost,
            "baseline_length": self.baseline_plan.length,
            "risk_cost": self.risk_plan.cost,
            "risk_length": self.risk_plan.length,
            "baseline_cost_under_risk": self.baseline_cost_under_risk,
            "changed": self.changed,
            "new_cells": len(self.new_cells),
            "removed_cells": len(self.removed_cells),
        }


def rectangle_corridor(
    name: str,
    row_start: int,
    col_start: int,
    row_end: int,
    col_end: int,
    evidence: Mapping[str, str],
    description: str = "",
) -> RiskCorridor:
    """Builds an inclusive rectangular corridor (clipping happens later)."""
    r0, r1 = sorted((int(row_start), int(row_end)))
    c0, c1 = sorted((int(col_start), int(col_end)))
    cells = tuple(
        (row, col)
        for row in range(r0, r1 + 1)
        for col in range(c0, c1 + 1)
    )
    return RiskCorridor(
        name=str(name),
        cells=cells,
        evidence=dict(evidence),
        description=str(description),
    )


def background_evidence(dataset: RiskDataset) -> Dict[str, str]:
    """Returns the low-risk state for every root node."""
    return {
        variable: dataset.states(variable)[0]
        for variable in dataset.topological_order
        if not dataset.variables[variable].parents
    }


def build_risk_overlay(
    instance: Instance,
    model: Any,
    dataset: RiskDataset,
    corridors: Sequence[RiskCorridor],
    risk_lambda: float,
    background: Optional[Mapping[str, str]] = None,
    delay_variable: str = "delay",
    delay_state: str = "Delayed",
) -> RiskOverlay:
    """Computes the delay posterior per cell and applies the PD7 cost formula."""
    risk_lambda = float(risk_lambda)
    if not np.isfinite(risk_lambda) or risk_lambda < 0:
        raise ValueError(f"risk_lambda must be finite and non-negative, got {risk_lambda!r}")

    background_assignments = (
        dict(background) if background is not None else background_evidence(dataset)
    )
    background_result = exact_query(
        model,
        dataset,
        delay_variable,
        background_assignments,
        delay_state,
    )
    background_probability = float(background_result.estimate)

    delay_probabilities = np.full(
        (instance.n, instance.n),
        background_probability,
        dtype=np.float64,
    )
    corridor_probabilities: Dict[str, float] = {}
    for corridor in corridors:
        result = exact_query(
            model,
            dataset,
            delay_variable,
            corridor.evidence,
            delay_state,
        )
        corridor_probabilities[corridor.name] = float(result.estimate)
        for row, col in corridor.cells:
            if 0 <= row < instance.n and 0 <= col < instance.n:
                delay_probabilities[row, col] = max(
                    delay_probabilities[row, col],
                    float(result.estimate),
                )

    base_cost_map = GridWorld(instance).cost_map.copy()
    risk_cost_map = base_cost_map.copy()
    road = instance.grid == 0
    risk_cost_map[road] = base_cost_map[road] * (
        1.0 + risk_lambda * delay_probabilities[road]
    )

    passable = instance.grid >= 0
    blocked = ~passable
    risk_cost_map[blocked] = np.inf
    if np.any(~np.isfinite(risk_cost_map[passable])):
        raise ValueError("risk cost map produced a non-finite passable cost")
    if np.any(risk_cost_map[passable] <= 0.0):
        raise ValueError("risk cost map produced a non-positive passable cost")

    return RiskOverlay(
        instance_id=instance.id,
        cost_map=risk_cost_map,
        base_cost_map=base_cost_map,
        delay_probabilities=delay_probabilities,
        background_probability=background_probability,
        corridor_probabilities=corridor_probabilities,
        corridors=tuple(corridors),
        risk_lambda=risk_lambda,
    )


def trajectory_cost(
    trajectory: Sequence[Tuple[int, int]],
    cost_map: np.ndarray,
) -> float:
    """Sums entering costs along a trajectory (the start cell is free)."""
    if len(trajectory) < 2:
        return 0.0
    return float(sum(float(cost_map[row, col]) for row, col in trajectory[1:]))


def demonstrate_route_change(
    instance: Instance,
    overlay: RiskOverlay,
    start: Optional[Iterable[int]] = None,
    goals: Optional[Iterable[Iterable[int]]] = None,
) -> RouteChangeDemo:
    """Plans the same delivery with base and risk-aware costs."""
    start_cell = tuple(start) if start is not None else instance.start
    goal_cells = (
        [tuple(goal) for goal in goals]
        if goals is not None
        else list(instance.delivery_stops)
    )

    baseline = plan(start_cell, goal_cells, instance=instance)
    risk = plan(start_cell, goal_cells, instance=instance, cost_map=overlay.cost_map)
    if not baseline.success or not risk.success:
        raise RuntimeError(
            "route-change demonstration failed to plan: "
            f"baseline={baseline.status.value}, risk={risk.status.value}"
        )
    assert baseline.trajectory is not None and risk.trajectory is not None

    baseline_set = set(baseline.trajectory)
    risk_set = set(risk.trajectory)
    new_cells = tuple(cell for cell in risk.trajectory if cell not in baseline_set)
    removed_cells = tuple(cell for cell in baseline.trajectory if cell not in risk_set)
    baseline_cost_under_risk = trajectory_cost(baseline.trajectory, overlay.cost_map)

    return RouteChangeDemo(
        baseline_plan=baseline,
        risk_plan=risk,
        baseline_cost_under_risk=baseline_cost_under_risk,
        changed=baseline.trajectory != risk.trajectory,
        new_cells=new_cells,
        removed_cells=removed_cells,
    )
