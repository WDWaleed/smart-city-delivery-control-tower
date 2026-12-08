"""Tests for the stochastic risk simulator and empirical CPT counter (P3.1)."""

from __future__ import annotations

import numpy as np
import pytest

from delivery.risk.simulator import (
    CONGESTION_STATES,
    DELAY_STATES,
    build_variable_specs,
    cause_states,
    cpt_records,
    cpt_summary_records,
    simulate_episodes,
)


@pytest.fixture(scope="module")
def dataset():
    return simulate_episodes(n_episodes=6000, seed=2028)


def test_simulator_is_deterministic_for_fixed_seed():
    first = simulate_episodes(n_episodes=2500, seed=77)
    second = simulate_episodes(n_episodes=2500, seed=77)

    assert first.sample_count == second.sample_count == 2500
    for variable in first.topological_order:
        np.testing.assert_array_equal(first.samples[variable], second.samples[variable])
        np.testing.assert_allclose(
            first.cpts[variable].probabilities,
            second.cpts[variable].probabilities,
        )


def test_simulator_runs_at_least_two_thousand_episodes():
    dataset = simulate_episodes(n_episodes=2000, seed=11)
    assert dataset.sample_count == 2000
    assert len(dataset.samples["delay"]) == 2000
    assert dataset.sample_count >= 2000


def test_default_simulator_sample_count_meets_task_requirement():
    dataset = simulate_episodes(seed=12)
    assert dataset.sample_count >= 2000


def test_every_cpt_row_sums_to_one(dataset):
    for variable, cpt in dataset.cpts.items():
        sums = cpt.probabilities.sum(axis=0)
        np.testing.assert_allclose(sums, np.ones(cpt.n_configs), atol=1e-12, err_msg=variable)
        assert np.all(cpt.probabilities >= 0.0)
        assert np.all(cpt.probabilities <= 1.0)


def test_counts_cover_every_episode_and_state(dataset):
    for variable, cpt in dataset.cpts.items():
        assert int(cpt.counts.sum()) == dataset.sample_count, variable
        assert cpt.counts.shape[0] == len(cpt.states)
        assert cpt.counts.shape[1] == cpt.n_configs
        # Every simulated state code must be inside the declared state space.
        assert int(dataset.samples[variable].min()) >= 0
        assert int(dataset.samples[variable].max()) < len(cpt.states)


def test_root_nodes_have_no_parents_and_conditional_nodes_match_dag(dataset):
    assert dataset.cpts["weather"].parents == ()
    assert dataset.cpts["rush_hour"].parents == ()
    assert dataset.cpts["congestion"].parents == (
        "weather",
        "rush_hour",
        "public_event",
    )
    assert dataset.cpts["delay"].parents == (
        "congestion",
        "weather",
        "driver_fatigue",
    )
    assert dataset.states("congestion") == CONGESTION_STATES
    assert dataset.states("delay") == DELAY_STATES


def test_dynamic_extra_causes_are_mapped_to_semantic_states():
    dataset = simulate_episodes(
        n_episodes=2000,
        seed=13,
        extra_causes=["Roadworks", "Sensor Outage"],
    )
    assert "roadworks" in dataset.node_names
    assert "sensor_outage" in dataset.node_names
    assert dataset.states("roadworks") == ("Absent", "Present")
    assert dataset.states("sensor_outage") == ("Operational", "Outage")

    unknown = simulate_episodes(
        n_episodes=2000,
        seed=14,
        extra_causes=["Mystery Cause", "Another Cause"],
    )
    assert unknown.states("mystery_cause") == ("Absent", "Present")
    assert unknown.states("another_cause") == ("Absent", "Present")
    assert cause_states("public_event") == ("Absent", "Present")


def test_invalid_extra_cause_specification_is_rejected():
    with pytest.raises(ValueError):
        build_variable_specs(["public_event"])
    with pytest.raises(ValueError):
        build_variable_specs(["public_event", "public_event"])
    with pytest.raises(ValueError):
        build_variable_specs(["weather", "driver_fatigue"])


def test_empirical_explaining_away_holds_in_simulated_episodes(dataset):
    delay = dataset.samples["delay"]
    congestion = dataset.samples["congestion"]
    fatigue = dataset.samples["driver_fatigue"]

    baseline = congestion[delay == 1]
    conditioned = congestion[(delay == 1) & (fatigue == 1)]
    assert len(baseline) > 0
    assert len(conditioned) > 0
    p_baseline = float(np.mean(baseline == 1))
    p_conditioned = float(np.mean(conditioned == 1))
    assert p_baseline > p_conditioned


def test_cpt_records_are_complete_and_consistent(dataset):
    records = cpt_records(dataset)
    expected = sum(int(cpt.counts.size) for cpt in dataset.cpts.values())
    assert len(records) == expected
    assert sum(int(row["count"]) for row in records) == dataset.sample_count * len(
        dataset.cpts
    )

    summary = cpt_summary_records(dataset)
    assert len(summary) == 6
    assert {row["variable"] for row in summary} == set(dataset.node_names)
    assert all(row["sample_count"] == dataset.sample_count for row in summary)
    assert all(row["rows"] >= 2 for row in summary)
