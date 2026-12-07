# semester_project_implementation.md — CS-370 Semester Project: Smart City Delivery Control Tower

> **Audience:** an AI coding agent prompted with `Execute P2`, `Execute P2.1`, or `Continue` (the next unticked sub-milestone in §9) inside a **copied** workspace seeded from the completed CS-370 OEL repository.
>
> **Owner:** one group (4 students). Work occurs on `main`; short-lived feature branches are permitted for risky experiments.
>
> **Source documents:** `CS-370 AI — Semester Project Smart City Delivery Control Tower.pdf` (4 pages) and the updated instructor script `oel_instance.py` (supporting `--project`); both are expected in the project root before execution. P0.0 locates and audits both. The PDF defines academic requirements; `oel_instance.py --project` defines the actual generated-instance behaviour. Where they conflict, preserve both facts, implement the script's actual output, and document the discrepancy without fabricating compliance.
>
> **Core reuse principle:** This workspace starts as a **copy** of the completed OEL repository so the original OEL submission stays untouched. The existing OEL package (`delivery/`) is reused as the core library and extended with clean `plan(start, goals)` and `cost(a, b)` interfaces called by all new Semester Project modules (CSP Fleet Scheduling, Bayesian Network Delivery Risk, Daily Integrated Simulation, 4-tool LLM Dispatcher, and Control Tower UI).
>
> **Language / stack:** Python 3.11+, NumPy, SciPy (statistics only), pandas, matplotlib, Streamlit, pytest, PyYAML, python-dotenv, **`pgmpy`** (Bayesian network structure & exact inference only), and an LLM provider (`OpenAICompatibleClient` / `ReplayClient`).

---

## 0. Agent operating protocol (read this every session)

1. **Trigger phrases.**
   - `Execute P<n>` authorises every sub-milestone of that milestone, in order. Stop at each `🛑 ASK USER` checkpoint and wait for the required response before crossing it. A pending soft dependency may be worked around only where the milestone explicitly permits it.
   - `Execute P<n>.<m>` authorises exactly that sub-milestone and its acceptance checks. Do not start the next sub-milestone.
   - `Continue` authorises exactly the first unticked sub-milestone in §9 whose hard dependencies are complete. Do not continue to a second sub-milestone in the same turn.
   - If a requested item has an unresolved hard dependency, stop and explain the dependency. Do not silently skip it.
2. **Before starting:** inspect `git status`, `git log --oneline -5`, the target milestone, and its dependencies. The worktree must be clean. Run `pytest -q` and require it to pass. **Bootstrap exception:** at `P0.0`/`P0.1` (when re-initialising the copied OEL folder or updating `oel_instance.py` + `members.json`), `test_oel_instance_hash_pinned` or `test_instance` may fail until `P0.3` pins the new `oel_instance.py` hash and project instance. After `P0.3`, the clean `pytest -q` gate applies strictly.
3. **Context loading and token efficiency:**
   - Read §0 (this operating protocol) at the beginning of every session.
   - Read the complete target sub-milestone, including its tasks, dependencies, acceptance criteria and commit instructions.
   - Read only the relevant portions of the fixed decisions (§3), engineering conventions (§6), architecture (§7), and other sections needed for the current task.
   - During `P0.0`, read the complete Semester Project PDF and updated `oel_instance.py`. Create `docs/project_source_audit.md` summarising authoritative requirements, `--project` generator behaviour, and constraints. Refer to this audit instead of repeatedly rereading the PDF.
   - Treat `docs/decisions.md`, `docs/project_decisions.md`, `docs/project_source_audit.md`, and `docs/source_audit.md` as working references once verified.
   - Use targeted searches (`rg`, `Select-String`, `grep`) and bounded `read_file` line ranges.
4. **Do only what was requested.** `Execute P<n>` is the only trigger that authorises multiple sub-milestones. Do not infer permission to proceed from a successful commit.
5. **Tests ship with code.** Write tests in the same sub-milestone as the feature. Do not commit with failing tests. Do not weaken or delete a test merely to make an implementation pass; fix the implementation or document a justified design change.
6. **Commits.** Make a commit at every `COMMIT:` marker using the exact message given. Tick the sub-milestone in §9 in the same commit. At the end of every high-level milestone (`P0`–`P6`), update `CHANGELOG.md` in its own dedicated commit (`docs(changelog): update CHANGELOG for P<n>`).
7. **🛑 ASK USER.** Stop and ask the user (use `ask_question` if available, otherwise plain text). Never invent user-supplied data, CMS IDs, API keys, or manual-test results. Do not mark an approval checkpoint complete until the user has supplied the required confirmation.
8. **Acceptance.** Run every command in the acceptance list. In the final reply, give a 2–3 sentence summary of what was built, what the user must test manually (if anything), and the next authorised milestone.
9. **Deviations.** Record changes to algorithmic assumptions, state representation, CSP constraints, BN structure, experimental methodology, or external interfaces in `docs/project_decisions.md` (date, decision, reason, affected tests/milestones). Tell the user about every material deviation.
10. **Hard rules (never break):**
    - Never edit `oel_instance.py`. A test pins its SHA-256.
    - Never use prohibited library implementations of core algorithms: `networkx` shortest-path/search functions, `simpleai`, AIMA code, `python-constraint`, `OR-Tools`, `gym` solvers, ready-made minimax packages, or `scipy.sparse.csgraph`. Own Dijkstra (`delivery/world/distance.py`) and `pgmpy` (for BN construction & exact inference **only**) are allowed. Backtracking, MRV, forward checking, min-conflicts, and rejection sampling MUST be written from scratch. `tests/test_no_forbidden_imports.py` enforces this.
    - Every plot, table, console log, dashboard screen, and report figure carries the group stamp (`stamp(MEMBERS)`). An unstamped output is a bug.
    - Never commit secrets. `.env` is git-ignored; `.env.example` is committed. Never print or log an API key.
    - Never hard-code instance-specific values (`fleet_size`, `vehicle_capacity`, `special_parcel_classes`, `parcels_per_day`, `bn_extra_causes`, `risk_lambda`, `disruptions`, etc.). Always derive them from `oel_instance.py --project` and `config/`.
    - Do not assume a Unix shell. Use `pathlib`, portable Python subprocess calls, and Windows PowerShell-compatible commands.
    - Do not fabricate experimental results, favourable seeds, or manual checks. Report negative, inconclusive, and resource-limited outcomes honestly.
11. **Dependency semantics.** Hard dependencies must be complete before work starts; soft dependencies permit work to proceed while blocking final acceptance until resolved.
12. **Understanding checkpoints.** At the end of each major algorithmic milestone (CSP, Bayesian Network/Sampling, Integrated Control Tower), summarise invariants, design choices, why tests are meaningful, and known limitations for the Lab 15 viva.

### 0.1 Command convention (Windows-first)

All `python ...` commands below mean the **project virtual-environment interpreter**, not whatever `python` happens to be on `PATH`:

- Windows: `.\.venv\Scripts\python.exe ...`
- POSIX: `./.venv/bin/python ...`
- Tests: `<PY> -m pytest ...`
- Streamlit: `<PY> -m streamlit run delivery/ui/app.py`
- Optional wrapper: `uv run python ...` (the explicit venv path is preferred for acceptance checks)

The repository's `.venv` is authoritative. If `python -m pytest` reports `No module named pytest`, the venv was not used.

---

## 1. Things the agent must ask the user (index)

| ID  | Ask | When | Why |
| --- | --- | --- | --- |
| PA0 | Confirm whether the copied folder should have a fresh Git repo (`git init`) and confirm Lab 15 demo deadline | P0.1 | Prevents pushing OEL history to the Semester Project remote |
| PA1 | Confirm the 4-member group roster (for the report author block) and that only the 3 original OEL CMS IDs are used for `STAMP` and `oel_instance.py --project` | P0.2 | The group has 4 members, but the stamp requirement uses the 3 existing OEL IDs; adding a 4th ID would change the SHA-256 seed and regenerate the city |
| PA2 | Confirm updated `oel_instance.py` (with `--project` flag) is in workspace root | P0.0 | Required to generate project settings deterministically |
| PA3 | Confirm the 3-member OEL stamp renders cleanly across console/figures/UI and the report author block lists all 4 members | P0.2 | Output stamp must match the OEL baseline; the report must credit all 4 authors |
| PA4 | Confirm LLM backend/quota consent for Task 4 live evaluation (10 dispatcher requests) | **Start ≥ 3 days before P4.2** (quota/backend setup is user-side) | Needed for live dispatcher runs; offline `replay` cache used by `run_all.py` |
| PA5 | Confirm Control Tower UI manual walkthrough, screenshots (`report/figures/ui_*.png`), and full `<PY> run_all.py` duration/output | **Start ≥ 2 days before P5.2/P6.2** (manual walkthrough + full run) | Manual screen verification required before final report/demo |
| PA6 | Confirm whether report compiles via LaTeX (Overleaf) + Word (`build_word.py`) within 8–10 pages (references included) and review final report | **Start ≥ 4 days before P6.3** (compile + page-count + review loop) | Final submission quality gate; do not leave it to the deadline day |

