# CSP Feasibility Analysis: Why the Naive Fleet-Scheduling Model Cannot Work

**Status:** Design decision for P2.1 (Task 2 — Fleet Scheduling)  
**Date:** 2026-12-05  
**Decision record:** `PD4`, `PD5`, `PD11` in [`project_decisions.md`](project_decisions.md)  
**Related:** [`project_source_audit.md`](project_source_audit.md), [`project_decisions.md`](project_decisions.md)

---

## 1. Inputs

The values below are read from `instances/432382d9/project.json`; none are hard-coded in the solver.

| Parameter | Value |
| --- | ---: |
| `fleet_size` | 4 |
| `vehicle_capacity` | 4 |
| `parcels_per_day` | 60 |
| `stress_test_parcels` | 134 |
| `horizon_slots` | 8 |
| `time_window_width_slots` | 2 |
| `charging_bays` | 2 |
| `special_parcel_classes` | `cold_chain`, `hazmat` |
| `vehicle_capabilities` | V1: standard + cold_chain; V2: standard + hazmat; V3: standard + hazmat; V4: standard + cold_chain + hazmat |

A parcel $i$ has a destination cell, a class, and a release/deadline window $[e_i, l_i]$ of width `time_window_width_slots`. Travel between cells is given by the OEL wrapper `cost(a, b)`, which is directed under `one_way_streets`.

---

## 2. The failure mode

The task description says “variables `(vehicle, time_slot)` per parcel.” Read literally, each parcel is assigned to exactly one `(vehicle, slot)` pair and each pair holds one parcel. That model fails immediately:

$$
\underbrace{4}_{\text{vehicles}} \times \underbrace{8}_{\text{slots}} = 32
\quad\text{assignment positions}
\quad<\quad
\underbrace{60}_{\text{parcels}}
$$

At least 28 parcels cannot be assigned. This is a pigeonhole impossibility, not a search-efficiency problem: no amount of MRV, forward checking, Min-Conflicts, or runtime can fix it.

The same arithmetic blocks the stress instance even after allowing multiple parcels per pair:

$$
4 \times 8 \times 4 = 128 \quad<\quad 134
$$

so `stress_test_parcels = 134` is also impossible under a one-position-per-`(vehicle, slot, capacity)` reading.

---

## 3. The five interacting issues

### 3.1 One parcel per `(vehicle, slot)` is impossible

32 positions for 60 parcels. The daily instance is unsatisfiable before any time window or travel constraint is considered.

### 3.2 Allowing capacity 4 does not fix travel time

If a `(vehicle, slot)` pair may hold up to `vehicle_capacity = 4` parcels, raw capacity becomes 128. But the daily load then requires

$$
\frac{60}{4} = 15 \text{ parcels per vehicle per day}
$$

and each vehicle only has 8 slots. Constraint (d) requires enough travel time between consecutive parcels using `cost(a, b)`. Under the original PD4 mapping

$$
\text{travel slots} = \left\lceil \frac{\text{cost}(a,b)}{\text{speed\_cost\_per\_slot}} \right\rceil
$$

almost every non-zero inter-parcel move consumes at least one whole slot. A vehicle doing 15 deliveries needs roughly 14 inter-parcel moves, i.e. about 14 slots, but only has 8. The schedule is still infeasible even though the raw capacity looks sufficient.

### 3.3 The stress instance exceeds capacity

With `stress_test_parcels = 134` and at most 4 parcels per `(vehicle, slot)`, the maximum is 128. Min-Conflicts can minimise the number of violated assignments, but it can never reach zero conflicts. Any experiment that reports a fully solved 134-parcel instance under this model would be making a false claim.

### 3.4 “2 charging bays” is ambiguous

Two readings produce very different capacity:

- **Charging-only reading:** at most 2 vehicles are charging at any time. Vehicles in transit are unaffected. Daily capacity remains 128 (or 256 with multiple trips per wave).
- **Departure-limiting reading:** at most 2 vehicles may operate/depart per slot. Then only

$$
2 \times 8 \times 4 = 64
$$

positions exist for 60 parcels, leaving almost no slack for windows, special classes, travel, or the 3 disruptions.

The PDF wording is “limited charging bays / depot slots per time slot.” The charging-only reading is the defensible one: a charging bay is a resource for charging, not a hard cap on how many vehicles may be on the road.

### 3.5 Special-class capacity binds earlier than total capacity

`cold_chain` is supported only by V1 and V4 (2 vehicles), so cold-chain capacity is

$$
2 \times 8 \times 4 = 64
$$

per day under the per-slot model. If the generator assigns too many cold-chain parcels, the instance becomes infeasible even when the total parcel count fits. The same applies to `hazmat` (V2, V3, V4 — 3 vehicles). A feasibility-aware generator must balance classes and verify per-class capacity.

---

## 4. Why the project could not work with the naive model

The failure is not isolated to Task 2. It propagates through the whole project:

1. **P2.2 Backtracking + MRV + FC** would return `UNSOLVABLE` or hit its timeout on the daily instance. The acceptance criterion “returned daily schedule passes `validate_schedule()` with 0 violations” could never be met.
2. **P2.3 Min-Conflicts** would run to its budget and report conflicts it cannot remove, especially on the 134-parcel stress instance.
3. **P2.4 Task 2 experiment** would report 0% solved or misleadingly low assignments-tried numbers, with no meaningful comparison between exact search and local search.
4. **P4.1 Daily simulation loop** starts from the CSP schedule. With no feasible schedule, there is nothing to route, simulate, slip, or reschedule.
5. **P4.3 C0/C1/C2 comparison** depends on C1 = C0 + CSP. If C1 cannot schedule the day, the three configurations are not comparable and the reported on-time rates, costs, and interceptions are meaningless.
6. **The report and viva** would contain claims of a working scheduler that the code cannot reproduce. That is a direct academic-integrity problem, not just a bug.

---

## 5. Options considered

| Option | Model | Daily 60 | Stress 134 | Verdict |
| --- | --- | ---: | ---: | --- |
| **B — strict** | One parcel per `(vehicle, slot)`; each hop consumes a slot | 32 positions → impossible | impossible | Rejected: contradicts the generated instance |
| **C — loose** | Up to 4 parcels per `(vehicle, slot)`; intra-slot travel ignored | 128 → fits | 128 → 6 short | Rejected: violates constraint (d) and still fails stress |
| **A — wave/trip (chosen)** | Slot = delivery wave; parcels assigned to trips; each trip ≤ capacity; cumulative travel budget per wave; multiple trips per vehicle-wave allowed | fits | fits with multiple trips | **Adopted** |

Option A is the only one that is both faithful to OEL `cost(a, b)` and feasible for the generated instances. It is a documented deviation from the original PD4 one-slot-per-edge wording and is recorded as `PD4`/`PD11`.

---

## 6. Option A: formal model

### 6.1 Definitions

- **Wave:** one discrete slot $t \in \{0,\dots,\text{horizon\_slots}-1\}$. A wave is a planning bucket, not a single grid move.
- **Trip:** one vehicle route starting and ending at the depot (or at its first/last stop), carrying at most `vehicle_capacity` parcels. A trip is identified by `(vehicle, slot, trip_index)`.
- **Assignment:** each parcel $i$ maps to exactly one trip. The trip's wave must lie in $[e_i, l_i]$.
- **Travel budget:** each wave has a budget $B$ in OEL cost units. The sum of `cost(a, b)` along every trip in that wave, plus the boundary travel from the previous wave, must not exceed $B$.
- **Charging event:** a vehicle may need to charge after a trip. At most `charging_bays` vehicles may charge simultaneously. Charging does not consume a delivery position and does not cap departures.

### 6.2 Constraints `(a)`–`(f)`

| Rule | Option A interpretation |
| --- | --- |
| **(a) Time window** | `trip.slot ∈ [parcel.window_start, parcel.window_end]` |
| **(b) Special capability** | `parcel.class ∈ vehicle_capabilities[trip.vehicle]` |
| **(c) Capacity** | `len(trip.parcels) ≤ vehicle_capacity`; a vehicle may have multiple trips in a wave only if their combined route cost fits the wave budget |
| **(d) Travel time** | The ordered route of each trip satisfies `sum cost(consecutive stops) ≤ B`; boundary travel between waves is charged to the next wave's budget. `ceil(cost/B)` is a diagnostic for edges that exceed a whole wave, not a per-edge slot charge |
| **(e) Charging bays** | At most `charging_bays` vehicles are in a charging state at any wave. This does not limit how many vehicles may depart or be in transit |
| **(f) Twist rule** | All travel checks use directed `cost(a, b)` under `one_way_streets`; `fragile` parcels cannot use mud/ford-only corridors and are flagged infeasible if no legal path exists |

### 6.3 Generator contract

`delivery/csp/generator.py` must produce a batch and a **feasibility certificate** before the solver runs:

1. Deterministic `np.random.Generator` seeded from the project instance seed.
2. Destinations drawn from passable city cells, with corridor/cluster bias so trips can satisfy the travel budget.
3. Class mix balanced against per-class vehicle capacity (cold-chain ≤ 2 vehicles, hazmat ≤ 3).
4. Windows of width `time_window_width_slots` placed to spread load across waves.
5. A validator checks all six constraints and the per-class capacity bounds.
6. If validation fails, resample deterministically up to a bounded number of attempts and log the attempt count. **Never silently reduce `parcels_per_day` or `stress_test_parcels`.**
7. If no feasible batch is found after the bound, return an honest `FEASIBILITY_FAILED` status with the reason; the experiment reports it rather than fabricating a schedule.

### 6.4 Stress instance

The stress batch is intentionally larger. With `stress_test_parcels = 134` and capacity 4, at least

$$
\left\lceil \frac{134}{4} \right\rceil = 34
$$

