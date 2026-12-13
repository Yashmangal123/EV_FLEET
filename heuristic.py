"""
Scalable Heuristic for the Hard Problem:
Feasible Greedy Construction + Simulated Annealing / Local Search.
"""
import argparse
import json
import math
import os
import time
import numpy as np
from easy_lp import DEFAULT_WEIGHTS, build_options, evaluate_plan, load_data, make_scenario


def score_plan(sc, options, chosen, weights=None, z=1.64, queue_cong_slope=10.0):
    if weights is None:
        weights = DEFAULT_WEIGHTS
    ev_res = evaluate_plan(sc, options, chosen, weights=weights, z=z)
    if not ev_res["valid"]:
        return float("inf"), ev_res

    S, H_slots = sc["S"], sc["H"]
    plug_use = np.zeros((S, H_slots), dtype=int)
    for idx in chosen:
        o = options[idx]
        if o["kind"] == "station":
            plug_use[o["station"], o["start"]:o["start"] + o["slots"]] += 1
    q_extra = float(np.sum(np.maximum(plug_use - 1, 0) * queue_cong_slope))
    total = ev_res["objective"] + weights["w_wait"] * q_extra
    ev_res["objective_with_queue_cong"] = float(total)
    ev_res["queue_cong_minutes"] = q_extra
    return total, ev_res


def solve_heuristic(sc, options, weights=None, z=1.64, queue_cong_slope=10.0, iters=1500, seed=0):
    if weights is None:
        weights = DEFAULT_WEIGHTS
    rng = np.random.default_rng(seed)
    K, S, H_slots = sc["K"], sc["S"], sc["H"]
    t0 = time.perf_counter()

    veh_opts = [[] for _ in range(K)]
    for i, o in enumerate(options):
        veh_opts[o["vehicle"]].append(i)

    used_load = np.zeros((S, H_slots))
    used_plugs = np.zeros((S, H_slots), dtype=int)
    headroom = np.maximum(sc["G"][:, None] - sc["Lhat"] - z * sc["Sigma"], 0.0)

    chosen = [None] * K
    order = sorted(sc["vehicles"], key=lambda v: v["dep"])
    for v in order:
        k = v["id"]
        best_i, best_c = None, float("inf")
        for i in veh_opts[k]:
            o = options[i]
            if o["kind"] == "station":
                s, t, sl = o["station"], o["start"], o["slots"]
                if np.any(used_load[s, t:t + sl] + o["power"] > headroom[s, t:t + sl] + 1e-6):
                    continue
                if np.any(used_plugs[s, t:t + sl] + 1 > sc["plugs"][s]):
                    continue
                cong_pen = weights["w_wait"] * queue_cong_slope * float(np.sum(used_plugs[s, t:t + sl] >= 1))
                c = o["cost"] + cong_pen
            else:
                c = o["cost"]
            if c < best_c:
                best_c = c
                best_i = i
        chosen[k] = best_i
        o_sel = options[best_i]
        if o_sel["kind"] == "station":
            used_load[o_sel["station"], o_sel["start"]:o_sel["start"] + o_sel["slots"]] += o_sel["power"]
            used_plugs[o_sel["station"], o_sel["start"]:o_sel["start"] + o_sel["slots"]] += 1

    cur_obj, cur_eval = score_plan(sc, options, chosen, weights, z, queue_cong_slope)
    best_chosen = list(chosen)
    best_obj, best_eval = cur_obj, cur_eval

    temp = 100.0
    for _ in range(iters):
        k = int(rng.integers(0, K))
        if len(veh_opts[k]) <= 1:
            continue
        cand_i = int(rng.choice(veh_opts[k]))
        if cand_i == chosen[k]:
            continue
        old_i = chosen[k]
        chosen[k] = cand_i
        cand_obj, cand_eval = score_plan(sc, options, chosen, weights, z, queue_cong_slope)
        delta = cand_obj - cur_obj
        if delta < 0 or (math.isfinite(cand_obj) and rng.random() < math.exp(-delta / max(temp, 1e-3))):
            cur_obj, cur_eval = cand_obj, cand_eval
            if cur_obj < best_obj:
                best_obj = cur_obj
                best_chosen = list(chosen)
                best_eval = cur_eval
        else:
            chosen[k] = old_i
        temp *= 0.997

    runtime = time.perf_counter() - t0
    return {
        "status": "Heuristic_SA",
        "objective": float(best_obj),
        "runtime_sec": float(runtime),
        "chosen_indices": best_chosen,
        "eval": best_eval,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--K", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    os.makedirs("results", exist_ok=True)
    ev, loc, xy, stations, load_hr, std_hr, queue_hr = load_data()
    sc = make_scenario(ev, loc, xy, stations, load_hr, std_hr, queue_hr, K=args.K, seed=args.seed)
    opts = build_options(sc, weights=DEFAULT_WEIGHTS, kappa=0.10, use_taper=True)
    res = solve_heuristic(sc, opts, weights=DEFAULT_WEIGHTS, z=1.64, queue_cong_slope=10.0, seed=args.seed)

    print(f"Heuristic (K={args.K}): obj={res['objective']:.2f}, time={res['runtime_sec']:.3f}s, "
          f"valid={res['eval']['valid']}")
    with open("results/heuristic_results.json", "w") as f:
        json.dump(res, f, indent=2)
    print("Saved results/heuristic_results.json")


if __name__ == "__main__":
    main()
