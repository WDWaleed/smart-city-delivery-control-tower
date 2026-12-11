# Control Tower Live-Change Drills & Measured Timings (P5.2 / PA5)

**Group Stamp:** `Muhammad Waleed Ahmed (513303) | Ahmad Raza (522356) | Ali Hamza (514549)`
**Project:** CS-370 Semester Project — Smart City Delivery Control Tower (`--project`)
**Canonical instance:** `432382d9` (22×22), start `(4, 20)`, 5 stops, `slip_probability = 0.23`, `adversary = chaser`, depth `6`, twists `fog_partial_observability` + `one_way_streets`
**Canonical project:** fleet `4`, capacity `4`, `60` parcels/day, horizon `8` slots, `2` charging bays, `risk_lambda = 1.43`, BN causes `public_event` + `driver_fatigue`
**Target:** every live change completes in **≤ 300 s** from control change to updated result.
**Measured:** 2026-12-11 on Windows 11 (`10.0.26200`), AMD64, Python `3.13.5`, Streamlit `1.67.0`, `pgmpy 1.1.2`.

---

## 1. UI → Backend → CLI Parity Contract

The dashboard is a thin presentation layer. Every action below calls the same validated backend used by the experiments and the CLI; there is no second planner, CSP solver, BN, or dispatcher implementation in `delivery/ui/app.py`.

| Drill | UI control / action | Backend call used by the UI | Parity path |
| :--- | :--- | :--- | :--- |
| `slip_probability` | Sidebar **Slip Probability (p)** slider → **Plan Route** | `build_configured_instance(...)` → `run_ui_plan(inst, algo, heuristic, ...)` | `python -m delivery.cli rerun --set slip_probability=...` (the CLI imports and calls the same `run_ui_plan`) |
| `stop` | Sidebar **Delivery Stops** multiselect → **Plan Route** | `build_configured_instance(...)` → `run_ui_plan(...)` | `python -m delivery.cli rerun --set delivery_stops=...` |
| `twist` | Sidebar twist checkboxes → **Plan Route** | `build_configured_instance(...)` → `run_ui_plan(...)` | `python -m delivery.cli rerun --set twists=...` |
| `risk_lambda` | Sidebar **Risk λ** slider → Tab 3 **Compare Routes** | `run_ui_risk_overlay(inst, project, risk_lambda=..., include_route_change=True, route_goals=inst.delivery_stops)` | Same Python backend call; `delivery.cli rerun` does not expose a λ override because λ is a `ProjectExtension` field, not an `Instance` override |
| `disruption_slot` | Tab 2 **Generate Schedule** → **Inject disruption & reschedule** → slot + **Inject & Reschedule** | `build_ui_csp_schedule(project_instance, project, n_parcels=..., seed=..., disruption={...})` | Same Python backend call; `delivery.cli rerun` has no disruption-slot override |

**Why the last two use Python parity instead of `rerun`:** `delivery/overrides.py` applies only planner/instance fields. `risk_lambda` lives in `ProjectExtension`, and disruption injection is a CSP rebuild (`forbidden_slots` / `unavailable_vehicles` / blocked cells), not a planner override. The UI and the timing script therefore call the exact same backend functions directly. This is stated explicitly so the viva answer never overclaims a CLI flag that does not exist.

**Caches that affect timings:**

- `_RISK_CACHE` in `delivery/ui/backend.py`: caches the 2,000-episode dataset, BN model, states, and canonical project context keyed by `(n_episodes, seed)`.
- `_BATCH_CACHE`: caches the certified 12-parcel batch keyed by instance, parcel count, and seed.
- `cfg_hash = compute_config_hash(cfg)`: invalidates the Tab 1 overlay when the sidebar configuration changes.

The first risk query/overlay pays the cold context cost; later λ changes are warm. The first CSP generation pays the batch-generation cost; later slot changes reuse the cached batch and only rebuild the constrained problem and solve it.

---

## 2. Measurement Method

### 2.1 CLI drills (`slip`, `stop`, `twist`)

Each command was run three times in a **fresh Python process**; process startup, imports, planning, and JSON serialization are included. The median and maximum are reported. Outputs are parsed from `--json`.

