"""pgmpy Bayesian network and exact inference queries for Task 3 (P3.2).

The graph is the six-node DAG required by the project brief:

``weather``, ``rush_hour``, the two ``bn_extra_causes``, ``congestion`` and
``delay``.  The two extra causes are taken from the simulator dataset, so the
network adapts to the canonical ``public_event`` / ``driver_fatigue`` pair or to
any other pair produced by ``oel_instance.py``.

CPDs are populated from the empirical CPTs counted by
``delivery.risk.simulator``; no parameter is hand-entered in this module.
Exact inference uses :class:`pgmpy.inference.VariableElimination`.  The module
also renders a stamped DAG figure without importing ``networkx`` (which is
forbidden for this project).
"""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyBboxPatch

from pgmpy.factors.discrete import TabularCPD
from pgmpy.inference import VariableElimination
from pgmpy.models import DiscreteBayesianNetwork

from delivery.risk.simulator import RiskDataset
from delivery.stamp import save_figure


@dataclass(frozen=True)
class QuerySpec:
    """A named exact-inference query."""

    name: str
    kind: str
    variable: str
    evidence: Tuple[Tuple[str, str], ...]
    query_state: str

    @property
    def evidence_dict(self) -> Dict[str, str]:
        return dict(self.evidence)


@dataclass
class ExactQueryResult:
    """Result of one exact variable-elimination query."""

    name: str
    kind: str
    variable: str
    evidence: Dict[str, str]
    query_state: str
    probabilities: Dict[str, float]
    estimate: float
    runtime_s: float


@dataclass
class ExplainingAwayResult:
    """Baseline versus conditioned common-effect comparison."""

    variable: str
    query_state: str
    baseline: ExactQueryResult
    conditioned: ExactQueryResult
    delta: float
    holds: bool


def build_bn(dataset: RiskDataset) -> DiscreteBayesianNetwork:
    """Builds and validates the pgmpy network from counted CPTs."""
    model = DiscreteBayesianNetwork()
    for variable in dataset.topological_order:
        model.add_node(variable)
    for variable in dataset.topological_order:
        for parent in dataset.variables[variable].parents:
            model.add_edge(parent, variable)

    for variable in dataset.topological_order:
        cpt = dataset.cpts[variable]
        values = np.asarray(cpt.probabilities, dtype=np.float64).reshape(
            len(cpt.states), -1
        )
        state_names = {variable: list(cpt.states)}
        for parent in cpt.parents:
            state_names[parent] = list(dataset.states(parent))
        if cpt.parents:
            cpd = TabularCPD(
                variable=variable,
                variable_card=len(cpt.states),
                values=values,
                evidence=list(cpt.parents),
                evidence_card=[len(dataset.states(parent)) for parent in cpt.parents],
                state_names=state_names,
            )
        else:
            cpd = TabularCPD(
                variable=variable,
                variable_card=len(cpt.states),
                values=values,
                state_names=state_names,
            )
        model.add_cpds(cpd)

    if not model.check_model():
        raise ValueError("pgmpy rejected the counted CPTs; model.check_model() is False")
    return model


def _validate_evidence(
    dataset: RiskDataset,
    evidence: Mapping[str, str],
) -> None:
    for variable, state in evidence.items():
        if variable not in dataset.variables:
            raise KeyError(f"Unknown evidence variable {variable!r}")
        if state not in dataset.states(variable):
            raise ValueError(
                f"Unknown state {state!r} for {variable!r}; "
                f"expected one of {dataset.states(variable)!r}"
            )


