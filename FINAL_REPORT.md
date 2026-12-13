# Multi-Objective EV Fleet Charging & Routing Optimization

**Tanush Shah(BC2025101), Yash Mangal(BC2025118), Aayushi Agarwal(BC2025002) and Devansh Dhoka(IC2025012)**

## 1. Introduction

Commercial EV fleets share charging power, plugs and predictable but variable demand for station service. A route that is individually feasible can contribute to grid overload when several vehicles charge together. We study coordination of route, charge start and power to minimize a weighted operating score while respecting battery and grid constraints. We compare a nominal continuous formulation against a robust mixed-integer formulation and evaluate the cost of the additional modeling detail.

## 2. Data and forecasting

The EV input contains 64,945 hourly records and 28 fields. The 31-node map contributes locations and four modeled chargers at D, M, V and AB. The EV file carries a single station and vehicle ID and provides parameter distributions and historical hourly profiles. In the source, 22.58% of rows start below the 15% SOC reserve. Load correlations with traffic and temperature are −0.00088 and −0.00028. Vehicle candidates are redrawn if they have zero nominally feasible trip options before shared limits. [Data audit](results/data_audit.json)

The forecast experiment holds out the final 12,989 observations after training on 51,956 earlier observations. The boundary is 2022-12-05 at 20:00. Ridge and histogram gradient boosting use known calendar features. Load MAE for hourly average, Ridge and gradient boosting is 8.0674, 8.0684 and 8.0740 kW, respectively. Queue MAEs are 3.7185, 3.7179 and 3.7243 min. The differences were small on this holdout. The simulator uses descriptive full-history hourly means and standard deviations after the benchmark. [Forecast data and split](results/forecast_results.json) · [Forecast figure](figures/forecast_comparison.png)

## 3. Mathematical models

The operating window has 64 15-minute charging slots. Each vehicle receives one option consisting of a safe direct drive, a route through one charging station or a failure assignment. A station option reserves consecutive slots, charges to 80% and requires a 15% SOC reserve upon reaching the station and destination. Its bill is the sum of slot-average kW multiplied by 0.25 h and the tariff. The baseline queue pushes the earliest charge start past arrival, with additional alignment and discretionary wait counted in minutes.

The EASY LP chooses $x_o\in[0,1]$ with $\sum_{o\in O_k}x_o=1$. Per-slot charge plus background load must stay within $G_s$. A nonnegative station peak bounds nominal total load. HARD uses $x_o\in\{0,1\}$, caps the number of simultaneously charging fleet vehicles at the number of plugs, applies 10% additional driving energy and derates nominal grid headroom by $1.64\sigma_{st}$. Charging above 65% battery uses 60% of the selected nominal rate. The piecewise charging profile is integrated over each slot. Each simultaneous charger beyond the first adds 10 minute-equivalents per occupied slot to a congestion epigraph.

The objective weights driving and charging minutes, wait including modeled congestion, electricity units, nominal peak kW and unserved vehicles by 1, 2, 1, 0.2 and 5000. Signed grid headroom is enforced even when the background alone exceeds capacity. The HARD safety margin does not imply calibrated network-wide probability coverage. The project retains the original option-based modeling approach and specifies the corrected timing and load calculations in full. [Mathematical formulation](docs/MATHEMATICAL_FORMULATION.md)

## 4. Solution and standard-fleet verification

EASY uses `scipy.optimize.linprog(method="highs")`. HARD uses `scipy.optimize.milp`, with HiGHS and a 10 s per-instance cap for the archived runs. The nearest-station and priced-greedy baselines use nominal options. Greedy checks grid feasibility during assignment. Simulated annealing uses a feasible HARD construction and feasibility-preserving one-vehicle changes, with the best encountered score retained.

