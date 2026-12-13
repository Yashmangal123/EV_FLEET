"""HARD heuristic using greedy construction and simulated annealing."""
import argparse
import math
import time

import numpy as np

from easy_lp import TOL, add_weight_args, build_options, checked_weights, evaluate_plan, load_data, make_scenario, weights_from_args
from hard_milp import HARD_KAPPA, HARD_QUEUE_SLOPE, HARD_Z
from model_matrix import by_vehicle, grid_headroom
from project_io import RESULTS, write_json


def solve_heuristic(sc, options, weights=None, z=HARD_Z, queue_cong_slope=HARD_QUEUE_SLOPE,
                    iters=1500, seed=0):
    weights = checked_weights(weights)
    if iters < 0:
        raise ValueError("Annealing iteration count must be nonnegative")
    t0 = time.perf_counter()
    headroom = grid_headroom(sc, z)
    if np.any(headroom < -TOL):
        return dict(status="Background grid infeasible", objective=None, runtime_sec=time.perf_counter() - t0,
                    chosen_indices=None, eval=None, background_overloads=int(np.sum(headroom < -TOL)))
    k = sc["K"]
    grouped = by_vehicle(k, options)
    rng = np.random.default_rng(seed)
    loads = np.zeros_like(headroom)
    plugs = np.zeros_like(headroom)

    def span(o):
        return o["station"], slice(o["start"], o["start"] + o["slots"])

    chosen = [0] * k
    for v in sorted(sc["vehicles"], key=lambda vehicle: vehicle["dep"]):
        best_idx, best_score = None, math.inf
        for i in grouped[v["id"]]:
            o = options[i]
            cost = o["cost"]
            if o["kind"] == "station":
                block = span(o)
                proposed = loads[block] + o["profile"]
                if np.any(proposed > headroom[block] + TOL) or np.any(plugs[block] >= sc["plugs"][o["station"]]):
                    continue
                cost += weights["w_wait"] * queue_cong_slope * np.count_nonzero(plugs[block])
                present_peak = np.max(sc["Lhat"][block[0]] + loads[block[0]])
                peak_increase = max(0, np.max(sc["Lhat"][block] + proposed) - present_peak)
                cost += weights["w_peak"] * peak_increase
            if cost < best_score:
                best_idx, best_score = i, cost
        chosen[v["id"]] = best_idx
        o = options[best_idx]
        if o["kind"] == "station":
            loads[span(o)] += o["profile"]
            plugs[span(o)] += 1

    def evaluate(plan, details=False):
        return evaluate_plan(sc, options, plan, weights, z, check_plugs=True,
                             queue_cong_slope=queue_cong_slope, details=details)

    current = best = evaluate(chosen)["objective"]
    best_plan = chosen.copy()
    movable = [i for i, group in enumerate(grouped) if len(group) > 1]
    for step in range(iters if movable else 0):
        v = int(rng.choice(movable))
        candidate = int(rng.choice(grouped[v]))
        if candidate == chosen[v]:
            continue
        previous, chosen[v] = chosen[v], candidate
        evaluation = evaluate(chosen)
        delta = evaluation["objective"] - current
        temperature = max(100.0 * 0.997 ** step, 1e-3)
        if evaluation["valid"] and (delta <= 0 or rng.random() < math.exp(-delta / temperature)):
            current = evaluation["objective"]
            if current < best:
                best, best_plan = current, chosen.copy()
        else:
            chosen[v] = previous
    evaluated = evaluate(best_plan, details=True)
    return dict(status="Heuristic SA", objective=best, runtime_sec=time.perf_counter() - t0,
                chosen_indices=best_plan, eval=evaluated, initial_feasible=True, iterations=iters)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--K", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--iters", type=int, default=1500)
    add_weight_args(parser)
    args = parser.parse_args()
    weights = weights_from_args(args)
    sc = make_scenario(*load_data(), K=args.K, seed=args.seed)
    options = build_options(sc, weights, kappa=HARD_KAPPA, use_taper=True)
    res = solve_heuristic(sc, options, weights, iters=args.iters, seed=args.seed)
    print(f"Heuristic K={args.K} seed={args.seed} | {res['status']} | objective={res['objective']} "
          f"| {res['runtime_sec']:.3f}s")
    if res["eval"]:
        e = res["eval"]
        print(f"  served={e['served']} unserved={e['unserved']} grid={e['grid_overloads']} "
              f"plugs={e['plug_overloads']} valid={e['valid']}")
    write_json(RESULTS / "heuristic_results.json", res)
    print("Saved results/heuristic_results.json")


if __name__ == "__main__":
    main()
