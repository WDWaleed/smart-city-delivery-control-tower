"""Stochastic delivery-risk episode simulator and CPT counter (P3.1).

The simulator models the six-node risk network required by Task 3:

``weather`` -> ``congestion``; ``rush_hour`` -> ``congestion``; the first
project extra cause -> ``congestion``; ``congestion`` + ``weather`` + the
second project extra cause -> ``delay``.

The two extra causes are read dynamically from
``ProjectExtension.bn_extra_causes`` (the canonical project uses
``public_event`` and ``driver_fatigue``).  Known causes get semantically
meaningful states; unknown causes fall back to a binary ``Absent`` / ``Present``
mapping.

Episodes are sampled with an explicit :class:`numpy.random.Generator`.  Every
CPT is estimated by empirical counting.  Laplace smoothing ``alpha=1`` is
applied only to rows that contain an unobserved cell, so fully observed rows
remain exact empirical frequencies.  The dataset is the single source of truth
used by the pgmpy network, the from-scratch rejection sampler, and the
risk-aware cost overlay.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np

WEATHER_STATES: Tuple[str, ...] = ("Clear", "Rain", "Storm")
RUSH_HOUR_STATES: Tuple[str, ...] = ("OffPeak", "Peak")
CONGESTION_STATES: Tuple[str, ...] = ("Low", "High")
DELAY_STATES: Tuple[str, ...] = ("OnTime", "Delayed")

# Semantic states for the cause names emitted by oel_instance.py.  The names are
# normalised (lowercase, underscores) before lookup, so a project file that uses
# "Driver Fatigue" still maps to the same node.
CAUSE_STATE_LIBRARY: Dict[str, Tuple[str, ...]] = {
    "public_event": ("Absent", "Present"),
    "driver_fatigue": ("Rested", "Tired"),
    "roadworks": ("Absent", "Present"),
    "vehicle_condition": ("Good", "Poor"),
    "sensor_outage": ("Operational", "Outage"),
}
DEFAULT_CAUSE_STATES: Tuple[str, ...] = ("Absent", "Present")

# Ground-truth generating probabilities.  These are simulator parameters, not
# CPT values: the BN CPTs are estimated from the sampled episodes.
WEATHER_PRIOR = np.array([0.55, 0.30, 0.15], dtype=np.float64)
RUSH_HOUR_PRIOR = np.array([0.62, 0.38], dtype=np.float64)
CAUSE_PRIOR = np.array([0.78, 0.22], dtype=np.float64)

CONGESTION_BIAS = -1.15
CONGESTION_WEATHER_WEIGHTS = (0.0, 0.95, 1.75)
CONGESTION_RUSH_WEIGHT = 1.15
CONGESTION_CAUSE_WEIGHT = 0.95

DELAY_BIAS = -2.05
DELAY_CONGESTION_WEIGHT = 1.65
DELAY_WEATHER_WEIGHTS = (0.0, 0.55, 1.05)
DELAY_CAUSE_WEIGHT = 1.25


def _sigmoid(value: np.ndarray | float) -> np.ndarray | float:
    """Numerically stable logistic function."""
    arr = np.asarray(value, dtype=np.float64)
    out = np.empty_like(arr)
    positive = arr >= 0
    out[positive] = 1.0 / (1.0 + np.exp(-arr[positive]))
    exp_value = np.exp(arr[~positive])
    out[~positive] = exp_value / (1.0 + exp_value)
    return float(out) if out.ndim == 0 else out


def congestion_probability(weather: int, rush_hour: int, cause1: int) -> float:
    """Returns the simulator's true ``P(Congestion=High | parents)``."""
    logit = (
        CONGESTION_BIAS
        + CONGESTION_WEATHER_WEIGHTS[int(weather)]
        + CONGESTION_RUSH_WEIGHT * int(rush_hour)
        + CONGESTION_CAUSE_WEIGHT * int(cause1)
    )
    return float(_sigmoid(logit))


def delay_probability(congestion: int, weather: int, cause2: int) -> float:
    """Returns the simulator's true ``P(Delay=Delayed | parents)``."""
    logit = (
        DELAY_BIAS
        + DELAY_CONGESTION_WEIGHT * int(congestion)
        + DELAY_WEATHER_WEIGHTS[int(weather)]
        + DELAY_CAUSE_WEIGHT * int(cause2)
    )
    return float(_sigmoid(logit))


