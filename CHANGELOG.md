# Changelog

All notable changes to the **CS-370 Semester Project: Smart City Delivery Control Tower** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] - 2026-12-16 (P6 — Release: Reproduction, IEEE Report & Lab 15)

### Added
- `run_all.py`: dependency-aware single-command reproduction over the nine Semester Project stages (`task1_pruning`, `task1_slip`, `task1_games`, `task2_csp`, `task3_risk`, `task4_dispatcher`, `task4_integration`, `failure`, `numbers`), with `--quick`, `--only`, `--all`, and full/quick manifests.
- `delivery/experiments/numbers.py`: canonical-versus-`timing` metrics export, deterministic `results/numbers.json`, and generation of `report/generated_numbers.tex`.
- `tests/test_reproducibility.py`: clean-clone determinism test that creates a fresh virtual environment, runs the quick pipeline twice, compares every non-timing output, and verifies official-artifact hashes are unchanged.
- Pinned `requirements.txt` and `pyproject.toml` dependency set for reproducible installs.
- IEEE two-column report (`report/main.tex`, `report/main.docx`) covering Tasks 1-4, with figures, paired-difference tables, a failure-analysis table, a nine-stage pipeline table, and the required Ethics section.
- `report/check_numbers.py`: report gate for generated numeric macros, stamped captions, figure files, and bibliography citations.
- Lab 15 preparation: `docs/project_code_walkthrough.md`, `docs/project_viva_qa.md` (48 Q&As), and `docs/lab15_demo_script.md` (5-7 minute live demo).
- `v2.0.0-rc.1` release candidate and `v2.0.0` release tag.

### Changed
- `README.md` now documents the full reproduction workflow, quick-mode isolation, the nine official stages, project regeneration, UI tabs, and the final verification commands.
- Report top-of-page stamp banner removed while retaining stamps on tables, figures, captions, console banners, and UI screenshots; the report author block still lists all four group members.
- Official Task 1-4 tables, figures, `results/numbers.json`, and `report/generated_numbers.tex` regenerated from the completed full pipeline run.
- Runtime, latency, and speedup columns moved into the separate `timing` section and excluded from the determinism contract; canonical metric values remain deterministic.
- Dispatcher safeguard wording aligned with the implemented design: pre-execution validation, deterministic tool execution (A* planning, CSP rescheduling), explicit infeasibility, deterministic replay, and stamped audit traces.

### Fixed
- Restored the existing 3-member OEL stamp (`513303`, `522356`, `514549`). The P0.2 four-member change was reverted after PA3 clarification: the group has 4 members, but only the 3 original OEL CMS IDs belong in `STAMP`.
- `config/members.json` is once again the 3-member OEL file; `config/group_members.json` records all 4 members for the report author block only.
- `pytest` no longer mutates tracked artifacts: `export_numbers(write=False)` is used by contract tests, quick mode writes only under `results/quick/`, and the Stage 1 benchmark test writes to `tmp_path`.
- Corrected the canonical facts in the report and README: instance `432382d9` has the two OEL twists `fog_partial_observability` and `one_way_streets`; the project extension uses `cold_chain` and `hazmat`; the three triggers are road closure (slot 3), rush parcel (slot 4), and vehicle breakdown (slot 6).

### Verified
- `pytest -q`: **256 passed, 1 deselected** (191.97s).
- `pytest -m slow -q`: **1 passed, 256 deselected** (342.51s); clean-clone two-run determinism and official-artifact hash isolation both pass.
- `python run_all.py`: **9/9 stages COMPLETED**, 1450.1676s, all completeness flags true.
- `python run_all.py --quick`: **9/9 stages COMPLETED**, 114.625s, official artifacts unchanged.
- `python report/check_numbers.py`: **PASSED** — 24 stamped captions, 39/67 macros verified, 11 figures, all citations present.
- Report length: **9 pages** (compiled TeX PDF) and **10 pages** (Word DOCX), within the required 8-10 pages including references.
- Full release gate: `git status` clean after the release commit, no live LLM calls, and `v2.0.0` tag created.

## [1.5.0] - 2026-12-11 (P5 — Control Tower Dashboard)

