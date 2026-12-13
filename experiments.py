"""Reproducible fleet comparisons, grid and tariff sensitivity, Pareto sweep and ablation."""
import argparse
import json

import numpy as np

from comparison import HARD_CHECKS, percent_difference, print_comparison, run_comparison, unexpected_failures
from easy_lp import (DEFAULT_WEIGHTS, add_weight_args, build_options, evaluate_plan,
                     greedy_with_price_baseline, load_data, make_scenario, solve_easy_lp, weights_from_args)
from hard_milp import HARD_KAPPA, HARD_QUEUE_SLOPE, HARD_Z, print_milp, solve_hard_milp
from project_io import RESULTS, write_json
from verify import selection_vector, verify_solution

FLEET_SIZES = (20, 50, 100, 200)
GRID_MULTIPLIERS = (0.70, 0.85, 1.0, 1.25, 1.5)
TARIFF_MULTIPLIERS = (0.50, 1.0, 1.5, 2.0)
WEIGHT_PAIRS = ((0.5, 2.0), (1.0, 1.5), (2.0, 1.0), (3.0, 0.75), (5.0, 0.5), (8.0, 0.25))
PARETO_METRICS = ("trip_time_min", "wait_time_min", "energy_bill", "peak_sum_kw", "unserved")


def nondominated(points, tolerance=1e-6):
    values = np.asarray(points, dtype=float)
    return [not bool(np.any(np.all(values <= point + tolerance, axis=1)
                            & np.any(values < point - tolerance, axis=1)))
            for point in values]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def nominal_lp(sc, weights, *, plugs=False, z=0.0, slope=0.0):
    options = build_options(sc, weights)
    lp = solve_easy_lp(sc, options, weights, use_plugs=plugs, z=z, queue_cong_slope=slope)
    eval_lp = (evaluate_plan(sc, options, weights=weights, fractions=lp["x"], check_plugs=plugs, z=z,
                             queue_cong_slope=slope, details=False) if lp["success"] else None)
    audit = verify_solution(sc, options, lp["x"], lp["objective"], weights, peaks=lp["peaks"],
                            plugs=plugs, z=z, queue_slope=slope)
    require(audit["passed"] or (lp["status_code"] == 2 and eval_lp is None), f"Nominal LP failed: {audit}")
    return options, lp, eval_lp, audit


def ablation(sc, weights, limit):
    _, base, base_eval, audit = nominal_lp(sc, weights)
    base_obj = base["objective"]
    rows = [dict(step="EASY LP", objective=base_obj, runtime_sec=base["runtime_sec"], por_abs=0.0,
                 por_pct=0.0, por_lower_pct=0.0, por_upper_pct=0.0, status=base["status"],
                 optimal=base["success"], dual_bound=base_obj, mip_gap=None, solver_objective=base_obj, incumbent_gap=None,
                 eval=base_eval, verification=audit, settings={})]
    settings = [
        ("+ Binary", False, False, 0.0, 0.0, 0.0), ("+ Plugs", True, False, 0.0, 0.0, 0.0),
        ("+ Taper", True, True, 0.0, 0.0, 0.0), ("+ Congestion", True, True, HARD_QUEUE_SLOPE, 0.0, 0.0),
        ("+ Energy margin", True, True, HARD_QUEUE_SLOPE, HARD_KAPPA, 0.0),
        ("+ Robust grid (HARD)", True, True, HARD_QUEUE_SLOPE, HARD_KAPPA, HARD_Z),
    ]
    for label, plugs, taper, slope, kappa, z in settings:
        options = build_options(sc, weights, kappa=kappa, use_taper=taper)
        result = solve_hard_milp(sc, options, weights, use_plugs=plugs, z=z, queue_cong_slope=slope, time_limit=limit)
        objective = result["incumbent_objective"]
        verification = verify_solution(sc, options, result["x"], objective, weights, binary=True, plugs=plugs,
                                       z=z, kappa=kappa, taper=taper, queue_slope=slope)
        require(verification["passed"] or (not result["has_incumbent"] and result["status_code"] in (1, 2)),
                f"Ablation verification failed for {label}")
        if label == "+ Binary" and objective is not None:
            require(base_obj <= objective + 1e-4, "EASY LP must bound the same-option binary model")
        row = {key: result[key] for key in ("status", "optimal", "dual_bound", "mip_gap", "runtime_sec", "eval", "solver_objective", "incumbent_gap")}
        row.update(step=label, objective=objective, verification=verification,
                   settings=dict(plugs=plugs, taper=taper, queue_slope=slope, kappa=kappa, z=z),
                   por_abs=None if objective is None or base_obj is None else objective - base_obj,
                   por_pct=percent_difference(base_obj, objective),
                   por_lower_pct=percent_difference(base_obj, result["dual_bound"]),
                   por_upper_pct=percent_difference(base_obj, objective))
        rows.append(row)
        print_milp(label, result)
    return rows


