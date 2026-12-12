**Task 2 Fleet-Scheduling CSP: Backtracking+MRV+FC vs Min-Conflicts (10 daily + 10 stress instances)**

*Group Stamp: Muhammad Waleed Ahmed (513303) | Ahmad Raza (522356) | Ali Hamza (514549)*

| Size Class | Solver              | Instances | Solved Rate (95% CI) | Assignments Tried (Mean [95% CI]) | Runtime s (Mean [95% CI]) | Initial Conflicts (Mean) | Final Conflicts (Mean) | Trips (Mean) | Waves (Mean) |
| ---------- | ------------------- | --------- | -------------------- | --------------------------------- | ------------------------- | ------------------------ | ---------------------- | ------------ | ------------ |
| daily      | Backtracking+MRV+FC | 10        | 100.0% [72.2, 100.0] | 60.0 [60.0, 60.0]                 | 0.0169 [0.0119, 0.0219]   | 0.00                     | 0.00                   | 16.9         | 16.9         |
| daily      | Min-Conflicts       | 10        | 100.0% [72.2, 100.0] | 15.6 [13.6, 17.6]                 | 0.0312 [0.0172, 0.0452]   | 6.60                     | 0.00                   | 47.0         | 31.1         |
| stress     | Backtracking+MRV+FC | 10        | 100.0% [72.2, 100.0] | 134.0 [134.0, 134.0]              | 0.0498 [0.0341, 0.0656]   | 0.00                     | 0.00                   | 34.5         | 31.7         |
| stress     | Min-Conflicts       | 10        | 100.0% [72.2, 100.0] | 150.7 [120.5, 180.9]              | 0.5235 [0.3813, 0.6658]   | 8.60                     | 0.00                   | 47.8         | 31.8         |
