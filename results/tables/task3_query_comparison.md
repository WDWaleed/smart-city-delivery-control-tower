**Task 3 Exact Inference vs From-Scratch Rejection Sampling (N=1,000 and N=100,000)**

*Group Stamp: Muhammad Waleed Ahmed (513303) | Ahmad Raza (522356) | Ali Hamza (514549)*

| Query                                                                     | Kind            | Exact    | Rejection N=1,000 | Rejection N=100,000 | Abs Error N=1,000 | Abs Error N=100,000 | Acceptance N=1,000 | Acceptance N=100,000 | Runtime s N=1,000 | Runtime s N=100,000 |
| ------------------------------------------------------------------------- | --------------- | -------- | ----------------- | ------------------- | ----------------- | ------------------- | ------------------ | -------------------- | ----------------- | ------------------- |
| Predictive: P(delay=Delayed | weather=Rain, rush_hour=Peak)               | predictive      | 0.481012 | 0.577236          | 0.480277            | 0.096224          | 0.000735            | 0.1230             | 0.1126               | 0.0039            | 0.0577              |
| Diagnostic: P(congestion=High | delay=Delayed)                            | diagnostic      | 0.756006 | 0.742105          | 0.756773            | 0.013901          | 0.000767            | 0.3800             | 0.3739               | 0.0036            | 0.0603              |
| Explaining away: P(congestion=High | delay=Delayed, driver_fatigue=Tired) | explaining_away | 0.691163 | 0.679688          | 0.692258            | 0.011475          | 0.001096            | 0.1280             | 0.1248               | 0.0054            | 0.0677              |
