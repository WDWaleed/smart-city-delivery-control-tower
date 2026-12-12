"""Stamp coverage across every generated table, figure, and UI screenshot (P6.1).

Every table must carry the 3-member group stamp in CSV/Markdown/LaTeX form.
Every generated matplotlib figure must embed the stamp in its PNG metadata.
The seven P5.2 Control Tower screenshots are manual captures whose stamp is
rendered inside the page; they are verified against the manual checklist.
"""

from pathlib import Path

from PIL import Image

from delivery.stamp import STAMP

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TABLES_DIR = PROJECT_ROOT / "results" / "tables"
FIGURES_DIR = PROJECT_ROOT / "results" / "figures"
REPORT_FIGURES_DIR = PROJECT_ROOT / "report" / "figures"
UI_CHECKLIST = PROJECT_ROOT / "docs" / "project_ui_manual_test.md"

PROJECT_TABLES = (
    "partC_pruning.csv",
    "partC_slip.csv",
    "partC_games.csv",
    "task2_csp_comparison.csv",
    "task3_cpt_summary.csv",
    "task3_query_comparison.csv",
    "task3_explaining_away.csv",
    "task3_route_change.csv",
    "task4_dispatcher_summary.csv",
    "task4_configurations.csv",
    "task4_paired_differences.csv",
    "task4_raw.csv",
    "failure_analysis.csv",
)

PROJECT_FIGURES = (
    "partC_pruning_curves.png",
    "partC_slip_analysis.png",
    "partC_tuning_comparison.png",
    "task2_csp_scaling.png",
    "task3_bn_graph.png",
    "task3_risk_route_change.png",
    "task3_sampling_vs_exact.png",
    "task4_comparison.png",
    "task4_dispatcher_validation.png",
)

UI_SCREENSHOTS = (
    "ui_map_routing.png",
    "ui_map_risk_overlay.png",
    "ui_fleet_schedule.png",
    "ui_delivery_risk.png",
    "ui_rival_arena.png",
    "ui_llm_dispatcher.png",
    "ui_disruption_reschedule.png",
)


def test_project_tables_are_stamped():
    for name in PROJECT_TABLES:
        assert (TABLES_DIR / name).exists(), f"Missing project table {name}"
    for path in sorted(TABLES_DIR.glob("*.csv")):
        first_line = path.read_text(encoding="utf-8").splitlines()[0].strip()
        assert first_line == f"# {STAMP}", f"Missing CSV stamp in {path.name}"
    for path in sorted(TABLES_DIR.glob("*.md")):
        assert STAMP in path.read_text(encoding="utf-8"), f"Missing Markdown stamp in {path.name}"
    for path in sorted(TABLES_DIR.glob("*.tex")):
        assert "\\stampline" in path.read_text(encoding="utf-8"), f"Missing LaTeX stamp in {path.name}"


def test_generated_figures_embed_stamp_metadata():
    for name in PROJECT_FIGURES:
        assert (FIGURES_DIR / name).exists(), f"Missing project figure {name}"
    for path in sorted(FIGURES_DIR.glob("*.png")):
        with Image.open(path) as image:
            assert image.info.get("Author") == STAMP, f"Missing Author stamp in {path.name}"
            assert image.info.get("Comment") == STAMP, f"Missing Comment stamp in {path.name}"

    # Report copies of generated figures keep the same embedded metadata.
    for path in sorted(REPORT_FIGURES_DIR.glob("*.png")):
        if path.name.startswith("ui_"):
            continue
        with Image.open(path) as image:
            assert image.info.get("Author") == STAMP, f"Missing Author stamp in report/{path.name}"
            assert image.info.get("Comment") == STAMP, f"Missing Comment stamp in report/{path.name}"


def test_ui_screenshots_and_manual_checklist_are_stamped():
    for name in UI_SCREENSHOTS:
        path = REPORT_FIGURES_DIR / name
        assert path.exists(), f"Missing UI screenshot {name}"
        assert path.stat().st_size > 0, f"Empty UI screenshot {name}"
    assert UI_CHECKLIST.exists(), "Missing P5.2 UI manual checklist"
    assert STAMP in UI_CHECKLIST.read_text(encoding="utf-8")
