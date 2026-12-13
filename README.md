# Multi-Objective EV Fleet Charging & Routing Optimization

This project assigns each electric vehicle a route and, when needed, one charging station, a start slot and a charging power level. It balances driving and charging time, waiting, electricity cost, peak grid load and the cost of leaving a vehicle unserved. A continuous linear program (EASY) gives a nominal plan. A mixed-integer linear program (HARD) adds binary choices, station plug limits, charging taper, a congestion penalty and margins for uncertain driving energy and background demand.

An individually reasonable charging choice can become infeasible when vehicles arrive together. The models coordinate these shared resources while preserving a 15% battery reserve for served trips. The team compares centralized optimization against two routing rules and a simulated annealing search, then measures trade-offs and the Price of Realism.

## Data

| File | Contents and use |
| --- | --- |
| `ev_charging_dataset.csv` | 64,945 hourly records with 28 columns, from 2017-01-01 through 2024-05-30. Uses battery size, SOC, consumption, charger ratings, capacity observations, load, queue, traffic and temperature. The source has a constant vehicle ID and station ID, so the simulator samples records and builds assumed station profiles. |
| `location_dataset.csv` | 31 nodes with types and planar coordinates. Power plants D, M, V and AB host charging stations. One coordinate unit is treated as one kilometre. |
| [Project Information.pdf](Project%20Information.pdf) | Academic rubric covering the proposal, paired formulations, verification and analysis. |

