"""HARD MILP with binary assignments, plug limits, taper and safety margins."""
import argparse
import time

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import vstack

from easy_lp import TOL, add_weight_args, build_options, checked_weights, evaluate_plan, load_data, make_scenario, weights_from_args
from model_matrix import by_vehicle, instance
from project_io import RESULTS, write_json

HARD_KAPPA = 0.10
HARD_Z = 1.64
HARD_QUEUE_SLOPE = 10.0


def finite_or_none(value):
    return float(value) if value is not None and np.isfinite(value) else None


def solve_hard_milp(sc, options, weights=None, use_plugs=True, z=HARD_Z,
                    queue_cong_slope=HARD_QUEUE_SLOPE, time_limit=60):
    weights = checked_weights(weights)
    if not np.isfinite(time_limit) or time_limit <= 0:
        raise ValueError("MILP time limit must be positive and finite")
    n = len(options)
    c, aeq, aub, bub = instance(sc, options, weights, plugs=use_plugs, z=z, congestion=queue_cong_slope)
    upper = np.r_[np.ones(n), np.full(len(c) - n, np.inf)]
    integrality = np.r_[np.ones(n, dtype=int), np.zeros(len(c) - n, dtype=int)]
    targets = np.ones(sc["K"])
    constraint = LinearConstraint(vstack((aeq, aub), format="csc"),
                                  np.r_[targets, np.full(len(bub), -np.inf)], np.r_[targets, bub])
    t0 = time.perf_counter()
    res = milp(c, integrality=integrality, bounds=Bounds(np.zeros(len(c)), upper),
               constraints=constraint, options={"time_limit": float(time_limit), "mip_rel_gap": 0.0})
    runtime = time.perf_counter() - t0
    out = dict(status={0: "Optimal", 1: "Limit reached", 2: "Infeasible", 3: "Unbounded"}.get(res.status, "Solver error"),
               status_code=int(res.status), message=res.message, optimal=bool(res.status == 0),
               has_incumbent=res.x is not None, solver_objective=finite_or_none(res.fun),
               incumbent_objective=None, incumbent_gap=None, auxiliary_objective_slack=None,
               dual_bound=finite_or_none(getattr(res, "mip_dual_bound", None)),
               mip_gap=finite_or_none(getattr(res, "mip_gap", None)),
               node_count=finite_or_none(getattr(res, "mip_node_count", None)), runtime_sec=runtime,
               n_options=n, chosen_indices=None, x=None, integrality_error=None, eval=None)
    if res.x is not None:
        x = res.x[:n]
        error = float(np.max(np.abs(x - np.rint(x))))
        if not np.isfinite(x).all() or error > TOL or np.any((x < -TOL) | (x > 1 + TOL)):
            raise RuntimeError(f"Invalid binary incumbent from HiGHS, integrality error {error}")
        groups = by_vehicle(sc["K"], options)
        if any(abs(x[group].sum() - 1) > TOL for group in groups):
            raise RuntimeError("HiGHS incumbent violates vehicle assignment")
        chosen = [max(group, key=x.__getitem__) for group in groups]
        e = evaluate_plan(sc, options, chosen, weights, z, check_plugs=use_plugs,
                          queue_cong_slope=queue_cong_slope)
        if (not e["valid"] or not np.isfinite(res.x).all() or np.any(res.x < -TOL)
                or np.any(aub @ res.x > bub + TOL)
                or not np.isclose(c @ res.x, res.fun, rtol=1e-9, atol=1e-4)):
            raise RuntimeError(f"HiGHS incumbent failed feasibility or raw objective checks: {res.message}")
        # A time-limited incumbent can leave the peak or queue epigraph above its minimum.
        # Tightening them keeps the same binary schedule feasible and improves its upper bound.
        objective = e["objective"]
        if objective > res.fun + 1e-4 or (out["optimal"] and abs(res.fun - objective) > 1e-4):
            raise RuntimeError("HiGHS objective is inconsistent with the independently evaluated schedule")
        bound = out["dual_bound"]
        gap = (max(0.0, objective - bound) / abs(objective) if objective else 0.0) if bound is not None else None
        out.update(chosen_indices=chosen, x=x.tolist(), integrality_error=error, eval=e,
                   incumbent_objective=objective, incumbent_gap=gap, auxiliary_objective_slack=float(res.fun - objective))
    return out


def print_milp(label, result):
    e = result["eval"]
    print(f"{label} | {result['status']} | incumbent={result['incumbent_objective']} "
          f"| raw solver objective={result['solver_objective']} | bound={result['dual_bound']} "
          f"| solver gap={result['mip_gap']} | incumbent gap={result['incumbent_gap']} | {result['runtime_sec']:.3f}s")
    if e:
        print(f"  served={e['served']} unserved={e['unserved']} grid={e['grid_overloads']} "
              f"plugs={e['plug_overloads']} valid={e['valid']}")
    else:
        print(f"  {result['message']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--K", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--time-limit", type=float, default=60)
    add_weight_args(parser)
    args = parser.parse_args()
    data = load_data()
    weights = weights_from_args(args)

    def run(k):
        sc = make_scenario(*data, K=k, seed=args.seed)
        options = build_options(sc, weights, kappa=HARD_KAPPA, use_taper=True)
        result = solve_hard_milp(sc, options, weights, time_limit=args.time_limit)
        print_milp(f"HARD MILP K={k} seed={args.seed}", result)
        return result

    full = run(args.K)
    small = full if args.K == 20 else run(20)
    write_json(RESULTS / "hard_results.json", dict(full=full, small_K20=small, K=args.K,
                                                   seed=args.seed, weights=weights, time_limit=args.time_limit))
    print("Saved results/hard_results.json")
    return int(any(r["status_code"] not in (0, 1, 2) for r in (full, small)))


if __name__ == "__main__":
    raise SystemExit(main())
