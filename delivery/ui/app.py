"""Streamlit Control Tower dashboard for the CS-370 Semester Project (P5.1).

Run with:
    streamlit run delivery/ui/app.py

The dashboard has five stamped tabs:
1. City Map & Routing (project route planner, risk overlay, single/multi-vehicle routes)
2. Fleet Schedule (CSP) (Backtracking+MRV+FC vs Min-Conflicts, six checks)
3. Delivery Risk (BN) (exact pgmpy inference vs rejection sampling)
4. Rival Arena (chaser/blocker/interceptor W/D/L replays)
5. LLM Dispatcher (validated ReAct trace over the Control Tower tools)
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure project root is on sys.path when invoked via `streamlit run delivery/ui/app.py`
_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from delivery.instance import get_canonical_instance, get_canonical_project_instance
from delivery.stamp import STAMP, ui_footer, ui_header
from delivery.ui.backend import (
    build_ui_csp_schedule,
    build_ui_risk_context,
    build_configured_instance,
    compute_config_hash,
    get_provider_status,
    load_project_requests,
    render_bn_dag_figure,
    render_map_figure,
    run_ui_dispatcher,
    run_ui_fleet_routes,
    run_ui_plan,
    run_ui_risk_overlay,
    run_ui_risk_query,
    run_ui_rival_game,
    run_ui_rival_series,
)

st.set_page_config(page_title="CS-370 Control Tower", layout="wide")


def _init_session_state() -> None:
    defaults = {
        "map_result": None,
        "map_fleet": None,
        "map_overlay": None,
        "csp_baseline": None,
        "csp_disrupted": None,
        "risk_query_result": None,
        "risk_route": None,
        "arena_result": None,
        "arena_series": None,
        "llm_result": None,
        "llm_text": "",
        "llm_choice": "",
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def _tab_stamp() -> None:
    st.caption(f"Tab Stamp: {STAMP}")


def _render_csp_result(data: dict) -> None:
    """Renders one CSP solution (baseline or rescheduled)."""
    if not data:
        return
    cols = st.columns(4)
    cols[0].metric("Status", data.get("status", "UNKNOWN"))
    cols[1].metric("Parcels", data.get("n_parcels", 0))
    cols[2].metric("Travel Budget", f"{data.get('travel_budget', 0.0):.1f}")
    cols[3].metric("Batch", "FEASIBLE" if data.get("feasible") else "FAILED")

    disruption = data.get("disruption")
    if disruption:
        st.warning(f"Disruption applied: {disruption.get('description', disruption)}")
        details = disruption.get("details") or {}
        st.caption(f"Disruption details: {details}")
    if data.get("blocked_cells"):
        st.caption(f"Closed cells: {data['blocked_cells']}")
    if data.get("forbidden_slots"):
        st.caption(f"Forbidden slots: {data['forbidden_slots']}")
    if data.get("unavailable_vehicles"):
        st.caption(f"Unavailable vehicles: {data['unavailable_vehicles']}")

    if data.get("parcels"):
        st.subheader("Parcel Table")
        st.dataframe(
            pd.DataFrame(data["parcels"]),
            width="stretch",
            hide_index=True,
        )

    st.subheader("Schedule Matrix: Backtracking+MRV+FC vs Min-Conflicts")
    left, right = st.columns(2)
    for column, solver, label in (
        (left, "backtracking", "Backtracking + MRV + FC"),
        (right, "min_conflicts", "Min-Conflicts"),
    ):
        matrix = data["matrix"].get(solver, {"columns": [], "rows": []})
        with column:
            st.caption(label)
            if matrix.get("rows"):
                st.dataframe(
                    pd.DataFrame(matrix["rows"], columns=matrix["columns"]),
                    width="stretch",
                    hide_index=True,
                )
            else:
                st.info("No assignment returned.")

    st.subheader("Six Constraint Checks")
    if data.get("constraints"):
        st.dataframe(
            pd.DataFrame(data["constraints"]),
            width="stretch",
            hide_index=True,
        )

    if data.get("solvers"):
        solver_rows = [
            {"Solver": solver, **values}
            for solver, values in data["solvers"].items()
        ]
        st.subheader("Solver Metrics")
        st.dataframe(
            pd.DataFrame(solver_rows),
            width="stretch",
            hide_index=True,
        )


def _evidence_selectors(
    states: dict,
    prefix: str,
    defaults: dict | None = None,
) -> dict:
    """Renders evidence selectboxes and returns only the observed variables."""
    defaults = defaults or {}
    evidence: dict = {}
    entries = [
        ("weather", "Weather", states.get("weather", [])),
        ("rush_hour", "Rush Hour", states.get("rush_hour", [])),
        ("congestion", "Congestion", states.get("congestion", [])),
    ]
    for cause in ("public_event", "driver_fatigue"):
        if cause in states:
            entries.append((cause, cause.replace("_", " ").title(), states[cause]))
    columns = st.columns(len(entries))
    for column, (variable, label, options) in zip(columns, entries):
        with column:
            choice = st.selectbox(
                label,
                ["(none)"] + list(options),
                index=0,
                key=f"{prefix}_{variable}",
            )
            if choice != "(none)":
                evidence[variable] = choice
    return evidence


def main() -> None:
    _init_session_state()
    ui_header(st)
    st.title("Smart City Delivery Control Tower")

    base_inst = get_canonical_instance()
    project_instance, project = get_canonical_project_instance()

    with st.sidebar:
        st.header("Configuration & Overrides")
        algo = st.selectbox("Algorithm", ["astar", "ucs", "greedy", "bfs", "dls", "ids"], index=0)
        heuristic = st.selectbox("Heuristic", ["own", "b2", "b1", "zero"], index=0)
        depth_limit = st.slider("DLS / IDS Depth Limit", min_value=5, max_value=150, value=80, step=5)
        slip_p = st.slider(
            "Slip Probability (p)",
            min_value=0.0,
            max_value=0.6,
            value=float(base_inst.slip_probability),
            step=0.01,
        )

        st.subheader("Start & Stops")
        start_r = st.number_input(
            "Start Row",
            min_value=0,
            max_value=base_inst.n - 1,
            value=int(base_inst.start[0]),
        )
        start_c = st.number_input(
            "Start Col",
            min_value=0,
            max_value=base_inst.n - 1,
            value=int(base_inst.start[1]),
        )
        stop_indices = st.multiselect(
            "Delivery Stops",
            options=list(range(len(base_inst.delivery_stops))),
            default=list(range(len(base_inst.delivery_stops))),
            format_func=lambda index: f"S{index} at {base_inst.delivery_stops[index]}",
        )
        if not stop_indices:
            st.warning("Select at least one delivery stop; using all canonical stops.")
            stop_indices = list(range(len(base_inst.delivery_stops)))

        st.subheader("Twists")
        use_fog = st.checkbox("fog_partial_observability", value=("fog_partial_observability" in base_inst.twists))
        use_oneway = st.checkbox("one_way_streets", value=("one_way_streets" in base_inst.twists))
        use_fragile = st.checkbox("fragile_parcel", value=("fragile_parcel" in base_inst.twists))
        active_twists = [
            name
            for name, enabled in [
                ("fog_partial_observability", use_fog),
                ("one_way_streets", use_oneway),
                ("fragile_parcel", use_fragile),
            ]
            if enabled
        ]

        st.subheader("Risk & Adversary")
        risk_lambda = st.slider(
            "Risk λ",
            min_value=0.0,
            max_value=3.0,
            value=float(project.risk_lambda),
            step=0.01,
        )
        st.text(f"Assigned rival: {base_inst.adversary}")
        rival_depth = st.slider(
            "Rival Search Depth (plies)",
            min_value=1,
            max_value=6,
            value=int(base_inst.adversary_search_depth),
        )
        window_radius = st.slider("Window Radius (Chebyshev)", min_value=2, max_value=8, value=4)
        seed_str = st.text_input("RNG Seed", value=str(base_inst.seed))
        try:
            seed = int(seed_str.strip())
            if seed < 0:
                raise ValueError("Seed must be non-negative.")
        except ValueError:
            st.sidebar.error("RNG Seed must be a non-negative integer; using canonical seed.")
            seed = int(base_inst.seed)

    try:
        inst = build_configured_instance(
            slip_probability=slip_p,
            start=(int(start_r), int(start_c)),
            stops=[base_inst.delivery_stops[index] for index in stop_indices],
            twists=active_twists,
            rival_depth=int(rival_depth),
            seed=int(seed),
        )
    except ValueError as err:
        st.error(f"Invalid override configuration: {err}")
        ui_footer(st)
        return

    cfg = {
        "algo": algo,
        "heuristic": heuristic,
        "depth_limit": depth_limit,
        "slip_p": slip_p,
        "start": [int(start_r), int(start_c)],
        "stops": list(stop_indices),
        "twists": active_twists,
        "risk_lambda": risk_lambda,
        "rival_depth": rival_depth,
        "window_radius": window_radius,
        "seed": int(seed),
    }
    cfg_hash = compute_config_hash(cfg)

    tab_map, tab_csp, tab_risk, tab_rival, tab_llm = st.tabs(
        [
            "1. City Map & Routing",
            "2. Fleet Schedule (CSP)",
            "3. Delivery Risk (BN)",
            "4. Rival Arena",
            "5. LLM Dispatcher",
        ]
    )

    # ------------------------------------------------------------------
    # Tab 1: City Map & Routing
    # ------------------------------------------------------------------
    with tab_map:
        _tab_stamp()
        map_column, info_column = st.columns([1.25, 1.0])
        with info_column:
            st.subheader("Control Tower Route Planner")
            route_mode = st.radio(
                "Route View",
                ["Single route", "Per-vehicle fleet routes"],
                horizontal=True,
                key="map_mode",
            )
            use_risk = st.checkbox(
                "Use risk-aware cost overlay",
                value=False,
                key="map_use_risk",
            )
            overlay_context = st.session_state.get("map_overlay")
            if overlay_context and overlay_context.get("cfg_hash") != cfg_hash:
                overlay_context = None
                st.session_state["map_overlay"] = None

            if use_risk:
                with st.expander("Risk overlay controls", expanded=False):
                    risk_ctx = build_ui_risk_context(2000)
                    risk_states = risk_ctx["states"]
                    evidence = _evidence_selectors(
                        risk_states,
                        prefix="map_risk",
                        defaults={
                            "weather": "Rain",
                            "rush_hour": "Peak",
                            "public_event": "Present",
                        },
                    )
                    bounds_cols = st.columns(4)
                    row0 = bounds_cols[0].number_input(
                        "Row start", min_value=0, max_value=inst.n - 1, value=0, key="map_row0"
                    )
                    col0 = bounds_cols[1].number_input(
                        "Col start", min_value=0, max_value=inst.n - 1, value=15, key="map_col0"
                    )
                    row1 = bounds_cols[2].number_input(
                        "Row end", min_value=0, max_value=inst.n - 1, value=10, key="map_row1"
                    )
                    col1 = bounds_cols[3].number_input(
                        "Col end", min_value=0, max_value=inst.n - 1, value=21, key="map_col1"
                    )
                    if st.button("Build Risk Overlay", key="map_overlay_btn"):
                        st.session_state["map_overlay"] = {
                            "cfg_hash": cfg_hash,
                            **run_ui_risk_overlay(
                                inst,
                                project,
                                risk_lambda=risk_lambda,
                                evidence=evidence,
                                corridor_bounds=(row0, col0, row1, col1),
                                n_episodes=2000,
                                include_route_change=False,
                            ),
                        }
                overlay_context = st.session_state.get("map_overlay")
                if overlay_context:
                    summary = overlay_context["summary"]
                    st.success(
                        f"Overlay ready: P(delay) corridor "
                        f"{summary['corridor_probabilities'].get('UI corridor', 0.0):.3f} | "
                        f"λ={summary['risk_lambda']:.2f}"
                    )
                else:
                    st.info("Build the overlay to use real BN risk costs and the heatmap.")

            if st.button("Plan Route", type="primary", key="map_plan_btn"):
                cost_map = None
                if use_risk and overlay_context:
                    cost_map = overlay_context["overlay"].cost_map
                if route_mode == "Single route":
                    st.session_state["map_result"] = run_ui_plan(
                        inst,
                        algo=algo,
                        heuristic=heuristic,
                        depth_limit=int(depth_limit),
                        cost_map=cost_map,
                    )
                    st.session_state["map_fleet"] = None
                else:
                    st.session_state["map_fleet"] = run_ui_fleet_routes(
                        inst,
                        project,
                        n_parcels=12,
                        seed=int(seed),
                        risk_cost_map=cost_map,
                    )
                    st.session_state["map_result"] = None

            plan_result = st.session_state.get("map_result")
            fleet_result = st.session_state.get("map_fleet")
            if plan_result:
                st.divider()
                st.subheader("Single-Route Result")
                if not plan_result["success"]:
                    st.warning(
                        f"Planner terminated without a full solution: "
                        f"{plan_result['status']} ({plan_result['failure_reason'] or 'limit reached'})"
                    )
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Status", plan_result["status"])
                m2.metric(
                    "Cost",
                    f"{plan_result['cost']:.1f}" if plan_result["cost"] is not None else "N/A",
                )
                m3.metric("Actions", plan_result["length"])
                m4.metric("Expanded", f"{plan_result['expanded']:,}")
                st.caption(
                    f"Generated: {plan_result['generated']:,} | "
                    f"Peak stored: {plan_result['peak_stored']:,} | "
                    f"Time: {plan_result['duration_s']:.4f}s"
                )
            elif fleet_result:
                st.divider()
                st.subheader("Fleet Route Result")
                st.metric("Status", fleet_result["status"])
                if fleet_result.get("total_cost") is not None:
                    st.metric("Total Plan Cost", f"{fleet_result['total_cost']:.1f}")
                if fleet_result.get("routes"):
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "Trip": route["label"],
                                    "Parcels": ", ".join(f"P{pid}" for pid in route["parcels"]),
                                    "Cost": round(route["cost"], 2),
                                }
                                for route in fleet_result["routes"]
                            ]
                        ),
                        width="stretch",
                        hide_index=True,
                    )
                else:
                    st.warning(fleet_result.get("message", "No fleet routes returned."))
            else:
                st.info("Click 'Plan Route' to compute the current configuration.")

        with map_column:
            map_placeholder = st.empty()
            overlay_context = st.session_state.get("map_overlay") if use_risk else None
            risk_probabilities = (
                overlay_context["overlay"].delay_probabilities
                if overlay_context
                else None
            )
            plan_result = st.session_state.get("map_result")
            fleet_result = st.session_state.get("map_fleet")
            if fleet_result and fleet_result.get("routes"):
                fig = render_map_figure(
                    inst,
                    routes=fleet_result["routes"],
                    risk_probabilities=risk_probabilities,
                    title=f"Multi-Vehicle Routes ({inst.id})",
                )
            elif plan_result and plan_result.get("trajectory"):
                fig = render_map_figure(
                    inst,
                    trajectory=plan_result["trajectory"],
                    risk_probabilities=risk_probabilities,
                    title=f"Control Tower Route ({inst.id})",
                )
            else:
                fig = render_map_figure(
                    inst,
                    risk_probabilities=risk_probabilities,
                    title=f"City Map ({inst.id})",
                )
            map_placeholder.pyplot(fig)
            plt.close(fig)

    # ------------------------------------------------------------------
    # Tab 2: Fleet Schedule (CSP)
    # ------------------------------------------------------------------
    with tab_csp:
        _tab_stamp()
        st.subheader("Fleet Schedule (CSP)")
        st.caption(
            f"Fleet {project.fleet_size} | capacity {project.vehicle_capacity} | "
            f"horizon {project.horizon_slots} slots | charging bays {project.charging_bays}"
        )
        control_a, control_b, control_c = st.columns([1.0, 1.0, 1.0])
        n_parcels = control_a.slider(
            "Parcels in batch",
            min_value=6,
            max_value=20,
            value=12,
            step=1,
            key="csp_n_parcels",
        )
        csp_seed = control_b.number_input(
            "Batch seed",
            min_value=0,
            max_value=999_999,
            value=20260,
            step=1,
            key="csp_seed",
        )
        if control_c.button("Generate Schedule", type="primary", key="csp_generate"):
            with st.spinner("Generating a certified batch and solving both CSPs..."):
                st.session_state["csp_baseline"] = build_ui_csp_schedule(
                    project_instance,
                    project,
                    n_parcels=int(n_parcels),
                    seed=int(csp_seed),
                )
                st.session_state["csp_disrupted"] = None

        baseline = st.session_state.get("csp_baseline")
        if baseline:
            _render_csp_result(baseline)
            with st.expander("Inject disruption & reschedule", expanded=False):
                d_cols = st.columns(3)
                disruption_type = d_cols[0].selectbox(
                    "Disruption type",
                    [
                        "vehicle_breakdown",
                        "road_closure",
                        "rush_parcel",
                        "depot_outage",
                        "rival_swarm",
                    ],
                    key="csp_disruption_type",
                )
                target = d_cols[1].number_input(
                    "Target",
                    min_value=0,
                    max_value=max(project.fleet_size - 1, 8),
                    value=0,
                    step=1,
                    key="csp_disruption_target",
                )
                slot = d_cols[2].number_input(
                    "Slot",
                    min_value=0,
                    max_value=project.horizon_slots - 1,
                    value=3,
                    step=1,
                    key="csp_disruption_slot",
                )
                if st.button("Inject & Reschedule", key="csp_reschedule"):
                    with st.spinner("Applying the disruption and rescheduling feasible parcels..."):
                        st.session_state["csp_disrupted"] = build_ui_csp_schedule(
                            project_instance,
                            project,
                            n_parcels=int(n_parcels),
                            seed=int(csp_seed),
                            disruption={
                                "type": disruption_type,
                                "target": int(target),
                                "slot": int(slot),
                            },
                        )
            disrupted = st.session_state.get("csp_disrupted")
            if disrupted:
                st.divider()
                st.subheader("Rescheduled Day")
                _render_csp_result(disrupted)
        else:
            st.info(
                "Generate a certified daily batch to compare Backtracking+MRV+FC "
                "with Min-Conflicts across all six constraints."
            )

    # ------------------------------------------------------------------
    # Tab 3: Delivery Risk (BN)
    # ------------------------------------------------------------------
    with tab_risk:
        _tab_stamp()
        st.subheader("Delivery Risk Bayesian Network")
        risk_ctx = build_ui_risk_context(2000)
        risk_states = risk_ctx["states"]
        st.caption(
            f"Counted from {risk_ctx['n_episodes']:,} simulated episodes | "
            f"extra causes: {', '.join(project.bn_extra_causes)}"
        )

        graph_column, query_column = st.columns([1.0, 1.1])
        with graph_column:
            graph_fig = render_bn_dag_figure(risk_ctx["model"], risk_ctx["dataset"])
            st.pyplot(graph_fig)
            plt.close(graph_fig)

        with query_column:
            evidence = _evidence_selectors(risk_states, prefix="risk_query")
            query_variable = st.selectbox(
                "Query variable",
                ["delay", "congestion"],
                key="risk_query_variable",
            )
            query_state = st.selectbox(
                "Query state",
                risk_states[query_variable],
                index=len(risk_states[query_variable]) - 1,
                key="risk_query_state",
            )
            n_samples = st.slider(
                "Rejection samples",
                min_value=1000,
                max_value=20_000,
                value=5000,
                step=1000,
                key="risk_n_samples",
            )
            if st.button("Run Exact vs Sampling Query", type="primary", key="risk_query_btn"):
                st.session_state["risk_query_result"] = run_ui_risk_query(
                    evidence=evidence,
                    variable=query_variable,
                    query_state=query_state,
                    n_samples=int(n_samples),
                    seed=7,
                    n_episodes=2000,
                )

            query_result = st.session_state.get("risk_query_result")
            if query_result:
                exact = query_result["exact"]
                sampling = query_result["sampling"]
                m1, m2, m3 = st.columns(3)
                m1.metric(
                    f"Exact P({query_result['query_state']})",
                    f"{exact['estimate']:.4f}",
                )
                m2.metric(
                    "Rejection Estimate",
                    f"{sampling['estimate']:.4f}",
                )
                m3.metric("Abs Error", f"{sampling['abs_error_vs_exact']:.4f}")
                st.caption(
                    f"Accepted {sampling['accepted_count']:,} / "
                    f"{sampling['n_samples']:,} samples "
                    f"({sampling['acceptance_rate']:.2%}) | "
                    f"exact {exact['runtime_s']:.3f}s | "
                    f"sampling {sampling['runtime_s']:.3f}s"
                )
                probability_rows = [
                    {
                        "State": state,
                        "Exact": exact["probabilities"].get(state, 0.0),
                        "Rejection": sampling.get("probabilities", {}).get(state, 0.0),
                    }
                    for state in risk_states[query_result["variable"]]
                ]
                st.dataframe(
                    pd.DataFrame(probability_rows),
                    width="stretch",
                    hide_index=True,
                )

        st.divider()
        st.subheader("Risk-Adjusted Route Comparison")
        compare_cols = st.columns([0.9, 0.9, 0.9, 0.9, 1.2])
        row0 = compare_cols[0].number_input(
            "Corridor row start", min_value=0, max_value=inst.n - 1, value=0, key="risk_row0"
        )
        col0 = compare_cols[1].number_input(
            "Corridor col start", min_value=0, max_value=inst.n - 1, value=15, key="risk_col0"
        )
        row1 = compare_cols[2].number_input(
            "Corridor row end", min_value=0, max_value=inst.n - 1, value=10, key="risk_row1"
        )
        col1 = compare_cols[3].number_input(
            "Corridor col end", min_value=0, max_value=inst.n - 1, value=21, key="risk_col1"
        )
        if compare_cols[4].button("Compare Routes", key="risk_route_btn"):
            st.session_state["risk_route"] = run_ui_risk_overlay(
                inst,
                project,
                risk_lambda=risk_lambda,
                evidence=evidence,
                corridor_bounds=(row0, col0, row1, col1),
                n_episodes=2000,
                include_route_change=True,
                route_goals=inst.delivery_stops,
            )

        route_context = st.session_state.get("risk_route")
        if route_context:
            demo = route_context.get("demo")
            if demo:
                summary = demo.summary()
                m1, m2, m3 = st.columns(3)
                m1.metric("Baseline Cost", f"{summary['baseline_cost']:.1f}")
                m2.metric("Risk Cost", f"{summary['risk_cost']:.1f}")
                m3.metric("Route Changed", "YES" if summary["changed"] else "NO")
                st.caption(
                    f"Baseline cost under risk map: "
                    f"{summary['baseline_cost_under_risk']:.1f} | "
                    f"new cells {summary['new_cells']} | removed cells {summary['removed_cells']}"
                )
                routes = [
                    {
                        "trajectory": demo.baseline_plan.trajectory,
                        "label": "Baseline",
                        "color": "#546e7a",
                    },
                    {
                        "trajectory": demo.risk_plan.trajectory,
                        "label": "Risk-aware",
                        "color": "#e53935",
                    },
                ]
                route_fig = render_map_figure(
                    inst,
                    routes=routes,
                    risk_probabilities=route_context["overlay"].delay_probabilities,
                    title="Risk-Aware Route Comparison",
                )
                st.pyplot(route_fig)
                plt.close(route_fig)
            else:
                st.warning(
                    "Route comparison could not be planned: "
                    f"{route_context.get('demo_error', 'unknown error')}"
                )
        else:
            st.info(
                "Choose a corridor and click 'Compare Routes' to see the baseline "
                "route against the λ-scaled risk route."
            )

    # ------------------------------------------------------------------
    # Tab 4: Rival Arena
    # ------------------------------------------------------------------
    with tab_rival:
        _tab_stamp()
        st.subheader("Rival Arena")
        st.caption(
            "Hybrid strategic A* + tactical Alpha-Beta versus the assigned "
            "chaser, blocker, or interceptor policy."
        )
        arena_cols = st.columns([1.0, 0.8, 1.0, 1.0])
        rival_kind = arena_cols[0].selectbox(
            "Rival policy",
            ["chaser", "blocker", "interceptor"],
            index=["chaser", "blocker", "interceptor"].index(
                base_inst.adversary if base_inst.adversary in {"chaser", "blocker", "interceptor"} else "chaser"
            ),
            key="arena_kind",
        )
        n_games = arena_cols[1].selectbox("Games", [1, 3, 5], index=0, key="arena_games")
        arena_depth = arena_cols[2].slider(
            "Rival depth", min_value=1, max_value=6, value=int(rival_depth), key="arena_depth"
        )
        use_tuned = arena_cols[3].checkbox(
            "Use tuned weights", value=True, key="arena_tuned"
        )
        with st.expander("Evaluation weight controls", expanded=False):
            w_cols = st.columns(5)
            w_delivered = w_cols[0].number_input("w_delivered", value=350.0, step=10.0, key="arena_w_delivered")
            w_remaining = w_cols[1].number_input("w_remaining_route", value=-300.0, step=10.0, key="arena_w_remaining")
            w_rival = w_cols[2].number_input("w_rival_dist", value=180.0, step=10.0, key="arena_w_rival")
            w_mobility = w_cols[3].number_input("w_mobility", value=70.0, step=10.0, key="arena_w_mobility")
            w_margin = w_cols[4].number_input("w_cost_margin", value=50.0, step=10.0, key="arena_w_margin")
        weights_override = {
            "w_delivered": float(w_delivered),
            "w_remaining_route": float(w_remaining),
            "w_rival_dist": float(w_rival),
            "w_mobility": float(w_mobility),
            "w_cost_margin": float(w_margin),
        }

        if st.button("Play Game", type="primary", key="arena_play"):
            with st.spinner(f"Playing {n_games} game(s) against the {rival_kind}..."):
                if int(n_games) == 1:
                    st.session_state["arena_result"] = run_ui_rival_game(
                        inst,
                        window_radius=int(window_radius),
                        use_tuned_weights=use_tuned,
                        max_steps=150,
                        rival_kind=rival_kind,
                        rival_depth=int(arena_depth),
                        weights_override=weights_override,
                    )
                    st.session_state["arena_series"] = None
                else:
                    st.session_state["arena_series"] = run_ui_rival_series(
                        inst,
                        n_games=int(n_games),
                        window_radius=int(window_radius),
                        use_tuned_weights=use_tuned,
                        max_steps=150,
                        rival_kind=rival_kind,
                        rival_depth=int(arena_depth),
                        weights_override=weights_override,
                    )
                    st.session_state["arena_result"] = None

        arena_result = st.session_state.get("arena_result")
        arena_series = st.session_state.get("arena_series")
        if arena_result:
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Result", arena_result["result"])
            m2.metric("Outcome", arena_result["outcome"])
            m3.metric("Steps", arena_result["total_steps"])
            m4.metric("Slip Replans", arena_result["replans"].get("slip", 0))
            st.json(arena_result["replans"])

            trajectory = arena_result["trajectory"]
            if trajectory:
                step = st.slider(
                    "Replay step",
                    min_value=0,
                    max_value=len(trajectory) - 1,
                    value=len(trajectory) - 1,
                    key="arena_replay_step",
                )
                map_col, info_col = st.columns([1.2, 1.0])
                with map_col:
                    replay_fig = render_map_figure(
                        inst,
                        agent_pos=trajectory[step],
                        rival_pos=arena_result["rival_pos"],
                        trajectory=trajectory[: step + 1],
                        title=f"Rival Replay: {arena_result['rival_kind']} ({arena_result['outcome']})",
                    )
                    st.pyplot(replay_fig)
                    plt.close(replay_fig)
                with info_col:
                    st.metric("Total Cost", f"{arena_result['total_cost']:.1f}")
                    st.metric("Delivered", bin(arena_result["delivered_mask"]).count("1"))
                    st.caption(
                        f"Tactical moves: {arena_result['tactical_moves']} | "
                        f"Strategic moves: {arena_result['strategic_moves']}"
                    )
        elif arena_series:
            m1, m2, m3 = st.columns(3)
            m1.metric("Record", arena_series["record"])
            m2.metric("Wins", arena_series["wins"])
            m3.metric("Rival", arena_series["rival_kind"])
            st.dataframe(
                pd.DataFrame(arena_series["games"]),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("Choose a rival policy and click 'Play Game'.")

    # ------------------------------------------------------------------
    # Tab 5: LLM Dispatcher
    # ------------------------------------------------------------------
    with tab_llm:
        _tab_stamp()
        st.subheader("LLM Dispatcher")
        provider_status = get_provider_status()
        st.info(
            f"**Provider:** `{provider_status['provider']}` | "
            f"**Model:** `{provider_status['model']}` | "
            f"**API Key Configured:** `{provider_status['key_configured']}` "
            "(secrets are never displayed)"
        )
        st.caption(
            "Required tools: plan_route, simulate, reschedule, query_risk "
            "(plus inspect_twists for twist evidence)."
        )

        request_catalog = load_project_requests()
        catalog_options = ["Custom"] + [
            f"{request['id']} — {request['level']}" for request in request_catalog
        ]
        request_choice = st.selectbox(
            "Benchmark request",
            catalog_options,
            index=1 if request_catalog else 0,
            key="llm_request_choice",
        )
        if request_choice != "Custom":
            selected_id = request_choice.split(" — ")[0]
            selected = next(
                (request for request in request_catalog if request["id"] == selected_id),
                request_catalog[0],
            )
            if st.session_state.get("llm_choice") != request_choice:
                st.session_state["llm_text"] = selected["text"]
                st.session_state["llm_choice"] = request_choice
        elif not st.session_state.get("llm_text"):
            st.session_state["llm_text"] = (
                "What is the probability of delay when it is raining during peak "
                "rush hour with a public event ongoing?"
            )

        request_text = st.text_area(
            "Natural-language request",
            height=110,
            key="llm_text",
        )
        dispatch_cols = st.columns([1.0, 1.0, 1.0])
        llm_mode = dispatch_cols[0].selectbox(
            "Execution mode",
            ["mock", "replay", "live"],
            index=1,
            key="llm_mode",
        )
        use_validation = dispatch_cols[1].checkbox(
            "Argument validation & self-repair",
            value=True,
            key="llm_validation",
        )
        if llm_mode == "live":
            st.warning(
                "Live mode sends this request to the configured hosted model. "
                "Choose replay for the committed offline dispatcher cache."
            )
        if dispatch_cols[2].button("Dispatch Request", type="primary", key="llm_dispatch"):
            try:
                st.session_state["llm_result"] = run_ui_dispatcher(
                    inst,
                    request_text=request_text,
                    llm_mode=llm_mode,
                    use_validation=use_validation,
                    project_mode=(llm_mode != "live"),
                    request_id=(
                        request_choice.split(" — ")[0]
                        if request_choice != "Custom"
                        else "UI-CUSTOM"
                    ),
                )
            except Exception as exc:  # noqa: BLE001 - surface provider errors in the UI
                st.error(f"Dispatcher error: {exc}")

        llm_result = st.session_state.get("llm_result")
        if llm_result:
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Status", llm_result["status"])
            m2.metric("Tool Calls", llm_result["tool_calls_count"])
            m3.metric("Validation", llm_result["validation_interventions"])
            m4.metric("Latency", f"{llm_result['total_latency_seconds']:.2f}s")
            st.write("**Final Answer:**", llm_result["final_answer"])
            steps = llm_result.get("steps") or []
            if steps:
                st.subheader("Sense–Reason–Action Trace")
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "Step": step.get("step"),
                                "Reason": step.get("reason_summary"),
                                "Tool": step.get("tool_name") or "—",
                                "Validation Error": step.get("validation_error") or "",
                                "Cached": step.get("cached"),
                            }
                            for step in steps
                        ]
                    ),
                    width="stretch",
                    hide_index=True,
                )
                with st.expander("Full tool arguments and observations", expanded=False):
                    st.json(steps)

    ui_footer(st)


if __name__ == "__main__":
    main()
