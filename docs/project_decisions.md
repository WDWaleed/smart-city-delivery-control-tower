# Project Decisions (`PD1`–`PD10`)

Inherited OEL decisions `D1`–`D20` in [decisions.md](decisions.md) remain active for the OEL core (`GridWorld`, `TwistStack`, `DeliveryProblem`, `DeliveryEnv`, `WindowGame`, `CombinedMSTHeuristic`, slip semantics, `T_max`, `C*`, quick/full isolation).

---

## Schedule & Governance

- **Date:** 2026-12-03 (PA0)
  - **Decision:** Keep the fresh 2-commit Git repository pointing to `origin` (`https://github.com/WDWaleed/smart-city-delivery-control-tower.git`). Target Lab 15 demonstration deadline: `2026-12-18`.
  - **Reason:** Confirmed by user at PA0 so OEL history is not pushed to the Semester Project remote.

---

## Fixed Project Decisions (`PD1`–`PD10`)

| ID | Decision | Rationale / Scope |
| --- | --- | --- |
| **PD1** | **OEL Wrapper API:** `delivery/api.py` exposes `plan(start, goals, instance=None, cost_map=None, twists=None, constraints=None)` returning `PlanResult` and `cost(a, b, instance=None, cost_map=None, twists=None)` returning deterministic directed travel cost (`float('inf')` if unreachable). | Reuses `GridWorld`, `TwistStack`, `distance_field` / `astar_search` without duplicating search logic. |
| **PD2** | **Instance & Member Separation:** `config/members.json` stores all 4 members (including Zain Ul Abdin, `534666`) so `STAMP` includes every member on every output. `config/run.yaml` explicitly records `instance_cms_ids: ["513303", "522356", "514549"]` (confirmed at PA1) to preserve OEL city `432382d9`. | Keeps OEL city identical across OEL and Semester Project while ensuring all 4 members appear on every stamped output. |
| **PD3** | **CSP Solver Purity:** `delivery/csp/` implements Backtracking + MRV + Forward Checking and Min-Conflicts **100% from scratch** using standard Python data structures and explicit `np.random.Generator` streams. Never import `python-constraint`, `ortools`, `scipy.optimize`, or `networkx`. | Enforced by `tests/test_no_forbidden_imports.py`. |
| **PD4** | **CSP Horizon & Travel-Time Semantics:** Discrete time slots `0 .. horizon_slots - 1`. Every parcel $i$ has release/deadline window $[e_i, l_i]$ of width `time_window_width_slots`. Travel time between consecutive parcels $(p_1, p_2)$ assigned to vehicle $v$ in slots $(t_1, t_2)$ is verified via OEL `cost(p_1, p_2)` mapped to slot consumption `ceil(cost(p_1, p_2) / speed_cost_per_slot)`. | Grounded directly in OEL `cost(a, b)` and documented in `docs/csp_constraints.md`. |
| **PD5** | **CSP Twist Constraint (f):** Constraint (f) derives directly from active OEL twists (`one_way_streets` and `fog_partial_observability`, plus any parcel class rules): travel-time checks in (d) must use **directed** `cost(a, b)` respecting `one_way_streets` (not symmetric distance). | Integrates OEL twist semantics into fleet scheduling. |
| **PD6** | **Bayesian Network Library Boundary:** `pgmpy` (`DiscreteBayesianNetwork` / `BayesianNetwork`, `TabularCPD`, `VariableElimination`) is permitted **only** inside `delivery/risk/` for representing the BN graph, storing CPTs, and computing exact inference ground truth. CPT estimation uses explicit counting over $\ge 2,000$ simulator runs, and Rejection Sampling (`delivery/risk/sampling.py`) is written **100% from scratch**. `pgmpy.sampling` is forbidden. | Enforced by `tests/test_no_forbidden_imports.py`. |
| **PD7** | **Risk-Aware Edge Cost Formula:** Road cells are scaled using `risk_lambda` and current $P(\text{delay} \mid \text{evidence})$: $c_{\text{risk}} = c \cdot (1 + \lambda \cdot P(\text{delay} \mid \text{evidence}))$. All edge costs remain finite and strictly positive. | Preserves positive-cost invariants and A* admissibility. |
| **PD8** | **Integrated Daily Simulation (`C0`/`C1`/`C2`):** All three configurations are evaluated on **paired** daily seeds (`N >= 10`, default `20` in full mode, `3` in `--quick` mode) with identical parcels, slip RNG streams, and the 3 disruption triggers from `project_extension["disruptions"]`. Paired differences and 95% CIs are reported. | Fair paired comparison with statistical rigor. |
| **PD9** | **LLM 4-Tool Dispatcher & Offline Replay:** Exposes `plan_route`, `simulate`, `reschedule`, and `query_risk`, with `ArgumentValidator` validating every tool call before execution. `data/project_requests.yaml` defines 10 Control Tower requests. `run_all.py` defaults to `--llm-mode replay` using `results/llm_project_cache.jsonl` with an empty-cache guard. | Deterministic offline reproduction + safe argument validation. |
| **PD10** | **Quick vs. Full Isolation (D19):** `--quick` writes exclusively to `results/quick/` and never overwrites official `results/tables/`, `results/figures/`, `results/numbers.json`, or `report/generated_numbers.tex`. | Prevents quick smoke runs from corrupting report artifacts. |
