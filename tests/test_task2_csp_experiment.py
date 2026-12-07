"""Quick-mode contract test for the Task 2 CSP experiment stage (P2.4)."""

from __future__ import annotations

from PIL import Image

from delivery.experiments.stages.stage_task2_csp import run_task2_csp_experiment
from delivery.stamp import STAMP, set_quick_mode


def test_task2_quick_stage_writes_stamped_table_and_figure():
    set_quick_mode(True)
    try:
        result = run_task2_csp_experiment(quick=True)
    finally:
        set_quick_mode(False)

    assert result["status"] == "COMPLETED"
    assert result["n_scenarios"] == 4
    assert result["rows"] == 8

    tables = result["tables"]
    md_text = tables["md"].read_text(encoding="utf-8")
    csv_text = tables["csv"].read_text(encoding="utf-8")
    tex_text = tables["tex"].read_text(encoding="utf-8")
    assert STAMP in md_text
    assert "CI" in md_text
    assert "Backtracking+MRV+FC" in md_text
    assert "Min-Conflicts" in md_text
    assert csv_text.startswith(f"# {STAMP}")
    assert "\\stampline" in tex_text

    figure = result["figure_png"]
    assert figure.exists()
    assert figure.stat().st_size > 0
    with Image.open(figure) as image:
        assert image.info.get("Author") == STAMP
        assert image.info.get("Comment") == STAMP

    raw = result["raw_df"]
    assert set(raw["size_class"]) == {"daily", "stress"}
    assert set(raw["solver"]) == {"Backtracking+MRV+FC", "Min-Conflicts"}
    assert raw["solved"].all()
