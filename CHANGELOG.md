# Changelog

All notable changes to the **CS-370 Semester Project: Smart City Delivery Control Tower** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- `docs/project_source_audit.md` auditing the Semester Project PDF and `oel_instance.py --project` (SHA-256 hashes recorded).
- `docs/project_decisions.md` seeding `PD1`–`PD10` and PA0 governance decisions.
- `pgmpy` dependency (restricted to `delivery/risk/`, with `pgmpy.sampling` blocked by `tests/test_no_forbidden_imports.py`).
