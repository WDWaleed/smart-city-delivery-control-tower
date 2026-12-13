**Task 4 Control Tower dispatcher: direct planner vs ReAct with and without validation (offline-scripted/dispatcher-script-v1, mode=replay, R=1)**

*Group Stamp: Muhammad Waleed Ahmed (513303) | Ahmad Raza (522356) | Ali Hamza (514549)*

| Mode                 | Requests | Success Rate (95% Wilson CI) | Tool Accuracy | Constraint Sat. | Mean Cost Ratio | Mean Tool Calls | Interventions | Mean Latency (s) |
| -------------------- | -------- | ---------------------------- | ------------- | --------------- | --------------- | --------------- | ------------- | ---------------- |
| Direct_Planner       | 10       | 100.0% [72.2, 100.0]         | 100.0%        | 100.0%          | 1.000           | 1.00            | 0.00          | 0.01             |
| ReAct_NoValidation   | 10       | 50.0% [23.7, 76.3]           | 100.0%        | 50.0%           | 0.945           | 1.00            | 0.00          | 0.20             |
| ReAct_WithValidation | 10       | 100.0% [72.2, 100.0]         | 100.0%        | 100.0%          | 0.945           | 0.70            | 0.50          | 0.18             |