---

## 2. Requirement traceability (Semester Project PDF → milestone)

| Project PDF Requirement | Milestone |
| --- | --- |
| Reuse OEL core; expose `plan(start, goals)` and `cost(a, b)` | P1.1 |
| Instance via `python oel_instance.py --project <CMS IDs>` (OEL city + fleet, capacity, classes, parcels/day, slots, charging bays, 2 extra causes, $\lambda$, 3 disruptions) | P0.0, P0.3 |
| Stamp with full name & CMS ID of every group member on every table, plot, console output, dashboard screen, and figure | P0.2, P6.1 |
| Task 1: Reduced game window, Minimax + Alpha-Beta, node counts at each depth, own $\ge 4$-feature eval + tuning, slip + replanning, $\ge 30$ games W/D/L with 95% CIs | P1.2 (already built in OEL Part C; re-verified against project instance) |
| Task 2: CSP model `(vehicle, time_slot)` per parcel; constraint table with all 6 rules `(a)-(f)` using OEL `cost(a, b)` and 1 twist rule | P2.1 |
| Task 2: From-scratch Backtracking + MRV + Forward Checking (daily instance) & Min-Conflicts (stress-test instance); table of assignments tried & runtime + discussion | P2.2, P2.3, P2.4 |
| Task 3: $\ge 6$-node Bayesian Network (`weather`, `rush_hour`, `congestion`, 2 extra causes, `delay`), draw graph, estimate CPTs by counting from $\ge 2,000$ simulator runs | P3.1, P3.2 |
| Task 3: $\ge 3$ exact inference queries in `pgmpy` (1 showing explaining away); from-scratch Rejection Sampling compared vs exact at $1,000$ and $100,000$ samples | P3.2, P3.3 |
| Task 3: Risk-aware planning cost $c \cdot (1 + \lambda \cdot P(\text{delay}))$ and example route that changes due to risk | P3.4 |
| Task 4: Daily simulation loop (CSP schedule $\to$ risk-aware routing $\to$ slip/rival execution $\to$ reschedule on 3 disruptions) | P4.1 |
| Task 4: LLM dispatcher with 4 tools (`plan_route`, `simulate`, `reschedule`, `query_risk`), argument validation, 10 plain-language requests, failure log | P4.2 |
| Task 4: Compare `C0` (OEL planner only), `C1` (C0 + CSP), `C2` (C1 + risk-aware costs) over $\ge 10$ simulated days (on-time rate, total cost, rival interceptions, mean $\pm$ 95% CI) | P4.3 |
| Dashboard showing map, routes, schedule, risk values, rival, and dispatcher | P5.1, P5.2 |
| Repo with README, requirements, single command (`python run_all.py`) reproducing all results | P6.1, P6.2 |
| 8–10 page IEEE report (formal models, results, limitations, half-page ethics on neighbourhood delay bias & confident wrong LLM answers + safeguards) | P6.3 |
| Lab 15 Demo (5–7 min normal/disruption/dispatcher + 3–5 min walkthrough + 3–5 min viva + live 1-parameter change) | P5.2, P6.4 |

---

## 3. Fixed decisions (inherited from OEL D1–D20 + Project decisions PD1–PD11)

All OEL decisions **D1–D20** in `docs/decisions.md` remain active for the OEL core (`GridWorld`, `TwistStack`, `DeliveryProblem`, `DeliveryEnv`, `WindowGame`, `CombinedMSTHeuristic`, slip semantics, `T_max`, `C*`, quick/full isolation). New project-specific fixed decisions:

| ID | Decision |
| --- | --- |
| **PD1** | **OEL Wrapper API:** `delivery/api.py` exposes `plan(start, goals, instance=None, cost_map=None, twists=None, constraints=None)` returning a `PlanResult` (route, cost, actions, search metrics) and `cost(a, b, instance=None, cost_map=None, twists=None)` returning the deterministic directed travel cost between cells `a` and `b` (`float('inf')` if unreachable). Both delegate directly to `GridWorld`, `TwistStack`, `distance_field` / `astar_search` without duplicating search logic. |
| **PD2** | **Stamp vs. Group Roster Separation:** `config/members.json` contains exactly the 3 original OEL members (`513303`, `522356`, `514549`) and is the sole source of `STAMP`; every output is stamped with those 3 IDs. `config/group_members.json` records all 4 group members (including Zain Ul Abdin, `534666`) and feeds only the IEEE report author block via `\reportauthors`. `config/run.yaml` freezes `instance_cms_ids` to the same 3 OEL IDs to preserve OEL city `432382d9`. |
| **PD3** | **CSP Solver Purity:** `delivery/csp/` implements Backtracking + MRV + Forward Checking and Min-Conflicts **100% from scratch** using standard Python data structures and explicit `np.random.Generator` streams. Never import `python-constraint`, `ortools`, `scipy.optimize`, or `networkx`. |
| **PD4** | **CSP Horizon & Wave/Trip Semantics (Option A):** Slots `0 .. horizon_slots - 1` are delivery waves. A parcel is assigned to a trip `(vehicle, slot, trip_index)`; each trip carries at most `vehicle_capacity` parcels. A trip's ordered route must satisfy a cumulative travel budget (`sum cost` ≤ `slot_travel_budget`), and inter-wave travel must fit the boundary budget. `time_window_width_slots` bounds the wave. `ceil(cost / speed_cost_per_slot)` is retained as a diagnostic, not as a one-slot-per-edge rule. Full rationale in `docs/csp_feasibility_analysis.md`. |
| **PD5** | **CSP Twist Constraint (f):** Constraint (f) derives directly from our active OEL twists (`one_way_streets` and `fragile_parcel`): all travel-budget checks in (d) must use **directed** `cost(a, b)` respecting `one_way_streets` (not symmetric distance), and `fragile` class parcels cannot be routed through `mud`/`ford`-only segments (`fragile_parcel` transition rule) or must be flagged infeasible if no road/grass path exists. |
| **PD6** | **Bayesian Network Library Boundary:** `pgmpy` (`DiscreteBayesianNetwork` / `BayesianNetwork`, `TabularCPD`, `VariableElimination`) is permitted **only** for representing the BN graph, storing CPTs, and computing exact inference ground truth. CPT parameter estimation is done by explicit counting over $\ge 2,000$ simulator runs, and Rejection Sampling (`delivery/risk/sampling.py`) is written **100% from scratch**. |
| **PD7** | **Risk-Aware Edge Cost Formula:** Road cells (and optionally all traversable cells if documented; PDF specifies *"multiply the cost c of a road by $(1 + \lambda \cdot P(\text{delay}))$"*) are scaled using `risk_lambda` and current `P(delay | evidence)`: $c_{\text{risk}} = c \cdot (1 + \lambda \cdot P(\text{delay} \mid \text{evidence}))$. Since $\lambda > 0$ and $P(\text{delay}) \in [0, 1]$, all edge costs remain finite and strictly positive (preserving D3/D15 and A* admissibility when heuristics use $c_{\min,\text{risk}}$ or unscaled lower bounds). |
| **PD8** | **Integrated Daily Simulation (`C0`/`C1`/`C2`):** All three configurations are evaluated on **paired** daily seeds (`N >= 10`, default `20` in full mode, `3` in `--quick` mode) with the same parcels, slip RNG streams, and 3 disruption triggers (`road_closure`, `vehicle_breakdown`, `rush_parcel`, `depot_outage`, `rival_swarm` as generated in `project_extension["disruptions"]`). Paired differences and 95% CIs (t-based / Wilson) are reported. |
| **PD9** | **LLM 4-Tool Dispatcher & Offline Replay:** The dispatcher exposes `plan_route`, `simulate`, `reschedule`, and `query_risk`, with `ArgumentValidator` validating every tool call before execution. `data/project_requests.yaml` defines 10 Control Tower requests. Live evaluations use `OpenAICompatibleClient` with consent; `run_all.py` defaults to `--llm-mode replay` using a committed `results/llm_project_cache.jsonl` (with empty-cache guard so missing replay cache never silently overwrites live results with 0%). |
| **PD10** | **Quick vs. Full Isolation (D19):** `--quick` writes exclusively to `results/quick/` and never overwrites official `results/tables/`, `results/figures/`, `results/numbers.json`, `results/MANIFEST.json`, or `report/generated_numbers.tex`. |
| **PD11** | **CSP Feasibility Contract:** The daily generator must certify feasibility (all six constraints, class balance, and travel budgets) before the solver runs. Bounded deterministic resampling is allowed, but the parcel count must never be silently reduced. `charging_bays` limits simultaneous charging events, not vehicle departures. If the stress instance remains over-constrained, report `solved_rate` and final conflicts honestly rather than claiming a solved schedule. Details: `docs/csp_feasibility_analysis.md`. |

