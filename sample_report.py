"""Write the readable sample report from the measured archive."""
import json
from pathlib import Path


def number(value, digits=2):
    return "—" if value is None else f"{value:,.{digits}f}"


def percent(value):
    return "—" if value is None else f"{100 * value:.2f}%"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_sample_report(dest):
    path = Path(dest)
    exp = read(path / "pipeline_results/experiments_results.json")
    forecast = read(path / "pipeline_results/forecast_results.json")
    standard = exp["comparison"]
    methods = standard["methods"]
    p = standard["params"]
    lines = [
        "# Sample results", "",
        f"Python and package versions are in [environment.txt](environment.txt). The pipeline used seed {p['seed']}, "
        f"{p['K']} vehicles, unit grid and tariff multipliers, and {p['milp_time_limit']:g} seconds per MILP. "
        "The default time, wait, bill, peak and unserved weights were 1, 2, 1, 0.2 and 5000. "
        "The fixed comparison seeds were 0 and 17 for each fleet size.", "",
        "The tables use independently checked schedule objectives. LP served and unserved values are fractional shares. "
        "Grid counts use each model's own limit, and plugs are enforced in HARD and its relaxation. "
        "Nearest and largest-share rounding can violate the grid. A feasible schedule may include penalized unserved "
        "vehicles. The native HiGHS objective, bound and relative gap are preserved separately where available.", "",
        "## Standard fleet comparison", "",
        "| Method | Status | Objective | Time (s) | Served | Unserved | Grid / plug violations | Verified |",
        "| --- | --- | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for name, m in methods.items():
        e = m["eval"] or {}
        lines.append(f"| {name} | {m['status']} | {number(m['objective'])} | {number(m['runtime_sec'], 3)} "
                     f"| {number(e.get('served'), 1)} | {number(e.get('unserved'), 1)} "
                     f"| {e.get('grid_overloads', '—')} / {e.get('plug_overloads', '—')} "
                     f"| {m['verification']['passed']} |")
    h, price = methods["hard_milp"], standard["price_of_realism"]
    lines += ["", f"The standard HARD run returned **{h['status']}**. The native incumbent objective was "
              f"{number(h['raw_solver_objective'])}, the dual bound was {number(h['dual_bound'])}, "
              f"and the native gap was {percent(h['mip_gap'])}. The verified binary schedule costs "
              f"{number(h['objective'])}, with an implied incumbent gap of {percent(h['verified_mip_gap'])}. "
              f"Using the strongest available bounds, the full HARD Price of Realism lies between "
              f"{number(price['lower_pct'])}% and {number(price['upper_pct'])}%. "
              "The interval can use annealing as the upper bound when its verified schedule is cheaper.",
              "", "## Fleet-size and seed results", "",
              "| Fleet | Seed | EASY LP | HARD MILP incumbent | HARD status | HiGHS dual bound | Native gap | Annealing | HARD unserved |",
              "| ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |"]
    for k in (20, 50, 100, 200):
        for seed in (0, 17):
            sub = f"fleet_{k}" + (f"/seed_{seed}" if seed else "")
            case = read(path / sub / "results.json")["comparison"]
            entries = case["methods"]
            hard = entries["hard_milp"]
            lines.append(f"| [{k}]({sub}/results.json) | {seed} | {number(entries['easy_lp']['objective'])} "
                         f"| {number(hard['objective'])} | {hard['status']} | {number(hard['dual_bound'])} "
                         f"| {percent(hard['mip_gap'])} | {number(entries['heuristic']['objective'])} "
                         f"| {number((hard['eval'] or {}).get('unserved'), 0)} |")
    lines += ["", "The [scaling plot](plots/runtime_vs_k.png) marks cases that reached the cap. "
              "Annealing uses the same HARD options and objective. Its comparison against a limited incumbent can be "
              "negative when it finds a better schedule. The MILP lower bound is the relevant reference for a worst-case "
              "suboptimality estimate.", "", "## Grid and tariff sensitivity", "",
              "| Grid multiplier | EASY objective | HARD MILP objective | HARD unserved | Robust background violations | HARD status |",
              "| ---: | ---: | ---: | ---: | ---: | --- |"]
    for case in read(path / "grid_sensitivity/results.json")["grid_sensitivity"]:
        easy, hard = (case["methods"][name] for name in ("easy_lp", "hard_milp"))
        lines.append(f"| {case['params']['grid_mult']:.2f} | {number(easy['objective'])} | {number(hard['objective'])} "
                     f"| {number((hard['eval'] or {}).get('unserved'), 0)} | {case['robust_background_overloads']} | {hard['status']} |")
    tariff = exp["tariff_sensitivity"]
    lines += ["", "The [grid sensitivity figure](plots/grid_sensitivity.png) leaves infeasible objectives blank. The "
              "lower chart shows whether the robust background alone exceeded capacity. The "
              "[station load plot](plots/station_load_vs_grid.png) compares the nearest and verified HARD schedules "
              "against the nominal limit and the tighter HARD nominal-load ceiling.",
              "", f"The tariff-only sensitivity in the [pipeline results](pipeline_results/experiments_results.json) "
              f"moved the EASY objective from {number(tariff[0]['objective'])} at {tariff[0]['tariff_mult']:g}× "
              f"to {number(tariff[-1]['objective'])} at {tariff[-1]['tariff_mult']:g}×. The fleet and grid were held fixed.",
              "", "## Weight sweep and Pareto dominance", "",
              "| Wait weight | Bill weight | Wait (min) | Bill | Nondominated |",
              "| ---: | ---: | ---: | ---: | --- |"]
    for r in read(path / "pareto_analysis/results.json")["pareto"]:
        e = r["eval"] or {}
        lines.append(f"| {r['w_wait']:g} | {r['w_energy']:g} | {number(e.get('wait_time_min'))} "
                     f"| {number(e.get('energy_bill'))} | {r.get('nondominated', '—')} |")
    lines += ["", "The [waiting/bill plot](plots/pareto_curve.png) is a projection. Dominance also includes trip time, "
              "peak and unserved share. The table shows how a higher wait weight and lower bill weight increased "
              "charging expenditure as vehicles waited less.", "", "## Price of Realism ablation", "",
              "| Step | Objective | MILP dual bound | Native gap | Unserved | Status |",
              "| --- | ---: | ---: | ---: | ---: | --- |"]
    for r in read(path / "price_of_realism/results.json")["ablation_ladder"]:
        lines.append(f"| {r['step']} | {number(r['objective'])} | {number(r['dual_bound'])} "
                     f"| {percent(r['mip_gap'])} | {number((r['eval'] or {}).get('unserved'), 0)} "
                     f"| {'Optimal LP' if r['step'] == 'EASY LP' else r['status']} |")
    lines += ["", "The [ablation figure](plots/price_of_realism.png) shows the bound-to-incumbent range for limited "
              "steps. Binary-only is the direct integer counterpart to EASY. Subsequent steps change coefficients or "
              "constraints and the results describe this fleet. The extra cost of the full HARD case includes fail penalties.",
              "", "## Forecasting and other figures", "",
              "| Chronological holdout model | Load MAE (kW) | Queue MAE (min) |",
              "| --- | ---: | ---: |"]
    for model, load in forecast["Charging_Load_kW"].items():
        lines.append(f"| {model} | {number(load['mae'], 4)} | {number(forecast['Queue_Time_mins'][model]['mae'], 4)} |")
    weighted = read(path / "weighted_comparison/results.json")["comparison"]
    stress = read(path / "background_stress/results.json")["comparison"]
    lines += ["", "The [forecast figure](plots/forecast_comparison.png) compares holdout errors and the training load "
              "profile. The [algorithm chart](plots/algorithm_comparison.png) flags grid violations beside objectives. "
              "The [decision breakdown](plots/decision_breakdown.png) shows direct, station and unserved decisions. "
              "The [network map](plots/network_map.png) shows four stations and the first 15 sampled OD pairs.",
              "", "## Additional scenarios", "",
              "With 50 vehicles, seed 17, and weights 1 / 5 / 0.5 / 0 / 5000, the EASY objective was "
              f"{number(weighted['methods']['easy_lp']['objective'])} and the HARD incumbent was "
              f"{number(weighted['methods']['hard_milp']['objective'])}. Compare against the same fleet at default weights "
              "using the [alternative-weight CSV](weighted_comparison/results.csv).",
              "", "At grid multiplier 0.55 the background alone violated "
              f"{stress['nominal_background_overloads']} nominal slots and {stress['robust_background_overloads']} "
              f"robust slots. The HARD solver status was **{stress['methods']['hard_milp']['status']}**. "
              "[Background-stress results](background_stress/results.csv)",
              "", "## Reproduction and process evidence", "",
              "From the project root, using the documented environment:", "", "```bash",
              f".venv/bin/python -B generate_sample_results.py --time-limit {p['milp_time_limit']:g} --output sample_results_reproduced",
              "```", "",
              "[Pipeline stdout](terminal_output.txt) · [pipeline stderr](stderr.txt) · [pipeline execution](execution.json) "
              "· [fleet CSV](fleet_comparison.csv) · [all archived results](pipeline_results/)", "",
              "The following files record exact commands, exit statuses, elapsed times, working directories and "
              "environment overrides. Each directory has native stdout and stderr plus JSON and CSV results.", ""]
    for k in (20, 50, 100, 200):
        lines.append(f"- Fleet {k} · [seed 0](fleet_{k}/execution.json) · [seed 17](fleet_{k}/seed_17/execution.json)")
    for label, folder in [("Grid sensitivity", "grid_sensitivity"), ("Weight sweep", "pareto_analysis"),
                          ("Price of Realism", "price_of_realism"), ("Alternative weights", "weighted_comparison"),
                          ("Background stress", "background_stress")]:
        lines.append(f"- {label} · [command]({folder}/execution.json) · [CSV]({folder}/results.csv)")
    lines += ["", "Standalone scaling and tariff commands are also available through `experiments.py --section scaling` "
              "and `experiments.py --section tariff`. The archived pipeline ran both sections with the settings printed "
              "in its terminal output. Each run's numbers are saved before the next study begins."]
    (path / "SAMPLE_RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
