# CS-370 AI Open Ended Lab: Autonomous Delivery Agent

**Group Stamp:** `Muhammad Waleed Ahmed (513303) | Ahmad Raza (522356) | Ali Hamza (514549)`  
**Report Authors:** Muhammad Waleed Ahmed (513303), Ahmad Raza (522356), Ali Hamza (514549), Zain Ul Abdin (534666)  
**Canonical Instance:** `432382d9` (22×22 grid, 5 delivery stops, `chaser` rival at depth 6, slip `p=0.23`, twists: `fog_partial_observability`, `one_way_streets`, approved 3rd twist: `fragile_parcel`)

Autonomous delivery agent operating in a 2D grid city under terrain costs, stochastic slip dynamics, dynamic city twists, adversarial rival pursuit (`chaser`), and an LLM-based natural-language dispatcher.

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

> Substitute `3.12` (or any Python $\ge 3.11$) if `3.13` is unavailable; the pinned dependencies in `requirements.txt` + `constraints.txt` are what matter for reproducibility.

---

## 2. Quickstart (CLI & Tests)

> **Interpreter convention:** all commands below mean the project virtual-environment
> interpreter, not whatever `python` happens to be on `PATH`.
> - Windows: `.\.venv\Scripts\python.exe`
> - Linux / macOS: `./.venv/bin/python`
>
> If `python -m pytest` reports `No module named pytest`, the venv was not used.

Run the fast unit/integration test suite:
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
# Quick validation mode (compact samples, isolated under results/quick/)
.\.venv\Scripts\python.exe run_all.py --quick

# Full official reproduction mode (writes results/tables/, results/figures/, results/numbers.json, report/generated_numbers.tex)
.\.venv\Scripts\python.exe run_all.py
```

> On Linux/macOS use `./.venv/bin/python run_all.py` instead.

Useful flags: `--only STAGE1,STAGE2`, `--all` (add supplementary OEL stages), `--fresh` (ignore cached results), `--llm-mode {replay,live}` (default `replay` for offline determinism), `--workers N` (serial default `1`).

### Quick vs. Full Outputs (D19)
- **Quick mode (`--quick`)** outputs are strictly isolated under `results/quick/` (`results/quick/tables/`, `results/quick/figures/`, `results/quick/numbers.json`, `results/quick/MANIFEST.json`) and **never** overwrite official full-mode results or `report/generated_numbers.tex`.
- **Full mode** outputs live in `results/tables/`, `results/figures/`, `results/numbers.json`, and `report/generated_numbers.tex`, and are the sole source for the final IEEE report.
- `results/MANIFEST.json` is generated provenance (commit, timestamps, durations) and is **git-ignored**; a full run recreates it. Tracked release artifacts (`numbers.json`, `generated_numbers.tex`, tables, figures) are intentionally committed.

---

## 4. Interactive UI (Streamlit)

Launch the stamped 3-tab Streamlit application:
```bash
# Windows
.\.venv\Scripts\python.exe -m streamlit run delivery/ui/app.py
# Linux / macOS
./.venv/bin/python -m streamlit run delivery/ui/app.py
```

- **Tab 1 — Planning & Execution:** Run `astar`, `ucs`, `greedy`, `bfs`, `dls`, or `ids` with `own`/`b2`/`b1`/`zero` heuristics, toggle twists, modify start/slip/depth, and animate `Step`/`Play`/`Reset`.
- **Tab 2 — Rival Game:** Play full stochastic games against the `chaser` rival with default or tuned evaluation weights (`config/tuned_weights.json`), displaying W/D/L and replans.
- **Tab 3 — LLM Dispatcher:** Dispatch natural-language requests in `mock`, `replay`, or `live` mode with pre-execution argument validation and Sense–Reason–Act trace inspection.

See [`docs/viva_live_changes.md`](docs/viva_live_changes.md) for measured live-change drill timings (all ~2.5 s end-to-end).

---

## 5. Canonical Instance Regeneration & Source Discrepancy (D14)

Regenerate the canonical instance directly from the unmodified instructor script `oel_instance.py` using the group's real CMS IDs:
```bash
# Windows
.\.venv\Scripts\python.exe oel_instance.py 513303 522356 514549
.\.venv\Scripts\python.exe -m delivery.cli instance --cms 513303 522356 514549 --save

# Linux / macOS
./.venv/bin/python oel_instance.py 513303 522356 514549
./.venv/bin/python -m delivery.cli instance --cms 513303 522356 514549 --save
```

**Brief vs. Script Discrepancy (D14):** The 4-page assignment brief states 4–6 delivery stops, whereas the unmodified `oel_instance.py` generates 3–6 stops (`1 + rng.integers(3, 7)` picks minus start). Our implementation supports the full 3–6 range without altering `oel_instance.py`; our generated canonical instance (`432382d9`) contains **5** delivery stops.

---

## 6. Repository Structure

- `oel_instance.py`: Unmodified instructor instance generator (SHA-256 pinned).
- `run_all.py`: Dependency-aware single-command reproduction pipeline.
- `delivery/`: Core package (`world/`, `twists/`, `search/`, `heuristics/`, `sim/`, `game/`, `agents/`, `llm/`, `experiments/`, `ui/`, `cli.py`, `stamp.py`).
- `config/`: Stamp members (`members.json`, 3 OEL IDs), report roster (`group_members.json`, 4 members), tuned rival weights (`tuned_weights.json`), and LLM request suite.
- `instances/`: Saved canonical instance JSON.
- `tests/`: Unit, integration, contract, UI, and clean-clone reproducibility tests.
- `docs/`: Technical specs and decisions (`transition_model.md`, `decisions.md`, `project_decisions.md`, `project_source_audit.md`, `source_audit.md`, `csp_feasibility_analysis.md`, `viva_live_changes.md`, `failure_analysis.md`).
- `results/`: Stamped official tables, figures, and `numbers.json`; `MANIFEST.json` is generated provenance (git-ignored).
- `report/`: IEEE report source (`main.tex`), `stamp.tex` (`\stampline` + `\reportauthors`), `generated_numbers.tex`, and the Word build (`main.docx`).

---

## 7. Known Limitations, Ethics & AI-Assistance Disclosure

- **Known Limitations:** Part B planners and Part C Minimax/Alpha-Beta assume deterministic transitions and do not model stochastic slip ($p=0.23$) during lookahead (handled via simulator slip-triggered replanning). The reduced game operates on a local Chebyshev window ($r=4$), so boundary exits are approximated. Live LLM calls remain subject to provider rate limits and nondeterminism (mitigated via `replay` cache and argument validation).
- **Ethics & Safeguards:** See `docs/failure_analysis.md` and the IEEE report ethics section for analysis of wrong-parcel/hallucinated-argument risks and implemented safeguards (argument validation, deterministic A\* fallback, resource caps, and stamped audit traces).
- **AI-Assistance Disclosure:** AI coding assistance was used during development for implementation scaffolding, test generation, and documentation; all group members have reviewed the codebase and can explain every module and line during the viva.
