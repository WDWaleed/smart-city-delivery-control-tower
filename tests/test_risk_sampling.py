"""Tests for from-scratch rejection sampling (P3.3)."""

from __future__ import annotations

import numpy as np
import pytest

from delivery.risk.bn import build_bn, canonical_query_specs, run_exact_queries
from delivery.risk.sampling import (
    STATUS_OK,
    STATUS_ZERO_ACCEPTED,
    compare_rejection_to_exact,
    rejection_convergence,
    rejection_sampling,
    rejection_sampling_for_query,
    sample_prior,
)
from delivery.risk.simulator import simulate_episodes


@pytest.fixture(scope="module")
def dataset():
    return simulate_episodes(n_episodes=6000, seed=2028)


@pytest.fixture(scope="module")
def model(dataset):
    return build_bn(dataset)


@pytest.fixture(scope="module")
def exact_results(model, dataset):
    return run_exact_queries(model, dataset)


def test_topological_prior_sampling_has_correct_shape_and_states(dataset):
    samples = sample_prior(dataset, n_samples=5000, seed=3)
    assert set(samples) == set(dataset.node_names)
    for variable, codes in samples.items():
        assert len(codes) == 5000
        assert int(codes.min()) >= 0
        assert int(codes.max()) < len(dataset.states(variable))


def test_rejection_sampling_converges_at_100k_for_all_queries(
    dataset, exact_results
):
    specs = canonical_query_specs(dataset)
    assert len(specs) == len(exact_results) == 3

    for spec, exact in zip(specs, exact_results):
        small = rejection_sampling_for_query(
            dataset,
            spec,
            n_samples=1000,
            seed=0,
            exact_probability=exact.estimate,
        )
        large = rejection_sampling_for_query(
            dataset,
            spec,
            n_samples=100_000,
            seed=1000,
            exact_probability=exact.estimate,
        )

        assert small.status == STATUS_OK
        assert large.status == STATUS_OK
        assert large.abs_error_vs_exact < 0.01
        assert large.abs_error_vs_exact < small.abs_error_vs_exact
        assert large.accepted_count > small.accepted_count
        assert 0.0 <= large.acceptance_rate <= 1.0
        assert large.accepted_count == round(large.acceptance_rate * large.n_samples)
        assert abs(sum(large.probabilities.values()) - 1.0) < 1e-9


def test_rejection_sampling_is_deterministic_for_fixed_seed(dataset, exact_results):
    spec = canonical_query_specs(dataset)[2]
    first = rejection_sampling_for_query(
        dataset, spec, n_samples=20_000, seed=42, exact_probability=exact_results[2].estimate
    )
    second = rejection_sampling_for_query(
        dataset, spec, n_samples=20_000, seed=42, exact_probability=exact_results[2].estimate
    )
    assert first.estimate == second.estimate
    assert first.accepted_count == second.accepted_count
    assert first.probabilities == second.probabilities


def test_zero_accepted_is_reported_without_crashing():
    dataset = simulate_episodes(n_episodes=500, seed=1)
    # Force Storm to have zero prior mass; the predictive query observes Storm.
    dataset.cpts["weather"].probabilities[:, 0] = np.array([1.0, 0.0, 0.0])
    result = rejection_sampling(
        dataset,
        variable="delay",
        evidence={"weather": "Storm"},
        query_state="Delayed",
        n_samples=200,
        seed=7,
        exact_probability=0.5,
    )
    assert result.status == STATUS_ZERO_ACCEPTED
    assert result.accepted_count == 0
    assert result.acceptance_rate == 0.0
    assert np.isnan(result.estimate)
    assert np.isnan(result.abs_error_vs_exact)
    assert all(np.isnan(value) for value in result.probabilities.values())


def test_query_validation_rejects_unknown_evidence(dataset):
    with pytest.raises(KeyError):
        rejection_sampling(dataset, "delay", {"unknown": "x"}, "Delayed", n_samples=10)
    with pytest.raises(ValueError):
        rejection_sampling(dataset, "delay", {"weather": "Snow"}, "Delayed", n_samples=10)
    with pytest.raises(ValueError):
        rejection_sampling(dataset, "delay", {}, "Maybe", n_samples=10)
    with pytest.raises(ValueError):
        rejection_sampling(dataset, "delay", {}, "Delayed", n_samples=0)


def test_comparison_helpers_align_specs_and_exact_results(dataset, exact_results):
    specs = canonical_query_specs(dataset)
    compared = compare_rejection_to_exact(
        dataset,
        specs,
        exact_results,
        n_samples=1000,
        seed_base=0,
    )
    assert len(compared) == 3
    assert all(result.n_samples == 1000 for result in compared)
    assert all(result.abs_error_vs_exact >= 0.0 for result in compared)

    convergence = rejection_convergence(
        dataset,
        specs[0],
        exact_results[0].estimate,
        sample_sizes=(1000, 10_000, 100_000),
        seed=0,
    )
    assert [result.n_samples for result in convergence] == [1000, 10_000, 100_000]
    assert all(result.status == STATUS_OK for result in convergence)
