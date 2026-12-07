# CSP Constraints: Wave/Trip Fleet Scheduling (Task 2)

**Status:** Implemented (P2.1-P2.4)
**Date:** 2026-12-07
**Decision records:** `PD3`, `PD4`, `PD5`, `PD11` in [`project_decisions.md`](project_decisions.md)
**Design rationale:** [`csp_feasibility_analysis.md`](csp_feasibility_analysis.md)

This document is the implementation contract for `delivery/csp/`. It defines the
variables, domains, travel budget, the six required constraints `(a)-(f)`, the
feasibility certificate, and the solver metrics. The design rationale and the
proof that the naive one-parcel-per-`(vehicle, slot)` model is infeasible are in
[`csp_feasibility_analysis.md`](csp_feasibility_analysis.md).

---

## 1. Variables and domains

A **parcel** is a frozen record:

```python
Parcel(parcel_id, destination, parcel_class, window_start, window_end)
```

A **trip** is identified by:

```python
Trip(vehicle, slot, trip_index)
```

- `vehicle` is in `0 .. fleet_size - 1`;
- `slot` is a delivery **wave** in `0 .. horizon_slots - 1`;
- `trip_index` is in `0 .. max_trips_per_vehicle_slot - 1` (default `2`).

A **vehicle-wave** is the pair `(vehicle, slot)`. It may contain one or two
trips. A trip carries at most `vehicle_capacity` parcels.

An **assignment** maps every parcel to exactly one trip. The domain of parcel
`p` is the set of trips that satisfy the static constraints:

1. `slot in [p.window_start, p.window_end]`;
2. `p.parcel_class in vehicle_capabilities[vehicle]`;
3. the single-parcel depot-to-destination route is finite and
   `<= travel_budget`;
4. for a `fragile` parcel, the destination is in the fragile-safe component of
   the depot (Section 4).

The full assignment is checked against all six constraints by
`CSPProblem.validate_schedule()`; a domain value is necessary but not
sufficient because capacity, the combined wave budget, and charging depend on
the other parcels assigned to the same trip or wave.

---

## 2. Directed travel cost

All travel checks use the public OEL API:

```python
cost(a, b) -> float   # inf when b is unreachable from a
```

`cost(a, b)` is **directed**: it honours `one_way_streets` and the active twist
stack. It is not a symmetric Euclidean distance. The CSP caches a pairwise cost
matrix over the depot and the parcel destinations, so validation and solver
inner loops do not rebuild the city graph.

### 2.1 Trip route cost

For a trip with stops `s1, ..., sk`, the route is an **open path**

```text
depot -> s_pi(1) -> ... -> s_pi(k)
```

and the cost is the minimum over all stop orders of the sum of directed
`cost` values. For `k <= 6` the solver checks every permutation exactly (the
project capacity is 4). The last stop is the end of the trip; the return leg to
the depot is **not** charged in the same wave. This is the documented boundary
convention: the return/boundary travel is charged to the next wave, and the
next trip starts from the depot again. It keeps the model tractable and is
stated explicitly as a limitation in the report.

Multiple trips in one vehicle-wave are allowed only when the **sum** of their
open-path costs fits the wave budget. This is how the 134-parcel stress batch
fits 35 trips into 32 vehicle-wave slots without ignoring travel.

### 2.2 Per-vehicle-wave travel budget `B`

The budget is calibrated from the city graph, not from a single generated
batch. The implementation:

1. builds the directed city graph for the instance;
2. restricts destinations to the **strongly connected component** containing
   the depot (forward and reverse reachability), so every used pair is
   reachable under one-way streets;
3. samples a deterministic pool of cells from that component;
4. builds `tours = 200` deterministic 8-stop nearest-neighbour tours from the
   depot and records their costs;
5. sets

```text
B = ceil(p95(tour costs) / 10) * 10
```

and raises `B` to the rounded-up maximum finite single-parcel cost so that no
single parcel is infeasible by construction.

On the project city `432382d9` (22 x 22, depot `(4, 20)`, 300 cells in the
depot SCC, `one_way_streets` active), the calibration gives:

```text
B = 460.0
```

The generated certificates stay below it with headroom: the daily batch's
largest wave cost is `273`, and the stress batch's largest is `412`. The
calibration is deterministic and cached per instance. It is a property of the
city, not a hidden constant tuned to a seed; changing the city changes `B`.

---

## 3. Constraint table `(a)-(f)`

