# Control Tower UI Manual Verification & Screenshot Checklist (P5.2 / PA5)

**Group Stamp:** `Muhammad Waleed Ahmed (513303) | Ahmad Raza (522356) | Ali Hamza (514549)`
**Project:** CS-370 Semester Project — Smart City Delivery Control Tower (`--project`)
**Canonical project:** fleet `4`, capacity `4`, `60` parcels/day, horizon `8` slots, `2` charging bays, `risk_lambda = 1.43`
**Canonical instance:** `432382d9` (22×22), start `(4, 20)`, 5 stops, `slip_probability = 0.23`, `adversary = chaser`, depth `6`, twists `fog_partial_observability` + `one_way_streets`
**Verification date:** 2026-12-11 (P5.2 release cut)
**Target:** all five tabs verified; stamped screenshots saved under `report/figures/ui_*.png`.

---

## 0. Launch & Preconditions

```powershell
# Windows (from the repository root)
.\.venv\Scripts\python.exe -m streamlit run delivery/ui/app.py

# Linux / macOS
./.venv/bin/python -m streamlit run delivery/ui/app.py
```

- [ ] Open `http://localhost:8501` and confirm the page title is **Smart City Delivery Control Tower**.
- [ ] Confirm the sidebar heading **Configuration & Overrides** is visible.
- [ ] Confirm no traceback, red error box, or browser console error is present. The `pgmpy` import `FutureWarning` in the terminal is non-fatal and expected on `pgmpy 1.1.2`.
- [ ] Use `replay`/`mock` dispatcher modes for the mandatory walkthrough; `live` mode is optional, consent-gated, and not required for PA5.

**Pass rule:** every checked step below shows the expected text/metric **and** the stamp is visible at the top header, the bottom footer, and inside the active tab (`Tab Stamp:`). A step fails if it crashes, silently drops parcels, or claims success without the corresponding output.

---

## 1. Stamp & Layout Checks (All Five Tabs)

- [ ] Header stamp: `Muhammad Waleed Ahmed (513303) | Ahmad Raza (522356) | Ali Hamza (514549)`.
- [ ] Footer stamp: same text at the bottom of the page.
- [ ] Tab stamp: every tab starts with `Tab Stamp: ...` and shows the same text.
- [ ] Five tabs, in order:
  1. `1. City Map & Routing`
  2. `2. Fleet Schedule (CSP)`
  3. `3. Delivery Risk (BN)`
  4. `4. Rival Arena`
  5. `5. LLM Dispatcher`

**Captured evidence:** `report/figures/ui_map_routing.png` (plain single route), `ui_map_risk_overlay.png` (risk overlay), `ui_fleet_schedule.png`, `ui_disruption_reschedule.png`, `ui_delivery_risk.png`, `ui_rival_arena.png`, `ui_llm_dispatcher.png`.

---

## 2. Normal-Day Walkthrough

A **normal day** uses the default configuration: no disruption injection, validation enabled, offline dispatcher mode.

### 2.1 Tab 1 — City Map & Routing

- [x] Defaults: `astar`, `own`, depth limit `80`, slip `0.23`, start `(4, 20)`, stops `S0..S4`, twists `fog_partial_observability` + `one_way_streets`, `Risk λ = 1.43`, rival `chaser`, depth `6`, radius `4`, seed `4837854295700141802`.
- [x] Click **Plan Route** → `Status = SUCCESS`, `Cost = 268.0`, `Actions = 65`, `Expanded = 740`; the map draws the depot, route, and all five stop stars.
- [x] Check **Use risk-aware cost overlay**, expand **Risk overlay controls**, keep the default corridor `(0, 15, 10, 21)` and evidence `(none)`, click **Build Risk Overlay** → banner `Overlay ready: P(delay) corridor 0.387 | λ=1.43`.
- [x] Click **Plan Route** again → risk-aware route `Cost = 287.8`, `Actions = 63`, `Expanded = 2,328`; the map shows the delay heatmap and the risk-aware route.
- [x] Switch **Route View** to **Per-vehicle fleet routes**, click **Plan Route** → `Fleet Route Result` with one route per CSP trip and a total plan cost. No crash when switching back to **Single route**.
- [x] Move **Slip Probability (p)** from `0.23` to `0.40`, click **Plan Route** → planner result is unchanged (`SUCCESS`, `268.0`, `65`, `740`) because slip is a simulator/execution parameter, not a planner cost; the configured instance is rebuilt. This is the timed live change in §5.