def normalise_cause_name(name: str) -> str:
    """Normalises a project cause name to a stable node identifier."""
    return str(name).strip().lower().replace("-", "_").replace(" ", "_")


def cause_states(name: str) -> Tuple[str, ...]:
    """Returns the discrete states for a project extra cause."""
    return CAUSE_STATE_LIBRARY.get(normalise_cause_name(name), DEFAULT_CAUSE_STATES)


@dataclass(frozen=True)
class VariableSpec:
    """A node in the risk network with its state space and parents."""

    name: str
    states: Tuple[str, ...]
    parents: Tuple[str, ...] = ()


@dataclass
class CPTTable:
    """A counted conditional probability table for one node.

    ``counts`` and ``probabilities`` have shape ``(len(states), n_configs)``.
    Columns follow ``itertools.product`` order over the parent state spaces
    (the last parent varies fastest), which is also the column order expected
    by :class:`pgmpy.factors.discrete.TabularCPD`.
    """

    variable: str
    states: Tuple[str, ...]
    parents: Tuple[str, ...]
    parent_states: Tuple[Tuple[str, ...], ...]
    configs: Tuple[Tuple[str, ...], ...]
    counts: np.ndarray
    probabilities: np.ndarray
    alpha: float
    smoothed_rows: Tuple[int, ...]

    @property
    def n_configs(self) -> int:
        return len(self.configs)

    def config_index(self, parent_state: Mapping[str, str]) -> int:
        """Returns the column index for a parent assignment."""
        key = tuple(parent_state[parent] for parent in self.parents)
        for index, config in enumerate(self.configs):
            if config == key:
                return index
        raise KeyError(f"Unknown parent configuration {key!r} for {self.variable!r}")

    def probability(self, state: str, parent_state: Mapping[str, str]) -> float:
        """Returns one CPT entry."""
        state_index = self.states.index(state)
        return float(self.probabilities[state_index, self.config_index(parent_state)])


@dataclass
class RiskDataset:
    """Simulated episodes plus every counted CPT."""

    variables: Dict[str, VariableSpec]
    cpts: Dict[str, CPTTable]
    samples: Dict[str, np.ndarray]
    sample_count: int
    seed: int
    extra_causes: Tuple[str, ...]
    alpha: float

    @property
    def topological_order(self) -> Tuple[str, ...]:
        """Returns node names in insertion (topological) order."""
        return tuple(self.variables.keys())

    @property
    def node_names(self) -> Tuple[str, ...]:
        return tuple(self.variables.keys())

    def states(self, variable: str) -> Tuple[str, ...]:
        return self.variables[variable].states

    def sample_column(self, variable: str) -> np.ndarray:
        return self.samples[variable]


def build_variable_specs(extra_causes: Sequence[str]) -> Dict[str, VariableSpec]:
    """Builds the six-node DAG specification for the supplied extra causes."""
    if len(extra_causes) != 2:
        raise ValueError(
            "Task 3 requires exactly two bn_extra_causes; "
            f"got {len(extra_causes)}: {list(extra_causes)!r}"
        )
    cause1 = normalise_cause_name(extra_causes[0])
    cause2 = normalise_cause_name(extra_causes[1])
    if cause1 == cause2:
        raise ValueError(f"bn_extra_causes must be distinct, got {cause1!r} twice")
    reserved = {"weather", "rush_hour", "congestion", "delay"}
    if cause1 in reserved or cause2 in reserved:
        raise ValueError(
            f"bn_extra_causes collide with reserved node names: {cause1!r}, {cause2!r}"
        )

    specs = {
        "weather": VariableSpec("weather", WEATHER_STATES),
        "rush_hour": VariableSpec("rush_hour", RUSH_HOUR_STATES),
        cause1: VariableSpec(cause1, cause_states(cause1)),
        cause2: VariableSpec(cause2, cause_states(cause2)),
        "congestion": VariableSpec(
            "congestion",
            CONGESTION_STATES,
            parents=("weather", "rush_hour", cause1),
        ),
        "delay": VariableSpec(
            "delay",
            DELAY_STATES,
            parents=("congestion", "weather", cause2),
        ),
    }
    return specs


