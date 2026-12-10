**Task 4 Control Tower configurations across 20 paired simulated days (mean [95% CI])**

*Group Stamp: Muhammad Waleed Ahmed (513303) | Ahmad Raza (522356) | Ali Hamza (514549)*

| Configuration | Description                                         | Days | On-Time Rate (mean [95% CI]) | Total Route Cost (mean [95% CI]) | Rival Interceptions (mean [95% CI]) | Mean Replans | Mean Disruptions | Mean Runtime (s) |
| ------------- | --------------------------------------------------- | ---- | ---------------------------- | -------------------------------- | ----------------------------------- | ------------ | ---------------- | ---------------- |
| C0            | OEL planner only (naive parcel packing, base costs) | 20   | 96.31% [92.87, 99.74]        | 7511.00 [6898.51, 8123.49]       | 0.80 [0.38, 1.22]                   | 378.20       | 3.00             | 9.89             |
| C1            | OEL planner + CSP scheduling (base costs)           | 20   | 93.69% [85.63, 100.00]       | 7378.85 [6481.18, 8276.52]       | 1.30 [0.84, 1.76]                   | 370.15       | 3.00             | 8.82             |
| C2            | OEL planner + CSP scheduling + risk-aware costs     | 20   | 93.62% [85.56, 100.00]       | 7433.60 [6629.94, 8237.26]       | 1.40 [0.93, 1.87]                   | 371.40       | 3.00             | 9.54             |