```powershell
$env:PYTHONWARNINGS = "ignore"
.\.venv\Scripts\python.exe -m delivery.cli rerun --algo astar --heuristic own --json
.\.venv\Scripts\python.exe -m delivery.cli rerun --algo astar --heuristic own --set slip_probability=0.40 --json
.\.venv\Scripts\python.exe -m delivery.cli rerun --algo astar --heuristic own --set "delivery_stops=5,15;16,1;15,12;9,7" --json
.\.venv\Scripts\python.exe -m delivery.cli rerun --algo astar --heuristic own --set twists=fog_partial_observability --json
.\.venv\Scripts\python.exe -m delivery.cli rerun --algo astar --heuristic own --set twists=fog_partial_observability,one_way_streets,fragile_parcel --json
```

### 2.2 Project-level drills (`risk_lambda`, `disruption_slot`)

The timing script called the UI backend directly, three times after the relevant cache was built. A separate cold measurement records the first context/batch build. The reported value is **backend compute wall time**; a browser click additionally pays the Streamlit rerun and widget rendering, which remains far below the 300 s target.

```python
from delivery.instance import get_canonical_project_instance
from delivery.ui.backend import build_ui_csp_schedule, build_ui_risk_context, run_ui_risk_overlay

inst, project = get_canonical_project_instance()

# Cold BN context (2,000 episodes), then warm λ changes.
build_ui_risk_context(2000)
for lam in (1.43, 2.50):
    run_ui_risk_overlay(
        inst,
        project,
        risk_lambda=lam,
        evidence={},
        corridor_bounds=(0, 15, 10, 21),
        n_episodes=2000,
        include_route_change=True,
        route_goals=inst.delivery_stops,
    )

# Cold CSP batch/solve, then warm slot changes.
build_ui_csp_schedule(inst, project, n_parcels=12, seed=20260)
for slot in (2, 6):
    build_ui_csp_schedule(
        inst,
        project,
        n_parcels=12,
        seed=20260,
        disruption={"type": "depot_outage", "target": 0, "slot": slot},
    )
```

No network, hosted LLM, or tracked-artifact write is involved in any timing above.

---

## 3. Measured Drills

### 3.1 `slip_probability`

**UI path:** sidebar **Slip Probability (p)** `0.23 → 0.40` → **Plan Route** (Tab 1).

**CLI command:**

```powershell
.\.venv\Scripts\python.exe -m delivery.cli rerun --algo astar --heuristic own --set slip_probability=0.40 --json
```

**Expected output:** `SUCCESS`, cost `268.0`, length `65`, expanded `740`.

The planner is deterministic with respect to slip: slip changes the execution/simulation stream, not the planned path cost. The UI rebuilds the configured instance and shows the same optimal plan; the value is exercised in the simulator and in live execution, not by falsifying a different plan cost.

| Run | Wall time |
| :--- | ---: |
| 1 | `1.817 s` |
| 2 | `1.779 s` |
| 3 | `1.811 s` |
| **Median** | **`1.811 s`** |
| **Max** | **`1.817 s`** |

**Verdict:** PASS (≤ 300 s). The measured value is ~166× below the threshold.

---

### 3.2 `stop`

**UI path:** sidebar **Delivery Stops** → deselect `S4` (keep `S0–S3`) → **Plan Route**.

**CLI command:**

```powershell
.\.venv\Scripts\python.exe -m delivery.cli rerun --algo astar --heuristic own --set "delivery_stops=5,15;16,1;15,12;9,7" --json
```

**Expected output:** `SUCCESS`, cost `247.0`, length `59`, expanded `362`.

| Run | Wall time |
| :--- | ---: |
| 1 | `1.682 s` |
| 2 | `1.744 s` |
| 3 | `1.689 s` |
| **Median** | **`1.689 s`** |
| **Max** | **`1.744 s`** |

**Verdict:** PASS (≤ 300 s). Removing the fifth stop shortens the route (`268.0 → 247.0`, `65 → 59` actions) and reduces expansion (`740 → 362`), so the live change is visible, not just a timing claim.

---

### 3.3 `twist`

**UI path:** sidebar **Twists** → uncheck `one_way_streets` (leave `fog_partial_observability`) → **Plan Route**.

**CLI command:**

```powershell
.\.venv\Scripts\python.exe -m delivery.cli rerun --algo astar --heuristic own --set twists=fog_partial_observability --json
```

