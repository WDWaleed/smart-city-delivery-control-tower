"""Quick-mode contract test for the Task 4 integrated configuration stage (P4.3)."""

from __future__ import annotations

from PIL import Image

from delivery.experiments.stages.stage_task4_integration import run_task4_integration
from delivery.stamp import STAMP, set_quick_mode


def test_task4_integration_quick_stage_writes_stamped_outputs():
    set_quick_mode(True)
    try:
        result = run_task4_integration(quick=True)
    finally:
        set_quick_mode(False)

    assert result["status"] == "COMPLETED"
    assert result["n_days"] == 3
    assert result["n_parcels"] == 12
    assert result["rows"] == 9
    assert result["configs"] == ["C0", "C1", "C2"]
    assert result["risk_route_changed"] is True

    summary = result["summary_df"]
    assert list(summary["Configuration"]) == ["C0", "C1", "C2"]
    for column in (
        "On-Time Rate (mean [95% CI])",
        "Total Route Cost (mean [95% CI])",
        "Rival Interceptions (mean [95% CI])",
    ):
        assert column in summary.columns
        assert all("[" in value for value in summary[column])

    paired = result["paired_df"]
    assert list(paired["Comparison"]) == ["C1 - C0", "C2 - C1", "C2 - C0"]
    assert "On-Time Rate Delta (mean [95% CI])" in paired.columns

    tables = result["tables"]
    for name in ("configurations", "paired_differences", "raw"):
        table = tables[name]
        assert table["md"].exists()
        assert table["csv"].exists()
        assert table["tex"].exists()
        md_text = table["md"].read_text(encoding="utf-8")
        assert STAMP in md_text
        assert table["csv"].read_text(encoding="utf-8").startswith(f"# {STAMP}")
        assert "\\stampline" in table["tex"].read_text(encoding="utf-8")

    png_path, pdf_path = result["figures"]["comparison"]
    assert png_path.exists()
    assert png_path.stat().st_size > 0
    assert pdf_path.exists()
    assert pdf_path.stat().st_size > 0
    with Image.open(png_path) as image:
        assert image.info.get("Author") == STAMP
        assert image.info.get("Comment") == STAMP
