"""
Easy Problem (Linear Program) + Baselines + Scenario/Option Builders.
Reuses and cleans up easy_lp_short.py with CLI args, integrality reporting,
rounding check, shadow prices, baselines (nearest, greedy), and JSON export.
"""
import argparse
import json
import math
import os
import time
import numpy as np
import pandas as pd
from scipy.optimize import linprog

H = 64                       # [CHOICE] 64 slots of 15 min (08:00 -> 24:00)
START_HOUR = 8               # [CHOICE] slot 0 = 08:00
SLOT_H = 0.25                # [CHOICE] 15 min = 0.25 hour
SOC_MIN = 0.15               # [RULE] battery SOC never below 15%
SOC_TARGET = 0.80            # [RULE] charge up to 80%
ROAD_FACTOR = 1.25           # [ASSUMED] road distance = 1.25 * Euclidean
MAX_WAIT_SLOTS = 8           # [ASSUMED] max deliberate delay = 2 hours (8 slots)
LEVELS = [1.0, 0.5, 0.33]    # [CHOICE] full, half, one-third charging power
GRID_SHARE = 0.4             # [ASSUMED] grid feeds 40% of plugs at mean rate above Lhat
DEFAULT_WEIGHTS = dict(w_time=1.0, w_wait=2.0, w_energy=1.0, w_peak=0.2, w_fail=5000.0)


def load_data(ev_path="ev_charging_dataset.csv", loc_path="location_dataset.csv"):
    ev = pd.read_csv(ev_path)
    loc = pd.read_csv(loc_path)
    xy = loc["Coordinates"].str.strip("()").str.split(",", expand=True).astype(float).to_numpy()
    stations = loc.index[loc["Type"] == "Power Plant"].tolist()
    hour = pd.to_datetime(ev["Date_Time"]).dt.hour
    load_by_hour = ev.groupby(hour)["Charging_Load_kW"].mean().reindex(range(24)).to_numpy()
    std_by_hour = ev.groupby(hour)["Charging_Load_kW"].std().reindex(range(24)).to_numpy()
    queue_by_hour = ev.groupby(hour)["Queue_Time_mins"].mean().reindex(range(24)).to_numpy()
    return ev, loc, xy, stations, load_by_hour, std_by_hour, queue_by_hour


def road_dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1]) * ROAD_FACTOR


def make_scenario(ev, loc, xy, stations, load_by_hour, std_by_hour, queue_by_hour,
                  K=100, seed=0, grid_mult=1.0, tariff_mult=1.0):
    rng = np.random.default_rng(seed)
    S = len(stations)
    st_xy = xy[stations]

    speed = 55.0 / (1.0 + 0.06 * float(ev["Traffic_Data"].mean()))
    factor = (1.0 + 0.03 * float(ev["Traffic_Data"].mean())) * (
        1.0 + 0.005 * abs(float(ev["Temperature_C"].mean()) - 22.0)
    )

    clock = START_HOUR + np.arange(H) * SLOT_H
    hour_of_slot = (clock % 24).astype(int)
    base_price = np.where((clock >= 17) & (clock < 21), 14.0, np.where((clock >= 11) & (clock < 17), 9.0, 6.0))
    price = base_price * tariff_mult

    busy = rng.uniform(0.8, 1.2, S)[:, None]
    Lhat = busy * load_by_hour[hour_of_slot]
    Sigma = busy * std_by_hour[hour_of_slot]
    Qhat = busy * queue_by_hour[hour_of_slot]

    plugs = np.maximum(rng.choice(ev["Station_Capacity_EV"].to_numpy(), S), 2).astype(int)
    P_station = float(ev["Charging_Rate_kW"].max())
    G = (Lhat.mean(axis=1) + GRID_SHARE * plugs * float(ev["Charging_Rate_kW"].mean())) * grid_mult

    vehicles = []
    for k in range(K):
        while True:
            row = int(rng.integers(0, len(ev)))
            origin = int(rng.integers(0, len(loc)))
            dest = int(rng.integers(0, len(loc)))
            if origin == dest:
                continue
            dep = int(rng.integers(0, 16) if rng.random() < 0.4 else rng.integers(16, 40))
            v = {
                "id": k,
                "B": float(ev["Battery_Capacity_kWh"].iloc[row]),
                "soc0": float(ev["State_of_Charge_%"].iloc[row]) / 100.0,
                "cons": float(ev["Energy_Consumption_Rate_kWh/km"].iloc[row]),
                "Pk": float(ev["Charging_Rate_kW"].iloc[row]),
                "origin": origin,
                "dest": dest,
                "dep": dep,
            }
            if has_feasible_option(v, xy, st_xy, speed, factor, P_station):
                vehicles.append(v)
                break

    return {
        "K": K, "H": H, "S": S, "seed": seed,
        "xy": xy, "stations": stations, "st_xy": st_xy,
        "loc_names": loc["Location"].tolist(),
        "speed": speed, "factor": factor,
        "clock": clock, "price": price,
        "Lhat": Lhat, "Sigma": Sigma, "Qhat": Qhat,
        "plugs": plugs, "P_station": P_station, "G": G,
        "vehicles": vehicles,
    }


