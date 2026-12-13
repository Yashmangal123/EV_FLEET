# EV fleet validation report

The local project was audited against the [assignment brief](Project%20Information.pdf), which requires paired formulations on the same data, verified results, and analysis of the Price of Realism. The final validation covers the nominal and robust planners, rule-based baselines, simulated annealing, forecasting, comparative studies, plots, slides and the local dashboard.

## Issues and corrections

| Issue | Root cause and correction |
| --- | --- |
| The forecast and route scripts could not reliably parse the supplied CSV | The file contained two full copies separated by merge markers. They have identical logical rows and differ in line endings. `project_io.py` checks equality and reads one copy, while different branches produce an explicit error. Both original CSVs retain their initial SHA-256 hashes. |
| Tight grid scenarios could appear feasible in the solver yet fail verification | The LP and MILP clipped negative headroom to zero. The shared matrix enforces signed nominal or robust headroom, including background-only violations. The 0.55× stress case returns infeasible for HARD. |
| Taper changed duration but used one average across the session | A single profile concealed above-knee power changes and sometimes applied the wrong slot tariff or grid load. HARD now integrates two rates at the SOC knee and applies the resulting average to each slot. |
| Historical waiting did not delay charging and partial-slot arrival was omitted from waiting | An estimated queue was added only to the objective. Station options now start after physical arrival plus the hourly queue, aligned to the slot lattice. Waiting is actual start time minus travel arrival, with up to eight discretionary slots thereafter. |
| Fleet sampling could redraw indefinitely or admit nominally infeasible trips | The old screening approximated feasibility and omitted queue and charge duration. The same generator now screens for an actual nominal service option and caps retries. The data and scenario construction still condition the fleet on individually possible nominal trips. |
| Nominal nearest rule ranked combined trip and wait | It could select a station farther from the origin. The corrected rule ranks actual road distance first, then earliest start and time. Priced greedy uses the same nominal grid and evaluation as EASY and exposes plug counts as diagnostics. |
| Dense constraint builds and repeated option scans impeded scaling | Shared sparse incidence matrices and per-vehicle index groups replace dense blocks and repeated scans. The compact EASY demo now uses the same tested implementation. |
| Timeouts and claimed solution quality were conflated | HARD now records the native message, status, objective, bound, gap, time and whether a candidate exists. It checks the raw vector and then independently checks the binary schedule. An early timeout returned a valid schedule with 44 units of excess peak/congestion objective. Tighten those auxiliaries for an improved incumbent while preserving the raw fields and status. |
| Verification reused evaluator results and treated fail assignments as service | The independent checker reconstructs energy, SOC, timing, bill, load, plugs, peaks and the objective from scenario inputs and variables. It distinguishes one assignment per vehicle from full service and validates raw binary values and LP feasibility. The verifier exits nonzero on unexpected failures. |
| Bound and shadow claims were too broad | The corresponding HARD relaxation preserves the full option coefficients and constraints. EASY only relaxes the same-option binary ablation step. Price of Realism uses an interval for limited runs. Binding rows and positive HiGHS marginal reductions are counted separately and a finite-difference regression tests units and sign. |
| The Pareto sweep plotted potentially infeasible rounded assignments | It now evaluates continuous LP solutions, checks all five minimization dimensions for dominance and labels the plot as a projection of verified sampled outcomes. |
| Forecast experimental split used random rows and same-hour covariates | The split is chronological, with equal timestamps kept together. Training depends only on past outcomes and known calendar covariates. Optimization's full-history descriptive profiles are separate from the holdout metrics. |
| Output depended on working directory and successful solves | Standard paths are relative to module files. Strict atomic JSON uses null for unavailable values. The pipeline checks child exit statuses, and experiment series write completed output incrementally. |
| Dashboard reported optimistic validity and unhandled bad input | The API uses the same comparison and checker as the experiments, validates arguments and returns HTTP 400 on invalid requests. It reports capacity failures, limited incumbents, unserved vehicles and missing solutions. The local test server binds only to loopback. |
| Documentation and generated slides were stale | Reconciled the merged README and corrected the solver name, model formulas, times, statuses and data claims in the report and generated deck. Preserved the original proposal. |

The SOC reserve remains 15%, target 80%, and grid, plug and integrality constraints are enforced in their respective formulations. The 10% consumption uplift and 1.64-SD robust margin remain HARD features. The original congestion structure is a linear occupancy penalty, expressed in minute-equivalents, and the documentation now identifies it as such. Prices use assumed currency units per kWh. A 15-minute slot converts power in kW to energy with a factor of 0.25 h.

## Execution and test record

