# Code Walkthrough: Smart City Delivery Control Tower

**Group Stamp:** `Muhammad Waleed Ahmed (513303) | Ahmad Raza (522356) | Ali Hamza (514549)`
**Target:** 3-5 minute technical walkthrough for Lab 15 / viva
**Canonical instance:** `432382d9` (22x22, start `(4, 20)`, 5 stops, slip `p=0.23`, `chaser` depth 6, twists `fog_partial_observability` + `one_way_streets`)
**Canonical project:** fleet 4, capacity 4, 60 parcels/day, 134 stress parcels, 8 waves, 2 charging bays, `risk_lambda=1.43`, extra BN causes `public_event` + `driver_fatigue`

> **One-sentence thesis:** the project is one routing contract (`plan` / `cost`) reused by four decision layers (game, CSP, Bayesian risk, integrated control tower), with one stamped artifact chain from raw runs to the IEEE report.

---

## 0. Opening (20 seconds)

Say:

> "The repository is deliberately layered. The OEL planner is the single source of truth for movement and cost. Tasks 2, 3, and 4 never reimplement A*; they call the same API. `run_all.py` runs nine project stages, writes stamped tables/figures plus `results/numbers.json`, and the report macros are generated from those numbers. I will walk through the five code areas in the order the tasks use them."

Show the repo root (`README.md`, `run_all.py`, `delivery/`, `results/`, `report/`). Do not open every file; the talk is 3-5 minutes.

---

## 1. `delivery/api.py` - the routing contract (45 seconds)

**Open:** `delivery/api.py` (384 lines).

**Public contract (PD1):**

```python
plan(start, goals, instance=None, cost_map=None, twists=None, constraints=None) -> PlanResult
cost(a, b, instance=None, cost_map=None, twists=None) -> float
```

**Talking points:**

- `plan()` wraps `DeliveryProblem` + A* with the admissible `CombinedMSTHeuristic` (`b2`); `own` is the project-tuned heuristic. It returns a `PlanResult` with `success`, `cost`, `actions`, `expanded`, `path`, and status/reason codes.
- `cost(a, b)` returns the exact directed shortest-path cost from cached reverse-Dijkstra fields. It is directed because one-way streets and terrain make `c(a,b) != c(b,a)` in general.
- `_CityContext` caches the per-instance directed edge model. `clear_cache()` exists for tests and live changes; the cache is keyed by instance/twists/cost-map configuration.
- `cost_map` is a per-cell multiplier used by Task 3. It scales terrain/travel cost but cannot make a blocked cell passable, reverse a one-way street, or make a fragile parcel legal on an illegal corridor. Those checks stay in `GridWorld`/twist transitions.
- This is why Task 2, Task 3, and Task 4 share one notion of reachability, legality, and cost.

**Show live (optional, 5 seconds):**

```powershell
.\.venv\Scripts\python.exe -m delivery.cli plan --algo astar --heuristic own
```

Expected: `SUCCESS`, cost `268.0`, `65` actions, expanded `740` on the canonical city.

---

## 2. `delivery/csp/` - fleet scheduling (75 seconds)

**Open:** `delivery/csp/model.py`, then `backtracking.py` / `min_conflicts.py`.

**Files and roles:**

| File | Role |
| --- | --- |
| `model.py` | `Parcel`, `Trip(vehicle, slot, trip_index)`, `CSPProblem`, `ScheduleState`, `validate_schedule()` |
| `generator.py` | deterministic batch generation and the feasibility certificate |
| `backtracking.py` | from-scratch Backtracking + MRV + Forward Checking |
| `min_conflicts.py` | from-scratch local-repair solver |

**Model:**

- A **trip** is `(vehicle, wave, trip_index)`; one vehicle-wave may contain at most two trips, and one trip at most four parcels.
- The literal "one parcel per `(vehicle, slot)`" model is infeasible: 4 vehicles x 8 waves = 32 slots for 60 daily parcels, and 134 stress parcels exceed 4 x 8 x 4 = 128 parcel positions. The wave/trip model is the documented Option A abstraction.
- Daily: 16 trips, largest wave cost 273. Stress: 35 trips over 30 vehicle-waves, largest wave cost 412, 5 charging events.

**Six constraints `(a)-(f)`:**

1. Time-window membership.
2. Vehicle capability for the parcel class.
3. Capacity (4 parcels/trip; 2 trips/vehicle-wave).
4. Directed travel budget `B = 460.0` per vehicle-wave, calibrated from 200 deterministic nearest-neighbour tours (`ceil(p95/10)*10`).
5. Charging bays (at most two two-trip waves in the same wave).
6. Twist rule: directed costs, one-way streets, fog, and fragile-parcel corridor legality. The canonical batch classes are `cold_chain` and `hazmat`; the fragile rule is covered by a dedicated test batch, not by the canonical daily batch.

