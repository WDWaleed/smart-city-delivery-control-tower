"""From-scratch rejection sampling for the risk network (P3.3).

No ``pgmpy.sampling`` (or any other sampling library) is used.  The sampler
walks the DAG in topological order, draws each node from its counted CPT
conditional on its already-sampled parents, rejects samples that disagree with
the evidence, and normalises the accepted target-state counts.

The implementation uses one explicit ``np.random.Generator`` stream and
vectorises conditional draws by parent configuration.  It returns an honest
``ZERO_ACCEPTED`` result when no sample matches the evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from delivery.risk.simulator import RiskDataset

STATUS_OK = "OK"
STATUS_ZERO_ACCEPTED = "ZERO_ACCEPTED"


@dataclass
class RejectionResult:
    """Posterior estimate from one rejection-sampling run."""

    status: str
    variable: str
    query_state: str
    evidence: Dict[str, str]
    probabilities: Dict[str, float]
    estimate: float
    accepted_count: int
    acceptance_rate: float
    abs_error_vs_exact: float
    n_samples: int
    seed: int
    runtime_s: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "variable": self.variable,
            "query_state": self.query_state,
            "evidence": dict(self.evidence),
            "estimate": self.estimate,
            "accepted_count": self.accepted_count,
            "acceptance_rate": self.acceptance_rate,
            "abs_error_vs_exact": self.abs_error_vs_exact,
            "n_samples": self.n_samples,
            "seed": self.seed,
            "runtime_s": self.runtime_s,
        }


def _draw_codes(
    rng: np.random.Generator,
    probabilities: np.ndarray,
    size: int,
) -> np.ndarray:
    """Draws discrete state indices from one normalised probability column."""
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
    """Maps parent code arrays to flattened CPT column indices."""
    if not parent_codes:
        return np.zeros(0, dtype=np.int64)
    indices = np.zeros(len(parent_codes[0]), dtype=np.int64)
    stride = 1
    for codes, cardinality in zip(reversed(parent_codes), reversed(parent_cardinalities)):
        indices += codes.astype(np.int64) * stride
        stride *= int(cardinality)
    return indices


def sample_prior(
    dataset: RiskDataset,
    n_samples: int,
    seed: int,
) -> Dict[str, np.ndarray]:
    """Draws complete ancestral samples from the counted CPTs.

    This helper is public so the topological-order and RNG behaviour can be
    tested independently of rejection.
    """
    n_samples = int(n_samples)
    if n_samples < 1:
        raise ValueError("n_samples must be at least 1")
    rng = np.random.default_rng(int(seed))
    samples: Dict[str, np.ndarray] = {}

    for variable in dataset.topological_order:
        spec = dataset.variables[variable]
        cpt = dataset.cpts[variable]
        if not spec.parents:
            samples[variable] = _draw_codes(rng, cpt.probabilities[:, 0], n_samples)
            continue

        parent_codes = [samples[parent] for parent in spec.parents]
        parent_cardinalities = [len(dataset.states(parent)) for parent in spec.parents]
        config_indices = _config_indices(parent_codes, parent_cardinalities)
        codes = np.empty(n_samples, dtype=np.int64)
        for column in range(cpt.n_configs):
            mask = config_indices == column
            count = int(mask.sum())
            if count:
                codes[mask] = _draw_codes(
                    rng,
                    cpt.probabilities[:, column],
                    count,
                )
        samples[variable] = codes
    return samples


def _validate_query(
    dataset: RiskDataset,
    variable: str,
    evidence: Mapping[str, str],
    query_state: str,
) -> None:
    if variable not in dataset.variables:
        raise KeyError(f"Unknown query variable {variable!r}")
    if query_state not in dataset.states(variable):
        raise ValueError(
            f"Unknown query state {query_state!r} for {variable!r}; "
            f"expected one of {dataset.states(variable)!r}"
        )
    for evidence_variable, state in evidence.items():
        if evidence_variable not in dataset.variables:
            raise KeyError(f"Unknown evidence variable {evidence_variable!r}")
        if state not in dataset.states(evidence_variable):
            raise ValueError(
                f"Unknown state {state!r} for {evidence_variable!r}; "
                f"expected one of {dataset.states(evidence_variable)!r}"
            )


def rejection_sampling(
    dataset: RiskDataset,
    variable: str,
    evidence: Mapping[str, str],
    query_state: str,
    n_samples: int = 100_000,
    seed: int = 0,
    exact_probability: Optional[float] = None,
) -> RejectionResult:
    """Estimates ``P(variable=query_state | evidence)`` by rejection sampling.

    Args:
        dataset: Simulated episodes and counted CPTs.
        variable: Target node.
        evidence: Observed node assignments.
        query_state: State whose probability is reported as ``estimate``.
        n_samples: Number of ancestral samples to draw.
        seed: Explicit seed for the single RNG stream.
        exact_probability: Optional exact value used for ``abs_error_vs_exact``.
    """
    _validate_query(dataset, variable, evidence, query_state)
    n_samples = int(n_samples)
    if n_samples < 1:
        raise ValueError("n_samples must be at least 1")

    start = time.perf_counter()
    samples = sample_prior(dataset, n_samples, seed)

    accepted = np.ones(n_samples, dtype=bool)
    for evidence_variable, state in evidence.items():
        state_index = dataset.states(evidence_variable).index(state)
        accepted &= samples[evidence_variable] == state_index
    accepted_count = int(accepted.sum())
    acceptance_rate = accepted_count / n_samples

    states = dataset.states(variable)
    if accepted_count == 0:
        probabilities = {state: float("nan") for state in states}
        estimate = float("nan")
        abs_error = float("nan")
        status = STATUS_ZERO_ACCEPTED
    else:
        target_codes = samples[variable][accepted]
        counts = np.bincount(target_codes, minlength=len(states)).astype(np.float64)
        values = counts / accepted_count
        probabilities = {state: float(values[index]) for index, state in enumerate(states)}
        estimate = float(probabilities[query_state])
        abs_error = (
            abs(estimate - float(exact_probability))
            if exact_probability is not None
            else float("nan")
        )
        status = STATUS_OK

    runtime = float(time.perf_counter() - start)
    return RejectionResult(
        status=status,
        variable=variable,
        query_state=query_state,
        evidence=dict(evidence),
        probabilities=probabilities,
        estimate=estimate,
        accepted_count=accepted_count,
        acceptance_rate=acceptance_rate,
        abs_error_vs_exact=abs_error,
        n_samples=n_samples,
        seed=int(seed),
        runtime_s=runtime,
    )


def rejection_sampling_for_query(
    dataset: RiskDataset,
    spec: Any,
    n_samples: int = 100_000,
    seed: int = 0,
    exact_probability: Optional[float] = None,
) -> RejectionResult:
    """Convenience wrapper for a ``QuerySpec``-shaped object."""
    return rejection_sampling(
        dataset,
        variable=spec.variable,
        evidence=spec.evidence_dict,
        query_state=spec.query_state,
        n_samples=n_samples,
        seed=seed,
        exact_probability=exact_probability,
    )


def compare_rejection_to_exact(
    dataset: RiskDataset,
    specs: Sequence[Any],
    exact_results: Sequence[Any],
    n_samples: int,
    seed_base: int = 1000,
) -> List[RejectionResult]:
    """Runs rejection sampling for aligned query specs and exact results."""
    if len(specs) != len(exact_results):
        raise ValueError(
            f"specs and exact_results must align; got {len(specs)} and {len(exact_results)}"
        )
    results: List[RejectionResult] = []
    for index, (spec, exact) in enumerate(zip(specs, exact_results)):
        results.append(
            rejection_sampling_for_query(
                dataset,
                spec,
                n_samples=n_samples,
                seed=seed_base + index,
                exact_probability=exact.estimate,
            )
        )
    return results


def rejection_convergence(
    dataset: RiskDataset,
    spec: Any,
    exact_probability: float,
    sample_sizes: Sequence[int],
    seed: int = 0,
) -> List[RejectionResult]:
    """Runs rejection sampling at several sample sizes for a convergence curve."""
    return [
        rejection_sampling_for_query(
            dataset,
            spec,
            n_samples=int(size),
            seed=seed + index,
            exact_probability=exact_probability,
        )
        for index, size in enumerate(sample_sizes)
    ]
