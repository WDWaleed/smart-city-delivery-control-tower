# Source Document Audit: CS-370 Semester Project

**Date of Audit:** 2026-12-03  
**Project:** Smart City Delivery Control Tower  
**Course:** CS-370 Artificial Intelligence, Fall 2026 (Lab 15 Demonstration)  
**Auditor:** Autonomous Development Agent (Antigravity)

---

## 1. Verified Source Files & Cryptographic Hashes

Both primary authoritative source documents are present in the workspace root and have been verified byte-for-byte.

| File | Relative Path | Size | Format / Pages | SHA-256 Hash |
| :--- | :--- | :--- | :--- | :--- |
| **Semester Project Brief** | `CS-370 AI — Semester Project Smart City Delivery Control Tower.pdf` | 232,947 bytes | PDF / 4 pages | `79BFD6093A0DEE1AE648E09C64DE5925CAD0F78436EEEE5BDB7966E47FDE0A2E` |
| **Instance Generator** | `oel_instance.py` | 5,088 bytes | Python script | `9D7BE454581F53712E397F4D517D86D75CECF9B2F51F99AF0BC507A7CC2E0784` |

*Policy: Neither source document will be modified during the project. `oel_instance.py` is SHA-256 pinned in `delivery/instance.py` and verified by `tests/test_instance.py`.*

---

## 2. `oel_instance.py --project` Generator Behaviour

`oel_instance.py` (88 lines) preserves the exact OEL `make_instance(cms_ids)` logic (using `h[:16]` of SHA-256 of sorted, upper-cased, `|`-joined CMS IDs) and adds `make_project_extension(cms_ids)` (using `h[16:32]` of the same hash).