### Added
- `delivery/ui/app.py`: five stamped Streamlit tabs over the shared project backends — **City Map & Routing** (single/per-vehicle routes, risk overlay, live start/stop/twist/slip/λ controls), **Fleet Schedule** (12-parcel batch, both CSP solvers, six constraint checks, disruption injection), **Delivery Risk** (stamped BN DAG, exact vs rejection sampling, risk-adjusted route comparison), **Rival Arena** (chaser/blocker/interceptor replays), and **LLM Dispatcher** (replay/mock/live modes, validated 5-tool trace).
- `delivery/ui/backend.py`: thin UI parity layer with `build_configured_instance`, `run_ui_plan`, `run_ui_fleet_routes`, `build_ui_csp_schedule`, `build_ui_risk_context`, `run_ui_risk_query`, `run_ui_risk_overlay`, `run_ui_dispatcher`, and cached batch/risk contexts; no second planner, CSP solver, BN, or dispatcher implementation.
- `tests/test_ui_control_tower.py` (5 tests): five tabs with header/tab/footer stamps, CSP and disruption reschedule parity with all six constraints, exact/rejection BN parity, and dispatcher parity with the validator toggle.
- `docs/project_ui_manual_test.md`: PA5 checklist covering the normal day, disruption day, dispatcher request, live one-parameter change, all five tabs, stamp checks, and honest edge cases.
- `docs/project_viva_live_changes.md`: measured UI/CLI parity drills for `slip_probability`, `stop`, `twist`, `risk_lambda`, and `disruption_slot`, including cold/warm cache notes and exact commands.
- `report/figures/ui_*.png`: seven stamped full-page captures — six required states plus a supplementary Tab 1 risk-overlay state.

### Fixed
- `run_ui_risk_query` now returns `sampling.probabilities`, so the Tab 3 state table shows the rejection-sampling column instead of zeroes; `tests/test_ui_control_tower.py` asserts parity with the direct sampler.

### Changed
- Tab 1 now uses project wording — `Control Tower Route Planner` and `Control Tower Route (<instance>)` — instead of the legacy OEL labels.
- The UI manual record uses the plain Tab 1 route as the primary screenshot so its base cell colours match the live app; the risk-tinted overlay remains a separate stamped evidence image.

### Verified
- `pytest -q`: **252 passed, 1 deselected** (165.81s).
- `streamlit run delivery/ui/app.py`: starts cleanly; all five tabs render the header, tab, and footer stamps.
- Manual walkthrough: normal day across Tabs 1–5, disruption day (`vehicle_breakdown` slot 3, `depot_outage` slots 2/6), P4-01 success, and P4-05 validator repair all pass; screenshots saved under `report/figures/`.
- Five required live-change drills (median): slip `1.811 s`, stop `1.689 s`, twist `1.486 s`, risk λ `0.439 s` warm (`3.229 s` cold context; `23.410 s` first-ever cold), disruption slot `0.003 s` warm (`1.258 s` first slot); every drill is ≤ `300 s`.
- Tab 3: exact `P(Delayed) = 0.3869`, rejection `0.3928`, absolute error `0.0059`.
- Tab 2: 12-parcel batch `SOLVED`, budget `460.0`, all six constraints `PASS`; disruption reschedules keep the slot/vehicle restriction visible.
- Tab 4: chaser replay `LOSS (CAPTURED)`, 53 steps, 2 slip replans.
- Tab 5: P4-01 replay `COMPLETED`, 1 tool call, 0 validation interventions; P4-05 records and repairs the invalid first call.

## [1.4.0] - 2026-12-10 (P4 — Task 4 Integrated System & Dispatcher)

