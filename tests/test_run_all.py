"""Tests for the one-command reproduction pipeline (M11.1 / P6.1)."""

from __future__ import annotations

from delivery.experiments.stages import (
    PROJECT_STAGES,
    STAGE_ALIASES,
    STAGE_SPECS,
    STAGES,
    SUPPLEMENTARY_STAGES,
)
from run_all import PROJECT_ROOT, run_pipeline


def test_stage_registry_dependency_order():
    """Verifies the nine Semester Project stages are registered topologically."""
    required = {
        "task1_pruning",
        "task1_slip",
        "task1_games",
        "task2_csp",
        "task3_risk",
        "task4_dispatcher",
        "task4_integration",
        "failure",
        "numbers",
    }
    assert required == set(PROJECT_STAGES)
    assert list(STAGES) == list(PROJECT_STAGES)
    assert set(SUPPLEMENTARY_STAGES).isdisjoint(PROJECT_STAGES)
    assert set(SUPPLEMENTARY_STAGES).issubset(STAGE_SPECS)

    seen = set()
    for name in STAGE_SPECS:
        for dep in STAGE_SPECS[name].dependencies:
            assert dep in seen, f"Stage {name} lists dependency {dep} before it runs"
        seen.add(name)


def test_legacy_stage_aliases_resolve_to_project_stages():
    """Historical Part C names remain valid aliases for Task 1 stages."""
    assert STAGE_ALIASES["partC_pruning"] == "task1_pruning"
    assert STAGE_ALIASES["partC_slip"] == "task1_slip"
    assert STAGE_ALIASES["partC_games"] == "task1_games"
    assert STAGE_ALIASES["stage4_pruning_efficiency"] == "task1_pruning"
    assert STAGE_ALIASES["stage5_slip_replanning"] == "task1_slip"
    for alias, target in STAGE_ALIASES.items():
        assert target in STAGE_SPECS, f"Alias {alias} points to unregistered stage {target}"


def test_failure_injection_skips_dependents_only():
    """A failed task stage must not kill unrelated stages, and must skip dependents."""
    manifest = run_pipeline(
        quick=True,
        only="task2_csp,task3_risk,failure,numbers",
        fresh=True,
        inject_failure="task3_risk",
    )
    stages = manifest["stages"]
    assert stages["task2_csp"]["status"] == "COMPLETED"
    assert stages["task3_risk"]["status"] == "FAILED"
    assert stages["failure"]["status"] == "SKIPPED"
    assert "task3_risk" in stages["failure"]["reason"]
    assert stages["numbers"]["status"] == "SKIPPED"
    assert manifest["has_failures"] is True


def test_quick_mode_isolation_does_not_overwrite_full_numbers():
    """Quick mode writes to results/quick/ and leaves official artifacts untouched (D19/PD10)."""
    full_numbers_path = PROJECT_ROOT / "results" / "numbers.json"
    full_manifest_path = PROJECT_ROOT / "results" / "MANIFEST.json"
    numbers_before = full_numbers_path.read_bytes() if full_numbers_path.exists() else None
    manifest_before = full_manifest_path.read_bytes() if full_manifest_path.exists() else None

    manifest = run_pipeline(quick=True, only="task3_risk,numbers", fresh=True)
    assert manifest["run_mode"] == "quick"
    assert manifest["stage_order"] == ["task3_risk", "numbers"]
    assert (PROJECT_ROOT / "results" / "quick" / "numbers.json").exists()
    assert (PROJECT_ROOT / "results" / "quick" / "MANIFEST.json").exists()

    if numbers_before is not None:
        assert full_numbers_path.read_bytes() == numbers_before
    if manifest_before is not None:
        assert full_manifest_path.read_bytes() == manifest_before