def _draw_codes(
    rng: np.random.Generator,
    probabilities: np.ndarray,
    size: int,
) -> np.ndarray:
    """Draws discrete state indices from a normalised probability vector."""
    probs = np.asarray(probabilities, dtype=np.float64)
    if probs.ndim != 1 or size < 0:
        raise ValueError("probabilities must be one-dimensional and size non-negative")
    if not np.isclose(float(probs.sum()), 1.0, atol=1e-9):
        raise ValueError(f"probabilities must sum to 1, got {probs.sum()!r}")
    uniforms = rng.random(size)
    cumulative = np.cumsum(probs)
    cumulative[-1] = 1.0
    codes = np.searchsorted(cumulative, uniforms, side="right")
    return np.clip(codes, 0, len(probs) - 1).astype(np.int64)


def _config_indices(
    parent_codes: Sequence[np.ndarray],
    parent_cardinalities: Sequence[int],
) -> np.ndarray:
    """Maps parent state-code arrays to flattened configuration indices."""
    if not parent_codes:
        return np.zeros(0, dtype=np.int64)
    indices = np.zeros(len(parent_codes[0]), dtype=np.int64)
    stride = 1
    for codes, cardinality in zip(reversed(parent_codes), reversed(parent_cardinalities)):
        indices += codes.astype(np.int64) * stride
        stride *= int(cardinality)
    return indices


def _normalise_counts(
    counts: np.ndarray,
    alpha: float,
) -> Tuple[np.ndarray, Tuple[int, ...]]:
    """Normalises count columns, smoothing only rows with unobserved cells."""
    if alpha <= 0:
        raise ValueError("alpha must be strictly positive")
    probabilities = np.zeros_like(counts, dtype=np.float64)
    smoothed_rows: List[int] = []
    for column in range(counts.shape[1]):
        values = counts[:, column].astype(np.float64)
        if values.sum() <= 0:
            values = np.full(counts.shape[0], alpha, dtype=np.float64)
            smoothed_rows.append(column)
        elif np.any(values == 0):
            values = values + alpha
            smoothed_rows.append(column)
        probabilities[:, column] = values / values.sum()
    return probabilities, tuple(smoothed_rows)


def estimate_cpts(
    samples: Mapping[str, np.ndarray],
    specs: Mapping[str, VariableSpec],
    alpha: float = 1.0,
) -> Dict[str, CPTTable]:
    """Counts every CPT from simulated state codes."""
    if not samples:
        raise ValueError("samples must not be empty")
    lengths = {len(np.asarray(values)) for values in samples.values()}
    if len(lengths) != 1:
        raise ValueError(f"all sample columns must have the same length, got {lengths!r}")
    n_samples = lengths.pop()
    if n_samples <= 0:
        raise ValueError("at least one episode is required")

    tables: Dict[str, CPTTable] = {}
    for name, spec in specs.items():
        if name not in samples:
            raise KeyError(f"missing sample column for {name!r}")
        codes = np.asarray(samples[name], dtype=np.int64)
        if codes.min() < 0 or codes.max() >= len(spec.states):
            raise ValueError(f"sample codes for {name!r} are outside its state space")

        parent_codes = [np.asarray(samples[parent], dtype=np.int64) for parent in spec.parents]
        parent_cardinalities = [len(specs[parent].states) for parent in spec.parents]
        if spec.parents:
            config_indices = _config_indices(parent_codes, parent_cardinalities)
        else:
            config_indices = np.zeros(n_samples, dtype=np.int64)

        configs = tuple(
            product(*(specs[parent].states for parent in spec.parents))
        ) if spec.parents else ((),)
        counts = np.zeros((len(spec.states), len(configs)), dtype=np.int64)
        np.add.at(counts, (codes, config_indices), 1)
        probabilities, smoothed_rows = _normalise_counts(counts, alpha=alpha)

        tables[name] = CPTTable(
            variable=name,
            states=spec.states,
            parents=spec.parents,
            parent_states=tuple(specs[parent].states for parent in spec.parents),
            configs=configs,
            counts=counts,
            probabilities=probabilities,
            alpha=float(alpha),
            smoothed_rows=smoothed_rows,
        )
    return tables


