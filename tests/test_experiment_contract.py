"""Experiment Contract Verification Tests (§6.1, M9.3 / P6.1).

Verifies:
- Full-mode sample sizes for all four Semester Project tasks
- Task 1: >=200 pruning positions, 15 slip scenarios, >=30 games
- Task 2: 10 daily + 10 stress instances, both solvers
- Task 3: >=2,000 CPT episodes, 3 exact queries, route-change table
- Task 4: 10 dispatcher requests and >=10 integrated days for C0/C1/C2
- Summary tables contain CI columns and the group stamp
- results/numbers.json and report/generated_numbers.tex are present and consistent
- Provenance links point to existing files
"""

import json
from pathlib import Path

from delivery.experiments.numbers import PROJECT_ROOT, export_numbers
from delivery.stamp import STAMP, set_quick_mode

TABLES_DIR = PROJECT_ROOT / "results" / "tables"


def test_experiment_contract_and_numbers_export():
    # Tests must be read-only with respect to tracked result/report artifacts.
    set_quick_mode(False)
    numbers_path = PROJECT_ROOT / "results" / "numbers.json"
    tex_path = PROJECT_ROOT / "report" / "generated_numbers.tex"
    numbers_before = numbers_path.read_bytes()
    tex_before = tex_path.read_bytes()

    payload = export_numbers(write=False)

    assert numbers_path.read_bytes() == numbers_before
    assert tex_path.read_bytes() == tex_before

    # 1. Completeness checks for full mode
    comp = payload["completeness"]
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
        assert comp[key] is True, f"Project stage {key} is incomplete"

    # 2. Sample-size contracts
    full = payload["full"]
    assert full["task1_pruning_positions"] >= 200
    assert full["task1_slip_scenarios"] >= 15
    assert full["task1_games_count"] >= 30
    assert full["task2_daily_instances"] >= 10
    assert full["task2_stress_instances"] >= 10
    assert full["task3_episodes"] >= 2000
    assert full["task3_queries"] >= 3
    assert full["task4_dispatcher_requests"] == 10
    assert full["task4_integration_days"] >= 10
    assert full["task4_integration_configs"] == 3

    # 3. Provenance files exist
    for key, rel_path in payload["provenance"].items():
        assert (PROJECT_ROOT / rel_path).exists(), f"Missing provenance file for {key}: {rel_path}"

    # 4. Summary tables contain the group stamp and, where applicable, CI columns
    stamped_tables = [
        "partC_pruning.md",
        "partC_slip.md",
        "partC_games.md",
        "task2_csp_comparison.md",
        "task3_cpt_summary.md",
        "task3_query_comparison.md",
        "task4_dispatcher_summary.md",
        "task4_configurations.md",
        "failure_analysis.md",
    ]
    for tbl_name in stamped_tables:
        p = TABLES_DIR / tbl_name
        assert p.exists(), f"Missing table {tbl_name}"
        txt = p.read_text(encoding="utf-8")
        assert STAMP in txt, f"Missing group stamp in {tbl_name}"

    for tbl_name in (
        "partC_pruning.md",
        "partC_slip.md",
        "partC_games.md",
        "task2_csp_comparison.md",
        "task4_dispatcher_summary.md",
        "task4_configurations.md",
    ):
        txt = (TABLES_DIR / tbl_name).read_text(encoding="utf-8")
        assert ("CI" in txt) or ("Confidence Interval" in txt), f"Missing CI column in {tbl_name}"

    # 5. Committed numbers.json and generated_numbers.tex are consistent
    assert numbers_path.exists()
    saved_numbers = json.loads(numbers_path.read_text(encoding="utf-8"))
    assert saved_numbers["mode"] == "full"
    assert saved_numbers["stamp"] == STAMP
    assert saved_numbers["completeness"]["task2_csp"] is True
    assert saved_numbers["full"]["task3_episodes"] >= 2000

    assert tex_path.exists()
    tex_txt = tex_path.read_text(encoding="utf-8")
    assert "\\newcommand{" in tex_txt
    assert STAMP in tex_txt
    for macro in (
        "numTaskOneGamesCount",
        "numTaskTwoDailyInstances",
        "numTaskThreeEpisodes",
        "numTaskFourIntegrationDays",
    ):
        assert f"\\{macro}" in tex_txt, f"Missing generated macro {macro}"
