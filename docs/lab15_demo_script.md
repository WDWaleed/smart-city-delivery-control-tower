# Lab 15 Live Demo Script: Smart City Delivery Control Tower

**Group Stamp:** `Muhammad Waleed Ahmed (513303) | Ahmad Raza (522356) | Ali Hamza (514549)`
**Target duration:** 5-7 minutes (timeline below totals about 6:30)
**Canonical instance:** `432382d9` (22x22, start `(4, 20)`, 5 stops, slip `p=0.23`, `chaser` depth 6, twists `fog_partial_observability` + `one_way_streets`)
**Canonical project:** fleet 4, capacity 4, 60 parcels/day, 8 slots, 2 charging bays, `risk_lambda=1.43`
**Demo rule:** the default `replay` dispatcher is used. Do **not** select `live` during the demo; live mode is consent-gated and unnecessary.

---

## 0. Preflight (do this before the timer starts)

1. Close other heavy applications and any open `report/main.docx` review copy.
2. From the repository root, launch the dashboard:

   ```powershell
   .\.venv\Scripts\python.exe -m streamlit run delivery/ui/app.py
   ```

3. Open `http://localhost:8501`; confirm the title **Smart City Delivery Control Tower** and five tabs.
4. Confirm the sidebar defaults: `astar`, `own`, slip `0.23`, all five stops, fog + one-way checked, fragile **unchecked**, `risk λ = 1.43`, rival depth `6`.
5. Open Tab 1 once and click **Plan Route** to warm the planner; leave the result visible. Open Tab 2 and click **Generate Schedule** once to warm the batch cache; this is optional but makes the live demo faster.
6. Keep these fallback files open in a second window: `report/figures/ui_map_routing.png`, `ui_fleet_schedule.png`, `ui_disruption_reschedule.png`, `ui_llm_dispatcher.png`.
7. Keep a terminal ready with the fallback commands (Section 6). Do not run `run_all.py` during the demo; it takes minutes and is not needed.

**If Streamlit fails to start:** use the CLI fallback in Section 6 and the stamped screenshots; do not debug the environment live.

---

## 1. Timeline and Roles

| Time | Segment | Owner | Visible result |
| ---: | --- | --- | --- |
| 0:00-0:30 | Opening and architecture | Any member | Repo tree / README |
| 0:30-2:00 | Normal day: route + fleet schedule | Member A | `SUCCESS` 268.0 / `SOLVED` 12 parcels |
| 2:00-3:15 | Disruption day: breakdown & reschedule | Member B | V0 unavailable, six constraints PASS |
| 3:15-4:45 | Plain-language dispatcher request | Member C | `COMPLETED`, tool trace, final answer |
| 4:45-6:15 | Live one-parameter change & rerun | Member A | `SUCCESS` 247.0, 59 actions |
| 6:15-6:30 | Close: one contract, one pipeline | Any member | Summary |

**Opening line (30 s):**

> "This is the CS-370 Semester Project: a Smart City Delivery Control Tower. The design claim is integration without a second implementation. The OEL `plan`/`cost` API is the single routing contract; the CSP, Bayesian risk layer, daily simulator, and LLM dispatcher all call it. I will show a normal day, a disruption day, a natural-language request, and a live parameter change."

---

## 2. Normal Day Run (90 s)

**Goal:** show the canonical route and a feasible fleet schedule.

### 2.1 Single route (Tab 1)

1. Click **Tab 1: City Map & Routing**.
2. Leave `Route View = Single route`, `Use risk-aware cost overlay` unchecked.
3. Click **Plan Route**.
4. Point to the four metrics: **Status = SUCCESS**, **Cost = 268.0**, **Actions = 65**, **Expanded = 740**.

**Say:**

> "The planner is A* with the project heuristic `own`. On the canonical city it returns a 65-action route costing 268.0 and expands 740 nodes. The map is the generated 22x22 OEL city; the route respects fog and one-way streets."

### 2.2 Fleet schedule (Tab 2)

