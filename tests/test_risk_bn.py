"""Tests for the pgmpy risk network and exact inference queries (P3.2)."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from delivery.risk.bn import (
    all_query_specs,
    build_bn,
    canonical_query_specs,
    exact_query,
    explaining_away_analysis,
    render_bn_graph,
    run_exact_queries,
)
from delivery.risk.simulator import simulate_episodes
from delivery.stamp import STAMP, set_quick_mode


@pytest.fixture(scope="module")
def dataset():
    return simulate_episodes(n_episodes=6000, seed=2028)


@pytest.fixture(scope="module")
def model(dataset):
    return build_bn(dataset)


def test_bn_is_valid_and_has_six_nodes(model, dataset):
    assert model.check_model()
    assert len(model.nodes()) == 6
    assert set(model.nodes()) == set(dataset.node_names)
    edges = set(model.edges())
    assert ("weather", "congestion") in edges
    assert ("rush_hour", "congestion") in edges
    assert ("public_event", "congestion") in edges
    assert ("congestion", "delay") in edges
    assert ("weather", "delay") in edges
    assert ("driver_fatigue", "delay") in edges


def test_cpds_match_counted_cpt_tables(model, dataset):
    for variable in dataset.topological_order:
        cpd = model.get_cpds(variable)
        assert cpd is not None
        expected = dataset.cpts[variable].probabilities.reshape(
            len(dataset.states(variable)), -1
        )
        actual = np.asarray(cpd.values).reshape(expected.shape)
        np.testing.assert_allclose(actual, expected, atol=1e-12, err_msg=variable)
        assert cpd.variable_card == len(dataset.states(variable))


def test_canonical_queries_return_valid_distributions(model, dataset):
    results = run_exact_queries(model, dataset)
    assert [result.kind for result in results] == [
        "predictive",
        "diagnostic",
        "explaining_away",
    ]
    assert len(canonical_query_specs(dataset)) == 3
    for result in results:
        assert result.variable in dataset.variables
        assert result.query_state in dataset.states(result.variable)
        assert abs(sum(result.probabilities.values()) - 1.0) < 1e-9
        assert all(0.0 <= value <= 1.0 for value in result.probabilities.values())
        assert 0.0 <= result.estimate <= 1.0
        assert result.runtime_s >= 0.0


def test_predictive_query_raises_delay_probability(model, dataset):
    marginal = exact_query(model, dataset, "delay", {}, "Delayed")
    predictive = exact_query(
        model,
        dataset,
        "delay",
        {"weather": "Rain", "rush_hour": "Peak"},
        "Delayed",
    )
    assert predictive.estimate > marginal.estimate


def test_diagnostic_query_raises_congestion_probability(model, dataset):
    marginal = exact_query(model, dataset, "congestion", {}, "High")
    diagnostic = exact_query(
        model,
        dataset,
        "congestion",
        {"delay": "Delayed"},
        "High",
    )
    assert diagnostic.estimate > marginal.estimate


def test_explaining_away_inequality_is_strict(model, dataset):
    analysis = explaining_away_analysis(model, dataset)
    assert analysis.variable == "congestion"
    assert analysis.query_state == "High"
    assert analysis.holds
    assert analysis.delta > 0.0
    assert analysis.baseline.estimate > analysis.conditioned.estimate
    # The conditioned query observes the competing delay cause, so congestion
    # must become less likely than in the baseline query.
    assert analysis.baseline.evidence == {"delay": "Delayed"}
    assert dataset.extra_causes[1] in analysis.conditioned.evidence


def test_all_query_specs_include_baseline_and_conditioned(model, dataset):
    specs = all_query_specs(dataset)
    assert len(specs) == 4
    results = run_exact_queries(model, dataset, specs)
    assert [result.kind for result in results] == [
        "predictive",
        "diagnostic",
        "explaining_away_baseline",
        "explaining_away",
    ]


def test_query_validation_rejects_unknown_variables_and_states(model, dataset):
    with pytest.raises(KeyError):
        exact_query(model, dataset, "unknown", {}, "x")
    with pytest.raises(ValueError):
        exact_query(model, dataset, "delay", {"weather": "Snow"}, "Delayed")
    with pytest.raises(KeyError):
        exact_query(model, dataset, "delay", {"unknown": "x"}, "Delayed")
    with pytest.raises(ValueError):
        exact_query(model, dataset, "delay", {}, "Maybe")


def test_dag_figure_is_stamped(model, dataset):
    set_quick_mode(True)
    try:
        png_path, pdf_path = render_bn_graph(model, dataset, name="test_task3_bn_graph")
    finally:
        set_quick_mode(False)

    assert png_path.exists()
    assert pdf_path.exists()
    assert png_path.stat().st_size > 0
    with Image.open(png_path) as image:
        assert image.info.get("Author") == STAMP
        assert image.info.get("Comment") == STAMP