**Backtracking + MRV + FC:**

- Select the unassigned parcel with the smallest remaining domain (MRV), tie-break by parcel ID.
- Value order prefers existing trips, fill level, wave utilisation, then `(slot, vehicle, trip_index)`.
- Forward checking removes full trips, blocks a second trip when the charging budget is saturated, and restores domains on backtrack.
- The search is complete: `UNSOLVABLE` means the finite domain was exhausted; `TIMEOUT` means a caller budget was hit.

**Min-Conflicts:**

- Seeded least-loaded greedy initialisation, then move a conflicted parcel to the trip with the smallest local conflict delta.
- Random-walk noise, sideways moves, and restarts escape plateaus.
- Time windows, class capability, and fragile reachability are enforced by the domains, so they are not repairable conflicts.
- A zero-conflict state is re-validated with `validate_schedule()` before being reported as `SOLVED`.

**Results to quote:**

| Batch | Solver | Solved | Assignments/moves | Runtime (latest official run) |
| --- | --- | ---: | ---: | ---: |
| Daily | BT+MRV+FC | 100% | 60.0 | 0.0066 s |
| Daily | Min-Conflicts | 100% | 15.6 | 0.0107 s |
| Stress | BT+MRV+FC | 100% | 134.0 | 0.0405 s |
| Stress | Min-Conflicts | 100% | 150.7 | 0.3961 s |

All 40 solver runs finish with zero final conflicts. Exact search is faster here because the certified batch and clustered windows leave a consistent value order; Min-Conflicts pays to repair its deliberately spread initialisation. The measured crossover is not reached on this instance; it is retained as the scalable fallback for tighter windows, denser special classes, or larger batches.

**Show live (optional):**

```powershell
.\.venv\Scripts\python.exe -m delivery.cli certify
```

Expected: `FEASIBLE` certificate with 16 trips, budget `460.0`, largest wave cost `273`, and zero violations.

---

## 3. `delivery/risk/` - Bayesian delivery risk (75 seconds)

**Open:** `delivery/risk/simulator.py`, `bn.py`, `sampling.py`, `cost_overlay.py`.

**Network (six nodes):**

```text
weather -----------+
rush_hour ---------+--> congestion --+
public_event ------+                 +--> delay
weather -----------------------------+
driver_fatigue ----------------------+
```

- `weather`, `rush_hour`, and `public_event` are parents of `congestion`.
- `congestion`, `weather`, and `driver_fatigue` are parents of `delay`.
- The two project causes sit on different children, creating the v-structure needed for explaining away.

**CPT estimation (`simulator.py`):**

- A seeded generative simulator produces 6,000 complete episodes.
- Every `(state, parent configuration)` cell is counted; rows are normalised.
- Laplace smoothing (`alpha=1`) is applied only to a column with an unobserved cell. At 6,000 episodes no row needed smoothing; the reported CPTs are exact empirical frequencies.
- Root priors: `P(weather=Clear/Rain/Storm)=0.557/0.293/0.150`, `P(rush_hour=Peak)=0.384`, `P(public_event=Present)=0.213`, `P(driver_fatigue=Tired)=0.230`.
- Marginals: `P(congestion=High)=0.504`, `P(delay=Delayed)=0.374`.

**Exact inference (`bn.py`):**

