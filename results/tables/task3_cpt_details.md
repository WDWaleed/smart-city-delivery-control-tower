**Task 3 CPT Details (counts, probabilities, smoothing flags)**

*Group Stamp: Muhammad Waleed Ahmed (513303) | Ahmad Raza (522356) | Ali Hamza (514549)*

| variable       | parents                             | parent_config                                            | state   | count | probability          | smoothed |
| -------------- | ----------------------------------- | -------------------------------------------------------- | ------- | ----- | -------------------- | -------- |
| weather        | (root)                              | (root)                                                   | Clear   | 3341  | 0.5568333333333333   | False    |
| weather        | (root)                              | (root)                                                   | Rain    | 1757  | 0.29283333333333333  | False    |
| weather        | (root)                              | (root)                                                   | Storm   | 902   | 0.15033333333333335  | False    |
| rush_hour      | (root)                              | (root)                                                   | OffPeak | 3697  | 0.6161666666666666   | False    |
| rush_hour      | (root)                              | (root)                                                   | Peak    | 2303  | 0.38383333333333336  | False    |
| public_event   | (root)                              | (root)                                                   | Absent  | 4720  | 0.7866666666666666   | False    |
| public_event   | (root)                              | (root)                                                   | Present | 1280  | 0.21333333333333335  | False    |
| driver_fatigue | (root)                              | (root)                                                   | Rested  | 4622  | 0.7703333333333333   | False    |
| driver_fatigue | (root)                              | (root)                                                   | Tired   | 1378  | 0.22966666666666666  | False    |
| congestion     | weather, rush_hour, public_event    | weather=Clear | rush_hour=OffPeak | public_event=Absent  | Low     | 1248  | 0.7563636363636363   | False    |
| congestion     | weather, rush_hour, public_event    | weather=Clear | rush_hour=OffPeak | public_event=Absent  | High    | 402   | 0.24363636363636362  | False    |
| congestion     | weather, rush_hour, public_event    | weather=Clear | rush_hour=OffPeak | public_event=Present | Low     | 244   | 0.5434298440979956   | False    |
| congestion     | weather, rush_hour, public_event    | weather=Clear | rush_hour=OffPeak | public_event=Present | High    | 205   | 0.45657015590200445  | False    |
| congestion     | weather, rush_hour, public_event    | weather=Clear | rush_hour=Peak | public_event=Absent     | Low     | 474   | 0.48615384615384616  | False    |
| congestion     | weather, rush_hour, public_event    | weather=Clear | rush_hour=Peak | public_event=Absent     | High    | 501   | 0.5138461538461538   | False    |
| congestion     | weather, rush_hour, public_event    | weather=Clear | rush_hour=Peak | public_event=Present    | Low     | 65    | 0.24344569288389514  | False    |
| congestion     | weather, rush_hour, public_event    | weather=Clear | rush_hour=Peak | public_event=Present    | High    | 202   | 0.7565543071161048   | False    |
| congestion     | weather, rush_hour, public_event    | weather=Rain | rush_hour=OffPeak | public_event=Absent   | Low     | 445   | 0.5335731414868106   | False    |
| congestion     | weather, rush_hour, public_event    | weather=Rain | rush_hour=OffPeak | public_event=Absent   | High    | 389   | 0.46642685851318944  | False    |
| congestion     | weather, rush_hour, public_event    | weather=Rain | rush_hour=OffPeak | public_event=Present  | Low     | 63    | 0.28125              | False    |
| congestion     | weather, rush_hour, public_event    | weather=Rain | rush_hour=OffPeak | public_event=Present  | High    | 161   | 0.71875              | False    |
| congestion     | weather, rush_hour, public_event    | weather=Rain | rush_hour=Peak | public_event=Absent      | Low     | 188   | 0.33451957295373663  | False    |
| congestion     | weather, rush_hour, public_event    | weather=Rain | rush_hour=Peak | public_event=Absent      | High    | 374   | 0.6654804270462633   | False    |
| congestion     | weather, rush_hour, public_event    | weather=Rain | rush_hour=Peak | public_event=Present     | Low     | 18    | 0.13138686131386862  | False    |
| congestion     | weather, rush_hour, public_event    | weather=Rain | rush_hour=Peak | public_event=Present     | High    | 119   | 0.8686131386861314   | False    |
| congestion     | weather, rush_hour, public_event    | weather=Storm | rush_hour=OffPeak | public_event=Absent  | Low     | 149   | 0.36253041362530414  | False    |
| congestion     | weather, rush_hour, public_event    | weather=Storm | rush_hour=OffPeak | public_event=Absent  | High    | 262   | 0.6374695863746959   | False    |
| congestion     | weather, rush_hour, public_event    | weather=Storm | rush_hour=OffPeak | public_event=Present | Low     | 29    | 0.2248062015503876   | False    |
| congestion     | weather, rush_hour, public_event    | weather=Storm | rush_hour=OffPeak | public_event=Present | High    | 100   | 0.7751937984496124   | False    |
| congestion     | weather, rush_hour, public_event    | weather=Storm | rush_hour=Peak | public_event=Absent     | Low     | 56    | 0.19444444444444445  | False    |
| congestion     | weather, rush_hour, public_event    | weather=Storm | rush_hour=Peak | public_event=Absent     | High    | 232   | 0.8055555555555556   | False    |
| congestion     | weather, rush_hour, public_event    | weather=Storm | rush_hour=Peak | public_event=Present    | Low     | 1     | 0.013513513513513514 | False    |
| congestion     | weather, rush_hour, public_event    | weather=Storm | rush_hour=Peak | public_event=Present    | High    | 73    | 0.9864864864864865   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=Low | weather=Clear | driver_fatigue=Rested   | OnTime  | 1391  | 0.8951093951093951   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=Low | weather=Clear | driver_fatigue=Rested   | Delayed | 163   | 0.1048906048906049   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=Low | weather=Clear | driver_fatigue=Tired    | OnTime  | 338   | 0.7085953878406709   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=Low | weather=Clear | driver_fatigue=Tired    | Delayed | 139   | 0.2914046121593291   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=Low | weather=Rain | driver_fatigue=Rested    | OnTime  | 452   | 0.8129496402877698   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=Low | weather=Rain | driver_fatigue=Rested    | Delayed | 104   | 0.18705035971223022  | False    |
| delay          | congestion, weather, driver_fatigue | congestion=Low | weather=Rain | driver_fatigue=Tired     | OnTime  | 88    | 0.5569620253164557   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=Low | weather=Rain | driver_fatigue=Tired     | Delayed | 70    | 0.4430379746835443   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=Low | weather=Storm | driver_fatigue=Rested   | OnTime  | 130   | 0.7303370786516854   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=Low | weather=Storm | driver_fatigue=Rested   | Delayed | 48    | 0.2696629213483146   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=Low | weather=Storm | driver_fatigue=Tired    | OnTime  | 32    | 0.5614035087719298   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=Low | weather=Storm | driver_fatigue=Tired    | Delayed | 25    | 0.43859649122807015  | False    |
| delay          | congestion, weather, driver_fatigue | congestion=High | weather=Clear | driver_fatigue=Rested  | OnTime  | 602   | 0.5884652981427175   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=High | weather=Clear | driver_fatigue=Rested  | Delayed | 421   | 0.4115347018572825   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=High | weather=Clear | driver_fatigue=Tired   | OnTime  | 93    | 0.3240418118466899   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=High | weather=Clear | driver_fatigue=Tired   | Delayed | 194   | 0.6759581881533101   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=High | weather=Rain | driver_fatigue=Rested   | OnTime  | 393   | 0.4810281517747858   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=High | weather=Rain | driver_fatigue=Rested   | Delayed | 424   | 0.5189718482252142   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=High | weather=Rain | driver_fatigue=Tired    | OnTime  | 51    | 0.22566371681415928  | False    |
| delay          | congestion, weather, driver_fatigue | congestion=High | weather=Rain | driver_fatigue=Tired    | Delayed | 175   | 0.7743362831858407   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=High | weather=Storm | driver_fatigue=Rested  | OnTime  | 161   | 0.3259109311740891   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=High | weather=Storm | driver_fatigue=Rested  | Delayed | 333   | 0.6740890688259109   | False    |
| delay          | congestion, weather, driver_fatigue | congestion=High | weather=Storm | driver_fatigue=Tired   | OnTime  | 26    | 0.15028901734104047  | False    |
| delay          | congestion, weather, driver_fatigue | congestion=High | weather=Storm | driver_fatigue=Tired   | Delayed | 147   | 0.8497109826589595   | False    |