### Added
- `delivery/control_tower/disruptions.py`: deterministic handlers for all five disruption types (`road_closure`, `vehicle_breakdown`, `rush_parcel`, `depot_outage`, `rival_swarm`), a mutable `DisruptionState`, safe road-segment selection that never strands the depot or an active parcel destination, and the canonical three-trigger parser.
- `delivery/control_tower/sim_loop.py`: the integrated daily loop over every slot `0 .. horizon_slots - 1`, with `C0` (naive ID-order packing + OEL routing), `C1` (Backtracking+MRV+FC / Min-Conflicts scheduling + OEL routing), and `C2` (C1 + the exact P3 risk-aware cost map); deterministic slip and rival streams; per-trip execution with nearest-goal recovery; disruption handling followed by `_reschedule()`; and on-time rate, total route cost, interceptions, replans, and disruption metrics. `run_paired_days()` evaluates the same day seeds across configurations.
- `delivery/csp/model.py` extended with backward-compatible `forbidden_slots` and `unavailable_vehicles` so depot outages and vehicle breakdowns are enforced by the CSP domains and `validate_schedule()`.
- `tests/test_control_tower_loop.py` (13 tests): canonical disruption parsing, safe closures, all five handlers, a normal day, a disruption day, all three configurations end-to-end, determinism, paired seeds, quick mode, risk-map sanity, and checked partial rescheduling after capability loss.
- `delivery/llm/tools.py` extended to the five dispatcher tools (`plan_route`, `simulate`, `reschedule`, `query_risk`, `inspect_twists`), including `stop_order`/precedence constraints in planning and simulation, risk evidence normalisation, and project-aware toolbox execution.
- `delivery/llm/validation.py`: pre-execution argument validation for all five tools, covering cell bounds, parcel/vehicle IDs, slot bounds, risk variable/state names, stop-order and route-contract contradictions, and infeasible fleet/capability combinations.
- `data/project_requests.yaml`: ten plain-language Control Tower requests (`P4-01`..`P4-10`) spanning route ordering, risk queries, disruption rescheduling, multi-constraint fleet queries, and infeasible/hallucination traps.
- `delivery/llm/checker.py` rebuilt as a tool-agnostic request checker; `delivery/llm/project_client.py` and `results/llm_project_cache.jsonl` provide a deterministic offline `offline-scripted/dispatcher-script-v1` cache for reproducible replay.
- `delivery/experiments/stages/stage_task4_dispatcher.py`: runs the ten requests through the direct planner baseline and the ReAct dispatcher with and without validation, logs wrong-tool, invented-argument, ignored-constraint, and invalid-plan failures, writes stamped summary/raw/failure tables and `task4_dispatcher_validation.png`, and generates `docs/project_sra_mapping.md` from the recorded traces.
- `delivery/experiments/stages/stage_task4_integration.py`: compares `C0`/`C1`/`C2` over 20 paired simulated days with mean ± 95% CI and paired-difference CIs for on-time rate, total route cost, and rival interceptions, writing stamped `task4_configurations`, `task4_paired_differences`, `task4_raw`, and `task4_comparison.png`.
- `tests/test_task4_integration.py`: quick-mode stamped-output contract test for the integrated configuration stage.

### Changed
- `delivery/sim/env.py`: `DeliveryEnv` accepts and enforces a stop-order precedence constraint at reset and during automatic delivery.
- `delivery/llm/react.py`: the system prompt lists all five Control Tower tools.
- Rescheduling now filters parcels that no available vehicle can legally serve and keeps a checked partial greedy assignment when the CSP cannot assign every remaining parcel, instead of failing the whole day after a breakdown or interception.

### Verified
- `pytest tests/test_llm_tools.py tests/test_validation.py tests/test_react.py -q`: **11 passed**.
- `pytest tests/test_control_tower_loop.py -q`: **13 passed**.
- `pytest -q`: **247 passed, 1 deselected** (367.86s).
- `python run_all.py --only task4_dispatcher --quick`: **COMPLETED**, including the deterministic scripted fallback when the replay cache is absent.
- `python run_all.py --only task4_integration --quick`: **COMPLETED** with 3 paired days × 3 configurations, stamped quick-mode outputs under `results/quick/`.
- `python run_all.py --only task4_integration`: **COMPLETED** with 20 paired days and 60 parcels/day; outputs stamped under `results/tables/` and `results/figures/`.
- Dispatcher replay (`offline-scripted/dispatcher-script-v1`, `mode=replay`): direct planner `100.0% [72.2, 100.0]`, ReAct without validation `50.0% [23.7, 76.3]`, ReAct with validation `100.0% [72.2, 100.0]`. The no-validation run logs five failures (`P4-05`, `P4-06`, `P4-08`, `P4-09`, `P4-10`) in the stamped failure table; validation blocks or repairs every one.
- 20-day integrated comparison (mean [95% CI]): `C0` on-time `96.31% [92.87, 99.74]`, cost `7511.00 [6898.51, 8123.49]`, interceptions `0.80 [0.38, 1.22]`; `C1` `93.69% [85.63, 100.00]`, `7378.85 [6481.18, 8276.52]`, `1.30 [0.84, 1.76]`; `C2` `93.62% [85.56, 100.00]`, `7433.60 [6629.94, 8237.26]`, `1.40 [0.93, 1.87]`.
- Paired differences: `C1 - C0` on-time `-2.62 pp [-11.05, +5.82]` and cost `-132.15 [-1262.24, +997.94]`; `C2 - C1` on-time `-0.08 pp [-0.36, +0.21]` and cost `+54.75 [-438.62, +548.12]`. No paired 95% CI excludes zero, so this 20-day sample does not establish a significant on-time or interception advantage; `C1`/`C2` retain a lower point-estimate route cost than `C0`.

