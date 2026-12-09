"""Tests for Dispatcher Tools (§7.6, M8.2)."""

import pytest

from delivery.llm.client import MockClient
from delivery.llm.tools import TOOL_SCHEMAS, DispatcherToolbox


def test_tool_schemas_well_formed():
    names = {s["function"]["name"] for s in TOOL_SCHEMAS}
    assert names == {"plan_route", "simulate", "reschedule", "query_risk", "inspect_twists"}


def test_plan_route_and_simulate_deterministic():
    tb = DispatcherToolbox()
    r1 = tb.execute("plan_route", {"algorithm": "astar", "heuristic": "own"})
    r2 = tb.execute("plan_route", {"algorithm": "astar", "heuristic": "own"})

    assert r1["status"] == "SUCCESS"
    assert r1["cost"] == pytest.approx(r2["cost"])
    assert r1["plan"] == r2["plan"]

    sim1 = tb.execute("simulate", {"plan": r1["plan"], "slip_p": 0.0})
    sim2 = tb.execute("simulate", {"plan": r1["plan"], "slip_p": 0.0})
    assert sim1["status"] == "SUCCESS"
    assert sim1["cost"] == pytest.approx(r1["cost"])
    assert sim1["cost"] == pytest.approx(sim2["cost"])


def test_inspect_twists_and_invalid_args():
    tb = DispatcherToolbox()
    res = tb.execute("inspect_twists", {"pos": [4, 20], "fragile_delivered": False})
    assert res["status"] == "SUCCESS"
    assert "active_twists" in res["route_summary"]

    bad_algo = tb.execute("plan_route", {"algorithm": "nonexistent"})
    assert bad_algo["status"] == "INVALID_ARG"

    bad_pos = tb.execute("inspect_twists", {"pos": [999, 999]})
    assert bad_pos["status"] == "INVALID_ARG"


def test_mock_client_scripted_tool_flow():
    client = MockClient(
        responses=[
            {
                "content": "Planning route using A* with own heuristic.",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "function": {"name": "plan_route", "arguments": '{"algorithm": "astar", "heuristic": "own"}'},
                    }
                ],
            }
        ]
    )
    resp = client.generate([{"role": "user", "content": "Find optimal route"}], tools=TOOL_SCHEMAS)
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0]["function"]["name"] == "plan_route"


def test_stop_order_precedence_in_plan_and_simulate():
    tb = DispatcherToolbox()
    constraints = {"stop_order": [3]}
    res = tb.execute(
        "plan_route",
        {"algorithm": "astar", "heuristic": "own", "constraints": constraints},
    )
    assert res["status"] == "SUCCESS"
    ordered = res["route_summary"]["stop_order"]
    assert ordered[0] == 3

    sim = tb.execute("simulate", {"plan": res["plan"], "slip_p": 0.0, "constraints": constraints})
    assert sim["status"] == "SUCCESS"
    assert sim["route_summary"]["illegal_steps"] == 0
    first_position = sim["route_summary"]["delivery_order"][0]
    assert ordered[first_position] == 3


def test_reschedule_and_query_risk_tools():
    tb = DispatcherToolbox()

    reschedule = tb.execute(
        "reschedule",
        {
            "disruptions": [
                {"slot": 6, "type": "vehicle_breakdown", "target": 2}
            ],
            "current_slot": 6,
        },
    )
    assert reschedule["status"] == "SUCCESS"
    assert reschedule["route_summary"]["scheduled"] >= 1
    assert all(
        route["vehicle"] != 2 for route in reschedule["route_summary"]["routes"]
    )

    risk = tb.execute(
        "query_risk",
        {"evidence": {"weather": "rainy", "rush_hour": "peak"}, "variable": "delay"},
    )
    assert risk["status"] == "SUCCESS"
    assert 0.0 <= risk["route_summary"]["probability"] <= 1.0
    assert risk["route_summary"]["evidence"] == {
        "weather": "Rain",
        "rush_hour": "Peak",
    }

    bad_vehicle = tb.execute(
        "reschedule",
        {
            "disruptions": [
                {"slot": 6, "type": "vehicle_breakdown", "target": 9}
            ],
            "current_slot": 6,
        },
    )
    assert bad_vehicle["status"] == "INVALID_ARG"

    bad_evidence = tb.execute(
        "query_risk",
        {"evidence": {"meteor_shower": "Present"}, "variable": "delay"},
    )
    assert bad_evidence["status"] == "INVALID_ARG"
