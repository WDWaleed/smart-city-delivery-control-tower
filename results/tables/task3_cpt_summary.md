**Task 3 CPT Summary: counted from 6000 simulated episodes**

*Group Stamp: Muhammad Waleed Ahmed (513303) | Ahmad Raza (522356) | Ali Hamza (514549)*

| variable       | states               | parents                             | configurations | rows | smoothed_rows | sample_count | alpha |
| -------------- | -------------------- | ----------------------------------- | -------------- | ---- | ------------- | ------------ | ----- |
| weather        | Clear / Rain / Storm | (root)                              | 1              | 3    | 0             | 6000         | 1.0   |
| rush_hour      | OffPeak / Peak       | (root)                              | 1              | 2    | 0             | 6000         | 1.0   |
| public_event   | Absent / Present     | (root)                              | 1              | 2    | 0             | 6000         | 1.0   |
| driver_fatigue | Rested / Tired       | (root)                              | 1              | 2    | 0             | 6000         | 1.0   |
| congestion     | Low / High           | weather, rush_hour, public_event    | 12             | 24   | 0             | 6000         | 1.0   |
| delay          | OnTime / Delayed     | congestion, weather, driver_fatigue | 12             | 24   | 0             | 6000         | 1.0   |
