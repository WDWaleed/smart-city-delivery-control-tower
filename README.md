# CS-370 AI Semester Project: Smart City Delivery Control Tower

**Group Stamp:** `Muhammad Waleed Ahmed (513303) | Ahmad Raza (522356) | Ali Hamza (514549)`  
**Report Authors:** Muhammad Waleed Ahmed (513303), Ahmad Raza (522356), Ali Hamza (514549), Zain Ul Abdin (534666)  
**Canonical OEL Instance:** `432382d9` (22×22 grid, start `(4, 20)`, 5 delivery stops, `chaser` rival at depth 6, slip `p=0.23`, twists: `fog_partial_observability`, `one_way_streets`)

The Semester Project extends the CS-370 Open Ended Lab delivery agent into a four-task Smart City Control Tower while reusing the OEL `plan(start, goals)` and `cost(a, b)` API unchanged:

- **Task 1 — Rival Agent:** Minimax vs Alpha-Beta pruning study, weighted evaluation tuning, stochastic-slip replanning analysis, and 50 stamped games against the `chaser`.
- **Task 2 — CSP Fleet Scheduling:** From-scratch Backtracking + MRV + Forward Checking and Min-Conflicts over a wave/trip model with six constraints `(a)–(f)`, daily and stress batches.
- **Task 3 — Bayesian Delivery Risk:** Six-node `pgmpy` network with CPTs counted from simulated episodes, exact inference, from-scratch rejection sampling (1k/100k), explaining away, and risk-aware routing.
- **Task 4 — Control Tower & LLM Dispatcher:** Integrated `C0`/`C1`/`C2` daily simulation, disruption rescheduling, and a four-tool ReAct dispatcher with pre-execution argument validation.

---

## 1. Environment Setup & Installation

### Prerequisites
- **Python:** $\ge 3.11$ (this workspace verified on Python `3.13.5`, Windows 11 x86_64; `3.12` is also supported)
- **Package manager:** `uv` (recommended) or standard `python` + `pip`

### Recommended Setup (`uv`)
```bash
uv venv .venv --python 3.13
uv pip install -r requirements.txt -c constraints.txt
```

### Standard `pip` Setup
**Windows (PowerShell):**
```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt -c constraints.txt
```

**Linux / macOS:**
```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt -c constraints.txt
```

> Substitute `3.12` (or any Python $\ge 3.11$) if `3.13` is unavailable; the exact pins in `requirements.txt` + `constraints.txt` are what matter for reproducibility. All runtime and test dependencies (including `pgmpy==1.1.2`) are pinned exactly.

---

## 2. Quickstart (CLI & Tests)

> **Interpreter convention:** all commands below mean the project virtual-environment
> interpreter, not whatever `python` happens to be on `PATH`.
> - Windows: `.\.venv\Scripts\python.exe`
> - Linux / macOS: `./.venv/bin/python`
>
> If `python -m pytest` reports `No module named pytest`, the venv was not used.

Run the fast unit/integration test suite (slow clean-clone test deselected):
```bash
# Windows
.\.venv\Scripts\python.exe -m pytest -q
# Linux / macOS
./.venv/bin/python -m pytest -q
```

Run the full suite including clean-clone reproducibility (`@pytest.mark.slow`):
```bash
# Windows
.\.venv\Scripts\python.exe -m pytest -m slow -q
# Linux / macOS
./.venv/bin/python -m pytest -m slow -q
```

Inspect the canonical instance, certify feasibility, or run a live-parameter override:
```bash
# Windows
.\.venv\Scripts\python.exe -m delivery.cli instance
.\.venv\Scripts\python.exe -m delivery.cli certify
.\.venv\Scripts\python.exe -m delivery.cli plan --algo astar --heuristic own
.\.venv\Scripts\python.exe -m delivery.cli rerun --algo astar --heuristic own --set slip_probability=0.0
```

---

## 3. One-Command Reproduction Pipeline

`run_all.py` executes the nine dependency-ordered Semester Project stages (`task1_pruning`, `task1_slip`, `task1_games`, `task2_csp`, `task3_risk`, `task4_dispatcher`, `task4_integration`, `failure`, `numbers`) and writes `results/MANIFEST.json` in full mode (or `results/quick/MANIFEST.json` under `--quick`). The earlier OEL stages remain available with `--only` or `--all` (`partA_benchmark`, `partA_reflex`, `partB_heuristics`, `partB_inadmissible`, `partB_ids_memory`, `partB_six_algorithms`, `partD`, `ablation`).