When invoked with `--project`, it saves `grid_<instance_id>.npy` and prints JSON containing:
- `oel_instance`: identical to OEL (`instance_id`, `grid_size`, `terrain_cost`, `obstacle_density`, `start`, `delivery_stops`, `adversary`, `slip_probability`, `adversary_search_depth`, `twists`).
- `project_extension`:
  - `fleet_size`: integer in `[3, 5]`
  - `vehicle_capacity`: integer in `[4, 8]`
  - `vehicle_capabilities`: list of `fleet_size` lists, each starting with `"standard"` plus random subset of `special_parcel_classes` (guaranteed at least 1 capable vehicle per special class)
  - `special_parcel_classes`: 2 classes sampled without replacement from `["fragile", "cold_chain", "hazmat"]`
  - `parcels_per_day`: integer in `[30, 60]`
  - `stress_test_parcels`: integer in `[100, 150]`
  - `horizon_slots`: chosen from `[8, 10, 12]`
  - `time_window_width_slots`: integer in `[2, 4]`
  - `charging_bays`: integer in `[1, 2]`
  - `bn_extra_causes`: 2 causes sampled without replacement from `["roadworks", "driver_fatigue", "vehicle_condition", "sensor_outage", "public_event"]`
  - `risk_lambda`: float in `[0.5, 2.0]` rounded to 2 decimal places
  - `disruptions`: 3 events at distinct sorted slots in `[2, horizon_slots - 2]`, each with `type` sampled without replacement from `["road_closure", "vehicle_breakdown", "rush_parcel", "depot_outage", "rival_swarm"]` and integer `target` (road segment idx / vehicle idx / #parcels / outage slots / #rival moves).

*Note on group size vs PDF text:* The PDF mentions "3 or 4 students (same group as the OEL)" in the header table and "CMS IDs of all three members" in Section 3.1. The group has 4 members, but the output stamp uses only the 3 original OEL CMS IDs (`513303`, `522356`, `514549`). `config/members.json` is therefore restored to the existing 3-member OEL file and is the sole source of `STAMP`; `config/group_members.json` records all 4 members and feeds only the report author block. `config/run.yaml` freezes `instance_cms_ids` to the same 3 OEL IDs per PA1.

---

## 3. Comprehensive Brief Requirements Checklist

### 3.1 Core Reuse & Identification
- Reuse OEL code as the core library; expose `plan(start, goals)` returning a route and `cost(a, b)` returning travel cost between two cells (Page 1).
- Every table, plot, console output, dashboard screen, and report figure must show the full name and CMS ID of every group member via `stamp()` (Page 1).
- Viva live change: adapt to a live change of one parameter and rerun (Page 1).

### 3.2 Task 1: Rival Agent (Page 2)
- Small game window around vehicle (e.g., 7×7), turn-based Minimax and Alpha-Beta pruning, using instance rival type (`chaser`, `blocker`, `interceptor`) and search depth.
- Own evaluation function with $\ge 4$ features + weight tuning experiment.
- Slip with instance `slip_probability` and replan from new position.
- Report: node counts by Minimax vs Alpha-Beta at each depth, $\ge 30$ games (W/D/L) with 95% CIs, replanning frequency.

### 3.3 Task 2: Fleet Scheduling (Page 2)
- CSP model: variables `(vehicle, time_slot)` per parcel; constraint table covering rules `(a)-(f)`:
  - `(a)` delivery inside parcel time window
  - `(b)` special parcels (`fragile`, `cold_chain`, `hazmat`) only to capable vehicles
  - `(c)` vehicle never exceeds capacity
  - `(d)` enough travel time between consecutive parcels using OEL `cost(a, b)`
  - `(e)` limited charging bays / depot slots per time slot
  - `(f)` one extra rule from an active OEL twist
- Solve daily instance with **from-scratch** Backtracking + MRV + Forward Checking.
- Solve larger stress-test instance with **from-scratch** Min-Conflicts local search.
- Report: assignments tried and runtime of each method on both instances + discussion.

### 3.4 Task 3: Delivery Risk (Pages 2–3)
- $\ge 6$-node Bayesian Network: `weather`, `rush_hour`, `congestion`, the 2 `bn_extra_causes`, and `delay`. Draw graph.
- Estimate every CPT by counting from $\ge 2,000$ simulator runs.
- Answer $\ge 3$ queries with exact inference in `pgmpy` (at least 1 showing explaining away).
- Implement **from-scratch** Rejection Sampling and compare against exact inference at $1,000$ and $100,000$ samples.
- Risk-aware planning: multiply road cost $c$ by $(1 + \lambda \cdot P(\text{delay}))$ and show an example route that changes due to risk.

### 3.5 Task 4: Integrated System and Dispatcher (Page 3)
- Daily simulation loop: CSP schedule $\to$ risk-aware routing $\to$ vehicle movement (slips + rival) $\to$ reschedule on 3 disruption events.
- LLM dispatcher with 4 tools (`plan_route`, `simulate`, `reschedule`, `query_risk`), argument validation before execution, tested on 10 plain-language requests, logging wrong tool choices or invented values.
- Compare `C0` (OEL planner only), `C1` (C0 + CSP), `C2` (C1 + risk-aware costs) over $\ge 10$ simulated days: on-time delivery rate, total route cost, rival interceptions (mean $\pm$ 95% CI).

---

## 4. Allowed & Prohibited Libraries (Page 3)

- **Allowed:** `numpy`, `scipy`, `pandas`, `matplotlib`, `streamlit`, `pygame`, `tkinter`, any LLM library, **`pgmpy` (for building the BN and exact inference only)**.
- **Prohibited:** `networkx` path functions, `simpleai`, AIMA code, `python-constraint`, `OR-Tools`, ready-made Minimax packages, `pgmpy.sampling` (rejection sampling must be from scratch).

---

## 5. Deliverables, Report & Assessment Rubric (Pages 3–4)

- **Source code:** README, requirements, single command (`python run_all.py`) reproducing all results.
- **Dashboard:** Streamlit / pygame / tkinter showing map, routes, schedule, risk values, rival, and dispatcher.
- **Report:** 8–10 pages IEEE format (formal models, implementation, results, limitations, half-page ethics discussion on neighbourhood delay bias & confident wrong LLM answers + safeguards).
- **Lab 15 Demonstration:** 5–7 min live demo (normal day, disruption day, 1 dispatcher request) + 3–5 min technical walkthrough + 3–5 min Q&A.
- **Rubric weights:** Conceptual Understanding & Presentation (20), Implementation & Originality (30), Model Selection & Training (20), System Deployment & UI (15), Documentation & Reporting (15).
