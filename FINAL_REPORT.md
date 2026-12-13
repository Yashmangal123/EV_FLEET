# Multi-Objective EV Fleet Charging & Routing Optimization

## 1. Introduction and Motivation
As commercial electric vehicle (EV) fleets scale up, fleet operators face a tightly coupled operational challenge: vehicles must complete their routes without running out of battery, charging stations have limited plugs and queue up during busy hours, and local power grids have strict capacity ceilings. When every driver acts independently—for example, driving to the nearest available charger and plugging in immediately at full power—the combined demand spikes past transformer limits, causing grid overloads and long queues.

**Why optimization is needed:** Prediction alone (such as forecasting hourly station load) only tells us *what* will happen; it does not tell each vehicle *where* to go, *when* to charge, or *how fast* to charge. Because routing, charging timing, and power levels are interdependent decisions competing for shared grid and plug capacity, rule-based heuristics fail when capacity is tight. In our experiments, an uncoordinated nearest-station rule overloaded the grid in `[RESULT: nearest_grid_overloads]` station-time slots, whereas our coordinated optimization models achieved zero overloads.

**Impact:** Solving this problem jointly prevents transformer overloads (grid reliability), shifts charging to off-peak hours (lower electricity bills), reduces driver idle time in queues, and guarantees safe battery State of Charge (SOC >= 15%) across the fleet.

## 2. Dataset Description and Preprocessing
We use two CSV datasets:
1. `ev_charging_dataset.csv`: `[RESULT: ev_rows]` hourly records and `[RESULT: ev_cols]` columns. Key variables extracted are `Battery_Capacity_kWh`, `State_of_Charge_%`, `Energy_Consumption_Rate_kWh/km`, `Charging_Rate_kW`, `Station_Capacity_EV`, `Charging_Load_kW`, `Queue_Time_mins`, `Traffic_Data`, `Temperature_C`, and `Date_Time`.
2. `location_dataset.csv`: `[RESULT: loc_rows]` named map locations with `(x, y)` coordinates on a 100x100 grid and `Type` labels. The 4 `Power Plant` nodes (`D`, `M`, `V`, `AB`) serve as charging stations.

Running `data_exploration.py` revealed that `[RESULT: soc_below_15_pct]`% of rows start below 15% SOC, and correlations between `Charging_Load_kW` and `Traffic_Data` (`[RESULT: corr_load_traffic]`) or `Temperature_C` (`[RESULT: corr_load_temp]`) are near zero, indicating a synthetic dataset. Therefore, we treat `ev_charging_dataset.csv` as an empirical distribution of vehicle parameters and hourly background profiles, redrawing any sampled vehicle that cannot physically reach any station above 15% SOC.

## 3. Forecasting
`forecasting.py` evaluates Hour-of-Day Average, Ridge Regression, and `HistGradientBoostingRegressor` on an 80/20 split (`figures/forecast_comparison.png`). All three models achieve virtually identical test MAE (`[RESULT: load_mae_hod]` kW vs `[RESULT: load_mae_ridge]` kW vs `[RESULT: load_mae_gbr]` kW). Because the data has no predictive signal beyond the hourly mean, we adopt the hour-of-day average as our forecast and use the hourly standard deviation to construct robust safety margins in the Hard problem.

## 4. Easy Problem Formulation (Linear Program)
We discretize the operating day (08:00–24:00) into 64 slots of 15 minutes and pre-compute all physically valid options `o` for each vehicle `k` (direct, station+slot+power, fail).
- Variables: `x_o in [0, 1]` (fractional assignment allowed) and `peak_s >= 0`.
- Objective: minimize `w_time * Time + w_wait * Wait + w_energy * Bill + w_peak * sum(peak_s)`.
- Constraints: (C1) `sum x_o = 1` per vehicle; (C3) charging power `<= G_s - Lhat(s, tau)`; (C4) `Lhat(s, tau) + charging power <= peak_s`.

## 5. Hard Problem Formulation (MILP)
The Hard problem adds six real-world complexities on the same scenario:
1. Binary decisions `x_o in {0, 1}`.
2. Integer plug capacity (C2): at most `plugs_s` vehicles charging per slot.
3. Piecewise-linear charging taper above 65% SOC (0.60x rate).
4. Utilization-dependent queue delay `q_cong >= 10 * (active_vehicles - 1)`.
5. Energy safety margin `kappa = 10%`.
6. Robust grid margin `z = 1.64 * sigma` (95% one-sided normal bound).

## 6. Solution Methodology and Implementation
- Easy LP (`easy_lp.py`): SciPy HiGHS.
- Hard MILP (`hard_milp.py`): PuLP CBC (60s limit for K=100, plus exact K=20 benchmark).
- Scalable Heuristic (`heuristic.py`): Feasible greedy construction + Simulated Annealing.

## 7. Results and Verification
`verify.py` confirms PASS for solver optimality, C1 assignment, SOC >= 15%, zero grid/plug overloads, and exact objective recomputation:
- Easy LP: Obj = `[RESULT: easy_objective]`, Runtime = `[RESULT: easy_runtime]`s, Rounded overloads = `[RESULT: rounded_overloads]`.
- Nearest-Station: Obj = `[RESULT: nearest_objective]`, Grid overloads = `[RESULT: nearest_grid_overloads]`.
- Greedy: Obj = `[RESULT: greedy_objective]`, Grid overloads = 0.
- Hard MILP: Obj = `[RESULT: hard_objective]`, Runtime = `[RESULT: hard_runtime]`s.
- Heuristic SA: Obj = `[RESULT: heur_objective]` (gap = `[RESULT: heur_gap_pct]`%), Runtime = `[RESULT: heur_runtime]`s.

## 8. Easy vs Hard Comparison and Price of Realism
Price of Realism = `(Z_Hard - Z_Easy) / Z_Easy * 100%` = `[RESULT: por_pct]`% (`+[RESULT: por_abs]` absolute; `figures/price_of_realism.png`).

## 9. Trade-Offs, Limitations, and Assumptions
See `figures/pareto_curve.png` and `figures/runtime_vs_k.png`. Key assumptions: road factor 1.25x, TOU tariff (6/9/14), `GRID_SHARE = 0.4`, `SOC_min = 15%`, `SOC_target = 80%`.

## 10. Conclusion and Future Work
Coordinated optimization eliminates grid overloads and quantifies the Price of Realism. Future work: rolling-horizon re-optimization and Monte Carlo stress testing.

## 11. References
1. Kaggle: *EV Charging Load Dataset and Optimal Routing* (`datasetengineer`).
2. SciPy HiGHS (`scipy.optimize.linprog`) & PuLP COIN-OR CBC.