```bash
# Quick validation mode (~2-4 min, compact budgets, isolated under results/quick/)
.\.venv\Scripts\python.exe run_all.py --quick

# Full official reproduction mode (official sample sizes; writes results/tables/,
# results/figures/, results/numbers.json, report/generated_numbers.tex)
.\.venv\Scripts\python.exe run_all.py
```

> On Linux/macOS use `./.venv/bin/python run_all.py` instead.

Useful flags: `--only STAGE1,STAGE2`, `--all` (add supplementary OEL stages), `--fresh` (ignore cached results), `--llm-mode {replay,live}` (default `replay` for offline determinism), `--workers N` (serial default `1`).

### Quick vs. Full Outputs (D19)
- **Quick mode (`--quick`)** outputs are strictly isolated under `results/quick/` (`results/quick/tables/`, `results/quick/figures/`, `results/quick/numbers.json`, `results/quick/MANIFEST.json`) and **never** overwrite official full-mode results or `report/generated_numbers.tex`.
- **Full mode** outputs live in `results/tables/`, `results/figures/`, `results/numbers.json`, and `report/generated_numbers.tex`, and are the sole source for the final IEEE report. Official full mode uses the large sample budgets required by the report (≥200 pruning positions, 15 slip scenarios, 50 games, 10+10 CSP batches, 6,000 BN episodes, 20 integrated days), so it takes considerably longer than quick mode.
- `results/MANIFEST.json` is generated provenance (commit, timestamps, durations) and is **git-ignored**; a full run recreates it. Tracked release artifacts (`numbers.json`, `generated_numbers.tex`, tables, figures) are intentionally committed.

---

## 4. Control Tower UI (5 Tabs)

Launch the stamped Streamlit application:
```bash
# Windows
.\.venv\Scripts\python.exe -m streamlit run delivery/ui/app.py
# Linux / macOS
./.venv/bin/python -m streamlit run delivery/ui/app.py
```

- **Tab 1 — City Map & Routing:** Run `astar`, `ucs`, `greedy`, `bfs`, `dls`, or `ids` with `own`/`b2`/`b1`/`zero` heuristics, toggle twists, modify start/slip/depth, animate `Step`/`Play`/`Reset`, and compare baseline vs risk-aware routes.
- **Tab 2 — Fleet Schedule (CSP):** Generate the certified daily or stress batch, solve it with Backtracking + MRV + FC and Min-Conflicts, inspect the six-constraint `PASS` report, and inject a disruption to trigger rescheduling.
- **Tab 3 — Delivery Risk (BN):** Inspect the stamped six-node DAG, exact `pgmpy` posteriors, rejection-sampling estimates, explaining-away queries, and the risk-aware corridor overlay.
- **Tab 4 — Rival Arena:** Play full stochastic games against the `chaser` rival with default or tuned evaluation weights (`config/tuned_weights.json`), displaying W/D/L and replans.
- **Tab 5 — LLM Dispatcher:** Dispatch natural-language requests in `mock`, `replay`, or `live` mode with pre-execution argument validation and Sense–Reason–Act trace inspection.

Stamped screenshots live in `report/figures/ui_*.png`; the verification checklist is [`docs/project_ui_manual_test.md`](docs/project_ui_manual_test.md), and measured live-change drill timings are in [`docs/project_viva_live_changes.md`](docs/project_viva_live_changes.md).

---

## 5. Project Instance Regeneration (`--project`)

Regenerate the canonical OEL instance and its Semester Project extension directly from the unmodified instructor script `oel_instance.py` using the group's real CMS IDs:
```bash
# Windows
.\.venv\Scripts\python.exe oel_instance.py 513303 522356 514549
.\.venv\Scripts\python.exe oel_instance.py --project 513303 522356 514549
.\.venv\Scripts\python.exe -m delivery.cli instance --cms 513303 522356 514549 --save

# Linux / macOS
./.venv/bin/python oel_instance.py 513303 522356 514549
./.venv/bin/python oel_instance.py --project 513303 522356 514549
./.venv/bin/python -m delivery.cli instance --cms 513303 522356 514549 --save
```

`--project` prints the unchanged OEL instance plus the `project_extension` block. The saved canonical project (`instances/432382d9/project.json`) uses fleet size 4, vehicle capacity 4, 60 parcels/day (134 stress), 8 horizon slots, 2 charging bays, `risk_lambda=1.43`, and the extra BN causes `public_event` and `driver_fatigue`. The OEL city itself is unchanged: the same three OEL CMS IDs produce instance `432382d9`.