The EV CSV in the supplied archive contains two identical logical copies between conflict markers. The loader compares them and reads one copy. Original CSV bytes are preserved. [Dataset source credited in the project proposal](https://www.kaggle.com/datasets/datasetengineer/ev-charging-load-dataset-and-optimal-routing) · [Data audit](results/data_audit.json)

The forecast benchmark fits hour-of-day average, Ridge and histogram gradient boosting to the earliest 80% and evaluates on the latest 20%. The ML models use deterministic calendar features available at prediction time. Load MAEs in order were 8.0674, 8.0684 and 8.0740 kW. Queue MAEs were 3.7185, 3.7179 and 3.7243 minutes. The simulation uses full-history hourly load and queue means and load standard deviations as descriptive inputs. [Forecast results](results/forecast_results.json)

## Optimization formulations

The 08:00–24:00 charging horizon has 64 slots of 15 minutes. Every vehicle has a direct option if SOC allows, candidate station options and a failure option. A charging option includes a station, start slot and power profile. Starts satisfy travel, historical queue, slot alignment and a bounded optional delay, and charging finishes by midnight. A station visit charges the battery to 80%. Each driving leg consumes modeled kWh proportional to its distance and vehicle consumption.

Let $x_o$ be the weight of option $o$, $P_{st}$ its fleet's aggregate charging kW at station $s$ in slot $t$, $A_{st}$ the active fleet chargers, $L_{st}$ background kW and $y_s$ the peak. Each option contributes trip minutes $T_o$, waiting minutes $W_o$, an electricity bill $B_o$ in assumed currency units and an unserved indicator $F_o$. The default objective uses coefficients $1,2,1,0.2,5000$ for trip time, waiting, bill, peak and failure.

$$
\min \sum_o x_o(w_T T_o+w_W W_o+w_E B_o+w_F F_o)+w_P\sum_s y_s+w_W\sum_{st} q_{st}.
$$

| Decision or constraint | EASY LP | HARD MILP |
| --- | --- | --- |
| One option per vehicle | $\sum_{o\in O_k}x_o=1$, $x_o\in[0,1]$ | Same equality, $x_o\in\{0,1\}$ |
| Peak | $y_s\ge L_{st}+P_{st}$ | Same peak definition |
| Grid limit $G_s$ | $L_{st}+P_{st}\le G_s$ | $L_{st}+P_{st}+1.64\sigma_{st}\le G_s$ |
| Plugs | Diagnostic count | $A_{st}\le C_s$ |
| Charging and driving physics | Constant average charging power and nominal driving energy | 60% rate above 65% SOC with slot-average power, and 10% extra driving energy |
| Congestion | $q_{st}$ omitted | $q_{st}\ge10(A_{st}-1)$ and $q_{st}\ge0$ |

Unserved vehicles remain visible as penalized choices. When background load alone exceeds the modeled grid ceiling, even an all-fail plan is infeasible. The separate HARD relaxation retains the HARD options and coefficients with continuous assignments, so it supplies a lower bound. EASY is the exact relaxation of the binary-only ablation step. Grid shadow prices are local sensitivities of the LP objective to one station-slot's headroom. [Detailed formulation, units and hand-worked example](docs/MATHEMATICAL_FORMULATION.md)

### Baselines and analysis

- **Nearest station.** Drives directly if feasible. Otherwise selects the closest feasible station from the origin and uses its earliest available option. Reports overloads because choices are independent.
- **Greedy with price.** Processes vehicles by departure time, checks nominal grid headroom and uses an option score with a utilization-based surcharge. Reports the resulting plan using the common EASY objective.
- **Simulated annealing.** Starts with a feasible greedy HARD plan and changes one vehicle option at a time while preserving constraints. Reports the best plan visited.
- **Pareto trade-offs.** Solves six positive weighted LPs and checks dominance across trip time, waiting, bill, peak and unserved share. The chart projects sampled outcomes onto waiting and bill.
- **Price of Realism.** Uses $100(Z_{HARD}-Z_{EASY})/Z_{EASY}$ for proven optima. With a time limit, reports a defensible interval and shows the incumbent and solver gap separately. The ablation adds each HARD feature in turn.

## Install and run

Tested with Python 3.12.3. Requirements include NumPy, pandas, SciPy with HiGHS, Matplotlib, scikit-learn, threadpoolctl, python-pptx and Pillow. On Ubuntu or Debian, the shell's Python needs the distribution's venv support, commonly packaged as `python3-venv`.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -B run_all.py --time-limit 10
.venv/bin/python -B -m unittest discover -s tests -v
```

The pipeline writes to `results/` and `figures/`, then regenerates `EV_Fleet_Optimization_Final.pptx`. Use a new archive output directory to preserve the shipped runs.

```bash
.venv/bin/python -B generate_sample_results.py --time-limit 10 --output sample_results_reproduced
.venv/bin/python -B app.py --port 8000 --time-limit 10
```

Open [the local dashboard](http://127.0.0.1:8000/). Stop the server with Ctrl+C. It serves the generated PNGs and accepts optimization requests at `POST /api/run`. [Request examples and execution details](docs/IMPLEMENTATION_GUIDE.md)

### Run components individually

With the virtual environment activated, or by substituting `.venv/bin/python` for `python`:

```bash
python -B data_exploration.py
python -B forecasting.py
python -B easy_lp.py --K 100 --seed 0
python -B easy_lp_short.py --K 20 --seed 17
python -B hard_milp.py --K 100 --seed 0 --time-limit 10
python -B heuristic.py --K 100 --seed 0
python -B verify.py --K 100 --seed 0 --time-limit 10
python -B experiments.py --time-limit 10
python -B experiments.py --section grid --time-limit 10 --output results/grid_run.json
python -B experiments.py --section pareto --output results/pareto_run.json
python -B experiments.py --section scaling --time-limit 10 --output results/scaling_run.json
python -B experiments.py --section realism --time-limit 10 --output results/realism_run.json
python -B experiments.py --section tariff --output results/tariff_run.json
python -B plots.py
python -B make_slides.py
```

Core files `project_io.py`, `model_matrix.py` and `comparison.py` share input handling, sparse model assembly and comparison logic. The [implementation guide](docs/IMPLEMENTATION_GUIDE.md) maps each script to its outputs. `docs/` also contains [viva questions and worked explanations](docs/VIVA_PREPARATION.md).

## Verified sample

Standard run with 100 vehicles, seed 0, nominal grid multiplier 1.0 and a 10 s HARD time cap. Plug violations for EASY and its baselines are diagnostic.

| Method | Objective | Served | Grid / plug violations | Status |
| --- | ---: | ---: | --- | --- |
| EASY LP | 26,935.73 | 100 assignment shares | 0 / 6 | Optimal LP |
| Nearest station | 25,557.37 | 100 | 37 / 3 | Grid violation |
| Priced greedy | 37,293.12 | 98 | 0 / 0 | Verified under EASY limits |
| Rounded LP | 26,922.60 | 100 | 41 / 0 | Grid violation |
| HARD MILP | 62,666.48 | 93 | 0 / 0 | Verified time-limited incumbent |
| Simulated annealing | 61,586.13 | 94 | 0 / 0 | Verified heuristic |

The largest nominal LP grid shadow price was 7.19 objective units per extra kW at AB at 14:30. Of 50 binding grid rows, 43 had a positive marginal. [LP shadow data](sample_results/pipeline_results/easy_results.json)

The HARD solver returned raw objective 62,710.48, dual bound 54,684.68 and native relative gap 12.80%. Tightening the auxiliary variables for the same binary schedule gave the independently verified MILP objective shown above. Annealing yielded a tighter feasible upper bound, giving a HARD Price of Realism interval of **103.02% to 128.64%**. The standard HARD optimum remains open. [Measured comparison, all fleet sizes and reproduction commands](sample_results/SAMPLE_RESULTS.md) · [Archived experiment JSON](sample_results/pipeline_results/experiments_results.json)

![Modeled station loading across the charging horizon](figures/station_load_vs_grid.png)

[Algorithm comparison](figures/algorithm_comparison.png) · [Pareto projection](figures/pareto_curve.png) · [Runtime scaling](figures/runtime_vs_k.png) · [Grid sensitivity](figures/grid_sensitivity.png) · [Price of Realism](figures/price_of_realism.png) · [Forecast benchmark](figures/forecast_comparison.png) · [Decision breakdown](figures/decision_breakdown.png) · [Network map](figures/network_map.png)

Independent verification reconstructs energy, SOC, wait, bill, load, occupancy and objective from the selected or fractional options and input scenario. It validates assignments, binary decisions where applicable and bounds relationships for models with shared coefficients. [Validation report](VALIDATION_REPORT.md)

## Assumptions, limitations and future work

The map uses straight-line distance scaled by 1.25, each trip has at most one charge stop, and the sampled fleet is screened for a nominally feasible individual trip. Historical means, assumed prices and synthetic station factors stand in for live telemetry. The model uses slot-average power, so sub-slot peaks are outside its grid guarantee. The robust margin uses historical load spread as a modeling heuristic. The HARD congestion term is an occupancy penalty. The finite failure penalty trades service against operating costs. Future work includes rolling-horizon updates, real route and tariff data, station-level telemetry and Monte Carlo stress tests.

## Team and references

**Tanush Shah, Yash Mangal, Aayushi Agarwal and Devansh Dhoka.** The [original proposal](Optimization_Project.pptx) records the team and dataset credit. The [final report](FINAL_REPORT.md) presents the measured study.

- [Course project brief](Project%20Information.pdf)
- [Kaggle dataset credited by the team](https://www.kaggle.com/datasets/datasetengineer/ev-charging-load-dataset-and-optimal-routing)
- [SciPy HiGHS LP interface](https://docs.scipy.org/doc/scipy/reference/optimize.linprog-highs.html) and [SciPy HiGHS MILP interface](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html)
- [scikit-learn time-ordered validation guidance](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html)
