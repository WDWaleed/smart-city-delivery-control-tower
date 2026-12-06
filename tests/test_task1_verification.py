"""P1.2: verify Task 1 (rival agent) against project city ``432382d9``.

The project instance kept the OEL city ID, ``chaser`` rival, and depth 6, so
this module is verification-only: it exercises the game model, chaser rival,
Minimax/Alpha-Beta parity, and the hybrid agent on the actual project instance,
then checks that the Task 1 experiment outputs are stamped and complete.
"""

from pathlib import Path

import pandas as pd
import pytest

from delivery import api
from delivery.agents.hybrid import HybridAgent
from delivery.game.alphabeta import alphabeta_search
from delivery.game.minimax import minimax_search
from delivery.game.ordering import make_own_ordering
from delivery.game.rivals import ChaserRival
from delivery.game.window import AGENT, RIVAL, WindowGame, compute_canonical_baseline
from delivery.instance import get_canonical_instance
from delivery.search.problem import EAST, NORTH, SOUTH, WEST, DeliveryProblem
from delivery.stamp import STAMP
from delivery.twists.registry import build_twist_stack
from delivery.world.distance import distance_field
from delivery.world.grid import GridWorld

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CARDINAL_ACTIONS = {NORTH, EAST, SOUTH, WEST}


@pytest.fixture(scope="module")
def project_city():
    """Builds the canonical project city and its certified C*/L* baseline."""
    inst = get_canonical_instance()
    world = GridWorld(inst)
    stack = build_twist_stack(inst, world)
    c_star, l_star, certified = compute_canonical_baseline(
        inst, world=world, twists=stack
    )
    return inst, world, stack, c_star, l_star, certified


def test_project_instance_identity_and_twists():
    """Confirms the 4-member CMS change did not alter the OEL city or rival."""
    inst = get_canonical_instance()

    assert inst.id == "432382d9"
    assert inst.n == 22
    assert len(inst.delivery_stops) == 5
    assert inst.adversary == "chaser"
    assert inst.adversary_search_depth == 6
    assert inst.slip_probability == pytest.approx(0.23)
    assert inst.twists == ["fog_partial_observability", "one_way_streets"]


def test_canonical_baseline_is_certified(project_city):
    """C* and L* must be certified on the project instance."""
    inst, world, stack, c_star, l_star, certified = project_city

    assert certified is True
    assert c_star == pytest.approx(268.0)
    assert l_star == 65

    game = WindowGame(
        inst,
        world=world,
        twists=stack,
        window_radius=4,
        window_center=inst.start,
        c_star=c_star,
        l_star=l_star,
    )
    assert game.certified is True
    assert game.t_max == 4 * l_star + 20


def test_chaser_rival_is_deterministic_and_legal(project_city):
    """The assigned chaser returns the same legal action on repeated calls."""
    inst, world, stack, c_star, l_star, _ = project_city
    game = WindowGame(
        inst,
        world=world,
        twists=stack,
        window_radius=4,
        window_center=inst.start,
        c_star=c_star,
        l_star=l_star,
    )
    rival_pos = tuple(world.legal_neighbors(*inst.start)[0][:2])
    state = game.initial_state(agent_pos=inst.start, rival_pos=rival_pos, turn=RIVAL)
    rival = ChaserRival(depth=2)

    action_1, decision_1 = rival.choose_action(game, state)
    action_2, decision_2 = rival.choose_action(game, state)

    assert action_1 == action_2
    assert decision_1.value == pytest.approx(decision_2.value)
    assert action_1 in game.legal_actions(state, RIVAL)


def test_minimax_and_alphabeta_agree_on_project_instance(project_city):
    """Alpha-Beta must return the same value/action as Minimax with fewer evals."""
    inst, world, stack, c_star, l_star, _ = project_city
    game = WindowGame(
        inst,
        world=world,
        twists=stack,
        window_radius=2,
        window_center=inst.start,
        c_star=c_star,
        l_star=l_star,
    )
    rival_pos = tuple(world.legal_neighbors(*inst.start)[0][:2])
    state = game.initial_state(agent_pos=inst.start, rival_pos=rival_pos, turn=AGENT)

    relaxed = stack.relaxed_graph(world)
    stop_fields = [
        distance_field(world, stop, reverse=True, edge_model=relaxed)
        for stop in inst.delivery_stops
    ]
    order_fn = make_own_ordering(stop_fields=stop_fields)

    minimax = minimax_search(game, state, depth_limit=3, order_fn=order_fn)
    alphabeta = alphabeta_search(game, state, depth_limit=3, order_fn=order_fn)

    assert minimax.value == pytest.approx(alphabeta.value)
    assert minimax.best_action == alphabeta.best_action
    assert alphabeta.stats.evaluations <= minimax.stats.evaluations


def test_hybrid_agent_produces_optimal_legal_plan(project_city):
    """The hybrid agent's strategic plan is legal and matches the API optimum."""
    inst, world, stack, c_star, l_star, _ = project_city
    agent = HybridAgent(
        inst,
        world=world,
        twists=stack,
        tactical_depth=2,
        c_star=c_star,
        l_star=l_star,
    )
    percept = {
        "agent_pos": inst.start,
        "delivered_mask": 0,
        "extra": {},
        "total_cost": 0.0,
        "step_count": 0,
        "rival_pos": None,
    }

    action, reason = agent.choose_action(percept)

    assert "initial_plan" in reason
    assert agent.replan_counts.initial_plan == 1
    assert action in CARDINAL_ACTIONS
    assert agent.plan_actions

    problem = DeliveryProblem(inst, world=world, twist_stack=stack)
    state = problem.initial_state()
    total_cost = 0.0
    for step_action in agent.plan_actions:
        assert step_action in problem.legal_actions(state)
        state, step_cost = problem.successor(state, step_action)
        total_cost += step_cost

    assert problem.is_goal(state)
    expected = api.plan(inst.start, inst.delivery_stops, instance=inst)
    assert total_cost == pytest.approx(expected.cost)


def test_task1_outputs_are_stamped_and_complete():
    """Task 1 artifacts must carry the 3-member stamp and meet sample contracts."""
    tables = PROJECT_ROOT / "results" / "tables"
    required = [
        "partC_pruning_raw.csv",
        "partC_slip_raw.csv",
        "partC_games_raw.csv",
    ]
    for name in required:
        path = tables / name
        assert path.exists(), f"missing Task 1 output {name}"
        with open(path, "r", encoding="utf-8") as handle:
            assert handle.readline().strip() == f"# {STAMP}"

    pruning = pd.read_csv(tables / "partC_pruning_raw.csv", comment="#")
    assert pruning["pos_idx"].nunique() >= 200
    assert {"depth", "ordering", "ab_evaluations", "saved_vs_mm_pct"} <= set(
        pruning.columns
    )

    slip = pd.read_csv(tables / "partC_slip_raw.csv", comment="#")
    assert len(slip) >= 30
    assert set(slip["slip_p"]) == {0.0, 0.1, 0.2, 0.23, 0.3, 0.5}
    assert (slip.groupby("slip_p").size() >= 10).all()

    games = pd.read_csv(tables / "partC_games_raw.csv", comment="#")
    counts = games["config"].value_counts()
    assert counts.get("Tuned Weights", 0) >= 30
    assert counts.get("Default Weights", 0) >= 30
    assert set(games["outcome"]) <= {"WIN", "DRAW", "LOSS"}
