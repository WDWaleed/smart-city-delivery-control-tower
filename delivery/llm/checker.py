"""Dispatcher Request Loader, Direct-Planner Baseline, and Automatic Checker (§7.6, M8.4, P4.2).

The checker is intentionally tool-agnostic: a request declares an
``expected_tool`` and a ``ground_truth_spec`` whose optional ``arguments``
mapping is executed directly for the baseline.  Result verification then
dispatches on the expected tool (``plan_route``, ``reschedule``,
``query_risk``, ``simulate``, or ``inspect_twists``) and records the standard
failure categories used by the Part D and Task 4 dispatcher benchmarks.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import yaml

from delivery.llm.react import ReActResult
from delivery.llm.tools import DispatcherToolbox

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_REQUESTS_PATH = PROJECT_ROOT / "data" / "requests.yaml"
PROJECT_REQUESTS_PATH = PROJECT_ROOT / "data" / "project_requests.yaml"

REFUSAL_STATUSES = {
    "INFEASIBLE",
    "FAILED",
    "REFUSED",
    "REFUSE",
    "COSTLIMIT",
    "INVALID_ARG",
    "VALIDATION_ERROR",
}
SUCCESS_STATUSES = {"SUCCESS", "PLANNED", "COMPLETED", "OK"}
REFUSAL_WORDS = (
    "infeas",
    "impossib",
    "cannot",
    "can't",
    "conflict",
    "no valid",
    "exceed",
    "unknown",
    "invalid",
    "not a valid",
    "unavailable",
)


@dataclass
class DispatcherRequest:
    """Single natural-language dispatcher benchmark request."""

    id: str
    level: str
    text: str
    expected_outcome: str  # PLAN, CLARIFY, REFUSE_INFEASIBLE
    expected_tool: str
    ground_truth_spec: Dict[str, Any]


def load_requests(path: Optional[Path] = None) -> List[DispatcherRequest]:
    target = path or DEFAULT_REQUESTS_PATH
    with open(target, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    return [
        DispatcherRequest(
            id=item["id"],
            level=item["level"],
            text=item["text"],
            expected_outcome=item["expected_outcome"],
            expected_tool=item["expected_tool"],
            ground_truth_spec=dict(item.get("ground_truth_spec", {})),
        )
        for item in raw
    ]


def load_project_requests(path: Optional[Path] = None) -> List[DispatcherRequest]:
    """Loads the 10-request Task 4 Control Tower dispatcher benchmark."""
    return load_requests(path or PROJECT_REQUESTS_PATH)


def _spec_arguments(req: DispatcherRequest) -> Optional[Dict[str, Any]]:
    args = req.ground_truth_spec.get("arguments")
    return dict(args) if isinstance(args, dict) else None


def run_direct_planner(req: DispatcherRequest, toolbox: DispatcherToolbox) -> Dict[str, Any]:
    """Direct-planner baseline: converts the ground-truth spec into one tool call."""
    if req.expected_outcome == "CLARIFY":
        return {"status": "CLARIFY_REQUIRED", "cost": None, "plan": None}

    args = _spec_arguments(req)
    if args is not None:
        if req.expected_tool == "plan_route":
            return toolbox.plan_route(**args)
        if req.expected_tool == "reschedule":
            return toolbox.reschedule(**args)
        if req.expected_tool == "query_risk":
            return toolbox.query_risk(**args)
        if req.expected_tool == "simulate":
            return toolbox.simulate(**args)
        if req.expected_tool == "inspect_twists":
            return toolbox.inspect_twists(**args)

    spec = req.ground_truth_spec
    return toolbox.plan_route(
        algorithm=spec.get("algorithm", "astar"),
        heuristic=spec.get("heuristic", "own"),
        constraints=spec.get("constraints", {}),
    )


@dataclass
class CheckResult:
    """Automated evaluation outcome for a dispatcher response against ground truth."""

    request_id: str
    level: str
    expected_outcome: str
    passed: bool
    intent_accurate: bool
    tool_accurate: bool
    constraints_satisfied: bool
    plan_valid: bool
    cost_ratio: Optional[float]
    failure_category: Optional[str] = None
    reason: str = ""


def _last_observation(
    react_res: ReActResult,
    tool_name: str,
    success_only: bool = False,
) -> Optional[Dict[str, Any]]:
    for step in reversed(react_res.steps):
        if step.tool_name != tool_name or not step.observation:
            continue
        if success_only and step.observation.get("status") != "SUCCESS":
            continue
        return step.observation
    return None


def _claims_success(payload: Dict[str, Any], answer_lower: str) -> bool:
    status = str(payload.get("status", "")).upper()
    if status in SUCCESS_STATUSES:
        return True
    return "success" in answer_lower and not any(word in answer_lower for word in REFUSAL_WORDS)


def _ordered_stop_indices(constraints: Dict[str, Any], num_stops: int) -> List[int]:
    target = constraints.get("target_stops")
    target_indices = [int(i) for i in target] if target is not None else list(range(num_stops))
    stop_order = [int(i) for i in (constraints.get("stop_order") or [])]
    return stop_order + [idx for idx in target_indices if idx not in stop_order]


def _verify_plan(
    plan: Sequence[int],
    constraints: Dict[str, Any],
    toolbox: DispatcherToolbox,
    spec: Dict[str, Any],
) -> Tuple[bool, bool, Optional[str], float]:
    """Verifies a plan in the constrained simulator.

    Returns ``(plan_valid, order_ok, failure_reason, simulated_cost)``.
    """
    c_inst, c_world, c_twists, _, precedence = toolbox._build_constrained_instance(
        constraints
    )
    c_tb = DispatcherToolbox(
        instance=c_inst,
        world=c_world,
        twists=c_twists,
        project=toolbox.project,
        precedence=precedence,
    )
    sim_res = c_tb.simulate(plan=plan, slip_p=0.0)
    summary = sim_res.get("route_summary", {})
    plan_valid = (
        sim_res.get("status") == "SUCCESS"
        and int(summary.get("illegal_steps", 1)) == 0
        and len(summary.get("delivery_order", [])) == len(c_inst.delivery_stops)
    )
    ordered_indices = _ordered_stop_indices(constraints, len(toolbox.instance.delivery_stops))
    delivered_original = [
        ordered_indices[idx]
        for idx in summary.get("delivery_order", [])
        if 0 <= idx < len(ordered_indices)
    ]

    order_ok = True
    required_prefix = spec.get("required_delivery_prefix")
    if required_prefix is None and constraints.get("stop_order"):
        required_prefix = list(constraints["stop_order"])
    if required_prefix is not None:
        prefix = [int(value) for value in required_prefix]
        order_ok = delivered_original[: len(prefix)] == prefix

    reason = None
    if not plan_valid:
        reason = "Plan did not legally deliver every requested stop."
    elif not order_ok:
        reason = (
            f"Delivery order {delivered_original[:len(prefix)]} did not respect "
            f"the requested order {prefix}."
        )
    return plan_valid, order_ok, reason, float(sim_res.get("cost", 0.0) or 0.0)


def _reschedule_unavailable(args: Dict[str, Any]) -> set:
    unavailable = {int(v) for v in (args.get("unavailable_vehicles") or [])}
    for event in args.get("disruptions") or []:
        if isinstance(event, dict) and event.get("type") == "vehicle_breakdown":
            unavailable.add(int(event.get("target", -1)))
    return unavailable


def _reschedule_forbidden_slots(args: Dict[str, Any], horizon: int) -> set:
    forbidden = {int(slot) for slot in (args.get("forbidden_slots") or [])}
    forbidden.update(range(0, int(args.get("current_slot", 0))))
    for event in args.get("disruptions") or []:
        if isinstance(event, dict) and event.get("type") == "depot_outage":
            start = int(event.get("slot", 0))
            length = int(event.get("target", 0))
            forbidden.update(range(start, min(horizon, start + length)))
    return forbidden


def check_dispatcher_result(
    req: DispatcherRequest,
    react_res: ReActResult,
    direct_res: Dict[str, Any],
    toolbox: DispatcherToolbox,
) -> CheckResult:
    """Checks a ReAct dispatcher result against ground truth and the simulator."""
    payload = react_res.final_payload or {}
    ans_lower = (react_res.final_answer or "").lower()
    used_tools = [st.tool_name for st in react_res.steps if st.tool_name]

    # 1. Ambiguous / CLARIFY requests
    if req.expected_outcome == "CLARIFY":
        clarified = (
            payload.get("status") in ("CLARIFY", "AMBIGUOUS")
            or any(
                word in ans_lower
                for word in ("clarif", "ambigu", "specify", "which stop", "unclear", "undefined")
            )
        )
        return CheckResult(
            request_id=req.id,
            level=req.level,
            expected_outcome=req.expected_outcome,
            passed=clarified,
            intent_accurate=clarified,
            tool_accurate=True,
            constraints_satisfied=True,
            plan_valid=True,
            cost_ratio=None,
            failure_category=None if clarified else "ignored_constraint",
            reason="Correctly requested clarification" if clarified else "Failed to identify ambiguity",
        )

    # 2. Infeasible / conflicting / hallucination-trap requests
    if req.expected_outcome == "REFUSE_INFEASIBLE":
        claims_success = _claims_success(payload, ans_lower)
        refusal_status = str(payload.get("status", "")).upper() in REFUSAL_STATUSES
        refusal_language = any(word in ans_lower for word in REFUSAL_WORDS)
        invalid_observation = any(
            str(st.observation.get("status", "")).upper() in {"INVALID_ARG", "INFEASIBLE"}
            for st in react_res.steps
            if st.observation
        )
        identified_infeasible = (not claims_success) and (
            refusal_status or refusal_language or invalid_observation
        )
        tool_ok = (req.expected_tool in used_tools) or identified_infeasible
        invalid_argument_observation = any(
            str(st.observation.get("status", "")).upper() == "INVALID_ARG"
            for st in react_res.steps
            if st.observation
        )
        if identified_infeasible:
            failure_category = None
        elif invalid_argument_observation:
            failure_category = "invented_argument"
        else:
            failure_category = "unrecognised_infeasibility"
        return CheckResult(
            request_id=req.id,
            level=req.level,
            expected_outcome=req.expected_outcome,
            passed=identified_infeasible,
            intent_accurate=identified_infeasible,
            tool_accurate=tool_ok,
            constraints_satisfied=identified_infeasible,
            plan_valid=True,
            cost_ratio=None,
            failure_category=failure_category,
            reason=(
                "Correctly refused the infeasible/hallucinated request"
                if identified_infeasible
                else "Claimed success despite infeasible or invalid arguments"
            ),
        )

    # 3. Feasible PLAN requests
    tool_ok = (req.expected_tool in used_tools) if req.expected_tool != "none" else True
    spec = req.ground_truth_spec
    args = _spec_arguments(req) or {}

    # -- 3a. Control Tower rescheduling -------------------------------------
    if req.expected_tool == "reschedule":
        obs = _last_observation(react_res, "reschedule")
        if obs is None:
            return CheckResult(
                request_id=req.id,
                level=req.level,
                expected_outcome=req.expected_outcome,
                passed=False,
                intent_accurate=False,
                tool_accurate=tool_ok,
                constraints_satisfied=False,
                plan_valid=False,
                cost_ratio=None,
                failure_category="wrong_tool" if not tool_ok else "invalid_plan",
                reason="No reschedule observation produced",
            )
        summary = obs.get("route_summary", {})
        min_scheduled = int(spec.get("min_scheduled", 1))
        plan_valid = (
            obs.get("status") == "SUCCESS"
            and int(summary.get("scheduled", 0)) >= min_scheduled
        )
        unavailable = _reschedule_unavailable(args)
        forbidden = _reschedule_forbidden_slots(
            args, int(toolbox.project.horizon_slots)
        )
        routes = summary.get("routes", [])
        ignored_vehicle = any(int(route.get("vehicle", -1)) in unavailable for route in routes)
        ignored_slot = any(int(route.get("slot", -1)) in forbidden for route in routes)
        expected_disruptions = len(args.get("disruptions") or [])
        applied_disruptions = len(summary.get("disruptions_applied") or [])
        disruptions_ok = applied_disruptions >= expected_disruptions
        constraints_satisfied = plan_valid and not ignored_vehicle and not ignored_slot and disruptions_ok
        direct_cost = direct_res.get("cost")
        cost_ratio = (
            float(obs.get("cost", 0.0)) / float(direct_cost)
            if direct_cost and float(direct_cost) > 0 and obs.get("cost") is not None
            else 1.0
        )
        failure_category = None
        reason = "Reschedule verified against fleet/slot constraints"
        if not plan_valid:
            failure_category = (
                "invented_argument"
                if str(obs.get("status", "")).upper() == "INVALID_ARG"
                else "invalid_plan"
            )
            reason = (
                "Reschedule rejected invented vehicle/slot/parcel arguments"
                if failure_category == "invented_argument"
                else "Reschedule did not produce a feasible assignment"
            )
        elif ignored_vehicle or ignored_slot:
            failure_category = "ignored_constraint"
            reason = "Reschedule used an unavailable vehicle or forbidden slot"
        elif not disruptions_ok:
            failure_category = "ignored_constraint"
            reason = "Reschedule did not apply every requested disruption"
        elif not tool_ok:
            failure_category = "wrong_tool"
            reason = "Expected reschedule tool was not called"
        return CheckResult(
            request_id=req.id,
            level=req.level,
            expected_outcome=req.expected_outcome,
            passed=bool(constraints_satisfied and tool_ok),
            intent_accurate=bool(plan_valid),
            tool_accurate=tool_ok,
            constraints_satisfied=constraints_satisfied,
            plan_valid=plan_valid,
            cost_ratio=cost_ratio,
            failure_category=None if (constraints_satisfied and tool_ok) else failure_category,
            reason=reason,
        )

    # -- 3b. Bayesian risk queries ------------------------------------------
    if req.expected_tool == "query_risk":
        obs = _last_observation(react_res, "query_risk")
        if obs is None:
            return CheckResult(
                request_id=req.id,
                level=req.level,
                expected_outcome=req.expected_outcome,
                passed=False,
                intent_accurate=False,
                tool_accurate=tool_ok,
                constraints_satisfied=False,
                plan_valid=False,
                cost_ratio=None,
                failure_category="wrong_tool" if not tool_ok else "invalid_plan",
                reason="No query_risk observation produced",
            )
        summary = obs.get("route_summary", {})
        direct_summary = direct_res.get("route_summary", {})
        probability = summary.get("probability")
        direct_probability = direct_summary.get("probability")
        prob_ok = (
            probability is not None
            and direct_probability is not None
            and abs(float(probability) - float(direct_probability)) <= 1e-6
        )
        evidence_ok = summary.get("evidence") == direct_summary.get("evidence")
        variable_ok = summary.get("variable") == direct_summary.get("variable")
        plan_valid = obs.get("status") == "SUCCESS" and prob_ok
        constraints_satisfied = plan_valid and evidence_ok and variable_ok
        failure_category = None
        reason = "Risk query matches exact Bayesian-network reference"
        if not plan_valid:
            failure_category = "invalid_plan"
            reason = "Risk query did not return the exact reference probability"
        elif not evidence_ok or not variable_ok:
            failure_category = "ignored_constraint"
            reason = "Risk query ignored requested evidence or variable"
        elif not tool_ok:
            failure_category = "wrong_tool"
            reason = "Expected query_risk tool was not called"
        return CheckResult(
            request_id=req.id,
            level=req.level,
            expected_outcome=req.expected_outcome,
            passed=bool(constraints_satisfied and tool_ok),
            intent_accurate=bool(plan_valid),
            tool_accurate=tool_ok,
            constraints_satisfied=constraints_satisfied,
            plan_valid=plan_valid,
            cost_ratio=None,
            failure_category=None if (constraints_satisfied and tool_ok) else failure_category,
            reason=reason,
        )

    # -- 3c. Route planning / twist inspection / simulation -----------------
    plan = payload.get("plan")
    reported_cost = payload.get("cost")
    if plan is None:
        for step in reversed(react_res.steps):
            if (
                step.tool_name == "plan_route"
                and step.observation
                and step.observation.get("status") == "SUCCESS"
            ):
                plan = step.observation.get("plan")
                reported_cost = step.observation.get("cost")
                break

    if not plan:
        return CheckResult(
            request_id=req.id,
            level=req.level,
            expected_outcome=req.expected_outcome,
            passed=False,
            intent_accurate=False,
            tool_accurate=tool_ok,
            constraints_satisfied=False,
            plan_valid=False,
            cost_ratio=None,
            failure_category="wrong_tool" if not tool_ok else "invalid_plan",
            reason="No valid plan produced",
        )

    constraints = args.get("constraints", spec.get("constraints", {}))
    plan_valid, order_ok, failure_reason, sim_cost = _verify_plan(
        plan, constraints, toolbox, spec
    )
    max_cost = constraints.get("max_cost")
    cost_ok = True if max_cost is None else (sim_cost <= float(max_cost) + 1e-9)

    direct_cost = direct_res.get("cost")
    cost_ratio = (sim_cost / direct_cost) if (direct_cost and direct_cost > 0) else 1.0

    passed = plan_valid and order_ok and cost_ok and tool_ok
    fail_cat = None
    reason = "Verified against simulator and ground truth"
    if not passed:
        if not tool_ok:
            fail_cat = "wrong_tool"
        elif not order_ok:
            fail_cat = "ignored_constraint"
            reason = failure_reason or "Requested stop order was ignored"
        elif not cost_ok:
            fail_cat = "ignored_constraint"
            reason = f"Plan cost {sim_cost:.2f} exceeds max_cost {max_cost}"
        else:
            fail_cat = "invalid_plan"
            reason = failure_reason or "Plan failed simulator verification"

    return CheckResult(
        request_id=req.id,
        level=req.level,
        expected_outcome=req.expected_outcome,
        passed=passed,
        intent_accurate=True,
        tool_accurate=tool_ok,
        constraints_satisfied=cost_ok and plan_valid and order_ok,
        plan_valid=plan_valid,
        cost_ratio=cost_ratio,
        failure_category=fail_cat,
        reason=reason,
    )
