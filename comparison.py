"""One reproducible comparison of EASY and HARD methods on an identical fleet."""
import time

from easy_lp import build_options, checked_weights, evaluate_plan, greedy_with_price_baseline, nearest_station_baseline, solve_easy_lp
from hard_milp import HARD_KAPPA, HARD_QUEUE_SLOPE, HARD_Z, solve_hard_milp
from heuristic import solve_heuristic
from model_matrix import grid_headroom
from verify import selection_vector, verify_solution

HARD_CHECKS = dict(plugs=True, z=HARD_Z, kappa=HARD_KAPPA, taper=True, queue_slope=HARD_QUEUE_SLOPE)


def percent_difference(reference, value):
    return None if reference is None or reference <= 0 or value is None else 100 * (value - reference) / reference


def run_comparison(sc, weights=None, time_limit=15, iters=1500):
    weights = checked_weights(weights)
    easy = build_options(sc, weights)
    hard = build_options(sc, weights, kappa=HARD_KAPPA, use_taper=True)
    methods = {}
    lp = solve_easy_lp(sc, easy, weights)

    def record(name, options, evaluation, status, runtime, objective, vector, *, optimal=False,
               bound=None, gap=None, message=None, peaks=None, binary=False, model=None):
        verification = verify_solution(sc, options, vector, objective, weights, binary=binary,
                                       peaks=peaks, **(model or {}))
        methods[name] = dict(status=status, message=message, runtime_sec=runtime, optimal=optimal,
                             objective=objective, dual_bound=bound, mip_gap=gap, eval=evaluation,
                             verification=verification)

    def fractional(name, opts, result, hard_model=False):
        evaluation = None
        if result["success"]:
            evaluation = evaluate_plan(sc, opts, weights=weights, fractions=result["x"],
                                       z=HARD_Z if hard_model else 0.0, check_plugs=hard_model,
                                       queue_cong_slope=HARD_QUEUE_SLOPE if hard_model else 0.0)
        record(name, opts, evaluation, "Optimal" if result["success"] else "Infeasible" if result["status_code"] == 2
               else "Solver error", result["runtime_sec"], result["objective"], result["x"], optimal=result["success"],
               message=result["status"], peaks=result["peaks"], model=HARD_CHECKS if hard_model else None)
        methods[name]["fractional_vehicles"] = result["fractional_vehicles"]

    fractional("easy_lp", easy, lp)
    for name, chooser in (("nearest", lambda: nearest_station_baseline(sc, easy)),
                          ("greedy", lambda: greedy_with_price_baseline(sc, easy, weights)),
                          ("rounded", lambda: lp["rounded_indices"])):
        t0 = time.perf_counter()
        selection = chooser()
        elapsed = lp["rounding_runtime_sec"] if name == "rounded" else time.perf_counter() - t0
        evaluation = evaluate_plan(sc, easy, selection, weights) if selection is not None else None
        record(name, easy, evaluation, "Rule" if evaluation else "Unavailable", elapsed,
               evaluation["objective"] if evaluation else None, selection_vector(easy, selection), binary=True)

    hard_lp = solve_easy_lp(sc, hard, weights, use_plugs=True, z=HARD_Z, queue_cong_slope=HARD_QUEUE_SLOPE)
    fractional("hard_relaxation", hard, hard_lp, hard_model=True)
    milp = solve_hard_milp(sc, hard, weights, time_limit=time_limit)
    record("hard_milp", hard, milp["eval"], milp["status"], milp["runtime_sec"], milp["incumbent_objective"], milp["x"],
           optimal=milp["optimal"], bound=milp["dual_bound"], gap=milp["mip_gap"], message=milp["message"],
           binary=True, model=HARD_CHECKS)
    methods["hard_milp"].update(raw_solver_objective=milp["solver_objective"],
                                verified_mip_gap=milp["incumbent_gap"],
                                auxiliary_objective_slack=milp["auxiliary_objective_slack"])
    sa = solve_heuristic(sc, hard, weights, seed=sc["seed"], iters=iters)
    record("heuristic", hard, sa["eval"], sa["status"], sa["runtime_sec"], sa["objective"],
           selection_vector(hard, sa["chosen_indices"]), binary=True, model=HARD_CHECKS)

    def ordering(low, high):
        lo, hi = methods[low], methods[high]
        if lo["objective"] is None or not hi["verification"]["passed"]:
            return None
        return lo["objective"] <= hi["objective"] + 1e-4

    robust_excess = int((grid_headroom(sc, HARD_Z) < -1e-6).sum())
    nominal_excess = int((grid_headroom(sc) < -1e-6).sum())
    easy_obj, hard_obj, sa_obj = lp["objective"], milp["incumbent_objective"], sa["objective"]
    candidate_upper = min((v for v in (hard_obj, sa_obj) if v is not None), default=None)
    candidate_lower = max((v for v in (hard_lp["objective"], milp["dual_bound"]) if v is not None), default=None)
    bound_ordering = (candidate_lower <= candidate_upper + 1e-4
                      if candidate_lower is not None and candidate_upper is not None else None)
    if milp["optimal"] and bound_ordering:
        candidate_lower = candidate_upper = hard_obj
    return dict(params=dict(K=sc["K"], seed=sc["seed"], grid_mult=sc["grid_mult"], tariff_mult=sc["tariff_mult"],
                            weights=weights, milp_time_limit=time_limit, annealing_iters=iters,
                            kappa=HARD_KAPPA, robust_z=HARD_Z, queue_slope=HARD_QUEUE_SLOPE),
                discarded_draws=sc["discarded_draws"], nominal_background_overloads=nominal_excess,
                robust_background_overloads=robust_excess, methods=methods,
                relationship_checks=dict(easy_lp_le_greedy=ordering("easy_lp", "greedy"),
                                         hard_relaxation_le_milp=ordering("hard_relaxation", "hard_milp"),
                                         hard_relaxation_le_heuristic=ordering("hard_relaxation", "heuristic"),
                                         proven_milp_le_heuristic=ordering("hard_milp", "heuristic") if milp["optimal"] else None,
                                         hard_bounds_ordered=bound_ordering),
                price_of_realism=dict(incumbent_abs=None if hard_obj is None or easy_obj is None else hard_obj - easy_obj,
                                      incumbent_pct=percent_difference(easy_obj, hard_obj),
                                      lower_pct=percent_difference(easy_obj, candidate_lower),
                                      upper_pct=percent_difference(easy_obj, candidate_upper),
                                      exact=bool(easy_obj is not None and easy_obj > 0 and milp["optimal"])),
                heuristic_vs_incumbent_pct=percent_difference(hard_obj, sa_obj),
                heuristic_vs_bound_pct=percent_difference(candidate_lower, sa_obj))