def has_feasible_option(v, xy, st_xy, speed, factor, P_station):
    d = road_dist(xy[v["origin"]], xy[v["dest"]])
    if v["soc0"] - d * v["cons"] * factor / v["B"] >= SOC_MIN:
        return True
    for s in range(len(st_xy)):
        d1 = road_dist(xy[v["origin"]], st_xy[s])
        soc_arr = v["soc0"] - d1 * v["cons"] * factor / v["B"]
        if soc_arr < SOC_MIN or soc_arr >= SOC_TARGET:
            continue
        d2 = road_dist(st_xy[s], xy[v["dest"]])
        if SOC_TARGET - d2 * v["cons"] * factor / v["B"] < SOC_MIN:
            continue
        t1 = d1 / speed * 60.0
        arrive = v["dep"] + math.ceil(t1 / 15.0)
        if arrive < H:
            return True
    return False


def build_options(sc, weights=None, kappa=0.0, use_taper=False):
    if weights is None:
        weights = DEFAULT_WEIGHTS
    options = []
    xy, st_xy = sc["xy"], sc["st_xy"]
    speed, factor = sc["speed"], sc["factor"] * (1.0 + kappa)
    price, Qhat = sc["price"], sc["Qhat"]
    P_station = sc["P_station"]

    for v in sc["vehicles"]:
        k = v["id"]
        B, soc0, cons, Pk = v["B"], v["soc0"], v["cons"], v["Pk"]
        origin, dest, dep = v["origin"], v["dest"], v["dep"]

        d = road_dist(xy[origin], xy[dest])
        soc_end = soc0 - d * cons * factor / B
        if soc_end >= SOC_MIN:
            t_trip = d / speed * 60.0
            cost = weights["w_time"] * t_trip
            options.append({
                "vehicle": k, "kind": "direct", "station": -1, "start": 0, "slots": 0,
                "power": 0.0, "time": t_trip, "wait": 0.0, "bill": 0.0,
                "cost": cost, "min_soc": soc_end,
            })

        for s in range(sc["S"]):
            d1 = road_dist(xy[origin], st_xy[s])
            soc_arr = soc0 - d1 * cons * factor / B
            if soc_arr < SOC_MIN or soc_arr >= SOC_TARGET:
                continue
            d2 = road_dist(st_xy[s], xy[dest])
            soc_dest = SOC_TARGET - d2 * cons * factor / B
            if soc_dest < SOC_MIN:
                continue
            t1 = d1 / speed * 60.0
            t2 = d2 / speed * 60.0
            arrive = dep + math.ceil(t1 / 15.0)
            if arrive >= H:
                continue
            energy = B * (SOC_TARGET - soc_arr)
            for level in LEVELS:
                p_nom = level * min(Pk, P_station)
                if use_taper:
                    soc_knee = 0.65
                    e_bulk = max(0.0, min(soc_knee, SOC_TARGET) - max(soc_arr, 0.0)) * B
                    e_taper = max(0.0, energy - e_bulk)
                    hours_needed = e_bulk / p_nom + e_taper / (0.6 * p_nom)
                    slots = math.ceil(hours_needed / SLOT_H)
                else:
                    slots = math.ceil(energy / (p_nom * SLOT_H))
                if slots <= 0 or arrive + slots > H:
                    continue
                power = energy / (slots * SLOT_H)
                for t in range(arrive, min(arrive + MAX_WAIT_SLOTS, H - slots) + 1):
                    t_trip = t1 + t2 + slots * 15.0
                    wait = float(Qhat[s, arrive]) + (t - arrive) * 15.0
                    bill = float(price[t:t + slots].sum()) * power * SLOT_H
                    cost = weights["w_time"] * t_trip + weights["w_wait"] * wait + weights["w_energy"] * bill
                    options.append({
                        "vehicle": k, "kind": "station", "station": s, "start": t, "slots": slots,
                        "power": power, "time": t_trip, "wait": wait, "bill": bill,
                        "cost": cost, "min_soc": min(soc_arr, soc_dest),
                    })

        options.append({
            "vehicle": k, "kind": "fail", "station": -1, "start": 0, "slots": 0,
            "power": 0.0, "time": 0.0, "wait": 0.0, "bill": 0.0,
            "cost": weights["w_fail"], "min_soc": 1.0,
        })
    return options


