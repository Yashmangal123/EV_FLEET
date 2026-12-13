# Sample results

Python and package versions are in [environment.txt](environment.txt). The pipeline used seed 0, 100 vehicles, unit grid and tariff multipliers, and 10 seconds per MILP. The default time, wait, bill, peak and unserved weights were 1, 2, 1, 0.2 and 5000. The fixed comparison seeds were 0 and 17 for each fleet size.

The tables use independently checked schedule objectives. LP served and unserved values are fractional shares. Grid counts use each model's own limit, and plugs are enforced in HARD and its relaxation. Nearest and largest-share rounding can violate the grid. A feasible schedule may include penalized unserved vehicles. The native HiGHS objective, bound and relative gap are preserved separately where available.

## Standard fleet comparison

| Method | Status | Objective | Time (s) | Served | Unserved | Grid / plug violations | Verified |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| easy_lp | Optimal | 26,935.73 | 0.080 | 100.0 | 0.0 | 0 / 6 | True |
| nearest | Rule | 25,557.37 | 0.003 | 100.0 | 0.0 | 37 / 3 | False |
| greedy | Rule | 37,293.12 | 0.068 | 98.0 | 2.0 | 0 / 0 | True |
| rounded | Rule | 26,922.60 | 0.000 | 100.0 | 0.0 | 41 / 0 | False |
| hard_relaxation | Optimal | 42,959.87 | 0.145 | 97.5 | 2.5 | 0 / 0 | True |
| hard_milp | Limit reached | 62,666.48 | 10.055 | 93.0 | 7.0 | 0 / 0 | True |
| heuristic | Heuristic SA | 61,586.13 | 0.513 | 94.0 | 6.0 | 0 / 0 | True |

The standard HARD run returned **Limit reached**. The native incumbent objective was 62,710.48, the dual bound was 54,684.68, and the native gap was 12.80%. The verified binary schedule costs 62,666.48, with an implied incumbent gap of 12.74%. Using the strongest available bounds, the full HARD Price of Realism lies between 103.02% and 128.64%. The interval can use annealing as the upper bound when its verified schedule is cheaper.

## Fleet-size and seed results

| Fleet | Seed | EASY LP | HARD MILP incumbent | HARD status | HiGHS dual bound | Native gap | Annealing | HARD unserved |
| ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| [20](fleet_20/results.json) | 0 | 5,599.01 | 6,717.82 | Optimal | 6,717.82 | 0.00% | 6,777.82 | 0 |
| [20](fleet_20/seed_17/results.json) | 17 | 7,704.96 | 12,675.01 | Optimal | 12,675.01 | 0.00% | 12,675.01 | 1 |
| [50](fleet_50/results.json) | 0 | 10,485.47 | 16,208.03 | Optimal | 16,208.03 | 0.00% | 16,333.93 | 1 |
| [50](fleet_50/seed_17/results.json) | 17 | 16,582.70 | 35,401.00 | Optimal | 35,401.00 | 0.00% | 39,744.69 | 4 |
| [100](fleet_100/results.json) | 0 | 26,935.73 | 62,666.48 | Limit reached | 54,684.68 | 12.80% | 61,586.13 | 7 |
| [100](fleet_100/seed_17/results.json) | 17 | 36,270.48 | 101,261.99 | Limit reached | 90,353.57 | 10.77% | 110,347.70 | 14 |
| [200](fleet_200/results.json) | 0 | 60,224.32 | 265,602.94 | Limit reached | 153,393.00 | 42.25% | 222,278.21 | 45 |
| [200](fleet_200/seed_17/results.json) | 17 | 95,269.78 | 351,554.12 | Limit reached | 230,279.07 | 34.50% | 288,617.44 | 65 |

The [scaling plot](plots/runtime_vs_k.png) marks cases that reached the cap. Annealing uses the same HARD options and objective. Its comparison against a limited incumbent can be negative when it finds a better schedule. The MILP lower bound is the relevant reference for a worst-case suboptimality estimate.

## Grid and tariff sensitivity

| Grid multiplier | EASY objective | HARD MILP objective | HARD unserved | Robust background violations | HARD status |
| ---: | ---: | ---: | ---: | ---: | --- |
| 0.70 | 39,763.02 | 114,955.16 | 19 | 0 | Optimal |
| 0.85 | 29,138.98 | 86,550.47 | 12 | 0 | Limit reached |
| 1.00 | 26,935.73 | 62,666.48 | 7 | 0 | Limit reached |
| 1.25 | 25,932.09 | 37,018.00 | 1 | 0 | Optimal |
| 1.50 | 25,680.62 | 34,904.49 | 1 | 0 | Optimal |

The [grid sensitivity figure](plots/grid_sensitivity.png) leaves infeasible objectives blank. The lower chart shows whether the robust background alone exceeded capacity. The [station load plot](plots/station_load_vs_grid.png) compares the nearest and verified HARD schedules against the nominal limit and the tighter HARD nominal-load ceiling.

