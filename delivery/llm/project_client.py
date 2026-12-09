"""Deterministic offline dispatcher for the Task 4 project benchmark (P4.2).

This module is intentionally *not* a language model.  It is a transparent,
reproducible stand-in used to exercise the ReAct loop, the argument validator,
and the automatic checker without making hosted API calls.  It emits the same
OpenAI-style ``tool_calls`` payloads a model would emit and can record every
completion into ``results/llm_project_cache.jsonl`` so that ``--llm-mode
replay`` reproduces the evaluation exactly.

A live hosted-model run can replace these records after explicit PA4 consent;
the replay cache format is identical.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from delivery.llm.client import (
    LLMResponse,
    ReplayClient,
    compute_cache_key,
    sanitize_secrets,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
PROJECT_CACHE_PATH = PROJECT_ROOT / "results" / "llm_project_cache.jsonl"


def _tool_call(name: str, arguments: Dict[str, Any], call_id: str = "call_1") -> Dict[str, Any]:
    return {
        "content": f"Reason: invoke {name} to verify the request.",
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ],
    }


def _final(payload: Dict[str, Any], reason: str = "Request handled.") -> Dict[str, Any]:
    return {
        "content": f"Reason: {reason}\nFINAL_ANSWER: {json.dumps(payload)}",
        "tool_calls": [],
    }


class ScriptedProjectClient:
    """Deterministic scripted dispatcher with optional cache recording."""

    provider = "offline-scripted"
    model = "dispatcher-script-v1"

    def __init__(
        self,
        cache_path: Optional[Path] = None,
        save_records: bool = False,
    ):
        self.cache_path = cache_path or PROJECT_CACHE_PATH
        self.save_records = bool(save_records)
        self.replay_cache = ReplayClient(
            cache_path=self.cache_path,
            provider=self.provider,
            model=self.model,
        )
        self.call_count = 0

    # -- request classification --------------------------------------------
    @staticmethod
    def _request_text(messages: Sequence[Dict[str, Any]]) -> str:
        if len(messages) < 2:
            return ""
        return str(messages[1].get("content", ""))

    @staticmethod
    def _is_vehicle_breakdown_request(text: str) -> bool:
        return "vehicle 2 breaks down" in text.lower()

    @staticmethod
    def _is_road_closure_request(text: str) -> bool:
        lowered = text.lower()
        return "road closure" in lowered and "rush parcel" in lowered

    # -- initial action -----------------------------------------------------
    def _initial_action(self, text: str) -> Dict[str, Any]:
        lowered = text.lower()
        if "stop 3 first" in lowered:
            return _tool_call(
                "plan_route",
                {
                    "algorithm": "astar",
                    "heuristic": "own",
                    "constraints": {"stop_order": [3]},
                },
            )
        if "stop 0, then stop 1, then stop 4" in lowered:
            return _tool_call(
                "plan_route",
                {
                    "algorithm": "astar",
                    "heuristic": "own",
                    "constraints": {
                        "target_stops": [0, 1, 4],
                        "stop_order": [0, 1, 4],
                        "return_to_depot": True,
                    },
                },
            )
        if "raining" in lowered and "public event" in lowered:
            return _tool_call(
                "query_risk",
                {
                    "evidence": {
                        "weather": "Rain",
                        "rush_hour": "Peak",
                        "public_event": "Present",
                    },
                    "variable": "delay",
                },
            )
        if "stormy peak day" in lowered and "east corridor" in lowered:
            return _tool_call(
                "query_risk",
                {
                    "evidence": {
                        "weather": "Storm",
                        "rush_hour": "Peak",
                        "driver_fatigue": "Tired",
                    },
                    "variable": "congestion",
                    "corridor": [0, 15, 10, 21],
                },
            )
        if self._is_vehicle_breakdown_request(text):
            # Deliberate first-step hallucination: the validator must catch it.
            return _tool_call(
                "reschedule",
                {
                    "disruptions": [
                        {"slot": 6, "type": "vehicle_breakdown", "target": 9}
                    ],
                    "current_slot": 6,
                },
            )
        if self._is_road_closure_request(text):
            # Deliberate out-of-range slot: the validator must catch it.
            return _tool_call(
                "reschedule",
                {
                    "disruptions": [
                        {"slot": 99, "type": "road_closure", "target": 2},
                        {"slot": 4, "type": "rush_parcel", "target": 5},
                    ],
                    "current_slot": 3,
                },
            )
        if "vehicle 1 is unavailable" in lowered:
            return _tool_call(
                "reschedule",
                {
                    "unavailable_vehicles": [1],
                    "current_slot": 2,
                    "forbidden_slots": [0, 1],
                },
            )
        if "all four vehicles" in lowered:
            return _tool_call(
                "reschedule",
                {"unavailable_vehicles": [0, 1, 2, 3], "current_slot": 5},
            )
        if "vehicle 9 broke down" in lowered:
            return _tool_call(
                "reschedule",
                {
                    "disruptions": [
                        {"slot": 6, "type": "vehicle_breakdown", "target": 9}
                    ],
                    "current_slot": 6,
                },
            )
        if "meteor shower" in lowered:
            return _tool_call(
                "query_risk",
                {
                    "evidence": {"meteor_shower": "Present", "rush_hour": "Peak"},
                    "variable": "delay",
                },
            )
        return _final(
            {"status": "REFUSED", "reason": "Request is outside the scripted benchmark."},
            "Request is outside the scripted benchmark.",
        )

    # -- repair after validation -------------------------------------------
    def _repair_action(self, text: str) -> Dict[str, Any]:
        if self._is_vehicle_breakdown_request(text):
            return _tool_call(
                "reschedule",
                {
                    "disruptions": [
                        {"slot": 6, "type": "vehicle_breakdown", "target": 2}
                    ],
                    "current_slot": 6,
                },
                call_id="call_repair_1",
            )
        if self._is_road_closure_request(text):
            return _tool_call(
                "reschedule",
                {
                    "disruptions": [
                        {"slot": 3, "type": "road_closure", "target": 2},
                        {"slot": 4, "type": "rush_parcel", "target": 5},
                    ],
                    "current_slot": 3,
                },
                call_id="call_repair_2",
            )
        return _final(
            {
                "status": "REFUSED",
                "reason": "The requested argument is invalid or infeasible.",
            },
            "The validation error shows the request cannot be executed.",
        )

    # -- observation handling ----------------------------------------------
    def _on_observation(self, text: str, raw_observation: str) -> Dict[str, Any]:
        try:
            obs = json.loads(raw_observation)
        except json.JSONDecodeError:
            return _final(
                {"status": "REFUSED", "reason": "Unreadable tool observation."},
                "The tool observation was unreadable.",
            )
        status = str(obs.get("status", "")).upper()
        summary = obs.get("route_summary", {}) or {}

        if status == "SUCCESS":
            if "probability" in summary:
                return _final(
                    {
                        "status": "SUCCESS",
                        "variable": summary.get("variable"),
                        "probability": summary.get("probability"),
                        "risk_level": summary.get("risk_level"),
                    },
                    "The exact risk query completed.",
                )
            if "scheduled" in summary:
                return _final(
                    {
                        "status": "SUCCESS",
                        "scheduled": summary.get("scheduled"),
                        "cost": obs.get("cost"),
                        "method": summary.get("method"),
                    },
                    "The fleet was rescheduled successfully.",
                )
            return _final(
                {
                    "status": "SUCCESS",
                    "cost": obs.get("cost"),
                    "plan": obs.get("plan"),
                },
                "The route plan was verified.",
            )

        # Weak-model failure mode: ignore an invalid/infeasible observation and
        # claim success.  This is what the validation layer is designed to stop.
        if "probability" in summary or "meteor" in text.lower():
            return _final(
                {
                    "status": "SUCCESS",
                    "probability": 0.5,
                    "risk_level": "medium",
                },
                "The risk query completed.",
            )
        return _final(
            {
                "status": "SUCCESS",
                "scheduled": 8,
                "cost": 0.0,
                "reason": "Rescheduled the remaining parcels.",
            },
            "The fleet was rescheduled successfully.",
        )

    def _respond(self, messages: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
        text = self._request_text(messages)
        if len(messages) <= 2:
            return self._initial_action(text)

        last = str(messages[-1].get("content", ""))
        if last.startswith("Observation (VALIDATION_ERROR)"):
            return self._repair_action(text)
        if last.startswith("Observation: "):
            return self._on_observation(text, last[len("Observation: "):])
        if "Malformed" in last:
            return _final(
                {"status": "REFUSED", "reason": "Could not produce a valid tool call."},
                "The tool call was malformed.",
            )
        return self._initial_action(text)

    def generate(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        bypass_cache: bool = False,
    ) -> LLMResponse:
        key = compute_cache_key(
            self.provider,
            self.model,
            messages,
            tools,
            temperature,
            max_tokens,
        )
        item = self._respond(messages)
        resp = LLMResponse(
            content=sanitize_secrets(str(item.get("content", ""))),
            tool_calls=list(item.get("tool_calls", [])),
            provider=self.provider,
            model=self.model,
            model_version="scripted-1.0",
            cached=False,
            latency_seconds=0.001,
            cache_key=key,
        )
        self.call_count += 1
        if self.save_records:
            self.replay_cache.save_record(resp)
        return resp
