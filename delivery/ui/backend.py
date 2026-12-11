"""UI Backend Helpers, Configuration Hashing, and Map Rendering (§7.7, M10.1–M10.3).

All UI actions route through the exact same validated backend modules as the CLI
(delivery.overrides, delivery.search, delivery.sim, delivery.game, delivery.llm).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from delivery import api
from delivery.agents.hybrid import HybridAgent
from delivery.control_tower.disruptions import (
    DISRUPTION_TYPES,
    DisruptionEvent,
    DisruptionState,
    apply_disruption,
)
from delivery.csp.backtracking import solve_backtracking
from delivery.csp.generator import FEASIBLE, generate_batch
from delivery.csp.min_conflicts import solve_min_conflicts
from delivery.csp.model import CSPProblem, Parcel, Trip
from delivery.heuristics.base import ZeroHeuristic
from delivery.heuristics.baselines import ManhattanNearestStopHeuristic, MaxRelaxedDistanceHeuristic
from delivery.heuristics.own import CombinedMSTHeuristic
from delivery.instance import Instance, get_canonical_instance, get_canonical_project_instance
from delivery.overrides import apply_overrides
from delivery.search.astar import astar_search
from delivery.search.bfs import breadth_first_search
from delivery.search.core import Limits, SearchResult, SearchStatus
from delivery.search.dls import depth_limited_search
from delivery.search.greedy import greedy_best_first_search
from delivery.search.ids import iterative_deepening_search
from delivery.search.problem import ACTION_DELTAS, ACTION_NAMES, WAIT, DeliveryProblem
from delivery.search.ucs import uniform_cost_search
from delivery.sim.env import DeliveryEnv
from delivery.stamp import STAMP
from delivery.twists.base import TwistStack
from delivery.twists.registry import build_twist_stack
from delivery.viz.render import NORM, TERRAIN_CMAP
from delivery.world.grid import GridWorld


def compute_config_hash(config: Dict[str, Any]) -> str:
    """Computes a canonical SHA-256 hash of UI sidebar configuration for cache keying."""
    raw = json.dumps(config, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def build_configured_instance(
    slip_probability: float,
    start: Tuple[int, int],
    stops: List[Tuple[int, int]],
    twists: List[str],
    rival_depth: int,
    seed: int,
) -> Instance:
    """Builds and validates a configured Instance through delivery.overrides."""
    base = get_canonical_instance()
    overrides = {
        "slip_probability": float(slip_probability),
        "start": tuple(map(int, start)),
        "delivery_stops": [tuple(map(int, s)) for s in stops],
        "twists": list(twists),
        "adversary_search_depth": int(rival_depth),
        "seed": int(seed),
    }
    return apply_overrides(base, overrides)


def run_ui_plan(
    instance: Instance,
    algo: str = "astar",
    heuristic: str = "own",
    depth_limit: int = 100,
    max_expanded: int = 200_000,
    max_time_seconds: float = 15.0,
    cost_map: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """Runs the selected Part B planner on the configured Instance.

    When ``cost_map`` is supplied, the OEL :func:`delivery.api.plan` A* planner
    is used with the risk-aware per-cell costs so the UI shows the same route
    change as the Task 3 experiment.
    """
    if cost_map is not None:
        res = api.plan(
            instance.start,
            list(instance.delivery_stops),
            instance=instance,
            cost_map=cost_map,
        )
        return {
            "status": res.status.value,
            "success": res.success,
            "cost": float(res.cost) if np.isfinite(res.cost) else None,
            "length": int(res.length),
            "plan": list(res.plan) if res.plan is not None else [],
            "trajectory": list(res.trajectory) if res.trajectory is not None else [],
            "expanded": res.metrics.expanded_nodes,
            "generated": res.metrics.generated_nodes,
            "peak_stored": res.metrics.peak_stored,
            "duration_s": res.metrics.duration_seconds,
            "failure_reason": res.failure_reason,
        }

    world = GridWorld(instance)
    twists = build_twist_stack(instance, world)
    problem = DeliveryProblem(instance, world=world, twist_stack=twists)
    limits = Limits(max_expanded=max_expanded, max_time_seconds=max_time_seconds)

    algo_l = algo.lower()
    h_l = heuristic.lower()
    h_obj = None
    if algo_l in ("astar", "greedy"):
        if h_l == "zero":
            h_obj = ZeroHeuristic()
        elif h_l == "b1":
            h_obj = ManhattanNearestStopHeuristic()
        elif h_l == "b2":
            h_obj = MaxRelaxedDistanceHeuristic(problem)
        else:
            h_obj = CombinedMSTHeuristic(problem)

    if algo_l == "bfs":
        res = breadth_first_search(problem, limits=limits)
    elif algo_l == "ucs":
        res = uniform_cost_search(problem, limits=limits)
    elif algo_l == "dls":
        res = depth_limited_search(problem, depth_limit=depth_limit, limits=limits)
    elif algo_l == "ids":
        res = iterative_deepening_search(problem, max_depth=depth_limit, limits=limits)
    elif algo_l == "greedy":
        res = greedy_best_first_search(problem, heuristic=h_obj, limits=limits)
    elif algo_l == "astar":
        res = astar_search(problem, heuristic=h_obj, limits=limits)
    else:
        raise ValueError(f"Unknown algorithm: {algo}")

    return {
        "status": res.status.value,
        "success": res.status == SearchStatus.SUCCESS,
        "cost": float(res.cost) if np.isfinite(res.cost) else None,
        "length": len(res.plan) if res.plan is not None else 0,
        "plan": list(res.plan) if res.plan is not None else [],
        "trajectory": list(res.trajectory) if res.trajectory is not None else [],
        "expanded": res.metrics.expanded_nodes,
        "generated": res.metrics.generated_nodes,
        "peak_stored": res.metrics.peak_stored,
        "duration_s": res.metrics.duration_seconds,
        "failure_reason": res.failure_reason,
    }


def render_map_figure(
    instance: Instance,
    agent_pos: Optional[Tuple[int, int]] = None,
    rival_pos: Optional[Tuple[int, int]] = None,
    trajectory: Optional[List[Tuple[int, int]]] = None,
    delivered_mask: int = 0,
    title: str = "Delivery City Map",
    risk_probabilities: Optional[np.ndarray] = None,
    routes: Optional[Sequence[Dict[str, Any]]] = None,
    blocked_cells: Optional[Iterable[Tuple[int, int]]] = None,
    parcel_destinations: Optional[Iterable[Tuple[int, int]]] = None,
) -> plt.Figure:
    """Renders a stamped Matplotlib grid figure for display in Streamlit.

    ``risk_probabilities`` overlays the exact BN delay posterior, ``routes``
    draws one coloured trajectory per vehicle, and ``blocked_cells`` marks
    disruption closures.
    """
    fig, ax = plt.subplots(figsize=(6.5, 6.5))
    ax.imshow(instance.grid, cmap=TERRAIN_CMAP, norm=NORM, origin="upper")

    if risk_probabilities is not None:
        ax.imshow(
            np.asarray(risk_probabilities, dtype=np.float64),
            cmap="YlOrRd",
            alpha=0.48,
            origin="upper",
            vmin=0.0,
            vmax=1.0,
        )

    sr, sc = instance.start
    ax.plot(sc, sr, marker="s", color="#e91e63", markersize=10, label="Depot")

    for idx, (dr, dc) in enumerate(instance.delivery_stops):
        done = bool(delivered_mask & (1 << idx))
        color = "#9e9e9e" if done else "#ffd700"
        ax.plot(dc, dr, marker="*", color=color, markersize=13, markeredgecolor="black")
        ax.text(dc + 0.3, dr - 0.3, f"S{idx}", color="white", weight="bold", fontsize=8)

    if parcel_destinations:
        cells = list(parcel_destinations)
        ax.scatter(
            [cell[1] for cell in cells],
            [cell[0] for cell in cells],
            marker="o",
            s=22,
            facecolors="none",
            edgecolors="#6a1b9a",
            linewidths=1.1,
            label="Parcel",
        )

    if trajectory and len(trajectory) > 1:
        ax.plot(
            [p[1] for p in trajectory],
            [p[0] for p in trajectory],
            color="#00e676",
            linewidth=2.2,
            label="Route",
        )

    palette = ["#00e676", "#2979ff", "#ff9100", "#d500f9", "#00bcd4", "#8d6e63"]
    if routes:
        for index, route in enumerate(routes):
            route_traj = route.get("trajectory") or []
            if len(route_traj) < 2:
                continue
            ax.plot(
                [p[1] for p in route_traj],
                [p[0] for p in route_traj],
                color=route.get("color", palette[index % len(palette)]),
                linewidth=2.0,
                alpha=0.9,
                label=route.get("label", f"Vehicle {index}"),
            )

    if blocked_cells:
        cells = list(blocked_cells)
        ax.scatter(
            [cell[1] for cell in cells],
            [cell[0] for cell in cells],
            marker="X",
            s=46,
            c="#37474f",
            edgecolors="white",
            linewidths=0.6,
            label="Closure",
            zorder=5,
        )

    if agent_pos is not None:
        ax.plot(agent_pos[1], agent_pos[0], marker="o", color="#00bcd4", markersize=10, markeredgecolor="black", label="Agent")

    if rival_pos is not None:
        ax.plot(rival_pos[1], rival_pos[0], marker="X", color="#d50000", markersize=11, markeredgecolor="white", label="Rival")

    ax.set_title(title, fontsize=11, weight="bold")
    ax.legend(loc="upper right", fontsize=7.5)
    fig.text(0.5, 0.01, STAMP, ha="center", va="bottom", fontsize=7.5, color="#555555")
    plt.tight_layout(rect=[0, 0.04, 1, 1])
    return fig


class UISimSession:
    """Interactive Step/Play/Reset execution session for DeliveryEnv + HybridAgent."""

    def __init__(
        self,
        instance: Instance,
        enable_rival: bool = False,
        window_radius: int = 4,
    ):
        self.instance = instance
        self.world = GridWorld(instance)
        self.twists = build_twist_stack(instance, self.world)
        self.enable_rival = enable_rival
        self.window_radius = int(window_radius)
        self.env = DeliveryEnv(
            world=self.world,
            twists=self.twists,
            slip_p=instance.slip_probability,
            seed=instance.seed,
            enable_rival=enable_rival,
            rival_depth=min(4, int(instance.adversary_search_depth)),
        )
        self.agent = HybridAgent(
            instance,
            world=self.world,
            twists=self.twists,
            window_radius=self.window_radius,
            tactical_depth=min(3, int(instance.adversary_search_depth)),
        )
        self.trajectory: List[Tuple[int, int]] = [self.env.agent_pos]
        self.event_log: List[Dict[str, Any]] = []

    def step_once(self) -> Dict[str, Any]:
        """Executes a single Sense-Reason-Act step (+ rival move if enabled)."""
        if self.env.is_done() or self.env.captured:
            return {"done": True}

        percept = self.env.get_percept()
        action, rationale = self.agent.choose_action(percept)
        _, step_cost, ev = self.env.step(action)
        self.trajectory.append(self.env.agent_pos)

        rival_act = None
        if self.enable_rival and not self.env.is_done() and not self.env.captured:
            rival_act = self.env.step_rival()

        entry = {
            "step": self.env.step_count,
            "action": ACTION_NAMES.get(action, str(action)),
            "pos": list(self.env.agent_pos),
            "slipped": bool(ev.get("slipped", False)),
            "cost": float(step_cost),
            "total_cost": float(self.env.total_cost),
            "rival_pos": list(self.env.rival_pos) if self.env.rival_pos else None,
            "rival_action": ACTION_NAMES.get(rival_act, "-") if rival_act is not None else "-",
            "rationale": rationale,
            "replans": self.agent.replan_counts.total_replans(),
            "captured": self.env.captured,
            "done": self.env.is_done(),
        }
        self.event_log.append(entry)
        return entry

    def play_all(
        self,
        max_steps: int = 120,
        on_step: Optional[Any] = None,
    ) -> List[Dict[str, Any]]:
        """Runs until done, captured, or max_steps, invoking optional on_step(self, entry) callback."""
        while not self.env.is_done() and not self.env.captured and self.env.step_count < max_steps:
            entry = self.step_once()
            if on_step is not None:
                on_step(self, entry)
        return self.event_log


def _evaluation_weights(
    use_tuned_weights: bool,
    weights_override: Optional[Dict[str, float]],
) -> Any:
    """Loads tuned/default evaluation weights and applies UI overrides."""
    import json
    from pathlib import Path
    from delivery.game.evaluation import EvalWeights

    weights = EvalWeights()
    tuned_path = Path(__file__).resolve().parent.parent.parent / "config" / "tuned_weights.json"
    if use_tuned_weights and tuned_path.exists():
        with open(tuned_path, "r", encoding="utf-8") as f:
            w = json.load(f).get("weights", {})
        weights = EvalWeights(
            w_delivered=float(w.get("w_delivered", 350.0)),
            w_remaining_route=float(w.get("w_remaining_route", -300.0)),
            w_rival_dist=float(w.get("w_rival_dist", 180.0)),
            w_mobility=float(w.get("w_mobility", 70.0)),
            w_cost_margin=float(w.get("w_cost_margin", 50.0)),
        )
    if weights_override:
        defaults = {
            "w_delivered": 350.0,
            "w_remaining_route": -300.0,
            "w_rival_dist": 180.0,
            "w_mobility": 70.0,
            "w_cost_margin": 50.0,
        }
        values = {key: float(getattr(weights, key, default)) for key, default in defaults.items()}
        for key, value in weights_override.items():
            if key in values and value is not None:
                values[key] = float(value)
        weights = EvalWeights(**values)
    return weights


def _nearest_undelivered_stop(env: DeliveryEnv) -> Optional[Tuple[int, int]]:
    remaining = [
        tuple(stop)
        for index, stop in enumerate(env.stops)
        if not (env.delivered_mask & (1 << index))
    ]
    if not remaining:
        return None
    return min(
        remaining,
        key=lambda stop: (
            abs(stop[0] - env.agent_pos[0]) + abs(stop[1] - env.agent_pos[1]),
            stop,
        ),
    )


def _custom_rival_target(
    env: DeliveryEnv,
    agent: HybridAgent,
    kind: str,
) -> Tuple[int, int]:
    """Target for the blocker/interceptor UI policies (chaser uses Alpha-Beta)."""
    if kind == "blocker":
        stop = _nearest_undelivered_stop(env)
        if stop is not None:
            return stop
        return tuple(env.agent_pos)
    if kind == "interceptor":
        positions = list(getattr(agent, "plan_positions", []) or [])
        index = int(getattr(agent, "plan_idx", 0))
        if positions:
            return tuple(positions[min(len(positions) - 1, index + 3)])
        stop = _nearest_undelivered_stop(env)
        if stop is not None:
            return stop
        return tuple(env.agent_pos)
    return tuple(env.agent_pos)


def _move_custom_rival(env: DeliveryEnv, target: Tuple[int, int]) -> None:
    """Greedy legal step toward the target for blocker/interceptor policies."""
    if env.rival_pos is None:
        return
    pos = tuple(env.rival_pos)
    if pos != tuple(target):
        candidates: List[Tuple[Tuple[int, int, int], Tuple[int, int]]] = []
        for action, (dr, dc) in ACTION_DELTAS.items():
            if action == WAIT:
                continue
            nr, nc = pos[0] + dr, pos[1] + dc
            if not env.world.in_bounds(nr, nc) or not env.world.passable[nr, nc]:
                continue
            if not env.twists.is_action_legal(pos, action, (nr, nc), (), env.world):
                continue
            distance = abs(nr - target[0]) + abs(nc - target[1])
            candidates.append(((distance, action, int(nr) * env.world.n + int(nc)), (nr, nc)))
        if candidates:
            env.rival_pos = min(candidates, key=lambda item: item[0])[1]
    if env.rival_pos == env.agent_pos:
        env.captured = True
        env.done = True


def run_ui_rival_game(
    instance: Instance,
    window_radius: int = 4,
    use_tuned_weights: bool = True,
    max_steps: int = 150,
    on_step: Optional[Any] = None,
    rival_kind: Optional[str] = None,
    rival_depth: Optional[int] = None,
    weights_override: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Plays one adversarial game against the selected rival policy.

    ``chaser`` uses the assigned Alpha-Beta rival through ``DeliveryEnv``.
    ``blocker`` camps the next undelivered stop and ``interceptor`` targets a
    short look-ahead on the agent's planned path, matching the Control Tower
    rival semantics.
    """
    from delivery.game.evaluation import make_default_evaluator
    from delivery.game.window import WindowGame, compute_canonical_baseline

    kind = str(rival_kind or instance.adversary or "chaser").lower()
    if kind not in {"chaser", "blocker", "interceptor"}:
        raise ValueError(f"unknown rival kind {rival_kind!r}")
    depth = int(rival_depth if rival_depth is not None else instance.adversary_search_depth)

    world = GridWorld(instance)
    twists = build_twist_stack(instance, world)
    c_star, l_star, _ = compute_canonical_baseline(instance, world=world, twists=twists)
    weights = _evaluation_weights(use_tuned_weights, weights_override)

    env = DeliveryEnv(
        world=world,
        twists=twists,
        slip_p=instance.slip_probability,
        seed=instance.seed,
        enable_rival=True,
        rival_depth=min(4, depth),
    )
    game = WindowGame(
        instance,
        world=world,
        twists=twists,
        window_radius=window_radius,
        c_star=c_star,
        l_star=l_star,
    )
    evaluator = make_default_evaluator(game, weights=weights)
    agent = HybridAgent(
        instance,
        world=world,
        twists=twists,
        window_radius=window_radius,
        tactical_depth=min(4, depth),
        eval_fn=evaluator,
        c_star=c_star,
        l_star=l_star,
    )

    trajectory: List[Tuple[int, int]] = [env.agent_pos]
    failure_reason: Optional[str] = None
    agent.reset()

    for _ in range(max_steps):
        if env.is_done() or env.captured:
            break
        percept = env.get_percept()
        action, _ = agent.choose_action(percept)
        env.step(action)
        trajectory.append(env.agent_pos)

        if env.captured:
            failure_reason = "CAPTURED_BY_RIVAL"
        elif not env.is_done():
            if kind == "chaser":
                env.step_rival()
            else:
                _move_custom_rival(env, _custom_rival_target(env, agent, kind))
            if env.captured:
                failure_reason = "CAPTURED_BY_RIVAL"

        if on_step is not None:
            on_step(env, trajectory, agent)

    if not env.is_done() and not env.captured and failure_reason is None:
        failure_reason = "STEP_CAP_EXCEEDED"

    if env.is_done() and not env.captured:
        outcome = "WIN"
        result_code = "W"
    elif env.captured or failure_reason == "CAPTURED_BY_RIVAL":
        outcome = "LOSS (CAPTURED)"
        result_code = "L"
    else:
        outcome = f"DRAW ({failure_reason or 'STEP_CAP'})"
        result_code = "D"

    return {
        "outcome": outcome,
        "result": result_code,
        "rival_kind": kind,
        "success": bool(env.is_done() and not env.captured),
        "total_cost": float(env.total_cost),
        "total_steps": int(env.step_count),
        "trajectory": trajectory,
        "rival_pos": env.rival_pos,
        "delivered_mask": env.delivered_mask,
        "replans": agent.replan_counts.to_dict(),
        "tactical_moves": agent.tactical_moves,
        "strategic_moves": agent.strategic_moves,
    }


