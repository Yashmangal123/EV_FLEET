"""
Hard Problem (MILP) using SciPy HiGHS MILP solver (`scipy.optimize.milp`):
Adds (1) binary decisions x_o in {0,1}, (2) integer plug capacity C2,
(3) piecewise-linear charging taper above 65% SOC, (4) utilization-dependent queue delay,
(5) kappa=10% energy safety margin, and (6) z=1.64 robust grid margin.
"""
import argparse
import json
import os
import time
import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from easy_lp import (
    DEFAULT_WEIGHTS,
    build_options,
    evaluate_plan,
    load_data,
    make_scenario,
)


def solve_hard_milp(
    sc,
    options,
    weights=None,
    use_plugs=True,
    z=1.64,
    queue_cong_slope=10.0,
    time_limit=60,
):
    if weights is None:
        weights = DEFAULT_WEIGHTS
    K, S, H_slots = sc["K"], sc["S"], sc["H"]
    n = len(options)
    use_q = queue_cong_slope > 0
    n_q = S * H_slots if use_q else 0
    n_vars = n + S + n_q

    # Variables: [x_0..x_{n-1}, peak_0..peak_{S-1}, q_{s,tau}...]
    c = np.zeros(n_vars, dtype=float)
    c[:n] = [o["cost"] for o in options]
    c[n:n + S] = weights["w_peak"]
    if use_q:
        c[n + S:] = weights["w_wait"]

    integrality = np.zeros(n_vars, dtype=int)
    integrality[:n] = 1  # x_o are binary

    lb = np.zeros(n_vars, dtype=float)
    ub = np.full(n_vars, np.inf, dtype=float)
    ub[:n] = 1.0

    # Index options by vehicle and by (station, slot)
    veh_opts = [[] for _ in range(K)]
    slot_opts = [[[] for _ in range(H_slots)] for _ in range(S)]
    for i, o in enumerate(options):
        veh_opts[o["vehicle"]].append(i)
        if o["kind"] == "station":
            s = o["station"]
            for tau in range(o["start"], o["start"] + o["slots"]):
                slot_opts[s][tau].append(i)

    rows_A = []
    rows_lb = []
    rows_ub = []

    # (C1) Every vehicle served exactly once
    A_c1 = np.zeros((K, n_vars), dtype=float)
    for k in range(K):
        A_c1[k, veh_opts[k]] = 1.0
    rows_A.append(A_c1)
    rows_lb.append(np.ones(K))
    rows_ub.append(np.ones(K))

    # (C3) Robust grid limit & (C4) Peak load
    A_grid = np.zeros((S * H_slots, n_vars), dtype=float)
    b_grid = np.zeros(S * H_slots, dtype=float)
    A_peak = np.zeros((S * H_slots, n_vars), dtype=float)
    b_peak = np.zeros(S * H_slots, dtype=float)

    for s in range(S):
        for tau in range(H_slots):
            r = s * H_slots + tau
            active = slot_opts[s][tau]
            if active:
                pows = [options[i]["power"] for i in active]
                A_grid[r, active] = pows
                A_peak[r, active] = pows
            b_grid[r] = max(0.0, float(sc["G"][s] - sc["Lhat"][s, tau] - z * sc["Sigma"][s, tau]))
            A_peak[r, n + s] = -1.0
            b_peak[r] = -float(sc["Lhat"][s, tau])

    rows_A.extend([A_grid, A_peak])
    rows_lb.extend([np.full(S * H_slots, -np.inf), np.full(S * H_slots, -np.inf)])
    rows_ub.extend([b_grid, b_peak])

    # (C2) Plug capacity
    if use_plugs:
        A_plug = np.zeros((S * H_slots, n_vars), dtype=float)
        b_plug = np.zeros(S * H_slots, dtype=float)
        for s in range(S):
            for tau in range(H_slots):
                r = s * H_slots + tau
                active = slot_opts[s][tau]
                if active:
                    A_plug[r, active] = 1.0
                b_plug[r] = float(sc["plugs"][s])
        rows_A.append(A_plug)
        rows_lb.append(np.full(S * H_slots, -np.inf))
        rows_ub.append(b_plug)

    # Utilization-dependent queue congestion: slope * sum(x_i) - q_{s,tau} <= slope
    if use_q:
        A_q = np.zeros((S * H_slots, n_vars), dtype=float)
        b_q = np.full(S * H_slots, float(queue_cong_slope), dtype=float)
        for s in range(S):
            for tau in range(H_slots):
                r = s * H_slots + tau
                active = slot_opts[s][tau]
                if active:
                    A_q[r, active] = float(queue_cong_slope)
                A_q[r, n + S + r] = -1.0
        rows_A.append(A_q)
        rows_lb.append(np.full(S * H_slots, -np.inf))
        rows_ub.append(b_q)

    A_all = np.vstack(rows_A)
    lb_all = np.concatenate(rows_lb)
    ub_all = np.concatenate(rows_ub)

    t0 = time.perf_counter()
    res = milp(
        c=c,
        integrality=integrality,
        bounds=Bounds(lb, ub),
        constraints=LinearConstraint(A_all, lb_all, ub_all),
        options={"time_limit": float(time_limit)},
    )
    runtime = time.perf_counter() - t0

    status = "Optimal" if res.success else res.message
    if res.x is None:
        raise RuntimeError(f"MILP failed: {res.message}")

    x_val = res.x[:n]
    chosen = [max(veh_opts[k], key=lambda i: x_val[i]) for k in range(K)]
    obj_val = float(res.fun)
    q_extra = float(np.sum(res.x[n + S:])) if use_q else 0.0

    eval_res = evaluate_plan(sc, options, chosen, weights=weights, z=z)
    eval_res["objective_with_queue_cong"] = float(eval_res["objective"] + weights["w_wait"] * q_extra)
    eval_res["queue_cong_minutes"] = q_extra

    return {
        "status": status,
        "solver_objective": obj_val,
        "runtime_sec": float(runtime),
        "n_options": n,
        "chosen_indices": chosen,
        "eval": eval_res,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--K", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--time-limit", type=int, default=60)
    args = parser.parse_args()

    os.makedirs("results", exist_ok=True)
    ev, loc, xy, stations, load_hr, std_hr, queue_hr = load_data()

    sc = make_scenario(ev, loc, xy, stations, load_hr, std_hr, queue_hr, K=args.K, seed=args.seed)
    opts_hard = build_options(sc, weights=DEFAULT_WEIGHTS, kappa=0.10, use_taper=True)
    res_full = solve_hard_milp(sc, opts_hard, weights=DEFAULT_WEIGHTS, use_plugs=True, z=1.64,
                               queue_cong_slope=10.0, time_limit=args.time_limit)

    sc_20 = make_scenario(ev, loc, xy, stations, load_hr, std_hr, queue_hr, K=20, seed=args.seed)
    opts_20 = build_options(sc_20, weights=DEFAULT_WEIGHTS, kappa=0.10, use_taper=True)
    res_20 = solve_hard_milp(sc_20, opts_20, weights=DEFAULT_WEIGHTS, use_plugs=True, z=1.64,
                             queue_cong_slope=10.0, time_limit=args.time_limit)

    print(f"Hard MILP (K={args.K}): status={res_full['status']}, obj={res_full['solver_objective']:.2f}, "
          f"time={res_full['runtime_sec']:.2f}s, valid={res_full['eval']['valid']}")
    print(f"Hard MILP (K=20) : status={res_20['status']}, obj={res_20['solver_objective']:.2f}, "
          f"time={res_20['runtime_sec']:.2f}s, valid={res_20['eval']['valid']}")

    out = {"full": res_full, "small_K20": res_20, "K": args.K, "seed": args.seed}
    with open("results/hard_results.json", "w") as f:
        json.dump(out, f, indent=2)
    print("Saved results/hard_results.json")


if __name__ == "__main__":
    main()