---

## 4. Repository layout (extending copied OEL layout)

```text
smart-city-control-tower/          # copied from OEL/, fresh git repo recommended (PA0)
├─ oel_instance.py                 # updated instructor script with --project (UNMODIFIED, SHA-256 pinned)
├─ implementation.md               # historical OEL plan (preserved for reference)
├─ semester_project_implementation.md
├─ CHANGELOG.md                    # Keep a Changelog; updated in its own commit after every P0-P6
├─ README.md  requirements.txt  constraints.txt  pyproject.toml  .env.example  .gitignore  .gitattributes
├─ run_all.py                      # single reproduction command for ALL Project tasks (1-4 + numbers)
├─ config/    members.json  group_members.json  run.yaml  tuned_weights.json  third_twist.yaml
├─ instances/<instance_id>/        instance.json  grid.npy  twists.json  project.json  meta.json
├─ data/      requests.yaml        project_requests.yaml  # 10 Control Tower dispatcher requests
├─ delivery/
│  ├─ api.py                       # NEW: clean OEL wrapper plan(start, goals) & cost(a, b)
│  ├─ stamp.py  instance.py  overrides.py  cli.py  certificate.py
│  ├─ world/        grid.py  reference_loops.py  distance.py
│  ├─ twists/       base.py  protocols.py  registry.py  fog.py  one_way.py  fragile.py  stubs.py
│  ├─ sim/          env.py  runner.py
│  ├─ agents/       base.py  reflex.py  hybrid.py
│  ├─ search/       problem.py  core.py  estimate.py  bfs.py  ucs.py  dls.py  ids.py  greedy.py  astar.py  compact.py
│  ├─ heuristics/   base.py  baselines.py  own.py  variants.py
│  ├─ game/         window.py  minimax.py  alphabeta.py  ordering.py  evaluation.py  rivals.py  tuning.py  stats.py
│  ├─ csp/          __init__.py  model.py  backtracking.py  min_conflicts.py  generator.py
│  ├─ risk/         __init__.py  simulator.py  bn.py  sampling.py  cost_overlay.py
│  ├─ control_tower/__init__.py  disruptions.py  sim_loop.py  evaluator.py
│  ├─ llm/          client.py  tools.py  react.py  validation.py  requests.py  checker.py
│  ├─ experiments/  scenarios.py  stats.py  cache.py  parallel.py  failure_analysis.py  numbers.py  stages/
│  ├─ viz/          render.py
│  └─ ui/           app.py  backend.py
├─ tests/
├─ results/   figures/  tables/  raw/  logs/  traces/  numbers.json  MANIFEST.json
├─ docs/      project_source_audit.md  project_decisions.md  csp_constraints.md  bn_design.md
│             project_sra_mapping.md  project_failure_analysis.md  project_ui_manual_test.md
│             project_viva_live_changes.md  project_code_walkthrough.md  project_viva_qa.md
└─ report/    main.tex  references.bib  stamp.tex  generated_numbers.tex  check_numbers.py  build_word.py  figures/
```

---

## 5. Git workflow

- Work on `main` (linear history; no merge commits).
- Conventional Commits (`type(scope): subject`, imperative, ≤ 72 chars). Scopes include: `init api instance csp risk tower llm ui experiments stamp config report docs changelog`.
- **Per-milestone changelog:** At the end of every high-level milestone (`P0` through `P6`), update `CHANGELOG.md` (following Keep a Changelog format: `Added`, `Changed`, `Verified`, and key metrics/decisions) in **its own dedicated commit**: `docs(changelog): update CHANGELOG for P<n>`.
- Annotated tags:
  - `v1.1.0` after P1 (OEL Core API + Task 1 verified)
  - `v1.2.0` after P2 (Task 2 CSP Fleet Scheduling)
  - `v1.3.0` after P3 (Task 3 Bayesian Network & Risk-Aware Routing)
  - `v1.4.0` after P4 (Task 4 Integrated Control Tower & LLM Dispatcher)
  - `v1.5.0` after P5 (Control Tower Streamlit Dashboard)
  - `v2.0.0-rc.1` after P6.2 (Reproducibility & Pipeline)
  - `v2.0.0` after P6.4 (Final Lab 15 Submission & Report)

---

## 6. Engineering conventions

### 6.1 Determinism and provenance
- No global `np.random` or `random`. All CSP generators, Min-Conflicts tie-breaks, BN episode simulators, Rejection Samplers, and Daily Control Tower loops receive an explicit `np.random.Generator` seeded from `SeedSequence` derived from the project instance seed.
- Every experiment manifest (`results/MANIFEST.json`) records Git commit, instance/project hashes, seeds, package versions (including `pgmpy`), run mode, configuration, and artifact hashes.

### 6.2 The stamp
- `delivery/stamp.py` builds `STAMP = oel_instance.stamp(MEMBERS)` from `config/members.json`, which contains exactly the 3 original OEL members (`513303`, `522356`, `514549`). These files are reused from OEL unchanged.
- `config/group_members.json` contains all 4 group members and is used only to generate `\reportauthors` for the IEEE report author block. It never feeds `STAMP`.
- Every console banner, `save_figure()`, `save_table()`, UI tab/screen, and report caption uses `STAMP` / `\stampline` (3 members). The report author block uses `\reportauthors` (4 members).
- `tests/test_stamp_everywhere.py` verifies all final deliverables under `results/` and `report/figures/`; `tests/test_stamp.py` verifies the 3/4 separation.

### 6.3 Testing & Forbidden Imports
- `pytest -q` excludes `@pytest.mark.slow` by default; `pytest -m slow` runs clean-clone reproducibility tests.
- `tests/test_no_forbidden_imports.py` must be updated at `P0.1` to allow `pgmpy` while explicitly blocking `networkx` path functions, `simpleai`, `aima`, `python-constraint`, `ortools`, `gym`, `gymnasium`, and `scipy.sparse.csgraph`.
- Add property & oracle tests:
  - `plan(start, goals)` and `cost(a, b)` match OEL `astar_search` & `distance_field`.
  - CSP Backtracking+MRV+FC solutions satisfy 100% of constraints `(a)-(f)`; Min-Conflicts converges on stress-test instances; small brute-force oracle confirms CSP solver correctness.
  - BN Rejection Sampling converges toward `pgmpy` exact inference as sample count increases ($1,000 \to 100,000$).
  - Integrated daily simulation cleanly triggers rescheduling on all 5 disruption types (`road_closure`, `vehicle_breakdown`, `rush_parcel`, `depot_outage`, `rival_swarm`).

---

## 7. Architecture and shared contracts

```text
oel_instance.py --project ──► Instance + ProjectExtension
                                 │
       ┌─────────────────────────┼──────────────────────────────┐
       ▼                         ▼                              ▼
  OEL Core (delivery/api.py)  CSP Scheduler (delivery/csp/)  Risk BN (delivery/risk/)
  - plan(start, goals)        - Vars: (vehicle, slot)        - >=6-node pgmpy DAG
  - cost(a, b)                - Rules (a)-(f) + cost(a,b)    - >=2000-run CPT counting
  - WindowGame (Task 1)       - Backtracking+MRV+FC (daily)  - Exact + own Rejection Sampling
                              - Min-Conflicts (stress)       - c*(1 + lambda*P(delay))
       └─────────────────────────┼──────────────────────────────┘
                                 ▼
              Integrated Control Tower (delivery/control_tower/)
              - Daily Loop: CSP -> Risk-Aware Routing -> Slip/Rival -> Disruption Reschedule
              - C0 (OEL only) vs C1 (+CSP) vs C2 (+Risk-Aware) over >=10 paired days
                                 │
                                 ▼
              LLM Dispatcher (4 tools: plan_route, simulate, reschedule, query_risk)
              + ArgumentValidator + 10 requests + Control Tower Dashboard (Streamlit)
```