1. Click **Tab 2: Fleet Schedule (CSP)**.
2. Leave **Parcels in batch = 12**, **Batch seed = 20260**.
3. Click **Generate Schedule**.
4. Point to **Status = SOLVED**, the 12-parcel batch, the **budget 460.0**, the **six constraint checks all PASS**, and the solver comparison.

**Say:**

> "This is a certified 12-parcel daily batch. The CSP uses a wave/trip model, because the literal one-parcel-per-slot model is infeasible for 60 parcels. Backtracking with MRV and forward checking and Min-Conflicts both solve it; all six constraints pass. The full-day certificate has 16 trips and a maximum wave cost of 273 against the budget 460."

**Do not overclaim:** the demo uses the 12-parcel certified batch, not the full 60-parcel day. The full-day result is in `results/tables/` and the report.

---

## 3. Disruption Day: Breakdown and Reschedule (75 s)

1. Stay on **Tab 2**, with the schedule from Section 2 visible.
2. Expand **Inject disruption & reschedule**.
3. Set **Disruption type = `vehicle_breakdown`**, **Target = 0**, **Slot = 3**.
4. Click **Inject & Reschedule**.
5. Point to the **Rescheduled Day** panel: **Status = SOLVED**, **V0 unavailable**, all six constraints **PASS**, and the updated trips.

**Say:**

> "The control tower applies the project's deterministic disruption at slot 3. Vehicle 0 is removed from the available fleet. The rescheduler keeps every undelivered, serviceable parcel from the current slot onward, rebuilds the CSP with the unavailable vehicle and forbidden slots, and solves again. The output is a real reschedule, not a label: V0 is absent and the six checks still pass. If no feasible assignment exists, the system reports missed parcels instead of inventing a schedule."

**Optional follow-up (only if asked):** change the type to `depot_outage`, target `0`, slot `6`; the panel remains `SOLVED` and `forbidden_slots` contains `[6]`. This proves the slot control is wired through.

**Evidence:** `report/figures/ui_disruption_reschedule.png`.

---

## 4. Plain-Language Dispatcher Request (90 s)

1. Click **Tab 5: LLM Dispatcher**.
2. Confirm **Execution mode = `replay`** and **Argument validation & self-repair = checked**.
3. Set **Benchmark request = `P4-01 — route_ordering`**.
4. Read the natural-language request aloud, then click **Dispatch Request**.
5. Point to: **Status = COMPLETED**, **Tool Calls = 1**, **Validation = 0**, the final answer, and the **Sense-Reason-Action Trace**.
6. Expand **Full tool arguments and observations** and show that the answer is backed by a concrete observation.

**Say:**

> "The dispatcher has four required tools: `plan_route`, `simulate`, `reschedule`, and `query_risk`, plus `inspect_twists` for twist evidence. The ReAct loop chooses a tool, executes it, and observes the result. On P4-01 it inspects the twists, plans an A* route, verifies it in the simulator, and returns the result. This is replay mode, so no network call; the live path is off by default and consent-gated."

**Optional 20-second stress variant (only if the examiner asks):**

- Change **Benchmark request** to `P4-05` and click **Dispatch Request** with validation **checked**. The validator blocks or repairs the invented reschedule arguments; the trace shows the gate.
- Then uncheck validation and dispatch `P4-05` again: it fails, which is the honest 50%-without-validation result. Re-check validation afterwards.

**Evidence:** `report/figures/ui_llm_dispatcher.png`.

---

## 5. Live One-Parameter Change and Rerun (90 s)

**Goal:** show a visible change in under 300 s, not just a timer.

1. Click **Tab 1: City Map & Routing**.
2. In the sidebar **Delivery Stops**, deselect **`S4 at (6, 10)`**; keep S0-S3.
3. Click **Plan Route**.
4. Point to **Status = SUCCESS**, **Cost = 247.0**, **Actions = 59**, **Expanded = 362**.

**Say:**

> "One parameter changed: the fifth stop is removed. The route shortens from 65 to 59 actions and the cost falls from 268.0 to 247.0; the expansion count drops from 740 to 362. The UI calls the same configured-instance and `run_ui_plan` backend used by the CLI, so this is not a separate implementation. The measured CLI parity run is about 1.7 seconds, far below the 300-second limit."