def simulate_episodes(
    n_episodes: int = 6000,
    seed: int = 2028,
    extra_causes: Optional[Sequence[str]] = None,
    alpha: float = 1.0,
) -> RiskDataset:
    """Simulates delivery-risk episodes and returns the counted CPT dataset.

    Args:
        n_episodes: Number of episodes; Task 3 requires at least 2,000.
        seed: Explicit seed for the single ``np.random.Generator`` stream.
        extra_causes: The two project causes; defaults to the canonical
            ``public_event`` / ``driver_fatigue`` pair.
        alpha: Laplace smoothing applied only to rows with zero-count cells.
    """
    n_episodes = int(n_episodes)
    if n_episodes < 1:
        raise ValueError("n_episodes must be at least 1")
    causes = tuple(extra_causes or ("public_event", "driver_fatigue"))
    specs = build_variable_specs(causes)
    cause1 = normalise_cause_name(causes[0])
    cause2 = normalise_cause_name(causes[1])

    rng = np.random.default_rng(int(seed))
    weather = _draw_codes(rng, WEATHER_PRIOR, n_episodes)
    rush_hour = _draw_codes(rng, RUSH_HOUR_PRIOR, n_episodes)
    cause1_codes = _draw_codes(rng, CAUSE_PRIOR, n_episodes)
    cause2_codes = _draw_codes(rng, CAUSE_PRIOR, n_episodes)

    congestion_logits = (
        CONGESTION_BIAS
        + np.asarray(CONGESTION_WEATHER_WEIGHTS)[weather]
        + CONGESTION_RUSH_WEIGHT * rush_hour
        + CONGESTION_CAUSE_WEIGHT * cause1_codes
    )
    congestion_probs = np.asarray(_sigmoid(congestion_logits), dtype=np.float64)
    congestion = (rng.random(n_episodes) < congestion_probs).astype(np.int64)

    delay_logits = (
        DELAY_BIAS
        + DELAY_CONGESTION_WEIGHT * congestion
        + np.asarray(DELAY_WEATHER_WEIGHTS)[weather]
        + DELAY_CAUSE_WEIGHT * cause2_codes
    )
    delay_probs = np.asarray(_sigmoid(delay_logits), dtype=np.float64)
    delay = (rng.random(n_episodes) < delay_probs).astype(np.int64)

    samples = {
        "weather": weather,
        "rush_hour": rush_hour,
        cause1: cause1_codes,
        cause2: cause2_codes,
        "congestion": congestion,
        "delay": delay,
    }
    tables = estimate_cpts(samples, specs, alpha=alpha)
    return RiskDataset(
        variables=specs,
        cpts=tables,
        samples=samples,
        sample_count=n_episodes,
        seed=int(seed),
        extra_causes=(cause1, cause2),
        alpha=float(alpha),
    )


def simulate_project_episodes(
    project: Any,
    n_episodes: int = 6000,
    seed: int = 2028,
    alpha: float = 1.0,
) -> RiskDataset:
    """Simulates episodes using ``ProjectExtension.bn_extra_causes``."""
    return simulate_episodes(
        n_episodes=n_episodes,
        seed=seed,
        extra_causes=list(project.bn_extra_causes),
        alpha=alpha,
    )


def cpt_records(dataset: RiskDataset) -> List[Dict[str, Any]]:
    """Flattens every CPT into long-form records for stamped tables."""
    records: List[Dict[str, Any]] = []
    for variable in dataset.topological_order:
        cpt = dataset.cpts[variable]
        for column, config in enumerate(cpt.configs):
            parent_text = (
                " | ".join(f"{parent}={value}" for parent, value in zip(cpt.parents, config))
                if cpt.parents
                else "(root)"
            )
            for state_index, state in enumerate(cpt.states):
                records.append(
                    {
                        "variable": variable,
                        "parents": ", ".join(cpt.parents) if cpt.parents else "(root)",
                        "parent_config": parent_text,
                        "state": state,
                        "count": int(cpt.counts[state_index, column]),
                        "probability": float(cpt.probabilities[state_index, column]),
                        "smoothed": column in cpt.smoothed_rows,
                    }
                )
    return records


def cpt_summary_records(dataset: RiskDataset) -> List[Dict[str, Any]]:
    """Returns one summary row per CPT."""
    rows: List[Dict[str, Any]] = []
    for variable in dataset.topological_order:
        cpt = dataset.cpts[variable]
        rows.append(
            {
                "variable": variable,
                "states": " / ".join(cpt.states),
                "parents": ", ".join(cpt.parents) if cpt.parents else "(root)",
                "configurations": cpt.n_configs,
                "rows": int(cpt.counts.size),
                "smoothed_rows": len(cpt.smoothed_rows),
                "sample_count": dataset.sample_count,
                "alpha": cpt.alpha,
            }
        )
    return rows
