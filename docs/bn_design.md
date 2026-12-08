# Bayesian Network Design: Delivery Risk (Task 3)

**Status:** Implemented (P3.1–P3.4)  
**Date:** 2026-12-08  
**Decision records:** `PD6`, `PD7` in [`project_decisions.md`](project_decisions.md)  
**Implementation:** `delivery/risk/`

This document justifies the Task 3 DAG, the simulator that generates its CPTs,
the exact and approximate inference procedures, and the risk-aware routing
overlay. The canonical project instance is `432382d9`; its project extension
supplies `bn_extra_causes = ["public_event", "driver_fatigue"]` and
`risk_lambda = 1.43`.

---

## 1. Why a six-node causal network

The brief requires at least six nodes: `weather`, `rush_hour`, `congestion`,
two project-specific extra causes, and `delay`. The implemented DAG is:

```text
weather ───────────────┐
rush_hour ─────────────┼──> congestion ──┐
public_event ──────────┘                 ├──> delay
weather ─────────────────────────────────┤
driver_fatigue ──────────────────────────┘
```

Equivalently:

- `congestion` has parents `weather`, `rush_hour`, and the first extra cause
  (`public_event` on the canonical project).
- `delay` has parents `congestion`, `weather`, and the second extra cause
  (`driver_fatigue` on the canonical project).

The topology encodes two distinct causal pathways:

1. **Congestion pathway.** Bad weather, peak-hour traffic, and public events
   increase road congestion.
2. **Delay pathway.** Congestion, bad weather, and driver fatigue directly
   increase the chance of a late delivery. Weather appears in both pathways,
   which is realistic: rain both slows traffic and directly slows the vehicle.

The two extra causes are deliberately assigned to different children. This
creates the **v-structure** needed for explaining away: `congestion` and
`driver_fatigue` are independent causes of `delay`. Once a delay is observed,
finding that the driver was tired reduces the probability that congestion was
the cause. If both extra causes fed congestion instead, the two causes would be
dependent and the explaining-away effect would be confounded.

The node names and states are generated dynamically from
`ProjectExtension.bn_extra_causes`. Known causes use semantic states:

| Cause | States |
| --- | --- |
| `public_event` | `Absent`, `Present` |
| `driver_fatigue` | `Rested`, `Tired` |
| `roadworks` | `Absent`, `Present` |
| `vehicle_condition` | `Good`, `Poor` |
| `sensor_outage` | `Operational`, `Outage` |
| unknown cause | `Absent`, `Present` |

The canonical project uses `public_event` (congestion parent) and
`driver_fatigue` (delay parent). The other names are supported so the code does
not silently depend on one generated project file.

---

## 2. Simulator and CPT estimation

`delivery/risk/simulator.py` samples complete episodes with one explicit
`np.random.Generator` stream. The generative model is:

- `weather ~ Categorical(0.55, 0.30, 0.15)` over `Clear`, `Rain`, `Storm`.
- `rush_hour ~ Bernoulli(0.38)` over `OffPeak`, `Peak`.
- Each extra cause is Bernoulli with `P(present) = 0.22`.
- `P(congestion = High | parents) = sigmoid(-1.15 + 0.95·[Rain] + 1.75·[Storm] + 1.15·[Peak] + 0.95·[Cause1])`.
- `P(delay = Delayed | parents) = sigmoid(-2.05 + 1.65·[High congestion] + 0.55·[Rain] + 1.05·[Storm] + 1.25·[Cause2])`.

These are **simulator parameters**, not hand-entered CPT values. The Bayesian
network is built only from the counted episodes:

1. Generate `N ≥ 2,000` episodes (default `N = 6,000`; the experiment uses
   `6,000`, quick mode `3,000`).
2. For every node, count each `(state, parent configuration)` cell.
3. Normalise each column. Laplace smoothing `α = 1` is applied only to columns
   that contain an unobserved cell (or to a completely unobserved column).
   Fully observed columns remain exact empirical frequencies. The smoothing
   flag is recorded per CPT row in `task3_cpt_details`.
4. Build `TabularCPD`s with explicit `state_names`, then call
   `model.check_model()`.

With `N = 6,000`, seed `2028`, every CPT row is fully observed; no smoothing is
needed. At `N = 2,000` one congestion row can contain a zero cell, which is why
the smoothing rule exists rather than silently producing a zero-probability
configuration.

The canonical empirical marginals are `P(Congestion=High) = 0.504` and
`P(Delay=Delayed) = 0.374`. The CPT rows sum to 1.0 by construction.

---

## 3. Exact inference queries

`delivery/risk/bn.py` uses `pgmpy.inference.VariableElimination`. The three
required queries are:

| # | Kind | Query | Exact result |
| --- | --- | --- | ---: |
| 1 | Predictive | `P(delay=Delayed | weather=Rain, rush_hour=Peak)` | `0.4810` |
| 2 | Diagnostic | `P(congestion=High | delay=Delayed)` | `0.7560` |
| 3 | Explaining away | `P(congestion=High | delay=Delayed, driver_fatigue=Tired)` | `0.6912` |

The predictive query is much higher than the marginal `P(Delay=Delayed) =
0.374`, as expected when rain and peak-hour traffic are both present. The
diagnostic query is much higher than the marginal `P(Congestion=High) = 0.504`,
because observing a delay is evidence for congestion.

### 3.1 Explaining away

The common-effect comparison is:

```text
P(Congestion=High | Delay=Delayed)                    = 0.7560
P(Congestion=High | Delay=Delayed, DriverFatigue=Tired) = 0.6912
difference                                             = 0.0648
```

