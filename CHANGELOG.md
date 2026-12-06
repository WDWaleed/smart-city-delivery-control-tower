# Changelog

All notable changes to the **CS-370 Semester Project: Smart City Delivery Control Tower** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- Restored the existing 3-member OEL stamp (`513303`, `522356`, `514549`). The P0.2 four-member change was reverted after PA3 clarification: the group has 4 members, but only the 3 original OEL CMS IDs belong in `STAMP`.
- `config/members.json` is once again the 3-member OEL file; `config/group_members.json` records all 4 members for the report author block only.
- `pytest` no longer mutates tracked artifacts: `export_numbers(write=False)` is used by contract tests, quick mode writes only `results/quick/MANIFEST.json`, and the Stage 1 benchmark test writes to `tmp_path`.

### Changed
- `report/stamp.tex` now defines both `\stampline` (3-member output stamp) and `\reportauthors` (4-member report roster); `report/main.tex` uses `\reportauthors`.
- Added `docs/csp_feasibility_analysis.md` and `PD11` documenting the Option A wave/trip CSP model, replacing the infeasible one-parcel-per-slot interpretation.
- `results/MANIFEST.json` is now generated provenance and git-ignored; full `run_all.py` runs regenerate it.

## [1.1.0] - 2026-12-06 (P1 — OEL Core API & Task 1 Verification)

### Added
- `delivery/api.py` exposes the PD1 public contract: `plan(start, goals, instance=None, cost_map=None, twists=None, constraints=None) -> PlanResult` and `cost(a, b, instance=None, cost_map=None, twists=None) -> float`. `plan()` reuses `DeliveryProblem` + A* with the admissible B2 heuristic; `cost()` returns exact directed shortest-path travel costs from cached reverse-Dijkstra fields.
- `GridWorld(..., cost_map=...)` accepts a validated per-cell traversal-cost override for the risk-aware `c * (1 + lambda * P(delay))` scaling (PD7) while preserving passability, `one_way_streets`, and `fragile_parcel` transition legality.
- `tests/test_api.py` (9 tests) covers canonical parity with `DeliveryProblem` + `astar_search`, directed asymmetry, cost-map scaling/rerouting, fragile legality under a cost override, unreachable `inf`/`FAILED`, input validation, and context/reverse-field caching.
- `tests/test_task1_verification.py` verifies the project city (`432382d9`, `chaser` depth 6, slip `0.23`), the certified baseline `C* = 268` / `L* = 65`, deterministic legal chaser moves, Minimax/Alpha-Beta parity, and the hybrid agent's optimal legal plan.

### Verified
- `pytest -q`: **177 passed, 1 deselected** (slow clean-clone test).
- Task 1 outputs are stamped and complete: `partC_pruning` 210 positions, `partC_slip` 90 games (15 per slip level, 95% CIs), `partC_games` 50 tuned + 50 default games (95% CIs).
- `delivery/api.py` plan on the project city: cost `268.0`, 65 actions; first pairwise `cost()` query ≈ 11 ms, subsequent lookups O(1) from the cached reverse field.

## [0.1.0] - 2026-12-04 (P0 — Bootstrap, Copy Clean-up & Project Instance)

### Added
- `docs/project_source_audit.md` auditing the Semester Project PDF (`79BFD609...`) and `oel_instance.py --project` (`9D7BE454...`).
- `docs/project_decisions.md` documenting `PD1`–`PD11` and PA0/PA1 governance decisions (Lab 15 deadline: `2026-12-18`).
- `pgmpy==1.1.2` dependency in `pyproject.toml` and `requirements.txt` (keeping `numpy==2.5.5` constraint intact).
- `ProjectExtension`, `load_project_instance()`, `load_saved_project_extension()`, `get_canonical_project_instance()`, and `load_instance_cms_ids()` in `delivery/instance.py`, plus `instances/432382d9/project.json`.

### Changed
- `tests/test_no_forbidden_imports.py` updated to forbid `constraint`, `ortools`, `scipy.optimize`, and `pgmpy.sampling`, while permitting `pgmpy` only inside `delivery/risk/`.
- `config/members.json` restored to the 3 original OEL members (`513303`, `522356`, `514549`); `config/run.yaml` freezes the same `instance_cms_ids` to preserve OEL city `432382d9`. All 4 group members are recorded separately in `config/group_members.json`.
- `delivery/stamp.py` restored to the OEL 3-member formatting (`fontsize=8`, bottom margin `0.08`) and extended with a report-only `\reportauthors` roster.
- `delivery/instance.py` `PINNED_SCRIPT_SHA256` updated to `9d7be454581f53712e397f4d517d86d75cecf9b2f51f99af0bc507a7cc2e0784` and `delivery/cli.py instance` updated to display `ProjectExtension` fields.

### Verified
- `pytest tests/test_instance.py tests/test_stamp.py tests/test_no_forbidden_imports.py -q`: 13 passed.
- `python -m delivery.cli instance`: prints full stamped OEL (`432382d9`) + Project Extension (`fleet_size=4`, `vehicle_capacity=4`, `parcels_per_day=60`, `stress_test_parcels=134`, `horizon_slots=8`, `charging_bays=2`, `risk_lambda=1.43`, 3 disruptions).