**Evidence:** `report/figures/ui_map_routing.png` (plain single route with the same base cell colors as the live app) and `report/figures/ui_map_risk_overlay.png` (risk overlay ready, risk-aware cost `287.8`).

### 2.2 Tab 2 — Fleet Schedule (CSP)

- [x] Defaults: `Parcels in batch = 12`, `Batch seed = 20260`.
- [x] Click **Generate Schedule** → `Status = SOLVED`, `Parcels = 12`, `Travel Budget = 460.0`, `Batch = FEASIBLE`.
- [x] `Parcel Table` renders all 12 parcels (scroll inside the grid to see every row); each row shows destination, class, window, and both solver assignments.
- [x] `Schedule Matrix` renders Backtracking+MRV+FC and Min-Conflicts side by side; every solver row is populated.
- [x] `Six Constraint Checks` shows rules `A–F` and `PASS` for both `backtracking` and `min_conflicts`.
- [x] `Solver Metrics` reports both solvers as `SOLVED`, with `assignments_tried`, `backtracks`, `constraint_checks`, `conflicts_initial`, `conflicts_final`, `trips_used`, and `runtime_s`.
- [x] `Inject disruption & reschedule` expander is collapsed by default and expands without recomputing the baseline.

**Evidence:** `report/figures/ui_fleet_schedule.png`.

### 2.3 Tab 3 — Delivery Risk (BN)

- [x] Caption: `Counted from 2,000 simulated episodes | extra causes: public_event, driver_fatigue`; the stamped six-node DAG is rendered with Matplotlib.
- [x] Defaults: `Query variable = delay`, `Query state = Delayed`, `Rejection samples = 5000`; evidence selectors are `(none)`.
- [x] Click **Run Exact vs Sampling Query** → `Exact P(Delayed) ≈ 0.3869`, `Rejection Estimate ≈ 0.39`, `Abs Error ≈ 0.006`; the caption reports accepted samples, acceptance rate, and exact/sampling runtimes.
- [x] The state table shows `OnTime` and `Delayed` with non-zero `Exact` and `Rejection` columns (the rejection column is populated from the same `RejectionResult` as the backend).
- [x] `Risk-Adjusted Route Comparison`: corridor `(0, 15, 10, 21)`, click **Compare Routes** → `Baseline Cost = 268.0`, `Risk Cost = 287.8`, `Route Changed = YES`, caption `new cells 8 | removed cells 13`; the map overlays the baseline and risk-aware routes.
- [x] Optionally set evidence `Weather = Rain`, `Rush Hour = Peak`, `Public Event = Present`, run the query again, and confirm the posterior changes while exact/sampling remain close.

**Evidence:** `report/figures/ui_delivery_risk.png`.

### 2.4 Tab 4 — Rival Arena

- [x] Defaults: `Rival policy = chaser`, `Games = 1`, `Rival depth = 6`, `Use tuned weights = True`.
- [x] Click **Play Game** → a completed outcome (`W/D/L`), `Steps`, `Slip Replans`, and the replan-breakdown JSON render without error.
- [x] Move the **Replay step** slider from `0` to the final step; the map redraws the past trajectory without jumping outside the grid.
- [x] The detail panel shows `Total Cost`, `Delivered`, `Tactical moves`, and `Strategic moves`.
- [x] `Games = 3` or `5` renders the W/D/L record and per-game table (series mode); this is optional for the screenshot.

**Evidence:** `report/figures/ui_rival_arena.png` (chaser, 1 game, `LOSS (CAPTURED)`, 53 steps, 2 slip replans, total cost `205.0`, delivered `1`).

### 2.5 Tab 5 — LLM Dispatcher

