# Changelog

All notable changes to the **CS-370 Semester Project: Smart City Delivery Control Tower** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-04 (P0 — Bootstrap, Copy Clean-up & Project Instance)

### Added
- `docs/project_source_audit.md` auditing the Semester Project PDF (`79BFD609...`) and `oel_instance.py --project` (`9D7BE454...`).
- `docs/project_decisions.md` documenting `PD1`–`PD10` and PA0/PA1 governance decisions (Lab 15 deadline: `2026-12-18`).
- `pgmpy==1.1.2` dependency in `pyproject.toml` and `requirements.txt` (keeping `numpy==2.5.5` constraint intact).
- `ProjectExtension`, `load_project_instance()`, `load_saved_project_extension()`, `get_canonical_project_instance()`, and `load_instance_cms_ids()` in `delivery/instance.py`, plus `instances/432382d9/project.json`.

### Changed
- `tests/test_no_forbidden_imports.py` updated to forbid `constraint`, `ortools`, `scipy.optimize`, and `pgmpy.sampling`, while permitting `pgmpy` only inside `delivery/risk/`.
- `config/members.json` updated to all 4 group members (`513303`, `522356`, `514549`, `534666`); `config/run.yaml` freezes `instance_cms_ids` (`513303`, `522356`, `514549`) to preserve OEL city `432382d9`.
- `delivery/stamp.py` bottom figure margin (`0.16`) and font size (`7.5`) adjusted so the 4-member stamp renders cleanly without overlapping axis labels.
- `delivery/instance.py` `PINNED_SCRIPT_SHA256` updated to `9d7be454581f53712e397f4d517d86d75cecf9b2f51f99af0bc507a7cc2e0784` and `delivery/cli.py instance` updated to display `ProjectExtension` fields.

### Verified
- `pytest tests/test_instance.py tests/test_stamp.py tests/test_no_forbidden_imports.py -q`: 13 passed.
- `python -m delivery.cli instance`: prints full stamped OEL (`432382d9`) + Project Extension (`fleet_size=4`, `vehicle_capacity=4`, `parcels_per_day=60`, `stress_test_parcels=134`, `horizon_slots=8`, `charging_bays=2`, `risk_lambda=1.43`, 3 disruptions).
