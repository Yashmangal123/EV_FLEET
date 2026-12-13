# Viva preparation

Each team member should be able to explain why the fleet competes for per-slot grid and plug capacity, how the optimizer chooses a station, start and rate, and how to read a limited MILP result. Start with the [course rubric](../Project%20Information.pdf), then work through the [formulation](MATHEMATICAL_FORMULATION.md) and [actual runs](../sample_results/SAMPLE_RESULTS.md).

| Team member | Original focus documented by the team |
| --- | --- |
| Aayushi Agarwal | Data and forecasting |
| Yash Mangal | EASY LP, baselines and verification |
| Tanush Shah | HARD MILP |
| Devansh Dhoka | Experiments, presentation and report |

## Questions to practice

1. **What decision does the fleet make?** It selects a direct trip, one station with a charging start and power level, or an unserved outcome for each vehicle.
2. **Why coordinate?** One trip can be individually serviceable while multiple trips charging together exceed station capacity. Show the measured nearest baseline and the verified HARD schedule.
3. **Where do the inputs come from?** The EV file supplies vehicle parameter rows and hourly profiles. The separate map supplies coordinates and station locations. The proposal credits the Kaggle dataset.
4. **What is modeled?** Route distance, traffic and temperature adjustments, station busy factors, time-of-use tariffs, capacity scaling, and recharging to 80% are assumptions. A single station ID does not provide a multi-station operational trace.
5. **Why keep the hourly average?** The chronological holdout gave similar errors for three calendar-based candidates. Report the actual load and queue MAE separately.
6. **Can a vehicle start below the reserve?** The nominal fleet sampler redraws candidates without any feasible physical option. Present the rejection count with the fleet count and explain the resulting selection bias.
7. **Why use options?** Precomputed routes, slot power profiles and costs let the solver choose with linear constraints. Battery trajectory is checked before options are offered.
8. **What is the difference between kW and kWh?** A 40 kW average over one 15-minute slot delivers 10 kWh. The tariff multiplies kWh and the grid capacity limits kW.
9. **How is SOC verified?** Check arrival to the station and the destination, since SOC decreases along each driving leg. Verify that the charging profile adds the kWh required to reach 80%.
10. **Why can a fail option coexist with an optimal solve?** Assignment selects one option including fail. The weighted optimum can pay a finite penalty. Unserved counts do not certify the maximum achievable service.
11. **What does EASY relax?** Fractions can split assignment across options. EASY omits plug capacity and uses nominal physics. For a general ranking use the relaxation built from the same HARD model.
12. **Why might LP rounding violate capacity?** The LP budgets fractional power contributions; replacing shares by a full option can increase load, even when the reported rounded objective is smaller.
13. **What is a shadow price?** It is the local decrease in optimal cost from increasing one slot's RHS by one kW. Work through the [hand-check](MATHEMATICAL_FORMULATION.md#bounds-evidence-and-shadow-prices) and its finite-difference regression test.
14. **How do the baselines differ?** Nearest picks direct when feasible and otherwise uses the closest feasible station with its earliest option. Priced greedy checks nominal grid headroom and applies a utilization surcharge when ranking options.
15. **How does the annealing search work?** Start with a feasible greedy HARD assignment, randomly change one vehicle's option, reject infeasible neighbors, and accept some cost increases as the temperature falls. Keep the best feasible plan visited.
16. **What does taper change?** Above 65% SOC the rate is 60% of nominal. A slot crossing the knee contains portions at two rates. The precise kWh per slot affects both the bill and headroom.
17. **How do the safety margins work?** Add 10% driving energy to all legs. For a 120 kW station with 40 kW background and 10 kW spread, robust headroom is 63.6 kW versus nominal 80 kW. The numerical factor is a model assumption.
18. **What does the queue term predict?** Hourly background queue provides the earliest-start delay. The HARD occupancy score penalizes concurrent charging and has minute-equivalent units.
19. **What is Pareto dominance here?** Improve at least one of the five minimization metrics while leaving every other metric at least as good. A point that looks dominated in the waiting/bill plot can improve time, peak or service.
20. **How do you report a timeout?** Give native status, raw incumbent and dual bound if supplied, native gap, and the independently verified schedule cost. The optimum lies between a defensible lower bound and feasible upper bound.
21. **What is the Price of Realism?** It expresses the relative difference between optima on the same fleet. For a timed solve give the interval and the number of unserved vehicles, since their penalties can dominate the cost.
22. **How were predictions kept independent of test labels?** Time-sort once, fit on earlier rows, and test on the later block. Use calendar covariates available ahead of time. Full-history profiles used in the synthetic simulator are a separate descriptive fit.
23. **What remains simplified?** The station grid uses slot averages. Map distances approximate driving, one charging stop is allowed, reservations are fixed on a 15-minute lattice, and robustness is not calibrated from station-level residuals.
24. **What would improve the work?** Replan when forecasts change, use observed routes and live tariff data, calibrate grid and plug telemetry, and stress-test uncertain loads across stations.

For the demonstration, use a fixed seed, show the actual saved output for the fleet being discussed, and trace each displayed metric to its archive.