def solve_easy_lp(sc, options, weights=None):
    if weights is None:
        weights = DEFAULT_WEIGHTS
    K, S, H_slots = sc["K"], sc["S"], sc["H"]
    n = len(options)
    c = np.array([o["cost"] for o in options] + [weights["w_peak"]] * S, dtype=float)

    A_eq = np.zeros((K, n + S))
    for i, o in enumerate(options):
        A_eq[o["vehicle"], i] = 1.0
    b_eq = np.ones(K)

    A_grid = np.zeros((S * H_slots, n + S))
    for i, o in enumerate(options):
        if o["kind"] == "station":
            A_grid[o["station"] * H_slots + o["start"]:o["station"] * H_slots + o["start"] + o["slots"], i] = o["power"]
    b_grid = np.maximum(sc["G"][:, None] - sc["Lhat"], 0.0).flatten()

    A_peak = A_grid.copy()
    for s in range(S):
        A_peak[s * H_slots:(s + 1) * H_slots, n + s] = -1.0
    b_peak = -sc["Lhat"].flatten()

    t0 = time.perf_counter()
    res = linprog(
        c,
        A_ub=np.vstack([A_grid, A_peak]),
        b_ub=np.concatenate([b_grid, b_peak]),
        A_eq=A_eq,
        b_eq=b_eq,
        bounds=[(0.0, 1.0)] * n + [(0.0, None)] * S,
        method="highs",
    )
    runtime = time.perf_counter() - t0

    x = res.x[:n]
    peaks = res.x[n:]

    frac_vehicles = 0
    chosen_rounded = []
    for k in range(K):
        idxs = [i for i, o in enumerate(options) if o["vehicle"] == k]
        vals = x[idxs]
        if np.max(vals) < 1.0 - 1e-6:
            frac_vehicles += 1
        best_i = idxs[int(np.argmax(vals))]
        chosen_rounded.append(best_i)

    marginals = -res.ineqlin.marginals[:S * H_slots] if hasattr(res, "ineqlin") else np.zeros(S * H_slots)
    max_shadow = float(np.max(marginals))
    max_idx = int(np.argmax(marginals))
    binding_slots = int(np.sum(marginals > 1e-6))

    return {
        "status": res.message,
        "success": bool(res.success),
        "objective": float(res.fun),
        "runtime_sec": float(runtime),
        "n_options": n,
        "x": x.tolist(),
        "peaks": peaks.tolist(),
        "fractional_vehicles": frac_vehicles,
        "is_integral": frac_vehicles == 0,
        "rounded_indices": chosen_rounded,
        "max_shadow_price": max_shadow,
        "max_shadow_station": int(max_idx // H_slots),
        "max_shadow_slot": int(max_idx % H_slots),
        "binding_grid_slots": binding_slots,
    }


def evaluate_plan(sc, options, chosen_indices, weights=None, z=0.0):
    if weights is None:
        weights = DEFAULT_WEIGHTS
    S, H_slots = sc["S"], sc["H"]
    charge_load = np.zeros((S, H_slots))
    plug_use = np.zeros((S, H_slots), dtype=int)
    trip_time, wait_time, bill, fail_cost = 0.0, 0.0, 0.0, 0.0
    counts = {"direct": 0, "station": 0, "fail": 0}

    for idx in chosen_indices:
        o = options[idx]
        counts[o["kind"]] += 1
        if o["kind"] == "fail":
            fail_cost += weights["w_fail"]
        elif o["kind"] == "direct":
            trip_time += o["time"]
        else:
            trip_time += o["time"]
            wait_time += o["wait"]
            bill += o["bill"]
            s = o["station"]
            charge_load[s, o["start"]:o["start"] + o["slots"]] += o["power"]
            plug_use[s, o["start"]:o["start"] + o["slots"]] += 1

    total_load = sc["Lhat"] + charge_load
    peaks = total_load.max(axis=1)
    eff_limit = sc["G"][:, None] - z * sc["Sigma"]
    grid_overloads = int(np.sum(total_load > eff_limit + 1e-6))
    plug_overloads = int(np.sum(plug_use > sc["plugs"][:, None]))

    obj = (
        weights["w_time"] * trip_time
        + weights["w_wait"] * wait_time
        + weights["w_energy"] * bill
        + weights["w_peak"] * float(peaks.sum())
        + fail_cost
    )
    return {
        "objective": float(obj),
        "trip_time_min": float(trip_time),
        "wait_time_min": float(wait_time),
        "energy_bill": float(bill),
        "peak_sum_kw": float(peaks.sum()),
        "fail_cost": float(fail_cost),
        "counts": counts,
        "grid_overloads": grid_overloads,
        "plug_overloads": plug_overloads,
        "valid": (grid_overloads == 0 and plug_overloads == 0),
        "charge_load": charge_load.tolist(),
    }


def nearest_station_baseline(sc, options):
    K = sc["K"]
    chosen = []
    for k in range(K):
        v_opts = [(i, o) for i, o in enumerate(options) if o["vehicle"] == k]
        direct = [i for i, o in v_opts if o["kind"] == "direct"]
        if direct:
            chosen.append(direct[0])
            continue
        st_opts = [(i, o) for i, o in v_opts if o["kind"] == "station"]
        if st_opts:
            best_i = min(st_opts, key=lambda pair: (pair[1]["time"] + pair[1]["wait"], pair[1]["start"]))[0]
            chosen.append(best_i)
        else:
            chosen.append([i for i, o in v_opts if o["kind"] == "fail"][0])
    return chosen


def greedy_with_price_baseline(sc, options, weights=None, lam=0.5):
    if weights is None:
        weights = DEFAULT_WEIGHTS
    S, H_slots = sc["S"], sc["H"]
    used_load = np.zeros((S, H_slots))
    headroom = np.maximum(sc["G"][:, None] - sc["Lhat"], 0.0)
    order = sorted(sc["vehicles"], key=lambda v: v["dep"])
    chosen = [None] * sc["K"]

    for v in order:
        k = v["id"]
        v_opts = [(i, o) for i, o in enumerate(options) if o["vehicle"] == k]
        best_i, best_score = None, float("inf")
        for i, o in v_opts:
            if o["kind"] == "station":
                s, t, sl = o["station"], o["start"], o["slots"]
                if np.any(used_load[s, t:t + sl] + o["power"] > headroom[s, t:t + sl] + 1e-6):
                    continue
                util = float(np.mean((used_load[s, t:t + sl] + o["power"]) / np.maximum(headroom[s, t:t + sl], 1e-6)))
                score = o["cost"] + weights["w_energy"] * o["bill"] * lam * util
            else:
                score = o["cost"]
            if score < best_score:
                best_score = score
                best_i = i
        chosen[k] = best_i
        o_sel = options[best_i]
        if o_sel["kind"] == "station":
            used_load[o_sel["station"], o_sel["start"]:o_sel["start"] + o_sel["slots"]] += o_sel["power"]
    return chosen


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--K", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--w-time", type=float, default=1.0)
    parser.add_argument("--w-wait", type=float, default=2.0)
    parser.add_argument("--w-energy", type=float, default=1.0)
    parser.add_argument("--w-peak", type=float, default=0.2)
    args = parser.parse_args()

    os.makedirs("results", exist_ok=True)
    weights = dict(w_time=args.w_time, w_wait=args.w_wait, w_energy=args.w_energy, w_peak=args.w_peak, w_fail=5000.0)

    ev, loc, xy, stations, load_hr, std_hr, queue_hr = load_data()
    sc = make_scenario(ev, loc, xy, stations, load_hr, std_hr, queue_hr, K=args.K, seed=args.seed)
    options = build_options(sc, weights=weights, kappa=0.0, use_taper=False)
    lp_res = solve_easy_lp(sc, options, weights=weights)

    rounded_eval = evaluate_plan(sc, options, lp_res["rounded_indices"], weights=weights)
    nearest_eval = evaluate_plan(sc, options, nearest_station_baseline(sc, options), weights=weights)
    greedy_eval = evaluate_plan(sc, options, greedy_with_price_baseline(sc, options, weights=weights), weights=weights)

    print(f"Easy LP (K={args.K}, seed={args.seed}): status={lp_res['status']}, obj={lp_res['objective']:.2f}, "
          f"time={lp_res['runtime_sec']:.3f}s, integral={lp_res['is_integral']} (frac={lp_res['fractional_vehicles']})")
    print(f"  Rounded LP: obj={rounded_eval['objective']:.2f}, grid_overloads={rounded_eval['grid_overloads']}, valid={rounded_eval['valid']}")
    print(f"  Nearest   : obj={nearest_eval['objective']:.2f}, grid_overloads={nearest_eval['grid_overloads']}, valid={nearest_eval['valid']}")
    print(f"  Greedy    : obj={greedy_eval['objective']:.2f}, grid_overloads={greedy_eval['grid_overloads']}, valid={greedy_eval['valid']}")

    x = np.array(lp_res["x"])
    lp_counts = {"direct": 0.0, "station": 0.0, "fail": 0.0}
    for i, o in enumerate(options):
        lp_counts[o["kind"]] += float(x[i])

    out = {
        "K": args.K,
        "seed": args.seed,
        "weights": weights,
        "lp": {k: v for k, v in lp_res.items() if k != "x"},
        "lp_counts_fractional": lp_counts,
        "rounded_eval": rounded_eval,
        "nearest_eval": nearest_eval,
        "greedy_eval": greedy_eval,
    }
    with open("results/easy_results.json", "w") as f:
        json.dump(out, f, indent=2)
    print("Saved results/easy_results.json")


if __name__ == "__main__":
    main()