## [1.3.0] - 2026-12-08 (P3 — Task 3 Delivery Risk)

### Added
- `delivery/risk/simulator.py`: six-node stochastic delivery-risk episode simulator over `weather` (`Clear`/`Rain`/`Storm`), `rush_hour` (`OffPeak`/`Peak`), the two dynamic `ProjectExtension.bn_extra_causes`, `congestion` (`Low`/`High`), and `delay` (`OnTime`/`Delayed`). The canonical causes are `public_event` (→ congestion) and `driver_fatigue` (→ delay); known causes get semantic states and unknown causes fall back to `Absent`/`Present`. One explicit `np.random.Generator` drives 6,000 episodes by default (≥ 2,000 required), and every CPT is estimated by empirical counting with documented Laplace smoothing `α = 1` applied only to rows containing unobserved cells.
- `delivery/risk/bn.py`: `pgmpy` `DiscreteBayesianNetwork` built entirely from the counted CPTs, explicit `state_names`, `model.check_model()` validation, and three exact `VariableElimination` queries: predictive `P(delay=Delayed | weather=Rain, rush_hour=Peak)`, diagnostic `P(congestion=High | delay=Delayed)`, and the explaining-away comparison `P(congestion=High | delay=Delayed)` vs `P(congestion=High | delay=Delayed, driver_fatigue=Tired)`. The DAG figure is drawn with Matplotlib primitives (no `networkx`) and stamped as `task3_bn_graph.png`.
- `delivery/risk/sampling.py`: from-scratch topological rejection sampling using the counted CPTs and one explicit `np.random.Generator`; no `pgmpy.sampling`. Results report `accepted_count`, `acceptance_rate`, `estimate`, `abs_error_vs_exact`, and `runtime_s`, and return an honest `ZERO_ACCEPTED` status with `NaN` probabilities when no sample matches the evidence.
- `delivery/risk/cost_overlay.py`: risk-aware road costs via `c_risk = c * (1 + λ * P(delay=Delayed | evidence))` with `λ = project_extension["risk_lambda"] = 1.43`; non-road terrain keeps its base cost, blocked cells stay impassable, and all passable costs are finite and strictly positive. `demonstrate_route_change()` passes the map through `delivery.api.plan(start, goals, cost_map=risk_costs)` and reports new/removed route cells.
- `delivery/experiments/stages/stage_task3_risk.py`: `task3_risk` stage registered in `STAGE_SPECS`, producing stamped `task3_cpt_summary`, `task3_cpt_details`, `task3_query_comparison`, `task3_explaining_away`, and `task3_route_change` tables plus `task3_bn_graph.png`, `task3_sampling_vs_exact.png`, and `task3_risk_route_change.png`.
- `docs/bn_design.md`: DAG justification, simulator/CPT policy, exact-query results, explaining-away argument, rejection-sampling design, risk-overlay semantics, limitations, and the P3 file/test map.
- `tests/test_risk_simulator.py` (10 tests), `tests/test_risk_bn.py` (9 tests), `tests/test_risk_sampling.py` (6 tests), and `tests/test_task3_risk_experiment.py` (1 test): determinism, ≥ 2,000 episodes, CPT row sums, dynamic cause mapping, `check_model()`, CPD parity, query validity, strict explaining away, 1k-vs-100k convergence, `ZERO_ACCEPTED`, stamped quick-mode tables/figures, and a concrete route change.