| Method | Objective | Served / unserved | Grid / plug violations |
| --- | ---: | --- | --- |
| EASY LP | 26,935.73 | 100 / 0 assignment shares | 0 / 6 diagnostic |
| Nearest | 25,557.37 | 100 / 0 | 37 / 3 |
| Priced greedy | 37,293.12 | 98 / 2 | 0 / 0 |
| Rounded LP | 26,922.60 | 100 / 0 | 41 / 0 |
| HARD relaxation | 42,959.87 | 97.50 / 2.50 assignment shares | 0 / 0 |
| HARD MILP | 62,666.48 | 93 / 7 | 0 / 0 |
| Simulated annealing | 61,586.13 | 94 / 6 | 0 / 0 |

For this 100-vehicle, seed-0 case, the EASY LP was optimal in 0.080 s in the comparative run. The HARD run reached its time limit after 10.055 s and returned a raw objective of 62,710.48, a dual bound of 54,684.68 and a native gap of 12.80%. Tightening peak or congestion epigraph slack for the same verified assignment improved its objective to 62,666.48. The original solver status and gap are retained. Annealing took 0.513 s and returned a lower feasible upper bound. A separate 20-vehicle instance, seed 0, attained proven HARD optimality at 6,717.82 with zero gap and full service. [Experiment JSON](sample_results/pipeline_results/experiments_results.json) · [Standalone HARD benchmarks](sample_results/pipeline_results/hard_results.json)

An independent checker recomputed SOC, travel and waiting time, energy delivery and tariffs, occupancy, grid loads and the score. It checked all assignments and integrality for binary solutions. The nearest rule and rounded LP failed the nominal grid check as shown above. No unexpected verification failures occurred. A valid assignment can include unserved vehicles because the penalty is finite. [Verification record](results/verification.json)

## 5. Price of Realism and trade-offs

Binary decisions alone raised the optimal nominal objective from 26,935.73 to 28,032.46 (+4.07%). Adding plugs to that binary instance gave the same measured optimum. Later steps change charging and safety coefficients. Comparing the default EASY optimum with the best available HARD lower and upper bounds gives a Price of Realism interval of **103.02% to 128.64%**, or **27,748.94 to 34,650.40** objective units. The full HARD optimum remains open for that instance. The seven unserved MILP vehicles contributed 35,000 objective units in penalties. The corresponding annealing count was six. [Ablation and bounds](sample_results/price_of_realism/results.json) · [Ablation figure](figures/price_of_realism.png)

Across six EASY weight pairs, total waiting fell from 1,079.63 to 476.75 min as the weight on waiting rose and the bill weight fell. The bill increased from 13,462.68 to 14,134.43 currency units. All six sampled outcomes passed the five-metric dominance check. Fleet-size studies used 20, 50, 100 and 200 vehicles with seeds 0 and 17 in the archive. Their results show how extra capacity, time cap, fleet composition and service penalties change the comparison. [Full sample tables and measured runs](sample_results/SAMPLE_RESULTS.md) · [Pareto projection](figures/pareto_curve.png) · [Grid sensitivity](figures/grid_sensitivity.png) · [Runtime scaling](figures/runtime_vs_k.png)

## 6. Limitations and future work

These experiments treat planar distances, tariff levels, site grid capacities and station workload factors as assumptions. The schedule has one charging stop per trip and limits the average kW within each slot. The occupancy penalty is a proxy for congestion and background plug occupancy is unknown. The robust coefficient uses historical standard deviations and the simulation has a single planning pass. Other fleet mixes, seeds and grid settings can change service and solver gaps. Future work includes rolling-horizon control, station-level telemetry, actual driving routes and tariffs, and simulation of correlated forecast errors.

## References

- [Course project brief](Project%20Information.pdf)
- [EV Charging Load Dataset and Optimal Routing, credited to datasetengineer](https://www.kaggle.com/datasets/datasetengineer/ev-charging-load-dataset-and-optimal-routing)
- [SciPy HiGHS LP interface](https://docs.scipy.org/doc/scipy/reference/optimize.linprog-highs.html)
- [SciPy HiGHS MILP interface](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html)
