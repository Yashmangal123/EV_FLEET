# Implementation and reproduction

The [project brief](../Project%20Information.pdf) requires two optimization formulations, verification, and analysis of the cost of the added realism. Forecasting supplies inputs. The EASY LP and HARD MILP are the two optimization formulations.

| Stage | Program | Artifacts |
| --- | --- | --- |
| Data | `data_exploration.py` | `results/data_audit.json` |
| Forecasting | `forecasting.py` | `results/forecast_results.json`, `figures/forecast_comparison.png` |
| Nominal planning | `easy_lp.py`, `easy_lp_short.py` | `results/easy_results.json`, concise classroom terminal example |
| Robust planning | `hard_milp.py`, `heuristic.py` | `results/hard_results.json`, `results/heuristic_results.json` |
| Verification | `verify.py`, `tests/` | `results/verification.json` and test logs |
| Experiments | `experiments.py`, `comparison.py` | `results/experiments_results.json` or caller-selected JSON |
| Presentation | `plots.py`, `make_slides.py` | `figures/`, `EV_Fleet_Optimization_Final.pptx` |
| Local UI | `app.py` | Loopback HTTP dashboard and `POST /api/run` |
| Orchestration | `run_all.py`, `generate_sample_results.py` | Standard outputs and separately captured sample archive |

`project_io.py` loads the original files and writes strict JSON atomically. It reads clean EV CSV copies and the supplied duplicated merge-marker form. Both supplied branches have identical logical lines. A genuine mismatch raises an error. `model_matrix.py` builds sparse common assignment, charging-power and occupancy matrices. `easy_lp_short.py` uses the same model as the full EASY entry point.

Run from the project directory with the virtual environment activated, or invoke a script by absolute path with the environment's Python. Inputs and standard outputs are rooted at the scripts' directory. Use `--output` to save an experiment to a different path. Output from plots uses the current standard experiment file, and the slides read those figures and results.

The app binds to 127.0.0.1. The root and `/index.html` show the dashboard, and existing generated PNGs are served under `/figures/<filename>`. To request a run from the terminal after launching the app:

```bash
curl -fsS http://127.0.0.1:8000/api/run \
  -H 'Content-Type: application/json' \
  --data '{"K":20,"seed":17,"grid_mult":1.25,"w_wait":4}'
```

The JSON accepts integer fleet size from 1 to 200, integer seed from 0 to 4,294,967,295, grid multiplier from 0 to 5, and each of `w_time`, `w_wait`, `w_energy`, and `w_peak` from 0 to 1,000. Omitted parameters use the dashboard defaults. The hard time limit is set on the server command line. An infeasible response carries null objectives for the affected model with a status and background overload counts.

Each archived run has unedited process streams and an `execution.json` containing the run arguments, working directory, thread environment, elapsed time and exit status. The pipeline log includes the exact command for each stage. Reported solver times cover calls to HiGHS, annealing time includes construction and search, and the archive elapsed times include process startup, preprocessing, verification and serialization.
