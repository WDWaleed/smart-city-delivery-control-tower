"""Clean-clone and determinism reproducibility test (M11.2 / P6.2).

Marked @pytest.mark.slow. Copies the repository to a temporary directory without
.env, creates a fresh virtual environment from the pinned requirements, runs the
Semester Project quick pipeline (`python run_all.py --quick`) twice, and verifies:

- canonical non-timing numbers, manifests, and table rows match between runs;
- the nine project stages run in dependency order; and
- quick mode never mutates tracked official tables, figures, numbers, or report
  macros (D19/PD10 isolation).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent

PROJECT_STAGE_ORDER = [
    "task1_pruning",
    "task1_slip",
    "task1_games",
    "task2_csp",
    "task3_risk",
    "task4_dispatcher",
    "task4_integration",
    "failure",
    "numbers",
]


def _copy_clean_repo(dst: Path) -> None:
    def _ignore(directory: str, names: list[str]) -> set[str]:
        rel = Path(directory).relative_to(PROJECT_ROOT) if Path(directory) != PROJECT_ROOT else Path(".")
        ignored = set()
        for name in names:
            if name in {".venv", ".git", ".pytest_cache", "__pycache__", ".env"}:
                ignored.add(name)
            elif rel == Path("results") and name in {"quick", "cache", "raw", "logs"}:
                ignored.add(name)
        return ignored

    shutil.copytree(PROJECT_ROOT, dst, ignore=_ignore)
    assert not (dst / ".env").exists(), ".env must not be copied to clean-clone test"


def _venv_python(venv_dir: Path) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def _strip_manifest_timing(manifest: dict) -> dict:
    cleaned = dict(manifest)
    cleaned.pop("timestamp", None)
    cleaned.pop("total_duration_seconds", None)
    cleaned.pop("python_version", None)
    cleaned_stages = {}
    for k, v in cleaned.get("stages", {}).items():
        st = dict(v)
        st.pop("duration_seconds", None)
        st.pop("max_speedup", None)  # wall-clock speedup ratio
        cleaned_stages[k] = st
    cleaned["stages"] = cleaned_stages
    return cleaned


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _strip_numbers_timing(numbers: dict) -> dict:
    """Removes runtime/latency measurements while keeping every canonical metric."""
    cleaned = dict(numbers)
    cleaned.pop("timing", None)
    return cleaned


def _official_artifact_snapshot(clone_dir: Path) -> dict[str, str]:
    """Hashes tracked full-mode artifacts that quick mode must never touch."""
    snapshot: dict[str, str] = {}
    for rel in ("results/numbers.json", "report/generated_numbers.tex"):
        path = clone_dir / rel
        if path.exists():
            snapshot[rel] = _sha256(path)
    for pattern in ("results/tables/*", "results/figures/*", "report/figures/*"):
        for path in sorted(clone_dir.glob(pattern)):
            if path.is_file():
                snapshot[str(path.relative_to(clone_dir)).replace("\\", "/")] = _sha256(path)
    return snapshot


TIMING_ONLY_CSVS = {"stage1_world_speedup.csv", "partA_speedup.csv"}
TIMING_COL_SUBSTRINGS = ("runtime", "duration", "latency", "time_s", "time (", "speedup", "loop_ms", "vec_ms")


def _canonical_csv_rows(path_text: str) -> list[dict[str, str]]:
    import csv

    lines = [ln for ln in path_text.splitlines() if not ln.startswith("#")]
    reader = csv.DictReader(lines)
    rows = []
    for row in reader:
        filtered = {
            k: v
            for k, v in row.items()
            if not any(tok in k.lower() for tok in TIMING_COL_SUBSTRINGS)
        }
        rows.append(filtered)
    return rows


@pytest.mark.slow
def test_clean_clone_quick_reproducibility(tmp_path: Path):
    """Two clean Semester Project quick runs reproduce identical non-timing outputs."""
    clone_dir = tmp_path / "clean_repo"
    _copy_clean_repo(clone_dir)
    official_before = _official_artifact_snapshot(clone_dir)

    venv_dir = tmp_path / "clean_venv"
    uv_bin = shutil.which("uv")
    if uv_bin:
        subprocess.run([uv_bin, "venv", str(venv_dir), "--python", sys.executable], check=True)
        py = _venv_python(venv_dir)
        subprocess.run(
            [
                uv_bin,
                "pip",
                "install",
                "--python",
                str(py),
                "-r",
                "requirements.txt",
                "-c",
                "constraints.txt",
            ],
            cwd=str(clone_dir),
            check=True,
        )
    else:
        subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True)
        py = _venv_python(venv_dir)
        subprocess.run(
            [str(py), "-m", "pip", "install", "-r", "requirements.txt", "-c", "constraints.txt"],
            cwd=str(clone_dir),
            check=True,
        )

    env = os.environ.copy()
    env.pop("OPENAI_API_KEY", None)
    env.pop("GROQ_API_KEY", None)
    env["PYTHONHASHSEED"] = "0"

    # Run 1
    subprocess.run(
        [str(py), "run_all.py", "--quick", "--fresh", "--llm-mode", "replay"],
        cwd=str(clone_dir),
        env=env,
        check=True,
    )
    run1_numbers = json.loads((clone_dir / "results" / "quick" / "numbers.json").read_text(encoding="utf-8"))
    run1_manifest = _strip_manifest_timing(
        json.loads((clone_dir / "results" / "quick" / "MANIFEST.json").read_text(encoding="utf-8"))
    )
    run1_tables = {
        p.name: p.read_text(encoding="utf-8")
        for p in sorted((clone_dir / "results" / "quick" / "tables").glob("*.csv"))
    }
    assert _official_artifact_snapshot(clone_dir) == official_before, "Quick run 1 mutated official artifacts"

    # Run 2
    subprocess.run(
        [str(py), "run_all.py", "--quick", "--fresh", "--llm-mode", "replay"],
        cwd=str(clone_dir),
        env=env,
        check=True,
    )
    run2_numbers = json.loads((clone_dir / "results" / "quick" / "numbers.json").read_text(encoding="utf-8"))
    run2_manifest = _strip_manifest_timing(
        json.loads((clone_dir / "results" / "quick" / "MANIFEST.json").read_text(encoding="utf-8"))
    )
    run2_tables = {
        p.name: p.read_text(encoding="utf-8")
        for p in sorted((clone_dir / "results" / "quick" / "tables").glob("*.csv"))
    }
    assert _official_artifact_snapshot(clone_dir) == official_before, "Quick run 2 mutated official artifacts"

    # The project pipeline runs all nine stages in dependency order.
    assert run1_manifest["run_mode"] == "quick"
    assert run1_manifest["stage_order"] == PROJECT_STAGE_ORDER
    assert run1_numbers["mode"] == "quick"
    for key in (
        "task1_pruning",
        "task1_slip",
        "task1_games",
        "task2_csp",
        "task3_risk",
        "task4_dispatcher",
        "task4_integration",
        "failure_analysis",
    ):
        assert key in run1_numbers["completeness"]

    assert _strip_numbers_timing(run1_numbers) == _strip_numbers_timing(run2_numbers)
    assert run1_manifest["stages"] == run2_manifest["stages"]
    assert run1_tables.keys() == run2_tables.keys()

    # Compare non-timing CSV content directly between run1 and run2.
    for name in run1_tables:
        if name in TIMING_ONLY_CSVS:
            continue
        assert _canonical_csv_rows(run1_tables[name]) == _canonical_csv_rows(run2_tables[name]), (
            f"Non-deterministic non-timing CSV output in {name}"
        )