### Verified
- `pytest -q`: **230 passed, 1 deselected**.
- `python run_all.py --only task3_risk --quick`: **COMPLETED** with 3,000 episodes, six nodes, stamped quick-mode outputs under `results/quick/`.
- Canonical 6,000-episode dataset (`seed=2028`): predictive `P(delay=Delayed | Rain, Peak) = 0.4810`, diagnostic `P(congestion=High | Delayed) = 0.7560`, and explaining-away `0.7560 → 0.6912` (strict decrease, Δ = `0.0648`).
- Rejection sampling at `N = 100,000` is within `0.01` absolute error of exact inference on all three canonical queries and tighter than `N = 1,000`; the stamped convergence figure plots the expected `O(1/√N)` trend.
- Risk-aware route change on `432382d9`: baseline cost `268` / length `65` becomes risk-aware cost `289.07` / length `63`, with 8 new and 13 removed cells; the baseline route costs `293.83` under the risk map, so the replanned route is cheaper under the risk-adjusted objective.
- Quick-mode high-risk corridor: 5 road cells in rows `15–18`, columns `11–13`; background `P(delay) = 0.185`, corridor `P(delay) = 0.882`; all costs remain finite and strictly positive.

## [1.2.0] - 2026-12-07 (P2 — Task 2 CSP Fleet Scheduling)

### Added
- `delivery/csp/model.py`: `Parcel`, `Trip(vehicle, slot, trip_index)`, `CSPProblem`, all six constraints `(a)-(f)`, `validate_schedule()`, exact open-path trip routing over directed OEL `cost(a, b)`, fragile-safe routing, and the incremental `ScheduleState` shared by both solvers. Travel budget is calibrated per vehicle-wave from the depot's directed strongly-connected component (`B = 460` on `432382d9`).
- `delivery/csp/generator.py`: deterministic daily (`60`) and stress (`134`) batches with clustered destinations, balanced `standard`/`cold_chain`/`hazmat` classes, window spread, a greedy feasibility certificate, bounded deterministic resampling, and an honest `FEASIBILITY_FAILED` status. The parcel count is never silently reduced.
- `delivery/csp/backtracking.py`: from-scratch backtracking with MRV variable ordering, deterministic value ordering, forward checking, domain restoration, and `assignments_tried`, `backtracks`, `constraint_checks`, `runtime_s`, `status`, trips, and waves metrics.
- `delivery/csp/min_conflicts.py`: from-scratch min-conflicts local search with an explicit `np.random.Generator`, capacity/travel-budget/charging conflict function, random-walk and sideways moves, `max_steps`/`max_restarts`/`stall_limit` budgets, and `conflicts_initial`/`conflicts_final` tracking.
- `delivery/experiments/stages/stage_task2_csp.py`: `task2_csp` benchmark over 10 daily + 10 stress instances (quick mode 2 + 2), stamped `task2_csp_comparison`/`task2_csp_raw` tables and `task2_csp_scaling.png`, registered in `STAGE_SPECS`.
- `docs/csp_constraints.md` and a finalized `docs/csp_feasibility_analysis.md` documenting the 60/4/8 infeasibility proof, the 134 > 128 stress proof, the charging interpretation, the wave/trip solution, calibration, and crossover analysis.
- `tests/test_csp_model.py`, `tests/test_csp_backtracking.py`, `tests/test_csp_min_conflicts.py`, and `tests/test_task2_csp_experiment.py` (27 tests): per-constraint accept/reject, an independent brute-force oracle on 4/6 parcels, MRV/FC vs chronological search, 100/134/150-parcel min-conflicts instances, determinism, no parcel-count reduction, and stamped quick-mode outputs.

### Verified
- `pytest -q`: **204 passed, 1 deselected**.
- `python run_all.py --only task2_csp --quick`: **COMPLETED**, writes stamped `results/quick/tables/task2_csp_comparison.*` and `results/quick/figures/task2_csp_scaling.png`.
- Canonical daily batch (`seed=2026`): `FEASIBLE`, 16 trips, 16 waves, largest wave cost 273, 0 charging events; Backtracking+MRV+FC solved with 60 assignments and 0 backtracks; Min-Conflicts solved with 15 moves.
- Canonical stress batch (`seed=2027`): `FEASIBLE`, 35 trips over 30 vehicle-waves, largest wave cost 412, 5 charging events; Backtracking+MRV+FC solved with 134 assignments and 0 backtracks; Min-Conflicts solved with 179 moves.
- All reported schedules pass `validate_schedule()` with zero violations.