def run_ui_rival_series(
    instance: Instance,
    n_games: int = 3,
    window_radius: int = 4,
    use_tuned_weights: bool = True,
    max_steps: int = 150,
    rival_kind: Optional[str] = None,
    rival_depth: Optional[int] = None,
    weights_override: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Plays a reproducible W/D/L series for the Rival Arena tab."""
    n_games = int(n_games)
    if n_games < 1:
        raise ValueError("n_games must be at least 1")
    games: List[Dict[str, Any]] = []
    for index in range(n_games):
        game_instance = replace(instance, seed=int(instance.seed) + index * 7919)
        result = run_ui_rival_game(
            game_instance,
            window_radius=window_radius,
            use_tuned_weights=use_tuned_weights,
            max_steps=max_steps,
            rival_kind=rival_kind,
            rival_depth=rival_depth,
            weights_override=weights_override,
        )
        games.append(
            {
                "game": index + 1,
                "result": result["result"],
                "outcome": result["outcome"],
                "steps": result["total_steps"],
                "cost": result["total_cost"],
                "slip_replans": int(result["replans"].get("slip", 0)),
                "total_replans": int(result["replans"].get("total_replans", 0)),
            }
        )
    totals = {code: sum(1 for game in games if game["result"] == code) for code in ("W", "D", "L")}
    return {
        "games": games,
        "wins": totals["W"],
        "draws": totals["D"],
        "losses": totals["L"],
        "record": f"{totals['W']}W-{totals['D']}D-{totals['L']}L",
        "rival_kind": str(rival_kind or instance.adversary or "chaser"),
    }


def get_provider_status() -> Dict[str, Any]:
    """Returns sanitized LLM provider status without exposing API keys."""
    import os
    from pathlib import Path
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env", override=False)
    has_groq = bool(os.environ.get("GROQ_API_KEY"))
    has_openai = bool(os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY"))
    provider = "groq" if (has_groq and not has_openai) else ("openai-compat" if has_openai else "unconfigured")
    model = os.environ.get("LLM_MODEL") or ("openai/gpt-oss-120b" if provider == "groq" else "gpt-4o-mini")
    return {
        "provider": provider,
        "model": model,
        "key_configured": has_groq or has_openai,
    }


def run_ui_dispatcher(
    instance: Instance,
    request_text: str,
    llm_mode: str = "replay",
    use_validation: bool = True,
    client_override: Any = None,
    project_mode: bool = False,
    request_id: str = "UI-DISPATCH",
) -> Dict[str, Any]:
    """Executes the validated ReAct LLM dispatcher for the UI Dispatcher tab.

    ``project_mode`` uses the deterministic Task 4 ``ScriptedProjectClient`` in
    replay mode so the five Control Tower tools and the offline benchmark cache
    behave exactly as in the P4.2 stage.
    """
    from delivery.llm.client import MockClient, OpenAICompatibleClient, ReplayClient
    from delivery.llm.react import run_react_dispatcher
    from delivery.llm.tools import DispatcherToolbox
    from delivery.llm.validation import ArgumentValidator

    world = GridWorld(instance)
    twists = build_twist_stack(instance, world)
    toolbox = DispatcherToolbox(instance=instance, world=world, twists=twists)
    validator = ArgumentValidator(instance) if use_validation else None

    if client_override is not None:
        client = client_override
    elif llm_mode == "live":
        client = OpenAICompatibleClient()
    elif llm_mode == "replay" and project_mode:
        from delivery.llm.project_client import ScriptedProjectClient

        client = ScriptedProjectClient()
    elif llm_mode == "mock":
        client = MockClient(
            responses=[
                {
                    "content": "Reason: Computing optimal route via A* with own heuristic.",
                    "tool_calls": [{"id": "ui_1", "function": {"name": "plan_route", "arguments": '{"algorithm": "astar", "heuristic": "own"}'}}],
                },
                'Reason: Route planned.\nFINAL_ANSWER: {"status": "SUCCESS", "message": "Mock dispatcher route complete."}',
            ]
        )
    else:
        client = ReplayClient()

    res = run_react_dispatcher(
        request_text=request_text,
        client=client,
        toolbox=toolbox,
        request_id=request_id,
        max_steps=6,
        validator=validator,
        bypass_cache=(llm_mode == "live"),
    )
    return res.to_dict()


# ---------------------------------------------------------------------------
# P5.1 Control Tower backend helpers
# ---------------------------------------------------------------------------

_BATCH_CACHE: Dict[Tuple[Any, ...], Any] = {}
_RISK_CACHE: Dict[Tuple[int, int], Dict[str, Any]] = {}
_PROJECT_REQUESTS: Optional[List[Dict[str, Any]]] = None


def _instance_key(instance: Instance) -> Tuple[Any, ...]:
    """Stable cache key for a configured instance."""
    grid_hash = hashlib.sha256(
        np.ascontiguousarray(instance.grid, dtype=np.int8).tobytes()
    ).hexdigest()[:16]
    return (
        str(instance.id),
        int(instance.seed),
        int(instance.n),
        tuple(instance.start),
        tuple(tuple(stop) for stop in instance.delivery_stops),
        tuple(instance.twists),
        grid_hash,
    )


def _cached_batch(instance: Instance, project: Any, n_parcels: int, seed: int):
    key = (_instance_key(instance), int(n_parcels), int(seed))
    if key not in _BATCH_CACHE:
        _BATCH_CACHE[key] = generate_batch(
            instance,
            project,
            int(n_parcels),
            seed=int(seed),
        )
    return _BATCH_CACHE[key]


def _trip_label(trip: Optional[Trip]) -> str:
    if trip is None:
        return "unassigned"
    return f"V{trip.vehicle} / S{trip.slot} / T{trip.trip_index}"


def _schedule_matrix(
    problem: CSPProblem,
    assignment: Optional[Dict[int, Trip]],
) -> Dict[str, Any]:
    assignment = assignment or {}
    rows: List[Dict[str, Any]] = []
    for vehicle in range(problem.fleet_size):
        row: Dict[str, Any] = {"Vehicle": f"V{vehicle}"}
        for slot in range(problem.horizon_slots):
            parcels = sorted(
                pid
                for pid, trip in assignment.items()
                if trip.vehicle == vehicle and trip.slot == slot
            )
            row[f"Slot {slot}"] = (
                ", ".join(f"P{pid}" for pid in parcels) if parcels else "—"
            )
        rows.append(row)
    return {
        "columns": ["Vehicle"] + [f"Slot {slot}" for slot in range(problem.horizon_slots)],
        "rows": rows,
    }


def _constraint_table(
    reports: Dict[str, Any],
) -> List[Dict[str, Any]]:
    labels = {
        "a": "Time windows / slot availability",
        "b": "Vehicle availability / class capability",
        "c": "Trip capacity",
        "d": "Per-vehicle-wave travel budget",
        "e": "Charging bays",
        "f": "Twist-derived fragile rule",
    }
    rows: List[Dict[str, Any]] = []
    for rule, label in labels.items():
        row: Dict[str, Any] = {"Rule": rule.upper(), "Constraint": label}
        for solver in ("backtracking", "min_conflicts"):
            report = reports.get(solver)
            if report is None:
                row[solver] = "NOT RUN"
                continue
            violations = [v for v in report.violations if v.rule == rule]
            row[solver] = "FAIL" if violations else "PASS"
            if violations:
                row[f"{solver}_detail"] = violations[0].message
        rows.append(row)
    return rows


def _solver_summary(solution: Any) -> Dict[str, Any]:
    return {
        "status": str(getattr(solution, "status", "UNKNOWN")),
        "solved": bool(getattr(solution, "solved", False)),
        "method": str(getattr(solution, "method", "")),
        "assignments_tried": int(getattr(solution, "assignments_tried", 0)),
        "backtracks": int(getattr(solution, "backtracks", 0)),
        "constraint_checks": int(getattr(solution, "constraint_checks", 0)),
        "conflicts_initial": int(getattr(solution, "conflicts_initial", 0)),
        "conflicts_final": int(getattr(solution, "conflicts_final", 0)),
        "trips_used": int(getattr(solution, "trips_used", 0)),
        "waves_used": int(getattr(solution, "waves_used", 0)),
        "runtime_s": float(getattr(solution, "runtime_s", 0.0)),
        "message": str(getattr(solution, "message", "")),
    }


def build_ui_csp_schedule(
    instance: Optional[Instance] = None,
    project: Optional[Any] = None,
    n_parcels: int = 12,
    seed: int = 20260,
    disruption: Optional[Dict[str, Any]] = None,
    time_limit_s: float = 5.0,
    min_conflicts_time_limit_s: float = 3.0,
) -> Dict[str, Any]:
    """Builds and solves the fleet CSP for the Control Tower schedule tab.

    The baseline schedule is always solved with Backtracking+MRV+FC and
    Min-Conflicts on the same problem.  An optional disruption (the same
    trigger shape as ``project_extension["disruptions"]``) is applied first and
    the feasible remainder is rescheduled, exactly as the daily loop does.
    """
    if instance is None or project is None:
        instance, project = get_canonical_project_instance()

    batch = _cached_batch(instance, project, int(n_parcels), int(seed))
    result: Dict[str, Any] = {
        "status": batch.status,
        "feasible": batch.status == FEASIBLE,
        "n_parcels": len(batch.parcels),
        "seed": int(seed),
        "travel_budget": float(batch.problem.travel_budget),
        "batch_reason": batch.reason,
        "disruption": None,
        "parcels": [],
        "matrix": {"backtracking": {"columns": [], "rows": []}, "min_conflicts": {"columns": [], "rows": []}},
        "constraints": [],
        "solvers": {},
    }
    if batch.status != FEASIBLE:
        return result

    working = instance
    parcels: List[Parcel] = list(batch.parcels)
    forbidden_slots: List[int] = []
    unavailable_vehicles: List[int] = []
    disruption_record: Optional[Dict[str, Any]] = None
    disruption_state: Optional[DisruptionState] = None

    if disruption:
        kind = str(disruption.get("type", "")).strip()
        if kind not in DISRUPTION_TYPES:
            raise ValueError(f"unknown disruption type {kind!r}")
        slot = int(disruption.get("slot", 0))
        target = int(disruption.get("target", 0))
        disruption_state = DisruptionState(
            next_parcel_id=max((parcel.parcel_id for parcel in parcels), default=-1) + 1
        )
        event = DisruptionEvent(slot=slot, type=kind, target=target)
        disruption_record = apply_disruption(
            event,
            disruption_state,
            instance,
            project,
            current_slot=slot,
            active_parcels=parcels,
            vehicle_positions={
                vehicle: tuple(instance.start)
                for vehicle in range(int(project.fleet_size))
            },
        )
        if disruption_state.blocked_cells:
            working = replace(instance, grid=instance.grid.copy())
            for row, col in disruption_state.blocked_cells:
                working.grid[int(row), int(col)] = -1
        forbidden_slots = sorted(disruption_state.forbidden_slots)
        unavailable_vehicles = sorted(disruption_state.unavailable_vehicles)
        parcels = parcels + list(disruption_state.new_parcels)

    rebuild = bool(
        disruption_state
        and (
            disruption_state.blocked_cells
            or disruption_state.forbidden_slots
            or disruption_state.unavailable_vehicles
            or disruption_state.new_parcels
        )
    )
    if rebuild:
        problem = CSPProblem(
            working,
            project,
            parcels,
            forbidden_slots=forbidden_slots,
            unavailable_vehicles=unavailable_vehicles,
        )
    else:
        problem = batch.problem

    backtracking = solve_backtracking(problem, time_limit_s=float(time_limit_s))
    min_conflicts = solve_min_conflicts(
        problem,
        seed=int(seed),
        time_limit_s=float(min_conflicts_time_limit_s),
    )
    assignments = {
        "backtracking": backtracking.assignment,
        "min_conflicts": min_conflicts.assignment,
    }
    reports = {
        solver: (
            problem.validate_schedule(assignment)
            if assignment is not None
            else None
        )
        for solver, assignment in assignments.items()
    }

    parcel_rows: List[Dict[str, Any]] = []
    for parcel in sorted(parcels, key=lambda item: item.parcel_id):
        parcel_rows.append(
            {
                "Parcel": f"P{parcel.parcel_id}",
                "Destination": f"({parcel.destination[0]}, {parcel.destination[1]})",
                "Class": parcel.parcel_class,
                "Window": f"[{parcel.window_start}, {parcel.window_end}]",
                "Backtracking": _trip_label(
                    assignments["backtracking"].get(parcel.parcel_id)
                    if assignments["backtracking"]
                    else None
                ),
                "Min-Conflicts": _trip_label(
                    assignments["min_conflicts"].get(parcel.parcel_id)
                    if assignments["min_conflicts"]
                    else None
                ),
            }
        )

    result.update(
        {
            "status": (
                "SOLVED"
                if all(report is not None and report.feasible for report in reports.values())
                else "PARTIAL" if any(assignments.values()) else "UNSOLVED"
            ),
            "n_parcels": len(parcels),
            "disruption": disruption_record,
            "parcels": parcel_rows,
            "matrix": {
                solver: _schedule_matrix(problem, assignment)
                for solver, assignment in assignments.items()
            },
            "constraints": _constraint_table(reports),
            "solvers": {
                "backtracking": _solver_summary(backtracking),
                "min_conflicts": _solver_summary(min_conflicts),
            },
            "travel_budget": float(problem.travel_budget),
            "blocked_cells": sorted(
                [list(cell) for cell in (disruption_state.blocked_cells if disruption_state else set())]
            ),
            "forbidden_slots": forbidden_slots,
            "unavailable_vehicles": unavailable_vehicles,
        }
    )
    return result


def build_ui_risk_context(
    n_episodes: int = 2000,
    seed: int = 2028,
) -> Dict[str, Any]:
    """Builds (and caches) the Task 3 BN and counted CPT dataset for the UI."""
    from delivery.risk import build_bn, simulate_project_episodes

    key = (int(n_episodes), int(seed))
    if key not in _RISK_CACHE:
        instance, project = get_canonical_project_instance()
        dataset = simulate_project_episodes(project, n_episodes=int(n_episodes), seed=int(seed))
        model = build_bn(dataset)
        _RISK_CACHE[key] = {
            "instance": instance,
            "project": project,
            "dataset": dataset,
            "model": model,
            "states": {
                name: list(dataset.states(name)) for name in dataset.topological_order
            },
            "n_episodes": int(dataset.sample_count),
        }
    return _RISK_CACHE[key]


def run_ui_risk_query(
    evidence: Optional[Dict[str, Any]] = None,
    variable: str = "delay",
    query_state: Optional[str] = None,
    n_samples: int = 5000,
    seed: int = 7,
    n_episodes: int = 2000,
) -> Dict[str, Any]:
    """Runs one exact BN query and the matching from-scratch rejection estimate."""
    from delivery.llm.tools import normalise_risk_evidence
    from delivery.risk import exact_query, rejection_sampling

    context = build_ui_risk_context(n_episodes=n_episodes)
    dataset = context["dataset"]
    model = context["model"]
    states = context["states"]
    normalised, error = normalise_risk_evidence(evidence or {}, states)
    if error:
        raise ValueError(error)
    if variable not in states:
        raise ValueError(f"unknown query variable {variable!r}")
    if query_state is None:
        query_state = states[variable][-1]
    if query_state not in states[variable]:
        raise ValueError(f"unknown state {query_state!r} for {variable!r}")

    exact = exact_query(model, dataset, variable, normalised, query_state, name="UI query")
    sampling = rejection_sampling(
        dataset,
        variable,
        normalised,
        query_state,
        n_samples=int(n_samples),
        seed=int(seed),
        exact_probability=float(exact.estimate),
    )
    sampling_payload = sampling.to_dict()
    sampling_payload["probabilities"] = dict(sampling.probabilities)
    return {
        "variable": variable,
        "query_state": query_state,
        "evidence": normalised,
        "states": states,
        "n_episodes": int(dataset.sample_count),
        "exact": {
            "estimate": float(exact.estimate),
            "probabilities": dict(exact.probabilities),
            "runtime_s": float(exact.runtime_s),
        },
        "sampling": sampling_payload,
    }


def run_ui_risk_overlay(
    instance: Optional[Instance] = None,
    project: Optional[Any] = None,
    risk_lambda: float = 1.43,
    evidence: Optional[Dict[str, Any]] = None,
    corridor_bounds: Sequence[int] = (0, 15, 10, 21),
    n_episodes: int = 2000,
    include_route_change: bool = True,
    route_goals: Optional[Sequence[Sequence[int]]] = None,
) -> Dict[str, Any]:
    """Builds the exact risk overlay and the baseline-vs-risk route comparison."""
    from delivery.llm.tools import normalise_risk_evidence
    from delivery.risk import build_risk_overlay, demonstrate_route_change, rectangle_corridor

    if len(corridor_bounds) != 4:
        raise ValueError("corridor_bounds must be [row_start, col_start, row_end, col_end]")
    context = build_ui_risk_context(n_episodes=n_episodes)
    if instance is None:
        instance = context["instance"]
    if project is None:
        project = context["project"]
    states = context["states"]
    normalised, error = normalise_risk_evidence(evidence or {}, states)
    if error:
        raise ValueError(error)

    row_start, col_start, row_end, col_end = (int(value) for value in corridor_bounds)
    corridor = rectangle_corridor(
        "UI corridor",
        row_start,
        col_start,
        row_end,
        col_end,
        normalised,
        description="User-selected risk corridor",
    )
    overlay = build_risk_overlay(
        instance,
        context["model"],
        context["dataset"],
        [corridor],
        float(risk_lambda),
    )
    demo = None
    demo_error = None
    if include_route_change:
        try:
            demo = demonstrate_route_change(
                instance,
                overlay,
                goals=route_goals,
            )
        except RuntimeError as exc:
            demo_error = str(exc)
    return {
        "overlay": overlay,
        "corridor": corridor,
        "demo": demo,
        "demo_error": demo_error,
        "summary": overlay.summary(),
        "instance": instance,
        "risk_lambda": float(risk_lambda),
    }


def run_ui_fleet_routes(
    instance: Optional[Instance] = None,
    project: Optional[Any] = None,
    n_parcels: int = 12,
    seed: int = 20260,
    risk_cost_map: Optional[np.ndarray] = None,
    time_limit_s: float = 5.0,
) -> Dict[str, Any]:
    """Plans one project route per CSP trip for the multi-vehicle map view."""
    if instance is None or project is None:
        instance, project = get_canonical_project_instance()
    batch = _cached_batch(instance, project, int(n_parcels), int(seed))
    if batch.status != FEASIBLE:
        return {"status": batch.status, "routes": [], "total_cost": None, "message": batch.reason}

    if risk_cost_map is None:
        problem = batch.problem
    else:
        problem = CSPProblem(
            instance,
            project,
            batch.parcels,
            travel_budget=batch.problem.travel_budget,
            cost_fn=lambda a, b: api.cost(a, b, instance=instance, cost_map=risk_cost_map),
        )
    solution = solve_backtracking(problem, time_limit_s=float(time_limit_s))
    if not solution.solved or solution.assignment is None:
        return {
            "status": solution.status,
            "routes": [],
            "total_cost": None,
            "message": solution.message,
        }

    grouped: Dict[Trip, List[Parcel]] = {}
    for parcel_id, trip in solution.assignment.items():
        grouped.setdefault(trip, []).append(problem.parcel_by_id[parcel_id])

    routes: List[Dict[str, Any]] = []
    total_cost = 0.0
    for trip, trip_parcels in sorted(grouped.items(), key=lambda item: item[0]):
        order, trip_cost = problem.trip_route(trip_parcels)
        goals: List[Tuple[int, int]] = []
        for parcel_id in order:
            destination = tuple(problem.parcel_by_id[parcel_id].destination)
            if destination not in goals:
                goals.append(destination)
        if not goals:
            continue
        plan = api.plan(
            instance.start,
            goals,
            instance=instance,
            cost_map=risk_cost_map,
        )
        if not plan.success or plan.trajectory is None:
            continue
        total_cost += float(plan.cost)
        routes.append(
            {
                "vehicle": int(trip.vehicle),
                "slot": int(trip.slot),
                "trip_index": int(trip.trip_index),
                "label": f"V{trip.vehicle} / S{trip.slot}",
                "parcels": [int(parcel.parcel_id) for parcel in trip_parcels],
                "trajectory": [tuple(cell) for cell in plan.trajectory],
                "cost": float(plan.cost),
                "problem_trip_cost": float(trip_cost),
            }
        )
    return {
        "status": "SOLVED",
        "routes": routes,
        "total_cost": float(total_cost),
        "n_parcels": len(batch.parcels),
        "travel_budget": float(problem.travel_budget),
    }


def render_bn_dag_figure(model: Any, dataset: Any) -> plt.Figure:
    """Renders the six-node risk DAG in memory without touching tracked files."""
    from matplotlib.patches import FancyBboxPatch

    cause1, cause2 = dataset.extra_causes
    positions = {
        "weather": (0.12, 0.82),
        "rush_hour": (0.38, 0.82),
        cause1: (0.68, 0.82),
        "congestion": (0.38, 0.52),
        cause2: (0.73, 0.52),
        "delay": (0.38, 0.20),
    }
    colors = {
        "weather": "#bbdefb",
        "rush_hour": "#bbdefb",
        cause1: "#bbdefb",
        cause2: "#c8e6c9",
        "congestion": "#ffe0b2",
        "delay": "#ffcdd2",
    }
    fig, ax = plt.subplots(figsize=(8.4, 5.4))
    ax.set_xlim(0.0, 0.9)
    ax.set_ylim(0.0, 1.0)
    ax.axis("off")
    for parent, child in model.edges():
        ax.annotate(
            "",
            xy=positions[child],
            xytext=positions[parent],
            arrowprops=dict(
                arrowstyle="-|>",
                color="#546e7a",
                linewidth=1.7,
                shrinkA=30,
                shrinkB=30,
            ),
        )
    for variable in dataset.topological_order:
        x, y = positions[variable]
        ax.add_patch(
            FancyBboxPatch(
                (x - 0.105, y - 0.06),
                0.21,
                0.12,
                boxstyle="round,pad=0.012,rounding_size=0.02",
                linewidth=1.5,
                edgecolor="#37474f",
                facecolor=colors.get(variable, "#e0e0e0"),
                zorder=3,
            )
        )
        ax.text(x, y + 0.012, variable, ha="center", va="center", fontsize=9.5, weight="bold")
        ax.text(
            x,
            y - 0.03,
            " / ".join(dataset.states(variable)),
            ha="center",
            va="center",
            fontsize=6.4,
            color="#455a64",
        )
    ax.set_title("Delivery Risk Bayesian Network", fontsize=12, weight="bold")
    fig.text(0.5, 0.01, STAMP, ha="center", va="bottom", fontsize=7.5, color="#555555")
    plt.tight_layout(rect=[0, 0.04, 1, 1])
    return fig


def load_project_requests() -> List[Dict[str, Any]]:
    """Loads the ten plain-language Control Tower requests used by the UI."""
    global _PROJECT_REQUESTS
    if _PROJECT_REQUESTS is not None:
        return list(_PROJECT_REQUESTS)
    import yaml
    from pathlib import Path

    path = Path(__file__).resolve().parent.parent.parent / "data" / "project_requests.yaml"
    with open(path, "r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or []
    _PROJECT_REQUESTS = [
        {
            "id": str(item.get("id", "")),
            "level": str(item.get("level", "")),
            "text": str(item.get("text", "")),
            "expected_tool": str(item.get("expected_tool", "")),
        }
        for item in raw
    ]
    return list(_PROJECT_REQUESTS)