### 7.1 OEL Core Public API (`delivery/api.py`)
```python
@dataclass(frozen=True)
class PlanResult:
    status: SearchStatus
    route: list[tuple[int, int]]   # cell trajectory [(r, c), ...]
    actions: list[int]             # action sequence
    cost: float
    expanded: int
    duration_s: float

def plan(
    start: tuple[int, int],
    goals: list[tuple[int, int]],
    instance: Instance | None = None,
    cost_map: np.ndarray | None = None,
    twists: list[str] | None = None,
    constraints: Constraints | None = None,
) -> PlanResult: ...

def cost(
    a: tuple[int, int],
    b: tuple[int, int],
    instance: Instance | None = None,
    cost_map: np.ndarray | None = None,
    twists: list[str] | None = None,
) -> float: ...
```

### 7.2 CSP Contract (`delivery/csp/`)
- `CSPProblem`: holds `fleet_size`, `vehicle_capacity`, `vehicle_capabilities`, `horizon_slots`, `charging_bays`, `parcels` (`id`, `dest`, `parcel_class`, `window=(start_slot, end_slot)`), and an injected `travel_cost_fn(cell_a, cell_b) -> float` backed by `delivery.api.cost`.
- `Assignment = dict[int, tuple[int, int]]` mapping `parcel_id -> (vehicle_id, slot)`.
- `CSPSolution`: `solved: bool`, `assignment: Assignment`, `assignments_tried: int`, `backtracks: int`, `conflicts_final: int`, `runtime_s: float`, `method: str`.

### 7.3 Risk BN Contract (`delivery/risk/`)
- `RiskModel`: builds the $\ge 6$-node DAG in `pgmpy`, fits CPTs by empirical frequency counts from `simulate_risk_episodes(n>=2000, rng)`, exposes:
  - `exact_query(target, evidence) -> dict[state, float]` (via `pgmpy` `VariableElimination`)
  - `rejection_sample(target, evidence, n_samples, rng) -> SampleResult` (written from scratch)
  - `build_risk_cost_map(world, p_delay_grid_or_global, risk_lambda) -> np.ndarray` applying $c_{\text{risk}} = c \cdot (1 + \lambda \cdot P(\text{delay}))$ on road cells (and respecting all positive-cost invariants).

---

## 8. Milestones

Format: **Goal · Dependencies · Tasks · Acceptance · 🛑 (if any) · COMMIT**.

### P0 — Bootstrap, Copy Clean-up & Project Instance (S)

#### P0.0 Source-document preflight
- **Dependencies:** none (first action in the copied Semester Project workspace).
- **Tasks:**
  - [ ] Verify `CS-370 AI — Semester Project Smart City Delivery Control Tower.pdf` and the updated `oel_instance.py` (with `--project` support) exist in the workspace root. If `oel_instance.py` lacks `--project`, **🛑 ASK USER (PA2)** to supply/confirm the updated script before continuing.
  - [ ] Read all 4 pages of the Semester Project PDF and the full `oel_instance.py`. Create `docs/project_source_audit.md` mapping every requirement, project extension field, allowed/forbidden library (`pgmpy` allowed; `python-constraint`/`OR-Tools` forbidden), rubric weight, and Lab 15 demo requirement.
  - [ ] Record the SHA-256 of the Semester Project PDF and updated `oel_instance.py` in `docs/project_source_audit.md`.
- **Acceptance:** `docs/project_source_audit.md` exists; updated `oel_instance.py --project` runs cleanly.
- **No separate commit** (committed with P0.1).