The tariff-only sensitivity in the [pipeline results](pipeline_results/experiments_results.json) moved the EASY objective from 19,929.09 at 0.5× to 40,829.38 at 2×. The fleet and grid were held fixed.

## Weight sweep and Pareto dominance

| Wait weight | Bill weight | Wait (min) | Bill | Nondominated |
| ---: | ---: | ---: | ---: | --- |
| 0.5 | 2 | 1,079.63 | 13,462.68 | True |
| 1 | 1.5 | 879.28 | 13,719.43 | True |
| 2 | 1 | 621.53 | 14,005.35 | True |
| 3 | 0.75 | 538.45 | 14,042.83 | True |
| 5 | 0.5 | 494.59 | 14,091.91 | True |
| 8 | 0.25 | 476.75 | 14,134.43 | True |

The [waiting/bill plot](plots/pareto_curve.png) is a projection. Dominance also includes trip time, peak and unserved share. The table shows how a higher wait weight and lower bill weight increased charging expenditure as vehicles waited less.

## Price of Realism ablation

| Step | Objective | MILP dual bound | Native gap | Unserved | Status |
| --- | ---: | ---: | ---: | ---: | --- |
| EASY LP | 26,935.73 | 26,935.73 | — | 0 | Optimal LP |
| + Binary | 28,032.46 | 28,032.46 | 0.00% | 0 | Optimal |
| + Plugs | 28,032.46 | 28,032.46 | 0.00% | 0 | Optimal |
| + Taper | 32,478.25 | 32,040.20 | 1.35% | 1 | Limit reached |
| + Congestion | 33,765.26 | 33,276.57 | 1.45% | 1 | Limit reached |
| + Energy margin | 41,640.70 | 41,382.13 | 0.62% | 2 | Limit reached |
| + Robust grid (HARD) | 62,666.48 | 54,684.68 | 12.80% | 7 | Limit reached |

The [ablation figure](plots/price_of_realism.png) shows the bound-to-incumbent range for limited steps. Binary-only is the direct integer counterpart to EASY. Subsequent steps change coefficients or constraints and the results describe this fleet. The extra cost of the full HARD case includes fail penalties.

## Forecasting and other figures

| Chronological holdout model | Load MAE (kW) | Queue MAE (min) |
| --- | ---: | ---: |
| hour_of_day_avg | 8.0674 | 3.7185 |
| ridge | 8.0684 | 3.7179 |
| grad_boost | 8.0740 | 3.7243 |

The [forecast figure](plots/forecast_comparison.png) compares holdout errors and the training load profile. The [algorithm chart](plots/algorithm_comparison.png) flags grid violations beside objectives. The [decision breakdown](plots/decision_breakdown.png) shows direct, station and unserved decisions. The [network map](plots/network_map.png) shows four stations and the first 15 sampled OD pairs.

## Additional scenarios

With 50 vehicles, seed 17, and weights 1 / 5 / 0.5 / 0 / 5000, the EASY objective was 12,783.42 and the HARD incumbent was 33,431.02. Compare against the same fleet at default weights using the [alternative-weight CSV](weighted_comparison/results.csv).

At grid multiplier 0.55 the background alone violated 0 nominal slots and 64 robust slots. The HARD solver status was **Infeasible**. [Background-stress results](background_stress/results.csv)

## Reproduction and process evidence

From the project root, using the documented environment:

```bash
.venv/bin/python -B generate_sample_results.py --time-limit 10 --output sample_results_reproduced
```

[Pipeline stdout](terminal_output.txt) · [pipeline stderr](stderr.txt) · [pipeline execution](execution.json) · [fleet CSV](fleet_comparison.csv) · [all archived results](pipeline_results/)

The following files record exact commands, exit statuses, elapsed times, working directories and environment overrides. Each directory has native stdout and stderr plus JSON and CSV results.

- Fleet 20 · [seed 0](fleet_20/execution.json) · [seed 17](fleet_20/seed_17/execution.json)
- Fleet 50 · [seed 0](fleet_50/execution.json) · [seed 17](fleet_50/seed_17/execution.json)
- Fleet 100 · [seed 0](fleet_100/execution.json) · [seed 17](fleet_100/seed_17/execution.json)
- Fleet 200 · [seed 0](fleet_200/execution.json) · [seed 17](fleet_200/seed_17/execution.json)
- Grid sensitivity · [command](grid_sensitivity/execution.json) · [CSV](grid_sensitivity/results.csv)
- Weight sweep · [command](pareto_analysis/execution.json) · [CSV](pareto_analysis/results.csv)
- Price of Realism · [command](price_of_realism/execution.json) · [CSV](price_of_realism/results.csv)
- Alternative weights · [command](weighted_comparison/execution.json) · [CSV](weighted_comparison/results.csv)
- Background stress · [command](background_stress/execution.json) · [CSV](background_stress/results.csv)

Standalone scaling and tariff commands are also available through `experiments.py --section scaling` and `experiments.py --section tariff`. The archived pipeline ran both sections with the settings printed in its terminal output. Each run's numbers are saved before the next study begins.