| Component | Outcome and evidence |
| --- | --- |
| Data audit and chronological forecasts | Passed. The audit read 64,945 × 28 EV fields and 31 map nodes. Both forecast targets and all three benchmark models completed. [Forecast results](results/forecast_results.json) |
| EASY and nearest, greedy, rounded | Passed execution. Independent checks recorded 37 nominal grid violations for nearest and 41 for rounding in the standard fleet. EASY verified subject to nominal grid limits. [Verification JSON](results/verification.json) |
| HARD MILP, HARD relaxation and annealing | Passed execution and independent checks wherever a solution was available. Used explicit statuses and reportable bounds. [Archived fleet results](sample_results/fleet_comparison.csv) |
| Grid, tariff, weight sweep, scaling and realism | Passed. Eight fleet/seed combinations, five ordinary grid levels plus a separate 0.55× stress run, four tariff multipliers, six Pareto weight pairs, an alternative-weight full comparison and seven ablation steps. The stress case correctly reports 64 robust background violations and no HARD incumbent. [Sample catalog](sample_results/SAMPLE_RESULTS.md) |
| Plots and slides | Nine PNGs generated and decoded, and the programmatically generated 11-slide presentation was exported with LibreOffice for visual review. [Figures](figures/) · [Final slides](EV_Fleet_Optimization_Final.pptx) |
| HTTP application | Both HTML routes, all nine figure routes and absent routes tested. Two optimization requests achieved zero-gap HARD solutions. An infeasible request returned null objectives, and malformed requests produced HTTP 400. Server started from another directory and was stopped. [HTTP and unit test stdout](sample_results/qa/unittest.stdout.txt) |
| Regression and dependency checks | 15 unit/integration tests passed. Covered dataset branches, scenario seed stability, background infeasibility, taper integration, timeout with epigraph slack or no incumbent, shadow prices, assignment and integrality auditing, Pareto dominance, chronological splits and zero peak weight. `pip check` found no broken requirements. [Tests](sample_results/qa/unittest.stderr.txt) · [Dependency check](sample_results/qa/pip_check.stdout.txt) |
| Compact LP, alternate working directory | Passed for 20 vehicles, seed 17. Objective 7,704.96 with eight nominal grid violations after rounding. [Compact output](sample_results/qa/easy_short.stdout.txt) |
| Final pipeline and artifact checks | See [final rerun](sample_results/qa/final_pipeline/terminal_output.txt) and [artifact audit](sample_results/qa/artifact_audit.stdout.txt). |

The initial pipeline failed when a timed incumbent left auxiliary objective slack. [Initial execution and captured error](sample_results/diagnostics/initial_pipeline/). The sandbox initially denied local sockets. The loopback tests passed when run with the required access. [Initial socket error](sample_results/diagnostics/sandbox_http/sandbox_attempt.stderr.txt).

## Solver and sample outcomes

The archived 100-vehicle seed-0 EASY optimum was **26,935.73**. HARD reached its 10-second limit with native incumbent **62,710.48**, independent schedule cost **62,666.48**, lower bound **54,684.68** and native gap **12.80%**. The schedule served 93 of 100 and had zero robust grid and plug overloads. Annealing served 94 with score **61,586.13**, a better feasible upper bound. The resulting Price of Realism interval is **103.02%–128.64%**. The 20- and 50-vehicle HARD solves reached zero gap for both archive seeds. The 100- and 200-vehicle HARD solves reported time limits. Intermediate incumbents and performance depend on the time budget and host contention. The explanatory tables refer to the frozen sample archive. The final QA rerun has its own logs and updated timing instrumentation for LP rounding. [Detailed results and commands](sample_results/SAMPLE_RESULTS.md)

## Environment and files

Python 3.12.3 ran in `.venv`. The host Python was missing ensurepip, so pip 26.3.1 was bootstrapped locally using the official PyPA loader, then dependencies were installed from PyPI. On this host a missing activation script was restored with `python3 -m venv --without-pip .venv`. Installed direct versions were NumPy 2.5.5, pandas 3.1.2, SciPy 1.18.1, Matplotlib 3.11.2, scikit-learn 1.10.0, threadpoolctl 3.8.0, python-pptx 1.0.2 and Pillow 13.0.0. Removed the unused PuLP requirement. Exact environment and transitive versions are captured in [environment.txt](sample_results/environment.txt).

- Updated existing source files `app.py`, `data_exploration.py`, `easy_lp.py`, `easy_lp_short.py`, `experiments.py`, `forecasting.py`, `hard_milp.py`, `heuristic.py`, `make_slides.py`, `plots.py`, `run_all.py` and `verify.py`.
- Added `project_io.py`, `model_matrix.py`, `comparison.py`, `generate_sample_results.py`, `sample_report.py` and the regression, HTTP and artifact audit scripts in `tests/`.
- Updated [README.md](README.md), [FINAL_REPORT.md](FINAL_REPORT.md), `requirements.txt`, regenerated results, figures and the generated deck. Created `.gitignore`, [PROGRESS.md](PROGRESS.md), the linked [implementation guide](docs/IMPLEMENTATION_GUIDE.md), [mathematical formulation](docs/MATHEMATICAL_FORMULATION.md), [viva material](docs/VIVA_PREPARATION.md) and the archive under `sample_results/`.
- Preserved both datasets, the assignment PDF and the manually created `Optimization_Project.pptx` byte for byte. Removed the source-tree cache files and Finder metadata. The project-local Python environment remains available and is ignored by Git.

## Exact execution commands

```bash
.venv/bin/python -m pip --no-cache-dir check
.venv/bin/python -B run_all.py --time-limit 10
.venv/bin/python -B easy_lp_short.py --K 20 --seed 17
.venv/bin/python -B -m unittest discover -s tests -v
.venv/bin/python -B tests/audit_artifacts.py
.venv/bin/python -B generate_sample_results.py --time-limit 10 --output sample_results_reproduced
.venv/bin/python -B app.py --port 8000 --time-limit 10
```

Each captured optimization invocation has an `execution.json` with the exact command line, thread environment, working directory, elapsed time, exit status and native stdout/stderr paths. The archived pipeline and final QA log also print the commands of the individual child processes. The final presentation uses the same standard experiment settings.

## Remaining limitations

The full HARD global optimum for the standard archive remains open at the chosen cap. Rule-based plans and LP rounding can violate capacity. HARD's finite failure penalty and the scenario conditioning limit how service counts generalize. All robustness guarantees are relative to the given slot averages and modeled uncertainty margin. The experiments use synthetic or descriptive operating assumptions, one charge stop and a single planning pass. Sub-slot peaks and live station background plug occupancy remain outside the model.