The inequality is strict: observing the competing cause (`Tired`) lowers the
posterior probability of congestion by about 6.5 percentage points. The test
`tests/test_risk_bn.py::test_explaining_away_inequality_is_strict` enforces
this, so the claim is not just descriptive.

The DAG figure `task3_bn_graph.png` is rendered by
`render_bn_graph()` with the group stamp embedded in the PNG metadata. It is
drawn with Matplotlib primitives rather than `networkx`, which is forbidden by
the project library boundary.

---

## 4. From-scratch rejection sampling

`delivery/risk/sampling.py` implements rejection sampling without
`pgmpy.sampling`:

1. Sample every node in topological order from its counted CPT, conditional on
   its already-sampled parents. Conditional sampling is vectorised by parent
   configuration, so a 100,000-sample query is fast but still written from
   scratch with `np.random.Generator`.
2. Keep samples that match every evidence assignment.
3. Normalise the target-state counts over the accepted samples.
4. Report `accepted_count`, `acceptance_rate`, `estimate`,
   `abs_error_vs_exact`, and `runtime_s`.
5. If no sample is accepted, return status `ZERO_ACCEPTED` with `NaN`
   probabilities instead of dividing by zero.

The experiment compares `N = 1,000` and `N = 100,000` against the exact
`VariableElimination` result for all three queries. The convergence figure
`task3_sampling_vs_exact.png` plots absolute error against sample size on a
logarithmic x-axis. At `N = 100,000` the error is small (well below 0.01 on the
canonical queries) and tighter than at `N = 1,000`, which is the expected
`O(1/√N)` behaviour.

Rejection sampling is intentionally used rather than likelihood weighting: the
brief asks for rejection sampling, and the evidence probabilities on this
network are high enough that acceptance rates remain practical (roughly 10–40%
for the canonical queries).

---

## 5. Risk-aware cost overlay

`delivery/risk/cost_overlay.py` turns a posterior delay probability into a
per-cell cost:

```text
c_risk(cell) = c(cell) · (1 + λ · P(delay = Delayed | evidence(cell)))
```

Only **road** cells are scaled, matching `PD7`; grass, mud, and ford keep their
terrain costs. Blocked cells remain `inf`. The multiplier is always finite and
strictly positive because `λ = 1.43 ≥ 0` and `P(delay) ∈ [0, 1]`.

A `RiskCorridor` assigns one evidence assignment to a set of cells. The
canonical demonstration uses:

- **High-risk corridor:** the road cells in the stop-3 approach rectangle
  `rows 15–18, columns 11–13`, with evidence `Storm`, `Peak`,
  `public_event=Present`, `driver_fatigue=Tired`.
- **Background:** `Clear`, `OffPeak`, both causes absent/rested.

The overlay is passed directly to `delivery.api.plan(start, goals,
cost_map=risk_costs)`. The planner therefore keeps the full `one_way_streets`
and `fog_partial_observability` semantics while optimising the risk-adjusted
costs. The experiment reports the baseline route, the risk-aware route, the
baseline route's cost under the risk map, and the set of new/removed cells. On
the canonical city the route changes: the risk-aware plan avoids the penalised
stop-3 approach and uses the northern detour, demonstrating that the formula is
actually wired into the planner rather than only tabulated.

---

## 6. Files and tests

| File | Purpose |
| --- | --- |
| `delivery/risk/simulator.py` | stochastic episodes, dynamic extra causes, counted CPTs, Laplace policy |
| `delivery/risk/bn.py` | pgmpy DAG/CPDs, `check_model()`, exact queries, explaining away, stamped DAG |
| `delivery/risk/sampling.py` | from-scratch topological rejection sampling and comparison metrics |
| `delivery/risk/cost_overlay.py` | corridor evidence → delay probability → risk cost map; route-change demo |
| `delivery/experiments/stages/stage_task3_risk.py` | CPT/query tables, convergence figure, route-change figure |
| `tests/test_risk_simulator.py` | determinism, ≥2,000 episodes, CPT row sums, dynamic causes, empirical explaining away |
| `tests/test_risk_bn.py` | `check_model()`, CPD parity, valid distributions, predictive/diagnostic effects, strict explaining away, stamped DAG |
| `tests/test_risk_sampling.py` | convergence at 1k vs 100k, determinism, zero-accepted handling, acceptance-rate invariants |
| `tests/test_task3_risk_experiment.py` | quick-mode stamped tables/figures and route change |

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_risk_simulator.py tests/test_risk_bn.py tests/test_risk_sampling.py -q
.\.venv\Scripts\python.exe run_all.py --only task3_risk --quick
```

---

## 7. Limitations

- The simulator is a synthetic generative model. The BN is a correct model of
  that simulator, not a claim that its probabilities are measured from a real
  city. The report must state this.
- Explaining away depends on the two extra causes being marginally independent
  causes of delay. The canonical DAG enforces that; a different project file
  that puts both causes upstream of congestion would weaken the effect.
- The risk overlay is static per corridor and does not update as a vehicle
  moves or as weather changes within a day. Dynamic evidence updates are left
  to the Task 4 integrated simulation.
- Rejection sampling can return `ZERO_ACCEPTED` for very low-probability
  evidence. The API reports this honestly instead of fabricating a posterior.
- The DAG figure is generated by the experiment stage; the repository keeps the
  code and stamped outputs are written under `results/` (quick mode under
  `results/quick/`).