**Expected output:** `SUCCESS`, cost `215.0`, length `53`, expanded `172`.

| Run | Wall time |
| :--- | ---: |
| 1 | `1.486 s` |
| 2 | `1.599 s` |
| 3 | `1.398 s` |
| **Median** | **`1.486 s`** |
| **Max** | **`1.599 s`** |

**Honest negative variant:** adding `fragile_parcel` to the two canonical twists yields `FAILED`, no cost, length `0`, expanded `11`. The route requires a mud/ford path that does not exist under the one-way constraint, so the planner reports failure instead of inventing a plan.

| Run (fragile added) | Wall time |
| :--- | ---: |
| 1 | `1.580 s` |
| 2 | `1.636 s` |
| 3 | `1.564 s` |
| **Median** | **`1.580 s`** |
| **Max** | **`1.636 s`** |

**Verdict:** PASS (≤ 300 s) for both the successful toggle and the honest failure.

---

### 3.4 `risk_lambda`

**UI path:** sidebar **Risk λ** `1.43 → 2.50` → Tab 3 **Risk-Adjusted Route Comparison** → **Compare Routes** with corridor `(0, 15, 10, 21)` and no evidence.

**Backend parity call:**

```python
run_ui_risk_overlay(
    inst,
    project,
    risk_lambda=2.50,
    evidence={},
    corridor_bounds=(0, 15, 10, 21),
    n_episodes=2000,
    include_route_change=True,
    route_goals=inst.delivery_stops,
)
```

| λ | Baseline cost | Risk cost | Route changed | New cells | Removed cells |
| ---: | ---: | ---: | :---: | ---: | ---: |
| `1.43` | `268.00` | `287.82` | YES | `8` | `13` |
| `2.50` | `268.00` | `300.02` | YES | `8` | `14` |

**Warm timings (after `build_ui_risk_context(2000)`):**

| λ | Runs | Median | Max |
| ---: | :--- | ---: | ---: |
| `1.43` | `1.131 s`, `0.439 s`, `0.350 s` | **`0.439 s`** | **`1.131 s`** |
| `2.50` | `0.717 s`, `0.422 s`, `0.453 s` | **`0.453 s`** | **`0.717 s`** |

**Cold context build:** `3.229 s` for the 2,000-episode BN dataset/model after Python and OS caches were warm. The first-ever cold BN run on this machine took `23.410 s` end-to-end while warming the imports and episode generation; even that conservative first-use figure is far below `300 s`. Later λ changes are sub-second.

**Verdict:** PASS (≤ 300 s). The λ change visibly increases the risk cost (`287.82 → 300.02`) and removes one additional baseline cell (`13 → 14`).

---

### 3.5 `disruption_slot`

**UI path:** Tab 2 → **Generate Schedule** (`12` parcels, seed `20260`) → expand **Inject disruption & reschedule** → `depot_outage`, target `0`, slot `6` → **Inject & Reschedule**. Repeat with slot `2` to confirm the slot is actually enforced.

**Backend parity call:**

```python
build_ui_csp_schedule(
    inst,
    project,
    n_parcels=12,
    seed=20260,
    disruption={"type": "depot_outage", "target": 0, "slot": 6},
)
```

| Slot | Status | Forbidden slots | Six constraints | Median | Max |
| ---: | :--- | :--- | :---: | ---: | ---: |
| `6` | `SOLVED` | `[6]` | all PASS | **`0.003 s`** | **`0.003 s`** |
| `2` | `SOLVED` | `[2]` | all PASS | **`0.003 s`** | **`0.003 s`** |

**Cold CSP baseline:** `1.614 s` to generate the certified 12-parcel batch and solve both CSPs; a warm baseline rerun is `0.002 s` because `_BATCH_CACHE` reuses the batch. The first slot drill in a fresh process pays about `1.258 s`; subsequent slot changes are ~`0.003 s`.

**UI default variant:** the screenshot uses `vehicle_breakdown`, target `0`, slot `3`; it returns `SOLVED`, `unavailable_vehicles = [0]`, all six constraints `PASS`, and a warning that vehicle 0 is unavailable for the rest of the day (`0.006 s` median over three runs).

**Verdict:** PASS (≤ 300 s). The slot is visible in `forbidden_slots`, so this is a genuine reschedule rather than a label change.

