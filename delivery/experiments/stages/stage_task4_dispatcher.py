"""Task 4 (P4.2) 10-request Control Tower dispatcher evaluation.

Runs the project requests in ``data/project_requests.yaml`` through:

1. the direct-planner baseline (ground-truth tool arguments), and
2. the ReAct dispatcher with and without ``ArgumentValidator``.

It records every wrong-tool, invented-argument, ignored-constraint, and
invalid-plan failure, saves stamped tables/figure, and writes
``docs/project_sra_mapping.md`` with Sense-Reason-Act traces.

``llm_mode`` values:
- ``replay``: reads the committed ``results/llm_project_cache.jsonl``
- ``live``: calls the configured hosted model and appends to that cache
- ``scripted``: deterministic offline stand-in (used to seed the cache)
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from delivery.experiments.stats import wilson_ci
from delivery.llm.checker import (
    DispatcherRequest,
    check_dispatcher_result,
    load_project_requests,
    run_direct_planner,
)
from delivery.llm.client import LLMClient, OpenAICompatibleClient, ReplayClient
from delivery.llm.project_client import PROJECT_CACHE_PATH, ScriptedProjectClient
from delivery.llm.react import PROMPT_VERSION, ReActResult, run_react_dispatcher
from delivery.llm.tools import DispatcherToolbox
from delivery.llm.validation import ArgumentValidator
from delivery.stamp import banner, get_results_dir, save_figure, save_table

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
DOCS_DIR = PROJECT_ROOT / "docs"
MODES = ["Direct_Planner", "ReAct_NoValidation", "ReAct_WithValidation"]


def _run_with_backoff(fn, max_retries: int = 3):
    for attempt in range(max_retries + 1):
        try:
            return fn()
        except RuntimeError as exc:
            message = str(exc)
            if "429" in message and attempt < max_retries:
                wait_s = 5.0 * (attempt + 1)
                print(f"    [429 rate limit] backing off {wait_s:.0f}s...", flush=True)
                time.sleep(wait_s)
                continue
            raise


def _select_client(
    llm_mode: str,
    quick: bool,
    client_override: Optional[LLMClient],
) -> LLMClient:
    if client_override is not None:
        return client_override
    cache_path = (
        (get_results_dir() / "llm_project_cache.jsonl") if quick else PROJECT_CACHE_PATH
    )
    if llm_mode == "scripted":
        return ScriptedProjectClient(cache_path=cache_path, save_records=True)
    if llm_mode == "replay":
        client = ReplayClient(
            cache_path=cache_path,
            provider=ScriptedProjectClient.provider,
            model=ScriptedProjectClient.model,
        )
        if not client._records:
            if quick:
                print(
                    "  [replay] project cache missing; using deterministic scripted "
                    "client for this quick run.",
                    flush=True,
                )
                return ScriptedProjectClient(cache_path=cache_path, save_records=False)
            raise RuntimeError(
                "Replay cache missing or empty at results/llm_project_cache.jsonl. "
                "Run the Task 4 dispatcher with '--llm-mode scripted' to seed the "
                "offline cache, or with '--llm-mode live' after PA4 consent."
            )
        return client
    if llm_mode == "live":
        return OpenAICompatibleClient(cache_path=cache_path)
    raise ValueError(f"Unknown llm_mode {llm_mode!r}; expected replay, live, or scripted.")


def _run_one(
    req: DispatcherRequest,
    client: LLMClient,
    toolbox: DispatcherToolbox,
    validator: Optional[ArgumentValidator],
    request_id: str,
    trace_dir: Path,
) -> ReActResult:
    try:
        return _run_with_backoff(
            lambda: run_react_dispatcher(
                request_text=req.text,
                client=client,
                toolbox=toolbox,
                request_id=request_id,
                max_steps=6,
                validator=validator,
                max_repair_attempts=2,
                bypass_cache=False,
                save_trace=True,
                trace_dir=trace_dir,
            )
        )
    except Exception as exc:  # pragma: no cover - defensive live-API path
        return ReActResult(
            request_id=request_id,
            status="ERROR",
            final_answer=str(exc),
            provider=client.provider,
            model=client.model,
        )


def _row(
    req: DispatcherRequest,
    mode: str,
    rep: int,
    check,
    result: Optional[ReActResult] = None,
) -> Dict[str, Any]:
    return {
        "request_id": req.id,
        "level": req.level,
        "mode": mode,
        "rep": rep,
        "passed": check.passed,
        "intent_accurate": check.intent_accurate,
        "tool_accurate": check.tool_accurate,
        "constraints_satisfied": check.constraints_satisfied,
        "plan_valid": check.plan_valid,
        "cost_ratio": check.cost_ratio if check.cost_ratio is not None else np.nan,
        "tool_calls": result.tool_calls_count if result is not None else 0,
        "interventions": result.validation_interventions if result is not None else 0,
        "latency_s": result.total_latency_seconds if result is not None else 0.01,
        "failure_category": check.failure_category,
        "cached": any(step.cached for step in result.steps) if result is not None else True,
    }


def _failure_row(req: DispatcherRequest, mode: str, rep: int, check, result: ReActResult) -> Dict[str, Any]:
    return {
        "request_id": req.id,
        "mode": mode,
        "rep": rep,
        "category": check.failure_category or "unknown",
        "tool_calls": ", ".join(step.tool_name for step in result.steps if step.tool_name) or "none",
        "evidence": check.reason,
        "root_cause": (result.final_answer or "")[:180],
    }


def _summarise(df_raw: pd.DataFrame) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    for mode in MODES:
        sub = df_raw[df_raw["mode"] == mode]
        req_agg = sub.groupby("request_id").mean(numeric_only=True)
        n_reqs = len(req_agg)
        n_pass = int((req_agg["passed"] >= 0.5).sum())
        success, lo, hi = wilson_ci(n_pass, n_reqs)
        cost = req_agg["cost_ratio"].dropna()
        rows.append(
            {
                "Mode": mode,
                "Requests": n_reqs,
                "Success Rate (95% Wilson CI)": f"{success*100:.1f}% [{lo*100:.1f}, {hi*100:.1f}]",
                "Tool Accuracy": f"{req_agg['tool_accurate'].mean()*100:.1f}%",
                "Constraint Sat.": f"{req_agg['constraints_satisfied'].mean()*100:.1f}%",
                "Mean Cost Ratio": f"{cost.mean():.3f}" if len(cost) else "N/A",
                "Mean Tool Calls": f"{req_agg['tool_calls'].mean():.2f}",
                "Interventions": f"{req_agg['interventions'].mean():.2f}",
                "Mean Latency (s)": f"{req_agg['latency_s'].mean():.2f}",
            }
        )
    return pd.DataFrame(rows)


def _obs_brief(observation: Optional[Dict[str, Any]], limit: int = 220) -> str:
    if not observation:
        return "-"
    summary = observation.get("route_summary")
    if isinstance(summary, dict):
        keys = [
            "probability",
            "variable",
            "scheduled",
            "method",
            "delivered_stops",
            "illegal_steps",
            "stop_order",
        ]
        brief = {k: summary[k] for k in keys if k in summary}
        if brief:
            text = json.dumps(brief, ensure_ascii=False)
            return text if len(text) <= limit else text[: limit - 3] + "..."
    text = json.dumps(observation, ensure_ascii=False)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def write_sra_mapping(
    traces: Dict[str, ReActResult],
    requests: List[DispatcherRequest],
    provider: str,
    model: str,
    llm_mode: str,
    path: Optional[Path] = None,
) -> Path:
    """Writes a grounded Sense-Reason-Act mapping from the validation traces."""
    target = path or (DOCS_DIR / "project_sra_mapping.md")
    target.parent.mkdir(parents=True, exist_ok=True)
    by_id = {req.id: req for req in requests}
    selected = [rid for rid in ("P4-01", "P4-05", "P4-08") if rid in traces]
    if not selected:
        selected = list(traces)[:3]

    lines = [
        "# Task 4 Control Tower Dispatcher: Sense-Reason-Act Traces (P4.2)",
        "",
        "**Project:** CS-370 AI OEL Autonomous Delivery Agent",
        "**Provider / Model:** "
        f"`{provider}` / `{model}`  ",
        f"**Prompt Version:** `{PROMPT_VERSION}` | **Evaluation Mode:** `{llm_mode}`",
        "",
        "Each trace is reconstructed from the ReAct JSONL logs under "
        "`results/traces/project/`. The Reason column contains the concise "
        "observable summaries emitted by the dispatcher, not hidden chain-of-thought.",
        "",
    ]
    for trace_id in selected:
        result = traces[trace_id]
        req = by_id.get(trace_id)
        lines.extend(
            [
                f"## {trace_id}: {req.level if req else 'request'}",
                "",
                f"**User Request:** *\"{req.text if req else ''}\"*",
                "",
                "| Cycle | Sense (Input / Observation) | Concise Reason Summary | Action / Result |",
                "| :---: | :--- | :--- | :--- |",
            ]
        )
        previous_observation: Optional[Dict[str, Any]] = None
        for index, step in enumerate(result.steps, start=1):
            if index == 1:
                sense = "System prompt + user request"
            else:
                sense = f"`{_obs_brief(previous_observation)}`"
            if step.validation_error:
                action = f"**Blocked by validator:** `{step.validation_error}`"
            elif step.tool_name:
                action = f"`{step.tool_name}({json.dumps(step.tool_args, ensure_ascii=False)})`"
            else:
                action = f"`FINAL_ANSWER`: `{(result.final_answer or '')[:240]}`"
            lines.append(
                f"| {index} | {sense} | {step.reason_summary or '-'} | {action} |"
            )
            previous_observation = step.observation
        lines.extend(["", f"**Outcome:** `{result.status}`", ""])

    lines.extend(
        [
            "## Failure Log",
            "",
            "The complete machine-readable failure log is written to the stamped "
            "`task4_dispatcher_failures` table. It records wrong-tool calls, "
            "invented arguments, ignored constraints, invalid plans, and "
            "unrecognised infeasibility.",
            "",
        ]
    )
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def run_task4_dispatcher(
    llm_mode: str = "replay",
    quick: bool = False,
    reps: int = 1,
    client_override: Optional[LLMClient] = None,
    trace_dir: Optional[Path] = None,
    save_outputs: bool = True,
    write_docs: bool = True,
) -> Dict[str, Any]:
    """Evaluates the 10 Control Tower requests with and without validation."""
    print(banner(f"TASK 4: 4-TOOL CONTROL TOWER DISPATCHER (mode={llm_mode}, R={reps})"))

    requests = load_project_requests()
    if quick:
        requests = requests[:5]

    client = _select_client(llm_mode, quick, client_override)
    print(
        f"Backend: provider={client.provider}, model={client.model}, "
        f"prompt={PROMPT_VERSION}, requests={len(requests)}"
    )

    toolbox = DispatcherToolbox()
    validator = ArgumentValidator(toolbox.instance, toolbox.project)
    traces_dir = trace_dir or (get_results_dir() / "traces" / "project")

    raw_rows: List[Dict[str, Any]] = []
    failure_rows: List[Dict[str, Any]] = []
    saved_traces: Dict[str, ReActResult] = {}

    for req in requests:
        direct_res = run_direct_planner(req, toolbox)
        direct_ok = (
            (req.expected_outcome == "PLAN" and direct_res.get("status") == "SUCCESS")
            or (
                req.expected_outcome == "REFUSE_INFEASIBLE"
                and direct_res.get("status") != "SUCCESS"
            )
            or (req.expected_outcome == "CLARIFY" and direct_res.get("status") == "CLARIFY_REQUIRED")
        )
        raw_rows.append(
            {
                "request_id": req.id,
                "level": req.level,
                "mode": "Direct_Planner",
                "rep": 1,
                "passed": direct_ok,
                "intent_accurate": direct_ok,
                "tool_accurate": True,
                "constraints_satisfied": direct_ok,
                "plan_valid": direct_ok,
                "cost_ratio": 1.0 if req.expected_outcome == "PLAN" else np.nan,
                "tool_calls": 1,
                "interventions": 0,
                "latency_s": 0.01,
                "failure_category": None,
                "cached": True,
            }
        )

        for rep in range(1, reps + 1):
            res_noval = _run_one(
                req,
                client,
                toolbox,
                None,
                f"{req.id}_noval_r{rep}",
                traces_dir,
            )
            check_noval = check_dispatcher_result(req, res_noval, direct_res, toolbox)
            raw_rows.append(_row(req, "ReAct_NoValidation", rep, check_noval, res_noval))
            if not check_noval.passed:
                failure_rows.append(
                    _failure_row(req, "ReAct_NoValidation", rep, check_noval, res_noval)
                )

            validator.reset()
            res_val = _run_one(
                req,
                client,
                toolbox,
                validator,
                f"{req.id}_val_r{rep}",
                traces_dir,
            )
            saved_traces[req.id] = res_val
            check_val = check_dispatcher_result(req, res_val, direct_res, toolbox)
            raw_rows.append(_row(req, "ReAct_WithValidation", rep, check_val, res_val))
            if not check_val.passed:
                failure_rows.append(
                    _failure_row(req, "ReAct_WithValidation", rep, check_val, res_val)
                )

            print(
                f"  [{req.id}] ({req.level}) | NoVal={'PASS' if check_noval.passed else 'FAIL'} | "
                f"WithVal={'PASS' if check_val.passed else 'FAIL'} "
                f"(interventions={res_val.validation_interventions})",
                flush=True,
            )

    df_raw = pd.DataFrame(raw_rows)
    df_summary = _summarise(df_raw)
    df_failures = (
        pd.DataFrame(failure_rows)
        if failure_rows
        else pd.DataFrame(
            [
                {
                    "request_id": "NONE",
                    "mode": "-",
                    "rep": 0,
                    "category": "none",
                    "tool_calls": "-",
                    "evidence": "Zero failures observed",
                    "root_cause": "-",
                }
            ]
        )
    )

    doc_path = None
    if save_outputs:
        save_table(
            df_summary,
            name="task4_dispatcher_summary",
            caption=(
                "Task 4 Control Tower dispatcher: direct planner vs ReAct with and "
                f"without validation ({client.provider}/{client.model}, mode={llm_mode}, R={reps})"
            ),
        )
        save_table(df_raw, name="task4_dispatcher_raw", caption="Task 4 per-request dispatcher log")
        save_table(df_failures, name="task4_dispatcher_failures", caption="Task 4 dispatcher failure log")

        fig, ax = plt.subplots(figsize=(8.5, 4.2))
        rates = [
            df_raw[df_raw["mode"] == mode].groupby("request_id")["passed"].mean().mean() * 100.0
            for mode in MODES
        ]
        colors = ["#546e7a", "#ef6c00", "#2e7d32"]
        ax.bar(MODES, rates, color=colors)
        ax.set_ylim(0, 110)
        ax.set_ylabel("Request Success Rate (%)")
        ax.set_title(
            f"Task 4 Dispatcher: Direct vs ReAct (With & Without Validation) [{client.model}]"
        )
        for idx, value in enumerate(rates):
            ax.text(idx, value + 2.5, f"{value:.1f}%", ha="center", weight="bold")
        ax.grid(axis="y", linestyle="--", alpha=0.5)
        plt.tight_layout()
        png_path, _ = save_figure(fig, "task4_dispatcher_validation")
        plt.close(fig)
        print(f"\n[TASK 4 DISPATCHER] Summary saved; comparison figure: {png_path}")

        if write_docs and not quick:
            doc_path = write_sra_mapping(
                saved_traces,
                requests,
                client.provider,
                client.model,
                llm_mode,
            )
            print(f"[TASK 4 DISPATCHER] SRA mapping saved to {doc_path}")

    return {
        "summary_df": df_summary,
        "raw_df": df_raw,
        "failures_df": df_failures,
        "traces": saved_traces,
        "provider": client.provider,
        "model": client.model,
        "doc_path": str(doc_path) if doc_path else None,
    }


if __name__ == "__main__":
    run_task4_dispatcher(llm_mode="replay")
