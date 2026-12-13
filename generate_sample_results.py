"""Execute and archive the full pipeline and representative runs, with raw process logs."""
import argparse
import csv
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

from experiments import FLEET_SIZES
from project_io import FIGURES, RESULTS, ROOT, write_json
from sample_report import write_sample_report


def execute(directory, args, log_name="terminal_output.txt", stderr_name="stderr.txt"):
    directory.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, "-B", "-u", *args]
    print(f"$ {shlex.join(command)}", flush=True)
    start = time.perf_counter()
    with (directory / log_name).open("wb") as stdout, (directory / stderr_name).open("wb") as stderr:
        env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
        process = subprocess.run(command, cwd=ROOT, stdout=stdout, stderr=stderr, env=env, check=False)
    metadata = dict(command=command, shell_command=shlex.join(command), cwd=str(ROOT),
                    environment={"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"},
                    exit_status=process.returncode, elapsed_sec=time.perf_counter() - start,
                    stdout=log_name, stderr=stderr_name)
    write_json(directory / "execution.json", metadata)
    if process.returncode:
        print(f"Exit {process.returncode}. See {directory / stderr_name}", flush=True)
    return process.returncode


def write_rows(target, rows):
    if not rows:
        return
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def flatten(case):
    p = case["params"]
    for name, r in case["methods"].items():
        e = r["eval"] or {}
        yield {"K": p["K"], "seed": p["seed"], "grid": p["grid_mult"], "tariff": p["tariff_mult"],
               "w_time": p["weights"]["w_time"], "w_wait": p["weights"]["w_wait"],
               "w_energy": p["weights"]["w_energy"], "w_peak": p["weights"]["w_peak"],
               "method": name, "status": r["status"], "objective": r["objective"], "runtime_sec": r["runtime_sec"],
               "bound": r["dual_bound"], "mip_gap": r["mip_gap"], "raw_solver_objective": r.get("raw_solver_objective"),
               "incumbent_gap": r.get("verified_mip_gap"), "served": e.get("served"),
               "unserved": e.get("unserved"), "grid_overloads": e.get("grid_overloads"),
               "plug_overloads": e.get("plug_overloads"), "verified": r["verification"]["passed"]}


def supplemental_runs(dest, limit):
    cases = [
        ("weighted_comparison", ["--K", "50", "--seed", "17", "--w-wait", "5", "--w-energy", "0.5", "--w-peak", "0"]),
        ("background_stress", ["--K", "100", "--seed", "0", "--grid", "0.55"]),
    ]
    statuses = []
    for folder, flags in cases:
        case = dest / folder
        result = case / "results.json"
        statuses.append(execute(case, ["experiments.py", "--section", "comparison", *flags, *limit,
                                       "--output", str(result)]))
        if result.is_file():
            write_rows(case / "results.csv", list(flatten(json.loads(result.read_text())["comparison"])))
    return statuses


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "sample_results")
    parser.add_argument("--time-limit", type=float, default=10)
    args = parser.parse_args()
    dest = args.output.resolve()
    if (dest / "execution.json").exists():
        parser.error("This archive already has execution records. Choose a fresh --output directory.")
    dest.mkdir(parents=True, exist_ok=True)
    freeze = subprocess.check_output([sys.executable, "-m", "pip", "--no-cache-dir", "freeze", "--all"], text=True)
    (dest / "environment.txt").write_text(f"{platform.platform()}\n{sys.version}\n{sys.executable}\n\n{freeze}",
                                          encoding="utf-8")
    limit = ["--time-limit", str(args.time_limit)]
    failed = [execute(dest, ["run_all.py", *limit])]
    if not failed[0]:
        shutil.copytree(FIGURES, dest / "plots", dirs_exist_ok=True, ignore=shutil.ignore_patterns(".DS_Store"))
        shutil.copytree(RESULTS, dest / "pipeline_results", dirs_exist_ok=True, ignore=shutil.ignore_patterns(".DS_Store"))
    fleet_records = []
    for k in FLEET_SIZES:
        for seed in (0, 17):
            case = dest / f"fleet_{k}"
            if seed:
                case /= f"seed_{seed}"
            case.mkdir(parents=True, exist_ok=True)
            result = case / "results.json"
            code = execute(case, ["experiments.py", "--section", "comparison", "--K", str(k), "--seed", str(seed),
                                  *limit, "--output", str(result)])
            failed.append(code)
            if result.is_file():
                rows = list(flatten(json.loads(result.read_text())["comparison"]))
                write_rows(case / "results.csv", rows)
                fleet_records.extend(rows)
    write_rows(dest / "fleet_comparison.csv", fleet_records)
    failed.extend(supplemental_runs(dest, limit))
    for folder, section in [("grid_sensitivity", "grid"), ("pareto_analysis", "pareto"),
                            ("price_of_realism", "realism")]:
        study = dest / folder
        result = study / "results.json"
        failed.append(execute(study, ["experiments.py", "--section", section, *limit, "--output", str(result)]))
        if result.is_file():
            data = json.loads(result.read_text())
            if section == "grid":
                rows = [r for case in data["grid_sensitivity"] for r in flatten(case)]
            elif section == "pareto":
                rows = [{"w_wait": row["w_wait"], "w_energy": row["w_energy"], "objective": row["objective"],
                         "nondominated": row.get("nondominated"), "verified": row["verification"]["passed"],
                         **{key: row["eval"][key] if row["eval"] else None for key in
                            ("trip_time_min", "wait_time_min", "energy_bill", "peak_sum_kw", "unserved")}}
                        for row in data["pareto"]]
            else:
                rows = [{**{key: row[key] for key in ("step", "status", "optimal", "objective", "dual_bound", "mip_gap",
                                                      "por_pct", "por_lower_pct", "por_upper_pct", "runtime_sec")},
                         "verified": row["verification"]["passed"],
                         "unserved": row["eval"]["unserved"] if row["eval"] else None}
                        for row in data["ablation_ladder"]]
            write_rows(study / "results.csv", rows)
    if not any(failed):
        write_sample_report(dest)
    print(f"Archived {len(failed)} commands in {dest}. Nonzero exits {sum(code != 0 for code in failed)}.")
    return int(any(failed))


if __name__ == "__main__":
    raise SystemExit(main())