## [1.1.0] - 2026-12-06 (P1 — OEL Core API & Task 1 Verification)

### Added
- `delivery/api.py` exposes the PD1 public contract: `plan(start, goals, instance=None, cost_map=None, twists=None, constraints=None) -> PlanResult` and `cost(a, b, instance=None, cost_map=None, twists=None) -> float`. `plan()` reuses `DeliveryProblem` + A* with the admissible B2 heuristic; `cost()` returns exact directed shortest-path travel costs from cached reverse-Dijkstra fields.
- `GridWorld(..., cost_map=...)` accepts a validated per-cell traversal-cost override for the risk-aware `c * (1 + lambda * P(delay))` scaling (PD7) while preserving passability, `one_way_streets`, and `fragile_parcel` transition legality.
- `tests/test_api.py` (9 tests) covers canonical parity with `DeliveryProblem` + `astar_search`, directed asymmetry, cost-map scaling/rerouting, fragile legality under a cost override, unreachable `inf`/`FAILED`, input validation, and context/reverse-field caching.
- `tests/test_task1_verification.py` verifies the project city (`432382d9`, `chaser` depth 6, slip `0.23`), the certified baseline `C* = 268` / `L* = 65`, deterministic legal chaser moves, Minimax/Alpha-Beta parity, and the hybrid agent's optimal legal plan.

### Verified
- `pytest -q`: **177 passed, 1 deselected** (slow clean-clone test).
- Task 1 outputs are stamped and complete: `partC_pruning` 210 positions, `partC_slip` 90 games (15 per slip level, 95% CIs), `partC_games` 50 tuned + 50 default games (95% CIs).
- `delivery/api.py` plan on the project city: cost `268.0`, 65 actions; first pairwise `cost()` query ≈ 11 ms, subsequent lookups O(1) from the cached reverse field.

## [0.1.0] - 2026-12-04 (P0 — Bootstrap, Copy Clean-up & Project Instance)

### Added
- `docs/project_source_audit.md` auditing the Semester Project PDF (`79BFD609...`) and `oel_instance.py --project` (`9D7BE454...`).
- `docs/project_decisions.md` documenting `PD1`–`PD11` and PA0/PA1 governance decisions (Lab 15 deadline: `2026-12-18`).
- `pgmpy==1.1.2` dependency in `pyproject.toml` and `requirements.txt` (keeping `numpy==2.5.5` constraint intact).
- `ProjectExtension`, `load_project_instance()`, `load_saved_project_extension()`, `get_canonical_project_instance()`, and `load_instance_cms_ids()` in `delivery/instance.py`, plus `instances/432382d9/project.json`.

### Changed
- `tests/test_no_forbidden_imports.py` updated to forbid `constraint`, `ortools`, `scipy.optimize`, and `pgmpy.sampling`, while permitting `pgmpy` only inside `delivery/risk/`.
- `config/members.json` restored to the 3 original OEL members (`513303`, `522356`, `514549`); `config/run.yaml` freezes the same `instance_cms_ids` to preserve OEL city `432382d9`. All 4 group members are recorded separately in `config/group_members.json`.
- `delivery/stamp.py` restored to the OEL 3-member formatting (`fontsize=8`, bottom margin `0.08`) and extended with a report-only `\reportauthors` roster.
- `delivery/instance.py` `PINNED_SCRIPT_SHA256` updated to `9d7be454581f53712e397f4d517d86d75cecf9b2f51f99af0bc507a7cc2e0784` and `delivery/cli.py instance` updated to display `ProjectExtension` fields.

### Verified
- `pytest tests/test_instance.py tests/test_stamp.py tests/test_no_forbidden_imports.py -q`: 13 passed.
- `python -m delivery.cli instance`: prints full stamped OEL (`432382d9`) + Project Extension (`fleet_size=4`, `vehicle_capacity=4`, `parcels_per_day=60`, `stress_test_parcels=134`, `horizon_slots=8`, `charging_bays=2`, `risk_lambda=1.43`, 3 disruptions).