**Optional second change (only if time):**

- Re-select S4, uncheck **`one_way_streets`** in the sidebar Twists, click **Plan Route**: `SUCCESS`, cost **215.0**, actions **53**, expanded **172**.
- Say: "Removing a constraint lowers the cost; the planner is responding to semantics, not a cosmetic toggle."

**Honesty trap to avoid:** changing only the **slip probability** does **not** change the planned route cost, because slip is an execution stochasticity. Do not present slip as a route-cost demo. If asked, say the plan stays optimal and slip is exercised in the simulator/replanning path; the measured parity run exists, but the visible cost is unchanged.

**Evidence:** `report/figures/ui_map_routing.png` and the live-change timings in `docs/project_viva_live_changes.md`.

---

## 6. Closing and Fallback

**Close (15 s):**

> "That is the project in four actions: normal routing and scheduling, a disruption reschedule, a validated natural-language request, and a live parameter change. The same `plan`/`cost` contract feeds all four, and `run_all.py` produces the tables and numbers the report cites. Live LLM mode is off by default, and the release is tagged `v2.0.0`."

### Fallback commands (if the UI is unavailable)

```powershell
# Canonical route: SUCCESS, cost 268.0, 65 actions, expanded 740
.\.venv\Scripts\python.exe -m delivery.cli plan --algo astar --heuristic own

# Stop-removal live change: SUCCESS, cost 247.0, 59 actions, expanded 362
.\.venv\Scripts\python.exe -m delivery.cli rerun --algo astar --heuristic own --set "delivery_stops=5,15;16,1;15,12;9,7"

# Feasibility certificate: 16 daily trips, budget 460.0, largest wave 273
.\.venv\Scripts\python.exe -m delivery.cli certify
```

There is **no** CLI flag for `risk_lambda` or disruption slots; those are `ProjectExtension`/CSP rebuild operations and use the UI backend directly. If asked, state that limitation rather than inventing a flag.

### If something errors during the demo

1. Do not debug in front of the examiner.
2. Switch to the stamped screenshot for that tab.
3. State the expected value from this script and offer the CLI parity command.
4. Return to the next demo segment; the four segments are independent.

---

## 7. Likely Examiner Questions During the Demo

| Question | One-line answer | Where to go deeper |
| --- | --- | --- |
| Why 12 parcels, not 60? | The UI demo uses the certified 12-parcel batch; the full 60/134 results are in the official tables and report. | `docs/csp_feasibility_analysis.md` |
| Is the reschedule real? | Yes: V0 is absent from the available fleet and `forbidden_slots` contains the injected slot; all six constraints are rechecked. | `delivery/control_tower/sim_loop.py` |
| Is the LLM live? | No, replay by default; live is consent-gated and excluded from automated runs. | `delivery/llm/client.py` |
| Why does slip not change cost? | Slip is execution stochasticity; it changes replanning, not the deterministic optimal plan cost. | `docs/project_viva_live_changes.md` |
| Why not use a CSP library? | The assignment requires from-scratch solvers; the static import gate enforces it. | `tests/test_no_forbidden_imports.py` |
| Are the risk numbers real? | The BN is a correct model of a synthetic simulator, not measured city data; the report says this. | `report/main.tex` Limitations & Ethics |
| Why is the demo's cost 268? | Canonical A* with the `own` heuristic on instance `432382d9`. | `results/numbers.json` |

For the full question bank, use [`docs/project_viva_qa.md`](project_viva_qa.md). For the code narrative, use [`docs/project_code_walkthrough.md`](project_code_walkthrough.md).

---

## 8. Rehearsal Sign-Off

- [ ] Demo rehearsed end-to-end in 5-7 minutes.
- [ ] All four required segments visible: normal day, disruption reschedule, dispatcher request, live parameter change.
- [ ] No live LLM call and no official-artifact write during the demo.
- [ ] Fallback screenshots and CLI commands open in a second window.
- [ ] Every claimed number matches the script or the report.
- [ ] One member can answer each of the Section 7 questions without opening a file.