| Rule | Requirement | Implementation |
| --- | --- | --- |
| **(a) Time window** | `trip.slot in [parcel.window_start, parcel.window_end]` | Domain construction and `validate_schedule` rule `a`. |
| **(b) Special capability** | `parcel.parcel_class in vehicle_capabilities[trip.vehicle]` | Domain construction and `validate_schedule` rule `b`. |
| **(c) Capacity** | `len(trip.parcels) <= vehicle_capacity`; a vehicle-wave may contain at most `max_trips_per_vehicle_slot` trips, and their combined route cost must fit `B` | `validate_schedule` rule `c`; `ScheduleState.can_assign`; wave-budget check in rule `d`. |
| **(d) Travel budget** | Every trip has a finite directed route; the sum of all trip costs in a vehicle-wave is `<= B`; boundary travel is charged to the next wave | `CSPProblem.trip_route` (exact TSP for `<= 6` stops), `validate_schedule` rules `d` (per-trip and per-wave). |
| **(e) Charging bays** | At most `charging_bays` vehicles perform a two-trip wave in the same slot | `validate_schedule` rule `e`; `ScheduleState.multi_counts`; `can_assign` rejects a new multi-trip wave when the slot is saturated. |
| **(f) Twist-derived rule** | Directed travel is checked with `cost(a, b)`; a `fragile` parcel cannot use a destination whose only routes enter `mud` or `ford` while the parcel is undelivered | Domain construction via `fragile_safe_cells`; fragile-safe shortest-path matrix; `validate_schedule` rule `f`. |

### 3.1 Charging interpretation

A vehicle that performs **two trips in the same wave** must recharge between
them, so it occupies a charging bay during that wave. A vehicle that performs a
single trip recharges after the wave, outside the constrained delivery window.
Therefore rule `(e)` is:

```text
number of vehicle-waves in slot t with two trips <= charging_bays
```

Charging is **not** a cap on departures or on vehicles in transit. This is the
operational reading of "at most `charging_bays` vehicles charging
simultaneously" and is required for the stress batch: 35 trips over 32
vehicle-wave slots need a few two-trip waves. On the project instance the
stress certificate uses 5 charging events across the horizon, never more than
2 in one slot.

### 3.2 Fragile-safe component

The fragile rule is applied even when the `fragile_parcel` twist is not enabled,
because it is a parcel-class restriction in `PD5`. The implementation builds
the city graph with `mud` and `ford` entries forbidden, and keeps the fragile
state undelivered. A destination is fragile-safe only when it is reachable from
the depot **and** can reach the depot again in that graph. The second condition
ensures the vehicle is not trapped after delivery. Fragile trips use a separate
shortest-path matrix built from that graph, so a mixed trip containing a
fragile parcel cannot route through mud/ford for any stop.

---

## 4. Validation and the feasibility certificate

`CSPProblem.validate_schedule(assignment, require_all=True)` returns a
`ValidationReport` with:

- `feasible`: true only when there are no violations;
- `violations`: typed `Violation(rule, message, parcel_ids, trip)` records;
- `trip_loads`, `trip_costs`, `wave_costs`, `charging_events`;
- `trips_used`, `waves_used`.

The checker enforces completeness (every parcel assigned exactly once), all six
rules, and rejects unknown parcel IDs. A schedule that is `feasible` has zero
violations by definition.

`delivery/csp/generator.py` implements the `PD11` contract:

1. `n_parcels` is exactly `project.parcels_per_day` or
   `project.stress_test_parcels`; it is never reduced.
2. Destinations come from the depot's directed SCC, clustered near
   deterministic wave anchors.
3. Classes are balanced over `standard + special_parcel_classes`.
4. Windows have width `time_window_width_slots` and are spread over the
   horizon.
5. A deterministic greedy reference schedule is built and validated. If it is
   feasible, the batch is returned with status `FEASIBLE` and the reference
   assignment as the certificate.
6. If not, the generator resamples deterministically up to `max_attempts`
   (default 20) and records the attempt count and reason.
7. If every attempt fails, it returns status `FEASIBILITY_FAILED` with the last
   batch and an honest reason. It never shrinks the batch to make it fit.

The experiment logs the status, attempt count, requested/generated counts,
travel budget, reference feasibility, and trips used.

---

## 5. Solvers and metrics

Both solvers return the common `CSPSolution`:

| Field | Meaning |
| --- | --- |
| `solved`, `status` | `SOLVED`, `UNSOLVABLE`, `TIMEOUT`, or `INVALID` |
| `assignment` | parcel ID -> `Trip` when available |
| `assignments_tried` | backtracking value assignments or min-conflicts moves |
| `backtracks` | backtracking undo/retry count (0 for min-conflicts) |
| `constraint_checks` | candidate checks performed |
| `conflicts_initial` | conflicts in the min-conflicts initial assignment |
| `conflicts_final` | conflicts remaining (0 when solved) |
| `runtime_s` | wall-clock solve time |
| `trips_used`, `waves_used` | schedule size |
| `candidate_evaluations` | min-conflicts candidate evaluations |
| `method`, `message` | solver label and diagnostic |

### 5.1 Backtracking + MRV + forward checking

`delivery/csp/backtracking.py` is written from scratch:

- **MRV** chooses the unassigned parcel with the fewest domain values,
  tie-broken by parcel ID.
- **Value ordering** is deterministic: prefer an existing non-full trip, then
  fuller trips, then lower wave-budget utilisation, then slot/vehicle/index.
