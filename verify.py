"""
Independent Verification of Easy LP, Hard MILP, and Heuristic Solutions.
Re-checks every constraint and recomputes the objective from scratch.
"""
import json
import os
import numpy as np
from easy_lp import (
    DEFAULT_WEIGHTS,
    SOC_MIN,
    build_options,
    evaluate_plan,
    load_data,
    make_scenario,
    solve_easy_lp,
)
from hard_milp import solve_hard_milp
from heuristic import solve_heuristic


def check_solution(name, sc, options, chosen, solver_obj, z=0.0, queue_cong_slope=0.0, check_plugs=False):
    K, S, H_slots = sc["K"], sc["S"], sc["H"]
    checks = {}

    checks["all_vehicles_served_once"] = (len(chosen) == K and all(options[chosen[k]]["vehicle"] == k for k in range(K)))
    checks["soc_above_15pct"] = all(options[idx]["min_soc"] >= SOC_MIN - 1e-9 for idx in chosen)

    ev_res = evaluate_plan(sc, options, chosen, weights=DEFAULT_WEIGHTS, z=z)
    checks["grid_limit_satisfied"] = (ev_res["grid_overloads"] == 0)
    checks["plug_limit_satisfied"] = (ev_res["plug_overloads"] == 0) if check_plugs else True

    recomputed = ev_res["objective"]
    if queue_cong_slope > 0:
        plug_use = np.zeros((S, H_slots), dtype=int)
        for idx in chosen:
            o = options[idx]
            if o["kind"] == "station":
                plug_use[o["station"], o["start"]:o["start"] + o["slots"]] += 1
        q_extra = float(np.sum(np.maximum(plug_use - 1, 0) * queue_cong_slope))
        recomputed += DEFAULT_WEIGHTS["w_wait"] * q_extra

    diff = abs(recomputed - solver_obj)
    checks["objective_matches_solver"] = (diff <= 1e-2)

    print(f"\n=== Verification: {name} ===")
    print(f"  Solver Obj: {solver_obj:.2f} | Recomputed Obj: {recomputed:.2f} | Diff: {diff:.4f}")
    for k, v in checks.items():
        print(f"  [{ 'PASS' if v else 'FAIL' }] {k}")
    return {"checks": checks, "solver_obj": solver_obj, "recomputed_obj": recomputed, "diff": diff}


def main():
    os.makedirs("results", exist_ok=True)
    ev, loc, xy, stations, load_hr, std_hr, queue_hr = load_data()
    sc = make_scenario(ev, loc, xy, stations, load_hr, std_hr, queue_hr, K=100, seed=0)

    opts_easy = build_options(sc, weights=DEFAULT_WEIGHTS, kappa=0.0, use_taper=False)
    lp_res = solve_easy_lp(sc, opts_easy, weights=DEFAULT_WEIGHTS)
    x = np.array(lp_res["x"])
    peaks = np.array(lp_res["peaks"])

    c1_err = max(abs(sum(x[i] for i, o in enumerate(opts_easy) if o["vehicle"] == k) - 1.0) for k in range(sc["K"]))
    charge_lp = np.zeros((sc["S"], sc["H"]))
    for i, o in enumerate(opts_easy):
        if o["kind"] == "station":
            charge_lp[o["station"], o["start"]:o["start"] + o["slots"]] += o["power"] * x[i]
    lp_grid_viol = int(np.sum(sc["Lhat"] + charge_lp > sc["G"][:, None] + 1e-5))
    lp_recomp = float(sum(o["cost"] * x[i] for i, o in enumerate(opts_easy)) + DEFAULT_WEIGHTS["w_peak"] * peaks.sum())

    lp_checks = {
        "solver_optimal": bool(lp_res["success"]),
        "C1_sum_to_1": bool(c1_err < 1e-6),
        "C3_grid_limit": bool(lp_grid_viol == 0),
        "soc_above_15pct": bool(all(o["min_soc"] >= SOC_MIN - 1e-9 for o in opts_easy)),
        "objective_matches_solver": bool(abs(lp_recomp - lp_res["objective"]) < 1e-2),
    }
    print("\n=== Verification: Easy LP (Continuous) ===")
    print(f"  Status: {lp_res['status']} | Solver Obj: {lp_res['objective']:.2f} | Recomputed: {lp_recomp:.2f}")
    for k, v in lp_checks.items():
        print(f"  [{ 'PASS' if v else 'FAIL' }] {k}")

    opts_hard = build_options(sc, weights=DEFAULT_WEIGHTS, kappa=0.10, use_taper=True)
    hard_res = solve_hard_milp(sc, opts_hard, weights=DEFAULT_WEIGHTS, use_plugs=True, z=1.64, queue_cong_slope=10.0)
    heur_res = solve_heuristic(sc, opts_hard, weights=DEFAULT_WEIGHTS, z=1.64, queue_cong_slope=10.0, seed=0)

    hard_ver = check_solution("Hard MILP", sc, opts_hard, hard_res["chosen_indices"], hard_res["solver_objective"],
                              z=1.64, queue_cong_slope=10.0, check_plugs=True)
    heur_ver = check_solution("Heuristic SA", sc, opts_hard, heur_res["chosen_indices"], heur_res["objective"],
                              z=1.64, queue_cong_slope=10.0, check_plugs=True)

    gap_pct = (heur_res["objective"] - hard_res["solver_objective"]) / hard_res["solver_objective"] * 100.0
    print(f"\nHeuristic vs Hard MILP Gap: {gap_pct:.2f}%")

    out = {
        "easy_lp": lp_checks,
        "hard_milp": hard_ver,
        "heuristic": heur_ver,
        "heuristic_vs_milp_gap_pct": float(gap_pct),
    }
    with open("results/verification.json", "w") as f:
        json.dump(out, f, indent=2)
    print("Saved results/verification.json")


if __name__ == "__main__":
    main()
