"""
Comprehensive Experiments:
1. Easy vs Hard & Price of Realism (absolute and %)
2. Ablation Ladder (feature-by-feature impact)
3. Pareto Trade-off Sweep (w_wait vs w_energy)
4. Sensitivity to Grid Limit, Tariff, and Fleet Size K (including Runtime vs K)
"""
import json
import os
from easy_lp import (
    DEFAULT_WEIGHTS,
    build_options,
    evaluate_plan,
    greedy_with_price_baseline,
    load_data,
    make_scenario,
    solve_easy_lp,
)
from hard_milp import solve_hard_milp
from heuristic import solve_heuristic


def main():
    os.makedirs("results", exist_ok=True)
    ev, loc, xy, stations, load_hr, std_hr, queue_hr = load_data()
    sc = make_scenario(ev, loc, xy, stations, load_hr, std_hr, queue_hr, K=100, seed=0)

    opts_easy = build_options(sc, DEFAULT_WEIGHTS, kappa=0.0, use_taper=False)
    lp_base = solve_easy_lp(sc, opts_easy, DEFAULT_WEIGHTS)
    easy_obj = lp_base["objective"]

    ladder = [{"step": "0_Easy_LP", "objective": easy_obj, "por_pct": 0.0}]
    configs = [
        ("1_+Binary", False, 0.0, 0.0, False, 0.0),
        ("2_+Plugs", True, 0.0, 0.0, False, 0.0),
        ("3_+Taper", True, 0.0, 0.0, True, 0.0),
        ("4_+QueueCong", True, 0.0, 0.0, True, 10.0),
        ("5_+Kappa10%", True, 0.10, 0.0, True, 10.0),
        ("6_+RobustZ(FullHard)", True, 0.10, 1.64, True, 10.0),
    ]
    for label, plugs, kap, z_val, tap, q_slope in configs:
        opts_c = build_options(sc, DEFAULT_WEIGHTS, kappa=kap, use_taper=tap)
        r = solve_hard_milp(sc, opts_c, DEFAULT_WEIGHTS, use_plugs=plugs, z=z_val, queue_cong_slope=q_slope, time_limit=45)
        obj_v = r["solver_objective"]
        ladder.append({
            "step": label,
            "objective": obj_v,
            "por_abs": obj_v - easy_obj,
            "por_pct": (obj_v - easy_obj) / easy_obj * 100.0,
            "fail_count": r["eval"]["counts"]["fail"],
            "runtime_sec": r["runtime_sec"],
        })

    pareto = []
    for w_wait, w_en in [(0.5, 2.0), (1.0, 1.5), (2.0, 1.0), (3.0, 0.75), (5.0, 0.5), (8.0, 0.25)]:
        w = dict(w_time=1.0, w_wait=w_wait, w_energy=w_en, w_peak=0.2, w_fail=5000.0)
        opts_p = build_options(sc, w, kappa=0.0, use_taper=False)
        r_p = solve_easy_lp(sc, opts_p, w)
        ev_p = evaluate_plan(sc, opts_p, r_p["rounded_indices"], weights=w)
        pareto.append({
            "w_wait": w_wait,
            "w_energy": w_en,
            "wait_time_min": ev_p["wait_time_min"],
            "energy_bill": ev_p["energy_bill"],
            "trip_time_min": ev_p["trip_time_min"],
        })

    grid_sens = []
    for gm in [0.7, 0.85, 1.0, 1.25, 1.5]:
        sc_g = make_scenario(ev, loc, xy, stations, load_hr, std_hr, queue_hr, K=100, seed=0, grid_mult=gm)
        opts_g = build_options(sc_g, DEFAULT_WEIGHTS, kappa=0.0, use_taper=False)
        lp_g = solve_easy_lp(sc_g, opts_g, DEFAULT_WEIGHTS)
        gr_g = evaluate_plan(sc_g, opts_g, greedy_with_price_baseline(sc_g, opts_g), DEFAULT_WEIGHTS)
        grid_sens.append({
            "grid_mult": gm,
            "lp_obj": lp_g["objective"],
            "greedy_obj": gr_g["objective"],
            "greedy_fail": gr_g["counts"]["fail"],
        })

    tariff_sens = []
    for tm in [0.5, 1.0, 1.5, 2.0]:
        sc_t = make_scenario(ev, loc, xy, stations, load_hr, std_hr, queue_hr, K=100, seed=0, tariff_mult=tm)
        opts_t = build_options(sc_t, DEFAULT_WEIGHTS, kappa=0.0, use_taper=False)
        lp_t = solve_easy_lp(sc_t, opts_t, DEFAULT_WEIGHTS)
        ev_t = evaluate_plan(sc_t, opts_t, lp_t["rounded_indices"], DEFAULT_WEIGHTS)
        tariff_sens.append({"tariff_mult": tm, "lp_obj": lp_t["objective"], "energy_bill": ev_t["energy_bill"]})

    scaling = []
    for K_val in [20, 50, 100, 150]:
        sc_k = make_scenario(ev, loc, xy, stations, load_hr, std_hr, queue_hr, K=K_val, seed=0)
        opts_ek = build_options(sc_k, DEFAULT_WEIGHTS, kappa=0.0, use_taper=False)
        opts_hk = build_options(sc_k, DEFAULT_WEIGHTS, kappa=0.10, use_taper=True)
        r_ek = solve_easy_lp(sc_k, opts_ek, DEFAULT_WEIGHTS)
        r_hk = solve_hard_milp(sc_k, opts_hk, DEFAULT_WEIGHTS, use_plugs=True, z=1.64, queue_cong_slope=10.0, time_limit=45)
        r_sk = solve_heuristic(sc_k, opts_hk, DEFAULT_WEIGHTS, z=1.64, queue_cong_slope=10.0, seed=0)
        scaling.append({
            "K": K_val,
            "lp_time": r_ek["runtime_sec"],
            "milp_time": r_hk["runtime_sec"],
            "heur_time": r_sk["runtime_sec"],
            "lp_obj": r_ek["objective"],
            "milp_obj": r_hk["solver_objective"],
            "heur_obj": r_sk["objective"],
        })

    out = {
        "ablation_ladder": ladder,
        "pareto": pareto,
        "grid_sensitivity": grid_sens,
        "tariff_sensitivity": tariff_sens,
        "scaling": scaling,
    }
    with open("results/experiments_results.json", "w") as f:
        json.dump(out, f, indent=2)
    print("Saved results/experiments_results.json")


if __name__ == "__main__":
    main()