**Brief vs. Script Discrepancy (D14):** The 4-page assignment brief states 4–6 delivery stops, whereas the unmodified `oel_instance.py` generates 3–6 stops (`1 + rng.integers(3, 7)` picks minus start). Our implementation supports the full 3–6 range without altering `oel_instance.py`; our generated canonical instance (`432382d9`) contains **5** delivery stops.

---

## 6. Task-to-Code Map

| Task | Core modules | Official outputs |
| --- | --- | --- |
| 1 — Rival Agent | `delivery/game/`, `delivery/agents/hybrid.py`, `delivery/experiments/stages/stage_pruning.py`, `stage_slip.py`, `stage_games.py` | `results/tables/partC_pruning*.csv`, `partC_slip*.csv`, `partC_games*.csv` + figures |
| 2 — CSP Scheduling | `delivery/csp/`, `delivery/experiments/stages/stage_task2_csp.py` | `results/tables/task2_csp*.csv` + `task2_csp_scaling.png` |
| 3 — Bayesian Risk | `delivery/risk/`, `delivery/experiments/stages/stage_task3_risk.py` | `results/tables/task3_*.csv` + BN/route/sampling figures |
| 4 — Control Tower & LLM | `delivery/control_tower/`, `delivery/llm/`, `delivery/experiments/stages/stage_task4_*.py` | `results/tables/task4_*.csv` + comparison/validation figures |
| Aggregation | `delivery/experiments/failure_analysis.py`, `numbers.py`, `run_all.py` | `failure_analysis.*`, `results/numbers.json`, `report/generated_numbers.tex` |

---

## 7. Repository Structure

- `oel_instance.py`: Unmodified instructor instance generator (SHA-256 pinned); supports `--project` for the Semester Project extension.
- `run_all.py`: Dependency-aware single-command reproduction pipeline.
- `delivery/`: Core package (`api.py`, `world/`, `twists/`, `search/`, `heuristics/`, `sim/`, `game/`, `agents/`, `csp/`, `risk/`, `control_tower/`, `llm/`, `experiments/`, `ui/`, `cli.py`, `stamp.py`).
- `config/`: Stamp members (`members.json`, 3 OEL IDs), report roster (`group_members.json`, 4 members), tuned rival weights (`tuned_weights.json`), and LLM request suite.
- `instances/`: Saved canonical instance JSON, grid, twists, and project extension.
- `tests/`: Unit, integration, contract, UI, stamp-coverage, and clean-clone reproducibility tests.
- `docs/`: Technical specs and decisions (`transition_model.md`, `decisions.md`, `project_decisions.md`, `project_source_audit.md`, `source_audit.md`, `csp_feasibility_analysis.md`, `project_ui_manual_test.md`, `project_viva_live_changes.md`, `project_code_walkthrough.md`, `project_viva_qa.md`, `lab15_demo_script.md`, `failure_analysis.md`).
- `results/`: Stamped official tables, figures, and `numbers.json`; `MANIFEST.json` is generated provenance (git-ignored).
- `report/`: IEEE report source (`main.tex`), `stamp.tex` (`\stampline` + `\reportauthors`), `generated_numbers.tex`, and the Word build (`main.docx`).

---

## 8. Known Limitations, Ethics & AI-Assistance Disclosure

- **Known Limitations:** Task 1 game search assumes deterministic transitions during lookahead, so stochastic slip (`p=0.23`) is handled by simulator-triggered A* replanning, and the reduced adversarial game uses a local Chebyshev window (`r=4`), approximating boundary exits. Task 2 uses a certified wave/trip abstraction because a literal one-parcel-per-slot model is infeasible for 60 parcels in 8 slots. Task 3 aggregates corridor delay risk into a discrete Bayesian network rather than a continuous traffic model. Live LLM calls remain subject to provider rate limits and nondeterminism (mitigated via the `replay` cache, schema-constrained tools, and argument validation).
- **Ethics & Safeguards:** See `docs/failure_analysis.md` and the IEEE report ethics section for analysis of neighbourhood delay bias in risk-aware routing and confident wrong LLM answers, plus implemented safeguards (argument validation, deterministic tool execution and replay, resource caps, and stamped audit traces).
- **AI-Assistance Disclosure:** AI coding assistance was used during development for implementation scaffolding, test generation, and documentation; all group members have reviewed the codebase and can explain every module and line during the viva.