- [x] Provider banner shows provider, model, and `API Key Configured: True/False` **without revealing the key**.
- [x] `Benchmark request = P4-01 — route_ordering`; the natural-language request is `Deliver Stop 3 first, then complete the remaining deliveries, using A* with our own heuristic.`
- [x] `Execution mode = replay`, **Argument validation & self-repair** checked.
- [x] Click **Dispatch Request** → `Status = COMPLETED`, `Tool Calls = 1`, `Validation = 0`, latency `< 1 s`; `Final Answer` is the stamped JSON plan and the `Sense–Reason–Action Trace` lists the `plan_route` step and its verification.
- [x] Expand **Full tool arguments and observations** and confirm the observation is the same route payload returned by the direct dispatcher toolbox.
- [x] Optional negative check: select a contradictory request (for example P4-05 breakdown) and confirm the validator records an intervention and repairs the tool call. With validation unchecked, the documented failure is visible rather than hidden.

**Evidence:** `report/figures/ui_llm_dispatcher.png`.

---

## 3. Disruption-Day Walkthrough

A **disruption day** starts from the same certified batch and injects one event into Tab 2.

- [x] In Tab 2, generate the baseline schedule (`12` parcels, seed `20260`).
- [x] Expand **Inject disruption & reschedule**, choose `vehicle_breakdown`, target `0`, slot `3`, click **Inject & Reschedule**.
- [x] `Rescheduled Day` shows `SOLVED`, `Parcels = 12`, `Travel Budget = 460.0`, `Batch = FEASIBLE`.
- [x] Warning: `Disruption applied: vehicle 0 unavailable for the rest of the day`; the `unavailable_vehicles` caption lists `[0]`.
- [x] The rescheduled matrix leaves the V0 row empty and reassigns parcels to the remaining vehicles; all six constraints still report `PASS` for both solvers.
- [x] Change the disruption to `depot_outage`, target `0`, slot `6`, and reschedule again → `Forbidden slots: [6]`, status `SOLVED`, all six constraints `PASS`.
- [x] Change the slot from `6` to `2` and reschedule → `Forbidden slots: [2]`; the output changes rather than showing a stale schedule.
- [x] Optional smoke test: `road_closure` reports closed cells; `rush_parcel`, `rival_swarm`, and `vehicle_breakdown` all return an honest status without crashing.
- [x] Parcel count must never silently drop below `12`; if the instance is over-constrained, the status/reason must say so.

**Evidence:** `report/figures/ui_disruption_reschedule.png` (vehicle breakdown, target 0, slot 3, V0 unavailable, six constraints pass).

---

## 4. Dispatcher Request Walkthrough

- [x] Tab 5, `P4-01 — route_ordering`, `replay`, validation checked → one `plan_route` call, zero validation interventions, `COMPLETED`.
- [x] Confirm the final plan starts with Stop 3 and then serves the remaining stops; the trace's observation equals the direct toolbox result.
- [x] Tab 5, `P4-05` breakdown request, `replay`, validation checked → first scripted `reschedule` call is intercepted with a validation error, a second repaired call succeeds, and the final payload status is `SUCCESS`.
- [x] Repeat P4-05 with validation unchecked → the invalid first call is no longer repaired; this is the documented failure mode, not a UI crash.
- [x] `live` mode: optional only; it warns that the request is sent to the hosted model. Do not run it without explicit consent/quota. The default and committed reproduction path is offline `replay`/`mock`.

---

## 5. Live One-Parameter Change (≤ 5 Minutes)

Use a stopwatch and record the wall time from the first control change to the updated result. The drill is intentionally tiny; the full measured parity set is in [`docs/project_viva_live_changes.md`](project_viva_live_changes.md).

- [x] In the sidebar, change **Slip Probability (p)** from `0.23` to `0.40`.
- [x] Click **Plan Route** in Tab 1.
- [x] Confirm the result banner and map update without a traceback; the planner returns the same optimal plan (`SUCCESS`, `268.0`, `65`, `740`) because slip affects execution, not the deterministic plan cost.
- [x] Start/stop the timer. **Measured backend parity path:** `1.811 s` median (three fresh CLI processes; see §3.1 of the live-change document). **Pass criterion:** ≤ `300 s`; observed ≪ `5 s`.

