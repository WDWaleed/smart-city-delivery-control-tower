# Project Decisions (`PD1`–`PD11`)

Inherited OEL decisions `D1`–`D20` in [decisions.md](decisions.md) remain active for the OEL core (`GridWorld`, `TwistStack`, `DeliveryProblem`, `DeliveryEnv`, `WindowGame`, `CombinedMSTHeuristic`, slip semantics, `T_max`, `C*`, quick/full isolation).

---

## Schedule & Governance

- **Date:** 2026-12-03 (PA0)
  - **Decision:** Keep the fresh 2-commit Git repository pointing to `origin` (`https://github.com/WDWaleed/smart-city-delivery-control-tower.git`). Target Lab 15 demonstration deadline: `2026-12-18`.
  - **Reason:** Confirmed by user at PA0 so OEL history is not pushed to the Semester Project remote.
- **Date:** 2026-12-05 (PA3 correction)
  - **Decision:** Restore the existing 3-member OEL stamp (`513303`, `522356`, `514549`) exactly as it was, and record all 4 group members separately in `config/group_members.json` for the report author block only.
  - **Reason:** The group has 4 members, but the stamp requirement uses only the 3 original OEL CMS IDs. The P0.2 four-member change was a plan/execution error; it should have stopped at PA1/PA3. The OEL stamp assets are reusable verbatim and must not be redefined.

---

## Fixed Project Decisions (`PD1`–`PD11`)

| ID | Decision | Rationale / Scope |
| --- | --- | --- |
| **PD1** | **OEL Wrapper API:** `delivery/api.py` exposes `plan(start, goals, instance=None, cost_map=None, twists=None, constraints=None)` returning `PlanResult` and `cost(a, b, instance=None, cost_map=None, twists=None)` returning deterministic directed travel cost (`float('inf')` if unreachable). | Reuses `GridWorld`, `TwistStack`, `distance_field` / `astar_search` without duplicating search logic. |
| **PD2** | **Stamp vs. Group Roster Separation:** `config/members.json` contains exactly the 3 original OEL members (`513303`, `522356`, `514549`) and is the sole source of `STAMP`; every table, figure, console banner, UI tab, and report caption is stamped with those 3 IDs. `config/group_members.json` records all 4 group members (including Zain Ul Abdin, `534666`) and is used only for the IEEE report author block via `\reportauthors`. `config/run.yaml` freezes `instance_cms_ids` to the 3 OEL IDs to preserve city `432382d9`. | Reuses the existing OEL stamp unchanged, keeps the 4-member group on record, and prevents the stamp from drifting from the OEL baseline. |
| **PD3** | **CSP Solver Purity:** `delivery/csp/` implements Backtracking + MRV + Forward Checking and Min-Conflicts **100% from scratch** using standard Python data structures and explicit `np.random.Generator` streams. Never import `python-constraint`, `ortools`, `scipy.optimize`, or `networkx`. | Enforced by `tests/test_no_forbidden_imports.py`. |
| **PD4** | **CSP Horizon & Wave/Trip Semantics (Option A):** Slots `0 .. horizon_slots - 1` are delivery waves. A parcel is assigned to a trip `(vehicle, slot, trip_index)`; each trip carries at most `vehicle_capacity` parcels. A trip's ordered route must satisfy a cumulative travel budget (`sum cost` ≤ `slot_travel_budget`), and inter-wave travel must fit the boundary budget. `time_window_width_slots` bounds the wave. `ceil(cost / speed_cost_per_slot)` is retained as a diagnostic, not as a one-slot-per-edge rule. | Resolves the 60-parcel / 4-vehicle / 8-slot infeasibility; full rationale in `docs/csp_feasibility_analysis.md`. |
| **PD5** | **CSP Twist Constraint (f):** Constraint (f) derives directly from active OEL twists (`one_way_streets`, `fog_partial_observability`, and parcel-class rules): all travel-budget checks in (d) use **directed** `cost(a, b)` respecting `one_way_streets` (not symmetric distance), and `fragile` parcels cannot use mud/ford-only corridors. | Integrates OEL twist semantics into fleet scheduling. |
| **PD6** | **Bayesian Network Library Boundary:** `pgmpy` (`DiscreteBayesianNetwork` / `BayesianNetwork`, `TabularCPD`, `VariableElimination`) is permitted **only** inside `delivery/risk/` for representing the BN graph, storing CPTs, and computing exact inference ground truth. CPT estimation uses explicit counting over $\ge 2,000$ simulator runs, and Rejection Sampling (`delivery/risk/sampling.py`) is written **100% from scratch**. `pgmpy.sampling` is forbidden. | Enforced by `tests/test_no_forbidden_imports.py`. |
| **PD7** | **Risk-Aware Edge Cost Formula:** Road cells are scaled using `risk_lambda` and current $P(\text{delay} \mid \text{evidence})$: $c_{\text{risk}} = c \cdot (1 + \lambda \cdot P(\text{delay} \mid \text{evidence}))$. All edge costs remain finite and strictly positive. | Preserves positive-cost invariants and A* admissibility. |
| **PD8** | **Integrated Daily Simulation (`C0`/`C1`/`C2`):** All three configurations are evaluated on **paired** daily seeds (`N >= 10`, default `20` in full mode, `3` in `--quick` mode) with identical parcels, slip RNG streams, and the 3 disruption triggers from `project_extension["disruptions"]`. Paired differences and 95% CIs are reported. | Fair paired comparison with statistical rigor. |
| **PD9** | **LLM 4-Tool Dispatcher & Offline Replay:** Exposes `plan_route`, `simulate`, `reschedule`, and `query_risk`, with `ArgumentValidator` validating every tool call before execution. `data/project_requests.yaml` defines 10 Control Tower requests. `run_all.py` defaults to `--llm-mode replay` using `results/llm_project_cache.jsonl` with an empty-cache guard. | Deterministic offline reproduction + safe argument validation. |
| **PD10** | **Quick vs. Full Isolation (D19):** `--quick` writes exclusively to `results/quick/` and never overwrites official `results/tables/`, `results/figures/`, `results/numbers.json`, `results/MANIFEST.json`, or `report/generated_numbers.tex`. | Prevents quick smoke runs and tests from corrupting report artifacts. |
| **PD11** | **CSP Feasibility Contract:** The daily generator must certify feasibility (all six constraints, class balance, and travel budgets) before the solver runs. Bounded deterministic resampling is allowed, but the parcel count must never be silently reduced. `charging_bays` limits simultaneous charging events, not vehicle departures. If the stress instance remains over-constrained, report `solved_rate` and final conflicts honestly rather than claiming a solved schedule. | Makes P2/P4 results meaningful and prevents false "solved" claims; details in `docs/csp_feasibility_analysis.md`. |
