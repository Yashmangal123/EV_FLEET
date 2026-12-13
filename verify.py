"""Independent checks for vehicle physics, assignments, resources and weighted objective."""
import argparse
import math

import numpy as np

from easy_lp import MAX_WAIT_SLOTS, ROAD_FACTOR, SLOT_H, SLOT_MIN, SOC_KNEE, SOC_MIN, SOC_TARGET, TAPER_RATE, TOL, checked_weights
from project_io import RESULTS, write_json


def verify_solution(sc, options, vector, objective, weights=None, *, binary=False, plugs=False,
                    z=0.0, kappa=0.0, taper=False, queue_slope=0.0, peaks=None):
    weights = checked_weights(weights)
    if vector is None:
        return {"available": False, "passed": None, "checks": {}}
    x = np.asarray(vector, dtype=float)
    bounds = bool(x.shape == (len(options),) and np.isfinite(x).all()
                  and np.all(x >= -TOL) and np.all(x <= 1 + TOL))
    if not bounds:
        return dict(available=True, passed=False, checks={"variable_bounds": False})
    checks = {"variable_bounds": bounds}
    if binary:
        checks["binary_integrality"] = bool(np.max(np.abs(x - np.rint(x))) <= TOL)
    shape = (sc["S"], sc["H"])
    load, occupancy = np.zeros(shape), np.zeros(shape)
    assignment = np.zeros(sc["K"])
    total_time = total_wait = total_bill = fail_share = 0.0
    min_soc = None
    physics = True
    allocations = []
    for idx in np.flatnonzero(x > 1e-10):
        o, share = options[idx], float(x[idx])
        k = o["vehicle"]
        assignment[k] += share
        v = sc["vehicles"][k]
        allocations.append(dict(option=int(idx), vehicle=k, share=share, kind=o["kind"],
                                station=o["station"], start=o["start"], slots=o["slots"]))
        if o["kind"] == "fail":
            fail_share += share
            continue

        def leg(origin, destination):
            distance = ROAD_FACTOR * math.dist(origin, destination)
            return distance / sc["speed"] * 60, distance * v["cons"] * sc["factor"] * (1 + kappa) / v["B"]

        origin, dest = sc["xy"][[v["origin"], v["dest"]]]
        if o["kind"] == "direct":
            drive, soc_used = leg(origin, dest)
            lowest = v["soc0"] - soc_used
            time_min, wait, bill = drive, 0.0, 0.0
        else:
            s, t, n = o["station"], o["start"], o["slots"]
            if not (0 <= s < sc["S"] and 0 <= t and n > 0 and t + n <= sc["H"]):
                physics = False
                continue
            station = sc["st_xy"][s]
            first_time, first_soc = leg(origin, station)
            last_time, last_soc = leg(station, dest)
            arrival_soc = v["soc0"] - first_soc
            lowest = min(arrival_soc, SOC_TARGET - last_soc)
            arrival = v["dep"] * SLOT_MIN + first_time
            arrival_slot = int(arrival / SLOT_MIN)
            if arrival_slot >= sc["H"]:
                physics = False
                continue
            ready = math.ceil((arrival + sc["Qhat"][s, arrival_slot]) / SLOT_MIN)
            wait = t * SLOT_MIN - arrival
            time_min = first_time + last_time + n * SLOT_MIN
            required = (SOC_TARGET - arrival_soc) * v["B"]
            power = min(v["Pk"], sc["P_station"]) * o["level"]
            if taper:
                bulk_left = max(0.0, SOC_KNEE - arrival_soc) * v["B"]
                taper_left = required - bulk_left
                profile = []
                while bulk_left + taper_left > 1e-9:
                    bulk = min(bulk_left, power * SLOT_H)
                    slowed = min(taper_left, power * TAPER_RATE * (SLOT_H - bulk / power))
                    profile.append((bulk + slowed) / SLOT_H)
                    bulk_left -= bulk
                    taper_left -= slowed
            else:
                expected_slots = math.ceil(required / (power * SLOT_H))
                profile = [required / (expected_slots * SLOT_H)] * expected_slots if expected_slots > 0 else []
            physics &= (SOC_MIN - TOL <= arrival_soc < SOC_TARGET and ready <= t <= ready + MAX_WAIT_SLOTS
                        and len(profile) == n and len(o["profile"]) == n
                        and np.allclose(profile, o["profile"], rtol=0, atol=TOL)
                        and abs(sum(profile) * SLOT_H - required) <= TOL)
            if len(profile) != n:
                continue
            bill = sum(p * sc["price"][t + i] * SLOT_H for i, p in enumerate(profile))
            load[s, t:t + n] += share * np.asarray(profile)
            occupancy[s, t:t + n] += share
        min_soc = lowest if min_soc is None else min(min_soc, lowest)
        physics &= (lowest >= SOC_MIN - TOL and abs(o["min_soc"] - lowest) <= TOL
                    and abs(o["time"] - time_min) <= TOL and abs(o["wait"] - wait) <= TOL
                    and abs(o["bill"] - bill) <= TOL)
        total_time += share * time_min
        total_wait += share * wait
        total_bill += share * bill

    total_load = sc["Lhat"] + load
    robust = total_load + z * sc["Sigma"]
    grid_overloads = int(np.count_nonzero(robust - sc["G"][:, None] > TOL))
    plug_overloads = int(np.count_nonzero(occupancy - sc["plugs"][:, None] > TOL))
    peak = total_load.max(axis=1)
    congestion = queue_slope * sum(max(0, count - 1) for count in occupancy.flat)
    recomputed = float(weights["w_time"] * total_time + weights["w_wait"] * (total_wait + congestion)
                       + weights["w_energy"] * total_bill + weights["w_peak"] * peak.sum()
                       + weights["w_fail"] * fail_share)
    checks.update(one_assignment_per_vehicle=bool(np.max(np.abs(assignment - 1)) <= TOL),
                  served_vehicle_physics=bool(physics), grid_satisfied=grid_overloads == 0,
                  objective_matches=bool(objective is not None and math.isclose(objective, recomputed,
                                                                                rel_tol=1e-9, abs_tol=1e-4)))
    if plugs:
        checks["plug_capacity_satisfied"] = plug_overloads == 0
    if peaks is not None:
        p = np.asarray(peaks)
        checks["peak_epigraph_satisfied"] = bool(np.all(p >= peak - TOL))
        if weights["w_peak"] > 0:
            checks["peak_epigraph_tight"] = bool(np.allclose(p, peak, atol=TOL, rtol=0))
    return dict(available=True, passed=all(checks.values()), checks=checks, objective=recomputed,
                objective_difference=None if objective is None else abs(recomputed - objective),
                minimum_served_soc=min_soc, grid_overloads=grid_overloads, plug_overloads=plug_overloads,
                unserved=fail_share, allocations=allocations)


def selection_vector(options, selection):
    if selection is None:
        return None
    vector = np.zeros(len(options))
    np.add.at(vector, selection, 1)
    return vector


def main():
    from comparison import run_comparison, unexpected_failures
    from easy_lp import load_data, make_scenario

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--K", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--time-limit", type=float, default=60)
    args = parser.parse_args()
    sc = make_scenario(*load_data(), K=args.K, seed=args.seed)
    comparison = run_comparison(sc, time_limit=args.time_limit)
    failures = unexpected_failures(comparison)
    result = dict(K=args.K, seed=args.seed, checks=comparison["relationship_checks"], failures=failures,
                  methods={name: method["verification"] for name, method in comparison["methods"].items()})
    for name, record in result["methods"].items():
        checks = ", ".join(f"{key}={'PASS' if value else 'FAIL'}" for key, value in record["checks"].items())
        print(f"{name} | {checks or 'No solution to check'}")
    print(f"Unexpected verification failures: {failures}")
    write_json(RESULTS / "verification.json", result)
    print("Saved results/verification.json")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