def exact_query(
    model: DiscreteBayesianNetwork,
    dataset: RiskDataset,
    variable: str,
    evidence: Mapping[str, str],
    query_state: str,
    name: Optional[str] = None,
    kind: str = "custom",
) -> ExactQueryResult:
    """Runs one exact ``VariableElimination`` query."""
    if variable not in dataset.variables:
        raise KeyError(f"Unknown query variable {variable!r}")
    if query_state not in dataset.states(variable):
        raise ValueError(
            f"Unknown query state {query_state!r} for {variable!r}; "
            f"expected one of {dataset.states(variable)!r}"
        )
    _validate_evidence(dataset, evidence)
    evidence_dict = dict(evidence)
    label = name or f"P({variable}={query_state} | {evidence_dict})"

    start = time.perf_counter()
    if variable in evidence_dict:
        # Querying an observed variable is a point mass.
        values = np.zeros(len(dataset.states(variable)), dtype=np.float64)
        values[dataset.states(variable).index(evidence_dict[variable])] = 1.0
    else:
        inference = VariableElimination(model)
        factor = inference.query(
            variables=[variable],
            evidence=evidence_dict,
            show_progress=False,
        )
        values = np.asarray(factor.values, dtype=np.float64).reshape(-1)
    runtime = float(time.perf_counter() - start)

    states = dataset.states(variable)
    if values.size != len(states):
        raise ValueError(
            f"pgmpy returned {values.size} values for {variable!r}, "
            f"expected {len(states)}"
        )
    values = np.clip(values, 0.0, None)
    total = float(values.sum())
    if total <= 0:
        raise ValueError(f"pgmpy returned an all-zero distribution for {variable!r}")
    values = values / total
    probabilities = {state: float(values[index]) for index, state in enumerate(states)}
    return ExactQueryResult(
        name=label,
        kind=kind,
        variable=variable,
        evidence=evidence_dict,
        query_state=query_state,
        probabilities=probabilities,
        estimate=float(probabilities[query_state]),
        runtime_s=runtime,
    )


def canonical_query_specs(dataset: RiskDataset) -> Tuple[QuerySpec, ...]:
    """Returns the three required queries (predictive, diagnostic, explaining away)."""
    cause2 = dataset.extra_causes[1]
    cause2_state = dataset.states(cause2)[-1]
    return (
        QuerySpec(
            name="Predictive: P(delay=Delayed | weather=Rain, rush_hour=Peak)",
            kind="predictive",
            variable="delay",
            evidence=(("weather", "Rain"), ("rush_hour", "Peak")),
            query_state="Delayed",
        ),
        QuerySpec(
            name="Diagnostic: P(congestion=High | delay=Delayed)",
            kind="diagnostic",
            variable="congestion",
            evidence=(("delay", "Delayed"),),
            query_state="High",
        ),
        QuerySpec(
            name=(
                f"Explaining away: P(congestion=High | delay=Delayed, "
                f"{cause2}={cause2_state})"
            ),
            kind="explaining_away",
            variable="congestion",
            evidence=(("delay", "Delayed"), (cause2, cause2_state)),
            query_state="High",
        ),
    )


def explaining_away_specs(dataset: RiskDataset) -> Tuple[QuerySpec, QuerySpec]:
    """Returns the baseline and conditioned explaining-away queries."""
    cause2 = dataset.extra_causes[1]
    cause2_state = dataset.states(cause2)[-1]
    baseline = QuerySpec(
        name="Explaining away baseline: P(congestion=High | delay=Delayed)",
        kind="explaining_away_baseline",
        variable="congestion",
        evidence=(("delay", "Delayed"),),
        query_state="High",
    )
    conditioned = QuerySpec(
        name=(
            f"Explaining away conditioned: P(congestion=High | delay=Delayed, "
            f"{cause2}={cause2_state})"
        ),
        kind="explaining_away",
        variable="congestion",
        evidence=(("delay", "Delayed"), (cause2, cause2_state)),
        query_state="High",
    )
    return baseline, conditioned


def all_query_specs(dataset: RiskDataset) -> Tuple[QuerySpec, ...]:
    """Returns predictive, diagnostic, baseline, and conditioned queries."""
    predictive, diagnostic, _ = canonical_query_specs(dataset)
    baseline, conditioned = explaining_away_specs(dataset)
    return (predictive, diagnostic, baseline, conditioned)


def run_exact_queries(
    model: DiscreteBayesianNetwork,
    dataset: RiskDataset,
    specs: Optional[Sequence[QuerySpec]] = None,
) -> List[ExactQueryResult]:
    """Runs a list of exact queries (the three canonical queries by default)."""
    query_specs = tuple(specs) if specs is not None else canonical_query_specs(dataset)
    return [
        exact_query(
            model,
            dataset,
            spec.variable,
            spec.evidence_dict,
            spec.query_state,
            name=spec.name,
            kind=spec.kind,
        )
        for spec in query_specs
    ]