def unexpected_failures(comparison):
    failures = []
    for name, result in comparison["methods"].items():
        check = result["verification"]
        failed = [item for item, passed in check["checks"].items() if not passed]
        nominal = name in ("easy_lp", "nearest", "greedy", "rounded")
        background = comparison[f"{'nominal' if nominal else 'robust'}_background_overloads"]
        if name in ("nearest", "rounded") or background:
            failed = [item for item in failed if item != "grid_satisfied"]
        if failed:
            failures.append(f"{name}: {', '.join(failed)}")
        if not check["available"]:
            expected = ((background and result["status"] in ("Infeasible", "Background grid infeasible"))
                        or result["status"] == "Limit reached" or (name == "rounded" and background))
            if not expected:
                failures.append(f"{name}: {result['status']}")
    failures.extend(name for name, passed in comparison["relationship_checks"].items() if passed is False)
    return failures


def print_comparison(comparison):
    for name, r in comparison["methods"].items():
        e = r["eval"]
        stats = (f"served={e['served']:.6g} unserved={e['unserved']:.6g} "
                 f"grid={e['grid_overloads']} plugs={e['plug_overloads']}") if e else "no solution"
        print(f"{name:16s} | {r['status']} | objective={r['objective']} bound={r['dual_bound']} "
              f"gap={r['mip_gap']} raw={r.get('raw_solver_objective')} | {r['runtime_sec']:.4f}s | {stats} | verified={r['verification']['passed']}")
    print(f"Price of Realism {comparison['price_of_realism']}")
    print(f"Background overloads: nominal={comparison['nominal_background_overloads']} "
          f"robust={comparison['robust_background_overloads']}")
    print(f"Unexpected verification failures {unexpected_failures(comparison)}")