Optional equivalent drills (all timed in the live-change document): drop Stop `S4` (`1.689 s`), uncheck `one_way_streets` (`1.486 s`), change `Risk λ` (`0.439 s` warm), or change the disruption slot (`0.003 s` warm).

---

## 6. Honesty & Edge-Case Smoke Checks

These checks protect the demo from looking "too good" and are part of the viva narrative.

- [x] `dls` with depth limit `5` reports `CUTOFF` with no fake solution (CLI timing `2.121 s` median; §3.6 of the live-change document).
- [ ] *(Optional)* Empty **Delivery Stops** selection shows the warning and falls back to all canonical stops instead of planning with zero goals.
- [x] Adding `fragile_parcel` to the two canonical twists returns an honest `FAILED` plan with `expanded = 11`; the UI warns that no full solution exists rather than fabricating one.
- [ ] *(Optional)* Invalid RNG seed shows a sidebar error and falls back to the canonical seed.
- [x] No secret/API key appears in the provider banner or trace.

---

## 7. Screenshot Record

All screenshots are full-page captures at `1600 px` width and include the top header stamp, the active tab stamp, and the bottom footer stamp.

| File | Tab / state | Key evidence | Stamp |
| :--- | :--- | :--- | :--- |
| [`ui_map_routing.png`](../report/figures/ui_map_routing.png) | Tab 1, plain single route (primary) | `SUCCESS`, cost `268.0`, actions `65`, expanded `740`; base map colors match the live UI | Yes |
| [`ui_map_risk_overlay.png`](../report/figures/ui_map_risk_overlay.png) | Tab 1, risk overlay (supplementary) | `Overlay ready ... 0.387, λ=1.43`; `SUCCESS`, cost `287.8`, actions `63` | Yes |
| [`ui_fleet_schedule.png`](../report/figures/ui_fleet_schedule.png) | Tab 2, normal day | `SOLVED`, `12` parcels, budget `460.0`; six constraints `PASS` | Yes |
| [`ui_disruption_reschedule.png`](../report/figures/ui_disruption_reschedule.png) | Tab 2, disruption day | `vehicle_breakdown`, target `0`, slot `3`; V0 unavailable; six constraints `PASS` | Yes |
| [`ui_delivery_risk.png`](../report/figures/ui_delivery_risk.png) | Tab 3, BN query + route comparison | exact `0.3869`, rejection `0.3928`, abs error `0.0059`; baseline `268.0` vs risk `287.8` | Yes |
| [`ui_rival_arena.png`](../report/figures/ui_rival_arena.png) | Tab 4, chaser replay | `LOSS (CAPTURED)`, 53 steps, 2 slip replans, cost `205.0` | Yes |
| [`ui_llm_dispatcher.png`](../report/figures/ui_llm_dispatcher.png) | Tab 5, P4-01 replay | `COMPLETED`, 1 tool call, 0 validation, trace + final answer | Yes |

**Not captured / not claimed:** live hosted `live` mode (consent/quota), full 60-parcel day inside the UI (the demo uses the 12-parcel certified batch), and animation smoothness beyond the replay slider smoke check.

---

## 8. Sign-Off

| Check | Result |
| :--- | :--- |
| App starts cleanly | ✅ Headless health `ok`; no traceback |
| Five tabs present and stamped | ✅ `tests/test_ui_control_tower.py` + browser walkthrough |
| Normal day (Tabs 1–5) | ✅ Automated browser walkthrough; screenshots saved |
| Disruption day | ✅ `vehicle_breakdown` and `depot_outage` reschedules verified |
| Dispatcher request | ✅ P4-01 success and P4-05 validator repair verified |
| Live 1-parameter change ≤ 300 s | ✅ Slip drill `1.811 s` backend parity; full wall time ≪ 5 s |
| Screenshots have stamps | ✅ All seven captures show header, tab, and footer stamps |
| **User visual approval** | ✅ **Approved during the PA5 review on 2026-12-11** |

**Verified by:** automated P5.2 browser walkthrough and backend parity run.
**Approved by (group):** PA5 review in the OpenCode session on 2026-12-11 (signatures to be added on the printed checklist).  **Date:** 2026-12-11