def pareto_sweep(sc, base_weights):
    rows = []
    for wait, bill in WEIGHT_PAIRS:
        weights = dict(base_weights, w_wait=wait, w_energy=bill)
        _, lp, e, audit = nominal_lp(sc, weights)
        rows.append(dict(weights=weights, w_wait=wait, w_energy=bill, status=lp["status"],
                         objective=lp["objective"], runtime_sec=lp["runtime_sec"], eval=e, verification=audit))
    feasible = [row for row in rows if row["eval"] is not None]
    for row, flag in zip(feasible, nondominated([[row["eval"][key] for key in PARETO_METRICS] for row in feasible])):
        row["nondominated"] = flag
        print(f"Weights wait={row['w_wait']} bill={row['w_energy']} | objective={row['objective']:.4f} "
              f"| nondominated={flag} | wait={row['eval']['wait_time_min']:.2f} bill={row['eval']['energy_bill']:.2f}")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--section", choices=("all", "comparison", "grid", "pareto", "realism", "scaling", "tariff"), default="all")
    parser.add_argument("--K", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--grid", type=float, default=1.0)
    parser.add_argument("--tariff", type=float, default=1.0)
    parser.add_argument("--time-limit", type=float, default=15)
    parser.add_argument("--iters", type=int, default=1500)
    parser.add_argument("--output", default=str(RESULTS / "experiments_results.json"))
    add_weight_args(parser)
    args = parser.parse_args()
    data = load_data()
    weights = weights_from_args(args)
    out = dict(params=dict(K=args.K, seed=args.seed, grid=args.grid, tariff=args.tariff,
                           weights=weights, time_limit=args.time_limit, iterations=args.iters))
    print(f"Parameters {json.dumps(out['params'], sort_keys=True)}", flush=True)

    def scenario(k=args.K, grid=args.grid, tariff=args.tariff):
        return make_scenario(*data, K=k, seed=args.seed, grid_mult=grid, tariff_mult=tariff)

    def compare(sc):
        result = run_comparison(sc, weights, args.time_limit, args.iters)
        print_comparison(result)
        require(not unexpected_failures(result), "Unexpected comparison verification failure")
        return result

    def save(key, value):
        out[key] = value
        write_json(args.output, out)

    if args.section in ("all", "comparison"):
        save("comparison", compare(scenario()))
    if args.section in ("all", "realism"):
        save("ablation_ladder", ablation(scenario(), weights, args.time_limit))
    if args.section in ("all", "pareto"):
        save("pareto", pareto_sweep(scenario(), weights))
    if args.section in ("all", "grid"):
        rows = []
        for scale in GRID_MULTIPLIERS:
            print(f"Grid capacity × {scale}")
            rows.append(compare(scenario(grid=scale)))
            save("grid_sensitivity", rows)
    if args.section in ("all", "tariff"):
        rows = []
        for scale in TARIFF_MULTIPLIERS:
            _, lp, evaluation, check = nominal_lp(scenario(tariff=scale), weights)
            rows.append(dict(tariff_mult=scale, objective=lp["objective"], status=lp["status"],
                             runtime_sec=lp["runtime_sec"], eval=evaluation, verification=check))
            print(f"Tariff × {scale} | {lp['status']} | objective={lp['objective']}")
        save("tariff_sensitivity", rows)
    if args.section in ("all", "scaling"):
        rows = []
        for k in FLEET_SIZES:
            print(f"Fleet size {k}")
            rows.append(out["comparison"] if k == args.K and "comparison" in out else compare(scenario(k=k)))
            save("scaling", rows)
    print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