#### P0.1 Fresh Git Repo, Dependencies & Forbidden-Import Gate
- **Hard dependencies:** P0.0.
- **Tasks:**
  - [ ] **🛑 ASK USER (PA0):** Confirm if this copied folder already has a fresh `git init` (or whether to re-init / strip OEL remote so OEL commits aren't pushed to the new repo), and confirm the Lab 15 deadline.
  - [ ] Install `pgmpy` (pinned version in `requirements.txt` and `pyproject.toml`, keeping `constraints.txt` NumPy pin intact).
  - [ ] Update `tests/test_no_forbidden_imports.py` to additionally forbid `constraint` (`python-constraint`), `ortools`, `scipy.optimize`, while permitting `pgmpy` **only** inside `delivery/risk/` (and disallowing `pgmpy.sampling` so rejection sampling is guaranteed from scratch!).
  - [ ] Create `docs/project_decisions.md` seeded with `PD1–PD11` and initialize `CHANGELOG.md` (Keep a Changelog format).
  - [ ] Clean `.venv`/cache if needed; ensure `.env` remains gitignored.
- **Acceptance:** `python run_all.py --help` works; `tests/test_no_forbidden_imports.py` passes.
- **COMMIT:** `chore(init): seed semester project workspace, pgmpy dependency, and source audit`

#### P0.2 🛑 Collect Inputs & Confirm Member/Instance Policy (PA1, PA3)
- **Hard dependencies:** P0.1.
- **Tasks:**
  - [ ] **🛑 ASK USER (PA1):** Confirm the group roster has 4 members (Muhammad Waleed Ahmed `513303`, Ahmad Raza `522356`, Ali Hamza `514549`, Zain Ul Abdin `534666`) but that `STAMP` and `oel_instance.py --project` use only the **3 original OEL CMS IDs** (preserving OEL city `432382d9`). Keep `config/members.json` as the existing 3-member OEL file; record all 4 members in `config/group_members.json` for the report author block. Record the policy in `config/run.yaml` (`instance_cms_ids`) and `docs/project_decisions.md` (PD2).
  - [ ] **🛑 ASK USER (PA3):** Run `<PY> -m delivery.stamp --demo` and confirm the 3-member stamp renders cleanly on console/figures/UI, while the report author block lists all 4 members.
- **Acceptance:** `config/members.json` has exactly 3 OEL members; `config/group_members.json` has all 4; `STAMP` contains no `534666`; `\reportauthors` contains all 4; `instance_cms_ids` is frozen to the 3 OEL IDs.
- **COMMIT:** `fix(stamp): restore 3-member OEL stamp and add report author roster`

#### P0.3 Project Instance Extension & Hash Pinning
- **Hard dependencies:** P0.2.
- **Tasks:**
  - [ ] Update `PINNED_SCRIPT_SHA256` in `delivery/instance.py` to match the updated `oel_instance.py`, and add `ProjectExtension` dataclass + `load_project_instance(cms_ids)` parsing both `oel_instance` and `project_extension` from `oel_instance.make_project_extension` / CLI `--project`.
  - [ ] Save `instances/<id>/project.json` alongside `instance.json`, `grid.npy`, `twists.json`, `meta.json`.
  - [ ] Update `delivery/cli.py instance` to display project extension fields (`fleet_size`, `vehicle_capacity`, `special_parcel_classes`, `parcels_per_day`, `stress_test_parcels`, `horizon_slots`, `charging_bays`, `bn_extra_causes`, `risk_lambda`, `disruptions`).
  - [ ] Update `tests/test_instance.py` to validate both OEL invariants and `ProjectExtension` invariants (at least 1 capable vehicle per special class, 3 distinct disruptions, positive `risk_lambda`).
- **Acceptance:** `pytest tests/test_instance.py tests/test_stamp.py -q` passes; `python -m delivery.cli instance` prints full stamped OEL + Project summary.
- **COMMIT:** `feat(instance): add ProjectExtension loader and pin updated oel_instance.py hash`
- **CHANGELOG (end of P0):** Update `CHANGELOG.md` with P0 summary (3-member OEL stamp, 4-member report roster, `ProjectExtension`, pinned script hash).
- **COMMIT:** `docs(changelog): update CHANGELOG for P0`

---

### P1 — OEL Core Refactor (`plan`, `cost`) & Task 1 Verification (S)

#### P1.1 Expose `plan(start, goals)` and `cost(a, b)` Public API
- **Hard dependencies:** P0.3.
- **Tasks:**
  - [ ] Create `delivery/api.py` exposing `plan(start, goals, instance=None, cost_map=None, twists=None, constraints=None) -> PlanResult` and `cost(a, b, instance=None, cost_map=None, twists=None) -> float`.
  - [ ] Ensure `cost_map` override cleanly supports Task 3 risk-aware scaled costs $c \cdot (1 + \lambda \cdot P(\text{delay}))$ while preserving `one_way_streets` and `fragile_parcel` transition rules.
  - [ ] Cache precomputed `GridWorld` / `TwistStack` / reverse-Dijkstra fields cleanly when `(instance_id, twists, cost_map_hash)` is unchanged so Task 2 CSP pairwise travel-time checks execute in microseconds.
  - [ ] Write `tests/test_api.py`: parity with `DeliveryProblem` + `astar_search`, directed asymmetry under `one_way_streets`, `cost_map` scaling changes route cost/path, unreachable returns `inf` / `FAILED`.
- **Acceptance:** `pytest tests/test_api.py -q` passes.
- **COMMIT:** `feat(api): expose plan(start, goals) and cost(a, b) from OEL core`

#### P1.2 Verify Task 1 (Rival Agent) Against Project Instance
- **Hard dependencies:** P1.1.
- **Tasks:**
  - [ ] Verify `delivery/game/` (`window.py`, `minimax.py`, `alphabeta.py`, `ordering.py`, `evaluation.py`, `rivals.py`, `tuning.py`) and `delivery/agents/hybrid.py` work seamlessly with the project instance (especially if 4 CMS IDs changed `adversary` or `adversary_search_depth`).
  - [ ] If the instance changed from `432382d9`, re-run `delivery/game/tuning.py` on disjoint tuning seeds to refresh `config/tuned_weights.json`, and run `partC_pruning`, `partC_slip`, `partC_games` ($\ge 30$ games, 95% CIs). If the instance remained `432382d9`, run verification tests confirming parity.
  - [ ] Update `tests/test_rivals.py`, `tests/test_hybrid.py`, `tests/test_evaluation.py` as needed.
- **Acceptance:** `pytest -q` passes; Task 1 outputs (`partC_pruning`, `partC_slip`, `partC_games`) are stamped, complete ($N \ge 30$), and verified.
- **COMMIT:** `chore(task1): verify rival agent and Task 1 outputs on project instance`
- **CHANGELOG (end of P1):** Update `CHANGELOG.md` with P1 summary (`delivery/api.py` `plan`/`cost` wrappers and Task 1 verification metrics).
- **COMMIT:** `docs(changelog): update CHANGELOG for P1`
- **TAG:** `git tag -a v1.1.0 -m "OEL core API and Task 1 verified"`

---

### P2 — Task 2: Fleet Scheduling (CSP) (M)

#### P2.1 CSP Model, 6 Constraints & Daily/Stress-Test Generators
- **Hard dependencies:** P1.1.
- **Tasks:**
  - [ ] Finalise `docs/csp_feasibility_analysis.md` (initial Option A design already committed with the P0 correction): record the 60-parcel/4-vehicle/8-slot infeasibility proof, the stress `134 > 128` capacity proof, the charging-bay interpretation, and the wave/trip solution.
  - [ ] Create `delivery/csp/generator.py`: deterministically generates daily parcel batches (`n = project.parcels_per_day`) and stress batches (`n = project.stress_test_parcels`) from `SeedSequence`, assigning passable destinations, classes (`standard` + `special_parcel_classes`), and windows of width `time_window_width_slots` within `horizon_slots`. Balance classes against per-class vehicle capacity, certify feasibility, resample deterministically up to a bounded number of attempts, and **never silently reduce the parcel count**. Log the feasibility rate and attempt count.
  - [ ] Create `delivery/csp/model.py`: define `Parcel`, `Trip(vehicle, slot, trip_index)`, `CSPProblem`, and constraint-checking primitives for all 6 required constraints under PD4/PD11:
    - **(a)** Time window: `trip.slot in [p.window_start, p.window_end]`.
    - **(b)** Special parcel capability: `p.parcel_class in vehicle_capabilities[trip.vehicle]`.
    - **(c)** Capacity: `len(trip.parcels) <= vehicle_capacity`; multiple trips in one vehicle-wave are allowed only if their combined route cost fits the wave budget.
    - **(d)** Travel budget: each trip's ordered route satisfies `sum cost(consecutive stops) <= slot_travel_budget`; boundary travel is charged to the next wave. `ceil(cost / speed_cost_per_slot)` is a diagnostic, not a per-edge slot charge.
    - **(e)** Charging bays: at most `charging_bays` vehicles are charging simultaneously; this does not cap departures or vehicles in transit.
    - **(f)** Twist-derived rule: directed `one_way_streets` travel check via `cost(a, b)` + `fragile_parcel` restriction forbidding `fragile` parcels from destinations only reachable via mud/ford.
  - [ ] Write `docs/csp_constraints.md` documenting the wave/trip variables, domains, travel-budget formula, and constraint table `(a)–(f)`; link to `docs/csp_feasibility_analysis.md`.
  - [ ] Write `tests/test_csp_model.py`: unit tests verifying each constraint `(a)-(f)` individually accepts valid assignments and rejects single-constraint violations; verify `cost(a, b)` integration and the daily feasibility certificate.
- **Acceptance:** `pytest tests/test_csp_model.py -q` passes; `docs/csp_feasibility_analysis.md` and `docs/csp_constraints.md` exist and agree on the Option A semantics.
- **COMMIT:** `feat(csp): model wave-trip fleet scheduling CSP with all six constraints`

#### P2.2 From-Scratch Backtracking + MRV + Forward Checking
- **Hard dependencies:** P2.1.
- **Tasks:**
  - [ ] Implement `delivery/csp/backtracking.py` completely from scratch:
    - Variable ordering: **MRV** (parcel with fewest consistent trip values remaining), deterministic tie-break by parcel ID.
    - Value ordering: deterministic / least-constraining or wave/trip-sorted order.
    - Inference: **Forward Checking** pruning inconsistent `(vehicle, slot, trip)` values from unassigned neighbours on every assignment and restoring domains on backtrack.
    - Track `assignments_tried`, `backtracks`, `constraint_checks`, `runtime_s`, `status` (`SOLVED`, `UNSOLVABLE`, `TIMEOUT`), plus the number of trips and waves used.
  - [ ] Write `tests/test_csp_backtracking.py`: compare against an **own** brute-force CSP oracle on tiny 4–6 parcel fixtures; verify returned daily schedule passes `validate_schedule()` with 0 violations; verify MRV+FC reduces `assignments_tried` vs plain chronological backtracking.
- **Acceptance:** `pytest tests/test_csp_backtracking.py -q` passes.
- **COMMIT:** `feat(csp): implement from-scratch backtracking with MRV and forward checking`

#### P2.3 From-Scratch Min-Conflicts Local Search
- **Hard dependencies:** P2.1.
- **Tasks:**
  - [ ] Implement `delivery/csp/min_conflicts.py` completely from scratch:
    - Initialises complete assignment using explicit `np.random.Generator` (or greedy heuristic init + random restarts).
    - Iteratively picks a conflicted parcel variable and assigns the `(vehicle, slot)` minimising total constraint violations, with random-walk tie-breaking / restart budget (`max_steps`, `max_restarts`).
    - Track `assignments_tried`, `conflicts_initial`, `conflicts_final`, `runtime_s`, `status`.
  - [ ] Write `tests/test_csp_min_conflicts.py`: solves stress-test instances (`100–150` parcels) within budget; deterministic for fixed seed; 0 violations when `status == SOLVED`.
- **Acceptance:** `pytest tests/test_csp_min_conflicts.py -q` passes.
- **COMMIT:** `feat(csp): implement from-scratch min-conflicts CSP solver`

#### P2.4 Task 2 Experiment Stage (`task2_csp`)
- **Hard dependencies:** P2.2, P2.3.
- **Tasks:**
  - [ ] Create `delivery/experiments/stages/stage_task2_csp.py`:
    - Runs both Backtracking+MRV+FC and Min-Conflicts across `N=10` daily instances (`parcels_per_day`) and `N=10` stress-test instances (`stress_test_parcels`) (in `--quick`: 2 daily + 2 stress-test, compact step/time caps).
    - Records `solved_rate`, `assignments_tried` (mean $\pm$ 95% CI), `runtime_s` (mean $\pm$ 95% CI), and `conflicts_final`.
    - Saves stamped table `task2_csp_comparison` and stamped figure `task2_csp_scaling.png`.
  - [ ] Document crossover analysis (when exact Backtracking+MRV+FC excels vs when Min-Conflicts scales to 100+ parcels).
- **Acceptance:** `python run_all.py --only task2_csp --quick` runs cleanly and writes stamped outputs to `results/quick/`.
- **COMMIT:** `feat(experiments): add Task 2 CSP scheduling benchmark`
- **CHANGELOG (end of P2):** Update `CHANGELOG.md` with P2 summary (6-constraint CSP model, Backtracking+MRV+FC, Min-Conflicts, daily vs stress-test results).
- **COMMIT:** `docs(changelog): update CHANGELOG for P2`
- **TAG:** `git tag -a v1.2.0 -m "Task 2 CSP complete"`

---

### P3 — Task 3: Delivery Risk (Bayesian Network & Risk-Aware Routing) (M)

#### P3.1 Risk Simulator & 2,000+ Episode Data Collection
- **Hard dependencies:** P0.3, P1.1.
- **Tasks:**
  - [ ] Create `delivery/risk/simulator.py`: simulates delivery episodes driven by `Weather` (`Clear`, `Rain`, `Storm`), `RushHour` (`OffPeak`, `Peak`), `Congestion` (`Low`, `High`), the two `bn_extra_causes` from `project_extension` (e.g., `Roadworks`, `DriverFatigue`, `VehicleCondition`, `SensorOutage`, `PublicEvent` — dynamically mapped to binary/discrete states from `project_extension["bn_extra_causes"]`), and `Delay` (`OnTime`, `Delayed`).
  - [ ] Ensure realistic, causal probabilistic dependencies (e.g., `Weather` + `RushHour` + `Cause1` influence `Congestion`; `Congestion` + `Weather` + `Cause2` influence `Delay`) so explaining-away and conditioning queries behave meaningfully.
  - [ ] Run $\ge 2,000$ simulated episodes with explicit `np.random.Generator` and estimate every CPT by empirical counting (with documented Laplace smoothing $\alpha$ only if needed for unobserved cells).
  - [ ] Write `tests/test_risk_simulator.py`: deterministic for fixed seed, `>= 2000` sample count verified, CPT rows sum to `1.0`.
- **Acceptance:** `pytest tests/test_risk_simulator.py -q` passes.
- **COMMIT:** `feat(risk): add stochastic risk episode simulator and CPT counter`

#### P3.2 Bayesian Network (`pgmpy`) & Exact Inference Queries
- **Hard dependencies:** P3.1.
- **Tasks:**
  - [ ] Create `delivery/risk/bn.py` using `pgmpy`: builds the $\ge 6$-node DAG (`Weather`, `RushHour`, `Congestion`, `<ExtraCause1>`, `<ExtraCause2>`, `Delay`), populates `TabularCPD`s from the simulator's counted CPTs, validates `model.check_model()`.
  - [ ] Run at least **3 exact inference queries** via `pgmpy.inference.VariableElimination`:
    1. Predictive query: e.g., $P(\text{Delay} \mid \text{Weather}=\text{Rain}, \text{RushHour}=\text{Peak})$
    2. Diagnostic query: e.g., $P(\text{Congestion} \mid \text{Delay}=\text{Delayed})$
    3. **Explaining-away query**: e.g., compare $P(\text{Congestion}=\text{High} \mid \text{Delay}=\text{Delayed})$ vs $P(\text{Congestion}=\text{High} \mid \text{Delay}=\text{Delayed}, \text{Cause}=\text{Present})$ (showing a common-effect / v-structure where observing one cause lowers probability of the competing cause).
  - [ ] Render stamped DAG figure `task3_bn_graph.png` and write `docs/bn_design.md` justifying the DAG topology and CPTs.
  - [ ] Write `tests/test_risk_bn.py`: validates `check_model()`, exact inference probabilities in $[0, 1]$, and verifies the explaining-away inequality holds strictly.
- **Acceptance:** `pytest tests/test_risk_bn.py -q` passes.
- **COMMIT:** `feat(risk): build pgmpy Bayesian network and exact inference queries`

#### P3.3 From-Scratch Rejection Sampling
- **Hard dependencies:** P3.2.
- **Tasks:**
  - [ ] Implement `delivery/risk/sampling.py` **completely from scratch** (no `pgmpy.sampling`):
    - Topological ancestor sampling using the BN's CPTs and an explicit `np.random.Generator`.
    - Rejects samples inconsistent with `evidence`; computes posterior estimate over accepted samples (`accepted_count`, `acceptance_rate`, `estimate`, `abs_error_vs_exact`, `runtime_s`).
    - Handle `accepted_count == 0` gracefully without crashing (`NaN` / honest `ZERO_ACCEPTED` status).
  - [ ] Write `tests/test_risk_sampling.py`: verifies convergence — error at `N=100,000` is small and tighter than `N=1,000` against `pgmpy` exact inference across all 3 queries.
- **Acceptance:** `pytest tests/test_risk_sampling.py -q` passes.
- **COMMIT:** `feat(risk): implement from-scratch rejection sampling and exact comparison`

#### P3.4 Risk-Aware Planning Costs & `task3_risk` Experiment Stage
- **Hard dependencies:** P1.1, P3.3.
- **Tasks:**
  - [ ] Create `delivery/risk/cost_overlay.py`: computes corridor/cell $P(\text{delay} \mid \text{evidence})$ and applies $c_{\text{risk}} = c \cdot (1 + \lambda \cdot P(\text{delay}))$ to road cells (using `project_extension["risk_lambda"]`). Assert strictly positive finite costs.
  - [ ] Demonstrate on the project city grid via `delivery.api.plan(start, goals, cost_map=risk_costs)` at least one concrete route that changes compared to baseline costs when risk is elevated on a primary road corridor.
  - [ ] Create `delivery/experiments/stages/stage_task3_risk.py`: generates stamped CPT tables, query comparison table (`Exact` vs `Rejection N=1,000` vs `Rejection N=100,000`), stamped convergence figure `task3_sampling_vs_exact.png`, and stamped route-change figure `task3_risk_route_change.png`.
- **Acceptance:** `python run_all.py --only task3_risk --quick` passes and outputs stamped figures/tables.
- **COMMIT:** `feat(risk): integrate risk-aware costs with OEL planner and Task 3 benchmark`
- **CHANGELOG (end of P3):** Update `CHANGELOG.md` with P3 summary (`pgmpy` BN, 2,000+ CPT runs, explaining away, rejection sampling vs exact, risk-aware routing).
- **COMMIT:** `docs(changelog): update CHANGELOG for P3`
- **TAG:** `git tag -a v1.3.0 -m "Task 3 Delivery Risk complete"`

---

### P4 — Task 4: Integrated Control Tower & 4-Tool LLM Dispatcher (M–L)

#### P4.1 Daily Integrated Simulation Loop & Disruption Rescheduler
- **Hard dependencies:** P2.4, P3.4, P1.2.
- **Tasks:**
  - [ ] Create `delivery/control_tower/disruptions.py`: handles all 5 disruption types from `oel_instance.py` (`road_closure`, `vehicle_breakdown`, `rush_parcel`, `depot_outage`, `rival_swarm`) deterministically when triggered at `event["slot"]`.
  - [ ] Create `delivery/control_tower/sim_loop.py`: executes a full simulated day (`0 .. horizon_slots - 1`):
    1. CSP schedules daily parcels across fleet (`Backtracking+MRV+FC`, falling back to `Min-Conflicts` if needed).
    2. OEL `plan()` routes each vehicle using risk-aware costs (for `C2`) or base costs (for `C0`/`C1`).
    3. Vehicles execute step-by-step with simulator slip ($p$) and active rival interaction (`chaser`/`blocker`/`interceptor`).
    4. Whenever any of the instance's 3 disruption events triggers at its slot, records the disruption, updates constraints/costs/fleet availability, and calls `reschedule()` on remaining undelivered parcels.
    5. Logs on-time delivery rate, total route cost, rival interceptions, replans, and disruptions handled.
  - [ ] Write `tests/test_control_tower_loop.py`: verifies normal day completion, all disruption types trigger valid rescheduling, and `C0`/`C1`/`C2` execute cleanly end-to-end.
- **Acceptance:** `pytest tests/test_control_tower_loop.py -q` passes.
- **COMMIT:** `feat(tower): build integrated daily simulation loop with disruption rescheduling`

#### P4.2 4-Tool LLM Dispatcher (`plan_route`, `simulate`, `reschedule`, `query_risk`)
- **Hard dependencies:** P4.1.
- **Tasks:**
  - [ ] Extend `delivery/llm/tools.py` & `delivery/llm/validation.py` so the dispatcher exposes the 4 required tools (`plan_route`, `simulate`, `reschedule`, `query_risk`) alongside existing twist tools, with `ArgumentValidator` validating cell bounds, parcel/vehicle IDs, slot bounds, risk query evidence names, and contradictions before execution.
  - [ ] Author `data/project_requests.yaml` with **10 plain-language Control Tower requests** covering route ordering (e.g., *"deliver stop 3 first"*), risk queries (e.g., *"is the east corridor risky on a rainy peak day?"*), disruption rescheduling, multi-constraint fleet queries, and infeasible/hallucination-trap requests.
  - [ ] Extend `delivery/llm/checker.py` & `delivery/experiments/stages/stage_llm.py` (or `stage_task4_dispatcher.py`) to evaluate the 10 requests with & without validation, logging every wrong-tool, invented-argument, and ignored-constraint failure, plus saving `docs/project_sra_mapping.md` (Sense–Reason–Act traces).
  - [ ] **🛑 ASK USER (PA4):** Ask user for consent to run the 10 requests in `--llm-mode live` to populate `results/llm_project_cache.jsonl` (offline `replay` mode uses this committed cache).
- **Acceptance:** `pytest tests/test_llm_tools.py tests/test_validation.py tests/test_react.py -q` passes; 10 requests evaluated and failure log generated.
- **COMMIT:** `feat(llm): extend dispatcher to 4 Control Tower tools and 10-request benchmark`

#### P4.3 Integrated 3-Configuration Experiment (`task4_integration`: C0 vs C1 vs C2)
- **Hard dependencies:** P4.2.
- **Tasks:**
  - [ ] Create `delivery/experiments/stages/stage_task4_integration.py`:
    - Runs `C0` (OEL planner only), `C1` (`C0` + CSP scheduling), and `C2` (`C1` + risk-aware costs) across `N >= 10` paired simulated days (default `15` or `20` in full mode, `3` in `--quick` mode).
    - Reports mean $\pm$ 95% CI (and paired differences) for: **on-time delivery rate**, **total route cost**, and **number of rival interceptions**.
    - Saves stamped table `task4_configurations` and stamped figure `task4_comparison.png`.
- **Acceptance:** `python run_all.py --only task4_integration --quick` runs cleanly and writes stamped outputs.
- **COMMIT:** `feat(experiments): compare C0, C1, and C2 Control Tower configurations`
- **CHANGELOG (end of P4):** Update `CHANGELOG.md` with P4 summary (daily simulation loop, disruption rescheduling, 4-tool LLM dispatcher, `C0/C1/C2` results).
- **COMMIT:** `docs(changelog): update CHANGELOG for P4`
- **TAG:** `git tag -a v1.4.0 -m "Task 4 Integrated System and Dispatcher complete"`

---

### P5 — Control Tower Dashboard (Streamlit UI) (M)

#### P5.1 Extend Streamlit UI for Smart City Control Tower
- **Hard dependencies:** P4.3.
- **Tasks:**
  - [ ] Extend `delivery/ui/app.py` and `delivery/ui/backend.py` while keeping `ui_header()` and `ui_footer()` stamps visible on every tab:
    - **Tab 1 — City Map & Routing:** Visualises grid, obstacles, twists, risk heatmap overlay, single/multi-vehicle routes (`plan_route`), and live parameter overrides (slip, start, stop, twist toggle, $\lambda$).
    - **Tab 2 — Fleet Schedule (CSP):** Shows parcel table, Backtracking+MRV+FC vs Min-Conflicts schedule matrix, all 6 constraint checks, and interactive disruption injection + `reschedule` button.
    - **Tab 3 — Delivery Risk (BN):** Displays BN graph, evidence selectors (`Weather`, `RushHour`, `Congestion`, extra causes), `pgmpy` exact vs own rejection sampling probabilities, and risk-adjusted route comparison.
    - **Tab 4 — Rival Arena (Task 1):** Interactive game replay vs assigned rival (`chaser`/`blocker`/`interceptor`) showing W/D/L, slip replans, and depth/weight controls.
    - **Tab 5 — LLM Dispatcher:** Natural-language prompt box (`mock`/`replay`/`live`), 4-tool call trace (`plan_route`, `simulate`, `reschedule`, `query_risk`), `ArgumentValidator` toggle, and Sense–Reason–Act log.
  - [ ] Write `tests/test_ui_control_tower.py` verifying backend parity for CSP, BN risk queries, disruption rescheduling, and dispatcher calls.
- **Acceptance:** `pytest -q` passes; `streamlit run delivery/ui/app.py` starts cleanly with 0 errors and stamps on all 5 tabs.
- **COMMIT:** `feat(ui): build 5-tab Smart City Control Tower Streamlit dashboard`

#### P5.2 🛑 Manual UI Verification, Screenshots & Live-Change Drill (PA5)
- **Hard dependencies:** P5.1.
- **Tasks:**
  - [ ] Write `docs/project_ui_manual_test.md` checklist (normal day, disruption day, dispatcher request, live 1-parameter change $\le 5$ min).
  - [ ] Time live-change CLI/UI parity drills (`slip_probability`, `stop`, `twist`, `risk_lambda`, `disruption_slot`) in `docs/project_viva_live_changes.md`.
  - [ ] **🛑 ASK USER (PA5):** User runs `streamlit run delivery/ui/app.py`, verifies all 5 tabs, and captures stamped screenshots (`report/figures/ui_*.png`).
- **Acceptance:** Manual checklist verified; screenshots saved with stamp.
- **COMMIT:** `docs(ui): add Control Tower UI manual checklist and live-change drill timings`
- **CHANGELOG (end of P5):** Update `CHANGELOG.md` with P5 summary (5-tab Control Tower dashboard, UI manual verification, live-change timings).
- **COMMIT:** `docs(changelog): update CHANGELOG for P5`
- **TAG:** `git tag -a v1.5.0 -m "Control Tower Dashboard complete"`

---

### P6 — Reproduction Pipeline, IEEE Report (8–10 pages) & Lab 15 Viva Release (M–L)

#### P6.1 Complete `run_all.py`, Numbers Export & Contract Checks
- **Hard dependencies:** P4.3, P5.1.
- **Tasks:**
  - [ ] Update `delivery/experiments/stages/__init__.py` and `run_all.py` to register all Semester Project stages in dependency order (`task1_pruning`, `task1_slip`, `task1_games`, `task2_csp`, `task3_risk`, `task4_dispatcher`, `task4_integration`, `failure`, `numbers`) with `--quick` isolation under `results/quick/` (PD10), failure-injection skipping, and full `results/MANIFEST.json`.
  - [ ] Update `delivery/experiments/numbers.py`, `delivery/experiments/failure_analysis.py`, `tests/test_experiment_contract.py`, and `tests/test_stamp_everywhere.py` for all Project metrics.
- **Acceptance:** `python run_all.py --quick` finishes in < 5 minutes; `pytest -q` passes.
- **COMMIT:** `feat(experiments): register full Semester Project reproduction pipeline`

#### P6.2 Pin Dependencies, Clean-Clone Test & Final README
- **Hard dependencies:** P6.1.
- **Tasks:**
  - [ ] Pin all dependencies (including `pgmpy`) in `requirements.txt`; update `README.md` with project overview, install, `--project` instance regeneration, Control Tower UI tabs, `run_all.py --quick` vs full mode, and AI-assistance disclosure.
  - [ ] Update `tests/test_reproducibility.py` (`@pytest.mark.slow`) for the Semester Project quick pipeline and run `pytest -m slow -q`.
  - [ ] **🛑 ASK USER (PA5):** User runs full `python run_all.py` once and confirms completion/duration.
- **Acceptance:** Two clean quick runs reproduce non-timing outputs; full run completes cleanly and updates `results/numbers.json` & `report/generated_numbers.tex`.
- **COMMIT:** `build: pin project requirements, update README, and verify clean-clone determinism`
- **TAG:** `git tag -a v2.0.0-rc.1 -m "Semester Project release candidate"`

#### P6.3 🛑 IEEE Report (8–10 pages, LaTeX + Word) (PA6)
- **Hard dependencies:** P6.2, P5.2.
- **Tasks:**
  - [ ] Write `report/main.tex` (with `report/references.bib`, `report/stamp.tex`, `report/generated_numbers.tex`) and rebuild `report/main.docx` via `report/build_word.py` (IEEE two-column Times New Roman):
    - Introduction, `--project` instance, OEL `plan`/`cost` reuse;
    - Task 1 (Rival Agent: Minimax vs Alpha-Beta nodes, 4+ feature eval, tuning, $\ge 30$ games with 95% CIs, slip replans);
    - Task 2 (CSP model, 6-rule constraint table `(a)–(f)`, Backtracking+MRV+FC vs Min-Conflicts assignments & runtime table + discussion);
    - Task 3 (BN $\ge 6$-node graph, CPT tables from $\ge 2,000$ runs, $\ge 3$ `pgmpy` queries including explaining away, rejection sampling vs exact at 1k/100k, risk-aware route example);
    - Task 4 (`C0`/`C1`/`C2` over $\ge 10$ days with 95% CIs, 4-tool LLM dispatcher failure findings, Sense–Reason–Act traces);
    - Control Tower Dashboard screenshots, limitations, **half-page Ethics section** (neighbourhood delay bias from risk model + confident wrong LLM answers + implemented safeguards), conclusion, and references (Russell & Norvig, Hart–Nilsson–Raphael, Knuth–Moore, Yao et al. ReAct, Koller & Friedman / pgmpy).
  - [ ] Run `python report/check_numbers.py` confirming 100% macro/number parity, all figures present, all captions stamped.
  - [ ] **🛑 ASK USER (PA6):** User verifies compiled PDF (Overleaf) and `report/main.docx` are strictly **8–10 pages** including references.
- **Acceptance:** `check_numbers.py` passes; user confirms 8–10 page IEEE report.
- **COMMIT:** `docs(report): complete 8-10 page IEEE Semester Project report`

#### P6.4 Lab 15 Demo & Viva Preparation
- **Hard dependencies:** P6.3.
- **Tasks:**
  - [ ] Create `docs/project_code_walkthrough.md` (3–5 min technical walkthrough covering `api.py`, `csp/`, `risk/`, `control_tower/`, `llm/`).
  - [ ] Create `docs/project_viva_qa.md` ($\ge 30$ viva Q&As: CSP MRV/FC vs Min-Conflicts, explaining away in BN, rejection sampling variance, risk-aware positive cost invariant, disruption rescheduling, LLM failures, ethics).
  - [ ] Create a 5–7 min Lab 15 live demo script (`docs/lab15_demo_script.md`): (1) normal day run, (2) disruption day rescheduling, (3) plain-language dispatcher request, (4) live 1-parameter modification & rerun.
  - [ ] Final release checks: `git status` clean, `pytest -q`, `pytest -m slow`, `python run_all.py --quick`, `report/check_numbers.py`.
- **Acceptance:** All tests pass, demo script rehearsed, submission bundle ready.
- **COMMIT:** `chore(release): prepare Lab 15 v2.0.0 submission`
- **CHANGELOG (end of P6):** Update `CHANGELOG.md` with P6 summary (`run_all.py`, clean-clone determinism, 8–10 page IEEE report, Lab 15 viva prep, `v2.0.0`).
- **COMMIT:** `docs(changelog): update CHANGELOG for P6`
- **TAG:** `git tag -a v2.0.0 -m "CS-370 Semester Project submission"`

---

## 9. Progress tracker (tick in the commit that completes the item)

- [x] P0.0 Source-document preflight (tick with P0.1)
- [x] P0.1 Fresh Git repo, pgmpy dependency & forbidden-import gate
- [x] P0.2 Inputs collected (3-member OEL stamp, 4-member report roster, CMS ID policy, PA1/PA3)
- [x] P0.3 ProjectExtension loader & updated `oel_instance.py` hash pinned
- [x] P1.1 Expose OEL `plan(start, goals)` and `cost(a, b)` API
- [x] P1.2 Verify Task 1 (Rival Agent) on project instance — **v1.1.0**
- [x] P2.1 CSP model, 6 constraints `(a)–(f)` & batch generators
- [x] P2.2 From-scratch Backtracking + MRV + Forward Checking
- [ ] P2.3 From-scratch Min-Conflicts local search
- [ ] P2.4 Task 2 CSP experiment stage — **v1.2.0**
- [ ] P3.1 Risk simulator & $\ge 2,000$-episode CPT estimation
- [ ] P3.2 `pgmpy` Bayesian Network & exact inference (incl. explaining away)
- [ ] P3.3 From-scratch Rejection Sampling (1k vs 100k)
- [ ] P3.4 Risk-aware planning & Task 3 experiment stage — **v1.3.0**
- [ ] P4.1 Integrated daily simulation loop & disruption rescheduler
- [ ] P4.2 4-tool LLM dispatcher & 10-request benchmark (PA4)
- [ ] P4.3 Integrated `C0`/`C1`/`C2` comparison — **v1.4.0**
- [ ] P5.1 5-tab Control Tower Streamlit dashboard
- [ ] P5.2 Manual UI verification, screenshots & live-change drills (PA5) — **v1.5.0**
- [ ] P6.1 Complete `run_all.py`, numbers export & contract tests
- [ ] P6.2 Pin requirements, clean-clone determinism & README — **v2.0.0-rc.1**
- [ ] P6.3 IEEE Report (8–10 pages, LaTeX + Word) & verification (PA6)
- [ ] P6.4 Lab 15 demo script, walkthrough, viva Q&A & release — **v2.0.0**

---

## 10. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Adding 4th CMS ID changes OEL city `432382d9` | Resolved: `STAMP` and `make_instance` use only the 3 original OEL IDs (`513303`, `522356`, `514549`); the 4th member is report-only (`config/group_members.json`) |
| OEL `oel_instance.py` hash test fails after replacing script | Expected until P0.3 pins the new SHA-256 in `delivery/instance.py` |
| Copied `.git` folder pushes OEL history to wrong remote | Ask user at PA0 to re-init fresh git repo (`rm -rf .git && git init -b main`) or change `origin` |
| Prohibited library accidentally imported (`python-constraint`, `pgmpy.sampling`) | `tests/test_no_forbidden_imports.py` statically scans `delivery/` and allows `pgmpy` only in `delivery/risk/` (excluding `pgmpy.sampling`) |
| Daily CSP instance unsolvable under the literal one-parcel-per-slot model | Adopt Option A wave/trip model, certify feasibility before solving, and report honest `solved_rate`/conflicts; see `docs/csp_feasibility_analysis.md` (PD4/PD11) |
| Rejection sampling hits zero accepted samples on rare evidence | Handle `accepted == 0` gracefully; verify on realistic queries with measurable posterior |
| Risk-aware cost scaling breaks positive-cost invariant | Enforce `risk_lambda >= 0`, $P(\text{delay}) \in [0, 1]$, strictly positive base costs $c \ge 1$ |
| Quick-mode outputs overwrite full report numbers | Preserve D19/PD10 `results/quick/` isolation in `delivery/stamp.py` |
| Report exceeds 8–10 pages (references included) | Follow §11 9.5-page budget; verify compiled Overleaf PDF and `main.docx` page count at P6.3 |

---

## 11. Report outline and page budget (IEEE, 8–10 pages including references)

| Section | Pages |
| --- | ---: |
| Abstract, Introduction, `--project` Instance & OEL API Reuse | 0.9 |
| Task 1: Rival Agent (Minimax/Alpha-Beta, Eval/Tuning, Slip, $\ge 30$ Games) | 1.5 |
| Task 2: Fleet Scheduling (CSP Table `(a)–(f)`, MRV+FC vs Min-Conflicts) | 1.8 |
| Task 3: Delivery Risk (BN DAG, CPTs, Exact + Explaining Away, Rejection Sampling, Risk Route) | 2.0 |
| Task 4: Integrated Control Tower (`C0/C1/C2` $\ge 10$ Days, 4-Tool Dispatcher & Failures) | 1.6 |
| Control Tower Dashboard, Limitations & Half-Page Ethics Discussion | 1.1 |
| Conclusion & References | 0.6 |
| **Total planned** | **9.5** |

---

## 12. Final consistency checklist (run before Lab 15 release)

- [ ] `oel_instance.py` is unmodified and SHA-256 pinned; `--project` output matches committed `instances/<id>/project.json`.
- [ ] The 3 original OEL names/CMS IDs (`513303`, `522356`, `514549`) appear on every plot, table, console banner, dashboard tab, and report caption via `\stampline`; all 4 group members appear in the report author block via `\reportauthors`.
- [ ] `delivery/api.py` `plan(start, goals)` and `cost(a, b)` are called by Tasks 2, 3, and 4.
- [ ] No prohibited solver imports (`networkx` paths, `simpleai`, `aima`, `python-constraint`, `ortools`, `pgmpy.sampling`).
- [ ] Backtracking+MRV+FC, Min-Conflicts, and Rejection Sampling are implemented 100% from scratch.
- [ ] Task 1 ($\ge 30$ games), Task 2 (daily + stress-test), Task 3 ($\ge 2,000$ sim episodes, $\ge 3$ queries incl. explaining away, 1k vs 100k sampling), Task 4 ($\ge 10$ days `C0/C1/C2`, 10 dispatcher requests) are all complete and reported with 95% CIs.
- [ ] Quick-mode outputs (`results/quick/`) never overwrite full-mode outputs (`results/numbers.json`, `report/generated_numbers.tex`).
- [ ] `pytest -q`, `pytest -m slow`, `python run_all.py --quick`, and `report/check_numbers.py` all pass.
- [ ] Report is strictly 8–10 pages in IEEE format including references and half-page ethics section.
- [ ] `CHANGELOG.md` has dedicated milestone entries and commits for all high-level milestones `P0`–`P6`.
