"""Quick-mode contract test for the Task 3 risk experiment stage (P3.4)."""

from __future__ import annotations

from PIL import Image

from delivery.experiments.stages.stage_task3_risk import run_task3_risk_experiment
from delivery.stamp import STAMP, set_quick_mode


def test_task3_quick_stage_writes_stamped_tables_and_figures():
    set_quick_mode(True)
    try:
        result = run_task3_risk_experiment(quick=True)
    finally:
        set_quick_mode(False)

    assert result["status"] == "COMPLETED"
    assert result["sample_count"] >= 2000
    assert result["model_nodes"] >= 6
    assert result["rows"] == 3

    query_df = result["query_df"]
    assert list(query_df["Kind"]) == [
        "predictive",
        "diagnostic",
        "explaining_away",
    ]
    assert "Exact" in query_df.columns
    assert "Rejection N=1,000" in query_df.columns
    assert "Rejection N=100,000" in query_df.columns
    assert "Abs Error N=100,000" in query_df.columns
    assert (query_df["Abs Error N=100,000"].astype(float) < 0.05).all()

    explaining_away = result["explaining_away"]
    assert explaining_away.holds
    assert explaining_away.delta > 0.0
    assert (
        explaining_away.baseline.estimate > explaining_away.conditioned.estimate
    )

    route_demo = result["route_demo"]
    assert route_demo.changed
    assert route_demo.baseline_plan.success
    assert route_demo.risk_plan.success
    assert route_demo.baseline_plan.cost > 0.0
    assert route_demo.risk_plan.cost > 0.0
    assert route_demo.new_cells
    assert route_demo.removed_cells

    overlay = result["overlay"]
    assert overlay.risk_lambda > 0.0
    assert 0.0 <= overlay.background_probability <= 1.0
    assert all(
        0.0 <= probability <= 1.0
        for probability in overlay.corridor_probabilities.values()
    )
    assert overlay.corridor_probabilities[result["corridor"].name] > (
        overlay.background_probability
    )

    tables = result["tables"]
    for name in (
        "cpt_summary",
        "cpt_details",
        "query_comparison",
        "explaining_away",
        "route_change",
    ):
        table = tables[name]
        assert table["md"].exists()
        assert table["csv"].exists()
        assert table["tex"].exists()
        md_text = table["md"].read_text(encoding="utf-8")
        assert STAMP in md_text
        assert table["csv"].read_text(encoding="utf-8").startswith(f"# {STAMP}")
        assert "\\stampline" in table["tex"].read_text(encoding="utf-8")

    assert "Explaining" in tables["explaining_away"]["md"].read_text(encoding="utf-8")
    assert "Route Changed" in tables["route_change"]["md"].read_text(encoding="utf-8")

    for name in ("bn_graph", "sampling_vs_exact", "route_change"):
        png_path, pdf_path = result["figures"][name]
        assert png_path.exists()
        assert png_path.stat().st_size > 0
        assert pdf_path.exists()
        assert pdf_path.stat().st_size > 0
        with Image.open(png_path) as image:
            assert image.info.get("Author") == STAMP
            assert image.info.get("Comment") == STAMP