def explaining_away_analysis(
    model: DiscreteBayesianNetwork,
    dataset: RiskDataset,
) -> ExplainingAwayResult:
    """Runs the explaining-away comparison and checks the strict inequality."""
    baseline_spec, conditioned_spec = explaining_away_specs(dataset)
    baseline = exact_query(
        model,
        dataset,
        baseline_spec.variable,
        baseline_spec.evidence_dict,
        baseline_spec.query_state,
        name=baseline_spec.name,
        kind=baseline_spec.kind,
    )
    conditioned = exact_query(
        model,
        dataset,
        conditioned_spec.variable,
        conditioned_spec.evidence_dict,
        conditioned_spec.query_state,
        name=conditioned_spec.name,
        kind=conditioned_spec.kind,
    )
    delta = baseline.estimate - conditioned.estimate
    return ExplainingAwayResult(
        variable=baseline.variable,
        query_state=baseline.query_state,
        baseline=baseline,
        conditioned=conditioned,
        delta=float(delta),
        holds=bool(delta > 0.0),
    )


def _draw_node(
    ax: plt.Axes,
    x: float,
    y: float,
    name: str,
    states: Sequence[str],
    facecolor: str,
) -> None:
    width, height = 0.21, 0.13
    box = FancyBboxPatch(
        (x - width / 2.0, y - height / 2.0),
        width,
        height,
        boxstyle="round,pad=0.012,rounding_size=0.02",
        linewidth=1.6,
        edgecolor="#37474f",
        facecolor=facecolor,
        zorder=3,
    )
    ax.add_patch(box)
    ax.text(
        x,
        y + 0.018,
        name,
        ha="center",
        va="center",
        fontsize=10,
        fontweight="bold",
        color="#212121",
        zorder=4,
    )
    ax.text(
        x,
        y - 0.028,
        " / ".join(states),
        ha="center",
        va="center",
        fontsize=6.8,
        color="#455a64",
        zorder=4,
    )


def render_bn_graph(
    model: DiscreteBayesianNetwork,
    dataset: RiskDataset,
    name: str = "task3_bn_graph",
):
    """Renders the six-node DAG with a stamp and embedded PNG metadata."""
    cause1, cause2 = dataset.extra_causes
    positions = {
        "weather": (0.12, 0.82),
        "rush_hour": (0.38, 0.82),
        cause1: (0.68, 0.82),
        "congestion": (0.38, 0.52),
        cause2: (0.73, 0.52),
        "delay": (0.38, 0.20),
    }
    colors = {
        "weather": "#bbdefb",
        "rush_hour": "#bbdefb",
        cause1: "#bbdefb",
        cause2: "#c8e6c9",
        "congestion": "#ffe0b2",
        "delay": "#ffcdd2",
    }

    fig, ax = plt.subplots(figsize=(9.0, 5.8))
    ax.set_xlim(0.0, 0.9)
    ax.set_ylim(0.0, 1.0)
    ax.axis("off")

    edge_radii = {
        ("weather", "delay"): -0.28,
        (cause1, "congestion"): 0.12,
        (cause2, "delay"): -0.12,
    }
    for parent, child in model.edges():
        ax.annotate(
            "",
            xy=positions[child],
            xytext=positions[parent],
            arrowprops=dict(
                arrowstyle="-|>",
                color="#546e7a",
                linewidth=1.8,
                shrinkA=30,
                shrinkB=30,
                connectionstyle=f"arc3,rad={edge_radii.get((parent, child), 0.0)}",
            ),
            zorder=2,
        )

    for variable in dataset.topological_order:
        _draw_node(
            ax,
            *positions[variable],
            variable,
            dataset.states(variable),
            colors.get(variable, "#e0e0e0"),
        )

    ax.set_title(
        "Task 3 Risk Bayesian Network: six-node DAG with counted CPTs",
        fontsize=13,
        fontweight="bold",
        pad=14,
    )
    ax.text(
        0.5,
        0.955,
        (
            f"N = {dataset.sample_count} simulated episodes | "
            f"{cause1} -> congestion | {cause2} -> delay"
        ),
        ha="center",
        va="center",
        fontsize=9,
        color="#37474f",
    )
    ax.text(
        0.5,
        0.035,
        "Weather + RushHour + Cause1 -> Congestion; "
        "Congestion + Weather + Cause2 -> Delay",
        ha="center",
        va="center",
        fontsize=8.5,
        color="#546e7a",
    )

    png_path, pdf_path = save_figure(fig, name)
    plt.close(fig)
    return png_path, pdf_path