- `build_bn(dataset)` constructs the `pgmpy` DiscreteBayesianNetwork from the counted CPTs.
- `exact_query()` uses variable elimination (pgmpy's exact inference).
- Three canonical queries:

| Query | Exact posterior |
| --- | ---: |
| `P(delay=Delayed | Rain, Peak)` | 0.4810 |
| `P(congestion=High | delay=Delayed)` | 0.7560 |
| `P(congestion=High | delay=Delayed, driver_fatigue=Tired)` | 0.6912 |

- **Explaining away:** conditioning on the competing cause `driver_fatigue=Tired` lowers `P(congestion=High | delay)` from 0.7560 to 0.6912, a drop of **0.0648**. A test asserts the strict inequality, so a CPT/structure regression fails the build.

**Rejection sampling (`sampling.py`):**

- Sample every node in topological order from its CPT, keep samples matching the evidence, normalise the target-state counts.
- Reports accepted count, acceptance rate, estimate, absolute error, and runtime.
- 1k accepts 12.3% / 38.0% / 12.8% for the three queries; 100k is stable at 11.3% / 37.4% / 12.5%, mean acceptance 0.204.
- 100k maximum absolute error is **0.0011**; the 1k predictive query is off by 9.6 percentage points, so 1k is diagnostic, not a reported posterior.
- If no sample matches the evidence, the sampler returns `zero_accepted` with undefined probabilities instead of dividing by zero.

**Risk-aware routing (`cost_overlay.py`):**

```text
c_risk(x) = c(x) * (1 + lambda * P(delay=Delayed | e(x))),  lambda = 1.43
```

- `rectangle_corridor()` describes the stop-3 approach; `background_evidence()` supplies the baseline.
- The canonical corridor has `P(delay)=0.844` versus a 0.180 background.
- Baseline route cost is **268.0**; risk-aware cost is **288.49**; the route changes, adding 8 cells and removing 13. The baseline route evaluated under the risk map would cost 292.96, so the risk-aware plan is cheaper than ignoring the overlay while paying a premium over the unadjusted baseline.
- **Positive-cost invariant:** `lambda >= 0` and `P(delay) in [0,1]`, so every finite edge stays finite and strictly positive. Blocked cells remain infinite; grass/mud/ford keep their terrain costs. The A* invariants therefore survive the overlay.

**Honesty point:** the BN is a correct model of the synthetic simulator, not a claim that its probabilities were measured from a real city.

---

## 4. `delivery/control_tower/` - integrated daily simulation (60 seconds)

**Open:** `disruptions.py`, then `sim_loop.py`.

**Disruptions (`disruptions.py`):**

- `parse_disruptions(project)` reads the project's deterministic daily triggers.
- `DisruptionEvent` / `DisruptionState` represent road closures, vehicle breakdowns, depot outages, rush parcels, and rival swarms.
- `apply_disruption()` maps an event to concrete blocked cells, unavailable vehicles, forbidden slots, or extra parcels; the CSP receives constraints rather than silently dropping parcels.

**Daily loop (`sim_loop.py`):**

- `DayConfig` selects one of three configurations:
  - `C0`: OEL planner with naive parcel packing and base costs.
  - `C1`: OEL planner plus CSP scheduling after disruptions, base costs.
  - `C2`: `C1` plus the Task 3 risk-aware cost map.
- `_DayExecutor` rebuilds the world per day, plans each trip through the public API, executes trips with rival/slip simulation, and records delivered/late/undelivered parcels, route cost, interceptions, replans, disruptions, and runtime.
- `run_day()` runs one seed; `run_paired_days(n_days, configs)` runs all configurations on the same parcels, slip streams, and disruptions.

**Results (20 paired days):**

| Config | On-time | Route cost | Interceptions | Mean runtime |
| --- | ---: | ---: | ---: | ---: |
| `C0` | 96.31% | 7511.00 | 0.80 | 6.88 s |
| `C1` | 93.69% | 7378.85 | 1.30 | 7.20 s |
| `C2` | 93.62% | 7433.60 | 1.40 | 7.44 s |

- Paired on-time deltas: `C1-C0=-2.62 pp [-11.05,+5.82]`, `C2-C1=-0.08 pp [-0.36,+0.21]`, `C2-C0=-2.69 pp [-11.12,+5.74]`. No interval excludes zero; the result is inconclusive, not a claimed improvement.
- Failure analysis: 35 of 60 configuration-days contain at least one late or undelivered parcel, driven by rival interceptions and capability-loss disruptions.

**Why this is honest:** with 20 days the design detects only large effects; the report states the direction and the interval rather than selecting a favourable seed.

---

## 5. `delivery/llm/` - validated dispatcher (60 seconds)

**Open:** `tools.py`, `validation.py`, `react.py`, `client.py`.

**Tools (`tools.py`):**

- Four required tools: `plan_route`, `simulate`, `reschedule`, `query_risk`.
- An auxiliary `inspect_twists` helper is also exposed for twist-specific checks. It does not replace the four required tools.
- `DispatcherToolbox` binds deterministic backend functions; `execute()` rejects unknown tools and records every call. There is no network call inside a tool.

**ReAct loop (`react.py`):**

- `build_system_prompt()` describes the instance, tools, and JSON action format.
- `run_react_dispatcher()` loops: observe -> reason -> emit `tool_call` / final answer -> execute -> append observation.
- `save_trace_files()` writes the stamped Sense-Reason-Action trace; `ReActResult` records steps, tool calls, latency, and final payload.

**Validation (`validation.py`):**

- `ArgumentValidator.validate()` checks tool name, required fields, bounds, known vehicles/slots/parcels, contradictory constraints, and unsupported success claims before execution.
- Repairs are attempted up to a limit; a blocked call returns a validation error and the loop can repair or stop honestly.
- This is the difference between a fluent answer and a safe answer.

**Clients (`client.py`, `project_client.py`):**

- `MockClient`, `ReplayClient`, and `OpenAICompatibleClient`.
- `ReplayClient` is the default and committed reproduction path; it never touches the network.
- `OpenAICompatibleClient` is consent-gated and only used in explicit `live` mode. API keys are sanitized from logs and never printed.
- `ScriptedProjectClient` drives the 10-request benchmark deterministically.

**Results (10 requests):**

| Mode | Success | Tool accuracy | Constraint satisfaction | Mean tool calls | Latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct planner | 100% | 100% | 100% | 1.0 | 0.01 s |
| ReAct, no validation | 50% | 100% | 50% | 1.0 | 0.20 s |
| ReAct, with validation | 100% | 100% | 100% | 0.7 | 0.18 s |

- The five no-validation failures are `P4-05`, `P4-06`, `P4-08`, `P4-09`, `P4-10`: invented arguments or a false success claim for an infeasible schedule.
- With validation, all 10 succeed; mean intervention count is 0.5 in the validated mode, and tool calls drop from 1.0 to 0.7 because a doomed call is stopped before execution.
- Failure modes: rate limits, schema errors, premature stop, invented arguments, and unrecognised infeasibility. Safeguards: pre-execution validator, deterministic tool backends (A* planning and CSP rescheduling), explicit infeasible status, deterministic replay, and a stamped audit trace.

---

## 6. Cross-cutting reproducibility (30 seconds)

- `run_all.py` runs nine stages in dependency order: `task1_pruning`, `task1_slip`, `task1_games`, `task2_csp`, `task3_risk`, `task4_dispatcher`, `task4_integration`, `failure`, `numbers`.
- `--quick` writes only under `results/quick/` and never mutates official artifacts. Full mode writes the official tables, figures, `results/numbers.json`, and `report/generated_numbers.tex`.
- Every table, figure, console banner, UI tab, and report caption carries the 3-member OEL stamp; the report author block carries all 4 group members.
- `pytest -q` covers 256 non-slow tests; `pytest -m slow` runs the clean-clone test that creates a fresh venv, runs quick twice, compares non-timing outputs, and hashes official artifacts before/after.
- Runtime, latency, and speedup columns are excluded from the determinism contract because they depend on host load; every non-timing metric must reproduce exactly.
- `report/check_numbers.py` verifies every `\num...` macro, stamped caption, figure reference, and citation against the generated numbers.

**Close with:**

> "The same `plan`/`cost` contract feeds the game, the CSP, the risk overlay, the control tower, and the dispatcher. The same pipeline produces the numbers the report cites. That is the design claim: integration without a second implementation, and reproducibility without hand-edited results."

---

## 7. If you have only 60 seconds

1. `delivery/api.py`: one `plan`/`cost` contract, cost_map-aware, still enforces twists.
2. `delivery/csp/`: six-constraint wave/trip model, MRV+FC and Min-Conflicts, both from scratch, all 40 runs solved.
3. `delivery/risk/`: six-node BN, exact `pgmpy` queries, explaining away, from-scratch rejection sampling, positive risk cost invariant.
4. `delivery/control_tower/`: `C0/C1/C2` paired days, disruption rescheduling, inconclusive but honest intervals.
5. `delivery/llm/`: four tools + ReAct + pre-execution validator; 50% -> 100% success, live off by default.
6. `run_all.py` + `numbers.json` + stamps: one command, one artifact chain, one report.

---

## 8. File map for questions

| Topic | File(s) |
| --- | --- |
| OEL API | `delivery/api.py`, `delivery/search/`, `delivery/heuristics/` |
| CSP model | `delivery/csp/model.py`, `generator.py` |
| CSP solvers | `delivery/csp/backtracking.py`, `min_conflicts.py` |
| BN + exact inference | `delivery/risk/simulator.py`, `bn.py` |
| Sampling | `delivery/risk/sampling.py` |
| Risk routing | `delivery/risk/cost_overlay.py` |
| Disruptions | `delivery/control_tower/disruptions.py` |
| Daily loop | `delivery/control_tower/sim_loop.py` |
| Dispatcher tools | `delivery/llm/tools.py` |
| ReAct | `delivery/llm/react.py` |
| Validator | `delivery/llm/validation.py` |
| Clients/replay | `delivery/llm/client.py`, `project_client.py` |
| UI | `delivery/ui/app.py`, `backend.py` |
| Pipeline/numbers | `run_all.py`, `delivery/experiments/stages/`, `numbers.py` |
| Report gate | `report/check_numbers.py`, `report/main.tex` |