- **Forward checking** removes a full trip from unassigned domains and blocks a
  second trip in a vehicle-wave when the slot's charging budget is already
  saturated. Domains are restored on backtrack.
- A `use_mrv=False, use_forward_checking=False` mode provides the chronological
  baseline used by the tests.

The exact search is complete: `UNSOLVABLE` means the finite domain space was
exhausted, not that a heuristic gave up. `TIMEOUT` is returned only when the
caller's node/time budget is exhausted.

### 5.2 Min-conflicts

`delivery/csp/min_conflicts.py` is written from scratch:

- initialises a complete assignment with a least-loaded greedy-random pass
  driven by an explicit `np.random.Generator(seed)`;
- repeatedly picks a conflicted parcel and moves it to the trip with the
  smallest local conflict delta (capacity, wave budget, charging);
- uses random-walk noise and sideways moves to escape plateaus;
- restarts from a fresh greedy-random assignment after `stall_limit`
  non-improving steps, up to `max_restarts`, within `max_steps`;
- time windows, class capability, and fragile reachability are enforced by the
  domains, so they cannot become conflicts;
- the best assignment seen is retained and re-validated before it is reported
  as `SOLVED`.

A zero-conflict state is never trusted blindly: it is passed through
`validate_schedule`, and a mismatch is reported as `INVALID` rather than
`SOLVED`.

---

## 6. Measured behaviour on the project instance

Reproducible seeds `2026` (daily) and `2027` (stress), solver seed `7`:

| Batch | Status | Attempts | Trips | Waves | Max wave cost | Charging events |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Daily `n=60` | `FEASIBLE` | 1 | 16 | 16 | 273 | 0 |
| Stress `n=134` | `FEASIBLE` | 1 | 35 | 30 | 412 | 5 |

Solver results on those certificates:

| Batch | Solver | Status | Assignments / moves | Backtracks | Checks / evals | Runtime |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Daily `n=60` | BT + MRV + FC | `SOLVED` | 60 | 0 | 60 | 0.012 s |
| Daily `n=60` | Min-Conflicts | `SOLVED` | 15 | 0 | 164 | 0.015 s |
| Stress `n=134` | BT + MRV + FC | `SOLVED` | 134 | 0 | 134 | 0.018 s |
| Stress `n=134` | Min-Conflicts | `SOLVED` | 179 | 0 | 2240 | 0.197 s |

All reported schedules pass `validate_schedule()` with zero violations. The
daily batch uses 16 trips for 60 parcels (lower bound `ceil(60/4) = 15`); the
stress batch uses 35 trips for 134 parcels (lower bound `ceil(134/4) = 34`).

### 6.1 Crossover analysis

On the project's **certified** batches, exact Backtracking + MRV + FC is the
faster method at both 60 and 134 parcels: the greedy reference certificate and
the clustered windows leave a consistent value order, so the solver assigns
each parcel once (`assignments_tried == n`) with no backtracking. Min-Conflicts
must repair the charging/capacity conflicts created by its deliberately
spread-out greedy initialisation, so its move count grows with the number of
conflicts (about 15 moves at 60 parcels and 179 at 134 parcels in the run
above).

The crossover is therefore not reached on this instance. It appears when exact
search's node count grows exponentially rather than linearly, for example:

- much tighter travel budgets or one-slot windows, where forward checking
  prunes many values and the remaining search thrashes;
- dense special-class or charging constraints that make the greedy certificate
  fail and force deep backtracking;
- larger batches with weak domain pruning, where Min-Conflicts' polynomial
  per-step work is preferable to exploring an exponential tree.

Min-Conflicts is retained as the scalable fallback for those cases, and the
experiment records both solvers so the crossover can be detected if the
instance or generator changes. It is not claimed to be faster on the current
certified batches, and the results table reports the measured numbers rather
than a predicted winner.

---

## 7. Files and tests

| File | Purpose |
| --- | --- |
| `delivery/csp/model.py` | `Parcel`, `Trip`, `CSPProblem`, domains, exact trip routes, fragile support, `validate_schedule`, `ScheduleState` |
| `delivery/csp/generator.py` | deterministic daily/stress generation and feasibility certificate |
| `delivery/csp/backtracking.py` | from-scratch backtracking + MRV + forward checking |
| `delivery/csp/min_conflicts.py` | from-scratch min-conflicts with explicit RNG |
| `tests/test_csp_model.py` | per-constraint tests, cost integration, daily certificate, determinism, no parcel-count reduction |
| `tests/test_csp_backtracking.py` | independent brute-force oracle on 4/6 parcels, MRV/FC vs chronological, daily schedule |
| `tests/test_csp_min_conflicts.py` | 100/134/150-parcel stress instances, determinism, conflict reporting |
| `delivery/experiments/stages/stage_task2_csp.py` | 10 daily + 10 stress benchmark, stamped table and figure |

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_csp_model.py tests/test_csp_backtracking.py tests/test_csp_min_conflicts.py -q
.\.venv\Scripts\python.exe run_all.py --only task2_csp --quick
```