---

### 3.6 Supporting Check — DLS Honest Cutoff

This is not one of the five required live-change drills, but it is the honesty check used in the manual walkthrough.

```powershell
.\.venv\Scripts\python.exe -m delivery.cli rerun --algo dls --depth-limit 5 --json
```

**Expected output:** `CUTOFF`, no cost, length `0`, expanded `35` — the depth limit is below the optimal solution depth, so the planner reports the cutoff instead of fabricating a plan.

| Run | Wall time |
| :--- | ---: |
| 1 | `2.121 s` |
| 2 | `2.118 s` |
| 3 | `2.203 s` |
| **Median** | **`2.121 s`** |
| **Max** | **`2.203 s`** |

**Verdict:** PASS (≤ 300 s) and honest failure behavior confirmed.

---

## 4. Summary

| Required drill | UI action | Parity output | Median | Max | Cold / first cost | ≤ 300 s |
| :--- | :--- | :--- | ---: | ---: | ---: | :---: |
| `slip_probability` | `0.23 → 0.40`, Plan Route | `SUCCESS`, `268.0`, `65`, `740` | `1.811 s` | `1.817 s` | included | ✅ |
| `stop` | drop `S4`, Plan Route | `SUCCESS`, `247.0`, `59`, `362` | `1.689 s` | `1.744 s` | included | ✅ |
| `twist` | uncheck `one_way_streets`, Plan Route | `SUCCESS`, `215.0`, `53`, `172` | `1.486 s` | `1.599 s` | included | ✅ |
| `risk_lambda` | `1.43 → 2.50`, Compare Routes | risk cost `287.82 → 300.02`, changed YES | `0.439 s` | `1.131 s` | `3.229 s` context | ✅ |
| `disruption_slot` | `depot_outage` slot `6` | `SOLVED`, forbidden `[6]`, all PASS | `0.003 s` | `0.003 s` | `1.614 s` baseline | ✅ |

**Largest measured first-use path:** BN context + first overlay = about **`4.360 s`** with warm OS caches; the conservative first-ever cold BN run was **`23.410 s`**. CSP baseline + first slot change = about **`1.617 s`**. Every required drill is more than two orders of magnitude below the `300 s` target.

---

## 5. Viva Talk Track (30 Seconds per Drill)

1. **Slip:** "I move the slip slider and click Plan Route. The UI rebuilds the same instance used by the CLI and calls `run_ui_plan`; the plan stays optimal because slip is an execution stochasticity, and the measured path is 1.8 seconds."
2. **Stop:** "I remove the fifth stop. The route shortens from 65 to 59 actions and cost 268 to 247, and the same `rerun` backend reproduces it in 1.7 seconds."
3. **Twist:** "I remove the one-way constraint and the cost drops to 215. Adding fragile is an honest failure because no legal mud/ford path exists; the UI must not pretend otherwise."
4. **Risk λ:** "Changing λ scales the BN delay penalty. At 1.43 the risk route costs 287.82; at 2.50 it costs 300.02 and removes one more baseline cell. Warm reruns are sub-second; the cold BN context is about 3.2 seconds."
5. **Disruption slot:** "I inject a depot outage at slot 6. The rescheduler forbids slot 6, keeps all six constraints passing, and re-solves in milliseconds; changing to slot 2 forbids slot 2, proving the control is wired through."

**Common viva trap:** do not claim `python -m delivery.cli rerun` supports λ or disruption-slot flags. It exposes planner/instance overrides only; the project-level drills use the identical UI backend calls, which is the parity claim that matters.

---

## 6. Acceptance

- All five required drills are timed and documented with exact commands/calls.
- All medians and maxima are **≤ 300 s**; the repeatable first-use path is **4.360 s**, and the conservative first-ever cold BN run was **23.410 s**.
- The successful drills show visible output changes (cost, actions, forbidden slot, risk cost), not just a timer.
- The fragile-parcel failure is reported honestly (`FAILED`, expanded `11`), and DLS depth 5 reports `CUTOFF`.
- No tracked artifact is mutated by these timing runs; no live LLM/network call is required.
- Full manual checklist and stamped captures: [`docs/project_ui_manual_test.md`](project_ui_manual_test.md), `report/figures/ui_*.png`.