trips are required. There are 32 vehicle-wave slots, so a few waves must carry two trips (or the model must report that the instance is over-constrained). The recommended configuration allows up to two trips per vehicle-wave when the combined route cost fits the wave budget. If the user/instructor prefers a strict one-trip-per-wave model, the stress instance is deliberately over-constrained and the experiment must report `solved_rate < 100%` and final conflicts honestly.

---

## 7. Why Option A solves the problem

### 7.1 Daily instance

- 60 parcels at capacity 4 require `ceil(60/4) = 15` trips.
- There are `4 vehicles × 8 waves = 32` vehicle-wave slots, so 15 trips use less than half of the available trip slots.
- Average load is `60 / (4 × 8) = 1.875` parcels per vehicle-wave, i.e. about 47% of capacity 4.
- A trip of 4 parcels has 3 inter-parcel edges plus depot edges; a wave budget large enough for a short clustered route fits comfortably.
- Cold-chain: about 20 parcels over 2 capable vehicles = 10 per vehicle over 8 waves = 1.25 parcels per vehicle-wave, well below capacity.
- Hazmat: about 20 parcels over 3 capable vehicles ≈ 0.83 per vehicle-wave.

The daily instance is feasible with margin for windows, slips, and the three disruptions.

### 7.2 Stress instance

- 134 parcels require 34 trips.
- 32 vehicle-wave slots are available; allowing two trips in a few waves (subject to the combined budget) covers 34 trips.
- Per-class counts must be balanced so cold-chain (2 vehicles) and hazmat (3 vehicles) do not exceed their own capacity.
- If two-trip waves are disallowed, the model reports the instance as over-constrained instead of claiming success.

### 7.3 Charging bays

With the charging-only interpretation, 2 bays constrain simultaneous charging, not the number of vehicles on the road. The 3 disruptions (`road_closure`, `rush_parcel`, `vehicle_breakdown` in the current instance) can be absorbed because the daily load is below 50% of capacity. If the instructor insists on the departure-limiting reading, the project must document the reduced capacity and report lower solved rates honestly.

---

## 8. Consequences for implementation

| Area | Change |
| --- | --- |
| `delivery/csp/model.py` | Add `Trip`, trip-aware `Assignment`, `travel_budget`, `validate_schedule()` with all six rules and the feasibility certificate |
| `delivery/csp/generator.py` | Feasibility-first generation, class balancing, bounded deterministic resampling, no silent parcel reduction |
| `delivery/csp/backtracking.py` | MRV/FC over `(vehicle, slot, trip)` or an equivalent trip domain; track assignments, backtracks, constraint checks, runtime |
| `delivery/csp/min_conflicts.py` | Conflict function includes capacity, windows, capability, travel budget, charging; stress results report `solved_rate` and final conflicts |
| `delivery/experiments/stages/stage_task2_csp.py` | Report feasibility rate, trips, assignments tried, runtime, conflicts, and the daily/stress distinction |
| `delivery/control_tower/sim_loop.py` | Consume the same trip/wave schedule; reschedule remaining parcels after disruptions |
| `delivery/control_tower/evaluator.py` | C0/C1/C2 use the same feasible schedule semantics |
| Tests | Brute-force oracle on tiny instances; daily certificate; stress honesty; constraint-by-constraint unit tests |
| Report | Task 2 explains the infeasibility proof and the adopted model; limitations note the wave abstraction |

---

## 9. Validation and acceptance

1. **Unit tests:** each of `(a)`–`(f)` accepts a valid assignment and rejects a single-constraint violation.
2. **Brute-force oracle:** on 4–6 parcel fixtures, the from-scratch solver matches exhaustive search.
3. **Daily certificate:** `validate_schedule()` returns 0 violations for every generated daily batch, or the generator returns `FEASIBILITY_FAILED` with a reason.
4. **Stress honesty:** if `status == SOLVED`, `conflicts_final == 0`; otherwise the experiment reports `solved_rate` and conflicts without claiming success.
5. **Determinism:** fixed seed produces identical batches, assignments, and metrics.
6. **No silent shrinking:** a test asserts that the generated parcel count equals `parcels_per_day` / `stress_test_parcels` even when resampling occurs.

---

## 10. Risks and limitations

- The wave abstraction is a modeling choice. It must be explained in the report and viva; it is not a claim that a vehicle can teleport between stops.
- `slot_travel_budget` must be calibrated from the grid and documented, with a sensitivity check. It must not be a hidden constant tuned to make one seed pass.
- If the instructor requires strict one-parcel-per-slot semantics, the daily instance is mathematically impossible; that conflict must be raised rather than hidden.
- The charging-bay interpretation should be stated explicitly in the report. If the instructor prefers the departure-limiting reading, the reduced capacity and lower solved rates must be reported.
- Resampling can hide a bad generator. The feasibility rate and attempt count must be logged and reported.

---

## 11. Decision

Adopt **Option A** (wave/trip model) with:

- 3-member OEL stamp unchanged (`PD2`),
- directed OEL `cost(a, b)` for all travel checks (`PD5`),
- feasibility-certified generation and honest stress reporting (`PD11`).

This is the model that makes Tasks 2 and 4 executable on the generated instances without falsifying results.
