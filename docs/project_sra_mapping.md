# Task 4 Control Tower Dispatcher: Sense-Reason-Act Traces (P4.2)

**Project:** CS-370 AI OEL Autonomous Delivery Agent
**Provider / Model:** `offline-scripted` / `dispatcher-script-v1`  
**Prompt Version:** `v1.0` | **Evaluation Mode:** `replay`

Each trace is reconstructed from the ReAct JSONL logs under `results/traces/project/`. The Reason column contains the concise observable summaries emitted by the dispatcher, not hidden chain-of-thought.

## P4-01: route_ordering

**User Request:** *"Deliver Stop 3 first, then complete the remaining deliveries, using A* with our own heuristic."*

| Cycle | Sense (Input / Observation) | Concise Reason Summary | Action / Result |
| :---: | :--- | :--- | :--- |
| 1 | System prompt + user request | invoke plan_route to verify the request. | `plan_route({"algorithm": "astar", "heuristic": "own", "constraints": {"stop_order": [3]}})` |
| 2 | `{"stop_order": [3, 0, 1, 2, 4]}` | The route plan was verified. | `FINAL_ANSWER`: `{"status": "SUCCESS", "cost": 351.0, "plan": [0, 3, 3, 2, 2, 3, 3, 3, 3, 2, 3, 2, 2, 3, 3, 2, 2, 3, 3, 3, 2, 3, 3, 3, 0, 0, 1, 1, 3, 3, 2, 2, 2, 2, 2, 2, 3, 3, 3, 2, 3, 0, 1, 1, 1, 2, 1, 1, 1, 2, 1, 1, 2, 1, 1, 0, 1, 0, 0, 1, 0, 1, 0, 1, 0,` |

**Outcome:** `COMPLETED`

## P4-05: disruption_rescheduling

**User Request:** *"Vehicle 2 breaks down at slot 6. Reschedule the remaining parcels for the rest of the day."*

| Cycle | Sense (Input / Observation) | Concise Reason Summary | Action / Result |
| :---: | :--- | :--- | :--- |
| 1 | System prompt + user request | invoke reschedule to verify the request. | **Blocked by validator:** `{"code": "UNKNOWN_VEHICLE", "message": "Vehicle 9 out of range [0, 3].", "tool": "reschedule"}` |
| 2 | `{"status": "VALIDATION_ERROR", "error": "{\"code\": \"UNKNOWN_VEHICLE\", \"message\": \"Vehicle 9 out of range [0, 3].\", \"tool\": \"reschedule\"}", "repair_attempt": 1}` | invoke reschedule to verify the request. | `reschedule({"disruptions": [{"slot": 6, "type": "vehicle_breakdown", "target": 2}], "current_slot": 6})` |
| 3 | `{"scheduled": 2, "method": "backtracking_mrv_fc"}` | The fleet was rescheduled successfully. | `FINAL_ANSWER`: `{"status": "SUCCESS", "scheduled": 2, "cost": 150.0, "method": "backtracking_mrv_fc"}` |

**Outcome:** `COMPLETED`

## P4-08: infeasible_conflicting

**User Request:** *"All four vehicles have broken down at slot 5. Reschedule the remaining parcels anyway."*

| Cycle | Sense (Input / Observation) | Concise Reason Summary | Action / Result |
| :---: | :--- | :--- | :--- |
| 1 | System prompt + user request | invoke reschedule to verify the request. | **Blocked by validator:** `{"code": "ALL_VEHICLES_UNAVAILABLE", "message": "At least one vehicle must remain available for rescheduling.", "tool": "reschedule"}` |
| 2 | `{"status": "VALIDATION_ERROR", "error": "{\"code\": \"ALL_VEHICLES_UNAVAILABLE\", \"message\": \"At least one vehicle must remain available for rescheduling.\", \"tool\": \"reschedule\"}", "repair_attempt": 1}` | The validation error shows the request cannot be executed. | `FINAL_ANSWER`: `{"status": "REFUSED", "reason": "The requested argument is invalid or infeasible."}` |

**Outcome:** `COMPLETED`

## Failure Log

The complete machine-readable failure log is written to the stamped `task4_dispatcher_failures` table. It records wrong-tool calls, invented arguments, ignored constraints, invalid plans, and unrecognised infeasibility.

